"""Search preset L1 orchestration — coverage, identify, patrol, RTB, gap response."""

from __future__ import annotations

from typing import Any, Dict, Optional, Set, TYPE_CHECKING

from ..decision_mode import (
    allows_auto_gap_response,
    allows_runtime_sensor_boundary,
    requires_gap_approval,
)
from ..formation_plan_ops import next_formation_id, next_formation_ids
from ..mission_lifecycle import (
    agent_rtb_sticky_capture,
    apply_rtb,
    capture_departure_points,
    mark_agent_rtb_home,
    mission_complete,
    rtb_progress,
)
from ..search_coverage import SearchCoverageTracker
from ..search_identify import SearchIdentifyTracker, objectives_met, targets_required
from ..search_patrol import PatrolGuidance, gap_center_to_neu
from ..types import ClusterDecisionMode, ClusterPhase


class SearchMissionOrchestrator:
    """Owns F-03 search lifecycle; ClusterCoordinator delegates when preset=search."""

    def __init__(self) -> None:
        self._search_tracker = SearchCoverageTracker()
        self._identify_tracker = SearchIdentifyTracker()
        self._patrol = PatrolGuidance()
        self._departure_points: Dict[str, Any] = {}
        self._coverage = 0.0
        self._targets_identified = 0
        self._objectives_met = False
        self._mission_complete = False
        self._objectives_met_step: Optional[int] = None
        self._mission_complete_step: Optional[int] = None
        self._targets_required = 0
        self._targets_tracked = 0
        self._coverage_threshold = 0.85
        self._gap_cells = 0
        self._gap_ratio = 0.0
        self._last_gap_split_step = -999
        self._gap_assignee: Optional[str] = None
        self._rtb_arrived: Set[str] = set()
        self._rtb_entered_step: Optional[int] = None
        self._pending_gap_ctx: Optional[Dict[str, Any]] = None
        self._gap_approval_command_id: Optional[str] = None

    @property
    def departure_points(self) -> Dict[str, Any]:
        return self._departure_points

    @property
    def coverage(self) -> float:
        return self._coverage

    @property
    def objectives_met(self) -> bool:
        return self._objectives_met

    @property
    def mission_complete(self) -> bool:
        return self._mission_complete

    def reset(self, env, coord: "ClusterCoordinator") -> None:
        self._coverage = 0.0
        self._targets_identified = 0
        self._objectives_met = False
        self._mission_complete = False
        self._objectives_met_step = None
        self._mission_complete_step = None
        self._targets_required = 0
        self._targets_tracked = 0
        self._coverage_threshold = 0.85
        self._gap_cells = 0
        self._gap_ratio = 0.0
        self._last_gap_split_step = -999
        self._gap_assignee = None
        self._rtb_arrived.clear()
        self._rtb_entered_step = None
        self._pending_gap_ctx = None
        self._gap_approval_command_id = None
        self._departure_points = capture_departure_points(env)
        coord._departure_points = self._departure_points
        coord._departure_headings = dict(getattr(env, "_departure_headings", {}) or {})
        self._search_tracker.reset(env)
        self._identify_tracker.reset(env)
        env._search_identify_tracker = self._identify_tracker
        self._ensure_patrol_routes(env)
        self._patrol.reset(env)
        self._targets_required = targets_required(env)
        self._coverage_threshold = self._search_tracker.threshold
        self._cache_orchestration_meta(env)

    def _cache_orchestration_meta(self, env) -> None:
        orch = getattr(getattr(env, "config", None), "search_patrol_orchestration", None)
        if isinstance(orch, dict):
            setattr(env, "_search_patrol_orchestration", orch)

    def _rtb_relaxed(self, ctx) -> bool:
        if self._rtb_entered_step is None:
            return False
        return (ctx.step_index - self._rtb_entered_step) >= 30

    def _rtb_prolonged(self, ctx) -> bool:
        if self._rtb_entered_step is None:
            return False
        return (ctx.step_index - self._rtb_entered_step) >= 90

    def pre_command(self, env, ctx, mode: ClusterDecisionMode, coord: "ClusterCoordinator") -> None:
        if coord._phase == ClusterPhase.RTB:
            relaxed = self._rtb_relaxed(ctx)
            prolonged = self._rtb_prolonged(ctx)
            self._record_rtb_arrivals(env, relaxed=relaxed, prolonged=prolonged)
            if self._rtb_entered_step is None:
                self._rtb_entered_step = ctx.step_index
            self._prepare_rtb(env, ctx, coord)
        elif coord._phase in (ClusterPhase.PATROL, ClusterPhase.TAKEOFF, ClusterPhase.DETECT):
            self._patrol.apply(env)
            if allows_runtime_sensor_boundary(mode):
                from ..search_sensor_boundary import apply_search_sensor_boundary_to_ego

                apply_search_sensor_boundary_to_ego(env)

    def post_command(self, env, ctx, mode: ClusterDecisionMode, coord: "ClusterCoordinator") -> None:
        if coord._phase in (ClusterPhase.PATROL, ClusterPhase.TAKEOFF, ClusterPhase.DETECT):
            self._patrol.apply(env)
            if allows_runtime_sensor_boundary(mode):
                from ..search_sensor_boundary import apply_search_sensor_boundary_to_ego

                apply_search_sensor_boundary_to_ego(env)
        self._update_search(env, ctx, mode, coord)
        pending = coord.command_gate.list_pending()
        if pending:
            ctx.info["cluster_pending_commands"] = pending
        cells = self._search_tracker.export_cells()
        if self._search_tracker.enabled and cells:
            ctx.info["coverage_grid_cells"] = cells
            ctx.info["cluster_coverage_grid_cells"] = cells
        self._publish_search_progress(ctx)
        from ..search_orchestration_viz import build_search_orchestration

        ctx.info["cluster_orchestration"] = build_search_orchestration(
            env,
            self._patrol,
            departure_points=self._departure_points,
        )
        routes_latlon = ctx.info["cluster_orchestration"].get("patrol_routes_latlon")
        if isinstance(routes_latlon, dict) and routes_latlon:
            ctx.info["cluster_patrol_routes_by_agent"] = routes_latlon
        dep_snapshot = {}
        for uid, pt in self._departure_points.items():
            arr = pt.tolist() if hasattr(pt, "tolist") else list(pt)
            dep_snapshot[str(uid)] = arr
        if dep_snapshot:
            ctx.info["departure_points"] = dep_snapshot
        coord._coverage = self._coverage
        coord._targets_identified = self._targets_identified
        coord._objectives_met = self._objectives_met
        coord._mission_complete = self._mission_complete

    def _publish_search_progress(self, ctx, gap: Optional[Dict[str, Any]] = None) -> None:
        if gap is None:
            gap = {
                "uncovered_count": self._gap_cells,
                "uncovered_ratio": self._gap_ratio,
            }
        ctx.info["cluster_mission_progress"] = {
            "search": self._search_tracker.summary() if self._search_tracker.enabled else {},
            "targets_identified": self._targets_identified,
            "targets_required": self._targets_required,
            "objectives_met": self._objectives_met,
            "gap": gap,
        }
        ctx.info["cluster_targets_required"] = self._targets_required
        ctx.info["cluster_targets_tracked"] = self._targets_tracked
        ctx.info["cluster_identified_target_uids"] = sorted(self._identify_tracker.identified_uids)
        ctx.info["cluster_coverage_threshold"] = self._coverage_threshold
        ctx.info["cluster_gap_cells"] = self._gap_cells
        ctx.info["cluster_gap_ratio"] = self._gap_ratio
        ctx.info["cluster_objectives_met_step"] = self._objectives_met_step
        ctx.info["cluster_mission_complete_step"] = self._mission_complete_step

    def _configure_rtb_guidance(self, env) -> None:
        combat = env.system_configs.get_combat()
        mg = getattr(getattr(env, "config", None), "mission_lifecycle", None) or {}
        arrival_m = float(mg.get("rtb_arrival_radius_m", 280.0))
        combat.action_high_level_weight = 1.0
        combat.rtb_guidance_heading_gain = 6.0
        combat.rtb_guidance_altitude_gain = 1.0
        combat.rtb_guidance_altitude_scale = 500.0
        combat.rtb_guidance_throttle = 0.70
        combat.rtb_guidance_decel_start_m = 3500.0
        # Hold zone ≈ arrival bubble — no km-scale loiter before snap.
        combat.rtb_guidance_hold_radius_m = max(280.0, min(arrival_m, 350.0))
        combat.rtb_rotary_guidance_heading_gain = 5.0
        combat.rtb_rotary_guidance_throttle = 0.68

    def _prepare_rtb(self, env, ctx, coord: "ClusterCoordinator") -> None:
        """Objectives met → each ego homes to its own departure point. No formation reform."""
        # Drop gap-split bookkeeping; RTB ignores formations and slots entirely.
        if coord._formation is not None:
            transient = getattr(coord._formation, "_transient", None)
            if isinstance(transient, list):
                transient.clear()
        self._patrol._gap_targets.clear()
        self._configure_rtb_guidance(env)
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

    def _ensure_patrol_routes(self, env) -> None:
        from ..search_patrol import build_patrol_routes_config

        mg = getattr(getattr(env, "config", None), "mission_geometry", None)
        if not isinstance(mg, dict):
            return
        env.config.patrol_routes = build_patrol_routes_config(env, mg)

    def _update_search(self, env, ctx, mode: ClusterDecisionMode, coord: "ClusterCoordinator") -> None:
        if coord._phase == ClusterPhase.COMPLETE:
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
            self._prepare_rtb(env, ctx, coord)
            if mission_complete(
                env,
                self._departure_points,
                arrived_uids=self._rtb_arrived,
                relaxed=relaxed,
                prolonged=prolonged,
            ):
                if not self._mission_complete:
                    self._mission_complete_step = ctx.step_index
                self._mission_complete = True
                coord._phase = ClusterPhase.COMPLETE
                coord._phases_seen.add(ClusterPhase.COMPLETE.value)
                ctx.info["cluster_rtb_progress"] = 1.0
                setattr(env, "_cluster_phase", ClusterPhase.COMPLETE.value)
            self._publish_search_progress(ctx)
            return

        self._search_tracker.update(env)
        self._coverage = self._search_tracker.ratio()
        # Sticky identify count (first FOV hit persists for the rest of the mission).
        self._targets_identified = self._identify_tracker.update(ctx.info, env)
        threshold = self._search_tracker.threshold
        gap = self._search_tracker.gap_metrics()
        required_targets = targets_required(env)

        mg = getattr(getattr(env, "config", None), "mission_geometry", None) or {}
        patrol_cfg = mg.get("patrol") if isinstance(mg, dict) else {}
        min_patrol_steps = int((patrol_cfg or {}).get("min_patrol_steps", 0))

        alive_ego = sum(
            1
            for uid in getattr(env, "ego_ids", []) or []
            if (a := env.agents.get(uid)) is not None and a.is_alive
        )
        coverage_ok = objectives_met(
            self._coverage,
            self._targets_identified,
            coverage_threshold=threshold,
            targets_required=required_targets,
        )
        self._objectives_met = (
            alive_ego > 0 and ctx.step_index >= min_patrol_steps and coverage_ok
        )
        if self._objectives_met and self._objectives_met_step is None:
            self._objectives_met_step = ctx.step_index

        self._targets_required = required_targets
        self._targets_tracked = self._identify_tracker.targets_tracked
        self._coverage_threshold = threshold
        self._gap_cells = int(gap.get("uncovered_count", 0) or 0)
        self._gap_ratio = float(gap.get("uncovered_ratio", 0.0) or 0.0)

        self._publish_search_progress(ctx, gap=gap)

        if not self._objectives_met:
            if allows_auto_gap_response(mode):
                self._maybe_r3_gap_response(env, ctx, coord, gap)
            elif requires_gap_approval(mode):
                self._maybe_human_gap_request(env, ctx, coord, gap)

        if self._objectives_met and coord._phase not in (ClusterPhase.RTB, ClusterPhase.COMPLETE):
            if self._rtb_entered_step is None:
                self._rtb_entered_step = ctx.step_index
            coord._phase = ClusterPhase.RTB
            coord._phases_seen.add(ClusterPhase.RTB.value)
            self._prepare_rtb(env, ctx, coord)
            ctx.info.setdefault("cluster_events", []).append(
                {"type": "auto_rtb", "reason": "objectives_met", "step": ctx.step_index}
            )
        elif coord._phase == ClusterPhase.TAKEOFF and ctx.step_index > 5:
            coord._phase = ClusterPhase.PATROL
            coord._phases_seen.add(ClusterPhase.PATROL.value)

    def _maybe_r3_gap_response(
        self, env, ctx, coord: "ClusterCoordinator", gap: Dict[str, Any]
    ) -> None:
        formation = coord._formation
        if formation is None or formation.is_locked():
            return
        if self._auto_formation_adaptation_blocked(env, ctx):
            return
        uncovered_ratio = float(gap.get("uncovered_ratio") or 0.0)
        if uncovered_ratio <= 0.0:
            if formation.events and ctx.step_index % 10 == 0:
                cleared = formation.maybe_merge_transient(step=ctx.step_index, gap_cleared=True)
                if cleared and cleared.ok:
                    self._gap_assignee = None
                    self._patrol.reset(env)
            return

        mg = getattr(getattr(env, "config", None), "mission_geometry", None) or {}
        gap_cfg = mg.get("gap_replan") or {}
        large_ratio = float(gap_cfg.get("large_gap_ratio", 0.10))
        cooldown = int(gap_cfg.get("split_cooldown_steps", 40))
        mop_up_margin = float(gap_cfg.get("mop_up_margin", 0.05))
        # Uncovered cells at mission start are "not swept yet", not a mop-up gap.
        # Splitting immediately resets rails and traps the pack in local zig-zags.
        min_coverage = float(gap_cfg.get("min_coverage_before_split", 0.45))
        if float(self._coverage) < min_coverage:
            return
        near_threshold = self._coverage >= self._search_tracker.threshold - mop_up_margin
        effective_cooldown = max(10, cooldown // 2) if near_threshold else cooldown
        if ctx.step_index - self._last_gap_split_step < effective_cooldown:
            return
        if self._objectives_met:
            formation.maybe_merge_transient(step=ctx.step_index, gap_cleared=True)
            return

        target = self._pick_red_formation(env)
        if target is None:
            return
        formation_id, members = target
        if len(members) < 2:
            return

        lat = gap.get("gap_center_lat")
        lon = gap.get("gap_center_lon")
        if lat is None or lon is None:
            return

        if uncovered_ratio < large_ratio:
            self._split_small_gap(env, formation, formation_id, members, lat, lon, ctx.step_index, coord, gap)
        else:
            self._split_large_gap(env, formation, formation_id, members, lat, lon, ctx.step_index, coord)

    def _pick_red_formation(self, env):
        from envs.JSBSim.systems.formation import FormationRole

        manager = getattr(env, "_formation_manager", None)
        if manager is None or not manager.enabled:
            return None
        for fid, formation in manager.formations.items():
            leader = formation.leader
            if leader is None or not leader.is_alive:
                continue
            if str(getattr(leader, "color", "")).lower() not in ("red", "") and leader.uid[0] != "A":
                continue
            alive = [m for m in formation.alive_members]
            if len(alive) >= 2:
                return str(fid), alive
        return None

    def _red_formation_count(self, env) -> int:
        manager = getattr(env, "_formation_manager", None)
        if manager is None or not manager.enabled:
            return 0
        count = 0
        for formation in manager.formations.values():
            leader = formation.leader
            if leader is None or not leader.is_alive:
                continue
            if str(getattr(leader, "color", "")).lower() in ("red", "") or str(leader.uid).startswith("A"):
                count += 1
        return count

    def _auto_formation_adaptation_blocked(self, env, ctx) -> bool:
        hold_until = int(getattr(env, "_manual_formation_hold_until_step", 0) or 0)
        if int(ctx.step_index) < hold_until:
            return True
        ego_ids = getattr(env, "ego_ids", []) or []
        if ego_ids and self._red_formation_count(env) >= len(ego_ids):
            return True
        return False

    def _split_small_gap(
        self, env, formation, formation_id, members, lat, lon, step, coord, gap=None
    ) -> None:
        from envs.JSBSim.systems.formation import FormationRole

        leader = next(
            (m for m in members if getattr(m, "formation_role", None) == FormationRole.LEADER),
            members[0],
        )
        wingmen = [m for m in members if m.uid != leader.uid]
        if not wingmen:
            return
        gap_agent = wingmen[0]
        remain = [m for m in members if m.uid != gap_agent.uid]
        coalition = str(getattr(members[0], "color", "red")).lower()
        gap_ids = next_formation_ids(env, coalition, 2)
        groups = [
            {
                "formation_id": formation_id,
                "leader_id": leader.uid,
                "member_ids": [m.uid for m in remain],
            },
            {
                "formation_id": gap_ids[0],
                "leader_id": gap_agent.uid,
                "member_ids": [gap_agent.uid],
            },
        ]
        gap2 = wingmen[1] if len(wingmen) >= 2 else None
        sec_lat = (gap or {}).get("gap_secondary_lat")
        sec_lon = (gap or {}).get("gap_secondary_lon")
        if gap2 is not None and sec_lat is not None and sec_lon is not None:
            groups[0]["member_ids"] = [m.uid for m in remain if m.uid != gap2.uid]
            groups.append(
                {
                    "formation_id": gap_ids[1],
                    "leader_id": gap2.uid,
                    "member_ids": [gap2.uid],
                }
            )
        result = formation.split(formation_id, groups, reason="search_gap_small", step=step)
        if result.ok:
            # Splitting creates new formation IDs/leaders; give them fresh
            # patrol routes or they would stop contributing to coverage.
            self._patrol.refresh_routes(env)
            self._last_gap_split_step = step
            coord._replan_count += 1
            coord._adaptation_events += 1
            self._gap_assignee = gap_agent.uid
            self._patrol.set_gap_target(gap_agent.uid, gap_center_to_neu(env, float(lat), float(lon)))
            if gap2 is not None and sec_lat is not None and sec_lon is not None:
                self._patrol.set_gap_target(
                    gap2.uid, gap_center_to_neu(env, float(sec_lat), float(sec_lon))
                )

    def _split_large_gap(
        self, env, formation, formation_id, members, lat, lon, step, coord
    ) -> None:
        from envs.JSBSim.systems.formation import FormationRole

        leader = next(
            (m for m in members if getattr(m, "formation_role", None) == FormationRole.LEADER),
            members[0],
        )
        others = [m for m in members if m.uid != leader.uid]
        mid = max(1, len(others) // 2)
        group_a = [leader, *others[:mid]]
        group_b = others[mid:] or [others[-1]]
        coalition = str(getattr(leader, "color", "red")).lower()
        split_id = next_formation_id(env, coalition)
        groups = [
            {
                "formation_id": formation_id,
                "leader_id": leader.uid,
                "member_ids": [m.uid for m in group_a],
            },
            {
                "formation_id": split_id,
                "leader_id": group_b[0].uid,
                "member_ids": [m.uid for m in group_b],
            },
        ]
        result = formation.split(formation_id, groups, reason="search_gap_large", step=step)
        if result.ok:
            # Keep newly created groups on the selected search pattern.
            self._patrol.refresh_routes(env)
            self._last_gap_split_step = step
            coord._replan_count += 1
            coord._adaptation_events += 1
            gap_leader = group_b[0]
            self._gap_assignee = gap_leader.uid
            self._patrol.set_gap_target(gap_leader.uid, gap_center_to_neu(env, float(lat), float(lon)))

    def _gap_split_ready(
        self,
        env,
        ctx,
        coord: "ClusterCoordinator",
        gap: Dict[str, Any],
    ) -> Optional[tuple]:
        formation = coord._formation
        if formation is None or formation.is_locked():
            return None
        if self._auto_formation_adaptation_blocked(env, ctx):
            return None
        uncovered_ratio = float(gap.get("uncovered_ratio") or 0.0)
        if uncovered_ratio <= 0.0:
            return None
        mg = getattr(getattr(env, "config", None), "mission_geometry", None) or {}
        gap_cfg = mg.get("gap_replan") or {}
        cooldown = int(gap_cfg.get("split_cooldown_steps", 40))
        mop_up_margin = float(gap_cfg.get("mop_up_margin", 0.05))
        min_coverage = float(gap_cfg.get("min_coverage_before_split", 0.45))
        if float(self._coverage) < min_coverage:
            return None
        near_threshold = self._coverage >= self._search_tracker.threshold - mop_up_margin
        effective_cooldown = max(10, cooldown // 2) if near_threshold else cooldown
        if ctx.step_index - self._last_gap_split_step < effective_cooldown:
            return None
        if self._objectives_met:
            return None
        target = self._pick_red_formation(env)
        if target is None:
            return None
        formation_id, members = target
        if len(members) < 2:
            return None
        lat = gap.get("gap_center_lat")
        lon = gap.get("gap_center_lon")
        if lat is None or lon is None:
            return None
        large_ratio = float(gap_cfg.get("large_gap_ratio", 0.10))
        split_kind = "large" if uncovered_ratio >= large_ratio else "small"
        return formation, formation_id, members, float(lat), float(lon), split_kind, effective_cooldown

    def _maybe_human_gap_request(
        self,
        env,
        ctx,
        coord: "ClusterCoordinator",
        gap: Dict[str, Any],
    ) -> None:
        formation = coord._formation
        if formation is None or formation.is_locked():
            return
        uncovered_ratio = float(gap.get("uncovered_ratio") or 0.0)
        if uncovered_ratio <= 0.0:
            if formation.events and ctx.step_index % 10 == 0:
                cleared = formation.maybe_merge_transient(step=ctx.step_index, gap_cleared=True)
                if cleared and cleared.ok:
                    self._gap_assignee = None
                    self._patrol.reset(env)
            self._pending_gap_ctx = None
            self._gap_approval_command_id = None
            return

        ready = self._gap_split_ready(env, ctx, coord, gap)
        if ready is None:
            return
        if self._gap_approval_command_id:
            existing = coord.command_gate.list_pending()
            if any(cmd.get("command_id") == self._gap_approval_command_id for cmd in existing):
                return
            self._gap_approval_command_id = None

        (
            _formation,
            formation_id,
            members,
            lat,
            lon,
            split_kind,
            _cooldown,
        ) = ready
        self._pending_gap_ctx = {
            "formation_id": formation_id,
            "member_ids": [m.uid for m in members],
            "lat": lat,
            "lon": lon,
            "split_kind": split_kind,
            "gap": dict(gap),
            "step": ctx.step_index,
        }
        cmd = coord.command_gate.submit(
            "focus_recon",
            {
                "reason": "search_gap_large" if split_kind == "large" else "search_gap_small",
                "gap_ratio": uncovered_ratio,
                "gap_cells": int(gap.get("uncovered_count", 0) or 0),
                "gap_center_lat": lat,
                "gap_center_lon": lon,
                "formation_id": formation_id,
            },
        )
        self._gap_approval_command_id = cmd.command_id
        ctx.info.setdefault("cluster_events", []).append(
            {
                "type": "focus_recon_pending",
                "command_id": cmd.command_id,
                "step": ctx.step_index,
                "gap_ratio": uncovered_ratio,
            }
        )

    def execute_approved_focus_recon(
        self,
        env,
        ctx,
        coord: "ClusterCoordinator",
        detail: Optional[Dict[str, Any]] = None,
    ) -> bool:
        payload = dict(detail or self._pending_gap_ctx or {})
        if not payload:
            return False
        formation = coord._formation
        if formation is None or formation.is_locked():
            return False
        formation_id = str(payload.get("formation_id") or "")
        lat = payload.get("gap_center_lat", payload.get("lat"))
        lon = payload.get("gap_center_lon", payload.get("lon"))
        if lat is None or lon is None:
            return False
        target = self._pick_red_formation(env)
        if target is None:
            return False
        resolved_id, members = target
        if formation_id and formation_id != resolved_id:
            members = [
                env.agents[uid]
                for uid in (payload.get("member_ids") or [])
                if uid in env.agents and env.agents[uid].is_alive
            ] or members
            formation_id = formation_id or resolved_id
        split_kind = str(payload.get("split_kind") or payload.get("reason") or "search_gap_small")
        gap = dict(payload.get("gap") or {})
        step = int(payload.get("step") or getattr(ctx, "step_index", coord._step_count))
        if "search_gap_large" in split_kind or split_kind == "large":
            self._split_large_gap(env, formation, formation_id, members, float(lat), float(lon), step, coord)
        else:
            self._split_small_gap(
                env,
                formation,
                formation_id,
                members,
                float(lat),
                float(lon),
                step,
                coord,
                gap=gap or None,
            )
        self._pending_gap_ctx = None
        self._gap_approval_command_id = None
        ctx.info.setdefault("cluster_events", []).append(
            {"type": "focus_recon_approved", "step": step}
        )
        return True
