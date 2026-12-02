"""Session overlay — fleet filter and mission geometry."""

import pytest
from types import SimpleNamespace

from clustercontrol.overlay import (
    apply_session_overlay,
    default_search_overlay,
    filter_aircraft_by_fleet,
    merge_aircraft_configs_patch,
)


def _sample_config():
    return SimpleNamespace(
        aircraft_configs={
            "A0100": {"color": "Red"},
            "A0200": {"color": "Red"},
            "A0300": {"color": "Red"},
            "B0100": {"color": "Blue"},
            "B0200": {"color": "Blue"},
            "B0300": {"color": "Blue"},
        },
        formations={
            "red_a": {"leader": "A0100", "wingmen": ["A0200", "A0300"], "formation_type": "line_astern", "spacing": 900},
            "blue_a": {"leader": "B0100", "wingmen": ["B0200", "B0300"], "formation_type": "line_astern", "spacing": 900},
        },
    )


def test_filter_fleet_3_red_2_blue():
    cfg = _sample_config()
    keep_red, keep_blue = filter_aircraft_by_fleet(cfg.aircraft_configs, red_count=3, blue_count=2)
    assert keep_red == ["A0100", "A0200", "A0300"]
    assert keep_blue == ["B0100", "B0200"]
    assert "B0300" not in cfg.aircraft_configs


def test_apply_session_overlay_mission_geometry():
    cfg = _sample_config()
    overlay = default_search_overlay(red_count=3, blue_count=2)
    summary = apply_session_overlay(cfg, overlay)
    assert cfg.mission_geometry["search_area"]["width_km"] == 10.0
    assert cfg.mission_geometry["coverage"]["azimuth_fov_deg"] >= 75.0
    assert cfg.mission_geometry["patrol"]["min_patrol_steps"] >= 200
    assert summary["fleet"]["blue_uids"] == ["B0100", "B0200"]
    assert "B0300" not in cfg.formations["blue_a"]["wingmen"]


def test_apply_session_overlay_red_actuator_and_guidance():
    cfg = _sample_config()
    overlay = default_search_overlay(red_count=3, blue_count=2)
    summary = apply_session_overlay(cfg, overlay)
    assert cfg.red_actuator_backend == "guidance"
    assert cfg.enable_mission_guidance is False
    assert summary["red_actuator_backend"] == "guidance"
    assert summary["enable_mission_guidance"] is False


def test_apply_session_overlay_formation_type_for_avoidance():
    cfg = _sample_config()
    summary = apply_session_overlay(
        cfg,
        {
            "cluster_preset": "cluster_avoidance",
            "formation_type": "line",
            "formation_target_spacing_m": 250.0,
            "enable_formation_system": True,
        },
    )
    assert cfg.formation_type == "line"
    assert cfg.formation_target_spacing_m == 250.0
    assert cfg.enable_formation_system is True
    assert summary["formation_type"] == "line"


def test_apply_operational_bbox_anchor_shifts_spawns():
    cfg = _sample_config()
    cfg.battle_field_center = [120.0, 60.0, 0.0]
    cfg.aircraft_configs = {
        "A0100": {
            "color": "Red",
            "init_state": {"ic_long_gc_deg": 120.0, "ic_lat_geod_deg": 60.0},
        },
    }
    bbox = {"min_lat": 23.0, "max_lat": 24.0, "min_lon": 120.0, "max_lon": 121.0}
    summary = apply_session_overlay(cfg, {"operational_bbox": bbox})
    assert summary["operational_bbox_anchor"]["center"][1] == 23.5
    assert cfg.aircraft_configs["A0100"]["init_state"]["ic_lat_geod_deg"] == pytest.approx(23.5)


def test_apply_operational_bbox_anchor_after_airframe_patch_keeps_yaml_spawn():
    cfg = _sample_config()
    cfg.battle_field_center = [120.0, 60.0, 0.0]
    cfg.aircraft_configs["A0100"]["init_state"] = {
        "ic_long_gc_deg": 120.0,
        "ic_lat_geod_deg": 60.0,
        "ic_h_sl_ft": 20000.0,
    }
    bbox = {"min_lat": 23.90495, "max_lat": 23.99505, "min_lon": 121.5006, "max_lon": 121.5994}
    overlay = {
        "operational_bbox": bbox,
        "aircraft_configs": {
            "A0100": {
                "aircraft_type": "rotary_wing",
                "init_state": {
                    "ic_long_gc_deg": 121.55,
                    "ic_lat_geod_deg": 23.95,
                    "ic_h_sl_ft": 2625.0,
                },
            }
        },
    }
    apply_session_overlay(cfg, overlay)
    init_state = cfg.aircraft_configs["A0100"]["init_state"]
    assert init_state["ic_lat_geod_deg"] == pytest.approx(23.95)
    assert init_state["ic_long_gc_deg"] == pytest.approx(121.55)
    assert init_state["ic_h_sl_ft"] == pytest.approx(2625.0)


def test_unify_formation_spawn_altitudes_for_search_preset():
    cfg = _sample_config()
    cfg.cluster_preset = "search"
    for uid in ("A0100", "A0200", "A0300"):
        cfg.aircraft_configs[uid]["formation_id"] = "red_a"
        cfg.aircraft_configs[uid]["init_state"] = {
            "ic_h_sl_ft": 20000.0 if uid == "A0100" else 2625.0,
        }
    overlay = {
        "aircraft_configs": {
            "A0200": {"aircraft_type": "rotary_wing", "model": "rotary_wing"},
            "A0300": {"aircraft_type": "rotary_wing", "model": "rotary_wing"},
        }
    }
    summary = apply_session_overlay(cfg, overlay)
    assert summary.get("formation_spawn_altitudes_unified", 0) >= 1
    target_ft = 800.0 / 0.3048
    for uid in ("A0100", "A0200", "A0300"):
        alt_ft = cfg.aircraft_configs[uid]["init_state"]["ic_h_sl_ft"]
        assert alt_ft == pytest.approx(target_ft), uid


def test_default_search_overlay_unifies_red_and_blue_spawn_altitude():
    cfg = _sample_config()
    cfg.cluster_preset = "search"
    cfg.task = "cluster_search"
    for uid in ("A0100", "A0200", "A0300", "B0100", "B0200"):
        cfg.aircraft_configs[uid]["formation_id"] = "red_a" if uid.startswith("A") else "blue_a"
        cfg.aircraft_configs[uid]["init_state"] = {"ic_h_sl_ft": 20000.0}
    summary = apply_session_overlay(cfg, default_search_overlay(red_count=3, blue_count=2))
    assert summary.get("formation_spawn_altitudes_unified", 0) >= 1
    target_ft = 800.0 / 0.3048
    for uid in ("A0100", "A0200", "A0300", "B0100", "B0200"):
        alt_ft = cfg.aircraft_configs[uid]["init_state"]["ic_h_sl_ft"]
        assert alt_ft == pytest.approx(target_ft), uid


def test_unify_formation_spawn_altitudes_for_track_strike_preset():
    cfg = _sample_config()
    cfg.cluster_preset = "track_strike"
    cfg.task = "cluster_search"
    for uid in ("A0100", "A0200", "A0300", "B0100", "B0200"):
        cfg.aircraft_configs[uid]["formation_id"] = "red_a" if uid.startswith("A") else "blue_a"
        cfg.aircraft_configs[uid]["init_state"] = {"ic_h_sl_ft": 20000.0}
    overlay = {"cluster_preset": "track_strike"}
    summary = apply_session_overlay(cfg, overlay)
    assert summary.get("formation_spawn_altitudes_unified", 0) >= 1
    target_ft = 800.0 / 0.3048
    for uid in ("A0100", "A0200", "A0300", "B0100", "B0200"):
        alt_ft = cfg.aircraft_configs[uid]["init_state"]["ic_h_sl_ft"]
        assert alt_ft == pytest.approx(target_ft), uid


def test_merge_aircraft_configs_patch_rotary_wing():
    cfg = _sample_config()
    cfg.aircraft_configs["A0200"]["model"] = "f16"
    cfg.aircraft_configs["A0200"]["aircraft_type"] = "fixed_wing"
    cfg.aircraft_configs["A0200"]["init_state"] = {
        "ic_long_gc_deg": 120.005,
        "ic_lat_geod_deg": 60.0,
        "ic_h_sl_ft": 20000.0,
        "ic_u_fps": 800.0,
    }
    patched = merge_aircraft_configs_patch(
        cfg,
        {
            "A0200": {
                "aircraft_type": "rotary_wing",
                "model": "rotary_wing",
                "init_state": {
                    "ic_long_gc_deg": 121.55,
                    "ic_lat_geod_deg": 23.95,
                    "ic_h_sl_ft": 2625.0,
                    "ic_u_fps": 262.5,
                },
            }
        },
    )
    assert patched == ["A0200"]
    entry = cfg.aircraft_configs["A0200"]
    assert entry["model"] == "ah1s"
    assert entry["aircraft_type"] == "rotary_wing"
    assert entry["radar_model"] == "UAV_SEARCH_RW"
    init_state = entry["init_state"]
    assert init_state["ic_long_gc_deg"] == 120.005
    assert init_state["ic_lat_geod_deg"] == 60.0
    assert init_state["ic_h_sl_ft"] == 2625.0
    assert init_state["ic_u_fps"] == 262.5


def test_merge_aircraft_configs_patch_clamps_rotary_yaml_altitude():
    cfg = _sample_config()
    patched = merge_aircraft_configs_patch(
        cfg,
        {
            "A0300": {
                "aircraft_type": "rotary_wing",
                "model": "rotary_wing",
                "init_state": {"ic_h_sl_ft": 20000.0, "ic_u_fps": 492.0},
            }
        },
    )
    assert patched == ["A0300"]
    init_state = cfg.aircraft_configs["A0300"]["init_state"]
    assert init_state["ic_h_sl_ft"] == pytest.approx(800.0 / 0.3048)
    assert init_state["ic_u_fps"] == pytest.approx(80.0 / 0.3048, rel=0.01)


def test_unify_search_mixed_formation_keeps_fixed_wing_cruise_speed():
    """Mixed formations do not slow the fixed-wing leader — each type keeps its own spawn profile."""
    cfg = _sample_config()
    cfg.cluster_preset = "search"
    target_ft = 800.0 / 0.3048
    for uid in ("A0100", "A0200", "A0300"):
        cfg.aircraft_configs[uid]["formation_id"] = "red_a"
        cfg.aircraft_configs[uid]["init_state"] = {
            "ic_h_sl_ft": 20000.0,
            "ic_u_fps": 492.0,
        }
    apply_session_overlay(
        cfg,
        {
            "aircraft_configs": {
                "A0200": {"aircraft_type": "rotary_wing", "model": "rotary_wing"},
                "A0300": {"aircraft_type": "rotary_wing", "model": "rotary_wing"},
            }
        },
    )
    leader_fps = cfg.aircraft_configs["A0100"]["init_state"]["ic_u_fps"]
    assert leader_fps == pytest.approx(150.0 / 0.3048, rel=0.01)
    for uid in ("A0200", "A0300"):
        assert cfg.aircraft_configs[uid]["init_state"]["ic_u_fps"] == pytest.approx(80.0 / 0.3048, rel=0.01)
    for uid in ("A0100", "A0200", "A0300"):
        assert cfg.aircraft_configs[uid]["init_state"]["ic_h_sl_ft"] == pytest.approx(target_ft)


def test_merge_aircraft_configs_patch_maps_generic_radar():
    cfg = _sample_config()
    patched = merge_aircraft_configs_patch(
        cfg,
        {
            "A0100": {"radar_model": "Generic"},
            "A0200": {"radar_model": "APG-68", "aircraft_type": "rotary_wing", "model": "rotary_wing"},
        },
    )
    assert set(patched) == {"A0100", "A0200"}
    assert cfg.aircraft_configs["A0100"]["radar_model"] == "UAV_SEARCH_FW"
    assert cfg.aircraft_configs["A0200"]["radar_model"] == "UAV_SEARCH_RW"


def test_apply_session_overlay_merges_aircraft_configs_before_sensor_stack():
    cfg = _sample_config()
    overlay = default_search_overlay(red_count=3, blue_count=2)
    overlay["aircraft_configs"] = {
        "A0200": {"aircraft_type": "rotary_wing", "model": "rotary_wing"},
        "A0300": {"aircraft_type": "rotary_wing", "model": "rotary_wing"},
    }
    summary = apply_session_overlay(cfg, overlay)
    assert summary["aircraft_configs_patched"] == ["A0200", "A0300"]
    assert cfg.aircraft_configs["A0200"]["model"] == "ah1s"
    assert cfg.aircraft_configs["A0300"]["radar_model"] == "UAV_SEARCH_RW"
    assert cfg.aircraft_configs["A0100"].get("model") != "ah1s"


def test_replace_aircraft_configs_overrides_yaml_fleet_size():
    """Web full fleet replaces stub YAML — not limited to YAML UID set."""
    from clustercontrol.overlay import replace_aircraft_configs

    cfg = _sample_config()
    replaced = replace_aircraft_configs(
        cfg,
        {
            "A0100": {
                "color": "Red",
                "model": "f16",
                "aircraft_type": "fixed_wing",
                "formation_role": "leader",
                "init_state": {"ic_long_gc_deg": 121.51, "ic_lat_geod_deg": 23.91, "ic_h_sl_ft": 2625.0},
            },
            "A0200": {
                "color": "Red",
                "model": "f16",
                "aircraft_type": "fixed_wing",
                "formation_role": "wingman",
                "init_state": {"ic_long_gc_deg": 121.52, "ic_lat_geod_deg": 23.91, "ic_h_sl_ft": 2625.0},
            },
            "A0300": {
                "color": "Red",
                "model": "f16",
                "aircraft_type": "fixed_wing",
                "formation_role": "wingman",
                "init_state": {"ic_long_gc_deg": 121.53, "ic_lat_geod_deg": 23.91, "ic_h_sl_ft": 2625.0},
            },
            "A0400": {
                "color": "Red",
                "model": "f16",
                "aircraft_type": "fixed_wing",
                "formation_role": "wingman",
                "init_state": {"ic_long_gc_deg": 121.54, "ic_lat_geod_deg": 23.91, "ic_h_sl_ft": 2625.0},
            },
            "A0500": {
                "color": "Red",
                "model": "f16",
                "aircraft_type": "fixed_wing",
                "formation_role": "wingman",
                "init_state": {"ic_long_gc_deg": 121.55, "ic_lat_geod_deg": 23.91, "ic_h_sl_ft": 2625.0},
            },
            "B0100": {
                "color": "Blue",
                "model": "f16",
                "aircraft_type": "fixed_wing",
                "formation_role": "leader",
                "init_state": {"ic_long_gc_deg": 121.57, "ic_lat_geod_deg": 23.96, "ic_h_sl_ft": 2625.0},
            },
            "B0200": {
                "color": "Blue",
                "model": "f16",
                "aircraft_type": "fixed_wing",
                "formation_role": "wingman",
                "init_state": {"ic_long_gc_deg": 121.58, "ic_lat_geod_deg": 23.96, "ic_h_sl_ft": 2625.0},
            },
            "B0300": {
                "color": "Blue",
                "model": "f16",
                "aircraft_type": "fixed_wing",
                "formation_role": "wingman",
                "init_state": {"ic_long_gc_deg": 121.59, "ic_lat_geod_deg": 23.96, "ic_h_sl_ft": 2625.0},
            },
        },
    )
    assert "A0400" in replaced
    assert "B0300" in replaced
    assert set(cfg.aircraft_configs) == {
        "A0100", "A0200", "A0300", "A0400", "A0500", "B0100", "B0200", "B0300",
    }
    assert cfg.aircraft_configs["A0100"]["init_state"]["ic_long_gc_deg"] == 121.51


def test_apply_session_overlay_replace_skips_bbox_aircraft_shift():
    cfg = _sample_config()
    lon0 = 121.51
    overlay = {
        "replace_aircraft_configs": True,
        "aircraft_configs": {
            "A0100": {
                "color": "Red",
                "model": "f16",
                "formation_role": "leader",
                "init_state": {"ic_long_gc_deg": lon0, "ic_lat_geod_deg": 23.91, "ic_h_sl_ft": 2625.0},
            },
            "B0100": {
                "color": "Blue",
                "model": "f16",
                "formation_role": "leader",
                "init_state": {"ic_long_gc_deg": 121.58, "ic_lat_geod_deg": 23.96, "ic_h_sl_ft": 2625.0},
            },
        },
        "operational_bbox": {
            "min_lat": 23.90,
            "max_lat": 24.00,
            "min_lon": 121.50,
            "max_lon": 121.60,
        },
        "fleet": {"red_count": 1, "blue_count": 1},
    }
    summary = apply_session_overlay(cfg, overlay)
    assert summary["aircraft_configs_replaced"] == ["A0100", "B0100"]
    assert cfg.aircraft_configs["A0100"]["init_state"]["ic_long_gc_deg"] == lon0
    assert summary["operational_bbox_anchor"]["shift_aircraft"] is False
    assert set(cfg.aircraft_configs) == {"A0100", "B0100"}


def test_expand_aircraft_configs_to_fleet_grows_beyond_yaml():
    from clustercontrol.overlay import expand_aircraft_configs_to_fleet

    cfg = _sample_config()
    keep_red, keep_blue = expand_aircraft_configs_to_fleet(
        cfg.aircraft_configs,
        red_count=5,
        blue_count=4,
    )
    assert len(keep_red) == 5
    assert len(keep_blue) == 4
    assert "A0400" in cfg.aircraft_configs
    assert "B0400" in cfg.aircraft_configs
