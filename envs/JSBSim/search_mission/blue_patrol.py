"""Blue target patrol — keep maneuvering targets inside the search area with mission guidance."""

from __future__ import annotations

from typing import Any, Dict, List, Mapping, Optional

import numpy as np

from ..systems.command.task_assignment import AssignedTask

BLUE_PATROL_ALT_M = 800.0
BLUE_PATROL_ALT_MIN_M = 450.0
BLUE_PATROL_ALT_MAX_M = 1200.0
BLUE_PATROL_ALT_TIGHT_M = 150.0

# 蓝方巡逻分布：每个目标在搜索区域内分到一个小巡逻格，避免整支蓝方
# 挤在区域中心（12 架时会缩成 2~3 km 的一团）。
BLUE_PATROL_SPREAD_MARGIN_RATIO = 0.18
BLUE_PATROL_LOCAL_HALF_RATIO = 0.24


def _blue_hold_alt_m(agent) -> float:
    hold = getattr(agent, "_patrol_cruise_alt_m", None)
    if hold is not None and np.isfinite(hold) and float(hold) >= BLUE_PATROL_ALT_MIN_M:
        return float(hold)
    hold = getattr(agent, "_hold_alt_m", None)
    if hold is not None and np.isfinite(hold) and float(hold) >= BLUE_PATROL_ALT_MIN_M:
        return float(hold)
    pos = np.asarray(agent.get_position(), dtype=float)
    if pos.size >= 3 and np.isfinite(pos[2]):
        return float(np.clip(pos[2], BLUE_PATROL_ALT_MIN_M, BLUE_PATROL_ALT_MAX_M))
    return BLUE_PATROL_ALT_M


def blue_fixed_wing_action(env, agent, *, allow_maneuver: bool = True):
    """Patrol-band altitude + waypoint track for blue fixed-wing targets."""
    from .jet_patrol_control import compute_jet_patrol_action, jet_emergency_climb_action

    from .red_actuator import _ground_recovery_action

    recovery = _ground_recovery_action(agent)
    if recovery is not None:
        return recovery

    ensure_blue_rtb_altitude(env, agent)
    pos = np.asarray(agent.get_position(), dtype=float)
    alt_m = float(pos[2]) if pos.size >= 3 else BLUE_PATROL_ALT_M
    if alt_m < BLUE_PATROL_ALT_MIN_M:
        return jet_emergency_climb_action(agent, min_alt_m=BLUE_PATROL_ALT_M)
    if alt_m > BLUE_PATROL_ALT_MAX_M:
        from .red_actuator import _level_hold_action

        hold = _level_hold_action(agent)
        if hold is not None:
            return hold

    wp = getattr(agent, "mission_waypoint", None)
    if wp is None and allow_maneuver:
        return None
    if wp is None and not allow_maneuver:
        from .red_actuator import _level_hold_action

        hold = _level_hold_action(agent)
        if hold is not None:
            return hold
        return None
    if wp is not None:
        advance_blue_patrol_waypoint(env, agent)
        wp = getattr(agent, "mission_waypoint", None)
        if wp is not None:
            return compute_jet_patrol_action(agent, np.asarray(wp, dtype=float), env=env)

    from .red_actuator import _level_hold_action

    hold = _level_hold_action(agent)
    return hold


def ensure_blue_rtb_altitude(env, agent) -> None:
    """Keep blue jets in the search patrol band during red RTB."""
    pos = np.asarray(agent.get_position(), dtype=float)
    alt_m = float(pos[2]) if pos.size >= 3 and np.isfinite(pos[2]) else BLUE_PATROL_ALT_M
    if alt_m < BLUE_PATROL_ALT_MIN_M:
        hold = BLUE_PATROL_ALT_M
    elif alt_m > BLUE_PATROL_ALT_MAX_M:
        hold = BLUE_PATROL_ALT_MAX_M
    elif abs(alt_m - BLUE_PATROL_ALT_M) > BLUE_PATROL_ALT_TIGHT_M:
        hold = BLUE_PATROL_ALT_M
    else:
        hold = _blue_hold_alt_m(agent)
    agent._patrol_cruise_alt_m = hold
    agent._hold_alt_m = hold
    wp = getattr(agent, "mission_waypoint", None)
    if wp is not None:
        arr = np.asarray(wp, dtype=float).copy()
        if arr.size >= 3:
            arr[2] = hold
            agent.mission_waypoint = arr
    if getattr(agent, "assigned_task", None) is None:
        agent.assigned_task = AssignedTask.PATROL


def _ref_center(env) -> tuple[float, float, float]:
    bfc = getattr(getattr(env, "config", None), "battle_field_center", None) or [120.0, 60.0, 0.0]
    return float(bfc[0]), float(bfc[1]), float(bfc[2])


def _lla_to_neu(env, lon: float, lat: float, alt_m: float) -> np.ndarray:
    from ..utils.utils import LLA2NEU

    lon0, lat0, alt0 = _ref_center(env)
    return np.asarray(LLA2NEU(lon, lat, alt_m, lon0, lat0, alt0), dtype=float)


def _search_bbox(mission_geometry: Mapping[str, Any]) -> Optional[Dict[str, float]]:
    search = mission_geometry.get("search_area")
    if not isinstance(search, dict):
        return None
    try:
        from clustercontrol.clustercontrol.search_coverage import search_area_to_bbox
    except ImportError:
        center = search.get("center") or [120.0, 60.05]
        width_km = float(search.get("width_km", 10.0))
        height_km = float(search.get("height_km", 10.0))
        lon, lat = float(center[0]), float(center[1])
        lat_delta = height_km / 2.0 / 111.0
        lon_delta = width_km / 2.0 / (111.0 * max(abs(np.cos(np.radians(lat))), 0.2))
        return {
            "min_lon": lon - lon_delta,
            "max_lon": lon + lon_delta,
            "min_lat": lat - lat_delta,
            "max_lat": lat + lat_delta,
        }
    return search_area_to_bbox(dict(search))


def _blue_enm_ids(env) -> List[str]:
    return [str(uid) for uid in (getattr(env, "enm_ids", []) or []) if uid in env.agents]


def _blue_slot_index(env, agent) -> int:
    """Stable per-agent index inside the blue roster (0 when unknown)."""
    if agent is None:
        return 0
    uid = str(getattr(agent, "uid", "") or "")
    enm_ids = _blue_enm_ids(env)
    try:
        return enm_ids.index(uid)
    except ValueError:
        return 0


def _grid_shape(count: int) -> tuple[int, int]:
    if count <= 1:
        return 1, 1
    cols = int(np.ceil(np.sqrt(float(count))))
    rows = int(np.ceil(float(count) / float(cols)))
    return cols, rows


def _blue_patrol_anchors(
    bbox: Mapping[str, float],
    *,
    index: int,
    count: int,
    margin_ratio: float,
    local_half_ratio: float,
) -> List[tuple[float, float]]:
    """One small patrol square per blue target, spread over the search area.

    Every target gets its own cell of a ``cols x rows`` lattice; the four
    anchors are the corners of a square inside that cell.  This keeps a
    multi-ship blue fleet from collapsing into a single knot at the centre.
    """
    min_lon = float(bbox["min_lon"])
    max_lon = float(bbox["max_lon"])
    min_lat = float(bbox["min_lat"])
    max_lat = float(bbox["max_lat"])
    lon_span = max(max_lon - min_lon, 1e-6)
    lat_span = max(max_lat - min_lat, 1e-6)
    count = max(1, int(count))
    cols, rows = _grid_shape(count)
    margin = float(np.clip(margin_ratio, 0.0, 0.42))
    usable_lon = lon_span * (1.0 - 2.0 * margin)
    usable_lat = lat_span * (1.0 - 2.0 * margin)
    cell_lon = usable_lon / cols
    cell_lat = usable_lat / rows
    slot = int(index) % max(1, cols * rows)
    col = slot % cols
    row = (slot // cols) % rows
    base_lon = min_lon + margin * lon_span + (col + 0.5) * cell_lon
    base_lat = min_lat + margin * lat_span + (row + 0.5) * cell_lat
    half_lon = cell_lon * float(np.clip(local_half_ratio, 0.0, 0.5))
    half_lat = cell_lat * float(np.clip(local_half_ratio, 0.0, 0.5))
    return [
        (base_lon - half_lon, base_lat + half_lat),
        (base_lon + half_lon, base_lat + half_lat),
        (base_lon + half_lon, base_lat - half_lat),
        (base_lon - half_lon, base_lat - half_lat),
    ]


def blue_patrol_waypoints_neu(env, *, agent=None) -> List[np.ndarray]:
    """Per-target patrol squares inside mission search_area at patrol altitude."""
    mg = getattr(getattr(env, "config", None), "mission_geometry", None)
    bbox = _search_bbox(mg) if isinstance(mg, dict) else None
    # Avoidance has no search_area; it still needs a bounded blue patrol.
    if bbox is None:
        raw = getattr(getattr(env, "config", None), "operational_bbox", None)
        if isinstance(raw, dict):
            try:
                bbox = {
                    "min_lon": float(raw["min_lon"]), "max_lon": float(raw["max_lon"]),
                    "min_lat": float(raw["min_lat"]), "max_lat": float(raw["max_lat"]),
                }
            except (KeyError, TypeError, ValueError):
                bbox = None
    if not bbox:
        return []
    if agent is not None:
        alt_m = _blue_hold_alt_m(agent)
    else:
        alt_m = BLUE_PATROL_ALT_M
        for uid in getattr(env, "enm_ids", []) or []:
            cand = env.agents.get(uid)
            if cand is None or not getattr(cand, "is_alive", True):
                continue
            alt_m = _blue_hold_alt_m(cand)
            break
    patrol_cfg = {}
    if isinstance(mg, dict) and isinstance(mg.get("blue_patrol"), dict):
        patrol_cfg = mg["blue_patrol"]
    margin_ratio = float(
        patrol_cfg.get("spread_margin_ratio", BLUE_PATROL_SPREAD_MARGIN_RATIO)
    )
    local_half_ratio = float(
        patrol_cfg.get("local_half_ratio", BLUE_PATROL_LOCAL_HALF_RATIO)
    )
    anchors = _blue_patrol_anchors(
        bbox,
        index=_blue_slot_index(env, agent),
        count=len(_blue_enm_ids(env)),
        margin_ratio=margin_ratio,
        local_half_ratio=local_half_ratio,
    )
    return [_lla_to_neu(env, lon, lat, alt_m) for lon, lat in anchors]


def assign_blue_patrol_waypoints(env) -> None:
    """Give blue agents PATROL + mission_waypoint so mission_guidance holds altitude."""
    waypoints = blue_patrol_waypoints_neu(env)
    if not waypoints:
        return
    enm_ids = list(getattr(env, "enm_ids", []) or [])
    for index, uid in enumerate(enm_ids):
        agent = env.agents.get(uid)
        if agent is None or not getattr(agent, "is_alive", True):
            continue
        agent.assigned_task = AssignedTask.PATROL
        pos_alt = float(agent.get_position()[2])
        if (
            BLUE_PATROL_ALT_MIN_M <= pos_alt <= BLUE_PATROL_ALT_MAX_M
            and abs(pos_alt - BLUE_PATROL_ALT_M) <= BLUE_PATROL_ALT_TIGHT_M
        ):
            hold = pos_alt
        else:
            hold = BLUE_PATROL_ALT_M
        agent._patrol_cruise_alt_m = hold
        agent._hold_alt_m = hold
        waypoints = blue_patrol_waypoints_neu(env, agent=agent)
        if not waypoints:
            continue
        # Each target owns its own patrol square, so start on its first anchor.
        agent.mission_waypoint = np.asarray(waypoints[0], dtype=float)
        agent.mission_waypoint[2] = hold


def advance_blue_patrol_waypoint(env, agent, *, arrival_m: float = 900.0) -> None:
    """Cycle blue agents through search-area waypoints when close enough."""
    waypoints = blue_patrol_waypoints_neu(env, agent=agent)
    if len(waypoints) < 2:
        return
    wp = np.asarray(getattr(agent, "mission_waypoint", None), dtype=float)
    if wp.size < 3:
        return
    pos = np.asarray(agent.get_position(), dtype=float)
    if float(np.linalg.norm(pos[:2] - wp[:2])) > arrival_m:
        return
    best_idx = 0
    best_dist = float("inf")
    for idx, candidate in enumerate(waypoints):
        dist = float(np.linalg.norm(pos[:2] - np.asarray(candidate, dtype=float)[:2]))
        if dist < best_dist:
            best_dist = dist
            best_idx = idx
    next_idx = (best_idx + 1) % len(waypoints)
    wp_next = np.asarray(waypoints[next_idx], dtype=float).copy()
    hold = _blue_hold_alt_m(agent)
    wp_next[2] = hold
    agent.mission_waypoint = wp_next
    agent._patrol_cruise_alt_m = hold
    agent._hold_alt_m = hold
