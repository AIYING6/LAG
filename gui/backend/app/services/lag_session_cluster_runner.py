"""
LAG 集群仿真桥接：Web 仅通过 clustercontrol.SessionRunner 步进（验收红线）。

实现 CAC ClusterJSBSimRunner 的子集 API，供 cluster.py 与 BattlefieldCommandPage 复用。
"""

from __future__ import annotations

import logging
import math
import secrets
import threading
import time
from copy import deepcopy
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

from app.api.v1.websocket import broadcast_battlefield_state, broadcast_sync
from app.services.lag_snapshot_ws_adapter import (
    build_session_overlay_from_task,
    cluster_snapshot_to_ws_state,
    json_safe_float,
    merge_search_session_overlay,
    normalize_cluster_phase,
    _sanitize_float_tree,
)
from envs.JSBSim.systems.cluster_control.mission_profiles import friendly_coalition_for_preset
from clustercontrol.formation_plan_ops import export_friendly_sub_formations
from clustercontrol.overlay import default_search_overlay
from clustercontrol.session import SessionRunner

logger = logging.getLogger(__name__)

DEFAULT_SCENARIO = "3v3/NoWeapon/ClusterSearchUAV"

_TRACK_STRIKE_SCENARIOS = {
    "open_loop": "5v5/NoWeapon/ClusterStrike_Open",
    "software_closed": "5v5/NoWeapon/ClusterStrike_Closed",
    "human_in_loop": "5v5/NoWeapon/ClusterStrike_Human",
}

_AVOIDANCE_SCENARIOS = {
    "open_loop": "5v5/NoWeapon/ClusterAvoidance_Open",
    "software_closed": "5v5/NoWeapon/ClusterAvoidance_Closed",
    "human_in_loop": "5v5/NoWeapon/ClusterAvoidance_Human",
}

# Web avoidance keeps aircraft/patrol/goal/threats on one altitude plane.
# YAML goals are often 6000 m while takeoff anchors near 800 m.
AVOIDANCE_PLAN_ALT_M = 800.0


def _scenario_for_preset(preset_mission_type: str, decision_mode: str) -> str:
    """Pick base YAML for the preset task template."""
    preset = str(preset_mission_type).strip().lower()
    mode = str(decision_mode).strip().lower()
    if preset == "track_strike":
        return _TRACK_STRIKE_SCENARIOS.get(mode, _TRACK_STRIKE_SCENARIOS["human_in_loop"])
    if preset == "cluster_avoidance":
        return _AVOIDANCE_SCENARIOS.get(mode, _AVOIDANCE_SCENARIOS["software_closed"])
    return DEFAULT_SCENARIO


def _bbox_center_lla(operational_bbox: Dict[str, float]) -> tuple[float, float, float]:
    lon0 = (float(operational_bbox["min_lon"]) + float(operational_bbox["max_lon"])) / 2.0
    lat0 = (float(operational_bbox["min_lat"]) + float(operational_bbox["max_lat"])) / 2.0
    return lon0, lat0, 0.0


def _lla_to_neu_list(
    lat: float,
    lon: float,
    alt_m: float,
    lon0: float,
    lat0: float,
    alt0: float = 0.0,
) -> List[float]:
    from envs.JSBSim.utils.utils import LLA2NEU

    n, e, u = LLA2NEU(float(lon), float(lat), float(alt_m), lon0, lat0, alt0)
    return [float(n), float(e), float(u)]


def _bearing_deg(lat0: float, lon0: float, lat1: float, lon1: float) -> float:
    """Initial bearing from (lat0,lon0) to (lat1,lon1), degrees [0, 360)."""
    phi1 = math.radians(lat0)
    phi2 = math.radians(lat1)
    dlon = math.radians(lon1 - lon0)
    y = math.sin(dlon) * math.cos(phi2)
    x = math.cos(phi1) * math.sin(phi2) - math.sin(phi1) * math.cos(phi2) * math.cos(dlon)
    return (math.degrees(math.atan2(y, x)) + 360.0) % 360.0


def _anchor_avoidance_aircraft_to_patrol(
    aircraft_configs: Optional[Dict[str, Dict[str, Any]]],
    patrol_waypoints: List[Dict[str, float]],
    *,
    alt_m: float = 800.0,
) -> Optional[Dict[str, Dict[str, Any]]]:
    """Place red aircraft at patrol start, heading toward the next waypoint."""
    if not aircraft_configs or not patrol_waypoints:
        return aircraft_configs
    wp0 = patrol_waypoints[0]
    wp1 = patrol_waypoints[1] if len(patrol_waypoints) > 1 else wp0
    lat0 = float(wp0.get("lat", 0.0))
    lon0 = float(wp0.get("lon", 0.0))
    heading = _bearing_deg(
        lat0,
        lon0,
        float(wp1.get("lat", lat0)),
        float(wp1.get("lon", lon0)),
    )
    # Seed a wedge-like footprint (~250 m) so they don't spawn stacked.
    meter_lat = 1.0 / 111_320.0
    meter_lon = 1.0 / max(1e-6, 111_320.0 * math.cos(math.radians(lat0)))
    cross_hdg = math.radians(heading + 90.0)
    along_hdg = math.radians(heading)

    out = deepcopy(aircraft_configs)
    red_uids = sorted(
        uid for uid, cfg in out.items()
        if str((cfg or {}).get("color", "")).lower() == "red"
    )
    spacing_m = 250.0
    for index, uid in enumerate(red_uids):
        cfg = out[uid]
        if not isinstance(cfg, dict):
            continue
        # Match rail-follow wedge: leader at WP0; wingmen trail + left/right.
        if index == 0:
            along_m, cross_m = 0.0, 0.0
        else:
            wi = index - 1
            angle = math.radians(min(30 + 15 * wi, 75))
            offset = (wi + 1) * spacing_m
            along_m = -offset * math.cos(angle)
            cross_m = (-1.0 if wi % 2 == 0 else 1.0) * offset * math.sin(angle)
        init_state = dict(cfg.get("init_state") or {})
        init_state["ic_lat_geod_deg"] = (
            lat0
            + (along_m * math.cos(along_hdg) + cross_m * math.cos(cross_hdg)) * meter_lat
        )
        init_state["ic_long_gc_deg"] = (
            lon0
            + (along_m * math.sin(along_hdg) + cross_m * math.sin(cross_hdg)) * meter_lon
        )
        init_state["ic_h_sl_ft"] = float(alt_m) / 0.3048
        init_state["ic_psi_true_deg"] = heading
        init_state.setdefault("ic_u_fps", 250.0)
        cfg["init_state"] = init_state
        out[uid] = cfg
    # Keep blue spawn lat/lon from the task config; only sync altitude to the plan plane.
    for uid, cfg in out.items():
        if not isinstance(cfg, dict):
            continue
        if str(cfg.get("color", "")).lower() != "blue":
            continue
        init_state = dict(cfg.get("init_state") or {})
        init_state["ic_h_sl_ft"] = float(alt_m) / 0.3048
        init_state.setdefault("ic_u_fps", 250.0)
        cfg["init_state"] = init_state
        out[uid] = cfg
    return out


def _densify_neu_route(route: List[List[float]], spacing_m: float = 350.0) -> List[List[float]]:
    """Insert waypoints along each segment so early WP capture stays on the drawn polyline."""
    if len(route) < 2:
        return [list(pt) for pt in route]
    out: List[List[float]] = [list(route[0])]
    spacing = max(80.0, float(spacing_m))
    for i in range(len(route) - 1):
        a = route[i]
        b = route[i + 1]
        dx = float(b[0]) - float(a[0])
        dy = float(b[1]) - float(a[1])
        dz = float(b[2]) - float(a[2]) if len(a) > 2 and len(b) > 2 else 0.0
        length = math.hypot(dx, dy)
        if length < 1.0:
            out.append(list(b))
            continue
        steps = max(1, int(math.ceil(length / spacing)))
        for k in range(1, steps + 1):
            t = k / steps
            out.append([
                float(a[0]) + dx * t,
                float(a[1]) + dy * t,
                float(a[2] if len(a) > 2 else 0.0) + dz * t,
            ])
    return out


def _build_avoidance_patrol_routes(
    patrol_waypoints: List[Dict[str, float]],
    operational_bbox: Dict[str, float],
    formations_plan: Optional[List[Dict[str, Any]]],
    aircraft_configs: Optional[Dict[str, Dict[str, Any]]],
    *,
    alt_m: float = 800.0,
) -> Dict[str, List[List[float]]]:
    """Convert Web lat/lon patrol points to NEU patrol_routes keyed by formation/leader/members."""
    if not patrol_waypoints or not operational_bbox:
        return {}
    lon0, lat0, alt0 = _bbox_center_lla(operational_bbox)
    route = [
        _lla_to_neu_list(
            float(wp.get("lat", lat0)),
            float(wp.get("lon", lon0)),
            float(wp.get("alt", alt_m) or alt_m),
            lon0,
            lat0,
            alt0,
        )
        for wp in patrol_waypoints
    ]
    if len(route) < 2:
        return {}
    route = _densify_neu_route(route, spacing_m=350.0)
    keys: List[str] = []
    for plan in formations_plan or []:
        fid = str(plan.get("formation_id") or plan.get("sub_id") or "").strip()
        leader = str(plan.get("leader_id") or "").strip()
        if fid:
            keys.append(fid)
        if leader:
            keys.append(leader)
        for mid in plan.get("member_ids") or []:
            mid_s = str(mid or "").strip()
            if mid_s:
                keys.append(mid_s)
    if not keys and aircraft_configs:
        for uid, cfg in aircraft_configs.items():
            if str(cfg.get("color", "")).lower() != "red":
                continue
            fid = str(cfg.get("formation_id") or "").strip()
            if fid:
                keys.append(fid)
            keys.append(str(uid))
    if not keys:
        keys = ["red_a"]
    return {key: [list(pt) for pt in route] for key in dict.fromkeys(keys)}


def _typical_threat_radius_m(
    threat_zones: Optional[List[Dict[str, Any]]],
    *,
    default_m: float = 800.0,
) -> float:
    """Match blue keep-out radius to configured static threat footprints."""
    radii: List[float] = []
    for zone in threat_zones or []:
        if not isinstance(zone, dict):
            continue
        raw = zone.get("radius", zone.get("radius_m", zone.get("radiusM")))
        try:
            value = float(raw)
        except (TypeError, ValueError):
            continue
        if math.isfinite(value) and value > 0.0:
            radii.append(value)
    if not radii:
        return float(default_m)
    radii.sort()
    return float(radii[len(radii) // 2])


def _build_avoidance_threat_zones(
    threat_zones: Optional[List[Dict[str, Any]]],
    operational_bbox: Dict[str, float],
    *,
    alt_m: float = 6000.0,
) -> List[Dict[str, Any]]:
    if not threat_zones or not operational_bbox:
        return []
    lon0, lat0, alt0 = _bbox_center_lla(operational_bbox)
    out: List[Dict[str, Any]] = []
    for zone in threat_zones:
        if not isinstance(zone, dict):
            continue
        lat = zone.get("lat")
        lon = zone.get("lon")
        if lat is None or lon is None:
            continue
        # Match Web CLUSTER_DEFAULT_THREAT_ZONE_RADIUS_M (800). Old 3000 m fallback
        # silently sealed map-visible gaps between small SAM footprints.
        raw_radius = zone.get("radius", zone.get("radius_m", zone.get("radiusM", 800.0)))
        try:
            radius_m = float(raw_radius if raw_radius is not None else 800.0)
        except (TypeError, ValueError):
            radius_m = 800.0
        if not math.isfinite(radius_m) or radius_m <= 0.0:
            radius_m = 800.0
        out.append({
            "center": _lla_to_neu_list(float(lat), float(lon), alt_m, lon0, lat0, alt0),
            "radius": radius_m,
            "threat_level": float(zone.get("threat_level", 0.8) or 0.8),
            "source_id": str(zone.get("id") or zone.get("source_id") or ""),
            "is_dynamic": False,
            # Cover takeoff climb through cruise so altitude gating does not
            # silently drop threats, and does not leave a thin band around 800 m.
            "half_height_m": float(zone.get("half_height_m", 20000.0) or 20000.0),
            "min_alt_m": float(zone.get("min_alt_m", -1000.0)),
            "max_alt_m": float(zone.get("max_alt_m", 20000.0)),
        })
    return out


def _default_detection_info(task_id: int) -> Dict[str, Any]:
    return {
        "task_id": task_id,
        "detection_enabled": True,
        "recognition_enabled": True,
        "detection_range_m": 10000.0,
        "detection_range_km": 10.0,
        "detection_capacity": 10,
        "position_error_spec": {"min": -1.0, "max": 1.0, "unit": "m"},
        "fine_position_error_spec": {"min": -0.5, "max": 0.5, "unit": "m"},
        "velocity_error_spec": {"min": -0.5, "max": 0.5, "unit": "m/s"},
        "detected_count": 0,
        "targets": [],
    }


def _default_mesh_network_status(task_id: int) -> Dict[str, Any]:
    return {
        "task_id": task_id,
        "mesh_mode": "decentralized",
        "active_nodes": 0,
        "active_links": 0,
        "avg_latency_ms": 0.0,
        "datalink_loss_count": 0,
        "auto_reposition_enabled": True,
    }


def _iter_sensor_contacts(snapshot: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Flatten per-agent sensor contact dicts from a cluster snapshot."""
    out: List[Dict[str, Any]] = []
    sensors = snapshot.get("sensors") or {}
    if not isinstance(sensors, dict):
        return out
    for block in sensors.values():
        if not isinstance(block, dict):
            continue
        radar_raw = block.get("radar") if isinstance(block.get("radar"), dict) else {}
        for contact in list(radar_raw.get("contacts") or block.get("contacts") or []):
            if isinstance(contact, dict):
                out.append(contact)
    return out


def _sample_range(spec: Dict[str, Any], default_half: float = 1.0) -> Tuple[float, float]:
    lo = json_safe_float(spec.get("min"), -default_half)
    hi = json_safe_float(spec.get("max"), default_half)
    if hi < lo:
        lo, hi = hi, lo
    return lo, hi


def _pick_error_component(payload: Any, *keys: str) -> Optional[float]:
    if not isinstance(payload, dict):
        return None
    for key in keys:
        if key in payload and payload[key] is not None:
            return json_safe_float(payload[key], 0.0)
    return None


def _step_unit(step: int, target_uid: str, salt: str) -> float:
    """Match perception/measurement.py: errors evolve with sim step."""
    h = (int(step) * 9973) & 0xFFFFFFFF
    for ch in f"{target_uid}:{salt}":
        h = (h * 131 + ord(ch)) & 0xFFFFFFFF
    return (h % 10000) / 10000.0


def _step_uniform(step: int, target_uid: str, salt: str, lo: float, hi: float, ndigits: int = 3) -> float:
    if abs(hi - lo) < 1e-12:
        return round(lo, ndigits)
    return round(lo + (hi - lo) * _step_unit(step, target_uid, salt), ndigits)


def _normalize_measurement_errors(
    raw: Optional[Dict[str, Any]],
    *,
    pos_spec: Dict[str, Any],
    fine_spec: Dict[str, Any],
    vel_spec: Dict[str, Any],
    step: int = 0,
    target_uid: str = "target",
) -> Dict[str, Dict[str, float]]:
    """Map contact errors to Web schema; if missing, resample each sim step within specs."""
    raw = raw or {}
    pe = raw.get("position_error") if isinstance(raw.get("position_error"), dict) else {}
    fpe = raw.get("fine_position_error") if isinstance(raw.get("fine_position_error"), dict) else {}
    ve = raw.get("velocity_error") if isinstance(raw.get("velocity_error"), dict) else {}

    dx = _pick_error_component(pe, "x", "east_m", "lon", "e")
    dy = _pick_error_component(pe, "y", "north_m", "lat", "n")
    dz = _pick_error_component(fpe, "z", "up_m", "alt", "u")
    dvx = _pick_error_component(ve, "vx", "east_mps", "east_m", "x")
    dvy = _pick_error_component(ve, "vy", "north_mps", "north_m", "y")
    dvz = _pick_error_component(ve, "vz", "up_mps", "up_m", "z")

    has_real = any(
        v is not None and abs(float(v)) > 1e-9
        for v in (dx, dy, dz, dvx, dvy, dvz)
    )
    if has_real:
        dx = 0.0 if dx is None else float(dx)
        dy = 0.0 if dy is None else float(dy)
        dz = 0.0 if dz is None else float(dz)
        dvx = 0.0 if dvx is None else float(dvx)
        dvy = 0.0 if dvy is None else float(dvy)
        dvz = 0.0 if dvz is None else float(dvz)
    else:
        # Contact noise absent/disabled: still evolve with step so overlay is not static.
        pos_lo, pos_hi = _sample_range(pos_spec, 1.0)
        fine_lo, fine_hi = _sample_range(fine_spec, 0.5)
        vel_lo, vel_hi = _sample_range(vel_spec, 0.5)
        dx = _step_uniform(step, target_uid, "dx", pos_lo, pos_hi)
        dy = _step_uniform(step, target_uid, "dy", pos_lo, pos_hi)
        dz = _step_uniform(step, target_uid, "dz", fine_lo, fine_hi)
        dvx = _step_uniform(step, target_uid, "dvx", vel_lo, vel_hi)
        dvy = _step_uniform(step, target_uid, "dvy", vel_lo, vel_hi)
        dvz = _step_uniform(step, target_uid, "dvz", vel_lo, vel_hi)

    return {
        "position_error": {"x": round(dx, 3), "y": round(dy, 3)},
        "fine_position_error": {"z": round(dz, 3)},
        "velocity_error": {"vx": round(dvx, 3), "vy": round(dvy, 3), "vz": round(dvz, 3)},
    }


def _errors_by_target_from_snapshot(snapshot: Dict[str, Any]) -> Dict[str, Dict[str, Any]]:
    """Best-effort map target_uid → raw measurement error dict from sensor contacts."""
    by_uid: Dict[str, Dict[str, Any]] = {}
    for contact in _iter_sensor_contacts(snapshot):
        uid = contact.get("target_uid")
        if not uid:
            continue
        uid_s = str(uid)
        candidate = {
            "position_error": contact.get("position_error") or {},
            "fine_position_error": contact.get("fine_position_error") or {},
            "velocity_error": contact.get("velocity_error") or {},
        }
        prev = by_uid.get(uid_s)
        if prev is None:
            by_uid[uid_s] = candidate
            continue
        prev_mag = sum(
            abs(json_safe_float(v, 0.0))
            for block in prev.values()
            if isinstance(block, dict)
            for v in block.values()
        )
        new_mag = sum(
            abs(json_safe_float(v, 0.0))
            for block in candidate.values()
            if isinstance(block, dict)
            for v in block.values()
        )
        if new_mag > prev_mag:
            by_uid[uid_s] = candidate
    return by_uid


def _detection_specs_from_snapshot(snapshot: Dict[str, Any], defaults: Dict[str, Any]) -> Dict[str, Any]:
    """Pull error-bound specs from the first sensor block that declares them."""
    specs = {
        "position_error_spec": dict(defaults.get("position_error_spec") or {}),
        "fine_position_error_spec": dict(defaults.get("fine_position_error_spec") or {}),
        "velocity_error_spec": dict(defaults.get("velocity_error_spec") or {}),
        "detection_range_m": json_safe_float(defaults.get("detection_range_m"), 10000.0),
        "detection_capacity": int(defaults.get("detection_capacity") or 10),
    }
    sensors = snapshot.get("sensors") or {}
    if not isinstance(sensors, dict):
        return specs
    for block in sensors.values():
        if not isinstance(block, dict):
            continue
        if block.get("position_error_spec"):
            specs["position_error_spec"] = dict(block["position_error_spec"])
        if block.get("fine_position_error_spec"):
            specs["fine_position_error_spec"] = dict(block["fine_position_error_spec"])
        if block.get("velocity_error_spec"):
            specs["velocity_error_spec"] = dict(block["velocity_error_spec"])
        if block.get("detection_range_m"):
            specs["detection_range_m"] = json_safe_float(block["detection_range_m"], specs["detection_range_m"])
        if block.get("track_capacity"):
            specs["detection_capacity"] = int(block["track_capacity"] or specs["detection_capacity"])
        if block.get("position_error_spec") or block.get("detection_range_m"):
            break
    return specs


def _live_radar_contact_uids_from_snapshot(
    snapshot: Dict[str, Any],
    blue_uids: set[str],
) -> set[str]:
    """Blue UIDs currently in a friendly radar FOV contact list."""
    contacts: set[str] = set()
    sensors = snapshot.get("sensors") or {}
    if not isinstance(sensors, dict):
        return contacts
    for block in sensors.values():
        if not isinstance(block, dict):
            continue
        radar_raw = block.get("radar") if isinstance(block.get("radar"), dict) else {}
        for contact in list(radar_raw.get("contacts") or block.get("contacts") or []):
            if not isinstance(contact, dict):
                continue
            uid = contact.get("target_uid")
            if uid and str(uid) in blue_uids:
                contacts.add(str(uid))
        for uid in radar_raw.get("tracked_uids") or []:
            if uid and str(uid) in blue_uids:
                contacts.add(str(uid))
    return contacts


def _haversine_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Great-circle distance in meters between two WGS84 points."""
    r = 6371000.0
    p1 = math.radians(lat1)
    p2 = math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlmb = math.radians(lon2 - lon1)
    a = math.sin(dphi / 2.0) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dlmb / 2.0) ** 2
    return 2.0 * r * math.asin(min(1.0, math.sqrt(a)))


def _contact_range_by_target(snapshot: Dict[str, Any]) -> Dict[str, float]:
    """Best (minimum) sensor-reported range_m per target_uid."""
    by_uid: Dict[str, float] = {}
    for contact in _iter_sensor_contacts(snapshot):
        uid = contact.get("target_uid")
        if not uid:
            continue
        range_m = contact.get("range_m", contact.get("distance_m", contact.get("range")))
        if range_m is None:
            continue
        value = json_safe_float(range_m, float("nan"))
        if not math.isfinite(value) or value < 0.0:
            continue
        uid_s = str(uid)
        prev = by_uid.get(uid_s)
        if prev is None or value < prev:
            by_uid[uid_s] = value
    return by_uid


def _friendly_observer_llas(agents: List[Any]) -> List[Tuple[float, float, float]]:
    """Red/friendly observer geodetic positions for range fallback."""
    observers: List[Tuple[float, float, float]] = []
    for agent in agents:
        if not isinstance(agent, dict):
            continue
        if str(agent.get("color", "")).lower() != "red":
            continue
        if not agent.get("alive", True):
            continue
        geodetic = agent.get("geodetic") or [0.0, 0.0, 0.0]
        parts = (list(geodetic) + [0.0, 0.0, 0.0])[:3]
        try:
            lon = float(parts[0])
            lat = float(parts[1])
            alt = float(parts[2])
        except (TypeError, ValueError):
            continue
        if not (math.isfinite(lat) and math.isfinite(lon)):
            continue
        observers.append((lat, lon, alt if math.isfinite(alt) else 0.0))
    return observers


def _nearest_observer_range_m(
    lat: float,
    lon: float,
    alt: float,
    observers: List[Tuple[float, float, float]],
) -> Optional[float]:
    if not observers:
        return None
    best: Optional[float] = None
    for olat, olon, oalt in observers:
        ground = _haversine_m(lat, lon, olat, olon)
        dz = float(alt) - float(oalt)
        slant = math.sqrt(ground * ground + dz * dz)
        if best is None or slant < best:
            best = slant
    return best


def _dynamic_recognition_confidence(
    *,
    recognized: bool,
    range_m: Optional[float],
    detection_range_m: float,
    position_error: Optional[Dict[str, Any]] = None,
    fine_position_error: Optional[Dict[str, Any]] = None,
) -> float:
    """EO-style confidence: closer range + smaller measurement error → higher score."""
    id_range = max(float(detection_range_m or 10000.0), 1.0)
    if range_m is not None and math.isfinite(float(range_m)) and float(range_m) >= 0.0:
        # Match envs/.../eo_sensor.py: clip(1 - d/R, lo, hi)
        ratio = 1.0 - float(range_m) / id_range
        if recognized:
            base = max(0.55, min(0.98, ratio if ratio > 0.0 else 0.55))
        else:
            base = max(0.20, min(0.70, (ratio * 0.85) if ratio > 0.0 else 0.20))
    else:
        base = 0.78 if recognized else 0.42

    pe = position_error if isinstance(position_error, dict) else {}
    fpe = fine_position_error if isinstance(fine_position_error, dict) else {}
    err_mag = (
        abs(json_safe_float(pe.get("x"), 0.0))
        + abs(json_safe_float(pe.get("y"), 0.0))
        + abs(json_safe_float(fpe.get("z"), 0.0))
    )
    penalty = min(0.12, err_mag / 20.0)
    return round(max(0.05, min(0.99, base - penalty)), 2)


def _identified_uids_from_snapshot(snapshot: Dict[str, Any]) -> set[str]:
    """Resolve sticky identified blue UIDs: metrics → live radar → fusion picture.

    Product rule: radar FOV contact counts as identified (show recognition UI).
    """
    blue_uids = {
        str(agent.get("uid"))
        for agent in (snapshot.get("agents") or [])
        if str(agent.get("color", "")).lower() == "blue" and agent.get("uid")
    }
    identified: set[str] = set()

    metrics = snapshot.get("cluster_metrics") or {}
    explicit = metrics.get("identified_target_uids")
    if isinstance(explicit, list) and explicit:
        identified.update(str(uid) for uid in explicit if uid)

    # Live radar FOV contacts also count as identified for detection/recognition UI.
    identified |= _live_radar_contact_uids_from_snapshot(snapshot, blue_uids)

    if identified:
        return identified

    unified = snapshot.get("unified_picture") or {}
    if isinstance(unified, dict):
        for picture in unified.values():
            if not isinstance(picture, dict):
                continue
            for track in picture.get("tracks") or []:
                if not isinstance(track, dict):
                    continue
                uid = track.get("target_uid")
                if not uid or str(uid) not in blue_uids:
                    continue
                sources = [str(s).upper() for s in (track.get("sources") or [])]
                if sources and "RADAR" not in sources:
                    continue
                identified.add(str(uid))
    return identified


def _targets_from_snapshot(snapshot: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Build DetectionInfo targets from LAG cluster snapshot agents/metrics."""
    agents = snapshot.get("agents") or []
    identified_uids = _identified_uids_from_snapshot(snapshot)
    errors_by_uid = _errors_by_target_from_snapshot(snapshot)
    range_by_uid = _contact_range_by_target(snapshot)
    observers = _friendly_observer_llas(agents)
    defaults = _default_detection_info(0)
    specs = _detection_specs_from_snapshot(snapshot, defaults)
    detection_range_m = json_safe_float(specs.get("detection_range_m"), 10000.0)
    step = int(snapshot.get("step") or snapshot.get("current_step") or 0)
    targets: List[Dict[str, Any]] = []
    blue_agents = [
        agent
        for agent in agents
        if str(agent.get("color", "")).lower() == "blue" and agent.get("alive", True)
    ]
    for idx, agent in enumerate(blue_agents):
        uid = str(agent.get("uid") or f"blue-{idx}")
        geodetic = agent.get("geodetic") or [0.0, 0.0, 0.0]
        parts = (list(geodetic) + [0.0, 0.0, 0.0])[:3]
        if not all(math.isfinite(float(v)) for v in parts[:2]):
            continue
        lon = json_safe_float(parts[0])
        lat = json_safe_float(parts[1])
        alt = json_safe_float(parts[2])
        velocity = agent.get("velocity") or [0.0, 0.0, 0.0]
        vx = json_safe_float(velocity[0] if len(velocity) > 0 else 0.0)
        vy = json_safe_float(velocity[1] if len(velocity) > 1 else 0.0)
        vz = json_safe_float(velocity[2] if len(velocity) > 2 else 0.0)
        speed = json_safe_float((vx * vx + vy * vy + vz * vz) ** 0.5)
        recognized = uid in identified_uids
        errors = _normalize_measurement_errors(
            errors_by_uid.get(uid),
            pos_spec=specs["position_error_spec"],
            fine_spec=specs["fine_position_error_spec"],
            vel_spec=specs["velocity_error_spec"],
            step=step,
            target_uid=uid,
        )
        range_m = range_by_uid.get(uid)
        if range_m is None:
            range_m = _nearest_observer_range_m(lat, lon, alt, observers)
        confidence = _dynamic_recognition_confidence(
            recognized=recognized,
            range_m=range_m,
            detection_range_m=detection_range_m,
            position_error=errors.get("position_error"),
            fine_position_error=errors.get("fine_position_error"),
        )
        targets.append(
            {
                "target_id": uid,
                "position": {"lat": lat, "lon": lon, "alt": alt},
                "velocity": {"vx": vx, "vy": vy, "speed": speed},
                "position_error": errors["position_error"],
                "fine_position_error": errors["fine_position_error"],
                "velocity_error": errors["velocity_error"],
                "target_type": str(agent.get("aircraft_type") or "unknown"),
                "confidence": confidence,
                "recognized": recognized,
            }
        )
    return targets


@dataclass
class LagSessionWorker:
    task_id: int
    mission_id: str
    runner: SessionRunner
    thread: threading.Thread
    stop_event: threading.Event
    pause_event: threading.Event
    lock: threading.Lock = field(default_factory=threading.Lock)
    meta: Dict[str, Any] = field(default_factory=dict)
    last_state: Dict[str, Any] = field(default_factory=dict)
    time_scale: float = 1.0
    task_state: str = "running"
    phase: str = "patrol"
    patrol_index: int = 0


class LagSessionClusterRunner:
    """SessionRunner-backed cluster simulation for CAC GUI."""

    def __init__(self) -> None:
        self._workers: Dict[int, LagSessionWorker] = {}
        self._lock = threading.Lock()
        self._terminal_callback = None

    def set_terminal_callback(self, callback) -> None:
        """callback(task_id: int, state: str, phase: Optional[str]) -> None"""
        self._terminal_callback = callback

    def _notify_terminal(self, task_id: int, state: str, phase: Optional[str] = None) -> None:
        cb = self._terminal_callback
        if cb is None:
            return
        try:
            cb(int(task_id), str(state), phase)
        except Exception:
            logger.debug("terminal callback failed task=%s state=%s", task_id, state, exc_info=True)

    def start_task(
        self,
        *,
        task_id: int,
        mission_id: str,
        formation_type: str,
        execution_mode: str,
        preset_mission_type: str = "search",
        decision_mode: str = "software_closed",
        time_scale: float,
        patrol_waypoints: List[Dict[str, float]],
        operational_bbox: Dict[str, float],
        aircraft_configs: Optional[Dict[str, Dict[str, Any]]],
        force_config: Optional[Dict[str, Any]],
        threat_zones: Optional[List[Dict[str, Any]]] = None,
        auto_avoid_threat_zones: bool = True,
        cluster_config: Any = None,
        formations_plan: Optional[List[Dict[str, Any]]] = None,
        search_route_mode: Optional[str] = None,
        avoidance_path_algorithm: str = "weighted_astar",
        strike_tracking_algorithm: str = "lead_pursuit",
        opponent_behavior: str = "strike_game",
    ) -> None:
        self.stop_task(task_id)
        try:
            from app.services.cluster_trajectory_service import cluster_trajectory_service

            cluster_trajectory_service.reset(task_id)
        except Exception:
            logger.debug("trajectory reset failed task=%s", task_id, exc_info=True)
        preset = str(preset_mission_type or "search").strip().lower()
        # 避障：红方锚到巡逻线；蓝方保留前端配置的敌方飞机（动态威胁来源）。
        if preset == "cluster_avoidance" and isinstance(aircraft_configs, dict):
            aircraft_configs = _anchor_avoidance_aircraft_to_patrol(
                aircraft_configs,
                patrol_waypoints,
                alt_m=AVOIDANCE_PLAN_ALT_M,
            )
        overlay = build_session_overlay_from_task(
            operational_bbox=operational_bbox,
            preset_mission_type=preset,
            decision_mode=decision_mode,
            formations_plan=formations_plan,
            force_config=force_config,
            aircraft_configs=aircraft_configs,
            search_route_mode=search_route_mode,
        )
        # A recorded per-run seed makes opponent variation visible without
        # sacrificing reproducibility when diagnosing a task.
        overlay["enemy_random_seed"] = secrets.randbelow(2**31 - 1)
        if preset == "cluster_avoidance":
            # 不用搜索区 mission_geometry（会触发 EO/雷达传感器栈）。
            overlay.pop("mission_geometry", None)
            overlay["disable_search_sensor_stack"] = True

            # 动态威胁来自感知或运行中注入；不启用搜索专用 EO 栈。
            overlay["enable_sensor_system"] = True
            overlay["enable_communication"] = True
            overlay["enable_situation_awareness"] = True
            overlay["recognition_enabled"] = False

            overlay["enable_path_planning"] = True
            overlay["path_planning_mode"] = "threat_avoidance"
            overlay["avoidance_path_algorithm"] = str(
                avoidance_path_algorithm or "weighted_astar"
            )
            # Soft keep-out used by planners to seal map-visible gaps.
            # Reduce to better match demo corridor widths (avoid false "no path" failures).
            overlay["avoidance_safety_margin_m"] = 100.0
            overlay["avoidance_tracking_error_margin_m"] = 50.0
            # Closed-loop replans run on the simulation worker.  Use a bounded
            # coarse search so a dynamic threat cannot visibly stall the stream.
            overlay["avoidance_grid_resolution_m"] = 1000.0
            overlay["avoidance_max_iterations"] = 2500
            overlay["avoidance_planning_padding_m"] = 3500.0
            overlay["avoidance_replan_min_interval_steps"] = 30
            overlay["avoidance_replan_emergency_lookahead_m"] = 800.0
            # Blue movement far from the red formation is informational; do
            # not churn the global path until the encounter is approaching.
            overlay["avoidance_dynamic_replan_trigger_distance_m"] = 2500.0
            # Web demo: plan ASAP after airborne so the blue path appears on the map.
            overlay["avoidance_formation_stable_steps"] = 1
            overlay["avoidance_max_formation_dispersion_m"] = 8000.0
            overlay["avoidance_form_up_timeout_steps"] = 900
            # Open-loop: pre-mission static/runtime threats only.
            # Closed/human: Web runtime threats + situation (enemy/missile) bubbles.
            overlay["path_use_situation_threats"] = False
            mode_key = str(decision_mode or "").strip().lower()
            overlay["avoidance_use_situation_threats"] = mode_key in (
                "software_closed",
                "human_in_loop",
            )
            overlay["command_path_planning_linkage"] = False

            # 唯一低层引导：BaseEnv rule_only → MissionGuidance。
            overlay["flight_mode"] = "rule_only"
            overlay["enable_action_blender"] = False
            overlay["enable_mission_guidance"] = False

            overlay["enable_formation_system"] = True
            overlay["enable_dynamic_formation"] = True
            overlay["formation_type"] = formation_type or "wedge"
            overlay["formation_target_spacing_m"] = 250
            overlay["altitude_limit"] = 50
            overlay["engagement_rule"] = "WEAPONS_HOLD"

            overlay["fleet"] = {
                "red_count": int((force_config or {}).get("red", {}).get("aircraft_count", 12) or 12),
                "blue_count": int((force_config or {}).get("blue", {}).get("aircraft_count", 0) or 0),
            }
            # Keep aircraft / patrol / goal / threats on one altitude plane so
            # planners do not fail vertical_rate_limit (YAML goal is often 6000 m).
            patrol_routes = _build_avoidance_patrol_routes(
                patrol_waypoints,
                operational_bbox,
                formations_plan,
                aircraft_configs,
                alt_m=AVOIDANCE_PLAN_ALT_M,
            )
            if patrol_routes:
                overlay["patrol_routes"] = patrol_routes
                first_route = next(iter(patrol_routes.values()))
                if first_route:
                    overlay["avoidance_goal_neu"] = list(first_route[-1][:3])
            threat_neu = _build_avoidance_threat_zones(
                threat_zones,
                operational_bbox,
                alt_m=AVOIDANCE_PLAN_ALT_M,
            )
            if threat_neu:
                overlay["threat_zones"] = threat_neu
            # Blue keep-out radius matches static threat footprint (Web default 800 m).
            threat_radius_m = _typical_threat_radius_m(threat_zones, default_m=800.0)
            overlay["avoidance_air_threat_radius_m"] = threat_radius_m
            overlay["avoidance_missile_threat_radius_m"] = threat_radius_m
            # Blue hunts red (search → sticky track); red replans around static + blue bubbles.
            blue_count = int(overlay["fleet"]["blue_count"])
            if blue_count > 0:
                selected_behavior = str(opponent_behavior or "strike_game").strip().lower()
                # Keep the avoidance UI/API contract to the two supported
                # controllers, including legacy requests that still send
                # the removed maneuver option.
                if selected_behavior not in ("strike_game", "hybrid_maneuver"):
                    selected_behavior = "hybrid_maneuver"
                overlay["enemy_behavior"] = selected_behavior
                overlay["avoidance_blue_detect_range_m"] = 15000.0
                if overlay.get("avoidance_use_situation_threats"):
                    overlay["avoidance_blue_track_use_truth"] = True
                    overlay["avoidance_prediction_horizon_s"] = 6.0
                    overlay["avoidance_prediction_samples"] = 3
            else:
                overlay["enemy_behavior"] = "none"
            # Anchor red to patrol; blue keep configured spawn. Enable radars when blue hunts.
            if isinstance(overlay.get("aircraft_configs"), dict):
                anchored = _anchor_avoidance_aircraft_to_patrol(
                    overlay["aircraft_configs"],
                    patrol_waypoints,
                    alt_m=AVOIDANCE_PLAN_ALT_M,
                )
                if isinstance(anchored, dict):
                    overlay["aircraft_configs"] = anchored
                for uid, cfg in overlay["aircraft_configs"].items():
                    if not isinstance(cfg, dict):
                        continue
                    color = str(cfg.get("color", "")).lower()
                    if blue_count > 0:
                        cfg["radar_enabled"] = True
                        cfg.setdefault("radar_model", "GENERIC")
                        if color == "blue":
                            cfg["enemy_control"] = selected_behavior
                    else:
                        cfg["radar_enabled"] = False
                        cfg.pop("radar_model", None)
                        cfg.pop("enemy_control", None)
            if not formations_plan:
                overlay.pop("formations", None)
        elif preset in ("search", "track_strike"):
            # 所有预设任务默认兵力：红蓝各 1 固+11 旋（共 12）
            search_defaults = default_search_overlay(
                red_count=int((force_config or {}).get("red", {}).get("aircraft_count", 12)),
                blue_count=int((force_config or {}).get("blue", {}).get("aircraft_count", 12)),
            )
            if preset == "track_strike":
                search_defaults["engagement_rule"] = (
                    "WEAPONS_HOLD" if decision_mode == "human_in_loop" else "WEAPONS_FREE"
                )
                search_defaults["cluster_preset"] = "track_strike"
                search_defaults["enable_auto_command_execution"] = True
                search_defaults["command_execute_for_leader"] = True
                search_defaults["command_execution_interval"] = 0.2
                # The game opponent needs an observable reaction window before
                # a missile resolves; legacy baselines retain the fast demo hit.
                search_defaults["missile_guaranteed_hit"] = str(opponent_behavior) != "strike_game"
                search_defaults["strike_tracking_algorithm"] = str(
                    strike_tracking_algorithm or "lead_pursuit"
                )
                # Maneuvering blues make open-loop frozen aim vs closed chase visible.
                # Track-strike defaults to a reactive blue tactical opponent;
                # the sidebar can still select each legacy baseline explicitly.
                search_defaults["enemy_behavior"] = str(
                    opponent_behavior if opponent_behavior and opponent_behavior != "maneuver" else "strike_game"
                )
                search_defaults["enable_path_planning"] = True
                search_defaults["path_planning_mode"] = "direct"
                search_defaults["command_path_planning_linkage"] = True
                mg = search_defaults.get("mission_geometry") or {}
                search_area = dict(mg.get("search_area") or {})
                search_area["width_km"] = max(float(search_area.get("width_km", 10.0) or 10.0), 18.0)
                search_area["height_km"] = max(float(search_area.get("height_km", 10.0) or 10.0), 18.0)
                patrol = dict(mg.get("patrol") or {})
                # Web search_route_mode wins; otherwise default strike patrol to parallel.
                patrol["route_mode"] = str(search_route_mode or "parallel").strip().lower() or "parallel"
                # Search ends because the scan fan finds a blue aircraft, not
                # because a demo timer expires.  The selected route therefore
                # owns the entire pre-detection phase.
                patrol["min_patrol_steps"] = 0
                identify = dict(mg.get("identify") or {})
                identify["require_all"] = False
                identify["track_confirm_steps"] = int(identify.get("track_confirm_steps", 1) or 1)
                identify["min_detect_steps"] = int(identify.get("min_detect_steps", 5) or 5)
                strike = dict(mg.get("strike") or {})
                strike.setdefault("min_restrike_interval_steps", 20)
                strike.setdefault("engage_range_m", 8000.0)
                strike.setdefault("approach_waypoints", 5)
                strike.setdefault("approach_replan_steps", 5)
                ml = dict(search_defaults.get("mission_lifecycle") or {})
                ml.update(
                    {
                        "rtb_arrival_radius_m": 1500.0,
                        "rtb_arrival_alt_tolerance_m": 250.0,
                        "rtb_arrival_max_speed_mps": 140.0,
                        "rtb_heading_tol_deg": 60.0,
                    }
                )
                search_defaults["mission_lifecycle"] = ml
                mg = {
                    **mg,
                    "search_area": search_area,
                    "patrol": patrol,
                    "identify": identify,
                    "strike": strike,
                }
                search_defaults["mission_geometry"] = mg
            else:
                # Plain search: lock full-area planning + selected algorithm so the
                # Web route_mode is visible and early gap-splits do not reopen
                # strip/local-pacing behaviour from older YAML defaults.
                mg = dict(search_defaults.get("mission_geometry") or {})
                patrol = dict(mg.get("patrol") or {})
                patrol["partition_mode"] = "full"
                if search_route_mode:
                    patrol["route_mode"] = str(search_route_mode).strip().lower() or patrol.get(
                        "route_mode", "lawnmower"
                    )
                gap = dict(mg.get("gap_replan") or {})
                gap.setdefault("min_coverage_before_split", 0.45)
                gap["split_cooldown_steps"] = max(int(gap.get("split_cooldown_steps") or 0), 80)
                mg["patrol"] = patrol
                mg["gap_replan"] = gap
                search_defaults["mission_geometry"] = mg
            overlay = merge_search_session_overlay(search_defaults, overlay)
            if opponent_behavior:
                overlay["enemy_behavior"] = (
                    "strike_game"
                    if preset == "track_strike" and str(opponent_behavior) == "maneuver"
                    else str(opponent_behavior)
                )
            if preset == "track_strike":
                # Apply after the final UI selection is normalized above.
                overlay["missile_guaranteed_hit"] = overlay.get("enemy_behavior") != "strike_game"
                # Do not let the generic 80 km radar identify every target at
                # time zero.  The red formation must cover the selected patrol
                # route until blue enters this finite forward scan sector.
                overlay["detection_min_range_m"] = 3000.0
                aircrafts = overlay.get("aircraft_configs")
                if isinstance(aircrafts, dict):
                    for cfg in aircrafts.values():
                        if not isinstance(cfg, dict):
                            continue
                        if str(cfg.get("color", "")).strip().lower() == "red":
                            cfg["radar_enabled"] = True
                            cfg["radar_model"] = "FIGHTER_SEARCH"
            if not formations_plan:
                overlay.pop("formations", None)
            overlay["_trace_task_id"] = task_id
        scenario_name = _scenario_for_preset(preset, decision_mode)
        runner = SessionRunner(
            scenario_name,
            preset_mission_type,
            decision_mode,
            session_overlay=overlay,
        )
        runner.start()
        stop_event = threading.Event()
        pause_event = threading.Event()
        pause_event.set()
        meta = {
            "mission_id": mission_id,
            "formation_type": formation_type,
            "execution_mode": execution_mode,
            "preset_mission_type": preset_mission_type,
            "decision_mode": decision_mode,
            "time_scale": max(0.25, min(8.0, float(time_scale or 1.0))),
            "patrol_waypoints": patrol_waypoints,
            "operational_bbox": operational_bbox,
            "threat_zones": deepcopy(threat_zones) if threat_zones else [],
            "aircraft_configs": deepcopy(aircraft_configs) if aircraft_configs else {},
            "phase": "patrol",
            "task_state": "running",
            "patrol_index": 0,
            "formations_plan": deepcopy(formations_plan) if formations_plan else [],
            "opponent_behavior": str(opponent_behavior or "maneuver"),
            "enemy_random_seed": int(overlay["enemy_random_seed"]),
        }
        worker = LagSessionWorker(
            task_id=task_id,
            mission_id=mission_id,
            runner=runner,
            thread=threading.Thread(
                target=self._run_loop,
                args=(task_id,),
                name=f"lag-session-{task_id}",
                daemon=True,
            ),
            stop_event=stop_event,
            pause_event=pause_event,
            meta=meta,
            time_scale=meta["time_scale"],
        )
        with self._lock:
            self._workers[task_id] = worker
        self._publish_state(worker, force=True)
        worker.thread.start()

    def stop_task(self, task_id: int, *, join_timeout: float = 5.0) -> None:
        with self._lock:
            worker = self._workers.pop(task_id, None)
        if worker is None:
            return
        worker.stop_event.set()
        worker.pause_event.set()
        if worker.thread.is_alive():
            # Keep this short: long A* must not run under worker.lock, and uvicorn
            # reload must not block the event loop for tens of seconds on join.
            worker.thread.join(timeout=max(0.5, float(join_timeout)))
        try:
            worker.runner.close()
        except Exception:
            logger.debug("close session runner failed task=%s", task_id, exc_info=True)

    def stop_all_tasks(self, *, join_timeout: float = 2.0) -> None:
        with self._lock:
            task_ids = list(self._workers.keys())
        for task_id in task_ids:
            self.stop_task(task_id, join_timeout=join_timeout)

    def has_active_worker(self, task_id: int) -> bool:
        worker = self._get_worker(task_id)
        return worker is not None and worker.thread.is_alive()

    def has_worker(self, task_id: int) -> bool:
        return self._get_worker(task_id) is not None

    def ensure_worker_running(self, task_id: int) -> bool:
        """Restart the step thread on an existing SessionRunner without env.reset()."""
        worker = self._get_worker(task_id)
        if worker is None:
            return False
        if worker.task_state == "completed":
            return True
        if not worker.thread.is_alive():
            if worker.task_state == "failed":
                worker.task_state = "running"
                worker.meta["task_state"] = "running"
            self._restart_run_loop(worker)
        return True

    def pause_task(self, task_id: int) -> None:
        worker = self._get_worker(task_id)
        if worker is None:
            return
        with worker.lock:
            worker.task_state = "paused"
            worker.meta["task_state"] = "paused"
        worker.pause_event.clear()
        worker.runner.pause()

    def resume_task(self, task_id: int) -> None:
        worker = self._get_worker(task_id)
        if worker is None:
            return
        if worker.task_state == "completed":
            return
        if not worker.thread.is_alive():
            self._restart_run_loop(worker)
        with worker.lock:
            worker.task_state = "running"
            worker.meta["task_state"] = "running"
        worker.pause_event.set()
        worker.runner.resume()
        # WS may have connected after the initial publish; push current state now.
        self._publish_state(worker, force=True)

    def set_time_scale(self, task_id: int, time_scale: float) -> None:
        worker = self._get_worker(task_id)
        if worker is None:
            return
        clamped = max(0.25, min(8.0, float(time_scale or 1.0)))
        with worker.lock:
            worker.time_scale = clamped
            worker.meta["time_scale"] = clamped
        self._publish_state(worker, force=True)

    def set_phase(
        self,
        task_id: int,
        phase: str,
        *,
        engage_command: Optional[str] = None,
        engage_approved: bool = False,
    ) -> None:
        worker = self._get_worker(task_id)
        if worker is None:
            return
        phase_key = str(phase or "patrol").strip().lower()
        with worker.lock:
            worker.phase = phase_key
            worker.meta["phase"] = phase_key
            if engage_command:
                worker.meta["engage_command"] = engage_command
        try:
            worker.runner.set_cluster_phase(
                phase_key,
                engage_approved=engage_approved or phase_key == "engage",
            )
        except Exception:
            logger.debug("set_cluster_phase failed task=%s phase=%s", task_id, phase_key, exc_info=True)
        self._publish_state(worker, force=True)

    def set_engage_approved(self, task_id: int, engage_command: str = "strike") -> None:
        self.set_phase(task_id, "engage", engage_command=engage_command, engage_approved=True)

    def approve_restrike(self, task_id: int) -> None:
        """Approve pending restrike CommandGate item, or force another engage wave."""
        pending = self.list_pending_commands(task_id)
        for cmd in pending:
            if str(cmd.get("action") or "") == "restrike" and cmd.get("command_id"):
                if self.approve_command(task_id, str(cmd["command_id"])):
                    return
        self.set_engage_approved(task_id, engage_command="strike")

    def list_pending_commands(self, task_id: int) -> List[Dict[str, Any]]:
        worker = self._get_worker(task_id)
        if worker is None:
            return []
        try:
            raw = worker.runner.list_pending_commands()
        except Exception:
            logger.debug("list_pending_commands failed task=%s", task_id, exc_info=True)
            return []
        from datetime import datetime, timezone

        now = datetime.now(timezone.utc).isoformat()
        items: List[Dict[str, Any]] = []
        for item in raw:
            if str(item.get("status", "pending")) != "pending":
                continue
            items.append(
                {
                    "command_id": str(item.get("command_id") or ""),
                    "task_id": task_id,
                    "action": str(item.get("action") or "engage"),
                    "payload": dict(item.get("detail") or {}),
                    "status": "pending",
                    "created_at": now,
                }
            )
        return items

    def approve_command(self, task_id: int, command_id: str) -> bool:
        worker = self._get_worker(task_id)
        if worker is None:
            return False
        try:
            approved_action = worker.runner.approve_command(command_id)
        except Exception:
            logger.debug("approve_command failed task=%s cmd=%s", task_id, command_id, exc_info=True)
            return False
        if approved_action in ("engage", "restrike"):
            worker.runner.set_cluster_phase("engage", engage_approved=True)
            self._publish_state(worker, force=True)
        elif approved_action in ("focus_recon", "route_replan"):
            self._publish_state(worker, force=True)
        else:
            self._publish_state(worker, force=True)
        return approved_action is not None

    def set_detection_enabled(self, task_id: int, enabled: bool) -> None:
        return

    def set_recognition_enabled(self, task_id: int, enabled: bool) -> None:
        return

    def update_formation(self, task_id: int, formation_type: str, formation_id: Optional[str] = None) -> None:
        worker = self._get_worker(task_id)
        if worker is None:
            raise ValueError("cluster runner not active")
        with worker.lock:
            worker.meta["formation_type"] = formation_type
            result = worker.runner.apply_override(
                "change_formation",
                {
                    "formation_type": formation_type,
                    "formation_id": formation_id,
                },
            )
            if not result.get("ok"):
                error = str(result.get("error") or "change_formation_failed")
                logger.warning(
                    "change_formation failed task=%s formation_id=%s error=%s",
                    task_id,
                    formation_id,
                    error,
                )
                raise ValueError(error)
            snapshot = worker.runner.get_snapshot()
        self._publish_state(worker, snapshot=snapshot, force=True)

    def apply_formations_plan(self, task_id: int, plan: List[Dict[str, Any]]) -> None:
        worker = self._get_worker(task_id)
        if worker is None:
            raise ValueError("cluster runner not active")
        with worker.lock:
            coalition = friendly_coalition_for_preset(worker.meta.get("preset_mission_type"))
            worker.meta["formations_plan"] = deepcopy(plan)
            result = worker.runner.apply_override(
                "apply_formations_plan",
                {
                    "plan": plan,
                    "coalition": coalition,
                    "reason": "manual",
                    "hold_adaptation_steps": 120,
                },
            )
            if not result.get("ok"):
                raise ValueError(str(result.get("error") or "apply_formations_plan_failed"))
            snapshot = worker.runner.get_snapshot()
        self._publish_state(worker, snapshot=snapshot, force=True)

    def approve_route_replan(self, task_id: int) -> None:
        worker = self._get_worker(task_id)
        if worker is None:
            return
        with worker.lock:
            pending = worker.runner.list_pending_commands()
            command = next(
                (
                    item
                    for item in pending
                    if item.get("action") == "route_replan"
                    and item.get("status", "pending") == "pending"
                ),
                None,
            )
            if command:
                worker.runner.approve_command(str(command["command_id"]))
                snapshot = worker.runner.get_snapshot()
            else:
                snapshot = None
        self._publish_state(worker, snapshot=snapshot, force=True)

    def clear_route_replan_pending(self, task_id: int) -> None:
        worker = self._get_worker(task_id)
        if worker is None:
            return
        with worker.lock:
            for item in worker.runner.list_pending_commands():
                if item.get("action") == "route_replan":
                    worker.runner.reject_command(str(item["command_id"]))
            snapshot = worker.runner.get_snapshot()
        self._publish_state(worker, snapshot=snapshot, force=True)

    def auto_reposition(self, task_id: int) -> None:
        worker = self._get_worker(task_id)
        if worker is None:
            return
        with worker.lock:
            worker.runner.force_avoidance_replan()
            snapshot = worker.runner.get_snapshot()
        self._publish_state(worker, snapshot=snapshot, force=True)

    def inject_comm_loss(self, task_id: int, agent_uid: Optional[str] = None) -> Dict[str, Any]:
        """Force one aircraft offline: that aircraft RTBs; remaining auto-fill slots."""
        worker = self._get_worker(task_id)
        if worker is None:
            return {"ok": False, "error": "cluster runner not active"}
        with worker.lock:
            result = worker.runner.apply_override(
                "inject_comm_loss",
                {"agent_uid": agent_uid} if agent_uid else {},
            )
            snapshot = worker.runner.get_snapshot()
        self._publish_state(worker, snapshot=snapshot, force=True)
        if not isinstance(result, dict):
            return {"ok": False, "error": "inject_comm_loss_failed"}
        return result

    def update_avoidance_threats(
        self,
        task_id: int,
        threat_zones: List[Dict[str, Any]],
    ) -> bool:
        worker = self._get_worker(task_id)
        if worker is None:
            raise ValueError("cluster runner not active")
        bbox = worker.meta.get("operational_bbox") or {}
        neu_zones = _build_avoidance_threat_zones(
            threat_zones,
            bbox,
            alt_m=AVOIDANCE_PLAN_ALT_M,
        )
        with worker.lock:
            worker.runner.update_avoidance_threats(neu_zones)
            worker.meta["threat_zones"] = deepcopy(threat_zones)
            # Closed-loop step processing observes the new threat version and
            # schedules exactly one bounded replan.  Do not also force one here:
            # doing so used to run A* once inside ``step`` and once again after
            # it, producing the multi-second double freeze seen in the Web UI.
            worker.meta["last_threat_replan"] = False
            snapshot = worker.runner.get_snapshot()
        self._publish_state(worker, snapshot=snapshot, force=True)
        return True

    def update_avoidance_route(
        self,
        task_id: int,
        patrol_waypoints: List[Dict[str, float]],
        *,
        force_replan: bool = True,
    ) -> bool:
        """Update penetration goal from Web patrol points; optionally force replan."""
        worker = self._get_worker(task_id)
        if worker is None:
            raise ValueError("cluster runner not active")
        if len(patrol_waypoints or []) < 2:
            raise ValueError("patrol_waypoints requires at least start and end")
        bbox = worker.meta.get("operational_bbox") or {}
        formations_plan = worker.meta.get("formations_plan")
        aircraft_configs = worker.meta.get("aircraft_configs")
        routes = _build_avoidance_patrol_routes(
            patrol_waypoints,
            bbox,
            formations_plan,
            aircraft_configs,
            alt_m=AVOIDANCE_PLAN_ALT_M,
        )
        if not routes:
            raise ValueError("failed to build avoidance patrol routes")
        first_route = next(iter(routes.values()))
        goal = list(first_route[-1][:3])
        with worker.lock:
            worker.runner.update_avoidance_goal(goal)
            worker.meta["patrol_waypoints"] = deepcopy(patrol_waypoints)
            if force_replan:
                # A route edit does not change threat_version, so it needs an
                # explicit replan; threat-zone edits are handled by the normal
                # closed-loop detector above.
                worker.meta["pending_force_replan"] = True
            snapshot = worker.runner.get_snapshot()
        self._publish_state(worker, snapshot=snapshot, force=True)
        return bool(force_replan)

    def latest_state(self, task_id: int) -> Dict[str, Any]:
        worker = self._get_worker(task_id)
        if worker is None:
            return {}
        with worker.lock:
            return deepcopy(worker.last_state)

    def get_detection_info(self, task_id: int) -> Dict[str, Any]:
        info = _default_detection_info(task_id)
        worker = self._get_worker(task_id)
        if worker is None:
            return info
        try:
            snapshot = worker.runner.get_snapshot()
        except Exception:
            logger.debug("get_snapshot failed for detection_info task=%s", task_id, exc_info=True)
            return info
        specs = _detection_specs_from_snapshot(snapshot, info)
        info["position_error_spec"] = specs["position_error_spec"]
        info["fine_position_error_spec"] = specs["fine_position_error_spec"]
        info["velocity_error_spec"] = specs["velocity_error_spec"]
        info["detection_range_m"] = specs["detection_range_m"]
        info["detection_range_km"] = round(info["detection_range_m"] / 1000.0, 2)
        info["detection_capacity"] = specs["detection_capacity"]
        targets = _targets_from_snapshot(snapshot)
        info["targets"] = targets[: info["detection_capacity"]]
        info["detected_count"] = len(info["targets"])
        return _sanitize_float_tree(info)

    def get_mesh_network_status(self, task_id: int) -> Dict[str, Any]:
        status = _default_mesh_network_status(task_id)
        worker = self._get_worker(task_id)
        if worker is None:
            return status
        try:
            snapshot = worker.runner.get_snapshot()
        except Exception:
            return status
        agents = snapshot.get("agents") or []
        alive = [agent for agent in agents if agent.get("alive", True)]
        status["active_nodes"] = len(alive)
        from app.services.lag_snapshot_ws_adapter import comm_links_from_snapshot

        status["active_links"] = len(comm_links_from_snapshot(snapshot))
        comm_network = snapshot.get("comm_network") if isinstance(snapshot.get("comm_network"), dict) else {}
        latencies = [
            float(entry.get("latency_ms") or 0.0)
            for entry in comm_network.values()
            if isinstance(entry, dict) and str(entry.get("link_state", "up")) != "down"
        ]
        if latencies:
            status["avg_latency_ms"] = round(sum(latencies) / len(latencies), 1)
        return status

    def get_recognition_windows(self, task_id: int) -> List[Dict[str, Any]]:
        info = self.get_detection_info(task_id)
        if not info.get("recognition_enabled", True):
            return []
        windows: List[Dict[str, Any]] = []
        for idx, target in enumerate(info.get("targets") or []):
            if not target.get("recognized"):
                continue
            target_id = str(target.get("target_id") or f"target_{idx}")
            windows.append(
                {
                    "window_id": f"rw_{task_id}_{target_id}",
                    "target_id": target_id,
                    "target_type": target.get("target_type", "unknown"),
                    "confidence": json_safe_float(target.get("confidence"), 0.0),
                    "recognized": True,
                    "position": target.get("position") or {},
                    "video_feed_url": f"/api/v1/cluster/tasks/{task_id}/video/{target_id}",
                    "thumbnail_url": f"/api/v1/cluster/tasks/{task_id}/thumbnail/{target_id}",
                }
            )
        return windows

    def get_sub_formations(self, task_id: int) -> List[Dict[str, Any]]:
        """Read sub-formations from live FormationManager (CAC cluster_jsbsim_runner pattern)."""
        worker = self._get_worker(task_id)
        if worker is None:
            return []
        with worker.lock:
            env = worker.runner.env
            coalition = friendly_coalition_for_preset(worker.meta.get("preset_mission_type"))
            if env is not None:
                subs = export_friendly_sub_formations(env, coalition)
                if subs:
                    return subs
            plan = worker.meta.get("formations_plan") or []
            if isinstance(plan, list) and plan:
                normalized: List[Dict[str, Any]] = []
                for group in plan:
                    if not isinstance(group, dict):
                        continue
                    sub_id = str(group.get("sub_id") or group.get("formation_id") or "")
                    if not sub_id:
                        continue
                    member_ids = [str(uid) for uid in (group.get("member_ids") or []) if uid]
                    leader_id = str(group.get("leader_id") or (member_ids[0] if member_ids else ""))
                    normalized.append(
                        {
                            "sub_id": sub_id,
                            "formation_type": str(group.get("formation_type") or "wedge"),
                            "member_ids": member_ids,
                            "leader_id": leader_id or None,
                            "spacing_m": float(group.get("spacing_m") or group.get("spacing") or 400.0),
                        }
                    )
                if normalized:
                    return normalized
            state = deepcopy(worker.last_state)
        raw = state.get("cluster_formations") or []
        normalized = []
        for group in raw:
            if not isinstance(group, dict):
                continue
            normalized.append(
                {
                    "sub_id": str(group.get("sub_id") or group.get("formation_id") or ""),
                    "formation_type": str(group.get("formation_type") or "wedge"),
                    "member_ids": list(group.get("member_ids") or []),
                    "leader_id": group.get("leader_id"),
                }
            )
        return [item for item in normalized if item["sub_id"]]

    def get_trace_path(self, task_id: int) -> Optional[str]:
        worker = self._get_worker(task_id)
        if worker is None:
            return None
        return worker.runner.trace_path

    def get_trace_tail(self, task_id: int, tail: int = 50) -> List[Dict[str, Any]]:
        import json
        from pathlib import Path

        path = self.get_trace_path(task_id)
        if not path:
            return []
        trace_file = Path(path)
        if not trace_file.exists():
            return []
        lines = trace_file.read_text(encoding="utf-8").strip().splitlines()
        records: List[Dict[str, Any]] = []
        for line in lines[-max(1, int(tail)) :]:
            try:
                records.append(json.loads(line))
            except json.JSONDecodeError:
                continue
        return records

    def apply_search_override(self, task_id: int, command: str, payload: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        worker = self._get_worker(task_id)
        if worker is None:
            return {"ok": False, "error": "task_not_running"}
        with worker.lock:
            result = worker.runner.apply_override(command, payload)
            snapshot = worker.runner.get_snapshot()
        self._publish_state(worker, snapshot=snapshot, force=True)
        return result

    def split_formation_via_service(self, task_id: int, payload: Dict[str, Any]) -> Dict[str, Any]:
        return self.apply_search_override(task_id, "split_formation", payload)

    def merge_formations_via_service(self, task_id: int, payload: Dict[str, Any]) -> Dict[str, Any]:
        return self.apply_search_override(task_id, "merge_formations", payload)

    def _get_worker(self, task_id: int) -> Optional[LagSessionWorker]:
        with self._lock:
            return self._workers.get(task_id)

    def _restart_run_loop(self, worker: LagSessionWorker) -> None:
        """Spawn a new step thread when the previous loop exited after an error."""
        worker.stop_event.clear()
        worker.thread = threading.Thread(
            target=self._run_loop,
            args=(worker.task_id,),
            name=f"lag-session-{worker.task_id}",
            daemon=True,
        )
        worker.thread.start()

    def _run_loop(self, task_id: int) -> None:
        worker = self._get_worker(task_id)
        if worker is None:
            return
        # Wall-clock tick for 1x: one sim step per base_interval when compute allows.
        # Higher time_scale advances multiple steps per tick so speedup is not limited
        # to merely shrinking the sleep between single steps.
        base_interval = 0.1
        while not worker.stop_event.is_set():
            if not worker.pause_event.is_set():
                time.sleep(0.05)
                continue
            with worker.lock:
                scale = max(0.25, min(8.0, float(worker.time_scale or 1.0)))
            if scale >= 1.0:
                steps = max(1, int(round(scale)))
                sleep_s = base_interval
            else:
                steps = 1
                sleep_s = base_interval / scale
            tick_start = time.perf_counter()
            snaps: List[Dict[str, Any]] = []
            try:
                # Hold the worker lock only for env.step / snapshot so HTTP threat
                # updates cannot touch JSBSim mid-step. Never run A* under this lock:
                # that blocked detection polls and hung uvicorn reload on open sockets.
                with worker.lock:
                    pending_replan = bool(worker.meta.pop("pending_force_replan", False))
                    # Keep aircraft moving: one physics step first, then a fast replan.
                    # Avoid running multi-step batches in the same tick as A*.
                    step_n = 1 if pending_replan else steps
                    snaps = worker.runner.step(step_n)
                if pending_replan and not worker.stop_event.is_set():
                    try:
                        replanned = bool(worker.runner.force_avoidance_replan())
                    except Exception:
                        logger.exception("force avoidance replan failed task=%s", task_id)
                        replanned = False
                    with worker.lock:
                        worker.meta["last_threat_replan"] = bool(replanned)
                        snaps = [worker.runner.get_snapshot()]
                if snaps:
                    self._publish_state(worker, snapshot=snaps[-1])
                if worker.runner.is_mission_finished():
                    with worker.lock:
                        worker.task_state = "completed"
                        worker.meta["task_state"] = "completed"
                        worker.phase = "completed"
                        worker.meta["phase"] = "completed"
                    self._publish_state(worker, snapshot=snaps[-1] if snaps else None, force=True)
                    self._notify_terminal(task_id, "completed", "completed")
                    break
            except Exception:
                logger.exception("LAG session step failed task=%s", task_id)
                with worker.lock:
                    if worker.task_state != "completed":
                        worker.task_state = "failed"
                        worker.meta["task_state"] = "failed"
                        failed_phase = worker.phase
                    else:
                        failed_phase = None
                self._publish_state(worker, force=True)
                if failed_phase is not None:
                    self._notify_terminal(task_id, "failed", failed_phase)
                break
            elapsed = time.perf_counter() - tick_start
            time.sleep(max(0.0, sleep_s - elapsed))

    def _publish_state(
        self,
        worker: LagSessionWorker,
        *,
        snapshot: Optional[Dict[str, Any]] = None,
        force: bool = False,
    ) -> None:
        with worker.lock:
            if snapshot is None:
                snapshot = worker.runner.get_snapshot()
            meta = dict(worker.meta)
            meta["task_state"] = worker.task_state
            meta["patrol_index"] = worker.patrol_index
            meta["time_scale"] = worker.time_scale
            cluster = snapshot.get("cluster") or {}
            if cluster.get("phase"):
                worker.phase = normalize_cluster_phase(str(cluster["phase"]))
            meta["phase"] = worker.phase
            mission_id = worker.mission_id
        state = cluster_snapshot_to_ws_state(snapshot, task_meta=meta)
        with worker.lock:
            worker.last_state = deepcopy(state)
            worker.meta["battlefield_events"] = state.get("events") or []
            task_id = worker.task_id
        state["runtime_task_id"] = task_id
        try:
            from app.services.cluster_trajectory_service import cluster_trajectory_service

            cluster_trajectory_service.record_from_ws_state(task_id, state, force=force)
        except Exception:
            logger.warning("trajectory record failed task=%s", task_id, exc_info=True)
        if force or state.get("aircrafts"):
            broadcast_sync(broadcast_battlefield_state(mission_id, state))
