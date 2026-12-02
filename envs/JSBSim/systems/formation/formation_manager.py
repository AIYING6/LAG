"""Formation manager: lifecycle, split/merge ops, and inter-formation datalink."""

from typing import Any, Dict, List, Optional, TYPE_CHECKING

import numpy as np

from ...system_configs.scenario_loader import SystemConfigBundle
from .formation import Formation, FormationRole, FormationType

if TYPE_CHECKING:
    from ...core.simulatior import AircraftSimulator


def _team_key(agent: "AircraftSimulator") -> str:
    return str(getattr(agent, "color", agent.uid[0])).lower()


def _pick_leader(members: List["AircraftSimulator"], leader_id: Optional[str] = None):
    alive = [member for member in members if member.is_alive]
    if not alive:
        return None, []
    if leader_id:
        leader = next((member for member in alive if member.uid == leader_id), None)
        if leader is not None:
            wingmen = [member for member in alive if member.uid != leader.uid]
            return leader, wingmen
    leader = min(alive, key=lambda aircraft: aircraft.uid)
    wingmen = [member for member in alive if member.uid != leader.uid]
    return leader, wingmen


def apply_formations_plan(
    manager: "FormationManager",
    agents: Dict[str, "AircraftSimulator"],
    plan: List[Dict[str, Any]],
    *,
    coalition: str = "red",
    default_spacing: float = 500.0,
    default_formation_type: str = "line_astern",
) -> List[str]:
    coalition_key = str(coalition or "red").lower()
    to_dissolve = []
    for formation_id, formation in manager.formations.items():
        leader = formation.leader
        if leader is None:
            continue
        if _team_key(leader) == coalition_key:
            to_dissolve.append(formation_id)
    for formation_id in to_dissolve:
        manager.dissolve_formation(formation_id)

    created: List[str] = []
    for index, group in enumerate(plan or []):
        formation_id = str(
            group.get("formation_id") or group.get("sub_id") or f"{coalition_key}_{index + 1}"
        )
        member_ids = [str(uid) for uid in (group.get("member_ids") or []) if str(uid) in agents]
        if len(member_ids) < 1:
            continue
        members = [agents[uid] for uid in member_ids]
        leader, wingmen = _pick_leader(members, group.get("leader_id"))
        if leader is None:
            continue
        formation_type = FormationType.from_string(
            str(group.get("formation_type") or default_formation_type)
        )
        spacing = float(group.get("spacing") or group.get("spacing_m") or default_spacing)
        manager.create_formation(
            formation_id=formation_id,
            leader=leader,
            wingmen=wingmen,
            formation_type=formation_type,
            spacing=spacing,
        )
        created.append(formation_id)
    return created


def split_formation(
    manager: "FormationManager",
    formation_id: str,
    groups: List[Dict[str, Any]],
    *,
    default_spacing: float = 500.0,
) -> List[str]:
    formation = manager.formations.get(formation_id)
    if formation is None:
        return []
    saved_type = formation.formation_type
    saved_spacing = formation.spacing
    alive_uids = {member.uid for member in formation.alive_members}
    planned_uids = set()
    for group in groups or []:
        for uid in group.get("member_ids") or []:
            planned_uids.add(str(uid))
    if planned_uids != alive_uids:
        return []

    agents = {member.uid: member for member in formation.members}
    manager.dissolve_formation(formation_id)

    created: List[str] = []
    for index, group in enumerate(groups or []):
        new_id = str(group.get("formation_id") or f"{formation_id}_sub_{index + 1}")
        member_ids = [str(uid) for uid in (group.get("member_ids") or []) if str(uid) in agents]
        members = [agents[uid] for uid in member_ids if agents[uid].is_alive]
        leader, wingmen = _pick_leader(members, group.get("leader_id"))
        if leader is None:
            continue
        formation_type = FormationType.from_string(
            str(group.get("formation_type") or saved_type.name)
        )
        spacing = float(group.get("spacing") or group.get("spacing_m") or saved_spacing or default_spacing)
        manager.create_formation(
            formation_id=new_id,
            leader=leader,
            wingmen=wingmen,
            formation_type=formation_type,
            spacing=spacing,
        )
        created.append(new_id)
    return created


def merge_formations(
    manager: "FormationManager",
    formation_ids: List[str],
    new_formation_id: str,
    *,
    leader_id: Optional[str] = None,
    formation_type: Optional[str] = None,
    spacing: Optional[float] = None,
) -> Optional[str]:
    merge_ids = [str(formation_id) for formation_id in formation_ids if str(formation_id) in manager.formations]
    if len(merge_ids) < 2:
        return None

    members: List["AircraftSimulator"] = []
    spacing_fallback = spacing
    type_fallback = formation_type
    for formation_id in merge_ids:
        formation = manager.formations[formation_id]
        members.extend(list(formation.alive_members))
        if spacing_fallback is None:
            spacing_fallback = formation.spacing
        if type_fallback is None:
            type_fallback = formation.formation_type.name

    if len(members) < 2:
        return None

    for formation_id in merge_ids:
        manager.dissolve_formation(formation_id)

    leader, wingmen = _pick_leader(members, leader_id)
    if leader is None:
        return None
    manager.create_formation(
        formation_id=new_formation_id,
        leader=leader,
        wingmen=wingmen,
        formation_type=FormationType.from_string(type_fallback or "line_astern"),
        spacing=float(spacing_fallback or 500.0),
    )
    return new_formation_id


class FormationDatalink:
    """Share team formation picture and leader situation with every member."""

    def reset(self) -> None:
        return

    def share(self, env, formation_manager: "FormationManager", ctx) -> Dict[str, Dict[str, Any]]:
        if not formation_manager.enabled:
            return {}

        situation = ctx.info.get("situation", {}) or {}
        team_formations: Dict[str, List[Dict[str, Any]]] = {}
        for formation_id, formation in formation_manager.formations.items():
            leader = formation.leader
            if leader is None or not leader.is_alive:
                continue
            team_key = str(getattr(leader, "color", leader.uid[0])).lower()
            leader_situation = situation.get(leader.uid, {})
            team_formations.setdefault(team_key, []).append({
                "formation_id": formation_id,
                "leader": leader.uid,
                "members": [member.uid for member in formation.alive_members],
                "formation_type": formation.formation_type.name,
                "spacing": formation.spacing,
                "alive_count": formation.alive_count,
                "tactical_state": getattr(formation, "_tactical_state", "cruise"),
                "threat_level": leader_situation.get("threat_level"),
                "nearest_enemy_uid": leader_situation.get("nearest_enemy_uid"),
                "nearest_enemy_range_m": leader_situation.get("nearest_enemy_range_m"),
                "known_enemy_aircraft": leader_situation.get("known_enemy_aircraft", []),
            })

        snapshot: Dict[str, Dict[str, Any]] = {}
        comm_network = ctx.info.get("comm_network") or {}
        for uid, agent in env.agents.items():
            if not agent.is_alive:
                continue
            team_key = str(getattr(agent, "color", uid[0])).lower()
            own_formation_id = getattr(agent, "formation_id", None)
            reachable = self._reachable_uids(comm_network, uid)
            team_list = team_formations.get(team_key, [])
            visible_team = [
                item for item in team_list
                if item["leader"] == uid or item["leader"] in reachable
            ]
            peer_formations = [
                item for item in visible_team
                if item["formation_id"] != own_formation_id
            ]
            snapshot[uid] = {
                "own_formation_id": own_formation_id,
                "team_formations": visible_team,
                "peer_formations": peer_formations,
            }
        return snapshot

    @staticmethod
    def _reachable_uids(comm_network: Dict[str, dict], uid: str) -> set:
        entry = comm_network.get(uid) or {}
        mesh = entry.get("mesh_reachable") or []
        if mesh:
            return set(mesh)
        return set(entry.get("partners_reachable") or [])


THREAT_LEVEL_MAP = {
    "none": 0,
    "low": 1,
    "medium": 2,
    "high": 3,
    "critical": 4,
}


class FormationManager:
    """Manage formations from yaml config and export per-step metrics."""

    def __init__(self, system_configs: SystemConfigBundle):
        self.system_configs = system_configs
        self._formations: Dict[str, Formation] = {}
        self._aircraft_to_formation: Dict[str, str] = {}
        self._formation_history: Dict[str, List[dict]] = {}
        self._datalink = FormationDatalink()

    @property
    def enabled(self) -> bool:
        return bool(getattr(self.system_configs.get_combat(), "enable_formation_system", False))

    @property
    def formations(self) -> Dict[str, Formation]:
        return self._formations

    @classmethod
    def from_system_configs(cls, system_configs: SystemConfigBundle) -> "FormationManager":
        return cls(system_configs)

    def reset(self, env) -> None:
        self._formations.clear()
        self._aircraft_to_formation.clear()
        self._formation_history.clear()
        if not self.enabled:
            return
        formations_config = getattr(env.config, "formations", None)
        self.init_from_config(env.agents, formations_config)
        if not self._formations:
            self._init_default_team_formations(
                env.agents,
                formation_type=getattr(env.config, "formation_type", None),
            )
        self._configure_all_formations()
        self._update_all_references()

    def get_aircraft_formation(self, aircraft: "AircraftSimulator") -> Optional[Formation]:
        formation_id = self._aircraft_to_formation.get(aircraft.uid)
        if formation_id:
            return self._formations.get(formation_id)
        return None

    def get_formation(self, formation_id: str) -> Optional[Formation]:
        return self._formations.get(str(formation_id))

    def create_formation(
        self,
        formation_id: str,
        leader: "AircraftSimulator",
        wingmen: List["AircraftSimulator"],
        formation_type: FormationType = FormationType.LINE_ASTERN,
        spacing: float = 500.0,
    ) -> Formation:
        formation = Formation(
            formation_id=formation_id,
            leader=leader,
            wingmen=[wingman for wingman in wingmen if wingman.uid != leader.uid],
            formation_type=formation_type,
            spacing=float(spacing),
        )
        self._formations[formation_id] = formation
        self._aircraft_to_formation[leader.uid] = formation_id
        for wingman in formation.wingmen:
            self._aircraft_to_formation[wingman.uid] = formation_id
        combat = self.system_configs.get_combat()
        formation.configure_runtime(
            auto_adjust=bool(getattr(combat, "formation_auto_adjust", True)),
            dynamic_formation=bool(getattr(combat, "enable_dynamic_formation", False)),
            switch_cooldown_s=float(getattr(combat, "formation_switch_cooldown_s", 5.0)),
        )
        return formation

    def dissolve_formation(self, formation_id: str) -> None:
        self._dissolve_formation(formation_id)

    def split_formation(self, formation_id: str, groups: List[Dict[str, Any]]) -> List[str]:
        combat = self.system_configs.get_combat()
        spacing = float(getattr(combat, "formation_target_spacing_m", 500.0))
        created = split_formation(self, formation_id, groups, default_spacing=spacing)
        if created:
            self._update_all_references()
        return created

    def merge_formations(
        self,
        formation_ids: List[str],
        new_formation_id: str,
        *,
        leader_id: Optional[str] = None,
        formation_type: Optional[str] = None,
        spacing: Optional[float] = None,
    ) -> Optional[str]:
        result = merge_formations(
            self,
            formation_ids,
            new_formation_id,
            leader_id=leader_id,
            formation_type=formation_type,
            spacing=spacing,
        )
        if result:
            self._update_all_references()
        return result

    def apply_formations_plan(
        self,
        agents: Dict[str, "AircraftSimulator"],
        plan: List[Dict[str, Any]],
        *,
        coalition: str = "red",
    ) -> List[str]:
        combat = self.system_configs.get_combat()
        spacing = float(getattr(combat, "formation_target_spacing_m", 500.0))
        created = apply_formations_plan(
            self,
            agents,
            plan,
            coalition=coalition,
            default_spacing=spacing,
        )
        if created:
            self._update_all_references()
        return created

    def set_formation_type(
        self,
        formation_id: str,
        formation_type: str,
        spacing: Optional[float] = None,
        *,
        force: bool = False,
    ) -> bool:
        formation = self._formations.get(formation_id)
        if formation is None:
            return False
        if not force and not formation._can_switch_formation():
            return False
        formation.set_formation_type(formation_type, spacing=spacing)
        return True

    def detach_aircraft(self, uid: str, agent=None) -> List[dict]:
        """Detach one aircraft from its formation without killing it."""
        target = str(uid)
        formation_id = self._aircraft_to_formation.get(target)
        if not formation_id:
            return []
        formation = self._formations.get(formation_id)
        if formation is None:
            self._aircraft_to_formation.pop(target, None)
            return []

        if agent is None:
            for member in formation.members:
                if str(getattr(member, "uid", "")) == target:
                    agent = member
                    break

        events = formation.detach_member(target)
        self._aircraft_to_formation.pop(target, None)
        if agent is not None:
            agent.formation = None
            agent.formation_role = FormationRole.FREE
            agent.formation_id = None
            agent.formation_leader = None
            agent.formation_wingmen = []
        if not formation.is_active or formation.alive_count == 0 or formation.leader is None:
            self._dissolve_formation(formation_id)
        else:
            self._update_all_references()
        return events

    def init_from_config(
        self,
        aircraft_dict: Dict[str, "AircraftSimulator"],
        formations_config: Optional[Dict[str, Any]] = None,
    ) -> None:
        if formations_config:
            self._init_from_explicit_config(aircraft_dict, formations_config)
        self._init_from_aircraft_attributes(aircraft_dict)

    def update(self, env, ctx, event_bus) -> None:
        if not self.enabled:
            return

        combat = self.system_configs.get_combat()
        tolerance = float(getattr(combat, "formation_spacing_tolerance_m", 500.0))
        heading_tolerance = float(getattr(combat, "formation_heading_tolerance_deg", 45.0))
        dt = env.time_interval
        situation = ctx.info.get("situation", {})

        op_events = self._process_formation_ops(env, ctx)
        formation_events: List[dict] = list(op_events)
        pending_injected = list(getattr(env, "_pending_formation_events", []) or [])
        if pending_injected:
            formation_events.extend(pending_injected)
            env._pending_formation_events = []

        prev_leaders = {
            formation_id: formation.leader.uid if formation.leader is not None else None
            for formation_id, formation in self._formations.items()
        }
        prev_types = {
            formation_id: formation.formation_type
            for formation_id, formation in self._formations.items()
        }

        dissolved = []
        for formation_id, formation in self._formations.items():
            if getattr(combat, "enable_dynamic_formation", False) and formation.leader is not None:
                leader_situation = situation.get(formation.leader.uid, {})
                threat_name = str(leader_situation.get("threat_level", "none"))
                known_enemies = leader_situation.get("known_enemy_aircraft", []) or []
                formation.update_tactical_state(
                    threat_level=THREAT_LEVEL_MAP.get(threat_name, 0),
                    enemies_in_range=len(known_enemies),
                    distance_to_nearest_enemy=leader_situation.get("nearest_enemy_range_m") or float("inf"),
                    is_engaging=bool(leader_situation.get("attack_window_open", False)),
                )
            formation.update(dt)
            formation_events.extend(formation.consume_events())
            if not formation.is_active or formation.alive_count == 0:
                dissolved.append(formation_id)
        for formation_id in dissolved:
            self._dissolve_formation(formation_id)

        if getattr(combat, "enable_formation_auto_merge", True):
            formation_events.extend(self._auto_merge_singleton_formations(env))

        self._update_all_references()

        for formation_id, formation in self._formations.items():
            old_leader_uid = prev_leaders.get(formation_id)
            new_leader_uid = formation.leader.uid if formation.leader is not None else None
            if (
                old_leader_uid is not None
                and new_leader_uid is not None
                and old_leader_uid != new_leader_uid
            ):
                formation_events.append({
                    "formation_id": formation_id,
                    "type": "leader_changed",
                    "old_leader": old_leader_uid,
                    "new_leader": new_leader_uid,
                })
            old_type = prev_types.get(formation_id)
            if old_type is not None and formation.formation_type != old_type:
                formation_events.append({
                    "formation_id": formation_id,
                    "type": "formation_type_changed",
                    "old_type": old_type.name,
                    "new_type": formation.formation_type.name,
                })
                history = self._formation_history.setdefault(formation_id, [])
                history.append(
                    {
                        "step": ctx.step_index,
                        "type": "formation_type_changed",
                        "old_type": old_type.name,
                        "new_type": formation.formation_type.name,
                        "spacing": formation.spacing,
                    }
                )

        agent_snapshot: Dict[str, dict] = {}
        for uid, agent in env.agents.items():
            formation_id = self._aircraft_to_formation.get(uid)
            formation = self._formations.get(formation_id) if formation_id else None
            role = getattr(agent, "formation_role", FormationRole.FREE)
            leader = getattr(agent, "formation_leader", None)
            agent_snapshot[uid] = {
                "role": role.name if isinstance(role, FormationRole) else str(role),
                "formation_id": formation_id,
                "leader": leader.uid if leader is not None else (agent.uid if role.is_leader else None),
                "alive": bool(agent.is_alive),
            }
            if formation is not None and role == FormationRole.WINGMAN and agent.is_alive:
                in_formation, deviation = formation.check_wingman_position(
                    agent,
                    tolerance=tolerance,
                    heading_tolerance_deg=heading_tolerance,
                )
                heading_ok, heading_error_deg = formation.check_wingman_heading(
                    agent,
                    heading_tolerance_deg=heading_tolerance,
                )
                agent_snapshot[uid]["in_formation"] = in_formation
                agent_snapshot[uid]["deviation_m"] = deviation
                agent_snapshot[uid]["heading_ok"] = heading_ok
                agent_snapshot[uid]["heading_error_deg"] = heading_error_deg
            elif role.is_leader:
                agent_snapshot[uid]["in_formation"] = True
                agent_snapshot[uid]["deviation_m"] = 0.0

        ctx.info["formation"] = agent_snapshot
        ctx.info["formations"] = {
            formation_id: formation.get_formation_status(
                tolerance=tolerance,
                heading_tolerance_deg=heading_tolerance,
            )
            for formation_id, formation in self._formations.items()
        }
        if formation_events:
            ctx.info["formation_events"] = formation_events

        ctx.info["formation_store"] = {
            formation_id: {
                "formation_type": formation.formation_type.name,
                "spacing": formation.spacing,
                "leader_uid": formation.leader.uid if formation.leader else None,
                "wingmen_uids": list(
                    dict.fromkeys(
                        wingman.uid for wingman in formation.wingmen if wingman.is_alive
                    )
                ),
                "history": list(self._formation_history.get(formation_id, [])[-20:]),
            }
            for formation_id, formation in self._formations.items()
        }

        if getattr(combat, "enable_formation_datalink", True):
            ctx.info["formation_datalink"] = self._datalink.share(env, self, ctx)

    def _process_formation_ops(self, env, ctx) -> List[dict]:
        if not getattr(self.system_configs.get_combat(), "enable_formation_split_merge", True):
            return []
        ops = ctx.info.pop("formation_ops", None)
        if not ops:
            return []
        events: List[dict] = []
        for op in ops:
            op_type = str(op.get("type", "")).lower()
            if op_type == "split":
                formation_id = str(op.get("formation_id", ""))
                groups = op.get("groups") or []
                created = self.split_formation(formation_id, groups)
                if created:
                    events.append({
                        "type": "formation_split",
                        "source_formation_id": formation_id,
                        "created_formations": created,
                    })
            elif op_type == "merge":
                formation_ids = [str(item) for item in (op.get("formation_ids") or [])]
                new_id = str(op.get("new_formation_id") or "merged")
                merged = self.merge_formations(
                    formation_ids,
                    new_id,
                    leader_id=op.get("leader_id"),
                    formation_type=op.get("formation_type"),
                    spacing=op.get("spacing"),
                )
                if merged:
                    events.append({
                        "type": "formation_merge",
                        "source_formation_ids": formation_ids,
                        "new_formation_id": merged,
                    })
            elif op_type == "set_type":
                formation_id = str(op.get("formation_id", ""))
                if self.set_formation_type(
                    formation_id,
                    str(op.get("formation_type", "line_astern")),
                    spacing=op.get("spacing"),
                    force=bool(op.get("force", False)),
                ):
                    events.append({
                        "type": "formation_type_changed",
                        "formation_id": formation_id,
                        "new_type": str(op.get("formation_type")),
                    })
            elif op_type == "apply_plan":
                coalition = str(op.get("coalition", "red"))
                created = self.apply_formations_plan(env.agents, op.get("plan") or [], coalition=coalition)
                if created:
                    events.append({
                        "type": "formations_plan_applied",
                        "coalition": coalition,
                        "created_formations": created,
                    })
        return events

    def _auto_merge_singleton_formations(self, env) -> List[dict]:
        events: List[dict] = []
        singletons = [
            formation
            for formation in self._formations.values()
            if formation.is_active and formation.alive_count == 1
        ]
        for singleton in singletons:
            solo = singleton.alive_members[0]
            team_key = str(getattr(solo, "color", solo.uid[0])).lower()
            candidates = []
            for formation in self._formations.values():
                if formation.formation_id == singleton.formation_id:
                    continue
                if formation.alive_count < 2 or formation.leader is None:
                    continue
                if str(getattr(formation.leader, "color", formation.leader.uid[0])).lower() != team_key:
                    continue
                candidates.append(formation)
            if not candidates:
                continue
            target = min(
                candidates,
                key=lambda formation: float(
                    np.linalg.norm(solo.get_position() - formation.leader.get_position())
                ),
            )
            merged_id = self.merge_formations(
                [singleton.formation_id, target.formation_id],
                target.formation_id,
                leader_id=target.leader.uid if target.leader else None,
                formation_type=target.formation_type.name,
                spacing=target.spacing,
            )
            if merged_id:
                events.append({
                    "type": "auto_merge",
                    "singleton_uid": solo.uid,
                    "absorbed_into": merged_id,
                })
        return events

    def _init_from_explicit_config(
        self,
        aircraft_dict: Dict[str, "AircraftSimulator"],
        formations_config: Dict[str, Any],
    ) -> None:
        for formation_id, config in formations_config.items():
            leader_uid = config.get("leader")
            wingmen_uids = config.get("wingmen", []) or []
            formation_type = config.get("formation_type", "line_astern")
            spacing = float(config.get("spacing", 500.0))

            leader = aircraft_dict.get(leader_uid)
            wingmen = [aircraft_dict[uid] for uid in wingmen_uids if uid in aircraft_dict]
            if leader is None and not wingmen:
                continue

            formation = Formation(
                formation_id=formation_id,
                leader=leader,
                wingmen=wingmen,
                formation_type=FormationType.from_string(formation_type),
                spacing=spacing,
            )
            self._formations[formation_id] = formation
            if leader is not None:
                self._aircraft_to_formation[leader.uid] = formation_id
            for wingman in wingmen:
                self._aircraft_to_formation[wingman.uid] = formation_id

    def _init_from_aircraft_attributes(self, aircraft_dict: Dict[str, "AircraftSimulator"]) -> None:
        groups: Dict[str, List["AircraftSimulator"]] = {}
        for uid, aircraft in aircraft_dict.items():
            if uid in self._aircraft_to_formation:
                continue
            formation_id = getattr(aircraft, "formation_id", None)
            if formation_id is None:
                continue
            groups.setdefault(str(formation_id), []).append(aircraft)

        for formation_id, members in groups.items():
            if formation_id in self._formations:
                formation = self._formations[formation_id]
                for member in members:
                    role = getattr(member, "formation_role", FormationRole.FREE)
                    if role.is_leader and formation.leader is None:
                        formation.leader = member
                    elif member not in formation.wingmen and member != formation.leader:
                        formation.wingmen.append(member)
                    self._aircraft_to_formation[member.uid] = formation_id
            else:
                self._create_formation_from_members(formation_id, members)

    def _create_formation_from_members(
        self,
        formation_id: str,
        members: List["AircraftSimulator"],
    ) -> None:
        if not members:
            return

        leader = None
        wingmen: List["AircraftSimulator"] = []
        for member in members:
            role = getattr(member, "formation_role", FormationRole.FREE)
            if role.is_leader and leader is None:
                leader = member
            else:
                wingmen.append(member)

        if leader is None:
            leader = wingmen.pop(0) if wingmen else members[0]
            if leader in wingmen:
                wingmen.remove(leader)

        combat = self.system_configs.get_combat()
        spacing = float(getattr(combat, "formation_target_spacing_m", 500.0))
        formation = Formation(
            formation_id=formation_id,
            leader=leader,
            wingmen=wingmen,
            formation_type=FormationType.LINE_ASTERN,
            spacing=spacing,
        )
        self._formations[formation_id] = formation
        if leader is not None:
            self._aircraft_to_formation[leader.uid] = formation_id
        for wingman in wingmen:
            self._aircraft_to_formation[wingman.uid] = formation_id

    def _init_default_team_formations(
        self,
        aircraft_dict: Dict[str, "AircraftSimulator"],
        *,
        formation_type: Optional[str] = None,
    ) -> None:
        teams: Dict[str, List["AircraftSimulator"]] = {}
        for uid, aircraft in aircraft_dict.items():
            teams.setdefault(uid[0], []).append(aircraft)
        combat = self.system_configs.get_combat()
        spacing = float(getattr(combat, "formation_target_spacing_m", 500.0))
        resolved_type = FormationType.from_string(formation_type or "line_astern")
        for team_key, members in teams.items():
            if len(members) < 2:
                continue
            alive = [member for member in members if member.is_alive]
            if not alive:
                continue
            leader = min(alive, key=lambda aircraft: aircraft.uid)
            wingmen = [member for member in members if member.uid != leader.uid]
            formation_id = f"team_{team_key}"
            self._formations[formation_id] = Formation(
                formation_id=formation_id,
                leader=leader,
                wingmen=wingmen,
                formation_type=resolved_type,
                spacing=spacing,
            )
            self._aircraft_to_formation[leader.uid] = formation_id
            for wingman in wingmen:
                self._aircraft_to_formation[wingman.uid] = formation_id

    def _configure_all_formations(self) -> None:
        combat = self.system_configs.get_combat()
        for formation in self._formations.values():
            formation.configure_runtime(
                auto_adjust=bool(getattr(combat, "formation_auto_adjust", True)),
                dynamic_formation=bool(getattr(combat, "enable_dynamic_formation", False)),
                switch_cooldown_s=float(getattr(combat, "formation_switch_cooldown_s", 5.0)),
            )

    def _update_all_references(self) -> None:
        for formation in self._formations.values():
            if formation.leader is not None:
                self._set_aircraft_formation_attrs(formation.leader, formation, FormationRole.LEADER)
            for wingman in formation.wingmen:
                self._set_aircraft_formation_attrs(wingman, formation, FormationRole.WINGMAN)

    def _set_aircraft_formation_attrs(
        self,
        aircraft: "AircraftSimulator",
        formation: Formation,
        role: FormationRole,
    ) -> None:
        aircraft.formation = formation
        aircraft.formation_role = role
        aircraft.formation_id = formation.formation_id
        aircraft.formation_leader = formation.leader if role == FormationRole.WINGMAN else None
        aircraft.formation_wingmen = formation.wingmen if role == FormationRole.LEADER else []

    def _dissolve_formation(self, formation_id: str) -> None:
        formation = self._formations.pop(formation_id, None)
        if formation is None:
            return
        for member in formation.members:
            self._aircraft_to_formation.pop(member.uid, None)
            member.formation_role = FormationRole.FREE
            member.formation_id = None
            member.formation_leader = None
            member.formation_wingmen = []
