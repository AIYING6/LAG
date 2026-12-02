import sys
import os

import numpy as np
import pytest

sys.path.append(os.path.dirname(os.path.dirname(os.path.realpath(__file__))))

from envs.JSBSim.core.event_bus import SimEventType
from envs.JSBSim.core.missile_adapter import apply_missile_config, create_missile
from envs.JSBSim.core.simulatior import MissileSimulator
from envs.JSBSim.system_configs import MissileConfig
from envs.JSBSim.systems.weapon import LaunchResult, WeaponSystem
from envs.JSBSim.utils.utils import parse_config
from envs.JSBSim.envs.singlecombat_env import SingleCombatEnv


MISSILE_EVENT_TYPES = {
    SimEventType.MISSILE_LAUNCHED.value,
    SimEventType.MISSILE_HIT.value,
    SimEventType.MISSILE_MISS.value,
}


def _seed_env(env, seed):
    np.random.seed(seed)
    env.seed(seed)
    env.reset()
    env.action_space.seed(seed)


def _missile_event_snapshot(env):
    return [
        (
            event["type"],
            event.get("step"),
            event.get("missile_uid"),
            event.get("parent_uid"),
            event.get("target_uid"),
        )
        for event in env._scheduler.event_bus.events
        if event.get("type") in MISSILE_EVENT_TYPES
    ]


def _missile_state_snapshot(env, missile_uid):
    missile = env._tempsims.get(missile_uid)
    if missile is None:
        return None
    return {
        "position": missile.get_position().copy(),
        "status": WeaponSystem._status_value(missile),
        "is_alive": missile.is_alive,
        "is_done": missile.is_done,
        "is_success": missile.is_success,
    }


def _record_missile_episode(env, *, seed, missile_uid, launch=True, max_steps=80):
    _seed_env(env, seed)
    if launch:
        parent = env.agents[env.ego_ids[0]]
        env.launch_missile(parent, parent.enemies[0], missile_uid)

    actions_buf = []
    missile_trace = []
    obs_buf = []

    for _ in range(max_steps):
        missile_trace.append(_missile_state_snapshot(env, missile_uid))
        actions = np.array([env.action_space.sample() for _ in range(env.num_agents)])
        actions_buf.append(actions)
        obs, *_ = env.step(actions)
        obs_buf.append(np.array(obs, copy=True))
        missile = env._tempsims.get(missile_uid)
        if missile is not None and missile.is_done:
            break

    missile_trace.append(_missile_state_snapshot(env, missile_uid))
    return {
        "actions": actions_buf,
        "missile_trace": missile_trace,
        "obs": obs_buf,
        "events": _missile_event_snapshot(env),
        "remaining": env._weapon_system.get_remaining_missiles(),
    }


def _replay_missile_episode(env, *, seed, missile_uid, actions_buf, launch=True):
    _seed_env(env, seed)
    if launch:
        parent = env.agents[env.ego_ids[0]]
        env.launch_missile(parent, parent.enemies[0], missile_uid)

    missile_trace = []
    obs_buf = []
    for actions in actions_buf:
        missile_trace.append(_missile_state_snapshot(env, missile_uid))
        obs, *_ = env.step(actions)
        obs_buf.append(np.array(obs, copy=True))

    missile_trace.append(_missile_state_snapshot(env, missile_uid))
    return {
        "missile_trace": missile_trace,
        "obs": obs_buf,
        "events": _missile_event_snapshot(env),
        "remaining": env._weapon_system.get_remaining_missiles(),
    }


def _assert_missile_traces_equal(
    left,
    right,
    *,
    missile_uid=None,
    compare_obs=True,
    compare_remaining=True,
):
    assert len(left["missile_trace"]) == len(right["missile_trace"])
    for step_idx, (a, b) in enumerate(zip(left["missile_trace"], right["missile_trace"])):
        if a is None and b is None:
            continue
        assert a is not None and b is not None, f"missile missing at step {step_idx}"
        assert a["status"] == b["status"], f"status mismatch at step {step_idx}"
        assert a["is_alive"] == b["is_alive"]
        assert a["is_done"] == b["is_done"]
        assert a["is_success"] == b["is_success"]
        assert np.linalg.norm(a["position"] - b["position"]) < 1e-8, (
            f"position mismatch at step {step_idx}"
        )

    left_events = left["events"]
    right_events = right["events"]
    if missile_uid is not None:
        left_events = [event for event in left_events if event[2] == missile_uid]
        right_events = [event for event in right_events if event[2] == missile_uid]
    assert left_events == right_events

    if compare_remaining:
        assert left["remaining"] == right["remaining"]
    if compare_obs:
        assert len(left["obs"]) == len(right["obs"])
        for step_idx, (a, b) in enumerate(zip(left["obs"], right["obs"])):
            assert np.linalg.norm(a - b) < 1e-8, f"obs mismatch at step {step_idx}"


class TestMissileAdapter:

    def test_apply_missile_config_updates_legacy_fields(self):
        missile = MissileSimulator("M0001", "Red", "PN", dt=1 / 12)
        config = MissileConfig(
            flight_time=45.0,
            kill_radius=250.0,
            max_overload=25.0,
            mass=80.0,
            model="PN",
        )
        apply_missile_config(missile, config)
        assert missile._t_max == 45.0
        assert missile._Rc == 250.0
        assert missile._nyz_max == 25.0
        assert missile._m0 == 80.0


class TestWeaponSystem:

    def test_env_has_weapon_system(self):
        env = SingleCombatEnv("1v1/DodgeMissile/Selfplay")
        assert isinstance(env._weapon_system, WeaponSystem)

    def test_launch_missile_via_env(self):
        env = SingleCombatEnv("1v1/DodgeMissile/Selfplay")
        env.seed(0)
        env.reset()
        parent = env.agents[env.ego_ids[0]]
        target = parent.enemies[0]
        missile = env.launch_missile(parent, target, "M0001")
        assert missile.uid == "M0001"
        assert "M0001" in env._tempsims
        assert missile._Rc == env.system_configs.get_missile("PN").kill_radius

    def test_try_launch_missile_success(self):
        env = SingleCombatEnv("1v1/DodgeMissile/Selfplay")
        env.seed(0)
        env.reset()
        parent = env.agents[env.ego_ids[0]]
        target = parent.enemies[0]
        result = env.try_launch_missile(
            parent, target, "M0001",
            check_distance=False,
            check_angle=False,
            check_cooldown=False,
        )
        assert result.success
        assert result.missile is not None
        assert "M0001" in env._tempsims
        assert env._weapon_system.get_remaining_count(parent.uid) == parent.num_missiles - 1

    def test_try_launch_no_missiles(self):
        env = SingleCombatEnv("1v1/DodgeMissile/Selfplay")
        env.seed(0)
        env.reset()
        parent = env.agents[env.ego_ids[0]]
        target = parent.enemies[0]
        env._weapon_system._remaining_missiles[parent.uid] = 0
        result = env.try_launch_missile(
            parent, target, "M0001",
            check_distance=False,
            check_angle=False,
            check_cooldown=False,
        )
        assert not result.success
        assert result.error_code == "NO_MISSILES"

    def test_try_launch_cooldown(self):
        env = SingleCombatEnv("1v1/DodgeMissile/Selfplay")
        env.seed(0)
        env.reset()
        parent = env.agents[env.ego_ids[0]]
        target = parent.enemies[0]
        env._weapon_system._last_shoot_step[parent.uid] = env.current_step
        result = env.try_launch_missile(
            parent, target, "M0001",
            check_distance=False,
            check_angle=False,
            check_cooldown=True,
        )
        assert not result.success
        assert result.error_code == "COOLDOWN"

    def test_try_launch_friendly_target(self):
        env = SingleCombatEnv("1v1/DodgeMissile/Selfplay")
        env.seed(0)
        env.reset()
        parent = env.agents[env.ego_ids[0]]
        partner = env.agents[env.ego_ids[1]] if len(env.ego_ids) > 1 else parent
        result = env.try_launch_missile(
            parent, partner, "M0001",
            check_distance=False,
            check_angle=False,
            check_cooldown=False,
        )
        assert not result.success
        assert result.error_code == "FRIENDLY_TARGET"

    def test_try_launch_weapons_hold(self):
        from envs.JSBSim.systems.command import EngagementRule, set_agent_engagement_rule

        env = SingleCombatEnv("1v1/DodgeMissile/Selfplay")
        env.seed(0)
        env.reset()
        parent = env.agents[env.ego_ids[0]]
        target = parent.enemies[0]
        set_agent_engagement_rule(parent, EngagementRule.WEAPONS_HOLD)
        result = env.try_launch_missile(
            parent, target, "M0001",
            check_distance=False,
            check_angle=False,
            check_cooldown=False,
        )
        assert not result.success
        assert result.error_code == "WEAPONS_HOLD"

    def test_try_launch_out_of_range(self):
        env = SingleCombatEnv("1v1/DodgeMissile/Selfplay")
        env.seed(0)
        env.reset()
        parent = env.agents[env.ego_ids[0]]
        target = parent.enemies[0]
        combat = env.system_configs.get_combat()
        combat.max_attack_distance = 1.0
        result = env.try_launch_missile(parent, target, "M0001", check_angle=False, check_cooldown=False)
        assert not result.success
        assert result.error_code == "OUT_OF_RANGE"

    def test_missile_events_emitted_after_launch(self):
        env = SingleCombatEnv("1v1/DodgeMissile/Selfplay")
        env.seed(0)
        env.reset()

        parent = env.agents[env.ego_ids[0]]
        target = parent.enemies[0]
        env.launch_missile(parent, target, "M0001")

        actions = np.array([env.action_space.sample() for _ in range(env.num_agents)])
        env.step(actions)

        event_types = [event["type"] for event in env._scheduler.event_bus.events]
        assert SimEventType.MISSILE_LAUNCHED.value in event_types

    def test_weapon_system_create_matches_legacy_defaults(self):
        scenario = parse_config("1v1/DodgeMissile/Selfplay")
        from envs.JSBSim.system_configs import load_system_configs

        bundle = load_system_configs(scenario)
        weapon_system = WeaponSystem.from_system_configs(bundle)

        class _Parent:
            uid = "A0100"
            dt = 1 / 12
            color = "Red"
            lon0 = lat0 = alt0 = 0.0

            def get_geodetic(self):
                return np.zeros(3)

            def get_position(self):
                return np.zeros(3)

            def get_velocity(self):
                return np.array([200.0, 0.0, 0.0])

            def get_rpy(self):
                return np.zeros(3)

        class _Target(_Parent):
            uid = "B0100"

        parent = _Parent()
        target = _Target()
        parent.launch_missiles = []
        target.under_missiles = []

        config = bundle.get_missile("PN")
        adapted = create_missile(parent, target, "M0001", config)
        legacy = MissileSimulator.create(parent, target, "M0002", missile_model="PN")

        assert adapted._t_max == legacy._t_max
        assert adapted._Rc == legacy._Rc
        assert adapted._nyz_max == legacy._nyz_max


class TestMissileReplayReproducibility:
    """Gate G3: fixed seed + action replay yields identical missile trajectories."""

    @pytest.mark.parametrize("seed", [0, 7, 42])
    def test_single_combat_missile_replay(self, seed):
        missile_uid = "M0001"
        recorded = _record_missile_episode(
            SingleCombatEnv("1v1/DodgeMissile/Selfplay"),
            seed=seed,
            missile_uid=missile_uid,
        )
        replayed = _replay_missile_episode(
            SingleCombatEnv("1v1/DodgeMissile/Selfplay"),
            seed=seed,
            missile_uid=missile_uid,
            actions_buf=recorded["actions"],
        )
        _assert_missile_traces_equal(recorded, replayed)

    @pytest.mark.parametrize("scenario,seed", [
        ("2v2/ShootMissile/HierarchySelfplay", 0),
        ("3v3/ShootMissile/HierarchySelfplay", 2),
    ])
    def test_multi_combat_missile_replay(self, scenario, seed):
        from envs.JSBSim.envs.multiplecombat_env import MultipleCombatEnv

        missile_uid = "M0001"
        recorded = _record_missile_episode(
            MultipleCombatEnv(scenario),
            seed=seed,
            missile_uid=missile_uid,
        )
        replayed = _replay_missile_episode(
            MultipleCombatEnv(scenario),
            seed=seed,
            missile_uid=missile_uid,
            actions_buf=recorded["actions"],
        )
        _assert_missile_traces_equal(recorded, replayed)

    def test_try_launch_path_replay_matches_force_launch(self):
        """try_launch and launch_missile produce identical dynamics for the scripted missile.

        launch_missile bypasses ammo accounting, so task-level auto launches may diverge
        later in the episode; only compare the scripted missile uid here.
        """
        missile_uid = "M0002"
        seed = 11
        config = "1v1/DodgeMissile/Selfplay"

        recorded_force = _record_missile_episode(
            SingleCombatEnv(config),
            seed=seed,
            missile_uid=missile_uid,
        )

        env_try = SingleCombatEnv(config)
        _seed_env(env_try, seed)
        parent = env_try.agents[env_try.ego_ids[0]]
        result = env_try.try_launch_missile(
            parent,
            parent.enemies[0],
            missile_uid,
            check_distance=False,
            check_angle=False,
            check_cooldown=False,
        )
        assert result.success

        missile_trace = []
        for actions in recorded_force["actions"]:
            missile_trace.append(_missile_state_snapshot(env_try, missile_uid))
            env_try.step(actions)
        missile_trace.append(_missile_state_snapshot(env_try, missile_uid))
        replayed_try = {
            "missile_trace": missile_trace,
            "obs": [],
            "events": _missile_event_snapshot(env_try),
            "remaining": env_try._weapon_system.get_remaining_missiles(),
        }
        _assert_missile_traces_equal(
            recorded_force,
            replayed_try,
            missile_uid=missile_uid,
            compare_obs=False,
            compare_remaining=False,
        )
