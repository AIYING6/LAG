"""Decision mode branches: open_loop / software_closed / human_in_loop."""

from __future__ import annotations

from .types import ClusterDecisionMode


def allows_situational_adaptation(mode: ClusterDecisionMode) -> bool:
    return mode in (ClusterDecisionMode.SOFTWARE_CLOSED, ClusterDecisionMode.HUMAN_IN_LOOP)


def allows_auto_gap_response(mode: ClusterDecisionMode) -> bool:
    """Only full closed-loop may split/merge without operator approval."""
    return mode == ClusterDecisionMode.SOFTWARE_CLOSED


def allows_runtime_sensor_boundary(mode: ClusterDecisionMode) -> bool:
    """Open-loop patrol keeps pre-planned waypoints; no per-step boundary clamp."""
    return mode != ClusterDecisionMode.OPEN_LOOP


def requires_gap_approval(mode: ClusterDecisionMode) -> bool:
    """Human-in-loop queues focus_recon before aircraft deviate to fill gaps."""
    return mode == ClusterDecisionMode.HUMAN_IN_LOOP


def requires_human_approval(mode: ClusterDecisionMode) -> bool:
    return mode == ClusterDecisionMode.HUMAN_IN_LOOP


def uses_fixed_target_strike(mode: ClusterDecisionMode) -> bool:
    """Open-loop strike uses coordinates captured at detection, not live tracking."""
    return mode == ClusterDecisionMode.OPEN_LOOP


def allows_strike_reassignment(mode: ClusterDecisionMode) -> bool:
    """Open-loop freezes first assignment; closed/human may reassign after kills."""
    return mode != ClusterDecisionMode.OPEN_LOOP


def allows_auto_engage(mode: ClusterDecisionMode) -> bool:
    """Human must approve engage; open/closed may enter engage automatically."""
    return mode != ClusterDecisionMode.HUMAN_IN_LOOP


def allows_auto_restrike(mode: ClusterDecisionMode) -> bool:
    """Only software-closed auto-resumes weapons after a strike wave."""
    return mode == ClusterDecisionMode.SOFTWARE_CLOSED


def requires_restrike_approval(mode: ClusterDecisionMode) -> bool:
    """Human-in-loop queues restrike before another weapons-free wave."""
    return mode == ClusterDecisionMode.HUMAN_IN_LOOP


def allows_avoidance_runtime_replan(mode: ClusterDecisionMode) -> bool:
    """Open-loop freezes the initial path; closed/human may replan at runtime."""
    return mode != ClusterDecisionMode.OPEN_LOOP


def activates_avoidance_replan_automatically(mode: ClusterDecisionMode) -> bool:
    """Only software-closed activates a candidate path without operator approval."""
    return mode == ClusterDecisionMode.SOFTWARE_CLOSED


def requires_avoidance_replan_approval(mode: ClusterDecisionMode) -> bool:
    """Human-in-loop queues route_replan before switching the active path."""
    return mode == ClusterDecisionMode.HUMAN_IN_LOOP


def uses_avoidance_situation_threats(mode: ClusterDecisionMode) -> bool:
    """Closed/human may fold situation (enemy/missile) bubbles into replan.

    Open-loop only uses pre-mission static/runtime threats for the initial plan,
    then freezes the path — situation must not unlock mid-flight reroutes.
    """
    return allows_avoidance_runtime_replan(mode)
