"""Unified communication message types (migrated from CAC message.py + indicator extras)."""

from dataclasses import dataclass, field
from enum import IntEnum
from typing import Any, Dict, List, Optional


class CommMessageType(IntEnum):
    """Standard message types — ≥20 entries for indicator compliance."""

    # Situation / perception (1–9)
    TRACK_SHARE = 1
    THREAT_WARNING = 2
    SITUATION_UPDATE = 3
    FUSED_TRACK = 4
    THREAT_ALERT = 5

    # Command (10–19)
    FORMATION_COMMAND = 10
    ATTACK_ASSIGN = 11
    BREAK_COMMAND = 12
    REJOIN_COMMAND = 13
    RTB_COMMAND = 14
    TASK_ASSIGN = 15
    FORMATION_CMD = 16

    # Weapon (20–29)
    WEAPON_STATUS = 20
    LAUNCH_NOTIFY = 21
    KILL_CONFIRM = 22
    MISSILE_GUIDANCE = 23
    TARGET_HANDOFF = 24
    LAUNCH_REPORT = 25
    HIT_REPORT = 26

    # Status (30–39)
    FUEL_STATUS = 30
    DAMAGE_REPORT = 31
    BINGO_FUEL = 32
    SYSTEM_STATUS = 33
    STATUS_REPORT = 34
    HEALTH = 35
    SENSOR_STATUS = 36
    LINK_STATUS = 37

    # Position / planning (40–49)
    POSITION_REPORT = 40
    FORMATION_OFFSET = 41
    WAYPOINT = 42

    # Request / feedback (50–59)
    REQUEST_SUPPORT = 50
    REQUEST_TARGET = 51
    ACKNOWLEDGE = 52
    TASK_ACK = 53
    TASK_COMPLETE = 54

    # Network (60–69)
    HEARTBEAT = 60
    TOPOLOGY_UPDATE = 61
    JAMMING_ALERT = 62

    @property
    def category(self) -> str:
        value = self.value
        if value < 10:
            return "situation"
        if value < 20:
            return "command"
        if value < 30:
            return "weapon"
        if value < 40:
            return "status"
        if value < 50:
            return "position"
        if value < 60:
            return "request"
        return "network"


class CommMessagePriority(IntEnum):
    LOW = 1
    NORMAL = 2
    HIGH = 3
    URGENT = 4
    CRITICAL = 5


COMM_MESSAGE_TYPE_COUNT = len(CommMessageType)
COMM_MESSAGE_SCHEMA_VERSION = 1


@dataclass
class CommMessage:
    msg_type: CommMessageType
    source_uid: str
    timestamp_s: float
    dest_uid: Optional[str] = None
    payload: Dict[str, Any] = field(default_factory=dict)
    priority: CommMessagePriority = CommMessagePriority.NORMAL
    latency_class: str = "low"
    msg_id: Optional[str] = None
    direction: str = "out"
    status: str = "success"

    def to_dict(self) -> Dict[str, Any]:
        return {
            "schema_version": COMM_MESSAGE_SCHEMA_VERSION,
            "msg_id": self.msg_id,
            "type": self.msg_type.name,
            "category": self.msg_type.category,
            "source_uid": self.source_uid,
            "dest_uid": self.dest_uid,
            "timestamp_s": self.timestamp_s,
            "payload": dict(self.payload),
            "priority": self.priority.name.lower(),
            "latency_class": self.latency_class,
            "direction": self.direction,
            "status": self.status,
        }

    @classmethod
    def of_type(
        cls,
        msg_type: CommMessageType,
        *,
        source_uid: str,
        timestamp_s: float,
        dest_uid: Optional[str] = None,
        payload: Optional[Dict[str, Any]] = None,
        priority: CommMessagePriority = CommMessagePriority.NORMAL,
        latency_class: str = "low",
        msg_id: Optional[str] = None,
        direction: str = "out",
        status: str = "success",
    ) -> "CommMessage":
        return cls(
            msg_type=msg_type,
            source_uid=source_uid,
            dest_uid=dest_uid,
            timestamp_s=timestamp_s,
            payload=dict(payload or {}),
            priority=priority,
            latency_class=latency_class,
            msg_id=msg_id,
            direction=direction,
            status=status,
        )

    @classmethod
    def track_share(
        cls,
        *,
        source_uid: str,
        dest_uid: str,
        target_uid: str,
        timestamp_s: float,
        step_index: int,
        latency_class: str = "low",
    ) -> "CommMessage":
        return cls(
            msg_type=CommMessageType.TRACK_SHARE,
            source_uid=source_uid,
            dest_uid=dest_uid,
            timestamp_s=timestamp_s,
            payload={"target_uid": target_uid, "step_index": step_index},
            priority=CommMessagePriority.NORMAL,
            latency_class=latency_class,
            msg_id=f"{source_uid}->{dest_uid}:track:{target_uid}:{step_index}",
            direction="out",
        )

    @classmethod
    def link_status(
        cls,
        *,
        source_uid: str,
        timestamp_s: float,
        step_index: int,
        link_state: str,
        latency_ms: float,
        latency_mode: str,
        packet_loss: float,
    ) -> "CommMessage":
        return cls(
            msg_type=CommMessageType.LINK_STATUS,
            source_uid=source_uid,
            dest_uid=None,
            timestamp_s=timestamp_s,
            payload={
                "step_index": step_index,
                "link_state": link_state,
                "latency_ms": latency_ms,
                "latency_mode": latency_mode,
                "packet_loss": packet_loss,
            },
            priority=CommMessagePriority.LOW,
            latency_class=latency_mode,
            msg_id=f"{source_uid}:link:{step_index}",
            direction="out",
            status="success" if link_state != "down" else "failed",
        )


def list_message_types() -> List[str]:
    return [member.name for member in CommMessageType]


def task_to_message_type(task_name: str) -> Optional[CommMessageType]:
    mapping = {
        "attack": CommMessageType.ATTACK_ASSIGN,
        "formation": CommMessageType.FORMATION_COMMAND,
        "rtb": CommMessageType.RTB_COMMAND,
        "evade": CommMessageType.BREAK_COMMAND,
        "patrol": CommMessageType.TASK_ASSIGN,
        "free": CommMessageType.TASK_ASSIGN,
    }
    return mapping.get(str(task_name or "").lower())
