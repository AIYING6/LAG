"""P6 BaselineRedBackend — optional, not F-03 acceptance."""

from __future__ import annotations

import os
import sys
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import numpy as np
import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.realpath(__file__))))

from envs.JSBSim.search_mission.baseline_red_backend import BaselineRedBackend, _high_level_from_waypoint
from envs.JSBSim.search_mission.red_actuator import GuidanceRedBackend, RedActuator


class _StubSim:
    def __init__(self, *, rotary: bool = False, uid: str = "A0100"):
        self.uid = uid
        self.aircraft_type = "rotary_wing" if rotary else "fixed_wing"
        self.model = "ah1s" if rotary else "c172p"
        self.is_alive = True
        self.mission_waypoint = np.array([5000.0, 0.0, 900.0], dtype=float)
        self._pos = np.array([0.0, 0.0, 850.0], dtype=float)
        self._heading = 0.0
        self._speed = 40.0

    def get_position(self):
        return self._pos.copy()

    def get_property_value(self, prop):
        from envs.JSBSim.core.catalog import Catalog as c

        if prop == c.attitude_heading_true_rad:
            return self._heading
        if prop == c.position_h_sl_m:
            return self._pos[2]
        if prop == c.velocities_u_mps:
            return self._speed
        raise KeyError(prop)


def test_red_actuator_default_backend_is_guidance():
    env = SimpleNamespace(config=SimpleNamespace(red_actuator_backend="guidance"))
    act = RedActuator(env)  # type: ignore[arg-type]
    assert isinstance(act._backend, GuidanceRedBackend)


def test_baseline_backend_falls_back_without_model():
    env = SimpleNamespace(
        config=SimpleNamespace(red_actuator_backend="baseline"),
        _cluster_phase="patrol",
        ego_ids=["A0100"],
    )
    with patch(
        "envs.JSBSim.model.baseline_loader.load_baseline_actor",
        side_effect=FileNotFoundError("missing"),
    ):
        backend = BaselineRedBackend(env)  # type: ignore[arg-type]
    assert backend.available is False
    agent = _StubSim()
    with patch.object(GuidanceRedBackend, "compute", return_value=np.zeros(4, dtype=np.float32)) as mock_guidance:
        out = backend.compute(env, agent)  # type: ignore[arg-type]
        mock_guidance.assert_called_once()
    assert out.shape == (4,)


def test_baseline_backend_delegates_rotary_to_guidance():
    env = SimpleNamespace(
        config=SimpleNamespace(red_actuator_backend="baseline"),
        _cluster_phase="patrol",
        ego_ids=["A0200"],
        agents={"A0200": _StubSim(rotary=True, uid="A0200")},
    )
    with patch(
        "envs.JSBSim.model.baseline_loader.load_baseline_actor",
        side_effect=FileNotFoundError("missing"),
    ):
        backend = BaselineRedBackend(env)  # type: ignore[arg-type]
    with patch.object(BaselineRedBackend, "_baseline_action") as mock_bl:
        with patch.object(GuidanceRedBackend, "compute", return_value=np.zeros(4, dtype=np.float32)):
            backend.compute(env, env.agents["A0200"])  # type: ignore[arg-type]
        mock_bl.assert_not_called()


def test_high_level_from_waypoint_uses_patrol_cruise_alt():
    env = SimpleNamespace()
    agent = _StubSim()
    agent._patrol_cruise_alt_m = 900.0
    agent._pos[2] = 850.0
    agent.mission_waypoint = np.array([5000.0, 0.0, 500.0], dtype=float)
    hl = _high_level_from_waypoint(env, agent)  # type: ignore[arg-type]
    assert hl[0] > 0
    assert hl[0] == pytest.approx(0.01, abs=0.002)


def test_high_level_from_waypoint_produces_finite_commands():
    env = SimpleNamespace()
    agent = _StubSim()
    hl = _high_level_from_waypoint(env, agent)  # type: ignore[arg-type]
    assert len(hl) == 3
    assert all(np.isfinite(v) for v in hl)
    assert hl[0] > 0


def test_baseline_action_uses_policy_when_available():
    env = SimpleNamespace(
        config=SimpleNamespace(),
        task=SimpleNamespace(get_obs=lambda _e, _uid: np.zeros(20, dtype=np.float32)),
        _cluster_phase="patrol",
    )
    agent = _StubSim()
    backend = BaselineRedBackend(env)  # type: ignore[arg-type]
    mock_policy = MagicMock()
    import torch

    mock_policy.return_value = (
        torch.tensor([[20.0, 20.0, 20.0, 10.0]]),
        torch.zeros(1, 1, 128),
    )
    backend._policy = mock_policy
    backend._rnn_states.clear()
    out = backend._baseline_action(env, agent)  # type: ignore[arg-type]
    assert out.shape == (4,)
    assert np.all(np.isfinite(out))
    mock_policy.assert_called_once()
