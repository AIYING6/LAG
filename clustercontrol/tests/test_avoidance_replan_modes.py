"""Avoidance replan behaviour across open / closed / human-in-loop modes."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import MagicMock

import numpy as np

from clustercontrol.avoidance_mission.orchestrator import AvoidanceMissionOrchestrator
from clustercontrol.avoidance_mission.state import AvoidancePhase
from clustercontrol.command_gate import CommandGate
from clustercontrol.types import ClusterDecisionMode
from envs.JSBSim.systems.path_planning.avoidance.models import AvoidancePlanResult


def _result(algorithm: str = "weighted_astar", version: int = 1) -> AvoidancePlanResult:
    return AvoidancePlanResult(
        algorithm=algorithm,
        waypoints_neu=[
            np.array([0.0, 0.0, 1000.0]),
            np.array([5000.0, 2000.0, 1000.0]),
            np.array([10000.0, 0.0, 1000.0]),
        ],
        valid=True,
        threat_version=version,
        metadata={"iterations": 3},
    )


def _make_env():
    leader = SimpleNamespace(
        is_alive=True,
        get_position=lambda: np.array([0.0, 0.0, 1000.0]),
        get_velocity=lambda: np.array([150.0, 0.0, 0.0]),
        get_rpy=lambda: np.array([0.0, 0.0, 0.0]),
    )
    combat = SimpleNamespace(
        avoidance_replan_cooldown_steps=0,
        avoidance_safety_margin_m=100.0,
        avoidance_tracking_error_margin_m=50.0,
        avoidance_prediction_horizon_s=0.0,
        formation_target_spacing_m=250.0,
        avoidance_path_algorithm="weighted_astar",
    )
    return SimpleNamespace(
        ego_ids=["A0100"],
        agents={"A0100": leader},
        system_configs=SimpleNamespace(get_combat=lambda: combat),
        config=SimpleNamespace(avoidance_goal_neu=np.array([10000.0, 0.0, 1000.0])),
    )


def _make_orchestrator() -> AvoidanceMissionOrchestrator:
    orch = AvoidanceMissionOrchestrator()
    orch._goal_neu = np.array([10000.0, 0.0, 1000.0])
    orch.phase = AvoidancePhase.PENETRATION
    orch.path_manager.activate(_result(version=0), step=0, count_as_replan=False)
    orch.path_manager.last_replan_step = -10_000_000
    return orch


def _coordinator():
    return SimpleNamespace(
        command_gate=CommandGate(),
        _adaptation_events=0,
        _departure_points={},
        _phase=None,
        _phases_seen=set(),
        _mission_complete=False,
        _objectives_met=False,
        _replan_count=0,
    )


def _stub_propose(orch, candidate: AvoidancePlanResult, planning_time_ms: float = 3.21):
    def _propose(*_args, **_kwargs):
        orch.path_manager.candidate_path = candidate
        orch.path_manager.candidate_path_version += 1
        orch.path_manager.last_planning_time_ms = planning_time_ms
        return candidate

    orch.path_manager.propose_replan = MagicMock(side_effect=_propose)


def test_open_loop_blocks_runtime_and_force_replan():
    env = _make_env()
    orch = _make_orchestrator()
    coord = _coordinator()
    active_before = orch.path_manager.active_path_version

    orch.path_manager.needs_replan = MagicMock(return_value=True)
    orch.path_manager.propose_replan = MagicMock(side_effect=AssertionError("open_loop must not plan"))

    ctx = SimpleNamespace(step_index=100, info={})
    orch._handle_replan(env, ctx, ClusterDecisionMode.OPEN_LOOP, coord)

    assert orch.path_manager.active_path_version == active_before
    assert orch._last_replan_outcome == "blocked_open_loop"
    assert orch._blocked_runtime_replan_count == 1
    assert orch.path_manager.candidate_path is None

    assert orch.force_replan(env, 120, ClusterDecisionMode.OPEN_LOOP, coord) is False
    assert orch.path_manager.active_path_version == active_before
    assert orch._last_replan_outcome == "blocked_open_loop"


def test_software_closed_activates_candidate_immediately():
    env = _make_env()
    orch = _make_orchestrator()
    coord = _coordinator()
    active_before = orch.path_manager.active_path_version
    candidate = _result(version=2)

    orch.path_manager.needs_replan = MagicMock(return_value=True)
    orch.path_manager.propose_replan = MagicMock(return_value=candidate)

    ctx = SimpleNamespace(step_index=100, info={})
    orch._handle_replan(env, ctx, ClusterDecisionMode.SOFTWARE_CLOSED, coord)

    assert orch.path_manager.active_path_version == active_before + 1
    assert orch.path_manager.active_path is candidate
    assert orch.path_manager.candidate_path is None
    assert orch._last_replan_outcome == "activated"
    assert coord._adaptation_events == 1


def test_human_in_loop_keeps_active_until_approve():
    env = _make_env()
    orch = _make_orchestrator()
    coord = _coordinator()
    active_before = orch.path_manager.active_path_version
    candidate = _result(algorithm="dstar_lite", version=3)

    orch.path_manager.needs_replan = MagicMock(return_value=True)
    _stub_propose(orch, candidate)

    ctx = SimpleNamespace(step_index=100, info={})
    orch._handle_replan(env, ctx, ClusterDecisionMode.HUMAN_IN_LOOP, coord)

    assert orch.phase == AvoidancePhase.REPLAN_PENDING
    assert orch.path_manager.active_path_version == active_before
    assert orch.path_manager.candidate_path is candidate
    assert orch._pending_command_id is not None
    assert orch._last_replan_outcome == "pending_approval"
    pending = coord.command_gate.list_pending()
    assert len(pending) == 1
    detail = pending[0]["detail"]
    assert detail["decision_mode"] == "human_in_loop"
    assert detail["algorithm"] == "dstar_lite"
    assert detail["active_path_version"] == active_before
    assert detail["candidate_path_version"] == 1

    assert orch.approve_replan(orch._pending_command_id, step=110) is True
    assert orch.path_manager.active_path_version == active_before + 1
    assert orch.path_manager.active_path is candidate
    assert orch.path_manager.candidate_path is None
    assert orch._last_replan_outcome == "approved_and_activated"


def test_human_in_loop_reject_clears_candidate_keeps_active():
    env = _make_env()
    orch = _make_orchestrator()
    coord = _coordinator()
    active_before = orch.path_manager.active_path_version
    active_path = orch.path_manager.active_path
    candidate = _result(version=4)

    orch.path_manager.needs_replan = MagicMock(return_value=True)
    _stub_propose(orch, candidate)

    ctx = SimpleNamespace(step_index=100, info={})
    orch._handle_replan(env, ctx, ClusterDecisionMode.HUMAN_IN_LOOP, coord)
    command_id = orch._pending_command_id

    assert orch.reject_replan(command_id) is True
    assert orch.path_manager.active_path_version == active_before
    assert orch.path_manager.active_path is active_path
    assert orch.path_manager.candidate_path is None
    assert orch._pending_command_id is None
    assert orch._last_replan_outcome == "rejected_candidate_cleared"


def test_force_replan_respects_human_in_loop():
    env = _make_env()
    orch = _make_orchestrator()
    coord = _coordinator()
    active_before = orch.path_manager.active_path_version
    candidate = _result(version=5)

    _stub_propose(orch, candidate, planning_time_ms=1.5)

    assert orch.force_replan(env, 50, ClusterDecisionMode.HUMAN_IN_LOOP, coord) is True
    assert orch.path_manager.active_path_version == active_before
    assert orch.path_manager.candidate_path is candidate
    assert orch._last_replan_outcome == "pending_approval"
    assert orch._pending_command_id is not None
