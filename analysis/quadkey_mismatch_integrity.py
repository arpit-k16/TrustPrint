"""
analysis/quadkey_mismatch_integrity.py

Permanent pipeline step for integrity classification of quadkey-mismatch rows.

Purpose
-------
Resolve cases where the Microsoft-side partition is empty/corrupt and the
derived quadkey is blank/unresolved, so the pipeline does not silently treat
"MS records == 0" as "there are no buildings here."

This is the permanent home for the Montenegro classification logic that was
first implemented as a one-off patch (analysis/gap3_montenegro.py). The patch
scripts are retained under analysis/archive/gap_fixes/ for audit history only.

Classification produced
-----------------------
empty_ms_not_empty_osm
  The Microsoft partition file for this manifest quadkey is 0 bytes / corrupt,
  but independent evidence (dataset-links.csv Size, and when available a live
  OSM query over the *real* quadkey bbox) shows the area is populated. This is
  a data-source / download / integrity issue, NOT a legitimately empty tile.

What this step does NOT do
---------------------------
- It does NOT fabricate Microsoft buildings.
- It does NOT modify the original Microsoft source data.
- It does NOT inject OSM buildings into the Microsoft-side counts.
- It does NOT change validated matched-pair results.

Inputs
-------
- analysis/quadkey_mismatch_resolution.csv  (current mismatch table)
- dataset-links.csv
- local MS partition files under building_footprints_sampled/
- (optional evidence only) live Overpass endpoint for the real quadkey bbox

Output
------
- analysis/quadkey_mismatch_resolution.csv is rewritten with the same rows and
  the same validated values, plus explicit integrity columns for the affected
  rows.
"""
import csv
import math
import os
import time
from pathlib import Path

import pandas as pd
import requests

OUT = "analysis"
MISMATCH_PATH = os.path.join(OUT, "quadkey_mismatch_resolution.csv")
FILE_STATS_PATH = os.path.join(OUT, "file_stats.csv")
DATASET_LINKS_PATH = "dataset-links.csv"
ROOT = "building_footprints_sampled"

# Endpoint used only for integrity evidence, not for final MS counts.
# See docs/validation_methodology.md for provenance.
OVERPASS_ENDPOINTS = [
    "https://maps.mail.ru/osm/tools/overpass/api/interpreter",
    "https://overpass-api.de/api/interpreter",
]


# ---------------------------------------------------------------- quadkey bbox
def quadkey_bbox(quadkey: str):
    level = len(quadkey)
    tile_x = tile_y = 0
    for i in range(level, 0, -1):
        mask = 1 << (i - 1)
        digit = quadkey[level - i]
        if digit == "1":
            tile_x |= mask
        elif digit == "2":
            tile_y |= mask
        elif digit == "3":
            tile_x |= mask
            tile_y |= mask
        elif digit != "0":
            raise ValueError(f"Invalid QuadKey digit: {digit!r}")
    n = 2 ** level
    lon_min = tile_x / n * 360.0 - 180.0
    lon_max = (tile_x + 1) / n * 360.0 - 180.0
    lat_max = math.degrees(math.atan(math.sinh(math.pi * (1 - 2 * tile_y / n))))
    lat_min = math.degrees(math.atan(math.sinh(math.pi * (1 - 2 * (tile_y + 1) / n))))
    return lon_min, lat_min, lon_max, lat_max


def partition_bytes(region, fname):
    directory = Path(ROOT, region)
    full_path = directory / fname
    if full_path.is_file():
        return full_path.stat().st_size
    if not directory.is_dir():
        return None
    # The historical mismatch export retains a shortened basename.
    candidates = [path for path in directory.glob("*.csv.gz") if path.name.startswith(fname)]
    return candidates[0].stat().st_size if len(candidates) == 1 else None


def dataset_links_size(location, quadkey):
    if not os.path.exists(DATASET_LINKS_PATH):
        return None
    with open(DATASET_LINKS_PATH, newline="", encoding="utf-8-sig") as f:
        for row in csv.DictReader(f):
            if (row.get("Location", "").strip() == location
                    and row.get("QuadKey", "").strip() == quadkey):
                return row.get("Size", "").strip()
    return None


def overpass_building_count(lon_min, lat_min, lon_max, lat_max, endpoint, timeout=90):
    """Evidence-gathering only. Returns (status, element_count, timestamp_osm_base)."""
    bbox = f"{lat_min},{lon_min},{lat_max},{lon_max}"
    query = (
        f"[out:json][timeout:60];\n"
        f"(way[\"building\"]({bbox});relation[\"building\"]({bbox}););out geom;\n"
    ).strip()
    last = None
    for attempt in range(1, 4):
        try:
            r = requests.post(endpoint, data={"data": query}, timeout=timeout)
            if r.status_code == 200:
                data = r.json()
                if not isinstance(data, dict) or not isinstance(data.get("elements"), list) or data.get("remark"):
                    return "incomplete or invalid Overpass payload", None, None
                els = data["elements"]
                ts = data.get("osm3s", {}).get("timestamp_osm_base")
                return "ok", len(els), ts
            last = f"HTTP {r.status_code}"
            if r.status_code in (429, 504, 503):
                time.sleep(10 * attempt)
                continue
            return last, None, None
        except requests.RequestException as e:
            last = str(e)[:120]
            time.sleep(5 * attempt)
    return last or "no_successful_response", None, None


def classify_empty_ms_row(row):
    """Return (status, note, bbox_str) for an empty-MS mismatch row, or None."""
    region = row.get("region", "").strip()
    fname = row.get("fname", "").strip()
    manifest_qk = row.get("manifest_qk", "").strip()
    n = row.get("n", "").strip()

    if not (region and fname and manifest_qk):
        return None
    if n and str(n).strip() != "0":
        return None

    local_bytes = partition_bytes(region, fname)
    dl_size = dataset_links_size(region, manifest_qk)

    local_empty = (local_bytes is None) or (local_bytes == 0)
    local_state = "missing or unresolved" if local_bytes is None else f"empty/corrupt ({local_bytes} bytes)"

    bbox_str = ""
    osm_status = None
    osm_count = None
    osm_ts = None

    if local_empty and manifest_qk:
        try:
            lon_min, lat_min, lon_max, lat_max = quadkey_bbox(manifest_qk)
            bbox_str = f"({lon_min:.6f},{lat_min:.6f},{lon_max:.6f},{lat_max:.6f})"
            # Try endpoints in order; success on any one is enough for evidence.
            for endpoint in OVERPASS_ENDPOINTS:
                status, count, ts = overpass_building_count(
                    lon_min, lat_min, lon_max, lat_max, endpoint
                )
                if status == "ok":
                    osm_status = endpoint
                    osm_count = count
                    osm_ts = ts
                    break
        except ValueError:
            pass  # Invalid QuadKey leaves the OSM evidence indeterminate.

    # Decision logic (mirrors the validated one-shot patch exactly)
    if local_empty and manifest_qk and dl_size and dl_size.lower() not in ("", "0", "0b", "0kb", "0mb"):
        if osm_count is not None and osm_count > 0:
            status = "empty_ms_not_empty_osm"
            note = (
                f"Local MS partition file is {local_state}, "
                f"but dataset-links.csv lists Size={dl_size} for {region}/{manifest_qk}. "
                f"Overpass over the real quadkey bbox ({bbox_str}) returned "
                f"{osm_count} building elements (endpoint={osm_status}, "
                f"osm3s.timestamp_osm_base={osm_ts or 'unavailable'}). "
                "The tile is NOT legitimately empty of buildings. The MS download for "
                "this quadkey failed; this is a data download/extract error, not a "
                "genuine empty tile."
            )
            return status, note, bbox_str

        if osm_count is None:
            status = "empty_ms_not_empty_osm_indeterminate"
            note = (
                f"Local MS partition file is {local_state}, "
                f"and dataset-links.csv lists Size={dl_size} for {region}/{manifest_qk}, "
                f"so the intended file was non-empty. A live OSM query over the real "
                f"quadkey bbox did not return a definitive result in this environment. "
                "Classified as a likely download/extract issue, but the OSM-evidence "
                "branch could not be confirmed here."
            )
            return status, note, bbox_str

    if local_empty and manifest_qk:
        status = "empty_ms_unresolved"
        note = (
            f"Local MS partition file is {local_state} for "
            f"{region}/{manifest_qk}. No independent evidence available in this run to "
            "distinguish a legitimately empty tile from a download/extract error."
        )
        return status, note, bbox_str

    return None


def run():
    if not os.path.exists(MISMATCH_PATH):
        print(f"{MISMATCH_PATH} not found; nothing to reconcile.")
        return

    pdf = pd.read_csv(MISMATCH_PATH, dtype=str, keep_default_na=False)
    rows = pdf.to_dict("records")
    fieldnames = list(pdf.columns)
    with open(FILE_STATS_PATH, newline="", encoding="utf-8-sig") as source:
        inventory = list(csv.DictReader(source))

    extra_cols = [
        "manifest_empty_ms_status",
        "manifest_empty_ms_note",
        "manifest_empty_ms_bbox",
        "manifest_empty_ms_source",
    ]
    for c in extra_cols:
        if c not in fieldnames:
            fieldnames.append(c)

    n_classified = 0
    for row in rows:
        if row["n"] not in ("", "0"):
            continue
        candidates = [item for item in inventory if item["region"] == row["region"]
                      and item["fname"].startswith(row["fname"])]
        if len(candidates) != 1:
            continue
        partition = candidates[0]
        res = classify_empty_ms_row({
            **row, "fname": partition["fname"], "manifest_qk": partition["manifest_qk"],
        })
        if res is None:
            continue
        status, note, bbox_str = res
        row["manifest_empty_ms_status"] = status
        row["manifest_empty_ms_note"] = note
        row["manifest_empty_ms_bbox"] = bbox_str
        row["manifest_empty_ms_source"] = "quadkey_mismatch_integrity.py"
        n_classified += 1

    with open(MISMATCH_PATH, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fieldnames)
        w.writeheader()
        w.writerows(rows)

    print("quadkey_mismatch_integrity.py finished.")
    print(f"rows examined: {len(rows)}")
    print(f"rows classified: {n_classified}")
    print(f"columns now: {len(fieldnames)}")


if __name__ == "__main__":
    run()
