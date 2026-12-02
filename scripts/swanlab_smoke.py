#!/usr/bin/env python
"""Lightweight SwanLab init/log smoke test (no torch / JSBSim required)."""
import argparse
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from utils.swanlab_utils import HAS_SWANLAB, finish_swanlab, setup_run_dir


def main():
    parser = argparse.ArgumentParser(description="SwanLab smoke test")
    parser.add_argument("--swanlab-mode", default="disabled", choices=["cloud", "local", "disabled"])
    parser.add_argument("--experiment-name", default="smoke")
    args = parser.parse_args()

    if not HAS_SWANLAB:
        print("FAIL: swanlab not installed. Run: pip install swanlab>=0.3.0")
        return 1

    ns = argparse.Namespace(
        use_swanlab=True,
        swanlab_mode=args.swanlab_mode,
        env_name="SingleControl",
        algorithm_name="ppo",
        experiment_name=args.experiment_name,
        seed=1,
        use_selfplay=False,
        selfplay_algorithm="sp",
    )

    tmpdir = Path(tempfile.mkdtemp(prefix="swanlab_smoke_"))
    run_dir, run = setup_run_dir(ns, tmpdir)
    ok = ns.use_swanlab and run is not None and run_dir.exists()
    print(f"mode={args.swanlab_mode} use_swanlab={ns.use_swanlab} run_dir={run_dir}")

    if ok and HAS_SWANLAB:
        import swanlab
        swanlab.log({"smoke/ping": 1.0}, step=0)

    finish_swanlab(ns)
    print("PASS" if ok else "FAIL (see logs above)")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
