import os
import sys

import numpy as np
import pytest

sys.path.append(os.path.dirname(os.path.dirname(os.path.realpath(__file__))))

from envs.JSBSim.core.scheduler import COORDINATED_PHASE_ORDER, SimulationPhase
from envs.JSBSim.system_configs import CombatConfig
from envs.JSBSim.systems.command import ActionBlender, AssignedTask, CommandExecutor
from envs.JSBSim.systems.path_planning import MissionGuidance


class TestCoordinationUnit:

    def test_action_blender_mixes_rl_and_guidance(self):
        combat = CombatConfig(enable_action_blender=True, action_high_level_weight=0.5)
        blender = ActionBlender(combat)
        rl = np.array([0.0, 0.0, 0.0, 0.5])
        guide = np.array([1.0, 0.5, 1.0, 0.7])
        blended = blender.blend(rl, guide)
        assert blended[0] == pytest.approx(0.5)
        assert blended[3] == pytest.approx(0.6)

    def test_mission_guidance_from_waypoint(self):
        class _Agent:
            def get_position(self):
                return np.array([0.0, 0.0, 1000.0])

            def get_rpy(self):
                return np.array([0.0, 0.0, 0.0])

        agent = _Agent()
        agent.mission_waypoint = np.array([0.0, 5000.0, 1000.0])
        guidance = MissionGuidance(CombatConfig())
        action = guidance.compute_guidance_action(agent)
        assert action is not None
        assert action[0] > 0.0


class TestCoordinationIntegration:

    def test_command_selfplay_exposes_task_assignment(self):
        from envs.JSBSim.envs.multiplecombat_env import MultipleCombatEnv

        env = MultipleCombatEnv("3v3/NoWeapon/CommandSelfplay")
        env.seed(0)
        env.reset()
        assert env.uses_coordinated_pipeline() is True
        info = env.step([env.action_space.sample() for _ in range(env.num_agents)])[-1]
        assert "task_assignment" in info
        assert info["task_assignment"]["A0200"]["assigned_task"] in {
            AssignedTask.FORMATION.value,
            AssignedTask.ATTACK.value,
            AssignedTask.PATROL.value,
            AssignedTask.EVADE.value,
            AssignedTask.RTB.value,
            AssignedTask.FREE.value,
        }

    def test_formation_blender_sets_wingman_waypoint(self):
        from envs.JSBSim.envs.multiplecombat_env import MultipleCombatEnv
        from envs.JSBSim.systems.command import CommandCoordinator

        env = MultipleCombatEnv("3v3/NoWeapon/FormationSelfplay")
        combat = env.system_configs.get_combat()
        combat.enable_action_blender = True
        env._command_coordinator = CommandCoordinator.from_system_configs(env.system_configs)
        env.seed(0)
        env.reset()
        env.step([env.action_space.sample() for _ in range(env.num_agents)])
        wingman = env.agents["A0200"]
        assert getattr(wingman, "mission_waypoint", None) is not None
        assert wingman.assigned_task == AssignedTask.FORMATION


class TestCoordinatedScheduler:

    def test_coordinated_phase_order(self):
        assert COORDINATED_PHASE_ORDER[0] == SimulationPhase.SYSTEMS_UPDATE
        assert SimulationPhase.WEAPON_UPDATE in COORDINATED_PHASE_ORDER
