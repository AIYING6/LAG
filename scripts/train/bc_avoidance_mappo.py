#!/usr/bin/env python
"""Behavior-cloning warm start for the avoidance MAPPO actor.

A simple fully-observable rule expert provides heading/altitude/speed targets;
the actor is then fine-tuned by MAPPO in ``train_avoidance_mappo.py``.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import numpy as np
import torch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from algorithms.mappo.ppo_actor import PPOActor  # noqa: E402
from algorithms.mappo.ppo_critic import PPOCritic  # noqa: E402
from envs.JSBSim.tasks.avoidance_planning_task import (  # noqa: E402
    AvoidancePlanningEnv,
    build_avoidance_spaces,
    build_inference_args,
)


def _wrap(angle: np.ndarray) -> np.ndarray:
    return np.arctan2(np.sin(angle), np.cos(angle))


def expert_actions(env: AvoidancePlanningEnv) -> np.ndarray:
    actions = np.zeros((env.num_agents, 3), dtype=np.float32)
    goal = env.goal
    for idx in range(env.num_agents):
        own = env.positions[idx]
        rel = goal[:2] - own[:2]
        goal_heading = float(np.arctan2(rel[1], rel[0]))
        heading_error = float(_wrap(goal_heading - env.headings[idx]))
        heading_action = float(np.clip(heading_error / 0.22, -1.0, 1.0))

        desired_heading = goal_heading
        heading_action = float(
            np.clip(_wrap(desired_heading - env.headings[idx]) / 0.22, -1.0, 1.0)
        )
        distance_to_goal = float(np.linalg.norm(rel))
        speed_action = -1.0 if distance_to_goal < 2_500.0 else 0.0

        actions[idx] = [heading_action, 0.0, speed_action]
    return actions


def collect(env: AvoidancePlanningEnv, samples: int):
    obs_list: list[np.ndarray] = []
    act_list: list[np.ndarray] = []
    obs, _ = env.reset()
    while len(obs_list) < samples:
        expert = expert_actions(env)
        obs_list.append(obs.copy())
        act_list.append(expert.copy())
        obs, _, _, dones, _ = env.step(expert)
        if bool(dones[0]):
            obs, _ = env.reset()
    return np.stack(obs_list), np.stack(act_list)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--samples", type=int, default=3_000)
    parser.add_argument("--epochs", type=int, default=12)
    parser.add_argument("--output-dir", type=str, default="results/AvoidancePlanning/avoidance/mappo/bc_init")
    parser.add_argument("--maddpg", action="store_true")
    args = parser.parse_args()

    obs_space, share_obs_space, act_space = build_avoidance_spaces()

    if args.maddpg:
        from algorithms.maddpg import MADDPGActor, MADDPGCritic

        maddpg_actor = MADDPGActor(obs_space.shape[0], act_space.shape[0])
        maddpg_critic = MADDPGCritic(share_obs_space.shape[0], 12, act_space.shape[0])
        env = AvoidancePlanningEnv(seed=777)
        obs, target = collect(env, int(args.samples))
        obs_t = torch.as_tensor(obs, dtype=torch.float32)
        target_t = torch.as_tensor(target, dtype=torch.float32)
        optimizer = torch.optim.Adam(maddpg_actor.parameters(), lr=1e-3)
        maddpg_actor.train()
        for epoch in range(int(args.epochs)):
            order = torch.randperm(obs_t.shape[0])
            total_loss = 0.0
            for start in range(0, obs_t.shape[0], 128):
                idx = order[start : start + 128]
                batch = obs_t[idx].reshape(-1, obs_space.shape[0])
                target_batch = target_t[idx].reshape(-1, act_space.shape[0])
                pred = maddpg_actor(batch)
                loss = torch.nn.functional.mse_loss(pred, target_batch)
                optimizer.zero_grad()
                loss.backward()
                optimizer.step()
                total_loss += float(loss.item())
            print("MADDPG BC epoch", epoch, "loss", total_loss / max(1, (obs_t.shape[0] + 127) // 128))
        output_maddpg = Path(args.output_dir)
        output_maddpg.mkdir(parents=True, exist_ok=True)
        torch.save(maddpg_actor.state_dict(), str(output_maddpg / "actor_latest.pt"))
        torch.save(maddpg_critic.state_dict(), str(output_maddpg / "critic_latest.pt"))
        print(f"MADDPG_BC_INIT_DIR={output_maddpg}")
        return

    infer_args = build_inference_args()
    actor = PPOActor(infer_args, obs_space, act_space, device=torch.device("cpu"))
    critic = PPOCritic(infer_args, share_obs_space, device=torch.device("cpu"))

    env = AvoidancePlanningEnv(seed=777)
    obs, target = collect(env, int(args.samples))
    print("BC samples", obs.shape, target.shape)

    optimizer = torch.optim.Adam(actor.parameters(), lr=1e-3)
    obs_t = torch.as_tensor(obs, dtype=torch.float32)
    target_t = torch.as_tensor(target, dtype=torch.float32)
    n = obs_t.shape[0]
    layers = int(infer_args.recurrent_hidden_layers)
    hidden = int(infer_args.recurrent_hidden_size)

    actor.train()
    for epoch in range(int(args.epochs)):
        order = torch.randperm(n)
        total_loss = 0.0
        for start in range(0, n, 128):
            idx = order[start : start + 128]
            batch = obs_t[idx].reshape(-1, obs_space.shape[0])
            target_batch = target_t[idx].reshape(-1, act_space.shape[0])
            rnn = torch.zeros((batch.shape[0], layers, hidden), dtype=torch.float32)
            masks = torch.ones((batch.shape[0], 1), dtype=torch.float32)
            pred, _, _ = actor(batch, rnn, masks, deterministic=True)
            loss = torch.nn.functional.mse_loss(pred, target_batch)
            optimizer.zero_grad()
            loss.backward()
            optimizer.step()
            total_loss += float(loss.item())
        print("BC epoch", epoch, "loss", total_loss / max(1, (n + 127) // 128))

    output = Path(args.output_dir)
    output.mkdir(parents=True, exist_ok=True)
    torch.save(actor.state_dict(), str(output / "actor_latest.pt"))
    torch.save(critic.state_dict(), str(output / "critic_latest.pt"))
    print(f"BC_INIT_DIR={output}")


if __name__ == "__main__":
    main()
