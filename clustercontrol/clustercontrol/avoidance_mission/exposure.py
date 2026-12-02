"""Threat exposure clock and avoidance objectives helpers."""

from __future__ import annotations

from typing import Any, Sequence

import numpy as np

from envs.JSBSim.systems.path_planning.avoidance.models import CylindricalThreatZone


def step_dt_s(env: Any) -> float:
    return float(getattr(env, "time_interval", 0.2) or 0.2)


def any_alive_ego_in_threat(
    env: Any,
    zones: Sequence[CylindricalThreatZone],
    *,
    margin_m: float = 0.0,
) -> bool:
    if not zones:
        return False
    for uid in getattr(env, "ego_ids", []) or []:
        agent = env.agents.get(uid)
        if agent is None or not getattr(agent, "is_alive", True):
            continue
        pos = np.asarray(agent.get_position(), dtype=float)
        if any(zone.contains(pos, margin_m) for zone in zones):
            return True
    return False


def accumulate_threat_exposure_s(
    current_s: float,
    env: Any,
    zones: Sequence[CylindricalThreatZone],
    *,
    accumulate: bool,
) -> float:
    """Episode-level exposure clock: +dt when any alive ego is inside a hard threat."""
    if not accumulate:
        return float(current_s)
    if any_alive_ego_in_threat(env, zones, margin_m=0.0):
        return float(current_s) + step_dt_s(env)
    return float(current_s)


def objectives_met_avoidance(
    *,
    reached_goal: bool,
    threat_exposure_s: float,
    max_threat_exposure_s: float,
) -> bool:
    return bool(reached_goal) and float(threat_exposure_s) <= float(max_threat_exposure_s)
