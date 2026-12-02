import json
import os
import socket
import sys

import numpy as np
import pytest

sys.path.append(os.path.dirname(os.path.dirname(os.path.realpath(__file__))))

from envs.JSBSim.system_configs import CombatConfig
from envs.JSBSim.systems.communication import (
    COMM_MESSAGE_TYPE_COUNT,
    CommMessage,
    CommMessageType,
    CommUdpBridge,
    CommunicationCoordinator,
    list_message_types,
    resolve_latency_settings,
)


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
    step_index = 3


class _Env:
    time_interval = 0.2
    current_step = 3

    def __init__(self, agents):
        self.agents = {agent.uid: agent for agent in agents}


def _bundle(**combat_overrides) -> _ConfigBundle:
    combat = CombatConfig(enable_sensor_system=True, enable_communication=True, **combat_overrides)
    return _ConfigBundle(combat)


class TestMessageSchema:

    def test_message_type_count_at_least_twenty(self):
        assert COMM_MESSAGE_TYPE_COUNT >= 20
        assert len(list_message_types()) >= 20

    def test_message_dict_has_schema_fields(self):
        msg = CommMessage.link_status(
            source_uid="A0100",
            timestamp_s=1.0,
            step_index=1,
            link_state="up",
            latency_ms=50.0,
            latency_mode="low",
            packet_loss=0.0,
        )
        data = msg.to_dict()
        assert data["type"] == CommMessageType.LINK_STATUS.name
        assert data["category"] == "status"
        assert data["schema_version"] == 1


class TestLatencyMode:

    def test_high_latency_mode_from_config(self):
        combat = CombatConfig(
            comm_latency_mode="high",
            comm_high_latency_ms=480.0,
        )
        mode, latency_ms = resolve_latency_settings(combat)
        assert mode == "high"
        assert latency_ms == pytest.approx(480.0)

    def test_low_latency_mode_from_config(self):
        combat = CombatConfig(
            comm_latency_mode="low",
            comm_low_latency_ms=40.0,
        )
        mode, latency_ms = resolve_latency_settings(combat)
        assert mode == "low"
        assert latency_ms == pytest.approx(40.0)

    def test_datalink_type_basic_maps_to_high(self):
        combat = CombatConfig(comm_datalink_type="basic", comm_high_latency_ms=600.0)
        mode, latency_ms = resolve_latency_settings(combat)
        assert mode == "high"
        assert latency_ms == pytest.approx(600.0)

    def test_comm_network_reflects_latency_mode(self):
        owner_a = _Agent("A0100", (0.0, 0.0, 1000.0))
        owner_b = _Agent("A0200", (500.0, 0.0, 1000.0))
        env = _Env([owner_a, owner_b])

        from envs.JSBSim.system_configs import RadarConfig
        from envs.JSBSim.systems.perception.sensors import SensorSystem

        bundle = _bundle(
            comm_max_range_m=5000.0,
            comm_latency_mode="high",
            comm_high_latency_ms=500.0,
        )
        coordinator = CommunicationCoordinator(bundle)
        coordinator.reset(env)
        sensor_a = SensorSystem(owner_a, RadarConfig(), radar_on=True)
        sensor_b = SensorSystem(owner_b, RadarConfig(), radar_on=True)
        network, messages = coordinator.update(
            env,
            _Ctx(),
            {"A0100": sensor_a, "A0200": sensor_b},
        )
        assert network["A0100"]["latency_mode"] == "high"
        assert network["A0100"]["latency_ms"] == pytest.approx(500.0)
        assert messages["A0100"][0]["type"] == "LINK_STATUS"


class TestCommUdpBridge:

    def test_udp_bridge_sends_json_snapshot(self):
        receiver = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        receiver.bind(("127.0.0.1", 0))
        host, port = receiver.getsockname()
        receiver.settimeout(2.0)

        bridge = CommUdpBridge(host=host, port=port, enabled=True)
        sent = bridge.send_snapshot(
            step_index=7,
            comm_network={"A0100": {"link_state": "up", "latency_mode": "low"}},
            comm_messages={"A0100": [{"type": "LINK_STATUS"}]},
        )
        assert sent is True

        data, _addr = receiver.recvfrom(65535)
        payload = json.loads(data.decode("utf-8"))
        assert payload["step_index"] == 7
        assert payload["comm_network"]["A0100"]["link_state"] == "up"
        assert payload["comm_messages"]["A0100"][0]["type"] == "LINK_STATUS"

        bridge.close()
        receiver.close()

    def test_udp_bridge_disabled_is_noop(self):
        bridge = CommUdpBridge(enabled=False)
        assert bridge.send_snapshot(step_index=0, comm_network={}) is False
