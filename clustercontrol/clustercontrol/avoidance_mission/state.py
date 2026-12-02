"""Internal phase model for the penetration/avoidance mission."""

from enum import Enum


class AvoidancePhase(str, Enum):
    TAKEOFF = "takeoff"
    FORM_UP = "form_up"
    PENETRATION = "penetration"
    REPLAN_PENDING = "replan_pending"
    BREACH_COMPLETE = "breach_complete"
    RTB = "rtb"
    COMPLETE = "complete"
    FAILED = "failed"
