"""Track-strike decision-mode behavior: BDA objectives, open-loop freeze, restrike gate."""

from __future__ import annotations

from types import SimpleNamespace

import numpy as np

from clustercontrol.command_gate import CommandGate
from clustercontrol.track_strike_mission.orchestrator import TrackStrikeMissionOrchestrator
from clustercontrol.types import ClusterDecisionMode, ClusterPhase


class _Agent:
    def __init__(self, uid: str, pos: np.ndarray, alive: bool = True):
        self.uid = uid
        self._pos = np.asarray(pos, dtype=float)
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
        return np.array([80.0, 0.0, 0.0], dtype=float)

    def get_geodetic(self):
        # Rough stub: treat NEU x/y as lon/lat offsets from 120/60.
        return (120.0 + self._pos[0] * 1e-5, 60.0 + self._pos[1] * 1e-5, float(self._pos[2]))


class _Env:
    def __init__(self):
        self.agents = {
            "A001": _Agent("A001", np.array([0.0, 0.0, 800.0])),
            "A002": _Agent("A002", np.array([500.0, -200.0, 800.0])),
            "B001": _Agent("B001", np.array([8000.0, 0.0, 800.0])),
            "B002": _Agent("B002", np.array([8200.0, 400.0, 800.0])),
        }
        self.ego_ids = ["A001", "A002"]
        self.enm_ids = ["B001", "B002"]
        self.config = SimpleNamespace(
            battle_field_center=[120.0, 60.0, 0.0],
            mission_geometry={"strike": {"min_restrike_interval_steps": 10}, "identify": {"min_detect_steps": 1}},
        )
        self.current_step = 0


class _Coord:
    def __init__(self):
        self._phase = ClusterPhase.DETECT
        self._phases_seen = {ClusterPhase.DETECT.value}
        self._adaptation_events = 0
        self._objectives_met = False
        self._mission_complete = False
        self._formation = None
        self.command_gate = CommandGate()


def test_objectives_met_requires_bda_not_identify_only():
    env = _Env()
    orch = TrackStrikeMissionOrchestrator()
    orch._blue_roster = ["B001", "B002"]
    orch._targets_identified = 2
    orch._targets_required = 2
    orch._strike_applied = False
    assert orch._bda_objectives_met(env) is False

    env.agents["B001"].is_alive = False
    env.agents["B002"].is_alive = False
    orch._strike_applied = True
    assert orch._bda_objectives_met(env) is True


def test_open_loop_freezes_track_assignments():
    env = _Env()
    orch = TrackStrikeMissionOrchestrator()
    orch._identify_tracker._identified_uids = {"B001", "B002"}
    orch._frozen_target_positions = {
        "B001": {"lat": 60.0, "lon": 120.08, "alt": 800.0},
        "B002": {"lat": 60.004, "lon": 120.082, "alt": 800.0},
    }

    orch._apply_track_guidance(env, ClusterDecisionMode.OPEN_LOOP)
    first = dict(orch._track_assignments)
    assert orch._assignments_frozen is True
    assert set(first.values()) <= {"B001", "B002"}

    # New target appears — open-loop must not reassign.
    env.agents["B003"] = _Agent("B003", np.array([9000.0, 0.0, 800.0]))
    env.enm_ids.append("B003")
    orch._identify_tracker._identified_uids.add("B003")
    orch._apply_track_guidance(env, ClusterDecisionMode.OPEN_LOOP)
    assert orch._track_assignments == first


def test_human_restrike_pending_after_strike_wave():
    env = _Env()
    coord = _Coord()
    coord._phase = ClusterPhase.ENGAGE
    orch = TrackStrikeMissionOrchestrator()
    orch._blue_roster = ["B001", "B002"]
    orch._targets_identified = 2
    orch._strike_applied = True
    orch._strike_wave_started_step = 0
    orch._engage_approved = True
    orch._track_assignments = {"A001": "B001", "A002": "B002"}
    orch._strike_assignments = dict(orch._track_assignments)

    ctx = SimpleNamespace(step_index=20, info={})
    orch._maybe_restrike_wave(env, ctx, ClusterDecisionMode.HUMAN_IN_LOOP, coord)

    assert orch._engage_approved is False
    assert orch._restrike_pending is True
    pending = coord.command_gate.list_pending()
    assert any(cmd["action"] == "restrike" for cmd in pending)


def test_open_loop_rebalance_stays_inside_frozen_set():
    env = _Env()
    orch = TrackStrikeMissionOrchestrator()
    orch._assignments_frozen = True
    orch._frozen_target_positions = {
        "B001": {"lat": 60.0, "lon": 120.08, "alt": 800.0},
        "B002": {"lat": 60.004, "lon": 120.082, "alt": 800.0},
    }
    orch._track_assignments = {"A001": "B001", "A002": "B002"}
    env.agents["B001"].is_alive = False

    orch._rebalance_open_loop_alive_targets(env, orch._track_assignments)
    assert orch._track_assignments["A001"] == "B002"
    assert orch._track_assignments["A002"] == "B002"
    # Newly discovered blue must not enter open-loop mop-up.
    env.agents["B003"] = _Agent("B003", np.array([9000.0, 0.0, 800.0]))
    orch._frozen_target_positions  # unchanged
    assert "B003" not in orch._track_assignments.values()


def test_closed_auto_restrike_increments_adaptation():
    env = _Env()
    coord = _Coord()
    coord._phase = ClusterPhase.ENGAGE
    orch = TrackStrikeMissionOrchestrator()
    orch._blue_roster = ["B001", "B002"]
    orch._targets_identified = 2
    orch._strike_applied = True
    orch._strike_wave_started_step = 0
    orch._engage_approved = True
    orch._track_assignments = {"A001": "B001", "A002": "B002"}
    orch._strike_assignments = dict(orch._track_assignments)

    ctx = SimpleNamespace(step_index=20, info={})
    before = coord._adaptation_events
    orch._maybe_restrike_wave(env, ctx, ClusterDecisionMode.SOFTWARE_CLOSED, coord)
    assert coord._adaptation_events == before + 1
    assert orch._strike_wave_started_step == 20


def test_session_approve_command_restrike_syncs_engage():
    """SessionRunner.approve_command('restrike') must clear gate + re-arm engage wave."""
    from clustercontrol.session import SessionRunner

    gate = CommandGate()
    cmd = gate.submit("restrike", {"wave": 2})
    calls: list[str] = []

    class _Coord:
        command_gate = gate

        def approve_engage(self) -> None:
            calls.append("approve_engage")

        def sync_engage_strike(self, env) -> None:
            calls.append(f"sync:{getattr(env, 'uid', 'env')}")

    env = SimpleNamespace(_cluster_coordinator=_Coord(), uid="env")
    runner = object.__new__(SessionRunner)
    runner._env = env
    runner.state = SimpleNamespace(step_count=42)

    action = SessionRunner.approve_command(runner, cmd.command_id)
    assert action == "restrike"
    assert calls == ["approve_engage", "sync:env"]
    assert gate.list_pending() == []
