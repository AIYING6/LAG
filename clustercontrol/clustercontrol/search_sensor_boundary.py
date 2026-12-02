"""Keep search patrol waypoints inside the area given forward sensor reach."""

from __future__ import annotations

import math
from typing import Any, Mapping, Optional, Tuple

import numpy as np

from .patrol_geometry import _radar_params_for_agent
from .search_coverage import search_area_to_bbox

_EARTH_RADIUS_M = 6371000.0


def _bearing_deg(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    d_lon = math.radians(lon2 - lon1)
    y = math.sin(d_lon) * math.cos(phi2)
    x = math.cos(phi1) * math.sin(phi2) - math.sin(phi1) * math.cos(phi2) * math.cos(d_lon)
    return (math.degrees(math.atan2(y, x)) + 360.0) % 360.0


def _destination_point(lat: float, lon: float, bearing_deg: float, distance_m: float) -> Tuple[float, float]:
    if distance_m <= 0.0:
        return float(lat), float(lon)
    brng = math.radians(bearing_deg)
    lat1 = math.radians(lat)
    lon1 = math.radians(lon)
    angular = distance_m / _EARTH_RADIUS_M
    lat2 = math.asin(
        math.sin(lat1) * math.cos(angular) + math.cos(lat1) * math.sin(angular) * math.cos(brng)
    )
    lon2 = lon1 + math.atan2(
        math.sin(brng) * math.sin(angular) * math.cos(lat1),
        math.cos(angular) - math.sin(lat1) * math.sin(lat2),
    )
    return math.degrees(lat2), math.degrees(lon2)


def _lon_scale_m(lat: float) -> float:
    return 111320.0 * max(math.cos(math.radians(lat)), 0.2)


def _tip_clearance_m(tlat: float, tlon: float, bbox: Mapping[str, float]) -> float:
    min_lat = float(bbox["min_lat"])
    max_lat = float(bbox["max_lat"])
    min_lon = float(bbox["min_lon"])
    max_lon = float(bbox["max_lon"])
    lat_scale = 111320.0
    lon_scale = _lon_scale_m(tlat)
    return min(
        (tlat - min_lat) * lat_scale,
        (max_lat - tlat) * lat_scale,
        (tlon - min_lon) * lon_scale,
        (max_lon - tlon) * lon_scale,
    )


def sensor_sector_clearance_m(
    lat: float,
    lon: float,
    heading_deg: float,
    range_m: float,
    fov_deg: float,
    bbox: Mapping[str, float],
) -> float:
    """Minimum meters from any sector beam tip to the nearest search_area edge."""
    half = max(2.5, float(fov_deg) / 2.0)
    bearings = (heading_deg, heading_deg - half, heading_deg + half)
    worst = float("inf")
    for brg in bearings:
        tlat, tlon = _destination_point(lat, lon, brg % 360.0, range_m)
        worst = min(worst, _tip_clearance_m(tlat, tlon, bbox))
    return float(worst)


def sensor_sector_inside_bbox(
    lat: float,
    lon: float,
    heading_deg: float,
    range_m: float,
    fov_deg: float,
    bbox: Mapping[str, float],
) -> bool:
    """True when boresight and FOV edge beams at ``range_m`` stay inside ``bbox``."""
    return sensor_sector_clearance_m(lat, lon, heading_deg, range_m, fov_deg, bbox) >= 0.0


def clamp_latlon_for_sensor_bbox(
    lat: float,
    lon: float,
    heading_deg: float,
    range_m: float,
    fov_deg: float,
    bbox: Mapping[str, float],
    *,
    margin_m: float = 0.0,
    max_iters: int = 48,
    step_m: float = 200.0,
) -> Tuple[float, float]:
    """Pull a lat/lon inward until the sensor sector fits inside ``bbox`` with optional margin."""
    target_clearance = max(0.0, float(margin_m))
    clat, clon = float(lat), float(lon)
    if sensor_sector_clearance_m(clat, clon, heading_deg, range_m, fov_deg, bbox) >= target_clearance:
        return clat, clon
    center_lat = (float(bbox["min_lat"]) + float(bbox["max_lat"])) / 2.0
    center_lon = (float(bbox["min_lon"]) + float(bbox["max_lon"])) / 2.0
    for _ in range(max_iters):
        if sensor_sector_clearance_m(clat, clon, heading_deg, range_m, fov_deg, bbox) >= target_clearance:
            return clat, clon
        pull = _bearing_deg(clat, clon, center_lat, center_lon)
        clat, clon = _destination_point(clat, clon, pull, step_m)
    return clat, clon


def _sensor_params_for_agent(agent, env, mission_geometry: Mapping[str, Any]) -> Tuple[float, float]:
    cov = mission_geometry.get("coverage") or {}
    range_m, fov_deg = _radar_params_for_agent(agent, env, cov)
    cap = cov.get("coverage_max_range_m")
    if cap is not None:
        range_m = min(range_m, float(cap))
    return float(range_m), float(fov_deg)


def _boundary_margin_m(mission_geometry: Mapping[str, Any]) -> float:
    patrol = mission_geometry.get("patrol") or {}
    return float(patrol.get("route_sensor_margin_m", 150.0))


def agent_boresight_heading_deg(agent) -> float:
    """Actual aircraft nose heading — matches coverage paint and radar overlay."""
    get_rpy = getattr(agent, "get_rpy", None)
    if not callable(get_rpy):
        return 0.0
    _roll, _pitch, yaw = get_rpy()
    if not math.isfinite(float(yaw)):
        return 0.0
    return (math.degrees(float(yaw)) + 360.0) % 360.0


def _search_context(env, agent):
    config = getattr(env, "config", None)
    mg = getattr(config, "mission_geometry", None)
    if not isinstance(mg, dict):
        return None
    search = mg.get("search_area")
    if not isinstance(search, dict):
        return None
    range_m, fov_deg = _sensor_params_for_agent(agent, env, mg)
    bbox = search_area_to_bbox(dict(search))
    bfc = getattr(config, "battle_field_center", None) or [120.0, 60.0, 0.0]
    lon0 = float(bfc[0])
    lat0 = float(bfc[1])
    alt0 = float(bfc[2] if isinstance(bfc, (list, tuple)) and len(bfc) > 2 else 0.0)
    return {
        "mission_geometry": mg,
        "bbox": bbox,
        "range_m": range_m,
        "fov_deg": fov_deg,
        "margin_m": _boundary_margin_m(mg),
        "lon0": lon0,
        "lat0": lat0,
        "alt0": alt0,
    }


def _agent_geodetic_latlon(agent, ctx: Mapping[str, Any]) -> Optional[Tuple[float, float, float]]:
    get_geo = getattr(agent, "get_geodetic", None)
    if callable(get_geo):
        lon, lat, alt = get_geo()
        if math.isfinite(float(lon)) and math.isfinite(float(lat)):
            return float(lat), float(lon), float(alt)
    from envs.JSBSim.utils.utils import NEU2LLA

    pos = np.asarray(agent.get_position(), dtype=float)
    if pos.size < 3:
        return None
    lon, lat, alt = NEU2LLA(
        float(pos[0]), float(pos[1]), float(pos[2]), ctx["lon0"], ctx["lat0"], ctx["alt0"]
    )
    return float(lat), float(lon), float(alt)


def agent_sensor_clearance_m(env, agent) -> Optional[float]:
    ctx = _search_context(env, agent)
    if ctx is None:
        return None
    geo = _agent_geodetic_latlon(agent, ctx)
    if geo is None:
        return None
    pos_lat, pos_lon, _ = geo
    boresight = agent_boresight_heading_deg(agent)
    return sensor_sector_clearance_m(
        pos_lat, pos_lon, boresight, ctx["range_m"], ctx["fov_deg"], ctx["bbox"]
    )


def agent_sensor_sector_outside_search_area(env, agent) -> bool:
    clearance = agent_sensor_clearance_m(env, agent)
    return clearance is not None and clearance < 0.0


def needs_search_sensor_boundary_brake(env, agent) -> bool:
    """Brake before the radar outer edge reaches the search_area boundary."""
    if str(getattr(env, "_cluster_phase", "")).lower() in ("rtb", "complete"):
        return False
    clearance = agent_sensor_clearance_m(env, agent)
    if clearance is not None and clearance < -50_000.0:
        # Broken geo (search box far from aircraft) — do not sticky-brake forever.
        setattr(agent, "_search_sensor_boundary_hold", False)
        return False
    if getattr(agent, "_search_sensor_boundary_hold", False):
        return True
    ctx = _search_context(env, agent)
    if ctx is None:
        return False
    if clearance is None:
        return False
    return clearance < float(ctx["margin_m"])


def clamp_waypoint_neu_for_search(env, agent, waypoint_neu: np.ndarray) -> np.ndarray:
    """Clamp patrol *route* waypoint so sensor FOV at the destination stays inside.

    Never replace the route waypoint with a current-position “hold” point — that
    abandons the planned polyline and produces center-seeking curves (乱飞).
    Boundary brake still uses ``_search_sensor_boundary_hold`` for throttle only.
    """
    ctx = _search_context(env, agent)
    if ctx is None:
        return np.asarray(waypoint_neu, dtype=float)

    from envs.JSBSim.utils.utils import LLA2NEU, NEU2LLA

    lon0, lat0, alt0 = ctx["lon0"], ctx["lat0"], ctx["alt0"]
    range_m, fov_deg, bbox, margin_m = ctx["range_m"], ctx["fov_deg"], ctx["bbox"], ctx["margin_m"]

    geo = _agent_geodetic_latlon(agent, ctx)
    wp = np.asarray(waypoint_neu, dtype=float)
    if geo is None or wp.size < 3:
        return wp
    pos_lat, pos_lon, _pos_alt = geo
    wp_lon, wp_lat, wp_alt = NEU2LLA(float(wp[0]), float(wp[1]), float(wp[2]), lon0, lat0, alt0)
    track = _bearing_deg(pos_lat, pos_lon, wp_lat, wp_lon)

    clearance = sensor_sector_clearance_m(
        pos_lat,
        pos_lon,
        agent_boresight_heading_deg(agent),
        range_m,
        fov_deg,
        bbox,
    )
    # Geo mismatch (search box vs aircraft continents apart) → do not hijack the route.
    if clearance is not None and clearance < -50_000.0:
        setattr(agent, "_search_sensor_boundary_hold", False)
        setattr(agent, "_search_sensor_clearance_m", clearance)
        return wp

    hold_active = clearance is not None and clearance < float(margin_m)
    setattr(agent, "_search_sensor_boundary_hold", bool(hold_active))
    setattr(agent, "_search_sensor_clearance_m", clearance)

    safe_wp_lat, safe_wp_lon = clamp_latlon_for_sensor_bbox(
        wp_lat, wp_lon, track, range_m, fov_deg, bbox, margin_m=margin_m
    )

    if abs(safe_wp_lat - wp_lat) < 1e-10 and abs(safe_wp_lon - wp_lon) < 1e-10:
        return wp

    neu = LLA2NEU(safe_wp_lon, safe_wp_lat, float(wp_alt), lon0, lat0, alt0)
    return np.asarray(neu, dtype=float)


def apply_search_sensor_boundary_to_ego(env) -> None:
    """Runtime guard — clamp every red ego mission_waypoint each step."""
    from envs.JSBSim.systems.command.task_assignment import AssignedTask

    for uid in getattr(env, "ego_ids", []) or []:
        agent = env.agents.get(uid)
        if agent is None or not getattr(agent, "is_alive", True):
            continue
        if getattr(agent, "assigned_task", None) != AssignedTask.PATROL:
            agent._search_sensor_boundary_hold = False
            continue
        # Gap mop-up must fly to the true uncovered cell (often near the edge).
        if getattr(agent, "_gap_mop_rail_active", False):
            agent._search_sensor_boundary_hold = False
            continue
        wp = getattr(agent, "mission_waypoint", None)
        if wp is None:
            continue
        clamped = clamp_waypoint_neu_for_search(env, agent, np.asarray(wp, dtype=float))
        agent.mission_waypoint = clamped
