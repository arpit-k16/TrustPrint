import csv
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
ANALYSIS = ROOT / "analysis"

TABLES = (
    ("file_stats", ("file_id",), ("region", "manifest_qk", "qk_mode", "n_malformed", "n_invalid"), 989),
    ("file_stats_enriched", ("file_id",), ("conf_valid_pct", "height_valid_pct", "n_records"), 989),
    ("tile_stats", ("file_id",), ("conf_z", "log_density", "density_z"), 989),
    ("tile_anomalies", ("region", "manifest_qk"), ("conf_z", "density_z", "conf_valid_pct"), 131),
    ("quadkey_mismatch_resolution", ("region", "fname"), ("manifest_qk", "derived_qk",
                                                         "manifest_empty_ms_status"), 41),
    ("shared_quadkey_tiles", ("qk",), ("regions", "extent_overlap", "total_records"), 46),
    ("osm_window_selection", ("window_id",), ("file_id", "lon0", "lat0", "lon1", "lat1"), 19),
    ("osm_fetch_log", ("window_id",), ("endpoint", "query", "retrieved_at_utc", "osm_timestamp_base"), 19),
    ("osm_validation_summary", ("window_id",), ("coverage_ratio", "osm_coverage_ok",
                                               "osm_agreement_pct_of_ms", "osm_agreement_pct_of_osm"), 19),
    ("osm_quality_profile", ("window_id",), ("ways_raw", "relations_raw", "osm_polygons"), 19),
    ("osm_sensitivity", ("window_id", "dist_m", "area_ratio_filter"),
     ("matched", "matched_with_area_ratio", "iou_mean_all_matches"), 162),
    ("conf_by_area", ("area_bucket",), ("n", "conf_mean", "conf_median", "conf_p10"), 7),
    ("coverage_by_area", ("area_bucket_all",), ("n", "conf_valid", "height_valid"), 7),
    ("conf_within_tile", ("region", "file_id"), ("n_conf", "rho_log_area_conf", "rho_verts_conf"), 139),
    ("spatial_grid", ("gx", "gy"), ("n_sample", "conf_valid", "height_valid"), 2589),
    ("kmeans_clusters", ("cluster",), ("n", "area_median_m2", "compactness_median"), 6),
    ("height_area", ("height",), ("n", "area_median", "area_mean"), 5),
)


def rows(table):
    with (ANALYSIS / f"{table}.csv").open(newline="", encoding="utf-8-sig") as source:
        return list(csv.DictReader(source))


@pytest.mark.parametrize(("table", "key", "required", "size"), TABLES)
def test_published_schema_and_grain(table, key, required, size):
    data = rows(table)
    assert len(data) == size
    assert set(key + required) <= data[0].keys()
    assert all(None not in row and None not in row.values() for row in data)
    keys = {tuple(row[field] for field in key) for row in data}
    assert len(keys) == len(data)
    assert all(all(parts) for parts in keys)


def test_global_totals_reconcile_with_partition_inventory():
    summary = json.loads((ANALYSIS / "global_summary.json").read_text(encoding="utf-8"))
    duplicates = json.loads((ANALYSIS / "duplicate_summary.json").read_text(encoding="utf-8"))
    files = rows("file_stats")
    enriched = rows("file_stats_enriched")
    total = sum(int(row["n_records"]) for row in files)

    assert total == summary["n_records"] == duplicates["records_with_hash"] == 50_396_642
    assert len(files) == summary["n_files"] == 989
    assert len({row["region"] for row in files}) == summary["n_regions"] == 225
    assert sum(int(row["n_malformed"]) for row in files) == summary["n_malformed"] == 0
    assert sum(int(row["n_invalid"]) for row in files) == summary["validity"]["invalid"] == 575
    assert sum(int(row["conf_valid"]) for row in enriched) == 8_513_090
    assert sum(int(row["height_pos"]) for row in enriched) == summary["height"]["positive"] == 3_719_414
    assert duplicates["exact_geom_dup_groups"] == 0
    assert duplicates["centroid_dup_groups"] == 607
    for field in ("gz_bytes", "raw_bytes"):
        assert sum(int(row[field]) for row in files) == summary[f"{field}_total"]


def test_manifest_mismatches_and_shared_quadkeys():
    findings = rows("quadkey_mismatch_resolution")
    files = rows("file_stats")
    expected = [r for r in files if r["manifest_qk"] != r["qk_mode"]]
    assert len(findings) == len(expected)
    for row in findings:
        candidates = [r for r in expected if r["region"] == row["region"]
                      and r["fname"].startswith(row["fname"])]
        assert len(candidates) == 1
        assert int(candidates[0]["manifest_qk"]) == int(row["manifest_qk"])
    assert sum(r["resolved_matches_manifest"] == "True" for r in findings) == 31
    assert sum(r["manifest_ambiguous"] == "True" for r in findings) == 9
    assert sum(r["manifest_empty_ms_status"] == "empty_ms_not_empty_osm" for r in findings) == 1
    regions = {}
    for row in files:
        regions.setdefault(row["manifest_qk"], set()).add(row["region"])
    assert {key for key, labels in regions.items() if len(labels) > 1} == {
        row["qk"] for row in rows("shared_quadkey_tiles")
    }


def test_window_counts_and_comparable_sensitivity():
    windows = rows("osm_validation_summary")
    ok = [row for row in windows if row["status"] == "ok"]
    comparable = [r for r in ok if 0.5 <= float(r["coverage_ratio"]) <= 2]
    sparse = [r for r in ok if float(r["coverage_ratio"]) < 0.5]
    expected_windows = {r["window_id"] for r in rows("osm_window_selection")}
    assert {r["window_id"] for r in windows} == expected_windows
    assert {r["window_id"] for r in rows("osm_quality_profile")} == expected_windows
    assert {r["window_id"] for r in rows("osm_fetch_log")} == expected_windows
    assert (len(windows), len(ok), len(comparable), len(sparse)) == (19, 18, 7, 11)
    assert sum(int(float(row["matched"])) for row in ok) == 42_588
    assert tuple(sum(int(float(r[f])) for r in comparable)
                 for f in ("matched", "ms_count", "osm_count")) == (41_613, 61_125, 65_211)

    for row in windows:
        assert float(row["coverage_ratio"]) == pytest.approx(int(row["osm_count"]) / int(row["ms_count"]))
        if row["status"] == "empty_side":
            assert row["osm_agreement_pct_of_osm"] == ""
            assert row["matched"] == ""

    keys = {row["window_id"] for row in comparable}
    sensitivity = [
        row for row in rows("osm_sensitivity")
        if row["window_id"] in keys and row["area_ratio_filter"] == "loose_0.5_2.0"
    ]
    for distance, expected in [(3, (34_708, 33_293)), (5, (41_613, 38_141)), (10, (47_109, 41_004))]:
        selected = [row for row in sensitivity if float(row["dist_m"]) == distance]
        assert len(selected) == len(keys)
        assert tuple(sum(int(row[f]) for row in selected)
                     for f in ("matched", "matched_with_area_ratio")) == expected


def test_sample_findings_reconcile_with_tables():
    findings = json.loads((ANALYSIS / "findings.json").read_text(encoding="utf-8"))
    coverage = rows("coverage_by_area")
    assert sum(int(r["n"]) for r in coverage) == 5_040_098
    assert sum(int(r["conf_valid"]) for r in coverage) == findings["sample_valid_conf_rows"]
    assert sum(int(r["height_valid"]) for r in coverage) == findings["height_sample_n"]
    assert len(rows("conf_within_tile")) == findings["tiles_with_conf_ge100"]
    assert len(rows("spatial_grid")) == findings["grid_cells_0p5deg_total"]
