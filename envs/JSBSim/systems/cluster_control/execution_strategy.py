"""
集群任务执行策略解析器。

将规则、算法、算法+人工干预三种执行方式统一抽象为一个策略剖面，
供集群控制控制器和运行时共享。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, Literal, Optional

from ..mission_planning import AllocationMethod, MissionPlan, MissionPlanner

ClusterExecutionMode = Literal["rule", "algorithm", "hybrid"]

_FORMATION_ALIASES = {
    "finger_four": "wedge",
    "line_astern": "column",
    "combat_spread": "diamond",
    "spread": "diamond",
    "trail": "column",
}


@dataclass
class ClusterExecutionStrategyProfile:
    """集群任务执行策略剖面。"""

    execution_mode: ClusterExecutionMode
    current_phase: str
    recommended_formation_type: str
    formation_source: str
    allocation_method: AllocationMethod
    mission_planner_enabled: bool
    command_decision_enabled: bool
    path_planning_enabled: bool
    human_override_enabled: bool
    auto_formation_change_enabled: bool
    description: str
    reason: str
    details: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "execution_mode": self.execution_mode,
            "current_phase": self.current_phase,
            "recommended_formation_type": self.recommended_formation_type,
            "formation_source": self.formation_source,
            "allocation_method": self.allocation_method.name,
            "mission_planner_enabled": self.mission_planner_enabled,
            "command_decision_enabled": self.command_decision_enabled,
            "path_planning_enabled": self.path_planning_enabled,
            "human_override_enabled": self.human_override_enabled,
            "auto_formation_change_enabled": self.auto_formation_change_enabled,
            "description": self.description,
            "reason": self.reason,
            "details": dict(self.details),
        }


class ClusterExecutionStrategyResolver:
    """根据执行模式、任务阶段和配置解析执行策略。"""

    def resolve(
        self,
        *,
        execution_mode: str,
        current_phase: str,
        current_formation_type: str,
        preset_type: Optional[str] = None,
        decision_mode: Optional[str] = None,
        mission_planner: Optional[MissionPlanner] = None,
        mission: Optional[MissionPlan] = None,
        cluster_config: Optional[Any] = None,
        context: Optional[Dict[str, Any]] = None,
    ) -> ClusterExecutionStrategyProfile:
        normalized_mode = self._normalize_mode(execution_mode)
        normalized_phase = str(current_phase or "idle").lower()
        normalized_preset = str(preset_type or "search").strip().lower()
        normalized_decision = str(decision_mode or "software_closed").strip().lower()
        context = dict(context or {})
        cluster_config = cluster_config or object()

        advanced_enabled = bool(getattr(cluster_config, "enable_advanced_features", True))
        formation_policy_enabled = bool(getattr(cluster_config, "enable_task_formation_policy", True))
        command_decision_cfg_enabled = bool(getattr(cluster_config, "enable_command_decision", True))
        path_planning_cfg_enabled = bool(getattr(cluster_config, "enable_path_planning", True))

        mission_planner_enabled = (
            advanced_enabled
            and formation_policy_enabled
            and normalized_mode in ("algorithm", "hybrid")
            and normalized_decision != "open_loop"
        )
        command_decision_enabled = (
            advanced_enabled
            and command_decision_cfg_enabled
            and normalized_mode in ("algorithm", "hybrid")
            and normalized_decision != "open_loop"
        )
        path_planning_enabled = (
            advanced_enabled
            and path_planning_cfg_enabled
            and normalized_mode in ("algorithm", "hybrid")
            and normalized_decision != "open_loop"
        )
        if normalized_preset == "cluster_avoidance":
            path_planning_enabled = advanced_enabled and path_planning_cfg_enabled
        human_override_enabled = normalized_mode == "hybrid" or normalized_decision == "human_in_loop"
        auto_formation_change_enabled = normalized_mode in ("algorithm", "hybrid") and formation_policy_enabled

        recommended_formation_type = self._normalize_formation(current_formation_type)
        formation_source = "preset"
        reason = "规则模式，采用预设编队"
        description = "规则驱动的预设编队执行链路"
        details: Dict[str, Any] = {
            "advanced_enabled": advanced_enabled,
            "formation_policy_enabled": formation_policy_enabled,
            "command_decision_cfg_enabled": command_decision_cfg_enabled,
            "path_planning_cfg_enabled": path_planning_cfg_enabled,
        }

        if normalized_mode == "rule":
            if context.get("operator_formation_type"):
                recommended_formation_type = self._normalize_formation(str(context["operator_formation_type"]))
                formation_source = "operator"
                reason = "规则模式下由人工指定编队"
                description = "规则驱动，人工可直接指定编队"
            else:
                reason = "规则模式，保持当前编队"
        else:
            resolved_formation = None
            if mission_planner is not None:
                resolved_formation = mission_planner.get_recommended_formation(mission)
            if resolved_formation:
                recommended_formation_type = self._normalize_formation(resolved_formation)
                formation_source = "mission_planner"
                reason = f"任务规划器推荐编队: {resolved_formation}"
            if normalized_mode == "hybrid" and context.get("operator_formation_type"):
                recommended_formation_type = self._normalize_formation(str(context["operator_formation_type"]))
                formation_source = "operator_override"
                reason = "算法建议编队，人工覆盖生效"
            description = "算法驱动的任务编排链路"
            if normalized_mode == "hybrid":
                description = "算法+人工干预的混合执行链路"

        allocation_method = self._select_allocation_method(normalized_mode, normalized_phase, normalized_preset)
        details.update(
            {
                "preset_type": normalized_preset,
                "decision_mode": normalized_decision,
                "mission_phase": mission.current_phase.name if mission is not None else None,
                "mission_type": mission.mission_type.name if mission is not None else None,
                "current_formation_type": self._normalize_formation(current_formation_type),
                "operator_override": bool(context.get("operator_formation_type")),
            }
        )

        return ClusterExecutionStrategyProfile(
            execution_mode=normalized_mode,
            current_phase=normalized_phase,
            recommended_formation_type=recommended_formation_type,
            formation_source=formation_source,
            allocation_method=allocation_method,
            mission_planner_enabled=mission_planner_enabled,
            command_decision_enabled=command_decision_enabled,
            path_planning_enabled=path_planning_enabled,
            human_override_enabled=human_override_enabled,
            auto_formation_change_enabled=auto_formation_change_enabled,
            description=description,
            reason=reason,
            details=details,
        )

    @staticmethod
    def _normalize_mode(value: str) -> ClusterExecutionMode:
        normalized = str(value or "hybrid").lower()
        if normalized not in ("rule", "algorithm", "hybrid"):
            return "hybrid"
        return normalized  # type: ignore[return-value]

    @staticmethod
    def _normalize_formation(value: str) -> str:
        normalized = str(value or "wedge").strip().lower()
        return _FORMATION_ALIASES.get(normalized, normalized or "wedge")

    @staticmethod
    def _select_allocation_method(
        mode: ClusterExecutionMode,
        phase: str,
        preset_type: str = "search",
    ) -> AllocationMethod:
        if preset_type == "search":
            return AllocationMethod.GREEDY
        if preset_type == "cluster_avoidance":
            return AllocationMethod.AUCTION if mode != "rule" else AllocationMethod.GREEDY
        if preset_type == "track_strike" and phase in ("detect", "engage"):
            return AllocationMethod.WEIGHTED
        if mode == "rule":
            return AllocationMethod.GREEDY
        if mode == "algorithm":
            if phase in ("detect", "engage"):
                return AllocationMethod.WEIGHTED
            return AllocationMethod.HUNGARIAN
        if phase in ("detect", "engage"):
            return AllocationMethod.WEIGHTED
        return AllocationMethod.AUCTION


__all__ = [
    "ClusterExecutionMode",
    "ClusterExecutionStrategyProfile",
    "ClusterExecutionStrategyResolver",
]
