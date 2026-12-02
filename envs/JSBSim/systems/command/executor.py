"""Apply command-decision outputs to agent tasks and optional auto-launch (CAC-style)."""

import logging
from typing import Any, Dict, List, Optional

import numpy as np

from ...system_configs.scenario_loader import SystemConfigBundle
from ..missile_inventory import get_remaining_missiles
from .decision_types import CommandType, EngagementRule
from ..formation import FormationRole
from .engagement import get_agent_engagement_rule, set_agent_engagement_rule
from .task_assignment import AssignedTask, reset_agent_coordination_state


logger = logging.getLogger(__name__)


def _search_mission_blocks_strike(env) -> bool:
    if not getattr(env, "IS_SEARCH_ENV", False):
        return False
    combat = env.system_configs.get_combat()
    preset = str(getattr(combat, "cluster_preset", "") or "").strip().lower()
    return preset != "track_strike"


def _cluster_preset(env) -> str:
    cfg = getattr(env, "config", None)
    preset = str(getattr(cfg, "cluster_preset", "") or "").strip().lower()
    if preset:
        return preset
    try:
        combat = env.system_configs.get_combat()
    except Exception:
        return ""
    return str(getattr(combat, "cluster_preset", "") or "").strip().lower()


def _is_track_strike(env) -> bool:
    """Track-strike orchestrator owns intercept WP + tracking mode (not CommandExecutor)."""
    return _cluster_preset(env) == "track_strike"


_STRIKE_COMMANDS = frozenset(
    {
        CommandType.ATTACK.name,
        CommandType.INTERCEPT.name,
        CommandType.BREAK.name,
        CommandType.EVADE.name,
    }
)


class CommandExecutor:
    """Map pending commands to waypoints/targets and execute attack orders."""

    def __init__(self, system_configs: SystemConfigBundle):
        self.system_configs = system_configs
        self._next_missile_index = 0

    @property
    def auto_execution_enabled(self) -> bool:
        combat = self.system_configs.get_combat()
        return bool(getattr(combat, "enable_auto_command_execution", False))

    @property
    def enabled(self) -> bool:
        combat = self.system_configs.get_combat()
        return self.auto_execution_enabled or bool(getattr(combat, "enable_action_blender", False))

    @classmethod
    def from_system_configs(cls, system_configs: SystemConfigBundle) -> "CommandExecutor":
        return cls(system_configs)

    def reset(self, env) -> None:
        self._next_missile_index = 0
        combat = self.system_configs.get_combat()
        for agent in env.agents.values():
            reset_agent_coordination_state(agent, combat)
            agent._evade_elapsed = 0.0

    def update(self, env, ctx) -> None:
        if not self.enabled:
            return

        commands_info = ctx.info.get("commands", {})
        for uid, agent in env.agents.items():
            if not agent.is_alive:
                reset_agent_coordination_state(agent)
                continue
            pending = commands_info.get(uid, {}).get("pending_commands", [])
            if pending:
                self._apply_pending_commands(agent, pending, env, ctx)

        if self.auto_execution_enabled:
            self._execute_assigned_tasks(env, ctx)

        self._return_wingmen_to_formation(env, ctx)

        combat = self.system_configs.get_combat()
        if getattr(combat, "enable_action_blender", False) and getattr(combat, "enable_formation_system", False):
            self._refresh_formation_waypoints(env)

        self._apply_cluster_rtb_if_active(env, ctx)

        ctx.info["task_assignment"] = self._build_assignment_snapshot(env)

    def _apply_cluster_rtb_if_active(self, env, ctx) -> None:
        phase = str(getattr(env, "_cluster_phase", "") or "").lower()
        if phase not in ("rtb", "complete"):
            cluster = ctx.info.get("cluster") or {}
            if str(cluster.get("phase", "")).lower() not in ("rtb", "complete"):
                return
        from clustercontrol.mission_lifecycle import (
            agent_rtb_home_reached,
            agent_rtb_sticky_capture,
            mark_agent_rtb_home,
            rtb_arrived_uids_from_env,
            rtb_waypoint_for_agent,
        )

        coord = getattr(env, "_cluster_coordinator", None)
        dep_pts = getattr(coord, "_departure_points", None) if coord is not None else None
        sticky = rtb_arrived_uids_from_env(env)
        for uid in getattr(env, "ego_ids", []) or []:
            agent = env.agents.get(uid)
            if agent is None or not agent.is_alive:
                continue
            agent.assigned_target = None
            agent.assigned_target_id = None
            agent.command_tracking_mode = "direct"
            if dep_pts and (
                str(uid) in sticky
                or agent_rtb_home_reached(agent)
                or agent_rtb_sticky_capture(env, dep_pts, agent)
            ):
                mark_agent_rtb_home(agent, dep_pts)
                sticky.add(str(uid))
                self._remember_rtb_arrival(env, uid)
                agent.assigned_task = None
                agent.mission_waypoint = None
                continue
            agent.assigned_task = AssignedTask.RTB
            agent.mission_waypoint = rtb_waypoint_for_agent(agent, dep_pts, env=env)

    @staticmethod
    def _remember_rtb_arrival(env, uid) -> None:
        """Mirror sticky arrival into search / track-strike orchestrators when present."""
        coord = getattr(env, "_cluster_coordinator", None)
        if coord is None:
            return
        for attr in ("_search", "_track_strike"):
            orch = getattr(coord, attr, None)
            arrived = getattr(orch, "_rtb_arrived", None) if orch is not None else None
            if isinstance(arrived, set):
                arrived.add(str(uid))

    @staticmethod
    def _is_cluster_avoidance(env) -> bool:
        preset = str(getattr(getattr(env, "config", None), "cluster_preset", "") or "").lower()
        return preset == "cluster_avoidance"

    def _refresh_formation_waypoints(self, env) -> None:
        if str(getattr(env, "_cluster_phase", "")).lower() in ("rtb", "complete"):
            return
        # Avoidance: every jet rails the patrol polyline — formation slots cut corners.
        if self._is_cluster_avoidance(env):
            return
        for agent in env.agents.values():
            if not agent.is_alive:
                continue
            if getattr(agent, "assigned_task", AssignedTask.FREE) == AssignedTask.RTB:
                continue
            role = getattr(agent, "formation_role", FormationRole.FREE)
            if role != FormationRole.WINGMAN or getattr(agent, "formation", None) is None:
                continue
            if self._formation_skips_slot_keep(agent, env):
                continue
            if agent.assigned_task in (AssignedTask.FREE, AssignedTask.PATROL, AssignedTask.FORMATION):
                agent.assigned_task = AssignedTask.FORMATION
                waypoint = self._formation_waypoint(agent)
                if waypoint is not None:
                    agent.mission_waypoint = waypoint

    def _apply_pending_commands(
        self,
        agent,
        pending: List[Dict[str, Any]],
        env,
        ctx,
    ) -> None:
        if _search_mission_blocks_strike(env):
            pending = [
                command
                for command in pending
                if str(command.get("cmd_type", "")).upper() not in _STRIKE_COMMANDS
            ]
        ordered = sorted(pending, key=lambda command: int(command.get("priority", 0)))
        for command in ordered:
            cmd_type = str(command.get("cmd_type", "")).upper()
            if cmd_type == CommandType.WEAPONS_FREE.name:
                set_agent_engagement_rule(agent, EngagementRule.WEAPONS_FREE)
            elif cmd_type == CommandType.WEAPONS_HOLD.name:
                set_agent_engagement_rule(agent, EngagementRule.WEAPONS_HOLD)
            elif cmd_type in (CommandType.ATTACK.name, CommandType.INTERCEPT.name):
                target_id = command.get("target_id") or command.get("payload", {}).get("target_id")
                target = self._resolve_target(env, target_id)
                agent.assigned_task = AssignedTask.ATTACK
                agent.assigned_target_id = target_id
                agent.assigned_target = target
                if target is not None:
                    if _is_track_strike(env):
                        from clustercontrol.track_strike_mission.guidance import (
                            command_tracking_mode_for_algorithm,
                            compute_strike_intercept_waypoint,
                            resolve_strike_tracking_algorithm,
                        )

                        algorithm = resolve_strike_tracking_algorithm(
                            self.system_configs.get_combat()
                        )
                        agent.command_tracking_mode = command_tracking_mode_for_algorithm(
                            algorithm, fixed_target=False
                        )
                        agent.mission_waypoint = compute_strike_intercept_waypoint(
                            agent, target, algorithm
                        )
                    else:
                        from .tracking_modes import compute_lead_pursuit_waypoint

                        agent.mission_waypoint = compute_lead_pursuit_waypoint(agent, target)
                if cmd_type == CommandType.INTERCEPT.name:
                    set_agent_engagement_rule(agent, EngagementRule.WEAPONS_TIGHT)
            elif cmd_type == CommandType.FORMATION.name:
                if self._is_cluster_avoidance(env) or self._formation_skips_slot_keep(agent, env):
                    agent.assigned_task = AssignedTask.PATROL
                    continue
                formation = getattr(agent, "formation", None)
                payload = command.get("payload") or {}
                formation_type = payload.get("formation_type")
                spacing = payload.get("spacing")
                if formation is not None and formation_type is not None:
                    formation.set_formation_type(str(formation_type), spacing=spacing)
                agent.assigned_task = AssignedTask.FORMATION
                waypoint = self._formation_waypoint(agent)
                if waypoint is not None:
                    agent.mission_waypoint = waypoint
            elif cmd_type == CommandType.REJOIN.name:
                if self._is_cluster_avoidance(env) or self._formation_skips_slot_keep(agent, env):
                    continue
                self._assign_return_to_formation(agent)
            elif cmd_type == CommandType.RTB.name:
                agent.assigned_task = AssignedTask.RTB
                agent.mission_waypoint = self._rtb_waypoint(agent, env)
                set_agent_engagement_rule(agent, EngagementRule.WEAPONS_HOLD)
            elif cmd_type in (CommandType.BREAK.name, CommandType.EVADE.name):
                agent.assigned_task = AssignedTask.EVADE
                agent.mission_waypoint = self._evade_waypoint(agent, env, ctx)
                set_agent_engagement_rule(agent, EngagementRule.WEAPONS_HOLD)
            elif cmd_type in (CommandType.PATROL.name, CommandType.DEFEND.name):
                agent.assigned_task = AssignedTask.PATROL
                agent.assigned_target_id = None
                agent.assigned_target = None

    def _execute_assigned_tasks(self, env, ctx) -> None:
        combat = self.system_configs.get_combat()
        interval = float(getattr(combat, "command_execution_interval", 1.0))
        dt = float(env.time_interval)

        for agent in env.agents.values():
            if not agent.is_alive:
                continue
            if _search_mission_blocks_strike(env) and agent.assigned_task == AssignedTask.ATTACK:
                agent.assigned_task = AssignedTask.PATROL
                agent.assigned_target = None
                agent.assigned_target_id = None
            role = getattr(agent, "formation_role", FormationRole.FREE)
            if role.is_leader and not bool(getattr(combat, "command_execute_for_leader", False)):
                if agent.assigned_task == AssignedTask.ATTACK:
                    continue

            agent._command_exec_elapsed = float(getattr(agent, "_command_exec_elapsed", 0.0)) + dt
            if agent._command_exec_elapsed < interval:
                continue
            agent._command_exec_elapsed = 0.0

            if agent.assigned_task == AssignedTask.ATTACK:
                target = agent.assigned_target
                if target is None and agent.assigned_target_id:
                    target = self._resolve_target(env, agent.assigned_target_id)
                    agent.assigned_target = target
                # Track-strike: orchestrator owns strike_tracking_algorithm WP/mode
                # (incl. open-loop frozen LLA with dead/missing live target). Do not
                # hardcode PN+lead or demote to PATROL — that made Web algorithms inert.
                if _is_track_strike(env):
                    if target is not None and target.is_alive:
                        from .tracking_modes import (
                            active_outbound_missile,
                            compute_post_launch_breakaway_waypoint,
                        )

                        outbound = active_outbound_missile(agent, target)
                        if outbound is not None:
                            agent.command_tracking_mode = "preset_route"
                            agent.mission_waypoint = compute_post_launch_breakaway_waypoint(
                                agent, target
                            )
                        else:
                            self._try_auto_launch(env, agent, target, ctx.step_index)
                            if active_outbound_missile(agent, target) is not None:
                                agent.command_tracking_mode = "preset_route"
                                agent.mission_waypoint = compute_post_launch_breakaway_waypoint(
                                    agent, target
                                )
                    continue
                if target is None or not target.is_alive:
                    agent.assigned_task = AssignedTask.PATROL
                    agent.assigned_target = None
                    agent.assigned_target_id = None
                    continue
                from .tracking_modes import (
                    active_outbound_missile,
                    compute_lead_pursuit_waypoint,
                    compute_post_launch_breakaway_waypoint,
                )

                outbound = active_outbound_missile(agent, target)
                if outbound is not None:
                    # Missile already owns terminal PN — aircraft holds altitude & clears.
                    agent.command_tracking_mode = "preset_route"
                    agent.mission_waypoint = compute_post_launch_breakaway_waypoint(agent, target)
                else:
                    agent.command_tracking_mode = "proportional_nav"
                    agent.mission_waypoint = compute_lead_pursuit_waypoint(agent, target)
                    self._try_auto_launch(env, agent, target, ctx.step_index)
                    if active_outbound_missile(agent, target) is not None:
                        agent.command_tracking_mode = "preset_route"
                        agent.mission_waypoint = compute_post_launch_breakaway_waypoint(agent, target)
            elif agent.assigned_task == AssignedTask.TRACK:
                if _is_track_strike(env):
                    # Detect-phase guidance is owned by TrackStrikeMissionOrchestrator.
                    continue
                target = agent.assigned_target
                if target is None and agent.assigned_target_id:
                    target = self._resolve_target(env, agent.assigned_target_id)
                    agent.assigned_target = target
                if target is None or not target.is_alive:
                    agent.assigned_task = AssignedTask.FORMATION
                    agent.assigned_target = None
                    agent.assigned_target_id = None
                    continue
                from .tracking_modes import compute_lead_pursuit_waypoint

                agent.mission_waypoint = compute_lead_pursuit_waypoint(agent, target)
            elif agent.assigned_task == AssignedTask.FORMATION:
                if self._is_cluster_avoidance(env) or self._formation_skips_slot_keep(agent, env):
                    agent.assigned_task = AssignedTask.PATROL
                else:
                    waypoint = self._formation_waypoint(agent)
                    if waypoint is not None:
                        agent.mission_waypoint = waypoint
            elif agent.assigned_task == AssignedTask.RTB:
                agent.mission_waypoint = self._rtb_waypoint(agent, env)
            elif agent.assigned_task == AssignedTask.PATROL:
                if agent.mission_waypoint is None:
                    route = getattr(env.config, "patrol_routes", None) or {}
                    fid = getattr(agent, "formation_id", None)
                    points = route.get(agent.uid) or (route.get(fid) if fid else None)
                    if points:
                        agent.mission_waypoint = np.asarray(points[0], dtype=float)
            elif agent.assigned_task == AssignedTask.EVADE:
                agent.mission_waypoint = self._evade_waypoint(agent, env, ctx)

    def _return_wingmen_to_formation(self, env, ctx) -> None:
        combat = self.system_configs.get_combat()
        if not getattr(combat, "enable_formation_system", False):
            return
        if self._is_cluster_avoidance(env):
            return
        min_evade_s = float(getattr(combat, "formation_return_evade_min_s", 2.0))
        dt = float(env.time_interval)
        for agent in env.agents.values():
            if not agent.is_alive:
                continue
            if getattr(agent, "formation_role", FormationRole.FREE) != FormationRole.WINGMAN:
                continue
            if getattr(agent, "formation", None) is None:
                continue
            if self._formation_skips_slot_keep(agent, env):
                continue
            task = getattr(agent, "assigned_task", AssignedTask.FREE)
            # Track-strike mop-up / frozen aim may keep TRACK/ATTACK with a dead live
            # target; do not yank wingmen back onto formation slots.
            if _is_track_strike(env) and task in (AssignedTask.ATTACK, AssignedTask.TRACK):
                continue
            if task == AssignedTask.ATTACK:
                target = agent.assigned_target
                if target is None and agent.assigned_target_id:
                    target = self._resolve_target(env, agent.assigned_target_id)
                    agent.assigned_target = target
                if target is None or not target.is_alive:
                    self._assign_return_to_formation(agent)
                continue
            if task == AssignedTask.TRACK:
                target = agent.assigned_target
                if target is None and agent.assigned_target_id:
                    target = self._resolve_target(env, agent.assigned_target_id)
                    agent.assigned_target = target
                if target is None or not target.is_alive:
                    self._assign_return_to_formation(agent)
                continue
            if task == AssignedTask.EVADE:
                situation = ctx.info.get("situation", {}).get(agent.uid, {})
                if situation.get("known_hostile_missiles"):
                    agent._evade_elapsed = 0.0
                    continue
                elapsed = float(getattr(agent, "_evade_elapsed", 0.0)) + dt
                agent._evade_elapsed = elapsed
                if elapsed >= min_evade_s:
                    self._assign_return_to_formation(agent)

    @staticmethod
    def _formation_skips_slot_keep(agent, env=None) -> bool:
        """Skip formation slot rewrite when lanes must stay independent."""
        try:
            from clustercontrol.search_patrol import (
                formation_is_mixed_airframe,
                independent_patrol_lanes_enabled,
            )
        except ImportError:
            return False
        if env is not None and independent_patrol_lanes_enabled(env):
            return True
        return formation_is_mixed_airframe(getattr(agent, "formation", None))

    @staticmethod
    def _assign_return_to_formation(agent) -> None:
        agent.assigned_task = AssignedTask.FORMATION
        agent.assigned_target = None
        agent.assigned_target_id = None
        agent._evade_elapsed = 0.0
        formation = getattr(agent, "formation", None)
        if formation is not None and hasattr(formation, "get_wingman_desired_world_position"):
            try:
                agent.mission_waypoint = formation.get_wingman_desired_world_position(agent)
            except Exception as exc:
                logger.warning(
                    "Failed to assign formation waypoint for %s: %s",
                    getattr(agent, "uid", "?"),
                    exc,
                )

    def _try_auto_launch(self, env, agent, target, step_index: int) -> None:
        if get_remaining_missiles(env, agent.uid, agent) <= 0:
            return

        combat = self.system_configs.get_combat()
        guaranteed = bool(getattr(combat, "missile_guaranteed_hit", False))
        launches = list(getattr(agent, "_auto_launch_log", []) or [])

        solution = None
        if not guaranteed:
            from ..weapon.launch_envelope import evaluate_launch_solution

            try:
                ac_cfg = env.system_configs.get_aircraft(agent.uid)
                model = getattr(ac_cfg, "missile_model", "PN") or "PN"
            except Exception:
                model = "PN"
            missile_config = env._weapon_system.get_missile_config(model)
            solution = evaluate_launch_solution(agent, target, missile_config)
            if not solution.allowed:
                launches.append(
                    {
                        "step": step_index,
                        "target_id": target.uid,
                        "success": False,
                        "error_code": "NO_LAUNCH_SOLUTION",
                        "reason": solution.reason,
                        "range_m": solution.range_m,
                        "closing_mps": solution.radial_closing_mps,
                        "aspect": solution.aspect,
                        "estimated_intercept_s": solution.estimated_intercept_s,
                    }
                )
                agent._auto_launch_log = launches[-20:]
                return

        uid = f"M{step_index:04d}{self._next_missile_index:03d}"
        self._next_missile_index += 1
        result = env.try_launch_missile(
            agent,
            target,
            uid,
            # Dynamic launch envelope replaces fixed max-range distance gate.
            check_distance=False,
            check_angle=not guaranteed,
            check_cooldown=True,
        )
        entry = {
            "step": step_index,
            "target_id": target.uid,
            "success": result.success,
            "error_code": result.error_code,
        }
        if solution is not None:
            entry.update(
                {
                    "range_m": solution.range_m,
                    "closing_mps": solution.radial_closing_mps,
                    "aspect": solution.aspect,
                    "estimated_intercept_s": solution.estimated_intercept_s,
                }
            )
        launches.append(entry)
        agent._auto_launch_log = launches[-20:]

    @staticmethod
    def _resolve_target(env, target_id: Optional[str]):
        if not target_id:
            return None
        if target_id in env.agents:
            return env.agents[target_id]
        if target_id in env._tempsims:
            return env._tempsims[target_id]
        return None

    @staticmethod
    def _formation_waypoint(agent) -> Optional[np.ndarray]:
        formation = getattr(agent, "formation", None)
        role = getattr(agent, "formation_role", FormationRole.FREE)
        if formation is None:
            return None
        if role == FormationRole.WINGMAN and hasattr(formation, "get_wingman_desired_world_position"):
            return formation.get_wingman_desired_world_position(agent)
        leader = getattr(formation, "leader", None)
        if leader is not None and leader.is_alive:
            return leader.get_position().copy()
        return None

    @staticmethod
    def _rtb_waypoint(agent, env=None) -> np.ndarray:
        from clustercontrol.mission_lifecycle import rtb_waypoint_for_agent

        coord = getattr(env, "_cluster_coordinator", None) if env is not None else None
        dep_pts = getattr(coord, "_departure_points", None) if coord is not None else None
        return rtb_waypoint_for_agent(agent, dep_pts, env=env)

    @staticmethod
    def _evade_waypoint(agent, env, ctx) -> np.ndarray:
        pos = agent.get_position()
        situation = ctx.info.get("situation", {}).get(agent.uid, {})
        missile_ids = situation.get("known_hostile_missiles", []) or []
        if missile_ids:
            threat_pos = None
            for missile_id in missile_ids:
                if missile_id in env._tempsims:
                    threat_pos = env._tempsims[missile_id].get_position()
                    break
            if threat_pos is not None:
                away = pos - threat_pos
                norm = float(np.linalg.norm(away[:2]))
                if norm > 1e-3:
                    away[:2] = away[:2] / norm * 5000.0
                    away[2] = 0.0
                    return pos + away
        velocity = agent.get_velocity()
        speed = float(np.linalg.norm(velocity[:2]))
        if speed > 1e-3:
            direction = velocity[:2] / speed
            return pos + np.array([direction[0] * 5000.0, direction[1] * 5000.0, 0.0], dtype=float)
        return pos + np.array([5000.0, 0.0, 0.0], dtype=float)

    def _build_assignment_snapshot(self, env) -> Dict[str, dict]:
        combat = self.system_configs.get_combat()
        snapshot = {}
        for uid, agent in env.agents.items():
            task = getattr(agent, "assigned_task", AssignedTask.FREE)
            snapshot[uid] = {
                "assigned_task": task.value if isinstance(task, AssignedTask) else str(task),
                "assigned_target_id": getattr(agent, "assigned_target_id", None),
                "has_waypoint": getattr(agent, "mission_waypoint", None) is not None,
                "engagement_rule": get_agent_engagement_rule(agent, combat).name,
            }
        return snapshot
