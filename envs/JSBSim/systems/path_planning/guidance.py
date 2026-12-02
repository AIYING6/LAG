"""Waypoint guidance for action blending (adapted from CAC mission guidance)."""

from typing import Optional

import numpy as np

from ..command.task_assignment import AssignedTask
from ..command.tracking_modes import compute_rtb_guidance, compute_tracking_guidance


class MissionGuidance:
    """Convert a NEU waypoint into a 4-dim normalized control suggestion."""

    def __init__(self, combat):
        self._combat = combat
        self._heading_gain = float(getattr(combat, "mission_guidance_heading_gain", 1.2))
        self._altitude_gain = float(getattr(combat, "mission_guidance_altitude_gain", 0.8))
        self._altitude_scale = float(getattr(combat, "mission_guidance_altitude_scale", 1000.0))
        self._default_throttle = float(getattr(combat, "mission_guidance_throttle", 0.7))

    def compute_guidance_action(self, agent) -> Optional[np.ndarray]:
        waypoint = getattr(agent, "mission_waypoint", None)
        if waypoint is None:
            return None
        combat = self._combat
        if getattr(agent, "assigned_task", None) == AssignedTask.RTB:
            return compute_rtb_guidance(agent, np.asarray(waypoint, dtype=float), combat)
        return compute_tracking_guidance(agent, np.asarray(waypoint, dtype=float), combat)
