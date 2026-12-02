"""Track-strike preset — red ego detects / tracks / engages blue targets."""

from .guidance import (
    STRIKE_TRACKING_ALGORITHMS,
    StrikeTrackingAlgorithm,
    normalize_strike_tracking_algorithm,
)
from .orchestrator import TrackStrikeMissionOrchestrator

__all__ = [
    "TrackStrikeMissionOrchestrator",
    "StrikeTrackingAlgorithm",
    "STRIKE_TRACKING_ALGORITHMS",
    "normalize_strike_tracking_algorithm",
]
