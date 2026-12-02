"""Track-strike guidance algorithms (Web-selectable trio).

Mirrors search route modes / avoidance path planners: three distinct intercept
styles chosen at mission start, orthogonal to cluster_decision_mode.
"""

from __future__ import annotations

from enum import Enum
from typing import Any, Dict, Optional

import numpy as np


class StrikeTrackingAlgorithm(str, Enum):
    """User-selectable intercept / track algorithms for track_strike."""

    LEAD_PURSUIT = "lead_pursuit"
    PROPORTIONAL_NAV = "proportional_nav"
    PURE_PURSUIT = "pure_pursuit"

    @classmethod
    def from_string(cls, value: Optional[str]) -> "StrikeTrackingAlgorithm":
        normalized = str(value or "").strip().lower().replace("-", "_")
        aliases = {
            "lead": cls.LEAD_PURSUIT,
            "lead_pursuit_guidance": cls.LEAD_PURSUIT,
            "pn": cls.PROPORTIONAL_NAV,
            "proportional": cls.PROPORTIONAL_NAV,
            "pure": cls.PURE_PURSUIT,
            "direct": cls.PURE_PURSUIT,
            "direct_intercept": cls.PURE_PURSUIT,
            "pursuit": cls.PURE_PURSUIT,
        }
        if normalized in aliases:
            return aliases[normalized]
        for member in cls:
            if member.value == normalized:
                return member
        return cls.LEAD_PURSUIT


STRIKE_TRACKING_ALGORITHMS = tuple(member.value for member in StrikeTrackingAlgorithm)


def normalize_strike_tracking_algorithm(value: Optional[str]) -> str:
    return StrikeTrackingAlgorithm.from_string(value).value


def resolve_strike_tracking_algorithm(combat_or_cfg: Any = None, override: Optional[str] = None) -> StrikeTrackingAlgorithm:
    if override is not None:
        return StrikeTrackingAlgorithm.from_string(override)
    if combat_or_cfg is None:
        return StrikeTrackingAlgorithm.LEAD_PURSUIT
    raw = getattr(combat_or_cfg, "strike_tracking_algorithm", None)
    if raw is None and isinstance(combat_or_cfg, dict):
        raw = combat_or_cfg.get("strike_tracking_algorithm")
    return StrikeTrackingAlgorithm.from_string(raw)


def compute_pure_pursuit_waypoint(agent, target) -> np.ndarray:
    """Fly directly at the target's current position (cruise altitude held)."""
    from envs.JSBSim.systems.command.tracking_modes import ensure_patrol_cruise_altitude_m

    target_pos = np.asarray(target.get_position(), dtype=float).copy()
    agent_pos = np.asarray(agent.get_position(), dtype=float)
    target_pos[2] = ensure_patrol_cruise_altitude_m(agent, fallback_alt_m=float(agent_pos[2]))
    return target_pos


def _ensure_min_lead_along_track(
    target,
    waypoint: np.ndarray,
    *,
    min_lead_m: float,
) -> np.ndarray:
    """Push the aim point farther along target track so lead stays map-visible."""
    wp = np.asarray(waypoint, dtype=float).copy()
    target_pos = np.asarray(target.get_position(), dtype=float)
    target_vel = np.asarray(getattr(target, "get_velocity", lambda: np.zeros(3))(), dtype=float)
    offset = wp[:2] - target_pos[:2]
    if float(np.linalg.norm(offset)) >= float(min_lead_m):
        return wp
    speed = float(np.linalg.norm(target_vel[:2]))
    if speed > 1.0:
        direction = target_vel[:2] / speed
    else:
        # Stationary / slow target: still offset along last heading or +X.
        direction = offset / max(float(np.linalg.norm(offset)), 1e-6) if float(np.linalg.norm(offset)) > 1.0 else np.array([1.0, 0.0])
    wp[0] = float(target_pos[0] + direction[0] * min_lead_m)
    wp[1] = float(target_pos[1] + direction[1] * min_lead_m)
    return wp


def compute_strike_intercept_waypoint(
    agent,
    target,
    algorithm: StrikeTrackingAlgorithm,
) -> np.ndarray:
    """Live-target intercept point for the selected algorithm.

    - lead_pursuit: longer predicted intercept ahead of the target
    - proportional_nav: short collision-course lead + PN heading law
    - pure_pursuit: aim at the target's current position + direct heading law
    """
    from envs.JSBSim.systems.command.tracking_modes import compute_lead_pursuit_waypoint

    if algorithm == StrikeTrackingAlgorithm.LEAD_PURSUIT:
        # Far lead + minimum along-track offset so F-16 and rotary both cut
        # across the target track instead of collapsing into pure chase.
        wp = compute_lead_pursuit_waypoint(agent, target, lead_time_s=24.0, min_lead_s=12.0)
        return _ensure_min_lead_along_track(target, wp, min_lead_m=2200.0)
    if algorithm == StrikeTrackingAlgorithm.PROPORTIONAL_NAV:
        # Short lead so PN LOS-rate law works on a near-future intercept, not pure chase.
        wp = compute_lead_pursuit_waypoint(agent, target, lead_time_s=3.5, min_lead_s=0.8)
        return _ensure_min_lead_along_track(target, wp, min_lead_m=450.0)
    return compute_pure_pursuit_waypoint(agent, target)


def smooth_strike_waypoint(
    agent,
    waypoint: np.ndarray,
    *,
    alpha: float = 0.35,
) -> np.ndarray:
    """EMA-smooth intercept WPs so lead jumps don't thrash bank each step."""
    wp = np.asarray(waypoint, dtype=float).copy()
    prev = getattr(agent, "_strike_wp_smooth", None)
    if prev is not None:
        try:
            prev_arr = np.asarray(prev, dtype=float)
            if prev_arr.shape == wp.shape and np.all(np.isfinite(prev_arr)):
                a = float(np.clip(alpha, 0.05, 1.0))
                wp = a * wp + (1.0 - a) * prev_arr
        except Exception:
            pass
    agent._strike_wp_smooth = wp.copy()
    return wp


def frozen_lla_to_neu(frozen: Dict[str, float], env) -> np.ndarray:
    from envs.JSBSim.utils.utils import LLA2NEU

    bfc = getattr(getattr(env, "config", None), "battle_field_center", None) or [120.0, 60.0, 0.0]
    lon0 = float(bfc[0])
    lat0 = float(bfc[1])
    alt0 = float(bfc[2] if isinstance(bfc, (list, tuple)) and len(bfc) > 2 else 0.0)
    return np.asarray(
        LLA2NEU(float(frozen["lon"]), float(frozen["lat"]), float(frozen["alt"]), lon0, lat0, alt0),
        dtype=float,
    )


def command_tracking_mode_for_algorithm(
    algorithm: StrikeTrackingAlgorithm,
    *,
    fixed_target: bool,
) -> str:
    """Map strike algorithm → low-level command_tracking_mode.

    Open-loop fixed LLA still uses fixed_waypoint so MissionGuidance holds the
    frozen coordinate; closed/human use the algorithm's guidance law.

    lead_pursuit / pure_pursuit both steer with capped preset_route heading —
    the intercept *waypoint* already encodes the style. Only proportional_nav
    uses the PN bank law (previously lead also used PN and saturated ±1 bank).
    """
    if fixed_target:
        return "fixed_waypoint"
    if algorithm == StrikeTrackingAlgorithm.PROPORTIONAL_NAV:
        return "proportional_nav"
    # lead_pursuit + pure_pursuit: fly to intercept/current WP with bank caps
    return "preset_route"
