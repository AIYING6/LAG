"""Search patrol route mode generators."""

import numpy as np

from clustercontrol.search_coverage import patrol_route_bbox, search_area_to_bbox
from clustercontrol.search_patrol import (
    SEARCH_ROUTE_MODES,
    PatrolGuidance,
    generate_expanding_square_route,
    generate_lawnmower_route,
    generate_parallel_route,
    generate_search_route,
    normalize_search_route_mode,
)


class _Cfg:
    battle_field_center = [120.0, 60.05, 0.0]


class _Env:
    config = _Cfg()
    ego_ids = []
    agents = {}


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
    },
    "patrol": {
        "arrival_radius_m": 1200.0,
        "route_sensor_margin_m": 150.0,
    },
}


def test_normalize_search_route_mode_defaults_unknown():
    assert normalize_search_route_mode(None) == "lawnmower"
    assert normalize_search_route_mode("PARALLEL") == "parallel"
    assert normalize_search_route_mode("bogus") == "lawnmower"


def test_all_route_modes_produce_waypoints():
    env = _Env()
    for mode in SEARCH_ROUTE_MODES:
        route = generate_search_route(
            SEARCH_AREA,
            alt_m=2000.0,
            env=env,
            route_mode=mode,
            num_legs=8,
            strip_offset=0,
        )
        assert len(route) >= 8
        for wp in route:
            assert wp.shape == (3,)
            assert np.all(np.isfinite(wp))


def test_parallel_and_lawnmower_differ():
    env = _Env()
    parallel = generate_parallel_route(SEARCH_AREA, alt_m=2000.0, env=env, num_legs=6)
    lawnmower = generate_lawnmower_route(SEARCH_AREA, alt_m=2000.0, env=env, num_legs=6)
    assert len(parallel) == len(lawnmower)
    parallel_xy = np.asarray([wp[:2] for wp in parallel])
    lawnmower_xy = np.asarray([wp[:2] for wp in lawnmower])
    assert not np.allclose(parallel_xy, lawnmower_xy)


def test_compact_patrol_routes_do_not_skip_all_waypoints():
    patrol = PatrolGuidance()
    patrol._arrival_m = 1200.0
    patrol._routes = {
        "A0100": [
            np.array([0.0, 0.0, 800.0]),
            np.array([400.0, 0.0, 800.0]),
            np.array([400.0, 400.0, 800.0]),
        ]
    }
    patrol._tighten_arrival_radius_for_route_spacing()
    # 1.2 km capture radius previously consumed every 400 m leg at once.
    assert patrol._arrival_m == 100.0


def test_track_strike_search_rail_starts_from_departure_and_can_be_released():
    """Pre-detection track-strike must physically follow the selected route."""
    from types import SimpleNamespace

    class _Agent:
        uid = "A0100"

        def get_position(self):
            return np.array([0.0, 0.0, 800.0])

    agent = _Agent()
    patrol = PatrolGuidance()
    selected = [
        np.array([-300.0, -200.0, 800.0]),
        np.array([-300.0, 200.0, 800.0]),
    ]
    patrol._enable_track_strike_route_rail(agent, selected)
    assert agent._force_polyline_track is True
    assert agent._polyline_loop is False
    # The entry leg makes the selected first point, hence algorithm, visible
    # immediately rather than waiting for the F-16's turn-rate limiter.
    assert np.allclose(agent._polyline_route[0], [0.0, 0.0, 800.0])
    assert np.allclose(agent._polyline_route[1], selected[0])
    # Planned route once: no reverse round-trip, no loop-replay.
    assert np.allclose(agent._polyline_route[-1], selected[-1])
    assert len(agent._polyline_route) == 1 + len(selected)

    env = SimpleNamespace(ego_ids=["A0100"], agents={"A0100": agent})
    patrol.disable_track_strike_route_rail(env)
    assert agent._force_polyline_track is False
    assert agent._polyline_route is None
    assert agent._polyline_loop is False


def test_search_preset_enables_route_rail_on_patrol_apply():
    """Plain search must use the same rail so route_mode is visible in flight."""
    from types import SimpleNamespace

    from envs.JSBSim.systems.formation import FormationRole

    class _Agent:
        uid = "A0100"
        is_alive = True
        formation_id = None
        formation = None
        formation_role = FormationRole.LEADER
        assigned_task = None
        command_tracking_mode = None
        mission_waypoint = None
        _patrol_cruise_alt_m = 800.0

        def get_position(self):
            return np.array([0.0, 0.0, 800.0])

    agent = _Agent()
    route = [
        np.array([-400.0, -100.0, 800.0]),
        np.array([-400.0, 100.0, 800.0]),
        np.array([-200.0, 100.0, 800.0]),
    ]
    patrol = PatrolGuidance()
    patrol._routes = {"A0100": route}
    env = SimpleNamespace(
        ego_ids=["A0100"],
        agents={"A0100": agent},
        config=SimpleNamespace(cluster_preset="search"),
        _cluster_phase="patrol",
    )
    patrol.apply(env)
    assert agent._force_polyline_track is True
    assert agent._search_route_rail_active is True
    assert agent._polyline_route is not None
    assert np.allclose(agent._polyline_route[1], route[0])


def test_homogeneous_wingman_shares_leader_search_rail():
    from types import SimpleNamespace

    from envs.JSBSim.systems.formation import FormationRole

    class _Agent:
        def __init__(self, uid, role):
            self.uid = uid
            self.is_alive = True
            self.formation_id = "red_a"
            self.formation = None
            self.formation_role = role
            self.formation_leader = None
            self.assigned_task = None
            self.command_tracking_mode = None
            self.mission_waypoint = None
            self._patrol_cruise_alt_m = 800.0

        def get_position(self):
            return np.array([0.0, 0.0, 800.0])

    leader = _Agent("A0100", FormationRole.LEADER)
    wing = _Agent("A0200", FormationRole.WINGMAN)
    wing.formation_leader = leader

    class _Formation:
        def __init__(self, leader_agent, wing_agent):
            self.leader = leader_agent
            self.wingmen = [wing_agent]
            self.members = [leader_agent, wing_agent]
            self.formation_type = "wedge"
            self.spacing = 900.0

        def get_wingman_desired_world_position(self, agent):
            return np.array([50.0, -100.0, 800.0])

    formation = _Formation(leader, wing)
    leader.formation = formation
    wing.formation = formation

    route = [
        np.array([-400.0, -100.0, 800.0]),
        np.array([-400.0, 100.0, 800.0]),
    ]
    patrol = PatrolGuidance()
    patrol._routes = {"red_a": route, "A0100": route}
    env = SimpleNamespace(
        ego_ids=["A0200", "A0100"],  # wingman first — attach must wait for leader rail
        agents={"A0100": leader, "A0200": wing},
        config=SimpleNamespace(cluster_preset="search"),
        _cluster_phase="patrol",
    )
    patrol.apply(env)
    assert leader._search_route_rail_active is True
    assert wing._force_polyline_track is True
    assert wing._polyline_route is leader._polyline_route
    assert wing._polyline_s_leader is leader


def test_search_route_rail_rebuilds_when_route_mode_points_change():
    from types import SimpleNamespace

    class _Agent:
        uid = "A0100"

        def get_position(self):
            return np.array([0.0, 0.0, 800.0])

    agent = _Agent()
    patrol = PatrolGuidance()
    first = [np.array([-300.0, -200.0, 800.0]), np.array([-300.0, 200.0, 800.0])]
    second = [np.array([300.0, -200.0, 800.0]), np.array([300.0, 200.0, 800.0])]
    patrol._enable_track_strike_route_rail(agent, first)
    first_rail = agent._polyline_route
    patrol._enable_track_strike_route_rail(agent, second)
    assert agent._polyline_route is not first_rail
    assert np.allclose(agent._polyline_route[1], second[0])


def test_sensor_boundary_does_not_redirect_to_current_position():
    """Regression: geo mismatch must not replace route WP with center-pull of *current* pos."""
    from types import SimpleNamespace

    from clustercontrol.search_sensor_boundary import clamp_waypoint_neu_for_search

    class _Agent:
        uid = "A0100"
        is_alive = True
        model = "f16"

        def get_position(self):
            return np.array([0.0, 0.0, 800.0])

        def get_geodetic(self):
            # Aircraft at N60 while SEARCH_AREA is centered near Taiwan — clearance ~ -4e6 m.
            return (120.0, 60.05, 800.0)

        def get_rpy(self):
            return (0.0, 0.0, 0.0)

        def get_velocity(self):
            return np.array([80.0, 0.0, 0.0])

    # SEARCH_AREA from this module stays Taiwan-ish [121.55, 23.95] if that is the fixture;
    # force an explicit far box so clearance is absurdly negative.
    far_search = {
        "type": "rect",
        "center": [121.55, 23.95],
        "width_km": 10.0,
        "height_km": 10.0,
    }
    env = SimpleNamespace(
        config=SimpleNamespace(
            battle_field_center=[120.0, 60.05, 0.0],
            mission_geometry={
                "search_area": far_search,
                "coverage": {"azimuth_fov_deg": 75.0, "coverage_max_range_m": 3000.0},
                "patrol": {"route_sensor_margin_m": 150.0},
            },
        ),
        ego_ids=["A0100"],
        agents={},
        system_configs=SimpleNamespace(get_aircraft=lambda _uid: SimpleNamespace()),
    )
    agent = _Agent()
    env.agents["A0100"] = agent
    route_wp = np.array([5000.0, 0.0, 800.0])
    out = clamp_waypoint_neu_for_search(env, agent, route_wp)
    # Must pass through unchanged — never snap to a hold near the aircraft.
    assert np.allclose(out[:2], route_wp[:2], atol=1.0)
    assert getattr(agent, "_search_sensor_boundary_hold", True) is False


def test_expanding_square_rings_outward():
    env = _Env()
    route = generate_expanding_square_route(SEARCH_AREA, alt_m=2000.0, env=env, num_legs=8)
    assert len(route) >= 12
    dists = [float(np.linalg.norm(wp[:2])) for wp in route]
    assert max(dists) > min(dists)


def test_search_route_rail_survives_refresh_with_same_pattern():
    """Formation gap-split refresh must not yank progress back to leg 0."""
    from types import SimpleNamespace
    from unittest.mock import patch

    class _Agent:
        uid = "A0100"

        def get_position(self):
            return np.array([100.0, 50.0, 800.0])

    agent = _Agent()
    patrol = PatrolGuidance()
    route = [
        np.array([-400.0, -100.0, 800.0]),
        np.array([-400.0, 100.0, 800.0]),
        np.array([-200.0, 100.0, 800.0]),
    ]
    patrol._routes = {"A0100": route}
    patrol._enable_track_strike_route_rail(agent, route)
    agent._polyline_s = 250.0
    rail_before = agent._polyline_route

    env = SimpleNamespace(
        config=SimpleNamespace(
            battle_field_center=[120.0, 60.05, 0.0],
            mission_geometry={
                "search_area": SEARCH_AREA,
                "patrol": {"partition_mode": "full", "route_mode": "lawnmower"},
            },
        ),
        ego_ids=["A0100"],
        agents={"A0100": agent},
    )
    same_payload = {"A0100": [p.tolist() for p in route]}
    with patch("clustercontrol.search_patrol.build_patrol_routes_config", return_value=same_payload):
        patrol.refresh_routes(env)
    assert "A0100" in patrol._track_strike_rail_routes
    patrol._enable_track_strike_route_rail(agent, patrol._routes["A0100"])
    assert agent._polyline_route is rail_before
    assert agent._polyline_s == 250.0


def test_gap_mop_rail_overrides_search_rail():
    """漏位补扫 must release the search rail and fly to the gap center."""
    from types import SimpleNamespace

    from envs.JSBSim.systems.formation import FormationRole

    class _Agent:
        uid = "A0200"
        is_alive = True
        formation_id = "red_b"
        formation = None
        formation_role = FormationRole.LEADER
        assigned_task = None
        command_tracking_mode = None
        mission_waypoint = None
        _patrol_cruise_alt_m = 800.0

        def get_position(self):
            return np.array([0.0, 0.0, 800.0])

    agent = _Agent()
    patrol = PatrolGuidance()
    search_route = [
        np.array([-400.0, -100.0, 800.0]),
        np.array([-400.0, 100.0, 800.0]),
    ]
    patrol._enable_track_strike_route_rail(agent, search_route)
    assert agent._force_polyline_track is True
    assert agent._search_route_rail_active is True

    gap = np.array([2000.0, 1500.0, 800.0])
    patrol.set_gap_target("A0200", gap)
    env = SimpleNamespace(
        ego_ids=["A0200"],
        agents={"A0200": agent},
        config=SimpleNamespace(cluster_preset="search"),
        _cluster_phase="patrol",
    )
    patrol._routes = {"A0200": search_route}
    patrol.apply(env)
    assert agent._gap_mop_rail_active is True
    assert agent._search_route_rail_active is False
    assert agent._force_polyline_track is True
    # Entry + gap + local box (not a one-point touch-and-go).
    assert len(agent._polyline_route) >= 6
    assert np.allclose(agent._polyline_route[1][:2], gap[:2])
    assert "A0200" in patrol._gap_targets


def test_gap_mop_ignores_sensor_clamp_pullback():
    """Edge gaps must keep their true NEU — clamp would abort mop early."""
    from types import SimpleNamespace
    from unittest.mock import patch

    from envs.JSBSim.systems.formation import FormationRole

    class _Agent:
        uid = "A0300"
        is_alive = True
        formation_id = "red_b"
        formation = None
        formation_role = FormationRole.LEADER
        assigned_task = None
        command_tracking_mode = None
        mission_waypoint = None
        _patrol_cruise_alt_m = 800.0
        _search_sensor_boundary_hold = False

        def get_position(self):
            return np.array([100.0, 50.0, 800.0])

    agent = _Agent()
    patrol = PatrolGuidance()
    true_gap = np.array([5000.0, 4000.0, 800.0])
    clamped_near = np.array([180.0, 90.0, 800.0])  # ~100 m from aircraft
    patrol.set_gap_target("A0300", true_gap)
    env = SimpleNamespace(
        ego_ids=["A0300"],
        agents={"A0300": agent},
        config=SimpleNamespace(cluster_preset="search"),
        _cluster_phase="patrol",
    )
    patrol._routes = {"A0300": [np.array([0.0, 0.0, 800.0]), np.array([1.0, 0.0, 800.0])]}
    with patch(
        "clustercontrol.search_patrol.clamp_waypoint_neu_for_search",
        return_value=clamped_near,
    ):
        patrol.apply(env)
    assert agent._gap_mop_rail_active is True
    assert np.allclose(agent.mission_waypoint[:2], true_gap[:2])
    assert np.allclose(agent._polyline_route[1][:2], true_gap[:2])
    assert not np.allclose(agent._polyline_route[1][:2], clamped_near[:2])
    assert agent._search_sensor_boundary_hold is False
    # Near-aircraft proximity alone must not clear mop (still at start of rail).
    assert "A0300" in patrol._gap_targets


def test_gap_mop_resume_skips_entry_to_route_start():
    """After mop-up, do not yank the aircraft back to lawnmower WP0."""
    class _Agent:
        uid = "A0200"

        def get_position(self):
            return np.array([2000.0, 1500.0, 800.0])

    agent = _Agent()
    agent._resume_search_rail_no_entry = True
    patrol = PatrolGuidance()
    route = [
        np.array([-400.0, -100.0, 800.0]),
        np.array([-400.0, 100.0, 800.0]),
        np.array([400.0, 100.0, 800.0]),
    ]
    patrol._enable_track_strike_route_rail(agent, route)
    # No entry-from-current prepended — first point is the planned pattern.
    assert np.allclose(agent._polyline_route[0][:2], route[0][:2])
    assert getattr(agent, "_resume_search_rail_no_entry", False) is False


def test_wingman_rail_slots_are_unique_by_uid():
    """Two wingmen must not collapse onto the same formation offset."""
    from types import SimpleNamespace

    from envs.JSBSim.systems.formation import FormationRole
    from envs.JSBSim.systems.path_planning.avoidance.geometry import formation_slot_offset

    class _Agent:
        def __init__(self, uid, role):
            self.uid = uid
            self.formation_role = role
            self.formation = None
            self.formation_leader = None

        def get_position(self):
            return np.array([0.0, 0.0, 800.0])

    leader = _Agent("A0100", FormationRole.LEADER)
    wing_a = _Agent("A0200", FormationRole.WINGMAN)
    wing_b = _Agent("A0300", FormationRole.WINGMAN)
    wing_a.formation_leader = leader
    wing_b.formation_leader = leader

    class _Formation:
        def __init__(self):
            self.leader = leader
            # Deliberately odd order — slot index must not depend on this.
            self.members = [wing_b, leader, wing_a]
            self.wingmen = [wing_b, wing_a]
            self.formation_type = "wedge"
            self.spacing = 900.0

    formation = _Formation()
    leader.formation = formation
    wing_a.formation = formation
    wing_b.formation = formation

    patrol = PatrolGuidance()
    route = [np.array([-400.0, -100.0, 800.0]), np.array([-400.0, 100.0, 800.0])]
    patrol._enable_track_strike_route_rail(leader, route)
    assert patrol._attach_wingman_to_leader_rail(wing_a, leader, formation)
    assert patrol._attach_wingman_to_leader_rail(wing_b, leader, formation)
    rel_a = np.asarray(wing_a._polyline_formation_rel, dtype=float)
    rel_b = np.asarray(wing_b._polyline_formation_rel, dtype=float)
    assert not np.allclose(rel_a, rel_b)
    # A0200 sorts before A0300 → indices 1 and 2.
    assert np.allclose(rel_a, formation_slot_offset(1, "wedge", 900.0))
    assert np.allclose(rel_b, formation_slot_offset(2, "wedge", 900.0))


def test_patrol_route_bbox_is_inset_inside_search_area():
    outer = search_area_to_bbox(SEARCH_AREA)
    inset = patrol_route_bbox(SEARCH_AREA, mission_geometry=MISSION_GEOMETRY)
    assert inset["min_lat"] > outer["min_lat"]
    assert inset["max_lat"] < outer["max_lat"]
    assert inset["min_lon"] > outer["min_lon"]
    assert inset["max_lon"] < outer["max_lon"]
