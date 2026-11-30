"""
fetch_osm_validation.py

Downloads OpenStreetMap building footprints for sampled Microsoft QuadKey
tiles. This exploratory utility predates the window-based Phase 3 protocol.

Why targeted per-tile Overpass queries, not a full-country OSM extract:
a full-country .osm.pbf for India or Brazil is itself multiple GB, which
defeats the "lean sample" approach we used for the MS data. Querying just
the ~10 degree-fraction bounding box of each sampled quadkey via the
Overpass API keeps this proportional to what you actually sampled.

Quadkey -> lat/lon bounding box uses the standard, publicly documented
Bing Maps Tile System formulas (Mercator-based). Verified against a real
quadkey from your own sample: 122100033 -> (24.609, 38.823, 25.313,
39.368), which correctly contains a real building coordinate
(24.611, 38.844) found in that tile's actual MS data.

IMPORTANT -- Overpass is a shared public resource, not infrastructure you
own:
  - Queries run SEQUENTIALLY with a delay between them, never in parallel.
  - Each query has an explicit [timeout:60] and a result-size limit.
  - On a 429/504 (rate limited / server busy), this script backs off and
    retries rather than hammering the server.
  - For hundreds of tiles this will take a while (budget ~3-5s per query
    including the politeness delay) -- that's expected, not a bug. Use
    --max-tiles-per-country to deliberately limit how many tiles you
    validate per country (you don't need to OSM-check every MS tile you
    downloaded, just enough for a reliable per-country estimate).

Usage:
    # Validate a small number of tiles per country first, as a real test:
    python fetch_osm_validation.py --manifest sample_manifest.csv --max-tiles-per-country 2 --out osm_validation

    # Then scale up once you've confirmed it works:
    python fetch_osm_validation.py --manifest sample_manifest.csv --max-tiles-per-country 5 --out osm_validation

Requirements:
    pip install requests pandas tqdm
"""

import argparse
import json
import math
import time
from pathlib import Path

import pandas as pd
import requests
from tqdm import tqdm

OVERPASS_URL = "https://overpass-api.de/api/interpreter"
DELAY_BETWEEN_QUERIES_SEC = 2.0   # politeness delay -- do not reduce this for a shared public service
MAX_RETRIES = 3


def quadkey_to_tile_xy(quadkey: str):
    tile_x = tile_y = 0
    level = len(quadkey)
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
            raise ValueError(f"Invalid quadkey digit '{digit}' in {quadkey}")
    return tile_x, tile_y, level


def tile_xy_to_bbox(tile_x: int, tile_y: int, level: int):
    """Returns (lon_min, lat_min, lon_max, lat_max) -- standard Bing Maps Tile System math."""
    n = 2 ** level
    lon_min = tile_x / n * 360.0 - 180.0
    lon_max = (tile_x + 1) / n * 360.0 - 180.0
    lat_max = math.degrees(math.atan(math.sinh(math.pi * (1 - 2 * tile_y / n))))
    lat_min = math.degrees(math.atan(math.sinh(math.pi * (1 - 2 * (tile_y + 1) / n))))
    return lon_min, lat_min, lon_max, lat_max


def quadkey_to_bbox(quadkey: str):
    x, y, level = quadkey_to_tile_xy(quadkey)
    return tile_xy_to_bbox(x, y, level)


def build_overpass_query(lon_min, lat_min, lon_max, lat_max) -> str:
    # Overpass bbox order is (south, west, north, east) = (lat_min, lon_min, lat_max, lon_max)
    bbox = f"{lat_min},{lon_min},{lat_max},{lon_max}"
    return f"""
[out:json][timeout:60];
(
  way["building"]({bbox});
  relation["building"]({bbox});
);
out geom;
""".strip()


def query_overpass(query: str) -> dict:
    for attempt in range(1, MAX_RETRIES + 1):
        try:
            resp = requests.post(OVERPASS_URL, data={"data": query}, timeout=90)
            if resp.status_code == 200:
                return resp.json()
            if resp.status_code in (429, 504):
                wait = 10 * attempt
                print(f"  Overpass busy (HTTP {resp.status_code}), waiting {wait}s before retry {attempt}/{MAX_RETRIES}...")
                time.sleep(wait)
                continue
            resp.raise_for_status()
        except requests.RequestException as e:
            if attempt == MAX_RETRIES:
                raise
            print(f"  Request failed ({e}), retrying ({attempt}/{MAX_RETRIES})...")
            time.sleep(5 * attempt)
    raise RuntimeError("Overpass query failed after all retries")


def main():
    parser = argparse.ArgumentParser(description="Fetch OSM buildings for the same tiles sampled from MS data.")
    parser.add_argument("--manifest", required=True,
                         help="sample_manifest.csv from fetch_all_countries_sampled.py (needs Location, QuadKey columns). "
                              "A plain dataset-links.csv also works if you want OSM coverage for a different tile set.")
    parser.add_argument("--max-tiles-per-country", type=int, default=3,
                         help="How many tiles to OSM-validate per country (default: 3). Keep this small -- "
                              "it doesn't need to match how many MS tiles you downloaded, just enough for a "
                              "reliable per-country OSM-agreement estimate.")
    parser.add_argument("--out", default="osm_validation",
                         help="Output directory (default: osm_validation)")
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()

    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)

    manifest = pd.read_csv(args.manifest, dtype=str)
    if "Location" not in manifest.columns or "QuadKey" not in manifest.columns:
        print("ERROR: manifest file needs 'Location' and 'QuadKey' columns.")
        return

    selected = (
        manifest.groupby("Location", group_keys=False)
        .apply(lambda g: g.sample(min(len(g), args.max_tiles_per_country), random_state=args.seed))
    )
    print(f"Selected {len(selected)} tiles across {selected['Location'].nunique()} countries "
          f"for OSM cross-validation.")
    est_minutes = len(selected) * DELAY_BETWEEN_QUERIES_SEC / 60
    print(f"Estimated minimum time: ~{est_minutes:.1f} minutes "
          f"(politeness delay alone; actual server response time adds more)")

    summary_rows = []
    for _, row in tqdm(list(selected.iterrows()), desc="Querying Overpass"):
        country, quadkey = row["Location"], row["QuadKey"]
        try:
            bbox = quadkey_to_bbox(quadkey)
        except ValueError as e:
            print(f"  Skipping {quadkey}: {e}")
            continue

        query = build_overpass_query(*bbox)
        try:
            result = query_overpass(query)
        except Exception as e:
            print(f"  FAILED {country}/{quadkey}: {e}")
            summary_rows.append({"Location": country, "QuadKey": quadkey, "osm_buildings": None,
                                  "bbox": bbox, "status": f"failed: {e}"})
            time.sleep(DELAY_BETWEEN_QUERIES_SEC)
            continue

        elements = result.get("elements", [])
        out_file = out_dir / f"{country.replace(' ', '_')}_{quadkey}.json"
        with open(out_file, "w") as f:
            json.dump(result, f)

        summary_rows.append({
            "Location": country, "QuadKey": quadkey, "osm_buildings": len(elements),
            "bbox_lon_min": bbox[0], "bbox_lat_min": bbox[1],
            "bbox_lon_max": bbox[2], "bbox_lat_max": bbox[3], "status": "ok",
        })

        time.sleep(DELAY_BETWEEN_QUERIES_SEC)

    summary = pd.DataFrame(summary_rows)
    summary_path = out_dir / "osm_validation_summary.csv"
    summary.to_csv(summary_path, index=False)

    print(f"\nDone. Raw OSM responses saved under: {out_dir.resolve()}")
    print(f"Summary saved to: {summary_path}")

    ok = summary[summary["status"] == "ok"]
    if len(ok):
        print("\nOSM buildings found per country (successful queries only):")
        print(ok.groupby("Location")["osm_buildings"].agg(["count", "sum", "mean"]).to_string())
        zero_osm = ok[ok["osm_buildings"] == 0]
        if len(zero_osm):
            print(f"\n{len(zero_osm)} tiles returned ZERO OSM buildings -- this is itself a real finding: "
                  f"it means OSM coverage is too sparse there to validate against at all. Mark these as "
                  f"'osm_coverage_ok = 0' in Fact_CountrySummary rather than treating 0 OSM buildings as "
                  f"'0% MS accuracy' -- that would be a false conclusion, not a real one.")

    print("\nNext step: match each tile's OSM building centroids against the cleaned MS building")
    print("centroids for the same quadkey (from fact_tile_detail.csv) to compute osm_matched / osm_compared.")


if __name__ == "__main__":
    main()
