from .assessment import SituationAssessment
from .coordinator import PerceptionCoordinator

# Backward-compatible alias
SensorCoordinator = PerceptionCoordinator

__all__ = ["PerceptionCoordinator", "SensorCoordinator", "SituationAssessment"]
