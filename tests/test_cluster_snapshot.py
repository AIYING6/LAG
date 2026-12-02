import json
import os
import socket
import sys

import numpy as np
import pytest

sys.path.append(os.path.dirname(os.path.dirname(os.path.realpath(__file__))))

from envs.JSBSim.envs.multiplecombat_env import MultipleCombatEnv
from envs.JSBSim.systems.cluster.snapshot import CLUSTER_SNAPSHOT_SCHEMA_VERSION, build_cluster_snapshot, count_snapshot_entries
from envs.JSBSim.systems.communication.transport.udp_bridge import CommUdpBridge


class TestClusterSnapshotBuilder:

    def test_field_count_exceeds_twenty(self):
        env = MultipleCombatEnv("3v3/NoWeapon/CommandSelfplay")
        env.seed(0)
        try:
            env.reset()
            combat = env.system_configs.get_combat()
            combat.enable_sensor_system = True
            combat.enable_communication = True
            combat.enable_situation_awareness = True
            combat.enable_formation_system = True
            combat.enable_command_decision = True
            actions = np.array([env.action_space.sample() for _ in range(env.num_agents)])
            _, _, _, _, info = env.step(actions)
            snapshot = build_cluster_snapshot(env, info)
            assert snapshot["schema_version"] == CLUSTER_SNAPSHOT_SCHEMA_VERSION
            assert count_snapshot_entries(snapshot) >= 20
            assert len(snapshot["agents"]) == env.num_agents
            assert snapshot["agents"][0]["uid"]
            assert "position" in snapshot["agents"][0]
        finally:
            env.close()

    def test_enable_cluster_snapshot_writes_info(self):
        env = MultipleCombatEnv("3v3/NoWeapon/CommandSelfplay")
        env.seed(1)
        try:
            env.reset()
            combat = env.system_configs.get_combat()
            combat.enable_cluster_snapshot = True
            actions = np.array([env.action_space.sample() for _ in range(env.num_agents)])
            _, _, _, _, info = env.step(actions)
            assert "cluster_snapshot" in info
            assert info["cluster_snapshot"]["schema_version"] == 1
        finally:
            env.close()

    def test_disabled_by_default_does_not_write_info(self):
        env = MultipleCombatEnv("3v3/NoWeapon/CommandSelfplay")
        env.seed(2)
        try:
            env.reset()
            actions = np.array([env.action_space.sample() for _ in range(env.num_agents)])
            _, _, _, _, info = env.step(actions)
            assert "cluster_snapshot" not in info
            assert env.get_cluster_snapshot(info)["scenario"].endswith("CommandSelfplay")
        finally:
            env.close()

    def test_three_info_categories_present_when_features_on(self):
        env = MultipleCombatEnv("3v3/NoWeapon/AssessmentAcceptance")
        env.seed(0)
        try:
            env.reset()
            actions = np.array([env.action_space.sample() for _ in range(env.num_agents)])
            _, _, _, _, info = env.step(actions)
            snapshot = env.get_cluster_snapshot(info)
            assert snapshot.get("sensors") or snapshot.get("situation")
            assert snapshot.get("command_decision") or snapshot.get("task_assignment")
            assert snapshot.get("comm_network") is not None or snapshot.get("comm_messages") is not None
        finally:
            env.close()


class TestClusterSnapshotUdp:

    def test_udp_bridge_sends_full_cluster_snapshot(self):
        receiver = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        receiver.bind(("127.0.0.1", 0))
        host, port = receiver.getsockname()
        receiver.settimeout(2.0)

        snapshot = {
            "schema_version": 1,
            "step": 3,
            "sim_time": 0.6,
            "scenario": "test",
            "agents": [],
            "comm_network": {"A0100": {"link_state": "up"}},
            "comm_messages": {"A0100": [{"type": "LINK_STATUS"}]},
        }
        bridge = CommUdpBridge(host=host, port=port, enabled=True)
        sent = bridge.send_snapshot(
            step_index=3,
            comm_network=snapshot["comm_network"],
            comm_messages=snapshot["comm_messages"],
            cluster_snapshot=snapshot,
        )
        assert sent is True

        data, _addr = receiver.recvfrom(65535)
        payload = json.loads(data.decode("utf-8"))
        assert payload["schema_version"] == 1
        assert payload["step"] == 3
        assert payload["step_index"] == 3
        assert payload["comm_network"]["A0100"]["link_state"] == "up"
        assert count_snapshot_entries(payload) >= 6

        bridge.close()
        receiver.close()
