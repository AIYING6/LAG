import os
import sys

import numpy as np
import pytest

sys.path.append(os.path.dirname(os.path.dirname(os.path.realpath(__file__))))

from envs.JSBSim.system_configs import CombatConfig
from envs.JSBSim.systems.communication.coordinator import (
    COMM_NETWORK_SCHEMA_VERSION,
    CommunicationCoordinator,
)
from envs.JSBSim.systems.communication.link_quality import CommLinkMonitor, LINK_DOWN, LINK_UP


class _ConfigBundle:
    def __init__(self, combat: CombatConfig):
        self._combat = combat

    def get_combat(self):
        return self._combat


class _Agent:
    def __init__(self, uid, position, partners=None):
        self.uid = uid
        self.partners = partners or []
        self._position = np.asarray(position, dtype=float)

    def get_position(self):
        return self._position


class _Ctx:
    step_index = 0


class _Env:
    time_interval = 0.2

    def __init__(self, agents):
        self.agents = {agent.uid: agent for agent in agents}


def _bundle(**combat_overrides) -> _ConfigBundle:
    combat = CombatConfig(enable_sensor_system=True, enable_communication=True, **combat_overrides)
    return _ConfigBundle(combat)


class TestCommunicationCoordinator:

    def test_reset_applies_comm_max_range(self):
        bundle = _bundle(comm_max_range_m=2000.0)
        coordinator = CommunicationCoordinator(bundle)
        coordinator.reset(_Env([]))
        assert coordinator.max_range_m == 2000.0
        assert coordinator.get_link_monitor().max_range_m == 2000.0
        assert coordinator.get_datalink().max_range_m == 2000.0

    def test_link_up_within_2km(self):
        owner_a = _Agent("A0100", (0.0, 0.0, 1000.0))
        owner_b = _Agent("B0100", (1500.0, 0.0, 1000.0), partners=[owner_a])
        owner_a.partners = [owner_b]
        monitor = CommLinkMonitor(max_range_m=2000.0)
        link = monitor.evaluate_pair(owner_a, owner_b)
        assert link.link_state == LINK_UP
        assert link.distance_m == pytest.approx(1500.0)

    def test_link_down_beyond_2km(self):
        owner_a = _Agent("A0100", (0.0, 0.0, 1000.0))
        owner_b = _Agent("B0100", (2500.0, 0.0, 1000.0), partners=[owner_a])
        owner_a.partners = [owner_b]
        monitor = CommLinkMonitor(max_range_m=2000.0)
        link = monitor.evaluate_pair(owner_a, owner_b)
        assert link.link_state == LINK_DOWN

    def test_update_network_snapshot_has_schema_version(self):
        owner_a = _Agent("A0100", (0.0, 0.0, 1000.0))
        owner_b = _Agent("A0200", (500.0, 0.0, 1000.0), partners=[owner_a])
        owner_a.partners = [owner_b]
        env = _Env([owner_a, owner_b])
        bundle = _bundle(comm_max_range_m=2000.0)
        coordinator = CommunicationCoordinator(bundle)
        coordinator.reset(env)
        network, _messages = coordinator.update(env, _Ctx(), {})
        assert network == {}

        from envs.JSBSim.systems.perception.sensors import SensorSystem
        from envs.JSBSim.system_configs import RadarConfig

        sensor_a = SensorSystem(owner_a, RadarConfig(), radar_on=True)
        sensor_b = SensorSystem(owner_b, RadarConfig(), radar_on=True)
        network, messages = coordinator.update(env, _Ctx(), {"A0100": sensor_a, "A0200": sensor_b})
        assert network["A0100"]["schema_version"] == COMM_NETWORK_SCHEMA_VERSION
        assert network["A0100"]["link_state"] in (LINK_UP, "degraded", LINK_DOWN)
        assert "latency_ms" in network["A0100"]
        assert "latency_mode" in network["A0100"]
        assert messages["A0100"]


class TestCommAcceptanceEnv:

    def test_3v3_comm_acceptance_reset_step(self):
        try:
            import torch  # noqa: F401
        except (ImportError, OSError):
            pytest.skip("torch unavailable in this environment")

        from envs.JSBSim.envs.multiplecombat_env import MultipleCombatEnv

        env = MultipleCombatEnv("3v3/NoWeapon/CommAcceptance")
        env.seed(0)
        try:
            env.reset()
            combat = env.system_configs.get_combat()
            assert float(getattr(combat, "comm_max_range_m", 0.0)) == 2000.0

            actions = np.array([env.action_space.sample() for _ in range(env.num_agents)])
            _, _, _, _, info = env.step(actions)
            assert "comm_network" in info
            sample = next(iter(info["comm_network"].values()))
            assert sample.get("schema_version") == COMM_NETWORK_SCHEMA_VERSION
        finally:
            env.close()
