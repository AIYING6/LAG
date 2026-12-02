"""Search mission L1 facade — trace + future coordinator migration."""

from __future__ import annotations

from typing import Any, Dict, Optional

from .state import SearchMissionState
from .trace import SearchMissionTraceRecorder


class SearchMissionController:
    """Thin controller: observability now; L1 logic remains in ClusterCoordinator until P2 full migration."""

    def __init__(self, trace: Optional[SearchMissionTraceRecorder] = None) -> None:
        self._trace = trace

    @property
    def trace_path(self) -> Optional[str]:
        if self._trace is None:
            return None
        return str(self._trace.path)

    def on_session_start(self, meta: Dict[str, Any]) -> None:
        if self._trace is not None:
            self._trace.on_session_start(meta)

    def on_session_end(self, meta: Dict[str, Any]) -> None:
        if self._trace is not None:
            self._trace.on_session_end(meta)

    def on_step(self, snap: Dict[str, Any], env: Any = None) -> SearchMissionState:
        state = SearchMissionState.from_snapshot(snap, env)
        if self._trace is not None:
            self._trace.on_snapshot(snap, env)
        return state
