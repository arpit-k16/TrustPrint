import json
import sys

import pytest
from shapely.geometry import box

from analysis import phase3_osm_fetch as fetch
from analysis import phase4_osm_match as match


def test_iou_and_centroid_distance():
    ms = [box(0, 0, 2, 2)]
    osm = [box(1, 0, 3, 2)]
    pairs, candidates, ambiguous = match.match_window(ms, osm, dist=1)
    assert (candidates, ambiguous) == (1, 0)
    assert pairs[0]["iou"] == pytest.approx(1 / 3)
    assert pairs[0]["cent_dist_m"] == pytest.approx(1)
    assert pairs[0]["area_ratio"] == pytest.approx(1)
    assert match.match_window(ms, osm, dist=0.9) == ([], 0, 0)


def test_matching_assigns_each_object_at_most_once_in_iou_order():
    ms = [box(0, 0, 2, 2), box(1, 0, 3, 2)]
    osm = [box(1, 0, 3, 2), box(0, 0, 2, 2)]
    pairs, candidates, ambiguous = match.match_window(ms, osm, dist=2)
    assert (candidates, ambiguous) == (4, 2)
    assert {(pair["ms_i"], pair["osm_i"], pair["iou"]) for pair in pairs} == {(0, 1, 1), (1, 0, 1)}


def test_primary_matching_keeps_a_nearby_zero_overlap_pair():
    pairs, _, _ = match.match_window([box(0, 0, 1, 1)], [box(2, 0, 3, 1)], dist=5)
    assert pairs[0]["iou"] == 0


def test_outer_way_assembly_reverses_a_segment():
    first = [(0, 0), (1, 0), (1, 1)]
    second = [(0, 0), (0, 1), (1, 1)]
    assert match.assemble_outer_ways([first, second]) == [
        (0, 0), (1, 0), (1, 1), (0, 1), (0, 0),
    ]
    assert match.assemble_outer_ways([first]) is None


@pytest.fixture
def window():
    return {"region": "Synthetic", "quadkey": "122222222", "window_id": "synthetic",
            "lon0": 0, "lat0": 0, "lon1": 0.05, "lat1": 0.05}


def test_incomplete_overpass_payload_is_not_cached(tmp_path, monkeypatch, window):
    class PartialResponse:
        def json(self):
            return {"elements": [], "remark": "runtime error"}

    monkeypatch.setattr(fetch, "OSM_DIR", tmp_path)
    monkeypatch.setattr(fetch, "overpass", lambda _: PartialResponse())
    result = fetch.fetch_window(window)
    assert result["status"].startswith("failed:")
    assert list(tmp_path.iterdir()) == []


def test_missing_cached_payload_is_fetched_again(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "analysis").mkdir()
    (tmp_path / "analysis/osm_window_selection.csv").write_text(
        "window_id,quadkey\nsynthetic,012\n", encoding="utf-8"
    )
    (tmp_path / "analysis/osm_fetch_log.csv").write_text(
        "window_id,status\nsynthetic,ok\n", encoding="utf-8"
    )
    monkeypatch.setattr(sys, "argv", ["phase3_osm_fetch.py", "--skip-select"])
    monkeypatch.setattr(fetch, "DELAY", 0)
    seen = []

    def fetch_synthetic(row):
        seen.append(row["quadkey"])
        return {"window_id": row["window_id"], "status": "ok"}

    monkeypatch.setattr(fetch, "fetch_window", fetch_synthetic)
    fetch.main()
    assert seen == ["012"]


def test_missing_osm_response_distinguished_from_empty_response(tmp_path, monkeypatch):
    monkeypatch.setattr(match, "RAW", tmp_path)
    assert match.load_osm_window("synthetic", 0, 0, 0.05, 0.05) == (None, {})
    (tmp_path / "synthetic.json").write_text(json.dumps({"elements": []}), encoding="utf-8")
    polygons, statistics = match.load_osm_window("synthetic", 0, 0, 0.05, 0.05)
    assert polygons == []
    assert statistics["osm_polygons"] == 0
