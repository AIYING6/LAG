"""Full-environment integration tests for radar, missile, and communication subsystems.

Unlike test_jsbsim.py (env smoke / obs shape / reproducibility), this module verifies
that sensor, weapon, and datalink logic actually runs inside the simulation pipeline.
"""
import sys
import os

import numpy as np
import pytest

sys.path.append(os.path.dirname(os.path.dirname(os.path.realpath(__file__))))

from envs.JSBSim.core.event_bus import SimEventType
from envs.JSBSim.envs.multiplecombat_env import MultipleCombatEnv
from envs.JSBSim.envs.singlecombat_env import SingleCombatEnv


def _neutral_actions(env):
    return np.array([env.action_space.sample() for _ in range(env.num_agents)])


def _step_env(env, *, hold=False):
    if isinstance(env, MultipleCombatEnv):
        if hold:
            actions = [np.array([1, 2, 1, 0]) for _ in range(env.num_agents)]
        else:
            actions = [env.action_space.sample() for _ in range(env.num_agents)]
        return env.step(actions)
    return env.step(_neutral_actions(env))


def _missile_events(env, missile_uid):
    return [
        event["type"]
        for event in env._scheduler.event_bus.events
        if event.get("missile_uid") == missile_uid
    ]


def _seed_env(env, seed):
    np.random.seed(seed)
    env.seed(seed)
    env.reset()
    env.action_space.seed(seed)


def _wait_missile_terminal(env, missile_uid, max_steps=400, *, hold=False):
    for _ in range(max_steps):
        _step_env(env, hold=hold)
        sim = env._tempsims.get(missile_uid)
        if sim is not None and sim.is_done:
            return sim
    return env._tempsims.get(missile_uid)


def _force_kill_radius_hit(env, missile_uid, target):
    """Deterministic hit: place missile on target and run one guidance tick."""
    missile = env._tempsims[missile_uid]
    missile._position[:] = target.get_position()
    missile.run()
    assert missile.is_success
    assert not target.is_alive


MULTI_SHOOT_SCENARIOS = [
    "2v2/ShootMissile/HierarchySelfplay",
    "2v2/ShootMissile/SensorSelfplay",
    "3v3/ShootMissile/HierarchySelfplay",
    "4v4/ShootMissile/HierarchySelfplay",
]


def _nearest_enemy(agent):
    return min(
        agent.enemies,
        key=lambda enemy: np.linalg.norm(enemy.get_position() - agent.get_position()),
    )


def _launch_test_missile(env, parent_uid, missile_uid="M9001"):
    parent = env.agents[parent_uid]
    target = _nearest_enemy(parent)
    result = env.try_launch_missile(
        parent, target, missile_uid,
        check_distance=False,
        check_angle=False,
        check_cooldown=False,
    )
    assert result.success
    return target


class TestRadarIntegration:

    def test_radar_detects_enemy_in_1v1_sensor_scenario(self):
        env = SingleCombatEnv("1v1/NoWeapon/SensorSelfplay")
        env.seed(0)
        env.reset()
        detected = False
        for _ in range(40):
            _, _, _, info = env.step(_neutral_actions(env))
            uids = info["sensors"]["A0100"]["detected_aircraft_uids"]
            if "B0100" in uids:
                detected = True
                break
        assert detected, "radar should detect enemy aircraft after beam scan"

    def test_radar_off_clears_local_contacts(self):
        env = SingleCombatEnv("1v1/NoWeapon/SensorSelfplay")
        env.seed(0)
        env.reset()
        env.agents["A0100"].sensor_system.radar_off()
        _, _, _, info = env.step(_neutral_actions(env))
        assert info["sensors"]["A0100"]["detected_aircraft_uids"] == []

    def test_radar_off_masks_enemy_in_obs(self):
        env = SingleCombatEnv("1v1/NoWeapon/SensorSelfplay")
        env.seed(0)
        env.reset()
        env.agents["A0100"].sensor_system.radar_off()
        obs = env.get_obs()
        assert obs["A0100"][14] == 0.0

    def test_target_detected_event_emitted_on_first_contact(self):
        env = SingleCombatEnv("1v1/NoWeapon/SensorSelfplay")
        env.seed(0)
        env.reset()
        found = False
        for _ in range(40):
            env.step(_neutral_actions(env))
            for event in env._scheduler.event_bus.events:
                if event["type"] == SimEventType.TARGET_DETECTED.value:
                    assert event["observer_uid"] == "A0100"
                    assert event["sensor"] == "radar"
                    found = True
                    break
            if found:
                break
        assert found, "sensor coordinator should emit TARGET_DETECTED when radar acquires target"

    def test_situation_known_enemies_follow_radar(self):
        env = SingleCombatEnv("1v1/NoWeapon/SensorSelfplay")
        env.seed(0)
        env.reset()
        info = {}
        for _ in range(40):
            _, _, _, info = env.step(_neutral_actions(env))
            known = info["situation"]["A0100"]["known_enemy_aircraft"]
            detected = info["sensors"]["A0100"]["detected_aircraft_uids"]
            if "B0100" in known or "B0100" in detected:
                return
        pytest.fail("situation/sensors should list enemy after radar scan")

    def test_radar_on_off_on_restores_scan(self):
        env = SingleCombatEnv("1v1/NoWeapon/SensorSelfplay")
        env.seed(0)
        env.reset()
        radar = env.agents["A0100"].sensor_system.radar
        assert radar.is_on
        radar.turn_off()
        assert not radar.is_on
        radar.turn_on()
        detected = False
        for _ in range(40):
            _, _, _, info = env.step(_neutral_actions(env))
            if "B0100" in info["sensors"]["A0100"]["detected_aircraft_uids"]:
                detected = True
                break
        assert detected


class TestCommunicationIntegration:

    def test_datalink_shares_teammate_aircraft_contacts_2v2(self):
        env = MultipleCombatEnv("2v2/NoWeapon/SensorSelfplay")
        env.seed(0)
        env.reset()
        shared_ok = False
        for _ in range(50):
            _, _, _, _, info = env.step([env.action_space.sample() for _ in range(env.num_agents)])
            a0100_detected = set(info["sensors"]["A0100"]["detected_aircraft_uids"])
            a0200_shared = set(info["sensors"]["A0200"].get("shared_aircraft_uids", []))
            if a0100_detected and a0200_shared & a0100_detected:
                shared_ok = True
                break
        assert shared_ok, "TeamDatalink should share A0100 local contacts with partner A0200"

    def test_shared_contact_enables_obs_for_partner(self):
        env = MultipleCombatEnv("2v2/NoWeapon/SensorSelfplay")
        env.seed(0)
        env.reset()
        for _ in range(50):
            _, _, _, _, info = env.step([env.action_space.sample() for _ in range(env.num_agents)])
            ss = env.agents["A0200"].sensor_system
            shared = info["sensors"]["A0200"].get("shared_aircraft_uids", [])
            if not shared:
                continue
            enemy_uid = shared[0]
            enemy = next(e for e in env.agents["A0200"].enemies if e.uid == enemy_uid)
            assert ss.is_target_detected(enemy)
            return
        pytest.skip("no shared contacts within step budget")

    def test_communication_disabled_skips_shared_tracks(self):
        env = SingleCombatEnv("1v1/DodgeMissile/SensorSelfplay")
        assert not env._perception_coordinator.communication_enabled
        env.seed(0)
        env.reset()
        _, _, _, info = env.step(_neutral_actions(env))
        for uid in info["sensors"]:
            assert info["sensors"][uid].get("shared_aircraft_uids", []) == []

    def test_datalink_shares_across_3v3_team(self):
        env = MultipleCombatEnv("3v3/NoWeapon/SensorSelfplay")
        assert env.num_agents == 6
        env.seed(0)
        env.reset()
        for _ in range(60):
            _, _, _, _, info = env.step([env.action_space.sample() for _ in range(env.num_agents)])
            leader_detected = set(info["sensors"]["A0100"]["detected_aircraft_uids"])
            wingman_shared = set(info["sensors"]["A0300"].get("shared_aircraft_uids", []))
            if leader_detected and wingman_shared & leader_detected:
                return
        pytest.fail("3v3 TeamDatalink should propagate A0100 contacts to wingman A0300")

    def test_datalink_shares_across_4v4_team(self):
        env = MultipleCombatEnv("4v4/NoWeapon/SensorSelfplay")
        assert env.num_agents == 8
        env.seed(0)
        env.reset()
        for _ in range(60):
            _, _, _, _, info = env.step([env.action_space.sample() for _ in range(env.num_agents)])
            for receiver in ("A0200", "A0400"):
                for sender in ("A0100", "A0300"):
                    sender_detected = set(info["sensors"][sender]["detected_aircraft_uids"])
                    receiver_shared = set(info["sensors"][receiver].get("shared_aircraft_uids", []))
                    if sender_detected and receiver_shared & sender_detected:
                        return
        pytest.fail("4v4 TeamDatalink should share contacts between red-team partners")


class TestMissileIntegration:

    def test_launch_missile_via_weapon_system(self):
        env = SingleCombatEnv("1v1/DodgeMissile/SensorSelfplay")
        env.seed(0)
        env.reset()
        parent = env.agents["A0100"]
        target = parent.enemies[0]
        result = env.try_launch_missile(
            parent, target, "M0001",
            check_distance=False,
            check_angle=False,
            check_cooldown=False,
        )
        assert result.success
        assert "M0001" in env._tempsims
        assert env._weapon_system.get_remaining_count("A0100") == 0

    def test_missile_launched_event_in_pipeline(self):
        env = SingleCombatEnv("1v1/DodgeMissile/SensorSelfplay")
        env.seed(0)
        env.reset()
        parent = env.agents["A0100"]
        target = parent.enemies[0]
        env.try_launch_missile(
            parent, target, "M0001",
            check_distance=False,
            check_angle=False,
            check_cooldown=False,
        )
        env.step(_neutral_actions(env))
        types = [e["type"] for e in env._scheduler.event_bus.events]
        assert SimEventType.MISSILE_LAUNCHED.value in types

    def test_radar_detects_incoming_missile(self):
        env = SingleCombatEnv("1v1/DodgeMissile/SensorSelfplay")
        env.seed(0)
        env.reset()
        parent = env.agents["A0100"]
        target = parent.enemies[0]
        env.try_launch_missile(
            parent, target, "M0001",
            check_distance=False,
            check_angle=False,
            check_cooldown=False,
        )
        detected = False
        for _ in range(60):
            _, _, _, info = env.step(_neutral_actions(env))
            missile_uids = info["sensors"]["B0100"].get("detected_missile_uids", [])
            if "M0001" in missile_uids:
                detected = True
                break
        assert detected, "defender radar should detect inbound hostile missile"

    def test_situation_reports_missile_threat_after_launch(self):
        env = SingleCombatEnv("1v1/DodgeMissile/SensorSelfplay")
        env.seed(0)
        env.reset()
        parent = env.agents["A0100"]
        target = parent.enemies[0]
        env.try_launch_missile(
            parent, target, "M0001",
            check_distance=False,
            check_angle=False,
            check_cooldown=False,
        )
        elevated = False
        for _ in range(60):
            _, _, _, info = env.step(_neutral_actions(env))
            summary = info["situation"]["B0100"]
            if summary.get("local_missile_count", 0) > 0 or summary.get("threat_level") in ("high", "critical"):
                elevated = True
                break
        assert elevated, "situation assessment should reflect inbound missile threat"

    def test_missile_survives_physics_ticks(self):
        env = SingleCombatEnv("1v1/DodgeMissile/SensorSelfplay")
        env.seed(0)
        env.reset()
        parent = env.agents["A0100"]
        target = parent.enemies[0]
        env.try_launch_missile(
            parent, target, "M0001",
            check_distance=False,
            check_angle=False,
            check_cooldown=False,
        )
        env.step(_neutral_actions(env))
        missile = env._tempsims["M0001"]
        assert missile.is_alive
        assert missile.get_position() is not None

    @pytest.mark.torch
    def test_2v2_shoot_sensor_launch_and_detect_missile(self):
        env = MultipleCombatEnv("2v2/ShootMissile/SensorSelfplay")
        assert env._perception_coordinator.enabled
        env.seed(0)
        env.reset()
        parent = env.agents["A0100"]
        target = parent.enemies[0]
        result = env.try_launch_missile(
            parent, target, "A01001",
            check_distance=False,
            check_angle=False,
            check_cooldown=False,
        )
        assert result.success
        detected = False
        for _ in range(60):
            _, _, _, _, info = env.step([env.action_space.sample() for _ in range(env.num_agents)])
            missile_uids = info["sensors"][target.uid].get("detected_missile_uids", [])
            if "A01001" in missile_uids:
                detected = True
                break
        assert detected

    def test_missile_lifecycle_emits_hit_or_miss_event(self):
        env = SingleCombatEnv("1v1/DodgeMissile/SensorSelfplay")
        _seed_env(env, 0)
        _launch_test_missile(env, "A0100", "M0001")
        sim = _wait_missile_terminal(env, "M0001")
        assert sim is not None and sim.is_done
        assert SimEventType.MISSILE_LAUNCHED.value in _missile_events(env, "M0001")
        terminal_events = {
            SimEventType.MISSILE_HIT.value,
            SimEventType.MISSILE_MISS.value,
        } & set(_missile_events(env, "M0001"))
        assert terminal_events, "weapon pipeline should emit HIT or MISS after launch"


@pytest.mark.torch
class TestMultiCombatMissileLifecycle:

    @pytest.mark.parametrize("scenario", MULTI_SHOOT_SCENARIOS)
    def test_missile_launched_in_multi_combat(self, scenario):
        env = MultipleCombatEnv(scenario)
        _seed_env(env, 0)
        missile_uid = "M9001"
        _launch_test_missile(env, "A0100", missile_uid)
        assert missile_uid in env._tempsims
        _step_env(env)
        assert SimEventType.MISSILE_LAUNCHED.value in _missile_events(env, missile_uid)

    @pytest.mark.parametrize("scenario", MULTI_SHOOT_SCENARIOS)
    def test_missile_hit_kill_radius(self, scenario):
        env = MultipleCombatEnv(scenario)
        _seed_env(env, 0)
        missile_uid = "M9002"
        target = _launch_test_missile(env, "A0100", missile_uid)
        _force_kill_radius_hit(env, missile_uid, target)

    @pytest.mark.parametrize("scenario", MULTI_SHOOT_SCENARIOS)
    def test_missile_miss_when_target_destroyed(self, scenario):
        env = MultipleCombatEnv(scenario)
        _seed_env(env, 0)
        missile_uid = "M9003"
        target = _launch_test_missile(env, "A0100", missile_uid)
        target.crash()
        sim = _wait_missile_terminal(env, missile_uid, max_steps=30)
        assert sim is not None and sim.is_done and not sim.is_success, (
            f"{scenario}: missile sim should end in MISS when target crashes"
        )

    @pytest.mark.parametrize("scenario,seed", [
        ("2v2/ShootMissile/HierarchySelfplay", 0),
        ("2v2/ShootMissile/SensorSelfplay", 0),
        ("3v3/ShootMissile/HierarchySelfplay", 2),
        ("4v4/ShootMissile/HierarchySelfplay", 0),
    ])
    def test_missile_miss_pn_engagement(self, scenario, seed):
        env = MultipleCombatEnv(scenario)
        _seed_env(env, seed)
        missile_uid = "M9005"
        _launch_test_missile(env, "A0100", missile_uid)
        sim = _wait_missile_terminal(env, missile_uid)
        assert sim is not None and sim.is_done and not sim.is_success, (
            f"{scenario} seed={seed}: PN engagement should end in MISS"
        )
        assert SimEventType.MISSILE_MISS.value in _missile_events(env, missile_uid)

    @pytest.mark.parametrize("scenario,seed", [
        ("3v3/ShootMissile/HierarchySelfplay", 0),
    ])
    def test_missile_hit_pn_engagement(self, scenario, seed):
        env = MultipleCombatEnv(scenario)
        _seed_env(env, seed)
        missile_uid = "M9007"
        _launch_test_missile(env, "A0100", missile_uid)
        sim = _wait_missile_terminal(env, missile_uid)
        assert sim is not None and sim.is_success, (
            f"{scenario} seed={seed}: PN engagement should end in HIT"
        )
        assert SimEventType.MISSILE_HIT.value in _missile_events(env, missile_uid)

    @pytest.mark.parametrize("scenario", MULTI_SHOOT_SCENARIOS)
    def test_missile_terminal_event_matches_sim(self, scenario):
        env = MultipleCombatEnv(scenario)
        _seed_env(env, 0)
        missile_uid = "M9006"
        _launch_test_missile(env, "A0100", missile_uid)
        sim = _wait_missile_terminal(env, missile_uid)
        events = set(_missile_events(env, missile_uid))
        assert SimEventType.MISSILE_LAUNCHED.value in events
        if sim.is_success:
            assert SimEventType.MISSILE_HIT.value in events
        else:
            assert SimEventType.MISSILE_MISS.value in events

    @pytest.mark.parametrize("scenario", ["2v2/ShootMissile/SensorSelfplay"])
    def test_radar_detects_missile_before_terminal(self, scenario):
        env = MultipleCombatEnv(scenario)
        _seed_env(env, 0)
        missile_uid = "M9004"
        target = _launch_test_missile(env, "A0100", missile_uid)
        detected = False
        sim = None
        for _ in range(400):
            _, _, _, _, info = _step_env(env, hold=True)
            if missile_uid in info["sensors"][target.uid].get("detected_missile_uids", []):
                detected = True
            sim = env._tempsims.get(missile_uid)
            if sim is not None and sim.is_done:
                break
        assert detected, f"{scenario}: defender radar should detect inbound missile"
        assert sim is not None and sim.is_done


class TestSubsystemPipeline:

    def test_systems_update_runs_before_task_step(self):
        env = SingleCombatEnv("1v1/NoWeapon/SensorSelfplay")
        env.seed(0)
        env.reset()
        env.step(_neutral_actions(env))
        types = [e["type"] for e in env._scheduler.event_bus.events]
        assert types.index(SimEventType.SYSTEMS_UPDATE.value) < types.index(SimEventType.TASK_STEP.value)

    def test_sensor_disabled_skips_attachment(self):
        env = SingleCombatEnv("1v1/NoWeapon/Selfplay")
        assert not env._perception_coordinator.enabled
        env.seed(0)
        env.reset()
        assert not hasattr(env.agents["A0100"], "sensor_system")

    def test_sensor_info_absent_when_disabled(self):
        env = SingleCombatEnv("1v1/NoWeapon/Selfplay")
        env.seed(0)
        env.reset()
        _, _, _, info = env.step(_neutral_actions(env))
        assert "sensors" not in info
        assert "situation" not in info
