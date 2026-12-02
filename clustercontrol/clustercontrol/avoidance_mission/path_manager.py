"""Algorithm selection, active/candidate paths and replan policy."""

from __future__ import annotations

import math
import time
from typing import Any, Dict, List, Optional, Sequence

import numpy as np

from envs.JSBSim.systems.path_planning.avoidance.geometry import path_is_safe, segment_is_safe
from envs.JSBSim.systems.path_planning.avoidance.models import (
    AvoidanceAlgorithm,
    AvoidancePlanRequest,
    AvoidancePlanResult,
    CylindricalThreatZone,
)
from envs.JSBSim.systems.path_planning.avoidance.registry import create_avoidance_planner
from envs.JSBSim.tasks.avoidance_planning_task import build_rl_state_from_env

from .planning_groups import (
    AvoidancePlanningGroup,
    formation_radius_for_count,
    resolve_avoidance_planning_groups,
)


class AvoidancePathManager:
    def __init__(self) -> None:
        self.algorithm = AvoidanceAlgorithm.WEIGHTED_ASTAR.value
        self._planner = create_avoidance_planner(self.algorithm)
        self.initial_path: Optional[AvoidancePlanResult] = None
        self.active_path: Optional[AvoidancePlanResult] = None
        self.candidate_path: Optional[AvoidancePlanResult] = None
        self.active_paths: Dict[str, AvoidancePlanResult] = {}
        self.initial_paths: Dict[str, AvoidancePlanResult] = {}
        self.candidate_paths: Dict[str, AvoidancePlanResult] = {}
        self.group_snapshots: Dict[str, Dict[str, Any]] = {}
        self.active_path_version = 0
        self.candidate_path_version = 0
        self.replan_count = 0
        self.planning_count = 0
        self.planning_success_count = 0
        self.planning_failure_count = 0
        self.planner_sequence = 0
        self.initial_planning_time_ms = 0.0
        self.last_replan_time_ms = 0.0
        self.last_planning_time_ms = 0.0
        self.last_planning_batch_time_ms = 0.0
        self.last_planning_group_count = 0
        self.last_planning_kind = ""
        self.last_planning_status = ""
        self.last_replan_step = -10_000_000
        self.last_activation_step = -1
        self.last_failure_reason = ""
        self.last_replan_check: Dict[str, Any] = {}

    def reset(self, env) -> None:
        combat = env.system_configs.get_combat()
        self.algorithm = AvoidanceAlgorithm.from_string(
            getattr(combat, "avoidance_path_algorithm", "weighted_astar")
        ).value
        # Keep one planner instance for the mission so D* Lite retains incremental state.
        self._planner = create_avoidance_planner(self.algorithm)
        self.initial_path = None
        self.active_path = None
        self.candidate_path = None
        self.active_paths = {}
        self.initial_paths = {}
        self.candidate_paths = {}
        self.group_snapshots = {}
        self.active_path_version = 0
        self.candidate_path_version = 0
        self.replan_count = 0
        self.planning_count = 0
        self.planning_success_count = 0
        self.planning_failure_count = 0
        self.planner_sequence = 0
        self.initial_planning_time_ms = 0.0
        self.last_replan_time_ms = 0.0
        self.last_planning_time_ms = 0.0
        self.last_planning_batch_time_ms = 0.0
        self.last_planning_group_count = 0
        self.last_planning_kind = ""
        self.last_planning_status = ""
        self.last_replan_step = -10_000_000
        self.last_activation_step = -1
        self.last_failure_reason = ""
        self.last_replan_check = {}

    def build_request(
        self,
        env,
        leader,
        goal: np.ndarray,
        threat_manager,
        *,
        member_count: Optional[int] = None,
        fast: bool = False,
        include_dynamic: bool = True,
    ) -> AvoidancePlanRequest:
        combat = env.system_configs.get_combat()
        velocity = np.asarray(leader.get_velocity(), dtype=float)
        try:
            heading = float(leader.get_rpy()[2])
        except Exception:
            heading = 0.0
        start_neu = np.asarray(leader.get_position(), dtype=float)
        goal_neu = np.asarray(goal, dtype=float)
        prediction_horizon_s = float(
            getattr(combat, "avoidance_prediction_horizon_s", 8.0)
        )
        prediction_samples = int(getattr(combat, "avoidance_prediction_samples", 5))
        safety_margin_m = float(getattr(combat, "avoidance_safety_margin_m", 800.0))
        tracking_error_margin_m = float(getattr(combat, "avoidance_tracking_error_margin_m", 400.0))
        grid_resolution_m = float(
            getattr(combat, "avoidance_grid_resolution_m", None)
            or getattr(getattr(env, "config", None), "avoidance_grid_resolution_m", 1000.0)
            or 1000.0
        )
        max_iterations = int(getattr(combat, "avoidance_max_iterations", 12000))
        planning_padding_m = float(getattr(combat, "avoidance_planning_padding_m", 10000.0))
        # Runtime / Web-triggered replan: coarser search so the sim lock is not held for seconds.
        if fast:
            # This path is executed from the real-time closed-loop.  A coarse
            # candidate is preferable to freezing JSBSim for seconds; the
            # active path remains in use if this bounded search cannot solve.
            grid_resolution_m = max(float(grid_resolution_m), 1500.0)
            max_iterations = min(int(max_iterations), 800)
            planning_padding_m = min(float(planning_padding_m), 3500.0)
            prediction_horizon_s = min(prediction_horizon_s, 6.0)
            prediction_samples = min(prediction_samples, 3)
        threat_zones = threat_manager.predicted_zones(
            prediction_horizon_s,
            samples=prediction_samples,
        )
        # Initial plan ignores moving blue/missile bubbles so a hunter near the
        # start cannot make A* return path_intersects_threat and abort the mission.
        if not include_dynamic:
            threat_zones = [
                zone for zone in threat_zones if not bool(getattr(zone, "is_dynamic", False))
            ]
        if member_count is None:
            formation_radius = self._formation_radius(env)
        else:
            formation_radius = formation_radius_for_count(env, int(member_count))
        formation_radius, safety_margin_m, tracking_error_margin_m = self._clamp_margins_for_endpoints(
            formation_radius_m=formation_radius,
            safety_margin_m=safety_margin_m,
            tracking_error_margin_m=tracking_error_margin_m,
            start_neu=start_neu,
            goal_neu=goal_neu,
            threat_zones=threat_zones,
        )
        # Keep map-visible gaps between hard cylinders plannable (do not seal with soft margins).
        formation_radius, safety_margin_m, tracking_error_margin_m = self._clamp_margins_for_corridors(
            formation_radius_m=formation_radius,
            safety_margin_m=safety_margin_m,
            tracking_error_margin_m=tracking_error_margin_m,
            threat_zones=threat_zones,
            grid_resolution_m=grid_resolution_m,
        )
        workspace_min_ne, workspace_max_ne, workspace_bbox_lla, geo_origin_lla = (
            self._workspace_from_env(env)
        )
        return AvoidancePlanRequest(
            start_neu=start_neu,
            goal_neu=goal_neu,
            start_velocity_neu_mps=velocity,
            start_heading_rad=heading,
            threat_zones=threat_zones,
            threat_version=threat_manager.version,
            formation_radius_m=formation_radius,
            safety_margin_m=safety_margin_m,
            tracking_error_margin_m=tracking_error_margin_m,
            grid_resolution_m=grid_resolution_m,
            max_iterations=max_iterations,
            cruise_speed_mps=float(getattr(combat, "avoidance_cruise_speed_mps", 160.0)),
            min_turn_radius_m=float(getattr(combat, "avoidance_min_turn_radius_m", 1200.0)),
            max_climb_rate_mps=float(getattr(combat, "avoidance_max_climb_rate_mps", 20.0)),
            max_descent_rate_mps=float(getattr(combat, "avoidance_max_descent_rate_mps", 25.0)),
            random_seed=int(getattr(combat, "avoidance_random_seed", 0)),
            planning_padding_m=planning_padding_m,
            workspace_min_ne=workspace_min_ne,
            workspace_max_ne=workspace_max_ne,
            workspace_bbox_lla=workspace_bbox_lla,
            geo_origin_lla=geo_origin_lla,
            rl_state=build_rl_state_from_env(env, threat_zones, goal_neu),
        )

    def plan_initial(self, env, leader, goal: np.ndarray, threat_manager, step: int) -> AvoidancePlanResult:
        """Plan one path per sub-formation / singleton; keep primary ``active_path`` for compat."""
        groups = resolve_avoidance_planning_groups(env)
        if not groups:
            return AvoidancePlanResult.invalid(self.algorithm, "no_planning_groups", 0)

        batch_started = time.perf_counter_ns()
        results: Dict[str, AvoidancePlanResult] = {}
        snapshots: Dict[str, Dict[str, Any]] = {}
        for group in groups:
            agent = env.agents.get(group.leader_uid)
            if agent is None:
                return AvoidancePlanResult.invalid(
                    self.algorithm, f"missing_leader:{group.leader_uid}", 0
                )
            request = self.build_request(
                env,
                agent,
                goal,
                threat_manager,
                member_count=group.size,
                include_dynamic=False,
            )
            result = self._run_planner(request, planning_kind="initial")
            meta = dict(result.metadata or {})
            meta.update(group.to_dict())
            result.metadata = meta
            if not result.valid:
                self._record_planning_batch(batch_started, len(results) + 1)
                self.last_failure_reason = result.reason or f"group_plan_failed:{group.group_id}"
                return result
            results[group.group_id] = result
            snapshots[group.group_id] = group.to_dict()

        self.activate_groups(results, snapshots, step=step, count_as_replan=False)
        self._record_planning_batch(batch_started, len(results))
        # Backward-compatible single-path return (primary group).
        return self.active_path or next(iter(results.values()))

    def propose_replan(
        self,
        env,
        leader,
        goal: np.ndarray,
        threat_manager,
        step: int,
        *,
        fast: bool = True,
    ) -> AvoidancePlanResult:
        del leader, step
        groups = resolve_avoidance_planning_groups(env)
        if not groups:
            self.candidate_path = None
            self.candidate_paths = {}
            return AvoidancePlanResult.invalid(self.algorithm, "no_planning_groups", 0)

        batch_started = time.perf_counter_ns()
        results: Dict[str, AvoidancePlanResult] = {}
        snapshots: Dict[str, Dict[str, Any]] = {}
        for group in groups:
            agent = env.agents.get(group.leader_uid)
            if agent is None:
                continue
            request = self.build_request(
                env,
                agent,
                goal,
                threat_manager,
                member_count=group.size,
                fast=fast,
                include_dynamic=True,
            )
            result = self._run_planner(request, planning_kind="replan")
            meta = dict(result.metadata or {})
            meta.update(group.to_dict())
            meta["fast_replan"] = bool(fast)
            result.metadata = meta
            if not result.valid:
                self._record_planning_batch(batch_started, len(results) + 1)
                self.candidate_path = None
                self.candidate_paths = {}
                return result
            results[group.group_id] = result
            snapshots[group.group_id] = group.to_dict()

        if not results:
            self._record_planning_batch(batch_started, 0)
            self.candidate_path = None
            self.candidate_paths = {}
            return AvoidancePlanResult.invalid(self.algorithm, "no_planning_groups", 0)

        self.candidate_paths = results
        self._record_planning_batch(batch_started, len(results))
        self.group_snapshots = {**self.group_snapshots, **snapshots}
        self.candidate_path_version += 1
        primary_id = sorted(results.keys())[0]
        self.candidate_path = results[primary_id]
        return self.candidate_path

    def activate(self, result: AvoidancePlanResult, *, step: int, count_as_replan: bool) -> None:
        if not result.valid:
            raise ValueError("cannot activate invalid avoidance path")
        # Human-approve may pass a single bundled primary; prefer candidate_paths bundle.
        if self.candidate_paths:
            self.activate_groups(
                self.candidate_paths,
                self.group_snapshots,
                step=step,
                count_as_replan=count_as_replan,
            )
            return
        group_id = str((result.metadata or {}).get("group_id") or "fleet")
        snapshot = {
            "group_id": group_id,
            "leader_id": str((result.metadata or {}).get("leader_id") or ""),
            "member_ids": list((result.metadata or {}).get("member_ids") or []),
            "formation_type": str((result.metadata or {}).get("formation_type") or "wedge"),
        }
        self.activate_groups({group_id: result}, {group_id: snapshot}, step=step, count_as_replan=count_as_replan)

    def activate_groups(
        self,
        results: Dict[str, AvoidancePlanResult],
        snapshots: Dict[str, Dict[str, Any]],
        *,
        step: int,
        count_as_replan: bool,
    ) -> None:
        if not results:
            raise ValueError("cannot activate empty avoidance path set")
        for group_id, result in results.items():
            if not result.valid:
                raise ValueError(f"cannot activate invalid path for {group_id}")
        self.active_paths = dict(results)
        self.group_snapshots = {key: dict(value) for key, value in snapshots.items()}
        if not self.initial_paths:
            self.initial_paths = dict(results)
        primary_id = sorted(results.keys())[0]
        self.active_path = results[primary_id]
        if self.initial_path is None:
            self.initial_path = self.initial_paths.get(primary_id) or self.active_path
        self.candidate_path = None
        self.candidate_paths = {}
        self.active_path_version += 1
        self.last_replan_step = int(step)
        self.last_activation_step = int(step)
        if count_as_replan:
            self.replan_count += 1

    def reject_candidate(self) -> None:
        self.candidate_path = None
        self.candidate_paths = {}

    def needs_replan(self, env, threat_manager, step: int) -> bool:
        paths = self.active_paths or (
            {"fleet": self.active_path} if self.active_path is not None else {}
        )
        check: Dict[str, Any] = {
            "step": int(step),
            "needed": False,
            "reason": "",
            "threat_version": int(threat_manager.version),
            "active_path_version": int(self.active_path_version),
            "active_threat_version": int(self.active_path.threat_version) if self.active_path else None,
            "group_count": len(paths),
        }
        if not paths or any(path is None or not path.valid for path in paths.values()):
            check["needed"] = True
            check["reason"] = "no_active_path"
            self.last_replan_check = check
            return True

        combat = env.system_configs.get_combat()
        threat_changed = any(
            int(path.threat_version) != int(threat_manager.version) for path in paths.values()
        )
        # Cooldown only suppresses repeat replans for the same threat set.
        # A new threat_version (Web edit / situation update) must be evaluated now.
        cooldown_steps = int(getattr(combat, "avoidance_replan_cooldown_steps", 90))
        if (
            not threat_changed
            and int(step) - self.last_replan_step < cooldown_steps
        ):
            check["reason"] = "cooldown"
            check["cooldown_steps"] = cooldown_steps
            self.last_replan_check = check
            return False

        if not threat_changed:
            check["reason"] = "threat_unchanged"
            self.last_replan_check = check
            return False

        zones = threat_manager.predicted_zones(
            float(getattr(combat, "avoidance_prediction_horizon_s", 8.0)),
            samples=int(getattr(combat, "avoidance_prediction_samples", 5)),
        )
        dynamic_trigger_distance_m = float(
            getattr(combat, "avoidance_dynamic_replan_trigger_distance_m", 2500.0)
        )
        # Only check the near-future portion of the active path.
        # Without this, any future unsafe segment triggers replan immediately,
        # which causes repeated heavy A* far away from the threat.
        lookahead_m = float(getattr(combat, "avoidance_replan_lookahead_m", 3000.0) or 0.0)
        blocked: List[str] = []
        blocked_distances_m: Dict[str, float] = {}
        for group_id, path in paths.items():
            snapshot = self.group_snapshots.get(group_id) or {}
            member_count = len(snapshot.get("member_ids") or []) or 1
            request_margin = (
                formation_radius_for_count(env, member_count)
                + float(getattr(combat, "avoidance_safety_margin_m", 800.0))
                + float(getattr(combat, "avoidance_tracking_error_margin_m", 400.0))
            )
            if lookahead_m > 0.0 and isinstance(getattr(env, "agents", None), dict):
                # Find the leader and anchor safety check around its current pose.
                local_zones = zones
                leader_id = snapshot.get("leader_id")
                leader = env.agents.get(leader_id) if leader_id else None
                if leader is not None and hasattr(leader, "get_position"):
                    leader_pos = np.asarray(leader.get_position(), dtype=float)[:3]
                    # A moving blue aircraft may invalidate a far-away portion
                    # of the route every tick.  Treat it as a replan trigger
                    # only once it is close to this formation; static zones are
                    # never filtered and are still planned around from takeoff.
                    local_zones = [
                        zone
                        for zone in zones
                        if not bool(getattr(zone, "is_dynamic", False))
                        or float(np.linalg.norm(np.asarray(zone.center_ne, dtype=float)[:2] - leader_pos[:2]))
                        <= dynamic_trigger_distance_m
                    ]
                    waypoints = list(path.waypoints_neu or [])
                    if len(waypoints) >= 2:
                        # Nearest waypoint index in XY.
                        distances = [
                            float(np.linalg.norm(np.asarray(pt, dtype=float)[:2] - leader_pos[:2]))
                            for pt in waypoints
                        ]
                        start_idx = int(np.argmin(distances))
                        start_idx = max(0, min(start_idx, len(waypoints) - 2))

                        # Walk forward along the polyline until lookahead is exhausted.
                        cum = 0.0
                        unsafe = False
                        for i in range(start_idx + 1, len(waypoints)):
                            p_prev = np.asarray(waypoints[i - 1], dtype=float)
                            p_cur = np.asarray(waypoints[i], dtype=float)
                            seg_len = float(np.linalg.norm(p_cur[:2] - p_prev[:2]))
                            if cum > lookahead_m:
                                break
                            # Always include the segment that crosses the boundary once.
                            if not segment_is_safe(p_prev, p_cur, local_zones, request_margin):
                                unsafe = True
                                blocked_distances_m[group_id] = float(cum)
                                break
                            cum += seg_len
                        if unsafe:
                            blocked.append(group_id)
                            continue

                # Fallback to full-path safety if we couldn't anchor a leader pose.
                if group_id not in blocked and not path_is_safe(path.waypoints_neu, local_zones, request_margin):
                    blocked.append(group_id)
                    blocked_distances_m[group_id] = 0.0
            else:
                if not path_is_safe(path.waypoints_neu, zones, request_margin):
                    blocked.append(group_id)
                    blocked_distances_m[group_id] = 0.0
        if not blocked:
            check["reason"] = "active_path_still_safe"
            self.last_replan_check = check
            return False

        min_block_distance_m = min(blocked_distances_m.values(), default=0.0)
        min_interval_steps = int(
            getattr(combat, "avoidance_replan_min_interval_steps", 30)
        )
        emergency_lookahead_m = float(
            getattr(combat, "avoidance_replan_emergency_lookahead_m", 800.0)
        )
        steps_since_activation = int(step) - int(self.last_activation_step)
        if (
            self.last_activation_step >= 0
            and steps_since_activation < min_interval_steps
            and min_block_distance_m > emergency_lookahead_m
        ):
            check["reason"] = "min_interval_non_emergency"
            check["min_interval_steps"] = min_interval_steps
            check["steps_since_activation"] = steps_since_activation
            check["nearest_block_distance_m"] = min_block_distance_m
            check["emergency_lookahead_m"] = emergency_lookahead_m
            self.last_replan_check = check
            return False

        check["needed"] = True
        check["reason"] = "active_path_blocked_by_updated_threat"
        check["blocked_groups"] = blocked
        check["nearest_block_distance_m"] = min_block_distance_m
        self.last_replan_check = check
        return True

    def state_dict(self) -> Dict[str, Any]:
        group_paths = []
        for group_id in sorted(self.active_paths.keys() or self.group_snapshots.keys()):
            snapshot = dict(self.group_snapshots.get(group_id) or {"group_id": group_id})
            active = self.active_paths.get(group_id)
            initial = self.initial_paths.get(group_id)
            candidate = self.candidate_paths.get(group_id)
            group_paths.append(
                {
                    **snapshot,
                    "active_path": active.to_dict() if active is not None else None,
                    "initial_path": initial.to_dict() if initial is not None else None,
                    "candidate_path": candidate.to_dict() if candidate is not None else None,
                }
            )
        return {
            "algorithm": self.algorithm,
            "initial_path": self.initial_path.to_dict() if self.initial_path else None,
            "active_path": self.active_path.to_dict() if self.active_path else None,
            "candidate_path": self.candidate_path.to_dict() if self.candidate_path else None,
            "group_paths": group_paths,
            "group_count": len(group_paths),
            "active_path_version": self.active_path_version,
            "candidate_path_version": self.candidate_path_version,
            "replan_count": self.replan_count,
            "planning_count": self.planning_count,
            "planning_success_count": self.planning_success_count,
            "planning_failure_count": self.planning_failure_count,
            "planner_sequence": self.planner_sequence,
            "initial_planning_time_ms": float(self.initial_planning_time_ms),
            "last_replan_time_ms": float(self.last_replan_time_ms),
            "last_planning_time_ms": float(self.last_planning_time_ms),
            "last_planning_batch_time_ms": float(self.last_planning_batch_time_ms),
            "last_planning_group_count": int(self.last_planning_group_count),
            "last_planning_kind": self.last_planning_kind,
            "last_planning_status": self.last_planning_status,
            "last_replan_check": dict(self.last_replan_check),
            "last_activation_step": int(self.last_activation_step),
            "last_failure_reason": self.last_failure_reason,
        }

    def _run_planner(self, request: AvoidancePlanRequest, *, planning_kind: str) -> AvoidancePlanResult:
        self.planner_sequence += 1
        self.planning_count += 1
        self.last_planning_kind = planning_kind
        started = time.perf_counter_ns()
        result = self._planner.plan(request)
        elapsed_ms = (time.perf_counter_ns() - started) / 1_000_000.0
        self.last_planning_time_ms = float(elapsed_ms)
        if planning_kind == "initial":
            self.initial_planning_time_ms = float(elapsed_ms)
        else:
            self.last_replan_time_ms = float(elapsed_ms)

        metadata = dict(result.metadata or {})
        metadata.update(
            {
                "planning_kind": planning_kind,
                "planning_time_ms": float(elapsed_ms),
                "planner_sequence": int(self.planner_sequence),
                "waypoint_count": len(result.waypoints_neu),
            }
        )
        result.metadata = metadata

        if result.valid:
            self.planning_success_count += 1
            self.last_planning_status = "success"
            # Clear stale failure banner once a fresh plan succeeds.
            self.last_failure_reason = ""
        else:
            self.planning_failure_count += 1
            self.last_planning_status = "failure"
            self.last_failure_reason = result.reason
        return result

    def _record_planning_batch(self, started_ns: int, group_count: int) -> None:
        """Record total synchronous stall time across all formation groups."""
        self.last_planning_batch_time_ms = (
            time.perf_counter_ns() - started_ns
        ) / 1_000_000.0
        self.last_planning_group_count = int(group_count)

    @staticmethod
    def _workspace_from_env(
        env,
    ) -> tuple[
        Optional[np.ndarray],
        Optional[np.ndarray],
        Optional[dict],
        Optional[np.ndarray],
    ]:
        """Build LLA hard workspace + inscribed NEU search bounds from operational_bbox."""
        bbox = getattr(getattr(env, "config", None), "operational_bbox", None)
        if not isinstance(bbox, dict):
            summary = getattr(env, "_session_overlay_summary", None) or {}
            bbox = summary.get("operational_bbox") if isinstance(summary, dict) else None
        if not isinstance(bbox, dict):
            return None, None, None, None
        try:
            workspace_bbox_lla = {
                "min_lat": float(bbox["min_lat"]),
                "max_lat": float(bbox["max_lat"]),
                "min_lon": float(bbox["min_lon"]),
                "max_lon": float(bbox["max_lon"]),
            }
        except (KeyError, TypeError, ValueError):
            return None, None, None, None
        if (
            workspace_bbox_lla["min_lat"] >= workspace_bbox_lla["max_lat"]
            or workspace_bbox_lla["min_lon"] >= workspace_bbox_lla["max_lon"]
        ):
            return None, None, None, None

        lon0 = float(getattr(env, "center_lon", 120.0))
        lat0 = float(getattr(env, "center_lat", 60.0))
        alt0 = float(getattr(env, "center_alt", 0.0))
        from envs.JSBSim.systems.path_planning.avoidance.geometry import (
            inscribed_neu_bounds_from_lla_bbox,
        )

        inscribed = inscribed_neu_bounds_from_lla_bbox(
            workspace_bbox_lla,
            lon0=lon0,
            lat0=lat0,
            alt0=alt0,
            inset_m=80.0,
        )
        if inscribed is None:
            return None, None, workspace_bbox_lla, np.array([lon0, lat0, alt0], dtype=float)
        workspace_min_ne, workspace_max_ne = inscribed
        return (
            workspace_min_ne,
            workspace_max_ne,
            workspace_bbox_lla,
            np.array([lon0, lat0, alt0], dtype=float),
        )

    @staticmethod
    def _workspace_bounds_neu(env) -> tuple[Optional[np.ndarray], Optional[np.ndarray]]:
        """Backward-compatible helper used by tests."""
        mn, mx, _, _ = AvoidancePathManager._workspace_from_env(env)
        return mn, mx

    @staticmethod
    def _formation_radius(env) -> float:
        """Return lateral clearance for wingmen around the leader path.

        Old formula ``spacing * (n-1) * 0.75`` treated the whole string length as a
        radial keep-out and routinely made start/goal look "inside" mid-path threats.
        Planning only needs the formation half-width (wedge/line wing ranks).
        """
        combat = env.system_configs.get_combat()
        override = getattr(combat, "avoidance_formation_radius_m", None)
        if override is not None:
            return max(float(override), 0.0)
        count = sum(
            1
            for uid in getattr(env, "ego_ids", []) or []
            if uid in env.agents and getattr(env.agents[uid], "is_alive", True)
        )
        spacing = float(getattr(combat, "formation_target_spacing_m", 250.0) or 250.0)
        lateral_ranks = max(int(math.ceil(max(count - 1, 0) / 2.0)), 0)
        radius = lateral_ranks * spacing
        cap = float(getattr(combat, "avoidance_formation_radius_cap_m", 1500.0) or 1500.0)
        return min(max(radius, 0.0), max(cap, 0.0))

    @staticmethod
    def _clamp_margins_for_endpoints(
        *,
        formation_radius_m: float,
        safety_margin_m: float,
        tracking_error_margin_m: float,
        start_neu: np.ndarray,
        goal_neu: np.ndarray,
        threat_zones: Sequence[CylindricalThreatZone],
        slack_m: float = 100.0,
    ) -> tuple[float, float, float]:
        """Shrink keep-out margins so start/goal stay outside inflated threats."""
        formation = max(float(formation_radius_m), 0.0)
        safety = max(float(safety_margin_m), 0.0)
        tracking = max(float(tracking_error_margin_m), 0.0)
        if not threat_zones:
            return formation, safety, tracking
        allowed = float("inf")
        for zone in threat_zones:
            start_clearance = zone.clearance_m(start_neu, 0.0)
            goal_clearance = zone.clearance_m(goal_neu, 0.0)
            if not math.isfinite(start_clearance) or not math.isfinite(goal_clearance):
                continue
            # Negative clearance means the point is already inside the hard cylinder.
            allowed = min(allowed, start_clearance, goal_clearance)
        if not math.isfinite(allowed):
            return formation, safety, tracking
        budget = max(allowed - float(slack_m), 0.0)
        total = formation + safety + tracking
        if total <= budget:
            return formation, safety, tracking
        # Shrink formation first, then tracking, then safety.
        overflow = total - budget
        shrink = min(formation, overflow)
        formation -= shrink
        overflow -= shrink
        if overflow > 0.0:
            shrink = min(tracking, overflow)
            tracking -= shrink
            overflow -= shrink
        if overflow > 0.0:
            safety = max(safety - overflow, 0.0)
        return formation, safety, tracking

    @staticmethod
    def _clamp_margins_for_corridors(
        *,
        formation_radius_m: float,
        safety_margin_m: float,
        tracking_error_margin_m: float,
        threat_zones: Sequence[CylindricalThreatZone],
        grid_resolution_m: float,
    ) -> tuple[float, float, float]:
        """Shrink soft keep-out so a map-visible gap between threats stays open.

        Hard cylinders on the map omit formation/safety/tracking inflation. Stacking
        those margins on both sides can seal a large visual corridor and yield
        ``no_safe_path_in_workspace`` even though the gap looks free.
        """
        formation = max(float(formation_radius_m), 0.0)
        safety = max(float(safety_margin_m), 0.0)
        tracking = max(float(tracking_error_margin_m), 0.0)
        if len(threat_zones) < 2:
            return formation, safety, tracking

        min_gap = float("inf")
        for index, left in enumerate(threat_zones):
            left_c = np.asarray(left.center_ne, dtype=float)[:2]
            left_r = float(left.radius_m)
            for right in threat_zones[index + 1 :]:
                right_c = np.asarray(right.center_ne, dtype=float)[:2]
                gap = float(np.linalg.norm(left_c - right_c)) - left_r - float(right.radius_m)
                if gap > 50.0:
                    min_gap = min(min_gap, gap)
        if not math.isfinite(min_gap):
            return formation, safety, tracking

        # Keep roughly half the visual gap (or one coarse grid step) as free corridor.
        reserve = min(max(float(grid_resolution_m) * 1.2, 150.0), max(min_gap * 0.45, 50.0))
        max_effective = max((min_gap - reserve) / 2.0, 0.0)
        total = formation + safety + tracking
        if total <= max_effective:
            return formation, safety, tracking

        overflow = total - max_effective
        # Prefer keeping formation envelope; peel soft safety/tracking first.
        shrink = min(safety, overflow)
        safety -= shrink
        overflow -= shrink
        if overflow > 0.0:
            shrink = min(tracking, overflow)
            tracking -= shrink
            overflow -= shrink
        if overflow > 0.0:
            formation = max(formation - overflow, 0.0)
        return formation, safety, tracking
