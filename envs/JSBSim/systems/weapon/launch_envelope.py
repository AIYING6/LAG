"""Dynamic launch-envelope evaluation (aspect-aware intercept feasibility)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Optional

import numpy as np


@dataclass(frozen=True)
class LaunchSolution:
    allowed: bool
    range_m: float
    radial_closing_mps: float
    estimated_intercept_s: Optional[float]
    aspect: str
    reason: str


def _positive_intercept_time(
    relative_position: np.ndarray,
    target_velocity: np.ndarray,
    missile_speed_mps: float,
) -> Optional[float]:
    """Solve |r + vt*t| = vm*t for constant-speed approximation."""
    r = np.asarray(relative_position, dtype=float)
    vt = np.asarray(target_velocity, dtype=float)
    vm = max(float(missile_speed_mps), 1.0)

    a = float(np.dot(vt, vt) - vm * vm)
    b = float(2.0 * np.dot(r, vt))
    c = float(np.dot(r, r))

    if abs(a) < 1e-8:
        if abs(b) < 1e-8:
            return None
        t = -c / b
        return t if t > 0.0 else None

    discriminant = b * b - 4.0 * a * c
    if discriminant < 0.0:
        return None

    root = float(np.sqrt(discriminant))
    candidates = [(-b - root) / (2.0 * a), (-b + root) / (2.0 * a)]
    positive = [value for value in candidates if value > 0.0]
    return min(positive) if positive else None


def evaluate_launch_solution(
    shooter,
    target,
    missile_config: Any,
    *,
    max_time_fraction: float = 0.75,
) -> LaunchSolution:
    shooter_pos = np.asarray(shooter.get_position(), dtype=float)
    target_pos = np.asarray(target.get_position(), dtype=float)
    shooter_vel = np.asarray(shooter.get_velocity(), dtype=float)
    target_vel = np.asarray(target.get_velocity(), dtype=float)

    relative_position = target_pos - shooter_pos
    distance = float(np.linalg.norm(relative_position))

    if distance < 1.0:
        return LaunchSolution(True, distance, 0.0, 0.0, "point_blank", "point_blank")

    line_of_sight = relative_position / distance
    relative_velocity = target_vel - shooter_vel
    radial_closing = -float(np.dot(relative_velocity, line_of_sight))

    if radial_closing > 100.0:
        aspect = "head_on"
        range_fraction = 0.80
    elif radial_closing >= -30.0:
        aspect = "crossing"
        range_fraction = 0.50
    else:
        aspect = "tail_chase"
        range_fraction = 0.25

    max_range = float(getattr(missile_config, "max_range", 14000.0) or 14000.0)
    permitted_range = max_range * range_fraction
    if distance > permitted_range:
        return LaunchSolution(
            False,
            distance,
            radial_closing,
            None,
            aspect,
            "outside_aspect_adjusted_range",
        )

    max_speed = float(getattr(missile_config, "max_speed", 850.0) or 850.0)
    effective_speed = max_speed * 0.72
    intercept_time = _positive_intercept_time(
        relative_position,
        target_vel,
        effective_speed,
    )
    if intercept_time is None:
        return LaunchSolution(
            False,
            distance,
            radial_closing,
            None,
            aspect,
            "no_positive_intercept_solution",
        )

    flight_time = float(getattr(missile_config, "flight_time", 60.0) or 60.0)
    max_intercept_time = flight_time * float(max_time_fraction)
    if intercept_time > max_intercept_time:
        return LaunchSolution(
            False,
            distance,
            radial_closing,
            intercept_time,
            aspect,
            "intercept_time_exceeds_energy_budget",
        )

    return LaunchSolution(
        True,
        distance,
        radial_closing,
        intercept_time,
        aspect,
        "launch_solution_valid",
    )


__all__ = ["LaunchSolution", "evaluate_launch_solution"]
