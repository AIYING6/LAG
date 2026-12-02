"""RTB uses a straight current→home segment for map display; guidance is direct apply_rtb."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import MagicMock

import numpy as np

from clustercontrol.avoidance_mission.orchestrator import AvoidanceMissionOrchestrator
from clustercontrol.avoidance_mission.state import AvoidancePhase
from clustercontrol.command_gate import CommandGate
from clustercontrol.types import ClusterDecisionMode
from envs.JSBSim.systems.command.task_assignment import AssignedTask


def test_enter_rtb_plans_direct_return_path():
    agent = SimpleNamespace(
        uid="A0100",
        is_alive=True,
        get_position=lambda: np.array([10000.0, 0.0, 1000.0]),
        get_velocity=lambda: np.array([-50.0, 0.0, 0.0]),
        get_rpy=lambda: np.array([0.0, 0.0, np.pi]),
        assigned_task=None,
        assigned_target=None,
        assigned_target_id=None,
        mission_waypoint=None,
        command_tracking_mode=None,
        departure_point=np.array([0.0, 0.0, 1000.0]),
        departure_heading_rad=0.0,
    )
    combat = SimpleNamespace(
        avoidance_goal_arrival_radius_m=1000.0,
        avoidance_max_threat_exposure_s=5.0,
        formation_target_spacing_m=250.0,
        avoidance_replan_cooldown_steps=0,
        avoidance_safety_margin_m=100.0,
        avoidance_tracking_error_margin_m=50.0,
        avoidance_prediction_horizon_s=0.0,
        avoidance_path_algorithm="weighted_astar",
    )
    env = SimpleNamespace(
        ego_ids=["A0100"],
        agents={"A0100": agent},
        system_configs=SimpleNamespace(get_combat=lambda: combat),
        config=SimpleNamespace(
            avoidance_goal_neu=np.array([10000.0, 0.0, 1000.0]),
            mission_lifecycle={},
        ),
        time_interval=0.2,
    )
    orch = AvoidanceMissionOrchestrator()
    orch.phase = AvoidancePhase.BREACH_COMPLETE
    orch._goal_neu = np.array([10000.0, 0.0, 1000.0])
    # A* must not be consulted for RTB — direct home only.
    orch.path_manager.propose_replan = MagicMock(
        side_effect=AssertionError("RTB must not call A* replan")
    )
    coord = SimpleNamespace(
        command_gate=CommandGate(),
        _departure_points={"A0100": np.array([0.0, 0.0, 1000.0])},
        _phase=None,
        _phases_seen=set(),
        _mission_complete=False,
        _objectives_met=True,
        _replan_count=0,
        _adaptation_events=0,
    )
    ctx = SimpleNamespace(step_index=200, info={})
    orch.post_command(env, ctx, ClusterDecisionMode.SOFTWARE_CLOSED, coord)

    assert orch.phase == AvoidancePhase.RTB
    assert orch._rtb_path is not None and orch._rtb_path.valid
    assert len(orch._rtb_path.waypoints_neu) == 2
    assert orch._rtb_path.reason == "rtb_direct_home"
    assert orch._last_replan_outcome == "rtb_direct_home"
    assert agent.assigned_task == AssignedTask.RTB
    np.testing.assert_allclose(agent.mission_waypoint, [0.0, 0.0, 1000.0])
    state = orch.state_dict(env=env)
    assert state["rtb_path"]["valid"] is True
    assert len(state["rtb_path"]["waypoints"]) == 2
    # Guidance sync must not overwrite the birth-pose waypoint with path slots.
    orch.sync_guidance(env, ctx)
    np.testing.assert_allclose(agent.mission_waypoint, [0.0, 0.0, 1000.0])
