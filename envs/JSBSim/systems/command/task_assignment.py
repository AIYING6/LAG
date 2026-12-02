"""Runtime task assignment state on aircraft (CAC-aligned, minimal)."""

from enum import Enum

from .decision_types import EngagementRule


class AssignedTask(str, Enum):
    FREE = "free"
    PATROL = "patrol"
    TRACK = "track"
    ATTACK = "attack"
    FORMATION = "formation"
    RTB = "rtb"
    EVADE = "evade"


def reset_agent_coordination_state(agent, combat=None) -> None:
    agent.assigned_task = AssignedTask.FREE
    agent.assigned_target_id = None
    agent.assigned_target = None
    agent.mission_waypoint = None
    agent.path_goal = None
    agent._command_exec_elapsed = 0.0
    agent._comm_link_down_elapsed = 0.0
    if combat is not None:
        agent.engagement_rule = EngagementRule.from_string(
            getattr(combat, "engagement_rule", "WEAPONS_FREE")
        )
        _bind_mission_guidance_config(agent, combat)
    else:
        agent.engagement_rule = EngagementRule.WEAPONS_FREE


def _bind_mission_guidance_config(agent, combat) -> None:
    """CAC-style simulator-level waypoint override (fixed-wing FCS)."""
    agent._enable_mission_guidance = bool(getattr(combat, "enable_mission_guidance", False))
    agent._mission_guidance_mode = str(getattr(combat, "mission_guidance_mode", "override")).lower()
    agent._mission_guidance_heading_gain = float(
        getattr(combat, "mission_guidance_heading_gain", 1.2)
    )
    agent._mission_guidance_altitude_gain = float(
        getattr(combat, "mission_guidance_altitude_gain", 0.8)
    )
    agent._mission_guidance_altitude_scale = float(
        getattr(combat, "mission_guidance_altitude_scale", 1000.0)
    )
    agent._mission_guidance_weight = float(getattr(combat, "mission_guidance_weight", 1.0))
    agent._mission_guidance_min_autonomy = int(getattr(combat, "mission_guidance_min_autonomy", 0))
    agent._skip_internal_guidance_when_blending = bool(
        getattr(combat, "enable_action_blender", False)
    )
