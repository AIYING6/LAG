"""Step-level and event-level trace extraction for benchmark / training observability."""

from __future__ import annotations

import json
from typing import Any, Dict, Iterable, List, Optional, Set, Tuple

import numpy as np

from scripts.benchmark.metrics import (
    EPISODE_CSV_FIELDS,
    EpisodeAccumulator,
    _battlefield_team,
    _command_confidence,
    _command_plan_progress,
    _comm_link_stats,
    _count_reposition_step,
    _formation_step_stats,
    _is_engage_action,
    _iter_comm_messages,
    _mean_track_count,
    unpack_step_rewards,
)

# Episode-level extensions (appended to EPISODE_CSV_FIELDS in metrics.py).
EPISODE_TRACE_FIELDS: Tuple[str, ...] = (
    "mean_threat_score",
    "imminent_threat_step_ratio",
    "comm_degraded_ratio",
    "mesh_reachable_mean",
    "shared_aircraft_count_mean",
    "path_planning_active_ratio",
)

STEP_CSV_FIELDS: Tuple[str, ...] = (
    "experiment_id",
    "method",
    "scenario",
    "seed",
    "episode",
    "step",
    "sim_time_s",
    # rewards
    "reward_ego_step",
    "reward_enm_step",
    "reward_ego_cum",
    "reward_enm_cum",
    # perception
    "mean_track_count",
    "shared_aircraft_count_mean",
    "local_contact_count_mean",
    "mean_threat_score",
    "max_threat_score",
    "imminent_threat_count",
    # communication
    "comm_link_up_ratio",
    "comm_degraded_ratio",
    "comm_down_ratio",
    "comm_avg_latency_ms",
    "comm_mesh_size_mean",
    "comm_partners_mean",
    "track_share_step",
    "comm_message_count",
    "comm_event_step",
    # formation
    "formation_spacing_error_mean",
    "formation_in_formation_ratio",
    "formation_event_step",
    # command
    "plan_progress_mean",
    "plan_progress_max",
    "mean_decision_confidence",
    "command_decision_count",
    "engage_flag",
    "reposition_step",
    # path planning
    "path_planning_active_count",
    # assessment E2
    "red_battlefield_score",
    "blue_battlefield_score",
    "red_battlefield_advantage",
    "blue_battlefield_advantage",
    # assessment E3 (when reported at step)
    "missiles_fired",
    "missiles_hit",
    "red_surviving",
    "blue_surviving",
    # weapons
    "launch_attempt_step",
    "launch_success_step",
    "launch_failure_step",
)

EVENT_CSV_FIELDS: Tuple[str, ...] = (
    "experiment_id",
    "method",
    "scenario",
    "seed",
    "episode",
    "step",
    "sim_time_s",
    "subsystem",
    "event_type",
    "source_uid",
    "target_uid",
    "detail",
)

MESSAGE_CSV_FIELDS: Tuple[str, ...] = (
    "experiment_id",
    "method",
    "scenario",
    "seed",
    "episode",
    "step",
    "sim_time_s",
    "agent_uid",
    "msg_type",
    "category",
    "direction",
    "source_uid",
    "dest_uid",
    "latency_ms",
    "priority",
    "status",
)


def _sim_time_s(env, info: dict) -> float:
    step = int(info.get("current_step", getattr(env, "current_step", 0)))
    interval = float(getattr(env, "time_interval", 0.2))
    return round(step * interval, 4)


def _situation_stats(info: dict) -> Tuple[List[float], int, List[int], List[int]]:
    situation = info.get("situation") or {}
    scores: List[float] = []
    imminent = 0
    shared_counts: List[int] = []
    local_counts: List[int] = []
    if not isinstance(situation, dict):
        return scores, imminent, shared_counts, local_counts
    for entry in situation.values():
        if not isinstance(entry, dict):
            continue
        if "threat_score" in entry:
            scores.append(float(entry.get("threat_score", 0.0)))
        if bool(entry.get("imminent_threat", False)):
            imminent += 1
        if "shared_aircraft_count" in entry:
            shared_counts.append(int(entry.get("shared_aircraft_count", 0)))
        if "local_contact_count" in entry:
            local_counts.append(int(entry.get("local_contact_count", 0)))
    return scores, imminent, shared_counts, local_counts


def _comm_state_ratios(info: dict) -> Tuple[Optional[float], Optional[float], Optional[float], Optional[float], Optional[float]]:
    network = info.get("comm_network") or {}
    if not isinstance(network, dict) or not network:
        return None, None, None, None, None
    up = degraded = down = 0
    mesh_sizes: List[int] = []
    partner_sizes: List[int] = []
    for entry in network.values():
        if not isinstance(entry, dict):
            continue
        state = str(entry.get("link_state", "up")).lower()
        if state == "up":
            up += 1
        elif state == "degraded":
            degraded += 1
        else:
            down += 1
        mesh_sizes.append(len(entry.get("mesh_reachable") or []))
        partner_sizes.append(len(entry.get("partners_reachable") or []))
    total = len(network)
    return (
        up / total,
        degraded / total,
        down / total,
        float(np.mean(mesh_sizes)) if mesh_sizes else 0.0,
        float(np.mean(partner_sizes)) if partner_sizes else 0.0,
    )


def _path_planning_active_count(info: dict) -> int:
    snapshot = info.get("path_planning") or {}
    if not isinstance(snapshot, dict):
        return 0
    active = 0
    for entry in snapshot.values():
        if not isinstance(entry, dict):
            continue
        path_info = entry.get("path") or {}
        if isinstance(path_info, dict) and int(path_info.get("waypoint_count", 0)) > 0:
            active += 1
    return active


def _track_share_step_count(info: dict) -> int:
    return sum(
        1
        for message in _iter_comm_messages(info)
        if str(message.get("type", "")).upper() == "TRACK_SHARE"
    )


def _effectiveness_snapshot(info: dict) -> Dict[str, Any]:
    effectiveness = info.get("effectiveness") or {}
    summary = effectiveness.get("summary") or {}
    teams = effectiveness.get("teams") or {}
    red = teams.get("Red") or {}
    blue = teams.get("Blue") or {}
    return {
        "missiles_fired": int(summary.get("missiles_fired", 0)),
        "missiles_hit": int(summary.get("missiles_hit", 0)),
        "red_surviving": int(red.get("surviving_agents", 0)),
        "blue_surviving": int(blue.get("surviving_agents", 0)),
    }


def _detail_json(payload: Any) -> str:
    try:
        return json.dumps(payload, ensure_ascii=False, default=str, sort_keys=True)
    except (TypeError, ValueError):
        return str(payload)


class EpisodeTraceRecorder:
    """Episode accumulator plus optional step/event/message traces."""

    def __init__(
        self,
        env,
        *,
        step_interval: int = 1,
        record_steps: bool = True,
        record_events: bool = True,
        record_messages: bool = False,
    ):
        self.env = env
        self.step_interval = max(1, int(step_interval))
        self.record_steps = record_steps
        self.record_events = record_events
        self.record_messages = record_messages
        self.accumulator = EpisodeAccumulator(env)
        self._reward_ego_cum = 0.0
        self._reward_enm_cum = 0.0
        self._message_ids: Set[str] = set()
        self._processed_launch_ids: Set[int] = set()
        self._last_launch_flags: Tuple[int, int, int] = (0, 0, 0)
        self._step_rows: List[Dict[str, Any]] = []
        self._event_rows: List[Dict[str, Any]] = []
        self._message_rows: List[Dict[str, Any]] = []
        self._episode_meta: Dict[str, Any] = {}

    @property
    def last_info(self) -> Dict[str, Any]:
        return self.accumulator.last_info

    def observe_step(self, rewards_packed, info: dict, env=None) -> None:
        env = env or self.env
        self.accumulator.observe_step(rewards_packed, info, env)

        rewards = unpack_step_rewards(env, rewards_packed)
        reward_ego = sum(rewards.get(uid, 0.0) for uid in getattr(env, "ego_ids", []))
        reward_enm = sum(rewards.get(uid, 0.0) for uid in getattr(env, "enm_ids", []))
        self._reward_ego_cum += reward_ego
        self._reward_enm_cum += reward_enm

        step = int(info.get("current_step", getattr(env, "current_step", 0)))
        self._last_launch_flags = self._consume_launch_flags(env)
        if self.record_events or self.record_messages:
            self._extract_events(info, env, step)
        if self.record_steps and (step % self.step_interval == 0 or step == 0):
            self._step_rows.append(
                self._build_step_row(
                    info,
                    env,
                    step=step,
                    reward_ego_step=reward_ego,
                    reward_enm_step=reward_enm,
                )
            )

    def set_episode_meta(self, **kwargs) -> None:
        self._episode_meta.update(kwargs)

    def _build_step_row(
        self,
        info: dict,
        env,
        *,
        step: int,
        reward_ego_step: float,
        reward_enm_step: float,
    ) -> Dict[str, Any]:
        threat_scores, imminent, shared_counts, local_counts = _situation_stats(info)
        up_ratio, deg_ratio, down_ratio, mesh_mean, partners_mean = _comm_state_ratios(info)
        link_up, latency = _comm_link_stats(info)
        if up_ratio is None and link_up is not None:
            up_ratio = link_up
        deviations, in_formation_ratio = _formation_step_stats(info)
        plan_mean, plan_max = _command_plan_progress(info.get("command_decision"))
        command_decision = info.get("command_decision") or {}
        decisions = len(command_decision) if isinstance(command_decision, dict) else 0
        engage_flag = int(
            any(
                _is_engage_action(entry.get("recommended_action", ""))
                for entry in (command_decision.values() if isinstance(command_decision, dict) else [])
                if isinstance(entry, dict)
            )
        )
        battlefield = info.get("battlefield") or {}
        red_bf = _battlefield_team(battlefield, "Red")
        blue_bf = _battlefield_team(battlefield, "Blue")
        eff = _effectiveness_snapshot(info)
        launch_attempt, launch_success, launch_failure = self._last_launch_flags

        track_count = _mean_track_count(info)
        comm_events = info.get("comm_events") or []
        comm_event_step = len(comm_events) if isinstance(comm_events, list) else 0
        formation_events = info.get("formation_events") or []
        formation_event_step = len(formation_events) if isinstance(formation_events, list) else 0

        row = {
            **self._episode_meta,
            "step": step,
            "sim_time_s": _sim_time_s(env, info),
            "reward_ego_step": round(float(reward_ego_step), 6),
            "reward_enm_step": round(float(reward_enm_step), 6),
            "reward_ego_cum": round(float(self._reward_ego_cum), 6),
            "reward_enm_cum": round(float(self._reward_enm_cum), 6),
            "mean_track_count": round(track_count, 4) if track_count is not None else "",
            "shared_aircraft_count_mean": round(float(np.mean(shared_counts)), 4) if shared_counts else "",
            "local_contact_count_mean": round(float(np.mean(local_counts)), 4) if local_counts else "",
            "mean_threat_score": round(float(np.mean(threat_scores)), 6) if threat_scores else "",
            "max_threat_score": round(float(np.max(threat_scores)), 6) if threat_scores else "",
            "imminent_threat_count": int(imminent),
            "comm_link_up_ratio": round(float(up_ratio), 6) if up_ratio is not None else "",
            "comm_degraded_ratio": round(float(deg_ratio), 6) if deg_ratio is not None else "",
            "comm_down_ratio": round(float(down_ratio), 6) if down_ratio is not None else "",
            "comm_avg_latency_ms": round(float(latency), 4) if latency is not None else "",
            "comm_mesh_size_mean": round(float(mesh_mean), 4) if mesh_mean is not None else "",
            "comm_partners_mean": round(float(partners_mean), 4) if partners_mean is not None else "",
            "track_share_step": _track_share_step_count(info),
            "comm_message_count": sum(
                len(entries) for entries in (info.get("comm_messages") or {}).values()
                if isinstance(entries, list)
            ),
            "comm_event_step": comm_event_step,
            "formation_spacing_error_mean": round(float(np.mean(deviations)), 4) if deviations else "",
            "formation_in_formation_ratio": round(float(in_formation_ratio), 6) if deviations or in_formation_ratio > 0 else "",
            "formation_event_step": formation_event_step,
            "plan_progress_mean": round(plan_mean, 6),
            "plan_progress_max": round(plan_max, 6),
            "mean_decision_confidence": round(_command_confidence(command_decision), 6) if decisions else "",
            "command_decision_count": int(decisions),
            "engage_flag": engage_flag,
            "reposition_step": _count_reposition_step(info),
            "path_planning_active_count": _path_planning_active_count(info),
            "red_battlefield_score": round(float(red_bf.get("overall_score", 0.0)), 6) if red_bf else "",
            "blue_battlefield_score": round(float(blue_bf.get("overall_score", 0.0)), 6) if blue_bf else "",
            "red_battlefield_advantage": red_bf.get("advantage", "") if red_bf else "",
            "blue_battlefield_advantage": blue_bf.get("advantage", "") if blue_bf else "",
            "missiles_fired": eff["missiles_fired"],
            "missiles_hit": eff["missiles_hit"],
            "red_surviving": eff["red_surviving"],
            "blue_surviving": eff["blue_surviving"],
            "launch_attempt_step": launch_attempt,
            "launch_success_step": launch_success,
            "launch_failure_step": launch_failure,
        }
        return {key: row.get(key, "") for key in STEP_CSV_FIELDS}

    def _consume_launch_flags(self, env) -> Tuple[int, int, int]:
        weapon_system = getattr(env, "_weapon_system", None)
        if weapon_system is None:
            return 0, 0, 0
        result = getattr(weapon_system, "last_launch_result", None)
        if result is None:
            return 0, 0, 0
        result_id = id(result)
        if result_id in self._processed_launch_ids:
            return 0, 0, 0
        self._processed_launch_ids.add(result_id)
        if result.success:
            return 1, 1, 0
        return 1, 0, 1

    def _extract_events(self, info: dict, env, step: int) -> None:
        meta = {
            **self._episode_meta,
            "step": step,
            "sim_time_s": _sim_time_s(env, info),
        }

        for message in _iter_comm_messages(info):
            msg_key = str(
                message.get("msg_id")
                or f"{message.get('type')}:{message.get('source_uid')}:{message.get('dest_uid')}:{message.get('timestamp_s')}:{step}"
            )
            if msg_key in self._message_ids:
                continue
            self._message_ids.add(msg_key)
            msg_type = str(message.get("type", "")).upper()
            source_uid = str(message.get("source_uid") or message.get("source") or "")
            dest_uid = str(message.get("dest_uid") or message.get("dest") or "")
            if self.record_events:
                self._event_rows.append(
                    {
                        **meta,
                        "subsystem": "communication",
                        "event_type": msg_type or "COMM_MESSAGE",
                        "source_uid": source_uid,
                        "target_uid": dest_uid,
                        "detail": _detail_json(message.get("payload") or {}),
                    }
                )
            if self.record_messages:
                self._message_rows.append(
                    {
                        **meta,
                        "agent_uid": dest_uid or source_uid,
                        "msg_type": msg_type,
                        "category": str(message.get("category", "")),
                        "direction": str(message.get("direction", "")),
                        "source_uid": source_uid,
                        "dest_uid": dest_uid,
                        "latency_ms": message.get("latency_ms", ""),
                        "priority": message.get("priority", ""),
                        "status": message.get("status", ""),
                    }
                )

        for event in info.get("comm_events") or []:
            if not isinstance(event, dict):
                continue
            self._event_rows.append(
                {
                    **meta,
                    "subsystem": "communication",
                    "event_type": str(event.get("type", "comm_event")).upper(),
                    "source_uid": str(event.get("uid", "")),
                    "target_uid": "",
                    "detail": _detail_json(event),
                }
            )

        for event in info.get("formation_events") or []:
            if not isinstance(event, dict):
                continue
            self._event_rows.append(
                {
                    **meta,
                    "subsystem": "formation",
                    "event_type": str(event.get("type", "formation_event")).upper(),
                    "source_uid": str(event.get("formation_id", "")),
                    "target_uid": str(event.get("new_leader", event.get("old_leader", ""))),
                    "detail": _detail_json(event),
                }
            )

        for action in info.get("command_reposition") or []:
            if not isinstance(action, dict):
                continue
            self._event_rows.append(
                {
                    **meta,
                    "subsystem": "command",
                    "event_type": "REPOSITION",
                    "source_uid": str(action.get("uid", action.get("agent_uid", ""))),
                    "target_uid": str(action.get("target_uid", "")),
                    "detail": _detail_json(action),
                }
            )

        decisions = info.get("command_decision") or {}
        if isinstance(decisions, dict):
            for uid, entry in decisions.items():
                if not isinstance(entry, dict):
                    continue
                action = str(entry.get("recommended_action", ""))
                if not action:
                    continue
                self._event_rows.append(
                    {
                        **meta,
                        "subsystem": "command",
                        "event_type": "COMMAND_DECISION",
                        "source_uid": str(uid),
                        "target_uid": str(entry.get("target_uid", "")),
                        "detail": _detail_json(
                            {
                                "recommended_action": action,
                                "confidence": entry.get("confidence"),
                                "plan_progress": (entry.get("execution_metrics") or {}).get("plan_progress"),
                            }
                        ),
                    }
                )

        _, imminent, _, _ = _situation_stats(info)
        if imminent > 0:
            self._event_rows.append(
                {
                    **meta,
                    "subsystem": "assessment",
                    "event_type": "IMMINENT_THREAT",
                    "source_uid": "",
                    "target_uid": "",
                    "detail": _detail_json({"count": imminent}),
                }
            )

        launch_attempt, launch_success, _launch_failure = self._last_launch_flags
        if launch_attempt:
            self._event_rows.append(
                {
                    **meta,
                    "subsystem": "weapon",
                    "event_type": "LAUNCH_SUCCESS" if launch_success else "LAUNCH_FAILURE",
                    "source_uid": "",
                    "target_uid": "",
                    "detail": "",
                }
            )

        path_snapshot = info.get("path_planning") or {}
        if isinstance(path_snapshot, dict):
            for uid, entry in path_snapshot.items():
                if not isinstance(entry, dict):
                    continue
                path_info = entry.get("path") or {}
                if isinstance(path_info, dict) and path_info.get("replan_needed"):
                    self._event_rows.append(
                        {
                            **meta,
                            "subsystem": "path_planning",
                            "event_type": "PATH_REPLAN_NEEDED",
                            "source_uid": str(uid),
                            "target_uid": "",
                            "detail": _detail_json(path_info),
                        }
                    )

    def episode_trace_aggregates(self) -> Dict[str, Any]:
        if not self._step_rows:
            return {key: "" for key in EPISODE_TRACE_FIELDS}

        def _col(name: str) -> List[float]:
            values = []
            for row in self._step_rows:
                value = row.get(name, "")
                if value == "":
                    continue
                try:
                    values.append(float(value))
                except (TypeError, ValueError):
                    continue
            return values

        threat = _col("mean_threat_score")
        imminent = _col("imminent_threat_count")
        degraded = _col("comm_degraded_ratio")
        mesh = _col("comm_mesh_size_mean")
        shared = _col("shared_aircraft_count_mean")
        path_active = _col("path_planning_active_count")

        imminent_ratio = 0.0
        if imminent:
            imminent_ratio = sum(1 for value in imminent if value > 0) / len(imminent)

        path_ratio = 0.0
        if path_active:
            agents = max(int(getattr(self.env, "num_agents", 1)), 1)
            path_ratio = float(np.mean(path_active)) / agents

        return {
            "mean_threat_score": round(float(np.mean(threat)), 6) if threat else "",
            "imminent_threat_step_ratio": round(imminent_ratio, 6) if imminent else "",
            "comm_degraded_ratio": round(float(np.mean(degraded)), 6) if degraded else "",
            "mesh_reachable_mean": round(float(np.mean(mesh)), 4) if mesh else "",
            "shared_aircraft_count_mean": round(float(np.mean(shared)), 4) if shared else "",
            "path_planning_active_ratio": round(path_ratio, 6) if path_active else "",
        }

    def build_row(self, **kwargs) -> Dict[str, Any]:
        row = self.accumulator.build_row(**kwargs)
        row.update(self.episode_trace_aggregates())
        return row

    @property
    def step_rows(self) -> List[Dict[str, Any]]:
        return list(self._step_rows)

    @property
    def event_rows(self) -> List[Dict[str, Any]]:
        return list(self._event_rows)

    @property
    def message_rows(self) -> List[Dict[str, Any]]:
        return list(self._message_rows)


def append_csv_rows(
    csv_path,
    fieldnames: Iterable[str],
    rows: List[Dict[str, Any]],
    *,
    write_header: bool,
) -> None:
    import csv
    from pathlib import Path

    path = Path(csv_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(fieldnames))
        if write_header:
            writer.writeheader()
        for row in rows:
            writer.writerow({key: row.get(key, "") for key in fieldnames})


EVAL_METRIC_SKIP_KEYS: frozenset = frozenset(
    {
        "experiment_id",
        "method",
        "scenario",
        "seed",
        "episode",
        "action_policy",
        "model_dir",
        "train_step",
        "eval_env_index",
        "termination_reason",
        "mission_outcome",
        "red_battlefield_advantage",
        "blue_battlefield_advantage",
    }
)

EVAL_STEP_METRIC_SKIP_KEYS: frozenset = frozenset(
    {
        *EVAL_METRIC_SKIP_KEYS,
        "step",
        "sim_time_s",
    }
)


def _numeric_metric_keys(field_names: Iterable[str], skip: frozenset) -> Tuple[str, ...]:
    return tuple(key for key in field_names if key not in skip)


# All numeric episode columns → eval/subsystem/{key}
EVAL_EPISODE_METRIC_KEYS: Tuple[str, ...] = _numeric_metric_keys(
    EPISODE_CSV_FIELDS, EVAL_METRIC_SKIP_KEYS
)

# Step-only numeric columns (not already in episodes.csv)
EVAL_STEP_ONLY_METRIC_KEYS: Tuple[str, ...] = tuple(
    key
    for key in _numeric_metric_keys(STEP_CSV_FIELDS, EVAL_STEP_METRIC_SKIP_KEYS)
    if key not in EPISODE_CSV_FIELDS
)


def _mean_numeric(rows: List[Dict[str, Any]], key: str) -> Optional[float]:
    values: List[float] = []
    for row in rows:
        value = row.get(key, "")
        if value in ("", None):
            continue
        try:
            values.append(float(value))
        except (TypeError, ValueError):
            continue
    if not values:
        return None
    return float(np.mean(values))


def summarize_eval_metrics(
    episode_rows: List[Dict[str, Any]],
    step_rows: Optional[List[Dict[str, Any]]] = None,
) -> Dict[str, float]:
    """Aggregate eval episode + step rows into SwanLab / metrics.csv keys."""
    metrics: Dict[str, float] = {}

    for key in EVAL_EPISODE_METRIC_KEYS:
        mean_value = _mean_numeric(episode_rows, key)
        if mean_value is not None:
            metrics[f"eval/subsystem/{key}"] = mean_value

    if step_rows:
        for key in EVAL_STEP_ONLY_METRIC_KEYS:
            mean_value = _mean_numeric(step_rows, key)
            if mean_value is not None:
                metrics[f"eval/subsystem/{key}"] = mean_value

    return metrics


def summarize_eval_episode_rows(episode_rows: List[Dict[str, Any]]) -> Dict[str, float]:
    """Backward-compatible wrapper (episode-level only)."""
    return summarize_eval_metrics(episode_rows)
