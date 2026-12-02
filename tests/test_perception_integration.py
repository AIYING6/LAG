import os
import sys

import numpy as np
import pytest

sys.path.append(os.path.dirname(os.path.dirname(os.path.realpath(__file__))))

from envs.JSBSim.envs.multiplecombat_env import MultipleCombatEnv


@pytest.fixture(scope="module")
def acceptance_env():
    env = MultipleCombatEnv("3v3/NoWeapon/SensorSelfplay")
    env.seed(0)
    yield env
    env.close()


class TestSensorSelfplayAcceptance:

    def test_reset_and_step_produces_perception_info(self, acceptance_env):
        env = acceptance_env
        env.reset()
        actions = np.array([env.action_space.sample() for _ in range(env.num_agents)])
        _, _, _, _, info = env.step(actions)

        uid = "A0100"
        assert "sensors" in info
        assert "unified_picture" in info
        assert "comm_network" in info
        assert "situation" in info

        sensors = info["sensors"][uid]
        assert sensors["perception_schema_version"] == 1
        assert sensors["detection_range_m"] >= 10000
        assert sensors["track_capacity"] == 10
        assert sensors["active_air_tracks"] <= 10
        assert sensors["recognition_enabled"] is True
        assert sensors.get("has_eo") is True

        contacts = sensors.get("contacts", [])
        assert contacts, "expected radar contacts against enemies"
        for contact in contacts:
            assert "position_error" in contact
            assert "estimated_position" in contact
            assert "recognized" in contact
            assert "target_type" in contact
            assert "video_feed_id" in contact

        unified = info["unified_picture"][uid]
        assert unified["schema_version"] == 1
        assert unified["track_count"] >= 1
        assert unified["situation"]["threat_level"] in (
            "none",
            "low",
            "medium",
            "high",
            "critical",
        )

        comm = info["comm_network"][uid]
        assert comm["link_state"] in ("up", "degraded", "down")
        assert "latency_ms" in comm
        assert "partners_reachable" in comm

        situation = info["situation"][uid]
        assert situation["threat_level"] == unified["situation"]["threat_level"]

    def test_shared_tracks_via_communication(self, acceptance_env):
        env = acceptance_env
        env.reset()
        for _ in range(5):
            actions = np.array([env.action_space.sample() for _ in range(env.num_agents)])
            _, _, _, _, info = env.step(actions)

        shared_seen = False
        for uid in env.agents.keys():
            sensors = info["sensors"].get(uid, {})
            if sensors.get("shared_aircraft_uids"):
                shared_seen = True
                break
        assert shared_seen, "expected datalink to share aircraft tracks between partners"
