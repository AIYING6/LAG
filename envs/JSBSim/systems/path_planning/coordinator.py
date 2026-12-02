"""Environment-level path planning coordinator (CAC-aligned, LAG coordinator pattern)."""

from typing import Any, Dict, List, Optional

import numpy as np

from ...system_configs.scenario_loader import SystemConfigBundle
from ..command.task_assignment import AssignedTask
from ..formation import FormationRole
from .planner import PathPlanner, PathPlannerMode, ThreatZone

_PHASE_TO_PLANNER_MODE = {
    "patrol": PathPlannerMode.OPTIMAL_FUEL,
    "monitor": PathPlannerMode.OPTIMAL_FUEL,
    "formation": PathPlannerMode.OPTIMAL_FUEL,
    "approach": PathPlannerMode.OPTIMAL_TIME,
    "attack": PathPlannerMode.THREAT_AVOIDANCE,
    "engage": PathPlannerMode.THREAT_AVOIDANCE,
    "evade": PathPlannerMode.THREAT_AVOIDANCE,
    "rtb": PathPlannerMode.DIRECT,
    "defend": PathPlannerMode.THREAT_AVOIDANCE,
}


def _parse_route_points(raw_points: List) -> List[np.ndarray]:
    points = []
    for item in raw_points or []:
        arr = np.asarray(item, dtype=float)
        if arr.shape[0] >= 3:
            points.append(arr[:3].copy())
    return points


def _parse_threat_zones(raw_zones: List) -> List[ThreatZone]:
    zones = []
    for item in raw_zones or []:
        if not isinstance(item, dict):
            continue
        center = item.get("center")
        if center is None:
            continue
        zones.append(
            ThreatZone(
                center=np.asarray(center, dtype=float),
                radius=float(item.get("radius", 3000.0)),
                threat_level=float(item.get("threat_level", 1.0)),
                source_id=str(item.get("source_id", "")),
                is_dynamic=bool(item.get("is_dynamic", False)),
            )
        )
    return zones


class PathPlanningCoordinator:
    """Attach per-aircraft path planners and publish planned waypoints."""

    def __init__(self, system_configs: SystemConfigBundle):
        self.system_configs = system_configs
        self._planners: Dict[str, PathPlanner] = {}
        self._patrol_routes: Dict[str, List[np.ndarray]] = {}
        self._patrol_index: Dict[str, int] = {}
        self._static_threat_zones: List[ThreatZone] = []
        self._last_goal: Dict[str, Optional[np.ndarray]] = {}

    @property
    def enabled(self) -> bool:
        return bool(getattr(self.system_configs.get_combat(), "enable_path_planning", False))

    @classmethod
    def from_system_configs(cls, system_configs: SystemConfigBundle) -> "PathPlanningCoordinator":
        return cls(system_configs)

    def reset(self, env) -> None:
        self._planners.clear()
        self._patrol_index.clear()
        self._last_goal.clear()
        if not self.enabled:
            return

        combat = self.system_configs.get_combat()
        mode = PathPlanner.mode_from_string(getattr(combat, "path_planning_mode", "threat_avoidance"))
        static_zones = _parse_threat_zones(getattr(env.config, "threat_zones", []) or [])
        self._static_threat_zones = static_zones
        self._patrol_routes = self._load_patrol_routes(env)

        for uid in env.agents.keys():
            planner = PathPlanner(combat)
            planner.mode = mode
            planner.set_threat_zones(list(static_zones))
            self._planners[uid] = planner
            self._patrol_index[uid] = 0
            self._last_goal[uid] = None
            env.agents[uid].path_goal = None
            env.agents[uid]._force_polyline_track = False
            env.agents[uid]._polyline_route = None

    def _load_patrol_routes(self, env) -> Dict[str, List[np.ndarray]]:
        routes: Dict[str, List[np.ndarray]] = {}
        raw = getattr(env.config, "patrol_routes", None) or {}
        if isinstance(raw, dict):
            for key, points in raw.items():
                parsed = _parse_route_points(points)
                if parsed:
                    routes[str(key)] = parsed

        formations = getattr(env.config, "formations", None) or {}
        if isinstance(formations, dict):
            for formation_id, formation_cfg in formations.items():
                if formation_id in routes:
                    continue
                leader_uid = formation_cfg.get("leader")
                if leader_uid and leader_uid in routes:
                    routes[formation_id] = routes[leader_uid]
        return routes

    def _route_for_agent(self, agent) -> Optional[List[np.ndarray]]:
        uid = agent.uid
        if uid in self._patrol_routes:
            return self._patrol_routes[uid]
        formation_id = getattr(agent, "formation_id", None)
        if formation_id and formation_id in self._patrol_routes:
            role = getattr(agent, "formation_role", FormationRole.FREE)
            if role.is_leader:
                return self._patrol_routes[formation_id]
            # Patrol / avoidance: every member may follow the formation polyline
            # when decision clears LEADER role or wingmen lose slot tracking.
            if getattr(agent, "assigned_task", AssignedTask.FREE) in (
                AssignedTask.PATROL,
                AssignedTask.FREE,
                AssignedTask.FORMATION,
            ):
                return self._patrol_routes[formation_id]
        return None

    def _is_avoidance_polyline(self, env) -> bool:
        preset = str(getattr(getattr(env, "config", None), "cluster_preset", "") or "").lower()
        return preset == "cluster_avoidance"

    def _patrol_arrival_m(self, agent, *, tight: bool = False) -> float:
        planner = self._planners.get(agent.uid)
        radius = float(getattr(planner, "_waypoint_radius", 500.0) or 500.0) if planner else 500.0
        if tight:
            # Vertex capture for avoidance: stay on the current edge until near the corner.
            return min(max(radius, 120.0), 180.0)
        # Capture past spawn-on-WP0; not used for avoidance carrot advance.
        return max(radius, 400.0)

    def _skip_reached_patrol_waypoints(self, agent, route: List[np.ndarray], arrival: float) -> int:
        """Advance index past waypoints already within capture (e.g. spawn on WP0)."""
        if not route:
            return 0
        pos = np.asarray(agent.get_position(), dtype=float)
        idx = int(self._patrol_index.get(agent.uid, 0) or 0) % len(route)
        advanced = False
        # Leave the final point for hold / loop wrap; advance through earlier reached WPs.
        while idx < len(route) - 1:
            dist = float(np.linalg.norm(pos[:2] - np.asarray(route[idx], dtype=float)[:2]))
            if dist > arrival:
                break
            idx += 1
            advanced = True
        if advanced:
            self._patrol_index[agent.uid] = idx
            agent.path_goal = None
            self._last_goal[agent.uid] = None
            planner = self._planners.get(agent.uid)
            if planner is not None:
                planner.reset()
        return idx

    def _segment_carrot_goal(
        self,
        pos: np.ndarray,
        route: List[np.ndarray],
        seg_i: int,
        *,
        lookahead_m: float = 450.0,
    ) -> np.ndarray:
        """Look-ahead point on edge route[seg_i]→route[seg_i+1] (prevents corner cutting)."""
        if seg_i >= len(route) - 1:
            return np.asarray(route[-1], dtype=float).copy()
        a = np.asarray(route[seg_i], dtype=float)
        b = np.asarray(route[seg_i + 1], dtype=float)
        ab = b[:2] - a[:2]
        length = float(np.linalg.norm(ab))
        if length < 1.0:
            return b.copy()
        t = float(np.dot(pos[:2] - a[:2], ab) / (length * length))
        t = float(np.clip(t, 0.0, 1.0))
        along = t * length + float(lookahead_m)
        if along >= length:
            return b.copy()
        frac = along / length
        goal = a.copy()
        goal[0] = a[0] + (b[0] - a[0]) * frac
        goal[1] = a[1] + (b[1] - a[1]) * frac
        goal[2] = a[2] + (b[2] - a[2]) * frac
        return goal

    def _resolve_avoidance_goal(self, agent, route: List[np.ndarray]) -> np.ndarray:
        """Track current polyline segment; advance only near segment end."""
        if len(route) < 2:
            return np.asarray(route[0], dtype=float).copy()
        pos = np.asarray(agent.get_position(), dtype=float)
        arrival = self._patrol_arrival_m(agent, tight=True)
        seg_i = int(self._patrol_index.get(agent.uid, 0) or 0)
        seg_i = max(0, min(seg_i, len(route) - 1))
        # Advance when near the end of the current segment (not a distant next vertex).
        while seg_i < len(route) - 1:
            end = np.asarray(route[seg_i + 1], dtype=float)
            dist_end = float(np.linalg.norm(pos[:2] - end[:2]))
            if dist_end > arrival:
                break
            seg_i += 1
            agent.path_goal = None
            self._last_goal[agent.uid] = None
            planner = self._planners.get(agent.uid)
            if planner is not None:
                planner.reset()
        self._patrol_index[agent.uid] = seg_i
        if seg_i >= len(route) - 1:
            return np.asarray(route[-1], dtype=float).copy()
        return self._segment_carrot_goal(pos, route, seg_i, lookahead_m=450.0)

    def _resolve_goal(self, agent, env, ctx) -> Optional[np.ndarray]:
        assigned_task = getattr(agent, "assigned_task", AssignedTask.FREE)
        if assigned_task == AssignedTask.ATTACK:
            target = getattr(agent, "assigned_target", None)
            if target is not None and target.is_alive:
                return target.get_position().copy()

        if assigned_task in (AssignedTask.PATROL, AssignedTask.FORMATION, AssignedTask.FREE):
            route = self._route_for_agent(agent)
            if route:
                # Polyline track must win over stale path_goal (which cut corners).
                if self._is_avoidance_polyline(env):
                    return self._resolve_avoidance_goal(agent, route)
                path_goal = getattr(agent, "path_goal", None)
                if path_goal is not None:
                    return np.asarray(path_goal, dtype=float)
                idx = self._skip_reached_patrol_waypoints(
                    agent, route, self._patrol_arrival_m(agent)
                )
                return route[idx].copy()

        path_goal = getattr(agent, "path_goal", None)
        if path_goal is not None:
            return np.asarray(path_goal, dtype=float)
        return None

    def _phase_name_for_agent(self, agent, ctx) -> Optional[str]:
        leader_uid = None
        role = getattr(agent, "formation_role", FormationRole.FREE)
        if role.is_leader:
            leader_uid = agent.uid
        else:
            leader = getattr(agent, "formation_leader", None)
            if leader is not None:
                leader_uid = leader.uid
        if leader_uid is None:
            return None
        decision = (ctx.info.get("command_decision") or {}).get(leader_uid, {})
        plan = decision.get("task_plan") or {}
        phases = plan.get("phases") or []
        metrics = decision.get("execution_metrics") or {}
        phase_index = int(metrics.get("phase_index", 0))
        if phases and 0 <= phase_index < len(phases):
            return str(phases[phase_index].get("name", ""))
        return str(decision.get("recommended_action") or plan.get("recommended_action") or "")

    def _resolve_planner_mode_from_command(self, agent, ctx, combat) -> Optional[PathPlannerMode]:
        if not bool(getattr(combat, "command_path_planning_linkage", False)):
            return None
        phase_name = self._phase_name_for_agent(agent, ctx)
        if not phase_name:
            return None
        return _PHASE_TO_PLANNER_MODE.get(phase_name.lower())

    def update(self, env, ctx) -> None:
        if not self.enabled:
            return

        # Avoidance mission delegation: only during PENETRATION / REPLAN_PENDING.
        # During TAKEOFF / FORM_UP / RTB the normal per-agent planner loop must
        # still run so that each aircraft receives a basic mission_waypoint.
        preset = str(getattr(getattr(env, "config", None), "cluster_preset", "") or "").lower()
        cluster_coord = getattr(env, "_cluster_coordinator", None)

        if (
            preset == "cluster_avoidance"
            and cluster_coord is not None
            and hasattr(cluster_coord, "sync_avoidance_guidance")
        ):
            avoidance = getattr(cluster_coord, "_avoidance", None)
            avoidance_phase = getattr(getattr(avoidance, "phase", None), "value", None)
            if avoidance_phase in ("penetration", "replan_pending", "rtb"):
                state = cluster_coord.sync_avoidance_guidance(env, ctx)
                ctx.info["path_planning"] = {
                    "cluster_avoidance": state,
                }
                # Penetration/replan: path follower owns waypoints.
                # RTB: sync only publishes map state; apply_rtb owns per-aircraft homes.
                return
            else:
                # Publish avoidance state but fall through to normal planners.
                state = avoidance.state_dict() if avoidance is not None else {}
                ctx.info["cluster_avoidance"] = state

        combat = self.system_configs.get_combat()
        replan_interval = float(getattr(combat, "path_replan_interval", 1.0))
        snapshot: Dict[str, dict] = {}

        cluster_phase = str(getattr(env, "_cluster_phase", "") or "").lower()
        for uid, planner in self._planners.items():
            agent = env.agents.get(uid)
            if agent is None or not agent.is_alive:
                continue
            # RTB / complete / parked: never overwrite per-aircraft birth pose.
            if getattr(agent, "assigned_task", AssignedTask.FREE) == AssignedTask.RTB:
                continue
            if bool(getattr(agent, "_rtb_home_reached", False) or getattr(agent, "_rtb_parked", False)):
                continue
            if cluster_phase in ("rtb", "complete") and uid in (getattr(env, "ego_ids", []) or []):
                continue
            # Track-strike DETECT/ENGAGE: orchestrator intercept WP must not be
            # replaced by path carrots to the live target (dilutes lead/PN/pure).
            task = getattr(agent, "assigned_task", AssignedTask.FREE)
            if preset == "track_strike" and task in (AssignedTask.TRACK, AssignedTask.ATTACK):
                continue

            situation = ctx.info.get("situation", {}).get(uid, {})
            planner.set_threat_zones(list(self._static_threat_zones))
            if getattr(combat, "path_use_situation_threats", True):
                planner.update_threat_zones_from_situation(env, uid, situation)

            linked_mode = self._resolve_planner_mode_from_command(agent, ctx, combat)
            phase_name = self._phase_name_for_agent(agent, ctx)
            if linked_mode is not None:
                planner.mode = linked_mode

            goal = self._resolve_goal(agent, env, ctx)
            pos = agent.get_position()
            vel = agent.get_velocity()

            elapsed = float(getattr(agent, "_path_replan_elapsed", 0.0)) + float(env.time_interval)
            agent._path_replan_elapsed = elapsed
            goal_changed = goal is not None and (
                self._last_goal.get(uid) is None
                or float(np.linalg.norm(goal - self._last_goal[uid])) > planner._waypoint_radius
            )
            need_plan = (
                planner.current_path is None
                or not planner.current_path.waypoints
                or planner.check_replan_needed(pos)
                or (goal_changed and elapsed >= replan_interval)
            )

            if goal is not None and need_plan:
                planner.plan(pos, goal, vel)
                self._last_goal[uid] = goal.copy()
                agent._path_replan_elapsed = 0.0

            waypoint = planner.sync_waypoint(agent)
            if waypoint is not None:
                agent.mission_waypoint = waypoint
                self._advance_patrol_if_reached(agent, planner)

            snapshot[uid] = planner.get_state_dict()
            if linked_mode is not None:
                snapshot[uid]["selected_by_command"] = True
                snapshot[uid]["command_phase"] = phase_name
            if goal is not None:
                snapshot[uid]["goal"] = goal.tolist()
                snapshot[uid]["patrol_index"] = int(self._patrol_index.get(uid, 0) or 0)
            if agent.mission_waypoint is not None:
                snapshot[uid]["mission_waypoint"] = np.asarray(agent.mission_waypoint, dtype=float).tolist()

        ctx.info["path_planning"] = snapshot

    def _advance_patrol_if_reached(self, agent, planner: PathPlanner) -> None:
        route = self._route_for_agent(agent)
        if not route:
            return
        idx = int(self._patrol_index.get(agent.uid, 0) or 0) % len(route)
        pos = np.asarray(agent.get_position(), dtype=float)
        arrival = self._patrol_arrival_m(agent)
        dist = float(np.linalg.norm(pos[:2] - np.asarray(route[idx], dtype=float)[:2]))
        if dist > arrival:
            return
        if idx >= len(route) - 1:
            # Hold last waypoint (avoid wrapping which looks like teleport across the polygon).
            return
        next_idx = idx + 1
        self._patrol_index[agent.uid] = next_idx
        agent.path_goal = route[next_idx].copy()
        self._last_goal[agent.uid] = None
        planner.reset()

    def _bind_avoidance_formation_offset(self, env, agent) -> None:
        """Assign body-frame slot so rail-follow members stay in wedge/line, not stacked."""
        from ..command.tracking_modes import polyline_formation_rel_offset

        formation = getattr(agent, "formation", None)
        if formation is not None and getattr(formation, "wingmen", None) is not None:
            role = getattr(agent, "formation_role", FormationRole.FREE)
            if role.is_leader or agent is getattr(formation, "leader", None):
                agent._polyline_formation_rel = np.zeros(3, dtype=float)
                return
            try:
                wi = list(formation.wingmen).index(agent)
                agent._polyline_formation_rel = np.asarray(
                    formation.get_desired_position(wi), dtype=float
                ).copy()
                return
            except Exception:
                pass

        fleet: List[str] = []
        ego_ids = set(getattr(env, "ego_ids", []) or [])
        for uid, other in (getattr(env, "agents", {}) or {}).items():
            if other is None or not getattr(other, "is_alive", True):
                continue
            color = str(getattr(other, "color", "")).lower()
            if color == "red" or uid in ego_ids:
                fleet.append(str(uid))
        fleet.sort()
        try:
            idx = fleet.index(str(agent.uid))
        except ValueError:
            idx = 0

        combat = self.system_configs.get_combat()
        spacing = float(getattr(combat, "formation_target_spacing_m", 250.0) or 250.0)
        # Combat YAML default (1000 m) is too wide for map-scale avoidance demos.
        if spacing < 120.0 or spacing > 500.0:
            spacing = 250.0
        ftype = str(
            getattr(getattr(env, "config", None), "formation_type", None)
            or getattr(combat, "default_formation_type", None)
            or "wedge"
        )
        # Prefer first formation plan entry when present.
        plans = getattr(getattr(env, "config", None), "formations_plan", None) or []
        if isinstance(plans, list) and plans:
            ftype = str(plans[0].get("formation_type") or ftype)
        agent._polyline_formation_rel = polyline_formation_rel_offset(
            fleet_index=idx,
            formation_type=ftype,
            spacing_m=spacing,
        )
        leader = (getattr(env, "agents", {}) or {}).get(fleet[0]) if fleet else None
        agent._polyline_s_leader = leader if leader is not None and leader is not agent else None
