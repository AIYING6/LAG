"""Path manager timing, versions and observability fields."""

from __future__ import annotations

from types import SimpleNamespace

import numpy as np

from clustercontrol.avoidance_mission.path_manager import AvoidancePathManager
from envs.JSBSim.systems.path_planning.avoidance.models import (
    AvoidancePlanResult,
    CylindricalThreatZone,
)


class _StubPlanner:
    def __init__(self) -> None:
        self.calls = 0

    def plan(self, request):
        self.calls += 1
        return AvoidancePlanResult(
            algorithm="dstar_lite",
            waypoints_neu=[
                np.asarray(request.start_neu, dtype=float),
                np.asarray(request.goal_neu, dtype=float),
            ],
            valid=True,
            threat_version=int(request.threat_version),
            metadata={"iterations": self.calls, "changed_cells": max(self.calls - 1, 0)},
        )


class _ThreatManager:
    def __init__(self, version: int = 0) -> None:
        self.version = version

    def predicted_zones(self, _horizon: float, **_kwargs):
        return []


def _env_and_leader():
    leader = SimpleNamespace(
        get_position=lambda: np.array([0.0, 0.0, 1000.0]),
        get_velocity=lambda: np.array([150.0, 0.0, 0.0]),
        get_rpy=lambda: np.array([0.0, 0.0, 0.0]),
        is_alive=True,
    )
    combat = SimpleNamespace(
        avoidance_path_algorithm="dstar_lite",
        avoidance_prediction_horizon_s=8.0,
        avoidance_safety_margin_m=800.0,
        avoidance_tracking_error_margin_m=400.0,
        avoidance_grid_resolution_m=1000.0,
        avoidance_max_iterations=12000,
        avoidance_cruise_speed_mps=160.0,
        avoidance_min_turn_radius_m=1200.0,
        avoidance_max_climb_rate_mps=20.0,
        avoidance_max_descent_rate_mps=25.0,
        avoidance_random_seed=0,
        avoidance_planning_padding_m=10000.0,
        avoidance_replan_cooldown_steps=0,
        formation_target_spacing_m=250.0,
        avoidance_formation_radius_m=None,
        avoidance_formation_radius_cap_m=1500.0,
    )
    env = SimpleNamespace(
        ego_ids=["A0100"],
        agents={"A0100": leader},
        system_configs=SimpleNamespace(get_combat=lambda: combat),
    )
    return env, leader


def test_plan_initial_records_timing_and_versions():
    env, leader = _env_and_leader()
    manager = AvoidancePathManager()
    manager.reset(env)
    stub = _StubPlanner()
    manager._planner = stub
    threats = _ThreatManager(version=0)

    result = manager.plan_initial(env, leader, np.array([8000.0, 0.0, 1000.0]), threats, step=10)

    assert result.valid
    assert stub.calls == 1
    state = manager.state_dict()
    assert state["active_path_version"] == 1
    assert state["candidate_path_version"] == 0
    assert state["initial_path"] is not None
    assert state["planning_success_count"] == 1
    assert state["last_planning_kind"] == "initial"
    assert state["last_planning_status"] == "success"
    assert state["last_planning_time_ms"] >= 0.0
    assert state["last_planning_batch_time_ms"] >= state["last_planning_time_ms"]
    assert state["last_planning_group_count"] == 1
    assert state["initial_planning_time_ms"] == state["last_planning_time_ms"]
    assert result.metadata["planning_kind"] == "initial"
    assert result.metadata["planner_sequence"] == 1
    assert result.metadata["waypoint_count"] == 2


def test_formation_radius_uses_lateral_half_width_not_string_length():
    env, _leader = _env_and_leader()
    # Five aircraft at 900 m spacing must not request ~2700 m radial keep-out.
    env.ego_ids = ["A0100", "A0200", "A0300", "A0400", "A0500"]
    env.agents = {
        uid: type("A", (), {"is_alive": True})()
        for uid in env.ego_ids
    }
    env.system_configs.get_combat().formation_target_spacing_m = 900.0
    env.system_configs.get_combat().avoidance_formation_radius_cap_m = 1500.0
    env.system_configs.get_combat().avoidance_formation_radius_m = None

    radius = AvoidancePathManager._formation_radius(env)
    assert radius == 1500.0  # ceil(4/2)*900 = 1800, capped at 1500


def test_clamp_margins_keeps_endpoints_outside_threat():
    start = np.array([0.0, 0.0, 1000.0])
    goal = np.array([12000.0, 0.0, 1000.0])
    zones = [
        CylindricalThreatZone(
            source_id="mid",
            center_ne=np.array([6000.0, 500.0]),
            radius_m=2500.0,
            min_alt_m=0.0,
            max_alt_m=3000.0,
        )
    ]
    formation, safety, tracking = AvoidancePathManager._clamp_margins_for_endpoints(
        formation_radius_m=2700.0,
        safety_margin_m=800.0,
        tracking_error_margin_m=400.0,
        start_neu=start,
        goal_neu=goal,
        threat_zones=zones,
    )
    assert formation + safety + tracking < 2700.0 + 800.0 + 400.0
    total = formation + safety + tracking
    assert zones[0].clearance_m(start, total) >= -1.0e-6
    assert zones[0].clearance_m(goal, total) >= -1.0e-6


def test_build_request_includes_workspace_from_operational_bbox():
    env, leader = _env_and_leader()
    # ~20 km × 20 km box centered at (120E, 60N); env origin matches center.
    env.center_lon = 120.0
    env.center_lat = 60.0
    env.center_alt = 0.0
    env.config = SimpleNamespace(
        operational_bbox={
            "min_lon": 119.9,
            "max_lon": 120.1,
            "min_lat": 59.9,
            "max_lat": 60.1,
        }
    )
    manager = AvoidancePathManager()
    manager.reset(env)
    captured = {}

    class _CapturePlanner:
        def plan(self, request):
            captured["request"] = request
            return AvoidancePlanResult(
                algorithm="weighted_astar",
                waypoints_neu=[request.start_neu, request.goal_neu],
                valid=True,
                threat_version=request.threat_version,
            )

    manager._planner = _CapturePlanner()
    manager.plan_initial(env, leader, np.array([5000.0, 0.0, 1000.0]), _ThreatManager(), step=1)

    request = captured["request"]
    assert request.workspace_min_ne is not None
    assert request.workspace_max_ne is not None
    assert request.workspace_bbox_lla is not None
    assert request.geo_origin_lla is not None
    assert request.workspace_min_ne[0] < 0.0 < request.workspace_max_ne[0]
    assert request.workspace_min_ne[1] < 0.0 < request.workspace_max_ne[1]
    # Inscribed NEU box is slightly smaller than the lat/lon rectangle (~0.1°).
    assert request.workspace_max_ne[0] > 7000.0
    assert request.workspace_max_ne[1] > 3500.0
    assert request.workspace_bbox_lla['min_lat'] == 59.9


def test_propose_replan_keeps_planner_and_increments_candidate_version():
    env, leader = _env_and_leader()
    manager = AvoidancePathManager()
    manager.reset(env)
    stub = _StubPlanner()
    manager._planner = stub
    threats = _ThreatManager(version=0)

    manager.plan_initial(env, leader, np.array([8000.0, 0.0, 1000.0]), threats, step=1)
    planner_id = id(manager._planner)
    threats.version = 1
    candidate = manager.propose_replan(env, leader, np.array([8000.0, 0.0, 1000.0]), threats, step=20)

    assert candidate.valid
    assert id(manager._planner) == planner_id
    assert stub.calls == 2
    assert manager.active_path_version == 1
    assert manager.candidate_path_version == 1
    assert manager.candidate_path is candidate
    assert manager.last_planning_kind == "replan"
    assert manager.last_replan_time_ms == manager.last_planning_time_ms
    assert candidate.metadata["planning_kind"] == "replan"
    assert candidate.metadata["planner_sequence"] == 2
    assert manager.last_planning_group_count == 1
    assert manager.last_planning_batch_time_ms >= manager.last_planning_time_ms

    manager.reject_candidate()
    assert manager.candidate_path is None
    assert manager.active_path_version == 1


def test_clamp_margins_keeps_visible_threat_gap_open():
    """Soft margins must not seal a map-visible gap between hard cylinders."""
    radius = 3000.0
    edge_gap = 2000.0
    half = radius + edge_gap / 2.0
    threats = [
        CylindricalThreatZone(
            source_id="t1",
            center_ne=np.array([5000.0, -half]),
            radius_m=radius,
            min_alt_m=-1000.0,
            max_alt_m=20000.0,
        ),
        CylindricalThreatZone(
            source_id="t2",
            center_ne=np.array([5000.0, half]),
            radius_m=radius,
            min_alt_m=-1000.0,
            max_alt_m=20000.0,
        ),
    ]
    formation, safety, tracking = AvoidancePathManager._clamp_margins_for_corridors(
        formation_radius_m=250.0,
        safety_margin_m=800.0,
        tracking_error_margin_m=400.0,
        threat_zones=threats,
        grid_resolution_m=1000.0,
    )
    effective = formation + safety + tracking
    assert edge_gap - 2.0 * effective > 100.0
    assert effective < 1450.0


def test_replan_interval_defers_only_non_emergency_block(monkeypatch):
    """Fresh moving-threat versions cannot cause planner churn far ahead."""
    env, leader = _env_and_leader()
    combat = env.system_configs.get_combat()
    combat.avoidance_replan_min_interval_steps = 30
    combat.avoidance_replan_emergency_lookahead_m = 800.0
    combat.avoidance_replan_lookahead_m = 5000.0
    manager = AvoidancePathManager()
    manager.reset(env)
    manager.active_path = AvoidancePlanResult(
        algorithm="weighted_astar",
        waypoints_neu=[
            np.array([0.0, 0.0, 1000.0]),
            np.array([1500.0, 0.0, 1000.0]),
            np.array([3000.0, 0.0, 1000.0]),
        ],
        valid=True,
        threat_version=0,
    )
    manager.active_paths = {"fleet": manager.active_path}
    manager.group_snapshots = {"fleet": {"leader_id": "A0100", "member_ids": ["A0100"]}}
    manager.last_activation_step = 100
    threats = _ThreatManager(version=1)

    calls = iter([True, False])  # First segment is clear; second is 1.5 km away.
    monkeypatch.setattr(
        "clustercontrol.avoidance_mission.path_manager.segment_is_safe",
        lambda *_args, **_kwargs: next(calls),
    )
    assert manager.needs_replan(env, threats, step=110) is False
    assert manager.last_replan_check["reason"] == "min_interval_non_emergency"
    assert manager.last_replan_check["nearest_block_distance_m"] == 1500.0

    calls = iter([True, False])
    monkeypatch.setattr(
        "clustercontrol.avoidance_mission.path_manager.segment_is_safe",
        lambda *_args, **_kwargs: next(calls),
    )
    assert manager.needs_replan(env, threats, step=130) is True


def test_replan_interval_does_not_defer_emergency_block(monkeypatch):
    env, _leader = _env_and_leader()
    combat = env.system_configs.get_combat()
    combat.avoidance_replan_min_interval_steps = 30
    combat.avoidance_replan_emergency_lookahead_m = 800.0
    manager = AvoidancePathManager()
    manager.reset(env)
    manager.active_path = AvoidancePlanResult(
        algorithm="weighted_astar",
        waypoints_neu=[np.array([0.0, 0.0, 1000.0]), np.array([1500.0, 0.0, 1000.0])],
        valid=True,
        threat_version=0,
    )
    manager.active_paths = {"fleet": manager.active_path}
    manager.group_snapshots = {"fleet": {"leader_id": "A0100", "member_ids": ["A0100"]}}
    manager.last_activation_step = 100
    monkeypatch.setattr(
        "clustercontrol.avoidance_mission.path_manager.segment_is_safe",
        lambda *_args, **_kwargs: False,
    )

    assert manager.needs_replan(env, _ThreatManager(version=1), step=101) is True
    assert manager.last_replan_check["nearest_block_distance_m"] == 0.0


def test_distant_dynamic_threat_does_not_trigger_global_replan():
    """Blue movement far from the formation must not churn the active route."""
    env, _leader = _env_and_leader()
    combat = env.system_configs.get_combat()
    combat.avoidance_replan_lookahead_m = 5000.0
    combat.avoidance_dynamic_replan_trigger_distance_m = 2500.0
    manager = AvoidancePathManager()
    manager.reset(env)
    manager.active_path = AvoidancePlanResult(
        algorithm="weighted_astar",
        waypoints_neu=[np.array([0.0, 0.0, 1000.0]), np.array([3000.0, 0.0, 1000.0])],
        valid=True,
        threat_version=0,
    )
    manager.active_paths = {"fleet": manager.active_path}
    manager.group_snapshots = {"fleet": {"leader_id": "A0100", "member_ids": ["A0100"]}}

    class _DistantDynamicThreats(_ThreatManager):
        def predicted_zones(self, _horizon: float, **_kwargs):
            return [
                CylindricalThreatZone(
                    source_id="enemy:B0100",
                    center_ne=np.array([10_000.0, 0.0]),
                    radius_m=800.0,
                    min_alt_m=0.0,
                    max_alt_m=3000.0,
                    is_dynamic=True,
                )
            ]

    assert manager.needs_replan(env, _DistantDynamicThreats(version=1), step=100) is False
    assert manager.last_replan_check["reason"] == "active_path_still_safe"
