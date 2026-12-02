#!/usr/bin/env python
"""Train the fast, fully-observable MAPPO avoidance planner.

Usage:
    python scripts/train/train_avoidance_mappo.py --steps 200000 --experiment-name avoidance_mappo_v1
"""

from __future__ import annotations

import logging
import os
import random
import shutil
import sys
from pathlib import Path

import numpy as np
import torch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from config import get_config  # noqa: E402
from envs.JSBSim.tasks.avoidance_planning_task import (  # noqa: E402
    AvoidancePlanningEnv,
    apply_avoidance_training_args,
    default_avoidance_mappo_model_path,
)
from envs.env_wrappers import ShareDummyVecEnv  # noqa: E402
from runner.share_jsbsim_runner import ShareJSBSimRunner  # noqa: E402
from utils.swanlab_utils import setup_run_dir  # noqa: E402


def parse_args(args=None):
    parser = get_config()
    group = parser.add_argument_group("Avoidance MAPPO parameters")
    group.add_argument("--scenario-name", type=str, default="avoidance")
    group.add_argument("--steps", type=int, default=200_000)
    group.add_argument("--max-env-steps-per-episode", type=int, default=60)
    return parser.parse_args(args)


def make_env(all_args):
    def get_env_fn(rank):
        def init_env():
            env = AvoidancePlanningEnv(
                max_steps=all_args.max_env_steps_per_episode,
                seed=all_args.seed + rank,
            )
            return env

        return init_env

    return ShareDummyVecEnv([get_env_fn(0)])


def main(args=None):
    all_args = parse_args(args)
    all_args.env_name = "AvoidancePlanning"
    all_args.algorithm_name = "mappo"
    all_args.num_env_steps = int(all_args.steps)
    all_args.n_rollout_threads = 1
    all_args.n_eval_rollout_threads = 1
    all_args.use_eval = False
    all_args.use_swanlab = False
    all_args.save_interval = max(1, int(all_args.save_interval))
    all_args.log_interval = max(1, int(all_args.log_interval))
    apply_avoidance_training_args(all_args)

    np.random.seed(all_args.seed)
    random.seed(all_args.seed)
    torch.manual_seed(all_args.seed)
    torch.set_num_threads(max(1, int(all_args.n_training_threads)))
    device = torch.device("cpu")

    base_run_dir = (
        ROOT
        / "results"
        / all_args.env_name
        / all_args.scenario_name
        / all_args.algorithm_name
        / all_args.experiment_name
    )
    run_dir, _ = setup_run_dir(all_args, base_run_dir)

    envs = make_env(all_args)
    runner = ShareJSBSimRunner(
        {
            "all_args": all_args,
            "envs": envs,
            "eval_envs": None,
            "device": device,
            "run_dir": str(run_dir),
            "render_mode": "txt",
        }
    )
    runner.run()
    envs.close()

    actor_src = Path(runner.save_dir) / "actor_latest.pt"
    actor_dst = default_avoidance_mappo_model_path()
    actor_dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(str(actor_src), str(actor_dst))
    logging.info("Copied trained MAPPO actor to %s", actor_dst)
    print(f"MAPPO_ACTOR_PATH={actor_dst}")


if __name__ == "__main__":
    main()
