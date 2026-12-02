"""Corner-adaptive lookahead and rail-track formation guidance."""

from __future__ import annotations

from types import SimpleNamespace

import numpy as np

from envs.JSBSim.systems.path_planning.avoidance.path_follower import ClusterPathFollower


def _env_with_agents(positions, velocity):
    agents = {}
    ego_ids = []
    for index, position in enumerate(positions):
        uid = f"A0{index + 1}00"
        ego_ids.append(uid)
        agents[uid] = SimpleNamespace(
            is_alive=True,
            get_position=lambda pos=position: np.asarray(pos, dtype=float),
            get_velocity=lambda: np.asarray(velocity, dtype=float),
            mission_waypoint=None,
            _force_polyline_track=False,
            _avoidance_path_target=None,
            _polyline_route=None,
            _polyline_formation_rel=None,
            _polyline_s_leader=None,
            _polyline_s=None,
        )
    return SimpleNamespace(ego_ids=ego_ids, agents=agents), agents


def test_corner_lookahead_shrinks_near_sharp_turn():
    follower = ClusterPathFollower(
        lookahead_time_s=6.0,
        min_lookahead_m=700.0,
        max_lookahead_m=3000.0,
        corner_angle_deg=25.0,
        corner_post_m=250.0,
    )
    path = [
        np.array([0.0, 0.0, 1000.0]),
        np.array([4000.0, 0.0, 1000.0]),
        np.array([4000.0, 4000.0, 1000.0]),
    ]
    env, agents = _env_with_agents([[3200.0, 0.0, 1000.0]], [200.0, 0.0, 0.0])
    agent = agents["A0100"]
    original_pos = agent.get_position().copy()

    targets = follower.update(env, path, formation_type="wedge", spacing_m=250.0)

    assert "A0100" in targets
    diag = follower.diagnostics
    assert diag["corner_guard_active"] is True
    assert diag["applied_lookahead_m"] < diag["base_lookahead_m"]
    assert diag["turn_angle_deg"] >= 80.0
    assert agent._force_polyline_track is True
    assert agent._polyline_route is not None and len(agent._polyline_route) == 3
    assert np.allclose(agent.get_position(), original_pos)
    assert agent.mission_waypoint is not None


def test_straight_path_keeps_large_lookahead():
    follower = ClusterPathFollower(
        lookahead_time_s=6.0,
        min_lookahead_m=700.0,
        max_lookahead_m=3000.0,
    )
    path = [
        np.array([0.0, 0.0, 1000.0]),
        np.array([10000.0, 0.0, 1000.0]),
    ]
    env, agents = _env_with_agents([[1000.0, 0.0, 1000.0]], [160.0, 0.0, 0.0])
    agent = agents["A0100"]

    follower.update(env, path, formation_type="wedge", spacing_m=250.0)
    diag = follower.diagnostics

    assert diag["corner_guard_active"] is False
    assert abs(diag["applied_lookahead_m"] - diag["base_lookahead_m"]) < 1.0e-6
    assert agent._force_polyline_track is True


def test_line_formation_applies_lateral_slot_offsets():
    follower = ClusterPathFollower(lookahead_time_s=6.0, min_lookahead_m=700.0, max_lookahead_m=3000.0)
    path = [
        np.array([0.0, 0.0, 1000.0]),
        np.array([10000.0, 0.0, 1000.0]),
    ]
    env, agents = _env_with_agents(
        [
            [1000.0, 0.0, 1000.0],
            [1000.0, -50.0, 1000.0],
            [1000.0, 50.0, 1000.0],
        ],
        [160.0, 0.0, 0.0],
    )

    targets = follower.update(env, path, formation_type="line", spacing_m=250.0)
    leader = np.asarray(targets["A0100"], dtype=float)
    left = np.asarray(targets["A0200"], dtype=float)
    right = np.asarray(targets["A0300"], dtype=float)

    # Path tangent is +N; line slots are pure lateral (±E).
    assert abs(left[0] - leader[0]) < 1.0
    assert abs(right[0] - leader[0]) < 1.0
    assert left[1] < leader[1] - 200.0
    assert right[1] > leader[1] + 200.0
    assert np.allclose(agents["A0200"]._polyline_formation_rel, [0.0, -250.0, 0.0])
    assert np.allclose(agents["A0300"]._polyline_formation_rel, [0.0, 250.0, 0.0])
    assert agents["A0200"]._polyline_s_leader is agents["A0100"]


def test_member_uids_preserves_leader_order_not_sorted():
    """Leader may not be the lexicographically first uid."""
    follower = ClusterPathFollower(lookahead_time_s=6.0, min_lookahead_m=700.0, max_lookahead_m=3000.0)
    path = [
        np.array([0.0, 0.0, 1000.0]),
        np.array([10000.0, 0.0, 1000.0]),
    ]
    env, agents = _env_with_agents(
        [
            [1000.0, 0.0, 1000.0],
            [1000.0, -50.0, 1000.0],
        ],
        [160.0, 0.0, 0.0],
    )
    # Force member order with A0200 as leader (would sort after A0100).
    targets = follower.update(
        env,
        path,
        formation_type="line",
        spacing_m=250.0,
        member_uids=["A0200", "A0100"],
    )
    leader = np.asarray(targets["A0200"], dtype=float)
    wing = np.asarray(targets["A0100"], dtype=float)
    assert agents["A0100"]._polyline_s_leader is agents["A0200"]
    assert abs(wing[0] - leader[0]) < 1.0
    assert wing[1] < leader[1] - 200.0
