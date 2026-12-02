"""Unit tests for track-strike assignment stability and lead pursuit."""

from __future__ import annotations

import numpy as np


class _Agent:
    def __init__(self, uid: str, pos: np.ndarray, vel: np.ndarray | None = None, alive: bool = True):
        self.uid = uid
        self._pos = np.asarray(pos, dtype=float)
        self._vel = np.asarray(vel if vel is not None else [80.0, 0.0, 0.0], dtype=float)
        self.is_alive = alive
        self.assigned_task = None
        self.assigned_target_id = None
        self.assigned_target = None
        self.mission_waypoint = None
        self.command_tracking_mode = None
        self._patrol_cruise_alt_m = float(pos[2])

    def get_position(self):
        return self._pos.copy()

    def get_velocity(self):
        return self._vel.copy()


class _Env:
    def __init__(self, agents: dict[str, _Agent], ego_ids: list[str] | None = None):
        self.agents = agents
        self.ego_ids = ego_ids or ["A001", "A002"]
        self.enm_ids = ["B001", "B002"]


def test_lead_pursuit_waypoint_is_ahead_of_target():
    from envs.JSBSim.systems.command.tracking_modes import compute_lead_pursuit_waypoint

    target = _Agent("B001", np.array([5000.0, 0.0, 6100.0]), np.array([100.0, 20.0, 0.0]))
    agent = _Agent("A001", np.array([0.0, 0.0, 6100.0]), np.array([120.0, 0.0, 0.0]))
    wp = compute_lead_pursuit_waypoint(agent, target)
    assert float(wp[0]) > float(target.get_position()[0])
    assert abs(float(wp[2]) - 6100.0) < 1.0


def test_lead_pursuit_keeps_cruise_altitude_against_low_target():
    from envs.JSBSim.systems.command.tracking_modes import compute_lead_pursuit_waypoint

    target = _Agent("B001", np.array([5000.0, 0.0, 20.0]), np.array([80.0, 0.0, -30.0]))
    agent = _Agent("A001", np.array([0.0, 0.0, 800.0]), np.array([120.0, 0.0, 0.0]))
    wp = compute_lead_pursuit_waypoint(agent, target)
    assert float(wp[2]) >= 500.0
    assert abs(float(wp[2]) - 800.0) < 1.0


def test_post_launch_breakaway_leaves_terminal_chase_to_missile():
    from envs.JSBSim.systems.command.tracking_modes import (
        active_outbound_missile,
        compute_post_launch_breakaway_waypoint,
    )

    class _Missile:
        def __init__(self, target):
            self.is_alive = True
            self.target_aircraft = target

    target = _Agent("B001", np.array([5000.0, 0.0, 20.0]))
    agent = _Agent("A001", np.array([0.0, 0.0, 800.0]), np.array([120.0, 0.0, 0.0]))
    agent.launch_missiles = [_Missile(target)]

    assert active_outbound_missile(agent, target) is not None
    wp = compute_post_launch_breakaway_waypoint(agent, target)
    assert abs(float(wp[2]) - 800.0) < 1.0
    horiz = float(np.linalg.norm(wp[:2] - agent.get_position()[:2]))
    assert horiz > 1000.0


def test_tracking_guidance_climbs_when_below_cruise():
    from envs.JSBSim.systems.command.tracking_modes import compute_tracking_guidance

    class _Combat:
        mission_guidance_heading_gain = 1.2
        mission_guidance_altitude_gain = 0.8
        mission_guidance_altitude_scale = 1000.0
        mission_guidance_throttle = 0.7

    class _Jet(_Agent):
        model = "f16"

        def get_rpy(self):
            return (0.05, -0.02, 0.0)

        def get_property_value(self, _prop):
            return 110.0

        def get_geodetic(self):
            return [120.0, 60.0, float(self._pos[2])]

    agent = _Jet("A001", np.array([0.0, 0.0, 200.0]), np.array([110.0, 10.0, -5.0]))
    agent.command_tracking_mode = "proportional_nav"
    out = compute_tracking_guidance(
        agent,
        np.array([4000.0, 500.0, 800.0]),
        _Combat(),
        pn_gain=4.0,
    )
    assert out is not None
    # Negative FCS elevator = nose-up climb for jet_elevator_cmd(positive climb).
    assert float(out[1]) < -0.05
    assert abs(float(out[0])) <= 0.18 + 1e-6


def test_proportional_nav_does_not_saturate_full_bank_off_boresight():
    """Regression: old PN used clip(N*sin(err), ±1) → 乱飞 at modest bearing errors."""
    from envs.JSBSim.systems.command.tracking_modes import compute_tracking_guidance

    class _Combat:
        mission_guidance_heading_gain = 1.2
        mission_guidance_throttle = 0.7

    class _Jet(_Agent):
        model = "f16"

        def get_rpy(self):
            return (0.0, 0.0, 0.0)  # nose north

        def get_property_value(self, _prop):
            return 120.0

        def get_geodetic(self):
            return [120.0, 60.0, float(self._pos[2])]

    # Target ~45° off nose, level cruise — must not command ±1 bank.
    agent = _Jet("A001", np.array([0.0, 0.0, 800.0]), np.array([120.0, 0.0, 0.0]))
    agent.command_tracking_mode = "proportional_nav"
    agent._patrol_cruise_alt_m = 800.0
    out = compute_tracking_guidance(
        agent,
        np.array([4000.0, 4000.0, 800.0]),
        _Combat(),
        pn_gain=3.0,
    )
    assert out is not None
    assert abs(float(out[0])) <= 0.55 + 1e-6


def test_rotary_proportional_nav_differs_from_preset_route():
    """Track-strike PN must not collapse to the same rotary pursuit bank."""
    from envs.JSBSim.systems.command.tracking_modes import compute_tracking_guidance

    class _Combat:
        mission_guidance_heading_gain = 1.2
        mission_guidance_rotary_throttle = 0.72

    class _Heli(_Agent):
        model = "ah1s"
        aircraft_type = "rotary_wing"

        def get_rpy(self):
            return (0.0, 0.0, 0.0)

        def get_property_value(self, _prop):
            return 55.0

        def set_property_value(self, _prop, _value):
            return None

        def get_geodetic(self):
            return [120.0, 60.0, float(self._pos[2])]

    wp = np.array([3000.0, 3000.0, 800.0])
    pursuit = _Heli("A001", np.array([0.0, 0.0, 800.0]), np.array([55.0, 0.0, 0.0]))
    pursuit.command_tracking_mode = "preset_route"
    pursuit._patrol_cruise_alt_m = 800.0
    pn = _Heli("A002", np.array([0.0, 0.0, 800.0]), np.array([55.0, 0.0, 0.0]))
    pn.command_tracking_mode = "proportional_nav"
    pn._patrol_cruise_alt_m = 800.0
    out_p = compute_tracking_guidance(pursuit, wp, _Combat())
    out_n = compute_tracking_guidance(pn, wp, _Combat())
    assert out_p is not None and out_n is not None
    assert abs(float(out_n[0])) <= 0.20 + 1e-6
    assert abs(float(out_p[0])) <= 0.15 + 1e-6
    # Off-boresight: PN gets a higher SFD bank ceiling than pursuit.
    assert abs(float(out_n[0])) > abs(float(out_p[0])) + 1e-3


def test_track_assignments_remain_stable():
    from clustercontrol.track_strike_mission.orchestrator import TrackStrikeMissionOrchestrator
    from clustercontrol.types import ClusterDecisionMode
    from envs.JSBSim.systems.command.task_assignment import AssignedTask

    env = _Env(
        {
            "A001": _Agent("A001", np.array([0.0, 0.0, 6100.0])),
            "A002": _Agent("A002", np.array([500.0, -800.0, 6100.0])),
            "B001": _Agent("B001", np.array([8000.0, -500.0, 6100.0]), np.array([-40.0, 10.0, 0.0])),
            "B002": _Agent("B002", np.array([8200.0, 700.0, 6100.0]), np.array([-35.0, -5.0, 0.0])),
        }
    )
    orch = TrackStrikeMissionOrchestrator()
    orch._track_assignments = {"A001": "B001", "A002": "B002"}
    orch._identify_tracker._identified_uids = {"B001", "B002"}

    orch._apply_track_guidance(env, ClusterDecisionMode.SOFTWARE_CLOSED)
    first = dict(orch._track_assignments)

    orch._apply_track_guidance(env, ClusterDecisionMode.SOFTWARE_CLOSED)
    second = dict(orch._track_assignments)

    assert first == second == {"A001": "B001", "A002": "B002"}
    assert env.agents["A001"].assigned_task == AssignedTask.TRACK
    assert env.agents["A001"].assigned_target_id == "B001"
    assert env.agents["A001"].mission_waypoint is not None


def test_strike_assignments_inherit_track_mapping():
    from clustercontrol.track_strike_mission.orchestrator import TrackStrikeMissionOrchestrator
    from clustercontrol.types import ClusterDecisionMode
    from envs.JSBSim.systems.command.task_assignment import AssignedTask

    env = _Env(
        {
            "A001": _Agent("A001", np.array([0.0, 0.0, 6100.0])),
            "A002": _Agent("A002", np.array([500.0, -800.0, 6100.0])),
            "B001": _Agent("B001", np.array([8000.0, -500.0, 6100.0])),
            "B002": _Agent("B002", np.array([8200.0, 700.0, 6100.0])),
        }
    )

    class _Coord:
        _phase = None

    orch = TrackStrikeMissionOrchestrator()
    orch._track_assignments = {"A001": "B001", "A002": "B002"}
    coord = _Coord()

    orch._apply_strike_assignments(env, coord, ClusterDecisionMode.SOFTWARE_CLOSED)
    assert orch._strike_assignments == {"A001": "B001", "A002": "B002"}
    assert env.agents["A001"].assigned_task == AssignedTask.ATTACK

    env.agents["B002"].is_alive = False
    orch._apply_strike_assignments(env, coord, ClusterDecisionMode.SOFTWARE_CLOSED)
    assert orch._strike_assignments["A001"] == "B001"
    assert orch._strike_assignments["A002"] == "B001"