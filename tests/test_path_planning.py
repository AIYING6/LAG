"""Unit and integration tests for mission path planning."""

import numpy as np
import pytest

from envs.JSBSim.systems.path_planning import (
    PathPlanner,
    PathPlannerMode,
    PathPlanningCoordinator,
    ThreatZone,
    Waypoint,
)
from envs.JSBSim.system_configs.combat_config import CombatConfig


class _Bundle:
    def __init__(self, combat: CombatConfig):
        self._combat = combat

    def get_combat(self) -> CombatConfig:
        return self._combat


class TestPathPlannerUnit:
    def test_direct_mode_single_waypoint(self):
        config = CombatConfig(enable_path_planning=True, path_planning_mode="direct")
        planner = PathPlanner(config)
        planner.mode = PathPlannerMode.DIRECT
        start = np.array([0.0, 0.0, 2000.0])
        goal = np.array([10000.0, 0.0, 2000.0])
        path = planner.plan(start, goal)
        assert path.is_valid
        assert len(path.waypoints) == 1
        assert np.allclose(path.waypoints[0].position, goal)

    def test_threat_avoidance_detours(self):
        config = CombatConfig(
            enable_path_planning=True,
            path_planning_mode="threat_avoidance",
            path_grid_resolution=1000.0,
            path_threat_margin=500.0,
        )
        planner = PathPlanner(config)
        planner.mode = PathPlannerMode.THREAT_AVOIDANCE
        planner.set_threat_zones([
            ThreatZone(center=np.array([5000.0, 0.0, 2000.0]), radius=2500.0, threat_level=1.0),
        ])
        start = np.array([0.0, 0.0, 2000.0])
        goal = np.array([10000.0, 0.0, 2000.0])
        path = planner.plan(start, goal)
        assert path.is_valid
        assert len(path.waypoints) >= 1
        for wp in path.waypoints:
            assert not planner._in_threat_zone(wp.position)

    def test_sync_waypoint_advances_within_radius(self):
        config = CombatConfig(enable_path_planning=True)
        planner = PathPlanner(config)
        planner.mode = PathPlannerMode.DIRECT
        goal_a = np.array([1000.0, 0.0, 2000.0])
        goal_b = np.array([2000.0, 0.0, 2000.0])
        planner.plan(np.zeros(3), goal_b)
        planner._current_path.waypoints.insert(
            0, Waypoint(position=goal_a, radius=800.0)
        )

        class DummyAgent:
            uid = "A0100"

            def get_position(self):
                return goal_a.copy()

        wp = planner.sync_waypoint(DummyAgent())
        assert wp is not None
        assert len(planner.current_path.waypoints) == 1

    def test_optimal_time_mode(self):
        config = CombatConfig(
            enable_path_planning=True,
            path_planning_mode="optimal_time",
            path_grid_resolution=1000.0,
        )
        planner = PathPlanner(config)
        planner.mode = PathPlannerMode.OPTIMAL_TIME
        start = np.array([0.0, 0.0, 2000.0])
        goal = np.array([10000.0, 0.0, 2000.0])
        path = planner.plan(start, goal, constraints={"max_speed": 300.0})
        assert path.is_valid
        assert len(path.waypoints) >= 1
        assert path.estimated_time > 0.0

    def test_optimal_fuel_mode(self):
        config = CombatConfig(
            enable_path_planning=True,
            path_planning_mode="optimal_fuel",
            path_grid_resolution=1000.0,
        )
        planner = PathPlanner(config)
        planner.mode = PathPlannerMode.OPTIMAL_FUEL
        start = np.array([0.0, 0.0, 1000.0])
        goal = np.array([10000.0, 0.0, 1000.0])
        path = planner.plan(
            start,
            goal,
            constraints={"cruise_speed": 220.0, "cruise_altitude": 8000.0},
        )
        assert path.is_valid
        assert len(path.waypoints) >= 1
        assert path.estimated_time > 0.0

    def test_mode_from_string_supports_new_algorithms(self):
        assert PathPlanner.mode_from_string("optimal_time") == PathPlannerMode.OPTIMAL_TIME
        assert PathPlanner.mode_from_string("optimal_fuel") == PathPlannerMode.OPTIMAL_FUEL


class TestPathPlanningCoordinatorUnit:
    def test_disabled_by_default(self):
        coord = PathPlanningCoordinator(_Bundle(CombatConfig()))
        assert not coord.enabled

    def test_patrol_route_parsing(self):
        coord = PathPlanningCoordinator(_Bundle(CombatConfig(enable_path_planning=True)))

        class DummyConfig:
            patrol_routes = {
                "A0100": [[0, 0, 2000], [5000, 0, 2000]],
            }
            formations = {}
            threat_zones = []

        class DummyEnv:
            config = DummyConfig()
            agents = {}

        routes = coord._load_patrol_routes(DummyEnv())
        assert "A0100" in routes
        assert len(routes["A0100"]) == 2
