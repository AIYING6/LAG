import os
import sys

import numpy as np
import pytest

sys.path.append(os.path.dirname(os.path.dirname(os.path.realpath(__file__))))

from envs.JSBSim.envs.multiplecombat_env import MultipleCombatEnv


class TestCommandPhase2Integration:

    def test_5v5_command_info_after_step(self):
        env = MultipleCombatEnv("5v5/NoWeapon/CommandSelfplay")
        env.seed(0)
        assert env.num_agents == 10
        env.reset()
        info = env.step([env.action_space.sample() for _ in range(env.num_agents)])[-1]

        assert "command_decision" in info
        assert "aircraft_catalog" in info
        assert len(info["aircraft_catalog"]["presets"]) >= 2
        assert len(info["aircraft_catalog"]["agents"]) == 10

        leaders = [
            uid
            for uid, entry in info["command_decision"].items()
            if entry.get("task_plan") is not None
        ]
        assert len(leaders) >= 2, "expected multiple formation leaders with task plans"
        for leader_uid in leaders:
            plan = info["command_decision"][leader_uid]["task_plan"]
            assert plan["plan_id"].startswith(f"tp_{leader_uid}_")
            assert plan["phases"]
            assert "execution_metrics" in info["command_decision"][leader_uid]

        assert len(info.get("command_plans", {})) >= 2

    def test_mixed_fleet_presets_loaded(self):
        env = MultipleCombatEnv("5v5/NoWeapon/CommandMixedFleet")
        env.seed(0)
        env.reset()
        info = env.step([env.action_space.sample() for _ in range(env.num_agents)])[-1]

        catalog = info["aircraft_catalog"]
        assert "fixed_wing" in catalog["presets"]
        assert "rotary_wing" in catalog["presets"]
        assert set(catalog["types_in_scenario"]) == {"fixed_wing", "rotary_wing"}

        red_types = {
            catalog["agents"][uid]["aircraft_type"]
            for uid in catalog["agents"]
            if uid.startswith("A")
        }
        assert red_types == {"fixed_wing", "rotary_wing"}
        assert catalog["agents"]["A0400"]["jsbsim_model"] == "ah1s"
        assert catalog["agents"]["A0100"]["jsbsim_model"] == "f16"

        assert "command_decision" in info
        assert info["command_decision"]["A0100"]["task_plan"] is not None
        assert info["command_decision"]["A0400"]["task_plan"] is not None

    def test_5v5_agent_topology(self):
        env = MultipleCombatEnv("5v5/NoWeapon/CommandSelfplay")
        for agent in env.agents.values():
            assert len(agent.partners) == 4
            assert len(agent.enemies) == 5
        env.close()
