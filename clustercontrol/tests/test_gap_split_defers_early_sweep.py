"""Gap mop-up must not interrupt the first systematic search sweep."""

from types import SimpleNamespace

from clustercontrol.search_mission.orchestrator import SearchMissionOrchestrator


def test_gap_split_deferred_until_min_coverage():
    orch = SearchMissionOrchestrator()
    orch._coverage = 0.30
    orch._objectives_met = False
    orch._search_tracker = SimpleNamespace(threshold=0.85)
    orch._last_gap_split_step = -999
    orch._auto_formation_adaptation_blocked = lambda env, ctx: False

    called = {"n": 0}

    def _split_large(*_args, **_kwargs):
        called["n"] += 1

    orch._split_large_gap = _split_large
    orch._pick_red_formation = lambda env: (
        "red_a",
        [SimpleNamespace(uid="A0100"), SimpleNamespace(uid="A0200")],
    )

    env = SimpleNamespace(
        config=SimpleNamespace(
            mission_geometry={"gap_replan": {"large_gap_ratio": 0.08, "min_coverage_before_split": 0.45}}
        )
    )
    ctx = SimpleNamespace(step_index=100)
    coord = SimpleNamespace(
        _formation=SimpleNamespace(is_locked=lambda: False, maybe_merge_transient=lambda **k: None)
    )
    gap = {
        "uncovered_ratio": 0.7,
        "gap_center_lat": 39.92,
        "gap_center_lon": 116.38,
    }
    orch._maybe_r3_gap_response(env, ctx, coord, gap)
    assert called["n"] == 0

    orch._coverage = 0.50
    orch._maybe_r3_gap_response(env, ctx, coord, gap)
    assert called["n"] == 1
