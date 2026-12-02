"""Re-export canonical types from clustercontrol (pip install -e ./clustercontrol)."""

try:
    from clustercontrol.clustercontrol.types import (
        ClusterDecisionMode,
        ClusterPhase,
        ClusterPreset,
        FlightMode,
    )
except ImportError:  # pragma: no cover
    from enum import Enum

    class ClusterPreset(str, Enum):
        SEARCH = "search"
        CLUSTER_AVOIDANCE = "cluster_avoidance"
        TRACK_STRIKE = "track_strike"

        @classmethod
        def from_string(cls, value: str) -> "ClusterPreset":
            normalized = str(value or "").strip().lower()
            for member in cls:
                if member.value == normalized:
                    return member
            raise ValueError(f"Unknown cluster preset: {value!r}")

    class ClusterDecisionMode(str, Enum):
        OPEN_LOOP = "open_loop"
        SOFTWARE_CLOSED = "software_closed"
        HUMAN_IN_LOOP = "human_in_loop"

        @classmethod
        def from_string(cls, value: str) -> "ClusterDecisionMode":
            normalized = str(value or "").strip().lower()
            for member in cls:
                if member.value == normalized:
                    return member
            raise ValueError(f"Unknown cluster decision mode: {value!r}")

    class ClusterPhase(str, Enum):
        IDLE = "idle"
        TAKEOFF = "takeoff"
        PATROL = "patrol"
        DETECT = "detect"
        ENGAGE = "engage"
        RTB = "rtb"
        COMPLETE = "complete"

    class FlightMode(str, Enum):
        RULE_ONLY = "rule_only"
        RL = "rl"
        RL_BLEND = "rl_blend"

        @classmethod
        def from_string(cls, value: str) -> "FlightMode":
            normalized = str(value or "").strip().lower()
            for member in cls:
                if member.value == normalized:
                    return member
            return cls.RULE_ONLY

__all__ = ["ClusterPreset", "ClusterDecisionMode", "ClusterPhase", "FlightMode"]
