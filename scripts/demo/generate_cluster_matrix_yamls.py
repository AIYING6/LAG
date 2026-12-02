#!/usr/bin/env python3
"""Overlay cluster mission settings onto an existing LAG scenario yaml.

Cluster control = preset × decision_mode (task setting).
Aircraft count / formations come from the base scenario — not fixed to 5v5.

Example:
  python scripts/demo/generate_cluster_matrix_yamls.py
  python scripts/demo/generate_cluster_matrix_yamls.py --base 3v3/NoWeapon/CommandSelfplay
  python scripts/demo/generate_cluster_matrix_yamls.py --base 5v5/NoWeapon/CommandAcceptance
"""

from __future__ import annotations

import argparse
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CONFIG_ROOT = ROOT / "envs" / "JSBSim" / "configs"

CASES = [
    ("ClusterSearch_Open", "search", "open_loop", "F-03-01"),
    ("ClusterSearch_Closed", "search", "software_closed", "F-03-02"),
    ("ClusterSearch_Human", "search", "human_in_loop", "F-03-03"),
    ("ClusterAvoidance_Open", "cluster_avoidance", "open_loop", "F-03-04"),
    ("ClusterAvoidance_Closed", "cluster_avoidance", "software_closed", "F-03-05"),
    ("ClusterAvoidance_Human", "cluster_avoidance", "human_in_loop", "F-03-06"),
    ("ClusterStrike_Open", "track_strike", "open_loop", "F-03-07"),
    ("ClusterStrike_Closed", "track_strike", "software_closed", "F-03-08"),
    ("ClusterStrike_Human", "track_strike", "human_in_loop", "F-03-09"),
]

CLUSTER_HEADER = """
enable_cluster_control: true
enable_cluster_snapshot: true
flight_mode: rule_only
cluster_preset: {preset}
cluster_decision_mode: {mode}
"""


def _resolve_base(path: str) -> Path:
    candidate = Path(path)
    if candidate.suffix != ".yaml":
        candidate = CONFIG_ROOT / f"{path}.yaml"
    if not candidate.is_absolute():
        candidate = CONFIG_ROOT / candidate
    if not candidate.exists():
        raise FileNotFoundError(f"Base scenario not found: {candidate}")
    return candidate


def _inject_cluster_block(base_text: str, preset: str, mode: str, fid: str, fname: str) -> str:
    block = CLUSTER_HEADER.format(preset=preset, mode=mode).strip()
    if preset == "search":
        base_text = base_text.replace("task: multiplecombat", "task: cluster_search", 1)
        if "task: cluster_search" not in base_text and "task: " in base_text:
            lines = []
            for line in base_text.splitlines():
                if line.strip().startswith("task:"):
                    lines.append("task: cluster_search")
                else:
                    lines.append(line)
            base_text = "\n".join(lines)
    if "enable_cluster_control:" in base_text:
        lines = []
        for line in base_text.splitlines():
            key = line.split(":", 1)[0].strip()
            if key in {
                "enable_cluster_control",
                "enable_cluster_snapshot",
                "flight_mode",
                "cluster_preset",
                "cluster_decision_mode",
            }:
                continue
            lines.append(line)
        base_text = "\n".join(lines)

    marker = "# simulation config"
    if marker in base_text:
        head, tail = base_text.split(marker, 1)
        return f"{head}# cluster matrix {fid}: {fname}\n{block}\n\n{marker}{tail}"

    return f"# cluster matrix {fid}: {fname}\n{block}\n\n{base_text}"


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate 9 cluster overlay yamls from a base scenario.")
    parser.add_argument(
        "--base",
        default="5v5/NoWeapon/CommandAcceptance",
        help="LAG scenario path relative to envs/JSBSim/configs (any fleet size)",
    )
    args = parser.parse_args()

    base_path = _resolve_base(args.base)
    base_text = base_path.read_text(encoding="utf-8")
    out_dir = base_path.parent

    for fname, preset, mode, fid in CASES:
        content = _inject_cluster_block(base_text, preset, mode, fid, fname)
        out_path = out_dir / f"{fname}.yaml"
        out_path.write_text(content, encoding="utf-8")
        rel = out_path.relative_to(ROOT)
        print("wrote", rel.as_posix())


if __name__ == "__main__":
    main()
