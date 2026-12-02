#!/usr/bin/env python
"""Train parameter-shared MADDPG on the simplified avoidance task."""

from __future__ import annotations

import argparse
import csv
import random
import sys
from pathlib import Path

import numpy as np
import torch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from algorithms.maddpg import MADDPG  # noqa: E402
from envs.JSBSim.tasks.avoidance_planning_task import (  # noqa: E402
    AvoidancePlanningEnv,
    build_avoidance_spaces,
    default_avoidance_maddpg_model_path,
)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--steps", type=int, default=50_000)
    parser.add_argument("--batch-size", type=int, default=128)
    parser.add_argument("--buffer-size", type=int, default=20_000)
    parser.add_argument("--seed", type=int, default=11)
    parser.add_argument("--model-dir", type=str, default="")
    parser.add_argument("--experiment-name", type=str, default="avoidance_maddpg_v1")
    parser.add_argument("--save-interval", type=int, default=20)
    parser.add_argument("--log-interval", type=int, default=10)
    args = parser.parse_args()

    np.random.seed(args.seed)
    random.seed(args.seed)
    torch.manual_seed(args.seed)

    obs_space, share_space, act_space = build_avoidance_spaces()
    env = AvoidancePlanningEnv(seed=args.seed)
    agent = MADDPG(
        obs_dim=obs_space.shape[0],
        share_dim=share_space.shape[0],
        act_dim=act_space.shape[0],
        n_agents=env.num_agents,
        buffer_size=args.buffer_size,
        seed=args.seed,
    )
    if args.model_dir:
        agent.load(args.model_dir, load_critic=False)

    run_dir = (
        ROOT
        / "results"
        / "AvoidancePlanning"
        / "avoidance"
        / "maddpg"
        / args.experiment_name
        / "run1"
    )
    run_dir.mkdir(parents=True, exist_ok=True)
    metrics_file = run_dir / "metrics.csv"
    metrics_file.write_text("step,metric,value\n", encoding="utf-8")
    log_file = metrics_file.open("a", newline="", encoding="utf-8")
    writer = csv.writer(log_file)

    def log(step: int, metric: str, value: float) -> None:
        writer.writerow([step, metric, round(float(value), 6)])
        log_file.flush()

    obs, share_obs = env.reset()
    episode_reward = 0.0
    episode = 0
    noise_scale = 0.12

    for step in range(1, int(args.steps) + 1):
        actions = agent.select_action(obs, noise_scale=noise_scale)
        next_obs, next_share, rewards, dones, _ = env.step(actions)
        reward = float(np.mean(rewards))
        done = bool(np.all(dones))
        agent.store_transition(
            obs, share_obs, actions, reward, next_obs, next_share, done
        )

        info = agent.learn(batch_size=int(args.batch_size)) if agent.buffer.size >= args.batch_size else {}
        for key, value in info.items():
            if step % max(1, int(args.log_interval) * 5) == 0:
                log(step, key, value)

        episode_reward += reward
        obs, share_obs = next_obs, next_share
        noise_scale = max(0.01, noise_scale * 0.9995)

        if done:
            episode += 1
            if episode % max(1, int(args.log_interval)) == 0:
                log(step, "episode_reward", episode_reward)
            episode_reward = 0.0
            obs, share_obs = env.reset()
            if episode % max(1, int(args.save_interval)) == 0:
                agent.save(run_dir)

    agent.save(run_dir)
    default_model = default_avoidance_maddpg_model_path()
    default_model.parent.mkdir(parents=True, exist_ok=True)
    torch.save(agent.actor.state_dict(), str(default_model))
    torch.save(
        agent.critic.state_dict(),
        str(default_model.parent / "avoidance_maddpg_critic.pt"),
    )
    log_file.close()
    print(f"MADDPG_ACTOR_PATH={default_model}")


if __name__ == "__main__":
    main()
