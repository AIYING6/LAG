"""Patrol route bbox inset from sensor range."""

import math

import pytest

from clustercontrol.patrol_geometry import resolve_patrol_boundary_inset_m
from clustercontrol.search_coverage import inset_bbox_by_meters, patrol_route_bbox, search_area_to_bbox

SEARCH_AREA = {
    "type": "rect",
    "center": [120.0, 60.05],
    "width_km": 10.0,
    "height_km": 10.0,
}

MISSION_GEOMETRY = {
    "search_area": SEARCH_AREA,
    "coverage": {
        "azimuth_fov_deg": 75.0,
        "coverage_max_range_m": 3000.0,
        "rotary_scan_range_m": 2200.0,
    },
    "patrol": {
        "arrival_radius_m": 1200.0,
        "route_sensor_margin_m": 150.0,
        "route_guidance_overshoot_m": 400.0,
    },
}


def test_resolve_patrol_boundary_inset_uses_radar_range_and_margin():
    lat_inset, lon_inset, meta = resolve_patrol_boundary_inset_m(MISSION_GEOMETRY)
    assert meta["range_m"] == 3000.0
    # Planning inset is sensor reach + margin (arrival/overshoot stay at flight layer).
    assert lon_inset == 3000.0 + 150.0
    assert lat_inset == lon_inset
    assert meta.get("planning_inset_excludes_arrival") is True


def test_patrol_route_bbox_caps_inset_so_pattern_stays_large():
    """10 km box must not collapse to a ~500 m corridor under sensor inset."""
    outer = search_area_to_bbox(SEARCH_AREA)
    route_bbox = patrol_route_bbox(SEARCH_AREA, mission_geometry=MISSION_GEOMETRY)
    lat_mid = (outer["min_lat"] + outer["max_lat"]) / 2.0
    lon_delta_m = (outer["max_lon"] - route_bbox["max_lon"]) * 111320.0 * max(
        math.cos(math.radians(lat_mid)),
        0.2,
    )
    # Cap = 20% of half-span (5 km) → 1 km max per side.
    assert lon_delta_m == pytest.approx(1000.0, rel=0.05)
    remaining_lon_m = (route_bbox["max_lon"] - route_bbox["min_lon"]) * 111320.0 * max(
        math.cos(math.radians(lat_mid)),
        0.2,
    )
    assert remaining_lon_m > 7000.0


def test_strip_sub_area_only_insets_outer_edges():
    outer = search_area_to_bbox(SEARCH_AREA)
    lat_span = outer["max_lat"] - outer["min_lat"]
    sub = {
        "min_lat": outer["min_lat"] + lat_span / 3.0,
        "max_lat": outer["max_lat"],
        "min_lon": outer["min_lon"],
        "max_lon": outer["max_lon"],
    }
    lat_inset, lon_inset, _ = resolve_patrol_boundary_inset_m(MISSION_GEOMETRY)
    inset = inset_bbox_by_meters(
        sub,
        lat_inset_m=lat_inset,
        lon_inset_m=lon_inset,
        outer_bbox=outer,
    )
    assert inset["min_lat"] == sub["min_lat"]
    assert inset["max_lat"] < sub["max_lat"]
    assert inset["min_lon"] < sub["max_lon"]


def test_sensor_sector_clamp_pulls_waypoint_inward():
    from clustercontrol.search_sensor_boundary import clamp_latlon_for_sensor_bbox, sensor_sector_inside_bbox

    bbox = search_area_to_bbox(SEARCH_AREA)
    lat = float(bbox["min_lat"]) + 0.01
    lon = (float(bbox["min_lon"]) + float(bbox["max_lon"])) / 2.0
    heading = 180.0
    assert not sensor_sector_inside_bbox(lat, lon, heading, 3000.0, 75.0, bbox)
    safe_lat, _ = clamp_latlon_for_sensor_bbox(lat, lon, heading, 3000.0, 75.0, bbox)
    assert safe_lat > lat
    assert sensor_sector_inside_bbox(safe_lat, lon, heading, 3000.0, 75.0, bbox)


def test_clamp_uses_boresight_not_track_heading():
    """Track toward north must not mask south-pointing radar at the boundary."""
    import math

    import numpy as np

    from clustercontrol.search_coverage import search_area_to_bbox
    from clustercontrol.search_sensor_boundary import (
        agent_sensor_clearance_m,
        agent_sensor_sector_outside_search_area,
        clamp_waypoint_neu_for_search,
        needs_search_sensor_boundary_brake,
        sensor_sector_inside_bbox,
    )

    bbox = search_area_to_bbox(SEARCH_AREA)
    lat = float(bbox["min_lat"]) + 0.01
    lon = (float(bbox["min_lon"]) + float(bbox["max_lon"])) / 2.0
    boresight = 180.0
    assert not sensor_sector_inside_bbox(lat, lon, boresight, 3000.0, 75.0, bbox)

    class _Agent:
        def __init__(self):
            self._search_sensor_boundary_hold = False

        def get_geodetic(self):
            return lon, lat, 6100.0

        def get_position(self):
            return np.array([0.0, 0.0, 6100.0], dtype=float)

        def get_rpy(self):
            return (0.0, 0.0, math.radians(boresight))

    class _Config:
        battle_field_center = [120.0, 60.05, 0.0]
        mission_geometry = MISSION_GEOMETRY

    class _Env:
        config = _Config()

    agent = _Agent()
    env = _Env()
    north_wp = np.array([8000.0, 0.0, 6100.0], dtype=float)
    clamped = clamp_waypoint_neu_for_search(env, agent, north_wp)
    assert agent._search_sensor_boundary_hold is True
    from envs.JSBSim.utils.utils import NEU2LLA

    hold_lon, hold_lat, _ = NEU2LLA(float(clamped[0]), float(clamped[1]), 6100.0, 120.0, 60.05, 0.0)
    assert hold_lat > lat
    assert agent_sensor_sector_outside_search_area(env, agent) is True
    assert needs_search_sensor_boundary_brake(env, agent) is True
    clearance = agent_sensor_clearance_m(env, agent)
    assert clearance is not None and clearance < MISSION_GEOMETRY["patrol"]["route_sensor_margin_m"]


def test_proactive_brake_before_sector_exits():
    import math

    from clustercontrol.search_coverage import search_area_to_bbox
    from clustercontrol.search_sensor_boundary import sensor_sector_clearance_m

    bbox = search_area_to_bbox(SEARCH_AREA)
    lat = (float(bbox["min_lat"]) + float(bbox["max_lat"])) / 2.0
    lon_scale_m = 111320.0 * max(math.cos(math.radians(lat)), 0.2)
    lon = float(bbox["max_lon"]) - (3000.0 + 100.0) / lon_scale_m
    clearance = sensor_sector_clearance_m(lat, lon, 90.0, 3000.0, 75.0, bbox)
    assert 0.0 < clearance < 150.0
