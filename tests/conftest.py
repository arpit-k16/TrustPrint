import gzip
import json

import pytest


@pytest.fixture
def gzip_partition():
    """Write synthetic GeoJSON Lines to a test-only gzip partition."""
    def write(path, rows):
        path.parent.mkdir(parents=True, exist_ok=True)
        with gzip.open(path, "wt", encoding="utf-8") as stream:
            for row in rows:
                stream.write((row if isinstance(row, str) else json.dumps(row)) + "\n")
        return path

    return write


@pytest.fixture
def square_feature():
    """Build a synthetic square near the equator unless coordinates are supplied."""
    def make(confidence=0.9, height=4.0, geometry=None):
        ring = [[0, 0], [0.0001, 0], [0.0001, 0.0001], [0, 0.0001], [0, 0]]
        return {
            "type": "Feature",
            "properties": {"confidence": confidence, "height": height},
            "geometry": geometry if geometry is not None else {
                "type": "Polygon",
                "coordinates": [ring],
            },
        }

    return make
