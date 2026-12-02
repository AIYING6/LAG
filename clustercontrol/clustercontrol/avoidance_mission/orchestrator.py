"""Complete cluster penetration/avoidance mission orchestration."""

from __future__ import annotations

from typing import Any, Dict, Iterable, List, Optional

import numpy as np

from envs.JSBSim.systems.command.task_assignment import AssignedTask
from envs.JSBSim.systems.path_planning.avoidance.models import AvoidancePlanResult
from envs.JSBSim.systems.path_planning.avoidance.path_follower import ClusterPathFollower

from ..decision_mode import (
    activates_avoidance_replan_automatically,
    allows_avoidance_runtime_replan,
    requires_avoidance_replan_approval,
)
from ..mission_lifecycle import (
    agent_rtb_sticky_capture,
    apply_rtb,
    mark_agent_rtb_home,
    mission_complete,
    rtb_progress,
)
from ..types import ClusterDecisionMode, ClusterPhase
from .exposure import accumulate_threat_exposure_s, objectives_met_avoidance
from .path_manager import AvoidancePathManager
from .state import AvoidancePhase
from .threat_manager import ThreatManager


class AvoidanceMissionOrchestrator:
    def __init__(self) -> None:
        self.phase = AvoidancePhase.TAKEOFF
        self.threat_manager = ThreatManager()
        self.path_manager = AvoidancePathManager()
        self.path_follower = ClusterPathFollower()
        self._goal_neu: Optional[np.ndarray] = None
        self._pending_command_id: Optional[str] = None
        self._pending_result = None
        self._rtb_arrived: set[str] = set()
        self._rtb_entered_step: Optional[int] = None
        self._rtb_path: Optional[AvoidancePlanResult] = None
        self._rtb_paths: Dict[str, AvoidancePlanResult] = {}
        self._formation_stable_steps = 0
        self._form_up_step_count = 0
        self._failure_reason = ""
        self._last_guidance_targets: Dict[str, list[float]] = {}
        self._group_tracking: Dict[str, Dict[str, Any]] = {}
        self._decision_mode = ClusterDecisionMode.SOFTWARE_CLOSED.value
        self._last_replan_trigger = ""
        self._last_replan_outcome = ""
        self._blocked_runtime_replan_count = 0
        self._threat_exposure_s = 0.0
        self._next_initial_plan_step = 0

    def reset(self, env, coordinator) -> None:
        self.phase = AvoidancePhase.TAKEOFF
        self.threat_manager.reset(env)
        self.path_manager.reset(env)
        self.path_follower.reset()
        self._goal_neu = self._resolve_goal(env)
        self._pending_command_id = None
        self._pending_result = None
        self._rtb_arrived.clear()
        self._rtb_entered_step = None
        self._rtb_path = None
        self._rtb_paths = {}
        self._formation_stable_steps = 0
        self._form_up_step_count = 0
        self._failure_reason = ""
        self._last_guidance_targets.clear()
        self._group_tracking.clear()
        self._decision_mode = ClusterDecisionMode.SOFTWARE_CLOSED.value
        self._last_replan_trigger = ""
        self._last_replan_outcome = ""
        self._blocked_runtime_replan_count = 0
        self._threat_exposure_s = 0.0
        self._next_initial_plan_step = 0
        self._set_cluster_phase(coordinator, ClusterPhase.TAKEOFF)
        self._assign_patrol(env)
        for uid in getattr(env, "ego_ids", []) or []:
            agent = env.agents.get(uid)
            if agent is not None:
                agent._force_polyline_track = False

    def pre_command(self, env, ctx, mode: ClusterDecisionMode, coordinator) -> None:
        self._decision_mode = mode.value
        self.threat_manager.update(env, ctx)

        # Only assign PATROL during active flight phases; never during RTB / terminal.
        if self.phase not in (AvoidancePhase.RTB, AvoidancePhase.COMPLETE, AvoidancePhase.FAILED):
            self._assign_patrol(env)

        if self.phase == AvoidancePhase.TAKEOFF:
            if self._all_airborne(env):
                self.phase = AvoidancePhase.FORM_UP
                self._set_cluster_phase(coordinator, ClusterPhase.PATROL)

        if self.phase == AvoidancePhase.FORM_UP:
            self._form_up_step_count += 1
            combat = env.system_configs.get_combat()
            form_up_timeout = int(getattr(combat, "avoidance_form_up_timeout_steps", 600))
            if self._form_up_step_count > form_up_timeout:
                self._fail(coordinator, "form_up_timeout")
            elif self._formation_stable(env):
                leader = self._leader(env)
                if leader is None or self._goal_neu is None:
                    self._fail(coordinator, "missing_leader_or_goal")
                elif int(ctx.step_index) >= int(self._next_initial_plan_step):
                    result = self.path_manager.plan_initial(
                        env,
                        leader,
                        self._goal_neu,
                        self.threat_manager,
                        int(ctx.step_index),
                    )
                    if result.valid:
                        self.phase = AvoidancePhase.PENETRATION
                        self._failure_reason = ""
                    else:
                        # Retry after a short cooldown (avoid re-running 4s A* every tick).
                        self._failure_reason = result.reason
                        self.path_manager.last_failure_reason = result.reason or ""
                        self.path_manager.last_planning_status = "failure"
                        self._next_initial_plan_step = int(ctx.step_index) + 30
                        if self._form_up_step_count > form_up_timeout:
                            self._fail(coordinator, result.reason)

        if self.phase in (AvoidancePhase.PENETRATION, AvoidancePhase.REPLAN_PENDING):
            self._threat_exposure_s = accumulate_threat_exposure_s(
                self._threat_exposure_s,
                env,
                self.threat_manager.zones,
                accumulate=True,
            )
            self._handle_replan(env, ctx, mode, coordinator)

        if self.phase == AvoidancePhase.RTB:
            # Per-aircraft direct home — never rail a shared A* detour on RTB.
            apply_rtb(env, coordinator._departure_points, arrived_uids=self._rtb_arrived)

        self._publish(ctx, coordinator, env=env)

    def post_command(self, env, ctx, mode: ClusterDecisionMode, coordinator) -> None:
        self._decision_mode = mode.value
        if self.phase in (AvoidancePhase.PENETRATION, AvoidancePhase.REPLAN_PENDING):
            if self._all_reached_goal(env):
                combat = env.system_configs.get_combat()
                max_exposure = float(getattr(combat, "avoidance_max_threat_exposure_s", 5.0))
                if objectives_met_avoidance(
                    reached_goal=True,
                    threat_exposure_s=self._threat_exposure_s,
                    max_threat_exposure_s=max_exposure,
                ):
                    coordinator._objectives_met = True
                    self.phase = AvoidancePhase.BREACH_COMPLETE
                else:
                    self._fail(coordinator, "threat_exposure_exceeded")

        if self.phase == AvoidancePhase.BREACH_COMPLETE:
            self._enter_rtb(env, ctx, coordinator)

        if self.phase == AvoidancePhase.RTB:
            if self._rtb_entered_step is None:
                self._rtb_entered_step = int(ctx.step_index)
            rtb_elapsed = int(ctx.step_index) - self._rtb_entered_step
            # Fixed-wing aircraft may remain above the strict speed/heading
            # gate while already at the birth area.  Relax the capture gate
            # progressively instead of leaving the task in RTB forever.
            relaxed = rtb_elapsed >= 30
            prolonged = rtb_elapsed >= 90
            for uid in getattr(env, "ego_ids", []) or []:
                agent = env.agents.get(uid)
                if agent is None or not getattr(agent, "is_alive", True):
                    continue
                if str(uid) in self._rtb_arrived:
                    continue
                if agent_rtb_sticky_capture(
                    env,
                    coordinator._departure_points,
                    agent,
                    relaxed=relaxed,
                    prolonged=prolonged,
                ):
                    mark_agent_rtb_home(agent, coordinator._departure_points)
                    self._rtb_arrived.add(str(uid))
            ctx.info["cluster_rtb_progress"] = rtb_progress(
                env,
                coordinator._departure_points,
                arrived_uids=self._rtb_arrived,
                relaxed=relaxed,
                prolonged=prolonged,
            )
            if mission_complete(
                env,
                coordinator._departure_points,
                arrived_uids=self._rtb_arrived,
                relaxed=relaxed,
                prolonged=prolonged,
            ):
                self.phase = AvoidancePhase.COMPLETE
                coordinator._mission_complete = True
                self._set_cluster_phase(coordinator, ClusterPhase.COMPLETE)

        coordinator._replan_count = self.path_manager.replan_count
        self._publish(ctx, coordinator, env=env)

    def sync_guidance(self, env, ctx) -> Dict[str, Any]:
        """Called by PathPlanningCoordinator; this is the only avoidance waypoint writer."""
        # RTB: map may show a straight return segment, but guidance is apply_rtb
        # (each ego → own birth pose). Do not overwrite with path-follower slots.
        if self.phase == AvoidancePhase.RTB:
            self._refresh_comm_loss_rtb_waypoints(env)
            return self.state_dict(env=env)

        path_bundle: Dict[str, AvoidancePlanResult] = {}
        skip_arrived = False
        if self.phase in (AvoidancePhase.PENETRATION, AvoidancePhase.REPLAN_PENDING):
            if self.path_manager.active_paths:
                path_bundle = {
                    gid: path
                    for gid, path in self.path_manager.active_paths.items()
                    if path is not None and path.valid and len(path.waypoints_neu) >= 2
                }
            elif self.path_manager.active_path is not None and self.path_manager.active_path.valid:
                path_bundle = {"fleet": self.path_manager.active_path}

        if not path_bundle:
            self._refresh_comm_loss_rtb_waypoints(env)
            return self.state_dict(env=env)

        combat = env.system_configs.get_combat()
        spacing = float(getattr(combat, "formation_target_spacing_m", 250.0) or 250.0)
        default_formation = self._resolve_formation_type(env)
        arrived = self._rtb_arrived if skip_arrived else set()
        targets: Dict[str, List[float]] = {}
        group_tracking: Dict[str, Dict[str, Any]] = {}
        for group_id in sorted(path_bundle.keys()):
            path = path_bundle[group_id]
            snapshot = self.path_manager.group_snapshots.get(group_id) or {}
            members = [str(uid) for uid in (snapshot.get("member_ids") or [])]
            if not members and group_id == "fleet":
                members = [
                    str(uid)
                    for uid in (getattr(env, "ego_ids", []) or [])
                    if uid in env.agents and getattr(env.agents[uid], "is_alive", True)
                ]
            if skip_arrived:
                members = [uid for uid in members if uid not in arrived]
            # Comm-loss aircraft RTB alone — keep them off the shared path rail.
            members = [
                uid
                for uid in members
                if not self._is_comm_loss_rtb_agent(env.agents.get(uid))
            ]
            if not members:
                continue
            # Prefer live FormationManager / config over the plan-time snapshot so
            # runtime「编队变换」immediately reshapes path-follower slots.
            formation_type = default_formation or self._canonical_formation_type(
                snapshot.get("formation_type")
            )
            if formation_type and snapshot.get("formation_type") != formation_type:
                snapshot["formation_type"] = formation_type
            group_targets = self.path_follower.update(
                env,
                path.waypoints_neu,
                formation_type=formation_type or "line",
                spacing_m=spacing,
                member_uids=members,
            )
            targets.update(group_targets)
            group_tracking[group_id] = dict(self.path_follower.diagnostics)

        self._refresh_comm_loss_rtb_waypoints(env)
        self._last_guidance_targets = targets
        self._group_tracking = group_tracking
        # Aggregate primary diagnostics (worst cross-track / mean completion).
        if group_tracking:
            ratios = [
                float(item.get("completion_ratio") or 0.0) for item in group_tracking.values()
            ]
            cross = [
                float(item.get("cross_track_error_m") or 0.0) for item in group_tracking.values()
            ]
            self.path_follower._diagnostics = {
                "completion_ratio": float(sum(ratios) / len(ratios)) if ratios else 0.0,
                "cross_track_error_m": float(max(cross)) if cross else 0.0,
                "group_count": len(group_tracking),
                "groups": group_tracking,
            }
        state = self.state_dict(env=env)
        state["guidance_targets"] = targets
        ctx.info["cluster_avoidance"] = state
        return state

    def approve_replan(self, command_id: str, step: int) -> bool:
        if command_id != self._pending_command_id or self._pending_result is None:
            return False
        self.path_manager.activate(self._pending_result, step=step, count_as_replan=True)
        self._pending_command_id = None
        self._pending_result = None
        self.phase = AvoidancePhase.PENETRATION
        self._last_replan_outcome = "approved_and_activated"
        return True

    def reject_replan(self, command_id: str) -> bool:
        if command_id != self._pending_command_id:
            return False
        self.path_manager.reject_candidate()
        self._pending_command_id = None
        self._pending_result = None
        self.phase = AvoidancePhase.PENETRATION
        self._last_replan_outcome = "rejected_candidate_cleared"
        return True

    def replace_runtime_threats(self, items: Iterable[Dict[str, Any]]) -> None:
        self.threat_manager.replace_runtime(items)

    def set_goal_neu(self, goal_neu) -> None:
        """Update penetration goal (Web mid-mission route change)."""
        arr = np.asarray(goal_neu, dtype=float).reshape(-1)
        if arr.size < 3:
            raise ValueError("goal_neu must be [north, east, up]")
        self._goal_neu = arr[:3].copy()

    def force_replan(self, env, step: int, mode: ClusterDecisionMode, coordinator=None) -> bool:
        """Manual/API replan that still obeys the current decision mode."""
        self._decision_mode = mode.value
        self._last_replan_trigger = "force_replan"
        if not allows_avoidance_runtime_replan(mode):
            self._blocked_runtime_replan_count += 1
            self._last_replan_outcome = "blocked_open_loop"
            return False

        leader = self._leader(env)
        if leader is None or self._goal_neu is None:
            self._last_replan_outcome = "missing_leader_or_goal"
            return False

        result = self.path_manager.propose_replan(
            env,
            leader,
            self._goal_neu,
            self.threat_manager,
            step,
        )
        if not result.valid:
            self._failure_reason = result.reason
            self._last_replan_outcome = "planning_failed"
            return False

        self._failure_reason = ""
        if activates_avoidance_replan_automatically(mode):
            self.path_manager.activate(result, step=step, count_as_replan=True)
            self.phase = AvoidancePhase.PENETRATION
            self._last_replan_outcome = "activated"
            if coordinator is not None:
                coordinator._adaptation_events += 1
            return True

        if requires_avoidance_replan_approval(mode):
            if coordinator is None:
                self._last_replan_outcome = "missing_command_gate"
                return False
            return self._queue_replan_pending(
                coordinator,
                result,
                reason="manual_force_replan",
            )

        self._last_replan_outcome = "unsupported_mode"
        return False

    def _max_threat_exposure_s(self, env=None) -> float:
        if env is not None:
            combat = env.system_configs.get_combat()
            return float(getattr(combat, "avoidance_max_threat_exposure_s", 5.0))
        return 5.0

    def state_dict(self, env=None) -> Dict[str, Any]:
        mode = ClusterDecisionMode.from_string(self._decision_mode)
        max_exposure = self._max_threat_exposure_s(env)
        return {
            "phase": self.phase.value,
            "goal_neu": self._goal_neu.tolist() if self._goal_neu is not None else None,
            "decision_mode": self._decision_mode,
            "threat_version": self.threat_manager.version,
            "threat_zones": self.threat_manager.to_dict(),
            "pending_command_id": self._pending_command_id,
            "failure_reason": self._failure_reason,
            "rtb_arrived_uids": sorted(self._rtb_arrived),
            "threat_exposure_s": float(self._threat_exposure_s),
            "max_threat_exposure_s": max_exposure,
            "exposure_budget_ok": float(self._threat_exposure_s) <= max_exposure,
            "rtb_path": self._rtb_path.to_dict() if self._rtb_path is not None else None,
            "rtb_group_paths": [
                {
                    **dict(self.path_manager.group_snapshots.get(group_id) or {"group_id": group_id}),
                    "rtb_path": path.to_dict() if path is not None else None,
                }
                for group_id, path in sorted(self._rtb_paths.items())
            ],
            "replan_policy": {
                "runtime_replan_allowed": allows_avoidance_runtime_replan(mode),
                "activate_automatically": activates_avoidance_replan_automatically(mode),
                "requires_approval": requires_avoidance_replan_approval(mode),
            },
            "runtime_replan_allowed": allows_avoidance_runtime_replan(mode),
            "replan_requires_approval": requires_avoidance_replan_approval(mode),
            "active_path_frozen": not allows_avoidance_runtime_replan(mode),
            "last_replan_trigger": self._last_replan_trigger,
            "last_replan_outcome": self._last_replan_outcome,
            "blocked_runtime_replan_count": self._blocked_runtime_replan_count,
            "path_tracking": self.path_follower.diagnostics,
            "follower_diagnostics": self.path_follower.diagnostics,
            **self.path_manager.state_dict(),
        }

    def _handle_replan(self, env, ctx, mode: ClusterDecisionMode, coordinator) -> None:
        self._decision_mode = mode.value
        if self._pending_command_id is not None:
            return
        if not self.path_manager.needs_replan(env, self.threat_manager, int(ctx.step_index)):
            return

        self._last_replan_trigger = "threat_change"
        if not allows_avoidance_runtime_replan(mode):
            self._blocked_runtime_replan_count += 1
            self._last_replan_outcome = "blocked_open_loop"
            return

        leader = self._leader(env)
        if leader is None or self._goal_neu is None:
            self._last_replan_outcome = "missing_leader_or_goal"
            return

        result = self.path_manager.propose_replan(
            env,
            leader,
            self._goal_neu,
            self.threat_manager,
            int(ctx.step_index),
        )
        if not result.valid:
            self._failure_reason = result.reason
            self._last_replan_outcome = "planning_failed"
            return

        self._failure_reason = ""
        if activates_avoidance_replan_automatically(mode):
            self.path_manager.activate(result, step=int(ctx.step_index), count_as_replan=True)
            coordinator._adaptation_events += 1
            self._last_replan_outcome = "activated"
            return

        if requires_avoidance_replan_approval(mode):
            self._queue_replan_pending(
                coordinator,
                result,
                reason="active_path_blocked_by_updated_threat",
            )

    def _queue_replan_pending(self, coordinator, result, *, reason: str) -> bool:
        command = coordinator.command_gate.submit(
            "route_replan",
            {
                "reason": reason,
                "decision_mode": self._decision_mode,
                "algorithm": result.algorithm,
                "active_path_version": self.path_manager.active_path_version,
                "candidate_path_version": self.path_manager.candidate_path_version,
                "planning_time_ms": self.path_manager.last_planning_time_ms,
                "candidate_path": result.to_dict(),
            },
        )
        self._pending_command_id = command.command_id
        self._pending_result = result
        self.phase = AvoidancePhase.REPLAN_PENDING
        self._last_replan_outcome = "pending_approval"
        return True

    def _publish(self, ctx, coordinator, *, env=None) -> None:
        state = self.state_dict(env=env)
        state["guidance_targets"] = dict(self._last_guidance_targets)
        ctx.info["cluster_avoidance"] = state
        ctx.info["cluster_route_replan_pending"] = (
            {
                "command_id": self._pending_command_id,
                "action": "route_replan",
                "candidate_path": self._pending_result.to_dict() if self._pending_result else None,
            }
            if self._pending_command_id
            else None
        )
        ctx.info["cluster_pending_commands"] = coordinator.command_gate.list_pending()

    def _enter_rtb(self, env, ctx, coordinator) -> None:
        """Switch to RTB: each ego homes straight to its birth pose (map shows straight segment)."""
        self.phase = AvoidancePhase.RTB
        self._set_cluster_phase(coordinator, ClusterPhase.RTB)
        self.path_follower.reset()
        self._rtb_path, self._rtb_paths = self._plan_rtb_paths(env, coordinator, int(ctx.step_index))
        apply_rtb(env, coordinator._departure_points, arrived_uids=self._rtb_arrived)
        self._last_replan_outcome = "rtb_direct_home"

    def _plan_rtb_paths(
        self, env, coordinator, step: int
    ) -> tuple[Optional[AvoidancePlanResult], Dict[str, AvoidancePlanResult]]:
        """Straight current→home segment for map display only (not used for guidance)."""
        del step  # reserved; RTB no longer runs A* replan
        leader = self._leader(env)
        home = self._rtb_home_neu(env, coordinator)
        if leader is None or home is None:
            return None, {}
        start = np.asarray(leader.get_position(), dtype=float)[:3]
        straight = AvoidancePlanResult(
            algorithm="direct",
            waypoints_neu=[start, np.asarray(home, dtype=float)[:3]],
            valid=True,
            reason="rtb_direct_home",
            threat_version=self.threat_manager.version,
            metadata={"kind": "rtb_direct"},
        )
        return straight, {"fleet": straight}

    def _plan_rtb_path(self, env, coordinator, step: int) -> Optional[AvoidancePlanResult]:
        """Backward-compatible single RTB path helper."""
        primary, paths = self._plan_rtb_paths(env, coordinator, step)
        self._rtb_paths = paths
        return primary

    def _rtb_home_neu(self, env, coordinator) -> Optional[np.ndarray]:
        points = getattr(coordinator, "_departure_points", None) or {}
        leader = self._leader(env)
        if leader is not None:
            uid = str(getattr(leader, "uid", "") or "")
            if uid and uid in points:
                return np.asarray(points[uid], dtype=float)[:3].copy()
            dep = getattr(leader, "departure_point", None)
            if dep is not None:
                return np.asarray(dep, dtype=float)[:3].copy()
        samples = [
            np.asarray(pos, dtype=float)[:3]
            for pos in points.values()
            if pos is not None
        ]
        if not samples:
            return None
        return np.mean(np.stack(samples, axis=0), axis=0)

    def _assign_rtb_task_only(self, env, coordinator) -> None:
        """Mark RTB without overwriting path-follower waypoints."""
        sticky = {str(uid) for uid in self._rtb_arrived}
        for uid in getattr(env, "ego_ids", []) or []:
            agent = env.agents.get(uid)
            if agent is None or not getattr(agent, "is_alive", True):
                continue
            uid_s = str(uid)
            agent.assigned_target = None
            agent.assigned_target_id = None
            if uid_s in sticky:
                mark_agent_rtb_home(agent, coordinator._departure_points)
                agent.assigned_task = None
                agent.mission_waypoint = None
                continue
            agent.assigned_task = AssignedTask.RTB

    def _set_cluster_phase(self, coordinator, phase: ClusterPhase) -> None:
        coordinator._phase = phase
        coordinator._phases_seen.add(phase.value)

    def _fail(self, coordinator, reason: str) -> None:
        self.phase = AvoidancePhase.FAILED
        self._failure_reason = str(reason)
        self.path_manager.last_failure_reason = str(reason)
        self.path_manager.last_planning_status = "failure"
        coordinator._mission_complete = False

    @staticmethod
    def _canonical_formation_type(raw: Any) -> str:
        """Map FormationType / UI aliases onto path_follower slot keys."""
        if raw is None:
            return ""
        name = getattr(raw, "name", None)
        key = str(name if name is not None else raw).strip().lower().replace("-", "_")
        if key in {"line_abreast", "abreast", "spread", "line"}:
            return "line"
        if key in {"line_astern", "astern", "trail", "column"}:
            return "column"
        if key in {"echelon_left"}:
            return "echelon_left"
        if key in {"echelon", "echelon_right"}:
            return "echelon"
        if key in {"wedge", "combat_spread"}:
            return "wedge"
        if key in {"diamond"}:
            return "diamond"
        if key in {"square", "box"}:
            return "square"
        return key

    @classmethod
    def _resolve_formation_type(cls, env) -> str:
        """Prefer live FormationManager, then session overlay on env.config."""
        for uid in getattr(env, "ego_ids", []) or []:
            agent = env.agents.get(uid)
            if agent is None or not getattr(agent, "is_alive", True):
                continue
            formation = getattr(agent, "formation", None)
            if formation is None:
                continue
            resolved = cls._canonical_formation_type(getattr(formation, "formation_type", None))
            if resolved:
                return resolved
        cfg = getattr(env, "config", None)
        for attr in ("formation_type", "default_formation_type"):
            resolved = cls._canonical_formation_type(getattr(cfg, attr, None) if cfg is not None else None)
            if resolved:
                return resolved
        try:
            combat = env.system_configs.get_combat()
            resolved = cls._canonical_formation_type(getattr(combat, "default_formation_type", None))
            if resolved:
                return resolved
        except Exception:
            pass
        return "wedge"

    @staticmethod
    def _leader(env):
        candidates = []
        for uid in getattr(env, "ego_ids", []) or []:
            agent = env.agents.get(uid)
            if agent is not None and getattr(agent, "is_alive", True):
                candidates.append((str(uid), agent))
        candidates.sort(key=lambda item: item[0])
        return candidates[0][1] if candidates else None

    @staticmethod
    def _is_comm_loss_rtb_agent(agent) -> bool:
        if agent is None:
            return False
        return bool(
            getattr(agent, "_comm_loss_rtb", False)
            or getattr(agent, "_comm_forced_down", False)
        )

    def _refresh_comm_loss_rtb_waypoints(self, env) -> None:
        """Keep single-aircraft inject_comm_loss flying home every tick, then park."""
        from clustercontrol.mission_lifecycle import guide_agent_comm_loss_rtb

        dep_pts = getattr(env, "_departure_points", None) or {}
        coord = getattr(env, "_cluster_coordinator", None)
        if coord is not None:
            dep_pts = getattr(coord, "_departure_points", None) or dep_pts

        for uid in getattr(env, "ego_ids", []) or []:
            agent = env.agents.get(uid)
            if agent is None or not getattr(agent, "is_alive", True):
                continue
            if not self._is_comm_loss_rtb_agent(agent):
                continue
            guide_agent_comm_loss_rtb(agent, dep_pts, env=env)
            # Remember sticky arrival on the avoidance orchestrator too.
            if bool(getattr(agent, "_rtb_home_reached", False) or getattr(agent, "_rtb_parked", False)):
                self._rtb_arrived.add(str(uid))

    @staticmethod
    def _assign_patrol(env) -> None:
        for uid in getattr(env, "ego_ids", []) or []:
            agent = env.agents.get(uid)
            if agent is None or not getattr(agent, "is_alive", True):
                continue
            if getattr(agent, "_comm_loss_rtb", False):
                continue
            if getattr(agent, "assigned_task", None) != AssignedTask.RTB:
                agent.assigned_task = AssignedTask.PATROL

    @staticmethod
    def _resolve_goal(env) -> Optional[np.ndarray]:
        explicit = getattr(getattr(env, "config", None), "avoidance_goal_neu", None)
        if explicit is not None:
            return np.asarray(explicit, dtype=float)[:3].copy()
        routes = getattr(getattr(env, "config", None), "patrol_routes", None) or {}
        if isinstance(routes, dict):
            for key in sorted(routes):
                route = routes.get(key) or []
                if route:
                    return np.asarray(route[-1], dtype=float)[:3].copy()
        return None

    @staticmethod
    def _mission_active_agents(env):
        agents = []
        for uid in getattr(env, "ego_ids", []) or []:
            agent = env.agents.get(uid)
            if agent is None or not getattr(agent, "is_alive", True):
                continue
            if getattr(agent, "_comm_loss_rtb", False):
                continue
            if getattr(agent, "assigned_task", None) == AssignedTask.RTB:
                continue
            agents.append(agent)
        return agents

    @staticmethod
    def _all_airborne(env) -> bool:
        combat = env.system_configs.get_combat()
        minimum_altitude = float(getattr(combat, "avoidance_takeoff_altitude_m", 250.0))
        alive = AvoidanceMissionOrchestrator._mission_active_agents(env)
        return bool(alive) and all(float(agent.get_position()[2]) >= minimum_altitude for agent in alive)

    def _formation_stable(self, env) -> bool:
        combat = env.system_configs.get_combat()
        required_steps = int(getattr(combat, "avoidance_formation_stable_steps", 15))
        max_dispersion = float(getattr(combat, "avoidance_max_formation_dispersion_m", 3000.0))
        points = []
        for agent in self._mission_active_agents(env):
            points.append(np.asarray(agent.get_position(), dtype=float)[:2])
        dispersion = 0.0
        for i in range(len(points)):
            for j in range(i + 1, len(points)):
                dispersion = max(dispersion, float(np.linalg.norm(points[i] - points[j])))
        if points and dispersion <= max_dispersion:
            self._formation_stable_steps += 1
        else:
            self._formation_stable_steps = 0
        return self._formation_stable_steps >= required_steps

    def _all_reached_goal(self, env) -> bool:
        if self._goal_neu is None:
            return False
        combat = env.system_configs.get_combat()
        arrival = float(getattr(combat, "avoidance_goal_arrival_radius_m", 1000.0))
        arrival += self.path_manager._formation_radius(env)
        alive = self._mission_active_agents(env)
        return bool(alive) and all(
            float(np.linalg.norm(np.asarray(agent.get_position(), dtype=float)[:2] - self._goal_neu[:2])) <= arrival
            for agent in alive
        )
