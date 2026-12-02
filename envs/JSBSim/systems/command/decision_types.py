"""Command decision types (adapted from CAC command_decision/decision_system.py)."""

from dataclasses import dataclass, field
from enum import IntEnum
from typing import Any, Dict, List, Optional


class DecisionLevel(IntEnum):
    STRATEGIC = 1
    TACTICAL = 2
    EXECUTION = 3


class CommandType(IntEnum):
    ATTACK = 1
    DEFEND = 2
    EVADE = 3
    SUPPORT = 4
    INTERCEPT = 5
    PATROL = 6
    RTB = 7
    BREAK = 8
    FORMATION = 9
    WEAPONS_FREE = 10
    WEAPONS_HOLD = 11
    REJOIN = 12


class EngagementRule(IntEnum):
    WEAPONS_FREE = 0
    WEAPONS_TIGHT = 1
    WEAPONS_HOLD = 2

    @classmethod
    def from_string(cls, name: str) -> "EngagementRule":
        if name is None:
            return cls.WEAPONS_FREE
        name_upper = str(name).upper().replace("-", "_").replace(" ", "_")
        for member in cls:
            if member.name == name_upper:
                return member
        return cls.WEAPONS_FREE


@dataclass
class Command:
    cmd_type: CommandType
    payload: Dict[str, Any] = field(default_factory=dict)
    priority: int = 0
    level: DecisionLevel = DecisionLevel.TACTICAL
    target_id: Optional[str] = None
    receiver_id: Optional[str] = None
    timestamp: float = 0.0
    ttl: float = 30.0

    def is_expired_at(self, current_time: float) -> bool:
        return current_time - self.timestamp > self.ttl

    def to_dict(self) -> Dict[str, Any]:
        return {
            "cmd_type": self.cmd_type.name,
            "payload": self.payload,
            "priority": self.priority,
            "level": self.level.name,
            "target_id": self.target_id,
            "receiver_id": self.receiver_id,
            "timestamp": self.timestamp,
            "ttl": self.ttl,
        }


@dataclass
class DecisionContext:
    threat_level: int = 0
    top_threat_id: Optional[str] = None
    threat_count: int = 0
    formation_id: Optional[str] = None
    wingmen_count: int = 0
    wingmen_alive: int = 0
    missiles_remaining: int = 0
    health_norm: float = 1.0
    enemy_count: int = 0
    min_enemy_distance: Optional[float] = None
    has_missile_warning: bool = False
    attack_window_open: bool = False
    overall_score: Optional[float] = None
    recommended_phase: Optional[str] = None
    battlefield_advantage: Optional[str] = None


@dataclass
class DecisionResult:
    commands: List[Command] = field(default_factory=list)
    recommended_action: str = "patrol"
    confidence: float = 0.0
    reasoning: str = ""
    context: Optional[DecisionContext] = None
    task_plan: Optional[Any] = None
    execution_metrics: Optional[Any] = None

    def to_dict(self) -> Dict[str, Any]:
        payload = {
            "recommended_action": self.recommended_action,
            "confidence": self.confidence,
            "reasoning": self.reasoning,
            "commands": [command.to_dict() for command in self.commands],
            "context": {
                "threat_level": self.context.threat_level,
                "top_threat_id": self.context.top_threat_id,
                "threat_count": self.context.threat_count,
                "formation_id": self.context.formation_id,
                "wingmen_alive": self.context.wingmen_alive,
                "missiles_remaining": self.context.missiles_remaining,
                "has_missile_warning": self.context.has_missile_warning,
                "attack_window_open": self.context.attack_window_open,
                "overall_score": self.context.overall_score,
                "recommended_phase": self.context.recommended_phase,
                "battlefield_advantage": self.context.battlefield_advantage,
            } if self.context is not None else {},
        }
        if self.task_plan is not None and hasattr(self.task_plan, "to_dict"):
            payload["task_plan"] = self.task_plan.to_dict()
        if self.execution_metrics is not None and hasattr(self.execution_metrics, "to_dict"):
            payload["execution_metrics"] = self.execution_metrics.to_dict()
        return payload
