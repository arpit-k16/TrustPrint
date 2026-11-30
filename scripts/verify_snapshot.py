"""Verify a local Microsoft partition tree against TrustPrint's recorded inputs."""

import argparse
import csv
from pathlib import Path


def verify_snapshot(root, stats_path):
    """Return the partition count and discrepancies in the local snapshot."""
    with stats_path.open(encoding="utf-8-sig", newline="") as source:
        expected = {
            Path(row["region"], row["fname"]): int(row["gz_bytes"])
            for row in csv.DictReader(source)
        }
    if not expected:
        raise ValueError("partition inventory is empty")

    actual = {path.relative_to(root): path.stat().st_size for path in root.rglob("*.csv.gz")}
    issues = [f"missing: {path.as_posix()}" for path in sorted(expected.keys() - actual.keys())]
    issues.extend(f"additional: {path.as_posix()}" for path in sorted(actual.keys() - expected.keys()))
    for path in sorted(expected.keys() & actual.keys()):
        if actual[path] != expected[path]:
            issues.append(f"size differs: {path.as_posix()} ({actual[path]} vs {expected[path]} bytes)")
    return len(expected), issues


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path("building_footprints_sampled"))
    parser.add_argument("--stats", type=Path, default=Path("analysis/file_stats.csv"))
    args = parser.parse_args()
    count, issues = verify_snapshot(args.root, args.stats)
    if issues:
        print("\n".join(issues))
        parser.exit(1, f"{len(issues)} discrepancies against {count} recorded paths.\n")
    print(f"{count} paths and compressed byte counts agree with the recorded snapshot.")


if __name__ == "__main__":
    main()
