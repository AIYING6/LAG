"""Quick smoke — cluster preset/mode on a user-chosen scenario (fleet size from yaml)."""
from __future__ import annotations

import argparse
import os

from clustercontrol.clustercontrol.overlay import default_search_overlay
from clustercontrol.clustercontrol.session import SessionRunner


DEFAULT_SCENARIO = os.environ.get("CLUSTER_MATRIX_BASE", "3v3/NoWeapon/ClusterSearchUAV")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--scenario", default=DEFAULT_SCENARIO, help="LAG yaml path (any fleet size)")
    parser.add_argument("--preset", default="search")
    parser.add_argument("--mode", default="software_closed")
    parser.add_argument("--steps", type=int, default=120)
    args = parser.parse_args()

    overlay = default_search_overlay(red_count=3, blue_count=2) if args.preset == "search" else None
    r = SessionRunner(args.scenario, args.preset, args.mode, seed=0, session_overlay=overlay)
    r.start()
    chunk = min(10, args.steps)
    remaining = args.steps
    while remaining > 0:
        n = min(chunk, remaining)
        snaps = r.step(n)
        c = snaps[-1].get("cluster") or {}
        m = snaps[-1].get("cluster_metrics") or {}
        agents = len(snaps[-1].get("agents") or [])
        print(
            f"step={r.state.step_count} scenario={args.scenario} agents={agents} "
            f"phase={c.get('phase')} cov={m.get('coverage', 0):.3f} "
            f"id={m.get('targets_identified', 0)} adapt={m.get('adaptation_events', 0)}"
        )
        remaining -= n
    r.close()
    print("OK")


if __name__ == "__main__":
    main()
