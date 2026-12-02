"""Patrol row spacing from radar swath and NEU route export for visualization."""

from __future__ import annotations

import math
from typing import Any, Dict, List, Mapping, Optional, Tuple

from .region_partition import bbox_height_km, bbox_width_km
from .search_coverage import search_area_to_bbox

_DEFAULT_RANGE_M = 3000.0
_DEFAULT_FOV_DEG = 75.0


def compute_swath_width_km(
    range_m: float,
    azimuth_fov_deg: float,
    *,
    overlap_ratio: float = 0.1,
) -> float:
    """Effective lawnmower row spacing from sensor swath width."""
    half = math.radians(max(5.0, float(azimuth_fov_deg))) / 2.0
    swath_m = 2.0 * max(0.0, float(range_m)) * math.sin(half)
    overlap = max(0.0, min(0.45, float(overlap_ratio)))
    return max(0.05, (swath_m / 1000.0) * (1.0 - overlap))


def _radar_params_for_agent(agent, env, cov_cfg: Mapping[str, Any]) -> Tuple[float, float]:
    cap = cov_cfg.get("coverage_max_range_m")
    cap_m = float(cap) if cap is not None else None
    fallback_range = float(cov_cfg.get("rotary_scan_range_m", _DEFAULT_RANGE_M))
    fallback_fov = float(cov_cfg.get("azimuth_fov_deg", _DEFAULT_FOV_DEG))
    if cap_m is not None:
        fallback_range = min(fallback_range, cap_m)
    if agent is None or env is None or not hasattr(env, "system_configs"):
        return fallback_range, fallback_fov
    try:
        from .search_coverage import SearchCoverageTracker, _coverage_sensor_params

        tracker = SearchCoverageTracker()
        tracker._coverage_max_range_m = cap_m
        tracker._azimuth_fov_deg = fallback_fov
        range_m, fov = _coverage_sensor_params(agent, tracker, env)
        return float(range_m), float(fov)
    except Exception:
        return fallback_range, fallback_fov


def _patrol_planning_range_m(cov_cfg: Mapping[str, Any]) -> float:
    """Default search route inset range when no live agent sample is available."""
    cap = cov_cfg.get("coverage_max_range_m")
    if cap is not None:
        return float(cap)
    return float(cov_cfg.get("rotary_scan_range_m", _DEFAULT_RANGE_M))


def _patrol_boundary_inset_for_agent(
    agent,
    *,
    cov_cfg: Mapping[str, Any],
    margin_m: float,
    arrival_m: float,
    overshoot_m: float,
    env=None,
) -> Tuple[float, float, Dict[str, Any]]:
    if agent is not None:
        range_m, fov_deg = _radar_params_for_agent(agent, env, cov_cfg)
    else:
        range_m = _patrol_planning_range_m(cov_cfg)
        fov_deg = float(cov_cfg.get("azimuth_fov_deg", _DEFAULT_FOV_DEG))
    cap = cov_cfg.get("coverage_max_range_m")
    if cap is not None:
        range_m = min(range_m, float(cap))

    is_rotary = False
    if agent is not None:
        try:
            from envs.JSBSim.systems.command.tracking_modes import agent_is_rotary_wing

            is_rotary = agent_is_rotary_wing(agent)
        except Exception:
            is_rotary = False

    # Planning inset = sensor reach + small margin only.
    # Arrival / overshoot used to be added here (~+1.6 km) and, together with
    # a 3 km radar, crushed typical 10 km search boxes into a ~500 m corridor
    # so the three route algorithms became visually identical.  Capture radius
    # and soft-guidance overshoot are handled at the flight layer, not by
    # shrinking the planned pattern.
    radial = range_m + margin_m
    lat_inset = lon_inset = radial

    return lat_inset, lon_inset, {
        "range_m": range_m,
        "azimuth_fov_deg": fov_deg,
        "arrival_radius_m": arrival_m,
        "route_sensor_margin_m": margin_m,
        "route_guidance_overshoot_m": overshoot_m,
        "rotary_omni": is_rotary,
        "planning_inset_excludes_arrival": True,
    }


def resolve_patrol_boundary_inset_m(
    mission_geometry: Mapping[str, Any],
    env=None,
    sample_agent=None,
) -> Tuple[float, float, Dict[str, Any]]:
    """Return lat/lon inset (m) so the sensor outer edge stays inside the search area.

    Lawnmower inter-row legs run N-S along E/W edges with boresight toward the boundary,
    so both axes use full ``range_m + arrival + margin``. Mixed fleets use the max inset.
    """
    cov_cfg = mission_geometry.get("coverage") or {}
    patrol_cfg = mission_geometry.get("patrol") or {}
    margin_m = float(patrol_cfg.get("route_sensor_margin_m", 150.0))
    arrival_m = float(patrol_cfg.get("arrival_radius_m", 1200.0))
    overshoot_m = float(patrol_cfg.get("route_guidance_overshoot_m", 400.0))

    agents: List[Any] = []
    if sample_agent is not None:
        agents = [sample_agent]
    elif env is not None:
        for uid in getattr(env, "ego_ids", []) or []:
            agent = env.agents.get(uid)
            if agent is not None and getattr(agent, "is_alive", True):
                agents.append(agent)
    if not agents:
        agents = [None]

    lat_inset = 0.0
    lon_inset = 0.0
    meta: Dict[str, Any] = {}
    for agent in agents:
        lat_i, lon_i, agent_meta = _patrol_boundary_inset_for_agent(
            agent,
            cov_cfg=cov_cfg,
            margin_m=margin_m,
            arrival_m=arrival_m,
            overshoot_m=overshoot_m,
            env=env,
        )
        lat_inset = max(lat_inset, lat_i)
        lon_inset = max(lon_inset, lon_i)
        meta = agent_meta

    meta["lat_inset_m"] = lat_inset
    meta["lon_inset_m"] = lon_inset
    return lat_inset, lon_inset, meta


def resolve_patrol_row_spacing_km(
    env,
    mission_geometry: Mapping[str, Any],
    *,
    sample_agent=None,
) -> Tuple[float, Dict[str, Any]]:
    """Resolve row spacing; auto-compute from radar FOV unless explicitly set."""
    patrol_cfg = mission_geometry.get("patrol") or {}
    cov_cfg = mission_geometry.get("coverage") or {}
    explicit = patrol_cfg.get("row_spacing_km")
    if explicit is not None:
        spacing = max(0.05, float(explicit))
        return spacing, {"source": "explicit", "row_spacing_km": spacing}

    if sample_agent is None:
        for uid in getattr(env, "ego_ids", []) or []:
            sample_agent = env.agents.get(uid)
            if sample_agent is not None:
                break

    overlap = float(patrol_cfg.get("row_overlap_ratio", 0.12))
    range_m, fov_deg = _radar_params_for_agent(sample_agent, env, cov_cfg)
    spacing = compute_swath_width_km(range_m, fov_deg, overlap_ratio=overlap)
    return spacing, {
        "source": "fov_auto",
        "row_spacing_km": spacing,
        "range_m": range_m,
        "azimuth_fov_deg": fov_deg,
        "row_overlap_ratio": overlap,
    }


def compute_num_legs_for_search_area(
    search_area: Mapping[str, Any],
    row_spacing_km: float,
    *,
    strip_axis: str = "lat",
    min_legs: int = 2,
    max_legs: int = 64,
) -> int:
    """Number of lawnmower legs to cover sub-region at given row spacing."""
    bbox = search_area_to_bbox(dict(search_area))
    span_km = bbox_height_km(bbox) if strip_axis == "lat" else bbox_width_km(bbox)
    spacing = max(0.05, float(row_spacing_km))
    legs = int(math.ceil(span_km / spacing))
    return max(min_legs, min(max_legs, legs))


def patrol_routes_to_latlon(
    env,
    routes: Mapping[str, List[List[float]]],
    *,
    ego_only: bool = True,
) -> Dict[str, List[Dict[str, float]]]:
    """Convert NEU patrol routes to lat/lon for Web visualization."""
    from envs.JSBSim.utils.utils import NEU2LLA

    bfc = getattr(getattr(env, "config", None), "battle_field_center", None) or [120.0, 60.0, 0.0]
    lon0, lat0, alt0 = float(bfc[0]), float(bfc[1]), float(bfc[2] if len(bfc) > 2 else 0.0)
    ego_ids = set(getattr(env, "ego_ids", []) or [])

    out: Dict[str, List[Dict[str, float]]] = {}
    for key, points in routes.items():
        if ego_only and key not in ego_ids:
            continue
        if not isinstance(points, list) or not points:
            continue
        path: List[Dict[str, float]] = []
        for pt in points:
            if not pt or len(pt) < 3:
                continue
            lon, lat, _alt = NEU2LLA(float(pt[0]), float(pt[1]), float(pt[2]), lon0, lat0, alt0)
            path.append({"lat": float(lat), "lon": float(lon)})
        if path:
            out[str(key)] = path
    return out
