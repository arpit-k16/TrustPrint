import pytest

from analysis.phase1_extract import quadkey_of
from analysis.phase3_osm_fetch import quadkey_bbox
from analysis import quadkey_mismatch_integrity as integrity


@pytest.mark.parametrize(
    ("longitude", "latitude", "expected"),
    [(-90, 45, "0"), (90, 45, "1"), (-90, -45, "2"), (90, -45, "3")],
)
def test_quadkey_quadrants(longitude, latitude, expected):
    assert quadkey_of(longitude, latitude, level=1) == expected


def test_bbox_roundtrip_retains_leading_zero():
    key = quadkey_of(-95, 44)
    west, south, east, north = quadkey_bbox(key)
    assert key.startswith("0") and len(key) == 9
    assert west < -95 < east and south < 44 < north
    assert (west, south, east, north) == pytest.approx(integrity.quadkey_bbox(key))


def test_empty_partition_annotation_uses_observed_provenance(monkeypatch):
    monkeypatch.setattr(integrity, "partition_bytes", lambda *_: 0)
    monkeypatch.setattr(integrity, "dataset_links_size", lambda *_: "1MB")
    monkeypatch.setattr(integrity, "OVERPASS_ENDPOINTS", ["https://example.invalid/overpass"])
    monkeypatch.setattr(
        integrity, "overpass_building_count", lambda *_: ("ok", 73, "2026-01-01T00:00:00Z")
    )
    row = {"region": "Synthetic", "fname": "synthetic.csv.gz", "manifest_qk": "012", "n": "0"}
    status, note, bounds = integrity.classify_empty_ms_row(row)
    assert status == "empty_ms_not_empty_osm"
    assert "73 building elements" in note
    assert "2026-01-01T00:00:00Z" in note
    assert "https://example.invalid/overpass" in note
    assert bounds.startswith("(")


def test_empty_partition_annotation_leaves_network_failure_indeterminate(monkeypatch):
    monkeypatch.setattr(integrity, "partition_bytes", lambda *_: 0)
    monkeypatch.setattr(integrity, "dataset_links_size", lambda *_: "1MB")
    monkeypatch.setattr(integrity, "overpass_building_count", lambda *_: ("timeout", None, None))
    row = {"region": "Synthetic", "fname": "synthetic.csv.gz", "manifest_qk": "012", "n": "0"}
    assert integrity.classify_empty_ms_row(row)[0] == "empty_ms_not_empty_osm_indeterminate"


def test_partition_size_accepts_only_unambiguous_basename_prefixes(tmp_path, monkeypatch):
    monkeypatch.setattr(integrity, "ROOT", tmp_path)
    region = tmp_path / "Synthetic"
    region.mkdir()
    (region / "partition-first.csv.gz").write_bytes(b"one")
    assert integrity.partition_bytes("Synthetic", "partition") == 3
    (region / "partition-second.csv.gz").write_bytes(b"two")
    assert integrity.partition_bytes("Synthetic", "partition") is None
    assert integrity.partition_bytes("Synthetic", "partition-first.csv.gz") == 3
