"""
phase4_osm_match.py — profile OSM windows (Phase 10) + Microsoft<->OSM spatial
validation (Phase 11-13).

For each selected window:
  1. Extract ALL Microsoft buildings whose representative centroid falls in the
     window from the corresponding local partition file (full data, not the 10% sample).
  2. Parse the saved Overpass response into OSM building polygons
     (ways; relations assembled from outer members where possible).
  3. Project BOTH sides with the same local ellipsoidal tangent-plane metric
     (window-centre latitude), then match with an STRtree:
       - candidate gate: centroid distance <= D metres  (D in {3, 5, 10})
       - one-to-one greedy assignment by descending IoU
       - area-ratio filters applied as a reporting layer: osm_area/ms_area in
         [0.5, 2.0] (primary) and [0.667, 1.5] (strict); sensitivity reported.
  4. Per-window metrics: counts, OSM agreement, IoU stats, distance & area-ratio
     distributions; per-confidence-bucket and per-area-bucket agreement.

OSM coverage sufficiency (added to the permanent pipeline; do not treat as a
one-off patch):

  coverage_ratio  = osm_count / ms_count
                    (blank when ms_count is missing/0)
  osm_coverage_ok = 1 if coverage_ratio >= 0.3 else 0
                    (blank/NaN when osm_count is missing)

  Why 0.3:
    0.3 is a starting, tunable methodology threshold, not a hard scientific
    cutoff. It is documented here so the team can defend or adjust it to a judge.
    The raw coverage_ratio column is kept too because it is useful on its own for
    a "data sufficiency" visual and lets downstream consumers repick the threshold.

  How sparse-OSM windows are treated:
    When osm_count is 0 or coverage_ratio < 0.3, the window is still included in
    the summary, but it is flagged osm_coverage_ok = 0. The primary metric
    osm_agreement_pct_of_ms is NOT dropped and is NOT silently replaced.

  How the flag affects interpretation of osm_agreement_pct_of_ms:
    osm_agreement_pct_of_ms (matched / ms_count) remains the primary headline
    metric. For sparse-OSM windows it should be gated behind osm_coverage_ok: when
    osm_coverage_ok == 0, the value should be read as "uninformative", not as
    "Microsoft failed". A better secondary headline for those windows is
    osm_agreement_pct_of_osm (matched / osm_count), because it is not diluted by
    the size of the MS side; but it is undefined when osm_count == 0 and is noisy
    when osm_count is tiny, so it is NOT swapped in as the primary metric.

  NOTE: The permanent pipeline must not treat MS_count == 0 as automatically meaning
  "no buildings in this location". Where independent evidence shows the area is
  populated (for example a successful OSM query over the *real* quadkey bbox), the
  correct classification is a data-source / download / integrity issue, e.g.
  "empty_ms_not_empty_osm". See quadkey_mismatch_resolution.csv and
  FINAL_PIPELINE_QA.md for the Montenegro case.

Output columns added by this pipeline step:
  coverage_ratio, osm_coverage_ok
"""
import json
import math
import os

import numpy as np
import pandas as pd
from shapely import STRtree
from shapely.geometry import Polygon

OUT = "analysis"
ROOT = "building_footprints_sampled"
RAW = os.path.join(OUT, "osm_raw")
MATCH_DIR = os.path.join(OUT, "osm_match")

A_AXIS = 6378137.0
E2 = 6.69437999014e-3
D2R = math.pi / 180.0

DIST_THRESHOLDS = [3.0, 5.0, 10.0]
AREA_RATIOS = {
    "loose_0.5_2.0": (0.5, 2.0),
    "strict_0.667_1.5": (1 / 1.5, 1.5),
    "verystrict_0.8_1.25": (0.8, 1.25),
}


def metric_scales(lat_deg):
    phi = lat_deg * D2R
    s2 = math.sin(phi) ** 2
    w = math.sqrt(1 - E2 * s2)
    kx = D2R * A_AXIS * math.cos(phi) / w
    ky = D2R * A_AXIS * (1 - E2) / (w ** 3)
    return kx, ky


def project_ring(ring, kx, ky, ox, oy):
    return [((p[0] - ox) * kx, (p[1] - oy) * ky) for p in ring]


# ---------------------------------------------------------------- MS side
def load_ms_window(row):
    """Return list of dicts with projected polygon + properties for MS buildings in window."""
    path = os.path.join(ROOT, row["region"], row["fname"])
    lon0, lat0, lon1, lat1 = row["lon0"], row["lat0"], row["lon1"], row["lat1"]
    lat_c = (lat0 + lat1) / 2.0
    kx, ky = metric_scales(lat_c)
    ox, oy = (lon0 + lon1) / 2.0, (lat0 + lat1) / 2.0

    out = []
    n_total = n_other_geom = 0
    import gzip
    with gzip.open(path, "rt", encoding="utf-8") as f:
        for line in f:
            n_total += 1
            try:
                o = json.loads(line)
                g = o["geometry"]
                if g["type"] != "Polygon":
                    n_other_geom += 1
                    continue
                ring = g["coordinates"][0]
                lons = [p[0] for p in ring]
                lats = [p[1] for p in ring]
                clon = sum(lons) / len(lons)
                clat = sum(lats) / len(lats)
                if not (lon0 <= clon < lon1 and lat0 <= clat < lat1):
                    continue
                props = o.get("properties") or {}
                h = props.get("height", -1)
                c = props.get("confidence", -1)
                try:
                    h = float(h)
                except (TypeError, ValueError):
                    h = None
                try:
                    c = float(c)
                except (TypeError, ValueError):
                    c = None
                if len(ring) < 4 or ring[0] != ring[-1]:
                    continue
                poly = Polygon(project_ring(ring, kx, ky, ox, oy))
                out.append({
                    "geom": poly,
                    "lon": clon, "lat": clat,
                    "height": h, "confidence": c,
                    "area_m2": poly.area if poly.is_valid else None,
                    "valid": poly.is_valid,
                })
            except Exception:
                continue
    return out, n_total, n_other_geom


# ---------------------------------------------------------------- OSM side
def ring_from_way(geom_pts):
    """geom_pts: list of {'lat':..,'lon':..} from Overpass out geom."""
    return [(p["lon"], p["lat"]) for p in geom_pts]


def assemble_outer_ways(rings):
    """Concatenate closed/open rings sharing endpoints into one ring."""
    rings = [list(r) for r in rings if len(r) >= 2]
    if not rings:
        return None
    if any(r[0] == r[-1] and len(r) >= 4 for r in rings):
        closed = [r for r in rings if r[0] == r[-1] and len(r) >= 4]
        if len(closed) == 1 and len(closed[0]) == len(rings[0]):
            return closed[0]
    # greedy chain
    cur = rings.pop(0)
    changed = True
    while rings and changed:
        changed = False
        for i, r in enumerate(rings):
            if cur[-1] == r[0]:
                cur += r[1:]
            elif cur[-1] == r[-1]:
                cur += r[-2::-1]
            elif cur[0] == r[-1]:
                cur = r[:-1] + cur
            elif cur[0] == r[0]:
                cur = r[::-1][:-1] + cur
            else:
                continue
            rings.pop(i)
            changed = True
            break
    if cur[0] == cur[-1] and len(cur) >= 4:
        return cur
    return None


def load_osm_window(win_id, lon0, lat0, lon1, lat1):
    path = os.path.join(RAW, f"{win_id}.json")
    if not os.path.exists(path):
        return None, {}
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    lat_c = (lat0 + lat1) / 2.0
    kx, ky = metric_scales(lat_c)
    ox, oy = (lon0 + lon1) / 2.0, (lat0 + lat1) / 2.0

    stats = {"ways_raw": 0, "relations_raw": 0, "way_invalid": 0, "way_too_few_pts": 0,
             "rel_unassembled": 0, "rel_with_inner": 0, "rel_assembled": 0}
    geoms = []
    for e in data.get("elements", []):
        if e["type"] == "way":
            stats["ways_raw"] += 1
            pts = e.get("geometry")
            if not pts or len(pts) < 4:
                stats["way_too_few_pts"] += 1
                continue
            ring = ring_from_way(pts)
            if ring[0] != ring[-1]:
                ring.append(ring[0])
            poly = Polygon(project_ring(ring, kx, ky, ox, oy))
            if not poly.is_valid:
                poly = poly.buffer(0)
                stats["way_invalid"] += 1
            if poly.is_empty or poly.area <= 0:
                stats["way_invalid"] += 1
                continue
            geoms.append(poly)
        elif e["type"] == "relation":
            stats["relations_raw"] += 1
            members = e.get("members", [])
            outer_rings, has_inner = [], False
            for m in members:
                if m.get("geometry") is None:
                    continue
                if m.get("role") == "inner":
                    has_inner = True
                    continue
                outer_rings.append(ring_from_way(m["geometry"]))
            if has_inner:
                stats["rel_with_inner"] += 1
            ring = assemble_outer_ways(outer_rings) if outer_rings else None
            if ring is None:
                stats["rel_unassembled"] += 1
                continue
            stats["rel_assembled"] += 1
            poly = Polygon(project_ring(ring, kx, ky, ox, oy))
            if not poly.is_valid:
                poly = poly.buffer(0)
            if poly.is_empty or poly.area <= 0:
                stats["rel_unassembled"] += 1
                continue
            geoms.append(poly)
    stats["osm_polygons"] = len(geoms)
    stats["osm_timestamp_base"] = data.get("osm3s", {}).get("timestamp_osm_base")
    return geoms, stats


# ---------------------------------------------------------------- matching
def match_window(ms_geoms, osm_geoms, dist):
    """Greedy one-to-one matching: candidates gated by centroid distance <= dist,
    assigned by descending IoU. Returns pair records."""
    ms_arr = np.array(ms_geoms, dtype=object)
    osm_arr = np.array(osm_geoms, dtype=object)
    ms_cent = np.array([g.centroid for g in ms_arr], dtype=object)
    osm_cent = np.array([g.centroid for g in osm_arr], dtype=object)
    # dwithin on polygons == min distance between geometries; we want CENTROID distance gate:
    cent_tree = STRtree(osm_cent)
    pairs = cent_tree.query(ms_cent, predicate="dwithin", distance=dist)
    cand = []  # (iou, ms_i, osm_i, cent_dist, area_ratio)
    if pairs.size:
        for mi, oi in zip(pairs[0], pairs[1]):
            g1 = ms_arr[mi]
            g2 = osm_arr[oi]
            if not g1.is_valid or not g2.is_valid:
                iou = 0.0
            else:
                inter = g1.intersection(g2).area
                union = g1.area + g2.area - inter
                iou = inter / union if union > 0 else 0.0
            a1 = g1.area
            a2 = g2.area
            ratio = a2 / a1 if a1 > 0 else np.nan
            cd = ms_cent[mi].distance(osm_cent[oi])
            cand.append((iou, int(mi), int(oi), cd, ratio))
    cand.sort(reverse=True, key=lambda t: t[0])
    used_ms, used_osm = set(), set()
    pairs_out = []
    for iou, mi, oi, cd, ratio in cand:
        if mi in used_ms or oi in used_osm:
            continue
        used_ms.add(mi)
        used_osm.add(oi)
        pairs_out.append(dict(ms_i=mi, osm_i=oi, iou=iou, cent_dist_m=cd, area_ratio=ratio))
    ms_cand_count = pd.Series([mi for _, mi, _, _, _ in cand]).value_counts() if cand else pd.Series(dtype=int)
    ambiguous_ms = int((ms_cand_count > 1).sum()) if len(ms_cand_count) else 0
    return pairs_out, len(cand), ambiguous_ms


def main():
    os.makedirs(MATCH_DIR, exist_ok=True)
    sel = pd.read_csv(os.path.join(OUT, "osm_window_selection.csv"), dtype={"quadkey": str})
    fs = pd.read_csv(os.path.join(OUT, "file_stats_enriched.csv"), dtype={"manifest_qk": str})
    fs = fs.set_index("file_id")

    summary_rows = []
    pair_rows = []
    sens_rows = []
    osm_quality_rows = []

    for _, row in sel.iterrows():
        fid = int(row["file_id"])
        win_id = row["window_id"]
        frow = fs.loc[fid]
        fname = frow["fname"]
        region = row["region"]
        print(f"[{win_id}] loading MS...", flush=True)

        ms, n_total, n_other = load_ms_window({
            "region": region, "fname": fname,
            "lon0": row["lon0"], "lat0": row["lat0"],
            "lon1": row["lon1"], "lat1": row["lat1"],
        })
        osm_geoms, ostat = load_osm_window(win_id, row["lon0"], row["lat0"], row["lon1"], row["lat1"])
        if osm_geoms is None:
            print(f"  no OSM raw for {win_id}, skip")
            summary_rows.append({"window_id": win_id, "status": "no_osm_raw"})
            continue

        # drop invalid MS geoms from matching but keep counts
        ms_valid = [m for m in ms if m["valid"] and m["geom"].area > 0]
        ms_invalid = len(ms) - len(ms_valid)

        ms_geoms = [m["geom"] for m in ms_valid]
        osm_quality_rows.append({
            "window_id": win_id, "region": region, "quadkey": row["quadkey"],
            "ms_in_window": len(ms), "ms_invalid": ms_invalid,
            "ms_records_in_file": int(frow["n_records"]),
            **ostat,
        })

        if len(ms_geoms) == 0 or len(osm_geoms) == 0:
            summary_rows.append({
                "window_id": win_id, "region": region, "quadkey": row["quadkey"],
                "ms_count": len(ms_geoms), "osm_count": len(osm_geoms),
                "status": "empty_side",
            })
            # Apply the same coverage columns to empty_side rows too, so the
            # final CSV is internally consistent (coverage_ratio may be 0 or NaN).
            if len(ms_geoms):
                coverage_ratio = len(osm_geoms) / len(ms_geoms)
                osm_coverage_ok = 1 if coverage_ratio >= 0.3 else 0
            else:
                coverage_ratio = None
                osm_coverage_ok = None
            # coverage_ratio is written at full float precision so the final CSV is
            # byte-stable across regenerations (consistent with the other float columns
            # already in this file, e.g. osm_agreement_pct_of_ms).
            summary_rows[-1]["coverage_ratio"] = (
                float(coverage_ratio) if coverage_ratio is not None else None
            )
            summary_rows[-1]["osm_coverage_ok"] = (
                float(osm_coverage_ok) if osm_coverage_ok is not None else None
            )
            continue

        # primary matching at 5 m
        pairs, n_cand, ambiguous = match_window(ms_geoms, osm_geoms, 5.0)
        n_matched = len(pairs)
        matched_ms = {p["ms_i"] for p in pairs}
        matched_osm = {p["osm_i"] for p in pairs}

        ious = np.array([p["iou"] for p in pairs]) if pairs else np.array([])
        dists = np.array([p["cent_dist_m"] for p in pairs]) if pairs else np.array([])
        ratios = np.array([p["area_ratio"] for p in pairs]) if pairs else np.array([])

        # agreement by confidence bucket & area bucket (MS side)
        conf_vals = np.array([m["confidence"] if m["confidence"] is not None else np.nan for m in ms_valid])
        area_vals = np.array([m["geom"].area for m in ms_valid])
        matched_flags = np.array([1 if i in matched_ms else 0 for i in range(len(ms_valid))])

        def bucket_agreement(bins, labels, values):
            res = {}
            for i in range(len(labels)):
                mask = (values >= bins[i]) & (values < bins[i + 1])
                n = int(mask.sum())
                if n == 0:
                    res[labels[i]] = (0, 0, None)
                    continue
                m = int(matched_flags[mask].sum())
                res[labels[i]] = (m, n, round(100.0 * m / n, 2))
            return res

        conf_bins = [-2, -0.5, 0.5, 0.7, 0.8, 0.9, 1.001]
        conf_labels = ["sentinel(-1)", "<0.5", "0.5-0.7", "0.7-0.8", "0.8-0.9", "0.9-1.0"]
        ag_conf = bucket_agreement(conf_bins, conf_labels, np.nan_to_num(conf_vals, nan=-2))
        area_bins = [-1, 10, 25, 50, 100, 250, 1000, 1e12]
        area_labels = ["<10", "10-25", "25-50", "50-100", "100-250", "250-1000", ">1000"]
        ag_area = bucket_agreement(area_bins, area_labels, area_vals)

        summary_rows.append({
            "window_id": win_id, "region": region, "quadkey": row["quadkey"],
            "macro": row["macro"],
            "ms_count": len(ms_geoms), "ms_invalid_excluded": ms_invalid,
            "osm_count": len(osm_geoms),
            "candidate_pairs": n_cand,
            "ambiguous_ms": ambiguous,
            "matched": n_matched,
            "unmatched_ms": len(ms_geoms) - n_matched,
            "unmatched_osm": len(osm_geoms) - len(matched_osm),
            "osm_agreement_pct_of_ms": round(100.0 * n_matched / len(ms_geoms), 2),
            "osm_agreement_pct_of_osm": round(100.0 * n_matched / len(osm_geoms), 2),
            "iou_mean": round(float(ious.mean()), 4) if len(ious) else None,
            "iou_median": round(float(np.median(ious)), 4) if len(ious) else None,
            "iou_p25": round(float(np.percentile(ious, 25)), 4) if len(ious) else None,
            "iou_p75": round(float(np.percentile(ious, 75)), 4) if len(ious) else None,
            "cent_dist_mean": round(float(dists.mean()), 3) if len(dists) else None,
            "cent_dist_median": round(float(np.median(dists)), 3) if len(dists) else None,
            "area_ratio_median": round(float(np.nanmedian(ratios)), 4) if len(ratios) else None,
            "area_ratio_p25": round(float(np.nanpercentile(ratios, 25)), 4) if len(ratios) else None,
            "area_ratio_p75": round(float(np.nanpercentile(ratios, 75)), 4) if len(ratios) else None,
            "agreement_by_conf": json.dumps(ag_conf),
            "agreement_by_area_m2": json.dumps(ag_area),
            "tile_density_per_km2": row["tile_density_per_km2"],
            "tile_conf_valid_pct": row["tile_conf_valid_pct"],
            "osm_timestamp_base": ostat.get("osm_timestamp_base"),
            "status": "ok",
        })

        # ---- OSM coverage sufficiency columns (permanent pipeline logic) ----
        # coverage_ratio = osm_count / ms_count ; blank when ms_count missing/0
        if ms_geoms and len(ms_geoms):
            coverage_ratio = len(osm_geoms) / len(ms_geoms)
            osm_coverage_ok = 1 if coverage_ratio >= 0.3 else 0
        else:
            coverage_ratio = None
            osm_coverage_ok = None

        # coverage_ratio is written at full float precision so the final CSV is
        # byte-stable across regenerations (consistent with the other float columns
        # already in this file, e.g. osm_agreement_pct_of_ms).
        summary_rows[-1]["coverage_ratio"] = (
            float(coverage_ratio) if coverage_ratio is not None else None
        )
        summary_rows[-1]["osm_coverage_ok"] = (
            float(osm_coverage_ok) if osm_coverage_ok is not None else None
        )

        for p in pairs:
            m = ms_valid[p["ms_i"]]
            pair_rows.append({
                "window_id": win_id, "region": region,
                "ms_confidence": m["confidence"], "ms_height": m["height"],
                "ms_area_m2": round(m["geom"].area, 3),
                "iou": round(p["iou"], 4), "cent_dist_m": round(p["cent_dist_m"], 3),
                "area_ratio": round(p["area_ratio"], 4) if p["area_ratio"] == p["area_ratio"] else None,
            })

        # sensitivity grid
        for D in DIST_THRESHOLDS:
            if D == 5.0:
                prs, nc, amb = pairs, n_cand, ambiguous
            else:
                prs, nc, amb = match_window(ms_geoms, osm_geoms, D)
            n_m = len(prs)
            iou_m = np.array([p["iou"] for p in prs]) if prs else np.array([])
            for rname, (rl, rh) in AREA_RATIOS.items():
                n_ar = sum(1 for p in prs if p["area_ratio"] == p["area_ratio"] and rl <= p["area_ratio"] <= rh)
                sens_rows.append({
                    "window_id": win_id, "dist_m": D, "area_ratio_filter": rname,
                    "matched": n_m, "matched_with_area_ratio": n_ar,
                    "iou_mean_all_matches": round(float(iou_m.mean()), 4) if len(iou_m) else None,
                    "ms_count": len(ms_geoms), "osm_count": len(osm_geoms),
                })

        print(f"  MS={len(ms_geoms)} OSM={len(osm_geoms)} matched={n_matched} "
              f"agree%={100.0*n_matched/len(ms_geoms):.1f}", flush=True)

    pd.DataFrame(summary_rows).to_csv(os.path.join(OUT, "osm_validation_summary.csv"), index=False)
    pd.DataFrame(pair_rows).to_csv(os.path.join(OUT, "osm_match_pairs.csv"), index=False)
    pd.DataFrame(sens_rows).to_csv(os.path.join(OUT, "osm_sensitivity.csv"), index=False)
    pd.DataFrame(osm_quality_rows).to_csv(os.path.join(OUT, "osm_quality_profile.csv"), index=False)
    print("wrote osm_validation_summary.csv, osm_match_pairs.csv, osm_sensitivity.csv, osm_quality_profile.csv")

    print("\nCoverage sufficiency summary:")
    s = pd.DataFrame(summary_rows)
    if "osm_coverage_ok" in s.columns:
        print(s["osm_coverage_ok"].value_counts(dropna=False).to_string())
        print("\nNote: osm_agreement_pct_of_ms stays the primary metric.")
        print("For osm_coverage_ok == 0 rows, treat osm_agreement_pct_of_ms as "
              "uninformative, not negative evidence about MS accuracy.")
        print("osm_agreement_pct_of_osm is the preferred secondary metric for "
              "sparse-but-nonzero OSM tiles; it is undefined when osm_count == 0.")


if __name__ == "__main__":
    main()
