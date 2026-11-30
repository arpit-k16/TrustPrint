"""
phase2_merge.py — aggregate Phase 1 outputs into global analysis tables.

Inputs : analysis/file_stats.csv, analysis/tmp/samp*.parquet, analysis/tmp/f*.npy
Outputs: analysis/buildings_sample.parquet   (merged 10% building sample)
         analysis/file_stats_enriched.csv    (per-tile derived metrics)
         analysis/global_summary.json        (exact global counts/sums/histograms)
         analysis/duplicate_report.csv       (global exact-geometry & centroid dup analysis)

Duplicate detection: uint64 hashes saved per file in Phase 1.
  - geom hash : blake2b-64 of the exact coordinate list (canonical JSON) -> exact duplicates
  - cen hash  : splitmix64 of (round(lon*1e6), round(lat*1e6)) of vertex-mean centroid
                -> near duplicates (same location, possibly different outline)
All counts here are EXACT over the full sample (not 10% sub-sample).
"""
import glob
import json
import os
import time

import numpy as np
import pandas as pd

OUT = "analysis"
TMP = os.path.join(OUT, "tmp")

HEIGHT_BINS = [0, 0.5, 1, 2, 3, 5, 8, 10, 15, 20, 30, 50, 80, 100, 200, 500, 1000, float("inf")]
AREA_BINS = [0, 1, 5, 10, 25, 50, 100, 250, 500, 1000, 5000, 10000, float("inf")]


def hist_percentile(hist, edges, p):
    """percentile from histogram with bin edges (bins: edges[i-1], edges[i])"""
    total = sum(hist)
    if total == 0:
        return None
    target = p / 100.0 * total
    cum = 0
    for h, i in zip(hist, range(len(hist))):
        cum += h
        if cum >= target:
            lo = edges[i] if i > 0 else edges[0]
            hi = edges[i + 1]
            if hi == float("inf"):
                return lo
            prev = cum - h
            frac = (target - prev) / h if h > 0 else 0
            return lo + frac * (hi - lo)
    return edges[-1]


def main():
    t0 = time.time()

    # ---------- 1. file stats ----------
    fs = pd.read_csv(os.path.join(OUT, "file_stats.csv"),
                     dtype={"manifest_qk": "string", "qk_mode": "string"})
    print("file_stats rows:", len(fs))

    num_cols = ["n_records", "n_malformed", "n_no_geometry",
                "height_missing", "height_neg1", "height_neg_other", "height_zero", "height_pos",
                "height_sum", "height_sumsq",
                "conf_missing", "conf_neg1", "conf_neg_other", "conf_zero", "conf_in01", "conf_gt1",
                "conf_sum", "conf_sumsq",
                "gt_Polygon", "gt_MultiPolygon", "gt_other", "gt_missing",
                "n_invalid", "n_empty", "n_unclosed", "n_few_pts", "n_zero_area", "n_multi_ring",
                "n_nonfinite_coord", "n_bad_ring",
                "verts_sum", "area_sum", "area_sumsq", "perim_sum",
                "raw_bytes", "gz_bytes"]
    for c in num_cols:
        if c in fs.columns:
            fs[c] = pd.to_numeric(fs[c], errors="coerce").fillna(0)

    # ---------- 2. global exact aggregates ----------
    def s(c):
        return float(fs[c].sum())

    conf_hist = np.zeros(100, dtype=np.int64)
    height_hist = np.zeros(len(HEIGHT_BINS) - 1, dtype=np.int64)
    area_hist = np.zeros(len(AREA_BINS) - 1, dtype=np.int64)
    for _, row in fs.iterrows():
        conf_hist += np.array(json.loads(row["conf_hist"]), dtype=np.int64)
        height_hist += np.array(json.loads(row["height_hist"]), dtype=np.int64)
        area_hist += np.array(json.loads(row["area_hist"]), dtype=np.int64)

    n_records = int(s("n_records"))
    height_pos = int(s("height_pos"))
    conf_valid = int(s("conf_in01")) + int(s("conf_zero"))

    # confidence stats over valid values (in [0,1])
    c_sum = float(s("conf_sum"))
    c_sq = float(s("conf_sumsq"))
    n_c = conf_valid
    c_mean = c_sum / n_c if n_c else None
    c_std = max(c_sq / n_c - c_mean ** 2, 0) ** 0.5 if n_c else None

    h_sum = float(s("height_sum"))
    h_sq = float(s("height_sumsq"))
    h_mean = h_sum / height_pos if height_pos else None
    h_std = max(h_sq / height_pos - h_mean ** 2, 0) ** 0.5 if height_pos else None

    prop_keysets = {}
    for ks in fs["prop_keysets"]:
        for k, v in json.loads(ks).items():
            prop_keysets[k] = prop_keysets.get(k, 0) + int(v)

    qk_hist_total = {}
    for qh in fs["qk_hist"]:
        for k, v in json.loads(qh).items():
            qk_hist_total[k] = qk_hist_total.get(k, 0) + int(v)

    lon_min = float(fs["lon_min"].min())
    lon_max = float(fs["lon_max"].max())
    lat_min = float(fs["lat_min"].min())
    lat_max = float(fs["lat_max"].max())

    # manifest vs derived quadkey agreement
    comparable = fs[fs["manifest_qk"].str.fullmatch(r"\d+", na=False)]
    qk_agree_files = int((comparable["manifest_qk"] == comparable["qk_mode"]).sum())

    summary = {
        "n_files": int(len(fs)),
        "n_regions": int(fs["region"].nunique()),
        "n_unique_quadkeys_from_manifest": int(fs["manifest_qk"].nunique()),
        "gz_bytes_total": int(s("gz_bytes")),
        "raw_bytes_total": int(s("raw_bytes")),
        "n_records": n_records,
        "n_malformed": int(s("n_malformed")),
        "n_no_geometry": int(s("n_no_geometry")),
        "geometry_types": {
            "Polygon": int(s("gt_Polygon")),
            "MultiPolygon": int(s("gt_MultiPolygon")),
            "other": int(s("gt_other")),
            "missing": int(s("gt_missing")),
        },
        "prop_keysets": prop_keysets,
        "height": {
            "missing": int(s("height_missing")),
            "sentinel_-1": int(s("height_neg1")),
            "negative_other": int(s("height_neg_other")),
            "zero": int(s("height_zero")),
            "positive": height_pos,
            "valid_pct": 100.0 * height_pos / n_records if n_records else None,
            "sentinel_pct": 100.0 * int(s("height_neg1")) / n_records if n_records else None,
            "mean": h_mean, "std": h_std,
            "min": float(fs["height_min"].min()) if height_pos else None,
            "max": float(fs["height_max"].max()) if height_pos else None,
            "hist_bins": HEIGHT_BINS,
            "hist": height_hist.tolist(),
            "p50": hist_percentile(height_hist.tolist(), HEIGHT_BINS, 50),
            "p90": hist_percentile(height_hist.tolist(), HEIGHT_BINS, 90),
            "p99": hist_percentile(height_hist.tolist(), HEIGHT_BINS, 99),
        },
        "confidence": {
            "missing": int(s("conf_missing")),
            "sentinel_-1": int(s("conf_neg1")),
            "negative_other": int(s("conf_neg_other")),
            "zero": int(s("conf_zero")),
            "in_0_1": int(s("conf_in01")),
            "gt_1": int(s("conf_gt1")),
            "valid_pct": 100.0 * conf_valid / n_records if n_records else None,
            "mean": c_mean, "std": c_std,
            "min": float(fs["conf_min"].min()) if conf_valid else None,
            "max": float(fs["conf_max"].max()) if conf_valid else None,
            "hist_bin_width": 0.01,
            "hist": conf_hist.tolist(),
            "p01": hist_percentile(conf_hist.tolist(), [i / 100 for i in range(101)], 1),
            "p05": hist_percentile(conf_hist.tolist(), [i / 100 for i in range(101)], 5),
            "p10": hist_percentile(conf_hist.tolist(), [i / 100 for i in range(101)], 10),
            "p25": hist_percentile(conf_hist.tolist(), [i / 100 for i in range(101)], 25),
            "p50": hist_percentile(conf_hist.tolist(), [i / 100 for i in range(101)], 50),
            "p75": hist_percentile(conf_hist.tolist(), [i / 100 for i in range(101)], 75),
            "p90": hist_percentile(conf_hist.tolist(), [i / 100 for i in range(101)], 90),
            "p99": hist_percentile(conf_hist.tolist(), [i / 100 for i in range(101)], 99),
            "frac_below_0_5": float(sum(conf_hist[:50])) / n_c if n_c else None,
            "frac_below_0_7": float(sum(conf_hist[:70])) / n_c if n_c else None,
            "frac_at_least_0_9": float(sum(conf_hist[90:])) / n_c if n_c else None,
        },
        "validity": {
            "invalid": int(s("n_invalid")),
            "empty": int(s("n_empty")),
            "unclosed_ring": int(s("n_unclosed")),
            "fewer_than_4_points": int(s("n_few_pts")),
            "zero_area": int(s("n_zero_area")),
            "multi_ring_polygons": int(s("n_multi_ring")),
            "nonfinite_coord": int(s("n_nonfinite_coord")),
            "bad_ring": int(s("n_bad_ring")),
        },
        "extents": {"lon_min": lon_min, "lon_max": lon_max,
                    "lat_min": lat_min, "lat_max": lat_max},
        "derived_quadkey_hist_total": qk_hist_total,
        "manifest_vs_derived_quadkey": {
            "files_comparable": int(len(comparable)),
            "files_agreeing": qk_agree_files,
        },
        "area_hist_bins_m2": AREA_BINS,
        "area_hist": area_hist.tolist(),
        "elapsed_sec": time.time() - t0,
    }

    with open(os.path.join(OUT, "global_summary.json"), "w") as f:
        json.dump(summary, f, indent=1)
    print("global summary written", time.time() - t0)

    # ---------- 3. merge building sample ----------
    parts = sorted(glob.glob(os.path.join(TMP, "samp*.parquet")))
    print("sample parts:", len(parts))
    df = pd.concat([pd.read_parquet(p) for p in parts], ignore_index=True)
    df.to_parquet(os.path.join(OUT, "buildings_sample.parquet"), index=False)
    print("sample rows:", len(df), "-> buildings_sample.parquet")

    # ---------- 4. per-tile enriched stats ----------
    fs["conf_valid"] = fs["conf_in01"] + fs["conf_zero"]
    fs["conf_valid_pct"] = 100.0 * fs["conf_valid"] / fs["n_records"].clip(lower=1)
    fs["conf_mean_valid"] = np.where(fs["conf_valid"] > 0, fs["conf_sum"] / fs["conf_valid"], np.nan)
    fs["height_valid_pct"] = 100.0 * fs["height_pos"] / fs["n_records"].clip(lower=1)
    fs["conf_sentinel_pct"] = 100.0 * fs["conf_neg1"] / fs["n_records"].clip(lower=1)
    fs["invalid_pct"] = 100.0 * fs["n_invalid"] / fs["n_records"].clip(lower=1)
    fs["mean_area_m2"] = fs["area_sum"] / fs["n_records"].clip(lower=1)
    fs["mean_verts"] = fs["verts_sum"] / fs["n_records"].clip(lower=1)
    fs["density_per_km2"] = fs["n_records"] / (
        ((fs["lon_max"] - fs["lon_min"]) * 111.32 * np.cos(np.deg2rad(fs["lat_min"]))
         ) * (fs["lat_max"] - fs["lat_min"]) * 110.57
    ).clip(lower=1e-9)
    keep = ["file_id", "region", "fname", "manifest_qk", "qk_mode", "qk_mode_n",
            "gz_bytes", "raw_bytes", "n_records", "n_malformed",
            "height_neg1", "height_pos", "height_zero", "height_neg_other", "height_missing",
            "conf_neg1", "conf_in01", "conf_zero", "conf_gt1", "conf_neg_other", "conf_missing",
            "conf_valid", "conf_valid_pct", "conf_mean_valid", "height_valid_pct",
            "conf_sentinel_pct", "invalid_pct", "n_invalid", "n_zero_area", "n_unclosed",
            "gt_Polygon", "gt_MultiPolygon", "mean_area_m2", "mean_verts",
            "area_sum", "perim_sum", "lon_min", "lon_max", "lat_min", "lat_max",
            "density_per_km2", "qk_hist"]
    fs[keep].to_csv(os.path.join(OUT, "file_stats_enriched.csv"), index=False)
    print("file_stats_enriched written")

    # ---------- 5. duplicate analysis ----------
    geoms = sorted(glob.glob(os.path.join(TMP, "f*.geom.npy")))
    file_ids = [int(os.path.basename(p).split(".", 1)[0][1:]) for p in geoms]
    fid_index = pd.read_csv(os.path.join(OUT, "file_stats.csv"),
                            usecols=["file_id", "region", "manifest_qk"])

    print("loading geom hashes...", flush=True)
    arrs = [np.load(p, mmap_mode="r") for p in geoms]
    total = int(sum(a.size for a in arrs))
    full = np.empty(total, dtype=np.uint64)
    fid_arr = np.empty(total, dtype=np.int32)
    off = 0
    for a, fid in zip(arrs, file_ids):
        n = a.size
        full[off:off + n] = a[:]
        fid_arr[off:off + n] = fid
        off += n
    del arrs
    print(f"total records with geom hash: {total}", flush=True)

    order = np.argsort(full, kind="stable")
    sorted_h = full[order]
    same = sorted_h[1:] == sorted_h[:-1]
    # group sizes
    starts = np.flatnonzero(np.concatenate(([True], ~same)))
    ends = np.flatnonzero(np.concatenate((~same, [True])))
    group_sizes = ends - starts + 1
    n_dup_groups = int((group_sizes > 1).sum())
    n_records_in_dup_groups = int(group_sizes[group_sizes > 1].sum())
    n_extra = int((group_sizes[group_sizes > 1] - 1).sum())

    # cross-file duplicate pairs (vectorized over adjacent equal-hash pairs in sorted order)
    reg_of = fid_index.set_index("file_id")["region"].to_dict()
    dup_sorted_fids = fid_arr[order]
    fa = dup_sorted_fids[:-1][same]
    fb = dup_sorted_fids[1:][same]
    lo = np.minimum(fa, fb)
    hi = np.maximum(fa, fb)
    cross = lo != hi
    file_id_base = int(fs["file_id"].max()) + 1
    key = lo[cross].astype(np.int64) * file_id_base + hi[cross].astype(np.int64)
    uk, uc = np.unique(key, return_counts=True)
    pair_counts = {}
    for k, c in zip(uk.tolist(), uc.tolist()):
        a, b = divmod(k, file_id_base)
        ra, rb = reg_of.get(int(a), "?"), reg_of.get(int(b), "?")
        if ra != rb:
            pair_counts[(ra, rb)] = pair_counts.get((ra, rb), 0) + int(c)

    dup_rows = []
    for regs, cnt in sorted(pair_counts.items(), key=lambda kv: -kv[1])[:500]:
        dup_rows.append({"kind": "cross_region_exact_geom", "regions": "|".join(regs), "count": cnt})
    pd.DataFrame(dup_rows).to_csv(os.path.join(OUT, "duplicate_report_cross_region.csv"), index=False)

    # per-file exact-dup counts (adjacent equal-hash pairs within the same file)
    same_file_dup = same & (dup_sorted_fids[:-1] == dup_sorted_fids[1:])
    per_file_extra = np.bincount(dup_sorted_fids[:-1][same_file_dup], minlength=file_id_base)
    fs2 = pd.read_csv(os.path.join(OUT, "file_stats.csv"), usecols=["file_id", "region", "n_records"])
    fs2["exact_geom_dups_within_file"] = per_file_extra[fs2["file_id"].values]
    fs2.to_csv(os.path.join(OUT, "duplicate_report_within_file.csv"), index=False)

    dup_summary = {
        "records_with_hash": total,
        "exact_geom_dup_groups": n_dup_groups,
        "records_in_dup_groups": n_records_in_dup_groups,
        "extra_duplicate_records": n_extra,
        "extra_dup_pct": 100.0 * n_extra / total,
        "cross_region_dup_pairs": len(pair_counts),
        "cross_region_dup_records_top": [
            {"regions": list(k), "count": v} for k, v in
            sorted(pair_counts.items(), key=lambda kv: -kv[1])[:30]
        ],
        "within_file_dup_records": int(per_file_extra.sum()),
    }
    with open(os.path.join(OUT, "duplicate_summary.json"), "w") as f:
        json.dump(dup_summary, f, indent=1)
    print("geom dup done:", dup_summary["extra_duplicate_records"],
          "extra dups;", dup_summary["cross_region_dup_pairs"], "cross-region pairs")

    # centroid duplicates
    print("loading centroid hashes...", flush=True)
    del full, order, sorted_h, same, fid_arr, dup_sorted_fids
    cens = sorted(glob.glob(os.path.join(TMP, "f*.cen.npy")))
    arrs = [np.load(p, mmap_mode="r") for p in cens]
    total2 = int(sum(a.size for a in arrs))
    full2 = np.empty(total2, dtype=np.uint64)
    off = 0
    for a in arrs:
        n = a.size
        full2[off:off + n] = a[:]
        off += n
    del arrs
    u, counts = np.unique(full2, return_counts=True)
    cen_dup_groups = int((counts > 1).sum())
    cen_extra = int((counts[counts > 1] - 1).sum())
    dup_summary["centroid_dup_groups"] = cen_dup_groups
    dup_summary["centroid_extra_records"] = cen_extra
    dup_summary["centroid_extra_pct"] = 100.0 * cen_extra / total2
    with open(os.path.join(OUT, "duplicate_summary.json"), "w") as f:
        json.dump(dup_summary, f, indent=1)
    print("cen dup done:", cen_extra, "extra centroid dups")

    print(f"ALL DONE in {time.time()-t0:.0f}s")


if __name__ == "__main__":
    main()
