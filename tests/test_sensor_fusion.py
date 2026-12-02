import os
import sys

import numpy as np
import pytest

sys.path.append(os.path.dirname(os.path.dirname(os.path.realpath(__file__))))

from envs.JSBSim.system_configs import CombatConfig
from envs.JSBSim.systems.communication.datalink import SharedTrack
from envs.JSBSim.systems.perception.fusion import FusionMeasurement, SensorFusion, TrackQuality
from envs.JSBSim.systems.perception.fusion_inputs import build_fusion_measurements
from envs.JSBSim.systems.perception.sensors import Radar, RadarContact, SensorSystem
from envs.JSBSim.systems.perception.situation import SituationPictureBuilder


class _Target:
    def __init__(self, uid, position, velocity=None, color="Red"):
        self.uid = uid
        self.color = color
        self.is_alive = True
        self._position = np.asarray(position, dtype=float)
        self._velocity = np.asarray(
            velocity if velocity is not None else [100.0, 0.0, 0.0], dtype=float
        )

    def get_position(self):
        return self._position

    def get_velocity(self):
        return self._velocity


class _Owner:
    def __init__(self, position=(0.0, 0.0, 1000.0), color="Blue"):
        self.uid = "A0100"
        self.color = color
        self.enemies = []
        self._position = np.asarray(position, dtype=float)
        self._velocity = np.array([200.0, 0.0, 0.0], dtype=float)

    def get_position(self):
        return self._position

    def get_velocity(self):
        return self._velocity

    def get_rpy(self):
        return np.zeros(3, dtype=float)


class _Env:
    def __init__(self, targets):
        self.agents = {t.uid: t for t in targets}
        self._tempsims = {}


class TestSensorFusion:

    def test_radar_and_datalink_merge_same_target(self):
        owner = _Owner()
        enemy = _Target("B0100", [5000.0, 0.0, 1000.0])
        owner.enemies = [enemy]
        fusion = SensorFusion(owner, max_tracks=10)

        pos = np.array([5000.0, 0.0, 1000.0])
        vel = np.array([100.0, 0.0, 0.0])
        fusion.update(
            0.1,
            [
                FusionMeasurement("B0100", "aircraft", pos, vel, "RADAR"),
                FusionMeasurement("B0100", "aircraft", pos, vel, "DATALINK", "A0200"),
            ],
        )

        tracks = fusion.tracks
        assert len(tracks) == 1
        assert tracks[0].target_uid == "B0100"
        assert set(tracks[0].sources) == {"RADAR", "DATALINK"}
        assert tracks[0].quality >= TrackQuality.CONFIRMED

    def test_air_track_capacity(self):
        owner = _Owner()
        fusion = SensorFusion(owner, max_tracks=2)
        measurements = []
        for idx in range(4):
            uid = f"B{idx:04d}"
            dist = float((idx + 1) * 5000)
            measurements.append(
                FusionMeasurement(
                    uid,
                    "aircraft",
                    np.array([dist, 0.0, 1000.0]),
                    np.zeros(3),
                    "RADAR",
                )
            )
        fusion.update(0.1, measurements)
        aircraft = [track for track in fusion.tracks if track.contact_type == "aircraft"]
        assert len(aircraft) == 2
        kept = {track.target_uid for track in aircraft}
        assert kept == {"B0000", "B0001"}

    def test_build_fusion_measurements_from_sensor_system(self):
        owner = _Owner()
        enemy = _Target("B0100", [8000.0, 0.0, 1000.0])
        owner.enemies = [enemy]
        env = _Env([owner, enemy])
        sensor = SensorSystem(owner, radar_on=True)
        sensor._radar = Radar.__new__(Radar)
        sensor._radar._contacts = {
            "B0100": RadarContact("B0100", "aircraft", 8000.0, 0.0, 0.0),
        }
        sensor._shared_tracks = [
            SharedTrack("B0100", "aircraft", "A0200", 8500.0),
        ]
        combat = CombatConfig(enable_measurement_noise=False)
        measurements = build_fusion_measurements(env, owner.uid, sensor, combat, step_index=0)
        assert len(measurements) == 2
        sources = {item.source for item in measurements}
        assert sources == {"RADAR", "DATALINK"}


class TestSituationPictureBuilder:

    def test_unified_picture_includes_tracks_and_situation(self):
        owner = _Owner()
        enemy = _Target("B0100", [12000.0, 0.0, 1000.0])
        owner.enemies = [enemy]
        sensor = SensorSystem(owner, radar_on=True)
        sensor._radar = Radar.__new__(Radar)
        sensor._radar._contacts = {
            "B0100": RadarContact("B0100", "aircraft", 12000.0, 0.0, 0.0),
        }
        fusion = SensorFusion(owner, max_tracks=10)
        fusion.update(
            0.1,
            [
                FusionMeasurement(
                    "B0100",
                    "aircraft",
                    np.array([12000.0, 0.0, 1000.0]),
                    np.zeros(3),
                    "RADAR",
                )
            ],
        )
        combat = CombatConfig(max_attack_distance=14000.0)
        result = SituationPictureBuilder().build(owner, sensor, fusion, combat, step_index=3)

        unified = result["unified_picture"]
        situation = result["situation"]
        assert unified["schema_version"] == 1
        assert unified["track_count"] == 1
        assert situation["nearest_enemy_uid"] == "B0100"
        assert situation["attack_window_open"] is True
        assert unified["threat_summary"]["threat_level"] == "medium"
