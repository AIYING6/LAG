"""Cluster-level metrics aggregated into ctx.info['cluster_metrics']."""

from __future__ import annotations

from typing import Any, Dict, Mapping


def build_cluster_metrics(info: Mapping[str, Any], step: int, sim_time: float) -> Dict[str, Any]:
    execution = info.get("execution_metrics") or {}
    plan_progress = 0.0
    phase_remaining_s = 0.0
    if isinstance(execution, dict) and "by_leader" in execution:
        leaders = execution["by_leader"]
        if isinstance(leaders, dict) and leaders:
            first = next(iter(leaders.values()))
            if isinstance(first, dict):
                plan_progress = float(first.get("plan_progress", 0.0))
                phase_remaining_s = float(first.get("phase_remaining_s", 0.0))

    progress = info.get("cluster_mission_progress") or {}
    gap = progress.get("gap") if isinstance(progress, dict) else {}
    if not isinstance(gap, dict):
        gap = {}

    targets_required = int(info.get("cluster_targets_required", 0))
    if targets_required <= 0 and isinstance(progress, dict):
        targets_required = int(progress.get("targets_required", 0))

    objectives_met = bool(info.get("cluster_objectives_met", False))
    mission_complete = bool(info.get("cluster_mission_complete", False))

    return {
        "step": step,
        "sim_time": sim_time,
        "plan_progress": plan_progress,
        "phase_remaining_s": phase_remaining_s,
        "coverage": float(info.get("cluster_coverage", 0.0)),
        "coverage_threshold": float(info.get("cluster_coverage_threshold", 0.85)),
        "targets_tracked": int(info.get("cluster_targets_tracked", 0)),
        "targets_identified": int(info.get("cluster_targets_identified", 0)),
        "identified_target_uids": list(info.get("cluster_identified_target_uids") or []),
        "targets_required": targets_required,
        "targets_destroyed": int(info.get("cluster_targets_destroyed", 0) or 0),
        "targets_alive": int(info.get("cluster_targets_alive", 0) or 0),
        "bda_complete": bool(info.get("cluster_bda_complete", False)),
        "gap_cells": int(info.get("cluster_gap_cells", gap.get("uncovered_count", 0) or 0)),
        "gap_ratio": float(info.get("cluster_gap_ratio", gap.get("uncovered_ratio", 0.0) or 0.0)),
        "objectives_met": objectives_met,
        "objectives_met_step": info.get("cluster_objectives_met_step"),
        "mission_complete": mission_complete,
        "mission_complete_step": info.get("cluster_mission_complete_step"),
        "mission_success": objectives_met and mission_complete,
        "replan_count": int(info.get("cluster_replan_count", 0)),
        "adaptation_events": int(info.get("cluster_adaptation_events", 0)),
        "formation_splits": int(info.get("cluster_formation_splits", 0)),
        "formation_merges": int(info.get("cluster_formation_merges", 0)),
        "rtb_progress": float(info.get("cluster_rtb_progress", 0.0)),
        "pending_commands": len(info.get("cluster_pending_commands") or []),
    }
