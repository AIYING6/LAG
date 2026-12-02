"""Run a short CommandSelfplay scenario and print task plans / execution metrics."""

import argparse
import json
import os
import sys

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.realpath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from envs.JSBSim.envs.multiplecombat_env import MultipleCombatEnv


def _summarize_command(info: dict) -> str:
    decisions = info.get("command_decision") or {}
    if not decisions:
        return "command_decision: (empty — enable_command_decision?)"

    rows = []
    for leader_uid, entry in sorted(decisions.items()):
        action = entry.get("recommended_action", "?")
        plan = entry.get("task_plan") or {}
        metrics = entry.get("execution_metrics") or {}
        phases = plan.get("phases") or []
        phase_name = phases[metrics.get("phase_index", 0)].get("name", "?") if phases else "?"
        rows.append(
            f"{leader_uid}: action={action} plan={plan.get('plan_id', '-')} "
            f"phase={phase_name} progress={metrics.get('plan_progress', 0.0):.2f} "
            f"remaining_s={metrics.get('phase_remaining_s', 0.0):.1f}"
        )

    plans = info.get("command_plans") or {}
    if plans:
        rows.append(f"command_plans ({len(plans)}): {', '.join(sorted(plans.keys()))}")
    return "\n".join(rows)


def _summarize_catalog(info: dict) -> str:
    catalog = info.get("aircraft_catalog") or {}
    if not catalog:
        return "aircraft_catalog: (empty)"
    types = catalog.get("types_in_scenario") or []
    preset_keys = sorted((catalog.get("presets") or {}).keys())
    return f"aircraft_catalog: types={types} presets={preset_keys} agents={len(catalog.get('agents') or {})}"


def _summarize_tracking(info: dict) -> str:
    tracking = info.get("command_tracking") or {}
    if not tracking:
        return "command_tracking: (empty)"
    active = [uid for uid, snap in tracking.items() if snap.get("active")]
    modes = sorted({snap.get("mode", "?") for snap in tracking.values()})
    return f"command_tracking: agents={len(tracking)} active={len(active)} modes={modes}"


def _summarize_formation_store(info: dict) -> str:
    store = info.get("formation_store") or {}
    if not store:
        return "formation_store: (empty)"
    rows = []
    for fid, entry in sorted(store.items()):
        rows.append(
            f"  {fid}: type={entry.get('formation_type')} "
            f"leader={entry.get('leader_uid')} wingmen={entry.get('wingmen_uids')}"
        )
    return "formation_store:\n" + "\n".join(rows)


def _summarize_reposition(info: dict) -> str:
    actions = info.get("command_reposition") or []
    if not actions:
        return "command_reposition: (none this step)"
    return "command_reposition: " + ", ".join(
        f"{a.get('type', '?')}->{a.get('target_uid', a.get('uid', '?'))}" for a in actions
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="LAG command decision acceptance demo")
    parser.add_argument(
        "--config",
        default="3v3/NoWeapon/CommandSelfplay",
        help="Scenario path under envs/JSBSim/configs/",
    )
    parser.add_argument("--steps", type=int, default=10, help="Random-action steps after reset")
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--json", action="store_true", help="Print last-step command_decision as JSON")
    args = parser.parse_args()

    env = MultipleCombatEnv(args.config)
    env.seed(args.seed)
    try:
        env.reset()
        combat = env.system_configs.get_combat()
        print(f"config={args.config}")
        print(f"enable_command_decision={getattr(combat, 'enable_command_decision', False)}")
        print(f"enable_task_plan_output={getattr(combat, 'enable_task_plan_output', True)}")
        print(f"auto_reposition_enabled={getattr(combat, 'auto_reposition_enabled', False)}")
        print(f"command_tracking_mode={getattr(combat, 'command_tracking_mode', 'preset_route')}")
        print(f"command_path_planning_linkage={getattr(combat, 'command_path_planning_linkage', False)}")
        print(f"enable_path_planning={getattr(combat, 'enable_path_planning', False)}")

        info = {}
        for step in range(args.steps):
            actions = np.array([env.action_space.sample() for _ in range(env.num_agents)])
            _, _, _, _, info = env.step(actions)
            print(f"\n--- step {step + 1} ---", flush=True)
            print(_summarize_command(info), flush=True)
            print(_summarize_catalog(info), flush=True)
            print(_summarize_tracking(info), flush=True)
            print(_summarize_formation_store(info), flush=True)
            print(_summarize_reposition(info), flush=True)
            if any(item.get("done") for item in (info.get("dones") or {}).values()):
                break

        if args.json and info.get("command_decision"):
            print("\n--- command_decision (JSON) ---")
            print(json.dumps(info["command_decision"], indent=2, ensure_ascii=False))
    finally:
        env.close()


if __name__ == "__main__":
    main()
