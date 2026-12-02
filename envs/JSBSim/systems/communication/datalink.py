from dataclasses import dataclass
from typing import Dict, List, Optional, Set, Tuple

import numpy as np

from .mesh_router import MeshRouter


@dataclass
class SharedTrack:
    target_uid: str
    contact_type: str
    source_uid: str
    range_m: float = 0.0
    age_s: float = 0.0
    last_updated_step: int = 0


class TeamDatalink:
    """Share local radar contacts with partners within comm range and link quality."""

    def __init__(self, max_range_m: float = 200000.0):
        self.max_range_m = float(max_range_m)
        self._shared_by_agent: Dict[str, List[SharedTrack]] = {}

    def reset(self, max_range_m: float = None) -> None:
        self._shared_by_agent.clear()
        if max_range_m is not None:
            self.max_range_m = float(max_range_m)

    def share(
        self,
        env,
        sensor_systems: Dict[str, object],
        *,
        link_monitor=None,
        mesh_map: Optional[Dict[str, List[str]]] = None,
        enable_mesh: bool = True,
        step_index: int = 0,
        rng=None,
    ) -> None:
        self._shared_by_agent.clear()
        for uid in sensor_systems.keys():
            self._shared_by_agent[uid] = []

        agent_uids = list(sensor_systems.keys())
        adjacency = None
        if enable_mesh and mesh_map is not None and link_monitor is not None:
            adjacency = MeshRouter.build_adjacency(env, agent_uids, link_monitor)

        for uid, sensor_system in sensor_systems.items():
            agent = env.agents[uid]
            if not getattr(agent, "is_alive", True):
                continue

            local_contacts = sensor_system.get_local_contacts()
            recipients: Set[str] = set()
            if enable_mesh and mesh_map is not None:
                recipients.update(mesh_map.get(uid, []))
            else:
                for partner in getattr(agent, "partners", []) or []:
                    if partner.uid in sensor_systems:
                        recipients.add(partner.uid)

            for dest_uid in recipients:
                if dest_uid not in sensor_systems or dest_uid == uid:
                    continue
                can_share, partner_link = self._resolve_share_link(
                    env,
                    link_monitor,
                    uid,
                    dest_uid,
                    mesh_map=mesh_map,
                    enable_mesh=enable_mesh,
                    adjacency=adjacency,
                    max_range_m=self.max_range_m,
                )
                if not can_share:
                    continue

                for contact in local_contacts:
                    if partner_link is not None and partner_link.link_state == "degraded":
                        loss = float(partner_link.packet_loss)
                        if rng is not None and loss > 0.0 and rng.random() < loss:
                            continue
                    self._shared_by_agent[dest_uid].append(
                        SharedTrack(
                            target_uid=contact["target_uid"],
                            contact_type=contact["contact_type"],
                            source_uid=uid,
                            range_m=contact.get("range_m", 0.0),
                            age_s=0.0,
                            last_updated_step=step_index,
                        )
                    )

    @staticmethod
    def _resolve_share_link(
        env,
        link_monitor,
        source_uid: str,
        dest_uid: str,
        *,
        mesh_map: Optional[Dict[str, List[str]]],
        enable_mesh: bool,
        adjacency: Optional[Dict[str, List[str]]],
        max_range_m: float,
    ) -> Tuple[bool, Optional[object]]:
        agent_a = env.agents[source_uid]
        agent_b = env.agents[dest_uid]

        if link_monitor is not None:
            can_direct, direct_link = link_monitor.can_share(agent_a, agent_b)
            if can_direct:
                return True, direct_link

            if (
                enable_mesh
                and mesh_map is not None
                and dest_uid in mesh_map.get(source_uid, [])
                and adjacency is not None
            ):
                path = MeshRouter.find_path(adjacency, source_uid, dest_uid)
                if path is None or len(path) < 2:
                    return False, None

                worst_link = None
                for hop_index in range(len(path) - 1):
                    hop_a = env.agents[path[hop_index]]
                    hop_b = env.agents[path[hop_index + 1]]
                    can_hop, hop_link = link_monitor.can_share(hop_a, hop_b)
                    if not can_hop:
                        return False, None
                    if worst_link is None or hop_link.packet_loss > worst_link.packet_loss:
                        worst_link = hop_link
                return True, worst_link

            return False, None

        if max_range_m <= 0:
            return True, None
        distance = float(np.linalg.norm(agent_a.get_position() - agent_b.get_position()))
        return distance <= max_range_m, None

    def get_shared_for(self, agent_uid: str) -> List[SharedTrack]:
        return list(self._shared_by_agent.get(agent_uid, []))

    def get_shared_uids(self, agent_uid: str) -> List[str]:
        return [track.target_uid for track in self._shared_by_agent.get(agent_uid, [])]

    def _in_comm_range(self, agent_a, agent_b) -> bool:
        if self.max_range_m <= 0:
            return True
        distance = float(np.linalg.norm(agent_a.get_position() - agent_b.get_position()))
        return distance <= self.max_range_m
