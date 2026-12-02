"""Per-aircraft exact birth-pose RTB — park and stop when home."""

from __future__ import annotations

from types import SimpleNamespace

import numpy as np

from clustercontrol.mission_lifecycle import (
    agent_rtb_arrived,
    agent_rtb_home_reached,
    agent_rtb_parked,
    agent_rtb_sticky_capture,
    apply_rtb,
    mark_agent_rtb_home,
    mission_complete,
    rtb_progress,
)
from clustercontrol.overlay import default_search_overlay
from envs.JSBSim.systems.command.task_assignment import AssignedTask


def _make_env(dep: dict[str, np.ndarray], positions: dict[str, np.ndarray]):
    class Agent:
        def __init__(self, uid: str, pos: np.ndarray, vel=None, heading=0.0):
            self.uid = uid
            self.is_alive = True
            self.model = "f16"
            self._pos = np.asarray(pos, dtype=float)
            self._vel = np.asarray(vel if vel is not None else [120.0, 0.0, 0.0], dtype=float)
            self.departure_heading_rad = float(heading)
            self._yaw = float(heading)

        def get_position(self):
            return self._pos.copy()

        def get_velocity(self):
            return self._vel.copy()

        def get_rpy(self):
            return np.array([0.0, 0.0, self._yaw], dtype=float)

        def park_at_pose(self, position_neu, heading_rad: float) -> None:
            self._rtb_parked = True
            self._pos = np.asarray(position_neu, dtype=float).copy()
            self._vel = np.zeros(3, dtype=float)
            self._yaw = float(heading_rad)
            self.mission_waypoint = None

    return SimpleNamespace(
        ego_ids=list(dep.keys()),
        agents={uid: Agent(uid, positions[uid]) for uid in dep},
        config=SimpleNamespace(
            mission_lifecycle=default_search_overlay()["mission_lifecycle"],
        ),
    )


def test_mission_complete_staggered_per_aircraft_departure():
    """Each ego returns to its own departure point; arrivals need not coincide."""
    dep = {
        "A0100": np.array([0.0, 0.0, 900.0]),
        "A0200": np.array([500.0, 0.0, 900.0]),
        "A0300": np.array([-500.0, 0.0, 900.0]),
    }
    far = {uid: dep[uid] + np.array([8000.0, 0.0, 0.0]) for uid in dep}
    env = _make_env(dep, far)
    arrived: set[str] = set()

    assert not mission_complete(env, dep, arrived_uids=arrived)
    assert rtb_progress(env, dep, arrived_uids=arrived) == 0.0

    env.agents["A0100"]._pos = dep["A0100"].copy()
    env.agents["A0100"]._vel = np.array([0.0, 0.0, 0.0])
    assert agent_rtb_arrived(env, dep, env.agents["A0100"])
    arrived.add("A0100")

    assert not mission_complete(env, dep, arrived_uids=arrived)
    assert rtb_progress(env, dep, arrived_uids=arrived) == 1 / 3

    assert not agent_rtb_arrived(env, dep, env.agents["A0200"])

    env.agents["A0200"]._pos = dep["A0200"].copy()
    env.agents["A0200"]._vel = np.array([0.0, 0.0, 0.0])
    arrived.add("A0200")
    assert rtb_progress(env, dep, arrived_uids=arrived) == 2 / 3
    assert not mission_complete(env, dep, arrived_uids=arrived)

    env.agents["A0300"]._pos = dep["A0300"].copy()
    env.agents["A0300"]._vel = np.array([0.0, 0.0, 0.0])
    arrived.add("A0300")
    assert mission_complete(env, dep, arrived_uids=arrived)
    assert rtb_progress(env, dep, arrived_uids=arrived) == 1.0


def test_apply_rtb_parks_arrived_and_stops_navigation():
    """Arrived ego parks at exact birth pose and stops; others still RTB."""
    dep = {
        "A0100": np.array([0.0, 0.0, 900.0]),
        "A0200": np.array([500.0, 0.0, 900.0]),
    }

    class Agent:
        def __init__(self, uid: str, pos: np.ndarray):
            self.uid = uid
            self.is_alive = True
            self.model = "f16"
            self.assigned_task = None
            self.mission_waypoint = None
            self.command_tracking_mode = None
            self.departure_heading_rad = 0.5
            self._pos = np.asarray(pos, float)
            self._yaw = 0.5

        def get_position(self):
            return self._pos.copy()

        def get_rpy(self):
            return np.array([0.0, 0.0, self._yaw], dtype=float)

        def park_at_pose(self, position_neu, heading_rad: float) -> None:
            self._rtb_parked = True
            self._pos = np.asarray(position_neu, dtype=float).copy()
            self._yaw = float(heading_rad)
            self.mission_waypoint = None

    agents = {
        "A0100": Agent("A0100", dep["A0100"]),
        "A0200": Agent("A0200", dep["A0200"] + np.array([5000.0, 0.0, 0.0])),
    }
    mark_agent_rtb_home(agents["A0100"], dep)
    env = SimpleNamespace(
        ego_ids=list(dep.keys()),
        agents=agents,
        config=SimpleNamespace(mission_lifecycle=default_search_overlay()["mission_lifecycle"]),
    )
    apply_rtb(env, dep, arrived_uids={"A0100"})

    assert agent_rtb_home_reached(agents["A0100"])
    assert agent_rtb_parked(agents["A0100"])
    assert agents["A0100"].assigned_task is None
    assert agents["A0100"].mission_waypoint is None
    np.testing.assert_allclose(agents["A0100"]._pos, dep["A0100"])
    assert abs(agents["A0100"]._yaw - 0.5) < 1e-6
    assert agents["A0200"].assigned_task == AssignedTask.RTB
    assert agents["A0200"].mission_waypoint is not None


def test_sticky_capture_requires_close_approach():
    """Outside the tight capture gate must not latch; inside at low speed can."""
    dep = {"A0100": np.array([0.0, 0.0, 900.0])}
    env = _make_env(dep, {"A0100": dep["A0100"] + np.array([600.0, 0.0, 0.0])})
    agent = env.agents["A0100"]
    agent._vel = np.array([80.0, 0.0, 0.0])
    assert not agent_rtb_sticky_capture(env, dep, agent)

    agent._pos = dep["A0100"] + np.array([100.0, 0.0, 0.0])
    agent._vel = np.array([40.0, 0.0, 0.0])
    assert agent_rtb_sticky_capture(env, dep, agent)


def test_sticky_arrival_survives_flyaway():
    """Once recorded in arrived_uids, an ego counts even if it leaves the zone."""
    dep = {"A0100": np.array([0.0, 0.0, 900.0])}
    env = _make_env(dep, {"A0100": dep["A0100"].copy()})
    env.agents["A0100"]._vel = np.array([0.0, 0.0, 0.0])
    arrived = {"A0100"}

    env.agents["A0100"]._pos = dep["A0100"] + np.array([10000.0, 0.0, 0.0])
    env.agents["A0100"]._vel = np.array([150.0, 0.0, 0.0])
    assert not agent_rtb_arrived(env, dep, env.agents["A0100"])
    assert mission_complete(env, dep, arrived_uids=arrived)


def test_mark_home_snaps_exact_pose_and_heading():
    dep = {"A0100": np.array([10.0, -20.0, 850.0])}
    env = _make_env(dep, {"A0100": dep["A0100"] + np.array([200.0, 50.0, 30.0])})
    agent = env.agents["A0100"]
    agent.departure_heading_rad = 1.2
    mark_agent_rtb_home(agent, dep)
    assert agent_rtb_parked(agent)
    np.testing.assert_allclose(agent._pos, dep["A0100"])
    assert abs(agent._yaw - 1.2) < 1e-6
    np.testing.assert_allclose(agent._vel, np.zeros(3))
