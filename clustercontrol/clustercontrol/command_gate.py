"""Human-in-the-loop command gate (pending / approve / reject)."""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional


@dataclass
class PendingCommand:
    command_id: str
    action: str
    detail: Dict[str, Any]
    status: str = "pending"

    def to_dict(self) -> Dict[str, Any]:
        return {
            "command_id": self.command_id,
            "action": self.action,
            "detail": self.detail,
            "status": self.status,
        }


class CommandGate:
    def __init__(self) -> None:
        self._pending: Dict[str, PendingCommand] = {}

    def reset(self) -> None:
        self._pending.clear()

    def submit(self, action: str, detail: Optional[Dict[str, Any]] = None) -> PendingCommand:
        cmd = PendingCommand(command_id=str(uuid.uuid4()), action=action, detail=dict(detail or {}))
        self._pending[cmd.command_id] = cmd
        return cmd

    def list_pending(self) -> List[Dict[str, Any]]:
        return [c.to_dict() for c in self._pending.values() if c.status == "pending"]

    def approve(self, command_id: str) -> Optional[PendingCommand]:
        cmd = self._pending.get(command_id)
        if cmd is None or cmd.status != "pending":
            return None
        cmd.status = "approved"
        return cmd

    def reject(self, command_id: str) -> Optional[PendingCommand]:
        cmd = self._pending.get(command_id)
        if cmd is None or cmd.status != "pending":
            return None
        cmd.status = "rejected"
        return cmd
