#!/usr/bin/env python
"""Quick deterministic evaluation of the avoidance MAPPO actor."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import numpy as np
import torch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from algorithms.mappo.ppo_actor import PPOActor  # noqa: E402
from envs.JSBSim.tasks.avoidance_planning_task import (  # noqa: E402
    AvoidancePlanningEnv,
    build_avoidance_spaces,
    build_inference_args,
    default_avoidance_mappo_model_path,
)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--episodes", type=int, default=20)
    parser.add_argument("--model", type=str, default="")
    parser.add_argument("--trace", action="store_true")
    parser.add_argument("--planner-check", action="store_true")
    args = parser.parse_args()

    model_path = Path(args.model) if args.model else default_avoidance_mappo_model_path()
    obs_space, _, act_space = build_avoidance_spaces()
    actor = PPOActor(build_inference_args(), obs_space, act_space, device=torch.device("cpu"))
    state = torch.load(str(model_path), map_location="cpu", weights_only=True)
    actor.load_state_dict(state)
    actor.eval()

    if args.planner_check:
        import os

        from envs.JSBSim.systems.path_planning.avoidance.models import (
            AvoidancePlanRequest,
            CylindricalThreatZone,
        )
        from envs.JSBSim.systems.path_planning.avoidance.registry import create_avoidance_planner

        os.environ["LAG_AVOIDANCE_MAPPO_MODEL"] = str(model_path)
        planner = create_avoidance_planner("mappo")
        fallbacks = 0
        valid_paths = 0
        reasons: list[str] = []
        for seed in range(args.episodes):
            rng = np.random.default_rng(seed)
            threats = [
                CylindricalThreatZone(
                    source_id=f"t{idx}",
                    center_ne=np.asarray(
                        [rng.uniform(3_000.0, 13_000.0), rng.uniform(-5_000.0, 5_000.0)],
                        dtype=float,
                    ),
                    radius_m=float(rng.uniform(1_500.0, 3_200.0)),
                )
                for idx in range(3)
            ]
            request = AvoidancePlanRequest(
                start_neu=np.asarray([0.0, 0.0, 1_200.0]),
                goal_neu=np.asarray([16_000.0, 0.0, 3_000.0]),
                start_velocity_neu_mps=np.asarray([180.0, 0.0, 0.0]),
                start_heading_rad=0.0,
                threat_zones=threats,
                safety_margin_m=1_000.0,
            )
            result = planner.plan(request)
            valid_paths += int(result.valid)
            metadata = result.metadata or {}
            if "mappo_fallback_reason" in metadata:
                fallbacks += 1
                if len(reasons) < 3:
                    reasons.append(str(metadata["mappo_fallback_reason"]))
        print(
            {
                "planner_checks": args.episodes,
                "valid_paths": valid_paths,
                "fallbacks": fallbacks,
                "reasons": reasons,
                "model": str(model_path),
            }
        )
        return

    env = AvoidancePlanningEnv(seed=10_000)
    args_infer = build_inference_args()
    successes = 0
    total_threat_steps = 0
    total_reward = 0.0
    total_steps = 0
    final_distances: list[float] = []

    with torch.no_grad():
        for episode in range(args.episodes):
            obs, _ = env.reset()
            rnn = np.zeros(
                (env.num_agents, args_infer.recurrent_hidden_layers, args_infer.recurrent_hidden_size),
                dtype=np.float32,
            )
            masks = np.ones((env.num_agents, 1), dtype=np.float32)
            for _ in range(env.max_steps):
                actions, _, rnn = actor(
                    torch.as_tensor(obs, dtype=torch.float32),
                    torch.as_tensor(rnn, dtype=torch.float32),
                    torch.as_tensor(masks, dtype=torch.float32),
                    deterministic=True,
                )
                obs, _, rewards, dones, infos = env.step(actions.detach().cpu().numpy())
                if args.trace and episode == 0 and total_steps % 10 == 0:
                    print(
                        "step",
                        total_steps,
                        "pos0",
                        np.round(env.positions[0][:2], 0).tolist(),
                        "heading0",
                        round(float(env.headings[0]), 2),
                        "dist0",
                        round(float(infos[0]["distance_m"]), 0),
                    )
                total_reward += float(rewards.mean())
                total_steps += 1
                total_threat_steps += int(sum(1 for info in infos if info["threat_penalty"] > 0.0))
                if bool(dones[0]):
                    break
            arrived = [bool(info["arrived"]) for info in infos]
            final_distances.append(float(np.mean([info["distance_m"] for info in infos])))
            if all(arrived):
                successes += 1

    print(
        {
            "episodes": args.episodes,
            "arrival_rate": successes / max(args.episodes, 1),
            "mean_reward": total_reward / max(total_steps, 1),
            "threat_penalty_steps": total_threat_steps,
            "mean_final_distance_m": float(np.mean(final_distances)),
            "model": str(model_path),
        }
    )


if __name__ == "__main__":
    main()
