"""
集群指令闸门：实现开环 / 闭环 / 人在回路 三种决策模式。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Any, Dict, List, Literal, Optional
import uuid

from .mission_profiles import ClusterDecisionMode, normalize_decision_mode
from .mission_decision_behaviors import requires_human_approval

ClusterGateStatus = Literal["auto_execute", "pending_approval", "approved", "rejected", "expired"]


class GateAction(str, Enum):
    AUTO_EXECUTE = "auto_execute"
    PENDING_APPROVAL = "pending_approval"


@dataclass
class PendingCommand:
    """待人工确认的指令。"""

    command_id: str
    task_id: int
    action: str
    payload: Dict[str, Any] = field(default_factory=dict)
    status: ClusterGateStatus = "pending_approval"
    created_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    resolved_at: Optional[str] = None
    resolved_by: Optional[str] = None
    reject_reason: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        return {
            "command_id": self.command_id,
            "task_id": self.task_id,
            "action": self.action,
            "payload": dict(self.payload),
            "status": self.status,
            "created_at": self.created_at,
            "resolved_at": self.resolved_at,
            "resolved_by": self.resolved_by,
            "reject_reason": self.reject_reason,
        }


@dataclass
class GateResult:
    status: GateAction
    command: Optional[Dict[str, Any]] = None
    pending: Optional[PendingCommand] = None


class CommandGate:
    """按决策模式决定是否立即执行或等待人工确认。"""

    def __init__(self) -> None:
        self._pending: Dict[int, List[PendingCommand]] = {}
        self._approved: Dict[int, Dict[str, PendingCommand]] = {}

    def submit(
        self,
        *,
        task_id: int,
        action: str,
        payload: Optional[Dict[str, Any]] = None,
        decision_mode: Optional[str] = None,
        preset_type: Optional[str] = None,
    ) -> GateResult:
        mode = normalize_decision_mode(decision_mode)
        command_body = {
            "action": action,
            "payload": dict(payload or {}),
            "decision_mode": mode,
        }
        needs_approval = requires_human_approval(preset_type, mode, action)
        if needs_approval:
            pending = PendingCommand(
                command_id=uuid.uuid4().hex,
                task_id=task_id,
                action=action,
                payload=dict(payload or {}),
            )
            self._pending.setdefault(task_id, []).append(pending)
            return GateResult(status=GateAction.PENDING_APPROVAL, pending=pending)
        return GateResult(status=GateAction.AUTO_EXECUTE, command=command_body)

    def list_pending(self, task_id: int) -> List[PendingCommand]:
        return [
            cmd for cmd in self._pending.get(task_id, [])
            if cmd.status == "pending_approval"
        ]

    def get_pending(self, task_id: int, command_id: str) -> Optional[PendingCommand]:
        for cmd in self._pending.get(task_id, []):
            if cmd.command_id == command_id:
                return cmd
        return None

    def approve(self, task_id: int, command_id: str, operator: str = "operator") -> Optional[PendingCommand]:
        cmd = self.get_pending(task_id, command_id)
        if cmd is None or cmd.status != "pending_approval":
            return None
        cmd.status = "approved"
        cmd.resolved_at = datetime.now(timezone.utc).isoformat()
        cmd.resolved_by = operator
        self._approved.setdefault(task_id, {})[command_id] = cmd
        return cmd

    def reject(self, task_id: int, command_id: str, reason: str = "", operator: str = "operator") -> Optional[PendingCommand]:
        cmd = self.get_pending(task_id, command_id)
        if cmd is None or cmd.status != "pending_approval":
            return None
        cmd.status = "rejected"
        cmd.resolved_at = datetime.now(timezone.utc).isoformat()
        cmd.resolved_by = operator
        cmd.reject_reason = reason or None
        return cmd

    def has_approved_action(self, task_id: int, action: str) -> bool:
        approved = self._approved.get(task_id, {})
        for cmd in approved.values():
            if cmd.action == action and cmd.status == "approved":
                return True
        return False

    def consume_approved(self, task_id: int, action: str) -> Optional[PendingCommand]:
        approved = self._approved.get(task_id, {})
        for command_id, cmd in list(approved.items()):
            if cmd.action == action and cmd.status == "approved":
                cmd.status = "expired"
                return cmd
        return None

    def should_auto_execute(self, decision_mode: Optional[str]) -> bool:
        return normalize_decision_mode(decision_mode) != "human_in_loop"

    def should_use_command_decision(self, decision_mode: Optional[str], execution_mode: str) -> bool:
        mode = normalize_decision_mode(decision_mode)
        if mode == "open_loop":
            return False
        return str(execution_mode or "hybrid").lower() in ("algorithm", "hybrid")

    def clear_task(self, task_id: int) -> None:
        self._pending.pop(task_id, None)
        self._approved.pop(task_id, None)


__all__ = [
    "ClusterGateStatus",
    "GateAction",
    "PendingCommand",
    "GateResult",
    "CommandGate",
]
