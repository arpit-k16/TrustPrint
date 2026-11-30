"""
fetch_all_countries_sampled.py

Downloads a random sample of N partitions from EVERY country/region in
Microsoft's Global ML Building Footprints dataset (all 225), instead of
full coverage of a hand-picked country subset.

Why: full coverage of 15 chosen countries = ~50 GB and only touches 15 of
the 225 countries your own deck claims to cover. A random sample of 5-10
partitions per country across all 225 costs a fraction of that (~4-8.5 GB)
and actually matches "occurs globally across all 225 countries."

Countries with very few partitions (some have just 1) are deliberately KEPT
IN, not dropped — sparse coverage is itself part of the "how much can you
trust this data" story, not a technical inconvenience to clean away. Each
sampled partition is tagged with a DataSufficiencyTier (Likely sufficient /
Limited / Very limited) based on how many partitions actually exist for
that country, so you can show low-confidence countries as low-confidence
in the dashboard instead of scoring them with false precision.

Usage:
    # 1. ALWAYS run this first — costs nothing, shows exact size for your chosen N:
    python fetch_all_countries_sampled.py --estimate-only --per-country 5

    # 2. Actually download once you're happy with the estimate:
    python fetch_all_countries_sampled.py --per-country 5

    # 3. Skip the confirmation prompt (e.g. scripted run):
    python fetch_all_countries_sampled.py --per-country 5 --yes

    # 4. Reproducible sampling (same partitions every run) — recommended for a
    #    competition submission, so your reported numbers don't shift on rerun:
    python fetch_all_countries_sampled.py --per-country 5 --seed 42

You can pass a dataset-links.csv you already have locally with --links-file,
or let the script download it fresh.

Requirements:
    pip install requests pandas tqdm
"""

import argparse
import sys
from pathlib import Path

import pandas as pd
import requests
from tqdm import tqdm

# Stable pointer from Microsoft's own example notebook (not a dated snapshot).
# If this 404s, check the current README at
# https://github.com/microsoft/GlobalMLBuildingFootprints for the latest URL.
DATASET_LINKS_URL = "https://minedbuildings.z5.web.core.windows.net/global-buildings/dataset-links.csv"


def human_size(num_bytes: float) -> str:
    for unit in ["B", "KB", "MB", "GB", "TB"]:
        if num_bytes < 1024:
            return f"{num_bytes:.2f} {unit}"
        num_bytes /= 1024
    return f"{num_bytes:.2f} PB"


def parse_size_column(s: str) -> float:
    """Parse sizes like '74.7KB', '12.55GB' from the link table's own Size column."""
    import re
    if not isinstance(s, str):
        return 0.0
    m = re.match(r"([\d.]+)\s*([KMGT]?B)", s.strip(), re.I)
    if not m:
        return 0.0
    num, unit = float(m.group(1)), m.group(2).upper()
    mult = {"B": 1, "KB": 1024, "MB": 1024**2, "GB": 1024**3, "TB": 1024**4}
    return num * mult.get(unit, 1)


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
    parser = argparse.ArgumentParser(description="Randomly sample N partitions per country across all 225 countries.")
    parser.add_argument("--per-country", type=int, default=5,
                         help="Number of random partitions to sample per country (default: 5). "
                              "Countries with fewer available partitions get all of them.")
    parser.add_argument("--out", default="./building_footprints_sampled",
                         help="Output directory (default: ./building_footprints_sampled)")
    parser.add_argument("--seed", type=int, default=42,
                         help="Random seed — keep this fixed so your sample (and reported numbers) "
                              "are reproducible across runs (default: 42).")
    parser.add_argument("--links-file", default=None,
                         help="Path to a dataset-links.csv you already have locally. "
                              "If omitted, downloads it fresh from DATASET_LINKS_URL.")
    parser.add_argument("--estimate-only", action="store_true",
                         help="Print the sample size using the Size column already in the link table "
                              "— no partition files downloaded, no network calls beyond the link table itself.")
    parser.add_argument("--yes", action="store_true",
                         help="Skip the confirmation prompt after the estimate.")
    parser.add_argument("--min-partitions-flag", type=int, default=5,
                         help="Countries with fewer than this many total partitions get flagged in the "
                              "output as 'low-data' — worth disclosing on your Method & Limits page (default: 5).")
    args = parser.parse_args()

    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)

    if args.links_file:
        links_path = Path(args.links_file)
        if not links_path.exists():
            print(f"ERROR: --links-file {links_path} not found.")
            sys.exit(1)
        print(f"Using local link table: {links_path}")
    else:
        links_path = out_dir / "dataset-links.csv"
        print(f"Fetching link table from:\n  {DATASET_LINKS_URL}")
        try:
            download_file(DATASET_LINKS_URL, links_path)
        except requests.HTTPError as e:
            print(f"\nERROR: could not download the link table ({e}).")
            print("Check the current README at https://github.com/microsoft/GlobalMLBuildingFootprints")
            sys.exit(1)

    df = pd.read_csv(links_path, dtype=str)
    country_col = "Location" if "Location" in df.columns else df.columns[0]
    url_col = "Url" if "Url" in df.columns else [c for c in df.columns if "url" in c.lower()][0]
    has_size_col = "Size" in df.columns

    print(f"\nLink table loaded: {len(df):,} total partitions across {df[country_col].nunique()} countries/regions.")

    # --- Random sample: N partitions per country (or all, if fewer exist) ---
    # Note: deliberately NOT using groupby(...).apply(lambda g: g.sample(...)) here —
    # pandas 3.0 silently drops the grouping column from the result in that pattern
    # (include_groups default changed), which would break every country_col lookup
    # below. Explicit loop + concat avoids that pandas-version trap entirely.
    sampled_parts = []
    for country, group in df.groupby(country_col):
        n = min(len(group), args.per_country)
        sampled_parts.append(group.sample(n=n, random_state=args.seed))
    sampled = pd.concat(sampled_parts, ignore_index=True)

    total_available = df.groupby(country_col).size()
    low_data_countries = sorted(total_available[total_available < args.min_partitions_flag].index.tolist())

    # Data-sufficiency tier, proxied from TOTAL partitions available for that country
    # (not just how many we sampled). This is a proxy only — the real Data Sufficiency
    # measure belongs in Power BI once you know actual clean-polygon counts per
    # country; this just flags likely-sparse countries early, at fetch time, before
    # you've spent any time processing them.
    def sufficiency_tier(n_total: int) -> str:
        if n_total >= 20:
            return "Likely sufficient"
        if n_total >= 5:
            return "Limited — interpret with caution"
        return "Very limited — sample too small to trust alone"

    tier_map = total_available.apply(sufficiency_tier)
    sampled = sampled.copy()
    sampled["TotalPartitionsAvailable"] = sampled[country_col].map(total_available)
    sampled["DataSufficiencyTier"] = sampled[country_col].map(tier_map)

    print(f"\nSampled {len(sampled):,} partitions across {sampled[country_col].nunique()} countries "
          f"(target: {args.per_country}/country, seed={args.seed}).")

    tier_counts = sampled.drop_duplicates(country_col)["DataSufficiencyTier"].value_counts()
    print("\nData-sufficiency breakdown (by TOTAL partitions available per country, not just sampled):")
    for tier, count in tier_counts.items():
        print(f"  {tier}: {count} countries")

    if low_data_countries:
        print(f"\n{len(low_data_countries)} countries have fewer than {args.min_partitions_flag} total "
              f"partitions in the whole dataset (sampled = all available for these) — kept in, not dropped:")
        print(f"  {low_data_countries[:15]}{' ...' if len(low_data_countries) > 15 else ''}")
        print("  -> These are your clearest 'not enough data to trust' examples — surface them as a")
        print("     Data Sufficiency tier in the dashboard, not silently excluded from the sample.")
        print("  -> Note: this Location list mixes true countries with disputed/non-standard territories")
        print("     (e.g. Abyei) — worth one line on your Method & Limits page.")

    # --- Size estimate, using the Size column already in the file (no network needed) ---
    if has_size_col:
        sampled = sampled.copy()
        sampled["_bytes"] = sampled["Size"].apply(parse_size_column)
        total_bytes = sampled["_bytes"].sum()
        print(f"\nEstimated total download size: {human_size(total_bytes)} "
              f"(from the link table's own Size column)")
    else:
        print("\nNo 'Size' column found in this link table — cannot estimate size without HEAD requests. "
              "Proceeding without a size estimate.")

    sample_manifest = out_dir / "sample_manifest.csv"
    sampled.drop(columns=["_bytes"], errors="ignore").to_csv(sample_manifest, index=False)
    print(f"\nSample manifest (exactly which partitions were chosen, plus DataSufficiencyTier "
          f"per country) saved to: {sample_manifest}")
    print("Keep this file — it's your evidence of exactly what was sampled, for the Method page.")

    if args.estimate_only:
        print("\n--estimate-only set: no partition data downloaded.")
        return

    if not args.yes:
        resp = input(f"\nProceed with downloading {len(sampled):,} partitions? [y/N] ").strip().lower()
        if resp != "y":
            print("Aborted — no partition data downloaded. Manifest above was still saved.")
            return

    print(f"\nDownloading {len(sampled):,} partitions to {out_dir.resolve()} ...")
    failed = []
    for country in sorted(sampled[country_col].unique()):
        subset = sampled[sampled[country_col] == country]
        country_dir = out_dir / country.replace(" ", "_").replace("/", "-")
        for _, row in tqdm(list(subset.iterrows()), desc=country[:20].ljust(20)):
            url = row[url_col]
            fname = url.split("/")[-1]
            try:
                download_file(url, country_dir / fname)
            except requests.RequestException as e:
                failed.append((country, fname, str(e)))

    print(f"\nDone. Files saved under: {out_dir.resolve()}")
    if failed:
        print(f"\n{len(failed)} downloads failed — rerun the same command to retry "
              f"(already-downloaded files are skipped automatically):")
        for country, fname, err in failed[:10]:
            print(f"  {country}/{fname}: {err}")

    print("\nNext step: convert the .csv.gz (line-delimited GeoJSON) files with")
    print("scripts/make-gis-friendly.py from the GlobalMLBuildingFootprints repo.")


if __name__ == "__main__":
    main()