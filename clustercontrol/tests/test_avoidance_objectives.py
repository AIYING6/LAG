"""Avoidance objectives_met = reach goal AND threat exposure budget."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import MagicMock

import numpy as np

from clustercontrol.avoidance_mission.exposure import (
    accumulate_threat_exposure_s,
    any_alive_ego_in_threat,
    objectives_met_avoidance,
)
from clustercontrol.avoidance_mission.orchestrator import AvoidanceMissionOrchestrator
from clustercontrol.avoidance_mission.state import AvoidancePhase
from clustercontrol.command_gate import CommandGate
from clustercontrol.types import ClusterDecisionMode
from envs.JSBSim.systems.path_planning.avoidance.models import (
    AvoidancePlanResult,
    CylindricalThreatZone,
)


def test_objectives_met_requires_reach_and_exposure_budget():
    assert objectives_met_avoidance(
        reached_goal=True, threat_exposure_s=1.0, max_threat_exposure_s=5.0
    )
    assert not objectives_met_avoidance(
        reached_goal=False, threat_exposure_s=0.0, max_threat_exposure_s=5.0
    )
    assert not objectives_met_avoidance(
        reached_goal=True, threat_exposure_s=5.01, max_threat_exposure_s=5.0
    )


def test_accumulate_threat_exposure_episode_clock():
    zone = CylindricalThreatZone(
        source_id="sam",
        center_ne=np.array([0.0, 0.0]),
        radius_m=500.0,
        min_alt_m=0.0,
        max_alt_m=10000.0,
        threat_level=1.0,
    )
    inside = SimpleNamespace(
        is_alive=True,
        get_position=lambda: np.array([10.0, 0.0, 1000.0]),
    )
    outside = SimpleNamespace(
        is_alive=True,
        get_position=lambda: np.array([5000.0, 0.0, 1000.0]),
    )
    env_in = SimpleNamespace(
        ego_ids=["A0100"],
        agents={"A0100": inside},
        time_interval=0.2,
    )
    env_out = SimpleNamespace(
        ego_ids=["A0100"],
        agents={"A0100": outside},
        time_interval=0.2,
    )
    assert any_alive_ego_in_threat(env_in, [zone])
    assert not any_alive_ego_in_threat(env_out, [zone])
    assert accumulate_threat_exposure_s(0.0, env_in, [zone], accumulate=True) == 0.2
    assert accumulate_threat_exposure_s(1.0, env_out, [zone], accumulate=True) == 1.0
    assert accumulate_threat_exposure_s(1.0, env_in, [zone], accumulate=False) == 1.0


def _path_result() -> AvoidancePlanResult:
    return AvoidancePlanResult(
        algorithm="weighted_astar",
        waypoints_neu=[
            np.array([0.0, 0.0, 1000.0]),
            np.array([10000.0, 0.0, 1000.0]),
        ],
        valid=True,
        threat_version=0,
    )


def _make_orch_at_goal(*, exposure_s: float, max_exposure_s: float = 5.0):
    agent = SimpleNamespace(
        uid="A0100",
        is_alive=True,
        get_position=lambda: np.array([10000.0, 0.0, 1000.0]),
        get_velocity=lambda: np.array([0.0, 0.0, 0.0]),
        get_rpy=lambda: np.array([0.0, 0.0, 0.0]),
    )
    combat = SimpleNamespace(
        avoidance_goal_arrival_radius_m=1000.0,
        avoidance_max_threat_exposure_s=max_exposure_s,
        formation_target_spacing_m=250.0,
        avoidance_formation_radius_cap_m=1500.0,
        avoidance_safety_margin_m=100.0,
        avoidance_tracking_error_margin_m=50.0,
    )
    env = SimpleNamespace(
        ego_ids=["A0100"],
        agents={"A0100": agent},
        system_configs=SimpleNamespace(get_combat=lambda: combat),
        config=SimpleNamespace(avoidance_goal_neu=np.array([10000.0, 0.0, 1000.0])),
        time_interval=0.2,
    )
    orch = AvoidanceMissionOrchestrator()
    orch._goal_neu = np.array([10000.0, 0.0, 1000.0])
    orch.phase = AvoidancePhase.PENETRATION
    orch._threat_exposure_s = exposure_s
    orch.path_manager.activate(_path_result(), step=0, count_as_replan=False)
    orch.path_manager._formation_radius = MagicMock(return_value=0.0)
    coord = SimpleNamespace(
        command_gate=CommandGate(),
        _adaptation_events=0,
        _departure_points={"A0100": np.array([0.0, 0.0, 1000.0])},
        _phase=None,
        _phases_seen=set(),
        _mission_complete=False,
        _objectives_met=False,
        _replan_count=0,
    )
    return orch, env, coord


def test_post_command_objectives_met_when_reach_and_budget_ok():
    orch, env, coord = _make_orch_at_goal(exposure_s=1.0, max_exposure_s=5.0)
    ctx = SimpleNamespace(step_index=50, info={})
    orch.post_command(env, ctx, ClusterDecisionMode.SOFTWARE_CLOSED, coord)
    assert coord._objectives_met is True
    assert orch.phase in (AvoidancePhase.BREACH_COMPLETE, AvoidancePhase.RTB)
    state = orch.state_dict(env=env)
    assert state["threat_exposure_s"] == 1.0
    assert state["max_threat_exposure_s"] == 5.0
    assert state["exposure_budget_ok"] is True


def test_post_command_fails_when_exposure_exceeded_at_goal():
    orch, env, coord = _make_orch_at_goal(exposure_s=6.0, max_exposure_s=5.0)
    ctx = SimpleNamespace(step_index=50, info={})
    orch.post_command(env, ctx, ClusterDecisionMode.SOFTWARE_CLOSED, coord)
    assert coord._objectives_met is False
    assert orch.phase == AvoidancePhase.FAILED
    assert orch._failure_reason == "threat_exposure_exceeded"
    state = ctx.info.get("cluster_avoidance") or orch.state_dict(env=env)
    assert state["exposure_budget_ok"] is False
