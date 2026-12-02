"""Convert LAG ClusterSnapshot → CAC battlefield WebSocket payload (subset)."""

from __future__ import annotations

import math
from copy import deepcopy
from typing import Any, Dict, List, Optional, Tuple

from envs.JSBSim.systems.cluster_control.mission_profiles import friendly_coalition_for_preset


def json_safe_float(value: Any, default: float = 0.0) -> float:
    """Coerce to JSON-serializable float (NaN/Inf → default)."""
    try:
        out = float(value)
    except (TypeError, ValueError):
        return float(default)
    return out if math.isfinite(out) else float(default)


def _sanitize_float_tree(value: Any) -> Any:
    """Recursively replace NaN/Inf floats so json.dumps never raises."""
    if isinstance(value, float):
        return json_safe_float(value)
    if isinstance(value, dict):
        return {k: _sanitize_float_tree(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_sanitize_float_tree(v) for v in value]
    if isinstance(value, tuple):
        return [_sanitize_float_tree(v) for v in value]
    return value


def _coalition_from_agent(agent: Dict[str, Any]) -> str:
    color = str(agent.get("color", "")).lower()
    uid = str(agent.get("uid", ""))
    if color == "red":
        return "red"
    if color == "blue":
        return "blue"
    return "blue" if uid.startswith("B") else "red"


def normalize_cluster_phase(phase: Optional[str]) -> str:
    """Map LAG cluster phase names to CAC frontend ClusterTaskPhase."""
    raw = str(phase or "patrol").strip().lower()
    if raw == "complete":
        return "completed"
    return raw


def merge_mission_geometry(defaults: Dict[str, Any], override: Dict[str, Any]) -> Dict[str, Any]:
    """Keep search patrol/gap/identify defaults; apply Web bbox search_area + coverage overrides."""
    merged = deepcopy(defaults)
    if "search_area" in override:
        merged["search_area"] = {**(merged.get("search_area") or {}), **override["search_area"]}
    if "coverage" in override:
        merged["coverage"] = {**(merged.get("coverage") or {}), **override["coverage"]}
    for key in ("patrol", "gap_replan", "identify"):
        if key in override:
            if key == "patrol" and isinstance(override[key], dict):
                merged[key] = {**(merged.get(key) or {}), **override[key]}
            else:
                merged[key] = override[key]
    return merged


def merge_search_session_overlay(base: Dict[str, Any], task: Dict[str, Any]) -> Dict[str, Any]:
    """Merge default_search_overlay with task-specific overlay without clobbering search stack."""
    merged = {**base, **task}
    base_mg = base.get("mission_geometry")
    task_mg = task.get("mission_geometry")
    if isinstance(base_mg, dict) and isinstance(task_mg, dict):
        merged["mission_geometry"] = merge_mission_geometry(base_mg, task_mg)
    elif isinstance(base_mg, dict):
        merged["mission_geometry"] = deepcopy(base_mg)
    for key in (
        "search_sensor_stack",
        "recognition_enabled",
        "mission_lifecycle",
        "max_steps",
        "action_high_level_weight",
    ):
        if key in base and key not in task:
            merged[key] = base[key]
    return merged


def _adaptation_from_metrics(
    metrics: Dict[str, Any],
    *,
    formation_locked: bool = False,
    formation_events: Optional[List[Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """Expose cluster adaptation counters for search decision-mode observability."""
    events = formation_events if isinstance(formation_events, list) else []
    recent = [
        {
            "type": str(item.get("type") or ""),
            "reason": str(item.get("reason") or ""),
            "step": int(item.get("step") or 0),
            "source": item.get("source"),
            "created": item.get("created"),
            "merged": item.get("merged"),
        }
        for item in events[-8:]
        if isinstance(item, dict)
    ]
    return {
        "formation_locked": bool(formation_locked),
        "gap_ratio": round(float(metrics.get("gap_ratio") or 0.0), 4),
        "gap_cells": int(metrics.get("gap_cells") or 0),
        "formation_splits": int(metrics.get("formation_splits") or 0),
        "formation_merges": int(metrics.get("formation_merges") or 0),
        "adaptation_events": int(metrics.get("adaptation_events") or 0),
        "replan_count": int(metrics.get("replan_count") or 0),
        "recent_formation_events": recent,
    }


def _search_progress_from_metrics(
    metrics: Dict[str, Any],
    cells: Optional[List[Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    coverage = float(metrics.get("coverage") or 0.0)
    threshold = float(metrics.get("coverage_threshold") or 0.85)
    total_cells = 0
    covered_cells = 0
    if cells:
        total_cells = len(cells)
        covered_cells = sum(1 for cell in cells if cell.get("covered"))
    return {
        "enabled": True,
        "coverage_ratio": round(coverage, 4),
        "coverage_percent": round(coverage * 100.0, 1),
        "covered_cells": covered_cells,
        "total_cells": total_cells,
        "target_ratio": threshold,
        "target_met": bool(metrics.get("objectives_met")) or coverage >= threshold,
    }


def normalize_mission_progress(
    progress: Optional[Dict[str, Any]],
    metrics: Dict[str, Any],
    cells: Optional[List[Dict[str, Any]]] = None,
    *,
    formation_locked: bool = False,
    formation_events: Optional[List[Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """Ensure search progress panel fields exist for Web UI."""
    adaptation = _adaptation_from_metrics(
        metrics,
        formation_locked=formation_locked,
        formation_events=formation_events,
    )
    if not isinstance(progress, dict) or not progress:
        return {
            "search": _search_progress_from_metrics(metrics, cells),
            "targets_identified": metrics.get("targets_identified"),
            "targets_required": metrics.get("targets_required"),
            "objectives_met": metrics.get("objectives_met"),
            "mission_complete": metrics.get("mission_complete"),
            "mission_success": metrics.get("mission_success"),
            "rtb_progress": float(metrics["rtb_progress"]) if metrics.get("rtb_progress") is not None else None,
            "adaptation": adaptation,
        }
    normalized = dict(progress)
    search = dict(normalized.get("search") or {})
    if not search.get("enabled"):
        fallback = _search_progress_from_metrics(metrics, cells)
        if fallback["coverage_percent"] or metrics.get("coverage") is not None:
            search = {**fallback, **{k: v for k, v in search.items() if v is not None}}
        elif metrics:
            search.setdefault("enabled", True)
    normalized["search"] = search
    strike = dict(normalized.get("strike") or {})
    if strike or any(metrics.get(k) is not None for k in ("targets_destroyed", "targets_alive", "bda_complete")):
        for src, dst in (
            ("targets_destroyed", "targets_destroyed"),
            ("targets_alive", "targets_alive"),
            ("targets_identified", "targets_identified"),
            ("targets_required", "targets_required"),
            ("bda_complete", "bda_complete"),
        ):
            if strike.get(dst) is None and metrics.get(src) is not None:
                strike[dst] = metrics[src]
        strike.setdefault("enabled", True)
        normalized["strike"] = strike
    for key in ("targets_identified", "targets_required", "objectives_met"):
        if key not in normalized and key in metrics:
            normalized[key] = metrics[key]
    if "rtb_progress" not in normalized and metrics.get("rtb_progress") is not None:
        normalized["rtb_progress"] = float(metrics["rtb_progress"])
    if metrics.get("mission_complete") is not None:
        normalized["mission_complete"] = bool(metrics["mission_complete"])
    existing_adaptation = normalized.get("adaptation")
    if isinstance(existing_adaptation, dict):
        normalized["adaptation"] = {**adaptation, **{k: v for k, v in existing_adaptation.items() if v is not None}}
    else:
        normalized["adaptation"] = adaptation
    return normalized


def _sensor_status_for_agent(
    uid: str,
    sensors: Optional[Dict[str, Any]],
    *,
    coverage_max_range_m: Optional[float] = None,
) -> Optional[Dict[str, Any]]:
    if not isinstance(sensors, dict):
        return None
    block = sensors.get(uid)
    if not isinstance(block, dict):
        return None
    range_m = block.get("detection_range_m")
    if range_m is None or not float(range_m) > 0:
        return None
    display_range = float(range_m)
    # Search coverage paint caps at coverage_max_range_m — keep the map fan identical.
    if coverage_max_range_m is not None and float(coverage_max_range_m) > 0:
        display_range = min(display_range, float(coverage_max_range_m))
    radar_raw = block.get("radar") if isinstance(block.get("radar"), dict) else {}
    mode = str(radar_raw.get("mode", "search")).lower()
    if mode.endswith("_mode"):
        mode = mode[:-5]
    contact_uids: list[str] = []
    contacts = list(radar_raw.get("contacts") or block.get("contacts") or [])
    for contact in contacts:
        if isinstance(contact, dict) and contact.get("target_uid"):
            contact_uids.append(str(contact["target_uid"]))
    tracked = [str(uid) for uid in (radar_raw.get("tracked_uids") or []) if uid]
    return {
        "radar": {
            "mode": mode or "search",
            "range": json_safe_float(display_range),
            "azimuth_fov": json_safe_float(block.get("azimuth_fov_deg") or 75.0),
            "elevation_fov": json_safe_float(block.get("elevation_fov_deg") or 35.0),
            "azimuth": json_safe_float(radar_raw.get("scan_azimuth_deg") or 0.0),
            "detected_targets": int(block.get("active_air_tracks") or len(contact_uids) or 0),
            # Prefer live FOV contacts over stale track table for identify UI.
            "tracked_target_ids": contact_uids or tracked,
            "contacts": contacts,
        }
    }


def _extract_agent_uid(value: Any) -> Optional[str]:
    if value is None:
        return None
    if isinstance(value, dict):
        uid = value.get("uid")
        return str(uid) if uid else None
    text = str(value).strip()
    return text or None


def _dedupe_member_ids(member_ids: List[str]) -> List[str]:
    seen: set[str] = set()
    ordered: List[str] = []
    for uid in member_ids:
        if not uid or uid in seen:
            continue
        seen.add(uid)
        ordered.append(uid)
    return ordered


def _formation_entry_members(entry: Dict[str, Any]) -> tuple[Optional[str], List[str]]:
    leader_id = _extract_agent_uid(entry.get("leader_uid") or entry.get("leader"))
    member_ids: List[str] = []
    if leader_id:
        member_ids.append(leader_id)

    wingmen_raw = entry.get("wingmen_uids")
    if wingmen_raw is None:
        wingmen_raw = entry.get("wingmen") or []
    if isinstance(wingmen_raw, list):
        for item in wingmen_raw:
            uid = _extract_agent_uid(item)
            if uid:
                member_ids.append(uid)

    return leader_id, _dedupe_member_ids(member_ids)


def _agent_color_lookup(snapshot: Dict[str, Any]) -> Dict[str, str]:
    lookup: Dict[str, str] = {}
    for agent in snapshot.get("agents") or []:
        if not isinstance(agent, dict):
            continue
        uid = agent.get("uid")
        if uid:
            lookup[str(uid)] = str(agent.get("color", "")).lower()
    return lookup


def _formation_matches_friendly(
    formation_id: str,
    entry: Dict[str, Any],
    friendly: str,
    agent_colors: Dict[str, str],
) -> bool:
    leader, _ = _formation_entry_members(entry)
    if leader:
        color = agent_colors.get(leader, "")
        if color:
            return color == friendly
    fid = str(formation_id).lower()
    prefix = "red" if friendly == "red" else "blue"
    return fid == prefix or fid.startswith(f"{prefix}_")


def _friendly_formations_from_agents(snapshot: Dict[str, Any], preset: Optional[str]) -> List[Dict[str, Any]]:
    friendly = friendly_coalition_for_preset(preset)
    lookup = _formation_lookup(snapshot)
    groups: Dict[str, List[str]] = {}
    for agent in snapshot.get("agents") or []:
        if not isinstance(agent, dict) or not agent.get("alive", True):
            continue
        if str(agent.get("color", "")).lower() != friendly:
            continue
        fid = str(agent.get("formation_id") or "").strip()
        uid = str(agent.get("uid") or "").strip()
        if not fid or not uid:
            continue
        bucket = groups.setdefault(fid, [])
        if uid not in bucket:
            bucket.append(uid)

    result: List[Dict[str, Any]] = []
    for fid, member_ids in groups.items():
        meta = lookup.get(fid, {})
        leader_id = _extract_agent_uid(meta.get("leader_id"))
        if not leader_id or leader_id not in member_ids:
            leader_id = member_ids[0]
        result.append(
            {
                "formation_id": fid,
                "formation_type": str(meta.get("formation_type") or "wedge"),
                "leader_id": leader_id,
                "member_ids": list(member_ids),
            }
        )
    return result


def _formation_member_stats(formations: List[Dict[str, Any]]) -> tuple[int, int]:
    total = 0
    unique: set[str] = set()
    for group in formations:
        members = group.get("member_ids") or []
        total += len(members)
        unique.update(str(uid) for uid in members if uid)
    return total, len(unique)


def _friendly_agent_count(snapshot: Dict[str, Any], preset: Optional[str]) -> int:
    friendly = friendly_coalition_for_preset(preset)
    count = 0
    for agent in snapshot.get("agents") or []:
        if not isinstance(agent, dict) or not agent.get("alive", True):
            continue
        if str(agent.get("color", "")).lower() == friendly:
            count += 1
    return count


def _friendly_formations_from_snapshot(snapshot: Dict[str, Any], preset: Optional[str]) -> List[Dict[str, Any]]:
    formations = snapshot.get("formation_store") or snapshot.get("formations")
    friendly = friendly_coalition_for_preset(preset)
    agent_colors = _agent_color_lookup(snapshot)
    from_store: List[Dict[str, Any]] = []
    if isinstance(formations, dict):
        for fid, entry in formations.items():
            if not isinstance(entry, dict):
                continue
            if not _formation_matches_friendly(str(fid), entry, friendly, agent_colors):
                continue
            leader_id, member_ids = _formation_entry_members(entry)
            from_store.append({
                "formation_id": str(fid),
                "formation_type": str(entry.get("formation_type") or "wedge"),
                "leader_id": leader_id,
                "member_ids": member_ids,
            })

    from_agents = _friendly_formations_from_agents(snapshot, preset)
    if not from_store:
        return from_agents

    total_members, unique_members = _formation_member_stats(from_store)
    friendly_count = _friendly_agent_count(snapshot, preset)
    if from_agents and len(from_agents) != len(from_store):
        return from_agents
    if (
        from_agents
        and friendly_count > 0
        and (total_members > friendly_count or unique_members < total_members)
    ):
        return from_agents
    return from_store


def _formation_lookup(snapshot: Dict[str, Any]) -> Dict[str, Dict[str, Any]]:
    """Map formation_id → {leader_id, formation_type, member_ids}."""
    lookup: Dict[str, Dict[str, Any]] = {}
    formations = snapshot.get("formation_store") or snapshot.get("formations")
    if not isinstance(formations, dict):
        return lookup
    for fid, entry in formations.items():
        if not isinstance(entry, dict):
            continue
        leader_id, member_ids = _formation_entry_members(entry)
        lookup[str(fid)] = {
            "leader_id": leader_id,
            "formation_type": str(entry.get("formation_type") or "wedge"),
            "member_ids": member_ids,
        }
    return lookup


def comm_links_from_snapshot(snapshot: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Build red-side intra-formation comm_links for battlefield map rendering.

    Blue-side formation lines are intentionally omitted from the map overlay.
    A single aircraft with ``comm_loss_rtb`` / forced-down link must only drop
    edges that touch that aircraft — remaining same-formation peers stay linked.
    """
    agents = snapshot.get("agents") or []
    if not isinstance(agents, list):
        return []

    alive_by_uid: Dict[str, Dict[str, Any]] = {}
    for agent in agents:
        if not isinstance(agent, dict):
            continue
        uid = str(agent.get("uid") or "")
        if not uid or not agent.get("alive", True):
            continue
        # Offline aircraft stay on the map but leave the formation mesh.
        if bool(agent.get("comm_loss_rtb")):
            continue
        alive_by_uid[uid] = agent

    if not alive_by_uid:
        return []

    comm_network = snapshot.get("comm_network") if isinstance(snapshot.get("comm_network"), dict) else {}
    links: List[Dict[str, Any]] = []
    seen: set[tuple[str, str]] = set()

    def _append_link(uid_a: str, uid_b: str, *, signal_quality: float, latency: float) -> None:
        key = tuple(sorted((uid_a, uid_b)))
        if key in seen:
            return
        seen.add(key)
        links.append(
            {
                "from_id": uid_a,
                "to_id": uid_b,
                "link_type": "data",
                "signal_quality": max(0.25, min(float(signal_quality), 1.0)),
                "bandwidth": 1000,
                "latency": int(max(0.0, latency)),
            }
        )

    def _same_formation(uid_a: str, uid_b: str) -> bool:
        agent_a = alive_by_uid.get(uid_a) or {}
        agent_b = alive_by_uid.get(uid_b) or {}
        color_a = str(agent_a.get("color", "")).lower()
        color_b = str(agent_b.get("color", "")).lower()
        # Map overlay only draws red formation lines.
        if color_a != "red" or color_b != "red":
            return False
        fid_a = agent_a.get("formation_id")
        fid_b = agent_b.get("formation_id")
        return bool(fid_a and fid_b and str(fid_a) == str(fid_b))

    for uid, entry in comm_network.items():
        uid = str(uid)
        if uid not in alive_by_uid:
            continue
        if not isinstance(entry, dict):
            continue
        if str(entry.get("link_state", "up")) == "down":
            continue

        partner_links = entry.get("partner_links") if isinstance(entry.get("partner_links"), dict) else {}
        # Prefer explicit reachable list; do not treat [] as missing (would fall
        # through to mesh_reachable and accidentally re-include dead peers).
        if "partners_reachable" in entry:
            partners = list(entry.get("partners_reachable") or [])
        else:
            partners = list(entry.get("mesh_reachable") or [])

        for partner in partners:
            partner = str(partner)
            if partner not in alive_by_uid or partner == uid:
                continue
            if not _same_formation(uid, partner):
                continue
            pair_meta = partner_links.get(partner) if isinstance(partner_links.get(partner), dict) else {}
            if str(pair_meta.get("link_state") or "up") == "down":
                continue
            if pair_meta:
                packet_loss = float(pair_meta.get("packet_loss") or 0.0)
                latency = float(pair_meta.get("latency_ms") or entry.get("latency_ms") or 50.0)
            else:
                packet_loss = float(entry.get("packet_loss") or 0.0)
                latency = float(entry.get("latency_ms") or 50.0)
            signal_quality = max(0.25, 1.0 - packet_loss)
            _append_link(uid, partner, signal_quality=signal_quality, latency=latency)

    if not links:
        uids = sorted(alive_by_uid.keys())
        for i, uid_a in enumerate(uids):
            for uid_b in uids[i + 1 :]:
                if not _same_formation(uid_a, uid_b):
                    continue
                _append_link(uid_a, uid_b, signal_quality=0.85, latency=50.0)

    return links


def comm_messages_from_snapshot(snapshot: Dict[str, Any], *, limit: int = 200) -> List[Dict[str, Any]]:
    """Flatten snapshot comm_messages into CAC-compatible battlefield message rows."""
    raw = snapshot.get("comm_messages")
    if not isinstance(raw, dict):
        return []

    rows: List[Dict[str, Any]] = []
    sim_time = float(snapshot.get("sim_time") or 0.0)
    for owner_uid, messages in raw.items():
        if not isinstance(messages, list):
            continue
        for index, message in enumerate(messages):
            if not isinstance(message, dict):
                continue
            msg_type = str(message.get("type") or "UNKNOWN")
            priority = str(message.get("priority") or "normal").lower()
            rows.append(
                {
                    "id": str(message.get("msg_id") or f"{owner_uid}:{index}"),
                    "timestamp": float(message.get("timestamp_s") or sim_time),
                    "from_aircraft": str(message.get("source_uid") or owner_uid),
                    "to_aircraft": str(message.get("dest_uid") or ""),
                    "category": str(message.get("category") or "system"),
                    "type": msg_type,
                    "content": msg_type.replace("_", " ").title(),
                    "status": str(message.get("status") or "success"),
                    "priority": priority if priority in ("low", "normal", "high", "urgent") else "normal",
                    "requires_ack": bool(message.get("requires_ack", False)),
                    "acknowledged": bool(message.get("acknowledged", True)),
                    "direction": str(message.get("direction") or "out"),
                }
            )
    rows.sort(key=lambda item: float(item.get("timestamp") or 0.0), reverse=True)
    return rows[: max(1, int(limit))]


def _geo_origin_lla(geo_origin: Optional[Dict[str, Any]]) -> tuple[float, float, float]:
    origin = geo_origin or {}
    return (
        json_safe_float(origin.get("lon"), 120.0),
        json_safe_float(origin.get("lat"), 60.0),
        json_safe_float(origin.get("alt"), 0.0),
    )


def _resolve_path_geo_origin(
    snapshot: Dict[str, Any],
    task_meta: Optional[Dict[str, Any]],
) -> Optional[Dict[str, Any]]:
    """Resolve NEU→LLA origin for path/threat viz.

    Must match planning ``env.center_*`` whenever possible. The old
    ``looks_default == (120,60)`` heuristic broke real theaters near 120E/60N:
    viz used bbox center while planners used env center, so in-bounds NEU paths
    rendered outside the purple operational rectangle.
    """
    geo = snapshot.get("geo_origin") if isinstance(snapshot.get("geo_origin"), dict) else None
    bbox = (task_meta or {}).get("operational_bbox") or {}
    bbox_origin: Optional[Dict[str, float]] = None
    try:
        min_lat = float(bbox["min_lat"])
        max_lat = float(bbox["max_lat"])
        min_lon = float(bbox["min_lon"])
        max_lon = float(bbox["max_lon"])
        if min_lat < max_lat and min_lon < max_lon:
            bbox_origin = {
                "lon": (min_lon + max_lon) / 2.0,
                "lat": (min_lat + max_lat) / 2.0,
                "alt": json_safe_float((geo or {}).get("alt"), 0.0),
            }
    except (KeyError, TypeError, ValueError):
        bbox_origin = None

    if geo is not None:
        lat = json_safe_float(geo.get("lat"), 0.0)
        lon = json_safe_float(geo.get("lon"), 0.0)
        alt = json_safe_float(geo.get("alt"), 0.0)
        # Only override the legacy YAML (120E,60N) placeholder when the Web bbox
        # is clearly in another theater (>>0.5° away). Same-theater 120/60 stays.
        if bbox_origin is not None:
            legacy_default = abs(lat - 60.0) < 1.0e-3 and abs(lon - 120.0) < 1.0e-3
            bbox_far = (
                abs(float(bbox_origin["lat"]) - 60.0) > 0.5
                or abs(float(bbox_origin["lon"]) - 120.0) > 0.5
            )
            if legacy_default and bbox_far:
                return bbox_origin
        return {"lon": lon, "lat": lat, "alt": alt}

    return bbox_origin


def _neu_point_to_latlon(
    point: Any,
    geo_origin: Optional[Dict[str, Any]],
) -> Optional[Dict[str, float]]:
    """Convert a NEU [north, east, up] point to {lat, lon, alt}."""
    if not isinstance(point, (list, tuple)) or len(point) < 2:
        return None
    try:
        north = float(point[0])
        east = float(point[1])
        up = float(point[2]) if len(point) > 2 else 0.0
    except (TypeError, ValueError):
        return None
    if not all(math.isfinite(v) for v in (north, east, up)):
        return None
    from envs.JSBSim.utils.utils import NEU2LLA

    lon0, lat0, alt0 = _geo_origin_lla(geo_origin)
    lon, lat, alt = NEU2LLA(north, east, up, lon0, lat0, alt0)
    out_lat = json_safe_float(lat)
    out_lon = json_safe_float(lon)
    out_alt = json_safe_float(alt)
    if abs(out_lat) < 1.0e-9 and abs(out_lon) < 1.0e-9 and abs(north) + abs(east) > 1.0:
        return None
    return {"lat": out_lat, "lon": out_lon, "alt": out_alt}


_TRACK_QUALITY_RANK = {
    "TENTATIVE": 1,
    "CONFIRMED": 2,
    "RELIABLE": 3,
}

_THREAT_LEVEL_RANK = {
    "none": 0,
    "low": 1,
    "medium": 2,
    "high": 3,
    "critical": 4,
}


def _track_merge_key(track: Dict[str, Any]) -> str:
    target_uid = track.get("target_uid")
    if target_uid:
        return str(target_uid)
    track_id = track.get("track_id")
    if track_id:
        return str(track_id)
    return ""


def _track_rank(track: Dict[str, Any]) -> tuple:
    quality = str(track.get("quality") or "").upper()
    confidence = json_safe_float(track.get("confidence"), 0.0)
    sources = track.get("sources") if isinstance(track.get("sources"), list) else []
    return (_TRACK_QUALITY_RANK.get(quality, 0), confidence, len(sources))


def _max_threat_level(levels: List[str]) -> str:
    best = "none"
    best_rank = -1
    for level in levels:
        key = str(level or "none").lower()
        rank = _THREAT_LEVEL_RANK.get(key, -1)
        if rank > best_rank:
            best_rank = rank
            best = key
    return best


def unified_picture_to_ws(
    snapshot: Dict[str, Any],
    *,
    geo_origin: Optional[Dict[str, Any]],
    preset: Optional[str],
) -> Dict[str, Any]:
    """Aggregate friendly observers' unified_picture into a lat/lon COP for the 2D map."""
    empty: Dict[str, Any] = {
        "track_count": 0,
        "reliable_track_count": 0,
        "threat_level": "none",
        "tracks": [],
    }
    unified = snapshot.get("unified_picture")
    if not isinstance(unified, dict) or not unified:
        return empty

    agents = snapshot.get("agents") if isinstance(snapshot.get("agents"), list) else []
    friendly = friendly_coalition_for_preset(preset)
    friendly_uids = {
        str(agent.get("uid"))
        for agent in agents
        if isinstance(agent, dict) and agent.get("uid") and _coalition_from_agent(agent) == friendly
    }
    # Fallback: if agents missing, treat Red/A* as friendly when preset is red-friendly.
    if not friendly_uids:
        for observer_uid in unified.keys():
            uid = str(observer_uid)
            color_guess = "red" if uid.upper().startswith("A") else "blue" if uid.upper().startswith("B") else None
            if color_guess == friendly:
                friendly_uids.add(uid)

    merged: Dict[str, Dict[str, Any]] = {}
    threat_levels: List[str] = []
    reliable_count = 0

    for observer_uid, picture in unified.items():
        uid = str(observer_uid)
        if friendly_uids and uid not in friendly_uids:
            continue
        if not isinstance(picture, dict):
            continue

        threat_summary = picture.get("threat_summary") if isinstance(picture.get("threat_summary"), dict) else {}
        situation = picture.get("situation") if isinstance(picture.get("situation"), dict) else {}
        level = threat_summary.get("threat_level") or situation.get("threat_level") or "none"
        threat_levels.append(str(level))

        reliable_count += int(picture.get("reliable_track_count") or 0)

        tracks = picture.get("tracks") if isinstance(picture.get("tracks"), list) else []
        for track in tracks:
            if not isinstance(track, dict):
                continue
            key = _track_merge_key(track)
            if not key:
                continue
            converted = _neu_point_to_latlon(track.get("position"), geo_origin)
            if converted is None:
                continue
            sources = track.get("sources") if isinstance(track.get("sources"), list) else []
            row = {
                "track_id": str(track.get("track_id") or key),
                "target_uid": str(track.get("target_uid") or "") or None,
                "contact_type": str(track.get("contact_type") or "aircraft"),
                "lat": converted["lat"],
                "lon": converted["lon"],
                "alt": converted.get("alt", 0.0),
                "quality": str(track.get("quality") or "TENTATIVE"),
                "confidence": json_safe_float(track.get("confidence"), 0.0),
                "sources": [str(s) for s in sources],
                "is_hostile": bool(track.get("is_hostile", True)),
                "classification": str(track.get("classification") or "UNKNOWN"),
                "observer_uids": [uid],
            }
            prev = merged.get(key)
            if prev is None or _track_rank(row) > _track_rank(prev):
                if prev is not None:
                    observers = list(prev.get("observer_uids") or [])
                    if uid not in observers:
                        observers.append(uid)
                    row["observer_uids"] = observers
                merged[key] = row
            else:
                observers = list(prev.get("observer_uids") or [])
                if uid not in observers:
                    observers.append(uid)
                    prev["observer_uids"] = observers
                # Union sources for COP richness even when keeping previous position.
                prev_sources = list(prev.get("sources") or [])
                for src in sources:
                    src_s = str(src)
                    if src_s not in prev_sources:
                        prev_sources.append(src_s)
                prev["sources"] = prev_sources

    tracks_out = list(merged.values())
    # Prefer per-track reliable count when picture counters are zero/missing.
    if reliable_count <= 0:
        reliable_count = sum(
            1 for t in tracks_out if str(t.get("quality") or "").upper() in {"CONFIRMED", "RELIABLE"}
        )

    return {
        "track_count": len(tracks_out),
        "reliable_track_count": int(reliable_count),
        "threat_level": _max_threat_level(threat_levels) if threat_levels else "none",
        "tracks": tracks_out,
    }


def _neu_waypoints_to_latlon(
    waypoints: Any,
    geo_origin: Optional[Dict[str, Any]],
) -> List[Dict[str, float]]:
    if not isinstance(waypoints, list):
        return []
    points: List[Dict[str, float]] = []
    for item in waypoints:
        converted = _neu_point_to_latlon(item, geo_origin)
        if converted is not None:
            points.append(converted)
    return points


def _avoidance_path_to_viz(
    path: Any,
    geo_origin: Optional[Dict[str, Any]],
) -> Optional[Dict[str, Any]]:
    if not isinstance(path, dict) or not path.get("valid"):
        return None
    points = _neu_waypoints_to_latlon(path.get("waypoints"), geo_origin)
    if len(points) < 2:
        return None
    return {
        "algorithm": path.get("algorithm"),
        "points": points,
        "threat_version": int(path.get("threat_version") or 0),
        "total_distance_m": json_safe_float(path.get("total_distance_m")),
        "estimated_time_s": json_safe_float(path.get("estimated_time_s")),
        "min_threat_clearance_m": path.get("min_threat_clearance_m"),
        "metadata": dict(path.get("metadata") or {}),
    }


def _avoidance_threats_to_ws(
    zones: Any,
    geo_origin: Optional[Dict[str, Any]],
) -> List[Dict[str, Any]]:
    """Convert NEU cylindrical threat zones to CAC ThreatZone lat/lon records."""
    if not isinstance(zones, list):
        return []
    rows: List[Dict[str, Any]] = []
    for index, zone in enumerate(zones):
        if not isinstance(zone, dict):
            continue
        center = zone.get("center") or zone.get("center_ne")
        converted = _neu_point_to_latlon(center, geo_origin)
        if converted is None:
            continue
        radius = json_safe_float(zone.get("radius_m", zone.get("radius")), 0.0)
        if radius <= 0.0:
            continue
        source_id = str(zone.get("source_id") or zone.get("id") or f"threat-{index}")
        rows.append(
            {
                "id": source_id,
                "type": "sam",
                "center": {"lat": converted["lat"], "lon": converted["lon"]},
                "radius": radius,
                "threat_level": json_safe_float(zone.get("threat_level"), 1.0),
                "coalition": "red",
                "is_dynamic": bool(zone.get("is_dynamic", False)),
            }
        )
    return rows


def _eta_from_path_tracking(
    tracking: Optional[Dict[str, Any]],
    *,
    path: Optional[Dict[str, Any]] = None,
    cruise_speed_mps: float = 160.0,
) -> Dict[str, Optional[float]]:
    """Derive block ETA from follower progress and/or planner path metrics.

    When threats force a replan, ``path_length_m`` / ``estimated_time_s`` change and
    remaining ETA updates on the next tick.
    """
    tracking = tracking if isinstance(tracking, dict) else {}
    path = path if isinstance(path, dict) else {}
    speed = max(float(cruise_speed_mps or 160.0), 1.0)

    path_length = json_safe_float(tracking.get("path_length_m"), 0.0)
    progress = json_safe_float(tracking.get("progress_m"), 0.0)
    ratio = tracking.get("completion_ratio")
    ratio_f = json_safe_float(ratio, 0.0) if ratio is not None else None

    planned_distance = json_safe_float(path.get("total_distance_m"), 0.0)
    planned_time = json_safe_float(path.get("estimated_time_s"), 0.0)
    if path_length <= 1.0 and planned_distance > 1.0:
        path_length = planned_distance
        if ratio_f is not None:
            progress = max(0.0, min(path_length, path_length * ratio_f))

    if path_length > 1.0:
        remaining_m = max(0.0, path_length - progress)
        estimated_duration_s = (
            planned_time if planned_time > 0.0 else path_length / speed
        )
        if planned_time > 0.0 and ratio_f is not None:
            eta_remaining_s = max(0.0, planned_time * (1.0 - max(0.0, min(1.0, ratio_f))))
        else:
            eta_remaining_s = remaining_m / speed
        return {
            "path_length_m": path_length,
            "progress_m": progress,
            "remaining_m": remaining_m,
            "estimated_duration_s": estimated_duration_s,
            "eta_remaining_s": eta_remaining_s,
            "completion_ratio": (progress / path_length) if path_length > 1.0e-6 else 0.0,
        }

    if planned_time > 0.0:
        frac = max(0.0, min(1.0, ratio_f if ratio_f is not None else 0.0))
        return {
            "path_length_m": planned_distance if planned_distance > 0.0 else None,
            "progress_m": None,
            "remaining_m": None,
            "estimated_duration_s": planned_time,
            "eta_remaining_s": max(0.0, planned_time * (1.0 - frac)),
            "completion_ratio": frac,
        }

    return {
        "path_length_m": None,
        "progress_m": None,
        "remaining_m": None,
        "estimated_duration_s": None,
        "eta_remaining_s": None,
        "completion_ratio": ratio_f,
    }


def _build_avoidance_viz(
    avoidance: Dict[str, Any],
    geo_origin: Optional[Dict[str, Any]],
) -> Dict[str, Any]:
    tracking = avoidance.get("path_tracking") or avoidance.get("follower_diagnostics") or {}
    if not isinstance(tracking, dict):
        tracking = {}
    active_path = avoidance.get("active_path") if isinstance(avoidance.get("active_path"), dict) else {}
    rtb_path = avoidance.get("rtb_path") if isinstance(avoidance.get("rtb_path"), dict) else {}
    phase = str(avoidance.get("phase") or "").strip().lower()
    path_for_eta = rtb_path if phase in {"rtb", "complete", "completed"} else active_path
    eta = _eta_from_path_tracking(tracking, path=path_for_eta)
    group_etas: Dict[str, Dict[str, Optional[float]]] = {}
    groups = tracking.get("groups") if isinstance(tracking.get("groups"), dict) else {}
    raw_group_paths = avoidance.get("group_paths") if isinstance(avoidance.get("group_paths"), list) else []
    group_path_lookup = {
        str(item.get("group_id")): item
        for item in raw_group_paths
        if isinstance(item, dict) and item.get("group_id") is not None
    }
    for group_id, group_tracking in groups.items():
        if not isinstance(group_tracking, dict):
            continue
        group_bundle = group_path_lookup.get(str(group_id)) or {}
        if phase in {"rtb", "complete", "completed"}:
            group_path = group_bundle.get("rtb_path") or avoidance.get("rtb_path")
        else:
            group_path = group_bundle.get("active_path") or path_for_eta
        if not isinstance(group_path, dict):
            group_path = path_for_eta
        group_etas[str(group_id)] = _eta_from_path_tracking(group_tracking, path=group_path)

    return {
        "algorithm": avoidance.get("algorithm"),
        "decision_mode": avoidance.get("decision_mode"),
        "phase": avoidance.get("phase"),
        "threat_version": int(avoidance.get("threat_version") or 0),
        "active_path_version": int(avoidance.get("active_path_version") or 0),
        "candidate_path_version": int(avoidance.get("candidate_path_version") or 0),
        "replan_count": int(avoidance.get("replan_count") or 0),
        "initial_planning_time_ms": json_safe_float(avoidance.get("initial_planning_time_ms")),
        "last_planning_time_ms": json_safe_float(avoidance.get("last_planning_time_ms")),
        "last_replan_time_ms": json_safe_float(avoidance.get("last_replan_time_ms")),
        "last_planning_status": avoidance.get("last_planning_status"),
        "last_replan_trigger": avoidance.get("last_replan_trigger"),
        "last_replan_outcome": avoidance.get("last_replan_outcome"),
        "last_failure_reason": avoidance.get("last_failure_reason"),
        "pending_command_id": avoidance.get("pending_command_id"),
        "runtime_replan_allowed": bool(avoidance.get("runtime_replan_allowed", True)),
        "replan_requires_approval": bool(avoidance.get("replan_requires_approval", False)),
        "active_path_frozen": bool(avoidance.get("active_path_frozen", False)),
        "threat_exposure_s": json_safe_float(avoidance.get("threat_exposure_s")),
        "max_threat_exposure_s": json_safe_float(avoidance.get("max_threat_exposure_s")),
        "exposure_budget_ok": bool(avoidance.get("exposure_budget_ok", True)),
        "path_tracking": {
            "completion_ratio": json_safe_float(
                eta.get("completion_ratio", tracking.get("completion_ratio")),
            ),
            "cross_track_error_m": json_safe_float(tracking.get("cross_track_error_m")),
            "applied_lookahead_m": json_safe_float(tracking.get("applied_lookahead_m")),
            "base_lookahead_m": json_safe_float(tracking.get("base_lookahead_m")),
            "corner_guard_active": bool(tracking.get("corner_guard_active", False)),
            "path_length_m": eta.get("path_length_m"),
            "progress_m": eta.get("progress_m"),
            "remaining_m": eta.get("remaining_m"),
            "estimated_duration_s": eta.get("estimated_duration_s"),
            "eta_remaining_s": eta.get("eta_remaining_s"),
            "groups": groups,
            "group_etas": group_etas,
        },
        "initial_path": _avoidance_path_to_viz(avoidance.get("initial_path"), geo_origin),
        "active_path": _avoidance_path_to_viz(avoidance.get("active_path"), geo_origin),
        "candidate_path": _avoidance_path_to_viz(avoidance.get("candidate_path"), geo_origin),
        "rtb_path": _avoidance_path_to_viz(avoidance.get("rtb_path"), geo_origin),
        "group_paths": _build_avoidance_group_paths_viz(avoidance, geo_origin),
        "group_count": int(avoidance.get("group_count") or 0),
        "estimated_duration_s": eta.get("estimated_duration_s"),
        "eta_remaining_s": eta.get("eta_remaining_s"),
    }


def _haversine_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    d_phi = math.radians(lat2 - lat1)
    d_lambda = math.radians(lon2 - lon1)
    a = math.sin(d_phi / 2.0) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(d_lambda / 2.0) ** 2
    return 2.0 * 6371000.0 * math.atan2(math.sqrt(a), math.sqrt(max(1e-12, 1.0 - a)))


def _agent_latlon(agent: Dict[str, Any]) -> Optional[Tuple[float, float]]:
    geo = agent.get("geodetic")
    if isinstance(geo, (list, tuple)) and len(geo) >= 2:
        try:
            lon = float(geo[0])
            lat = float(geo[1])
            if math.isfinite(lat) and math.isfinite(lon):
                return lat, lon
        except (TypeError, ValueError):
            return None
    return None


def _agent_speed_mps(agent: Dict[str, Any], default: float = 120.0) -> float:
    vel = agent.get("velocity")
    try:
        if isinstance(vel, dict):
            speed = float(vel.get("speed") or 0.0)
            if speed > 1.0:
                return speed
            vx = float(vel.get("vx") or 0.0)
            vy = float(vel.get("vy") or 0.0)
            speed = math.hypot(vx, vy)
            if speed > 1.0:
                return speed
        elif isinstance(vel, (list, tuple)) and len(vel) >= 2:
            speed = math.hypot(float(vel[0]), float(vel[1]))
            if speed > 1.0:
                return speed
    except (TypeError, ValueError):
        pass
    return max(float(default), 1.0)


def _point_latlon(point: Any) -> Optional[Tuple[float, float]]:
    if isinstance(point, dict):
        try:
            if "lat" in point and "lon" in point:
                return float(point["lat"]), float(point["lon"])
            geo = point.get("geodetic")
            if isinstance(geo, (list, tuple)) and len(geo) >= 2:
                return float(geo[1]), float(geo[0])
        except (TypeError, ValueError):
            return None
    if isinstance(point, (list, tuple)) and len(point) >= 2:
        try:
            # Prefer [lat, lon] only when values look swapped; orchestration uses {lat,lon}.
            a, b = float(point[0]), float(point[1])
            # Heuristic: lon roughly in [-180,180], lat in [-90,90]; first value > 90 => lon-first.
            if abs(a) > 90.0 and abs(b) <= 90.0:
                return b, a
            if abs(b) > 90.0 and abs(a) <= 90.0:
                return a, b
            # Default orchestration NEU→LLA dicts; list form often [lon, lat].
            return b, a
        except (TypeError, ValueError):
            return None
    return None


def _polyline_total_and_remaining_m(
    route: Any,
    *,
    route_index: int = 0,
    current: Optional[Tuple[float, float]] = None,
) -> Tuple[float, float]:
    points: List[Tuple[float, float]] = []
    if isinstance(route, list):
        for item in route:
            pt = _point_latlon(item)
            if pt is not None:
                points.append(pt)
    if len(points) < 1:
        return 0.0, 0.0
    total = 0.0
    for i in range(len(points) - 1):
        total += _haversine_m(points[i][0], points[i][1], points[i + 1][0], points[i + 1][1])
    idx = max(0, min(int(route_index or 0), len(points) - 1))
    remaining = 0.0
    if current is not None:
        remaining += _haversine_m(current[0], current[1], points[idx][0], points[idx][1])
    for i in range(idx, len(points) - 1):
        remaining += _haversine_m(points[i][0], points[i][1], points[i + 1][0], points[i + 1][1])
    if total <= 1.0 and remaining > 1.0:
        total = remaining
    return total, max(0.0, remaining)


def _eta_pair_from_distance(total_m: float, remaining_m: float, speed_mps: float) -> Dict[str, Optional[float]]:
    speed = max(float(speed_mps), 1.0)
    if total_m <= 1.0 and remaining_m <= 1.0:
        return {"estimated_duration_s": None, "eta_remaining_s": None}
    planned = max(total_m, remaining_m) / speed
    remaining = max(0.0, remaining_m) / speed
    return {"estimated_duration_s": planned, "eta_remaining_s": remaining}


def _eta_from_progress_ratio(
    progress: float,
    *,
    target: float = 1.0,
    sim_time_s: float = 0.0,
    min_progress: float = 0.03,
) -> Dict[str, Optional[float]]:
    p = max(0.0, float(progress))
    goal = max(float(target), 1e-6)
    t = max(float(sim_time_s), 0.0)
    if p < min_progress or t < 1.0:
        return {"estimated_duration_s": None, "eta_remaining_s": None}
    if p >= goal:
        return {"estimated_duration_s": t, "eta_remaining_s": 0.0}
    rate = p / t
    if rate <= 1e-9:
        return {"estimated_duration_s": None, "eta_remaining_s": None}
    planned = goal / rate
    remaining = max(0.0, (goal - p) / rate)
    return {"estimated_duration_s": planned, "eta_remaining_s": remaining}


def _lookup_agent_by_uid(agents: List[Dict[str, Any]], uid: str) -> Optional[Dict[str, Any]]:
    for agent in agents:
        if isinstance(agent, dict) and str(agent.get("uid") or "") == uid:
            return agent
    return None


def _estimate_search_track_block_eta(
    *,
    preset: str,
    stage: str,
    stage_status: str,
    phase: str,
    agent: Dict[str, Any],
    orchestration_agent: Optional[Dict[str, Any]],
    progress: Optional[Dict[str, Any]],
    metrics: Optional[Dict[str, Any]],
    sim_time_s: float,
    all_agents: List[Dict[str, Any]],
) -> Dict[str, Optional[float]]:
    """Realtime ETA for search / track_strike current gantt blocks (not fixed templates)."""
    if stage_status not in {"running", "blocked"}:
        return {"estimated_duration_s": None, "eta_remaining_s": None}

    preset_key = str(preset or "").strip().lower()
    stage_key = str(stage or "").strip().lower()
    phase_key = normalize_cluster_phase(phase)
    progress = progress if isinstance(progress, dict) else {}
    metrics = metrics if isinstance(metrics, dict) else {}
    speed = _agent_speed_mps(agent, default=150.0)
    current = _agent_latlon(agent)
    orch = orchestration_agent if isinstance(orchestration_agent, dict) else {}

    if stage_key == "rtb" or phase_key == "rtb":
        dep = orch.get("active_target") if str((orch.get("active_target") or {}).get("kind") or "") == "rtb" else None
        if not isinstance(dep, dict):
            # departure points live on orchestration root; caller may pass via orch.
            dep = orch.get("departure_point")
        if isinstance(dep, dict) and current is not None:
            target = _point_latlon(dep)
            if target is not None:
                rem = _haversine_m(current[0], current[1], target[0], target[1])
                return _eta_pair_from_distance(rem, rem, speed)
        rtb_ratio = progress.get("rtb_progress")
        if rtb_ratio is None:
            rtb_ratio = metrics.get("rtb_progress")
        if rtb_ratio is not None:
            return _eta_from_progress_ratio(float(rtb_ratio), target=1.0, sim_time_s=sim_time_s, min_progress=0.02)
        return {"estimated_duration_s": None, "eta_remaining_s": None}

    if stage_key in {"area_search", "patrol", "search", "gap_fill"}:
        route = orch.get("planned_route") or []
        route_index = int(orch.get("route_index") or 0)
        active = orch.get("active_target") if isinstance(orch.get("active_target"), dict) else None
        if stage_key == "gap_fill" or bool(orch.get("is_gap_assignee")):
            if active is not None and current is not None:
                target = _point_latlon(active)
                if target is not None:
                    rem = _haversine_m(current[0], current[1], target[0], target[1])
                    return _eta_pair_from_distance(max(rem, 1.0), rem, speed)
        total_m, remaining_m = _polyline_total_and_remaining_m(
            route, route_index=route_index, current=current,
        )
        path_eta: Dict[str, Optional[float]] = {"estimated_duration_s": None, "eta_remaining_s": None}
        if remaining_m > 1.0:
            path_eta = _eta_pair_from_distance(total_m, remaining_m, speed)

        search = progress.get("search") if isinstance(progress.get("search"), dict) else {}
        coverage = search.get("coverage_ratio")
        if coverage is None:
            coverage = metrics.get("coverage")
        target_ratio = float(search.get("target_ratio") or 0.85)
        cov_eta = _eta_from_progress_ratio(
            float(coverage or 0.0),
            target=target_ratio,
            sim_time_s=sim_time_s,
            min_progress=0.02,
        )
        identified = float(progress.get("targets_identified") or metrics.get("targets_identified") or 0.0)
        required = float(progress.get("targets_required") or metrics.get("targets_required") or 0.0)
        id_eta: Dict[str, Optional[float]] = {"estimated_duration_s": None, "eta_remaining_s": None}
        if required > 0:
            id_eta = _eta_from_progress_ratio(
                identified / required,
                target=1.0,
                sim_time_s=sim_time_s,
                min_progress=0.02,
            )
        # Search block ends when coverage + identify objectives are both met —
        # usually well before the full patrol polyline is flown.
        rem_candidates = [
            v for v in (cov_eta.get("eta_remaining_s"), id_eta.get("eta_remaining_s"))
            if isinstance(v, (int, float))
        ]
        plan_candidates = [
            v for v in (cov_eta.get("estimated_duration_s"), id_eta.get("estimated_duration_s"))
            if isinstance(v, (int, float))
        ]
        objective_eta: Optional[Dict[str, Optional[float]]] = None
        if rem_candidates:
            objective_eta = {
                "estimated_duration_s": max(plan_candidates) if plan_candidates else max(rem_candidates),
                "eta_remaining_s": max(rem_candidates),
            }

        use_objective_bound = (
            preset_key == "search"
            or stage_key in {"area_search", "search"}
        )
        if use_objective_bound:
            if objective_eta is not None and path_eta.get("eta_remaining_s") is not None:
                return {
                    "estimated_duration_s": min(
                        float(objective_eta["estimated_duration_s"]),
                        float(path_eta["estimated_duration_s"] or objective_eta["estimated_duration_s"]),
                    ),
                    "eta_remaining_s": min(
                        float(objective_eta["eta_remaining_s"]),
                        float(path_eta["eta_remaining_s"]),
                    ),
                }
            if objective_eta is not None:
                return objective_eta
            if path_eta.get("eta_remaining_s") is not None:
                return path_eta
            return cov_eta

        if path_eta.get("eta_remaining_s") is not None:
            return path_eta
        if objective_eta is not None:
            return objective_eta
        return cov_eta

    if stage_key in {"detect", "track_target"}:
        strike = progress.get("strike") if isinstance(progress.get("strike"), dict) else {}
        assignments = strike.get("track_assignments") or strike.get("assignments") or {}
        target_uid = None
        if isinstance(assignments, dict):
            target_uid = assignments.get(str(agent.get("uid") or ""))
        if target_uid:
            target_agent = _lookup_agent_by_uid(all_agents, str(target_uid))
            target_ll = _agent_latlon(target_agent) if target_agent else None
            frozen = strike.get("frozen_targets") if isinstance(strike.get("frozen_targets"), dict) else {}
            if target_ll is None and str(target_uid) in frozen:
                target_ll = _point_latlon(frozen.get(str(target_uid)))
            if target_ll is not None and current is not None:
                rem = _haversine_m(current[0], current[1], target_ll[0], target_ll[1])
                return _eta_pair_from_distance(max(rem, 1.0), rem, speed)
        identified = float(
            strike.get("targets_identified")
            or progress.get("targets_identified")
            or metrics.get("targets_identified")
            or 0.0
        )
        required = float(
            strike.get("identify_required")
            or strike.get("targets_required")
            or progress.get("targets_required")
            or 1.0
        )
        return _eta_from_progress_ratio(
            identified / max(required, 1.0),
            target=1.0,
            sim_time_s=sim_time_s,
            min_progress=0.02,
        )

    if stage_key == "engage":
        strike = progress.get("strike") if isinstance(progress.get("strike"), dict) else {}
        assignments = strike.get("assignments") or strike.get("track_assignments") or {}
        target_uid = None
        if isinstance(assignments, dict):
            target_uid = assignments.get(str(agent.get("uid") or ""))
        aim_points = strike.get("aim_points") if isinstance(strike.get("aim_points"), dict) else {}
        if target_uid and current is not None:
            target_ll = None
            if str(target_uid) in aim_points:
                target_ll = _point_latlon(aim_points.get(str(target_uid)))
            if target_ll is None:
                target_agent = _lookup_agent_by_uid(all_agents, str(target_uid))
                target_ll = _agent_latlon(target_agent) if target_agent else None
            if target_ll is not None:
                rem = _haversine_m(current[0], current[1], target_ll[0], target_ll[1])
                # Keep a small terminal window for weapon employment after arrival.
                return _eta_pair_from_distance(max(rem, 1.0), rem + 8.0 * speed, speed)
        destroyed = float(strike.get("targets_destroyed") or metrics.get("targets_destroyed") or 0.0)
        total = float(strike.get("targets_total") or metrics.get("targets_total") or 0.0)
        if total <= 0:
            total = float(strike.get("targets_required") or 0.0)
        if total > 0:
            return _eta_from_progress_ratio(
                destroyed / total,
                target=1.0,
                sim_time_s=sim_time_s,
                min_progress=0.02,
            )
        return {"estimated_duration_s": None, "eta_remaining_s": None}

    if stage_key == "takeoff_with_route":
        # Climb-out heuristic from altitude if available.
        geo = agent.get("geodetic")
        alt = float(geo[2]) if isinstance(geo, (list, tuple)) and len(geo) >= 3 else 0.0
        target_alt = 2500.0
        if alt >= target_alt:
            return {"estimated_duration_s": max(sim_time_s, 1.0), "eta_remaining_s": 0.0}
        climb_rate = 20.0
        rem = max(0.0, (target_alt - alt) / climb_rate)
        return {"estimated_duration_s": rem + max(sim_time_s, 0.0), "eta_remaining_s": rem}

    # Avoidance handled elsewhere; keep generic progress fallback for unknown stages.
    if preset_key == "cluster_avoidance":
        return {"estimated_duration_s": None, "eta_remaining_s": None}
    return {"estimated_duration_s": None, "eta_remaining_s": None}


def _uid_to_avoidance_group_eta(
    avoidance_viz: Optional[Dict[str, Any]],
) -> Dict[str, Dict[str, Optional[float]]]:
    """Map aircraft uid → ETA metrics for its planning group (fallback: fleet ETA)."""
    if not isinstance(avoidance_viz, dict):
        return {}
    tracking = avoidance_viz.get("path_tracking") or {}
    group_etas = tracking.get("group_etas") if isinstance(tracking.get("group_etas"), dict) else {}
    fleet_eta = {
        "estimated_duration_s": avoidance_viz.get("estimated_duration_s"),
        "eta_remaining_s": avoidance_viz.get("eta_remaining_s"),
        "path_length_m": tracking.get("path_length_m"),
        "progress_m": tracking.get("progress_m"),
        "remaining_m": tracking.get("remaining_m"),
        "completion_ratio": tracking.get("completion_ratio"),
    }
    mapping: Dict[str, Dict[str, Optional[float]]] = {}
    for item in avoidance_viz.get("group_paths") or []:
        if not isinstance(item, dict):
            continue
        group_id = str(item.get("group_id") or "")
        eta = group_etas.get(group_id) if group_id else None
        if not isinstance(eta, dict):
            eta = fleet_eta
        for uid in item.get("member_ids") or []:
            uid_s = str(uid)
            if uid_s:
                mapping[uid_s] = eta
    return mapping


def _resolve_gantt_assignment(
    *,
    preset: str,
    phase: str,
    is_leader: bool,
    alive: bool,
    orchestration_agent: Optional[Dict[str, Any]] = None,
    agent: Optional[Dict[str, Any]] = None,
) -> tuple[str, str, str]:
    if not alive:
        return "已损失", "wait", "failed"
    agent_row = agent if isinstance(agent, dict) else {}
    orch = orchestration_agent if isinstance(orchestration_agent, dict) else {}
    if bool(agent_row.get("comm_loss_rtb")) or bool(orch.get("comm_loss_rtb")):
        return "通信中断返航", "rtb", "running"
    phase_key = normalize_cluster_phase(phase)
    preset_key = str(preset or "search").strip().lower()

    if phase_key == "takeoff":
        return "起飞并下达航线", "takeoff_with_route", "running"
    if phase_key == "rtb":
        if bool(agent_row.get("rtb_home_reached")) or bool(orch.get("rtb_home_reached")):
            return "返航完成", "rtb", "done"
        return "返航", "rtb", "running"
    if phase_key == "completed":
        return "任务完成", "rtb", "done"
    if phase_key == "idle":
        return "等待", "wait", "pending"

    if bool(orch.get("is_gap_assignee")) or str((orch.get("active_target") or {}).get("kind") or "") == "gap":
        return "漏扫补位", "gap_fill", "running"

    if preset_key == "cluster_avoidance":
        if phase_key in {"patrol", "penetration", "replan_pending"}:
            label = "带队突防追踪" if is_leader else "编队协同突防"
            return label, "patrol", "running"
    if preset_key == "track_strike":
        if phase_key == "patrol":
            label = "带队区域搜索" if is_leader else "编队跟随搜索"
            return label, "area_search", "running"
        if phase_key == "detect":
            return "探测识别", "detect", "running"
        if phase_key == "engage":
            return "打击", "engage", "running"
    if phase_key == "patrol":
        label = "带队区域搜索" if is_leader else "编队跟随搜索"
        return label, "area_search", "running"
    if phase_key == "detect":
        return "探测识别", "detect", "running"
    if phase_key == "engage":
        return "打击", "engage", "running"
    return "待命", "wait", "pending"


def _build_cluster_aircraft_gantt(
    snapshot: Dict[str, Any],
    *,
    preset: str,
    phase: str,
    avoidance_viz: Optional[Dict[str, Any]] = None,
) -> List[Dict[str, Any]]:
    """Per-aircraft current-block assignment + ETA for realtime gantt."""
    friendly = str(friendly_coalition_for_preset(preset) or "red").lower()
    agents = snapshot.get("agents") if isinstance(snapshot.get("agents"), list) else []
    formations = _friendly_formations_from_snapshot(snapshot, preset)
    leaders = {
        str(group.get("leader_id"))
        for group in formations
        if group.get("leader_id")
    }
    group_eta_by_uid = _uid_to_avoidance_group_eta(avoidance_viz)
    fleet_eta = {
        "estimated_duration_s": (avoidance_viz or {}).get("estimated_duration_s"),
        "eta_remaining_s": (avoidance_viz or {}).get("eta_remaining_s"),
    }
    orchestration = snapshot.get("cluster_orchestration") if isinstance(snapshot.get("cluster_orchestration"), dict) else {}
    orch_agents = orchestration.get("agents") if isinstance(orchestration.get("agents"), dict) else {}
    departure_points = orchestration.get("departure_points") if isinstance(orchestration.get("departure_points"), dict) else {}
    progress = snapshot.get("cluster_mission_progress") if isinstance(snapshot.get("cluster_mission_progress"), dict) else {}
    # Prefer already-normalized WS progress when adapter re-enters with enriched fields.
    metrics = snapshot.get("cluster_metrics") if isinstance(snapshot.get("cluster_metrics"), dict) else {}
    try:
        sim_time_s = float(snapshot.get("sim_time") or 0.0)
    except (TypeError, ValueError):
        sim_time_s = 0.0
    if not math.isfinite(sim_time_s):
        sim_time_s = 0.0
    if progress.get("rtb_progress") is None and snapshot.get("cluster_rtb_progress") is not None:
        progress = {**progress, "rtb_progress": snapshot.get("cluster_rtb_progress")}

    preset_key = str(preset or "").strip().lower()
    rows: List[Dict[str, Any]] = []
    for agent in agents:
        if not isinstance(agent, dict):
            continue
        uid = str(agent.get("uid") or "")
        if not uid:
            continue
        if _coalition_from_agent(agent) != friendly:
            continue
        alive = bool(agent.get("alive", True))
        is_leader = uid in leaders or (not leaders and len(rows) == 0)
        orch_agent = dict(orch_agents.get(uid) or {})
        if uid in departure_points and "departure_point" not in orch_agent:
            orch_agent["departure_point"] = departure_points.get(uid)
        assignment, stage, stage_status = _resolve_gantt_assignment(
            preset=preset,
            phase=phase,
            is_leader=is_leader,
            alive=alive,
            orchestration_agent=orch_agent,
            agent=agent,
        )
        row: Dict[str, Any] = {
            "aircraft_id": uid,
            "role": "leader" if is_leader else "wingman",
            "assignment": assignment,
            "stage": stage,
            "stage_status": stage_status,
        }
        failed_stage = agent.get("failed_stage") or orch_agent.get("failed_stage")
        if bool(agent.get("comm_loss_rtb")) or bool(orch_agent.get("comm_loss_rtb")):
            row["comm_loss_rtb"] = True
            if failed_stage:
                row["failed_stage"] = str(failed_stage)
        elif failed_stage:
            row["failed_stage"] = str(failed_stage)

        eta: Dict[str, Optional[float]] = {"estimated_duration_s": None, "eta_remaining_s": None}
        if stage_status in {"running", "blocked"}:
            if preset_key == "cluster_avoidance":
                eta = group_eta_by_uid.get(uid) or fleet_eta
            if eta.get("eta_remaining_s") is None:
                eta = _estimate_search_track_block_eta(
                    preset=preset_key,
                    stage=stage,
                    stage_status=stage_status,
                    phase=phase,
                    agent=agent,
                    orchestration_agent=orch_agent,
                    progress=progress,
                    metrics=metrics,
                    sim_time_s=sim_time_s,
                    all_agents=agents,
                )
        estimated = eta.get("estimated_duration_s")
        remaining = eta.get("eta_remaining_s")
        if estimated is not None:
            row["estimated_duration_s"] = float(estimated)
        if remaining is not None:
            row["eta_remaining_s"] = float(remaining)
        rows.append(row)
    return rows


def _build_avoidance_group_paths_viz(
    avoidance: Dict[str, Any],
    geo_origin: Optional[Dict[str, Any]],
) -> List[Dict[str, Any]]:
    """Convert per-subformation path bundles (and RTB) for Web map layers."""
    rows: List[Dict[str, Any]] = []
    raw_groups = avoidance.get("group_paths")
    if not isinstance(raw_groups, list):
        raw_groups = []
    rtb_by_group: Dict[str, Any] = {}
    for item in avoidance.get("rtb_group_paths") or []:
        if isinstance(item, dict) and item.get("group_id") is not None:
            rtb_by_group[str(item.get("group_id"))] = item.get("rtb_path")

    for item in raw_groups:
        if not isinstance(item, dict):
            continue
        group_id = str(item.get("group_id") or "")
        if not group_id:
            continue
        rows.append(
            {
                "group_id": group_id,
                "leader_id": item.get("leader_id") or item.get("leader_uid"),
                "member_ids": list(item.get("member_ids") or item.get("member_uids") or []),
                "formation_type": item.get("formation_type"),
                "initial_path": _avoidance_path_to_viz(item.get("initial_path"), geo_origin),
                "active_path": _avoidance_path_to_viz(item.get("active_path"), geo_origin),
                "candidate_path": _avoidance_path_to_viz(item.get("candidate_path"), geo_origin),
                "rtb_path": _avoidance_path_to_viz(rtb_by_group.get(group_id), geo_origin),
            }
        )

    # RTB-only groups that were not present in penetration group_paths.
    known = {str(row.get("group_id")) for row in rows}
    for group_id, rtb_path in rtb_by_group.items():
        if group_id in known:
            continue
        viz = _avoidance_path_to_viz(rtb_path, geo_origin)
        if viz is None:
            continue
        rows.append(
            {
                "group_id": group_id,
                "leader_id": None,
                "member_ids": [],
                "formation_type": None,
                "initial_path": None,
                "active_path": None,
                "candidate_path": None,
                "rtb_path": viz,
            }
        )
    rows.sort(key=lambda row: str(row.get("group_id") or ""))
    return rows


def _resolve_agent_geodetic(
    agent: Dict[str, Any],
    *,
    geo_origin: Optional[Dict[str, Any]] = None,
) -> Optional[tuple[float, float, float]]:
    """Resolve lon/lat/alt; fall back to NEU position when geodetic is invalid."""
    geodetic = agent.get("geodetic")
    position = agent.get("position")
    lon0, lat0, alt0 = _geo_origin_lla(geo_origin)

    lon: Optional[float] = None
    lat: Optional[float] = None
    alt = 0.0
    if isinstance(geodetic, list) and len(geodetic) >= 2:
        try:
            g_lon = float(geodetic[0])
            g_lat = float(geodetic[1])
        except (TypeError, ValueError):
            g_lon = g_lat = float("nan")
        if math.isfinite(g_lon) and math.isfinite(g_lat) and not (abs(g_lon) < 0.01 and abs(g_lat) < 0.01):
            lon = json_safe_float(g_lon)
            lat = json_safe_float(g_lat)
            alt = json_safe_float(geodetic[2] if len(geodetic) > 2 else 0.0)

    if (lon is None or lat is None) and isinstance(position, list) and len(position) >= 3:
        try:
            north = float(position[0])
            east = float(position[1])
            up = float(position[2])
        except (TypeError, ValueError):
            north = east = up = float("nan")
        if all(math.isfinite(v) for v in (north, east, up)):
            from envs.JSBSim.utils.utils import NEU2LLA

            ll_lon, ll_lat, ll_alt = NEU2LLA(north, east, up, lon0, lat0, alt0)
            lon = json_safe_float(ll_lon)
            lat = json_safe_float(ll_lat)
            alt = json_safe_float(ll_alt)

    if lon is None or lat is None:
        return None
    if isinstance(position, list) and len(position) >= 3:
        neu_up = json_safe_float(position[2])
        if alt <= 1.0 and neu_up > 1.0:
            alt = neu_up
    return lon, lat, alt


def agents_to_aircrafts(
    agents: List[Dict[str, Any]],
    sensors: Optional[Dict[str, Any]] = None,
    formation_lookup: Optional[Dict[str, Dict[str, Any]]] = None,
    *,
    sim_step: int = 0,
    geo_origin: Optional[Dict[str, Any]] = None,
    coverage_max_range_m: Optional[float] = None,
) -> List[Dict[str, Any]]:
    rows: List[Dict[str, Any]] = []
    for agent in agents:
        uid = str(agent.get("uid", ""))
        if not uid:
            continue
        resolved = _resolve_agent_geodetic(agent, geo_origin=geo_origin)
        if resolved is None:
            continue
        lon, lat, alt = resolved
        heading = json_safe_float(agent.get("heading_deg", 0.0))
        alive = bool(agent.get("alive", True))
        coalition = _coalition_from_agent(agent)
        sensor_status = _sensor_status_for_agent(
            uid, sensors, coverage_max_range_m=coverage_max_range_m
        )
        velocity_raw = agent.get("velocity")
        if isinstance(velocity_raw, list) and len(velocity_raw) >= 2:
            vx = json_safe_float(velocity_raw[0])
            vy = json_safe_float(velocity_raw[1])
            vz = json_safe_float(velocity_raw[2] if len(velocity_raw) > 2 else 0.0)
            speed = json_safe_float((vx * vx + vy * vy + vz * vz) ** 0.5)
            # Align radar fan with coverage paint (ground track when moving).
            if speed >= 2.0:
                heading = json_safe_float((math.degrees(math.atan2(vy, vx)) + 360.0) % 360.0)
        else:
            vx = vy = vz = speed = 0.0
        if abs(lon) < 0.01 and abs(lat) < 0.01 and alt <= 1.0 and speed <= 0.0:
            continue
        if speed <= 0.0 and alive and alt <= 1.0:
            continue
        aircraft_type = str(agent.get("aircraft_type") or "fixed_wing").strip().lower()
        jsbsim_model = str(agent.get("model") or "").strip().lower()
        if jsbsim_model in {"ah1s", "helicopter", "helo"}:
            aircraft_type = "rotary_wing"
        formation_id = agent.get("formation_id")
        formation_meta = formation_lookup.get(str(formation_id)) if formation_lookup and formation_id else None
        formation_info: Dict[str, Any] = {
            "formation_id": formation_id,
            "role": agent.get("formation_role"),
        }
        if formation_meta:
            if formation_meta.get("leader_id"):
                formation_info["leader_id"] = formation_meta["leader_id"]
            if formation_meta.get("formation_type"):
                formation_info["formation_type"] = formation_meta["formation_type"]
        row = {
            "id": uid,
            "name": uid,
            "position": {"lon": lon, "lat": lat, "alt": alt},
            "attitude": {"heading": heading, "pitch": 0.0, "roll": 0.0},
            "velocity": {"speed": speed, "vx": vx, "vy": vy, "vz": vz},
            "coalition": coalition,
            "type": aircraft_type,
            "aircraft_type": aircraft_type,
            "model": jsbsim_model or ("ah1s" if aircraft_type == "rotary_wing" else "f16"),
            "status": "active" if alive else "destroyed",
            "formationInfo": formation_info,
        }
        tactical_mode = agent.get("tactical_mode")
        opponent_behavior = agent.get("opponent_behavior")
        if tactical_mode or opponent_behavior:
            row["tacticalInfo"] = {
                "current_tactic": str(tactical_mode or opponent_behavior),
                "intent_assessment": str(opponent_behavior or tactical_mode),
                "target_id": agent.get("assigned_target_id"),
            }
        if sensor_status is not None:
            row["has_radar"] = True
            row["sensorStatus"] = sensor_status
        rows.append(row)
    return rows


_SIM_EVENT_TO_BATTLEFIELD = {
    "missile_launched": "missile_launch",
    "missile_hit": "missile_hit",
    "missile_miss": "missile_miss",
    "aircraft_destroyed": "aircraft_destroyed",
}


def missiles_from_snapshot(snapshot: Dict[str, Any]) -> List[Dict[str, Any]]:
    rows: List[Dict[str, Any]] = []
    for missile in snapshot.get("missiles") or []:
        if not isinstance(missile, dict):
            continue
        uid = str(missile.get("uid") or "")
        if not uid:
            continue
        geodetic = missile.get("geodetic") or [0.0, 0.0, 0.0]
        velocity = missile.get("velocity") or [0.0, 0.0, 0.0]
        if not isinstance(geodetic, list) or len(geodetic) < 2:
            continue
        if not all(math.isfinite(json_safe_float(v)) for v in geodetic[:2]):
            continue
        lon = json_safe_float(geodetic[0])
        lat = json_safe_float(geodetic[1])
        alt = json_safe_float(geodetic[2] if len(geodetic) > 2 else 0.0)
        vx = json_safe_float(velocity[0] if len(velocity) > 0 else 0.0)
        vy = json_safe_float(velocity[1] if len(velocity) > 1 else 0.0)
        vz = json_safe_float(velocity[2] if len(velocity) > 2 else 0.0)
        speed = json_safe_float((vx * vx + vy * vy + vz * vz) ** 0.5)
        coalition = str(missile.get("coalition") or "red").lower()
        if coalition not in ("red", "blue"):
            coalition = "red"
        rows.append(
            {
                "id": uid,
                "position": {"lon": lon, "lat": lat, "alt": alt},
                "velocity": {"speed": speed, "vx": vx, "vy": vy, "vz": vz},
                "target_id": missile.get("target_uid"),
                "parent_id": missile.get("parent_uid"),
                "coalition": coalition,
                "status": str(missile.get("status") or "active"),
                "type": missile.get("model"),
            }
        )
    return rows


def step_events_to_battlefield_events(
    step_events: List[Dict[str, Any]],
    *,
    sim_time: float,
    agents: Optional[List[Dict[str, Any]]] = None,
) -> List[Dict[str, Any]]:
    agents_by_uid: Dict[str, Dict[str, Any]] = {}
    for agent in agents or []:
        if isinstance(agent, dict) and agent.get("uid"):
            agents_by_uid[str(agent["uid"])] = agent

    rows: List[Dict[str, Any]] = []
    for idx, evt in enumerate(step_events):
        if not isinstance(evt, dict):
            continue
        raw_type = str(evt.get("type") or "")
        bf_type = _SIM_EVENT_TO_BATTLEFIELD.get(raw_type)
        if bf_type is None:
            continue
        step = int(evt.get("step") or 0)
        missile_uid = str(evt.get("missile_uid") or "")
        parent_uid = str(evt.get("parent_uid") or "")
        target_uid = str(evt.get("target_uid") or "")
        event_id = f"{raw_type}-{step}-{missile_uid or parent_uid or idx}"
        data: Dict[str, Any] = dict(evt)
        geo_from_evt = evt.get("geo_position")
        if isinstance(geo_from_evt, dict):
            data["geo_position"] = {
                "lon": json_safe_float(geo_from_evt.get("lon")),
                "lat": json_safe_float(geo_from_evt.get("lat")),
                "alt": json_safe_float(geo_from_evt.get("alt", 0.0)),
            }
        elif "lon" in evt and "lat" in evt:
            data["geo_position"] = {
                "lon": json_safe_float(evt.get("lon")),
                "lat": json_safe_float(evt.get("lat")),
                "alt": json_safe_float(evt.get("alt", 0.0)),
            }
        elif target_uid and target_uid in agents_by_uid:
            geo = agents_by_uid[target_uid].get("geodetic") or []
            if isinstance(geo, list) and len(geo) >= 2:
                data["geo_position"] = {
                    "lon": json_safe_float(geo[0]),
                    "lat": json_safe_float(geo[1]),
                    "alt": json_safe_float(geo[2] if len(geo) > 2 else 0.0),
                }
        message = {
            "missile_launch": "导弹发射",
            "missile_hit": "导弹命中",
            "missile_miss": "导弹未命中",
            "aircraft_destroyed": "目标击毁",
        }.get(bf_type, bf_type)
        rows.append(
            {
                "id": event_id,
                "timestamp": sim_time,
                "type": bf_type,
                "priority": "high" if bf_type in ("missile_hit", "aircraft_destroyed") else "medium",
                "source_id": parent_uid or missile_uid or None,
                "target_id": target_uid or None,
                "message": message,
                "data": data,
            }
        )
        # Mirror hit as aircraft_destroyed so 3D explosion always has a typed boom event.
        if bf_type == "missile_hit" and target_uid:
            destroy_id = f"aircraft_destroyed-{step}-{target_uid}-{missile_uid or idx}"
            rows.append(
                {
                    "id": destroy_id,
                    "timestamp": sim_time,
                    "type": "aircraft_destroyed",
                    "priority": "high",
                    "source_id": parent_uid or missile_uid or None,
                    "target_id": target_uid,
                    "message": "目标击毁",
                    "data": dict(data),
                }
            )
    return rows


def accumulate_battlefield_events(
    existing: Optional[List[Dict[str, Any]]],
    new_events: List[Dict[str, Any]],
    *,
    limit: int = 500,
) -> List[Dict[str, Any]]:
    acc = list(existing or [])
    seen = {str(item.get("id")) for item in acc if isinstance(item, dict) and item.get("id")}
    for event in new_events:
        if not isinstance(event, dict):
            continue
        event_id = str(event.get("id") or "")
        if not event_id or event_id in seen:
            continue
        seen.add(event_id)
        acc.append(event)
    return acc[-limit:]


def cluster_snapshot_to_ws_state(
    snapshot: Dict[str, Any],
    *,
    task_meta: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Minimal battlefield_state payload for BattlefieldCommandPage cluster mode."""
    meta = task_meta or {}
    geo_origin = _resolve_path_geo_origin(snapshot, meta if isinstance(meta, dict) else None)
    agents = snapshot.get("agents") or []
    sensors = snapshot.get("sensors") if isinstance(snapshot.get("sensors"), dict) else None
    formation_lookup = _formation_lookup(snapshot)
    mission_geometry = snapshot.get("mission_geometry") or {}
    coverage_cfg = mission_geometry.get("coverage") if isinstance(mission_geometry, dict) else None
    coverage_max_range_m = None
    if isinstance(coverage_cfg, dict) and coverage_cfg.get("coverage_max_range_m") is not None:
        try:
            coverage_max_range_m = float(coverage_cfg.get("coverage_max_range_m"))
        except (TypeError, ValueError):
            coverage_max_range_m = None
    progress_early = snapshot.get("cluster_mission_progress") or {}
    search_early = progress_early.get("search") if isinstance(progress_early, dict) else None
    if coverage_max_range_m is None and isinstance(search_early, dict):
        try:
            raw_cap = search_early.get("coverage_max_range_m")
            coverage_max_range_m = float(raw_cap) if raw_cap is not None else None
        except (TypeError, ValueError):
            coverage_max_range_m = None
    aircrafts = agents_to_aircrafts(
        agents if isinstance(agents, list) else [],
        sensors,
        formation_lookup=formation_lookup,
        sim_step=int(snapshot.get("step", 0)),
        geo_origin=geo_origin,
        coverage_max_range_m=coverage_max_range_m,
    )
    step = int(snapshot.get("step", 0))
    sim_time = float(snapshot.get("sim_time", 0.0))
    missiles = missiles_from_snapshot(snapshot)
    step_events = snapshot.get("step_events") or []
    new_events = step_events_to_battlefield_events(
        step_events if isinstance(step_events, list) else [],
        sim_time=sim_time,
        agents=agents if isinstance(agents, list) else [],
    )
    accumulated = accumulate_battlefield_events(meta.get("battlefield_events"), new_events)
    cluster = snapshot.get("cluster") or {}
    search_area = mission_geometry.get("search_area") or {} if isinstance(mission_geometry, dict) else {}
    raw_phase = cluster.get("phase") or meta.get("phase", "patrol")

    state: Dict[str, Any] = {
        "step": step,
        "sim_time": sim_time,
        "time_interval": 0.1,
        "aircrafts": aircrafts,
        "missiles": missiles,
        "threat_zones": [],
        "comm_links": comm_links_from_snapshot(snapshot),
        "comm_messages": comm_messages_from_snapshot(snapshot),
        "events": accumulated,
        "cluster_phase": normalize_cluster_phase(raw_phase),
        "cluster_task_state": meta.get("task_state", "running"),
        "cluster_execution_mode": meta.get("execution_mode", "rule"),
        "cluster_time_scale": meta.get("time_scale", 1.0),
        "cluster_paused": meta.get("task_state") == "paused",
        "cluster_formation_type": meta.get("formation_type", "wedge"),
        "cluster_patrol_index": meta.get("patrol_index", 0),
        "cluster_patrol_waypoints": meta.get("patrol_waypoints", []),
        "cluster_preset_mission_type": cluster.get("preset") or meta.get("preset_mission_type", "search"),
        "cluster_decision_mode": cluster.get("decision_mode") or meta.get("decision_mode", "software_closed"),
        "cluster_operational_bbox": meta.get("operational_bbox", {}),
        "cluster_flight_control_mode": cluster.get("flight_mode", "rule_only"),
    }

    if search_area:
        state["cluster_operational_bbox"] = state["cluster_operational_bbox"] or _search_area_to_bbox(search_area)

    # Pending / restrike apply to search + strike + avoidance (not avoidance-only).
    state["cluster_pending_commands"] = snapshot.get("cluster_pending_commands") or []
    progress_preview = snapshot.get("cluster_mission_progress") or {}
    strike_preview = progress_preview.get("strike") if isinstance(progress_preview, dict) else {}
    restrike_flag = snapshot.get("cluster_restrike_pending")
    if restrike_flag is None and isinstance(strike_preview, dict):
        restrike_flag = strike_preview.get("restrike_pending")
    state["cluster_restrike_pending"] = bool(restrike_flag)

    avoidance = snapshot.get("cluster_avoidance") or {}
    avoidance_viz: Optional[Dict[str, Any]] = None
    if isinstance(avoidance, dict) and avoidance:
        state["cluster_avoidance"] = avoidance
        state["cluster_route_replan_pending"] = snapshot.get(
            "cluster_route_replan_pending"
        )

        zones = avoidance.get("threat_zones") or []
        if isinstance(zones, list):
            state["threat_zones_neu"] = zones
        threat_rows = _avoidance_threats_to_ws(zones, geo_origin)
        if threat_rows:
            state["threat_zones"] = threat_rows
        avoidance_viz = _build_avoidance_viz(avoidance, geo_origin)
        state["cluster_avoidance_viz"] = avoidance_viz
        state["cluster_path_geo_origin"] = geo_origin

    metrics = snapshot.get("cluster_metrics") or {}
    cells = snapshot.get("coverage_grid_cells") or snapshot.get("cluster_coverage_grid_cells")
    if not isinstance(cells, list):
        cells = None
    progress = snapshot.get("cluster_mission_progress")
    session_overlay = snapshot.get("session_overlay") or {}
    # 开环模式不再视为编队锁定；仅当会话覆盖显式设置 formation_locked 时才锁定，
    # 以支持开环模式下的手动编队变换/拆分/组合。
    formation_locked = bool(session_overlay.get("formation_locked", False))
    formation_events = snapshot.get("formation_events")
    state["cluster_mission_progress"] = normalize_mission_progress(
        progress,
        metrics,
        cells,
        formation_locked=formation_locked,
        formation_events=formation_events if isinstance(formation_events, list) else None,
    )
    if avoidance_viz is not None:
        tracking = avoidance_viz.get("path_tracking") or {}
        state["cluster_mission_progress"]["avoidance"] = {
            **(state["cluster_mission_progress"].get("avoidance") or {}),
            "route_progress": json_safe_float(tracking.get("completion_ratio")),
            "algorithm": avoidance_viz.get("algorithm"),
            "decision_mode": avoidance_viz.get("decision_mode"),
            "phase": avoidance_viz.get("phase"),
            "threat_version": avoidance_viz.get("threat_version"),
            "active_path_version": avoidance_viz.get("active_path_version"),
            "candidate_path_version": avoidance_viz.get("candidate_path_version"),
            "replan_count": avoidance_viz.get("replan_count"),
            "initial_planning_time_ms": avoidance_viz.get("initial_planning_time_ms"),
            "last_planning_time_ms": avoidance_viz.get("last_planning_time_ms"),
            "last_replan_time_ms": avoidance_viz.get("last_replan_time_ms"),
            "last_planning_status": avoidance_viz.get("last_planning_status"),
            "last_replan_trigger": avoidance_viz.get("last_replan_trigger"),
            "last_replan_outcome": avoidance_viz.get("last_replan_outcome"),
            "last_failure_reason": avoidance_viz.get("last_failure_reason"),
            "pending_command_id": avoidance_viz.get("pending_command_id"),
            "runtime_replan_allowed": avoidance_viz.get("runtime_replan_allowed"),
            "replan_requires_approval": avoidance_viz.get("replan_requires_approval"),
            "active_path_frozen": avoidance_viz.get("active_path_frozen"),
            "threat_exposure_s": avoidance_viz.get("threat_exposure_s"),
            "max_threat_exposure_s": avoidance_viz.get("max_threat_exposure_s"),
            "exposure_budget_ok": avoidance_viz.get("exposure_budget_ok"),
            "cross_track_error_m": tracking.get("cross_track_error_m"),
            "corner_guard_active": tracking.get("corner_guard_active"),
            "has_candidate_path": avoidance_viz.get("candidate_path") is not None,
            "path_length_m": tracking.get("path_length_m"),
            "progress_m": tracking.get("progress_m"),
            "remaining_m": tracking.get("remaining_m"),
            "estimated_duration_s": avoidance_viz.get("estimated_duration_s"),
            "eta_remaining_s": avoidance_viz.get("eta_remaining_s"),
        }
    mission_geometry = snapshot.get("mission_geometry") or {}
    route_mode = (mission_geometry.get("patrol") or {}).get("route_mode")
    if route_mode and isinstance(state["cluster_mission_progress"].get("search"), dict):
        state["cluster_mission_progress"]["search"]["route_mode"] = str(route_mode)

    if isinstance(cells, list):
        state["cluster_coverage_grid_cells"] = cells

    orchestration = snapshot.get("cluster_orchestration")
    routes_latlon = snapshot.get("cluster_patrol_routes_by_agent")
    if isinstance(orchestration, dict) and orchestration.get("agents"):
        state["cluster_orchestration"] = orchestration
    elif isinstance(routes_latlon, dict) and routes_latlon:
        state["cluster_orchestration"] = {"patrol_routes_latlon": routes_latlon, "agents": {}}

    preset = cluster.get("preset") or meta.get("preset_mission_type", "search")
    friendly_formations = _friendly_formations_from_snapshot(snapshot, preset)
    if friendly_formations:
        state["cluster_formations"] = friendly_formations

    gantt_snapshot = dict(snapshot)
    gantt_snapshot["cluster_mission_progress"] = state.get("cluster_mission_progress") or {}
    if isinstance(state.get("cluster_orchestration"), dict):
        gantt_snapshot["cluster_orchestration"] = state["cluster_orchestration"]
    if state.get("cluster_rtb_progress") is not None:
        gantt_snapshot["cluster_rtb_progress"] = state.get("cluster_rtb_progress")
    elif snapshot.get("cluster_rtb_progress") is not None:
        gantt_snapshot["cluster_rtb_progress"] = snapshot.get("cluster_rtb_progress")

    gantt_rows = _build_cluster_aircraft_gantt(
        gantt_snapshot,
        preset=str(preset),
        phase=str(raw_phase),
        avoidance_viz=avoidance_viz,
    )
    state["cluster_aircraft_gantt"] = gantt_rows

    # Fleet-level ETA on mission progress panels (max remaining among active blocks).
    active_etas = [
        float(row["eta_remaining_s"])
        for row in gantt_rows
        if isinstance(row, dict)
        and row.get("stage_status") in {"running", "blocked"}
        and isinstance(row.get("eta_remaining_s"), (int, float))
    ]
    active_plans = [
        float(row["estimated_duration_s"])
        for row in gantt_rows
        if isinstance(row, dict)
        and row.get("stage_status") in {"running", "blocked"}
        and isinstance(row.get("estimated_duration_s"), (int, float))
    ]
    if active_etas:
        fleet_remaining = max(active_etas)
        fleet_planned = max(active_plans) if active_plans else fleet_remaining
        preset_key = str(preset or "").strip().lower()
        mission_progress = state["cluster_mission_progress"]
        if preset_key == "search" and isinstance(mission_progress.get("search"), dict):
            mission_progress["search"]["eta_remaining_s"] = fleet_remaining
            mission_progress["search"]["estimated_duration_s"] = fleet_planned
        elif preset_key == "track_strike" and isinstance(mission_progress.get("strike"), dict):
            mission_progress["strike"]["eta_remaining_s"] = fleet_remaining
            mission_progress["strike"]["estimated_duration_s"] = fleet_planned
        mission_progress["eta_remaining_s"] = fleet_remaining
        mission_progress["estimated_duration_s"] = fleet_planned

    identified = metrics.get("targets_identified")
    required = metrics.get("targets_required")
    if identified is not None or required is not None:
        state["cluster_detection_summary"] = {
            "targets": [
                {"target_id": f"target-{idx}", "identified": True}
                for idx in range(int(identified or 0))
            ],
            "identified_count": int(identified or 0),
            "required_count": int(required or 0),
        }

    rtb_progress = snapshot.get("cluster_rtb_progress")
    if rtb_progress is not None:
        state["cluster_rtb_progress"] = float(rtb_progress)
    if snapshot.get("cluster_mission_complete") is not None:
        state["cluster_mission_complete"] = bool(snapshot.get("cluster_mission_complete"))
    if snapshot.get("cluster_objectives_met") is not None:
        state["cluster_objectives_met"] = bool(snapshot.get("cluster_objectives_met"))

    state["cluster_unified_picture"] = unified_picture_to_ws(
        snapshot,
        geo_origin=geo_origin,
        preset=str(preset) if preset is not None else None,
    )

    return _sanitize_float_tree(state)


def _search_area_to_bbox(search_area: Dict[str, Any]) -> Dict[str, float]:
    center = search_area.get("center") or [120.0, 60.05]
    width_km = float(search_area.get("width_km", 40.0))
    height_km = float(search_area.get("height_km", 40.0))
    lon, lat = float(center[0]), float(center[1])
    lat_delta = height_km / 2 / 111.0
    lon_delta = width_km / 2 / (111.0 * max(math.cos(math.radians(lat)), 0.2))
    return {
        "min_lat": lat - lat_delta,
        "max_lat": lat + lat_delta,
        "min_lon": lon - lon_delta,
        "max_lon": lon + lon_delta,
    }


def build_session_overlay_from_task(
    *,
    operational_bbox: Dict[str, float],
    preset_mission_type: str,
    decision_mode: str,
    formations_plan: Optional[List[Dict[str, Any]]] = None,
    force_config: Optional[Dict[str, Any]] = None,
    aircraft_configs: Optional[Dict[str, Dict[str, Any]]] = None,
    search_route_mode: Optional[str] = None,
) -> Dict[str, Any]:
    overlay: Dict[str, Any] = {
        "enable_cluster_control": True,
        "enable_cluster_snapshot": True,
        "flight_mode": "rule_only",
    }
    if operational_bbox:
        overlay["operational_bbox"] = dict(operational_bbox)
        center_lon = (operational_bbox["min_lon"] + operational_bbox["max_lon"]) / 2
        center_lat = (operational_bbox["min_lat"] + operational_bbox["max_lat"]) / 2
        lat_mid = (operational_bbox["min_lat"] + operational_bbox["max_lat"]) / 2
        width_km = abs(operational_bbox["max_lon"] - operational_bbox["min_lon"]) * 111.0 * max(
            math.cos(math.radians(lat_mid)), 0.2
        )
        height_km = abs(operational_bbox["max_lat"] - operational_bbox["min_lat"]) * 111.0
        search_area: Dict[str, Any] = {
            "type": "rect",
            "center": [center_lon, center_lat],
            "width_km": max(width_km, 1.0),
            "height_km": max(height_km, 1.0),
        }
        mission_geometry: Dict[str, Any] = {"search_area": search_area}
        preset = str(preset_mission_type).strip().lower()
        if preset in ("search", "track_strike") and search_route_mode:
            mission_geometry["patrol"] = {
                "route_mode": str(search_route_mode).strip().lower(),
                "partition_mode": "full",
            }
        elif preset == "search":
            mission_geometry["patrol"] = {"partition_mode": "full"}
        overlay["mission_geometry"] = mission_geometry
    if force_config:
        blue = force_config.get("blue") or {}
        red = force_config.get("red") or {}
        overlay["fleet"] = {
            "red_count": int(red.get("aircraft_count", 12)),
            "blue_count": int(blue.get("aircraft_count", 12)),
        }
    if aircraft_configs:
        # CAC-style: Web list fully replaces YAML fleet (counts not limited by stub scenario).
        overlay["aircraft_configs"] = dict(aircraft_configs)
        overlay["replace_aircraft_configs"] = True
    if formations_plan:
        formations: Dict[str, Any] = {}
        for plan in formations_plan:
            fid = str(plan.get("formation_id") or plan.get("sub_id") or "")
            if not fid:
                continue
            formations[fid] = {
                "leader": plan.get("leader_id"),
                "wingmen": plan.get("member_ids") or plan.get("wingmen") or [],
                "formation_type": plan.get("formation_type", "wedge"),
                "spacing": plan.get("spacing", 900),
            }
        if formations:
            overlay["formations"] = formations
    overlay["cluster_preset"] = preset_mission_type
    overlay["cluster_decision_mode"] = decision_mode
    return overlay
