"""Patrol route generation and leader waypoint guidance for search preset."""

from __future__ import annotations

import math
from typing import Any, Dict, List, Mapping, Optional, Tuple

import numpy as np

from .patrol_geometry import (
    compute_num_legs_for_search_area,
    patrol_routes_to_latlon,
    resolve_patrol_row_spacing_km,
)
from .region_partition import partition_agents_over_search_area
from .search_coverage import patrol_route_bbox, search_area_to_bbox
from .search_sensor_boundary import clamp_waypoint_neu_for_search

try:
    from envs.JSBSim.systems.command.tracking_modes import agent_is_rotary_wing, enable_rotary_steady_flight
except ImportError:
    def agent_is_rotary_wing(agent) -> bool:  # type: ignore[no-redef]
        model = str(getattr(agent, "model", "") or "").lower()
        return model in ("ah1s", "uh60", "bell206")

    def enable_rotary_steady_flight(agent) -> None:  # type: ignore[no-redef]
        return

SEARCH_ROUTE_MODES = ("lawnmower", "parallel", "expanding_square")
SEARCH_PARTITION_MODES = ("full", "strip", "offset")
DEFAULT_SEARCH_ROUTE_MODE = "lawnmower"
DEFAULT_PARTITION_MODE = "full"


def normalize_search_route_mode(mode: Optional[str]) -> str:
    key = str(mode or DEFAULT_SEARCH_ROUTE_MODE).strip().lower().replace("-", "_")
    if key in SEARCH_ROUTE_MODES:
        return key
    return DEFAULT_SEARCH_ROUTE_MODE


def normalize_partition_mode(mode: Optional[str]) -> str:
    key = str(mode or DEFAULT_PARTITION_MODE).strip().lower().replace("-", "_")
    if key in SEARCH_PARTITION_MODES:
        return key
    return DEFAULT_PARTITION_MODE


def independent_patrol_lanes_enabled(env_or_cfg: Any = None) -> bool:
    """Deprecated hook — homogeneous formations always keep slots.

    Kept so CommandExecutor / red_actuator imports stay stable.
    """
    return False


def _collect_patrol_ego_ids(env) -> List[str]:
    return [str(uid) for uid in (getattr(env, "ego_ids", []) or []) if uid in env.agents]


def _collect_strip_route_owners(env) -> List[str]:
    """Homogeneous wingmen follow slots — only leaders/free/mixed own strip polylines."""
    from envs.JSBSim.systems.formation import FormationRole

    owners: List[str] = []
    for uid in _collect_patrol_ego_ids(env):
        agent = env.agents.get(uid)
        if agent is None:
            continue
        formation = getattr(agent, "formation", None)
        if formation_is_mixed_airframe(formation):
            owners.append(uid)
            continue
        role = getattr(agent, "formation_role", FormationRole.FREE)
        if role == FormationRole.WINGMAN or (
            hasattr(role, "is_leader") and not role.is_leader and role != FormationRole.FREE
        ):
            continue
        owners.append(uid)
    return owners or _collect_patrol_ego_ids(env)


def _ref_center(env) -> Tuple[float, float, float]:
    bfc = getattr(getattr(env, "config", None), "battle_field_center", None) or [120.0, 60.0, 0.0]
    return float(bfc[0]), float(bfc[1]), float(bfc[2])


def _lla_to_neu(env, lon: float, lat: float, alt_m: float) -> np.ndarray:
    from envs.JSBSim.utils.utils import LLA2NEU

    lon0, lat0, alt0 = _ref_center(env)
    return np.asarray(LLA2NEU(lon, lat, alt_m, lon0, lat0, alt0), dtype=float)


def _default_alt_m(env) -> float:
    for uid in getattr(env, "ego_ids", []) or []:
        agent = env.agents.get(uid)
        if agent is not None and getattr(agent, "is_alive", True):
            return float(agent.get_position()[2])
    return 800.0


def _agent_alt_m(agent, fallback: float) -> float:
    if agent is None or not getattr(agent, "is_alive", True):
        return fallback
    return float(agent.get_position()[2])


def _sample_patrol_agent(env):
    for uid in getattr(env, "ego_ids", []) or []:
        agent = env.agents.get(uid)
        if agent is not None and getattr(agent, "is_alive", True):
            return agent
    return None


def _route_bbox(
    search_area: Mapping[str, Any],
    *,
    mission_geometry: Optional[Mapping[str, Any]] = None,
    env=None,
    route_inset_ratio: Optional[float] = None,
    outer_search_area: Optional[Mapping[str, Any]] = None,
) -> Dict[str, float]:
    return patrol_route_bbox(
        search_area,
        route_inset_ratio,
        mission_geometry=mission_geometry,
        env=env,
        sample_agent=_sample_patrol_agent(env) if env is not None else None,
        outer_search_area=outer_search_area,
    )


def generate_lawnmower_route(
    search_area: Mapping[str, Any],
    *,
    alt_m: float,
    env,
    num_legs: int = 10,
    strip_offset: int = 0,
    route_inset_ratio: Optional[float] = None,
    mission_geometry: Optional[Mapping[str, Any]] = None,
    outer_search_area: Optional[Mapping[str, Any]] = None,
) -> List[np.ndarray]:
    """Zig-zag waypoints across the search rectangle (NEU)."""
    bbox = _route_bbox(
        search_area,
        mission_geometry=mission_geometry,
        env=env,
        route_inset_ratio=route_inset_ratio,
        outer_search_area=outer_search_area,
    )
    rows = max(4, int(num_legs))
    waypoints: List[np.ndarray] = []
    lat_span = float(bbox["max_lat"]) - float(bbox["min_lat"])
    for i in range(rows):
        row_idx = (i + strip_offset) % rows
        lat = float(bbox["min_lat"]) + (row_idx + 0.5) * lat_span / rows
        lons = (
            (float(bbox["min_lon"]), float(bbox["max_lon"]))
            if row_idx % 2 == 0
            else (float(bbox["max_lon"]), float(bbox["min_lon"]))
        )
        for lon in lons:
            waypoints.append(_lla_to_neu(env, lon, lat, alt_m))
    return waypoints


def generate_parallel_route(
    search_area: Mapping[str, Any],
    *,
    alt_m: float,
    env,
    num_legs: int = 10,
    strip_offset: int = 0,
    route_inset_ratio: Optional[float] = None,
    mission_geometry: Optional[Mapping[str, Any]] = None,
    outer_search_area: Optional[Mapping[str, Any]] = None,
) -> List[np.ndarray]:
    """Parallel transects — each leg runs the same direction (no zig-zag reversal)."""
    bbox = _route_bbox(
        search_area,
        mission_geometry=mission_geometry,
        env=env,
        route_inset_ratio=route_inset_ratio,
        outer_search_area=outer_search_area,
    )
    rows = max(4, int(num_legs))
    waypoints: List[np.ndarray] = []
    lat_span = float(bbox["max_lat"]) - float(bbox["min_lat"])
    min_lon = float(bbox["min_lon"])
    max_lon = float(bbox["max_lon"])
    # Start from the middle lane, then fan to adjacent parallel lanes.  This
    # gives parallel scan a visibly distinct first leg from lawnmower (which
    # starts at the lower boundary) while retaining full-strip coverage.
    lane_offsets = [0]
    for delta in range(1, rows):
        lane_offsets.extend((delta, -delta))
    seen_rows = set()
    ordered_rows = []
    center_row = rows // 2
    for delta in lane_offsets:
        row_idx = (center_row + delta + strip_offset) % rows
        if row_idx in seen_rows:
            continue
        seen_rows.add(row_idx)
        ordered_rows.append(row_idx)
        if len(ordered_rows) >= rows:
            break
    for row_idx in ordered_rows:
        lat = float(bbox["min_lat"]) + (row_idx + 0.5) * lat_span / rows
        waypoints.append(_lla_to_neu(env, min_lon, lat, alt_m))
        waypoints.append(_lla_to_neu(env, max_lon, lat, alt_m))
    return waypoints


def generate_expanding_square_route(
    search_area: Mapping[str, Any],
    *,
    alt_m: float,
    env,
    num_legs: int = 10,
    strip_offset: int = 0,
    route_inset_ratio: Optional[float] = None,
    mission_geometry: Optional[Mapping[str, Any]] = None,
    outer_search_area: Optional[Mapping[str, Any]] = None,
) -> List[np.ndarray]:
    """Expanding square from search-area center outward."""
    bbox = _route_bbox(
        search_area,
        mission_geometry=mission_geometry,
        env=env,
        route_inset_ratio=route_inset_ratio,
        outer_search_area=outer_search_area,
    )
    rings = max(3, int(num_legs) // 2)
    cx = (float(bbox["min_lon"]) + float(bbox["max_lon"])) / 2.0
    cy = (float(bbox["min_lat"]) + float(bbox["max_lat"])) / 2.0
    half_w = (float(bbox["max_lon"]) - float(bbox["min_lon"])) / 2.0
    half_h = (float(bbox["max_lat"]) - float(bbox["min_lat"])) / 2.0
    waypoints: List[np.ndarray] = []
    start_corner = int(strip_offset) % 4
    for ring in range(rings):
        scale = float(ring + 1) / float(rings)
        w, h = half_w * scale, half_h * scale
        corners = (
            (cx - w, cy - h),
            (cx + w, cy - h),
            (cx + w, cy + h),
            (cx - w, cy + h),
        )
        for step in range(4):
            lon, lat = corners[(start_corner + step) % 4]
            waypoints.append(_lla_to_neu(env, lon, lat, alt_m))
    return waypoints


def generate_search_route(
    search_area: Mapping[str, Any],
    *,
    alt_m: float,
    env,
    route_mode: str = DEFAULT_SEARCH_ROUTE_MODE,
    num_legs: int = 10,
    strip_offset: int = 0,
    route_inset_ratio: Optional[float] = None,
    mission_geometry: Optional[Mapping[str, Any]] = None,
    outer_search_area: Optional[Mapping[str, Any]] = None,
) -> List[np.ndarray]:
    mode = normalize_search_route_mode(route_mode)
    common = dict(
        search_area=search_area,
        alt_m=alt_m,
        env=env,
        num_legs=num_legs,
        strip_offset=strip_offset,
        route_inset_ratio=route_inset_ratio,
        mission_geometry=mission_geometry,
        outer_search_area=outer_search_area,
    )
    if mode == "parallel":
        return generate_parallel_route(**common)
    if mode == "expanding_square":
        return generate_expanding_square_route(**common)
    return generate_lawnmower_route(**common)


def _collect_full_area_route_owners(env) -> List[str]:
    """Formation leaders and free agents own one full-area algorithm route.

    Unlike strip partition, mixed-airframe wingmen do not get their own
    sub-rectangle — they follow the leader so the planned pattern spans the
    whole search box.
    """
    from envs.JSBSim.systems.formation import FormationRole

    owners: List[str] = []
    for uid in _collect_patrol_ego_ids(env):
        agent = env.agents.get(uid)
        if agent is None:
            continue
        role = getattr(agent, "formation_role", FormationRole.FREE)
        if role == FormationRole.WINGMAN or (
            hasattr(role, "is_leader") and not role.is_leader and role != FormationRole.FREE
        ):
            continue
        owners.append(uid)
    return owners or _collect_patrol_ego_ids(env)


def _build_patrol_routes_full_area(
    env,
    search: Mapping[str, Any],
    mission_geometry: Mapping[str, Any],
    patrol_cfg: Mapping[str, Any],
    *,
    alt_m: float,
) -> Dict[str, List[List[float]]]:
    """Plan the selected algorithm across the entire search area (no strip cut)."""
    ego_ids = _collect_full_area_route_owners(env)
    if not ego_ids:
        return {}

    route_mode = normalize_search_route_mode(patrol_cfg.get("route_mode"))
    route_inset_ratio = patrol_cfg.get("route_inset_ratio")
    row_spacing_km, spacing_meta = resolve_patrol_row_spacing_km(env, mission_geometry)
    strip_axis = str(patrol_cfg.get("strip_axis", "lat")).lower()
    if strip_axis not in ("lat", "lon"):
        strip_axis = "lat"

    formations = getattr(env.config, "formations", None) or {}
    leader_by_formation: Dict[str, str] = {}
    if isinstance(formations, dict):
        for fid, entry in formations.items():
            if isinstance(entry, dict) and entry.get("leader"):
                leader_by_formation[str(fid)] = str(entry["leader"])

    routes: Dict[str, List[List[float]]] = {}
    partition_meta: Dict[str, Any] = {
        "mode": "full",
        "strip_axis": strip_axis,
        "row_spacing": spacing_meta,
        "agents": {},
    }

    num_legs = compute_num_legs_for_search_area(
        search,
        row_spacing_km,
        strip_axis=strip_axis,
    )
    cap = patrol_cfg.get("num_legs")
    if cap is not None:
        num_legs = min(num_legs, max(2, int(cap)))

    # One geometry family for every owner.  After a gap-split, multiple leaders
    # must not share an identical polyline or they stack on the same rail point
    # and the UI looks like an aircraft vanished.
    shared_by_offset: Dict[int, List[List[float]]] = {}
    owner_index = {uid: i for i, uid in enumerate(ego_ids)}
    for uid in ego_ids:
        agent = env.agents.get(uid)
        agent_alt = _agent_alt_m(agent, alt_m)
        offset = int(owner_index.get(uid, 0)) * 2
        if offset not in shared_by_offset:
            inset_ratio = (
                float(route_inset_ratio)
                if route_inset_ratio is not None
                else float(patrol_cfg.get("full_area_inset_ratio", 0.08))
            )
            neu_route = generate_search_route(
                search,
                alt_m=agent_alt,
                env=env,
                route_mode=route_mode,
                num_legs=num_legs,
                strip_offset=offset,
                route_inset_ratio=inset_ratio,
                mission_geometry=None,
                outer_search_area=None,
            )
            shared_by_offset[offset] = [wp.tolist() for wp in neu_route]
        serial = shared_by_offset[offset]
        routes[uid] = serial
        partition_meta["agents"][uid] = {
            "search_area": dict(search),
            "num_legs": num_legs,
            "strip_offset": offset,
        }
        fid = str(getattr(agent, "formation_id", "") or "")
        if fid and leader_by_formation.get(fid) == uid:
            routes[fid] = serial

    # Publish the leader's pattern under wingman ids for coverage / viz only.
    # Never overwrite a live route-owner (e.g. a newly split solo leader) — that
    # previously forced two leaders onto one identical polyline and they stacked.
    owner_uids = set(ego_ids)
    if isinstance(formations, dict):
        for fid, entry in formations.items():
            if not isinstance(entry, dict):
                continue
            leader = str(entry.get("leader") or "")
            if not leader or leader not in routes:
                continue
            serial = routes[leader]
            routes[str(fid)] = serial
            for wuid in entry.get("wingmen") or []:
                wuid = str(wuid)
                if wuid and wuid != leader and wuid not in owner_uids:
                    routes[wuid] = serial

    config = getattr(env, "config", None)
    if config is not None:
        setattr(config, "search_agent_partitions", partition_meta)

    return routes


def _build_patrol_routes_strip_partition(
    env,
    search: Mapping[str, Any],
    mission_geometry: Mapping[str, Any],
    patrol_cfg: Mapping[str, Any],
    *,
    alt_m: float,
) -> Dict[str, List[List[float]]]:
    """Strip-partition search area; one route per formation leader (wingmen slot-follow)."""
    ego_ids = _collect_strip_route_owners(env)
    if not ego_ids:
        return {}

    strip_axis = str(patrol_cfg.get("strip_axis", "lat")).lower()
    route_mode = normalize_search_route_mode(patrol_cfg.get("route_mode"))
    route_inset_ratio = patrol_cfg.get("route_inset_ratio")
    row_spacing_km, spacing_meta = resolve_patrol_row_spacing_km(env, mission_geometry)
    agent_regions = partition_agents_over_search_area(
        env, search, ego_ids, axis=strip_axis if strip_axis in ("lat", "lon") else "lat"
    )

    formations = getattr(env.config, "formations", None) or {}
    leader_by_formation: Dict[str, str] = {}
    if isinstance(formations, dict):
        for fid, entry in formations.items():
            if isinstance(entry, dict) and entry.get("leader"):
                leader_by_formation[str(fid)] = str(entry["leader"])

    routes: Dict[str, List[List[float]]] = {}
    partition_meta: Dict[str, Any] = {
        "mode": "strip",
        "strip_axis": strip_axis,
        "row_spacing": spacing_meta,
        "agents": {},
    }

    for uid in ego_ids:
        sub_area = agent_regions.get(uid)
        if not sub_area:
            continue
        agent = env.agents.get(uid)
        agent_alt = _agent_alt_m(agent, alt_m)
        num_legs = compute_num_legs_for_search_area(
            sub_area,
            row_spacing_km,
            strip_axis=strip_axis if strip_axis in ("lat", "lon") else "lat",
        )
        cap = patrol_cfg.get("num_legs")
        if cap is not None:
            num_legs = min(num_legs, max(2, int(cap)))
        neu_route = generate_search_route(
            sub_area,
            alt_m=agent_alt,
            env=env,
            route_mode=route_mode,
            num_legs=num_legs,
            strip_offset=0,
            route_inset_ratio=route_inset_ratio,
            mission_geometry=mission_geometry,
            outer_search_area=search,
        )
        serial = [wp.tolist() for wp in neu_route]
        routes[uid] = serial
        partition_meta["agents"][uid] = {
            "search_area": sub_area,
            "num_legs": num_legs,
        }
        fid = str(getattr(agent, "formation_id", "") or "")
        if fid and leader_by_formation.get(fid) == uid:
            routes[fid] = serial

    config = getattr(env, "config", None)
    if config is not None:
        setattr(config, "search_agent_partitions", partition_meta)

    return routes


def _build_patrol_routes_offset_legacy(
    env,
    search: Mapping[str, Any],
    mission_geometry: Mapping[str, Any],
    patrol_cfg: Mapping[str, Any],
    *,
    alt_m: float,
) -> Dict[str, List[List[float]]]:
    """Legacy strip_offset de-phasing across the full search rectangle."""
    formations = getattr(env.config, "formations", None) or {}
    if not isinstance(formations, dict):
        formations = {}
    red_formations = []
    for fid, entry in formations.items():
        if not isinstance(entry, dict):
            continue
        leader = str(entry.get("leader", ""))
        agent = env.agents.get(leader)
        if agent is None:
            continue
        color = str(getattr(agent, "color", "")).lower()
        if color and color != "red" and leader[0] != (env.ego_ids[0][0] if env.ego_ids else "A"):
            continue
        red_formations.append((str(fid), leader, entry))
    if not red_formations:
        return {}

    routes: Dict[str, List[List[float]]] = {}
    route_mode = normalize_search_route_mode(patrol_cfg.get("route_mode"))
    route_inset_ratio = patrol_cfg.get("route_inset_ratio")
    num_legs = int(patrol_cfg.get("num_legs", 10))
    wingman_offset = int(patrol_cfg.get("wingman_strip_offset", 4))
    for index, (fid, leader, entry) in enumerate(red_formations):
        leader_agent = env.agents.get(leader)
        leader_alt = _agent_alt_m(leader_agent, alt_m)
        neu_route = generate_search_route(
            search,
            alt_m=leader_alt,
            env=env,
            route_mode=route_mode,
            num_legs=num_legs,
            strip_offset=index * 2,
            route_inset_ratio=route_inset_ratio,
            mission_geometry=mission_geometry,
        )
        serial = [wp.tolist() for wp in neu_route]
        routes[fid] = serial
        routes[leader] = serial
        wingmen = [str(u) for u in (entry.get("wingmen") or [])]
        for wi, wuid in enumerate(wingmen):
            if wuid == leader:
                continue
            wing_agent = env.agents.get(wuid)
            wing_alt = _agent_alt_m(wing_agent, leader_alt)
            offset = (index * 2 + (wi + 1) * wingman_offset) % max(4, num_legs)
            w_route = generate_search_route(
                search,
                alt_m=wing_alt,
                env=env,
                route_mode=route_mode,
                num_legs=num_legs,
                strip_offset=offset,
                route_inset_ratio=route_inset_ratio,
                mission_geometry=mission_geometry,
            )
            routes[wuid] = [wp.tolist() for wp in w_route]
    return routes


def build_patrol_routes_config(env, mission_geometry: Mapping[str, Any]) -> Dict[str, List[List[float]]]:
    """Build ``patrol_routes`` dict for env config (formation_id / leader uid keys)."""
    search = mission_geometry.get("search_area")
    if not isinstance(search, dict):
        return {}
    alt_m = _default_alt_m(env)
    patrol_cfg = mission_geometry.get("patrol") or {}
    partition_mode = normalize_partition_mode(patrol_cfg.get("partition_mode"))

    if partition_mode == "strip":
        routes = _build_patrol_routes_strip_partition(
            env, search, mission_geometry, patrol_cfg, alt_m=alt_m
        )
    elif partition_mode == "offset":
        routes = _build_patrol_routes_offset_legacy(
            env, search, mission_geometry, patrol_cfg, alt_m=alt_m
        )
    else:
        routes = _build_patrol_routes_full_area(
            env, search, mission_geometry, patrol_cfg, alt_m=alt_m
        )

    config = getattr(env, "config", None)
    if config is not None and routes:
        row_spacing_km, spacing_meta = resolve_patrol_row_spacing_km(env, mission_geometry)
        from .patrol_geometry import resolve_patrol_boundary_inset_m

        _lat_inset, _lon_inset, inset_meta = resolve_patrol_boundary_inset_m(
            mission_geometry,
            env=env,
        )
        setattr(
            config,
            "search_patrol_orchestration",
            {
                "partition_mode": partition_mode,
                "row_spacing_km": row_spacing_km,
                "row_spacing_meta": spacing_meta,
                "route_inset_meta": inset_meta,
                "patrol_routes_latlon": patrol_routes_to_latlon(env, routes),
            },
        )
    return routes


def gap_center_to_neu(env, lat: float, lon: float) -> np.ndarray:
    return _lla_to_neu(env, lon, lat, _default_alt_m(env))


def _formation_members(formation) -> List[Any]:
    members: List[Any] = []
    leader = getattr(formation, "leader", None)
    if leader is not None:
        members.append(leader)
    members.extend(list(getattr(formation, "wingmen", None) or []))
    return members


def formation_is_mixed_airframe(formation) -> bool:
    """True when a formation contains both fixed-wing and rotary members."""
    if formation is None:
        return False
    has_rotary = False
    has_fixed = False
    for member in _formation_members(formation):
        if member is None or not getattr(member, "is_alive", True):
            continue
        if agent_is_rotary_wing(member):
            has_rotary = True
        else:
            has_fixed = True
        if has_rotary and has_fixed:
            return True
    return False


def formation_keeps_slots(formation) -> bool:
    """Homogeneous formations keep slots; mixed airframes patrol independently."""
    return formation is not None and not formation_is_mixed_airframe(formation)


class PatrolGuidance:
    """Assign patrol waypoints to red formation leaders."""

    def __init__(self) -> None:
        self._routes: Dict[str, List[np.ndarray]] = {}
        # Track-strike search uses the same physical rail follower as avoidance,
        # but only until a target is detected.  Keeping these routes separately
        # avoids changing the waypoint/arrival semantics used by other missions.
        self._track_strike_rail_routes: Dict[str, List[np.ndarray]] = {}
        self._indices: Dict[str, int] = {}
        self._arrival_m = 2500.0
        self._gap_targets: Dict[str, np.ndarray] = {}
        self._route_mode = DEFAULT_SEARCH_ROUTE_MODE
        self._independent_lanes = False

    def reset(self, env) -> None:
        self._routes.clear()
        self._track_strike_rail_routes.clear()
        self._indices.clear()
        self._gap_targets.clear()
        for uid in getattr(env, "agents", {}) or {}:
            agent = env.agents.get(uid)
            if agent is None or not getattr(agent, "is_alive", True):
                continue
            geo = agent.get_geodetic()
            hold_alt = float(geo[2]) if geo is not None and len(geo) > 2 else float(agent.get_position()[2])
            if hold_alt > 1.0:
                from envs.JSBSim.systems.command.tracking_modes import ensure_patrol_cruise_altitude_m

                ensure_patrol_cruise_altitude_m(agent, fallback_alt_m=hold_alt)
            if agent_is_rotary_wing(agent):
                enable_rotary_steady_flight(agent)
        mg = getattr(getattr(env, "config", None), "mission_geometry", None)
        if not isinstance(mg, dict):
            return
        patrol_cfg = mg.get("patrol") or {}
        self._arrival_m = float(patrol_cfg.get("arrival_radius_m", 2500.0))
        self._route_mode = normalize_search_route_mode(patrol_cfg.get("route_mode"))
        # Only mixed fixed+rotary formations patrol independently; homogeneous keep slots.
        self._independent_lanes = False
        raw = getattr(env.config, "patrol_routes", None) or build_patrol_routes_config(env, mg)
        if isinstance(raw, dict):
            for key, points in raw.items():
                parsed = [np.asarray(p, dtype=float) for p in (points or []) if p]
                if parsed:
                    self._routes[str(key)] = parsed
        self._tighten_arrival_radius_for_route_spacing()

    def refresh_routes(self, env) -> None:
        """Refresh patrol routes after an automatic formation split/merge.

        Formation adaptation can create new formation IDs and leaders after the
        initial route build.  Without refreshing, those aircraft have no route
        key and stop contributing to coverage even though they remain alive.
        Keep per-aircraft waypoint indices and gap assignments intact.

        Do not wipe every search rail: early gap-splits used to clear rails and
        force ``_polyline_s = 0``, so aircraft restarted the first zig-zag legs
        forever and looked like they were pacing in a small box.
        """
        mg = getattr(getattr(env, "config", None), "mission_geometry", None)
        if not isinstance(mg, dict):
            return
        raw = build_patrol_routes_config(env, mg)
        if not isinstance(raw, dict):
            return
        refreshed: Dict[str, List[np.ndarray]] = {}
        for key, points in raw.items():
            parsed = [np.asarray(p, dtype=float) for p in (points or []) if p]
            if parsed:
                refreshed[str(key)] = parsed
        if not refreshed:
            return
        previous_routes = self._routes
        self._routes = refreshed
        self._route_mode = normalize_search_route_mode((mg.get("patrol") or {}).get("route_mode"))
        self._tighten_arrival_radius_for_route_spacing()
        # Drop a rail only when that owner's planned pattern actually changed.
        for uid in list(self._track_strike_rail_routes.keys()):
            new_route = refreshed.get(uid)
            if not new_route:
                self._track_strike_rail_routes.pop(uid, None)
                continue
            old_route = previous_routes.get(uid)
            if old_route is None or self._route_xy_signature(old_route) != self._route_xy_signature(
                new_route
            ):
                self._track_strike_rail_routes.pop(uid, None)

    @staticmethod
    def _should_enable_search_route_rail(env) -> bool:
        """Search and track-strike both need rail so route_mode is visible in flight."""
        config = getattr(env, "config", None)
        preset = str(getattr(config, "cluster_preset", "") or "").strip().lower()
        return preset in {"search", "track_strike"}

    @staticmethod
    def _route_xy_signature(route: List[np.ndarray]) -> tuple:
        # Version tag invalidates older reverse / loop-replay rails after updates.
        points = tuple(tuple(np.round(np.asarray(p, dtype=float)[:2], 1)) for p in route)
        return ("fwd_once_v2", points)

    def _enable_track_strike_route_rail(self, agent, route: List[np.ndarray]) -> None:
        """Drive flight along the algorithm-planned search polyline.

        F-16 / soft cruise otherwise cut corners so lawnmower, parallel, and
        expanding-square look identical.  Rail follows: departure → planned
        route, once.  No reverse round-trip and no loop-replay of the same
        segment (that looked like a GIF).  Track-strike releases the rail at
        DETECT.
        """
        if len(route) < 2:
            return
        uid = str(getattr(agent, "uid", ""))
        sig = self._route_xy_signature(route)
        rail = self._track_strike_rail_routes.get(uid)
        cached_sig = getattr(agent, "_search_route_rail_sig", None)
        if rail is None or cached_sig != sig:
            hold = getattr(agent, "_patrol_cruise_alt_m", None)
            forward = [np.asarray(point, dtype=float).copy() for point in route]
            skip_entry = bool(getattr(agent, "_resume_search_rail_no_entry", False))
            if skip_entry:
                # After mop-up: join the pattern at the nearest point instead of
                # flying an entry leg back to the first lawnmower waypoint.
                rail = forward
                agent._resume_search_rail_no_entry = False
            else:
                start = np.asarray(agent.get_position(), dtype=float).copy()
                if hold is not None:
                    start[2] = float(hold)
                # Exact planned pattern once: entry from departure, then route legs.
                rail = [start, *forward]
            self._track_strike_rail_routes[uid] = rail
            agent._search_route_rail_sig = sig

        previous = getattr(agent, "_polyline_route", None)
        route_changed = previous is not rail
        agent._force_polyline_track = True
        agent._search_route_rail_active = True
        agent._polyline_route = rail
        agent._polyline_formation_rel = None
        agent._polyline_s_leader = None
        agent._polyline_loop = False
        if route_changed:
            # Prefer continuing from the closest point on the new rail so a
            # formation refresh does not yank the aircraft back to leg 0.
            try:
                from envs.JSBSim.systems.command.tracking_modes import _polyline_project_s

                agent._polyline_s = float(_polyline_project_s(rail, agent.get_position()))
            except Exception:
                agent._polyline_s = 0.0

    def disable_track_strike_route_rail(self, env) -> None:
        """Release rails owned by search / pre-detection track-strike patrol."""
        for uid in getattr(env, "ego_ids", []) or []:
            agent = (getattr(env, "agents", {}) or {}).get(uid)
            if agent is None or not getattr(agent, "_search_route_rail_active", False):
                continue
            agent._force_polyline_track = False
            agent._search_route_rail_active = False
            agent._search_route_rail_sig = None
            agent._polyline_route = None
            agent._polyline_formation_rel = None
            agent._polyline_s_leader = None
            agent._polyline_s = None
            agent._polyline_loop = False

    def _attach_wingman_to_leader_rail(self, agent, leader, formation) -> bool:
        """Put a slot-keeping wingman on the leader's search rail (formation offset)."""
        if leader is None or not getattr(leader, "_search_route_rail_active", False):
            return False
        rail = getattr(leader, "_polyline_route", None)
        if not rail or len(rail) < 2:
            return False
        from envs.JSBSim.systems.command.tracking_modes import polyline_formation_rel_offset
        from envs.JSBSim.systems.path_planning.avoidance.geometry import formation_slot_offset

        members = []
        try:
            members = [m for m in (getattr(formation, "members", None) or []) if m is not None]
        except Exception:
            members = []
        if not members:
            leader_obj = getattr(formation, "leader", None)
            wingmen = list(getattr(formation, "wingmen", None) or [])
            members = [m for m in [leader_obj, *wingmen] if m is not None]
        # Stable unique slots: leader = 0, remaining members sorted by uid.
        # Matching by live list order previously collapsed two wingmen onto the
        # same index after a gap-split rebuild, so they occupied one pixel.
        leader_uid = str(getattr(leader, "uid", "") or "")
        agent_uid = str(getattr(agent, "uid", "") or "")
        other_uids = sorted(
            {
                str(getattr(m, "uid", "") or "")
                for m in members
                if m is not None and str(getattr(m, "uid", "") or "") not in ("", leader_uid)
            }
        )
        if agent_uid == leader_uid:
            index = 0
        elif agent_uid in other_uids:
            index = 1 + other_uids.index(agent_uid)
        else:
            index = 1 + len(other_uids)
        formation_type_raw = getattr(formation, "formation_type", None) or getattr(formation, "type", "wedge")
        if hasattr(formation_type_raw, "name"):
            formation_type = str(formation_type_raw.name)
        elif hasattr(formation_type_raw, "value"):
            formation_type = str(formation_type_raw.value)
        else:
            formation_type = str(formation_type_raw or "wedge")
        spacing = float(getattr(formation, "spacing", None) or 900.0)
        try:
            # Prefer body-frame slot from geometry helper (matches avoidance rail pack).
            rel = formation_slot_offset(index, formation_type, spacing)
        except Exception:
            rel = polyline_formation_rel_offset(
                fleet_index=index,
                formation_type=formation_type,
                spacing_m=spacing,
            )
        agent._force_polyline_track = True
        agent._search_route_rail_active = True
        agent._polyline_route = rail
        agent._polyline_formation_rel = np.asarray(rel, dtype=float).copy()
        agent._polyline_s_leader = leader
        agent._polyline_loop = bool(getattr(leader, "_polyline_loop", False))
        agent._polyline_s = getattr(leader, "_polyline_s", None)
        return True

    def _tighten_arrival_radius_for_route_spacing(self) -> None:
        """Prevent compact Web search boxes from skipping every patrol point.

        The YAML default (1200 m) is suitable for a large 10 km search area,
        but a user-drawn rectangle can have 100–800 m route legs.  In that
        case each pre/post command pass immediately advances the index and all
        route modes degenerate into the same straight flight.  Clamp the
        capture radius to a fraction of the shortest real route leg.
        """
        leg_lengths: List[float] = []
        seen_routes: set[tuple[tuple[float, ...], ...]] = set()
        for route in self._routes.values():
            if len(route) < 2:
                continue
            # Formation id and leader id often reference the same points;
            # avoid counting duplicates without depending on their key names.
            signature = tuple(tuple(np.round(np.asarray(p, dtype=float)[:2], 3)) for p in route)
            if signature in seen_routes:
                continue
            seen_routes.add(signature)
            for start, end in zip(route, route[1:]):
                distance = float(np.linalg.norm(np.asarray(end)[:2] - np.asarray(start)[:2]))
                if distance > 1.0:
                    leg_lengths.append(distance)
        if not leg_lengths:
            return
        shortest_leg = min(leg_lengths)
        # 25% captures a waypoint only after the aircraft has genuinely
        # traversed the leg; retain a small practical floor for F-16 control.
        self._arrival_m = min(self._arrival_m, max(50.0, shortest_leg * 0.25))

    def set_gap_target(self, agent_uid: str, waypoint_neu: np.ndarray) -> None:
        self._gap_targets[str(agent_uid)] = np.asarray(waypoint_neu, dtype=float)

    def clear_gap_target(self, agent_uid: str) -> None:
        self._gap_targets.pop(str(agent_uid), None)

    def _detach_agent_search_rail(self, agent) -> None:
        """Drop patterned search rail so a mop-up waypoint can take effect."""
        uid = str(getattr(agent, "uid", "") or "")
        self._track_strike_rail_routes.pop(uid, None)
        if not getattr(agent, "_search_route_rail_active", False) and not getattr(
            agent, "_gap_mop_rail_active", False
        ):
            return
        agent._force_polyline_track = False
        agent._search_route_rail_active = False
        agent._gap_mop_rail_active = False
        agent._gap_mop_rail_sig = None
        agent._gap_mop_true_xy = None
        agent._search_route_rail_sig = None
        agent._polyline_route = None
        agent._polyline_formation_rel = None
        agent._polyline_s_leader = None
        agent._polyline_s = None
        agent._polyline_loop = False

    def _enable_gap_mop_rail(self, agent, gap_wp: np.ndarray) -> None:
        """Force a visible flight to the uncovered-cell center (漏位补扫).

        Search rails previously stayed armed, so ``mission_waypoint`` to the gap
        was ignored and mop-up looked like it did nothing.

        Critical: use the *true* gap NEU here — never the sensor-safe clamp.
        Clamping edge gaps onto the inset boundary made aircraft orbit a nearby
        point, clear mop early, then resume the lawnmower (看起来还没飞到漏扫区就被拉回).

        After reaching the gap the aircraft flies a small local box so coverage
        actually paints cells; only then is mop-up cleared.  Resuming the global
        pattern skips the "entry to WP0" leg that used to yank the aircraft
        straight back toward the lawnmower start.
        """
        from envs.JSBSim.systems.command.tracking_modes import _polyline_total_length_m

        hold = getattr(agent, "_patrol_cruise_alt_m", None)
        target = np.asarray(gap_wp, dtype=float).copy()
        if hold is not None:
            target[2] = float(hold)
        # Freeze mop destination once — do not rebuild when altitude hold or float
        # noise jitters the raw gap vector.
        sig = ("gap_mop_v3", tuple(np.round(target[:2], 1)))
        cached = getattr(agent, "_gap_mop_rail_sig", None)
        rail = getattr(agent, "_polyline_route", None)
        if rail is None or cached != sig or not getattr(agent, "_gap_mop_rail_active", False):
            start = np.asarray(agent.get_position(), dtype=float).copy()
            if hold is not None:
                start[2] = float(hold)
            # Local box (~1.2 km) around the gap so mop-up is more than a touch-and-go.
            half = 600.0
            alt = float(target[2])
            local = [
                np.array([target[0] - half, target[1] - half, alt], dtype=float),
                np.array([target[0] + half, target[1] - half, alt], dtype=float),
                np.array([target[0] + half, target[1] + half, alt], dtype=float),
                np.array([target[0] - half, target[1] + half, alt], dtype=float),
                target.copy(),
            ]
            rail = [start, target.copy(), *local]
            agent._gap_mop_rail_sig = sig
            agent._gap_mop_true_xy = target[:2].copy()
            agent._polyline_s = 0.0
        agent._force_polyline_track = True
        agent._search_route_rail_active = False
        agent._gap_mop_rail_active = True
        # Mop-up must leave the sensor-safe corridor to paint edge gaps.
        agent._search_sensor_boundary_hold = False
        agent._polyline_route = rail
        agent._polyline_formation_rel = None
        agent._polyline_s_leader = None
        agent._polyline_loop = False

        total = float(_polyline_total_length_m(rail) or 0.0)
        s = float(getattr(agent, "_polyline_s", 0.0) or 0.0)
        pos = np.asarray(agent.get_position(), dtype=float)
        true_xy = getattr(agent, "_gap_mop_true_xy", None)
        if true_xy is None:
            true_xy = target[:2]
        dist = float(np.linalg.norm(pos[:2] - np.asarray(true_xy, dtype=float)[:2]))
        mop_arrival_m = 200.0
        # Entry length to the true gap; require reaching it, then most of the local box.
        entry_m = float(np.linalg.norm(np.asarray(rail[0][:2], dtype=float) - target[:2]))
        min_progress = max(entry_m + 400.0, 0.75 * total) if total > 1.0 else 0.0
        if dist <= mop_arrival_m and s >= min_progress:
            self.clear_gap_target(str(getattr(agent, "uid", "")))
            self._detach_agent_search_rail(agent)
            agent._gap_mop_true_xy = None
            # Resume patterned search from the nearest point — do not re-enter via WP0.
            agent._resume_search_rail_no_entry = True

    def _route_key(self, agent) -> Optional[str]:
        uid = agent.uid
        fid = getattr(agent, "formation_id", None)
        formation = getattr(agent, "formation", None)
        mixed = formation_is_mixed_airframe(formation)

        # Mixed: each aircraft flies its own strip / route — no slot following.
        if mixed:
            if uid in self._routes:
                return uid
            if fid and fid in self._routes:
                return str(fid)
            return None

        # Homogeneous: wingmen prefer formation key so apply() can assign FORMATION slots.
        from envs.JSBSim.systems.formation import FormationRole

        role = getattr(agent, "formation_role", FormationRole.FREE)
        if not getattr(role, "is_leader", False) and fid and fid in self._routes:
            return str(fid)
        if uid in self._routes:
            return uid
        if fid and fid in self._routes:
            return str(fid)
        return None

    def _advance_if_arrived(self, agent) -> None:
        if getattr(agent, "_search_sensor_boundary_hold", False):
            return
        key = self._route_key(agent)
        if not key:
            return
        route = self._routes[key]
        if not route:
            return
        idx = self._indices.get(agent.uid, 0) % len(route)
        target = route[idx]
        pos = agent.get_position()
        dist = float(np.linalg.norm(pos[:2] - target[:2]))
        if dist <= self._arrival_m:
            self._indices[agent.uid] = (idx + 1) % len(route)

    def apply(self, env) -> None:
        from envs.JSBSim.systems.command.task_assignment import AssignedTask
        from envs.JSBSim.systems.formation import FormationRole

        phase = str(getattr(env, "_cluster_phase", "")).lower()
        if phase in ("rtb", "complete", "engage", "detect"):
            return

        enable_rail = self._should_enable_search_route_rail(env)
        pending_wingmen: List[tuple] = []

        for uid in getattr(env, "ego_ids", []) or []:
            agent = env.agents.get(uid)
            if agent is None or not agent.is_alive:
                continue
            role = getattr(agent, "formation_role", FormationRole.FREE)
            gap_wp = self._gap_targets.get(uid)
            if getattr(agent, "_comm_loss_rtb", False):
                continue
            if getattr(agent, "assigned_task", None) == AssignedTask.RTB:
                continue
            if gap_wp is not None:
                agent.assigned_task = AssignedTask.PATROL
                agent.command_tracking_mode = "preset_route"
                wp = np.asarray(gap_wp, dtype=float).copy()
                hold = getattr(agent, "_patrol_cruise_alt_m", None)
                if hold is not None:
                    wp[2] = float(hold)
                # Drop only the patterned search rail; keep an in-progress mop rail.
                if getattr(agent, "_search_route_rail_active", False):
                    rail_uid = str(getattr(agent, "uid", "") or "")
                    self._track_strike_rail_routes.pop(rail_uid, None)
                    agent._search_route_rail_active = False
                    agent._search_route_rail_sig = None
                # Do NOT sensor-clamp the gap destination: edge uncovered cells sit
                # outside the patrol inset; clamping them yanked mop-up onto a
                # nearby interior point and aborted the sortie early.
                agent.mission_waypoint = wp
                agent._search_sensor_boundary_hold = False
                if enable_rail:
                    self._enable_gap_mop_rail(agent, wp)
                continue
            key = self._route_key(agent)
            if not key:
                continue
            fid = str(getattr(agent, "formation_id", "") or "")
            formation = getattr(agent, "formation", None)
            # Homogeneous wingmen always ride the leader rail with a unique slot,
            # even when full-area planning also published a personal route copy.
            # Otherwise two aircraft follow the same absolute polyline with no
            # offset and visually merge into one icon after a formation split.
            is_wingman = bool(
                formation_keeps_slots(formation)
                and not getattr(role, "is_leader", False)
                and role != FormationRole.FREE
            )
            if is_wingman and not self._independent_lanes:
                leader = getattr(formation, "leader", None) or getattr(agent, "formation_leader", None)
                if formation is not None and hasattr(formation, "get_wingman_desired_world_position"):
                    slot = formation.get_wingman_desired_world_position(agent)
                    if slot is not None:
                        agent.assigned_task = AssignedTask.FORMATION
                        agent.command_tracking_mode = "preset_route"
                        wp = np.asarray(slot, dtype=float).copy()
                        hold = getattr(agent, "_patrol_cruise_alt_m", None)
                        if hold is not None:
                            wp[2] = float(hold)
                        agent.mission_waypoint = wp
                if enable_rail and leader is not None:
                    pending_wingmen.append((agent, formation))
                continue
            self._advance_if_arrived(agent)
            route = self._routes[key]
            idx = self._indices.get(uid, 0) % len(route)
            agent.assigned_task = AssignedTask.PATROL
            agent.command_tracking_mode = "preset_route"
            wp = np.asarray(route[idx], dtype=float).copy()
            hold = getattr(agent, "_patrol_cruise_alt_m", None)
            if hold is None:
                agent._patrol_cruise_alt_m = float(agent.get_position()[2])
                hold = agent._patrol_cruise_alt_m
            wp[2] = float(hold)
            agent.mission_waypoint = clamp_waypoint_neu_for_search(env, agent, wp)
            if enable_rail:
                self._enable_track_strike_route_rail(agent, route)

        # Leaders must own rails before wingmen can share them.
        for agent, formation in pending_wingmen:
            leader = getattr(formation, "leader", None) or getattr(agent, "formation_leader", None)
            self._attach_wingman_to_leader_rail(agent, leader, formation)
