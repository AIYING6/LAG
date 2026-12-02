"""Search override unit tests."""

from types import SimpleNamespace

from clustercontrol.coordinator import ClusterCoordinator
from clustercontrol.search_override import (
    _patrol_guidance,
    _reset_patrol,
    _search_tracker,
    apply_override,
)


class _Cfg:
    mission_geometry = {}
    patrol_routes = {}


class _Tracker:
    def reset(self, env):
        self.reset_called = True


class _Patrol:
    def reset(self, env):
        self.reset_called = True


class _Coord:
    def __init__(self):
        self._search_tracker = _Tracker()
        self._patrol = _Patrol()
        self._phase = None
        self._phases_seen = set()


class _Env:
    config = _Cfg()
    agents = {}


def test_set_search_area_updates_geometry():
    env = _Env()
    env._cluster_coordinator = _Coord()
    result = apply_override(
        env,
        "set_search_area",
        {"center": [120.1, 60.06], "width_km": 30.0, "height_km": 30.0},
    )
    assert result["ok"] is True
    assert env.config.mission_geometry["search_area"]["center"] == [120.1, 60.06]


def test_set_route_mode_updates_patrol_config():
    env = _Env()
    env._cluster_coordinator = _Coord()
    env.config.mission_geometry = {
        "search_area": {"type": "rect", "center": [120.0, 60.05], "width_km": 10.0, "height_km": 10.0},
        "patrol": {"route_mode": "lawnmower", "num_legs": 8},
    }
    result = apply_override(env, "set_route_mode", {"route_mode": "parallel"})
    assert result["ok"] is True
    assert result["route_mode"] == "parallel"
    assert env.config.mission_geometry["patrol"]["route_mode"] == "parallel"


def test_patrol_resolves_from_search_orchestrator():
    coord = ClusterCoordinator()
    assert getattr(coord, "_patrol", None) is None
    patrol = _patrol_guidance(coord)
    assert patrol is coord._search._patrol
    tracker = _search_tracker(coord)
    assert tracker is coord._search._search_tracker

    env = SimpleNamespace(config=_Cfg(), agents={})
    _reset_patrol(coord, env)  # must not raise
