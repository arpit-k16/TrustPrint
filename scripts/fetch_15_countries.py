"""
fetch_15_countries.py

Downloads ALL partitions (full country coverage, not capped) for a chosen
15-country sample of Microsoft's Global ML Building Footprints dataset.

Before downloading anything, it does a HEAD request on every matching file
to estimate total size and asks for confirmation — some of these countries
(India, Brazil, Japan, Pakistan) are large enough that "15 countries" can
mean tens of gigabytes, not a quick download.

Usage:
    # 1. See what you'd be downloading, with zero data pulled:
    python fetch_15_countries.py --estimate-only

    # 2. Actually download (asks for confirmation after showing the estimate):
    python fetch_15_countries.py

    # 3. Skip confirmation (e.g. for a scripted/CI run):
    python fetch_15_countries.py --yes

    # 4. Override the default country list:
    python fetch_15_countries.py --countries Japan Mexico Germany

    # 5. Cap partitions per country for a fast first pass:
    python fetch_15_countries.py --max-per-country 5

Requirements:
    pip install requests pandas tqdm

After downloading, convert the .csv.gz (line-delimited GeoJSON) files with
the repo's own scripts/make-gis-friendly.py (from the GlobalMLBuildingFootprints
repo you already have) — this script does NOT do that conversion itself.
"""

import argparse
import sys
from pathlib import Path

import pandas as pd
import requests
from tqdm import tqdm

# This is the stable pointer used in Microsoft's own example notebook
# (examples/example_building_footprints.ipynb) — not a dated snapshot link,
# so it should stay current. If it 404s, check the README changelog at
# https://github.com/microsoft/GlobalMLBuildingFootprints for the latest URL.
DATASET_LINKS_URL = "https://minedbuildings.z5.web.core.windows.net/global-buildings/dataset-links.csv"

# A diverse 15-country sample: spans the documented false-positive-rate range
# (Mexico ~0.1% to Central-Asia-region ~2.2%), multiple imagery sources/regions,
# and includes the largest-volume contributors found in the changelog (India,
# Brazil, Japan, Pakistan, Bangladesh, Ethiopia). Override with --countries.
DEFAULT_COUNTRIES = [
    "Mexico",          # lowest documented FP rate (~0.1%)
    "United States",   # North America, high volume, many updates
    "Japan",           # specific documented FP rate (0.8%), high volume
    "Germany",         # Europe
    "France",          # Europe, high volume
    "Kazakhstan",      # Central Asia (highest documented FP rate, ~2.2%)
    "Dominican Republic",  # Caribbean
    "Saudi Arabia",    # Middle East
    "India",           # South Asia, largest single contributor (~134M+)
    "Bangladesh",      # South Asia, high volume
    "Brazil",          # South America, high volume (~65M+)
    "Nigeria",         # Africa, high volume
    "Ethiopia",        # Africa, high volume
    "Kenya",           # Africa, high volume
    "Egypt",           # Africa
]


def human_size(num_bytes: float) -> str:
    for unit in ["B", "KB", "MB", "GB", "TB"]:
        if num_bytes < 1024:
            return f"{num_bytes:.1f} {unit}"
        num_bytes /= 1024
    return f"{num_bytes:.1f} PB"


def download_file(url: str, dest: Path, chunk_size: int = 1 << 20) -> None:
    if dest.exists():
        return
    dest.parent.mkdir(parents=True, exist_ok=True)
    with requests.get(url, stream=True, timeout=120) as r:
        r.raise_for_status()
        with open(dest, "wb") as f:
            for chunk in r.iter_content(chunk_size=chunk_size):
                f.write(chunk)


def main():
    parser = argparse.ArgumentParser(description="Download all partitions for a chosen country sample.")
    parser.add_argument("--countries", nargs="+", default=DEFAULT_COUNTRIES,
                         help="Country names exactly as they appear in the link table's 'Location' column.")
    parser.add_argument("--out", default="./building_footprints_data",
                         help="Output directory (default: ./building_footprints_data)")
    parser.add_argument("--max-per-country", type=int, default=None,
                         help="Optional cap on partitions per country (skip for full coverage).")
    parser.add_argument("--estimate-only", action="store_true",
                         help="Only download the link table and print a size estimate — no partition data pulled.")
    parser.add_argument("--yes", action="store_true",
                         help="Skip the confirmation prompt after the size estimate.")
    parser.add_argument("--skip-size-check", action="store_true",
                         help="Skip the per-file HEAD request size estimate (faster start, but no size warning).")
    args = parser.parse_args()

    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    links_path = out_dir / "dataset-links.csv"

    print(f"Fetching link table from:\n  {DATASET_LINKS_URL}")
    try:
        download_file(DATASET_LINKS_URL, links_path)
    except requests.HTTPError as e:
        print(f"\nERROR: could not download the link table ({e}).")
        print("The URL may have moved — check the current README at")
        print("https://github.com/microsoft/GlobalMLBuildingFootprints")
        sys.exit(1)

    df = pd.read_csv(links_path, dtype=str)
    print(f"\nLink table loaded: {len(df):,} total partitions.")

    country_col = "Location" if "Location" in df.columns else df.columns[0]
    url_col = "Url" if "Url" in df.columns else [c for c in df.columns if "url" in c.lower()][0]

    matched = df[df[country_col].isin(args.countries)]
    if matched.empty:
        print(f"\nNo rows matched {args.countries}.")
        print("Sample of valid country names in the table:")
        print(sorted(df[country_col].unique())[:40])
        sys.exit(1)

    missing = set(args.countries) - set(matched[country_col].unique())
    if missing:
        print(f"\nWARNING: no partitions found for: {sorted(missing)}")
        print("Check exact spelling against the link table's own names.")

    if args.max_per_country:
        matched = matched.groupby(country_col, group_keys=False).head(args.max_per_country)

    print(f"\nMatched {len(matched):,} partitions across {matched[country_col].nunique()} countries:")
    print(matched[country_col].value_counts().to_string())

    # --- Size estimate before downloading anything ---
    if not args.skip_size_check:
        print("\nEstimating total download size (HEAD request per file, this can take a minute)...")
        total_bytes = 0
        unknown = 0
        for url in tqdm(matched[url_col].tolist(), desc="Checking sizes"):
            try:
                r = requests.head(url, timeout=15, allow_redirects=True)
                size = int(r.headers.get("content-length", 0))
                if size:
                    total_bytes += size
                else:
                    unknown += 1
            except requests.RequestException:
                unknown += 1

        print(f"\nEstimated total size: ~{human_size(total_bytes)}", end="")
        if unknown:
            print(f"  ({unknown} files had no reported size — actual total may be larger)")
        else:
            print()

    if args.estimate_only:
        preview_path = out_dir / "matched_partitions_preview.csv"
        matched.to_csv(preview_path, index=False)
        print("\n--estimate-only set: no partition data downloaded.")
        print(f"Matched rows saved to {preview_path}")
        return

    if not args.yes:
        resp = input("\nProceed with downloading all matched partitions? [y/N] ").strip().lower()
        if resp != "y":
            print("Aborted — no data downloaded.")
            return

    print(f"\nDownloading {len(matched):,} partitions to {out_dir.resolve()} ...")
    for country in matched[country_col].unique():
        subset = matched[matched[country_col] == country]
        country_dir = out_dir / country.replace(" ", "_")
        for _, row in tqdm(list(subset.iterrows()), desc=country):
            url = row[url_col]
            fname = url.split("/")[-1]
            try:
                download_file(url, country_dir / fname)
            except requests.RequestException as e:
                print(f"  FAILED: {fname} ({e}) — will retry on next run")

    print(f"\nDone. Files saved under: {out_dir.resolve()}")
    print("Next step: convert the .csv.gz (line-delimited GeoJSON) files with")
    print("scripts/make-gis-friendly.py from the GlobalMLBuildingFootprints repo.")


if __name__ == "__main__":
    main()
