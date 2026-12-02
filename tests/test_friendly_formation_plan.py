"""Formation plan validation uses friendly coalition per mission preset."""

from __future__ import annotations

import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.realpath(__file__))))

from envs.JSBSim.systems.cluster_control.controller import ClusterMissionController
from envs.JSBSim.systems.cluster_control.mission_profiles import (
    friendly_coalition_for_preset,
    friendly_coalition_label,
)


def _aircraft_configs() -> dict:
    return {
        "A0100": {"color": "Red", "formation_role": "leader", "formation_id": "red_a"},
        "A0200": {"color": "Red", "formation_role": "wingman", "formation_id": "red_a"},
        "A0300": {"color": "Red", "formation_role": "wingman", "formation_id": "red_a"},
        "B0100": {"color": "Blue", "formation_role": "leader", "formation_id": "blue_main"},
        "B0200": {"color": "Blue", "formation_role": "wingman", "formation_id": "blue_main"},
    }


def _red_plan() -> list:
    return [
        {
            "formation_id": "red_a",
            "formation_type": "wedge",
            "leader_id": "A0100",
            "member_ids": ["A0100", "A0200", "A0300"],
            "spacing_m": 50.0,
        }
    ]


def _blue_plan() -> list:
    return [
        {
            "formation_id": "blue_main",
            "formation_type": "wedge",
            "leader_id": "B0100",
            "member_ids": ["B0100", "B0200"],
            "spacing_m": 50.0,
        }
    ]


def test_friendly_coalition_mapping():
    assert friendly_coalition_for_preset("search") == "red"
    assert friendly_coalition_for_preset("track_strike") == "red"
    assert friendly_coalition_for_preset("cluster_avoidance") == "red"
    assert friendly_coalition_label("search") == "红方"
    assert friendly_coalition_label("cluster_avoidance") == "红方"


def test_search_accepts_red_formation_plan():
    plan = ClusterMissionController._normalize_formations_plan(
        _red_plan(),
        _aircraft_configs(),
        "wedge",
        "search",
    )
    assert {uid for group in plan for uid in group["member_ids"]} == {"A0100", "A0200", "A0300"}


def test_search_rejects_blue_only_formation_plan():
    with pytest.raises(ValueError, match="红方"):
        ClusterMissionController._normalize_formations_plan(
            _blue_plan(),
            _aircraft_configs(),
            "wedge",
            "search",
        )


def test_avoidance_accepts_red_formation_plan():
    plan = ClusterMissionController._normalize_formations_plan(
        _red_plan(),
        _aircraft_configs(),
        "wedge",
        "cluster_avoidance",
    )
    assert {uid for group in plan for uid in group["member_ids"]} == {"A0100", "A0200", "A0300"}


def test_avoidance_rejects_blue_only_formation_plan():
    with pytest.raises(ValueError, match="红方"):
        ClusterMissionController._normalize_formations_plan(
            _blue_plan(),
            _aircraft_configs(),
            "wedge",
            "cluster_avoidance",
        )


def test_create_task_uses_red_command_scope_for_avoidance():
    controller = ClusterMissionController()
    result = controller.create_task(
        formation_type="wedge",
        operational_bbox={"min_lat": 60.0, "min_lon": 120.0, "max_lat": 60.1, "max_lon": 120.1},
        patrol_waypoints=[{"lat": 60.05, "lon": 120.05}, {"lat": 60.06, "lon": 120.06}],
        aircraft_configs=_aircraft_configs(),
        preset_mission_type="cluster_avoidance",
        formations_plan=_red_plan(),
        threat_zones=[{"id": "tz1", "lat": 60.03, "lon": 120.03, "radius": 1000.0, "threat_level": 0.8}],
    )
    task = controller.get_task(result["task_id"])
    assert task.command_scope == "red_only"
    assert task.sub_formations[0].sub_id == "red_a"


def test_create_task_uses_red_command_scope_for_track_strike():
    controller = ClusterMissionController()
    result = controller.create_task(
        formation_type="wedge",
        operational_bbox={"min_lat": 60.0, "min_lon": 120.0, "max_lat": 60.1, "max_lon": 120.1},
        patrol_waypoints=[{"lat": 60.05, "lon": 120.05}],
        aircraft_configs=_aircraft_configs(),
        preset_mission_type="track_strike",
        formations_plan=_red_plan(),
    )
    task = controller.get_task(result["task_id"])
    assert task.command_scope == "red_only"
