#!/usr/bin/env python
"""Batch-run LAG scenarios and save per-episode metrics for paper experiments."""

from __future__ import annotations

import argparse
import csv
import json
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.benchmark.metrics import (  # noqa: E402
    EPISODE_CSV_FIELDS,
    episode_done,
    unpack_step_dones,
)
from scripts.benchmark.trace_metrics import (  # noqa: E402
    EVENT_CSV_FIELDS,
    MESSAGE_CSV_FIELDS,
    STEP_CSV_FIELDS,
    EpisodeTraceRecorder,
    append_csv_rows,
)

DEFAULT_SCENARIO = "5v5/NoWeapon/CommandAcceptance"


def _git_commit() -> str:
    try:
        return (
            subprocess.check_output(
                ["git", "rev-parse", "--short", "HEAD"],
                cwd=ROOT,
                stderr=subprocess.DEVNULL,
                text=True,
            )
            .strip()
        )
    except (subprocess.CalledProcessError, FileNotFoundError):
        return "unknown"


def create_env(config_name: str):
    from envs.JSBSim.utils.utils import parse_config

    task = str(getattr(parse_config(config_name), "task", ""))
    if task in {"multiplecombat", "multiplecombat_shoot", "hierarchical_multiplecombat", "hierarchical_multiplecombat_shoot"}:
        from envs.JSBSim.envs.multiplecombat_env import MultipleCombatEnv

        return MultipleCombatEnv(config_name)
    if task.startswith("singlecombat") or task.startswith("hierarchical_singlecombat"):
        from envs.JSBSim.envs.singlecombat_env import SingleCombatEnv

        return SingleCombatEnv(config_name)
    if task == "heading":
        from envs.JSBSim.envs.singlecontrol_env import SingleControlEnv

        return SingleControlEnv(config_name)
    raise NotImplementedError(f"Unsupported task '{task}' for scenario {config_name}")


def combat_snapshot(env) -> Dict[str, Any]:
    combat = env.system_configs.get_combat()
    keys = (
        "enable_sensor_system",
        "enable_communication",
        "enable_situation_awareness",
        "enable_formation_system",
        "enable_command_decision",
        "enable_action_blender",
        "action_high_level_weight",
        "enable_effectiveness_eval",
        "enable_battlefield_assessment",
        "enable_threat_assessment",
        "enable_path_planning",
        "comm_max_range_m",
    )
    return {key: getattr(combat, key, None) for key in keys}


def reset_env(env) -> np.ndarray:
    reset_result = env.reset()
    if isinstance(reset_result, tuple):
        return reset_result[0]
    return reset_result


def sample_actions(env, policy: str, rng: np.random.Generator) -> np.ndarray:
    if policy == "random":
        return np.array([env.action_space.sample() for _ in range(env.num_agents)])
    if policy == "zero":
        sample = env.action_space.sample()
        return np.zeros((env.num_agents, *np.asarray(sample).shape), dtype=np.asarray(sample).dtype)
    raise ValueError(f"Unknown action policy: {policy}")


def run_episode(
    env,
    *,
    action_policy: str,
    rng: np.random.Generator,
    max_steps: int,
    neural_policy: Optional[Any] = None,
    trace: Optional[EpisodeTraceRecorder] = None,
) -> Tuple[Dict[str, Any], EpisodeTraceRecorder, bool]:
    recorder = trace or EpisodeTraceRecorder(env, record_steps=False, record_events=False)
    obs = reset_env(env)
    if neural_policy is not None:
        neural_policy.reset_episode()
    terminated_early = False

    for _ in range(max_steps):
        if neural_policy is not None:
            actions = neural_policy.act(obs)
        else:
            actions = sample_actions(env, action_policy, rng)

        step_result = env.step(actions)
        if len(step_result) == 5:
            obs, rewards, dones, info = step_result[0], step_result[2], step_result[3], step_result[4]
        else:
            obs, rewards, dones, info = step_result

        recorder.observe_step(rewards, info, env)
        done_map = unpack_step_dones(env, dones)
        if episode_done(done_map, env.current_step, max_steps):
            terminated_early = any(done_map.values())
            break

    return recorder.last_info, recorder, terminated_early


def write_config(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def append_episode_row(csv_path: Path, row: dict, write_header: bool) -> None:
    csv_path.parent.mkdir(parents=True, exist_ok=True)
    with csv_path.open("a", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=EPISODE_CSV_FIELDS)
        if write_header:
            writer.writeheader()
        writer.writerow({key: row.get(key, "") for key in EPISODE_CSV_FIELDS})


def parse_seeds(seed_args: Iterable[str]) -> List[int]:
    seeds: List[int] = []
    for item in seed_args:
        if "-" in item and "," not in item:
            start, end = item.split("-", 1)
            seeds.extend(range(int(start), int(end) + 1))
        elif "," in item:
            seeds.extend(int(part) for part in item.split(","))
        else:
            seeds.append(int(item))
    return seeds


def main() -> None:
    parser = argparse.ArgumentParser(description="Batch benchmark for LAG paper experiments")
    parser.add_argument("--experiment-id", default="exp001", help="Experiment folder name")
    parser.add_argument("--method", default="rule_only", help="Method label for grouping results")
    parser.add_argument("--scenario", default=DEFAULT_SCENARIO, help="Scenario under envs/JSBSim/configs/")
    parser.add_argument("--seeds", nargs="+", default=["0", "1", "2", "3", "4"], help="Seeds: 0 1 2 or 0-4")
    parser.add_argument("--episodes", type=int, default=50, help="Episodes per seed")
    parser.add_argument(
        "--action-policy",
        choices=("random", "zero", "neural"),
        default="random",
        help="Action source: random/zero, or neural with --model-dir",
    )
    parser.add_argument("--model-dir", type=Path, default=None, help="Checkpoint dir (actor_latest.pt)")
    parser.add_argument(
        "--algorithm",
        choices=("auto", "ppo", "mappo"),
        default="auto",
        help="Policy algorithm when --action-policy neural",
    )
    parser.add_argument("--use-prior", action="store_true", help="Enable Beta prior for shoot tasks")
    parser.add_argument("--output-dir", type=Path, default=None, help="Default: experiments/<experiment-id>")
    parser.add_argument("--max-steps", type=int, default=None, help="Override scenario max_steps")
    parser.add_argument("--save-final-info", action="store_true", help="Save last-step info JSON per episode")
    parser.add_argument("--save-steps", action="store_true", help="Write steps.csv (step-level subsystem metrics)")
    parser.add_argument("--save-events", action="store_true", help="Write events.csv (discrete subsystem event flow)")
    parser.add_argument(
        "--save-messages",
        action="store_true",
        help="Write messages.csv (comm message log; implies --save-events)",
    )
    parser.add_argument(
        "--step-log-interval",
        type=int,
        default=1,
        help="Record one steps.csv row every N simulation steps (default: 1)",
    )
    args = parser.parse_args()

    if args.save_messages:
        args.save_events = True

    if args.action_policy == "neural" and args.model_dir is None:
        parser.error("--action-policy neural requires --model-dir")

    seeds = parse_seeds(args.seeds)
    output_dir = args.output_dir or (ROOT / "experiments" / args.experiment_id)
    output_dir.mkdir(parents=True, exist_ok=True)

    env = create_env(args.scenario)
    max_steps = args.max_steps or int(getattr(env, "max_steps", 1000))

    neural_policy = None
    model_dir_str = ""
    if args.action_policy == "neural":
        from scripts.benchmark.policy_loader import NeuralPolicyAdapter

        neural_policy = NeuralPolicyAdapter(
            env,
            args.model_dir,
            algorithm=args.algorithm,
            use_prior=args.use_prior,
        )
        model_dir_str = str(args.model_dir)

    experiment_config = {
        "experiment_id": args.experiment_id,
        "method": args.method,
        "scenario": args.scenario,
        "seeds": seeds,
        "episodes_per_seed": args.episodes,
        "action_policy": args.action_policy,
        "model_dir": model_dir_str,
        "algorithm": args.algorithm,
        "use_prior": bool(args.use_prior),
        "max_steps": max_steps,
        "date_utc": datetime.now(timezone.utc).isoformat(),
        "git_commit": _git_commit(),
        "combat_config": combat_snapshot(env),
        "notes": "Generated by scripts/benchmark/run_episodes.py",
    }
    write_config(output_dir / "config.json", experiment_config)

    combat = env.system_configs.get_combat()
    if not bool(getattr(combat, "enable_effectiveness_eval", False)):
        print(
            "WARNING: enable_effectiveness_eval is false. "
            "Kill/missile metrics may be empty; enable it in yaml for weapon scenarios.",
            file=sys.stderr,
        )

    master_csv = output_dir / "episodes.csv"
    if master_csv.exists():
        master_csv.unlink()
    master_steps_csv = output_dir / "steps.csv"
    master_events_csv = output_dir / "events.csv"
    master_messages_csv = output_dir / "messages.csv"
    for path in (master_steps_csv, master_events_csv, master_messages_csv):
        if path.exists():
            path.unlink()

    for seed in seeds:
        seed_dir = output_dir / "seeds" / f"seed{seed}"
        seed_dir.mkdir(parents=True, exist_ok=True)
        seed_config = dict(experiment_config)
        seed_config["seed"] = seed
        write_config(seed_dir / "config.json", seed_config)

        env.seed(seed)
        rng = np.random.default_rng(seed)
        print(f"[seed {seed}] running {args.episodes} episodes...", flush=True)

        for episode in range(args.episodes):
            trace = EpisodeTraceRecorder(
                env,
                step_interval=args.step_log_interval,
                record_steps=args.save_steps,
                record_events=args.save_events,
                record_messages=args.save_messages,
            )
            trace.set_episode_meta(
                experiment_id=args.experiment_id,
                method=args.method,
                scenario=args.scenario,
                seed=seed,
                episode=episode,
            )
            start = time.perf_counter()
            last_info, recorder, terminated_early = run_episode(
                env,
                action_policy=args.action_policy,
                rng=rng,
                max_steps=max_steps,
                neural_policy=neural_policy,
                trace=trace,
            )
            wall_time_s = time.perf_counter() - start
            row = recorder.build_row(
                experiment_id=args.experiment_id,
                method=args.method,
                scenario=args.scenario,
                seed=seed,
                episode=episode,
                action_policy=args.action_policy,
                wall_time_s=wall_time_s,
                terminated_early=terminated_early,
                model_dir=model_dir_str,
            )
            write_header = not master_csv.exists() or master_csv.stat().st_size == 0
            append_episode_row(master_csv, row, write_header=write_header)
            append_episode_row(seed_dir / "episodes.csv", row, write_header=episode == 0)

            if args.save_steps and recorder.step_rows:
                append_csv_rows(
                    master_steps_csv,
                    STEP_CSV_FIELDS,
                    recorder.step_rows,
                    write_header=not master_steps_csv.exists() or master_steps_csv.stat().st_size == 0,
                )
                append_csv_rows(
                    seed_dir / "steps.csv",
                    STEP_CSV_FIELDS,
                    recorder.step_rows,
                    write_header=episode == 0,
                )
            if args.save_events and recorder.event_rows:
                append_csv_rows(
                    master_events_csv,
                    EVENT_CSV_FIELDS,
                    recorder.event_rows,
                    write_header=not master_events_csv.exists() or master_events_csv.stat().st_size == 0,
                )
                append_csv_rows(
                    seed_dir / "events.csv",
                    EVENT_CSV_FIELDS,
                    recorder.event_rows,
                    write_header=episode == 0,
                )
            if args.save_messages and recorder.message_rows:
                append_csv_rows(
                    master_messages_csv,
                    MESSAGE_CSV_FIELDS,
                    recorder.message_rows,
                    write_header=not master_messages_csv.exists() or master_messages_csv.stat().st_size == 0,
                )
                append_csv_rows(
                    seed_dir / "messages.csv",
                    MESSAGE_CSV_FIELDS,
                    recorder.message_rows,
                    write_header=episode == 0,
                )

            if args.save_final_info:
                info_path = seed_dir / "final_info" / f"episode_{episode:04d}.json"
                info_path.parent.mkdir(parents=True, exist_ok=True)
                info_path.write_text(
                    json.dumps(last_info, indent=2, ensure_ascii=False, default=str) + "\n",
                    encoding="utf-8",
                )

    env.close()
    print(f"Saved {args.episodes * len(seeds)} rows to {master_csv}")


if __name__ == "__main__":
    main()
