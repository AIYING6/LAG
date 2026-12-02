"""Rule-based command decision (adapted from CAC CommandDecisionSystem, reduced scope)."""

from typing import Dict, List, Optional

import numpy as np

from ...system_configs.scenario_loader import SystemConfigBundle
from ..formation import FormationRole
from ..missile_inventory import get_remaining_missiles
from .decision_types import (
    Command,
    CommandType,
    DecisionContext,
    DecisionLevel,
    DecisionResult,
    EngagementRule,
)
from .task_plan import TaskPlanBuilder, TaskPlanTracker

THREAT_LEVEL_MAP = {
    "none": 0,
    "low": 1,
    "medium": 2,
    "high": 3,
    "critical": 4,
}


def search_mission_active(ctx, env=None) -> bool:
    if env is not None and getattr(env, "IS_SEARCH_ENV", False):
        return True
    cluster = ctx.info.get("cluster") or {}
    preset = str(cluster.get("preset", "")).lower()
    if preset in ("search", "track_strike"):
        return True
    config = getattr(env, "config", None) if env is not None else None
    return str(getattr(config, "cluster_preset", "") or "").lower() in ("search", "track_strike")


def situation_from_info(agent_uid: str, ctx) -> dict:
    """Prefer threat-assessed situation, then perception situation, then unified_picture."""
    situation = dict(ctx.info.get("situation", {}).get(agent_uid, {}))
    if situation.get("assessed_by_threat_system"):
        return situation

    if situation.get("step") is not None:
        return situation

    unified = ctx.info.get("unified_picture", {}).get(agent_uid)
    if isinstance(unified, dict):
        nested = unified.get("situation")
        if isinstance(nested, dict):
            return dict(nested)

        threat_summary = unified.get("threat_summary") or {}
        nearest = unified.get("nearest_threat") or {}
        tracks = unified.get("tracks") or []
        known_aircraft = sorted(
            {
                track.get("target_uid")
                for track in tracks
                if track.get("contact_type") == "aircraft" and track.get("target_uid")
            }
        )
        known_missiles = sorted(
            {
                track.get("target_uid")
                for track in tracks
                if track.get("contact_type") == "missile" and track.get("target_uid")
            }
        )
        return {
            "threat_level": threat_summary.get("threat_level", "none"),
            "known_enemy_aircraft": known_aircraft,
            "known_hostile_missiles": known_missiles,
            "nearest_enemy_uid": nearest.get("target_uid"),
            "nearest_enemy_range_m": nearest.get("range_m"),
            "attack_window_open": bool(threat_summary.get("attack_window_open", False)),
        }

    return situation


def battlefield_from_info(agent, ctx) -> dict:
    """Resolve team battlefield snapshot for a leader agent."""
    battlefield = ctx.info.get("battlefield", {})
    if not battlefield:
        return {}

    uid_block = battlefield.get(agent.uid)
    if isinstance(uid_block, dict):
        return dict(uid_block)

    team_color = str(getattr(agent, "color", ""))
    team_block = battlefield.get(team_color)
    if isinstance(team_block, dict):
        return dict(team_block)
    return {}


class CommandDecisionSystem:
    """Generate tactical commands for formation leaders from situation + formation info."""

    def __init__(self, system_configs: SystemConfigBundle):
        self.system_configs = system_configs
        combat = system_configs.get_combat()
        self._decision_interval = float(getattr(combat, "command_decision_interval", 1.0))
        self._min_threat_for_engage = float(getattr(combat, "command_min_threat_engage", 0.3))
        self._critical_threat_level = int(getattr(combat, "command_critical_threat", 4))
        self._low_health_threshold = float(getattr(combat, "command_low_health_threshold", 0.3))
        self._engagement_rule = EngagementRule.from_string(
            getattr(combat, "engagement_rule", "WEAPONS_FREE")
        )
        self._use_battlefield = bool(getattr(combat, "command_use_battlefield_assessment", False))
        self._battlefield_withdraw_score = float(
            getattr(combat, "command_battlefield_withdraw_score", -0.3)
        )
        self._enable_task_plan = bool(getattr(combat, "enable_task_plan_output", True))
        default_phase_s = float(getattr(combat, "command_plan_default_phase_duration_s", 60.0))
        self._plan_builder = TaskPlanBuilder(default_phase_duration_s=default_phase_s)
        self._plan_tracker = TaskPlanTracker()
        self._last_decision_time = -1.0
        self._pending_commands: List[Command] = []
        self._assigned_targets: Dict[str, str] = {}
        self._last_recommended_action = "patrol"

    def reset(self) -> None:
        self._last_decision_time = -1.0
        self._pending_commands.clear()
        self._assigned_targets.clear()
        self._last_recommended_action = "patrol"
        self._plan_builder.reset()
        self._plan_tracker.reset()

    def decide(self, leader, env, ctx) -> DecisionResult:
        result = DecisionResult()
        if leader is None or not leader.is_alive:
            return result

        role = getattr(leader, "formation_role", FormationRole.FREE)
        if not role.is_leader:
            return result

        current_time = float(ctx.step_index) * float(env.time_interval)
        if (
            self._last_decision_time >= 0.0
            and current_time - self._last_decision_time < self._decision_interval
        ):
            result.commands = [cmd for cmd in self._pending_commands if not cmd.is_expired_at(current_time)]
            result.recommended_action = self._last_recommended_action
            self._attach_plan_outputs(result, current_time)
            return result

        context = self._build_context(leader, env, ctx)
        result.context = context
        if search_mission_active(ctx, env):
            strategic_action = "patrol"
            tactical_commands: List[Command] = []
        else:
            strategic_action = self._strategic_decision(context)
            tactical_commands = self._tactical_decision(
                leader, context, strategic_action, current_time, env=env
            )
        result.commands = tactical_commands
        result.recommended_action = strategic_action
        result.confidence = self._calculate_confidence(context)
        result.reasoning = self._generate_reasoning(context, strategic_action)

        self._pending_commands = [cmd for cmd in tactical_commands if not cmd.is_expired_at(current_time)]
        self._last_decision_time = current_time
        self._last_recommended_action = strategic_action

        if self._enable_task_plan:
            wingman_uids = self._collect_wingman_uids(leader)
            path_eta = self._path_estimated_time(leader.uid, ctx)
            plan = self._plan_builder.build(
                leader_uid=leader.uid,
                wingman_uids=wingman_uids,
                strategic_action=strategic_action,
                context=context,
                leader=leader,
                env=env,
                path_estimated_time_s=path_eta,
                current_time_s=current_time,
            )
            self._plan_tracker.set_plan(plan, current_time)

        self._attach_plan_outputs(result, current_time)
        return result

    def get_pending_for(self, receiver_id: str, current_time: float) -> List[Command]:
        commands = []
        for command in self._pending_commands:
            if command.is_expired_at(current_time):
                continue
            if command.receiver_id is None or command.receiver_id == receiver_id:
                commands.append(command)
        return commands

    def _attach_plan_outputs(self, result: DecisionResult, current_time: float) -> None:
        if not self._enable_task_plan or self._plan_tracker.active_plan is None:
            return
        result.task_plan = self._plan_tracker.active_plan
        result.execution_metrics = self._plan_tracker.compute_metrics(current_time)

    @staticmethod
    def _collect_wingman_uids(leader) -> List[str]:
        formation = getattr(leader, "formation", None)
        if formation is None:
            return []
        return [wingman.uid for wingman in formation.wingmen if wingman.is_alive]

    @staticmethod
    def _path_estimated_time(agent_uid: str, ctx) -> Optional[float]:
        path_info = ctx.info.get("path_planning", {}).get(agent_uid, {})
        path_block = path_info.get("path") or {}
        estimated = path_block.get("estimated_time")
        if estimated is None:
            return None
        return float(estimated)

    def _build_context(self, leader, env, ctx) -> DecisionContext:
        context = DecisionContext()
        situation = situation_from_info(leader.uid, ctx)
        formation = ctx.info.get("formation", {}).get(leader.uid, {})

        threat_name = str(situation.get("threat_level", "none"))
        context.threat_level = THREAT_LEVEL_MAP.get(threat_name, 0)
        known_enemies = list(situation.get("known_enemy_aircraft", []) or [])
        context.threat_count = len(known_enemies)
        context.top_threat_id = situation.get("nearest_enemy_uid")
        context.has_missile_warning = len(situation.get("known_hostile_missiles", []) or []) > 0
        context.attack_window_open = bool(situation.get("attack_window_open", False))
        context.min_enemy_distance = situation.get("nearest_enemy_range_m")

        context.formation_id = formation.get("formation_id")
        formation_detail = ctx.info.get("formations", {}).get(context.formation_id or "", {})
        wingmen = formation_detail.get("wingmen", []) if formation_detail else []
        context.wingmen_count = len(wingmen)
        context.wingmen_alive = sum(1 for item in wingmen if item.get("alive", False))

        context.missiles_remaining = get_remaining_missiles(env, leader.uid, leader)
        max_bloods = float(getattr(leader, "bloods", 100) or 100)
        context.health_norm = float(getattr(leader, "bloods", 100)) / max(max_bloods, 1.0)

        context.enemy_count = context.threat_count

        battlefield = battlefield_from_info(leader, ctx)
        if battlefield:
            context.overall_score = float(battlefield.get("overall_score", 0.0))
            context.recommended_phase = str(battlefield.get("recommended_phase", "patrol"))
            context.battlefield_advantage = battlefield.get("advantage")
            if battlefield.get("imminent_threat"):
                context.has_missile_warning = True
        return context

    def _strategic_decision(self, context: DecisionContext) -> str:
        if context.has_missile_warning:
            return "evade"
        if self._use_battlefield and context.recommended_phase == "withdrawal":
            return "rtb"
        if self._use_battlefield and context.recommended_phase == "defensive":
            if context.missiles_remaining <= 0 or (
                context.overall_score is not None
                and context.overall_score < self._battlefield_withdraw_score
            ):
                return "defend"
        if context.health_norm < self._low_health_threshold:
            return "rtb"
        if self._engagement_rule == EngagementRule.WEAPONS_HOLD:
            return "patrol"
        if self._use_battlefield and context.recommended_phase in ("engagement", "pursuit"):
            if context.missiles_remaining > 0 and context.attack_window_open:
                return "engage"
        if context.threat_level >= self._critical_threat_level:
            return "engage" if context.missiles_remaining > 0 else "defend"
        if context.threat_level >= 2 and context.attack_window_open:
            return "engage"
        if context.threat_count > 0:
            return "monitor"
        return "patrol"

    def _tactical_decision(
        self,
        leader,
        context: DecisionContext,
        strategic_action: str,
        current_time: float,
        env=None,
    ) -> List[Command]:
        commands: List[Command] = []
        formation = getattr(leader, "formation", None)
        wingmen = []
        if formation is not None:
            wingmen = [wingman for wingman in formation.wingmen if wingman.is_alive]

        if strategic_action in ("engage", "attack") and wingmen and context.top_threat_id:
            if self._engagement_rule != EngagementRule.WEAPONS_HOLD:
                for wingman in wingmen:
                    commands.append(
                        Command(
                            cmd_type=CommandType.ATTACK,
                            payload={"target_id": context.top_threat_id, "method": "primary"},
                            level=DecisionLevel.TACTICAL,
                            target_id=context.top_threat_id,
                            receiver_id=wingman.uid,
                            priority=context.threat_level,
                            timestamp=current_time,
                        )
                    )
                    self._assigned_targets[wingman.uid] = context.top_threat_id
                commands.append(
                    Command(
                        cmd_type=CommandType.WEAPONS_FREE,
                        payload={"scope": "team"},
                        level=DecisionLevel.EXECUTION,
                        receiver_id=None,
                        priority=context.threat_level,
                        timestamp=current_time,
                    )
                )
        elif strategic_action == "evade":
            commands.append(
                Command(
                    cmd_type=CommandType.BREAK,
                    payload={"direction": "free"},
                    level=DecisionLevel.TACTICAL,
                    priority=10,
                    timestamp=current_time,
                )
            )
        elif strategic_action == "patrol":
            # Parallel / expanding lanes: FORMATION hold collapses wingmen onto leader slots.
            try:
                from clustercontrol.search_patrol import independent_patrol_lanes_enabled

                use_patrol_cmd = independent_patrol_lanes_enabled(env)
            except Exception:
                use_patrol_cmd = False
            commands.append(
                Command(
                    cmd_type=CommandType.PATROL if use_patrol_cmd else CommandType.FORMATION,
                    payload={"mode": "hold"},
                    level=DecisionLevel.TACTICAL,
                    receiver_id=None,
                    priority=1,
                    timestamp=current_time,
                )
            )
        elif strategic_action == "rtb":
            commands.append(
                Command(
                    cmd_type=CommandType.RTB,
                    payload={"reason": "low_health"},
                    level=DecisionLevel.STRATEGIC,
                    priority=8,
                    timestamp=current_time,
                )
            )
        return commands

    def _calculate_confidence(self, context: DecisionContext) -> float:
        score = 0.35
        if context.threat_count > 0:
            score += 0.2
        if context.formation_id:
            score += 0.15
        if context.wingmen_alive > 0:
            score += 0.15
        if context.attack_window_open:
            score += 0.15
        return min(score, 1.0)

    def _generate_reasoning(self, context: DecisionContext, strategic_action: str) -> str:
        return (
            f"action={strategic_action}; threat={context.threat_level}; "
            f"enemies={context.threat_count}; missiles={context.missiles_remaining}"
        )
