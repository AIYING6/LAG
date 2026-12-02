"""Apply Web session overlay onto a parsed LAG EnvConfig (M3 search)."""

from __future__ import annotations

from copy import deepcopy
from typing import Any, Dict, Iterable, List, Mapping, MutableMapping, Optional, Tuple


# Align with CAC / Web schema ClusterForceUnitIn.aircraft_count (1…64).
FLEET_RED_MIN, FLEET_RED_MAX = 1, 64
FLEET_BLUE_MIN, FLEET_BLUE_MAX = 0, 64

# Offline Taiwan tile coverage — 10 km search box centered in tile bounds (~121.55°E, 23.95°N)
SEARCH_OVERLAY_CENTER = [121.55, 23.95]
DEFAULT_SEARCH_OPERATIONAL_BBOX = {
    "min_lon": 121.5006,
    "max_lon": 121.5994,
    "min_lat": 23.90495,
    "max_lat": 23.99505,
}


def _team_uids(aircraft_configs: Mapping[str, Any]) -> Tuple[List[str], List[str]]:
    if not aircraft_configs:
        return [], []
    sample_uid = sorted(aircraft_configs.keys())[0]
    ego_prefix = sample_uid[0]
    red: List[str] = []
    blue: List[str] = []
    for uid in sorted(aircraft_configs.keys()):
        cfg = aircraft_configs[uid]
        color = str(cfg.get("color", "")).strip().lower() if isinstance(cfg, dict) else ""
        if uid[0] == ego_prefix or color == "red":
            red.append(uid)
        else:
            blue.append(uid)
    return red, blue


def filter_aircraft_by_fleet(
    aircraft_configs: MutableMapping[str, Any],
    *,
    red_count: Optional[int] = None,
    blue_count: Optional[int] = None,
) -> Tuple[List[str], List[str]]:
    red_uids, blue_uids = _team_uids(aircraft_configs)
    if red_count is not None:
        red_count = max(FLEET_RED_MIN, min(FLEET_RED_MAX, int(red_count)))
        keep_red = set(red_uids[:red_count])
    else:
        keep_red = set(red_uids)
    if blue_count is not None:
        blue_count = max(FLEET_BLUE_MIN, min(FLEET_BLUE_MAX, int(blue_count)))
        keep_blue = set(blue_uids[:blue_count])
    else:
        keep_blue = set(blue_uids)
    active = keep_red | keep_blue
    for uid in list(aircraft_configs.keys()):
        if uid not in active:
            del aircraft_configs[uid]
    return sorted(keep_red), sorted(keep_blue)


def _prune_formations(formations: Any, active_uids: Iterable[str]) -> Any:
    if not isinstance(formations, dict):
        return formations
    active = set(active_uids)
    pruned: Dict[str, Any] = {}
    for fid, entry in formations.items():
        if not isinstance(entry, dict):
            continue
        leader = str(entry.get("leader", ""))
        wingmen = [str(u) for u in (entry.get("wingmen") or [])]
        members = {leader, *wingmen} - {""}
        members &= active
        if leader not in active or not members:
            continue
        new_entry = deepcopy(entry)
        new_entry["leader"] = leader
        new_entry["wingmen"] = [u for u in wingmen if u in active and u != leader]
        pruned[str(fid)] = new_entry
    return pruned


def apply_operational_bbox_anchor(
    config: Any,
    bbox: Mapping[str, Any],
    *,
    shift_aircraft: bool = True,
) -> Optional[Dict[str, Any]]:
    """Move battle_field_center to the Web operational bbox; optionally shift YAML spawns."""
    try:
        min_lat = float(bbox["min_lat"])
        max_lat = float(bbox["max_lat"])
        min_lon = float(bbox["min_lon"])
        max_lon = float(bbox["max_lon"])
    except (KeyError, TypeError, ValueError):
        return None
    if min_lat >= max_lat or min_lon >= max_lon:
        return None

    target_lon = (min_lon + max_lon) / 2.0
    target_lat = (min_lat + max_lat) / 2.0
    bfc = getattr(config, "battle_field_center", None) or [120.0, 60.0, 0.0]
    origin_lon = float(bfc[0])
    origin_lat = float(bfc[1])
    d_lon = target_lon - origin_lon
    d_lat = target_lat - origin_lat
    alt0 = float(bfc[2] if isinstance(bfc, (list, tuple)) and len(bfc) > 2 else 0.0)
    config.battle_field_center = [target_lon, target_lat, alt0]

    if shift_aircraft:
        aircraft_configs = getattr(config, "aircraft_configs", None)
        if isinstance(aircraft_configs, dict):
            for entry in aircraft_configs.values():
                if not isinstance(entry, dict):
                    continue
                init_state = entry.get("init_state")
                if not isinstance(init_state, dict):
                    continue
                if "ic_long_gc_deg" in init_state:
                    init_state["ic_long_gc_deg"] = float(init_state["ic_long_gc_deg"]) + d_lon
                if "ic_lat_geod_deg" in init_state:
                    init_state["ic_lat_geod_deg"] = float(init_state["ic_lat_geod_deg"]) + d_lat

    return {
        "delta_lon": d_lon,
        "delta_lat": d_lat,
        "center": [target_lon, target_lat],
        "shift_aircraft": bool(shift_aircraft),
    }


def _enable_red_missile_stack(config: Any, red_uids: Iterable[str], *, missile_count: int = 2) -> None:
    """Arm red ego aircraft for track-strike."""
    _enable_missile_stack(config, red_uids, missile_count=missile_count)


def _enable_missile_stack(config: Any, uids: Iterable[str], *, missile_count: int = 2) -> None:
    aircraft_configs = getattr(config, "aircraft_configs", None)
    if not isinstance(aircraft_configs, dict):
        return
    for uid in uids:
        entry = aircraft_configs.get(uid)
        if isinstance(entry, dict):
            entry["missile"] = max(1, int(missile_count))
            entry.setdefault("radar_enabled", True)


def _enable_red_eo_stack(config: Any, red_uids: Iterable[str]) -> None:
    """Enable UAV search radar + EO on red ego aircraft for search / track-strike."""
    _enable_eo_stack(config, red_uids)
    config.red_actuator_backend = "guidance"
    config.enable_mission_guidance = False


def _enable_eo_stack(config: Any, uids: Iterable[str]) -> None:
    """Enable sector-detect search radar + EO on the given aircraft uids."""
    aircraft_configs = getattr(config, "aircraft_configs", None)
    if not isinstance(aircraft_configs, dict):
        return
    for uid in uids:
        entry = aircraft_configs.get(uid)
        if not isinstance(entry, dict):
            continue
        aircraft_type = str(entry.get("aircraft_type", "fixed_wing")).strip().lower()
        radar_model = "UAV_SEARCH_RW" if aircraft_type == "rotary_wing" else "UAV_SEARCH_FW"
        entry["radar_enabled"] = True
        entry["radar_model"] = resolve_cluster_radar_model(
            entry.get("radar_model") or radar_model,
            is_rotary=aircraft_type == "rotary_wing",
        )
        entry["eo_enabled"] = True


# Web UI may send init_state in operational-bbox coordinates; only merge airframe fields.
_AIRFRAME_INIT_KEYS = frozenset({"ic_h_sl_ft", "ic_u_fps", "ic_psi_true_deg"})
# Cluster search patrol band — keep formation spawns aligned (m → ft).
_SEARCH_PATROL_ALT_M = 800.0
_SEARCH_PATROL_ALT_FT = _SEARCH_PATROL_ALT_M / 0.3048
_MPS_TO_FPS = 1.0 / 0.3048
FIXED_WING_INIT_SPEED_MPS = 150.0
ROTARY_INIT_SPEED_MPS = 80.0
_CLUSTER_JSBSIM_RADAR_MODELS = frozenset({"GENERIC", "UAV_SEARCH_FW", "UAV_SEARCH_RW", "FIGHTER_SEARCH"})


def resolve_cluster_radar_model(radar_model: Optional[str], *, is_rotary: bool) -> str:
    """Map UI/equipment radar labels (Generic, APG-68, …) to JSBSim search presets."""
    default = "UAV_SEARCH_RW" if is_rotary else "UAV_SEARCH_FW"
    canonical = str(radar_model or "").strip().upper()
    if not canonical or canonical in {"GENERIC", "GENERIC SENSOR"}:
        return default
    if canonical in _CLUSTER_JSBSIM_RADAR_MODELS:
        return canonical
    return default
_FIXED_WING_INIT_SPEED_FPS = FIXED_WING_INIT_SPEED_MPS * _MPS_TO_FPS
_ROTARY_INIT_SPEED_FPS = ROTARY_INIT_SPEED_MPS * _MPS_TO_FPS
# Cluster search patrol — fixed-wing spawn speed (ft/s).
_SEARCH_PATROL_SPEED_FPS = _FIXED_WING_INIT_SPEED_FPS


def _entry_is_rotary(entry: Mapping[str, Any]) -> bool:
    aircraft_type = str(entry.get("aircraft_type", "fixed_wing")).strip().lower()
    model = str(entry.get("model", "")).strip().lower()
    return aircraft_type == "rotary_wing" or model in {
        "rotary_wing", "rotarywing", "rotary-wing", "ah1s", "helicopter", "helo",
    }


def _clamp_rotary_init_state(init_state: Dict[str, Any]) -> Dict[str, Any]:
    """Search rotary must stay at patrol band (~800 m / ~80 m/s), not jet YAML defaults."""
    state = dict(init_state or {})
    try:
        alt_ft = float(state.get("ic_h_sl_ft", 0.0) or 0.0)
    except (TypeError, ValueError):
        alt_ft = 0.0
    if alt_ft <= 0.0 or alt_ft > _SEARCH_PATROL_ALT_FT * 1.35:
        state["ic_h_sl_ft"] = _SEARCH_PATROL_ALT_FT
    try:
        fps = float(state.get("ic_u_fps", 0.0) or 0.0)
    except (TypeError, ValueError):
        fps = 0.0
    if fps <= 0.0 or fps > _ROTARY_INIT_SPEED_FPS * 1.15:
        state["ic_u_fps"] = _ROTARY_INIT_SPEED_FPS
    return state


def unify_formation_spawn_altitudes(config: Any) -> int:
    """Align formation members to a common spawn altitude (search uses patrol band)."""
    aircraft_configs = getattr(config, "aircraft_configs", None)
    if not isinstance(aircraft_configs, dict):
        return 0

    preset = str(getattr(config, "cluster_preset", "") or "").strip().lower()
    task = str(getattr(config, "task", "") or "").strip().lower()
    is_search = preset in ("search", "track_strike") or task == "cluster_search"
    formations = getattr(config, "formations", None) or {}
    by_formation: Dict[str, List[str]] = {}
    for uid, entry in aircraft_configs.items():
        if not isinstance(entry, dict):
            continue
        fid = str(entry.get("formation_id") or "").strip()
        if fid:
            by_formation.setdefault(fid, []).append(str(uid))

    updated = 0
    for fid, uids in by_formation.items():
        if is_search:
            target_ft = _SEARCH_PATROL_ALT_FT
        else:
            leader_uid = ""
            if isinstance(formations, dict):
                spec = formations.get(fid) or {}
                leader_uid = str(spec.get("leader") or "").strip()
            target_ft = _SEARCH_PATROL_ALT_FT
            if leader_uid and leader_uid in aircraft_configs:
                init = (aircraft_configs[leader_uid].get("init_state") or {})
                try:
                    target_ft = float(init.get("ic_h_sl_ft", _SEARCH_PATROL_ALT_FT))
                except (TypeError, ValueError):
                    target_ft = _SEARCH_PATROL_ALT_FT

        for uid in uids:
            entry = aircraft_configs.get(uid)
            if not isinstance(entry, dict):
                continue
            init_state = dict(entry.get("init_state") or {})
            try:
                current_ft = float(init_state.get("ic_h_sl_ft", -1.0))
            except (TypeError, ValueError):
                current_ft = -1.0
            if not is_search and abs(current_ft - target_ft) < 0.5:
                continue
            init_state["ic_h_sl_ft"] = target_ft
            entry["init_state"] = init_state
            updated += 1
            if is_search:
                is_rotary = _entry_is_rotary(entry)
                try:
                    fps = float(init_state.get("ic_u_fps", 0.0))
                except (TypeError, ValueError):
                    fps = 0.0
                if is_rotary:
                    entry["init_state"] = _clamp_rotary_init_state(init_state)
                elif fps <= 0.0 or fps > _SEARCH_PATROL_SPEED_FPS * 1.15:
                    init_state["ic_u_fps"] = _SEARCH_PATROL_SPEED_FPS
                    entry["init_state"] = init_state
    return updated


def _normalize_airframe_entry(entry: Dict[str, Any]) -> Dict[str, Any]:
    """Normalize rotary/fixed airframe fields on an aircraft config entry."""
    aircraft_type = str(entry.get("aircraft_type", "")).strip().lower()
    model = str(entry.get("model", "")).strip().lower()
    is_rotary = aircraft_type == "rotary_wing" or model in {
        "rotary_wing", "rotarywing", "rotary-wing", "ah1s", "helicopter", "helo",
    }
    if is_rotary:
        entry["aircraft_type"] = "rotary_wing"
        entry["aircraft_role"] = entry.get("aircraft_role") or "uav_rotary_wing"
        entry["model"] = "ah1s"
        entry["radar_model"] = resolve_cluster_radar_model(entry.get("radar_model"), is_rotary=True)
        entry["init_state"] = _clamp_rotary_init_state(dict(entry.get("init_state") or {}))
    else:
        entry["aircraft_type"] = entry.get("aircraft_type") or "fixed_wing"
        entry.setdefault("model", "f16")
        entry["radar_model"] = resolve_cluster_radar_model(entry.get("radar_model"), is_rotary=False)
    return entry


def merge_aircraft_configs_patch(config: Any, patches: Mapping[str, Any]) -> List[str]:
    """Patch existing scenario aircraft_configs (legacy; only known UIDs)."""
    base = getattr(config, "aircraft_configs", None)
    if not isinstance(base, dict) or not patches:
        return []

    merged = dict(base)
    updated: List[str] = []
    for uid, patch in patches.items():
        uid = str(uid)
        if uid not in merged or not isinstance(patch, dict):
            continue
        entry = dict(merged[uid])
        for key, value in patch.items():
            if key == "init_state" and isinstance(value, dict):
                init_state = dict(entry.get("init_state") or {})
                for init_key, init_value in value.items():
                    if init_key in _AIRFRAME_INIT_KEYS and init_value is not None:
                        init_state[init_key] = init_value
                entry["init_state"] = init_state
            elif value is not None:
                entry[key] = value

        merged[uid] = _normalize_airframe_entry(entry)
        updated.append(uid)

    config.aircraft_configs = merged
    return updated


def replace_aircraft_configs(config: Any, patches: Mapping[str, Any]) -> List[str]:
    """Replace scenario aircraft_configs wholesale (CAC-style; UI is source of truth)."""
    if not isinstance(patches, Mapping) or not patches:
        return []

    replaced: Dict[str, Any] = {}
    seen_leader = {"Red": False, "Blue": False}
    for uid, patch in patches.items():
        uid = str(uid)
        if not uid or not isinstance(patch, dict):
            continue
        entry = deepcopy(patch)
        color = str(entry.get("color") or ("Red" if uid[:1].upper() == "A" else "Blue")).title()
        if color not in ("Red", "Blue"):
            color = "Red" if uid[:1].upper() == "A" else "Blue"
        entry["color"] = color
        init_state = dict(entry.get("init_state") or {})
        entry["init_state"] = init_state
        if "formation_role" not in entry or not entry.get("formation_role"):
            if not seen_leader[color]:
                entry["formation_role"] = "leader"
                seen_leader[color] = True
            else:
                entry["formation_role"] = "wingman"
        else:
            if str(entry.get("formation_role")).lower() == "leader":
                seen_leader[color] = True
        entry.setdefault("formation_id", "red_a" if color == "Red" else "blue_a")
        if "missile" not in entry and "missiles" in entry:
            try:
                entry["missile"] = int(entry.pop("missiles"))
            except (TypeError, ValueError):
                entry.pop("missiles", None)
        replaced[uid] = _normalize_airframe_entry(entry)

    if not replaced:
        return []
    config.aircraft_configs = replaced
    return sorted(replaced.keys())


def _fleet_uid(prefix: str, index: int) -> str:
    """Match frontend generateAircraftId — index 0 → A0100 / B0100."""
    return f"{prefix}{(index + 1):02d}00"


def expand_aircraft_configs_to_fleet(
    aircraft_configs: MutableMapping[str, Any],
    *,
    red_count: Optional[int] = None,
    blue_count: Optional[int] = None,
) -> Tuple[List[str], List[str]]:
    """Trim or clone template aircraft so fleet matches requested red/blue counts."""
    if red_count is not None:
        red_count = max(FLEET_RED_MIN, min(FLEET_RED_MAX, int(red_count)))
    if blue_count is not None:
        blue_count = max(FLEET_BLUE_MIN, min(FLEET_BLUE_MAX, int(blue_count)))

    filter_aircraft_by_fleet(
        aircraft_configs,
        red_count=red_count,
        blue_count=blue_count,
    )
    red_uids, blue_uids = _team_uids(aircraft_configs)

    def _expand(side: str, target: Optional[int], existing: List[str]) -> List[str]:
        if target is None or len(existing) >= target or not existing:
            return existing
        template = deepcopy(aircraft_configs[existing[0]])
        if not isinstance(template, dict):
            return existing
        prefix = "A" if side == "Red" else "B"
        init0 = dict(template.get("init_state") or {})
        base_lon = float(init0.get("ic_long_gc_deg", 120.0) or 120.0)
        base_lat = float(init0.get("ic_lat_geod_deg", 60.0) or 60.0)
        uids = list(existing)
        next_index = len(uids)
        while len(uids) < target:
            uid = _fleet_uid(prefix, next_index)
            while uid in aircraft_configs:
                next_index += 1
                uid = _fleet_uid(prefix, next_index)
            entry = deepcopy(template)
            entry["color"] = side
            entry["formation_role"] = "wingman"
            entry["formation_id"] = "red_a" if side == "Red" else "blue_a"
            init_state = dict(entry.get("init_state") or {})
            # ~1 km lateral spacing so clones do not stack.
            init_state["ic_long_gc_deg"] = base_lon + 0.01 * len(uids)
            init_state["ic_lat_geod_deg"] = base_lat
            entry["init_state"] = init_state
            aircraft_configs[uid] = _normalize_airframe_entry(entry)
            uids.append(uid)
            next_index += 1
        return uids

    red_uids = _expand("Red", red_count, red_uids)
    blue_uids = _expand("Blue", blue_count, blue_uids)
    return sorted(red_uids), sorted(blue_uids)


def apply_session_overlay(config: Any, overlay: Optional[Mapping[str, Any]]) -> Dict[str, Any]:
    """Mutate ``config`` in place; return summary for API response."""
    if not overlay:
        return {}
    summary: Dict[str, Any] = {}
    replaced_fleet = bool(overlay.get("replace_aircraft_configs"))

    if overlay.get("aircraft_configs"):
        if replaced_fleet:
            replaced = replace_aircraft_configs(config, overlay["aircraft_configs"])
            if replaced:
                summary["aircraft_configs_replaced"] = replaced
                keep_red, keep_blue = _team_uids(getattr(config, "aircraft_configs", {}) or {})
                summary["fleet"] = {"red_uids": keep_red, "blue_uids": keep_blue}
        else:
            patched = merge_aircraft_configs_patch(config, overlay["aircraft_configs"])
            if patched:
                summary["aircraft_configs_patched"] = patched

    fleet = overlay.get("fleet") or {}
    red_count = fleet.get("red_count")
    blue_count = fleet.get("blue_count")
    aircraft_configs = getattr(config, "aircraft_configs", None)
    if (
        not replaced_fleet
        and aircraft_configs is not None
        and (red_count is not None or blue_count is not None)
    ):
        if not isinstance(aircraft_configs, dict):
            aircraft_configs = dict(aircraft_configs)
            config.aircraft_configs = aircraft_configs
        keep_red, keep_blue = expand_aircraft_configs_to_fleet(
            aircraft_configs,
            red_count=red_count,
            blue_count=blue_count,
        )
        summary["fleet"] = {"red_uids": keep_red, "blue_uids": keep_blue}
    elif replaced_fleet and "fleet" not in summary:
        keep_red, keep_blue = _team_uids(getattr(config, "aircraft_configs", {}) or {})
        summary["fleet"] = {"red_uids": keep_red, "blue_uids": keep_blue}

    if "formations" in overlay:
        formations = deepcopy(overlay["formations"])
        active = set(getattr(config, "aircraft_configs", {}).keys())
        config.formations = _prune_formations(formations, active)
        summary["formations"] = config.formations
    elif summary.get("fleet") and hasattr(config, "formations"):
        active = set(getattr(config, "aircraft_configs", {}).keys())
        config.formations = _prune_formations(getattr(config, "formations", {}), active)

    if "mission_geometry" in overlay:
        config.mission_geometry = deepcopy(overlay["mission_geometry"])
        summary["mission_geometry"] = config.mission_geometry

    operational_bbox = overlay.get("operational_bbox")
    if isinstance(operational_bbox, dict):
        # Persist bbox for planners (workspace hard constraint) and UI summary.
        config.operational_bbox = dict(operational_bbox)
        summary["operational_bbox"] = dict(operational_bbox)
        # Full UI fleet already uses absolute bbox coordinates — do not re-shift.
        anchor = apply_operational_bbox_anchor(
            config,
            operational_bbox,
            shift_aircraft=not replaced_fleet,
        )
        if anchor:
            summary["operational_bbox_anchor"] = anchor
            summary["battle_field_center"] = list(getattr(config, "battle_field_center", []))

    # Sensor boundary / patrol inset use geodetic search_area vs aircraft LLA.
    # Keep center on battle_field_center so Taiwan defaults never strand N60 jets.
    mg = getattr(config, "mission_geometry", None)
    if isinstance(mg, dict) and (mg.get("search_area") or "mission_geometry" in overlay):
        search = dict(mg.get("search_area") or {})
        if search:
            bfc = getattr(config, "battle_field_center", None) or [120.0, 60.0, 0.0]
            search["center"] = [float(bfc[0]), float(bfc[1])]
            mg = {**mg, "search_area": search}
            config.mission_geometry = mg
            summary["mission_geometry"] = mg

    if "enemy_behavior" in overlay:
        config.enemy_behavior = overlay["enemy_behavior"]
        summary["enemy_behavior"] = config.enemy_behavior

    for key in (
        "task",
        "cluster_preset",
        "cluster_decision_mode",
        "flight_mode",
        "enable_cluster_control",
        "enable_cluster_snapshot",
        "enable_action_blender",
        "formation_locked",
        "enable_path_planning",
        "path_planning_mode",
        "command_path_planning_linkage",
        "command_tracking_mode",
        "enable_sensor_system",
        "enable_communication",
        "enable_situation_awareness",
        "enable_mission_guidance",
        "engagement_rule",
        "action_high_level_weight",
        "patrol_routes",
        "threat_zones",
        "recognition_enabled",
        "eo_identification_range_m",
        "detection_min_range_m",
        "enable_sensor_fusion",
        "mission_lifecycle",
        "max_steps",
        "altitude_limit",
        "mission_guidance_mode",
        "mission_guidance_weight",
        "enable_auto_command_execution",
        "command_execute_for_leader",
        "missile_guaranteed_hit",
        "max_attack_angle",
        "max_attack_distance",
        "formation_type",
        "formation_target_spacing_m",
        "enable_formation_system",
        "enable_dynamic_formation",
        "min_attack_interval",
        "avoidance_path_algorithm",
        "strike_tracking_algorithm",
        "avoidance_replan_cooldown_steps",
        "avoidance_replan_min_interval_steps",
        "avoidance_replan_emergency_lookahead_m",
        "avoidance_dynamic_replan_trigger_distance_m",
        "avoidance_formation_stable_steps",
        "avoidance_form_up_timeout_steps",
        "avoidance_max_formation_dispersion_m",
        "avoidance_goal_neu",
        "avoidance_max_threat_exposure_s",
        "avoidance_safety_margin_m",
        "avoidance_tracking_error_margin_m",
        "avoidance_grid_resolution_m",
        "avoidance_max_iterations",
        "avoidance_planning_padding_m",
        "avoidance_prediction_horizon_s",
        "avoidance_prediction_samples",
        "avoidance_blue_track_use_truth",
        "avoidance_blue_detect_range_m",
        "avoidance_air_threat_radius_m",
        "avoidance_missile_threat_radius_m",
        "avoidance_use_situation_threats",
        "enemy_behavior",
        "enemy_random_seed",
        "disable_search_sensor_stack",
    ):
        if key in overlay:
            setattr(config, key, overlay[key])
            summary[key] = overlay[key]

    preset_for_sensors = str(
        getattr(config, "cluster_preset", overlay.get("cluster_preset", ""))
    ).strip().lower()
    has_mission_geometry = bool(
        overlay.get("mission_geometry")
        or getattr(config, "mission_geometry", None)
    )
    enable_search_sensors = (
        (
            overlay.get("search_sensor_stack")
            or has_mission_geometry
            or preset_for_sensors in ("search", "track_strike")
        )
        and preset_for_sensors != "cluster_avoidance"
        and not overlay.get("disable_search_sensor_stack")
        and not bool(getattr(config, "disable_search_sensor_stack", False))
    )
    if enable_search_sensors:
        config.recognition_enabled = True
        summary["recognition_enabled"] = True
        if "mission_lifecycle" in overlay:
            config.mission_lifecycle = overlay["mission_lifecycle"]
            summary["mission_lifecycle"] = config.mission_lifecycle
        red_uids = summary.get("fleet", {}).get("red_uids")
        blue_uids = summary.get("fleet", {}).get("blue_uids")
        if not red_uids or not blue_uids:
            red_from_cfg, blue_from_cfg = _team_uids(getattr(config, "aircraft_configs", {}) or {})
            red_uids = red_uids or red_from_cfg
            blue_uids = blue_uids or blue_from_cfg
        _enable_red_eo_stack(config, red_uids)
        summary["search_sensor_stack"] = True
        summary["red_actuator_backend"] = getattr(config, "red_actuator_backend", "guidance")
        summary["enable_mission_guidance"] = bool(getattr(config, "enable_mission_guidance", False))
        preset = str(getattr(config, "cluster_preset", overlay.get("cluster_preset", ""))).lower()
        overlay_preset = str(overlay.get("cluster_preset", "")).lower()
        if preset == "track_strike" or overlay_preset == "track_strike":
            _enable_red_missile_stack(config, red_uids)
            summary["track_strike_missiles"] = True
            config.enable_auto_command_execution = True
            config.command_execute_for_leader = True
            config.command_execution_interval = 0.2
            config.missile_guaranteed_hit = True
            config.max_attack_angle = 180.0
            config.max_attack_distance = max(float(getattr(config, "max_attack_distance", 14000.0) or 14000.0), 40000.0)
            config.min_attack_interval = min(int(getattr(config, "min_attack_interval", 125) or 125), 30)
            summary["enable_auto_command_execution"] = True
            summary["command_execute_for_leader"] = True
            summary["command_execution_interval"] = 0.2
            summary["missile_guaranteed_hit"] = True
            summary["max_attack_distance"] = config.max_attack_distance
            summary["min_attack_interval"] = config.min_attack_interval

    preset = str(getattr(config, "cluster_preset", overlay.get("cluster_preset", "")) or "").strip().lower()
    task = str(getattr(config, "task", overlay.get("task", "")) or "").strip().lower()
    if preset in ("search", "track_strike") or task == "cluster_search":
        unified = unify_formation_spawn_altitudes(config)
        if unified:
            summary["formation_spawn_altitudes_unified"] = unified

    return summary


def default_search_overlay(
    *,
    red_count: int = 12,
    blue_count: int = 12,
) -> Dict[str, Any]:
    """Defaults for cluster search — each side 1 fixed + 11 rotary, compact search area."""
    return {
        "task": "cluster_search",
        "fleet": {"red_count": red_count, "blue_count": blue_count},
        "mission_geometry": {
            "search_area": {
                "type": "rect",
                "center": list(SEARCH_OVERLAY_CENTER),
                "width_km": 10.0,
                "height_km": 10.0,
            },
            "coverage": {
                "threshold": 0.85,
                "grid_cell_km": 1.0,
                "azimuth_fov_deg": 75.0,
                "sample_spacing_m": 200.0,
                "coverage_max_range_m": 3000.0,
                "rotary_omni_speed_mps": 25.0,
                "rotary_scan_fov_deg": 360.0,
                "rotary_scan_range_m": 2200.0,
            },
            "patrol": {
                "route_mode": "lawnmower",
                "partition_mode": "full",
                "strip_axis": "lat",
                "row_overlap_ratio": 0.12,
                "num_legs": 12,
                "arrival_radius_m": 1200.0,
                "route_sensor_margin_m": 150.0,
                "route_guidance_overshoot_m": 400.0,
                "wingman_strip_offset": 3,
                "min_patrol_steps": 250,
            },
            "gap_replan": {
                "large_gap_ratio": 0.08,
                # Wait for the first systematic sweep before treating uncovered
                # cells as mop-up gaps (early splits restart rails locally).
                "min_coverage_before_split": 0.45,
                "split_cooldown_steps": 80,
                "mop_up_margin": 0.05,
                "merge_after_gap": True,
            },
            "identify": {"track_confirm_steps": 1, "require_all": True},
        },
        "enemy_behavior": "maneuver",
        "engagement_rule": "WEAPONS_HOLD",
        "search_sensor_stack": True,
        "recognition_enabled": True,
        "eo_identification_range_m": 3000.0,
        "detection_min_range_m": 1200.0,
        "action_high_level_weight": 1.0,
        "max_steps": 3000,
        "enable_cluster_control": True,
        "enable_cluster_snapshot": True,
        "flight_mode": "rule_only",
        "mission_lifecycle": {
            "rtb_arrival_radius_m": 280.0,
            "rtb_arrival_alt_tolerance_m": 120.0,
            "rtb_arrival_max_speed_mps": 90.0,
            "rtb_require_altitude_match": True,
            "rtb_heading_tol_deg": 35.0,
        },
    }
