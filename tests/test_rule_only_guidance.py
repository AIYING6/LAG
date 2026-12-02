"""rule_only must follow MissionGuidance when a mission waypoint is assigned (F-03 §7)."""

from __future__ import annotations

import os
import sys

import numpy as np
import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.realpath(__file__))))

from envs.JSBSim.envs.env_base import BaseEnv


class _Combat:
    flight_mode = "rule_only"


class _SystemConfigs:
    def get_combat(self):
        return _Combat()


class _Guidance:
    def compute_guidance_action(self, agent):
        if getattr(agent, "mission_waypoint", None) is None:
            return None
        return np.array([0.2, 0.3, 0.1, 0.62], dtype=np.float32)


class _CommandCoordinator:
    def __init__(self):
        self._guidance = _Guidance()

    def blend_agent_action(self, agent, rl_action):
        return rl_action


class _Agent:
    uid = "A0200"
    is_alive = True
    mission_waypoint = np.array([1000.0, 500.0, 850.0], dtype=float)


@pytest.fixture
def env():
    instance = BaseEnv.__new__(BaseEnv)
    instance.system_configs = _SystemConfigs()
    instance._command_coordinator = _CommandCoordinator()
    instance.ego_ids = ["A0100", "A0200", "A0300"]
    instance._cluster_phase = "patrol"
    instance._cluster_coordinator = None
    return instance


def test_rule_only_uses_guidance_when_waypoint_set(env):
    agent = _Agent()
    neutral = np.array([0.0, 0.0, 0.0, 0.64], dtype=np.float32)
    action = env.blend_agent_action(agent, neutral)
    np.testing.assert_allclose(action, [0.2, 0.3, 0.1, 0.62], rtol=1e-5)


def test_rule_only_falls_back_without_waypoint(env):
    agent = _Agent()
    agent.mission_waypoint = None
    neutral = np.array([0.0, 0.0, 0.0, 0.64], dtype=np.float32)
    action = env.blend_agent_action(agent, neutral)
    np.testing.assert_allclose(action, neutral)
