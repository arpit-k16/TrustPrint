"""
phase5_analysis.py — deep analysis on the deterministic 10% building sample
(5,040,098 rows) + per-tile exact stats.

Outputs:
  analysis/conf_by_area.csv        valid confidence by footprint area bucket
  analysis/coverage_by_area.csv    confidence and height coverage by area bucket
  analysis/conf_within_tile.csv    per-tile Spearman(area, conf) for conf-bearing tiles
  analysis/tile_stats.csv          per-tile metrics + anomaly z-scores
  analysis/spatial_grid.csv        0.5-degree grid aggregates (density, conf)
  analysis/kmeans_clusters.csv     interpretable morphology cluster profiles
  analysis/cluster_top_regions.json    top Location labels by cluster
  analysis/height_area.csv         height vs footprint analysis
  analysis/findings.json           key numbers used in the report

Note: scipy/sklearn are blocked on this machine (Application Control policy),
so k-means is implemented directly in numpy (fixed seed, deterministic).
"""
import json
import os

import numpy as np
import pandas as pd

OUT = "analysis"
SEED = 42


def spearman(x, y):
    """Spearman rho, computed via pandas ranks (no scipy needed)."""
    df = pd.DataFrame({"x": x, "y": y}).dropna()
    if len(df) < 10:
        return np.nan
    rx = df["x"].rank()
    ry = df["y"].rank()
    return float(rx.corr(ry))


def kmeans(X, k, seed=42, iters=40):
    rng = np.random.default_rng(seed)
    n = X.shape[0]
    # k-means++ init
    centers = [X[rng.integers(n)]]
    for _ in range(1, k):
        d2 = np.min(((X[:, None, :] - np.array(centers)[None, :, :]) ** 2).sum(axis=2), axis=1)
        p = d2 / d2.sum()
        centers.append(X[rng.choice(n, p=p)])
    C = np.array(centers)
    for _ in range(iters):
        d = ((X[:, None, :] - C[None, :, :]) ** 2).sum(axis=2)
        lab = d.argmin(axis=1)
        newC = C.copy()
        for j in range(k):
            m = lab == j
            if m.any():
                newC[j] = X[m].mean(axis=0)
        if np.allclose(newC, C):
            C = newC
            break
        C = newC
    d = ((X[:, None, :] - C[None, :, :]) ** 2).sum(axis=2)
    lab = d.argmin(axis=1)
    return C, lab


def main():
    df = pd.read_parquet(os.path.join(OUT, "buildings_sample.parquet"))
    print("sample:", len(df))
    fs = pd.read_csv(os.path.join(OUT, "file_stats_enriched.csv"),
                     dtype={"manifest_qk": "string", "qk_mode": "string"})
    findings = {}

    # ------------------------------------------------------------ basics
    df["valid_conf"] = df["confidence"].notna() & (df["confidence"] >= 0)
    df["valid_height"] = df["height"].notna() & (df["height"] > 0)

    print("area describe:\n", df["area_m2"].describe([0.01, 0.05, 0.5, 0.95, 0.99]).round(2))
    findings["area_median_m2"] = float(df["area_m2"].median())
    findings["area_share_lt5m2"] = float((df["area_m2"] < 5).mean())
    findings["area_share_gt10000m2"] = float((df["area_m2"] > 10000).mean())
    findings["verts_median"] = float(df["n_verts"].median())
    findings["verts_share_eq5"] = float((df["n_verts"] == 5).mean())
    findings["compactness_median"] = float(df["compactness"].median())
    findings["elongation_median"] = float(df["elongation"].median())

    # ------------------------------------------------- conf vs morphology
    v = df[df["valid_conf"]].copy()
    findings["sample_valid_conf_rows"] = int(len(v))
    findings["spearman_conf_vs_area"] = spearman(v["confidence"], np.log(v["area_m2"]))
    findings["spearman_conf_vs_verts"] = spearman(v["confidence"], v["n_verts"])
    findings["spearman_conf_vs_compact"] = spearman(v["confidence"], v["compactness"])
    findings["spearman_conf_vs_elong"] = spearman(v["confidence"], v["elongation"])

    area_bins = [0, 10, 25, 50, 100, 250, 1000, 1e9]
    area_labels = ["<10", "10-25", "25-50", "50-100", "100-250", "250-1000", ">1000"]
    v["area_bucket"] = pd.cut(v["area_m2"], bins=area_bins, labels=area_labels, right=False)
    g = v.groupby("area_bucket", observed=True)["confidence"]
    conf_by_area = pd.DataFrame({
        "n": g.size(),
        "conf_mean": g.mean().round(4),
        "conf_median": g.median().round(4),
        "conf_p10": g.quantile(0.10).round(4),
        "share_below_0_9": g.apply(lambda s: float((s < 0.9).mean())).round(4),
    })
    conf_by_area.to_csv(os.path.join(OUT, "conf_by_area.csv"))

    # same buckets over ALL rows (including no-confidence rows) to show coverage
    df["area_bucket_all"] = pd.cut(df["area_m2"], bins=area_bins, labels=area_labels, right=False)
    cov = df.groupby("area_bucket_all", observed=True).agg(
        n=("area_m2", "size"),
        conf_valid=("valid_conf", "sum"),
        height_valid=("valid_height", "sum"),
    )
    cov["conf_cov_pct"] = (100 * cov["conf_valid"] / cov["n"]).round(2)
    cov["height_cov_pct"] = (100 * cov["height_valid"] / cov["n"]).round(2)
    cov.to_csv(os.path.join(OUT, "coverage_by_area.csv"))

    # -------------------------------------- within-tile Spearman(area, conf)
    rows = []
    for (reg, fid), g in v.groupby(["region", "file_id"]):
        if len(g) >= 100:
            rows.append({"region": reg, "file_id": fid, "n_conf": len(g),
                         "rho_log_area_conf": round(spearman(np.log(g["area_m2"]), g["confidence"]), 4),
                         "rho_verts_conf": round(spearman(g["n_verts"], g["confidence"]), 4),
                         "conf_mean": round(float(g["confidence"].mean()), 4)})
    wt = pd.DataFrame(rows)
    wt.to_csv(os.path.join(OUT, "conf_within_tile.csv"), index=False)
    findings["tiles_with_conf_ge100"] = int(len(wt))
    findings["within_tile_rho_area_median"] = float(wt["rho_log_area_conf"].median())
    findings["within_tile_rho_area_pct_negative"] = float((wt["rho_log_area_conf"] < 0).mean())
    findings["within_tile_rho_verts_median"] = float(wt["rho_verts_conf"].median())
    print("within-tile rho(area,conf): median", findings["within_tile_rho_area_median"],
          "%negative", round(100 * findings["within_tile_rho_area_pct_negative"], 1))

    # ------------------------------------------------------ tile stats + z
    ts = fs.copy()
    ts["conf_mean_valid"] = fs["conf_mean_valid"]
    conf_tiles = ts[ts["conf_valid"] > 100]
    mu, sd = conf_tiles["conf_mean_valid"].mean(), conf_tiles["conf_mean_valid"].std()
    ts["conf_z"] = (ts["conf_mean_valid"] - mu) / sd
    ts["log_density"] = np.log10(ts["density_per_km2"].clip(lower=0.01))
    dmu, dsd = ts["log_density"].mean(), ts["log_density"].std()
    ts["density_z"] = (ts["log_density"] - dmu) / dsd
    ts.to_csv(os.path.join(OUT, "tile_stats.csv"), index=False)
    findings["n_tiles_conf_ge100"] = int(len(conf_tiles))
    findings["tile_conf_mean_of_means"] = round(float(mu), 4)
    findings["tile_conf_sd_of_means"] = round(float(sd), 4)
    findings["tiles_conf_z_below_minus3"] = int((ts["conf_z"] < -3).sum())
    findings["tiles_conf_z_above_3"] = int((ts["conf_z"] > 3).sum())
    findings["tiles_density_z_above_3"] = int((ts["density_z"] > 3).sum())
    anom = ts[(ts["conf_z"].abs() > 3) | (ts["density_z"] > 3) |
              (ts["conf_valid_pct"].between(0.1, 99.9))][
        ["region", "manifest_qk", "n_records", "density_per_km2", "conf_valid_pct",
         "conf_mean_valid", "conf_z", "density_z", "height_valid_pct", "invalid_pct"]]
    anom.to_csv(os.path.join(OUT, "tile_anomalies.csv"), index=False)

    # --------------------------------------------------- spatial 0.5 deg grid
    df["gx"] = np.floor(df["lon"] / 0.5).astype(int)
    df["gy"] = np.floor(df["lat"] / 0.5).astype(int)
    grid = df.groupby(["gx", "gy"]).agg(
        n_sample=("lon", "size"),
        conf_valid=("valid_conf", "sum"),
        conf_sum=("confidence", lambda s: float(s[s >= 0].sum()) if (s >= 0).any() else 0.0),
        area_sum=("area_m2", "sum"),
        height_valid=("valid_height", "sum"),
    ).reset_index()
    grid["conf_mean"] = np.where(grid["conf_valid"] > 0,
                                 grid["conf_sum"] / grid["conf_valid"].clip(lower=1), np.nan)
    grid["conf_cov_pct"] = 100 * grid["conf_valid"] / grid["n_sample"]
    grid.to_csv(os.path.join(OUT, "spatial_grid.csv"), index=False)
    occ = grid[grid["n_sample"] >= 50]
    findings["grid_cells_0p5deg_total"] = int(len(grid))
    findings["grid_cells_0p5deg_with_50plus"] = int(len(occ))
    findings["grid_conf_mean_min"] = float(occ["conf_mean"].min())
    findings["grid_conf_mean_p10"] = float(occ["conf_mean"].quantile(0.1))

    # ---------------------------------------------------- morphology clusters
    sub = df.sample(n=min(400000, len(df)), random_state=SEED)
    feats = np.column_stack([
        np.log10(sub["area_m2"].clip(lower=0.1)),
        sub["compactness"].clip(0, 1),
        np.log10(sub["elongation"].clip(upper=100)),
        np.log10(sub["n_verts"].clip(lower=3)),
    ])
    mu_f, sd_f = feats.mean(axis=0), feats.std(axis=0)
    Z = (feats - mu_f) / sd_f
    C, lab = kmeans(Z, k=6, seed=SEED)
    sub = sub.copy()
    sub["cluster"] = lab
    profiles = []
    for j in range(6):
        m = lab == j
        profiles.append({
            "cluster": j, "n": int(m.sum()),
            "area_median_m2": round(float(sub.loc[m, "area_m2"].median()), 1),
            "compactness_median": round(float(sub.loc[m, "compactness"].median()), 3),
            "elongation_median": round(float(sub.loc[m, "elongation"].median()), 2),
            "verts_median": round(float(sub.loc[m, "n_verts"].median()), 1),
            "conf_cov_pct": round(100 * float(sub.loc[m, "valid_conf"].mean()), 1),
            "height_cov_pct": round(100 * float(sub.loc[m, "valid_height"].mean()), 1),
            "conf_mean": round(float(sub.loc[m & sub["valid_conf"], "confidence"].mean()), 4)
            if (m & sub["valid_conf"]).any() else None,
        })
    prof = pd.DataFrame(profiles)
    prof.to_csv(os.path.join(OUT, "kmeans_clusters.csv"), index=False)
    comp = {}
    for j in range(6):
        vc = sub.loc[sub["cluster"] == j, "region"].value_counts().head(3)
        comp[str(j)] = {str(kk): int(vv) for kk, vv in vc.items()}
    json.dump(comp,
              open(os.path.join(OUT, "cluster_top_regions.json"), "w"), indent=1)
    print(prof.to_string(index=False))

    # ------------------------------------------------------------- heights
    hv = df[df["valid_height"]]
    findings["height_sample_n"] = int(len(hv))
    findings["height_spearman_vs_area"] = spearman(np.log(hv["height"]), np.log(hv["area_m2"])) if len(hv) > 10 else None
    ha = hv.groupby(pd.cut(hv["height"], [0, 3, 5, 8, 12, 40], right=False), observed=True).agg(
        n=("height", "size"),
        area_median=("area_m2", "median"),
        area_mean=("area_m2", "mean"),
    )
    ha.to_csv(os.path.join(OUT, "height_area.csv"))
    findings["height_share_ge8m"] = float((hv["height"] >= 8).mean())

    # --------------------------------------- availability structure (releases)
    findings["file_level_spearman_conf_vs_height_cov"] = round(
        float(spearman(fs["conf_valid_pct"], fs["height_valid_pct"])), 3)
    findings["regions_zero_conf"] = int((fs.groupby("region")["conf_valid"].sum() == 0).sum())
    findings["regions_any_conf"] = int((fs.groupby("region")["conf_valid"].sum() > 0).sum())
    findings["regions_any_height"] = int((fs.groupby("region")["height_pos"].sum() > 0).sum())
    findings["n_regions_total"] = int(fs["region"].nunique())

    json.dump(findings, open(os.path.join(OUT, "findings.json"), "w"), indent=1)
    print(json.dumps(findings, indent=1))


if __name__ == "__main__":
    main()
