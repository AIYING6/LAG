"""Auto-reposition policy when formation members are lost."""

import logging
from typing import Any, Dict, List

from ...system_configs.scenario_loader import SystemConfigBundle
from ..formation import FormationRole
from .decision_types import Command, CommandType, DecisionLevel
from .task_assignment import AssignedTask


logger = logging.getLogger(__name__)


class CommandRepositionPolicy:
    """React to formation loss events with REJOIN / FORMATION commands."""

    def __init__(self, system_configs: SystemConfigBundle):
        self.system_configs = system_configs

    @property
    def enabled(self) -> bool:
        combat = self.system_configs.get_combat()
        return bool(getattr(combat, "auto_reposition_enabled", False))

    def apply(self, env, ctx) -> List[Dict[str, Any]]:
        if not self.enabled:
            return []

        current_time = float(ctx.step_index) * float(env.time_interval)
        actions: List[Dict[str, Any]] = []
        events = ctx.info.get("formation_events", []) or []

        for event in events:
            event_type = str(event.get("type", ""))
            formation_id = event.get("formation_id")
            if self._formation_id_is_mixed(env, formation_id):
                continue
            if event_type == "wingman_lost":
                actions.extend(self._handle_wingman_lost(env, formation_id, event, current_time))
            elif event_type == "leader_promoted":
                actions.extend(self._handle_leader_promoted(env, formation_id, event, current_time))

        if actions:
            ctx.info["command_reposition"] = actions
            self._merge_pending_commands(ctx, actions)
        return actions

    @staticmethod
    def _formation_id_is_mixed(env, formation_id) -> bool:
        if not formation_id:
            return False
        try:
            from clustercontrol.search_patrol import formation_is_mixed_airframe
        except ImportError:
            return False
        for agent in getattr(env, "agents", {}).values():
            formation = getattr(agent, "formation", None)
            if formation is not None and str(getattr(formation, "formation_id", "")) == str(formation_id):
                return formation_is_mixed_airframe(formation)
        return False

    def _handle_wingman_lost(
        self,
        env,
        formation_id: str,
        event: dict,
        current_time: float,
    ) -> List[Dict[str, Any]]:
        lost_uid = event.get("uid")
        formation_detail = ctx_formations(env, formation_id)
        if not formation_detail:
            return []

        leader_uid = (formation_detail.get("leader") or {}).get("uid")
        actions = []
        for wingman in formation_detail.get("wingmen", []):
            if not wingman.get("alive", False):
                continue
            uid = wingman.get("uid")
            if uid == lost_uid:
                continue
            agent = env.agents.get(uid)
            if agent is None:
                continue
            self._assign_rejoin(agent)
            actions.append(
                {
                    "type": "rejoin",
                    "formation_id": formation_id,
                    "agent_uid": uid,
                    "reason": "wingman_lost",
                    "lost_uid": lost_uid,
                    "command": Command(
                        cmd_type=CommandType.REJOIN,
                        payload={"reason": "wingman_lost", "lost_uid": lost_uid},
                        receiver_id=uid,
                        priority=6,
                        timestamp=current_time,
                    ).to_dict(),
                }
            )

        if leader_uid and leader_uid in env.agents:
            leader = env.agents[leader_uid]
            if leader.is_alive:
                actions.append(
                    {
                        "type": "formation_hold",
                        "formation_id": formation_id,
                        "agent_uid": leader_uid,
                        "reason": "wingman_lost",
                        "command": Command(
                            cmd_type=CommandType.FORMATION,
                            payload={"mode": "tighten", "reason": "wingman_lost"},
                            receiver_id=leader_uid,
                            priority=5,
                            timestamp=current_time,
                        ).to_dict(),
                    }
                )
        return actions

    def _handle_leader_promoted(
        self,
        env,
        formation_id: str,
        event: dict,
        current_time: float,
    ) -> List[Dict[str, Any]]:
        new_leader_uid = event.get("uid")
        if not new_leader_uid or new_leader_uid not in env.agents:
            return []

        agent = env.agents[new_leader_uid]
        if hasattr(agent, "formation_role"):
            agent.formation_role = FormationRole.LEADER
        actions = [
            {
                "type": "leader_promoted",
                "formation_id": formation_id,
                "agent_uid": new_leader_uid,
                "previous_leader": event.get("previous_leader"),
                "command": Command(
                    cmd_type=CommandType.FORMATION,
                    payload={"mode": "assume_lead", "reason": "leader_promoted"},
                    receiver_id=new_leader_uid,
                    priority=7,
                    timestamp=current_time,
                ).to_dict(),
            }
        ]

        formation_detail = ctx_formations(env, formation_id)
        if formation_detail:
            for wingman in formation_detail.get("wingmen", []):
                uid = wingman.get("uid")
                if not wingman.get("alive", False) or uid == new_leader_uid:
                    continue
                wingman_agent = env.agents.get(uid)
                if wingman_agent is None:
                    continue
                self._assign_rejoin(wingman_agent)
                actions.append(
                    {
                        "type": "rejoin",
                        "formation_id": formation_id,
                        "agent_uid": uid,
                        "reason": "leader_promoted",
                        "command": Command(
                            cmd_type=CommandType.REJOIN,
                            payload={"reason": "leader_promoted"},
                            receiver_id=uid,
                            priority=6,
                            timestamp=current_time,
                        ).to_dict(),
                    }
                )
        return actions

    @staticmethod
    def _assign_rejoin(agent) -> None:
        agent.assigned_task = AssignedTask.FORMATION
        agent.assigned_target = None
        agent.assigned_target_id = None
        formation = getattr(agent, "formation", None)
        if formation is not None and hasattr(formation, "get_wingman_desired_world_position"):
            try:
                agent.mission_waypoint = formation.get_wingman_desired_world_position(agent)
            except Exception as exc:
                logger.warning(
                    "Failed to assign rejoin waypoint for %s: %s",
                    getattr(agent, "uid", "?"),
                    exc,
                )

    @staticmethod
    def _merge_pending_commands(ctx, actions: List[Dict[str, Any]]) -> None:
        commands_info = ctx.info.setdefault("commands", {})
        for action in actions:
            command = action.get("command") or {}
            receiver_id = command.get("receiver_id")
            if not receiver_id:
                continue
            entry = commands_info.setdefault(receiver_id, {"pending_commands": [], "is_leader": False})
            pending = list(entry.get("pending_commands", []))
            pending.append(command)
            entry["pending_commands"] = pending


def ctx_formations(env, formation_id: str) -> dict:
    for agent in env.agents.values():
        formation = getattr(agent, "formation", None)
        if formation is not None and formation.formation_id == formation_id:
            return {
                "formation_id": formation.formation_id,
                "leader": {"uid": formation.leader.uid if formation.leader else None},
                "wingmen": [
                    {"uid": wingman.uid, "alive": bool(wingman.is_alive)}
                    for wingman in formation.wingmen
                ],
            }
    return {}
