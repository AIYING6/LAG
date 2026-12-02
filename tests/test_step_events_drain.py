"""step_events must reach cluster snapshots even without effectiveness eval."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import MagicMock

from envs.JSBSim.envs.env_base import BaseEnv


def test_step_events_drained_without_effectiveness_tracker():
    env = object.__new__(BaseEnv)
    env._effectiveness_tracker = None
    bus = MagicMock()
    bus.drain.return_value = [
        {
            "type": "missile_hit",
            "step": 12,
            "missile_uid": "M0001",
            "parent_uid": "A0100",
            "target_uid": "B0100",
            "lon": 120.0,
            "lat": 60.0,
            "alt": 800.0,
        }
    ]
    env._scheduler = SimpleNamespace(event_bus=bus)
    info = env._apply_effectiveness_tracking(
        ctx=SimpleNamespace(step_index=12),
        dones={"A0100": (False, False)},
        info={},
    )
    assert "step_events" in info
    assert info["step_events"][0]["type"] == "missile_hit"
    bus.drain.assert_called_once()
