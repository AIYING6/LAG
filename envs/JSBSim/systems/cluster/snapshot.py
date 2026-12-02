"""Build unified ClusterSnapshot JSON from per-step env info (Phase 1 data plane)."""

from __future__ import annotations

from typing import Any, Dict, List, Mapping, MutableMapping, Optional

import math

CLUSTER_SNAPSHOT_SCHEMA_VERSION = 1

SNAPSHOT_INFO_KEYS = (
    "aircraft_catalog",
    "sensors",
    "situation",
    "unified_picture",
    "comm_network",
    "comm_messages",
    "comm_events",
    "formation",
    "formations",
    "formation_store",
    "formation_datalink",
    "formation_events",
    "command_decision",
    "command_plans",
    "commands",
    "task_assignment",
    "command_tracking",
    "command_reposition",
    "path_planning",
    "battlefield",
    "effectiveness",
    "cluster_avoidance",
    "cluster_route_replan_pending",
    "cluster_pending_commands",
)


def _aggregate_execution_metrics(info: Mapping[str, Any]) -> Dict[str, Any]:
    command_decision = info.get("command_decision") or {}
    if not isinstance(command_decision, dict):
        return {}
    by_leader: Dict[str, Any] = {}
    for leader_uid, entry in command_decision.items():
        if not isinstance(entry, dict):
            continue
        metrics = entry.get("execution_metrics")
        if isinstance(metrics, dict) and metrics:
            by_leader[str(leader_uid)] = metrics
    if not by_leader:
        return {}
    return {"by_leader": by_leader}


def _safe_float(value: Any, default: float = 0.0) -> float:
    try:
        out = float(value)
    except (TypeError, ValueError):
        return default
    return out if math.isfinite(out) else default


def _safe_vec(values, size: int = 3) -> List[float]:
    if values is None:
        raw: List[Any] = []
    else:
        raw = list(values)[:size]
    while len(raw) < size:
        raw.append(0.0)
    return [_safe_float(v) for v in raw]


def _build_missiles_array(env) -> List[Dict[str, Any]]:
    from ...core.simulatior import MissileSimulator

    rows: List[Dict[str, Any]] = []
    tempsims = getattr(env, "_tempsims", None) or {}
    for uid in sorted(tempsims.keys()):
        sim = tempsims[uid]
        if not isinstance(sim, MissileSimulator):
            continue
        # Only flying missiles — HIT/MISS disappear after explosion (events carry boom geo).
        if not sim.is_alive:
            continue
        parent = getattr(sim, "parent_aircraft", None)
        target = getattr(sim, "target_aircraft", None)
        geodetic = _safe_vec(sim.get_geodetic())
        velocity = _safe_vec(sim.get_velocity())
        color = str(getattr(sim, "color", "")).lower()
        coalition = "red" if color == "red" else "blue"
        rows.append(
            {
                "uid": str(uid),
                "parent_uid": getattr(parent, "uid", None),
                "target_uid": getattr(target, "uid", None),
                "geodetic": geodetic,
                "velocity": velocity,
                "heading_deg": _safe_float(sim.get_rpy()[2] * 180.0 / 3.141592653589793),
                "status": "active",
                "coalition": coalition,
                "model": str(getattr(sim, "model", "")),
            }
        )
    return rows


def _resolve_agent_geodetic(env, raw_geo, raw_pos) -> List[float]:
    """Prefer JSBSim geodetic; fall back to NEU→LLA when lon/lat are invalid."""
    geo = list(raw_geo)[:3] if raw_geo is not None else []
    pos = list(raw_pos)[:3] if raw_pos is not None else []
    while len(geo) < 3:
        geo.append(0.0)
    while len(pos) < 3:
        pos.append(0.0)
    try:
        g_lon = float(geo[0])
        g_lat = float(geo[1])
    except (TypeError, ValueError):
        g_lon = g_lat = float("nan")
    if math.isfinite(g_lon) and math.isfinite(g_lat) and not (abs(g_lon) < 0.01 and abs(g_lat) < 0.01):
        return [_safe_float(g_lon), _safe_float(g_lat), _safe_float(geo[2])]
    try:
        north = float(pos[0])
        east = float(pos[1])
        up = float(pos[2])
    except (TypeError, ValueError):
        return [_safe_float(v) for v in geo]
    if not all(math.isfinite(v) for v in (north, east, up)):
        return [_safe_float(v) for v in geo]
    from ...utils.utils import NEU2LLA

    lon0 = float(getattr(env, "center_lon", getattr(env, "lon0", 120.0)))
    lat0 = float(getattr(env, "center_lat", getattr(env, "lat0", 60.0)))
    alt0 = float(getattr(env, "center_alt", getattr(env, "alt0", 0.0)))
    lon, lat, alt = NEU2LLA(north, east, up, lon0, lat0, alt0)
    return [_safe_float(lon), _safe_float(lat), _safe_float(alt)]


def _build_agents_array(env, info: Mapping[str, Any]) -> List[Dict[str, Any]]:
    task_assignment = info.get("task_assignment") or {}
    catalog_agents = ((info.get("aircraft_catalog") or {}).get("agents") or {})
    rows: List[Dict[str, Any]] = []
    for uid in sorted(env.agents.keys()):
        agent = env.agents[uid]
        assign = task_assignment.get(uid) if isinstance(task_assignment, dict) else {}
        if not isinstance(assign, dict):
            assign = {}
        catalog_entry = catalog_agents.get(uid) if isinstance(catalog_agents, dict) else {}
        if not isinstance(catalog_entry, dict):
            catalog_entry = {}
        rows.append(
            {
                "uid": uid,
                "color": str(getattr(agent, "color", "")),
                "alive": bool(getattr(agent, "is_alive", True)),
                "aircraft_type": catalog_entry.get("aircraft_type") or getattr(agent, "aircraft_type", ""),
                "model": catalog_entry.get("model") or getattr(agent, "model", ""),
                "formation_id": getattr(agent, "formation_id", None),
                "formation_role": str(getattr(agent, "formation_role", "free")),
                "position": _safe_vec(agent.get_position()),
                "velocity": _safe_vec(agent.get_velocity()),
                "geodetic": _resolve_agent_geodetic(env, agent.get_geodetic(), agent.get_position()),
                "heading_deg": _safe_float(agent.get_rpy()[2] * 180.0 / 3.141592653589793),
                "assigned_task": assign.get("assigned_task"),
                "assigned_target_id": assign.get("assigned_target_id"),
                "assigned_waypoint": assign.get("assigned_waypoint"),
                "comm_loss_rtb": bool(getattr(agent, "_comm_loss_rtb", False)),
                "rtb_home_reached": bool(
                    getattr(agent, "_rtb_home_reached", False) or getattr(agent, "_rtb_parked", False)
                ),
                "failed_stage": getattr(agent, "_comm_loss_failed_stage", None),
                "opponent_behavior": getattr(agent, "_opponent_behavior", None),
                "tactical_mode": getattr(agent, "_tactical_mode", None),
            }
        )
    return rows


def _build_cluster_block(combat, info: Mapping[str, Any]) -> Dict[str, Any]:
    runtime = info.get("cluster")
    if isinstance(runtime, dict) and runtime:
        return dict(runtime)
    preset = getattr(combat, "cluster_preset", None) or None
    if preset == "":
        preset = None
    return {
        "preset": preset,
        "decision_mode": getattr(combat, "cluster_decision_mode", "software_closed"),
        "phase": "idle",
        "flight_mode": getattr(combat, "flight_mode", "rule_only"),
    }


def build_cluster_snapshot(env, info: Optional[Mapping[str, Any]] = None) -> Dict[str, Any]:
    """Aggregate ctx.info subsystems into one exportable JSON document."""
    payload = dict(info or {})
    combat = env.system_configs.get_combat()
    step = int(payload.get("current_step", getattr(env, "current_step", 0)))
    sim_time = round(step * float(getattr(env, "time_interval", 0.0)), 4)

    snapshot: Dict[str, Any] = {
        "schema_version": CLUSTER_SNAPSHOT_SCHEMA_VERSION,
        "step": step,
        "step_index": step,
        "sim_time": sim_time,
        "scenario": getattr(env, "config_name", ""),
        "features_enabled": env.get_system_status().get("features_enabled", {}),
        "cluster": _build_cluster_block(combat, payload),
        "agents": _build_agents_array(env, payload),
        "missiles": _build_missiles_array(env),
        "geo_origin": {
            # BaseEnv exposes center_*; prefer it so Web NEU→LLA path viz matches the map.
            "lon": float(getattr(env, "center_lon", getattr(env, "lon0", 120.0))),
            "lat": float(getattr(env, "center_lat", getattr(env, "lat0", 60.0))),
            "alt": float(getattr(env, "center_alt", getattr(env, "alt0", 0.0))),
        },
        "execution_metrics": _aggregate_execution_metrics(payload),
        "cluster_metrics": payload.get("cluster_metrics") or {},
        "engagement_rule": getattr(combat, "engagement_rule", "WEAPONS_FREE"),
        "comm_max_range_m": float(getattr(combat, "comm_max_range_m", 200000.0)),
    }

    for key in SNAPSHOT_INFO_KEYS:
        value = payload.get(key)
        if value is not None:
            snapshot[key] = value

    if hasattr(env, "_weapon_system"):
        snapshot["remaining_missiles"] = env._weapon_system.get_remaining_missiles()

    mission_geometry = getattr(getattr(env, "config", None), "mission_geometry", None)
    if mission_geometry is not None:
        snapshot["mission_geometry"] = mission_geometry

    overlay_summary = getattr(env, "_session_overlay_summary", None)
    if overlay_summary:
        snapshot["session_overlay"] = overlay_summary

    step_events = payload.get("step_events")
    if step_events:
        snapshot["step_events"] = step_events

    for key in (
        "coverage_grid_cells",
        "cluster_coverage_grid_cells",
        "cluster_mission_progress",
        "cluster_orchestration",
        "cluster_patrol_routes_by_agent",
        "departure_points",
        "cluster_mission_complete",
        "cluster_objectives_met",
        "cluster_rtb_progress",
        "cluster_restrike_pending",
        "cluster_targets_destroyed",
        "cluster_targets_alive",
        "cluster_bda_complete",
    ):
        value = payload.get(key)
        if value is not None:
            snapshot[key] = value

    return snapshot


def count_snapshot_entries(snapshot: Mapping[str, Any]) -> int:
    """Count top-level snapshot fields (acceptance: >20 information entries)."""
    return len(snapshot)
