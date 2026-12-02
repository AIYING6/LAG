"""Search identify counting."""

import numpy as np

from clustercontrol.search_identify import (
    SearchIdentifyTracker,
    blue_target_count,
    count_identified_blue_aircraft,
    objectives_met,
    targets_required,
)


class _Agent:
    color = "Blue"


class _Env:
    enm_ids = ["B0100", "B0200"]
    agents = {"B0100": _Agent(), "B0200": _Agent()}
    ego_ids = ["A0100"]
    config = type(
        "Cfg",
        (),
        {"mission_geometry": {"identify": {"track_confirm_steps": 1, "require_all": True}}},
    )()


def test_objectives_met_requires_coverage_and_all_targets():
    assert objectives_met(0.9, 0, targets_required=2) is False
    assert objectives_met(0.5, 2, targets_required=2) is False
    assert objectives_met(0.85, 1, targets_required=2) is False
    assert objectives_met(0.85, 2, targets_required=2) is True


def test_targets_required_all_blues_by_default():
    assert blue_target_count(_Env()) == 2
    assert targets_required(_Env()) == 2


def test_confirmed_track_counts_as_identified_immediately():
    from clustercontrol.search_identify import SearchIdentifyTracker

    class _Agent:
        color = "blue"
        is_alive = True
        aircraft_type = "fighter"

    class _Env:
        enm_ids = ["B001"]
        ego_ids = ["A001"]
        agents = {"B001": _Agent()}

    tracker = SearchIdentifyTracker()
    tracker.reset(_Env())
    info = {
        "unified_picture": {
            "A001": {
                "tracks": [
                    {
                        "target_uid": "B001",
                        "classification": "UNKNOWN",
                        "quality": "CONFIRMED",
                        "sources": ["RADAR"],
                    }
                ]
            }
        }
    }
    count = tracker.update(info, _Env())
    assert count == 1
    assert "B001" in tracker.identified_uids


def test_count_identified_blue_from_unified_picture():
    info = {
        "unified_picture": {
            "A0100": {
                "tracks": [
                    {
                        "target_uid": "B0100",
                        "classification": "FIGHTER",
                        "quality": "CONFIRMED",
                        "sources": ["RADAR"],
                    },
                    {
                        "target_uid": "B0200",
                        "classification": "UNKNOWN",
                        "quality": "CONFIRMED",
                        "sources": ["RADAR"],
                    },
                ]
            }
        }
    }
    assert count_identified_blue_aircraft(info, _Env()) == 2


def test_datalink_only_track_does_not_identify():
    env = _Env()
    tracker = SearchIdentifyTracker()
    tracker.reset(env)
    info = {
        "unified_picture": {
            "A0100": {
                "tracks": [
                    {
                        "target_uid": "B0100",
                        "classification": "FIGHTER",
                        "quality": "CONFIRMED",
                        "sources": ["DATALINK"],
                    }
                ]
            }
        }
    }
    assert tracker.update(info, env) == 0
    assert tracker.identified_uids == set()


def test_pre_command_tracks_immediately_on_identify():
    """Radar contact identifies immediately; post_command enters DETECT then ENGAGE."""
    from clustercontrol.track_strike_mission.orchestrator import TrackStrikeMissionOrchestrator
    from clustercontrol.types import ClusterDecisionMode, ClusterPhase
    from envs.JSBSim.systems.command.task_assignment import AssignedTask

    class _Agent:
        def __init__(self, uid: str, pos):
            self.uid = uid
            self.is_alive = True
            self._pos = np.asarray(pos, dtype=float)
            self._vel = np.array([80.0, 0.0, 0.0], dtype=float)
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

        def get_geodetic(self):
            return (float(self._pos[0]), float(self._pos[1]), float(self._pos[2]))

    class _Env:
        ego_ids = ["A001"]
        enm_ids = ["B001"]
        agents = {
            "A001": _Agent("A001", [0.0, 0.0, 6100.0]),
            "B001": _Agent("B001", [8000.0, 0.0, 6100.0]),
        }
        config = type(
            "Cfg",
            (),
            {
                "mission_geometry": {
                    "patrol": {"min_patrol_steps": 0},
                    "identify": {"track_confirm_steps": 1, "min_detect_steps": 0},
                }
            },
        )()

    class _Ctx:
        def __init__(self, step: int):
            self.step_index = step
            self.info = {
                "unified_picture": {
                    "A001": {
                        "tracks": [
                            {
                                "target_uid": "B001",
                                "classification": "UNKNOWN",
                                "quality": "TENTATIVE",
                                "sources": ["RADAR"],
                            }
                        ]
                    }
                }
            }

    class _Coord:
        _phase = ClusterPhase.PATROL

        class _Gate:
            def list_pending(self):
                return []

            def submit(self, *args, **kwargs):
                return None

        command_gate = _Gate()

    env = _Env()
    coord = _Coord()
    coord._phases_seen = set()
    orch = TrackStrikeMissionOrchestrator()
    orch._identify_tracker.reset(env)
    env._search_identify_tracker = orch._identify_tracker

    mode = ClusterDecisionMode.SOFTWARE_CLOSED
    orch.pre_command(env, _Ctx(12), coord, mode)
    orch.post_command(env, _Ctx(12), mode, coord)
    assert orch._targets_identified == 1
    assert coord._phase == ClusterPhase.DETECT

    orch.pre_command(env, _Ctx(17), coord, mode)
    orch.post_command(env, _Ctx(17), mode, coord)
    assert coord._phase == ClusterPhase.ENGAGE
    assert env.agents["A001"].assigned_task == AssignedTask.ATTACK
    assert env.agents["A001"].assigned_target_id == "B001"


def test_should_enter_detect_on_identification():
    from clustercontrol.track_strike_mission.orchestrator import TrackStrikeMissionOrchestrator
    from clustercontrol.types import ClusterPhase

    class _Ctx:
        step_index = 25
        info = {}

    class _Coord:
        _phase = ClusterPhase.PATROL

    orch = TrackStrikeMissionOrchestrator()
    orch._targets_identified = 1
    assert orch._should_enter_detect(None, _Ctx(), _Coord()) is True


def test_tracker_identifies_sticky_after_first_scan():
    """Once radar-identified, count stays even after contact is lost."""
    env = _Env()
    tracker = SearchIdentifyTracker()
    tracker.reset(env)
    info = {
        "unified_picture": {
            "A0100": {
                "tracks": [
                    {
                        "target_uid": "B0100",
                        "classification": "UNKNOWN",
                        "quality": "TENTATIVE",
                        "sources": ["RADAR"],
                    },
                ]
            }
        }
    }
    assert tracker.update(info, env) == 1
    assert "B0100" in tracker.identified_uids
    assert tracker.live_uids == {"B0100"}

    empty = {"unified_picture": {"A0100": {"tracks": []}}}
    assert tracker.update(empty, env) == 1
    assert "B0100" in tracker.identified_uids
    assert tracker.live_uids == set()


def test_live_radar_contacts_preferred_over_stale_picture():
    class _Contact:
        def __init__(self, uid: str):
            self.target_uid = uid

    class _Radar:
        def __init__(self, uids):
            self._uids = uids

        def get_contacts(self):
            return [_Contact(u) for u in self._uids]

    class _SS:
        def __init__(self, uids):
            self.radar = _Radar(uids)

    class _Ego:
        color = "Red"

        def __init__(self, uids):
            self.sensor_system = _SS(uids)

    env = _Env()
    env.agents = {
        "A0100": _Ego(["B0100"]),
        "B0100": _Agent(),
        "B0200": _Agent(),
    }
    tracker = SearchIdentifyTracker()
    tracker.reset(env)
    # Stale/wrong UP must not override live radar contacts.
    stale = {
        "unified_picture": {
            "A0100": {
                "tracks": [
                    {
                        "target_uid": "B0200",
                        "quality": "CONFIRMED",
                        "sources": ["RADAR"],
                    }
                ]
            }
        }
    }
    assert tracker.update(stale, env) == 1
    assert tracker.identified_uids == {"B0100"}
    # Sticky: clearing live contacts keeps identify.
    env.agents["A0100"] = _Ego([])
    assert tracker.update(stale, env) == 1
    assert tracker.identified_uids == {"B0100"}
