"""Resolve avoidance planning groups from live formations / stored plan."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Sequence


@dataclass(frozen=True)
class AvoidancePlanningGroup:
    group_id: str
    leader_uid: str
    member_uids: tuple[str, ...]
    formation_type: str = "wedge"

    @property
    def size(self) -> int:
        return len(self.member_uids)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "group_id": self.group_id,
            "leader_id": self.leader_uid,
            "member_ids": list(self.member_uids),
            "formation_type": self.formation_type,
        }


def _canonical_formation_type(raw: Any) -> str:
    if raw is None:
        return "line"
    name = getattr(raw, "name", None)
    key = str(name if name is not None else raw).strip().lower().replace("-", "_")
    if key in {"line_abreast", "abreast", "spread", "line"}:
        return "line"
    if key in {"line_astern", "astern", "trail", "column"}:
        return "column"
    if key in {"echelon_left"}:
        return "echelon_left"
    if key in {"echelon", "echelon_right"}:
        return "echelon"
    if key in {"diamond"}:
        return "diamond"
    if key in {"square", "box"}:
        return "square"
    if key in {"wedge", "combat_spread"}:
        return "wedge"
    return key or "line"


def _alive_ego_uids(env) -> List[str]:
    uids: List[str] = []
    for uid in getattr(env, "ego_ids", []) or []:
        agent = env.agents.get(uid)
        if agent is not None and getattr(agent, "is_alive", True):
            uids.append(str(uid))
    uids.sort()
    return uids


def _groups_from_formation_manager(env, ego_uids: Sequence[str]) -> List[AvoidancePlanningGroup]:
    manager = getattr(env, "_formation_manager", None)
    if manager is None or not getattr(manager, "enabled", False):
        return []
    formations = getattr(manager, "formations", None) or {}
    if not formations:
        return []

    ego_set = set(ego_uids)
    claimed: set[str] = set()
    groups: List[AvoidancePlanningGroup] = []
    for fid in sorted(str(key) for key in formations.keys()):
        formation = formations.get(fid)
        if formation is None:
            continue
        leader = getattr(formation, "leader", None)
        if leader is None:
            continue
        leader_uid = str(getattr(leader, "uid", ""))
        if leader_uid not in ego_set:
            continue
        members = [leader_uid]
        for wingman in getattr(formation, "wingmen", None) or []:
            uid = str(getattr(wingman, "uid", ""))
            if uid in ego_set and uid not in members:
                members.append(uid)
        members = [uid for uid in members if uid not in claimed]
        if not members:
            continue
        if leader_uid not in members:
            leader_uid = members[0]
        claimed.update(members)
        groups.append(
            AvoidancePlanningGroup(
                group_id=str(fid),
                leader_uid=leader_uid,
                member_uids=tuple(members),
                formation_type=_canonical_formation_type(getattr(formation, "formation_type", None)),
            )
        )

    # Unassigned ego aircraft become independent singletons.
    for uid in ego_uids:
        if uid in claimed:
            continue
        groups.append(
            AvoidancePlanningGroup(
                group_id=f"solo_{uid}",
                leader_uid=uid,
                member_uids=(uid,),
                formation_type="wedge",
            )
        )
    groups.sort(key=lambda item: item.group_id)
    return groups


def _groups_from_formations_plan(env, ego_uids: Sequence[str]) -> List[AvoidancePlanningGroup]:
    try:
        from ..formation_plan_ops import get_stored_formations_plan
    except Exception:
        return []
    plan = get_stored_formations_plan(env)
    if not plan:
        return []
    ego_set = set(ego_uids)
    claimed: set[str] = set()
    groups: List[AvoidancePlanningGroup] = []
    for index, group in enumerate(plan):
        if not isinstance(group, dict):
            continue
        raw_members = [str(uid) for uid in (group.get("member_ids") or []) if str(uid) in ego_set]
        if not raw_members:
            continue
        members = [uid for uid in raw_members if uid not in claimed]
        if not members:
            continue
        leader_id = str(group.get("leader_id") or members[0])
        if leader_id not in members:
            leader_id = members[0]
        claimed.update(members)
        group_id = str(group.get("formation_id") or group.get("sub_id") or f"plan_{index}")
        groups.append(
            AvoidancePlanningGroup(
                group_id=group_id,
                leader_uid=leader_id,
                member_uids=tuple(members),
                formation_type=_canonical_formation_type(group.get("formation_type")),
            )
        )
    for uid in ego_uids:
        if uid in claimed:
            continue
        groups.append(
            AvoidancePlanningGroup(
                group_id=f"solo_{uid}",
                leader_uid=uid,
                member_uids=(uid,),
                formation_type="wedge",
            )
        )
    groups.sort(key=lambda item: item.group_id)
    return groups


def resolve_avoidance_planning_groups(env) -> List[AvoidancePlanningGroup]:
    """Return planning groups: one path per sub-formation; singletons are independent.

    Prefer live FormationManager, then stored formations_plan, else one group of all ego
    (legacy single-path behavior when no split has been applied).
    """
    ego_uids = _alive_ego_uids(env)
    if not ego_uids:
        return []

    groups = _groups_from_formation_manager(env, ego_uids)
    if groups:
        return groups
    groups = _groups_from_formations_plan(env, ego_uids)
    if groups:
        return groups

    # No formation metadata: keep legacy single shared path for the whole pack.
    return [
        AvoidancePlanningGroup(
            group_id="fleet",
            leader_uid=ego_uids[0],
            member_uids=tuple(ego_uids),
            formation_type=_canonical_formation_type(
                getattr(getattr(env, "config", None), "formation_type", None)
            ),
        )
    ]


def formation_radius_for_count(env, count: int) -> float:
    """Lateral keep-out half-width for a planning group of ``count`` aircraft."""
    import math

    combat = env.system_configs.get_combat()
    override = getattr(combat, "avoidance_formation_radius_m", None)
    if override is not None:
        return max(float(override), 0.0)
    spacing = float(getattr(combat, "formation_target_spacing_m", 250.0) or 250.0)
    lateral_ranks = max(int(math.ceil(max(int(count) - 1, 0) / 2.0)), 0)
    radius = lateral_ranks * spacing
    cap = float(getattr(combat, "avoidance_formation_radius_cap_m", 1500.0) or 1500.0)
    return min(max(radius, 0.0), max(cap, 0.0))
