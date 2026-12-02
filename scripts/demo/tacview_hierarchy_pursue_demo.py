#!/usr/bin/env python
"""Real-time Tacview demo: 2v2 hierarchical no-weapon, blue pursue baseline.

Red side uses a simple forward high-level pattern (no checkpoint required).
Blue side actions are overridden by MultipleCombatTask enemy_behavior=pursue.
"""

from __future__ import annotations

import argparse
import socket
import sys
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from envs.JSBSim.envs.multiplecombat_env import MultipleCombatEnv


class TacviewServer:
    """Minimal Tacview Advanced real-time telemetry server (non-interactive)."""

    def __init__(self, host: str, port: int) -> None:
        self._socket = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self._socket.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self._socket.bind((host, port))
        self._socket.listen(5)
        print(f"Tacview server listening on {host}:{port}")
        print("In Tacview Advanced: Record -> Real-time Telemetry -> enter the same host/port")
        client, address = self._socket.accept()
        print(f"Tacview connected from {address}")
        self.client = client
        handshake = "XtraLib.Stream.0\nTacview.RealTimeTelemetry.0\nHostUsername\n\x00"
        client.send(handshake.encode())
        client.recv(1024)
        header = (
            "FileType=text/acmi/tacview\n"
            "FileVersion=2.1\n"
            "0,ReferenceTime=2020-04-01T00:00:00Z\n"
            "#0.00\n"
        )
        client.send(header.encode())

    def send_data_to_client(self, data: str) -> None:
        self.client.send(data.encode())

    def close(self) -> None:
        try:
            self.client.close()
        finally:
            self._socket.close()


def build_actions(env: MultipleCombatEnv, red_pattern: np.ndarray) -> np.ndarray:
    """Pack actions in ego-then-enemy order; blue values are ignored when pursue is on."""
    actions = []
    agent_order = list(env.ego_ids) + list(env.enm_ids)
    for agent_id in agent_order[: env.num_agents]:
        if agent_id in env.ego_ids:
            actions.append(red_pattern.copy())
        else:
            actions.append(np.zeros_like(red_pattern))
    return np.asarray(actions, dtype=np.int64)


def main() -> None:
    parser = argparse.ArgumentParser(description="Tacview demo: 2v2 hierarchical no-weapon vs pursue")
    parser.add_argument(
        "--scenario",
        default="2v2/NoWeapon/HierarchyVsPursue",
        help="Scenario under envs/JSBSim/configs/ (no .yaml suffix)",
    )
    parser.add_argument("--host", default="127.0.0.1", help="Tacview telemetry bind address")
    parser.add_argument("--port", type=int, default=12345, help="Tacview telemetry port")
    parser.add_argument("--steps", type=int, default=1500, help="Max simulation steps")
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument(
        "--real-time",
        action="store_true",
        help="Sleep to match sim clock (0.2s per step by default)",
    )
    parser.add_argument(
        "--red-mode",
        choices=("engage", "random"),
        default="engage",
        help="Red high-level policy: engage=straight ahead, random=action_space.sample()",
    )
    args = parser.parse_args()

    env = MultipleCombatEnv(args.scenario)
    env.seed(args.seed)
    step_dt = float(env.agent_interaction_steps) / float(env.sim_freq)
    # [delta_alt, delta_heading, delta_velocity]
    red_engage = np.array([1, 2, 1], dtype=np.int64)

    tacview = TacviewServer(args.host, args.port)
    try:
        env.reset()
        print(f"scenario={args.scenario}  enemy_behavior={getattr(env.config, 'enemy_behavior', None)}")
        print(f"agents: red={env.ego_ids}  blue={env.enm_ids}")
        print(f"step_dt={step_dt:.2f}s  max_steps={args.steps}")

        for step in range(1, args.steps + 1):
            if args.red_mode == "engage":
                actions = build_actions(env, red_engage)
            else:
                actions = np.array([env.action_space.sample() for _ in range(env.num_agents)])

            _, _, _, dones, info = env.step(actions)
            env.render(mode="real_time", tacview=tacview)

            if step % 25 == 0:
                alive_red = sum(1 for uid in env.ego_ids if env.agents[uid].is_alive)
                alive_blue = sum(1 for uid in env.enm_ids if env.agents[uid].is_alive)
                print(f"step={step}  alive R/B={alive_red}/{alive_blue}", flush=True)

            if np.any(np.asarray(dones)):
                print(f"Episode ended at step {step}", flush=True)
                break

            if args.real_time:
                time.sleep(step_dt)
    finally:
        env.close()
        tacview.close()
        print("Done.")


if __name__ == "__main__":
    main()
