"""
集群控制模块。
"""

from .controller import (
    ClusterTaskPhase,
    ClusterCommandStatus,
    ClusterTaskLog,
    ClusterTask,
    ClusterMissionController,
    DetectedTargetInfo,
    SubFormation,
)
from .execution_strategy import (
    ClusterExecutionMode,
    ClusterExecutionStrategyProfile,
    ClusterExecutionStrategyResolver,
)
from .mission_profiles import (
    ClusterDecisionMode,
    ClusterMissionProfile,
    ClusterPresetMissionType,
    get_mission_profile,
    list_mission_profiles,
    normalize_decision_mode,
    normalize_preset_mission_type,
    get_preset_defaults,
    friendly_coalition_for_preset,
    friendly_coalition_label,
)
from .mission_decision_behaviors import (
    ClusterMissionDecisionBehavior,
    get_mission_decision_behavior,
    list_mission_decision_behaviors,
    requires_human_approval,
)
from .command_gate import CommandGate, PendingCommand

__all__ = [
    "ClusterTaskPhase",
    "ClusterCommandStatus",
    "ClusterTaskLog",
    "ClusterTask",
    "ClusterMissionController",
    "DetectedTargetInfo",
    "SubFormation",
    "ClusterExecutionMode",
    "ClusterExecutionStrategyProfile",
    "ClusterExecutionStrategyResolver",
    "ClusterPresetMissionType",
    "ClusterDecisionMode",
    "ClusterMissionProfile",
    "get_mission_profile",
    "list_mission_profiles",
    "normalize_decision_mode",
    "normalize_preset_mission_type",
    "get_preset_defaults",
    "ClusterMissionDecisionBehavior",
    "get_mission_decision_behavior",
    "list_mission_decision_behaviors",
    "requires_human_approval",
    "CommandGate",
    "PendingCommand",
]
