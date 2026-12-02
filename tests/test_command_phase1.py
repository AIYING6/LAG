import os
import sys

import numpy as np
import pytest

sys.path.append(os.path.dirname(os.path.dirname(os.path.realpath(__file__))))

from envs.JSBSim.core.step_context import StepContext
from envs.JSBSim.envs.multiplecombat_env import MultipleCombatEnv
from envs.JSBSim.system_configs import CombatConfig, load_system_configs
from envs.JSBSim.systems.command import (
    CommandDecisionSystem,
    CommandType,
    situation_from_info,
)
from envs.JSBSim.systems.formation import FormationRole


class _MockLeader:
    def __init__(self, uid="A0100"):
        self.uid = uid
        self.is_alive = True
        self.formation_role = FormationRole.LEADER
        self.formation = type(
            "Formation",
            (),
            {"wingmen": [type("W", (), {"uid": "A0200", "is_alive": True})()]},
        )()
        self.enemies = []
        self.num_left_missiles = 2
        self.bloods = 100

    def get_position(self):
        return np.zeros(3)


class _MockEnv:
    time_interval = 0.2
    agents = {}


class TestCommandPhase1Unit:

    def test_task_plan_emitted_on_decide(self):
        leader = _MockLeader()
        env = _MockEnv()
        combat = CombatConfig(enable_command_decision=True, command_decision_interval=0.0)
        bundle = load_system_configs(
            type("Cfg", (), {"aircraft_configs": {}})(),
            overrides={"combat": combat.to_dict()},
        )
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
        assert result.task_plan is not None
        plan_dict = result.task_plan.to_dict()
        assert plan_dict["plan_id"].startswith("tp_")
        assert plan_dict["phases"]
        assert plan_dict["total_estimated_duration_s"] > 0.0
        assert result.execution_metrics is not None
        assert result.execution_metrics.phase_index == 0
        assert "task_plan" in result.to_dict()
        assert "execution_metrics" in result.to_dict()

    def test_execution_metrics_update_each_step(self):
        leader = _MockLeader()
        env = _MockEnv()
        combat = CombatConfig(
            enable_command_decision=True,
            command_decision_interval=10.0,
            enable_task_plan_output=True,
        )
        bundle = load_system_configs(
            type("Cfg", (), {"aircraft_configs": {}})(),
            overrides={"combat": combat.to_dict()},
        )
        system = CommandDecisionSystem(bundle)
        base_info = {
            "situation": {
                "A0100": {
                    "threat_level": "none",
                    "known_enemy_aircraft": [],
                    "known_hostile_missiles": [],
                    "attack_window_open": False,
                }
            },
            "formation": {"A0100": {"formation_id": "red_a", "role": "LEADER"}},
            "formations": {"red_a": {"wingmen": [{"uid": "A0200", "alive": True}]}},
        }

        ctx0 = StepContext(env=env, step_index=0, actions={}, info=dict(base_info))
        result0 = system.decide(leader, env, ctx0)
        assert result0.execution_metrics.phase_elapsed_s == pytest.approx(0.0)

        ctx5 = StepContext(env=env, step_index=5, actions={}, info=dict(base_info))
        result5 = system.decide(leader, env, ctx5)
        assert result5.execution_metrics.phase_elapsed_s == pytest.approx(1.0)
        assert result5.execution_metrics.phase_remaining_s < result0.execution_metrics.phase_remaining_s
        assert result5.execution_metrics.plan_progress > 0.0

    def test_build_context_reads_unified_picture(self):
        leader = _MockLeader()
        env = _MockEnv()
        combat = CombatConfig(enable_command_decision=True, command_decision_interval=0.0)
        bundle = load_system_configs(
            type("Cfg", (), {"aircraft_configs": {}})(),
            overrides={"combat": combat.to_dict()},
        )
        system = CommandDecisionSystem(bundle)
        ctx = StepContext(
            env=env,
            step_index=2,
            actions={},
            info={
                "unified_picture": {
                    "A0100": {
                        "schema_version": 1,
                        "tracks": [
                            {
                                "track_id": "t1",
                                "target_uid": "B0100",
                                "contact_type": "aircraft",
                            },
                            {
                                "track_id": "t2",
                                "target_uid": "M0001",
                                "contact_type": "missile",
                            },
                        ],
                        "threat_summary": {
                            "threat_level": "critical",
                            "attack_window_open": True,
                        },
                        "nearest_threat": {
                            "target_uid": "B0100",
                            "range_m": 5000.0,
                        },
                    }
                },
                "formation": {"A0100": {"formation_id": "red_a", "role": "LEADER"}},
                "formations": {"red_a": {"wingmen": [{"uid": "A0200", "alive": True}]}},
            },
        )

        situation = situation_from_info("A0100", ctx)
        assert situation["threat_level"] == "critical"
        assert "B0100" in situation["known_enemy_aircraft"]
        assert "M0001" in situation["known_hostile_missiles"]
        assert situation["nearest_enemy_uid"] == "B0100"

        result = system.decide(leader, env, ctx)
        assert result.recommended_action == "evade"
        assert any(command.cmd_type == CommandType.BREAK for command in result.commands)


class TestCommandPhase1Integration:

    def test_command_selfplay_emits_task_plan(self):
        env = MultipleCombatEnv("3v3/NoWeapon/CommandSelfplay")
        env.seed(0)
        env.reset()
        info = env.step([env.action_space.sample() for _ in range(env.num_agents)])[-1]
        leader = info["command_decision"]["A0100"]
        assert "task_plan" in leader
        assert leader["task_plan"]["phases"]
        assert "execution_metrics" in leader
        assert "command_plans" in info
        plan_id = leader["task_plan"]["plan_id"]
        assert plan_id.startswith("tp_A0100_")
        assert info["command_plans"][plan_id]["leader_uid"] == "A0100"
