"""Formation plan apply/stabilize/drift-sync — aligned with CAC cluster_jsbsim_runner."""

from __future__ import annotations

from copy import deepcopy
from typing import Any, Dict, List, Optional

DEFAULT_FORMATION_SPACING_M = 50.0


def get_formation_manager(env) -> Any:
    return getattr(env, "_formation_manager", None) or getattr(env, "formation_manager", None)


def spacing_for_group(group: Dict[str, Any]) -> float:
    try:
        return max(10.0, float(group.get("spacing_m") or group.get("spacing") or DEFAULT_FORMATION_SPACING_M))
    except (TypeError, ValueError):
        return DEFAULT_FORMATION_SPACING_M


def stabilize_formations(env, coalition: str) -> None:
    """Lock friendly formations to user-selected types (disable auto tactical reshaping)."""
    fm = get_formation_manager(env)
    if fm is None:
        return
    target = str(coalition or "red").lower()
    for formation in fm.formations.values():
        leader = getattr(formation, "leader", None)
        if leader is None:
            continue
        if str(getattr(leader, "color", "")).lower() == target:
            formation._dynamic_formation_enabled = False
            formation.auto_adjust_formation = False


def _coalition_uids(env, coalition: str) -> set[str]:
    target = str(coalition or "red").lower()
    return {
        str(uid)
        for uid, agent in (getattr(env, "agents", None) or {}).items()
        if str(getattr(agent, "color", "")).lower() == target and getattr(agent, "is_alive", True)
    }


def formations_match_plan(env, plan: List[Dict[str, Any]], coalition: str) -> bool:
    """True when JSBSim formations for ``coalition`` mirror the runtime plan."""
    fm = get_formation_manager(env)
    if fm is None:
        return False
    if not plan:
        target = str(coalition or "red").lower()
        for formation in fm.formations.values():
            leader = getattr(formation, "leader", None)
            if leader is not None and str(getattr(leader, "color", "")).lower() == target:
                return True
        return False

    coalition_uids = _coalition_uids(env, coalition)
    assigned: set[str] = set()
    for group in plan:
        formation_id = str(group.get("formation_id") or group.get("sub_id") or "")
        member_ids = [str(uid) for uid in (group.get("member_ids") or []) if str(uid) in env.agents]
        if not member_ids:
            continue
        leader_id = str(group.get("leader_id") or member_ids[0])
        if leader_id not in member_ids:
            leader_id = member_ids[0]
        formation = fm.get_formation(formation_id) if hasattr(fm, "get_formation") else fm.formations.get(formation_id)
        if formation is None or formation.leader is None:
            return False
        if str(formation.leader.uid) != leader_id:
            return False
        expected_wingmen = {uid for uid in member_ids if uid != leader_id}
        actual_wingmen = {w.uid for w in (formation.wingmen or [])}
        if actual_wingmen != expected_wingmen:
            return False
        assigned.update(member_ids)
    return assigned == coalition_uids


def sync_formations_from_plan(env, plan: List[Dict[str, Any]], coalition: str) -> None:
    """Keep spacing / type / membership aligned with the runtime formations plan."""
    from envs.JSBSim.systems.formation import FormationRole, FormationType

    fm = get_formation_manager(env)
    if fm is None or not plan:
        return
    for group in plan:
        formation_id = str(group.get("formation_id") or group.get("sub_id") or "")
        if not formation_id:
            continue
        formation = fm.get_formation(formation_id) if hasattr(fm, "get_formation") else fm.formations.get(formation_id)
        if formation is None:
            continue
        base_spacing = spacing_for_group(group)
        formation.formation_type = FormationType.from_string(str(group.get("formation_type") or "wedge"))
        member_ids = [str(uid) for uid in (group.get("member_ids") or []) if str(uid) in env.agents]
        leader_id = str(group.get("leader_id") or (member_ids[0] if member_ids else ""))
        leader = env.agents.get(leader_id)
        if leader is not None:
            formation.spacing = base_spacing
            formation.leader = leader
            formation.wingmen = [
                env.agents[uid]
                for uid in member_ids
                if uid != leader_id and uid in env.agents
            ]
            fm._aircraft_to_formation[leader.uid] = formation_id
            for wingman in formation.wingmen:
                fm._aircraft_to_formation[wingman.uid] = formation_id
                fm._set_aircraft_formation_attrs(wingman, formation, FormationRole.WINGMAN)
            fm._set_aircraft_formation_attrs(leader, formation, FormationRole.LEADER)
        else:
            formation.spacing = base_spacing


def store_formations_plan(env, plan: List[Dict[str, Any]]) -> None:
    setattr(env, "_cluster_formations_plan", deepcopy(list(plan or [])))


def get_stored_formations_plan(env) -> List[Dict[str, Any]]:
    plan = getattr(env, "_cluster_formations_plan", None)
    if isinstance(plan, list) and plan:
        return list(plan)
    return []


def _formation_type_name(formation) -> str:
    ftype = getattr(formation, "formation_type", None)
    if ftype is None:
        return "wedge"
    if hasattr(ftype, "name"):
        return str(ftype.name).lower()
    return str(ftype).lower()


def export_live_formation_store(env) -> Dict[str, Any]:
    """Build formation_store from live FormationManager (not stale step info)."""
    fm = get_formation_manager(env)
    if fm is None or not getattr(fm, "enabled", True):
        return {}
    store: Dict[str, Any] = {}
    for formation_id, formation in fm.formations.items():
        leader = getattr(formation, "leader", None)
        store[str(formation_id)] = {
            "formation_type": _formation_type_name(formation),
            "spacing": float(getattr(formation, "spacing", 900.0) or 900.0),
            "leader_uid": leader.uid if leader is not None else None,
            "wingmen_uids": list(
                dict.fromkeys(
                    wingman.uid
                    for wingman in (formation.wingmen or [])
                    if getattr(wingman, "is_alive", True)
                )
            ),
        }
    return store


def export_friendly_sub_formations(env, coalition: str = "red") -> List[Dict[str, Any]]:
    """Export friendly sub-formations from live JSBSim FormationManager (CAC-style)."""
    fm = get_formation_manager(env)
    if fm is None or not getattr(fm, "enabled", True):
        return []
    target = str(coalition or "red").lower()
    subs: List[Dict[str, Any]] = []
    for formation_id, formation in fm.formations.items():
        leader = getattr(formation, "leader", None)
        if leader is None or str(getattr(leader, "color", "")).lower() != target:
            continue
        leader_id = str(leader.uid)
        member_ids = [leader_id]
        for wingman in formation.wingmen or []:
            if getattr(wingman, "is_alive", True):
                uid = str(wingman.uid)
                if uid not in member_ids:
                    member_ids.append(uid)
        subs.append(
            {
                "sub_id": str(formation_id),
                "formation_type": _formation_type_name(formation),
                "member_ids": member_ids,
                "leader_id": leader_id,
            }
        )
    return subs


def _existing_formation_ids(env) -> set[str]:
    existing: set[str] = set()
    fm = get_formation_manager(env)
    if fm is not None:
        existing |= {str(fid) for fid in fm.formations.keys()}
    for group in get_stored_formations_plan(env):
        fid = group.get("formation_id") or group.get("sub_id")
        if fid:
            existing.add(str(fid))
    config = getattr(env, "config", None)
    formations_cfg = getattr(config, "formations", None) if config is not None else None
    if isinstance(formations_cfg, dict):
        existing |= {str(fid) for fid in formations_cfg.keys()}
    return existing


def next_formation_ids(env, coalition: str, count: int = 1) -> List[str]:
    """Allocate stable formation IDs (red_a, red_b, red_c …) — same scheme as CAC Web UI."""
    prefix = str(coalition or "red").lower()
    existing = _existing_formation_ids(env)
    candidates: List[str] = []
    for letter in "bcdefghijklmnopqrstuvwxyz":
        candidates.append(f"{prefix}_{letter}")
    index = 1
    while len(candidates) < max(count, 1) + 16:
        candidates.append(f"{prefix}_{index}")
        index += 1
    allocated: List[str] = []
    for cand in candidates:
        if cand in existing:
            continue
        allocated.append(cand)
        existing.add(cand)
        if len(allocated) >= count:
            break
    while len(allocated) < count:
        fallback = f"{prefix}_{index}"
        index += 1
        if fallback not in existing:
            allocated.append(fallback)
            existing.add(fallback)
    return allocated


def next_formation_id(env, coalition: str) -> str:
    return next_formation_ids(env, coalition, 1)[0]

def ensure_formations_before_step(env, coalition: str) -> bool:
    """Ensure JSBSim formation objects exist before navigation. Returns True if re-applied."""
    fm = get_formation_manager(env)
    if fm is None or not fm.enabled:
        return False
    plan = get_stored_formations_plan(env)
    sync_formations_from_plan(env, plan, coalition)
    if plan and formations_match_plan(env, plan, coalition):
        return False
    if not plan:
        return False
    created = fm.apply_formations_plan(env.agents, plan, coalition=coalition)
    stabilize_formations(env, coalition)
    return bool(created)


def apply_manual_formations_plan(
    env,
    plan: List[Dict[str, Any]],
    *,
    coalition: str,
    step: int = 0,
    hold_steps: int = 120,
) -> Dict[str, Any]:
    """Apply operator plan — CAC-style dissolve/recreate + stabilize + drift guard."""
    fm = get_formation_manager(env)
    if fm is None or not fm.enabled:
        return {"ok": False, "error": "formation_disabled"}
    if not plan:
        return {"ok": False, "error": "empty_plan"}

    created = fm.apply_formations_plan(env.agents, plan, coalition=coalition)
    if not created:
        return {"ok": False, "error": "apply_plan_failed"}

    store_formations_plan(env, plan)
    stabilize_formations(env, coalition)
    setattr(env, "_manual_formation_hold_until_step", int(step) + int(hold_steps))
    return {
        "ok": True,
        "created": list(created),
        "hold_until_step": int(step) + int(hold_steps),
    }
