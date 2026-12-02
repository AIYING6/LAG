"""Regression: CommandExecutor must not stomp track-strike guidance algorithms."""

from __future__ import annotations

from types import SimpleNamespace

import numpy as np

from clustercontrol.track_strike_mission.guidance import (
    StrikeTrackingAlgorithm,
    compute_strike_intercept_waypoint,
)
from clustercontrol.track_strike_mission.orchestrator import TrackStrikeMissionOrchestrator
from clustercontrol.types import ClusterDecisionMode
from envs.JSBSim.systems.command.executor import CommandExecutor
from envs.JSBSim.systems.command.task_assignment import AssignedTask


class _Agent:
    def __init__(self, uid: str, pos: np.ndarray, vel: np.ndarray | None = None):
        self.uid = uid
        self._pos = np.asarray(pos, dtype=float)
        self._vel = np.asarray(vel if vel is not None else [80.0, 0.0, 0.0], dtype=float)
        self.is_alive = True
        self.assigned_task = AssignedTask.FREE
        self.assigned_target_id = None
        self.assigned_target = None
        self.mission_waypoint = None
        self.command_tracking_mode = None
        self._patrol_cruise_alt_m = float(pos[2])
        self.formation_role = SimpleNamespace(is_leader=True)
        self.formation = None
        self._command_exec_elapsed = 0.0
        self.launch_missiles = []

    def get_position(self):
        return self._pos.copy()

    def get_velocity(self):
        return self._vel.copy()

    def get_geodetic(self):
        return (120.0 + self._pos[0] * 1e-5, 60.0 + self._pos[1] * 1e-5, float(self._pos[2]))


class _Env:
    def __init__(self, algorithm: str = "pure_pursuit"):
        self.agents = {
            "A001": _Agent("A001", np.array([0.0, 0.0, 800.0])),
            "B001": _Agent("B001", np.array([8000.0, 0.0, 800.0]), vel=np.array([100.0, 40.0, 0.0])),
        }
        self.ego_ids = ["A001"]
        self.enm_ids = ["B001"]
        self.time_interval = 0.2
        self.config = SimpleNamespace(
            cluster_preset="track_strike",
            battle_field_center=[120.0, 60.0, 0.0],
            strike_tracking_algorithm=algorithm,
            mission_geometry={"strike": {}, "identify": {"min_detect_steps": 1}},
        )
        combat = SimpleNamespace(
            cluster_preset="track_strike",
            strike_tracking_algorithm=algorithm,
            enable_auto_command_execution=True,
            command_execution_interval=0.0,
            command_execute_for_leader=True,
            enable_formation_system=False,
            enable_action_blender=False,
            missile_guaranteed_hit=False,
        )
        self.system_configs = SimpleNamespace(get_combat=lambda: combat)


def test_executor_preserves_pure_pursuit_after_orchestrator_track():
    env = _Env(algorithm="pure_pursuit")
    orch = TrackStrikeMissionOrchestrator()
    orch._tracking_algorithm = StrikeTrackingAlgorithm.PURE_PURSUIT
    orch._identify_tracker._identified_uids = {"B001"}
    orch._apply_track_guidance(env, ClusterDecisionMode.SOFTWARE_CLOSED)

    agent = env.agents["A001"]
    expected = compute_strike_intercept_waypoint(
        agent, env.agents["B001"], StrikeTrackingAlgorithm.PURE_PURSUIT
    )
    assert agent.assigned_task == AssignedTask.TRACK
    assert agent.command_tracking_mode == "preset_route"
    assert float(np.linalg.norm(np.asarray(agent.mission_waypoint)[:2] - expected[:2])) < 50.0

    executor = CommandExecutor(env.system_configs)
    ctx = SimpleNamespace(step_index=1, info={"commands": {}})
    # Force interval tick immediately.
    agent._command_exec_elapsed = 1.0
    executor._execute_assigned_tasks(env, ctx)

    assert agent.assigned_task == AssignedTask.TRACK
    assert agent.command_tracking_mode == "preset_route"
    assert float(np.linalg.norm(np.asarray(agent.mission_waypoint)[:2] - expected[:2])) < 50.0
    # Must not have been rewritten to long lead-pursuit ahead of target.
    lead = compute_strike_intercept_waypoint(
        agent, env.agents["B001"], StrikeTrackingAlgorithm.LEAD_PURSUIT
    )
    assert float(np.linalg.norm(np.asarray(agent.mission_waypoint)[:2] - lead[:2])) > 100.0


def test_executor_does_not_demote_open_loop_frozen_attack():
    env = _Env(algorithm="lead_pursuit")
    agent = env.agents["A001"]
    agent.assigned_task = AssignedTask.ATTACK
    agent.assigned_target_id = "B001"
    agent.assigned_target = None  # live target gone; frozen LLA owned by orch
    agent.command_tracking_mode = "fixed_waypoint"
    agent.mission_waypoint = np.array([9000.0, 100.0, 800.0])
    agent._command_exec_elapsed = 1.0

    executor = CommandExecutor(env.system_configs)
    ctx = SimpleNamespace(step_index=2, info={"commands": {}})
    executor._execute_assigned_tasks(env, ctx)

    assert agent.assigned_task == AssignedTask.ATTACK
    assert agent.command_tracking_mode == "fixed_waypoint"
    assert float(agent.mission_waypoint[0]) == 9000.0
