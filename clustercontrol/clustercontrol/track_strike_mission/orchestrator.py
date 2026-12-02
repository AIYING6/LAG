"""Track-strike L1 orchestration — patrol, identify, engage, RTB (red ego vs blue)."""

from __future__ import annotations

from typing import Any, Dict, Optional, Set, TYPE_CHECKING

import numpy as np

from ..decision_mode import (
    allows_auto_engage,
    allows_auto_restrike,
    allows_strike_reassignment,
    requires_human_approval,
    requires_restrike_approval,
    uses_fixed_target_strike,
)
from ..mission_lifecycle import (
    agent_rtb_sticky_capture,
    apply_rtb,
    mark_agent_rtb_home,
    capture_departure_points,
    mission_complete,
    rtb_progress,
)
from ..search_identify import SearchIdentifyTracker, blue_target_count, targets_required
from ..search_mission.orchestrator import SearchMissionOrchestrator
from ..search_patrol import PatrolGuidance
from ..types import ClusterDecisionMode, ClusterPhase
from .approach import (
    build_direct_approach_path,
    carrot_along_path,
    neu_path_to_latlon,
    should_replan_approach,
)
from .guidance import (
    StrikeTrackingAlgorithm,
    command_tracking_mode_for_algorithm,
    compute_strike_intercept_waypoint,
    frozen_lla_to_neu,
    resolve_strike_tracking_algorithm,
    smooth_strike_waypoint,
)


class TrackStrikeMissionOrchestrator:
    """Red-friendly track/strike lifecycle on SearchEnv + clustercontrol stack."""

    def __init__(self) -> None:
        self._patrol = PatrolGuidance()
        self._identify_tracker = SearchIdentifyTracker()
        self._search_bootstrap = SearchMissionOrchestrator()
        self._departure_points: Dict[str, Any] = {}
        self._targets_identified = 0
        self._targets_required = 1
        self._targets_tracked = 0
        self._engage_approved = False
        self._engage_pending_submitted = False
        self._restrike_pending_submitted = False
        self._restrike_pending = False
        self._mission_complete = False
        self._mission_complete_step: Optional[int] = None
        self._objectives_met = False
        self._objectives_met_step: Optional[int] = None
        self._rtb_arrived: Set[str] = set()
        self._rtb_entered_step: Optional[int] = None
        self._track_assignments: Dict[str, str] = {}
        self._strike_assignments: Dict[str, str] = {}
        self._assignments_frozen = False
        self._strike_applied = False
        # Per-step assignment/guidance refresh vs true weapons-wave start (restrike timer).
        self._last_assignment_refresh_step: Optional[int] = None
        self._strike_wave_started_step: Optional[int] = None
        self._pending_strike_wave = False
        self._detect_entered_step: Optional[int] = None
        self._frozen_target_positions: Dict[str, Dict[str, float]] = {}
        self._blue_roster: list[str] = []
        self._tracking_algorithm = StrikeTrackingAlgorithm.LEAD_PURSUIT
        self._approach_paths: Dict[str, list] = {}
        self._approach_indices: Dict[str, int] = {}
        self._approach_plan_step: Dict[str, int] = {}
        self._approach_goal_lla: Dict[str, Dict[str, float]] = {}

    def approve_engage(self) -> None:
        """Approve initial engage or a restrike wave (human-in-loop)."""
        # Restrike approval must start a new wave clock; first engage uses first apply.
        if self._strike_applied:
            self._pending_strike_wave = True
        self._engage_approved = True
        self._engage_pending_submitted = False
        self._restrike_pending_submitted = False
        self._restrike_pending = False

    def reset(self, env, coord: "ClusterCoordinator") -> None:
        self._departure_points = capture_departure_points(env)
        coord._departure_points = self._departure_points
        coord._departure_headings = dict(getattr(env, "_departure_headings", {}) or {})
        self._identify_tracker.reset(env)
        env._search_identify_tracker = self._identify_tracker
        self._search_bootstrap._ensure_patrol_routes(env)
        self._patrol.reset(env)
        self._blue_roster = [str(uid) for uid in (getattr(env, "enm_ids", []) or [])]
        self._targets_required = max(1, len(self._blue_roster) or blue_target_count(env))
        self._targets_identified = 0
        self._targets_tracked = 0
        self._engage_approved = False
        self._engage_pending_submitted = False
        self._restrike_pending_submitted = False
        self._restrike_pending = False
        self._mission_complete = False
        self._mission_complete_step = None
        self._objectives_met = False
        self._objectives_met_step = None
        self._rtb_arrived.clear()
        self._rtb_entered_step = None
        self._track_assignments.clear()
        self._strike_assignments.clear()
        self._assignments_frozen = False
        self._strike_applied = False
        self._last_assignment_refresh_step = None
        self._strike_wave_started_step = None
        self._pending_strike_wave = False
        self._detect_entered_step = None
        self._frozen_target_positions.clear()
        self._approach_paths.clear()
        self._approach_indices.clear()
        self._approach_plan_step.clear()
        self._approach_goal_lla.clear()
        self._tracking_algorithm = self._resolve_tracking_algorithm(env)
        coord._phase = ClusterPhase.PATROL
        coord._phases_seen.add(ClusterPhase.PATROL.value)

    def _refresh_identify_state(self, env, ctx) -> None:
        self._targets_identified = self._identify_tracker.update(ctx.info, env)
        self._targets_tracked = self._identify_tracker.targets_tracked
        self._targets_required = targets_required(env)

    def _rtb_relaxed(self, ctx) -> bool:
        if self._rtb_entered_step is None:
            return False
        return (ctx.step_index - self._rtb_entered_step) >= 30

    def _rtb_prolonged(self, ctx) -> bool:
        if self._rtb_entered_step is None:
            return False
        return (ctx.step_index - self._rtb_entered_step) >= 90

    def pre_command(self, env, ctx, coord: "ClusterCoordinator", mode: ClusterDecisionMode) -> None:
        self._refresh_identify_state(env, ctx)

        if coord._phase == ClusterPhase.RTB:
            if self._rtb_entered_step is None:
                self._rtb_entered_step = ctx.step_index
            relaxed = self._rtb_relaxed(ctx)
            prolonged = self._rtb_prolonged(ctx)
            self._record_rtb_arrivals(env, relaxed=relaxed, prolonged=prolonged)
            self._prepare_rtb(env, coord)
            return

        if coord._phase in (ClusterPhase.PATROL, ClusterPhase.TAKEOFF):
            self._patrol.apply(env)
            from ..search_sensor_boundary import apply_search_sensor_boundary_to_ego

            apply_search_sensor_boundary_to_ego(env)
        elif coord._phase == ClusterPhase.DETECT:
            self._capture_open_loop_targets(env, mode)
            self._apply_track_guidance(env, mode, coord=coord, step=int(ctx.step_index))
        elif coord._phase == ClusterPhase.ENGAGE and self._engage_allowed(mode):
            self.apply_pre_strike(env, coord, mode, step=int(ctx.step_index))

    def post_command(self, env, ctx, mode: ClusterDecisionMode, coord: "ClusterCoordinator") -> None:
        self._refresh_identify_state(env, ctx)
        self._advance_phases(env, ctx, mode, coord)
        # Sync lifecycle flags even when _advance_phases returns early (RTB/COMPLETE).
        # SessionRunner stops only on cluster_mission_complete ← coord._mission_complete.
        # mission_complete implies objectives were already met (BDA then RTB).
        if self._mission_complete and not self._objectives_met:
            self._objectives_met = True
            if self._objectives_met_step is None:
                self._objectives_met_step = int(getattr(ctx, "step_index", 0) or 0)
        coord._targets_identified = self._targets_identified
        coord._objectives_met = self._objectives_met
        coord._mission_complete = self._mission_complete
        ctx.info["cluster_objectives_met"] = self._objectives_met
        ctx.info["cluster_objectives_met_step"] = self._objectives_met_step
        ctx.info["cluster_mission_complete"] = self._mission_complete
        ctx.info["cluster_mission_complete_step"] = self._mission_complete_step
        ctx.info["cluster_restrike_pending"] = bool(self._restrike_pending)
        self._publish_progress(env, ctx, coord, mode)
        from ..search_orchestration_viz import build_search_orchestration

        ctx.info["cluster_orchestration"] = self._enrich_orchestration(
            env,
            mode,
            build_search_orchestration(
                env,
                self._patrol,
                departure_points=self._departure_points,
            ),
        )
        dep_snapshot = {}
        for uid, pt in self._departure_points.items():
            arr = pt.tolist() if hasattr(pt, "tolist") else list(pt)
            dep_snapshot[str(uid)] = arr
        if dep_snapshot:
            ctx.info["departure_points"] = dep_snapshot
        ctx.info["cluster_pending_commands"] = coord.command_gate.list_pending()
        ctx.info["cluster_frozen_targets"] = dict(self._frozen_target_positions)
        ctx.info["cluster_strike_aim_points"] = dict(self._approach_goal_lla)

    def apply_pre_strike(
        self,
        env,
        coord: "ClusterCoordinator",
        mode: ClusterDecisionMode,
        *,
        step: Optional[int] = None,
    ) -> None:
        if coord._phase == ClusterPhase.ENGAGE and self._engage_allowed(mode):
            self._apply_strike_assignments(env, coord, mode, step=step)

    def _capture_open_loop_targets(self, env, mode: ClusterDecisionMode) -> None:
        if not uses_fixed_target_strike(mode):
            return
        for uid in self._identify_tracker.identified_uids:
            target = env.agents.get(uid)
            if target is None or not target.is_alive or uid in self._frozen_target_positions:
                continue
            try:
                lon, lat, alt = [float(v) for v in target.get_geodetic()]
            except Exception:
                pos = target.get_position()
                if pos is None or len(pos) < 3:
                    continue
                lon, lat, alt = float(pos[0]), float(pos[1]), float(pos[2])
            self._frozen_target_positions[str(uid)] = {"lat": lat, "lon": lon, "alt": alt}

    def _engage_allowed(self, mode: ClusterDecisionMode) -> bool:
        if requires_human_approval(mode) or requires_restrike_approval(mode):
            return self._engage_approved
        return True

    def _bda_objectives_met(self, env) -> bool:
        """Strike objectives = BDA complete (all roster blues destroyed), not identify."""
        bda = self._strike_bda(env)
        if not bda.get("mission_complete"):
            return False
        return bool(self._strike_applied or self._targets_identified > 0)

    def _mark_objectives_met(self, ctx, coord: "ClusterCoordinator") -> None:
        if self._objectives_met:
            return
        self._objectives_met = True
        self._objectives_met_step = int(getattr(ctx, "step_index", 0) or 0)
        coord._objectives_met = True

    def _min_restrike_interval(self, env) -> int:
        mg = getattr(getattr(env, "config", None), "mission_geometry", None) or {}
        strike_cfg = mg.get("strike") if isinstance(mg, dict) else {}
        return max(10, int((strike_cfg or {}).get("min_restrike_interval_steps", 25)))

    def _min_patrol_steps(self, env) -> int:
        mg = getattr(getattr(env, "config", None), "mission_geometry", None) or {}
        patrol_cfg = mg.get("patrol") if isinstance(mg, dict) else {}
        # A route search ends on actual sensor discovery.  Keep the optional
        # config override, but never add an implicit timer to bare scenarios.
        return max(0, int((patrol_cfg or {}).get("min_patrol_steps", 0)))

    def _min_detect_steps(self, env) -> int:
        mg = getattr(getattr(env, "config", None), "mission_geometry", None) or {}
        identify_cfg = mg.get("identify") if isinstance(mg, dict) else {}
        return max(1, int((identify_cfg or {}).get("min_detect_steps", 5)))

    def _engage_range_m(self, env) -> float:
        mg = getattr(getattr(env, "config", None), "mission_geometry", None) or {}
        strike_cfg = mg.get("strike") if isinstance(mg, dict) else {}
        configured = float((strike_cfg or {}).get("engage_range_m", 9000.0) or 9000.0)
        try:
            missile = env.system_configs.get_missile()
            max_range = float(getattr(missile, "max_range", configured) or configured)
        except Exception:
            max_range = configured
        return max(1000.0, min(configured, max_range))

    def _approach_waypoint_count(self, env) -> int:
        mg = getattr(getattr(env, "config", None), "mission_geometry", None) or {}
        strike_cfg = mg.get("strike") if isinstance(mg, dict) else {}
        return max(2, int((strike_cfg or {}).get("approach_waypoints", 5)))

    def _approach_replan_steps(self, env) -> int:
        mg = getattr(getattr(env, "config", None), "mission_geometry", None) or {}
        strike_cfg = mg.get("strike") if isinstance(mg, dict) else {}
        return max(5, int((strike_cfg or {}).get("approach_replan_steps", 25)))

    def _neu_to_aim_lla(self, env, neu) -> Optional[Dict[str, float]]:
        """Convert an algorithm intercept NEU point to map LLA aim."""
        try:
            from envs.JSBSim.utils.utils import NEU2LLA

            arr = np.asarray(neu, dtype=float).reshape(-1)
            bfc = getattr(getattr(env, "config", None), "battle_field_center", None) or [120.0, 60.0, 0.0]
            lon0, lat0, alt0 = float(bfc[0]), float(bfc[1]), float(bfc[2])
            lon, lat, alt = NEU2LLA(
                float(arr[0]),
                float(arr[1]),
                float(arr[2] if arr.size > 2 else 0.0),
                lon0,
                lat0,
                alt0,
            )
            return {"lat": float(lat), "lon": float(lon), "alt": float(alt)}
        except Exception:
            return None

    def _aim_lla_for_target(self, env, target_uid: str, mode: ClusterDecisionMode) -> Optional[Dict[str, float]]:
        if uses_fixed_target_strike(mode):
            frozen = self._frozen_target_positions.get(str(target_uid))
            if frozen is not None:
                return dict(frozen)
        target = env.agents.get(target_uid)
        if target is None or not target.is_alive:
            return self._frozen_target_positions.get(str(target_uid))
        # Prefer algorithm intercept (lead / PN short-lead / pure) so Web aim markers differ.
        for ego_uid, tgt in self._track_assignments.items():
            if str(tgt) != str(target_uid):
                continue
            agent = env.agents.get(ego_uid)
            if agent is None or not agent.is_alive:
                continue
            aim_neu = self._target_waypoint_neu(env, agent, target_uid, mode)
            if aim_neu is not None:
                aim = self._neu_to_aim_lla(env, aim_neu)
                if aim is not None:
                    return aim
        try:
            lon, lat, alt = [float(v) for v in target.get_geodetic()]
            return {"lat": lat, "lon": lon, "alt": alt}
        except Exception:
            return None

    def _horiz_range_to_aim(self, agent, aim_neu: np.ndarray) -> float:
        pos = np.asarray(agent.get_position(), dtype=float)
        goal = np.asarray(aim_neu, dtype=float)
        return float(np.linalg.norm(pos[:2] - goal[:2]))

    def _any_ego_in_engage_envelope(self, env, mode: ClusterDecisionMode) -> bool:
        envelope = self._engage_range_m(env)
        for ego_uid, target_uid in self._track_assignments.items():
            agent = env.agents.get(ego_uid)
            if agent is None or not agent.is_alive:
                continue
            # Weapon range is measured to the live target, not the algorithm's
            # lead/intercept waypoint.  Using the latter delayed engagement by
            # the lead distance and made a target already inside range appear
            # unreachable.
            target = env.agents.get(target_uid)
            if target is not None and getattr(target, "is_alive", True):
                aim = np.asarray(target.get_position(), dtype=float)
            else:
                aim = self._target_waypoint_neu(env, agent, target_uid, mode)
            if aim is None:
                continue
            if self._horiz_range_to_aim(agent, aim) <= envelope:
                return True
        return False

    def _plan_or_follow_approach(
        self,
        env,
        ego_uid: str,
        target_uid: str,
        mode: ClusterDecisionMode,
        *,
        step: int,
        coord: Optional["ClusterCoordinator"] = None,
    ) -> Optional[np.ndarray]:
        agent = env.agents.get(ego_uid)
        if agent is None or not agent.is_alive:
            return None
        goal = self._target_waypoint_neu(env, agent, target_uid, mode)
        if goal is None:
            return None
        path = self._approach_paths.get(ego_uid)
        need_plan = path is None or len(path) < 2
        if not need_plan and allows_strike_reassignment(mode):
            last = self._approach_plan_step.get(ego_uid)
            due = last is None or (step - int(last)) >= self._approach_replan_steps(env)
            if due and should_replan_approach(path or [], goal):
                need_plan = True
                if coord is not None:
                    coord._adaptation_events += 1
        if need_plan:
            start = np.asarray(agent.get_position(), dtype=float)
            path = build_direct_approach_path(
                start,
                goal,
                num_waypoints=self._approach_waypoint_count(env),
            )
            self._approach_paths[ego_uid] = path
            self._approach_indices[ego_uid] = 0
            self._approach_plan_step[ego_uid] = step
            # Store the algorithm intercept (goal), not the live target LLA alone.
            aim_lla = self._neu_to_aim_lla(env, goal) or self._aim_lla_for_target(env, target_uid, mode)
            if aim_lla is not None:
                self._approach_goal_lla[ego_uid] = aim_lla
        carrot, idx = carrot_along_path(
            self._approach_paths.get(ego_uid) or [],
            agent.get_position(),
            index=self._approach_indices.get(ego_uid, 0),
        )
        self._approach_indices[ego_uid] = idx
        return carrot

    def _should_enter_detect(self, env, ctx, coord: "ClusterCoordinator") -> bool:
        if coord._phase not in (ClusterPhase.PATROL, ClusterPhase.TAKEOFF):
            return False
        if self._targets_identified <= 0:
            return False
        # Hold patrol for configured min steps even if sensors identify early.
        return int(ctx.step_index) >= self._min_patrol_steps(env)

    def _destroy_required(self, env) -> str:
        mg = getattr(getattr(env, "config", None), "mission_geometry", None) or {}
        strike_cfg = mg.get("strike") if isinstance(mg, dict) else {}
        return str((strike_cfg or {}).get("destroy_required", "all") or "all").lower()

    def _enter_detect_phase(self, env, ctx, coord: "ClusterCoordinator") -> None:
        # Pre-detection search follows the selected route on a physical rail.
        # Once a target is found, hand aircraft control back to tracking guidance.
        self._patrol.disable_track_strike_route_rail(env)
        coord._phase = ClusterPhase.DETECT
        coord._phases_seen.add(ClusterPhase.DETECT.value)
        setattr(env, "_cluster_phase", ClusterPhase.DETECT.value)
        if self._detect_entered_step is None:
            self._detect_entered_step = ctx.step_index
        ctx.info.setdefault("cluster_events", []).append(
            {"type": "auto_detect", "step": ctx.step_index}
        )

    def _enter_engage_phase(
        self,
        env,
        ctx,
        mode: ClusterDecisionMode,
        coord: "ClusterCoordinator",
    ) -> None:
        coord._phase = ClusterPhase.ENGAGE
        coord._phases_seen.add(ClusterPhase.ENGAGE.value)
        setattr(env, "_cluster_phase", ClusterPhase.ENGAGE.value)
        ctx.info.setdefault("cluster_events", []).append(
            {"type": "auto_engage", "step": ctx.step_index}
        )
        if mode == ClusterDecisionMode.SOFTWARE_CLOSED:
            coord._adaptation_events = int(getattr(coord, "_adaptation_events", 0) or 0) + 1
        if self._engage_allowed(mode) or allows_auto_engage(mode):
            # Open/closed enter with weapons free; human only after approve_engage.
            if allows_auto_engage(mode):
                self._engage_approved = True
            self.apply_pre_strike(env, coord, mode, step=int(ctx.step_index))

    def _maybe_request_restrike(
        self,
        env,
        ctx,
        mode: ClusterDecisionMode,
        coord: "ClusterCoordinator",
    ) -> None:
        if not requires_restrike_approval(mode):
            return
        if self._alive_blue_count(env) <= 0 or not self._strike_applied:
            return
        if self._restrike_pending_submitted or self._engage_approved:
            return
        wave_step = self._strike_wave_started_step
        if wave_step is None:
            return
        if ctx.step_index - wave_step < self._min_restrike_interval(env):
            return
        pending = coord.command_gate.list_pending()
        if any(cmd.get("action") == "restrike" for cmd in pending):
            self._restrike_pending = True
            self._restrike_pending_submitted = True
            return
        coord.command_gate.submit(
            "restrike",
            {
                "command": "restrike",
                "targets_alive": self._alive_blue_count(env),
                "targets_destroyed": self._strike_bda(env).get("targets_destroyed", 0),
                "identified_uids": sorted(self._identify_tracker.identified_uids),
            },
        )
        self._restrike_pending = True
        self._restrike_pending_submitted = True
        ctx.info["cluster_restrike_pending"] = True
        ctx.info.setdefault("cluster_events", []).append(
            {"type": "restrike_pending", "step": ctx.step_index}
        )

    def _maybe_restrike_wave(
        self,
        env,
        ctx,
        mode: ClusterDecisionMode,
        coord: "ClusterCoordinator",
    ) -> None:
        if self._alive_blue_count(env) <= 0 or not self._strike_applied:
            return
        wave_step = self._strike_wave_started_step
        if wave_step is None:
            return
        if ctx.step_index - wave_step < self._min_restrike_interval(env):
            return
        if allows_auto_restrike(mode):
            self._apply_strike_assignments(
                env, coord, mode, step=int(ctx.step_index), start_new_wave=True
            )
            coord._adaptation_events += 1
            ctx.info.setdefault("cluster_events", []).append(
                {"type": "auto_restrike", "step": ctx.step_index}
            )
            return
        if requires_restrike_approval(mode):
            # End weapons-free window until operator approves another wave.
            self._engage_approved = False
            self._maybe_request_restrike(env, ctx, mode, coord)

    def _advance_phases(
        self,
        env,
        ctx,
        mode: ClusterDecisionMode,
        coord: "ClusterCoordinator",
    ) -> None:
        if coord._phase == ClusterPhase.COMPLETE:
            ctx.info["cluster_rtb_progress"] = 1.0
            ctx.info["cluster_mission_complete"] = True
            if self._mission_complete_step is not None:
                ctx.info["cluster_mission_complete_step"] = self._mission_complete_step
            return

        if coord._phase == ClusterPhase.RTB:
            if self._rtb_entered_step is None:
                self._rtb_entered_step = ctx.step_index
            relaxed = self._rtb_relaxed(ctx)
            prolonged = self._rtb_prolonged(ctx)
            self._record_rtb_arrivals(env, relaxed=relaxed, prolonged=prolonged)
            ctx.info["cluster_rtb_progress"] = rtb_progress(
                env,
                self._departure_points,
                arrived_uids=self._rtb_arrived,
                relaxed=relaxed,
                prolonged=prolonged,
            )
            self._prepare_rtb(env, coord)
            if mission_complete(
                env,
                self._departure_points,
                arrived_uids=self._rtb_arrived,
                relaxed=relaxed,
                prolonged=prolonged,
            ):
                self._mission_complete = True
                if self._mission_complete_step is None:
                    self._mission_complete_step = int(ctx.step_index)
                coord._mission_complete = True
                self._mark_objectives_met(ctx, coord)
                coord._phase = ClusterPhase.COMPLETE
                coord._phases_seen.add(ClusterPhase.COMPLETE.value)
                ctx.info["cluster_rtb_progress"] = 1.0
                ctx.info["cluster_mission_complete"] = True
                ctx.info["cluster_mission_complete_step"] = self._mission_complete_step
                setattr(env, "_cluster_phase", ClusterPhase.COMPLETE.value)
            return

        if self._bda_objectives_met(env) and coord._phase not in (
            ClusterPhase.RTB,
            ClusterPhase.COMPLETE,
        ):
            self._mark_objectives_met(ctx, coord)
            if self._rtb_entered_step is None:
                self._rtb_entered_step = ctx.step_index
            coord._phase = ClusterPhase.RTB
            coord._phases_seen.add(ClusterPhase.RTB.value)
            self._restrike_pending = False
            self._prepare_rtb(env, coord)
            ctx.info.setdefault("cluster_events", []).append(
                {"type": "auto_rtb", "reason": "targets_destroyed", "step": ctx.step_index}
            )
            return

        if coord._phase == ClusterPhase.TAKEOFF and ctx.step_index > 5:
            coord._phase = ClusterPhase.PATROL
            coord._phases_seen.add(ClusterPhase.PATROL.value)

        if self._should_enter_detect(env, ctx, coord):
            self._enter_detect_phase(env, ctx, coord)
            self._capture_open_loop_targets(env, mode)

        if coord._phase == ClusterPhase.DETECT:
            self._capture_open_loop_targets(env, mode)
            self._apply_track_guidance(env, mode, coord=coord, step=int(ctx.step_index))

        if coord._phase == ClusterPhase.DETECT and self._targets_identified >= min(1, self._targets_required):
            detect_ready = (
                self._detect_entered_step is not None
                and ctx.step_index - self._detect_entered_step >= self._min_detect_steps(env)
            )
            in_envelope = self._any_ego_in_engage_envelope(env, mode)
            # Approach first: hold engage until weapon envelope (or human Pending at envelope).
            if detect_ready and in_envelope:
                if not allows_auto_engage(mode) and not self._engage_approved:
                    if not self._engage_pending_submitted:
                        coord.command_gate.submit(
                            "engage",
                            {
                                "command": "strike",
                                "targets_identified": self._targets_identified,
                                "identified_uids": sorted(self._identify_tracker.identified_uids),
                                "in_envelope": True,
                            },
                        )
                        self._engage_pending_submitted = True
                    ctx.info["cluster_restrike_pending"] = False
                elif self._engage_allowed(mode) or allows_auto_engage(mode):
                    self._enter_engage_phase(env, ctx, mode, coord)

        if coord._phase == ClusterPhase.ENGAGE:
            self._capture_open_loop_targets(env, mode)
            if self._engage_allowed(mode):
                self.apply_pre_strike(env, coord, mode, step=int(ctx.step_index))
                self._maybe_restrike_wave(env, ctx, mode, coord)
            else:
                self._maybe_request_restrike(env, ctx, mode, coord)

        coord._objectives_met = self._objectives_met
        coord._mission_complete = self._mission_complete

    def _alive_ego_ids(self, env) -> list[str]:
        ids: list[str] = []
        for uid in (getattr(env, "ego_ids", []) or []):
            agent = env.agents.get(uid)
            if agent is None or not agent.is_alive:
                continue
            # Single-aircraft inject_comm_loss: that jet RTBs alone and must not
            # be re-tasked onto TRACK/ATTACK by the strike orchestrator.
            if getattr(agent, "_comm_loss_rtb", False):
                continue
            ids.append(str(uid))
        return ids

    def _alive_blue_ids(self, env) -> list[str]:
        return [
            str(uid)
            for uid in (getattr(env, "enm_ids", []) or [])
            if uid in env.agents and env.agents[uid].is_alive
        ]

    def _prune_dead_assignments(self, env, assignments: Dict[str, str]) -> None:
        for ego_uid in list(assignments.keys()):
            target_uid = assignments[ego_uid]
            agent = env.agents.get(ego_uid)
            target = env.agents.get(target_uid)
            if agent is None or not agent.is_alive or target is None or not target.is_alive:
                del assignments[ego_uid]

    def _assign_new_track_pairs(
        self,
        env,
        *,
        identified: list[str],
        ego_ids: list[str],
    ) -> None:
        if not identified or not ego_ids:
            return
        unassigned = [uid for uid in ego_ids if uid not in self._track_assignments]
        if not unassigned:
            return
        assigned_targets = set(self._track_assignments.values())
        available = [uid for uid in identified if uid in env.agents and env.agents[uid].is_alive]
        if not available:
            return
        for idx, ego_uid in enumerate(unassigned):
            preferred = available[idx % len(available)]
            if preferred not in assigned_targets or len(available) == 1:
                self._track_assignments[ego_uid] = preferred
                assigned_targets.add(preferred)
                continue
            for candidate in available:
                if candidate not in assigned_targets:
                    self._track_assignments[ego_uid] = candidate
                    assigned_targets.add(candidate)
                    break
            else:
                self._track_assignments[ego_uid] = preferred

    def _resolve_tracking_algorithm(self, env) -> StrikeTrackingAlgorithm:
        combat = None
        system_configs = getattr(env, "system_configs", None)
        if system_configs is not None and hasattr(system_configs, "get_combat"):
            try:
                combat = system_configs.get_combat()
            except Exception:
                combat = None
        if combat is None:
            combat = getattr(env, "combat_config", None) or getattr(env, "combat", None)
        cfg = getattr(env, "config", None)
        return resolve_strike_tracking_algorithm(combat or cfg)

    def _target_waypoint_neu(self, env, agent, target_uid: str, mode: ClusterDecisionMode):
        algorithm = getattr(self, "_tracking_algorithm", None) or self._resolve_tracking_algorithm(env)
        self._tracking_algorithm = algorithm
        if uses_fixed_target_strike(mode):
            frozen = self._frozen_target_positions.get(str(target_uid))
            if frozen is not None:
                return frozen_lla_to_neu(frozen, env)
        target = env.agents.get(target_uid)
        if target is None or not target.is_alive:
            return None
        return compute_strike_intercept_waypoint(agent, target, algorithm)

    def _apply_agent_track(
        self,
        env,
        ego_uid: str,
        target_uid: str,
        mode: ClusterDecisionMode,
        *,
        coord: Optional["ClusterCoordinator"] = None,
        step: int = 0,
    ) -> None:
        from envs.JSBSim.systems.command.task_assignment import AssignedTask

        agent = env.agents.get(ego_uid)
        if agent is None or not agent.is_alive:
            return
        if getattr(agent, "_comm_loss_rtb", False):
            return
        target = env.agents.get(target_uid)
        # Open-loop may keep flying the frozen LLA after the live target dies.
        if (target is None or not target.is_alive) and not uses_fixed_target_strike(mode):
            return
        # Keep approach polylines for Web map, but steer with the selected
        # intercept algorithm (lead / PN / pure). Following path carrots diluted
        # all three algorithms into the same “fly the polyline” look.
        self._plan_or_follow_approach(
            env, ego_uid, target_uid, mode, step=step, coord=coord
        )
        waypoint = self._target_waypoint_neu(env, agent, target_uid, mode)
        if waypoint is None:
            return
        algorithm = getattr(self, "_tracking_algorithm", None) or self._resolve_tracking_algorithm(env)
        self._tracking_algorithm = algorithm
        # Do not smooth every algorithm into the same curve.  Pure pursuit
        # must aim at the live target, lead pursuit keeps a stable far-ahead
        # intercept, while PN intentionally receives the most responsive aim.
        smoothing = {
            StrikeTrackingAlgorithm.LEAD_PURSUIT: 0.70,
            StrikeTrackingAlgorithm.PROPORTIONAL_NAV: 0.42,
            StrikeTrackingAlgorithm.PURE_PURSUIT: 1.00,
        }.get(algorithm, 0.55)
        waypoint = smooth_strike_waypoint(agent, waypoint, alpha=smoothing)
        agent.assigned_task = AssignedTask.TRACK
        agent.assigned_target_id = target_uid
        agent.assigned_target = target if target is not None and target.is_alive else None
        agent.command_tracking_mode = command_tracking_mode_for_algorithm(
            algorithm, fixed_target=uses_fixed_target_strike(mode)
        )
        agent.mission_waypoint = waypoint

    def _apply_track_guidance(
        self,
        env,
        mode: ClusterDecisionMode,
        *,
        coord: Optional["ClusterCoordinator"] = None,
        step: int = 0,
    ) -> None:
        identified = [
            uid
            for uid in self._identify_tracker.identified_uids
            if uid in env.agents and env.agents[uid].is_alive
        ]
        if not identified and not self._track_assignments:
            return
        ego_ids = self._alive_ego_ids(env)
        if allows_strike_reassignment(mode):
            self._prune_dead_assignments(env, self._track_assignments)
            if identified:
                self._assign_new_track_pairs(env, identified=identified, ego_ids=ego_ids)
        else:
            # Open-loop: freeze first mapping; only drop dead egos (keep frozen target ids).
            for ego_uid in list(self._track_assignments.keys()):
                agent = env.agents.get(ego_uid)
                if agent is None or not agent.is_alive:
                    del self._track_assignments[ego_uid]
            if not self._assignments_frozen and identified:
                self._assign_new_track_pairs(env, identified=identified, ego_ids=ego_ids)
                if self._track_assignments:
                    self._assignments_frozen = True
            else:
                # Mop-up only within the frozen target set (no newly discovered blues).
                self._rebalance_open_loop_alive_targets(env, self._track_assignments)
        for ego_uid, target_uid in self._track_assignments.items():
            self._apply_agent_track(env, ego_uid, target_uid, mode, coord=coord, step=step)

    def _enrich_orchestration(self, env, mode: ClusterDecisionMode, orch: Dict[str, Any]) -> Dict[str, Any]:
        """Attach approach polylines + frozen/live aim markers for Web map."""
        agents = dict(orch.get("agents") or {})
        for ego_uid, path in self._approach_paths.items():
            entry = dict(agents.get(ego_uid) or {"agent_id": ego_uid, "planned_route": []})
            if path:
                entry["planned_route"] = neu_path_to_latlon(env, path)
            aim = self._approach_goal_lla.get(ego_uid)
            if aim is None and ego_uid in self._track_assignments:
                aim = self._aim_lla_for_target(env, self._track_assignments[ego_uid], mode)
            if aim is not None:
                kind = "frozen_aim" if uses_fixed_target_strike(mode) else "live_aim"
                entry["active_target"] = {
                    "lat": float(aim["lat"]),
                    "lon": float(aim["lon"]),
                    "kind": kind,
                }
            agents[str(ego_uid)] = entry
        orch = dict(orch)
        orch["agents"] = agents
        orch["frozen_targets"] = {
            uid: {"lat": float(v["lat"]), "lon": float(v["lon"]), "kind": "frozen_aim"}
            for uid, v in self._frozen_target_positions.items()
        }
        orch["strike_aim_points"] = {
            uid: {
                "lat": float(v["lat"]),
                "lon": float(v["lon"]),
                "kind": "frozen_aim" if uses_fixed_target_strike(mode) else "live_aim",
            }
            for uid, v in self._approach_goal_lla.items()
        }
        return orch

    def _rebalance_open_loop_alive_targets(self, env, assignments: Dict[str, str]) -> None:
        """After a frozen target dies, retask that ego onto another still-alive frozen target."""
        frozen_alive = [
            uid
            for uid in self._frozen_target_positions
            if uid in env.agents and env.agents[uid].is_alive
        ]
        if not frozen_alive:
            return
        for ego_uid, target_uid in list(assignments.items()):
            target = env.agents.get(target_uid)
            if target is not None and target.is_alive:
                continue
            # Prefer a frozen target that currently has fewer assignees.
            load = {uid: 0 for uid in frozen_alive}
            for other_tgt in assignments.values():
                if other_tgt in load:
                    load[other_tgt] += 1
            pick = min(frozen_alive, key=lambda uid: load.get(uid, 0))
            assignments[ego_uid] = pick

    def _apply_strike_assignments(
        self,
        env,
        coord: "ClusterCoordinator",
        mode: ClusterDecisionMode,
        *,
        step: Optional[int] = None,
        start_new_wave: bool = False,
    ) -> None:
        from envs.JSBSim.systems.command.engagement import EngagementRule, set_agent_engagement_rule
        from envs.JSBSim.systems.command.task_assignment import AssignedTask

        ego_ids = self._alive_ego_ids(env)
        alive_blue = self._alive_blue_ids(env)
        if not ego_ids:
            return
        # Open-loop may still fly frozen coordinates after the live target dies.
        if not alive_blue and allows_strike_reassignment(mode):
            return

        if allows_strike_reassignment(mode):
            self._prune_dead_assignments(env, self._track_assignments)
            self._prune_dead_assignments(env, self._strike_assignments)
        else:
            for ego_uid in list(self._strike_assignments.keys()):
                agent = env.agents.get(ego_uid)
                if agent is None or not agent.is_alive:
                    del self._strike_assignments[ego_uid]
            self._rebalance_open_loop_alive_targets(env, self._strike_assignments)
            # Keep track map aligned with strike mop-up among frozen targets.
            for ego_uid, target_uid in self._strike_assignments.items():
                self._track_assignments[ego_uid] = target_uid

        if not self._strike_assignments:
            if self._track_assignments:
                self._strike_assignments = dict(self._track_assignments)
            elif allows_strike_reassignment(mode):
                identified = [
                    uid
                    for uid in self._identify_tracker.identified_uids
                    if uid in env.agents and env.agents[uid].is_alive
                ]
                self._assign_new_track_pairs(env, identified=identified or alive_blue, ego_ids=ego_ids)
                self._strike_assignments = dict(self._track_assignments)
            if self._strike_assignments and not allows_strike_reassignment(mode):
                self._assignments_frozen = True

        unassigned_egos = [uid for uid in ego_ids if uid not in self._strike_assignments]
        if unassigned_egos and allows_strike_reassignment(mode) and alive_blue:
            assigned_targets = set(self._strike_assignments.values())
            for idx, ego_uid in enumerate(unassigned_egos):
                candidates = [uid for uid in alive_blue if uid not in assigned_targets]
                pool = candidates or alive_blue
                target_uid = pool[idx % len(pool)]
                self._strike_assignments[ego_uid] = target_uid
                assigned_targets.add(target_uid)

        for ego_uid, target_uid in list(self._strike_assignments.items()):
            agent = env.agents.get(ego_uid)
            target = env.agents.get(target_uid)
            if agent is None or not agent.is_alive:
                continue
            if getattr(agent, "_comm_loss_rtb", False):
                self._strike_assignments.pop(ego_uid, None)
                self._track_assignments.pop(ego_uid, None)
                continue
            from envs.JSBSim.systems.command.tracking_modes import (
                active_outbound_missile,
                compute_post_launch_breakaway_waypoint,
            )

            algorithm = getattr(self, "_tracking_algorithm", None) or self._resolve_tracking_algorithm(env)
            # Open-loop: keep attacking frozen LLA even if the live agent is gone.
            if target is None or not target.is_alive:
                if not uses_fixed_target_strike(mode):
                    continue
                waypoint = self._target_waypoint_neu(env, agent, target_uid, mode)
                if waypoint is None:
                    continue
                waypoint = smooth_strike_waypoint(agent, waypoint)
                agent.assigned_task = AssignedTask.ATTACK
                agent.assigned_target_id = target_uid
                agent.assigned_target = None
                agent.command_tracking_mode = command_tracking_mode_for_algorithm(
                    algorithm, fixed_target=True
                )
                agent.mission_waypoint = waypoint
                set_agent_engagement_rule(agent, EngagementRule.WEAPONS_FREE)
                continue

            agent.assigned_task = AssignedTask.ATTACK
            agent.assigned_target_id = target_uid
            agent.assigned_target = target
            outbound = active_outbound_missile(agent, target)
            if outbound is not None:
                agent.command_tracking_mode = "preset_route"
                agent.mission_waypoint = compute_post_launch_breakaway_waypoint(agent, target)
                if hasattr(agent, "_strike_wp_smooth"):
                    try:
                        delattr(agent, "_strike_wp_smooth")
                    except Exception:
                        agent._strike_wp_smooth = None
            else:
                waypoint = self._target_waypoint_neu(env, agent, target_uid, mode)
                if waypoint is None:
                    continue
                waypoint = smooth_strike_waypoint(agent, waypoint)
                agent.command_tracking_mode = command_tracking_mode_for_algorithm(
                    algorithm, fixed_target=uses_fixed_target_strike(mode)
                )
                agent.mission_waypoint = waypoint
            set_agent_engagement_rule(agent, EngagementRule.WEAPONS_FREE)

        if step is None:
            step = int(getattr(env, "current_step", 0) or 0)
        step_i = int(step)
        # Refresh guidance/assignments every engage tick; only stamp wave clock on true wave starts.
        self._last_assignment_refresh_step = step_i
        begin_wave = (
            start_new_wave
            or self._pending_strike_wave
            or not self._strike_applied
            or self._strike_wave_started_step is None
        )
        if begin_wave:
            self._strike_wave_started_step = step_i
            self._pending_strike_wave = False
        self._strike_applied = True
        if not allows_strike_reassignment(mode) and self._strike_assignments:
            self._assignments_frozen = True
        coord._phase = ClusterPhase.ENGAGE
        setattr(env, "_cluster_phase", ClusterPhase.ENGAGE.value)

    def _alive_blue_count(self, env) -> int:
        return len(self._alive_blue_ids(env))

    def _strike_bda(self, env) -> Dict[str, Any]:
        """BDA for Web progress: total / destroyed / alive (sticky roster)."""
        roster = list(self._blue_roster) or [str(uid) for uid in (getattr(env, "enm_ids", []) or [])]
        alive_ids = self._alive_blue_ids(env)
        alive_set = set(alive_ids)
        if roster:
            destroyed_ids = [uid for uid in roster if uid not in alive_set]
            # Keep late-spawned blues that weren't on the initial roster.
            for uid in alive_ids:
                if uid not in roster:
                    roster.append(uid)
        else:
            destroyed_ids = []
        # Roster size is BDA denominator — do not inflate with identify_required.
        total = max(len(roster), len(alive_ids) + len(destroyed_ids))
        alive_n = len(alive_ids)
        destroyed_n = max(0, total - alive_n) if total else len(destroyed_ids)
        destroy_required = self._destroy_required(env)
        if destroy_required == "count":
            mg = getattr(getattr(env, "config", None), "mission_geometry", None) or {}
            strike_cfg = mg.get("strike") if isinstance(mg, dict) else {}
            need = max(1, int((strike_cfg or {}).get("destroy_count", 1) or 1))
            bda_done = destroyed_n >= need
        else:
            bda_done = total > 0 and alive_n == 0
        return {
            "targets_total": total,
            "targets_alive": alive_n,
            "targets_destroyed": destroyed_n,
            "destroyed_ids": destroyed_ids,
            "alive_ids": alive_ids,
            "destroy_required": destroy_required,
            "mission_complete": bda_done,
        }

    def _prepare_rtb(self, env, coord: "ClusterCoordinator") -> None:
        """Targets destroyed → each ego homes to its own departure point. No formation reform."""
        if coord._formation is not None:
            transient = getattr(coord._formation, "_transient", None)
            if isinstance(transient, list):
                transient.clear()
        self._patrol._gap_targets.clear()
        self._search_bootstrap._configure_rtb_guidance(env)
        apply_rtb(env, self._departure_points, arrived_uids=self._rtb_arrived)
        coord._phase = ClusterPhase.RTB
        setattr(env, "_cluster_phase", ClusterPhase.RTB.value)
        if self._rtb_entered_step is not None:
            setattr(env, "_rtb_entered_step", self._rtb_entered_step)

    def _record_rtb_arrivals(self, env, *, relaxed: bool = False, prolonged: bool = False) -> None:
        for uid in getattr(env, "ego_ids", []) or []:
            agent = env.agents.get(uid)
            if agent is None or not agent.is_alive:
                continue
            if agent_rtb_sticky_capture(
                env, self._departure_points, agent, relaxed=relaxed, prolonged=prolonged
            ):
                self._rtb_arrived.add(str(uid))
                mark_agent_rtb_home(agent, self._departure_points)

    def _publish_progress(self, env, ctx, coord: "ClusterCoordinator", mode: ClusterDecisionMode) -> None:
        rtb = float(ctx.info.get("cluster_rtb_progress", 0.0) or 0.0)
        bda = self._strike_bda(env)
        identify_required = int(self._targets_required or 0)
        ctx.info["cluster_targets_destroyed"] = bda["targets_destroyed"]
        ctx.info["cluster_targets_alive"] = bda["targets_alive"]
        ctx.info["cluster_bda_complete"] = bool(bda["mission_complete"])
        ctx.info["cluster_identify_required"] = identify_required
        ctx.info["cluster_bda_targets_total"] = int(bda["targets_total"] or 0)
        ctx.info["cluster_destroy_required"] = bda.get("destroy_required", "all")
        ctx.info["cluster_mission_progress"] = {
            "strike": {
                "enabled": True,
                "phase": coord._phase.value,
                "route_mode": (
                    getattr(self._patrol, "_route_mode", None)
                    or ((getattr(getattr(env, "config", None), "mission_geometry", None) or {}).get("patrol") or {}).get(
                        "route_mode", "lawnmower"
                    )
                ),
                "targets_tracked": self._targets_tracked,
                "targets_identified": self._targets_identified,
                # targets_required kept for UI compat; prefer identify_required.
                "targets_required": identify_required,
                "identify_required": identify_required,
                "targets_total": bda["targets_total"],
                "bda_targets_total": bda["targets_total"],
                "destroy_required": bda.get("destroy_required", "all"),
                "targets_alive": bda["targets_alive"],
                "targets_destroyed": bda["targets_destroyed"],
                "destroyed_ids": bda["destroyed_ids"],
                "alive_ids": bda["alive_ids"],
                "bda_complete": bool(bda["mission_complete"]),
                "mission_complete": bda["mission_complete"],
                "assignments": dict(self._strike_assignments or self._track_assignments),
                "track_assignments": dict(self._track_assignments),
                "assignments_frozen": self._assignments_frozen,
                "engage_approved": self._engage_approved,
                "restrike_pending": self._restrike_pending,
                "strike_wave_started_step": self._strike_wave_started_step,
                "last_assignment_refresh_step": self._last_assignment_refresh_step,
                "tracking_algorithm": (
                    getattr(self, "_tracking_algorithm", StrikeTrackingAlgorithm.LEAD_PURSUIT).value
                ),
                "opponent_behavior": str(
                    getattr(getattr(env, "config", None), "enemy_behavior", "maneuver")
                ),
                "blue_tactical_modes": {
                    str(uid): str(getattr(agent, "_tactical_mode", "unknown"))
                    for uid, agent in (getattr(env, "agents", {}) or {}).items()
                    if str(getattr(agent, "color", "")).lower() == "blue"
                    and bool(getattr(agent, "is_alive", True))
                },
                "frozen_targets": dict(self._frozen_target_positions),
                "aim_points": dict(self._approach_goal_lla),
                "engage_range_m": self._engage_range_m(env),
                "in_engage_envelope": self._any_ego_in_engage_envelope(env, mode),
            },
            "targets_identified": self._targets_identified,
            "targets_required": identify_required,
            "identify_required": identify_required,
            "objectives_met": self._objectives_met,
            "rtb_progress": rtb,
            "mission_complete": self._mission_complete,
            "adaptation": {
                "adaptation_events": int(getattr(coord, "_adaptation_events", 0) or 0),
                "replan_count": int(getattr(coord, "_replan_count", 0) or 0),
            },
        }
        ctx.info["cluster_targets_required"] = identify_required
        ctx.info["cluster_targets_tracked"] = self._targets_tracked
        ctx.info["cluster_identified_target_uids"] = sorted(self._identify_tracker.identified_uids)
