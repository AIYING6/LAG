import os
import sys

import numpy as np
import pytest

sys.path.append(os.path.dirname(os.path.dirname(os.path.realpath(__file__))))

from envs.JSBSim.system_configs import CombatConfig, RadarConfig
from envs.JSBSim.systems.command.task_assignment import AssignedTask
from envs.JSBSim.systems.communication import (
    CommLinkMonitor,
    CommunicationCoordinator,
    MeshRouter,
    TeamDatalink,
)
from envs.JSBSim.systems.communication.link_policy import CommLinkPolicy
from envs.JSBSim.systems.communication.link_quality import LINK_DOWN, LINK_UP
from envs.JSBSim.systems.perception.sensors import RadarContact, SensorSystem


class _ConfigBundle:
    def __init__(self, combat: CombatConfig):
        self._combat = combat

    def get_combat(self):
        return self._combat


class _Agent:
    def __init__(self, uid, position, partners=None, color="Red"):
        self.uid = uid
        self.partners = partners or []
        self.color = color
        self.is_alive = True
        self._position = np.asarray(position, dtype=float)
        self._velocity = np.array([100.0, 0.0, 0.0], dtype=float)
        self.assigned_task = AssignedTask.FREE
        self.assigned_target = None
        self.assigned_target_id = None
        self.mission_waypoint = None
        self._comm_link_down_elapsed = 0.0

    def get_position(self):
        return self._position

    def get_velocity(self):
        return self._velocity


class _Ctx:
    def __init__(self, step_index=0):
        self.step_index = step_index
        self.info = {}


class _Env:
    time_interval = 0.2
    current_step = 0

    def __init__(self, agents):
        self.agents = {agent.uid: agent for agent in agents}


def _bundle(**combat_overrides) -> _ConfigBundle:
    combat = CombatConfig(
        enable_sensor_system=True,
        enable_communication=True,
        **combat_overrides,
    )
    return _ConfigBundle(combat)


class TestMeshRouter:

    def test_three_node_chain_multihop_reachability(self):
        owner_a = _Agent("A0100", (0.0, 0.0, 1000.0))
        owner_b = _Agent("A0200", (1500.0, 0.0, 1000.0))
        owner_c = _Agent("A0300", (3000.0, 0.0, 1000.0))
        owner_a.partners = [owner_b]
        owner_b.partners = [owner_a, owner_c]
        owner_c.partners = [owner_b]
        env = _Env([owner_a, owner_b, owner_c])
        monitor = CommLinkMonitor(max_range_m=2000.0)

        mesh = MeshRouter.compute_mesh(env, ["A0100", "A0200", "A0300"], monitor)
        assert "A0300" in mesh["A0100"]
        assert "A0100" in mesh["A0300"]

    def test_mesh_propagates_shared_tracks(self):
        owner_a = _Agent("A0100", (0.0, 0.0, 1000.0))
        owner_b = _Agent("A0200", (1500.0, 0.0, 1000.0))
        owner_c = _Agent("A0300", (3000.0, 0.0, 1000.0))
        owner_a.partners = [owner_b]
        owner_b.partners = [owner_a, owner_c]
        owner_c.partners = [owner_b]
        env = _Env([owner_a, owner_b, owner_c])

        sensor_a = SensorSystem(owner_a, RadarConfig(), radar_on=True)
        sensor_b = SensorSystem(owner_b, RadarConfig(), radar_on=True)
        sensor_c = SensorSystem(owner_c, RadarConfig(), radar_on=True)
        sensor_a._radar._contacts = {
            "E0100": RadarContact("E0100", "aircraft", 5000.0, 0.0, 0.0),
        }

        bundle = _bundle(comm_max_range_m=2000.0, enable_comm_mesh=True)
        coordinator = CommunicationCoordinator(bundle)
        coordinator.reset(env)
        network, _ = coordinator.update(
            env,
            _Ctx(step_index=1),
            {"A0100": sensor_a, "A0200": sensor_b, "A0300": sensor_c},
        )

        assert "A0300" in network["A0100"]["mesh_reachable"]
        assert "E0100" in sensor_c.get_shared_aircraft_uids()


class TestGroundStationLink:

    def test_ground_down_mesh_up_keeps_link_up(self):
        owner_a = _Agent("A0100", (0.0, 0.0, 1000.0))
        owner_b = _Agent("A0200", (500.0, 0.0, 1000.0))
        owner_a.partners = [owner_b]
        owner_b.partners = [owner_a]
        env = _Env([owner_a, owner_b])

        sensor_a = SensorSystem(owner_a, RadarConfig(), radar_on=True)
        sensor_b = SensorSystem(owner_b, RadarConfig(), radar_on=True)

        bundle = _bundle(
            comm_max_range_m=5000.0,
            enable_ground_station_link=True,
            ground_station_link_down=True,
            enable_comm_mesh=True,
        )
        coordinator = CommunicationCoordinator(bundle)
        coordinator.reset(env)
        network, _ = coordinator.update(
            env,
            _Ctx(),
            {"A0100": sensor_a, "A0200": sensor_b},
        )
        assert network["A0100"]["ground_link_state"] == LINK_DOWN
        assert network["A0100"]["link_state"] == LINK_UP

    def test_ground_down_isolated_node_link_down(self):
        owner_a = _Agent("A0100", (0.0, 0.0, 1000.0))
        owner_b = _Agent("A0200", (100000.0, 0.0, 1000.0))
        owner_a.partners = [owner_b]
        owner_b.partners = [owner_a]
        env = _Env([owner_a, owner_b])

        sensor_a = SensorSystem(owner_a, RadarConfig(), radar_on=True)
        sensor_b = SensorSystem(owner_b, RadarConfig(), radar_on=True)

        bundle = _bundle(
            comm_max_range_m=2000.0,
            enable_ground_station_link=True,
            ground_station_link_down=True,
            enable_comm_mesh=True,
        )
        coordinator = CommunicationCoordinator(bundle)
        coordinator.reset(env)
        network, _ = coordinator.update(
            env,
            _Ctx(),
            {"A0100": sensor_a, "A0200": sensor_b},
        )
        assert network["A0100"]["ground_link_state"] == LINK_DOWN
        assert network["A0100"]["link_state"] == LINK_DOWN


class TestLinkDownRtb:

    def test_sustained_link_down_triggers_rtb(self):
        owner_a = _Agent("A0100", (0.0, 0.0, 1000.0))
        owner_b = _Agent("A0200", (100000.0, 0.0, 1000.0))
        owner_a.partners = [owner_b]
        owner_b.partners = [owner_a]
        env = _Env([owner_a, owner_b])

        bundle = _bundle(comm_max_range_m=2000.0, comm_rtb_on_link_down_s=0.4)
        policy = CommLinkPolicy(bundle)
        ctx = _Ctx(step_index=2)
        ctx.info["comm_network"] = {
            "A0100": {"link_state": LINK_DOWN},
        }

        policy.apply(env, ctx)
        policy.apply(env, ctx)
        assert owner_a.assigned_task == AssignedTask.RTB
        assert owner_a.mission_waypoint is not None
        assert ctx.info["comm_events"][0]["type"] == "link_down_rtb"

    def test_coordinator_applies_rtb_after_threshold(self):
        owner_a = _Agent("A0100", (0.0, 0.0, 1000.0))
        owner_b = _Agent("A0200", (100000.0, 0.0, 1000.0))
        owner_a.partners = [owner_b]
        owner_b.partners = [owner_a]
        env = _Env([owner_a, owner_b])

        sensor_a = SensorSystem(owner_a, RadarConfig(), radar_on=True)
        sensor_b = SensorSystem(owner_b, RadarConfig(), radar_on=True)

        bundle = _bundle(
            comm_max_range_m=2000.0,
            comm_rtb_on_link_down_s=0.4,
            enable_comm_mesh=False,
        )
        coordinator = CommunicationCoordinator(bundle)
        coordinator.reset(env)

        ctx = _Ctx(step_index=1)
        network, _ = coordinator.update(env, ctx, {"A0100": sensor_a, "A0200": sensor_b})
        ctx.info["comm_network"] = network
        coordinator.apply_link_policy(env, ctx)
        assert owner_a.assigned_task == AssignedTask.FREE

        ctx.step_index = 2
        network, _ = coordinator.update(env, ctx, {"A0100": sensor_a, "A0200": sensor_b})
        ctx.info["comm_network"] = network
        coordinator.apply_link_policy(env, ctx)
        assert owner_a.assigned_task == AssignedTask.RTB
