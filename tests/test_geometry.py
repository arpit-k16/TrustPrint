import math

import pytest

from analysis import phase1_extract as extract
from analysis import phase4_osm_match as match


def test_metric_scale_at_equator():
    longitude, latitude = extract.metric_scales(0)
    assert longitude == pytest.approx(111319.4908)
    assert latitude == pytest.approx(110574.2758)
    assert match.metric_scales(0) == pytest.approx((longitude, latitude))


def test_partition_metrics_and_representative_point(
    tmp_path, monkeypatch, gzip_partition, square_feature
):
    monkeypatch.setattr(extract, "TMP", tmp_path / "intermediates")
    feature = square_feature()
    path = gzip_partition(tmp_path / "synthetic.csv.gz", [feature])
    stats, rows, errors, _, _ = extract.process_file((path, "Synthetic", path.name, 0, "300000000"))
    assert errors == []
    assert stats["gt_Polygon"] == 1
    assert stats["n_invalid"] == 0
    assert stats["n_unclosed"] == 0
    assert stats["qk_mode"] == "122222222"

    sample = rows[0]
    assert sample[5:9] == ("Polygon", 5, 1, 1)
    assert sample[9] == pytest.approx(123.091, abs=0.001)
    assert sample[10] == pytest.approx(44.379, abs=0.001)
    assert sample[11] == pytest.approx(math.pi / 4, abs=0.001)
    assert sample[12] > 1
    assert sample[13:15] == (0.00004, 0.00004)


def test_self_intersection_is_counted(tmp_path, monkeypatch, gzip_partition, square_feature):
    monkeypatch.setattr(extract, "TMP", tmp_path)
    geometry = {
        "type": "Polygon",
        "coordinates": [[[0, 0], [0.0001, 0.0001], [0.0001, 0], [0, 0.0001], [0, 0]]],
    }
    path = gzip_partition(tmp_path / "bowtie.csv.gz", [square_feature(geometry=geometry)])
    stats, _, _, _, _ = extract.process_file((path, "Synthetic", path.name, 1, "122222222"))
    assert stats["n_invalid"] == 1
    assert stats["n_zero_area"] == 1
