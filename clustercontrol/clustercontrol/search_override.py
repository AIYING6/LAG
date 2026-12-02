"""Search human override commands (H1–H5) — direct apply, no Pending."""

from __future__ import annotations

from copy import deepcopy
from typing import Any, Dict, List, Optional

import numpy as np

from .formation_service import FormationService
from .formation_plan_ops import (
    apply_manual_formations_plan,
    ensure_formations_before_step,
)
from .search_patrol import (
    SEARCH_ROUTE_MODES,
    build_patrol_routes_config,
    gap_center_to_neu,
    normalize_search_route_mode,
)
from .types import ClusterPhase


def _coordinator(env):
    return getattr(env, "_cluster_coordinator", None)


def _patrol_guidance(coord):
    """Resolve PatrolGuidance: legacy coord._patrol or mission orchestrator."""
    patrol = getattr(coord, "_patrol", None)
    if patrol is not None:
        return patrol
    for orch_attr in ("_search", "_track_strike"):
        orch = getattr(coord, orch_attr, None)
        if orch is None:
            continue
        patrol = getattr(orch, "_patrol", None)
        if patrol is not None:
            return patrol
    return None


def _search_tracker(coord):
    """Resolve SearchCoverageTracker: legacy flat attr or search orchestrator."""
    tracker = getattr(coord, "_search_tracker", None)
    if tracker is not None:
        return tracker
    orch = getattr(coord, "_search", None)
    if orch is not None:
        return getattr(orch, "_search_tracker", None)
    return None


def _reset_patrol(coord, env) -> None:
    patrol = _patrol_guidance(coord)
    if patrol is not None:
        patrol.reset(env)


def _friendly_coalition(env) -> str:
    from envs.JSBSim.systems.cluster_control.mission_profiles import friendly_coalition_for_preset

    preset = getattr(getattr(env, "config", None), "cluster_preset", None)
    return str(friendly_coalition_for_preset(str(preset or "search"))).lower()


def _get_formation_manager(env):
    return getattr(env, "_formation_manager", None) or getattr(env, "formation_manager", None)


def set_search_area(env, payload: Dict[str, Any]) -> Dict[str, Any]:
    """H1: update mission_geometry.search_area (center / width / height)."""
    config = getattr(env, "config", None)
    if config is None:
        return {"ok": False, "error": "no_config"}
    mg = deepcopy(getattr(config, "mission_geometry", None) or {})
    search = dict(mg.get("search_area") or {})
    if "center" in payload:
        search["center"] = payload["center"]
    if "width_km" in payload:
        search["width_km"] = float(payload["width_km"])
    if "height_km" in payload:
        search["height_km"] = float(payload["height_km"])
    search.setdefault("type", "rect")
    mg["search_area"] = search
    config.mission_geometry = mg
    config.patrol_routes = build_patrol_routes_config(env, mg)
    coord = _coordinator(env)
    if coord is not None:
        tracker = _search_tracker(coord)
        if tracker is not None:
            tracker.reset(env)
        _reset_patrol(coord, env)
    return {"ok": True, "mission_geometry": mg}


def set_route_mode(env, payload: Dict[str, Any]) -> Dict[str, Any]:
    """H2b: switch patrol route generator (lawnmower / parallel / expanding_square)."""
    config = getattr(env, "config", None)
    if config is None:
        return {"ok": False, "error": "no_config"}
    mode = normalize_search_route_mode(payload.get("route_mode") or payload.get("mode"))
    mg = deepcopy(getattr(config, "mission_geometry", None) or {})
    patrol = dict(mg.get("patrol") or {})
    patrol["route_mode"] = mode
    mg["patrol"] = patrol
    config.mission_geometry = mg
    config.patrol_routes = build_patrol_routes_config(env, mg)
    coord = _coordinator(env)
    if coord is not None:
        _reset_patrol(coord, env)
    return {"ok": True, "route_mode": mode, "available_modes": list(SEARCH_ROUTE_MODES)}


def set_patrol_routes(env, payload: Dict[str, Any]) -> Dict[str, Any]:
    """H2: replace patrol_routes dict."""
    routes = payload.get("patrol_routes") or payload.get("routes") or {}
    if not isinstance(routes, dict):
        return {"ok": False, "error": "invalid_routes"}
    env.config.patrol_routes = deepcopy(routes)
    coord = _coordinator(env)
    if coord is not None:
        _reset_patrol(coord, env)
    return {"ok": True, "patrol_routes": routes}


def set_phase(env, phase: str) -> Dict[str, Any]:
    """H5: force cluster phase (e.g. rtb / patrol)."""
    coord = _coordinator(env)
    if coord is None:
        return {"ok": False, "error": "no_coordinator"}
    try:
        coord._phase = ClusterPhase(str(phase).strip().lower())
    except ValueError:
        return {"ok": False, "error": "invalid_phase"}
    coord._phases_seen.add(coord._phase.value)
    setattr(env, "_cluster_phase", coord._phase.value)
    # Ensure every preset actually homes when forced into RTB (incl. avoidance).
    if coord._phase == ClusterPhase.RTB:
        from .mission_lifecycle import apply_rtb, capture_departure_points, rtb_arrived_uids_from_env

        deps = getattr(coord, "_departure_points", None) or {}
        if not deps:
            deps = capture_departure_points(env)
            coord._departure_points = deps
        for orch_attr in ("_search", "_track_strike"):
            orch = getattr(coord, orch_attr, None)
            if orch is not None and getattr(orch, "_rtb_entered_step", None) is None:
                orch._rtb_entered_step = int(getattr(env, "current_step", 0) or 0)
        apply_rtb(env, deps, arrived_uids=rtb_arrived_uids_from_env(env))
    return {"ok": True, "phase": coord._phase.value}


def assign_subregion(env, payload: Dict[str, Any], *, step: int = 0) -> Dict[str, Any]:
    """H4: assign leader to subregion center for gap fill."""
    agent_uid = str(payload.get("agent_id") or payload.get("leader_id") or "")
    lat = payload.get("lat") or payload.get("center_lat")
    lon = payload.get("lon") or payload.get("center_lon")
    if not agent_uid or lat is None or lon is None:
        return {"ok": False, "error": "missing_agent_or_center"}
    agent = env.agents.get(agent_uid)
    if agent is None:
        return {"ok": False, "error": "unknown_agent"}
    coord = _coordinator(env)
    if coord is not None:
        patrol = _patrol_guidance(coord)
        if patrol is not None:
            patrol.set_gap_target(agent_uid, gap_center_to_neu(env, float(lat), float(lon)))
    return {"ok": True, "agent_id": agent_uid, "step": step}


def split_formation(env, payload: Dict[str, Any], *, step: int = 0) -> Dict[str, Any]:
    formation_id = str(payload.get("formation_id", ""))
    groups = payload.get("groups") or []
    reason = str(payload.get("reason") or "manual")
    coord = _coordinator(env)
    if coord is None or coord._formation is None:
        return {"ok": False, "error": "no_formation_service"}
    result = coord._formation.split(formation_id, groups, reason=reason, step=step)
    if not result.ok:
        return {"ok": False, "error": result.error or "split_failed"}
    _reset_patrol(coord, env)
    return {"ok": True, "created": result.created, "formation_events": coord._formation.events}


def merge_formations(env, payload: Dict[str, Any], *, step: int = 0) -> Dict[str, Any]:
    coord = _coordinator(env)
    if coord is None or coord._formation is None:
        return {"ok": False, "error": "no_formation_service"}
    result = coord._formation.merge(
        list(payload.get("formation_ids") or []),
        str(payload.get("new_formation_id") or ""),
        leader_id=payload.get("leader_id"),
        formation_type=payload.get("formation_type"),
        spacing_m=payload.get("spacing_m"),
        reason=str(payload.get("reason") or "manual"),
        step=step,
    )
    if not result.ok:
        return {"ok": False, "error": result.error or "merge_failed"}
    _reset_patrol(coord, env)
    return {"ok": True, "merged": result.merged, "formation_events": coord._formation.events}


def apply_formations_plan(env, payload: Dict[str, Any], *, step: int = 0) -> Dict[str, Any]:
    """Apply a full formations_plan to JSBSim (manual split/merge/combine from Web UI)."""
    plan = payload.get("plan") or payload.get("formations_plan") or []
    if not isinstance(plan, list) or not plan:
        return {"ok": False, "error": "empty_plan"}

    coalition = str(payload.get("coalition") or _friendly_coalition(env)).lower()
    hold_steps = int(payload.get("hold_adaptation_steps") or 120)
    result = apply_manual_formations_plan(
        env,
        plan,
        coalition=coalition,
        step=step,
        hold_steps=hold_steps,
    )
    if not result.get("ok"):
        return result

    config = getattr(env, "config", None)
    if config is not None:
        formations_cfg: Dict[str, Any] = {}
        for group in plan:
            if not isinstance(group, dict):
                continue
            fid = str(group.get("formation_id") or group.get("sub_id") or "")
            if not fid:
                continue
            member_ids = [str(uid) for uid in (group.get("member_ids") or [])]
            leader_id = str(group.get("leader_id") or (member_ids[0] if member_ids else ""))
            wingmen = [uid for uid in member_ids if uid != leader_id]
            formations_cfg[fid] = {
                "leader": leader_id or None,
                "wingmen": wingmen,
                "formation_type": str(group.get("formation_type") or "wedge"),
                "spacing": float(group.get("spacing_m") or group.get("spacing") or 900.0),
            }
        config.formations = formations_cfg

    coord = _coordinator(env)
    if coord is not None:
        _reset_patrol(coord, env)
        if coord._formation is not None:
            coord._formation.note_manual_plan_applied(step=step, hold_steps=hold_steps)
            coord._formation._events.append(
                {
                    "type": "replan",
                    "source": "manual",
                    "created": list(result.get("created") or []),
                    "reason": str(payload.get("reason") or "manual"),
                    "step": int(step),
                }
            )
    return result


def change_formation_type(env, payload: Dict[str, Any]) -> Dict[str, Any]:
    """Change formation type for one or all friendly sub-formations."""
    formation_type = str(payload.get("formation_type") or "")
    if not formation_type:
        return {"ok": False, "error": "missing_formation_type"}

    manager = _get_formation_manager(env)
    if manager is None or not manager.enabled:
        return {"ok": False, "error": "formation_disabled"}

    friendly = _friendly_coalition(env)
    target_id = payload.get("formation_id")
    if target_id is not None and str(target_id).strip() == "":
        target_id = None

    def _apply(target) -> List[str]:
        updated_ids: List[str] = []
        for fid, formation in manager.formations.items():
            if target is not None and str(fid) != str(target):
                continue
            leader = getattr(formation, "leader", None)
            if leader is None or str(getattr(leader, "color", "")).lower() != friendly:
                continue
            spacing = float(payload.get("spacing_m") or getattr(formation, "spacing", 900.0))
            if manager.set_formation_type(str(fid), formation_type, spacing=spacing, force=True):
                # 手动编队变换应覆盖自主动态编队；关闭该编队的动态编队，
                # 否则切换冷却（formation_switch_cooldown_s）过后，自主策略会
                # 依据战术状态把队形再次改回去，导致「只有一开始有效，后面失效」。
                setattr(formation, "_dynamic_formation_enabled", False)
                updated_ids.append(str(fid))
        return updated_ids

    updated = _apply(target_id)
    # UI sub_id may not match FormationManager keys — fall back to all friendly.
    if not updated and target_id is not None:
        updated = _apply(None)

    if not updated:
        return {"ok": False, "error": "no_matching_formations"}
    # Keep avoidance path_follower / session config in sync with UI formation commands.
    cfg = getattr(env, "config", None)
    if cfg is not None:
        try:
            cfg.formation_type = formation_type
        except Exception:
            pass
    combat = getattr(getattr(env, "system_configs", None), "get_combat", None)
    if callable(combat):
        try:
            combat_cfg = combat()
            if hasattr(combat_cfg, "formation_target_spacing_m") and payload.get("spacing_m") is not None:
                combat_cfg.formation_target_spacing_m = float(payload["spacing_m"])
        except Exception:
            pass
    # Best-effort: refresh any avoidance plan snapshots that still carry a stale type.
    for attr in ("_avoidance_mission", "avoidance_mission", "_path_planning_coordinator", "path_planning_coordinator"):
        obj = getattr(env, attr, None)
        if obj is None:
            continue
        path_manager = getattr(obj, "path_manager", None)
        if path_manager is None:
            mission = getattr(obj, "_avoidance_mission", None) or getattr(obj, "avoidance_mission", None)
            path_manager = getattr(mission, "path_manager", None) if mission is not None else None
        snapshots = getattr(path_manager, "group_snapshots", None) if path_manager is not None else None
        if isinstance(snapshots, dict):
            for snap in snapshots.values():
                if isinstance(snap, dict):
                    snap["formation_type"] = formation_type
    return {"ok": True, "updated": updated}


def _pick_comm_loss_target(env, payload: Dict[str, Any]):
    requested = str(payload.get("agent_uid") or payload.get("uid") or "").strip()
    friendly = _friendly_coalition(env)
    agents = getattr(env, "agents", {}) or {}

    def _is_friendly_alive(agent) -> bool:
        if agent is None or not getattr(agent, "is_alive", True):
            return False
        if getattr(agent, "_comm_loss_rtb", False):
            return False
        color = str(getattr(agent, "color", "")).lower()
        return color == friendly or color.startswith(friendly[:1])

    if requested:
        agent = agents.get(requested)
        if agent is not None and _is_friendly_alive(agent):
            return requested, agent
        return None, None

    manager = _get_formation_manager(env)
    if manager is not None:
        for formation in getattr(manager, "formations", {}).values():
            leader = getattr(formation, "leader", None)
            if leader is not None and _is_friendly_alive(leader):
                return str(leader.uid), leader

    for uid in sorted(str(x) for x in (getattr(env, "ego_ids", None) or [])):
        agent = agents.get(uid)
        if _is_friendly_alive(agent):
            return uid, agent
    return None, None


def _infer_failed_gantt_stage(env, agent) -> str:
    """Map current fleet phase / agent task to the gantt block that should fail."""
    preset = str(getattr(getattr(env, "config", None), "cluster_preset", "search") or "search").lower()
    phase = str(getattr(env, "_cluster_phase", "") or "").lower()
    task = str(getattr(agent, "assigned_task", "") or "").lower()
    if "rtb" in task:
        return "rtb"
    if phase == "takeoff":
        return "takeoff_with_route"
    if phase == "engage" or "attack" in task:
        return "engage"
    if phase == "detect" or "track" in task:
        return "detect" if preset == "track_strike" else "area_search"
    if phase == "patrol":
        return "patrol" if preset == "cluster_avoidance" else "area_search"
    if preset == "cluster_avoidance":
        return "patrol"
    if preset == "track_strike":
        return "area_search"
    return "area_search"


def _assign_single_rtb(env, agent) -> None:
    from clustercontrol.mission_lifecycle import guide_agent_comm_loss_rtb
    from envs.JSBSim.systems.command.engagement import set_agent_engagement_rule
    from envs.JSBSim.systems.command.decision_types import EngagementRule

    coord = _coordinator(env)
    dep_pts = getattr(coord, "_departure_points", None) if coord is not None else None
    if not dep_pts:
        dep_pts = getattr(env, "_departure_points", None) or {}

    if not getattr(agent, "_comm_loss_failed_stage", None):
        agent._comm_loss_failed_stage = _infer_failed_gantt_stage(env, agent)
    agent._comm_forced_down = True
    agent._comm_loss_rtb = True
    guide_agent_comm_loss_rtb(agent, dep_pts, env=env)
    set_agent_engagement_rule(agent, EngagementRule.WEAPONS_HOLD)
    comm = getattr(agent, "comm_system", None)
    if comm is not None and hasattr(comm, "is_active"):
        try:
            comm.is_active = False
        except Exception:
            pass


def _rejoin_remaining(env, formation_id: Optional[str]) -> List[str]:
    from envs.JSBSim.systems.command.task_assignment import AssignedTask
    from envs.JSBSim.systems.formation import FormationRole

    rejoined: List[str] = []
    if not formation_id:
        return rejoined
    manager = _get_formation_manager(env)
    if manager is None:
        return rejoined
    formation = manager.get_formation(str(formation_id))
    if formation is None or formation.leader is None:
        return rejoined

    leader = formation.leader
    # Never keep following a forced-offline aircraft.
    if getattr(leader, "_comm_loss_rtb", False) or getattr(leader, "_comm_forced_down", False):
        return rejoined

    if hasattr(leader, "formation_role"):
        leader.formation_role = FormationRole.LEADER
    for wingman in list(formation.wingmen):
        if wingman is None or not getattr(wingman, "is_alive", True):
            continue
        if getattr(wingman, "_comm_loss_rtb", False) or getattr(wingman, "_comm_forced_down", False):
            continue
        wingman.assigned_task = AssignedTask.FORMATION
        wingman.assigned_target = None
        wingman.assigned_target_id = None
        if hasattr(formation, "get_wingman_desired_world_position"):
            try:
                wingman.mission_waypoint = formation.get_wingman_desired_world_position(wingman)
            except Exception:
                pass
        rejoined.append(str(wingman.uid))
    return rejoined



def _sync_formation_member_attrs(formation) -> None:
    """Refresh leader/wingman attrs after a direct Formation.detach_member."""
    if formation is None:
        return
    from envs.JSBSim.systems.formation import FormationRole

    leader = getattr(formation, "leader", None)
    if leader is not None:
        leader.formation = formation
        leader.formation_id = getattr(formation, "formation_id", None)
        leader.formation_role = FormationRole.LEADER
        leader.formation_leader = None
        leader.formation_wingmen = list(getattr(formation, "wingmen", []) or [])
    for wingman in list(getattr(formation, "wingmen", []) or []):
        if wingman is None:
            continue
        wingman.formation = formation
        wingman.formation_id = getattr(formation, "formation_id", None)
        wingman.formation_role = FormationRole.WINGMAN
        wingman.formation_leader = leader
        wingman.formation_wingmen = []


def _clear_agent_formation_membership(agent) -> None:
    """Drop formation refs so a comm-loss aircraft leaves the mesh overlay."""
    if agent is None:
        return
    from envs.JSBSim.systems.formation import FormationRole

    agent.formation = None
    agent.formation_id = None
    agent.formation_leader = None
    agent.formation_wingmen = []
    if hasattr(agent, "formation_role"):
        agent.formation_role = FormationRole.FREE


def inject_comm_loss(env, payload: Dict[str, Any]) -> Dict[str, Any]:
    """Force one friendly aircraft offline: RTB alone; remaining formation auto-fills."""
    uid, agent = _pick_comm_loss_target(env, payload)
    if agent is None or uid is None:
        return {"ok": False, "error": "target_not_found"}

    formation_id = getattr(agent, "formation_id", None)
    was_leader = bool(getattr(getattr(agent, "formation_role", None), "is_leader", False))
    if not was_leader:
        role = getattr(agent, "formation_role", None)
        was_leader = str(role).lower() in ("leader", "1", "formationrole.leader")

    manager = _get_formation_manager(env)
    events: List[dict] = []
    # Always detach for single-aircraft comm loss — even if enable_formation_system
    # is currently false. Skipping detach leaves the target in-formation and the
    # map mesh collapses around a dead leader.
    if manager is not None and hasattr(manager, "detach_aircraft"):
        try:
            events = manager.detach_aircraft(uid, agent=agent) or []
        except Exception:
            events = []
    # Fallback when the manager was not tracking this aircraft (e.g. formation
    # flag off): still drop the member from the live Formation object.
    if not events:
        formation = getattr(agent, "formation", None)
        if formation is not None and hasattr(formation, "detach_member"):
            try:
                events = formation.detach_member(uid) or []
                _sync_formation_member_attrs(formation)
            except Exception:
                events = []
    _clear_agent_formation_membership(agent)

    _assign_single_rtb(env, agent)
    _clear_mission_assignments_for_uid(env, uid)

    combat_getter = getattr(getattr(env, "system_configs", None), "get_combat", None)
    if callable(combat_getter):
        try:
            combat = combat_getter()
            if hasattr(combat, "auto_reposition_enabled"):
                combat.auto_reposition_enabled = True
            if hasattr(combat, "enable_communication"):
                combat.enable_communication = True
        except Exception:
            pass

    remaining_formation_id = formation_id
    for event in events:
        if event.get("type") == "leader_promoted":
            remaining_formation_id = event.get("formation_id") or remaining_formation_id
            break
        if event.get("formation_id") and remaining_formation_id is None:
            remaining_formation_id = event.get("formation_id")

    rejoined = _rejoin_remaining(env, remaining_formation_id)
    pending = list(getattr(env, "_pending_formation_events", []) or [])
    pending.extend(events)
    env._pending_formation_events = pending

    new_leader = None
    if manager is not None and remaining_formation_id:
        formation = manager.get_formation(str(remaining_formation_id))
        if formation is not None and formation.leader is not None:
            leader = formation.leader
            if not (
                getattr(leader, "_comm_loss_rtb", False)
                or getattr(leader, "_comm_forced_down", False)
            ):
                new_leader = str(leader.uid)

    return {
        "ok": True,
        "agent_uid": uid,
        "was_leader": was_leader,
        "new_leader": new_leader,
        "rejoined": rejoined,
        "events": events,
        "message": f"{uid} 通信中断并返航，其余飞机已自动补位",
    }


def _clear_mission_assignments_for_uid(env, uid: str) -> None:
    """Drop track/strike pairs so other missions do not re-task the RTB aircraft."""
    coord = _coordinator(env)
    if coord is None:
        return
    target = str(uid)
    for orch_attr in ("_track_strike", "_search", "_avoidance"):
        orch = getattr(coord, orch_attr, None)
        if orch is None:
            continue
        for map_attr in ("_track_assignments", "_strike_assignments", "_approach_paths", "_approach_goal_lla"):
            mapping = getattr(orch, map_attr, None)
            if isinstance(mapping, dict):
                mapping.pop(target, None)
        gap_targets = getattr(getattr(orch, "_patrol", None), "_gap_targets", None)
        if isinstance(gap_targets, dict):
            gap_targets.pop(target, None)


def apply_override(env, command: str, payload: Optional[Dict[str, Any]] = None, *, step: int = 0) -> Dict[str, Any]:
    """Dispatch H1–H5 + formation split/merge."""
    payload = dict(payload or {})
    cmd = str(command).strip().lower()
    if cmd in ("h1", "set_search_area"):
        return set_search_area(env, payload)
    if cmd in ("h2", "set_patrol_routes"):
        return set_patrol_routes(env, payload)
    if cmd in ("set_route_mode", "route_mode", "h2b"):
        return set_route_mode(env, payload)
    if cmd in ("h4", "assign_subregion"):
        return assign_subregion(env, payload, step=step)
    if cmd in ("h5", "set_phase"):
        return set_phase(env, str(payload.get("phase") or payload.get("value") or "patrol"))
    if cmd in ("h3", "split", "split_formation"):
        return split_formation(env, payload, step=step)
    if cmd in ("h6", "merge", "merge_formations"):
        return merge_formations(env, payload, step=step)
    if cmd in ("apply_formations_plan", "formations_plan", "rebuild_formations"):
        return apply_formations_plan(env, payload, step=step)
    if cmd in ("change_formation", "formation_change"):
        return change_formation_type(env, payload)
    if cmd in ("inject_comm_loss", "comm_loss"):
        return inject_comm_loss(env, payload)
    return {"ok": False, "error": f"unknown_command:{command}"}
