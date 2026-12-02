import os
import sys

import numpy as np
import pytest

sys.path.append(os.path.dirname(os.path.dirname(os.path.realpath(__file__))))

from envs.JSBSim.envs.multiplecombat_env import MultipleCombatEnv


class TestAssessmentAcceptanceEnv:

    def test_3v3_assessment_acceptance_reset_step(self):
        env = MultipleCombatEnv("3v3/NoWeapon/AssessmentAcceptance")
        env.seed(0)
        try:
            env.reset()
            combat = env.system_configs.get_combat()
            assert combat.enable_threat_assessment is True
            assert combat.enable_battlefield_assessment is True
            assert combat.enable_effectiveness_eval is True
            assert env._assessment_coordinator.enabled
            assert env._effectiveness_tracker is not None

            actions = np.array([env.action_space.sample() for _ in range(env.num_agents)])
            _, _, _, _, info = env.step(actions)

            assert "situation" in info
            leader_situation = info["situation"]["A0100"]
            assert "threat_level" in leader_situation
            assert "top_threats" in leader_situation

            assert "battlefield" in info
            assert "Red" in info["battlefield"]
            assert "overall_score" in info["battlefield"]["Red"]
            assert "recommended_phase" in info["battlefield"]["Red"]
            assert "overall_score" in info["battlefield"]["A0100"]

            assert "effectiveness" in info
            assert info["effectiveness"]["schema_version"] == 1
            assert "teams" in info["effectiveness"]
            assert "Red" in info["effectiveness"]["teams"]
        finally:
            env.close()

    def test_assessment_disabled_on_baseline_command_selfplay(self):
        env = MultipleCombatEnv("3v3/NoWeapon/CommandSelfplay")
        env.seed(0)
        try:
            env.reset()
            combat = env.system_configs.get_combat()
            assert combat.enable_threat_assessment is False
            assert combat.enable_battlefield_assessment is False
            assert combat.enable_effectiveness_eval is False
            assert env._effectiveness_tracker is None

            actions = np.array([env.action_space.sample() for _ in range(env.num_agents)])
            _, _, _, _, info = env.step(actions)
            assert "battlefield" not in info
            assert "effectiveness" not in info
        finally:
            env.close()
