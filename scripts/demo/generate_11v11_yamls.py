"""Generate 11v11 acceptance yaml scenarios (22 agents, multi-formation)."""
from __future__ import annotations

from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "envs" / "JSBSim" / "configs" / "11v11" / "NoWeapon"


def mk_agent(uid, color, model, role, fid, lon, lat, hdg, *, rotary=False):
    entry = {
        "color": color,
        "model": model,
        "radar_enabled": True,
        "radar_model": "GENERIC",
        "formation_role": role,
        "formation_id": fid,
        "init_state": {
            "ic_long_gc_deg": lon,
            "ic_lat_geod_deg": lat,
            "ic_h_sl_ft": 3000 if rotary else 20000,
            "ic_psi_true_deg": hdg,
            "ic_u_fps": 120.0 if rotary else 800.0,
        },
    }
    if rotary:
        entry["aircraft_type"] = "rotary_wing"
        entry["model"] = "ah1s"
    return entry


def build_fleet(*, mixed=False):
    aircraft = {}
    formations = {}
    red_groups = [
        ("red_a", "line_astern", ["A0100", "A0200", "A0300", "A0400"], 120.00, 60.00, 0.0),
        ("red_b", "wedge", ["A0500", "A0600", "A0700", "A0800"], 120.05, 60.00, 0.0),
        ("red_c", "echelon", ["A0900", "A1000", "A1100"], 120.10, 60.00, 0.0),
    ]
    blue_groups = [
        ("blue_a", "line_astern", ["B0100", "B0200", "B0300", "B0400"], 120.00, 60.12, 180.0),
        ("blue_b", "wedge", ["B0500", "B0600", "B0700", "B0800"], 120.05, 60.12, 180.0),
        ("blue_c", "line_abreast", ["B0900", "B1000", "B1100"], 120.10, 60.12, 180.0),
    ]
    for fid, ftype, uids, lon0, lat0, hdg in red_groups + blue_groups:
        color = "Red" if fid.startswith("red") else "Blue"
        formations[fid] = {
            "leader": uids[0],
            "wingmen": uids[1:],
            "formation_type": ftype,
            "spacing": 900,
        }
        for i, uid in enumerate(uids):
            rotary = mixed and (i % 2 == 1)
            aircraft[uid] = mk_agent(
                uid,
                color,
                "ah1s" if rotary else "f16",
                "leader" if i == 0 else "wingman",
                fid,
                lon0 + i * 0.01,
                lat0,
                hdg,
                rotary=rotary,
            )
    return formations, aircraft


def write_scenario(name: str, *, search=False, mixed=False, acceptance=False) -> None:
    formations, aircraft = build_fleet(mixed=mixed)
    data = {
        "task": "cluster_search" if (search or acceptance) else "multiplecombat",
        "sim_freq": 60,
        "agent_interaction_steps": 12,
        "enable_sensor_system": True,
        "enable_communication": True,
        "enable_situation_awareness": True,
        "enable_formation_system": True,
        "enable_command_decision": True,
        "command_decision_interval": 1.0,
        "engagement_rule": "WEAPONS_HOLD" if (search or acceptance) else "WEAPONS_FREE",
        "enable_auto_command_execution": True,
        "enable_action_blender": False,
        "command_execution_interval": 1.0,
        "enable_task_plan_output": True,
        "auto_reposition_enabled": True,
        "command_tracking_mode": "preset_route",
        "enable_path_planning": True,
        "path_planning_mode": "direct",
        "command_path_planning_linkage": True,
        "enable_cluster_snapshot": True,
        "enable_cluster_control": True if (search or acceptance) else False,
        "flight_mode": "rule_only",
        "detection_min_range_m": 10000.0,
        "max_air_tracks": 10,
        "position_error_horizontal_m": 1.0,
        "position_error_vertical_m": 0.5,
        "velocity_error_mps": 0.5,
        "enable_measurement_noise": True,
        "formation_target_spacing_m": 900.0,
        "formation_spacing_tolerance_m": 400.0,
        "formation_heading_tolerance_deg": 45.0,
        "enable_formation_split_merge": True,
        "formations": formations,
        "max_steps": 1000,
        "altitude_limit": 2500,
        "acceleration_limit_x": 10.0,
        "acceleration_limit_y": 10.0,
        "acceleration_limit_z": 10.0,
        "aircraft_configs": aircraft,
        "battle_field_center": [120.0, 60.0, 0.0],
        "PostureReward_scale": 15.0,
        "PostureReward_potential": True,
        "PostureReward_orientation_version": "v2",
        "PostureReward_range_version": "v3",
        "AltitudeReward_safe_altitude": 4.0,
        "AltitudeReward_danger_altitude": 3.5,
        "AltitudeReward_Kv": 0.2,
        "RelativeAltitudeReward_KH": 1.0,
    }
    if search or acceptance:
        data["cluster_preset"] = "search"
        data["cluster_decision_mode"] = "software_closed"
        data["recognition_enabled"] = True
        data["eo_identification_range_m"] = 3000.0
        data["mission_geometry"] = {
            "search_area": {
                "type": "rect",
                "center": [120.05, 60.05],
                "width_km": 20.0,
                "height_km": 20.0,
            },
            "coverage": {
                "threshold": 0.85,
                "grid_cell_km": 1.0,
                "azimuth_fov_deg": 75.0,
                "sample_spacing_m": 200.0,
                "coverage_max_range_m": 3000.0,
            },
            "patrol": {
                "route_mode": "lawnmower",
                "partition_mode": "strip",
                "strip_axis": "lat",
                "num_legs": 10,
                "arrival_radius_m": 1200.0,
                "min_patrol_steps": 100,
            },
            "identify": {"track_confirm_steps": 1, "require_all": False},
        }
    if not (search or acceptance):
        data.pop("enable_cluster_control", None)

    OUT.mkdir(parents=True, exist_ok=True)
    path = OUT / name
    header = f"# 11v11 acceptance — {name} (22 agents, multi-formation)\n"
    body = yaml.dump(data, default_flow_style=False, allow_unicode=True, sort_keys=False)
    path.write_text(header + body, encoding="utf-8")
    print(f"wrote {path} agents={len(aircraft)} formations={len(formations)}")


def main() -> None:
    write_scenario("CommandAcceptance.yaml")
    write_scenario("CommandMixedFleet.yaml", mixed=True)
    write_scenario("ClusterSearch_Closed.yaml", search=True)
    write_scenario("ClusterAcceptance.yaml", acceptance=True)


if __name__ == "__main__":
    main()
