"""Run AssessmentAcceptance scenario and print threat / battlefield / effectiveness snapshots."""

import argparse
import json
import os
import sys

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.realpath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from envs.JSBSim.envs.multiplecombat_env import MultipleCombatEnv


def _summarize_situation(info: dict) -> str:
    situation = info.get("situation") or {}
    if not situation:
        return "situation: (empty)"
    rows = []
    for uid, entry in sorted(situation.items()):
        rows.append(
            f"  {uid}: threat={entry.get('threat_level')} "
            f"score={entry.get('threat_score', 0.0):.2f} "
            f"imminent={entry.get('imminent_threat', False)} "
            f"top={len(entry.get('top_threats') or [])}"
        )
    return "situation:\n" + "\n".join(rows)


def _summarize_battlefield(info: dict, *, team_only: bool = True) -> str:
    battlefield = info.get("battlefield") or {}
    if not battlefield:
        return "battlefield: (empty)"
    rows = []
    for key, entry in sorted(battlefield.items()):
        if not isinstance(entry, dict) or "overall_score" not in entry:
            continue
        if team_only and key not in ("Red", "Blue", "Green", "Violet", "Orange"):
            continue
        force = entry.get("force") or {}
        rows.append(
            f"  {key}: advantage={entry.get('advantage')} "
            f"score={entry.get('overall_score', 0.0):.2f} "
            f"phase={entry.get('recommended_phase')} trend={entry.get('trend')} "
            f"ratio={force.get('numerical_ratio', 0.0):.2f}"
        )
    return "battlefield:\n" + "\n".join(rows) if rows else "battlefield: (no team blocks)"


def _summarize_effectiveness(info: dict) -> str:
    effectiveness = info.get("effectiveness") or {}
    if not effectiveness:
        return "effectiveness: (not reported this step)"
    summary = effectiveness.get("summary") or {}
    teams = effectiveness.get("teams") or {}
    team_lines = []
    for team, stats in sorted(teams.items()):
        team_lines.append(
            f"  {team}: kills={stats.get('kills', 0)} losses={stats.get('losses', 0)} "
            f"exchange={stats.get('exchange_ratio')} "
            f"avg_sa={stats.get('avg_sa_score', 0.0):.1f}"
        )
    return (
        "effectiveness:\n"
        f"  missiles_fired={summary.get('missiles_fired', 0)} "
        f"missile_eff={summary.get('missile_efficiency', 0.0):.2f} "
        f"first_shot_kill_rate={summary.get('first_shot_kill_rate', 0.0):.2f}\n"
        + "\n".join(team_lines)
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="LAG assessment acceptance demo")
    parser.add_argument(
        "--config",
        default="3v3/NoWeapon/AssessmentAcceptance",
        help="Scenario path under envs/JSBSim/configs/",
    )
    parser.add_argument("--steps", type=int, default=8, help="Random-action steps after reset")
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--json", action="store_true", help="Print last-step assessment JSON")
    args = parser.parse_args()

    env = MultipleCombatEnv(args.config)
    env.seed(args.seed)
    try:
        env.reset()
        combat = env.system_configs.get_combat()
        print(f"config={args.config}")
        print(f"enable_threat_assessment={getattr(combat, 'enable_threat_assessment', False)}")
        print(f"enable_battlefield_assessment={getattr(combat, 'enable_battlefield_assessment', False)}")
        print(f"enable_effectiveness_eval={getattr(combat, 'enable_effectiveness_eval', False)}")
        print(f"command_use_battlefield_assessment={getattr(combat, 'command_use_battlefield_assessment', False)}")
        print(
            "note: NoWeapon → missiles_fired=0; "
            "ShootMissile Direct → use AssessmentAcceptanceDirect (no torch); "
            "hierarchical training → AssessmentAcceptance + baseline_model.pt"
        )

        info = {}
        prev_sig = None
        for step in range(args.steps):
            actions = np.array([env.action_space.sample() for _ in range(env.num_agents)])
            _, _, _, _, info = env.step(actions)
            sig = (
                info.get("situation", {}).get("A0100", {}).get("threat_score"),
                info.get("battlefield", {}).get("Red", {}).get("overall_score"),
            )
            delta = "" if prev_sig is None or sig != prev_sig else " (unchanged)"
            prev_sig = sig
            print(f"\n--- step {step + 1}{delta} ---", flush=True)
            print(_summarize_situation(info), flush=True)
            print(_summarize_battlefield(info), flush=True)
            print(_summarize_effectiveness(info), flush=True)

        if args.json:
            payload = {
                "situation": info.get("situation"),
                "battlefield": info.get("battlefield"),
                "effectiveness": info.get("effectiveness"),
            }
            print("\n--- assessment JSON ---")
            print(json.dumps(payload, indent=2, default=str))
    finally:
        env.close()


if __name__ == "__main__":
    main()
