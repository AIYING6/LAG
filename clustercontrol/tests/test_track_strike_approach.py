"""Unit tests for track-strike approach polylines."""

from __future__ import annotations

import numpy as np

from clustercontrol.track_strike_mission.approach import (
    build_direct_approach_path,
    carrot_along_path,
    should_replan_approach,
)


def test_build_direct_approach_path_includes_ends():
    path = build_direct_approach_path(
        np.array([0.0, 0.0, 800.0]),
        np.array([10000.0, 0.0, 800.0]),
        num_waypoints=5,
    )
    assert len(path) == 5
    assert float(path[0][0]) == 0.0
    assert float(path[-1][0]) == 10000.0


def test_carrot_advances_near_waypoint():
    path = build_direct_approach_path(
        np.array([0.0, 0.0, 800.0]),
        np.array([4000.0, 0.0, 800.0]),
        num_waypoints=5,
    )
    wp, idx = carrot_along_path(path, np.array([50.0, 0.0, 800.0]), index=0, arrival_radius_m=100.0)
    assert idx >= 1
    assert wp is not None


def test_should_replan_when_goal_moves():
    path = build_direct_approach_path(
        np.array([0.0, 0.0, 800.0]),
        np.array([8000.0, 0.0, 800.0]),
        num_waypoints=4,
    )
    assert should_replan_approach(path, np.array([8000.0, 0.0, 800.0]), move_threshold_m=1500.0) is False
    assert should_replan_approach(path, np.array([11000.0, 0.0, 800.0]), move_threshold_m=1500.0) is True
