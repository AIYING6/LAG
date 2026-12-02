import os
import sys

import numpy as np
import pytest

sys.path.append(os.path.dirname(os.path.dirname(os.path.realpath(__file__))))

from envs.JSBSim.core.step_context import StepContext
from envs.JSBSim.system_configs import CombatConfig, load_system_configs
from envs.JSBSim.systems.command import (
    CommandRepositionPolicy,
    CommandType,
    TrackingMode,
    compute_tracking_guidance,
    resolve_tracking_mode,
)
from envs.JSBSim.systems.formation import Formation, FormationRole, FormationType
from envs.JSBSim.systems.path_planning import PathPlannerMode, PathPlanningCoordinator


class _Bundle:
    def __init__(self, combat: CombatConfig):
        self._combat = combat

    def get_combat(self) -> CombatConfig:
        return self._combat


class TestCommandPhase3Unit:

    def test_wingman_loss_triggers_reposition_command(self):
        combat = CombatConfig(auto_reposition_enabled=True)
        bundle = load_system_configs(
            type("Cfg", (), {"aircraft_configs": {}})(),
            overrides={"combat": combat.to_dict()},
        )
        policy = CommandRepositionPolicy(bundle)

        class Leader:
            uid = "A0100"
            is_alive = True
            formation_role = FormationRole.LEADER
            formation_id = "red_a"
            formation = None
            assigned_task = "free"

            def get_position(self):
                return np.zeros(3)

            def get_velocity(self):
                return np.array([200.0, 0.0, 0.0])

        class Wingman:
            def __init__(self, uid):
                self.uid = uid
                self.is_alive = True
                self.formation_role = FormationRole.WINGMAN
                self.formation_id = "red_a"
                self.formation = None
                self.formation_leader = None
                self.assigned_task = "free"
                self.mission_waypoint = None

            def get_position(self):
                return np.zeros(3)

        leader = Leader()
        wingman_alive = Wingman("A0200")
        formation = Formation(
            formation_id="red_a",
            leader=leader,
            wingmen=[wingman_alive],
            formation_type=FormationType.LINE_ASTERN,
            spacing=900.0,
        )
        leader.formation = formation
        wingman_alive.formation = formation
        wingman_alive.formation_leader = leader

        env = type(
            "Env",
            (),
            {
                "agents": {"A0100": leader, "A0200": wingman_alive},
                "time_interval": 0.2,
            },
        )()
        ctx = StepContext(
            env=env,
            step_index=3,
            actions={},
            info={
                "formation_events": [
                    {
                        "type": "wingman_lost",
                        "formation_id": "red_a",
                        "uid": "A0300",
                    }
                ],
            },
        )

        actions = policy.apply(env, ctx)
        assert actions
        assert any(action["type"] == "rejoin" for action in actions)
        assert "command_reposition" in ctx.info
        pending = ctx.info["commands"]["A0200"]["pending_commands"]
        assert any(cmd["cmd_type"] == CommandType.REJOIN.name for cmd in pending)

    def test_tracking_mode_switch(self):
        combat = CombatConfig(command_tracking_mode="proportional_nav")

        class Agent:
            uid = "A0100"

            def get_position(self):
                return np.zeros(3)

            def get_velocity(self):
                return np.array([200.0, 0.0, 0.0])

            def get_rpy(self):
                return np.array([0.0, 0.0, 0.0])

        agent = Agent()
        assert resolve_tracking_mode(agent, combat) == TrackingMode.PROPORTIONAL_NAV
        action_pn = compute_tracking_guidance(agent, np.array([5000.0, 1000.0, 0.0]), combat)
        assert action_pn is not None
        assert action_pn.shape == (4,)

        combat.command_tracking_mode = "preset_route"
        action_preset = compute_tracking_guidance(agent, np.array([5000.0, 1000.0, 0.0]), combat)
        assert action_preset is not None
        assert not np.allclose(action_pn, action_preset)

    def test_path_mode_follows_task_plan(self):
        combat = CombatConfig(
            enable_path_planning=True,
            command_path_planning_linkage=True,
        )
        coordinator = PathPlanningCoordinator(_Bundle(combat))

        class Agent:
            uid = "A0100"
            formation_role = FormationRole.LEADER
            formation_leader = None

        agent = Agent()
        ctx = StepContext(
            env=type("Env", (), {"agents": {"A0100": agent}})(),
            step_index=1,
            actions={},
            info={
                "command_decision": {
                    "A0100": {
                        "recommended_action": "engage",
                        "task_plan": {
                            "phases": [{"phase_id": "p1", "name": "attack"}],
                        },
                        "execution_metrics": {"phase_index": 0},
                    }
                }
            },
        )
        mode = coordinator._resolve_planner_mode_from_command(agent, ctx, combat)
        assert mode == PathPlannerMode.THREAT_AVOIDANCE

        ctx.info["command_decision"]["A0100"]["task_plan"]["phases"][0]["name"] = "rtb"
        mode = coordinator._resolve_planner_mode_from_command(agent, ctx, combat)
        assert mode == PathPlannerMode.DIRECT

    def test_formation_emits_wingman_lost_event(self):
        class Dummy:
            uid = "A0300"
            is_alive = False

        class Leader:
            uid = "A0100"
            is_alive = True

        formation = Formation(
            formation_id="red_a",
            leader=Leader(),
            wingmen=[Dummy()],
            formation_type=FormationType.LINE_ASTERN,
        )
        formation.reorganize()
        events = formation.consume_events()
        assert any(event["type"] == "wingman_lost" for event in events)
