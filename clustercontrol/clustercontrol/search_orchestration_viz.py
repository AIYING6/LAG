"""Build cluster_orchestration payload for Web route/RTB overlays."""

from __future__ import annotations

from typing import Any, Dict, Mapping, Optional

import numpy as np

from .search_patrol import DEFAULT_SEARCH_ROUTE_MODE, normalize_search_route_mode


def _ref_center(env) -> tuple[float, float, float]:
    bfc = getattr(getattr(env, "config", None), "battle_field_center", None) or [120.0, 60.0, 0.0]
    return float(bfc[0]), float(bfc[1]), float(bfc[2])


def _neu_to_lla(env, neu: np.ndarray) -> Dict[str, float]:
    from envs.JSBSim.utils.utils import NEU2LLA

    lon0, lat0, alt0 = _ref_center(env)
    arr = np.asarray(neu, dtype=float).reshape(-1)
    lon, lat, _alt = NEU2LLA(float(arr[0]), float(arr[1]), float(arr[2] if arr.size > 2 else 0.0), lon0, lat0, alt0)
    return {"lon": float(lon), "lat": float(lat)}


def build_search_orchestration(
    env,
    patrol,
    *,
    departure_points: Optional[Mapping[str, Any]] = None,
) -> Dict[str, Any]:
    """Serialize patrol routes and active targets for frontend orchestration layer."""
    mg = getattr(getattr(env, "config", None), "mission_geometry", None) or {}
    patrol_cfg = mg.get("patrol") if isinstance(mg, dict) else {}
    route_mode = normalize_search_route_mode((patrol_cfg or {}).get("route_mode", DEFAULT_SEARCH_ROUTE_MODE))
    config = getattr(env, "config", None)
    orch_meta = getattr(config, "search_patrol_orchestration", None) if config else None
    partitions = getattr(config, "search_agent_partitions", None) if config else None
    routes_latlon = (orch_meta or {}).get("patrol_routes_latlon") if isinstance(orch_meta, dict) else None

    agents: Dict[str, Any] = {}
    gap_targets = getattr(patrol, "_gap_targets", {}) or {}
    routes = getattr(patrol, "_routes", {}) or {}

    for uid in getattr(env, "ego_ids", []) or []:
        agent = env.agents.get(uid)
        if agent is None:
            continue
        coalition = "red" if str(getattr(agent, "color", "")).lower() == "red" or str(uid).startswith("A") else "blue"
        route_pts = routes.get(uid) or []
        if isinstance(routes_latlon, dict) and uid in routes_latlon:
            planned = list(routes_latlon[uid])
        else:
            planned = [_neu_to_lla(env, pt) for pt in route_pts]
        active_target = None
        gap_wp = gap_targets.get(uid)
        if gap_wp is not None:
            active_target = {**_neu_to_lla(env, gap_wp), "kind": "gap"}
        elif getattr(agent, "mission_waypoint", None) is not None:
            wp = np.asarray(agent.mission_waypoint, dtype=float)
            kind = "rtb" if str(getattr(agent, "assigned_task", "")).lower() == "rtb" else "patrol"
            active_target = {**_neu_to_lla(env, wp), "kind": kind}
        agent_entry: Dict[str, Any] = {
            "agent_id": str(uid),
            "coalition": coalition,
            "formation_id": getattr(agent, "formation_id", None),
            "is_leader": str(getattr(agent, "formation_role", "")).lower() == "leader",
            "route_mode": route_mode,
            "planned_route": planned,
            "route_index": int(getattr(patrol, "_indices", {}).get(uid, 0)),
            "active_target": active_target,
            "is_gap_assignee": str(uid) in gap_targets,
            "alive": bool(getattr(agent, "is_alive", True)),
            "assigned_task": str(getattr(agent, "assigned_task", "free")),
            "comm_loss_rtb": bool(getattr(agent, "_comm_loss_rtb", False)),
            "rtb_home_reached": bool(
                getattr(agent, "_rtb_home_reached", False) or getattr(agent, "_rtb_parked", False)
            ),
            "failed_stage": getattr(agent, "_comm_loss_failed_stage", None),
        }
        if isinstance(partitions, dict):
            part = (partitions.get("agents") or {}).get(uid)
            if isinstance(part, dict):
                agent_entry["partition"] = part.get("search_area")
        agents[str(uid)] = agent_entry

    dep_out: Dict[str, Dict[str, float]] = {}
    for uid, pt in (departure_points or {}).items():
        dep_out[str(uid)] = _neu_to_lla(env, np.asarray(pt, dtype=float))

    payload: Dict[str, Any] = {
        "route_mode": route_mode,
        "agents": agents,
        "departure_points": dep_out,
    }
    if isinstance(orch_meta, dict):
        payload["partition_mode"] = orch_meta.get("partition_mode", patrol_cfg.get("partition_mode"))
        payload["row_spacing_km"] = orch_meta.get("row_spacing_km")
        payload["row_spacing_meta"] = orch_meta.get("row_spacing_meta")
    if isinstance(partitions, dict):
        payload["partitions"] = partitions
    if isinstance(routes_latlon, dict):
        payload["patrol_routes_latlon"] = routes_latlon
    return payload
