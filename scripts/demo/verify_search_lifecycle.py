"""Print search lifecycle milestones (UAV ClusterSearchUAV default)."""
from __future__ import annotations

import argparse

from clustercontrol.clustercontrol.overlay import default_search_overlay
from clustercontrol.clustercontrol.session import SessionRunner


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--scenario", default="3v3/NoWeapon/ClusterSearchUAV")
    parser.add_argument("--steps", type=int, default=2000)
    parser.add_argument("--interval", type=int, default=200)
    args = parser.parse_args()

    overlay = default_search_overlay()
    runner = SessionRunner(
        args.scenario,
        "search",
        "software_closed",
        seed=0,
        session_overlay=overlay,
    )
    runner.start()
    try:
        for target in range(args.interval, args.steps + 1, args.interval):
            while runner.state.step_count < target:
                runner.step(min(20, target - runner.state.step_count))
            snap = runner.get_snapshot()
            cluster = snap.get("cluster") or {}
            metrics = snap.get("cluster_metrics") or {}
            print(
                f"step={runner.state.step_count} "
                f"phase={cluster.get('phase')} "
                f"cov={float(metrics.get('coverage', 0.0)):.3f} "
                f"id={metrics.get('targets_identified')}/{metrics.get('targets_required')} "
                f"obj={cluster.get('objectives_met')} "
                f"complete={cluster.get('mission_complete')}"
            )
            if cluster.get("phase") == "complete":
                print("OK complete")
                return
        print("ended without complete")
    finally:
        runner.close()


if __name__ == "__main__":
    main()
