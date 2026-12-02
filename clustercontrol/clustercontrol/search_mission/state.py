"""Search mission runtime state snapshot (L1 view)."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict


@dataclass
class SearchMissionState:
    step: int = 0
    phase: str = "patrol"
    coverage: float = 0.0
    targets_identified: int = 0
    targets_required: int = 0
    objectives_met: bool = False
    mission_complete: bool = False
    rtb_progress: float = 0.0
    alive_red: int = 0
    alive_blue: int = 0
    extra: Dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_snapshot(cls, snap: Dict[str, Any], env: Any = None) -> "SearchMissionState":
        cluster = snap.get("cluster") or {}
        metrics = snap.get("cluster_metrics") or {}
        alive_red = alive_blue = 0
        if env is not None:
            ego_ids = getattr(env, "ego_ids", []) or []
            enm_ids = getattr(env, "enm_ids", []) or []
            agents = getattr(env, "agents", {}) or {}
            alive_red = sum(
                1 for uid in ego_ids if uid in agents and getattr(agents[uid], "is_alive", True)
            )
            alive_blue = sum(
                1 for uid in enm_ids if uid in agents and getattr(agents[uid], "is_alive", True)
            )
        else:
            for agent in snap.get("agents") or []:
                if not agent.get("alive", True):
                    continue
                color = str(agent.get("color", "")).lower()
                if color == "red":
                    alive_red += 1
                elif color == "blue":
                    alive_blue += 1
        return cls(
            step=int(snap.get("step") or snap.get("step_index") or 0),
            phase=str(cluster.get("phase") or "patrol"),
            coverage=float(metrics.get("coverage") or 0.0),
            targets_identified=int(metrics.get("targets_identified") or 0),
            targets_required=int(metrics.get("targets_required") or 0),
            objectives_met=bool(metrics.get("objectives_met") or cluster.get("objectives_met")),
            mission_complete=bool(metrics.get("mission_complete") or cluster.get("mission_complete")),
            rtb_progress=float(metrics.get("rtb_progress") or snap.get("cluster_rtb_progress") or 0.0),
            alive_red=alive_red,
            alive_blue=alive_blue,
        )
