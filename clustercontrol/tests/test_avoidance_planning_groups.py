"""Planning groups: one path per sub-formation / singleton."""

from __future__ import annotations

from types import SimpleNamespace

import numpy as np

from clustercontrol.avoidance_mission.path_manager import AvoidancePathManager
from clustercontrol.avoidance_mission.planning_groups import (
    formation_radius_for_count,
    resolve_avoidance_planning_groups,
)
from clustercontrol.formation_plan_ops import store_formations_plan
from envs.JSBSim.systems.path_planning.avoidance.models import AvoidancePlanResult


class _StubPlanner:
    def __init__(self) -> None:
        self.calls = 0
        self.starts = []

    def plan(self, request):
        self.calls += 1
        start = np.asarray(request.start_neu, dtype=float)
        self.starts.append(start.copy())
        return AvoidancePlanResult(
            algorithm="weighted_astar",
            waypoints_neu=[start, np.asarray(request.goal_neu, dtype=float)],
            valid=True,
            threat_version=int(request.threat_version),
            metadata={"formation_radius_m": float(request.formation_radius_m)},
        )


class _ThreatManager:
    version = 0

    def predicted_zones(self, _horizon: float, **_kwargs):
        return []


def _agent(position):
    return SimpleNamespace(
        is_alive=True,
        get_position=lambda: np.asarray(position, dtype=float),
        get_velocity=lambda: np.array([150.0, 0.0, 0.0]),
        get_rpy=lambda: np.array([0.0, 0.0, 0.0]),
    )


def _combat():
    return SimpleNamespace(
        avoidance_path_algorithm="weighted_astar",
        avoidance_prediction_horizon_s=8.0,
        avoidance_safety_margin_m=200.0,
        avoidance_tracking_error_margin_m=100.0,
        avoidance_grid_resolution_m=400.0,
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


def test_resolve_legacy_fleet_when_no_formation_metadata():
    env = SimpleNamespace(
        ego_ids=["A0100", "A0200", "A0300"],
        agents={uid: _agent([0.0, float(i) * 100.0, 1000.0]) for i, uid in enumerate(["A0100", "A0200", "A0300"])},
        config=SimpleNamespace(formation_type="wedge"),
    )
    groups = resolve_avoidance_planning_groups(env)
    assert len(groups) == 1
    assert groups[0].group_id == "fleet"
    assert groups[0].member_uids == ("A0100", "A0200", "A0300")


def test_resolve_three_singletons_from_formations_plan():
    uids = ["A0100", "A0200", "A0300"]
    env = SimpleNamespace(
        ego_ids=uids,
        agents={uid: _agent([float(i) * 500.0, 0.0, 1000.0]) for i, uid in enumerate(uids)},
        config=SimpleNamespace(formation_type="wedge"),
    )
    store_formations_plan(
        env,
        [
            {"formation_id": f"solo_{uid}", "leader_id": uid, "member_ids": [uid], "formation_type": "wedge"}
            for uid in uids
        ],
    )
    groups = resolve_avoidance_planning_groups(env)
    assert len(groups) == 3
    assert {g.group_id for g in groups} == {f"solo_{uid}" for uid in uids}
    assert all(g.size == 1 for g in groups)


def test_plan_initial_three_singletons_yields_three_paths():
    uids = ["A0100", "A0200", "A0300"]
    agents = {uid: _agent([float(i) * 800.0, float(i) * 200.0, 1000.0]) for i, uid in enumerate(uids)}
    env = SimpleNamespace(
        ego_ids=uids,
        agents=agents,
        system_configs=SimpleNamespace(get_combat=_combat),
        config=SimpleNamespace(formation_type="wedge"),
    )
    store_formations_plan(
        env,
        [
            {"formation_id": f"solo_{uid}", "leader_id": uid, "member_ids": [uid], "formation_type": "wedge"}
            for uid in uids
        ],
    )
    manager = AvoidancePathManager()
    manager.reset(env)
    stub = _StubPlanner()
    manager._planner = stub

    result = manager.plan_initial(
        env,
        agents["A0100"],
        np.array([10000.0, 0.0, 1000.0]),
        _ThreatManager(),
        step=5,
    )

    assert result.valid
    assert stub.calls == 3
    assert len(manager.active_paths) == 3
    state = manager.state_dict()
    assert state["group_count"] == 3
    assert len(state["group_paths"]) == 3
    # Each singleton starts from its own leader position.
    starts = {tuple(np.round(start[:2], 1)) for start in stub.starts}
    assert len(starts) == 3
    # Singleton formation radius collapses to ~0 (before corridor clamps).
    assert formation_radius_for_count(env, 1) == 0.0


def test_path_follower_member_uids_only_guides_subset():
    from envs.JSBSim.systems.path_planning.avoidance.path_follower import ClusterPathFollower

    path = [np.array([0.0, 0.0, 1000.0]), np.array([5000.0, 0.0, 1000.0])]
    agents = {}
    for index, uid in enumerate(["A0100", "A0200", "A0300"]):
        agents[uid] = SimpleNamespace(
            is_alive=True,
            get_position=lambda i=index: np.array([float(i) * 100.0, 0.0, 1000.0]),
            get_velocity=lambda: np.array([160.0, 0.0, 0.0]),
            mission_waypoint=None,
            _force_polyline_track=False,
            _avoidance_path_target=None,
            _polyline_route=None,
            _polyline_formation_rel=None,
            _polyline_s_leader=None,
            _polyline_s=None,
        )
    env = SimpleNamespace(ego_ids=list(agents.keys()), agents=agents)
    follower = ClusterPathFollower()
    targets = follower.update(
        env,
        path,
        formation_type="wedge",
        spacing_m=250.0,
        member_uids=["A0200"],
    )
    assert set(targets.keys()) == {"A0200"}
    assert agents["A0200"].mission_waypoint is not None
    assert agents["A0100"].mission_waypoint is None
    assert agents["A0300"].mission_waypoint is None
