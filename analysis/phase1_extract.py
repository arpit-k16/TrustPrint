"""
phase1_extract.py — one streaming pass over every local Microsoft partition file.

Outputs (under analysis/):
  file_stats.csv        one row per partition file: counts, sentinels, extents, validity, derived quadkey
  tmp/samp<fileid>.parquet  deterministic 10% building-level sample per partition
  tmp/f<fileid>.geom.npy and .cen.npy  uint64 hashes for global duplicate detection
  tmp/bad<fileid>.jsonl    selected diagnostic examples, when present

Geometry areas/perimeters use a local ellipsoidal tangent-plane metric computed
manually (pyproj is blocked on this machine by an Application Control policy):
  m_per_deg_lon = (pi/180) * a * cos(phi) / sqrt(1 - e^2 sin^2 phi)
  m_per_deg_lat = (pi/180) * a * (1 - e^2) / (1 - e^2 sin^2 phi)^1.5
Evaluated at each polygon's own latitude. Valid for building-scale extents
(error << 0.1%). CRS is EPSG:4326 per Microsoft README.

Reproducible: deterministic 10% sample = record_index % 10 == 0.
"""
import csv
import gzip
import json
import math
import os
import re
import time
import traceback
from multiprocessing import Pool

ROOT = "building_footprints_sampled"
OUT = "analysis"
TMP = os.path.join(OUT, "tmp")

A_AXIS = 6378137.0
E2 = 6.69437999014e-3  # WGS84 first eccentricity squared
D2R = math.pi / 180.0

HEIGHT_BINS = [0, 0.5, 1, 2, 3, 5, 8, 10, 15, 20, 30, 50, 80, 100, 200, 500, 1000, float("inf")]
AREA_BINS = [0, 1, 5, 10, 25, 50, 100, 250, 500, 1000, 5000, 10000, float("inf")]
NCONF_BINS = 101  # 0.00..1.00 inclusive edges -> 100 bins + we store exact edges

MASK64 = (1 << 64) - 1


def splitmix64(x):
    x = (x + 0x9E3779B97F4A7C15) & MASK64
    z = x
    z = (z ^ (z >> 30)) * 0xBF58476D1CE4E5B9 & MASK64
    z = (z ^ (z >> 27)) * 0x94D049BB133111EB & MASK64
    return (z ^ (z >> 31)) & MASK64


def lonlat_hash(lon, lat):
    xi = int(round(lon * 1e6)) + 180000000
    yi = int(round(lat * 1e6)) + 90000000
    return splitmix64((xi * 400000000 + yi) & MASK64)


def quadkey_of(lon, lat, level=9):
    """Bing Maps quadkey for a lon/lat at given LOD (standard public algorithm)."""
    x = (lon + 180.0) / 360.0
    sin_lat = math.sin(lat * D2R)
    y = 0.5 - math.log((1 + sin_lat) / (1 - sin_lat)) / (4 * math.pi)
    x = min(max(x, 0.0), 0.9999999999)
    y = min(max(y, 0.0), 0.9999999999)
    digits = []
    for i in range(level):
        x *= 2
        y *= 2
        digit = 0
        if x >= 1:
            digit += 1
            x -= 1
        if y >= 1:
            digit += 2
            y -= 1
        digits.append(str(digit))
    return "".join(digits)


def metric_scales(lat_deg):
    phi = lat_deg * D2R
    s2 = math.sin(phi) ** 2
    w = math.sqrt(1 - E2 * s2)
    kx = D2R * A_AXIS * math.cos(phi) / w
    ky = D2R * A_AXIS * (1 - E2) / (w ** 3)
    return kx, ky


def process_file(args):
    path, region, fname, file_id, manifest_qk = args
    from shapely.geometry import shape

    st = dict(
        file_id=file_id, region=region, fname=fname,
        gz_bytes=os.path.getsize(path),
        raw_bytes=0, n_records=0, n_malformed=0, n_no_geometry=0,
        prop_keysets={}, height_missing=0, height_neg1=0, height_neg_other=0, height_zero=0,
        height_pos=0, height_sum=0.0, height_sumsq=0.0, height_min=1e18, height_max=-1e18,
        height_hist=[0] * (len(HEIGHT_BINS) - 1),
        conf_missing=0, conf_neg1=0, conf_neg_other=0, conf_zero=0, conf_in01=0, conf_gt1=0,
        conf_sum=0.0, conf_sumsq=0.0, conf_min=1e18, conf_max=-1e18,
        conf_hist=[0] * 100,
        gt_Polygon=0, gt_MultiPolygon=0, gt_other=0, gt_missing=0,
        n_invalid=0, n_empty=0, n_unclosed=0, n_few_pts=0, n_zero_area=0, n_multi_ring=0,
        n_nonfinite_coord=0, n_bad_ring=0,
        verts_sum=0, verts_min=10 ** 9, verts_max=0,
        area_sum=0.0, area_sumsq=0.0, area_min=1e18, area_max=0.0,
        area_hist=[0] * (len(AREA_BINS) - 1),
        perim_sum=0.0,
        lon_min=1e9, lon_max=-1e9, lat_min=1e9, lat_max=-1e9,
        qk_mode=None, qk_mode_n=0, qk_hist={},
        n_geom_dup_within=0,
    )
    malformed_examples = []
    sample_rows = []
    geom_hashes = []
    cen_hashes = []

    def handle_bad(reason, line):
        st["n_malformed"] += 1
        if len(malformed_examples) < 3:
            malformed_examples.append({"reason": reason, "line": line[:500]})

    try:
        f = gzip.open(path, "rt", encoding="utf-8")
    except Exception as e:
        st["error"] = str(e)
        return st, sample_rows, malformed_examples, None, None

    idx = -1
    try:
        with f:
            for line in f:
                idx += 1
                st["n_records"] += 1
                st["raw_bytes"] += len(line)
                try:
                    o = json.loads(line)
                    if not isinstance(o, dict):
                        raise ValueError("not an object")
                except Exception:
                    handle_bad("json", line)
                    continue

                props = o.get("properties")
                if not isinstance(props, dict):
                    props = {}
                ks = ",".join(sorted(props.keys()))
                st["prop_keysets"][ks] = st["prop_keysets"].get(ks, 0) + 1

                # --- height ---
                h = props.get("height", None)
                if h is None:
                    st["height_missing"] += 1
                else:
                    try:
                        h = float(h)
                        if h == -1:
                            st["height_neg1"] += 1
                        elif h < 0:
                            st["height_neg_other"] += 1
                            if st["height_neg_other"] <= 3:
                                malformed_examples.append({"reason": f"height_other_negative:{h}", "line": ""})
                        elif h == 0:
                            st["height_zero"] += 1
                        else:
                            st["height_pos"] += 1
                            st["height_sum"] += h
                            st["height_sumsq"] += h * h
                            st["height_min"] = min(st["height_min"], h)
                            st["height_max"] = max(st["height_max"], h)
                            for bi in range(len(HEIGHT_BINS) - 1):
                                if HEIGHT_BINS[bi] < h <= HEIGHT_BINS[bi + 1] or (
                                    bi == 0 and h == 0
                                ):
                                    st["height_hist"][bi] += 1
                                    break
                    except (TypeError, ValueError):
                        st["height_missing"] += 1

                # --- confidence ---
                c = props.get("confidence", None)
                if c is None:
                    st["conf_missing"] += 1
                else:
                    try:
                        c = float(c)
                        if c == -1:
                            st["conf_neg1"] += 1
                        elif c < 0:
                            st["conf_neg_other"] += 1
                        elif c == 0:
                            st["conf_zero"] += 1
                            st["conf_sum"] += c
                            st["conf_min"] = min(st["conf_min"], c)
                            st["conf_max"] = max(st["conf_max"], c)
                            st["conf_hist"][0] += 1
                        elif c <= 1:
                            st["conf_in01"] += 1
                            st["conf_sum"] += c
                            st["conf_sumsq"] += c * c
                            st["conf_min"] = min(st["conf_min"], c)
                            st["conf_max"] = max(st["conf_max"], c)
                            b = int(c * 100)
                            if b > 99:
                                b = 99
                            st["conf_hist"][b] += 1
                        else:
                            st["conf_gt1"] += 1
                    except (TypeError, ValueError):
                        st["conf_missing"] += 1

                # --- geometry ---
                geom = o.get("geometry")
                if not isinstance(geom, dict):
                    st["gt_missing"] += 1
                    continue
                gt = geom.get("type")
                if gt == "Polygon":
                    st["gt_Polygon"] += 1
                elif gt == "MultiPolygon":
                    st["gt_MultiPolygon"] += 1
                else:
                    st["gt_other"] += 1

                coords = geom.get("coordinates")
                if not coords:
                    st["n_no_geometry"] += 1
                    continue

                # flatten exterior ring(s) for stats; use first polygon part for area if MultiPolygon
                try:
                    if gt == "Polygon":
                        parts = [coords]
                    elif gt == "MultiPolygon":
                        parts = coords
                        st["n_multi_ring"] += 0  # counted below via rings>1
                    else:
                        st["gt_other"] += 1
                        continue

                    # vertex/area stats over ALL polygon parts
                    tot_verts = 0
                    for part in parts:
                        if len(part) > 1:
                            st["n_multi_ring"] += 0
                        ring = part[0]
                        if len(part) > 1:
                            st["n_multi_ring"] += 1
                        if len(ring) < 4:
                            st["n_few_pts"] += 1
                            continue
                        if ring[0] != ring[-1]:
                            st["n_unclosed"] += 1
                        lons = [p[0] for p in ring]
                        lats = [p[1] for p in ring]
                        if any((not isinstance(x, (int, float))) or x != x or abs(x) > 1e7 for x in lons):
                            st["n_nonfinite_coord"] += 1
                            continue
                        if any((not isinstance(y, (int, float))) or y != y or abs(y) > 1e7 for y in lats):
                            st["n_nonfinite_coord"] += 1
                            continue
                        n = len(ring)
                        tot_verts += n
                        st["verts_sum"] += n
                        st["verts_min"] = min(st["verts_min"], n)
                        st["verts_max"] = max(st["verts_max"], n)
                        mn_x, mx_x = min(lons), max(lons)
                        mn_y, mx_y = min(lats), max(lats)
                        if mn_x < st["lon_min"]:
                            st["lon_min"] = mn_x
                        if mx_x > st["lon_max"]:
                            st["lon_max"] = mx_x
                        if mn_y < st["lat_min"]:
                            st["lat_min"] = mn_y
                        if mx_y > st["lat_max"]:
                            st["lat_max"] = mx_y

                        lat_c = (mn_y + mx_y) / 2.0
                        kx, ky = metric_scales(lat_c)
                        # shoelace in local metric
                        area2 = 0.0
                        perim = 0.0
                        sx = sy = 0.0
                        for i in range(n - 1):
                            x0 = lons[i] * kx
                            y0 = lats[i] * ky
                            x1 = lons[i + 1] * kx
                            y1 = lats[i + 1] * ky
                            area2 += x0 * y1 - x1 * y0
                            dx = x1 - x0
                            dy = y1 - y0
                            perim += math.hypot(dx, dy)
                            sx += x0 + x1
                            sy += y0 + y1
                        area = abs(area2) / 2.0
                        if area == 0.0:
                            st["n_zero_area"] += 1
                        st["area_sum"] += area
                        st["area_sumsq"] += area * area
                        st["area_min"] = min(st["area_min"], area)
                        st["area_max"] = max(st["area_max"], area)
                        st["perim_sum"] += perim
                        for bi in range(len(AREA_BINS) - 1):
                            if area <= AREA_BINS[bi + 1]:
                                st["area_hist"][bi] += 1
                                break

                    # --- validity (shapely) ---
                    try:
                        g = shape(geom)
                        if g.is_empty:
                            st["n_empty"] += 1
                        elif not g.is_valid:
                            st["n_invalid"] += 1
                    except Exception:
                        st["n_invalid"] += 1

                    # --- representative point -> quadkey (LOD9) ---
                    ring0 = parts[0][0]
                    rlons = [p[0] for p in ring0]
                    rlats = [p[1] for p in ring0]
                    clon = sum(rlons) / len(rlons)
                    clat = sum(rlats) / len(rlats)
                    qk = quadkey_of(clon, clat)
                    st["qk_hist"][qk] = st["qk_hist"].get(qk, 0) + 1

                    # --- duplicate hashes (exact coordinate-list duplicates) ---
                    import hashlib
                    gjson = json.dumps(coords, separators=(",", ":"))
                    gh = int.from_bytes(
                        hashlib.blake2b(gjson.encode("utf-8"), digest_size=8).digest(), "little")
                    geom_hashes.append(gh)
                    cen_hashes.append(lonlat_hash(clon, clat))

                    # --- deterministic 10% sample ---
                    if idx % 10 == 0:
                        # morphology extras from exterior ring of first part
                        n = len(ring0)
                        mx = sum(rlons) / n
                        my = sum(rlats) / n
                        sxx = syy = sxy = 0.0
                        for i in range(n):
                            dx = rlons[i] - mx
                            dy = rlats[i] - my
                            sxx += dx * dx
                            syy += dy * dy
                            sxy += dx * dy
                        tr = sxx + syy
                        det = sxx * syy - sxy * sxy
                        disc = max(tr * tr / 4.0 - det, 0.0)
                        l1 = tr / 2.0 + math.sqrt(disc)
                        l2 = tr / 2.0 - math.sqrt(disc)
                        elong = math.sqrt(l1 / l2) if l2 > 1e-18 else 999.0
                        lat_c2 = my
                        kx2, ky2 = metric_scales(lat_c2)
                        # compactness on total part area vs perim already accumulated:
                        # recompute quickly for first part only (sampled rows)
                        ring = ring0
                        nn = len(ring)
                        area2 = 0.0
                        perim = 0.0
                        for i in range(nn - 1):
                            x0 = ring[i][0] * kx2
                            y0 = ring[i][1] * ky2
                            x1 = ring[i + 1][0] * kx2
                            y1 = ring[i + 1][1] * ky2
                            area2 += x0 * y1 - x1 * y0
                            perim += math.hypot(x1 - x0, y1 - y0)
                        area1 = abs(area2) / 2.0
                        compact = (4 * math.pi * area1 / (perim * perim)) if perim > 0 else 0.0
                        sample_rows.append((
                            region, qk, file_id,
                            float(h) if (h is not None and not isinstance(h, str)) else None,
                            float(c) if (c is not None and not isinstance(c, str)) else None,
                            gt, tot_verts, len(parts),
                            1 if (n >= 4 and ring0[0] == ring0[-1]) else 0,
                            round(area1, 3), round(perim, 3),
                            round(compact, 4), round(elong, 3),
                            round(clon, 7), round(clat, 7),
                        ))
                except Exception:
                    st["n_bad_ring"] += 1
                    if len(malformed_examples) < 3:
                        malformed_examples.append({"reason": "geom_processing", "line": line[:500]})
                    continue
    except Exception:
        st["error"] = traceback.format_exc()

    # modal derived quadkey
    if st["qk_hist"]:
        mode_qk = max(st["qk_hist"].items(), key=lambda kv: kv[1])
        st["qk_mode"] = mode_qk[0]
        st["qk_mode_n"] = mode_qk[1]
    st["qk_hist"] = json.dumps(st["qk_hist"])
    st["prop_keysets"] = json.dumps(st["prop_keysets"])
    st["manifest_qk"] = manifest_qk

    os.makedirs(TMP, exist_ok=True)
    base = os.path.join(TMP, f"f{file_id:04d}")
    import numpy as np
    np.save(base + ".geom.npy", np.array(geom_hashes, dtype=np.uint64))
    np.save(base + ".cen.npy", np.array(cen_hashes, dtype=np.uint64))
    return st, sample_rows, malformed_examples, None, None


def main():
    os.makedirs(TMP, exist_ok=True)
    os.makedirs(OUT, exist_ok=True)

    # manifest: (region, fname) -> quadkey (may be ambiguous for 9 files; geometry-derived qk is primary)
    manifest = {}
    with open(os.path.join(ROOT, "sample_manifest.csv"), newline="", encoding="utf-8-sig") as f:
        for row in csv.DictReader(f):
            m = re.search(r"RegionName=([^/]+)/quadkey=(\d+)/([^/]+)$", row["Url"])
            if m:
                manifest[(m.group(1), m.group(3))] = m.group(2)

    files = []
    fid = 0
    for dirpath, _, fnames in sorted(os.walk(ROOT)):
        for fn in sorted(fnames):
            if fn.endswith(".csv.gz"):
                region = os.path.basename(dirpath)
                files.append((os.path.join(dirpath, fn), region, fn, fid,
                              manifest.get((region, fn), "")))
                fid += 1
    print(f"{len(files)} files to process", flush=True)

    t0 = time.time()
    all_stats = []
    n_sample = 0
    n_bad = 0
    with Pool(processes=8) as pool:
        for i, (st, srows, bad, _, _) in enumerate(pool.imap_unordered(process_file, files, chunksize=1)):
            all_stats.append(st)
            n_sample += len(srows)
            n_bad += len(bad)
            if srows:
                import pandas as pd
                df = pd.DataFrame(srows, columns=[
                    "region", "qk_derived", "file_id", "height", "confidence",
                    "geom_type", "n_verts", "n_parts", "ring_ok",
                    "area_m2", "perim_m", "compactness", "elongation",
                    "lon", "lat"])
                pd.DataFrame(srows, columns=df.columns).to_parquet(
                    os.path.join(TMP, f"samp{st['file_id']:04d}.parquet"), index=False)
            if bad:
                with open(os.path.join(TMP, f"bad{st['file_id']:04d}.jsonl"), "a") as bf:
                    for b in bad:
                        bf.write(json.dumps(b) + "\n")
            if (i + 1) % 50 == 0:
                print(f"{i+1}/{len(files)} files, {n_sample} sample rows, {time.time()-t0:.0f}s", flush=True)

    import pandas as pd
    fs = pd.DataFrame(all_stats)
    fs.to_csv(os.path.join(OUT, "file_stats.csv"), index=False)
    print(f"DONE {len(fs)} files in {time.time()-t0:.0f}s; sample rows={n_sample}; malformed examples={n_bad}", flush=True)


if __name__ == "__main__":
    main()
