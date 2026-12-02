"""Structured task plans and execution time metrics for command decision."""

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

import numpy as np

from .decision_types import DecisionContext

ACTION_PHASE_DURATIONS: Dict[str, float] = {
    "patrol": 120.0,
    "monitor": 90.0,
    "engage": 60.0,
    "attack": 30.0,
    "approach": 60.0,
    "evade": 15.0,
    "rtb": 180.0,
    "defend": 45.0,
}


@dataclass
class TaskPhase:
    phase_id: str
    name: str
    assigned_uids: List[str] = field(default_factory=list)
    target_id: Optional[str] = None
    waypoint: Optional[List[float]] = None
    estimated_duration_s: float = 60.0
    eta_s: float = 60.0

    def to_dict(self) -> Dict[str, Any]:
        return {
            "phase_id": self.phase_id,
            "name": self.name,
            "assigned_uids": list(self.assigned_uids),
            "target_id": self.target_id,
            "waypoint": list(self.waypoint) if self.waypoint is not None else None,
            "estimated_duration_s": float(self.estimated_duration_s),
            "eta_s": float(self.eta_s),
        }


@dataclass
class TaskPlan:
    plan_id: str
    phases: List[TaskPhase] = field(default_factory=list)
    total_estimated_duration_s: float = 0.0
    created_at_s: float = 0.0
    recommended_action: str = "patrol"

    def to_dict(self) -> Dict[str, Any]:
        return {
            "plan_id": self.plan_id,
            "phases": [phase.to_dict() for phase in self.phases],
            "total_estimated_duration_s": float(self.total_estimated_duration_s),
            "created_at_s": float(self.created_at_s),
            "recommended_action": self.recommended_action,
        }


@dataclass
class ExecutionMetrics:
    phase_index: int = 0
    phase_elapsed_s: float = 0.0
    phase_remaining_s: float = 0.0
    plan_progress: float = 0.0

    def to_dict(self) -> Dict[str, Any]:
        return {
            "phase_index": int(self.phase_index),
            "phase_elapsed_s": float(self.phase_elapsed_s),
            "phase_remaining_s": float(self.phase_remaining_s),
            "plan_progress": float(self.plan_progress),
        }


class TaskPlanBuilder:
    """Build structured task plans from strategic decisions."""

    def __init__(self, default_phase_duration_s: float = 60.0):
        self._default_phase_duration_s = default_phase_duration_s
        self._plan_seq = 0

    def reset(self) -> None:
        self._plan_seq = 0

    def build(
        self,
        *,
        leader_uid: str,
        wingman_uids: List[str],
        strategic_action: str,
        context: DecisionContext,
        leader,
        env,
        path_estimated_time_s: Optional[float] = None,
        current_time_s: float = 0.0,
    ) -> TaskPlan:
        self._plan_seq += 1
        assigned = [leader_uid] + list(wingman_uids)
        waypoint = self._resolve_waypoint(leader, env, context)
        phases: List[TaskPhase] = []
        cumulative_eta = 0.0

        if strategic_action in ("engage", "attack"):
            approach_duration = self._phase_duration(
                "approach",
                path_estimated_time_s or ACTION_PHASE_DURATIONS["approach"],
            )
            attack_duration = self._phase_duration("attack", ACTION_PHASE_DURATIONS["attack"])
            cumulative_eta += approach_duration
            phases.append(
                TaskPhase(
                    phase_id="p1",
                    name="approach",
                    assigned_uids=assigned,
                    target_id=context.top_threat_id,
                    waypoint=waypoint,
                    estimated_duration_s=approach_duration,
                    eta_s=cumulative_eta,
                )
            )
            cumulative_eta += attack_duration
            phases.append(
                TaskPhase(
                    phase_id="p2",
                    name="attack",
                    assigned_uids=list(wingman_uids) or assigned,
                    target_id=context.top_threat_id,
                    waypoint=waypoint,
                    estimated_duration_s=attack_duration,
                    eta_s=cumulative_eta,
                )
            )
        else:
            duration = self._phase_duration(
                strategic_action,
                path_estimated_time_s,
            )
            cumulative_eta = duration
            phases.append(
                TaskPhase(
                    phase_id="p1",
                    name=strategic_action,
                    assigned_uids=assigned,
                    target_id=context.top_threat_id if strategic_action == "monitor" else None,
                    waypoint=waypoint,
                    estimated_duration_s=duration,
                    eta_s=cumulative_eta,
                )
            )

        total = sum(phase.estimated_duration_s for phase in phases)
        return TaskPlan(
            plan_id=f"tp_{leader_uid}_{self._plan_seq:05d}",
            phases=phases,
            total_estimated_duration_s=total,
            created_at_s=current_time_s,
            recommended_action=strategic_action,
        )

    def _phase_duration(self, action: str, override: Optional[float]) -> float:
        if override is not None and override > 0.0:
            return float(override)
        return float(ACTION_PHASE_DURATIONS.get(action, self._default_phase_duration_s))

    @staticmethod
    def _resolve_waypoint(leader, env, context: DecisionContext) -> Optional[List[float]]:
        mission_wp = getattr(leader, "mission_waypoint", None)
        if mission_wp is not None:
            return np.asarray(mission_wp, dtype=float).tolist()
        if context.top_threat_id:
            agents = getattr(env, "agents", {}) or {}
            if context.top_threat_id in agents:
                target = agents[context.top_threat_id]
                if target.is_alive:
                    return target.get_position().copy().tolist()
        pos = leader.get_position()
        if pos is not None:
            return np.asarray(pos, dtype=float).tolist()
        return None


class TaskPlanTracker:
    """Track phase progress for the active task plan."""

    def __init__(self):
        self.active_plan: Optional[TaskPlan] = None
        self.phase_index: int = 0
        self.phase_start_s: float = 0.0

    def reset(self) -> None:
        self.active_plan = None
        self.phase_index = 0
        self.phase_start_s = 0.0

    def set_plan(self, plan: TaskPlan, current_time_s: float) -> None:
        self.active_plan = plan
        self.phase_index = 0
        self.phase_start_s = current_time_s

    def compute_metrics(self, current_time_s: float) -> ExecutionMetrics:
        if self.active_plan is None or not self.active_plan.phases:
            return ExecutionMetrics()

        phases = self.active_plan.phases
        while self.phase_index < len(phases) - 1:
            elapsed_in_phase = current_time_s - self.phase_start_s
            if elapsed_in_phase >= phases[self.phase_index].estimated_duration_s:
                self.phase_start_s += phases[self.phase_index].estimated_duration_s
                self.phase_index += 1
            else:
                break

        current = phases[min(self.phase_index, len(phases) - 1)]
        phase_elapsed = max(0.0, current_time_s - self.phase_start_s)
        phase_remaining = max(0.0, current.estimated_duration_s - phase_elapsed)

        total = self.active_plan.total_estimated_duration_s
        if total <= 0.0:
            progress = 0.0
        else:
            completed = sum(phase.estimated_duration_s for phase in phases[: self.phase_index])
            progress = min(1.0, (completed + min(phase_elapsed, current.estimated_duration_s)) / total)

        return ExecutionMetrics(
            phase_index=self.phase_index,
            phase_elapsed_s=phase_elapsed,
            phase_remaining_s=phase_remaining,
            plan_progress=progress,
        )
