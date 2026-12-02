"""Multi-hop tactical mesh reachability (same-team adjacency + BFS)."""

from collections import deque
from typing import Dict, List, Optional


class MeshRouter:
    @staticmethod
    def build_adjacency(env, agent_uids: List[str], link_monitor) -> Dict[str, List[str]]:
        adjacency: Dict[str, List[str]] = {uid: [] for uid in agent_uids}
        uid_set = set(agent_uids)
        seen_pairs = set()

        for uid in agent_uids:
            agent = env.agents[uid]
            if not getattr(agent, "is_alive", True):
                continue
            for partner in getattr(agent, "partners", []) or []:
                if partner.uid not in uid_set or not getattr(partner, "is_alive", True):
                    continue
                pair = tuple(sorted((uid, partner.uid)))
                if pair in seen_pairs:
                    continue
                can_share, _ = link_monitor.can_share(agent, partner)
                if not can_share:
                    continue
                seen_pairs.add(pair)
                adjacency[uid].append(partner.uid)
                adjacency[partner.uid].append(uid)
        return adjacency

    @staticmethod
    def find_path(adjacency: Dict[str, List[str]], start_uid: str, dest_uid: str) -> Optional[List[str]]:
        if start_uid == dest_uid:
            return [start_uid]
        if start_uid not in adjacency:
            return None

        queue = deque([(start_uid, [start_uid])])
        visited = {start_uid}
        while queue:
            current, path = queue.popleft()
            for neighbor in adjacency.get(current, []):
                if neighbor in visited:
                    continue
                next_path = path + [neighbor]
                if neighbor == dest_uid:
                    return next_path
                visited.add(neighbor)
                queue.append((neighbor, next_path))
        return None

    @staticmethod
    def reachable_from(start_uid: str, adjacency: Dict[str, List[str]]) -> List[str]:
        if start_uid not in adjacency:
            return []

        visited = {start_uid}
        queue = deque([start_uid])
        reachable: List[str] = []

        while queue:
            current = queue.popleft()
            for neighbor in adjacency.get(current, []):
                if neighbor in visited:
                    continue
                visited.add(neighbor)
                reachable.append(neighbor)
                queue.append(neighbor)
        return reachable

    @classmethod
    def compute_mesh(cls, env, agent_uids: List[str], link_monitor) -> Dict[str, List[str]]:
        adjacency = cls.build_adjacency(env, agent_uids, link_monitor)
        return {uid: cls.reachable_from(uid, adjacency) for uid in agent_uids}

    @classmethod
    def can_reach(cls, env, agent_uids: List[str], link_monitor, source_uid: str, dest_uid: str) -> bool:
        if source_uid == dest_uid:
            return True
        mesh = cls.compute_mesh(env, agent_uids, link_monitor)
        return dest_uid in mesh.get(source_uid, [])
