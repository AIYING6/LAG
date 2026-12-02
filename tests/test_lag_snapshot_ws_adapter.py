"""WS adapter tests for cluster search Web visualization."""

from __future__ import annotations

import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ADAPTER_PATH = ROOT / "gui" / "backend" / "app" / "services" / "lag_snapshot_ws_adapter.py"
spec = importlib.util.spec_from_file_location("lag_snapshot_ws_adapter", ADAPTER_PATH)
assert spec and spec.loader
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)

cluster_snapshot_to_ws_state = mod.cluster_snapshot_to_ws_state
merge_mission_geometry = mod.merge_mission_geometry
merge_search_session_overlay = mod.merge_search_session_overlay
normalize_cluster_phase = mod.normalize_cluster_phase
normalize_mission_progress = mod.normalize_mission_progress


def test_normalize_cluster_phase_complete_to_completed():
    assert normalize_cluster_phase("complete") == "completed"
    assert normalize_cluster_phase("patrol") == "patrol"


def test_build_session_overlay_search_uses_operational_bbox_size():
    small_bbox = {
        "min_lat": 23.92,
        "max_lat": 23.96,
        "min_lon": 121.50,
        "max_lon": 121.54,
    }
    task = mod.build_session_overlay_from_task(
        operational_bbox=small_bbox,
        preset_mission_type="search",
        decision_mode="software_closed",
    )
    sa = (task.get("mission_geometry") or {}).get("search_area") or {}
    assert sa.get("width_km", 0) > 0
    assert sa.get("height_km", 0) > 0
    defaults = {
        "mission_geometry": {
            "search_area": {"center": [121.55, 23.95], "width_km": 10.0, "height_km": 10.0},
            "coverage": {"grid_cell_km": 1.0},
        }
    }
    merged = merge_search_session_overlay(defaults, task)
    sa = merged["mission_geometry"]["search_area"]
    assert sa["width_km"] < 10.0
    assert sa["height_km"] < 10.0
    assert sa["center"][0] != 121.55


def test_merge_mission_geometry_keeps_patrol_defaults():
    defaults = {
        "search_area": {"center": [121.55, 23.95], "width_km": 10.0},
        "coverage": {"threshold": 0.85, "grid_cell_km": 1.0},
        "patrol": {"num_legs": 14, "min_patrol_steps": 250},
        "identify": {"require_all": True},
    }
    override = {
        "search_area": {"center": [120.1, 60.06], "width_km": 20.0, "height_km": 20.0},
        "coverage": {"grid_cell_km": 2.0},
    }
    merged = merge_mission_geometry(defaults, override)
    assert merged["patrol"]["num_legs"] == 14
    assert merged["search_area"]["width_km"] == 20.0
    assert merged["coverage"]["threshold"] == 0.85
    assert merged["coverage"]["grid_cell_km"] == 2.0


def test_mission_progress_fallback_enables_search_panel():
    metrics = {
        "coverage": 0.42,
        "coverage_threshold": 0.85,
        "targets_identified": 1,
        "targets_required": 2,
        "gap_ratio": 0.12,
        "gap_cells": 3,
        "formation_splits": 2,
        "formation_merges": 1,
        "adaptation_events": 4,
    }
    cells = [{"row": 0, "col": 0, "covered": True, "bounds": {}}]
    progress = normalize_mission_progress(
        None,
        metrics,
        cells,
        formation_locked=False,
        formation_events=[{"type": "split", "reason": "search_gap_small", "step": 10, "source": "red_a"}],
    )
    assert progress["search"]["enabled"] is True
    assert progress["search"]["coverage_percent"] == 42.0
    assert progress["targets_identified"] == 1
    assert progress["adaptation"]["gap_ratio"] == 0.12
    assert progress["adaptation"]["formation_splits"] == 2
    assert len(progress["adaptation"]["recent_formation_events"]) == 1


def test_cluster_snapshot_to_ws_state_maps_grid_and_phase():
    snapshot = {
        "step": 10,
        "sim_time": 1.0,
        "cluster": {"phase": "complete", "preset": "search", "decision_mode": "software_closed"},
        "cluster_metrics": {
            "coverage": 1.0,
            "targets_identified": 2,
            "targets_required": 2,
            "formation_splits": 5,
            "adaptation_events": 6,
            "gap_ratio": 0.0,
        },
        "formation_events": [{"type": "split", "reason": "search_gap_small", "step": 8, "source": "red_a"}],
        "session_overlay": {"formation_locked": False},
        "cluster_mission_progress": {
            "search": {
                "enabled": True,
                "coverage_percent": 100.0,
                "target_met": True,
            },
            "targets_identified": 2,
            "targets_required": 2,
        },
        "coverage_grid_cells": [{"row": 0, "col": 0, "covered": True, "bounds": {}}],
        "agents": [
            {
                "uid": "A0100",
                "color": "Red",
                "geodetic": [120.0, 60.0, 1000.0],
                "heading_deg": 90.0,
                "alive": True,
            }
        ],
    }
    state = cluster_snapshot_to_ws_state(snapshot, task_meta={"task_state": "running"})
    assert state["cluster_phase"] == "completed"
    assert len(state["cluster_coverage_grid_cells"]) == 1
    assert state["cluster_mission_progress"]["search"]["enabled"] is True
    assert state["cluster_mission_progress"]["adaptation"]["formation_splits"] == 5
    assert len(state["aircrafts"]) == 1


def test_open_loop_formation_locked_in_adaptation():
    metrics = {"gap_ratio": 0.0, "formation_splits": 0, "adaptation_events": 0}
    progress = normalize_mission_progress(None, metrics, formation_locked=True)
    assert progress["adaptation"]["formation_locked"] is True


def test_agents_to_aircrafts_propagates_velocity():
    snapshot = {
        "step": 100,
        "sim_time": 10.0,
        "cluster": {"phase": "patrol", "preset": "search"},
        "agents": [
            {
                "uid": "A0100",
                "color": "Red",
                "geodetic": [120.0, 60.0, 6000.0],
                "velocity": [120.0, 40.0, 0.0],
                "heading_deg": 90.0,
                "alive": True,
            },
        ],
    }
    state = cluster_snapshot_to_ws_state(snapshot, task_meta={"task_state": "running"})
    assert len(state["aircrafts"]) == 1
    vel = state["aircrafts"][0]["velocity"]
    assert vel["vx"] == 120.0
    assert vel["vy"] == 40.0
    assert abs(vel["speed"] - (120.0**2 + 40.0**2) ** 0.5) < 0.01


def test_agents_to_aircrafts_skips_nan_geodetic():
    import json

    snapshot = {
        "step": 200,
        "sim_time": 20.0,
        "cluster": {"phase": "patrol", "preset": "search"},
        "cluster_metrics": {"coverage": 0.5, "targets_identified": 0, "targets_required": 2},
        "agents": [
            {
                "uid": "B0100",
                "color": "Blue",
                "geodetic": [float("nan"), 60.0, 1000.0],
                "heading_deg": float("nan"),
                "alive": True,
            },
            {
                "uid": "A0100",
                "color": "Red",
                "geodetic": [120.0, 60.0, 6000.0],
                "heading_deg": 90.0,
                "alive": True,
            },
        ],
    }
    state = cluster_snapshot_to_ws_state(snapshot, task_meta={"task_state": "running"})
    json.dumps(state)
    assert len(state["aircrafts"]) == 1
    assert state["aircrafts"][0]["id"] == "A0100"


def test_agents_to_aircrafts_keeps_alive_near_ground_tumble():
    snapshot = {
        "step": 120,
        "sim_time": 12.0,
        "cluster": {"phase": "patrol", "preset": "search"},
        "agents": [
            {
                "uid": "B0100",
                "color": "Blue",
                "geodetic": [121.55, 23.99, 9.0],
                "velocity": [900.0, 800.0, 0.0],
                "heading_deg": 287.0,
                "alive": True,
                "aircraft_type": "fixed_wing",
            },
        ],
    }
    state = cluster_snapshot_to_ws_state(snapshot, task_meta={"task_state": "running"})
    assert len(state["aircrafts"]) == 1
    assert state["aircrafts"][0]["status"] == "active"


def test_agents_to_aircrafts_marks_destroyed_when_sim_not_alive():
    snapshot = {
        "step": 120,
        "sim_time": 12.0,
        "cluster": {"phase": "patrol", "preset": "search"},
        "agents": [
            {
                "uid": "B0100",
                "color": "Blue",
                "geodetic": [121.55, 23.99, 9.0],
                "velocity": [900.0, 800.0, 0.0],
                "heading_deg": 287.0,
                "alive": False,
                "aircraft_type": "fixed_wing",
            },
        ],
    }
    state = cluster_snapshot_to_ws_state(snapshot, task_meta={"task_state": "running"})
    assert state["aircrafts"][0]["status"] == "destroyed"


def test_agents_to_aircrafts_skips_early_step_tumble_heuristic():
    snapshot = {
        "step": 2,
        "sim_time": 0.2,
        "cluster": {"phase": "patrol", "preset": "search"},
        "agents": [
            {
                "uid": "B0100",
                "color": "Blue",
                "geodetic": [121.55, 23.99, 9.0],
                "velocity": [900.0, 800.0, 0.0],
                "heading_deg": 287.0,
                "alive": True,
                "aircraft_type": "fixed_wing",
            },
        ],
    }
    state = cluster_snapshot_to_ws_state(snapshot, task_meta={"task_state": "running"})
    assert state["aircrafts"][0]["status"] == "active"


def test_agents_to_aircrafts_skips_zero_origin_placeholder():
    snapshot = {
        "step": 50,
        "sim_time": 5.0,
        "cluster": {"phase": "patrol", "preset": "search"},
        "agents": [
            {
                "uid": "B0100",
                "color": "Blue",
                "geodetic": [0.0, 0.0, 0.0],
                "velocity": [0.0, 0.0, 0.0],
                "alive": True,
            },
            {
                "uid": "A0100",
                "color": "Red",
                "geodetic": [121.55, 23.95, 800.0],
                "velocity": [80.0, 10.0, 0.0],
                "alive": True,
            },
        ],
    }
    state = cluster_snapshot_to_ws_state(snapshot, task_meta={"task_state": "running"})
    assert len(state["aircrafts"]) == 1
    assert state["aircrafts"][0]["id"] == "A0100"


def test_json_safe_float():
    assert mod.json_safe_float(float("nan")) == 0.0
    assert mod.json_safe_float(float("inf"), default=-1.0) == -1.0
    assert mod.json_safe_float("42.5") == 42.5


def test_merge_search_session_overlay_preserves_sensor_stack():
    base = {
        "search_sensor_stack": True,
        "mission_geometry": {"patrol": {"num_legs": 14}},
        "enemy_behavior": "none",
    }
    task = {"mission_geometry": {"search_area": {"center": [120.0, 60.0], "width_km": 5.0}}}
    merged = merge_search_session_overlay(base, task)
    assert merged["search_sensor_stack"] is True
    assert merged["enemy_behavior"] == "none"
    assert merged["mission_geometry"]["patrol"]["num_legs"] == 14


def test_cluster_snapshot_to_ws_state_maps_missiles_and_events():
    snapshot = {
        "step": 42,
        "sim_time": 4.2,
        "cluster": {"phase": "engage", "preset": "track_strike"},
        "agents": [
            {
                "uid": "B0100",
                "color": "Blue",
                "geodetic": [120.01, 60.01, 5000.0],
                "heading_deg": 180.0,
                "alive": True,
            },
            {
                "uid": "A0100",
                "color": "Red",
                "geodetic": [120.0, 60.0, 6000.0],
                "heading_deg": 90.0,
                "alive": True,
            },
        ],
        "missiles": [
            {
                "uid": "M0042001",
                "parent_uid": "A0100",
                "target_uid": "B0100",
                "geodetic": [120.005, 60.005, 5500.0],
                "velocity": [300.0, 50.0, 10.0],
                "status": "active",
                "coalition": "red",
                "model": "AIM-9L",
            }
        ],
        "step_events": [
            {
                "type": "missile_launched",
                "step": 42,
                "missile_uid": "M0042001",
                "parent_uid": "A0100",
            },
            {
                "type": "missile_hit",
                "step": 42,
                "missile_uid": "M0042001",
                "parent_uid": "A0100",
                "target_uid": "B0100",
            },
        ],
    }
    state = cluster_snapshot_to_ws_state(snapshot, task_meta={"task_state": "running"})
    assert len(state["missiles"]) == 1
    assert state["missiles"][0]["id"] == "M0042001"
    assert state["missiles"][0]["target_id"] == "B0100"
    assert len(state["events"]) == 3
    assert state["events"][0]["type"] == "missile_launch"
    assert state["events"][1]["type"] == "missile_hit"
    assert state["events"][1]["data"]["geo_position"]["lon"] == 120.01
    assert state["events"][2]["type"] == "aircraft_destroyed"
    assert state["events"][2]["target_id"] == "B0100"


def test_accumulate_battlefield_events_deduplicates():
    first = [{"id": "missile_launched-1-M1", "type": "missile_launch"}]
    second = [
        {"id": "missile_launched-1-M1", "type": "missile_launch"},
        {"id": "missile_hit-2-M1", "type": "missile_hit"},
    ]
    merged = mod.accumulate_battlefield_events(first, second)
    assert len(merged) == 2
    assert merged[1]["type"] == "missile_hit"


def test_cluster_snapshot_to_ws_state_maps_orchestration():
    snapshot = {
        "step": 3,
        "sim_time": 0.3,
        "cluster": {"phase": "patrol", "preset": "search"},
        "cluster_metrics": {},
        "cluster_orchestration": {
            "route_mode": "lawnmower",
            "agents": {
                "A0100": {
                    "agent_id": "A0100",
                    "coalition": "red",
                    "planned_route": [{"lat": 60.0, "lon": 120.0}, {"lat": 60.01, "lon": 120.01}],
                    "route_index": 1,
                    "active_target": {"lat": 60.01, "lon": 120.01, "kind": "patrol"},
                }
            },
            "departure_points": {"A0100": {"lat": 60.0, "lon": 120.0}},
        },
        "agents": [],
    }
    state = cluster_snapshot_to_ws_state(snapshot, task_meta={"task_state": "running"})
    orch = state["cluster_orchestration"]
    assert orch["route_mode"] == "lawnmower"
    assert "A0100" in orch["agents"]
    assert len(orch["agents"]["A0100"]["planned_route"]) == 2


def test_comm_links_from_snapshot_uses_same_formation_network():
    snapshot = {
        "agents": [
            {"uid": "A0100", "color": "Red", "formation_id": "red_a", "alive": True},
            {"uid": "A0200", "color": "Red", "formation_id": "red_a", "alive": True},
            {"uid": "A0300", "color": "Red", "formation_id": "red_b", "alive": True},
            {"uid": "B0100", "color": "Blue", "formation_id": "blue_a", "alive": True},
            {"uid": "B0200", "color": "Blue", "formation_id": "blue_a", "alive": True},
        ],
        "comm_network": {
            "A0100": {
                "link_state": "up",
                "partners_reachable": ["A0200", "A0300", "B0100"],
                "packet_loss": 0.1,
                "latency_ms": 42.0,
            },
            "A0200": {"link_state": "up", "partners_reachable": ["A0100"]},
            "B0100": {
                "link_state": "up",
                "partners_reachable": ["B0200"],
                "packet_loss": 0.0,
                "latency_ms": 10.0,
            },
        },
    }
    links = mod.comm_links_from_snapshot(snapshot)
    # Only red same-formation links; blue and cross-formation are omitted.
    assert len(links) == 1
    pair = {links[0]["from_id"], links[0]["to_id"]}
    assert pair == {"A0100", "A0200"}
    assert links[0]["signal_quality"] == 0.9
    assert links[0]["latency"] == 42


def test_comm_links_from_snapshot_fallback_mesh_when_network_empty():
    snapshot = {
        "agents": [
            {"uid": "A0100", "color": "Red", "formation_id": "red_a", "alive": True},
            {"uid": "A0200", "color": "Red", "formation_id": "red_a", "alive": True},
            {"uid": "B0100", "color": "Blue", "formation_id": "blue_a", "alive": True},
            {"uid": "B0200", "color": "Blue", "formation_id": "blue_a", "alive": True},
        ],
        "comm_network": {},
    }
    links = mod.comm_links_from_snapshot(snapshot)
    assert len(links) == 1
    assert {links[0]["from_id"], links[0]["to_id"]} == {"A0100", "A0200"}


def test_comm_links_from_snapshot_omits_blue_side():
    snapshot = {
        "agents": [
            {"uid": "B0100", "color": "Blue", "formation_id": "blue_a", "alive": True},
            {"uid": "B0200", "color": "Blue", "formation_id": "blue_a", "alive": True},
        ],
        "comm_network": {
            "B0100": {"link_state": "up", "partners_reachable": ["B0200"]},
            "B0200": {"link_state": "up", "partners_reachable": ["B0100"]},
        },
    }
    assert mod.comm_links_from_snapshot(snapshot) == []


def test_comm_messages_from_snapshot_flattens_rows():
    snapshot = {
        "sim_time": 12.5,
        "comm_messages": {
            "B0100": [
                {
                    "msg_id": "B0100:hb:1",
                    "type": "HEARTBEAT",
                    "category": "system",
                    "source_uid": "B0100",
                    "dest_uid": "",
                    "timestamp_s": 12.5,
                    "priority": "LOW",
                    "status": "success",
                }
            ]
        },
    }
    rows = mod.comm_messages_from_snapshot(snapshot)
    assert len(rows) == 1
    assert rows[0]["id"] == "B0100:hb:1"
    assert rows[0]["from_aircraft"] == "B0100"
    assert rows[0]["type"] == "HEARTBEAT"


def test_cluster_snapshot_to_ws_state_includes_comm_links_and_messages():
    snapshot = {
        "step": 5,
        "sim_time": 0.5,
        "cluster": {"phase": "patrol", "preset": "search"},
        "agents": [
            {"uid": "A0100", "color": "Red", "formation_id": "red_a", "alive": True, "geodetic": [120.0, 60.0, 1000.0]},
            {"uid": "A0200", "color": "Red", "formation_id": "red_a", "alive": True, "geodetic": [120.01, 60.0, 1000.0]},
            {"uid": "B0100", "color": "Blue", "formation_id": "blue_a", "alive": True, "geodetic": [120.02, 60.0, 1000.0]},
            {"uid": "B0200", "color": "Blue", "formation_id": "blue_a", "alive": True, "geodetic": [120.03, 60.0, 1000.0]},
        ],
        "formation_store": {
            "red_a": {"leader": "A0100", "wingmen": ["A0200"], "formation_type": "wedge"},
            "blue_a": {"leader": "B0100", "wingmen": ["B0200"], "formation_type": "wedge"},
        },
        "comm_network": {
            "A0100": {"link_state": "up", "partners_reachable": ["A0200"]},
            "A0200": {"link_state": "up", "partners_reachable": ["A0100"]},
            "B0100": {"link_state": "up", "partners_reachable": ["B0200"]},
            "B0200": {"link_state": "up", "partners_reachable": ["B0100"]},
        },
        "comm_messages": {
            "A0100": [{"msg_id": "m1", "type": "HEARTBEAT", "source_uid": "A0100", "timestamp_s": 0.5}],
        },
    }
    state = cluster_snapshot_to_ws_state(snapshot, task_meta={"task_state": "running"})
    assert len(state["comm_links"]) == 1
    assert {state["comm_links"][0]["from_id"], state["comm_links"][0]["to_id"]} == {"A0100", "A0200"}
    assert len(state["comm_messages"]) == 1
    red_ac = next(ac for ac in state["aircrafts"] if ac["id"] == "A0100")
    assert red_ac["formationInfo"]["leader_id"] == "A0100"
    assert red_ac["formationInfo"]["formation_type"] == "wedge"


def test_friendly_formations_dedupes_duplicate_members():
    snapshot = {
        "cluster": {"preset": "search"},
        "agents": [
            {"uid": "A0100", "color": "Red", "formation_id": "red_a", "alive": True},
            {"uid": "A0200", "color": "Red", "formation_id": "red_a", "alive": True},
            {"uid": "A0300", "color": "Red", "formation_id": "red_a", "alive": True},
        ],
        "formation_store": {
            "red_a": {
                "leader_uid": "A0100",
                "wingmen_uids": ["A0200", "A0200", "A0200", "A0200", "A0200", "A0300"],
                "formation_type": "wedge",
            },
        },
    }
    formations = mod._friendly_formations_from_snapshot(snapshot, "search")
    assert len(formations) == 1
    assert formations[0]["member_ids"] == ["A0100", "A0200", "A0300"]


def test_friendly_formations_prefers_agents_when_store_formation_count_stale():
    snapshot = {
        "cluster": {"preset": "search"},
        "agents": [
            {"uid": "A0100", "color": "Red", "formation_id": "red_a", "alive": True},
            {"uid": "A0200", "color": "Red", "formation_id": "red_b", "alive": True},
            {"uid": "A0300", "color": "Red", "formation_id": "red_c", "alive": True},
        ],
        "formation_store": {
            "red_a": {
                "leader_uid": "A0100",
                "wingmen_uids": ["A0200", "A0300"],
                "formation_type": "wedge",
            },
        },
    }
    formations = mod._friendly_formations_from_snapshot(snapshot, "search")
    assert len(formations) == 3
    assert {item["formation_id"] for item in formations} == {"red_a", "red_b", "red_c"}


def test_formation_entry_members_handles_status_payload():
    leader_id, member_ids = mod._formation_entry_members(
        {
            "leader": {"uid": "A0100", "alive": True},
            "wingmen": [
                {"uid": "A0200", "alive": True},
                {"uid": "A0200", "alive": True},
                {"uid": "A0300", "alive": True},
            ],
            "formation_type": "wedge",
        }
    )
    assert leader_id == "A0100"
    assert member_ids == ["A0100", "A0200", "A0300"]


def test_cluster_snapshot_exports_red_formations_for_track_strike():
    snapshot = {
        "step": 12,
        "sim_time": 1.2,
        "cluster": {"phase": "patrol", "preset": "track_strike"},
        "agents": [
            {"uid": "A0100", "color": "Red", "formation_id": "red_a", "alive": True, "geodetic": [120.0, 60.0, 1000.0]},
            {"uid": "A0200", "color": "Red", "formation_id": "red_a", "alive": True, "geodetic": [120.01, 60.0, 1000.0]},
            {"uid": "B0100", "color": "Blue", "formation_id": "blue_main", "alive": True, "geodetic": [120.02, 60.0, 1000.0]},
        ],
        "formation_store": {
            "red_a": {"leader_uid": "A0100", "wingmen_uids": ["A0200"], "formation_type": "line"},
            "blue_main": {"leader_uid": "B0100", "wingmen_uids": [], "formation_type": "wedge"},
        },
    }
    state = cluster_snapshot_to_ws_state(snapshot, task_meta={"task_state": "running"})
    assert len(state["cluster_formations"]) == 1
    assert state["cluster_formations"][0]["formation_id"] == "red_a"
    assert state["cluster_formations"][0]["member_ids"] == ["A0100", "A0200"]


def test_avoidance_eta_updates_with_longer_replanned_path():
    _eta_from_path_tracking = mod._eta_from_path_tracking

    short = _eta_from_path_tracking(
        {"path_length_m": 16000.0, "progress_m": 1600.0, "completion_ratio": 0.1},
        path={"total_distance_m": 16000.0, "estimated_time_s": 100.0},
        cruise_speed_mps=160.0,
    )
    long = _eta_from_path_tracking(
        {"path_length_m": 32000.0, "progress_m": 1600.0, "completion_ratio": 0.05},
        path={"total_distance_m": 32000.0, "estimated_time_s": 200.0},
        cruise_speed_mps=160.0,
    )
    assert short["eta_remaining_s"] is not None
    assert long["eta_remaining_s"] is not None
    assert long["eta_remaining_s"] > short["eta_remaining_s"]
    assert abs(short["eta_remaining_s"] - 90.0) < 1e-6
    assert abs(long["eta_remaining_s"] - 190.0) < 1e-6


def test_cluster_snapshot_to_ws_state_exports_avoidance_gantt_eta():
    snapshot = {
        "step": 40,
        "sim_time": 8.0,
        "cluster": {"phase": "patrol", "preset": "cluster_avoidance", "decision_mode": "software_closed"},
        "agents": [
            {
                "uid": "A0100",
                "color": "Red",
                "formation_id": "red_a",
                "alive": True,
                "geodetic": [120.0, 60.0, 1000.0],
            },
            {
                "uid": "A0200",
                "color": "Red",
                "formation_id": "red_a",
                "alive": True,
                "geodetic": [120.01, 60.0, 1000.0],
            },
        ],
        "formation_store": {
            "red_a": {"leader_uid": "A0100", "wingmen_uids": ["A0200"], "formation_type": "wedge"},
        },
        "cluster_avoidance": {
            "phase": "penetration",
            "algorithm": "weighted_astar",
            "decision_mode": "software_closed",
            "threat_version": 2,
            "active_path_version": 3,
            "replan_count": 1,
            "active_path": {
                "valid": True,
                "algorithm": "weighted_astar",
                "waypoints": [[0.0, 0.0, 1000.0], [16000.0, 0.0, 1000.0]],
                "total_distance_m": 16000.0,
                "estimated_time_s": 100.0,
                "threat_version": 2,
            },
            "group_paths": [
                {
                    "group_id": "red_a",
                    "leader_id": "A0100",
                    "member_ids": ["A0100", "A0200"],
                    "active_path": {
                        "valid": True,
                        "algorithm": "weighted_astar",
                        "waypoints": [[0.0, 0.0, 1000.0], [16000.0, 0.0, 1000.0]],
                        "total_distance_m": 16000.0,
                        "estimated_time_s": 100.0,
                    },
                }
            ],
            "path_tracking": {
                "completion_ratio": 0.25,
                "path_length_m": 16000.0,
                "progress_m": 4000.0,
                "groups": {
                    "red_a": {
                        "completion_ratio": 0.25,
                        "path_length_m": 16000.0,
                        "progress_m": 4000.0,
                    }
                },
            },
        },
    }
    state = cluster_snapshot_to_ws_state(
        snapshot,
        task_meta={"task_state": "running", "preset_mission_type": "cluster_avoidance"},
    )
    assert "cluster_aircraft_gantt" in state
    assert len(state["cluster_aircraft_gantt"]) == 2
    for row in state["cluster_aircraft_gantt"]:
        assert row["stage"] == "patrol"
        assert row["stage_status"] == "running"
        assert abs(float(row["eta_remaining_s"]) - 75.0) < 1e-6
        assert abs(float(row["estimated_duration_s"]) - 100.0) < 1e-6
    avoidance = state["cluster_mission_progress"]["avoidance"]
    assert abs(float(avoidance["eta_remaining_s"]) - 75.0) < 1e-6
    assert avoidance["active_path_version"] == 3
    assert avoidance["threat_version"] == 2


def test_search_eta_from_coverage_progress_ratio():
    _estimate = mod._estimate_search_track_block_eta
    agent = {
        "uid": "A0100",
        "color": "Red",
        "alive": True,
        "geodetic": [120.0, 60.0, 1000.0],
        "velocity": [100.0, 0.0, 0.0],
    }
    eta = _estimate(
        preset="search",
        stage="area_search",
        stage_status="running",
        phase="patrol",
        agent=agent,
        orchestration_agent={},
        progress={"search": {"coverage_ratio": 0.425, "target_ratio": 0.85}, "targets_identified": 0, "targets_required": 0},
        metrics={},
        sim_time_s=100.0,
        all_agents=[agent],
    )
    assert eta["eta_remaining_s"] is not None
    # coverage rate 0.425/100 => remaining (0.85-0.425)/rate = 100s
    assert abs(float(eta["eta_remaining_s"]) - 100.0) < 1e-6


def test_search_eta_from_remaining_patrol_route():
    _estimate = mod._estimate_search_track_block_eta
    agent = {
        "uid": "A0100",
        "color": "Red",
        "alive": True,
        "geodetic": [120.0, 60.0, 1000.0],
        "velocity": [100.0, 0.0, 0.0],
    }
    # ~11.1 km east at this latitude scale; with 100 m/s => ~111 s
    route = [
        {"lat": 60.0, "lon": 120.0},
        {"lat": 60.0, "lon": 120.2},
    ]
    eta = _estimate(
        preset="search",
        stage="area_search",
        stage_status="running",
        phase="patrol",
        agent=agent,
        orchestration_agent={"planned_route": route, "route_index": 0},
        progress={"search": {"coverage_ratio": 0.0, "target_ratio": 0.85}},
        metrics={},
        sim_time_s=10.0,
        all_agents=[agent],
    )
    assert eta["eta_remaining_s"] is not None
    assert float(eta["eta_remaining_s"]) > 50.0


def test_search_eta_prefers_coverage_over_long_route():
    """Search ends on coverage target; long remaining polyline must not inflate ETA."""
    _estimate = mod._estimate_search_track_block_eta
    agent = {
        "uid": "A0100",
        "color": "Red",
        "alive": True,
        "geodetic": [120.0, 60.0, 1000.0],
        "velocity": [100.0, 0.0, 0.0],
    }
    # ~55 km remaining at 100 m/s => ~556 s path ETA, far above coverage ETA.
    route = [
        {"lat": 60.0, "lon": 120.0},
        {"lat": 60.0, "lon": 121.0},
    ]
    eta = _estimate(
        preset="search",
        stage="area_search",
        stage_status="running",
        phase="patrol",
        agent=agent,
        orchestration_agent={"planned_route": route, "route_index": 0},
        progress={
            "search": {"coverage_ratio": 0.425, "target_ratio": 0.85},
            "targets_identified": 0,
            "targets_required": 0,
        },
        metrics={},
        sim_time_s=100.0,
        all_agents=[agent],
    )
    assert eta["eta_remaining_s"] is not None
    # coverage rate 0.425/100 => remaining (0.85-0.425)/rate = 100s
    assert abs(float(eta["eta_remaining_s"]) - 100.0) < 1e-6
    assert float(eta["eta_remaining_s"]) < 200.0


def test_track_strike_engage_eta_from_bda_progress():
    _estimate = mod._estimate_search_track_block_eta
    agent = {
        "uid": "A0100",
        "color": "Red",
        "alive": True,
        "geodetic": [120.0, 60.0, 1000.0],
        "velocity": [120.0, 0.0, 0.0],
    }
    eta = _estimate(
        preset="track_strike",
        stage="engage",
        stage_status="running",
        phase="engage",
        agent=agent,
        orchestration_agent={},
        progress={"strike": {"targets_destroyed": 1, "targets_total": 4, "assignments": {}}},
        metrics={},
        sim_time_s=50.0,
        all_agents=[agent],
    )
    assert eta["eta_remaining_s"] is not None
    # destroy rate 1/50 => remaining 3/rate = 150s
    assert abs(float(eta["eta_remaining_s"]) - 150.0) < 1e-6


def test_cluster_snapshot_to_ws_state_exports_search_gantt_eta():
    snapshot = {
        "step": 500,
        "sim_time": 100.0,
        "cluster": {"phase": "patrol", "preset": "search", "decision_mode": "software_closed"},
        "agents": [
            {
                "uid": "A0100",
                "color": "Red",
                "formation_id": "red_a",
                "alive": True,
                "geodetic": [120.0, 60.0, 1000.0],
                "velocity": [100.0, 0.0, 0.0],
            },
            {
                "uid": "A0200",
                "color": "Red",
                "formation_id": "red_a",
                "alive": True,
                "geodetic": [120.01, 60.0, 1000.0],
                "velocity": [100.0, 0.0, 0.0],
            },
        ],
        "formation_store": {
            "red_a": {"leader_uid": "A0100", "wingmen_uids": ["A0200"], "formation_type": "wedge"},
        },
        "cluster_metrics": {"coverage": 0.425, "targets_identified": 0, "targets_required": 2},
        "cluster_mission_progress": {
            "search": {
                "enabled": True,
                "coverage_ratio": 0.425,
                "coverage_percent": 42.5,
                "target_ratio": 0.85,
                "target_met": False,
            },
            "targets_identified": 0,
            "targets_required": 2,
        },
        "cluster_orchestration": {
            "agents": {
                "A0100": {
                    "agent_id": "A0100",
                    "planned_route": [],
                    "route_index": 0,
                    "alive": True,
                },
                "A0200": {
                    "agent_id": "A0200",
                    "planned_route": [],
                    "route_index": 0,
                    "alive": True,
                },
            }
        },
    }
    state = cluster_snapshot_to_ws_state(
        snapshot,
        task_meta={"task_state": "running", "preset_mission_type": "search"},
    )
    assert len(state["cluster_aircraft_gantt"]) == 2
    for row in state["cluster_aircraft_gantt"]:
        assert row["stage"] == "area_search"
        assert row["eta_remaining_s"] is not None
        assert float(row["eta_remaining_s"]) > 0.0
    search = state["cluster_mission_progress"]["search"]
    assert search.get("eta_remaining_s") is not None
