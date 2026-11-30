"""
fetch_building_footprints.py

Downloads Microsoft's Global ML Building Footprints link table, filters it to
a chosen list of countries, and downloads just those partition files.

Why this exists: the full dataset is ~1.4B buildings / 100+ GB across 19,000+
country-quadkey partitions. This script lets you pull a deliberate, defensible
sample instead of trying to grab everything.

Usage:
    python scripts/fetch_building_footprints.py --countries Japan Brazil Norway Nigeria "United States"

Requirements:
    pip install requests pandas tqdm
"""

import argparse
import sys
from pathlib import Path

import pandas as pd
import requests
from tqdm import tqdm

# Current link table URL as of the README (2026-08-13 refresh).
# If this 404s, check the README changelog at
# https://github.com/microsoft/GlobalMLBuildingFootprints for the latest URL —
# Microsoft has moved this file's location more than once.
DATASET_LINKS_URL = "https://bfppub.blob.core.windows.net/$web/2026-08-13/dataset-links.csv"


def download_file(url: str, dest: Path, chunk_size: int = 1 << 20) -> None:
    """Stream a file to disk with a progress bar, skipping if already present."""
    if dest.exists():
        print(f"  already have {dest.name}, skipping")
        return
    dest.parent.mkdir(parents=True, exist_ok=True)
    with requests.get(url, stream=True, timeout=60) as r:
        r.raise_for_status()
        total = int(r.headers.get("content-length", 0))
        with open(dest, "wb") as f, tqdm(
            total=total, unit="B", unit_scale=True, desc=dest.name, leave=False
        ) as bar:
            for chunk in r.iter_content(chunk_size=chunk_size):
                f.write(chunk)
                bar.update(len(chunk))


def main():
    parser = argparse.ArgumentParser(description="Fetch building footprint partitions for selected countries.")
    parser.add_argument(
        "--countries",
        nargs="+",
        required=True,
        help='One or more country names exactly as they appear in the link table, e.g. --countries Japan "United States" Brazil',
    )
    parser.add_argument(
        "--out",
        default="./building_footprints_data",
        help="Output directory (default: ./building_footprints_data)",
    )
    parser.add_argument(
        "--max-per-country",
        type=int,
        default=None,
        help="Optional cap on number of quadkey partitions to download per country (useful for a quick first pass).",
    )
    parser.add_argument(
        "--list-only",
        action="store_true",
        help="Only print matching rows and counts — don't download anything.",
    )
    args = parser.parse_args()

    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    links_path = out_dir / "dataset-links.csv"

    print(f"Fetching link table from:\n  {DATASET_LINKS_URL}")
    try:
        download_file(DATASET_LINKS_URL, links_path)
    except requests.HTTPError as e:
        print(f"\nERROR: could not download the link table ({e}).")
        print("The URL may have moved — check the README changelog at")
        print("https://github.com/microsoft/GlobalMLBuildingFootprints for the current dataset-links.csv URL")
        print("and update DATASET_LINKS_URL at the top of this script.")
        sys.exit(1)

    df = pd.read_csv(links_path)
    print(f"\nLink table loaded: {len(df):,} total partitions across all countries.")
    print(f"Columns: {list(df.columns)}\n")

    # The link table's country column has historically been named "Location";
    # fall back gracefully if Microsoft renames it.
    country_col = "Location" if "Location" in df.columns else df.columns[0]

    matched = df[df[country_col].isin(args.countries)]
    if matched.empty:
        print("No rows matched your country list. Unique values available include:")
        print(sorted(df[country_col].unique())[:40], "...")
        sys.exit(1)

    print("Matched partitions per country:")
    print(matched[country_col].value_counts().to_string())
    print()

    if args.list_only:
        preview_path = out_dir / "matched_partitions_preview.csv"
        matched.to_csv(preview_path, index=False)
        print(f"Saved matched rows to {preview_path} (no files downloaded — --list-only was set).")
        return

    url_col = "Url" if "Url" in df.columns else [c for c in df.columns if "url" in c.lower()][0]

    for country in args.countries:
        subset = matched[matched[country_col] == country]
        if args.max_per_country:
            subset = subset.head(args.max_per_country)
        print(f"\nDownloading {len(subset)} partition(s) for {country}...")
        country_dir = out_dir / country.replace(" ", "_")
        for _, row in tqdm(list(subset.iterrows()), desc=country):
            url = row[url_col]
            fname = url.split("/")[-1]
            download_file(url, country_dir / fname)

    print(f"\nDone. Files saved under: {out_dir.resolve()}")
    print("Next step: use scripts/make-gis-friendly.py from the GlobalMLBuildingFootprints repo")
    print("to decompress/convert these .csv.gz (line-delimited GeoJSON) files for further processing.")


if __name__ == "__main__":
    main()
