"""Search gap replan — coverage high but identify incomplete must still replan."""

from types import SimpleNamespace

from clustercontrol.search_mission.orchestrator import SearchMissionOrchestrator
from clustercontrol.types import ClusterDecisionMode


def test_gap_replan_runs_when_coverage_met_but_objectives_not():
    orch = SearchMissionOrchestrator()
    orch._coverage = 0.9
    orch._objectives_met = False
    orch._targets_identified = 1
    orch._search_tracker = SimpleNamespace(threshold=0.85)
    orch._last_gap_split_step = -999

    called = False

    def _split_small(env, formation, formation_id, members, lat, lon, step, coord, gap=None):
        nonlocal called
        called = True

    orch._split_small_gap = _split_small

    class _Member:
        def __init__(self, uid):
            self.uid = uid
            self.formation_role = None

    orch._pick_red_formation = lambda env: ("red_a", [_Member("A0100"), _Member("A0200")])

    coord = SimpleNamespace(
        _formation=SimpleNamespace(
            is_locked=lambda: False,
            events=[],
            maybe_merge_transient=lambda **kwargs: None,
        ),
        _decision_mode=ClusterDecisionMode.OPEN_LOOP,
        command_gate=SimpleNamespace(list_pending=lambda: []),
    )
    # OPEN_LOOP blocks auto gap in some paths; exercise the orchestrator method directly
    # the same way coverage-high / identify-incomplete used to hit coordinator.
    env = SimpleNamespace(
        config=SimpleNamespace(mission_geometry={"gap_replan": {"large_gap_ratio": 0.15}}),
        ego_ids=["A0100", "A0200"],
        _manual_formation_hold_until_step=0,
        _formation_manager=SimpleNamespace(enabled=True, formations={}),
    )
    ctx = SimpleNamespace(step_index=100, info={})
    gap = {
        "uncovered_ratio": 0.1,
        "gap_center_lat": 60.05,
        "gap_center_lon": 120.0,
    }

    orch._maybe_r3_gap_response(env, ctx, coord, gap)
    assert called
