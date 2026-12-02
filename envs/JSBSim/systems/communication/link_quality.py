"""Communication link quality model (simplified from CAC comm_manager / datalink)."""

from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple

import numpy as np

LINK_UP = "up"
LINK_DEGRADED = "degraded"
LINK_DOWN = "down"


@dataclass
class PartnerLink:
    partner_uid: str
    link_state: str
    latency_ms: float
    packet_loss: float
    distance_m: float


class CommLinkMonitor:
    """Evaluate inter-agent link state for datalink sharing."""

    def __init__(
        self,
        *,
        max_range_m: float = 200000.0,
        base_latency_ms: float = 50.0,
        base_packet_loss: float = 0.0,
        degraded_range_ratio: float = 0.85,
        jamming: bool = False,
    ):
        self.max_range_m = float(max_range_m)
        self.base_latency_ms = float(base_latency_ms)
        self.base_packet_loss = float(base_packet_loss)
        self.degraded_range_ratio = float(degraded_range_ratio)
        self.jamming = bool(jamming)
        self.latency_mode = "low"

    def reset(self, *, max_range_m: Optional[float] = None, jamming: Optional[bool] = None) -> None:
        if max_range_m is not None:
            self.max_range_m = float(max_range_m)
        if jamming is not None:
            self.jamming = bool(jamming)

    def set_latency_mode(self, mode: str, base_latency_ms: float) -> None:
        self.latency_mode = str(mode or "low").lower()
        self.base_latency_ms = float(base_latency_ms)

    def evaluate_pair(self, agent_a, agent_b) -> PartnerLink:
        distance = float(np.linalg.norm(agent_a.get_position() - agent_b.get_position()))
        if (
            bool(getattr(agent_a, "_comm_forced_down", False))
            or bool(getattr(agent_b, "_comm_forced_down", False))
            or self.jamming
        ):
            return PartnerLink(
                partner_uid=agent_b.uid,
                link_state=LINK_DOWN,
                latency_ms=self.base_latency_ms,
                packet_loss=1.0,
                distance_m=distance,
            )

        if self.max_range_m > 0 and distance > self.max_range_m:
            return PartnerLink(
                partner_uid=agent_b.uid,
                link_state=LINK_DOWN,
                latency_ms=self.base_latency_ms,
                packet_loss=1.0,
                distance_m=distance,
            )

        range_ratio = distance / self.max_range_m if self.max_range_m > 0 else 0.0
        latency_ms = self.base_latency_ms * (1.0 + range_ratio * 2.0)
        packet_loss = min(1.0, self.base_packet_loss + range_ratio * 0.15)

        if range_ratio >= self.degraded_range_ratio or packet_loss >= 0.2:
            link_state = LINK_DEGRADED
        else:
            link_state = LINK_UP

        return PartnerLink(
            partner_uid=agent_b.uid,
            link_state=link_state,
            latency_ms=latency_ms,
            packet_loss=packet_loss,
            distance_m=distance,
        )

    def update_network(self, env, agent_uids: List[str]) -> Dict[str, dict]:
        snapshot: Dict[str, dict] = {}
        for uid in agent_uids:
            agent = env.agents[uid]
            if bool(getattr(agent, "_comm_forced_down", False)):
                snapshot[uid] = {
                    "link_state": LINK_DOWN,
                    "latency_mode": self.latency_mode,
                    "latency_ms": self.base_latency_ms,
                    "packet_loss": 1.0,
                    "partners_reachable": [],
                    "partner_links": {},
                }
                continue
            partner_links: List[PartnerLink] = []
            for partner in getattr(agent, "partners", []) or []:
                if partner.uid not in agent_uids:
                    continue
                partner_links.append(self.evaluate_pair(agent, partner))

            reachable = [link.partner_uid for link in partner_links if link.link_state != LINK_DOWN]
            if not partner_links:
                aggregate = LINK_UP
            elif all(link.link_state == LINK_DOWN for link in partner_links):
                aggregate = LINK_DOWN
            elif any(link.link_state == LINK_DEGRADED for link in partner_links):
                aggregate = LINK_DEGRADED
            else:
                aggregate = LINK_UP

            # Aggregate quality from live links only — a single forced-down peer
            # must not make the rest of the mesh look fully disconnected.
            live_links = [link for link in partner_links if link.link_state != LINK_DOWN]
            latencies = [link.latency_ms for link in live_links]
            avg_latency = float(np.mean(latencies)) if latencies else self.base_latency_ms
            if live_links:
                packet_loss = max(link.packet_loss for link in live_links)
            else:
                packet_loss = 1.0 if partner_links else self.base_packet_loss

            snapshot[uid] = {
                "link_state": aggregate,
                "latency_mode": self.latency_mode,
                "latency_ms": avg_latency,
                "packet_loss": packet_loss,
                "partners_reachable": reachable,
                "partner_links": {
                    link.partner_uid: {
                        "link_state": link.link_state,
                        "latency_ms": link.latency_ms,
                        "packet_loss": link.packet_loss,
                        "distance_m": link.distance_m,
                    }
                    for link in partner_links
                },
            }
        return snapshot

    def can_share(self, agent_a, agent_b) -> Tuple[bool, PartnerLink]:
        link = self.evaluate_pair(agent_a, agent_b)
        return link.link_state != LINK_DOWN, link
