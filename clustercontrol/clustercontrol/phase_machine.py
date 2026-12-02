"""Cluster phase transition reference graph.

Authoritative lifecycle for track_strike / search / avoidance lives in each
mission orchestrator's ``_advance_phases`` (or equivalent). ``next_phase`` here
is only a linear reference order for docs/tests — do not use it to drive
engage gates, BDA, or human Pending.
"""

from __future__ import annotations

from .types import ClusterPhase, ClusterPreset


def initial_phase(preset: ClusterPreset) -> ClusterPhase:
    if preset == ClusterPreset.TRACK_STRIKE:
        return ClusterPhase.PATROL
    return ClusterPhase.TAKEOFF


def next_phase(current: ClusterPhase, preset: ClusterPreset) -> ClusterPhase:
    """Return the next phase in the nominal linear order for ``preset``.

    Real transitions (detect hold, engage envelope, RTB on BDA, etc.) are
    decided by the active mission orchestrator, not this helper.
    """
    order = {
        ClusterPhase.IDLE: ClusterPhase.TAKEOFF,
        ClusterPhase.TAKEOFF: ClusterPhase.PATROL,
        ClusterPhase.PATROL: ClusterPhase.DETECT if preset != ClusterPreset.CLUSTER_AVOIDANCE else ClusterPhase.RTB,
        ClusterPhase.DETECT: ClusterPhase.ENGAGE if preset == ClusterPreset.TRACK_STRIKE else ClusterPhase.RTB,
        ClusterPhase.ENGAGE: ClusterPhase.RTB,
        ClusterPhase.RTB: ClusterPhase.COMPLETE,
        ClusterPhase.COMPLETE: ClusterPhase.COMPLETE,
    }
    return order.get(current, ClusterPhase.IDLE)
