"""Mission trace file integration for SessionRunner."""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.realpath(__file__))))

from clustercontrol.clustercontrol.search_mission.trace import MissionTraceWriter, SearchMissionTraceRecorder
from clustercontrol.clustercontrol.session import SessionRunner


def test_trace_writer_emits_jsonl(tmp_path: Path):
    path = tmp_path / "test.trace.jsonl"
    writer = MissionTraceWriter(path)
    writer.emit("session_start", {"session_id": "abc"})
    writer.close()
    lines = path.read_text(encoding="utf-8").strip().splitlines()
    assert len(lines) == 1
    record = json.loads(lines[0])
    assert record["t"] == "session_start"
    assert record["session_id"] == "abc"
    assert "ts" in record


def test_trace_recorder_detects_phase_change(tmp_path: Path):
    path = tmp_path / "phase.trace.jsonl"
    writer = MissionTraceWriter(path)
    recorder = SearchMissionTraceRecorder(writer, interval=1)
    recorder.on_session_start({"session_id": "s1"})
    snap_patrol = {
        "step": 10,
        "cluster": {"phase": "patrol"},
        "cluster_metrics": {"coverage": 0.1},
    }
    snap_rtb = {
        "step": 20,
        "cluster": {"phase": "rtb"},
        "cluster_metrics": {"coverage": 0.9, "rtb_progress": 0.2},
    }
    recorder.on_snapshot(snap_patrol)
    recorder.on_snapshot(snap_rtb)
    recorder.on_session_end({"status": "closed"})
    events = [json.loads(line)["t"] for line in path.read_text(encoding="utf-8").strip().splitlines()]
    assert "session_start" in events
    assert "phase_change" in events
    assert "adaptation_tick" in events
    assert "session_end" in events


def test_trace_recorder_emits_formation_split(tmp_path: Path):
    path = tmp_path / "split.trace.jsonl"
    writer = MissionTraceWriter(path)
    recorder = SearchMissionTraceRecorder(writer, interval=100)
    recorder.on_session_start({"session_id": "s1"})
    snap = {
        "step": 15,
        "cluster": {"phase": "patrol", "decision_mode": "software_closed"},
        "cluster_metrics": {"formation_splits": 1, "formation_merges": 0, "adaptation_events": 1},
        "formation_events": [
            {
                "type": "split",
                "source": "red_a",
                "created": ["red_a_main", "red_a_gap"],
                "reason": "search_gap_small",
                "step": 15,
            }
        ],
    }
    recorder.on_snapshot(snap)
    snap2 = {
        **snap,
        "step": 16,
        "cluster_metrics": {"formation_splits": 2, "formation_merges": 0, "adaptation_events": 2},
    }
    recorder.on_snapshot(snap2)
    recorder.on_session_end({"status": "closed"})
    records = [json.loads(line) for line in path.read_text(encoding="utf-8").strip().splitlines()]
    event_types = [r["t"] for r in records]
    assert "formation_split" in event_types
    assert "adaptation_event" in event_types
    split = next(r for r in records if r["t"] == "formation_split")
    assert split["reason"] == "search_gap_small"


def test_session_runner_writes_search_trace(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("SEARCH_MISSION_TRACE_DIR", str(tmp_path))
    from clustercontrol.overlay import DEFAULT_SEARCH_OPERATIONAL_BBOX, default_search_overlay

    overlay = default_search_overlay(red_count=3, blue_count=2)
    overlay["operational_bbox"] = dict(DEFAULT_SEARCH_OPERATIONAL_BBOX)
    runner = SessionRunner(
        "3v3/NoWeapon/ClusterSearchUAV",
        preset="search",
        decision_mode="software_closed",
        session_overlay=overlay,
        seed=0,
    )
    runner.start()
    try:
        assert runner.trace_path is not None
        assert Path(runner.trace_path).exists()
        runner.step(50)
        runner.close()
        content = Path(runner.trace_path).read_text(encoding="utf-8")
        assert "session_start" in content
        assert "tick" in content
        assert "session_end" in content
    finally:
        if runner._env is not None:
            runner.close()
