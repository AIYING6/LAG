"""RTB guidance dispatch for mixed UAV fleet."""

import os
import sys

import numpy as np
import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.realpath(__file__))))

from envs.JSBSim.systems.command.tracking_modes import (
    agent_is_rotary_wing,
    compute_rtb_guidance,
)


class _StubAgent:
    def __init__(self, *, aircraft_type="fixed_wing", model="c172p", pos, yaw=0.0):
        self.aircraft_type = aircraft_type
        self.model = model
        self._pos = np.asarray(pos, dtype=float)
        self._yaw = yaw

    def get_position(self):
        return self._pos.copy()

    def get_rpy(self):
        return np.array([0.0, 0.0, self._yaw], dtype=float)

    def get_velocity(self):
        return np.array([30.0, 0.0, 0.0], dtype=float)


class _StubCombat:
    rtb_guidance_hold_radius_m = 1500.0
    rtb_guidance_decel_start_m = 4000.0
    rtb_guidance_heading_gain = 5.0
    rtb_guidance_altitude_gain = 1.0
    rtb_guidance_altitude_scale = 500.0
    rtb_guidance_throttle = 0.72
    rtb_rotary_guidance_heading_gain = 4.5
    rtb_rotary_guidance_throttle = 0.62


def test_agent_is_rotary_wing():
    assert agent_is_rotary_wing(_StubAgent(aircraft_type="rotary_wing", model="ah1s", pos=[0, 0, 100]))
    assert not agent_is_rotary_wing(_StubAgent(aircraft_type="fixed_wing", model="c172p", pos=[0, 0, 100]))


def test_rtb_guidance_hold_inside_arrival_zone():
    agent = _StubAgent(aircraft_type="fixed_wing", model="c172p", pos=[0, 0, 800])
    wp = np.array([100.0, 0.0, 800.0], dtype=float)
    action = compute_rtb_guidance(agent, wp, _StubCombat())
    assert action is not None
    assert float(action[3]) == pytest.approx(0.45)

    rotary = _StubAgent(aircraft_type="rotary_wing", model="ah1s", pos=[0, 0, 800])
    rotary_action = compute_rtb_guidance(rotary, wp, _StubCombat())
    assert rotary_action is not None
    assert float(rotary_action[3]) == pytest.approx(0.58)
