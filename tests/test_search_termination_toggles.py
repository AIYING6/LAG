"""Search mission termination toggles (CAC-aligned)."""

from __future__ import annotations

import os
import sys
from types import SimpleNamespace

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.realpath(__file__))))

from envs.JSBSim.search_mission.task import SearchMissionTask
from envs.JSBSim.termination_conditions import LowAltitude, ExtremeState, Overload


def test_search_default_disables_low_altitude_crash():
    cfg = SimpleNamespace(
        use_low_altitude_termination=False,
        use_extreme_state_termination=False,
        use_overload_termination=False,
    )
    task = SearchMissionTask(cfg)  # type: ignore[arg-type]
    types = {type(c).__name__ for c in task.termination_conditions}
    assert "LowAltitude" not in types
    assert "ExtremeState" not in types
    assert "Overload" not in types


def test_search_can_enable_low_altitude():
    cfg = SimpleNamespace(
        use_low_altitude_termination=True,
        use_extreme_state_termination=True,
        use_overload_termination=True,
    )
    task = SearchMissionTask(cfg)  # type: ignore[arg-type]
    types = {type(c) for c in task.termination_conditions}
    assert LowAltitude in types
    assert ExtremeState in types
    assert Overload in types
