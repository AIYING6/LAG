from enum import Enum
from typing import Any, Dict, List


class SimEventType(str, Enum):
    STEP_BEGIN = "step_begin"
    ACTION_APPLIED = "action_applied"
    PHYSICS_TICK = "physics_tick"
    SYSTEMS_UPDATE = "systems_update"
    TASK_STEP = "task_step"
    STEP_END = "step_end"
    MISSILE_LAUNCHED = "missile_launched"
    MISSILE_HIT = "missile_hit"
    MISSILE_MISS = "missile_miss"
    TARGET_DETECTED = "target_detected"
    RADAR_MODE_CHANGED = "radar_mode_changed"


class EventBus:
    """Collects simulation events within an episode for debugging and future hooks."""

    def __init__(self):
        self._events: List[Dict[str, Any]] = []

    def clear(self) -> None:
        self._events.clear()

    def emit(self, event_type: SimEventType, **payload: Any) -> None:
        self._events.append({"type": event_type.value, **payload})

    def drain(self) -> List[Dict[str, Any]]:
        events = list(self._events)
        self._events.clear()
        return events

    @property
    def events(self) -> List[Dict[str, Any]]:
        return self._events
