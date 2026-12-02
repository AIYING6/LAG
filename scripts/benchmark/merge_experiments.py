#!/usr/bin/env python
"""Merge episodes.csv from multiple experiment folders."""

from __future__ import annotations

import argparse
import csv
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.benchmark.metrics import EPISODE_CSV_FIELDS


def main() -> None:
    parser = argparse.ArgumentParser(description="Merge benchmark episodes.csv files")
    parser.add_argument(
        "inputs",
        nargs="+",
        type=Path,
        help="Experiment directories or episodes.csv paths",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=ROOT / "experiments" / "merged" / "episodes.csv",
        help="Merged output path",
    )
    args = parser.parse_args()

    rows = []
    for item in args.inputs:
        csv_path = item / "episodes.csv" if item.is_dir() else item
        with csv_path.open(newline="", encoding="utf-8") as handle:
            rows.extend(list(csv.DictReader(handle)))

    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=EPISODE_CSV_FIELDS, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow({key: row.get(key, "") for key in EPISODE_CSV_FIELDS})

    print(f"Merged {len(rows)} rows into {args.output}")


if __name__ == "__main__":
    main()
