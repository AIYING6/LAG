import sys
import os

import numpy as np
import pytest

sys.path.append(os.path.dirname(os.path.dirname(os.path.realpath(__file__))))

from envs.JSBSim.core.step_context import StepContext
from envs.JSBSim.envs.multiplecombat_env import MultipleCombatEnv
from envs.JSBSim.system_configs import CombatConfig, load_system_configs
from envs.JSBSim.systems.command import CommandDecisionSystem, CommandType, DecisionCoordinator, EngagementRule
from envs.JSBSim.systems.formation import FormationRole


class _MockLeader:
    def __init__(self, uid="A0100"):
        self.uid = uid
        self.is_alive = True
        self.formation_role = FormationRole.LEADER
        self.formation = type("Formation", (), {"wingmen": [type("W", (), {"uid": "A0200", "is_alive": True})()]})()
        self.enemies = []
        self.num_left_missiles = 2
        self.bloods = 100

    def get_position(self):
        return np.zeros(3)


class _MockEnv:
    time_interval = 0.2


class TestCommandDecisionUnit:

    def test_strategic_evade_on_missile_warning(self):
        leader = _MockLeader()
        env = _MockEnv()
        combat = CombatConfig(enable_command_decision=True, command_decision_interval=0.0)
        bundle = load_system_configs(type("Cfg", (), {"aircraft_configs": {}})(), overrides={"combat": combat.to_dict()})
        system = CommandDecisionSystem(bundle)
        ctx = StepContext(
            env=env,
            step_index=5,
            actions={},
            info={
                "situation": {
                    "A0100": {
                        "threat_level": "critical",
                        "known_enemy_aircraft": ["B0100"],
                        "known_hostile_missiles": ["M0001"],
                        "nearest_enemy_uid": "B0100",
                        "attack_window_open": True,
                    }
                },
                "formation": {"A0100": {"formation_id": "red_a", "role": "LEADER"}},
                "formations": {"red_a": {"wingmen": [{"uid": "A0200", "alive": True}]}},
            },
        )
        result = system.decide(leader, env, ctx)
        assert result.recommended_action == "evade"
        assert any(command.cmd_type == CommandType.BREAK for command in result.commands)

    def test_weapons_hold_limits_to_patrol(self):
        leader = _MockLeader()
        env = _MockEnv()
        combat = CombatConfig(
            enable_command_decision=True,
            command_decision_interval=0.0,
            engagement_rule="WEAPONS_HOLD",
        )
        bundle = load_system_configs(type("Cfg", (), {"aircraft_configs": {}})(), overrides={"combat": combat.to_dict()})
        system = CommandDecisionSystem(bundle)
        ctx = StepContext(
            env=env,
            step_index=1,
            actions={},
            info={
                "situation": {
                    "A0100": {
                        "threat_level": "high",
                        "known_enemy_aircraft": ["B0100"],
                        "known_hostile_missiles": [],
                        "nearest_enemy_uid": "B0100",
                        "attack_window_open": True,
                    }
                },
                "formation": {"A0100": {"formation_id": "red_a", "role": "LEADER"}},
                "formations": {"red_a": {"wingmen": [{"uid": "A0200", "alive": True}]}},
            },
        )
        result = system.decide(leader, env, ctx)
        assert result.recommended_action == "patrol"
        assert not any(command.cmd_type == CommandType.ATTACK for command in result.commands)

    def test_sync_leader_systems_rebinds_after_promotion(self):
        from envs.JSBSim.systems.command import DecisionCoordinator

        leader = _MockLeader(uid="A0100")
        wingman = type("W", (), {"uid": "A0200", "is_alive": True})()
        leader.formation = type("Formation", (), {"wingmen": [wingman]})()

        class _Agent:
            def __init__(self, uid, role, alive=True):
                self.uid = uid
                self.formation_role = role
                self.is_alive = alive

        agents = {
            "A0100": _Agent("A0100", FormationRole.LEADER, alive=False),
            "A0200": _Agent("A0200", FormationRole.LEADER, alive=True),
            "B0100": _Agent("B0100", FormationRole.LEADER, alive=True),
        }
        env = type("Env", (), {"agents": agents, "time_interval": 0.2})()
        combat = CombatConfig(enable_command_decision=True)
        bundle = load_system_configs(type("Cfg", (), {"aircraft_configs": {}})(), overrides={"combat": combat.to_dict()})
        coordinator = DecisionCoordinator(bundle)
        coordinator._systems["A0100"] = CommandDecisionSystem(bundle)
        coordinator._sync_leader_systems(env)

        assert "A0100" not in coordinator._systems
        assert "A0200" in coordinator._systems
        assert "B0100" in coordinator._systems
        assert hasattr(agents["A0200"], "_command_decision_system")


class TestCommandDecisionIntegration:

    def test_3v3_command_info_after_step(self):
        env = MultipleCombatEnv("3v3/NoWeapon/CommandSelfplay")
        env.seed(0)
        env.reset()
        info = env.step([env.action_space.sample() for _ in range(env.num_agents)])[-1]
        assert "command_decision" in info
        assert "commands" in info
        assert "A0100" in info["command_decision"]
        assert info["command_decision"]["A0100"]["recommended_action"] in {
            "patrol", "monitor", "engage", "evade", "defend", "rtb"
        }
        assert info["commands"]["A0200"]["is_leader"] is False

    def test_disabled_skips_command_info(self):
        env = MultipleCombatEnv("3v3/NoWeapon/FormationSelfplay")
        env.seed(0)
        env.reset()
        info = env.step([env.action_space.sample() for _ in range(env.num_agents)])[-1]
        assert "command_decision" not in info
        assert "commands" not in info
