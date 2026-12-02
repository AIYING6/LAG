import os
import sys

import numpy as np
import pytest

sys.path.append(os.path.dirname(os.path.dirname(os.path.realpath(__file__))))

from envs.JSBSim.system_configs import CombatConfig, RadarConfig
from envs.JSBSim.systems.perception.measurement import (
    apply_errors_to_state,
    compute_measurement_errors,
    enrich_sensor_snapshot,
    zero_errors,
)
from envs.JSBSim.systems.perception.sensors import Radar, RadarContact, SensorSystem


class _Target:
    def __init__(self, uid, position, velocity=None):
        self.uid = uid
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
    def __init__(self, position=(0.0, 0.0, 1000.0)):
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


class TestMeasurementErrors:

    def test_errors_within_combat_bounds(self):
        combat = CombatConfig(
            position_error_horizontal_m=1.0,
            position_error_vertical_m=0.5,
            velocity_error_mps=0.5,
        )
        rng = np.random.RandomState(42)
        for _ in range(50):
            errors = compute_measurement_errors(combat, rng)
            assert -1.0 <= errors["position_error"]["north_m"] <= 1.0
            assert -1.0 <= errors["position_error"]["east_m"] <= 1.0
            assert -0.5 <= errors["fine_position_error"]["up_m"] <= 0.5
            for key in ("north_mps", "east_mps", "up_mps"):
                assert -0.5 <= errors["velocity_error"][key] <= 0.5

    def test_zero_errors_passthrough(self):
        pos = np.array([1.0, 2.0, 3.0])
        vel = np.array([4.0, 5.0, 6.0])
        est_pos, est_vel = apply_errors_to_state(pos, vel, zero_errors())
        np.testing.assert_allclose(est_pos, pos)
        np.testing.assert_allclose(est_vel, vel)


class TestRadarTrackCapacity:

    def test_air_track_capacity_keeps_closest(self):
        radar = Radar(RadarConfig(max_tracks=2), _Owner())
        radar.turn_on()
        detected = {
            f"B{i:04d}": RadarContact(f"B{i:04d}", "aircraft", float(i * 1000), 0.0, 0.0)
            for i in range(1, 6)
        }
        detected["M0001"] = RadarContact("M0001", "missile", 500.0, 0.0, 0.0)
        trimmed = radar._apply_air_track_capacity(detected)
        air = [c for c in trimmed.values() if c.contact_type == "aircraft"]
        assert len(air) == 2
        assert {c.target_uid for c in air} == {"B0001", "B0002"}
        assert "M0001" in trimmed


class TestEnrichSensorSnapshot:

    def test_snapshot_includes_capacity_and_specs(self):
        owner = _Owner()
        radar_cfg = RadarConfig(max_range=80000.0, max_tracks=10)
        sensor = SensorSystem(owner, radar_cfg, radar_on=True)
        targets = [_Target("B0100", [5000.0, 0.0, 1000.0])]
        env = _Env(targets)
        combat = CombatConfig(enable_measurement_noise=True, max_air_tracks=10)

        sensor._radar._contacts = {
            "B0100": RadarContact("B0100", "aircraft", 5000.0, 0.0, 0.0),
        }
        snapshot = enrich_sensor_snapshot(env, "A0100", sensor, combat, step_index=1)

        assert snapshot["perception_schema_version"] == 1
        assert snapshot["detection_range_m"] == pytest.approx(80000.0)
        assert snapshot["track_capacity"] == 10
        assert snapshot["detection_min_range_m"] == pytest.approx(10000.0)
        assert "position_error_spec" in snapshot
        assert len(snapshot["contacts"]) == 1
        contact = snapshot["contacts"][0]
        assert contact["target_uid"] == "B0100"
        assert "position_error" in contact
        assert "estimated_position" in contact

    def test_noise_disabled_zeros_errors(self):
        owner = _Owner()
        sensor = SensorSystem(owner, RadarConfig(), radar_on=True)
        target = _Target("B0100", [5000.0, 0.0, 1000.0])
        env = _Env([target])
        combat = CombatConfig(enable_measurement_noise=False)
        sensor._radar._contacts = {
            "B0100": RadarContact("B0100", "aircraft", 5000.0, 0.0, 0.0),
        }
        snapshot = enrich_sensor_snapshot(env, "A0100", sensor, combat, step_index=0)
        contact = snapshot["contacts"][0]
        assert contact["position_error"]["north_m"] == 0.0
        np.testing.assert_allclose(
            contact["estimated_position"],
            contact["true_position"],
        )
