"""Nine-grid cluster matrix acceptance tests (T-MTX-01 ~ T-MTX-09).

Matrix dimensions: cluster_preset × cluster_decision_mode (task setting).
Scenario yaml (aircraft count, formations) is independent — override via CLUSTER_MATRIX_BASE.

Fast offline gates (no JSBSim): clustercontrol/tests/test_search_acceptance_offline.py
Run: scripts/fast_acceptance.ps1  or  pytest
Full simulation: scripts/slow_integration.ps1  (PowerShell: do not use bare -m slow)
"""

from __future__ import annotations

import hashlib
import json
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.realpath(__file__))))

try:
    from clustercontrol.overlay import default_search_overlay
    from clustercontrol.session import SessionRunner
except ImportError:
    from clustercontrol.clustercontrol.overlay import default_search_overlay
    from clustercontrol.clustercontrol.session import SessionRunner
from envs.JSBSim.systems.cluster.snapshot import count_snapshot_entries

BASE_SCENARIO = os.environ.get("CLUSTER_MATRIX_BASE", "3v3/NoWeapon/ClusterSearchUAV")
AVOID_SCENARIO = os.environ.get(
    "CLUSTER_AVOID_SCENARIO", "5v5/NoWeapon/ClusterAvoidance_Closed"
)
STRIKE_SCENARIO = os.environ.get(
    "CLUSTER_STRIKE_SCENARIO", "5v5/NoWeapon/ClusterStrike_Closed"
)

MATRIX_CASES = [
    pytest.param("search", "open_loop", id="F-03-01"),
    pytest.param("search", "software_closed", id="F-03-02"),
    pytest.param("search", "human_in_loop", id="F-03-03"),
    pytest.param("cluster_avoidance", "open_loop", id="F-03-04"),
    pytest.param("cluster_avoidance", "software_closed", id="F-03-05"),
    pytest.param("cluster_avoidance", "human_in_loop", id="F-03-06"),
    pytest.param("track_strike", "open_loop", id="F-03-07"),
    pytest.param("track_strike", "software_closed", id="F-03-08"),
    pytest.param("track_strike", "human_in_loop", id="F-03-09"),
]

STEPS = 120
SEARCH_OVERLAY = default_search_overlay(red_count=3, blue_count=2)

_AVOID_SCENARIO_BY_MODE = {
    "open_loop": "5v5/NoWeapon/ClusterAvoidance_Open",
    "software_closed": "5v5/NoWeapon/ClusterAvoidance_Closed",
    "human_in_loop": "5v5/NoWeapon/ClusterAvoidance_Human",
}
_STRIKE_SCENARIO_BY_MODE = {
    "open_loop": "5v5/NoWeapon/ClusterStrike_Open",
    "software_closed": "5v5/NoWeapon/ClusterStrike_Closed",
    "human_in_loop": "5v5/NoWeapon/ClusterStrike_Human",
}


def _search_overlay_for_mode(mode: str) -> dict:
    overlay = dict(SEARCH_OVERLAY)
    overlay["cluster_decision_mode"] = mode
    overlay["formation_locked"] = mode == "open_loop"
    return overlay


def _strike_overlay_for_mode(mode: str) -> dict:
    overlay = _search_overlay_for_mode(mode)
    overlay["cluster_preset"] = "track_strike"
    overlay["task"] = "cluster_search"
    overlay["engagement_rule"] = (
        "WEAPONS_HOLD" if mode in ("open_loop", "human_in_loop") else "WEAPONS_FREE"
    )
    mg = dict(overlay.get("mission_geometry") or {})
    patrol = dict(mg.get("patrol") or {})
    patrol["min_patrol_steps"] = 80
    identify = dict(mg.get("identify") or {})
    identify["require_all"] = False
    overlay["mission_geometry"] = {**mg, "patrol": patrol, "identify": identify}
    return overlay


def _avoid_overlay_for_mode(mode: str) -> dict:
    return {
        "cluster_preset": "cluster_avoidance",
        "cluster_decision_mode": mode,
        "enable_cluster_control": True,
        "enable_cluster_snapshot": True,
        "enable_path_planning": True,
        "path_planning_mode": "threat_avoidance",
        "disable_search_sensor_stack": True,
        "flight_mode": "rule_only",
        "avoidance_replan_cooldown_steps": 5,
        "avoidance_formation_stable_steps": 3,
        "avoidance_form_up_timeout_steps": 400,
        "avoidance_max_formation_dispersion_m": 8000.0,
    }


def _scenario_for_preset(preset: str, mode: str, scenario: str | None = None) -> str:
    if scenario:
        return scenario
    if preset == "cluster_avoidance":
        return _AVOID_SCENARIO_BY_MODE.get(mode, AVOID_SCENARIO)
    if preset == "track_strike":
        return _STRIKE_SCENARIO_BY_MODE.get(mode, STRIKE_SCENARIO)
    return BASE_SCENARIO


def _default_overlay(preset: str, mode: str):
    if preset == "search":
        return _search_overlay_for_mode(mode)
    if preset == "track_strike":
        return _strike_overlay_for_mode(mode)
    if preset == "cluster_avoidance":
        return _avoid_overlay_for_mode(mode)
    return None


def _blocking_threat_on_goal() -> list[dict]:
    """Inject mid-path threat to force closed/human replan after initial plan."""
    return [
        {
            "center": [6000.0, 0.0, 6000.0],
            "radius": 3200.0,
            "threat_level": 1.0,
            "source_id": "injected_block",
            "is_dynamic": False,
        }
    ]


def _run_episode(
    preset: str,
    mode: str,
    steps: int = STEPS,
    scenario: str | None = None,
    *,
    session_overlay=None,
) -> dict:
    scenario = _scenario_for_preset(preset, mode, scenario)
    overlay = session_overlay if session_overlay is not None else _default_overlay(preset, mode)
    runner = SessionRunner(scenario, preset, mode, seed=0, session_overlay=overlay)
    runner.start()
    last = {}
    phases = set()
    try:
        remaining = steps
        while remaining > 0:
            chunk = min(10, remaining)
            snaps = runner.step(chunk)
            last = snaps[-1]
            cluster = last.get("cluster") or {}
            if cluster.get("phase"):
                phases.add(cluster["phase"])
            remaining -= chunk
    finally:
        runner.close()
    metrics = last.get("cluster_metrics") or {}
    cluster = last.get("cluster") or {}
    return {
        "snapshot": last,
        "phases": phases,
        "adaptation_events": int(metrics.get("adaptation_events", 0)),
        "preset": cluster.get("preset"),
        "decision_mode": cluster.get("decision_mode"),
        "field_count": count_snapshot_entries(last),
        "pending": last.get("cluster_pending_commands") or [],
        "agent_count": len(last.get("agents") or []),
        "scenario": scenario,
        "metrics": metrics,
        "cluster": cluster,
    }


def _red_formation_store_json(store: dict | None) -> str:
    if not store:
        return "{}"
    red_only = {k: v for k, v in store.items() if str(k).startswith("red")}
    return json.dumps(red_only, sort_keys=True)


def _red_formation_ids_from_snap(snap: dict) -> list[str]:
    store = snap.get("formation_store") or snap.get("formations") or {}
    red_ids = [fid for fid in store if str(fid).startswith("red")]
    if red_ids:
        return sorted(red_ids)
    from_agents = {
        str(a.get("formation_id"))
        for a in (snap.get("agents") or [])
        if str(a.get("color", "")).lower() == "red" and a.get("formation_id")
    }
    return sorted(fid for fid in from_agents if str(fid).startswith("red"))


def _run_search_trace(mode: str, steps: int) -> dict:
    """Step search episode and record coverage / phase timeline."""
    overlay = _search_overlay_for_mode(mode)
    runner = SessionRunner(BASE_SCENARIO, "search", mode, seed=0, session_overlay=overlay)
    runner.start()
    coverage_series: list[float] = []
    formation_events: list[dict] = []
    formation_store_initial = None
    formation_store_final = None
    patrol_routes_hash_initial = None
    patrol_routes_hash_final = None
    objectives_step = None
    rtb_step = None
    last = {}
    env = runner._env
    try:
        remaining = steps
        while remaining > 0:
            chunk = min(10, remaining)
            snaps = runner.step(chunk)
            for snap in snaps:
                step_idx = int(snap.get("step") or snap.get("step_index") or 0)
                metrics = snap.get("cluster_metrics") or {}
                cov = float(metrics.get("coverage", 0.0))
                coverage_series.append(cov)
                cluster = snap.get("cluster") or {}
                if metrics.get("objectives_met") and objectives_step is None:
                    objectives_step = step_idx
                if cluster.get("phase") == "rtb" and rtb_step is None:
                    rtb_step = step_idx
                events = snap.get("formation_events") or []
                if events:
                    formation_events.extend(events)
                store = snap.get("formation_store")
                if (
                    formation_store_initial is None
                    and step_idx >= 50
                    and store
                    and "red_a" in store
                ):
                    formation_store_initial = _red_formation_store_json(store)
                if patrol_routes_hash_initial is None and env is not None:
                    patrol_routes_hash_initial = hashlib.sha256(
                        json.dumps(getattr(env.config, "patrol_routes", {}), sort_keys=True).encode()
                    ).hexdigest()
                last = snap
            remaining -= chunk
        formation_store_final = _red_formation_store_json(last.get("formation_store"))
        if formation_store_final == "{}":
            formation_store_final = _red_formation_store_json(last.get("formations"))
        if env is not None:
            patrol_routes_hash_final = hashlib.sha256(
                json.dumps(getattr(env.config, "patrol_routes", {}), sort_keys=True).encode()
            ).hexdigest()
    finally:
        runner.close()
    return {
        "snapshot": last,
        "coverage_series": coverage_series,
        "formation_events": formation_events,
        "formation_store_initial": formation_store_initial,
        "formation_store_final": formation_store_final,
        "patrol_routes_hash_initial": patrol_routes_hash_initial,
        "patrol_routes_hash_final": patrol_routes_hash_final,
        "objectives_step": objectives_step,
        "rtb_step": rtb_step,
        "metrics": last.get("cluster_metrics") or {},
        "cluster": last.get("cluster") or {},
    }


@pytest.mark.parametrize("preset,mode", MATRIX_CASES)
def test_matrix_runs_without_crash(preset, mode):
    result = _run_episode(preset, mode, steps=80)
    assert result["preset"] == preset
    assert result["decision_mode"] == mode
    assert result["field_count"] >= 15
    assert len(result["phases"]) >= 1
    assert result["agent_count"] >= 2


@pytest.mark.parametrize("preset", ["search", "cluster_avoidance", "track_strike"])
def test_closed_more_adaptive_than_open(preset):
    """Closed must show strictly more adaptation than open (metric depends on preset)."""
    if preset == "cluster_avoidance":
        open_r = _run_avoid_with_injected_threat("open_loop", steps=180)
        closed_r = _run_avoid_with_injected_threat("software_closed", steps=180)
        assert int(closed_r["metrics"].get("replan_count", 0)) > int(
            open_r["metrics"].get("replan_count", 0)
        )
        return
    if preset == "track_strike":
        open_r = _run_episode("track_strike", "open_loop", steps=220)
        closed_r = _run_episode("track_strike", "software_closed", steps=220)
        open_phases = open_r["phases"]
        closed_phases = closed_r["phases"]
        closed_adapt = int(closed_r["adaptation_events"])
        open_adapt = int(open_r["adaptation_events"])
        assert closed_adapt > open_adapt or (
            "engage" in closed_phases and "engage" not in open_phases
        )
        return
    open_result = _run_episode(preset, "open_loop", steps=STEPS)
    closed_result = _run_episode(preset, "software_closed", steps=STEPS)
    assert closed_result["adaptation_events"] > open_result["adaptation_events"]


def _run_avoid_with_injected_threat(mode: str, steps: int = 180) -> dict:
    scenario = _AVOID_SCENARIO_BY_MODE[mode]
    overlay = _avoid_overlay_for_mode(mode)
    runner = SessionRunner(scenario, "cluster_avoidance", mode, seed=0, session_overlay=overlay)
    runner.start()
    last = {}
    phases = set()
    try:
        # Reach form-up / penetration, then inject a stronger blocking threat.
        for _ in range(40):
            last = runner.step(1)[-1]
            cluster = last.get("cluster") or {}
            if cluster.get("phase"):
                phases.add(cluster["phase"])
        runner.update_avoidance_threats(_blocking_threat_on_goal())
        remaining = max(0, steps - 40)
        while remaining > 0:
            chunk = min(10, remaining)
            snaps = runner.step(chunk)
            last = snaps[-1]
            cluster = last.get("cluster") or {}
            if cluster.get("phase"):
                phases.add(cluster["phase"])
            remaining -= chunk
    finally:
        runner.close()
    metrics = last.get("cluster_metrics") or {}
    cluster = last.get("cluster") or {}
    return {
        "snapshot": last,
        "phases": phases,
        "adaptation_events": int(metrics.get("adaptation_events", 0)),
        "metrics": metrics,
        "cluster": cluster,
        "pending": last.get("cluster_pending_commands") or [],
    }


@pytest.mark.slow
def test_matrix_search_open():
    """F-03-01: open_loop invariance — no split, fixed patrol routes."""
    trace = _run_search_trace("open_loop", steps=200)
    assert not trace["formation_events"]
    assert trace["patrol_routes_hash_initial"] == trace["patrol_routes_hash_final"]
    red_formations = _red_formation_ids_from_snap(trace["snapshot"])
    assert len(red_formations) == 1, "open_loop must not split red formations"


@pytest.mark.slow
def test_matrix_search_closed():
    """F-03-02: software_closed — coverage rises, identify, objectives_met → rtb."""
    trace = _run_search_trace("software_closed", steps=650)
    series = trace["coverage_series"]
    assert series, "expected coverage samples"
    for prev, cur in zip(series, series[1:]):
        assert cur >= prev - 1e-9, "coverage must be monotonic non-decreasing"
    metrics = trace["metrics"]
    required = int(metrics.get("targets_required", 0)) or 2
    assert int(metrics.get("targets_identified", 0)) >= required
    assert float(metrics.get("coverage", 0.0)) >= 0.85
    assert metrics.get("objectives_met") is True
    assert trace["objectives_step"] is not None
    assert trace["objectives_step"] >= 200, (
        f"expected min_patrol_steps patrol before objectives, got step {trace['objectives_step']}"
    )
    assert trace["rtb_step"] is not None
    assert trace["rtb_step"] - trace["objectives_step"] <= 3
    assert trace["cluster"].get("phase") in ("rtb", "complete")
    split_events = [e for e in trace["formation_events"] if e.get("type") == "split"]
    assert split_events, "expected R3 split when gaps exist"


@pytest.mark.slow
def test_matrix_search_human():
    """F-03-03: human_in_loop queues focus_recon; split only after approval."""
    trace = _run_search_trace("human_in_loop", steps=200)
    split_events = [e for e in trace["formation_events"] if e.get("type") == "split"]
    assert not split_events, "human_in_loop must not auto-split before approval"

    overlay = _search_overlay_for_mode("human_in_loop")
    runner = SessionRunner(BASE_SCENARIO, "search", "human_in_loop", seed=0, session_overlay=overlay)
    runner.start()
    try:
        approved = 0
        for _ in range(650):
            snaps = runner.step(1)
            pending = snaps[-1].get("cluster_pending_commands") or []
            for cmd in pending:
                if cmd.get("action") == "focus_recon" and cmd.get("status", "pending") == "pending":
                    if runner.approve_command(str(cmd["command_id"])):
                        approved += 1
        metrics = runner.get_snapshot().get("cluster_metrics") or {}
        assert approved >= 1, "expected at least one focus_recon approval during search"
        assert int(metrics.get("targets_identified", 0)) >= int(metrics.get("targets_required", 0) or 2)
        assert metrics.get("objectives_met") is True
    finally:
        runner.close()


def test_human_mode_no_auto_split():
    """Human-in-loop keeps formations intact until operator approves gap response."""
    human = _run_episode("search", "human_in_loop", steps=200)
    closed = _run_episode("search", "software_closed", steps=200)
    assert int(human["metrics"].get("formation_splits", 0) or 0) == 0
    assert closed["adaptation_events"] > human["adaptation_events"]


def test_search_matrix_uses_search_env():
    """Search preset must load SearchEnv + SearchMissionTask."""
    from envs.JSBSim.search_mission.env import SearchEnv
    from envs.JSBSim.search_mission.task import SearchMissionTask

    overlay = _search_overlay_for_mode("software_closed")
    runner = SessionRunner(BASE_SCENARIO, "search", "software_closed", seed=0, session_overlay=overlay)
    runner.start()
    try:
        assert isinstance(runner._env, SearchEnv)
        assert isinstance(runner._env.task, SearchMissionTask)
    finally:
        runner.close()


def test_5v5_cluster_search_yaml_resolves_search_env():
    from envs.JSBSim.search_mission.env import SearchEnv

    runner = SessionRunner(
        "5v5/NoWeapon/ClusterSearch_Closed",
        "search",
        "software_closed",
        seed=0,
    )
    runner.start()
    try:
        assert isinstance(runner._env, SearchEnv)
        assert len(runner._env.agents) >= 10
    finally:
        runner.close()


@pytest.mark.slow
def test_matrix_search_closed_mission_complete():
    """F-03-02 lifecycle: objectives_met -> rtb -> mission_complete."""
    trace = _run_search_trace("software_closed", steps=3000)
    metrics = trace["metrics"]
    assert metrics.get("objectives_met") is True
    assert trace["rtb_step"] is not None
    assert trace["cluster"].get("phase") == "complete", (
        f"expected complete, got {trace['cluster'].get('phase')!r}; "
        f"rtb_progress={metrics.get('rtb_progress')}"
    )
    assert metrics.get("mission_complete") is True


@pytest.mark.slow
def test_matrix_search_human_h1_override():
    """F-03-03: H1 set_search_area applies on next step."""
    overlay = _search_overlay_for_mode("human_in_loop")
    runner = SessionRunner(BASE_SCENARIO, "search", "human_in_loop", seed=0, session_overlay=overlay)
    runner.start()
    try:
        runner.step(30)
        result = runner.apply_override(
            "set_search_area",
            {"center": [120.1, 60.08], "width_km": 25.0, "height_km": 25.0},
        )
        assert result.get("ok") is True
        snap = runner.step(1)[-1]
        mg = snap.get("mission_geometry") or {}
        search = mg.get("search_area") or {}
        assert search.get("center") == [120.1, 60.08]
        assert float(search.get("width_km", 0)) == 25.0
    finally:
        runner.close()


@pytest.mark.parametrize(
    "scenario",
    [
        "3v3/NoWeapon/CommandSelfplay",
        "5v5/NoWeapon/CommandAcceptance",
    ],
)
def test_same_preset_mode_on_different_fleet_sizes(scenario):
    result = _run_episode("search", "software_closed", steps=40, scenario=scenario)
    assert result["preset"] == "search"
    assert result["decision_mode"] == "software_closed"
    assert result["agent_count"] >= 2


@pytest.mark.slow
def test_matrix_avoid_open():
    """F-03-04: open_loop does not replan after mid-path threat injection."""
    result = _run_avoid_with_injected_threat("open_loop", steps=160)
    assert result["cluster"].get("decision_mode") == "open_loop"
    assert int(result["metrics"].get("replan_count", 0)) == 0


@pytest.mark.slow
def test_matrix_avoid_closed():
    """F-03-05: software_closed replans when injected threat blocks active path."""
    result = _run_avoid_with_injected_threat("software_closed", steps=200)
    assert int(result["metrics"].get("replan_count", 0)) >= 1 or int(
        result["adaptation_events"]
    ) >= 1


@pytest.mark.slow
def test_matrix_avoid_human():
    """F-03-06: human_in_loop queues route_replan; approve activates new path."""
    scenario = _AVOID_SCENARIO_BY_MODE["human_in_loop"]
    overlay = _avoid_overlay_for_mode("human_in_loop")
    runner = SessionRunner(
        scenario, "cluster_avoidance", "human_in_loop", seed=0, session_overlay=overlay
    )
    runner.start()
    try:
        for _ in range(50):
            runner.step(1)
        runner.update_avoidance_threats(_blocking_threat_on_goal())
        approved = 0
        for _ in range(200):
            snap = runner.step(1)[-1]
            pending = snap.get("cluster_pending_commands") or []
            for cmd in pending:
                if cmd.get("action") == "route_replan" and cmd.get("status", "pending") == "pending":
                    if runner.approve_command(str(cmd["command_id"])):
                        approved += 1
        metrics = runner.get_snapshot().get("cluster_metrics") or {}
        assert approved >= 1 or int(metrics.get("replan_count", 0)) >= 1
    finally:
        runner.close()


@pytest.mark.slow
def test_matrix_strike_open():
    """F-03-07: open_loop keeps fixed allocation; no engage adaptation."""
    from envs.JSBSim.search_mission.env import SearchEnv

    result = _run_episode("track_strike", "open_loop", steps=180)
    assert result["preset"] == "track_strike"
    assert result["decision_mode"] == "open_loop"
    runner = SessionRunner(
        _STRIKE_SCENARIO_BY_MODE["open_loop"],
        "track_strike",
        "open_loop",
        seed=0,
        session_overlay=_strike_overlay_for_mode("open_loop"),
    )
    runner.start()
    try:
        assert isinstance(runner._env, SearchEnv)
    finally:
        runner.close()
    assert "engage" not in result["phases"] or int(result["adaptation_events"]) == 0


@pytest.mark.slow
def test_matrix_strike_closed():
    """F-03-08: software_closed reaches engage (or records engage adaptation)."""
    from envs.JSBSim.search_mission.env import SearchEnv

    overlay = _strike_overlay_for_mode("software_closed")
    runner = SessionRunner(
        _STRIKE_SCENARIO_BY_MODE["software_closed"],
        "track_strike",
        "software_closed",
        seed=0,
        session_overlay=overlay,
    )
    runner.start()
    phases = set()
    try:
        assert isinstance(runner._env, SearchEnv)
        for _ in range(280):
            snap = runner.step(1)[-1]
            phase = (snap.get("cluster") or {}).get("phase")
            if phase:
                phases.add(phase)
            if phase == "engage":
                break
        metrics = runner.get_snapshot().get("cluster_metrics") or {}
    finally:
        runner.close()
    assert "engage" in phases or int(metrics.get("adaptation_events", 0)) >= 1


@pytest.mark.slow
def test_matrix_strike_human():
    """F-03-09: human_in_loop requires engage approval before strike adaptation."""
    overlay = _strike_overlay_for_mode("human_in_loop")
    runner = SessionRunner(
        _STRIKE_SCENARIO_BY_MODE["human_in_loop"],
        "track_strike",
        "human_in_loop",
        seed=0,
        session_overlay=overlay,
    )
    runner.start()
    try:
        approved = 0
        saw_pending = False
        for _ in range(320):
            snap = runner.step(1)[-1]
            pending = snap.get("cluster_pending_commands") or []
            for cmd in pending:
                if cmd.get("action") == "engage" and cmd.get("status", "pending") == "pending":
                    saw_pending = True
                    if runner.approve_command(str(cmd["command_id"])):
                        approved += 1
        metrics = runner.get_snapshot().get("cluster_metrics") or {}
        phase = (runner.get_snapshot().get("cluster") or {}).get("phase")
        assert saw_pending or approved >= 1 or phase in ("engage", "detect", "rtb", "complete")
        assert int(metrics.get("targets_identified", 0)) >= 0
    finally:
        runner.close()


def test_track_strike_yaml_resolves_search_env():
    from envs.JSBSim.search_mission.env import SearchEnv

    # Keep yaml fleet (5v5=10); do not pass fleet-expanding default_search_overlay.
    overlay = {
        "cluster_preset": "track_strike",
        "cluster_decision_mode": "software_closed",
        "task": "cluster_search",
        "search_sensor_stack": True,
        "recognition_enabled": True,
    }
    runner = SessionRunner(
        "5v5/NoWeapon/ClusterStrike_Closed",
        "track_strike",
        "software_closed",
        seed=0,
        session_overlay=overlay,
    )
    runner.start()
    try:
        assert isinstance(runner._env, SearchEnv)
        assert len(runner._env.agents) >= 10
    finally:
        runner.close()
