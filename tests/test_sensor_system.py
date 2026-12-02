import sys
import os

import numpy as np
import pytest

sys.path.append(os.path.dirname(os.path.dirname(os.path.realpath(__file__))))

from envs.JSBSim.core.event_bus import SimEventType
from envs.JSBSim.envs.singlecombat_env import SingleCombatEnv
from envs.JSBSim.envs.multiplecombat_env import MultipleCombatEnv
from envs.JSBSim.system_configs import RadarConfig
from envs.JSBSim.systems.communication import TeamDatalink
from envs.JSBSim.systems.perception import SituationAssessment
from envs.JSBSim.systems.perception.sensors import Radar, RadarMode, SensorSystem
from envs.JSBSim.system_configs import CombatConfig
from envs.JSBSim.utils.spatial_index import SpatialIndex


class _MockAircraft:
    def __init__(self, uid, color, position, velocity=None, alive=True, partners=None):
        self.uid = uid
        self.color = color
        self._position = np.asarray(position, dtype=float)
        self._velocity = np.asarray(velocity if velocity is not None else [200.0, 0.0, 0.0], dtype=float)
        self._rpy = np.zeros(3, dtype=float)
        self.is_alive = alive
        self.partners = partners or []

    def get_position(self):
        return self._position

    def get_velocity(self):
        return self._velocity

    def get_rpy(self):
        return self._rpy


class _MockMissile:
    def __init__(self, uid, parent_color, position):
        self.uid = uid
        self.is_alive = True
        self.parent_aircraft = type("Parent", (), {"color": parent_color})()
        self._position = np.asarray(position, dtype=float)
        self._velocity = np.asarray([-200.0, 0.0, 0.0], dtype=float)

    def get_position(self):
        return self._position

    def get_velocity(self):
        return self._velocity

    def get_rpy(self):
        return np.zeros(3)


class TestSpatialIndex:

    def test_query_hostiles_filters_same_team(self):
        owner = _MockAircraft("A0100", "Red", [0.0, 0.0, 0.0])
        ally = _MockAircraft("A0200", "Red", [1000.0, 0.0, 0.0])
        enemy = _MockAircraft("B0100", "Blue", [2000.0, 0.0, 0.0])
        index = SpatialIndex()
        index.rebuild({"A0100": owner, "A0200": ally, "B0100": enemy})
        results = index.query_hostiles(owner, 5000.0)
        assert len(results) == 1
        assert results[0][0].uid == "B0100"

    def test_query_hostile_missiles_filters_friendly(self):
        owner = _MockAircraft("A0100", "Red", [0.0, 0.0, 0.0])
        hostile = _MockMissile("M0001", "Blue", [3000.0, 0.0, 0.0])
        friendly = _MockMissile("M0002", "Red", [3500.0, 0.0, 0.0])
        index = SpatialIndex()
        index.rebuild({"A0100": owner}, {"M0001": hostile, "M0002": friendly})
        results = index.query_hostile_missiles(owner, 80000.0)
        assert len(results) == 1
        assert results[0][0].uid == "M0001"


class TestRadar:

    def test_turn_off_clears_contacts(self):
        owner = _MockAircraft("A0100", "Red", [0.0, 0.0, 0.0], velocity=[200.0, 0.0, 0.0])
        enemy = _MockAircraft("B0100", "Blue", [5000.0, 0.0, 0.0])
        radar = Radar(RadarConfig(beam_width=90.0), owner)
        radar.turn_on()
        radar.update(0.2, [(enemy, 5000.0, "aircraft")], step_index=1)
        assert radar.is_on
        assert radar.is_target_detected(enemy)
        radar.turn_off()
        assert not radar.is_on
        assert not radar.is_target_detected(enemy)

    def test_scan_detects_aircraft_in_beam(self):
        owner = _MockAircraft("A0100", "Red", [0.0, 0.0, 0.0], velocity=[200.0, 0.0, 0.0])
        enemy = _MockAircraft("B0100", "Blue", [5000.0, 0.0, 0.0], velocity=[-200.0, 0.0, 0.0])
        radar = Radar(RadarConfig(max_range=80000.0, beam_width=90.0), owner)
        radar.turn_on()
        radar.update(0.2, [(enemy, 5000.0, "aircraft")], step_index=1)
        assert radar.is_target_detected(enemy)
        contacts = radar.get_contacts_by_type("aircraft")
        assert len(contacts) == 1
        assert contacts[0].target_uid == "B0100"

    def test_scan_detects_hostile_missile(self):
        owner = _MockAircraft("A0100", "Red", [0.0, 0.0, 0.0], velocity=[200.0, 0.0, 0.0])
        missile = _MockMissile("M0001", "Blue", [4000.0, 0.0, 0.0])
        radar = Radar(RadarConfig(beam_width=90.0), owner)
        radar.turn_on()
        radar.update(0.2, [(missile, 4000.0, "missile")], step_index=1)
        assert radar.is_target_detected(missile)
        assert radar.get_contacts_by_type("missile")[0].contact_type == "missile"

    def test_track_decays_after_timeout_without_beam_refresh(self):
        owner = _MockAircraft("A0100", "Red", [0.0, 0.0, 0.0], velocity=[200.0, 0.0, 0.0])
        enemy = _MockAircraft("B0100", "Blue", [5000.0, 0.0, 0.0], velocity=[-200.0, 0.0, 0.0])
        radar = Radar(RadarConfig(beam_width=90.0, track_timeout_steps=5), owner)
        radar.turn_on()
        radar.update(0.2, [(enemy, 5000.0, "aircraft")], step_index=1)
        assert radar.is_target_detected(enemy)
        for step in range(2, 7):
            radar.update(0.2, [], step_index=step)
        assert radar.is_target_detected(enemy)
        radar.update(0.2, [], step_index=7)
        assert not radar.is_target_detected(enemy)


class TestTeamDatalink:

    def test_share_contacts_with_partner(self):
        partner_a = _MockAircraft("A0100", "Red", [0.0, 0.0, 0.0])
        partner_b = _MockAircraft("A0200", "Red", [500.0, 0.0, 0.0])
        partner_a.partners = [partner_b]
        partner_b.partners = [partner_a]

        class _Env:
            agents = {"A0100": partner_a, "A0200": partner_b}

        ss_a = SensorSystem(partner_a, RadarConfig(beam_width=90.0))
        ss_b = SensorSystem(partner_b, RadarConfig(beam_width=90.0))
        enemy = _MockAircraft("B0100", "Blue", [5000.0, 0.0, 0.0], velocity=[-200.0, 0.0, 0.0])
        ss_a.update(0.2, [(enemy, 5000.0)], [], step_index=1)
        ss_b.update(0.2, [], [], step_index=1)

        datalink = TeamDatalink()
        datalink.share(_Env(), {"A0100": ss_a, "A0200": ss_b})
        ss_b.apply_shared_tracks(datalink.get_shared_for("A0200"), step_index=1)
        assert "B0100" in ss_b.get_shared_aircraft_uids()

    def test_share_respects_comm_range(self):
        partner_a = _MockAircraft("A0100", "Red", [0.0, 0.0, 0.0])
        partner_b = _MockAircraft("A0200", "Red", [60000.0, 0.0, 0.0])
        partner_a.partners = [partner_b]
        partner_b.partners = [partner_a]

        class _Env:
            agents = {"A0100": partner_a, "A0200": partner_b}

        ss_a = SensorSystem(partner_a, RadarConfig(beam_width=90.0))
        ss_b = SensorSystem(partner_b, RadarConfig(beam_width=90.0))
        enemy = _MockAircraft("B0100", "Blue", [5000.0, 0.0, 0.0], velocity=[-200.0, 0.0, 0.0])
        ss_a.update(0.2, [(enemy, 5000.0)], [], step_index=1)
        ss_b.update(0.2, [], [], step_index=1)

        datalink = TeamDatalink(max_range_m=50000.0)
        datalink.share(_Env(), {"A0100": ss_a, "A0200": ss_b})
        ss_b.apply_shared_tracks(datalink.get_shared_for("A0200"), step_index=1)
        assert ss_b.get_shared_aircraft_uids() == []

        datalink.reset(max_range_m=80000.0)
        datalink.share(_Env(), {"A0100": ss_a, "A0200": ss_b})
        ss_b.apply_shared_tracks(datalink.get_shared_for("A0200"), step_index=2)
        assert "B0100" in ss_b.get_shared_aircraft_uids()


class TestSituationAssessment:

    def test_assess_returns_battlefield_summary(self):
        owner = _MockAircraft("A0100", "Red", [0.0, 0.0, 0.0], velocity=[200.0, 0.0, 0.0])
        ss = SensorSystem(owner, RadarConfig(beam_width=90.0))
        enemy = _MockAircraft("B0100", "Blue", [5000.0, 0.0, 0.0])
        missile = _MockMissile("M0001", "Blue", [3000.0, 0.0, 0.0])
        ss.update(0.2, [(enemy, 5000.0)], [(missile, 3000.0)], step_index=1)

        summary = SituationAssessment().assess(owner, ss, CombatConfig(), step_index=1)
        assert summary["local_aircraft_count"] == 1
        assert summary["local_missile_count"] == 1
        assert "B0100" in summary["known_enemy_aircraft"]
        assert summary["threat_level"] == "critical"


class TestSensorCoordinator:

    def test_disabled_by_default(self):
        env = SingleCombatEnv("1v1/NoWeapon/Selfplay")
        assert not env._perception_coordinator.enabled
        assert env._perception_coordinator._sensor_systems == {}

    def test_sensor_enabled_scenario_attaches_systems(self):
        env = SingleCombatEnv("1v1/NoWeapon/SensorSelfplay")
        assert env._perception_coordinator.enabled
        assert env._perception_coordinator.communication_enabled
        assert env._perception_coordinator.situation_enabled
        env.seed(0)
        env.reset()
        assert hasattr(env.agents["A0100"], "sensor_system")
        assert env.agents["A0100"].sensor_system.radar.is_on

    def test_step_populates_sensor_and_situation_info(self):
        env = SingleCombatEnv("1v1/NoWeapon/SensorSelfplay")
        env.seed(0)
        env.reset()
        actions = np.array([env.action_space.sample() for _ in range(env.num_agents)])
        _, _, _, info = env.step(actions)
        assert "sensors" in info
        assert "situation" in info
        assert "A0100" in info["sensors"]
        assert "A0100" in info["situation"]
        assert "threat_level" in info["situation"]["A0100"]

    def test_sensor_obs_masks_undetected_enemy_when_radar_off(self):
        env = SingleCombatEnv("1v1/NoWeapon/SensorSelfplay")
        env.seed(0)
        env.reset()
        env.agents["A0100"].sensor_system.radar_off()
        obs = env.get_obs()
        assert obs["A0100"][14] == 0.0

    def test_disabled_scenario_matches_legacy_obs(self):
        baseline_a = SingleCombatEnv("1v1/NoWeapon/Selfplay")
        baseline_b = SingleCombatEnv("1v1/NoWeapon/Selfplay")
        baseline_a.seed(1)
        baseline_b.seed(1)
        obs_a = baseline_a.reset()
        obs_b = baseline_b.reset()
        actions = np.array([baseline_a.action_space.sample() for _ in range(baseline_a.num_agents)])
        obs_a2, _, _, _ = baseline_a.step(actions)
        obs_b2, _, _, _ = baseline_b.step(actions)
        np.testing.assert_allclose(obs_a, obs_b, rtol=0, atol=1e-6)
        np.testing.assert_allclose(obs_a2, obs_b2, rtol=0, atol=1e-6)

    def test_radar_detects_enemy_after_scan_steps(self):
        env = SingleCombatEnv("1v1/NoWeapon/SensorSelfplay")
        env.seed(0)
        env.reset()
        actions = np.array([env.action_space.sample() for _ in range(env.num_agents)])
        detected = False
        for _ in range(40):
            _, _, _, info = env.step(actions)
            uids = info["sensors"]["A0100"]["detected_aircraft_uids"]
            known = info["situation"]["A0100"]["known_enemy_aircraft"]
            if "B0100" in uids or "B0100" in known:
                detected = True
                break
        assert detected


class TestMultipleCombatSensor:

    def test_2v2_sensor_scenario_attaches_systems(self):
        env = MultipleCombatEnv("2v2/NoWeapon/SensorSelfplay")
        assert env._perception_coordinator.enabled
        assert env._perception_coordinator.communication_enabled
        env.seed(0)
        env.reset()
        assert env.num_agents == 4
        for uid in ("A0100", "A0200", "B0100", "B0200"):
            assert hasattr(env.agents[uid], "sensor_system")

    def test_2v2_datalink_shares_partner_contacts(self):
        env = MultipleCombatEnv("2v2/NoWeapon/SensorSelfplay")
        env.seed(0)
        env.reset()
        actions = np.array([env.action_space.sample() for _ in range(env.num_agents)])
        shared_contacts_seen = False
        for _ in range(30):
            _, _, _, _, info = env.step(actions)
            for uid in ("A0100", "A0200"):
                if info["sensors"][uid].get("shared_aircraft_uids"):
                    shared_contacts_seen = True
                    break
            if shared_contacts_seen:
                break
        assert shared_contacts_seen

    def test_2v2_sensor_obs_masks_undetected_enemy(self):
        env = MultipleCombatEnv("2v2/NoWeapon/SensorSelfplay")
        env.seed(0)
        env.reset()
        env.agents["A0100"].sensor_system.radar_off()
        obs = env.get_obs()
        # first enemy slot starts at index 15 (9 ego + 6 partner)
        assert obs["A0100"][20] == 0.0

    def test_situation_obs_extends_observation_space(self):
        env = MultipleCombatEnv("3v3/NoWeapon/SensorSelfplay")
        env.seed(0)
        env.reset()
        base_len = 9 + (env.num_agents - 1) * 6
        assert env.observation_space.shape[0] == base_len + 4
        actions = np.array([env.action_space.sample() for _ in range(env.num_agents)])
        _, _, _, _, info = env.step(actions)
        env._step_info = info
        obs = env.get_obs()
        assert obs["A0100"][base_len] > 0.0

    def test_get_system_status(self):
        env = MultipleCombatEnv("3v3/NoWeapon/SensorSelfplay")
        env.seed(0)
        env.reset()
        status = env.get_system_status()
        assert status["features_enabled"]["sensor_system"] is True
        assert status["comm_max_range_m"] == 50000.0
        assert "A0100" in status["agents"]
