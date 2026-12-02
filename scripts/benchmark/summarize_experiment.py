#!/usr/bin/env python
"""Aggregate episodes.csv into summary.csv (mean/std per method)."""

from __future__ import annotations

import argparse
import csv
import sys
from pathlib import Path
from typing import Dict, List

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.benchmark.metrics import SUMMARY_METRICS


def _to_float(value: str) -> float:
    if value in ("", None):
        return float("nan")
    try:
        return float(value)
    except (TypeError, ValueError):
        return float("nan")


def summarize_episodes(episodes_csv: Path) -> List[Dict[str, str]]:
    with episodes_csv.open(newline="", encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
    if not rows:
        raise ValueError(f"No rows in {episodes_csv}")

    methods = sorted({row["method"] for row in rows})
    summary_rows: List[Dict[str, str]] = []
    for method in methods:
        method_rows = [row for row in rows if row["method"] == method]
        seeds = sorted({int(row["seed"]) for row in method_rows})
        out: Dict[str, str] = {
            "method": method,
            "scenario": method_rows[0].get("scenario", ""),
            "experiment_id": method_rows[0].get("experiment_id", ""),
            "num_episodes": str(len(method_rows)),
            "num_seeds": str(len(seeds)),
        }
        for metric in SUMMARY_METRICS:
            values = [_to_float(row.get(metric, "")) for row in method_rows]
            values = [value for value in values if not np.isnan(value)]
            if not values:
                out[f"{metric}_mean"] = ""
                out[f"{metric}_std"] = ""
                continue
            out[f"{metric}_mean"] = f"{float(np.mean(values)):.6f}"
            out[f"{metric}_std"] = f"{float(np.std(values)):.6f}"
        summary_rows.append(out)
    return summary_rows


def main() -> None:
    parser = argparse.ArgumentParser(description="Aggregate benchmark episodes.csv")
    parser.add_argument(
        "--experiment-dir",
        type=Path,
        default=ROOT / "experiments" / "exp001",
        help="Directory containing episodes.csv",
    )
    parser.add_argument(
        "--episodes",
        type=Path,
        default=None,
        help="Direct path to episodes.csv (overrides --experiment-dir)",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=None,
        help="Output summary.csv path",
    )
    args = parser.parse_args()

    episodes_csv = args.episodes or (args.experiment_dir / "episodes.csv")
    output_path = args.output or (args.experiment_dir / "summary.csv")
    summary_rows = summarize_episodes(episodes_csv)

    fieldnames = list(summary_rows[0].keys())
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(summary_rows)

    print(f"Saved {len(summary_rows)} method row(s) to {output_path}")


if __name__ == "__main__":
    main()
