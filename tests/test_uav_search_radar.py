"""UAV search radar presets — F-03 realistic sensor stack."""

from __future__ import annotations

import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.realpath(__file__))))

from envs.JSBSim.system_configs.radar_config import RADAR_PRESETS, RadarConfig
from envs.JSBSim.utils.utils import parse_config


def test_uav_search_fw_preset_registered():
    preset = RADAR_PRESETS["UAV_SEARCH_FW"]
    cfg = RadarConfig(**preset)
    assert cfg.max_range == pytest.approx(3000.0)
    assert cfg.min_range == pytest.approx(100.0)
    assert cfg.azimuth_fov == pytest.approx(75.0)
    assert cfg.sector_detect is True
    assert cfg.max_range < RADAR_PRESETS["GENERIC"]["max_range"]


def test_uav_search_rw_shorter_than_fw():
    fw = RadarConfig(**RADAR_PRESETS["UAV_SEARCH_FW"])
    rw = RadarConfig(**RADAR_PRESETS["UAV_SEARCH_RW"])
    assert rw.max_range < fw.max_range
    assert rw.max_range == pytest.approx(2200.0)


def test_cluster_search_uav_yaml_uses_uav_radar_models():
    cfg = parse_config("3v3/NoWeapon/ClusterSearchUAV")
    ac = cfg.aircraft_configs
    assert ac["A0100"]["radar_model"] == "UAV_SEARCH_FW"
    assert ac["A0200"]["radar_model"] == "UAV_SEARCH_RW"
    assert float(getattr(cfg, "eo_identification_range_m", 0)) == pytest.approx(2200.0)


def test_cluster_search_bundle_resolves_uav_radar():
    from envs.JSBSim.system_configs import load_system_configs

    cfg = parse_config("3v3/NoWeapon/ClusterSearchUAV")
    bundle = load_system_configs(cfg)
    fw = bundle.get_radar("UAV_SEARCH_FW")
    rw = bundle.get_radar("UAV_SEARCH_RW")
    assert fw.max_range == pytest.approx(3000.0)
    assert rw.max_range == pytest.approx(2200.0)


def test_get_radar_lazy_registers_missing_preset():
    from envs.JSBSim.system_configs.config_manager import ConfigManager
    from envs.JSBSim.system_configs.scenario_loader import SystemConfigBundle, _register_radar_presets

    manager = ConfigManager()
    _register_radar_presets(manager)
    manager._configs["radar"] = {"GENERIC": manager.get("radar", "GENERIC")}
    bundle = SystemConfigBundle(manager)
    assert bundle.get_radar("UAV_SEARCH_FW").max_range == pytest.approx(3000.0)


def test_default_search_overlay_sensor_stack():
    from clustercontrol.clustercontrol.overlay import default_search_overlay

    overlay = default_search_overlay()
    assert overlay["eo_identification_range_m"] == pytest.approx(2200.0)
    assert overlay["mission_geometry"]["coverage"]["azimuth_fov_deg"] == pytest.approx(75.0)
    assert overlay["mission_geometry"]["search_area"]["width_km"] == 10.0
    assert overlay["mission_geometry"]["search_area"]["height_km"] == 10.0
    assert overlay["mission_geometry"]["coverage"]["rotary_scan_range_m"] == pytest.approx(2200.0)
    assert overlay["mission_geometry"]["coverage"]["coverage_max_range_m"] == pytest.approx(3000.0)


def test_coverage_paint_uses_uav_range_not_legacy_fallback():
    from clustercontrol.clustercontrol.search_coverage import SearchCoverageTracker, _coverage_sensor_params, init_grid_from_mission_geometry
    from clustercontrol.clustercontrol.overlay import default_search_overlay

    class _Agent:
        uid = "A0100"

    overlay = default_search_overlay()
    grid = init_grid_from_mission_geometry(overlay["mission_geometry"])
    tracker = SearchCoverageTracker()
    tracker._grid = grid
    tracker._azimuth_fov_deg = 75.0
    tracker._rotary_scan_range_m = 2200.0
    range_m, fov = _coverage_sensor_params(_Agent(), tracker, env=None)
    assert range_m == pytest.approx(3000.0)
    assert fov == pytest.approx(75.0)
