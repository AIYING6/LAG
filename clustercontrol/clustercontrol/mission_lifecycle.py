"""Departure pose, RTB, and mission_complete (cluster_mission_lifecycle_spec).

Each ego returns independently to its own birth pose (position + heading), then
parks / stops flying. Arrival is a tight capture gate followed by an exact snap.
"""

from __future__ import annotations

from typing import Any, Dict, Optional

import numpy as np

# Capture gate before snapping to the exact birth pose (not a loiter radius).
RTB_ARRIVAL_RADIUS_M = 280.0
RTB_ALT_TOLERANCE_M = 120.0
RTB_ARRIVAL_MAX_SPEED_MPS = 95.0
RTB_MIN_ARRIVAL_ALT_M = 50.0
RTB_HEADING_TOL_RAD = float(np.deg2rad(35.0))


def _mission_lifecycle_cfg(env) -> dict:
    mg = getattr(getattr(env, "config", None), "mission_lifecycle", None)
    return mg if isinstance(mg, dict) else {}


def _rtb_arrival_radius_m(env) -> float:
    return float(_mission_lifecycle_cfg(env).get("rtb_arrival_radius_m", RTB_ARRIVAL_RADIUS_M))


def _rtb_alt_tolerance_m(env) -> float:
    return float(_mission_lifecycle_cfg(env).get("rtb_arrival_alt_tolerance_m", RTB_ALT_TOLERANCE_M))


def _rtb_require_altitude_match(env) -> bool:
    return bool(_mission_lifecycle_cfg(env).get("rtb_require_altitude_match", True))


def _rtb_arrival_max_speed_mps(env) -> float:
    return float(_mission_lifecycle_cfg(env).get("rtb_arrival_max_speed_mps", RTB_ARRIVAL_MAX_SPEED_MPS))


def _rtb_min_arrival_alt_m(env) -> float:
    return float(_mission_lifecycle_cfg(env).get("rtb_min_arrival_alt_m", RTB_MIN_ARRIVAL_ALT_M))


def _rtb_heading_tol_rad(env) -> float:
    deg = _mission_lifecycle_cfg(env).get("rtb_heading_tol_deg")
    if deg is None:
        return RTB_HEADING_TOL_RAD
    return float(np.deg2rad(float(deg)))


def capture_departure_points(env) -> Dict[str, np.ndarray]:
    """Record each ego's birth NEU position and true heading (independent homes)."""
    points: Dict[str, np.ndarray] = {}
    headings: Dict[str, float] = {}
    for uid in getattr(env, "ego_ids", []) or []:
        agent = env.agents.get(uid)
        if agent is None:
            continue
        pos = np.asarray(agent.get_position(), dtype=float).copy()
        points[str(uid)] = pos
        agent.departure_point = pos.copy()
        try:
            yaw = float(agent.get_rpy()[2])
        except Exception:
            yaw = 0.0
        if not np.isfinite(yaw):
            yaw = 0.0
        headings[str(uid)] = yaw
        agent.departure_heading_rad = yaw
        try:
            geo = agent.get_geodetic()
            agent.departure_geodetic = np.asarray(geo, dtype=float).copy()
        except Exception:
            agent.departure_geodetic = None
    setattr(env, "_departure_headings", headings)
    coord = getattr(env, "_cluster_coordinator", None)
    if coord is not None:
        coord._departure_headings = headings
    return points


def _team_rally_point(env, departure_points: Dict[str, np.ndarray]) -> Optional[np.ndarray]:
    samples = []
    for uid in getattr(env, "ego_ids", []) or []:
        agent = env.agents.get(uid)
        if agent is None or not agent.is_alive:
            continue
        dep = _departure_for_agent(departure_points, agent)
        if dep is not None:
            samples.append(dep[:2])
    if not samples:
        return None
    center = np.mean(np.asarray(samples, dtype=float), axis=0)
    return center


def _departure_heading_for_agent(agent) -> float:
    hdg = getattr(agent, "departure_heading_rad", None)
    if hdg is not None and np.isfinite(hdg):
        return float(hdg)
    env = getattr(agent, "env", None)
    uid = str(getattr(agent, "uid", ""))
    for store in (
        getattr(env, "_departure_headings", None) if env is not None else None,
        getattr(getattr(env, "_cluster_coordinator", None), "_departure_headings", None)
        if env is not None
        else None,
    ):
        if isinstance(store, dict) and uid in store:
            return float(store[uid])
    return 0.0


def _clear_search_rail(agent) -> None:
    """Drop the shared search/formation rail so RTB is not stuck on the leader."""
    agent._force_polyline_track = False
    agent._search_route_rail_active = False
    agent._search_route_rail_sig = None
    agent._polyline_route = None
    agent._polyline_s = None
    agent._polyline_s_leader = None
    agent._polyline_formation_rel = None
    agent._polyline_loop = False
    agent._rtb_home_rail_locked = False


def arm_independent_rtb_rail(agent, home) -> None:
    """Private current→home rail. Wingmen must not copy the leader's search arc."""
    home = np.asarray(home, dtype=float).copy()
    pos = np.asarray(agent.get_position(), dtype=float).copy()
    agent._polyline_s_leader = None
    agent._polyline_formation_rel = None
    agent._polyline_loop = False
    agent._search_route_rail_active = False
    agent._search_route_rail_sig = None
    agent._force_polyline_track = True
    if not bool(getattr(agent, "_rtb_home_rail_locked", False)):
        agent._polyline_route = [pos.copy(), home.copy()]
        agent._polyline_s = 0.0
        agent._rtb_home_rail_locked = True
        return
    route = list(getattr(agent, "_polyline_route", None) or [])
    if len(route) >= 2:
        route[-1] = home.copy()
        agent._polyline_route = route
    else:
        agent._polyline_route = [pos.copy(), home.copy()]
        agent._polyline_s = 0.0


def park_agent_at_departure(agent, departure_points: Dict[str, np.ndarray]) -> None:
    """Snap agent to exact birth pose and freeze flight dynamics."""
    _clear_search_rail(agent)
    dep = _departure_for_agent(departure_points, agent)
    if dep is None:
        setattr(agent, "_rtb_home_reached", True)
        setattr(agent, "_rtb_parked", True)
        return
    dep = np.asarray(dep, dtype=float).copy()
    heading = _departure_heading_for_agent(agent)
    agent.departure_point = dep.copy()
    agent.departure_heading_rad = heading
    agent._patrol_cruise_alt_m = float(dep[2])
    agent._hold_alt_m = float(dep[2])
    park = getattr(agent, "park_at_pose", None)
    if callable(park):
        park(dep, heading)
    else:
        # Lightweight / test doubles — pin position and mark stopped.
        setattr(agent, "_rtb_parked", True)
        if hasattr(agent, "_pos"):
            agent._pos = dep.copy()
        if hasattr(agent, "_vel"):
            agent._vel = np.zeros(3, dtype=float)
        if hasattr(agent, "get_position") and hasattr(agent, "_parked_position"):
            agent._parked_position = dep.copy()
    setattr(agent, "_rtb_home_reached", True)
    agent.assigned_target = None
    agent.assigned_target_id = None
    agent.mission_waypoint = None


def mark_agent_rtb_home(agent, departure_points: Dict[str, np.ndarray]) -> None:
    """Sticky RTB arrival — exact birth pose, then stop flying."""
    park_agent_at_departure(agent, departure_points)


def agent_rtb_home_reached(agent) -> bool:
    return bool(getattr(agent, "_rtb_home_reached", False) or getattr(agent, "_rtb_parked", False))


def agent_rtb_parked(agent) -> bool:
    return bool(getattr(agent, "_rtb_parked", False))


def rtb_arrived_uids_from_env(env) -> set[str]:
    """Sticky RTB arrivals from search or track-strike orchestrators."""
    coord = getattr(env, "_cluster_coordinator", None)
    if coord is None:
        return set()
    out: set[str] = set()
    for attr in ("_search", "_track_strike", "_avoidance"):
        orch = getattr(coord, attr, None)
        raw = getattr(orch, "_rtb_arrived", None) if orch is not None else None
        if raw:
            out.update(str(uid) for uid in raw)
    return out


def apply_rtb(
    env,
    departure_points: Dict[str, np.ndarray],
    *,
    arrived_uids: Optional[set] = None,
) -> None:
    from envs.JSBSim.systems.command.task_assignment import AssignedTask

    sticky = {str(uid) for uid in (arrived_uids or set())}
    sticky |= rtb_arrived_uids_from_env(env)

    for uid in getattr(env, "ego_ids", []) or []:
        agent = env.agents.get(uid)
        if agent is None or not agent.is_alive:
            continue
        uid_s = str(uid)
        # RTB is independent per aircraft — ignore formation slots / gap targets.
        agent.assigned_target = None
        agent.assigned_target_id = None
        setattr(agent, "_search_sensor_boundary_hold", False)
        agent.command_tracking_mode = "direct"
        if uid_s in sticky or agent_rtb_home_reached(agent):
            mark_agent_rtb_home(agent, departure_points)
            agent.assigned_task = None
            agent.mission_waypoint = None
            continue
        agent.assigned_task = AssignedTask.RTB
        home = rtb_waypoint_for_agent(agent, departure_points, env=env)
        agent.mission_waypoint = home
        # Search rails lock wingmen to the leader's arc. Replace with a private
        # home leg so every aircraft actually flies back, not just the leader.
        arm_independent_rtb_rail(agent, home)


def _departure_for_agent(departure_points: Dict[str, np.ndarray], agent) -> Optional[np.ndarray]:
    dep = departure_points.get(str(agent.uid))
    if dep is None:
        dep = getattr(agent, "departure_point", None)
    return np.asarray(dep, dtype=float) if dep is not None else None


def _is_jet_fixed_wing(agent) -> bool:
    model = str(getattr(agent, "model", "")).lower()
    return model in {"f16", "f15", "f/a-18", "fa18", "su27", "su-27"} or "f16" in model


def _agent_horiz_speed_mps(agent) -> float:
    get_vel = getattr(agent, "get_velocity", None)
    if not callable(get_vel):
        return 0.0
    vel = np.asarray(get_vel(), dtype=float)
    if vel.size >= 2 and np.all(np.isfinite(vel[:2])):
        return float(np.linalg.norm(vel[:2]))
    return 0.0


def _heading_error_to_departure(agent) -> Optional[float]:
    try:
        yaw = float(agent.get_rpy()[2])
    except Exception:
        return None
    if not np.isfinite(yaw):
        return None
    target = _departure_heading_for_agent(agent)
    err = (target - yaw + np.pi) % (2.0 * np.pi) - np.pi
    return float(abs(err))


def agent_rtb_sticky_capture(
    env,
    departure_points: Dict[str, np.ndarray],
    agent,
    *,
    relaxed: bool = False,
    prolonged: bool = False,
) -> bool:
    """Tight approach gate — once true, caller snaps to exact birth pose and parks."""
    if agent_rtb_home_reached(agent):
        return True
    dep = _departure_for_agent(departure_points, agent)
    if dep is None:
        return False
    pos = np.asarray(agent.get_position(), dtype=float)
    if pos.size < 3 or not np.all(np.isfinite(pos)):
        return False
    horiz = float(np.linalg.norm(pos[:2] - dep[:2]))
    radius = _rtb_arrival_radius_m(env)
    if prolonged:
        radius = max(radius, radius * 1.6)
    elif relaxed:
        radius = max(radius, radius * 1.25)
    if horiz > radius:
        return False

    alt_err = abs(float(pos[2]) - float(dep[2]))
    alt_tol = _rtb_alt_tolerance_m(env)
    if prolonged:
        alt_tol = max(alt_tol, alt_tol * 1.5)
    if _rtb_require_altitude_match(env) and alt_err > alt_tol:
        return False
    if float(pos[2]) < _rtb_min_arrival_alt_m(env) and float(dep[2]) >= _rtb_min_arrival_alt_m(env):
        # Allow snap when birth itself is low (e.g. rotary ~800 m templates still ok).
        if float(dep[2]) < _rtb_min_arrival_alt_m(env) and alt_err <= alt_tol:
            pass
        elif not prolonged:
            return False

    # Close enough to snap even if still fast — park freezes instantly.
    if horiz <= min(280.0, radius):
        return True

    speed = _agent_horiz_speed_mps(agent)
    speed_cap = _rtb_arrival_max_speed_mps(env)
    if _is_jet_fixed_wing(agent):
        # Jets rarely get below ~90 m/s before overshoot; allow snap in the arrival bubble.
        speed_cap = max(speed_cap, 140.0 if prolonged else (125.0 if relaxed else 115.0))
    else:
        if relaxed:
            speed_cap += 15.0
        if prolonged:
            speed_cap += 25.0
    if speed > speed_cap:
        return False

    hdg_err = _heading_error_to_departure(agent)
    hdg_tol = _rtb_heading_tol_rad(env)
    if prolonged:
        hdg_tol = max(hdg_tol, float(np.deg2rad(60.0)))
    elif relaxed:
        hdg_tol = max(hdg_tol, float(np.deg2rad(45.0)))
    # Heading is optional for snap — position inside the bubble is enough.
    if hdg_err is not None and not prolonged and horiz > min(200.0, radius * 0.75):
        if hdg_err > hdg_tol:
            return False
    return True


def agent_rtb_arrived(
    env,
    departure_points: Dict[str, np.ndarray],
    agent,
    *,
    relaxed: bool = False,
    prolonged: bool = False,
) -> bool:
    """Live proximity check (sticky set is preferred for mission_complete)."""
    if agent_rtb_home_reached(agent):
        return True
    return agent_rtb_sticky_capture(
        env, departure_points, agent, relaxed=relaxed, prolonged=prolonged
    )


def rtb_progress(
    env,
    departure_points: Dict[str, np.ndarray],
    *,
    arrived_uids: Optional[set] = None,
    relaxed: bool = False,
    prolonged: bool = False,
) -> float:
    sticky = {str(uid) for uid in (arrived_uids or set())}
    alive = 0
    arrived = 0
    for uid in getattr(env, "ego_ids", []) or []:
        agent = env.agents.get(uid)
        if agent is None or not agent.is_alive:
            continue
        alive += 1
        uid_s = str(uid)
        if uid_s in sticky or agent_rtb_home_reached(agent):
            arrived += 1
            continue
        if agent_rtb_sticky_capture(
            env, departure_points, agent, relaxed=relaxed, prolonged=prolonged
        ):
            arrived += 1
    if alive <= 0:
        return 0.0
    return float(arrived) / float(alive)


def mission_complete(
    env,
    departure_points: Dict[str, np.ndarray],
    *,
    arrived_uids: Optional[set] = None,
    relaxed: bool = False,
    prolonged: bool = False,
) -> bool:
    """True when every alive ego has parked at **its own** birth pose."""
    sticky = {str(uid) for uid in (arrived_uids or set())}
    alive = 0
    arrived = 0
    for uid in getattr(env, "ego_ids", []) or []:
        agent = env.agents.get(uid)
        if agent is None or not agent.is_alive:
            continue
        alive += 1
        uid_s = str(uid)
        if uid_s in sticky or agent_rtb_home_reached(agent):
            arrived += 1
            continue
        if agent_rtb_arrived(
            env, departure_points, agent, relaxed=relaxed, prolonged=prolonged
        ):
            arrived += 1
    return alive > 0 and arrived == alive


def rtb_waypoint_for_agent(
    agent,
    departure_points: Optional[Dict[str, np.ndarray]] = None,
    *,
    env=None,
) -> np.ndarray:
    """Exact birth NEU target — altitude is the departure altitude, not cruise rewrite."""
    del env  # reserved
    pos = agent.get_position()
    dep = _departure_for_agent(departure_points, agent) if departure_points else None
    if dep is None:
        dep = getattr(agent, "departure_point", None)
    if dep is None:
        return np.array([float(pos[0]), float(pos[1]), max(float(pos[2]), 300.0)], dtype=float)
    dep = np.asarray(dep, dtype=float)
    return np.array([float(dep[0]), float(dep[1]), float(dep[2])], dtype=float)


def guide_agent_comm_loss_rtb(
    agent,
    departure_points: Optional[Dict[str, np.ndarray]] = None,
    *,
    env=None,
) -> None:
    """Steer a single inject_comm_loss aircraft home on its own rail, then park.

    Avoidance jets only ground-track when ``_force_polyline_track`` is set. Clearing
    that flag (to leave the fleet rail) left them drifting toward the old goal.
    Give them a private homebound rail instead, and freeze once they arrive.
    """
    from envs.JSBSim.systems.command.task_assignment import AssignedTask

    if agent is None or not getattr(agent, "is_alive", True):
        return

    dep_pts = departure_points or {}
    if agent_rtb_home_reached(agent) or agent_rtb_sticky_capture(env, dep_pts, agent):
        mark_agent_rtb_home(agent, dep_pts)
        agent.assigned_task = None
        agent._force_polyline_track = False
        agent._polyline_route = None
        agent._polyline_s = None
        agent._polyline_s_leader = None
        agent._polyline_formation_rel = None
        agent._avoidance_path_target = None
        agent._comm_loss_rtb_rail_locked = False
        return

    home = rtb_waypoint_for_agent(agent, dep_pts, env=env)
    pos = np.asarray(agent.get_position(), dtype=float)
    agent.assigned_task = AssignedTask.RTB
    agent.command_tracking_mode = "direct"
    agent.assigned_target = None
    agent.assigned_target_id = None
    agent.mission_waypoint = home.copy()
    agent._polyline_s_leader = None
    agent._polyline_formation_rel = None
    agent._avoidance_path_target = None
    agent._polyline_loop = False
    # Private rail: lock origin once so arc progress is not reset every tick.
    agent._force_polyline_track = True
    if not bool(getattr(agent, "_comm_loss_rtb_rail_locked", False)):
        agent._polyline_route = [pos.copy(), home.copy()]
        agent._polyline_s = 0.0
        agent._comm_loss_rtb_rail_locked = True
    else:
        route = list(getattr(agent, "_polyline_route", None) or [])
        if len(route) >= 2:
            route[-1] = home.copy()
            agent._polyline_route = route
        else:
            agent._polyline_route = [pos.copy(), home.copy()]
            agent._polyline_s = 0.0
