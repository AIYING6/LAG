"""Derive subsystem comm messages from ctx.info and simulation events."""

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Set, Tuple

from ..command.task_assignment import AssignedTask
from .message_schema import CommMessage, CommMessagePriority, CommMessageType, task_to_message_type


@dataclass
class CommMessageCollectorState:
    prev_tasks: Dict[str, str] = field(default_factory=dict)
    prev_mesh: Dict[str, Tuple[str, ...]] = field(default_factory=dict)
    prev_missiles: Dict[str, int] = field(default_factory=dict)
    prev_detected: Dict[str, Set[str]] = field(default_factory=dict)
    prev_waypoint: Dict[str, Optional[Tuple[float, ...]]] = field(default_factory=dict)
    prev_threat: Dict[str, str] = field(default_factory=dict)
    prev_fuel: Dict[str, Optional[float]] = field(default_factory=dict)
    prev_health: Dict[str, Optional[float]] = field(default_factory=dict)
    last_status_step: int = -999
    last_heartbeat_step: int = -999


def _sim_time(env, step_index: int) -> float:
    return float(getattr(env, "current_step", step_index)) * float(env.time_interval)


def _reachable_peers(network: Dict[str, dict], uid: str) -> List[str]:
    entry = network.get(uid) or {}
    mesh = entry.get("mesh_reachable") or []
    if mesh:
        return list(mesh)
    return list(entry.get("partners_reachable") or [])


def _detected_uids(ctx, uid: str) -> Set[str]:
    sensors = (ctx.info.get("sensors") or {}).get(uid) or {}
    return set(sensors.get("detected_uids") or sensors.get("detected_aircraft_uids") or [])


def collect_subsystem_messages(
    env,
    ctx,
    *,
    combat,
    network: Dict[str, dict],
    state: CommMessageCollectorState,
    step_events: Optional[List[dict]] = None,
) -> List[Tuple[str, CommMessage]]:
    if not network:
        return []

    out: List[Tuple[str, CommMessage]] = []
    step_index = ctx.step_index
    sim_time = _sim_time(env, step_index)
    latency_mode = str(getattr(combat, "comm_latency_mode", "low") or "low")

    if bool(getattr(combat, "comm_jamming", False)):
        for uid in network:
            out.append((
                uid,
                CommMessage.of_type(
                    CommMessageType.JAMMING_ALERT,
                    source_uid=uid,
                    timestamp_s=sim_time,
                    payload={"step_index": step_index, "active": True},
                    priority=CommMessagePriority.URGENT,
                    latency_class=latency_mode,
                    msg_id=f"{uid}:jam:{step_index}",
                ),
            ))

    for uid, entry in network.items():
        mesh = tuple(sorted(entry.get("mesh_reachable") or entry.get("partners_reachable") or []))
        prev_mesh = state.prev_mesh.get(uid)
        if prev_mesh is not None and mesh != prev_mesh:
            out.append((
                uid,
                CommMessage.of_type(
                    CommMessageType.TOPOLOGY_UPDATE,
                    source_uid=uid,
                    timestamp_s=sim_time,
                    payload={
                        "step_index": step_index,
                        "mesh_reachable": list(mesh),
                        "link_state": entry.get("link_state"),
                    },
                    latency_class=latency_mode,
                    msg_id=f"{uid}:topo:{step_index}",
                ),
            ))
        state.prev_mesh[uid] = mesh

    heartbeat_interval = int(getattr(combat, "comm_heartbeat_interval_steps", 25))
    if heartbeat_interval > 0 and step_index - state.last_heartbeat_step >= heartbeat_interval:
        for uid, entry in network.items():
            if str(entry.get("link_state", "up")) == "down":
                continue
            out.append((
                uid,
                CommMessage.of_type(
                    CommMessageType.HEARTBEAT,
                    source_uid=uid,
                    timestamp_s=sim_time,
                    payload={"step_index": step_index},
                    priority=CommMessagePriority.LOW,
                    latency_class=latency_mode,
                    msg_id=f"{uid}:hb:{step_index}",
                ),
            ))
        state.last_heartbeat_step = step_index

    for event in ctx.info.get("comm_events") or []:
        if event.get("step_index") != step_index:
            continue
        if event.get("type") != "link_down_rtb":
            continue
        for uid in event.get("agent_uids") or []:
            msg = CommMessage.of_type(
                CommMessageType.RTB_COMMAND,
                source_uid=uid,
                timestamp_s=sim_time,
                payload={"step_index": step_index, "reason": "link_down"},
                priority=CommMessagePriority.URGENT,
                latency_class=latency_mode,
                msg_id=f"{uid}:rtb:{step_index}",
            )
            out.append((uid, msg))
            for peer in _reachable_peers(network, uid):
                incoming = CommMessage.of_type(
                    CommMessageType.RTB_COMMAND,
                    source_uid=uid,
                    dest_uid=peer,
                    timestamp_s=sim_time,
                    payload={"step_index": step_index, "reason": "link_down"},
                    priority=CommMessagePriority.URGENT,
                    latency_class=latency_mode,
                    msg_id=f"{uid}->{peer}:rtb:{step_index}",
                    direction="in",
                )
                out.append((peer, incoming))

    assignment = ctx.info.get("task_assignment") or {}
    for uid, agent in env.agents.items():
        if uid not in network or not getattr(agent, "is_alive", True):
            continue

        task = getattr(agent, "assigned_task", AssignedTask.FREE)
        task_name = task.value if isinstance(task, AssignedTask) else str(task)
        prev_task = state.prev_tasks.get(uid)
        if prev_task is not None and prev_task != task_name:
            if prev_task == "attack" and task_name == "patrol":
                out.append((
                    uid,
                    CommMessage.of_type(
                        CommMessageType.TASK_COMPLETE,
                        source_uid=uid,
                        timestamp_s=sim_time,
                        payload={"step_index": step_index, "completed_task": prev_task},
                        msg_id=f"{uid}:task_done:{step_index}",
                    ),
                ))
            if prev_task in ("evade", "attack") and task_name == "formation":
                out.append((
                    uid,
                    CommMessage.of_type(
                        CommMessageType.REJOIN_COMMAND,
                        source_uid=uid,
                        timestamp_s=sim_time,
                        payload={"step_index": step_index, "from_task": prev_task},
                        msg_id=f"{uid}:rejoin:{step_index}",
                    ),
                ))

            msg_type = task_to_message_type(task_name)
            if msg_type is not None:
                payload = {
                    "step_index": step_index,
                    "assigned_task": task_name,
                    "assigned_target_id": getattr(agent, "assigned_target_id", None),
                }
                message = CommMessage.of_type(
                    msg_type,
                    source_uid=uid,
                    timestamp_s=sim_time,
                    payload=payload,
                    msg_id=f"{uid}:task:{task_name}:{step_index}",
                )
                out.append((uid, message))
                for peer in _reachable_peers(network, uid):
                    peer_msg = CommMessage.of_type(
                        msg_type,
                        source_uid=uid,
                        dest_uid=peer,
                        timestamp_s=sim_time,
                        payload=payload,
                        msg_id=f"{uid}->{peer}:task:{task_name}:{step_index}",
                        direction="in",
                    )
                    out.append((peer, peer_msg))
                    ack = CommMessage.of_type(
                        CommMessageType.TASK_ACK,
                        source_uid=peer,
                        dest_uid=uid,
                        timestamp_s=sim_time,
                        payload={"ack_for": msg_type.name, "step_index": step_index},
                        msg_id=f"{peer}->{uid}:ack:{step_index}",
                        direction="out",
                    )
                    out.append((peer, ack))

                if task_name == "attack" and getattr(agent, "assigned_target_id", None):
                    out.append((
                        uid,
                        CommMessage.of_type(
                            CommMessageType.TARGET_HANDOFF,
                            source_uid=uid,
                            timestamp_s=sim_time,
                            payload={
                                "step_index": step_index,
                                "target_id": agent.assigned_target_id,
                            },
                            msg_id=f"{uid}:handoff:{step_index}",
                        ),
                    ))

            pos = agent.get_position()
            out.append((
                uid,
                CommMessage.of_type(
                    CommMessageType.POSITION_REPORT,
                    source_uid=uid,
                    timestamp_s=sim_time,
                    payload={
                        "step_index": step_index,
                        "position_m": [float(pos[0]), float(pos[1]), float(pos[2])],
                        "task": task_name,
                    },
                    msg_id=f"{uid}:pos:{step_index}",
                ),
            ))

            role = getattr(agent, "formation_role", None)
            if task_name == "formation" and role is not None and str(getattr(role, "name", role)).lower() == "wingman":
                formation = getattr(agent, "formation", None)
                if formation is not None:
                    out.append((
                        uid,
                        CommMessage.of_type(
                            CommMessageType.FORMATION_OFFSET,
                            source_uid=uid,
                            timestamp_s=sim_time,
                            payload={
                                "step_index": step_index,
                                "formation_id": getattr(agent, "formation_id", None),
                                "spacing": float(getattr(formation, "spacing", 0.0)),
                            },
                            msg_id=f"{uid}:offset:{step_index}",
                        ),
                    ))

        waypoint = getattr(agent, "mission_waypoint", None)
        waypoint_key = None
        if waypoint is not None:
            waypoint_key = tuple(float(v) for v in waypoint[:3])
        if state.prev_waypoint.get(uid) != waypoint_key and waypoint_key is not None:
            out.append((
                uid,
                CommMessage.of_type(
                    CommMessageType.WAYPOINT,
                    source_uid=uid,
                    timestamp_s=sim_time,
                    payload={"step_index": step_index, "waypoint_m": list(waypoint_key)},
                    msg_id=f"{uid}:wp:{step_index}",
                ),
            ))
        state.prev_waypoint[uid] = waypoint_key

        situation = (ctx.info.get("situation") or {}).get(uid, {})
        threat = str(situation.get("threat_level") or "none").lower()
        prev_threat = state.prev_threat.get(uid, "none")
        if threat != prev_threat and threat in ("medium", "high", "critical"):
            msg_type = (
                CommMessageType.THREAT_ALERT
                if threat in ("high", "critical")
                else CommMessageType.THREAT_WARNING
            )
            out.append((
                uid,
                CommMessage.of_type(
                    msg_type,
                    source_uid=uid,
                    timestamp_s=sim_time,
                    payload={
                        "step_index": step_index,
                        "threat_level": threat,
                        "nearest_enemy_uid": situation.get("nearest_enemy_uid"),
                        "nearest_enemy_range_m": situation.get("nearest_enemy_range_m"),
                    },
                    priority=CommMessagePriority.HIGH,
                    msg_id=f"{uid}:threat:{step_index}",
                ),
            ))
            out.append((
                uid,
                CommMessage.of_type(
                    CommMessageType.SITUATION_UPDATE,
                    source_uid=uid,
                    timestamp_s=sim_time,
                    payload={
                        "step_index": step_index,
                        "known_enemy_aircraft": situation.get("known_enemy_aircraft", []),
                    },
                    msg_id=f"{uid}:sit:{step_index}",
                ),
            ))
        state.prev_threat[uid] = threat

        detected = _detected_uids(ctx, uid)
        prev_detected = state.prev_detected.get(uid, set())
        new_targets = detected - prev_detected
        for target_uid in new_targets:
            out.append((
                uid,
                CommMessage.of_type(
                    CommMessageType.SENSOR_STATUS,
                    source_uid=uid,
                    timestamp_s=sim_time,
                    payload={"step_index": step_index, "target_uid": target_uid, "sensor": "radar"},
                    msg_id=f"{uid}:sensor:{target_uid}:{step_index}",
                ),
            ))
            out.append((
                uid,
                CommMessage.of_type(
                    CommMessageType.FUSED_TRACK,
                    source_uid=uid,
                    timestamp_s=sim_time,
                    payload={"step_index": step_index, "target_uid": target_uid},
                    msg_id=f"{uid}:fused:{target_uid}:{step_index}",
                ),
            ))
        state.prev_detected[uid] = set(detected)

        remaining = int(getattr(agent, "num_missiles", 0))
        if hasattr(env, "_weapon_system"):
            remaining = int(env._weapon_system.get_remaining_count(uid))
        prev_remaining = state.prev_missiles.get(uid)
        if prev_remaining is not None and remaining != prev_remaining:
            out.append((
                uid,
                CommMessage.of_type(
                    CommMessageType.WEAPON_STATUS,
                    source_uid=uid,
                    timestamp_s=sim_time,
                    payload={
                        "step_index": step_index,
                        "remaining_missiles": remaining,
                        "delta": remaining - prev_remaining,
                    },
                    msg_id=f"{uid}:wpn:{step_index}",
                ),
            ))
            if remaining < prev_remaining:
                out.append((
                    uid,
                    CommMessage.of_type(
                        CommMessageType.LAUNCH_REPORT,
                        source_uid=uid,
                        timestamp_s=sim_time,
                        payload={"step_index": step_index, "remaining_missiles": remaining},
                        priority=CommMessagePriority.HIGH,
                        msg_id=f"{uid}:launch_rpt:{step_index}",
                    ),
                ))
        state.prev_missiles[uid] = remaining

        fuel_ratio = getattr(agent, "fuel_ratio", None)
        if fuel_ratio is not None:
            fuel_ratio = float(fuel_ratio)
            prev_fuel = state.prev_fuel.get(uid)
            if prev_fuel is None or abs(fuel_ratio - prev_fuel) >= 0.02:
                out.append((
                    uid,
                    CommMessage.of_type(
                        CommMessageType.FUEL_STATUS,
                        source_uid=uid,
                        timestamp_s=sim_time,
                        payload={"step_index": step_index, "fuel_ratio": fuel_ratio},
                        priority=CommMessagePriority.LOW,
                        msg_id=f"{uid}:fuel:{step_index}",
                    ),
                ))
                state.prev_fuel[uid] = fuel_ratio
            if fuel_ratio <= float(getattr(combat, "bingo_fuel_ratio", 0.25)):
                out.append((
                    uid,
                    CommMessage.of_type(
                        CommMessageType.BINGO_FUEL,
                        source_uid=uid,
                        timestamp_s=sim_time,
                        payload={"step_index": step_index, "fuel_ratio": fuel_ratio},
                        priority=CommMessagePriority.URGENT,
                        msg_id=f"{uid}:bingo:{step_index}",
                    ),
                ))

        bloods = getattr(agent, "bloods", None)
        if bloods is not None:
            bloods = float(bloods)
            prev_health = state.prev_health.get(uid)
            if prev_health is None or abs(bloods - prev_health) >= 0.05:
                out.append((
                    uid,
                    CommMessage.of_type(
                        CommMessageType.HEALTH,
                        source_uid=uid,
                        timestamp_s=sim_time,
                        payload={"step_index": step_index, "health": bloods},
                        priority=CommMessagePriority.LOW,
                        msg_id=f"{uid}:health:{step_index}",
                    ),
                ))
                state.prev_health[uid] = bloods
            if bloods < 0.5 and (prev_health is None or prev_health >= 0.5):
                out.append((
                    uid,
                    CommMessage.of_type(
                        CommMessageType.DAMAGE_REPORT,
                        source_uid=uid,
                        timestamp_s=sim_time,
                        payload={"step_index": step_index, "health": bloods},
                        priority=CommMessagePriority.HIGH,
                        msg_id=f"{uid}:dmg:{step_index}",
                    ),
                ))

        state.prev_tasks[uid] = task_name

    for event in ctx.info.get("formation_events") or []:
        event = dict(event)
        event["step_index"] = step_index
        leader_uid = event.get("new_leader") or event.get("old_leader")
        if leader_uid is None:
            formation_id = event.get("formation_id")
            for uid, agent in env.agents.items():
                if getattr(agent, "formation_id", None) == formation_id and getattr(agent, "formation_role", None):
                    role_name = str(getattr(agent.formation_role, "name", "")).lower()
                    if role_name == "leader":
                        leader_uid = uid
                        break
        if not leader_uid or leader_uid not in network:
            continue
        msg_type = (
            CommMessageType.FORMATION_CMD
            if event.get("type") == "formation_type_changed"
            else CommMessageType.FORMATION_COMMAND
        )
        out.append((
            leader_uid,
            CommMessage.of_type(
                msg_type,
                source_uid=leader_uid,
                timestamp_s=sim_time,
                payload=event,
                msg_id=f"{leader_uid}:form:{step_index}:{event.get('type', 'evt')}",
            ),
        ))

    for event in step_events or []:
        _ingest_bus_event(out, env, network, event, sim_time, step_index, latency_mode)

    for uid in network:
        if step_index % 50 != 0:
            continue
        out.append((
            uid,
            CommMessage.of_type(
                CommMessageType.SYSTEM_STATUS,
                source_uid=uid,
                timestamp_s=sim_time,
                payload={"step_index": step_index, "link_state": network[uid].get("link_state")},
                priority=CommMessagePriority.LOW,
                msg_id=f"{uid}:sys:{step_index}",
            ),
        ))
        out.append((
            uid,
            CommMessage.of_type(
                CommMessageType.STATUS_REPORT,
                source_uid=uid,
                timestamp_s=sim_time,
                payload={
                    "step_index": step_index,
                    "assigned_task": state.prev_tasks.get(uid),
                },
                priority=CommMessagePriority.LOW,
                msg_id=f"{uid}:status:{step_index}",
            ),
        ))

    commands = ctx.info.get("commands") or {}
    for uid, command_info in commands.items():
        if uid not in network:
            continue
        for command in command_info.get("pending_commands") or []:
            cmd_type = str(command.get("cmd_type", "")).upper()
            if cmd_type == "SUPPORT":
                out.append((
                    uid,
                    CommMessage.of_type(
                        CommMessageType.REQUEST_SUPPORT,
                        source_uid=uid,
                        timestamp_s=sim_time,
                        payload={"step_index": step_index, **(command.get("payload") or {})},
                        msg_id=f"{uid}:support:{step_index}",
                    ),
                ))
            elif cmd_type in ("ATTACK", "INTERCEPT"):
                target_id = command.get("target_id") or (command.get("payload") or {}).get("target_id")
                out.append((
                    uid,
                    CommMessage.of_type(
                        CommMessageType.REQUEST_TARGET,
                        source_uid=uid,
                        timestamp_s=sim_time,
                        payload={"step_index": step_index, "target_id": target_id},
                        msg_id=f"{uid}:req_tgt:{step_index}",
                    ),
                ))

    return out


def seed_collector_state(env, state: CommMessageCollectorState) -> None:
    state.prev_tasks.clear()
    state.prev_mesh.clear()
    state.prev_missiles.clear()
    state.prev_detected.clear()
    state.prev_waypoint.clear()
    state.prev_threat.clear()
    state.prev_fuel.clear()
    state.prev_health.clear()
    state.last_status_step = -999
    state.last_heartbeat_step = -999
    for uid, agent in env.agents.items():
        task = getattr(agent, "assigned_task", AssignedTask.FREE)
        state.prev_tasks[uid] = task.value if isinstance(task, AssignedTask) else str(task)
        remaining = int(getattr(agent, "num_left_missiles", getattr(agent, "num_missiles", 0)))
        if hasattr(env, "_weapon_system"):
            remaining = int(env._weapon_system.get_remaining_count(uid))
        state.prev_missiles[uid] = remaining
        state.prev_threat[uid] = "none"
        state.prev_fuel[uid] = getattr(agent, "fuel_ratio", None)
        state.prev_health[uid] = getattr(agent, "bloods", None)


def _ingest_bus_event(
    out: List[Tuple[str, CommMessage]],
    env,
    network: Dict[str, dict],
    event: dict,
    sim_time: float,
    step_index: int,
    latency_mode: str,
) -> None:
    if event.get("step") != step_index:
        return

    event_type = str(event.get("type", ""))
    if event_type == "missile_launched":
        parent_uid = event.get("parent_uid")
        if parent_uid in network:
            out.append((
                parent_uid,
                CommMessage.of_type(
                    CommMessageType.LAUNCH_NOTIFY,
                    source_uid=parent_uid,
                    timestamp_s=sim_time,
                    payload={
                        "step_index": step_index,
                        "missile_uid": event.get("missile_uid"),
                        "model": event.get("model"),
                    },
                    priority=CommMessagePriority.HIGH,
                    msg_id=f"{parent_uid}:launch:{step_index}",
                ),
            ))
            out.append((
                parent_uid,
                CommMessage.of_type(
                    CommMessageType.MISSILE_GUIDANCE,
                    source_uid=parent_uid,
                    timestamp_s=sim_time,
                    payload={
                        "step_index": step_index,
                        "missile_uid": event.get("missile_uid"),
                    },
                    priority=CommMessagePriority.HIGH,
                    msg_id=f"{parent_uid}:guidance:{step_index}",
                ),
            ))
            for peer in _reachable_peers(network, parent_uid):
                out.append((
                    peer,
                    CommMessage.of_type(
                        CommMessageType.LAUNCH_NOTIFY,
                        source_uid=parent_uid,
                        dest_uid=peer,
                        timestamp_s=sim_time,
                        payload={"step_index": step_index, "missile_uid": event.get("missile_uid")},
                        direction="in",
                        msg_id=f"{parent_uid}->{peer}:launch:{step_index}",
                    ),
                ))
    elif event_type == "missile_hit":
        parent_uid = event.get("parent_uid")
        if parent_uid in network:
            payload = {
                "step_index": step_index,
                "missile_uid": event.get("missile_uid"),
                "target_uid": event.get("target_uid"),
                "success": True,
            }
            out.append((
                parent_uid,
                CommMessage.of_type(
                    CommMessageType.HIT_REPORT,
                    source_uid=parent_uid,
                    timestamp_s=sim_time,
                    payload=payload,
                    priority=CommMessagePriority.HIGH,
                    msg_id=f"{parent_uid}:hit:{step_index}",
                ),
            ))
            out.append((
                parent_uid,
                CommMessage.of_type(
                    CommMessageType.KILL_CONFIRM,
                    source_uid=parent_uid,
                    timestamp_s=sim_time,
                    payload=payload,
                    priority=CommMessagePriority.URGENT,
                    msg_id=f"{parent_uid}:kill:{step_index}",
                ),
            ))
    elif event_type == "missile_miss":
        parent_uid = event.get("parent_uid")
        if parent_uid in network:
            out.append((
                parent_uid,
                CommMessage.of_type(
                    CommMessageType.HIT_REPORT,
                    source_uid=parent_uid,
                    timestamp_s=sim_time,
                    payload={
                        "step_index": step_index,
                        "missile_uid": event.get("missile_uid"),
                        "target_uid": event.get("target_uid"),
                        "success": False,
                    },
                    msg_id=f"{parent_uid}:miss:{step_index}",
                ),
            ))
    elif event_type == "target_detected":
        observer_uid = event.get("observer_uid")
        if observer_uid in network:
            out.append((
                observer_uid,
                CommMessage.of_type(
                    CommMessageType.ACKNOWLEDGE,
                    source_uid=observer_uid,
                    timestamp_s=sim_time,
                    payload={
                        "step_index": step_index,
                        "event": "target_detected",
                        "target_uid": event.get("target_uid"),
                    },
                    msg_id=f"{observer_uid}:ack_det:{step_index}",
                ),
            ))
