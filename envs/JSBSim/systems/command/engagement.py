"""Per-agent engagement rules and unified launch authorization."""

from typing import Any, Optional, Tuple

from .decision_types import EngagementRule
from .task_assignment import AssignedTask


def init_agent_engagement(agent, combat) -> None:
    """Initialize agent engagement rule from scenario combat config."""
    agent.engagement_rule = EngagementRule.from_string(
        getattr(combat, "engagement_rule", "WEAPONS_FREE")
    )


def get_agent_engagement_rule(agent, combat) -> EngagementRule:
    rule = getattr(agent, "engagement_rule", None)
    if isinstance(rule, EngagementRule):
        return rule
    if rule is not None:
        return EngagementRule.from_string(str(rule))
    return EngagementRule.from_string(getattr(combat, "engagement_rule", "WEAPONS_FREE"))


def set_agent_engagement_rule(agent, rule: Any) -> None:
    if isinstance(rule, EngagementRule):
        agent.engagement_rule = rule
    else:
        agent.engagement_rule = EngagementRule.from_string(str(rule))


def validate_launch_engagement(agent, combat, target) -> Optional[Tuple[str, str]]:
    """Return (error_code, message) when launch is prohibited by engagement rules."""
    rule = get_agent_engagement_rule(agent, combat)
    if rule == EngagementRule.WEAPONS_HOLD:
        return ("WEAPONS_HOLD", "Engagement rule WEAPONS_HOLD prohibits launch")

    if rule == EngagementRule.WEAPONS_TIGHT:
        target_uid = getattr(target, "uid", None) if target is not None else None
        assigned_id = getattr(agent, "assigned_target_id", None)
        assigned = getattr(agent, "assigned_target", None)
        if assigned_id is None and assigned is None:
            return ("WEAPONS_TIGHT", "No assigned target under WEAPONS_TIGHT")
        if target_uid is not None:
            if assigned_id is not None and target_uid != assigned_id:
                assigned_uid = getattr(assigned, "uid", None) if assigned is not None else None
                if assigned_uid != target_uid:
                    return (
                        "WEAPONS_TIGHT",
                        f"Target {target_uid} is not the assigned target under WEAPONS_TIGHT",
                    )
    return None


def should_allow_rl_shoot(env, agent) -> bool:
    """Avoid duplicate launches when auto command execution handles ATTACK tasks."""
    combat = env.system_configs.get_combat()
    if not getattr(combat, "enable_auto_command_execution", False):
        return True
    if getattr(combat, "enable_rl_shoot_with_auto_command", False):
        return True
    task = getattr(agent, "assigned_task", AssignedTask.FREE)
    if task == AssignedTask.ATTACK:
        return False
    return True
