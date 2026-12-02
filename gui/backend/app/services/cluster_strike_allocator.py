"""
集群打击单元分配：基于 TaskAllocator 为蓝机分配红方目标。
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple

from envs.JSBSim.systems.mission_planning.task_allocator import AllocationMethod, TaskAllocator


_METHOD_MAP = {
    "GREEDY": AllocationMethod.GREEDY,
    "HUNGARIAN": AllocationMethod.HUNGARIAN,
    "AUCTION": AllocationMethod.AUCTION,
    "WEIGHTED": AllocationMethod.WEIGHTED,
}


class _StrikeAllocatorConfig:
    def __init__(self, method: AllocationMethod):
        self.task_allocator_method = method.name
        self.task_allocator_max_assignments = 8
        self.task_allocator_min_score = 0.1
        self.task_allocator_allow_shared = False
        self.task_max_distance = 80000.0


def allocate_strike_targets(
    *,
    blue_sims: List[Any],
    red_sims: List[Any],
    allocation_method: str = "WEIGHTED",
) -> Tuple[Dict[str, str], str]:
    """返回 blue_uid -> red_uid 分配及算法名称。"""
    if not blue_sims or not red_sims:
        return {}, allocation_method
    method = _METHOD_MAP.get(str(allocation_method or "WEIGHTED").upper(), AllocationMethod.WEIGHTED)
    allocator = TaskAllocator(_StrikeAllocatorConfig(method))
    threats: List[Dict[str, Any]] = []
    for red in red_sims:
        if not getattr(red, "is_alive", True):
            continue
        threats.append({
            "target": red,
            "target_id": str(getattr(red, "uid", "")),
            "score": 0.85,
        })
    if not threats:
        return {}, method.name
    result = allocator.allocate_full(blue_sims, threats)
    assignments: Dict[str, str] = {}
    for blue in blue_sims:
        uid = str(getattr(blue, "uid", ""))
        target_id = result.assignments.get(uid)
        if target_id:
            assignments[uid] = str(target_id)
    return assignments, result.method_used.name


__all__ = ["allocate_strike_targets"]
