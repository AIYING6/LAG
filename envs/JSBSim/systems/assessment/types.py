from enum import IntEnum


class ThreatLevel(IntEnum):
    NONE = 0
    LOW = 1
    MEDIUM = 2
    HIGH = 3
    CRITICAL = 4


THREAT_LEVEL_NAMES = ("none", "low", "medium", "high", "critical")


def threat_level_name(level: ThreatLevel) -> str:
    return THREAT_LEVEL_NAMES[int(level)]
