"""Tests for search enemy maneuver and per-agent enemy_control."""

from __future__ import annotations

import os
import sys
from types import SimpleNamespace

import numpy as np
import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.realpath(__file__))))

from envs.JSBSim.search_mission.blue_actuator import SearchManeuverAgent
from envs.JSBSim.search_mission.task import SearchMissionTask


class _StubSim:
    def __init__(self, *, rotary: bool = False):
        self.aircraft_type = "rotary_wing" if rotary else "fixed_wing"
        self.model = "ah1s" if rotary else "c172p"
        self._heading = 0.0
        self._alt = 900.0
        self._speed = 40.0

    def get_property_value(self, prop):
        from envs.JSBSim.core.catalog import Catalog as c

        if prop == c.attitude_heading_true_rad:
            return self._heading
        if prop == c.position_h_sl_m:
            return self._alt
        if prop == c.velocities_u_mps:
            return self._speed
        raise KeyError(prop)

    def get_rpy(self):
        return (0.0, 0.0, self._heading)

    def get_velocity(self):
        return (self._speed, 0.0, 0.0)


def test_search_maneuver_agent_returns_finite_action():
    agent = SearchManeuverAgent(rotary=False)
    act = agent.get_action(_StubSim())
    assert act.shape == (4,)
    assert np.all(np.isfinite(act))


class _StubSimF16(_StubSim):
    def __init__(self):
        super().__init__()
        self.model = "f16"
        self._alt = 6100.0
        self._speed = 243.0
        self._patrol_cruise_alt_m = 6100.0
        self.mission_waypoint = np.array([5000.0, 0.0, 6100.0], dtype=float)

    def get_position(self):
        return np.array([0.0, 0.0, self._alt], dtype=float)


def test_search_maneuver_f16_holds_jet_cruise():
    agent = SearchManeuverAgent(rotary=False)
    sim = _StubSimF16()
    act = agent.get_action(sim)
    assert agent._jet_mode is True
    assert agent.target_velocity_mps >= 120.0
    assert act.shape == (4,)
    assert np.all(np.isfinite(act))


def test_search_mission_task_uses_search_maneuver_for_blue():
    config = SimpleNamespace(
        task="cluster_search",
        enemy_behavior="maneuver",
        aircraft_configs={
            "B0100": {"enemy_control": "maneuver", "model": "c172p", "aircraft_type": "fixed_wing"},
        },
        use_baseline=False,
        use_situation_obs=False,
        use_formation_obs=False,
        use_command_obs=False,
        enable_formation_keeping_reward=False,
    )
    task = SearchMissionTask(config)
    ctrl = task._create_enemy_agent("maneuver", env=None, agent_id="B0100")
    assert isinstance(ctrl, SearchManeuverAgent)


def test_per_agent_enemy_control_overrides_global():
    config = SimpleNamespace(
        enemy_behavior="none",
        aircraft_configs={"B0100": {"enemy_control": "maneuver"}},
    )
    task = SearchMissionTask(config)
    env = SimpleNamespace(enm_ids=["B0100"])
    assert task._agent_enemy_behavior_enabled(env, "B0100") is True
    assert task._enemy_control_for_agent(env, "B0100") == "maneuver"
