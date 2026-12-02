import os
import sys

import numpy as np
import pytest

sys.path.append(os.path.dirname(os.path.dirname(os.path.realpath(__file__))))

from envs.JSBSim.system_configs import CombatConfig
from envs.JSBSim.systems.command import (
    AssignedTask,
    CommandExecutor,
    CommandType,
    EngagementRule,
    get_agent_engagement_rule,
    set_agent_engagement_rule,
    should_allow_rl_shoot,
    validate_launch_engagement,
)


class _Target:
    def __init__(self, uid):
        self.uid = uid
        self.is_alive = True


class TestEngagementPolicy:

    def test_weapons_hold_blocks_launch(self):
        combat = CombatConfig(engagement_rule="WEAPONS_FREE")
        agent = type("Agent", (), {"uid": "A0100", "assigned_target_id": None, "assigned_target": None})()
        set_agent_engagement_rule(agent, EngagementRule.WEAPONS_HOLD)
        error = validate_launch_engagement(agent, combat, _Target("B0100"))
        assert error is not None
        assert error[0] == "WEAPONS_HOLD"

    def test_weapons_tight_requires_assigned_target(self):
        combat = CombatConfig(engagement_rule="WEAPONS_FREE")
        agent = type("Agent", (), {"uid": "A0100", "assigned_target_id": "B0100", "assigned_target": None})()
        set_agent_engagement_rule(agent, EngagementRule.WEAPONS_TIGHT)
        ok = validate_launch_engagement(agent, combat, _Target("B0100"))
        assert ok is None
        blocked = validate_launch_engagement(agent, combat, _Target("B0200"))
        assert blocked is not None
        assert blocked[0] == "WEAPONS_TIGHT"

    def test_command_executor_applies_weapons_free_command(self):
        from envs.JSBSim.system_configs import load_system_configs

        combat = CombatConfig(enable_auto_command_execution=True, enable_action_blender=True)
        bundle = load_system_configs(type("Cfg", (), {"aircraft_configs": {}})(), overrides={"combat": combat.to_dict()})
        executor = CommandExecutor(bundle)
        agent = type(
            "Agent",
            (),
            {
                "uid": "A0200",
                "is_alive": True,
                "assigned_task": AssignedTask.FREE,
                "assigned_target_id": None,
                "assigned_target": None,
                "mission_waypoint": None,
                "formation_role": None,
                "formation": None,
            },
        )()
        set_agent_engagement_rule(agent, EngagementRule.WEAPONS_HOLD)
        executor._apply_pending_commands(
            agent,
            [{"cmd_type": CommandType.WEAPONS_FREE.name, "priority": 5}],
            env=type("Env", (), {"agents": {}, "_tempsims": {}})(),
            ctx=type("Ctx", (), {"info": {}})(),
        )
        assert get_agent_engagement_rule(agent, combat) == EngagementRule.WEAPONS_FREE

    def test_rl_shoot_suppressed_for_attack_task_when_auto_command(self):
        combat = CombatConfig(enable_auto_command_execution=True, enable_rl_shoot_with_auto_command=False)
        agent = type("Agent", (), {"uid": "A0200", "assigned_task": AssignedTask.ATTACK})()
        env = type("Env", (), {"system_configs": type("Bundle", (), {"get_combat": staticmethod(lambda: combat)})()})()
        assert should_allow_rl_shoot(env, agent) is False

    def test_rl_shoot_allowed_when_flag_enabled(self):
        combat = CombatConfig(
            enable_auto_command_execution=True,
            enable_rl_shoot_with_auto_command=True,
        )
        agent = type("Agent", (), {"uid": "A0200", "assigned_task": AssignedTask.ATTACK})()
        env = type("Env", (), {"system_configs": type("Bundle", (), {"get_combat": staticmethod(lambda: combat)})()})()
        assert should_allow_rl_shoot(env, agent) is True


class TestEngagementIntegration:

    def test_command_selfplay_task_assignment_includes_engagement_rule(self):
        from envs.JSBSim.envs.multiplecombat_env import MultipleCombatEnv

        env = MultipleCombatEnv("3v3/ShootMissile/CommandSelfplay")
        env.seed(0)
        env.reset()
        info = env.step([env.action_space.sample() for _ in range(env.num_agents)])[-1]
        assert "task_assignment" in info
        assert "engagement_rule" in info["task_assignment"]["A0200"]
        assert info["task_assignment"]["A0200"]["engagement_rule"] in {
            "WEAPONS_FREE",
            "WEAPONS_HOLD",
            "WEAPONS_TIGHT",
        }

    def test_weapons_hold_on_agent_blocks_launch(self):
        from envs.JSBSim.envs.singlecombat_env import SingleCombatEnv

        env = SingleCombatEnv("1v1/DodgeMissile/Selfplay")
        env.seed(0)
        env.reset()
        parent = env.agents[env.ego_ids[0]]
        target = parent.enemies[0]
        set_agent_engagement_rule(parent, EngagementRule.WEAPONS_HOLD)
        result = env.try_launch_missile(
            parent,
            target,
            "M0001",
            check_distance=False,
            check_angle=False,
            check_cooldown=False,
        )
        assert not result.success
        assert result.error_code == "WEAPONS_HOLD"
