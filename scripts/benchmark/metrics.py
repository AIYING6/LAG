"""Extract per-episode metrics from LAG env step info for paper experiments."""

from __future__ import annotations

from typing import Any, Dict, List, Mapping, Optional, Set, Tuple

import numpy as np

# Columns written to episodes.csv (order matters for stable diffs).
EPISODE_CSV_FIELDS: Tuple[str, ...] = (
    # identifiers
    "experiment_id",
    "method",
    "scenario",
    "seed",
    "episode",
    "action_policy",
    "model_dir",
    # episode outcome
    "episode_steps",
    "wall_time_s",
    "steps_per_second",
    "terminated_early",
    "termination_reason",
    # rewards
    "total_reward_ego",
    "total_reward_enm",
    # survival / kills
    "red_surviving",
    "blue_surviving",
    "red_kills",
    "blue_kills",
    "red_losses",
    "blue_losses",
    # weapons / effectiveness
    "missiles_fired",
    "missiles_hit",
    "missile_efficiency",
    "first_shot_kill_rate",
    "mission_outcome",
    "engagement_event_count",
    "launch_attempts",
    "launch_failures",
    "launch_fail_rate",
    "launch_out_of_range_count",
    "launch_cooldown_count",
    "red_detection_count",
    "blue_detection_count",
    # command / task
    "plan_progress_mean",
    "plan_progress_max",
    "reposition_count",
    "mean_decision_confidence",
    "engage_step_ratio",
    "comm_rtb_count",
    # communication
    "comm_link_up_ratio",
    "comm_avg_latency_ms",
    "track_share_count",
    # formation
    "formation_spacing_error_mean",
    "formation_in_formation_ratio",
    "formation_event_count",
    # assessment
    "mean_track_count",
    "red_battlefield_score",
    "blue_battlefield_score",
    "red_battlefield_advantage",
    "blue_battlefield_advantage",
    # trace aggregates (--save-steps)
    "mean_threat_score",
    "imminent_threat_step_ratio",
    "comm_degraded_ratio",
    "mesh_reachable_mean",
    "shared_aircraft_count_mean",
    "path_planning_active_ratio",
)

SUMMARY_METRICS: Tuple[str, ...] = (
    "episode_steps",
    "wall_time_s",
    "steps_per_second",
    "total_reward_ego",
    "total_reward_enm",
    "red_surviving",
    "blue_surviving",
    "red_kills",
    "blue_kills",
    "missile_efficiency",
    "first_shot_kill_rate",
    "launch_fail_rate",
    "plan_progress_mean",
    "reposition_count",
    "mean_decision_confidence",
    "engage_step_ratio",
    "comm_rtb_count",
    "comm_link_up_ratio",
    "formation_spacing_error_mean",
    "formation_in_formation_ratio",
    "mean_track_count",
    "red_battlefield_score",
    "blue_battlefield_score",
    "mean_threat_score",
    "comm_degraded_ratio",
    "mesh_reachable_mean",
    "shared_aircraft_count_mean",
)

ENGAGE_ACTIONS = frozenset({"engage", "attack", "weapons_free"})


def _team_color(agent) -> str:
    return str(getattr(agent, "color", "Unknown"))


def _count_alive_by_color(env) -> Dict[str, int]:
    counts: Dict[str, int] = {}
    for agent in env.agents.values():
        color = _team_color(agent)
        counts.setdefault(color, 0)
        if getattr(agent, "is_alive", True):
            counts[color] += 1
    return counts


def _team_stats(effectiveness: Optional[dict], team: str) -> Dict[str, Any]:
    if not effectiveness:
        return {}
    teams = effectiveness.get("teams") or {}
    return teams.get(team) or {}


def _team_detection_count(effectiveness: Optional[dict], team: str) -> int:
    if not effectiveness:
        return 0
    agents = effectiveness.get("agents") or {}
    total = 0
    for record in agents.values():
        if str(record.get("team", "")) == team:
            total += int(record.get("detection_count", 0))
    return total


def _battlefield_team(battlefield: Optional[dict], team: str) -> Dict[str, Any]:
    if not battlefield:
        return {}
    payload = battlefield.get(team)
    if isinstance(payload, dict):
        return payload
    return {}


def _command_plan_progress(command_decision: Optional[dict]) -> Tuple[float, float]:
    if not command_decision:
        return 0.0, 0.0
    values: List[float] = []
    for entry in command_decision.values():
        metrics = entry.get("execution_metrics") or {}
        values.append(float(metrics.get("plan_progress", 0.0)))
    if not values:
        return 0.0, 0.0
    return float(np.mean(values)), float(np.max(values))


def _command_confidence(command_decision: Optional[dict]) -> float:
    if not command_decision:
        return 0.0
    values = [float(entry.get("confidence", 0.0)) for entry in command_decision.values()]
    return float(np.mean(values)) if values else 0.0


def _is_engage_action(action: str) -> bool:
    return str(action).lower() in ENGAGE_ACTIONS


def _count_reposition_step(info: dict) -> int:
    actions = info.get("command_reposition") or []
    return len(actions)


def _iter_comm_messages(info: dict):
    comm_messages = info.get("comm_messages") or {}
    if isinstance(comm_messages, dict):
        for entries in comm_messages.values():
            if isinstance(entries, list):
                for message in entries:
                    if isinstance(message, dict):
                        yield message
    elif isinstance(comm_messages, list):
        for message in comm_messages:
            if isinstance(message, dict):
                yield message


def _comm_link_stats(info: dict) -> Tuple[Optional[float], Optional[float]]:
    network = info.get("comm_network") or {}
    if not isinstance(network, dict) or not network:
        return None, None
    up = 0
    latencies: List[float] = []
    for entry in network.values():
        if not isinstance(entry, dict):
            continue
        if str(entry.get("link_state", "up")).lower() == "up":
            up += 1
        latencies.append(float(entry.get("latency_ms", 0.0)))
    ratio = up / len(network)
    avg_latency = float(np.mean(latencies)) if latencies else 0.0
    return ratio, avg_latency


def _formation_step_stats(info: dict) -> Tuple[List[float], float]:
    formation = info.get("formation") or {}
    deviations: List[float] = []
    in_formation_flags: List[bool] = []
    if not isinstance(formation, dict):
        return deviations, 0.0
    for entry in formation.values():
        if not isinstance(entry, dict):
            continue
        if "deviation_m" in entry:
            deviations.append(float(entry.get("deviation_m", 0.0)))
        if "in_formation" in entry:
            in_formation_flags.append(bool(entry.get("in_formation", False)))
    ratio = float(np.mean(in_formation_flags)) if in_formation_flags else 0.0
    return deviations, ratio


def _mean_track_count(info: dict) -> Optional[float]:
    unified = info.get("unified_picture") or {}
    if not isinstance(unified, dict) or not unified:
        return None
    counts: List[int] = []
    for entry in unified.values():
        if isinstance(entry, dict) and "track_count" in entry:
            counts.append(int(entry.get("track_count", 0)))
    if not counts:
        return None
    return float(np.mean(counts))


def unpack_step_rewards(env, rewards_packed) -> Dict[str, float]:
    if isinstance(rewards_packed, dict):
        out: Dict[str, float] = {}
        for uid, value in rewards_packed.items():
            if isinstance(value, (list, tuple, np.ndarray)):
                out[uid] = float(value[0])
            else:
                out[uid] = float(value)
        return out
    unpacked = env._unpack(np.asarray(rewards_packed))
    return {
        uid: float(value[0]) if isinstance(value, (list, tuple, np.ndarray)) else float(value)
        for uid, value in unpacked.items()
        if value is not None
    }


def unpack_step_dones(env, dones_packed) -> Dict[str, bool]:
    if isinstance(dones_packed, dict):
        out: Dict[str, bool] = {}
        for uid, value in dones_packed.items():
            if isinstance(value, (list, tuple, np.ndarray)):
                out[uid] = bool(value[0])
            else:
                out[uid] = bool(value)
        return out
    unpacked = env._unpack(np.asarray(dones_packed))
    return {
        uid: bool(value[0]) if isinstance(value, (list, tuple, np.ndarray)) else bool(value)
        for uid, value in unpacked.items()
        if value is not None
    }


def episode_done(dones: Mapping[str, bool], current_step: int, max_steps: int) -> bool:
    if any(dones.values()):
        return True
    return current_step >= max_steps


class EpisodeAccumulator:
    """Collect per-episode counters while stepping the env."""

    def __init__(self, env):
        self.env = env
        self.reset_counters()

    def reset_counters(self) -> None:
        self.total_reward_ego = 0.0
        self.total_reward_enm = 0.0
        self.reposition_count = 0
        self.comm_rtb_count = 0
        self.launch_attempts = 0
        self.launch_failures = 0
        self.launch_out_of_range_count = 0
        self.launch_cooldown_count = 0
        self.track_share_count = 0
        self.formation_event_count = 0
        self.engage_steps = 0
        self.decision_steps = 0
        self.confidence_sum = 0.0
        self._comm_link_ratios: List[float] = []
        self._comm_latencies: List[float] = []
        self._formation_deviations: List[float] = []
        self._formation_in_formation_ratios: List[float] = []
        self._track_counts: List[float] = []
        self._rtb_message_ids: Set[str] = set()
        self._track_share_ids: Set[str] = set()
        self._processed_launch_ids: Set[int] = set()
        self.last_info: Dict[str, Any] = {}
        self.termination_reason = ""

    def observe_step(self, rewards_packed, info: dict, env=None) -> None:
        env = env or self.env
        rewards = unpack_step_rewards(env, rewards_packed)
        for uid in getattr(env, "ego_ids", []):
            self.total_reward_ego += rewards.get(uid, 0.0)
        for uid in getattr(env, "enm_ids", []):
            self.total_reward_enm += rewards.get(uid, 0.0)

        self.reposition_count += _count_reposition_step(info)
        self._observe_comm(info)
        self._observe_command(info)
        self._observe_formation(info)
        self._observe_perception(info)
        self._observe_launch(env)
        if info.get("termination_reason"):
            self.termination_reason = str(info["termination_reason"])
        self.last_info = info

    def _observe_comm(self, info: dict) -> None:
        ratio, latency = _comm_link_stats(info)
        if ratio is not None:
            self._comm_link_ratios.append(ratio)
        if latency is not None:
            self._comm_latencies.append(latency)

        for message in _iter_comm_messages(info):
            msg_type = str(message.get("type", "")).upper()
            msg_key = str(
                message.get("msg_id")
                or f"{message.get('type')}:{message.get('source_uid')}:{message.get('dest_uid')}:{message.get('timestamp_s')}"
            )
            if msg_type == "TRACK_SHARE" and msg_key not in self._track_share_ids:
                self._track_share_ids.add(msg_key)
                self.track_share_count += 1
            if "RTB" in msg_type:
                if msg_key not in self._rtb_message_ids:
                    self._rtb_message_ids.add(msg_key)
                    self.comm_rtb_count += 1

        for event in info.get("comm_events") or []:
            if isinstance(event, dict) and str(event.get("type", "")).lower() == "link_down_rtb":
                event_id = str(event.get("uid", "")) + ":" + str(info.get("current_step", ""))
                if event_id not in self._rtb_message_ids:
                    self._rtb_message_ids.add(event_id)
                    self.comm_rtb_count += 1

    def _observe_command(self, info: dict) -> None:
        decisions = info.get("command_decision") or {}
        if not decisions:
            return
        self.decision_steps += 1
        self.confidence_sum += _command_confidence(decisions)
        if any(_is_engage_action(entry.get("recommended_action", "")) for entry in decisions.values()):
            self.engage_steps += 1

    def _observe_formation(self, info: dict) -> None:
        deviations, in_formation_ratio = _formation_step_stats(info)
        self._formation_deviations.extend(deviations)
        if deviations or in_formation_ratio > 0.0:
            self._formation_in_formation_ratios.append(in_formation_ratio)
        events = info.get("formation_events") or []
        if isinstance(events, list):
            self.formation_event_count += len(events)

    def _observe_perception(self, info: dict) -> None:
        track_count = _mean_track_count(info)
        if track_count is not None:
            self._track_counts.append(track_count)

    def _observe_launch(self, env) -> None:
        weapon_system = getattr(env, "_weapon_system", None)
        if weapon_system is None:
            return
        result = getattr(weapon_system, "last_launch_result", None)
        if result is None:
            return
        result_id = id(result)
        if result_id in self._processed_launch_ids:
            return
        self._processed_launch_ids.add(result_id)
        self.launch_attempts += 1
        if result.success:
            return
        self.launch_failures += 1
        code = str(getattr(result, "error_code", "")).upper()
        if code == "OUT_OF_RANGE":
            self.launch_out_of_range_count += 1
        elif code == "COOLDOWN":
            self.launch_cooldown_count += 1

    def build_row(
        self,
        *,
        experiment_id: str,
        method: str,
        scenario: str,
        seed: int,
        episode: int,
        action_policy: str,
        wall_time_s: float,
        terminated_early: bool,
        model_dir: str = "",
    ) -> Dict[str, Any]:
        env = self.env
        info = self.last_info
        effectiveness = info.get("effectiveness")
        battlefield = info.get("battlefield")
        command_decision = info.get("command_decision")

        alive = _count_alive_by_color(env)
        red_stats = _team_stats(effectiveness, "Red")
        blue_stats = _team_stats(effectiveness, "Blue")
        summary = (effectiveness or {}).get("summary") or {}
        plan_mean, plan_max = _command_plan_progress(command_decision)

        red_bf = _battlefield_team(battlefield, "Red")
        blue_bf = _battlefield_team(battlefield, "Blue")

        episode_steps = int(info.get("current_step", getattr(env, "current_step", 0)))
        launch_fail_rate = (
            float(self.launch_failures) / float(self.launch_attempts) if self.launch_attempts else 0.0
        )
        engage_step_ratio = (
            float(self.engage_steps) / float(self.decision_steps) if self.decision_steps else 0.0
        )
        mean_confidence = (
            float(self.confidence_sum) / float(self.decision_steps) if self.decision_steps else 0.0
        )

        return {
            "experiment_id": experiment_id,
            "method": method,
            "scenario": scenario,
            "seed": seed,
            "episode": episode,
            "action_policy": action_policy,
            "model_dir": model_dir,
            "episode_steps": episode_steps,
            "wall_time_s": round(float(wall_time_s), 4),
            "steps_per_second": round(episode_steps / wall_time_s, 4) if wall_time_s > 0 else 0.0,
            "terminated_early": int(bool(terminated_early)),
            "termination_reason": self.termination_reason,
            "total_reward_ego": round(float(self.total_reward_ego), 6),
            "total_reward_enm": round(float(self.total_reward_enm), 6),
            "red_surviving": int(red_stats.get("surviving_agents", alive.get("Red", 0))),
            "blue_surviving": int(blue_stats.get("surviving_agents", alive.get("Blue", 0))),
            "red_kills": int(red_stats.get("kills", 0)),
            "blue_kills": int(blue_stats.get("kills", 0)),
            "red_losses": int(red_stats.get("losses", 0)),
            "blue_losses": int(blue_stats.get("losses", 0)),
            "missiles_fired": int(summary.get("missiles_fired", 0)),
            "missiles_hit": int(summary.get("missiles_hit", 0)),
            "missile_efficiency": round(float(summary.get("missile_efficiency", 0.0)), 6),
            "first_shot_kill_rate": round(float(summary.get("first_shot_kill_rate", 0.0)), 6),
            "mission_outcome": summary.get("mission_outcome") or "",
            "engagement_event_count": int(summary.get("engagement_event_count", 0)),
            "launch_attempts": int(self.launch_attempts),
            "launch_failures": int(self.launch_failures),
            "launch_fail_rate": round(launch_fail_rate, 6),
            "launch_out_of_range_count": int(self.launch_out_of_range_count),
            "launch_cooldown_count": int(self.launch_cooldown_count),
            "red_detection_count": _team_detection_count(effectiveness, "Red"),
            "blue_detection_count": _team_detection_count(effectiveness, "Blue"),
            "plan_progress_mean": round(plan_mean, 6),
            "plan_progress_max": round(plan_max, 6),
            "reposition_count": int(self.reposition_count),
            "mean_decision_confidence": round(mean_confidence, 6),
            "engage_step_ratio": round(engage_step_ratio, 6),
            "comm_rtb_count": int(self.comm_rtb_count),
            "comm_link_up_ratio": round(float(np.mean(self._comm_link_ratios)), 6)
            if self._comm_link_ratios
            else "",
            "comm_avg_latency_ms": round(float(np.mean(self._comm_latencies)), 4)
            if self._comm_latencies
            else "",
            "track_share_count": int(self.track_share_count),
            "formation_spacing_error_mean": round(float(np.mean(self._formation_deviations)), 4)
            if self._formation_deviations
            else "",
            "formation_in_formation_ratio": round(float(np.mean(self._formation_in_formation_ratios)), 6)
            if self._formation_in_formation_ratios
            else "",
            "formation_event_count": int(self.formation_event_count),
            "mean_track_count": round(float(np.mean(self._track_counts)), 4) if self._track_counts else "",
            "red_battlefield_score": round(float(red_bf.get("overall_score", 0.0)), 6),
            "blue_battlefield_score": round(float(blue_bf.get("overall_score", 0.0)), 6),
            "red_battlefield_advantage": red_bf.get("advantage", ""),
            "blue_battlefield_advantage": blue_bf.get("advantage", ""),
            "mean_threat_score": "",
            "imminent_threat_step_ratio": "",
            "comm_degraded_ratio": "",
            "mesh_reachable_mean": "",
            "shared_aircraft_count_mean": "",
            "path_planning_active_ratio": "",
        }
