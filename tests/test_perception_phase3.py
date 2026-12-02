import os
import sys

import numpy as np

sys.path.append(os.path.dirname(os.path.dirname(os.path.realpath(__file__))))

from envs.JSBSim.system_configs import CombatConfig
from envs.JSBSim.systems.communication.datalink import SharedTrack, TeamDatalink
from envs.JSBSim.systems.communication.link_quality import CommLinkMonitor, LINK_DOWN
from envs.JSBSim.systems.perception.measurement import enrich_sensor_snapshot, resolve_target
from envs.JSBSim.systems.perception.sensors import EOSensor, RadarContact, SensorSystem
from envs.JSBSim.systems.perception.sensors.radar import Radar
from envs.JSBSim.system_configs import RadarConfig


class _Target:
    def __init__(self, uid, position):
        self.uid = uid
        self.is_alive = True
        self.aircraft_type = "fixed_wing"
        self._position = np.asarray(position, dtype=float)
        self._velocity = np.array([100.0, 0.0, 0.0], dtype=float)

    def get_position(self):
        return self._position

    def get_velocity(self):
        return self._velocity


class _Owner:
    def __init__(self, uid="A0100", position=(0.0, 0.0, 1000.0)):
        self.uid = uid
        self.partners = []
        self._position = np.asarray(position, dtype=float)

    def get_position(self):
        return self._position


class _Env:
    def __init__(self, agents):
        self.agents = {agent.uid: agent for agent in agents}


class TestEORecognition:

    def test_recognized_within_identification_range(self):
        owner = _Owner()
        target = _Target("B0100", [5000.0, 0.0, 1000.0])
        env = _Env([owner, target])
        eo = EOSensor(owner, identification_range_m=30000.0)
        contact = RadarContact("B0100", "aircraft", 5000.0, 0.0, 0.0)
        eo.update_from_contacts(env, [contact], recognition_enabled=True, resolve_target=resolve_target)
        result = eo.get_recognition("B0100")
        assert result.recognized is True
        assert result.target_type == "fighter"
        assert result.video_feed_id == "B0100"

    def test_not_recognized_beyond_identification_range(self):
        owner = _Owner()
        target = _Target("B0100", [50000.0, 0.0, 1000.0])
        env = _Env([owner, target])
        eo = EOSensor(owner, identification_range_m=30000.0)
        contact = RadarContact("B0100", "aircraft", 50000.0, 0.0, 0.0)
        eo.update_from_contacts(env, [contact], recognition_enabled=True, resolve_target=resolve_target)
        result = eo.get_recognition("B0100")
        assert result.recognized is False
        assert result.target_type == "unknown"

    def test_snapshot_includes_recognition_fields(self):
        owner = _Owner()
        target = _Target("B0100", [8000.0, 0.0, 1000.0])
        env = _Env([owner, target])
        sensor = SensorSystem(
            owner,
            RadarConfig(),
            radar_on=True,
            eo_enabled=True,
            eo_identification_range_m=30000.0,
        )
        sensor._radar._contacts = {
            "B0100": RadarContact("B0100", "aircraft", 8000.0, 0.0, 0.0),
        }
        sensor.update_recognition(env, recognition_enabled=True, resolve_target=resolve_target)
        combat = CombatConfig(recognition_enabled=True)
        snapshot = enrich_sensor_snapshot(env, owner.uid, sensor, combat, step_index=0)
        contact = snapshot["contacts"][0]
        assert contact["recognized"] is True
        assert contact["target_type"] == "fighter"
        assert contact["video_feed_id"] == "B0100"


class TestCommLinkQuality:

    def test_jamming_stops_shared_track_updates_and_decays(self):
        owner_a = _Owner("A0100", (0.0, 0.0, 1000.0))
        owner_b = _Owner("B0100", (1000.0, 0.0, 1000.0))
        owner_a.partners = [owner_b]
        owner_b.partners = [owner_a]
        target = _Target("E0100", (5000.0, 0.0, 1000.0))
        env = _Env([owner_a, owner_b, target])

        sensor_a = SensorSystem(owner_a, RadarConfig(), radar_on=True)
        sensor_b = SensorSystem(owner_b, RadarConfig(), radar_on=True)
        sensor_a._radar._contacts = {
            "E0100": RadarContact("E0100", "aircraft", 5000.0, 0.0, 0.0),
        }

        monitor = CommLinkMonitor(max_range_m=50000.0, jamming=False)
        datalink = TeamDatalink(max_range_m=50000.0)
        datalink.share(
            env,
            {"A0100": sensor_a, "B0100": sensor_b},
            link_monitor=monitor,
            step_index=1,
        )
        sensor_b.apply_shared_tracks(datalink.get_shared_for("B0100"), step_index=1)
        assert sensor_b.get_shared_aircraft_uids() == ["E0100"]

        monitor.jamming = True
        datalink.share(
            env,
            {"A0100": sensor_a, "B0100": sensor_b},
            link_monitor=monitor,
            step_index=2,
        )
        sensor_b.apply_shared_tracks(datalink.get_shared_for("B0100"), step_index=2)
        sensor_b.decay_shared_tracks(3.0, ttl_s=2.0)
        assert sensor_b.get_shared_aircraft_uids() == []

    def test_shared_tracks_decay_when_link_down(self):
        owner = _Owner("B0100")
        sensor = SensorSystem(owner, RadarConfig(), radar_on=True)
        sensor._shared_tracks = [
            SharedTrack("E0100", "aircraft", "A0100", 5000.0, age_s=1.5, last_updated_step=0),
        ]
        sensor.decay_shared_tracks(1.0, ttl_s=2.0)
        assert sensor.get_shared_aircraft_uids() == []

    def test_comm_network_snapshot(self):
        owner_a = _Owner("A0100")
        owner_b = _Owner("B0100", (100000.0, 0.0, 1000.0))
        owner_a.partners = [owner_b]
        owner_b.partners = [owner_a]
        env = _Env([owner_a, owner_b])
        monitor = CommLinkMonitor(max_range_m=50000.0)
        network = monitor.update_network(env, ["A0100", "B0100"])
        assert network["A0100"]["link_state"] == LINK_DOWN
        assert network["B0100"]["link_state"] == LINK_DOWN
