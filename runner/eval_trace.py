"""Training eval hook: record subsystem step/event CSV + log aggregated metrics."""

from __future__ import annotations

import logging
import os
from typing import Any, Dict, List, Optional

import numpy as np

from scripts.benchmark.metrics import EPISODE_CSV_FIELDS
from scripts.benchmark.trace_metrics import (
    EVENT_CSV_FIELDS,
    MESSAGE_CSV_FIELDS,
    STEP_CSV_FIELDS,
    EpisodeTraceRecorder,
    append_csv_rows,
    summarize_eval_metrics,
)

EVAL_STEP_CSV_FIELDS = ("train_step", "eval_env_index", *STEP_CSV_FIELDS)
EVAL_EVENT_CSV_FIELDS = ("train_step", "eval_env_index", *EVENT_CSV_FIELDS)
EVAL_MESSAGE_CSV_FIELDS = ("train_step", "eval_env_index", *MESSAGE_CSV_FIELDS)
EVAL_EPISODE_CSV_FIELDS = ("train_step", "eval_env_index", *EPISODE_CSV_FIELDS)


def _info_dict(raw_info: Any) -> dict:
    if isinstance(raw_info, dict):
        return raw_info
    if hasattr(raw_info, "item"):
        try:
            value = raw_info.item()
            if isinstance(value, dict):
                return value
        except (ValueError, TypeError):
            pass
    return {}


class EvalTraceManager:
    """Collect subsystem traces during Runner.eval() and write under save_dir/eval_trace/."""

    def __init__(self, runner):
        self.runner = runner
        args = runner.all_args
        self.enabled = bool(getattr(args, "eval_trace", False)) and bool(runner.use_eval)
        self.save_steps = self.enabled
        self.save_events = self.enabled
        self.save_messages = self.enabled and bool(getattr(args, "eval_save_messages", False))
        self.record_steps = self.enabled
        self.step_interval = max(1, int(getattr(args, "eval_step_log_interval", 1)))
        self.output_dir = os.path.join(runner.save_dir, "eval_trace")
        self.train_step = 0
        self._recorders: List[Optional[EpisodeTraceRecorder]] = []
        self._episode_indices: List[int] = []
        self._episode_rows: List[Dict[str, Any]] = []
        self._step_rows: List[Dict[str, Any]] = []

    def begin_eval(self, train_step: int) -> None:
        if not self.enabled:
            return
        self.train_step = int(train_step)
        self._episode_rows = []
        self._step_rows = []
        n_envs = self.runner.n_eval_rollout_threads
        self._episode_indices = [0] * n_envs
        self._recorders = [self._new_recorder(env_idx, 0) for env_idx in range(n_envs)]

    def _env_at(self, env_idx: int):
        return self.runner.eval_envs.envs[env_idx]

    def _new_recorder(self, env_idx: int, episode_idx: int) -> EpisodeTraceRecorder:
        env = self._env_at(env_idx)
        recorder = EpisodeTraceRecorder(
            env,
            step_interval=self.step_interval,
            record_steps=self.record_steps,
            record_events=self.save_events,
            record_messages=self.save_messages,
        )
        recorder.set_episode_meta(
            experiment_id=self.runner.experiment_name,
            method="eval",
            scenario=self.runner.all_args.scenario_name,
            seed=int(self.runner.all_args.seed),
            episode=int(episode_idx),
        )
        return recorder

    def observe_env(self, env_idx: int, rewards, info) -> None:
        if not self.enabled:
            return
        recorder = self._recorders[env_idx]
        if recorder is None:
            return
        info_dict = _info_dict(info)
        recorder.observe_step(rewards, info_dict, self._env_at(env_idx))

    def finish_episode(self, env_idx: int, *, terminated_early: bool = True) -> None:
        if not self.enabled:
            return
        recorder = self._recorders[env_idx]
        if recorder is None:
            return

        row = recorder.build_row(
            experiment_id=self.runner.experiment_name,
            method="eval",
            scenario=self.runner.all_args.scenario_name,
            seed=int(self.runner.all_args.seed),
            episode=int(self._episode_indices[env_idx]),
            action_policy="neural",
            wall_time_s=0.0,
            terminated_early=terminated_early,
            model_dir=self.runner.save_dir,
        )
        row["train_step"] = self.train_step
        row["eval_env_index"] = env_idx
        self._episode_rows.append(row)

        if recorder.step_rows:
            tagged_steps = [
                {**step_row, "train_step": self.train_step, "eval_env_index": env_idx}
                for step_row in recorder.step_rows
            ]
            self._step_rows.extend(tagged_steps)
            if self.save_steps:
                self._append_rows(
                    "steps.csv",
                    EVAL_STEP_CSV_FIELDS,
                    tagged_steps,
                )
        if self.save_events and recorder.event_rows:
            self._append_rows(
                "events.csv",
                EVAL_EVENT_CSV_FIELDS,
                [
                    {**event_row, "train_step": self.train_step, "eval_env_index": env_idx}
                    for event_row in recorder.event_rows
                ],
            )
        if self.save_messages and recorder.message_rows:
            self._append_rows(
                "messages.csv",
                EVAL_MESSAGE_CSV_FIELDS,
                [
                    {**message_row, "train_step": self.train_step, "eval_env_index": env_idx}
                    for message_row in recorder.message_rows
                ],
            )
        self._append_rows("episodes.csv", EVAL_EPISODE_CSV_FIELDS, [row])

        self._episode_indices[env_idx] += 1
        self._recorders[env_idx] = self._new_recorder(env_idx, self._episode_indices[env_idx])

    def on_env_reset(self, env_indices: Optional[List[int]] = None) -> None:
        """Finalize in-progress episodes before an external eval env reset."""
        if not self.enabled:
            return
        indices = env_indices if env_indices is not None else list(range(len(self._recorders)))
        for env_idx in indices:
            self.finish_episode(env_idx, terminated_early=False)

    def end_eval(self) -> Dict[str, float]:
        if not self.enabled:
            return {}
        for env_idx, recorder in enumerate(self._recorders):
            if recorder is None:
                continue
            if recorder.step_rows or recorder.event_rows or recorder.accumulator.last_info:
                self.finish_episode(env_idx, terminated_early=False)
        metrics = summarize_eval_metrics(self._episode_rows, self._step_rows)
        if metrics:
            logging.info(
                " eval subsystem metrics (%d keys): %s ...",
                len(metrics),
                ", ".join(f"{key}={value:.4g}" for key, value in sorted(metrics.items())[:4]),
            )
        return metrics

    def _append_rows(self, filename: str, fieldnames, rows: List[Dict[str, Any]]) -> None:
        if not rows:
            return
        os.makedirs(self.output_dir, exist_ok=True)
        path = os.path.join(self.output_dir, filename)
        write_header = not os.path.exists(path) or os.path.getsize(path) == 0
        append_csv_rows(path, fieldnames, rows, write_header=write_header)
