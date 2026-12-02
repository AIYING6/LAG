"""Tests for strip partition and FOV row spacing."""

from __future__ import annotations

import pytest

from clustercontrol.patrol_geometry import compute_swath_width_km
from clustercontrol.region_partition import assign_agents_to_strips, partition_search_strips
from clustercontrol.search_patrol import build_patrol_routes_config, normalize_partition_mode
from envs.JSBSim.systems.formation import FormationRole


SEARCH_AREA = {
    "type": "rect",
    "center": [120.0, 60.05],
    "width_km": 10.0,
    "height_km": 10.0,
}


def test_compute_swath_width_km_from_fov():
    spacing = compute_swath_width_km(3000.0, 75.0, overlap_ratio=0.1)
    assert 3.0 < spacing < 4.5


def test_partition_search_strips_count():
    strips = partition_search_strips(SEARCH_AREA, 3, axis="lat")
    assert len(strips) == 3
    heights = [float(s["height_km"]) for s in strips]
    assert all(h > 2.5 for h in heights)
    assert sum(heights) == pytest.approx(10.0, rel=0.05)


def test_assign_agents_to_strips_by_sorted_id():
    class Agent:
        def __init__(self, lat):
            self._lat = lat

        def get_geodetic(self):
            return 120.0, self._lat, 900.0

    env = type("Env", (), {"agents": {"A1": Agent(60.09), "A2": Agent(60.01), "A3": Agent(60.05)}})()
    strips = partition_search_strips(SEARCH_AREA, 3, axis="lat")
    assigned = assign_agents_to_strips(env, ["A1", "A2", "A3"], strips, axis="lat")
    assert len(assigned) == 3
    # Stable index order: A1 -> strip 0 (south), A2 -> strip 1, A3 -> strip 2 (north)
    assert assigned["A1"]["center"][1] < assigned["A2"]["center"][1] < assigned["A3"]["center"][1]


def test_build_patrol_routes_strip_mode_differs_per_agent():
    class Agent:
        def __init__(self, uid, lat):
            self.uid = uid
            self.color = "Red"
            self.formation_id = None
            self.formation = None
            self.formation_role = FormationRole.FREE
            self._lat = lat

        def get_geodetic(self):
            return 120.0, self._lat, 900.0

        def get_position(self):
            return [0.0, 0.0, 900.0]

        @property
        def is_alive(self):
            return True

    mg = {
        "search_area": dict(SEARCH_AREA),
        "coverage": {"azimuth_fov_deg": 75.0, "coverage_max_range_m": 3000.0},
        "patrol": {
            "partition_mode": "strip",
            "strip_axis": "lat",
            "route_mode": "lawnmower",
            "row_overlap_ratio": 0.12,
        },
    }
    env = type(
        "Env",
        (),
        {
            "ego_ids": ["A0100", "A0200", "A0300"],
            "agents": {
                "A0100": Agent("A0100", 60.01),
                "A0200": Agent("A0200", 60.05),
                "A0300": Agent("A0300", 60.09),
            },
            "config": type(
                "Cfg",
                (),
                {
                    "battle_field_center": [120.0, 60.05, 0.0],
                    "formations": {},
                },
            )(),
        },
    )()
    routes = build_patrol_routes_config(env, mg)
    assert routes["A0100"] != routes["A0200"]
    assert routes["A0200"] != routes["A0300"]
    orch = env.config.search_patrol_orchestration
    assert orch["partition_mode"] == "strip"
    assert orch["row_spacing_km"] > 0
    assert "A0100" in orch["patrol_routes_latlon"]


def test_normalize_partition_mode_defaults_full():
    assert normalize_partition_mode(None) == "full"
    assert normalize_partition_mode("offset") == "offset"
    assert normalize_partition_mode("strip") == "strip"
    assert normalize_partition_mode("bogus") == "full"


def test_build_patrol_routes_full_mode_covers_whole_search_area():
    """Full mode plans the algorithm on the entire box, not a thin strip."""

    class Agent:
        def __init__(self, uid, lat):
            self.uid = uid
            self.color = "Red"
            self.formation_id = "red_a"
            self.formation_role = FormationRole.LEADER if uid == "A0100" else FormationRole.WINGMAN
            self._lat = lat

        def get_geodetic(self):
            return 120.0, self._lat, 900.0

        def get_position(self):
            return [0.0, 0.0, 900.0]

        @property
        def is_alive(self):
            return True

    mg = {
        "search_area": dict(SEARCH_AREA),
        "coverage": {"azimuth_fov_deg": 75.0, "coverage_max_range_m": 3000.0},
        "patrol": {
            "partition_mode": "full",
            "route_mode": "lawnmower",
            "num_legs": 8,
        },
    }
    env = type(
        "Env",
        (),
        {
            "ego_ids": ["A0100", "A0200", "A0300"],
            "agents": {
                "A0100": Agent("A0100", 60.01),
                "A0200": Agent("A0200", 60.05),
                "A0300": Agent("A0300", 60.09),
            },
            "config": type(
                "Cfg",
                (),
                {
                    "battle_field_center": [120.0, 60.05, 0.0],
                    "formations": {
                        "red_a": {"leader": "A0100", "wingmen": ["A0200", "A0300"]},
                    },
                },
            )(),
        },
    )()
    routes = build_patrol_routes_config(env, mg)
    assert "A0100" in routes
    assert routes["A0200"] == routes["A0100"]  # same full-area pattern published for coverage
    orch = env.config.search_patrol_orchestration
    assert orch["partition_mode"] == "full"
    parts = env.config.search_agent_partitions
    assert parts["mode"] == "full"
    assert parts["agents"]["A0100"]["search_area"]["width_km"] == pytest.approx(10.0)
    assert parts["agents"]["A0100"]["search_area"]["height_km"] == pytest.approx(10.0)
    assert int(parts["agents"]["A0100"]["num_legs"]) >= 4

    # Planned on the whole box: pattern span is kilometres, not a thin local zig-zag.
    route = routes["A0100"]
    north = [float(p[0]) for p in route]
    east = [float(p[1]) for p in route]
    span_m = max(max(north) - min(north), max(east) - min(east))
    assert span_m > 6000.0


def test_full_area_route_modes_are_visibly_distinct():
    """Lawnmower / parallel / expanding-square must differ on the full box."""
    import numpy as np

    from clustercontrol.search_patrol import generate_search_route

    class _Cfg:
        battle_field_center = [120.0, 60.05, 0.0]

    class _Env:
        config = _Cfg()
        ego_ids = []
        agents = {}

    env = _Env()
    mg = {
        "search_area": dict(SEARCH_AREA),
        "coverage": {"azimuth_fov_deg": 75.0, "coverage_max_range_m": 3000.0},
        "patrol": {"arrival_radius_m": 1200.0, "route_sensor_margin_m": 150.0},
    }
    paths = {}
    for mode in ("lawnmower", "parallel", "expanding_square"):
        route = generate_search_route(
            SEARCH_AREA,
            alt_m=900.0,
            env=env,
            route_mode=mode,
            num_legs=8,
            mission_geometry=mg,
            outer_search_area=SEARCH_AREA,
        )
        xy = np.asarray([wp[:2] for wp in route], dtype=float)
        paths[mode] = xy
        span = float(max(xy[:, 0].max() - xy[:, 0].min(), xy[:, 1].max() - xy[:, 1].min()))
        assert span > 6000.0, f"{mode} span {span:.0f}m too small"
    assert not np.allclose(paths["lawnmower"], paths["parallel"])
    assert not np.allclose(paths["lawnmower"], paths["expanding_square"])
    assert not np.allclose(paths["parallel"], paths["expanding_square"])
