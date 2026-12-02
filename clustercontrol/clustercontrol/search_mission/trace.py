"""Mission trace — JSONL file only (no console output)."""

from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Optional, TextIO

from .state import SearchMissionState

_REPO_ROOT = Path(__file__).resolve().parents[3]


def trace_enabled() -> bool:
    return os.environ.get("SEARCH_MISSION_TRACE", "1").strip().lower() not in (
        "0",
        "false",
        "no",
        "off",
    )


def default_trace_dir() -> Path:
    override = os.environ.get("SEARCH_MISSION_TRACE_DIR")
    if override:
        return Path(override)
    web_root = _REPO_ROOT / "gui" / "logs" / "search_mission"
    if web_root.parent.exists():
        return web_root
    return _REPO_ROOT / "logs" / "search_mission"


def default_trace_path(
    session_id: str,
    *,
    task_id: Optional[int] = None,
) -> Path:
    directory = default_trace_dir()
    directory.mkdir(parents=True, exist_ok=True)
    if task_id is not None:
        filename = f"task_{task_id}_{session_id}.trace.jsonl"
    else:
        filename = f"{session_id}.trace.jsonl"
    return directory / filename


class MissionTraceWriter:
    """Append-only JSONL trace file."""

    def __init__(self, path: Path) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._fp: Optional[TextIO] = open(self.path, "a", encoding="utf-8")

    def close(self) -> None:
        if self._fp is not None:
            self._fp.close()
            self._fp = None

    def emit(self, event: str, payload: Dict[str, Any]) -> None:
        if self._fp is None:
            return
        record = {
            "ts": datetime.now(timezone.utc).isoformat(),
            "t": event,
            **payload,
        }
        self._fp.write(json.dumps(record, ensure_ascii=False) + "\n")
        self._fp.flush()

    def tick(self, state: SearchMissionState) -> None:
        self.emit(
            "tick",
            {
                "step": state.step,
                "phase": state.phase,
                "coverage": round(state.coverage, 4),
                "identified": f"{state.targets_identified}/{state.targets_required}",
                "objectives_met": state.objectives_met,
                "mission_complete": state.mission_complete,
                "rtb_progress": round(state.rtb_progress, 4),
                "alive": {"red": state.alive_red, "blue": state.alive_blue},
            },
        )


class SearchMissionTraceRecorder:
    """Detect milestones and write trace file (no stdout)."""

    def __init__(
        self,
        writer: MissionTraceWriter,
        *,
        interval: int = 50,
    ) -> None:
        self._writer = writer
        self._interval = max(1, int(interval))
        self._last_phase: Optional[str] = None
        self._objectives_logged = False
        self._complete_logged = False
        self._alive_cache: Dict[str, bool] = {}
        self._formation_events_seen = 0
        self._last_adaptation: Dict[str, int] = {}

    @property
    def path(self) -> Path:
        return self._writer.path

    def on_session_start(self, meta: Dict[str, Any]) -> None:
        self._writer.emit("session_start", meta)

    def on_session_end(self, meta: Dict[str, Any]) -> None:
        self._writer.emit("session_end", meta)
        self._writer.close()

    def on_snapshot(self, snap: Dict[str, Any], env: Any = None) -> None:
        state = SearchMissionState.from_snapshot(snap, env)
        metrics = snap.get("cluster_metrics") or {}
        if state.step % self._interval == 0:
            self._writer.tick(state)
            self._writer.emit(
                "adaptation_tick",
                {
                    "step": state.step,
                    "decision_mode": (snap.get("cluster") or {}).get("decision_mode"),
                    "gap_ratio": round(float(metrics.get("gap_ratio") or 0.0), 4),
                    "gap_cells": int(metrics.get("gap_cells") or 0),
                    "formation_splits": int(metrics.get("formation_splits") or 0),
                    "formation_merges": int(metrics.get("formation_merges") or 0),
                    "adaptation_events": int(metrics.get("adaptation_events") or 0),
                },
            )

        self._emit_formation_events(snap, state.step)
        self._emit_adaptation_deltas(metrics, state.step)

        if self._last_phase is not None and state.phase != self._last_phase:
            self._writer.emit(
                "phase_change",
                {"step": state.step, "from": self._last_phase, "to": state.phase},
            )
        self._last_phase = state.phase

        if state.objectives_met and not self._objectives_logged:
            self._objectives_logged = True
            self._writer.emit(
                "objectives_met",
                {
                    "step": state.step,
                    "coverage": state.coverage,
                    "identified": f"{state.targets_identified}/{state.targets_required}",
                },
            )

        if state.mission_complete and not self._complete_logged:
            self._complete_logged = True
            self._writer.emit(
                "mission_complete",
                {
                    "step": state.step,
                    "rtb_progress": state.rtb_progress,
                    "success": True,
                },
            )

        self._detect_agent_loss(snap, env, state.step)

    def _emit_formation_events(self, snap: Dict[str, Any], step: int) -> None:
        events = snap.get("formation_events")
        if not isinstance(events, list):
            return
        new_events = events[self._formation_events_seen :]
        self._formation_events_seen = len(events)
        for item in new_events:
            if not isinstance(item, dict):
                continue
            event_type = str(item.get("type") or "")
            if event_type == "split":
                self._writer.emit(
                    "formation_split",
                    {
                        "step": int(item.get("step") or step),
                        "source": item.get("source"),
                        "created": item.get("created"),
                        "reason": item.get("reason"),
                    },
                )
            elif event_type == "merge":
                self._writer.emit(
                    "formation_merge",
                    {
                        "step": int(item.get("step") or step),
                        "source": item.get("source"),
                        "merged": item.get("merged"),
                        "reason": item.get("reason"),
                    },
                )

    def _emit_adaptation_deltas(self, metrics: Dict[str, Any], step: int) -> None:
        if not isinstance(metrics, dict):
            return
        counters = {
            "formation_splits": int(metrics.get("formation_splits") or 0),
            "formation_merges": int(metrics.get("formation_merges") or 0),
            "adaptation_events": int(metrics.get("adaptation_events") or 0),
        }
        if not self._last_adaptation:
            self._last_adaptation = dict(counters)
            return
        for key, value in counters.items():
            prev = int(self._last_adaptation.get(key, 0))
            if value > prev:
                self._writer.emit(
                    "adaptation_event",
                    {"step": step, "metric": key, "from": prev, "to": value},
                )
        self._last_adaptation = dict(counters)

    def _detect_agent_loss(self, snap: Dict[str, Any], env: Any, step: int) -> None:
        current: Dict[str, bool] = {}
        if env is not None:
            for uid, agent in getattr(env, "agents", {}).items():
                current[str(uid)] = bool(getattr(agent, "is_alive", True))
        else:
            for agent in snap.get("agents") or []:
                uid = str(agent.get("uid") or "")
                if uid:
                    current[uid] = bool(agent.get("alive", True))

        for uid, alive in current.items():
            if uid in self._alive_cache and self._alive_cache[uid] and not alive:
                side = "red" if uid.startswith("A") else "blue"
                reason = "crash"
                if env is not None and uid in env.agents:
                    agent = env.agents[uid]
                    if getattr(agent, "is_shotdown", False):
                        reason = "shotdown"
                    elif getattr(agent, "is_crash", False):
                        reason = "crash"
                self._writer.emit(
                    "agent_lost",
                    {"step": step, "uid": uid, "side": side, "reason": reason},
                )
        self._alive_cache = current


def open_trace_for_session(
    session_id: str,
    *,
    task_id: Optional[int] = None,
    interval: int = 50,
) -> Optional[SearchMissionTraceRecorder]:
    if not trace_enabled():
        return None
    path = default_trace_path(session_id, task_id=task_id)
    writer = MissionTraceWriter(path)
    return SearchMissionTraceRecorder(writer, interval=interval)
