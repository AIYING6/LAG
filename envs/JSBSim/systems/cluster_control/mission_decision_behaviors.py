"""
任务类型 × 决策模式 行为矩阵。

将需求报告中的三大作战任务与开环 / 闭环 / 人在回路三种决策模式
统一抽象为可执行的行为剖面，供控制器与 JSBSim Runner 共享。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

from .mission_profiles import (
    ClusterDecisionMode,
    ClusterPresetMissionType,
    normalize_decision_mode,
    normalize_preset_mission_type,
)


@dataclass(frozen=True)
class ClusterMissionDecisionBehavior:
    """单一「任务 + 决策模式」组合的运行时行为剖面。"""

    preset_type: ClusterPresetMissionType
    decision_mode: ClusterDecisionMode
    display_name: str
    summary: str
    # 航线与反馈
    use_fixed_route: bool = False
    allow_runtime_feedback: bool = True
    allow_dynamic_replan: bool = False
    allow_threat_avoidance_feedback: bool = True
    # 搜索
    allow_coverage_rebalance: bool = False
    allow_target_converge: bool = False
    # 打击
    allow_auto_engage: bool = False
    require_engage_approval: bool = False
    allow_auto_restrike: bool = False
    # 人在回路：需人工批准的动作
    human_gated_actions: Tuple[str, ...] = field(default_factory=tuple)

    def to_dict(self) -> Dict[str, object]:
        return {
            "preset_type": self.preset_type,
            "decision_mode": self.decision_mode,
            "display_name": self.display_name,
            "summary": self.summary,
            "use_fixed_route": self.use_fixed_route,
            "allow_runtime_feedback": self.allow_runtime_feedback,
            "allow_dynamic_replan": self.allow_dynamic_replan,
            "allow_threat_avoidance_feedback": self.allow_threat_avoidance_feedback,
            "allow_coverage_rebalance": self.allow_coverage_rebalance,
            "allow_target_converge": self.allow_target_converge,
            "allow_auto_engage": self.allow_auto_engage,
            "require_engage_approval": self.require_engage_approval,
            "allow_auto_restrike": self.allow_auto_restrike,
            "human_gated_actions": list(self.human_gated_actions),
        }


def _build_matrix() -> Dict[str, Dict[str, ClusterMissionDecisionBehavior]]:
    matrix: Dict[str, Dict[str, ClusterMissionDecisionBehavior]] = {}

    def put(
        preset: ClusterPresetMissionType,
        decision: ClusterDecisionMode,
        *,
        display_name: str,
        summary: str,
        **kwargs: object,
    ) -> None:
        matrix.setdefault(preset, {})[decision] = ClusterMissionDecisionBehavior(
            preset_type=preset,
            decision_mode=decision,
            display_name=display_name,
            summary=summary,
            **kwargs,  # type: ignore[arg-type]
        )

    # ── 搜索 ──
    put(
        "search", "open_loop",
        display_name="固定程式搜索",
        summary="战前录入航线与扫描参数，全程不根据态势调整，跑完预设航线后统一返航。",
        use_fixed_route=True,
        allow_runtime_feedback=False,
        allow_dynamic_replan=False,
        allow_threat_avoidance_feedback=False,
        allow_coverage_rebalance=False,
        allow_target_converge=False,
    )
    put(
        "search", "software_closed",
        display_name="全自主智能搜索",
        summary="实时比对覆盖率与探测状态，漏扫补位、发现目标后就近聚拢复核。",
        allow_runtime_feedback=True,
        allow_dynamic_replan=True,
        allow_coverage_rebalance=True,
        allow_target_converge=True,
    )
    put(
        "search", "human_in_loop",
        display_name="人机协同搜索",
        summary="基础扫描自主执行，漏扫补位/重点复核需人工批准后才 split。",
        allow_runtime_feedback=True,
        allow_coverage_rebalance=False,
        allow_target_converge=False,
        human_gated_actions=("focus_recon", "verify_target", "change_search_area", "terminate_search"),
    )

    # ── 避障 ──
    put(
        "cluster_avoidance", "open_loop",
        display_name="固定航路突防",
        summary="战前规划唯一突防航路，严格沿预设航线飞行，不做实时避障与航路变更。",
        use_fixed_route=True,
        allow_runtime_feedback=False,
        allow_dynamic_replan=False,
        allow_threat_avoidance_feedback=False,
    )
    put(
        "cluster_avoidance", "software_closed",
        display_name="全自主动态突防",
        summary="实时感知威胁与障碍，自主局部变向、航路重规划，维持编队突防至终点。",
        allow_runtime_feedback=True,
        allow_dynamic_replan=True,
        allow_threat_avoidance_feedback=True,
    )
    put(
        "cluster_avoidance", "human_in_loop",
        display_name="人机可控突防",
        summary="小型障碍自主规避；大范围航路变更、突破高危空域、中止突防需人工批准。",
        allow_runtime_feedback=True,
        allow_threat_avoidance_feedback=True,
        allow_dynamic_replan=True,
        human_gated_actions=("route_replan", "breach_threat_zone", "abort_penetration"),
    )

    # ── 对抗打击 ──
    put(
        "track_strike", "open_loop",
        display_name="固定流程打击",
        summary="战前锁定目标坐标与打击参数，到预设时机直接执行，不跟踪目标位移。",
        use_fixed_route=True,
        allow_runtime_feedback=False,
        allow_dynamic_replan=False,
        allow_auto_engage=True,
        allow_auto_restrike=False,
    )
    put(
        "track_strike", "software_closed",
        display_name="全自主对抗打击",
        summary="持续锁定、轨迹预测、分配打击单元、毁伤评估与二次打击全自动闭环。",
        allow_runtime_feedback=True,
        allow_dynamic_replan=True,
        allow_target_converge=True,
        allow_auto_engage=True,
        allow_auto_restrike=True,
    )
    put(
        "track_strike", "human_in_loop",
        display_name="人工终审打击",
        summary="追踪占位自主完成，开火、二次补打、终止打击等致命操作需人工批准。",
        allow_runtime_feedback=True,
        allow_target_converge=True,
        require_engage_approval=True,
        human_gated_actions=("engage", "restrike", "abort_strike"),
    )

    return matrix


_BEHAVIOR_MATRIX = _build_matrix()


def get_mission_decision_behavior(
    preset_type: Optional[str],
    decision_mode: Optional[str],
) -> ClusterMissionDecisionBehavior:
    preset = normalize_preset_mission_type(preset_type)
    decision = normalize_decision_mode(decision_mode)
    preset_row = _BEHAVIOR_MATRIX.get(preset, _BEHAVIOR_MATRIX["search"])
    return preset_row.get(decision, preset_row["software_closed"])


def list_mission_decision_behaviors() -> List[Dict[str, object]]:
    rows: List[Dict[str, object]] = []
    for preset_row in _BEHAVIOR_MATRIX.values():
        for behavior in preset_row.values():
            rows.append(behavior.to_dict())
    return rows


def requires_human_approval(
    preset_type: Optional[str],
    decision_mode: Optional[str],
    action: str,
) -> bool:
    behavior = get_mission_decision_behavior(preset_type, decision_mode)
    if behavior.decision_mode != "human_in_loop":
        return False
    return action in behavior.human_gated_actions


__all__ = [
    "ClusterMissionDecisionBehavior",
    "get_mission_decision_behavior",
    "list_mission_decision_behaviors",
    "requires_human_approval",
]
