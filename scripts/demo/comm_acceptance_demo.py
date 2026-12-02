"""Run a short CommAcceptance (or other) scenario and print comm snapshots."""

import argparse
import os
import sys

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.realpath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from envs.JSBSim.envs.multiplecombat_env import MultipleCombatEnv


def _summarize_comm(info: dict) -> str:
    network = info.get("comm_network") or {}
    if not network:
        return "comm_network: (empty)"
    header = f"{'uid':<6} {'link':<5} {'lat_ms':>6} {'prt':>3} {'mesh':>4}"
    rows = [header, "-" * len(header)]
    for uid, entry in sorted(network.items()):
        mesh = entry.get("mesh_reachable") or []
        partners = entry.get("partners_reachable") or []
        rows.append(
            f"{uid:<6} {str(entry.get('link_state', '?')):<5} "
            f"{float(entry.get('latency_ms', 0.0)):>6.0f} "
            f"{len(partners):>3} {len(mesh):>4}"
        )
    messages = info.get("comm_messages") or {}
    all_types = sorted({
        entry.get("type")
        for entries in messages.values()
        for entry in entries
        if entry.get("type")
    })
    if all_types:
        rows.append(f"message_types ({len(all_types)}): {', '.join(all_types)}")
    events = info.get("comm_events") or []
    if events:
        rows.append(f"comm_events: {events[-1].get('type')} ({len(events)} total)")
    return "\n".join(rows)


def main() -> None:
    parser = argparse.ArgumentParser(description="LAG communication acceptance demo")
    parser.add_argument(
        "--config",
        default="3v3/NoWeapon/CommAcceptance",
        help="Scenario path under envs/JSBSim/configs/",
    )
    parser.add_argument("--steps", type=int, default=10, help="Random-action steps after reset")
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument(
        "--udp",
        action="store_true",
        help="Enable comm_udp export for this run (no yaml edit needed)",
    )
    args = parser.parse_args()

    env = MultipleCombatEnv(args.config)
    if args.udp:
        env.system_configs.get_combat().comm_udp_enabled = True
    env.seed(args.seed)
    try:
        env.reset()
        combat = env.system_configs.get_combat()
        print(f"config={args.config}")
        print(f"comm_max_range_m={getattr(combat, 'comm_max_range_m', None)}")
        print(f"comm_udp_enabled={getattr(combat, 'comm_udp_enabled', False)}")

        info = {}
        for step in range(args.steps):
            actions = np.array([env.action_space.sample() for _ in range(env.num_agents)])
            _, _, _, _, info = env.step(actions)
            print(f"\n--- step {step + 1} ---", flush=True)
            print(_summarize_comm(info), flush=True)
            if any(item.get("done") for item in (info.get("dones") or {}).values()):
                break
    finally:
        env.close()


if __name__ == "__main__":
    main()
