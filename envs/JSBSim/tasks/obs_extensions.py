"""Optional observation extensions (situation / formation / command), aligned with CAC yaml flags."""

from typing import Dict, Optional

import numpy as np

from ..systems.formation import FormationRole
from ..systems.perception.assessment import SituationAssessment

SITUATION_OBS_DIM = 4
FORMATION_OBS_DIM = 5
COMMAND_OBS_DIM = 5

THREAT_TO_NORM = {
    "none": 0.0,
    "low": 0.25,
    "medium": 0.5,
    "high": 0.75,
    "critical": 1.0,
}

TASK_TO_NORM = {
    "attack": 1.0,
    "formation": 0.6,
    "evade": 0.9,
    "rtb": 0.8,
    "patrol": 0.3,
    "free": 0.0,
}


def extra_obs_dims(
    use_situation_obs: bool,
    use_formation_obs: bool,
    use_command_obs: bool = False,
) -> int:
    size = 0
    if use_situation_obs:
        size += SITUATION_OBS_DIM
    if use_formation_obs:
        size += FORMATION_OBS_DIM
    if use_command_obs:
        size += COMMAND_OBS_DIM
    return size


def _get_situation(env, agent_id: str) -> Dict:
    step_info = getattr(env, "_step_info", None) or {}
    unified = step_info.get("unified_picture", {}).get(agent_id)
    if isinstance(unified, dict) and unified.get("situation") is not None:
        return unified["situation"]
    situation = step_info.get("situation", {}).get(agent_id)
    if situation is not None:
        return situation
    agent = env.agents[agent_id]
    sensor_system = getattr(agent, "sensor_system", None)
    if sensor_system is None:
        return {}
    return SituationAssessment().assess(
        agent,
        sensor_system,
        env.system_configs.get_combat(),
        getattr(env, "current_step", 0),
    )


def _get_formation(env, agent_id: str) -> Dict:
    step_info = getattr(env, "_step_info", None) or {}
    return step_info.get("formation", {}).get(agent_id, {})


def _get_commands(env, agent_id: str) -> Dict:
    step_info = getattr(env, "_step_info", None) or {}
    return step_info.get("commands", {}).get(agent_id, {})


def _get_task_assignment(env, agent_id: str) -> Dict:
    step_info = getattr(env, "_step_info", None) or {}
    assignment = step_info.get("task_assignment", {}).get(agent_id)
    if assignment is not None:
        return assignment
    agent = env.agents[agent_id]
    task = getattr(agent, "assigned_task", "free")
    task_name = task.value if hasattr(task, "value") else str(task)
    return {
        "assigned_task": task_name,
        "assigned_target_id": getattr(agent, "assigned_target_id", None),
        "has_waypoint": getattr(agent, "mission_waypoint", None) is not None,
    }


def fill_situation_obs(env, agent_id: str, norm_obs: np.ndarray, offset: int) -> int:
    """Write +4 situation dims starting at offset+1 (CAC-style summary)."""
    situation = _get_situation(env, agent_id)
    threat_level = str(situation.get("threat_level", "none"))
    nearest_range = situation.get("nearest_enemy_range_m")
    known_missiles = situation.get("known_hostile_missiles", []) or []
    max_enemies = max(len(env.agents[agent_id].enemies), 1)

    norm_obs[offset + 1] = THREAT_TO_NORM.get(threat_level, 0.0)
    norm_obs[offset + 2] = float(nearest_range) / 50000.0 if nearest_range is not None else 0.0
    norm_obs[offset + 3] = 1.0 if situation.get("attack_window_open", False) else 0.0
    norm_obs[offset + 4] = len(known_missiles) / float(max_enemies)
    return offset + SITUATION_OBS_DIM


def fill_formation_obs(env, agent_id: str, norm_obs: np.ndarray, offset: int) -> int:
    """Write +5 formation dims starting at offset+1."""
    agent = env.agents[agent_id]
    formation_info = _get_formation(env, agent_id)
    role_name = formation_info.get("role")
    if role_name is None and hasattr(agent, "formation_role"):
        role = agent.formation_role
        role_name = role.name if isinstance(role, FormationRole) else str(role)

    if role_name == "LEADER":
        norm_obs[offset + 1] = 1.0
    elif role_name == "WINGMAN":
        norm_obs[offset + 1] = 0.5
    else:
        norm_obs[offset + 1] = 0.0

    norm_obs[offset + 2] = 1.0 if formation_info.get("in_formation", False) else 0.0
    deviation = formation_info.get("deviation_m")
    norm_obs[offset + 3] = float(deviation) / 2000.0 if deviation is not None else 0.0

    spacing = float(getattr(env.system_configs.get_combat(), "formation_target_spacing_m", 1000.0))
    formation = getattr(agent, "formation", None)
    leader = getattr(agent, "formation_leader", None)
    if formation is not None and leader is not None and hasattr(formation, "get_wingman_desired_world_position"):
        try:
            desired = formation.get_wingman_desired_world_position(agent)
            actual = agent.get_position()
            delta = actual - desired
            norm_obs[offset + 4] = float(np.linalg.norm(delta[:2])) / max(spacing, 1.0)
        except Exception:
            norm_obs[offset + 4] = 0.0
    else:
        norm_obs[offset + 4] = 0.0

    norm_obs[offset + 5] = 1.0 if formation_info.get("leader_uid") or role_name == "LEADER" else 0.0
    return offset + FORMATION_OBS_DIM


def fill_command_obs(env, agent_id: str, norm_obs: np.ndarray, offset: int) -> int:
    """Write +5 command dims starting at offset+1."""
    agent = env.agents[agent_id]
    commands_info = _get_commands(env, agent_id)
    task_info = _get_task_assignment(env, agent_id)
    pending = commands_info.get("pending_commands", []) or []

    is_leader = commands_info.get("is_leader")
    if is_leader is None:
        role = getattr(agent, "formation_role", FormationRole.FREE)
        is_leader = bool(role.is_leader) if isinstance(role, FormationRole) else False
    norm_obs[offset + 1] = 1.0 if is_leader else 0.0
    norm_obs[offset + 2] = 1.0 if pending else 0.0

    task_name = str(task_info.get("assigned_task", "free")).lower()
    norm_obs[offset + 3] = TASK_TO_NORM.get(task_name, 0.0)

    target_id = task_info.get("assigned_target_id")
    if target_id is None:
        target_id = getattr(agent, "assigned_target_id", None)
    norm_obs[offset + 4] = 1.0 if target_id else 0.0

    has_attack = any(str(command.get("cmd_type", "")).upper() == "ATTACK" for command in pending)
    norm_obs[offset + 5] = 1.0 if has_attack else 0.0
    return offset + COMMAND_OBS_DIM
