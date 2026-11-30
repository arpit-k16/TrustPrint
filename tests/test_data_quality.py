import json
import math

import numpy as np
import pandas as pd
import pytest

from analysis import phase1_extract as extract
from analysis import phase2_merge as merge
from analysis.phase5_analysis import spearman
from scripts.verify_snapshot import verify_snapshot


def test_malformed_records_sentinels_and_sampling(
    tmp_path, monkeypatch, gzip_partition, square_feature
):
    monkeypatch.setattr(extract, "TMP", tmp_path)
    inputs = [
        square_feature(-1, -1),
        "{bad json",
        "[]",
        square_feature(0, 0),
        square_feature(1.5, -2),
        square_feature(None, None),
        square_feature("invalid", "invalid"),
        square_feature(-0.3, 0),
        square_feature(1, 4),
        square_feature(0.5, 3),
        square_feature(0.7, 2),
    ]
    path = gzip_partition(tmp_path / "synthetic.csv.gz", inputs)
    stats, sampled, errors, _, _ = extract.process_file((path, "Synthetic", path.name, 2, "122222222"))

    assert stats["n_records"] == 11
    assert stats["n_malformed"] == 2
    assert [entry["reason"] for entry in errors[:2]] == ["json", "json"]
    assert [stats[f"conf_{key}"] for key in ("neg1", "zero", "gt1", "missing", "neg_other", "in01")] == [
        1, 1, 1, 2, 1, 3,
    ]
    assert [stats[f"height_{key}"] for key in ("neg1", "zero", "neg_other", "missing", "pos")] == [
        1, 2, 1, 2, 3,
    ]
    assert [(row[3], row[4]) for row in sampled] == [(-1, -1), (2, 0.7)]


def test_partition_hashes_distinguish_exact_from_point_only_duplicates(
    tmp_path, monkeypatch, gzip_partition, square_feature
):
    monkeypatch.setattr(extract, "TMP", tmp_path)
    first = square_feature()
    ring = first["geometry"]["coordinates"][0]
    reversed_ring = {"type": "Polygon", "coordinates": [list(reversed(ring))]}
    path = gzip_partition(
        tmp_path / "synthetic.csv.gz", [first, first, square_feature(geometry=reversed_ring)]
    )
    extract.process_file((path, "Synthetic", path.name, 3, "122222222"))
    geometry_hashes = np.load(tmp_path / "f0003.geom.npy")
    point_hashes = np.load(tmp_path / "f0003.cen.npy")
    assert geometry_hashes[0] == geometry_hashes[1] != geometry_hashes[2]
    assert len(set(point_hashes)) == 1


def test_merge_preserves_key_text_and_counts_all_duplicate_group_members(
    tmp_path, monkeypatch, gzip_partition, square_feature
):
    monkeypatch.chdir(tmp_path)
    scratch = tmp_path / "analysis" / "tmp"
    monkeypatch.setattr(extract, "TMP", scratch)
    stats = []
    for file_id, location in ((0, "Synthetic-A"), (1001, "Synthetic-B")):
        geometry = {
            "type": "Polygon",
            "coordinates": [[[-95, 44], [-94.9999, 44], [-94.9999, 44.0001],
                             [-95, 44.0001], [-95, 44]]],
        }
        feature = square_feature(confidence=0, height=-1, geometry=geometry)
        path = gzip_partition(tmp_path / location / "synthetic.csv.gz", [feature])
        quadkey = extract.quadkey_of(-95, 44)
        file_stats, sample, _, _, _ = extract.process_file(
            (path, location, path.name, file_id, quadkey)
        )
        stats.append(file_stats)
        pd.DataFrame({"file_id": [sample[0][2]]}).to_parquet(
            scratch / f"samp{file_id:04d}.parquet", index=False
        )
    pd.DataFrame(stats).to_csv("analysis/file_stats.csv", index=False)
    merge.main()

    global_summary = json.loads((tmp_path / "analysis/global_summary.json").read_text())
    duplicates = json.loads((tmp_path / "analysis/duplicate_summary.json").read_text())
    enriched = pd.read_csv("analysis/file_stats_enriched.csv", dtype={"manifest_qk": str})
    assert global_summary["manifest_vs_derived_quadkey"] == {"files_comparable": 2, "files_agreeing": 2}
    assert global_summary["height"]["mean"] is None
    assert global_summary["confidence"]["valid_pct"] == 100
    assert list(enriched["manifest_qk"]) == [quadkey, quadkey]
    assert duplicates["records_in_dup_groups"] == 2
    assert duplicates["extra_duplicate_records"] == 1
    assert duplicates["cross_region_dup_pairs"] == 1


def test_rank_correlation_drops_missing_values():
    assert spearman(list(range(10)) + [None], list(reversed(range(10))) + [10]) == pytest.approx(-1)
    assert math.isnan(spearman(list(range(9)), list(range(9))))


def test_snapshot_verifier_compares_inventory_and_sizes(tmp_path):
    stats = tmp_path / "inventory.csv"
    stats.write_text(
        "region,fname,gz_bytes\nSynthetic,zero.csv.gz,0\nSynthetic,changed.csv.gz,2\n"
        "Synthetic,missing.csv.gz,3\n",
        encoding="utf-8",
    )
    root = tmp_path / "partitions"
    region = root / "Synthetic"
    region.mkdir(parents=True)
    (region / "zero.csv.gz").touch()
    (region / "changed.csv.gz").write_bytes(b"a")
    (region / "new.csv.gz").touch()
    count, issues = verify_snapshot(root, stats)
    assert count == 3
    assert issues == [
        "missing: Synthetic/missing.csv.gz",
        "additional: Synthetic/new.csv.gz",
        "size differs: Synthetic/changed.csv.gz (1 vs 2 bytes)",
    ]
