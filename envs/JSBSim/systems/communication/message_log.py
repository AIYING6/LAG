"""Rolling per-agent communication message history for UI / UDP export."""

from collections import defaultdict, deque
from typing import Dict, List, Optional, Tuple

from .message_schema import CommMessage


class CommMessageLog:
    def __init__(self, maxlen: int = 20):
        self._maxlen = int(maxlen)
        self._by_uid: Dict[str, deque] = defaultdict(lambda: deque(maxlen=self._maxlen))

    def reset(self) -> None:
        self._by_uid.clear()

    def record(self, observer_uid: str, message: CommMessage) -> None:
        self._by_uid[observer_uid].append(message.to_dict())

    def ingest_collected(self, collected: List[Tuple[str, CommMessage]]) -> None:
        for observer_uid, message in collected:
            self.record(observer_uid, message)

    def ingest_step(
        self,
        env,
        sensor_systems: Dict[str, object],
        network: Dict[str, dict],
        *,
        step_index: int,
        latency_mode: str,
    ) -> None:
        sim_time = float(getattr(env, "current_step", step_index)) * float(env.time_interval)

        for uid, entry in network.items():
            self.record(
                uid,
                CommMessage.link_status(
                    source_uid=uid,
                    timestamp_s=sim_time,
                    step_index=step_index,
                    link_state=str(entry.get("link_state", "up")),
                    latency_ms=float(entry.get("latency_ms", 0.0)),
                    latency_mode=str(entry.get("latency_mode", latency_mode)),
                    packet_loss=float(entry.get("packet_loss", 0.0)),
                ),
            )

            sensor_system = sensor_systems.get(uid)
            if sensor_system is None:
                continue

            agent = env.agents[uid]
            for track in sensor_system.get_shared_tracks():
                if track.source_uid == uid:
                    continue
                incoming = CommMessage.track_share(
                    source_uid=track.source_uid,
                    dest_uid=uid,
                    target_uid=track.target_uid,
                    timestamp_s=sim_time,
                    step_index=step_index,
                    latency_class=latency_mode,
                )
                incoming.direction = "in"
                self.record(uid, incoming)

    def snapshot(self, agent_uids: Optional[List[str]] = None) -> Dict[str, List[dict]]:
        if agent_uids is None:
            return {uid: list(entries) for uid, entries in self._by_uid.items()}
        return {uid: list(self._by_uid.get(uid, [])) for uid in agent_uids}
