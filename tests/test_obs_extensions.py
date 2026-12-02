import os
import sys

import numpy as np
import pytest

sys.path.append(os.path.dirname(os.path.dirname(os.path.realpath(__file__))))

from envs.JSBSim.tasks.obs_extensions import (
    COMMAND_OBS_DIM,
    FORMATION_OBS_DIM,
    SITUATION_OBS_DIM,
    extra_obs_dims,
    fill_command_obs,
    fill_formation_obs,
    fill_situation_obs,
)


class TestObsExtensions:

    def test_extra_obs_dims(self):
        assert extra_obs_dims(False, False) == 0
        assert extra_obs_dims(True, False) == SITUATION_OBS_DIM
        assert extra_obs_dims(False, True) == FORMATION_OBS_DIM
        assert extra_obs_dims(True, True) == SITUATION_OBS_DIM + FORMATION_OBS_DIM
        assert extra_obs_dims(False, False, True) == COMMAND_OBS_DIM
        assert extra_obs_dims(True, True, True) == (
            SITUATION_OBS_DIM + FORMATION_OBS_DIM + COMMAND_OBS_DIM
        )

    def test_formation_obs_from_env(self):
        from envs.JSBSim.envs.multiplecombat_env import MultipleCombatEnv

        env = MultipleCombatEnv("3v3/NoWeapon/FormationSelfplay")
        env.seed(0)
        env.reset()
        base_len = 9 + (env.num_agents - 1) * 6
        assert env.observation_space.shape[0] == base_len + FORMATION_OBS_DIM
        actions = np.array([env.action_space.sample() for _ in range(env.num_agents)])
        _, _, _, _, info = env.step(actions)
        env._step_info = info
        obs = env.get_obs()
        role_idx = base_len
        assert obs["A0100"][role_idx] == 1.0
        assert obs["A0200"][role_idx] == 0.5

    def test_command_obs_space(self):
        from envs.JSBSim.envs.multiplecombat_env import MultipleCombatEnv

        env = MultipleCombatEnv("3v3/NoWeapon/CommandSelfplay")
        env.seed(0)
        env.reset()
        base_len = 9 + (env.num_agents - 1) * 6
        expected = base_len + SITUATION_OBS_DIM + FORMATION_OBS_DIM + COMMAND_OBS_DIM
        assert env.observation_space.shape[0] == expected

    def test_fill_helpers_use_step_info(self):
        from envs.JSBSim.envs.multiplecombat_env import MultipleCombatEnv

        env = MultipleCombatEnv("3v3/NoWeapon/SensorSelfplay")
        env.seed(0)
        env.reset()
        norm_obs = np.zeros(30)
        env._step_info = {
            "situation": {
                "A0100": {
                    "threat_level": "high",
                    "nearest_enemy_range_m": 10000.0,
                    "attack_window_open": True,
                    "known_hostile_missiles": ["M0001"],
                }
            },
            "formation": {
                "A0100": {"role": "LEADER", "in_formation": True, "deviation_m": 100.0},
            },
            "commands": {
                "A0200": {
                    "is_leader": False,
                    "pending_commands": [{"cmd_type": "ATTACK", "target_id": "B0100"}],
                }
            },
            "task_assignment": {
                "A0200": {
                    "assigned_task": "attack",
                    "assigned_target_id": "B0100",
                    "has_waypoint": True,
                }
            },
        }
        offset = fill_situation_obs(env, "A0100", norm_obs, 10)
        assert offset == 10 + SITUATION_OBS_DIM
        assert norm_obs[11] == 0.75
        assert norm_obs[12] == pytest.approx(0.2)
        assert norm_obs[13] == 1.0

        offset = fill_formation_obs(env, "A0100", norm_obs, offset)
        assert offset == 10 + SITUATION_OBS_DIM + FORMATION_OBS_DIM
        assert norm_obs[15] == 1.0
        assert norm_obs[16] == 1.0

        offset = fill_command_obs(env, "A0200", norm_obs, offset)
        assert offset == 10 + SITUATION_OBS_DIM + FORMATION_OBS_DIM + COMMAND_OBS_DIM
        assert norm_obs[offset - 4] == 0.0
        assert norm_obs[offset - 3] == 1.0
        assert norm_obs[offset - 2] == 1.0
        assert norm_obs[offset - 1] == 1.0
        assert norm_obs[offset] == 1.0
