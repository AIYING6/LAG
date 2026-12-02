"""Optional JSON-over-UDP export for comm_network / comm_messages snapshots."""

import json
import socket
from typing import Any, Dict, Optional


class CommUdpBridge:
    def __init__(
        self,
        *,
        host: str = "127.0.0.1",
        port: int = 17777,
        enabled: bool = False,
    ):
        self.host = str(host)
        self.port = int(port)
        self.enabled = bool(enabled)
        self._socket: Optional[socket.socket] = None

    def close(self) -> None:
        if self._socket is not None:
            self._socket.close()
            self._socket = None

    def send_snapshot(
        self,
        *,
        step_index: int,
        comm_network: Dict[str, Any],
        comm_messages: Optional[Dict[str, Any]] = None,
        cluster_snapshot: Optional[Dict[str, Any]] = None,
    ) -> bool:
        if not self.enabled:
            return False

        if cluster_snapshot is not None:
            payload = dict(cluster_snapshot)
            payload.setdefault("step_index", step_index)
            payload.setdefault("comm_network", comm_network)
            payload.setdefault("comm_messages", comm_messages or {})
        else:
            payload = {
                "step_index": step_index,
                "comm_network": comm_network,
                "comm_messages": comm_messages or {},
            }
        data = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")

        if self._socket is None:
            self._socket = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)

        self._socket.sendto(data, (self.host, self.port))
        return True
