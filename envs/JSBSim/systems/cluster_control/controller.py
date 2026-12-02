"""
集群控制任务控制器（骨架实现）。

当前提供：
- 任务创建与阶段流转
- 指令执行记录
- 结构化任务日志
"""

from __future__ import annotations

import math
import random
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Dict, Iterable, List, Literal, Optional
import uuid

from ..command_decision import Command, CommandDecisionSystem, CommandType, DecisionLevel
from ..formation import FormationType
from ..mission_planning import MissionObjective, MissionPlanner, MissionPriority, MissionType
from .command_gate import CommandGate
from .execution_strategy import ClusterExecutionStrategyProfile, ClusterExecutionStrategyResolver
from .mission_profiles import (
    ClusterDecisionMode,
    ClusterMissionProfile,
    ClusterPresetMissionType,
    friendly_coalition_for_preset,
    friendly_coalition_label,
    get_mission_profile,
    normalize_decision_mode,
    normalize_preset_mission_type,
)


ClusterTaskPhase = Literal["idle", "takeoff", "patrol", "detect", "engage", "rtb", "completed"]
ClusterTaskState = Literal["created", "running", "paused", "completed", "failed", "cancelled"]
ClusterExecutionMode = Literal["rule", "algorithm", "hybrid"]
ClusterCommandStatus = Literal["accepted", "executing", "completed", "failed", "cancelled"]


_ALLOWED_PHASE_TRANSITIONS: Dict[ClusterTaskPhase, List[ClusterTaskPhase]] = {
    "idle": ["takeoff"],
    "takeoff": ["patrol", "detect", "rtb"],
    "patrol": ["detect", "engage", "rtb"],
    "detect": ["patrol", "engage", "rtb"],
    "engage": ["rtb", "completed"],
    "rtb": ["completed"],
    "completed": [],
}


@dataclass
class ClusterTaskLog:
    id: str
    task_id: int
    timestamp: str
    phase: ClusterTaskPhase
    action: str
    status: ClusterCommandStatus
    message: str
    reason: Optional[str] = None
    correlation_id: Optional[str] = None


@dataclass
class DetectedTargetInfo:
    """探测目标详情，包含误差信息。"""
    target_id: str
    position: Dict[str, float] = field(default_factory=dict)
    velocity: Dict[str, float] = field(default_factory=dict)
    position_error: Dict[str, float] = field(default_factory=dict)
    fine_position_error: Dict[str, float] = field(default_factory=dict)
    velocity_error: Dict[str, float] = field(default_factory=dict)
    target_type: str = "unknown"
    confidence: float = 0.0
    recognized: bool = False
    video_feed_url: Optional[str] = None


@dataclass
class SubFormation:
    """子编队信息。"""
    sub_id: str
    formation_type: str = "wedge"
    member_ids: List[str] = field(default_factory=list)
    leader_id: Optional[str] = None


@dataclass
class ClusterTask:
    id: int
    phase: ClusterTaskPhase = "idle"
    state: ClusterTaskState = "created"
    execution_mode: ClusterExecutionMode = "hybrid"
    execution_strategy: Dict[str, Any] = field(default_factory=dict)
    time_scale: float = 1.0
    formation_type: str = "wedge"
    operational_bbox: Dict[str, float] = field(default_factory=dict)
    patrol_waypoints: List[Dict[str, float]] = field(default_factory=list)
    aircraft_configs: Dict[str, Dict[str, Any]] = field(default_factory=dict)
    force_config: Dict[str, object] = field(default_factory=dict)
    mission_id: Optional[str] = None
    target_assignments: Dict[str, str] = field(default_factory=dict)
    pending_commands: List[Dict[str, object]] = field(default_factory=list)
    detected_targets: List[str] = field(default_factory=list)
    detected_target_details: List[DetectedTargetInfo] = field(default_factory=list)
    command_scope: str = "blue_only"
    sub_formations: List[SubFormation] = field(default_factory=list)
    formations_plan: List[Dict[str, Any]] = field(default_factory=list)
    imported_coordinates: List[Dict[str, Any]] = field(default_factory=list)
    reposition_log: List[str] = field(default_factory=list)
    preset_mission_type: ClusterPresetMissionType = "search"
    decision_mode: ClusterDecisionMode = "software_closed"
    mission_profile: Dict[str, Any] = field(default_factory=dict)
    threat_zones: List[Dict[str, Any]] = field(default_factory=list)
    auto_avoid_threat_zones: bool = True
    pending_human_commands: List[Dict[str, Any]] = field(default_factory=list)
    detection_enabled: bool = True
    recognition_enabled: bool = True
    avoidance_path_algorithm: str = "weighted_astar"
    strike_tracking_algorithm: str = "lead_pursuit"
    opponent_behavior: str = "strike_game"
    created_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())


class ClusterMissionController:
    """
    集群任务控制器。

    说明：
    - 目前是独立状态管理器，不耦合具体飞控执行。
    - 后续可在 execute_* 方法中接入 mission_planning / formation / command_decision。
    """

    @staticmethod
    def _default_sub_formation_id(preset_mission_type: str, idx: int) -> str:
        friendly = friendly_coalition_for_preset(preset_mission_type)
        prefix = "red" if friendly == "red" else "blue"
        if idx < 26:
            letter = chr(ord("a") + idx)
            # Keep legacy primary blue id expected by existing runners/overlays.
            if prefix == "blue" and letter == "a":
                return "blue_main"
            return f"{prefix}_{letter}"
        return f"{prefix}_{idx + 1}"

    @staticmethod
    def _friendly_command_scope(preset_mission_type: str) -> str:
        return f"{friendly_coalition_for_preset(preset_mission_type)}_only"

    def __init__(self, max_logs_per_task: int = 2000):
        self._tasks: Dict[int, ClusterTask] = {}
        self._logs: Dict[int, List[ClusterTaskLog]] = {}
        self._next_task_id: int = 1
        self._max_logs_per_task = max_logs_per_task
        self._mission_planner = MissionPlanner()
        self._decision_system = CommandDecisionSystem()
        self._strategy_resolver = ClusterExecutionStrategyResolver()
        self._command_gate = CommandGate()

    def ensure_next_task_id(self, minimum: int) -> None:
        """Raise the allocator so new tasks never reuse persisted runtime IDs."""
        live_max = max(self._tasks.keys(), default=0)
        floor = max(int(minimum or 1), int(live_max) + 1, 1)
        if floor > self._next_task_id:
            self._next_task_id = floor

    def create_task(
        self,
        formation_type: str,
        operational_bbox: Dict[str, float],
        patrol_waypoints: List[Dict[str, float]],
        aircraft_configs: Optional[Dict[str, Dict[str, Any]]] = None,
        force_config: Optional[Dict[str, object]] = None,
        execution_mode: Optional[ClusterExecutionMode] = None,
        preset_mission_type: Optional[ClusterPresetMissionType] = None,
        decision_mode: Optional[ClusterDecisionMode] = None,
        threat_zones: Optional[List[Dict[str, Any]]] = None,
        auto_avoid_threat_zones: bool = True,
        formations_plan: Optional[List[Dict[str, Any]]] = None,
        avoidance_path_algorithm: str = "weighted_astar",
        strike_tracking_algorithm: str = "lead_pursuit",
        opponent_behavior: str = "strike_game",
    ) -> Dict[str, object]:
        task_id = self._next_task_id
        self._next_task_id += 1
        profile = get_mission_profile(preset_mission_type)
        normalized_formation_type = FormationType.normalized_name(
            formation_type or profile.default_formation
        )
        mission_id = f"cluster_task_{task_id}"
        from envs.JSBSim.system_configs.cluster_control_config import get_cluster_control_config

        cluster_config = get_cluster_control_config()
        effective_execution_mode = str(execution_mode or getattr(cluster_config, "default_execution_mode", "hybrid")).lower()
        if effective_execution_mode not in ("rule", "algorithm", "hybrid"):
            effective_execution_mode = "hybrid"
        effective_decision_mode = normalize_decision_mode(decision_mode)
        effective_preset_type = normalize_preset_mission_type(preset_mission_type)
        effective_time_scale = float(getattr(cluster_config, "default_time_scale", 1.0) or 1.0)
        if effective_time_scale <= 0:
            effective_time_scale = 1.0
        if profile.requires_threat_zones and not threat_zones:
            raise ValueError("避障任务需要至少配置一个威胁区")
        if profile.requires_patrol_waypoints and not patrol_waypoints:
            raise ValueError("当前预设任务需要至少配置一个巡逻点")
        normalized_plan = self._normalize_formations_plan(
            formations_plan,
            aircraft_configs or {},
            normalized_formation_type,
            effective_preset_type,
        )
        friendly = friendly_coalition_for_preset(effective_preset_type)
        friendly_label = friendly_coalition_label(effective_preset_type)
        task = ClusterTask(
            id=task_id,
            phase="takeoff",
            state="running",
            execution_mode=effective_execution_mode,
            decision_mode=effective_decision_mode,
            preset_mission_type=effective_preset_type,
            mission_profile=profile.to_dict(),
            time_scale=effective_time_scale,
            formation_type=normalized_formation_type,
            operational_bbox=operational_bbox,
            patrol_waypoints=patrol_waypoints,
            aircraft_configs=aircraft_configs or {},
            force_config=force_config or {},
            threat_zones=list(threat_zones or []),
            auto_avoid_threat_zones=bool(auto_avoid_threat_zones),
            mission_id=mission_id,
            command_scope=self._friendly_command_scope(effective_preset_type),
            formations_plan=normalized_plan,
            avoidance_path_algorithm=str(avoidance_path_algorithm or "weighted_astar"),
            strike_tracking_algorithm=str(strike_tracking_algorithm or "lead_pursuit"),
            opponent_behavior=str(opponent_behavior or "strike_game"),
            sub_formations=[
                SubFormation(
                    sub_id=str(group.get("formation_id") or group.get("sub_id") or self._default_sub_formation_id(effective_preset_type, idx)),
                    formation_type=str(group.get("formation_type") or normalized_formation_type),
                    member_ids=list(group.get("member_ids") or []),
                    leader_id=group.get("leader_id"),
                )
                for idx, group in enumerate(normalized_plan)
            ],
        )
        self._tasks[task_id] = task
        self._create_mission_plan(task)
        strategy = self._refresh_execution_strategy(task, cluster_config)
        correlation_id = self._new_correlation_id()
        self._append_log(
            task_id=task_id,
            phase="takeoff",
            action="takeoff",
            status="accepted",
            message=f"任务创建成功，编队数量: {len(normalized_plan)}，主队形: {normalized_formation_type}",
            correlation_id=correlation_id,
        )
        self._append_log(
            task_id=task_id,
            phase="takeoff",
            action="preset_mission",
            status="accepted",
            message=f"预设任务: {profile.display_name} ({effective_preset_type})",
            correlation_id=correlation_id,
        )
        self._append_log(
            task_id=task_id,
            phase="takeoff",
            action="execution_mode",
            status="accepted",
            message=f"算法控制模式: {effective_execution_mode}",
            correlation_id=correlation_id,
        )
        self._append_log(
            task_id=task_id,
            phase="takeoff",
            action="decision_mode",
            status="accepted",
            message=f"决策模式: {effective_decision_mode}",
            correlation_id=correlation_id,
        )
        self._append_log(
            task_id=task_id,
            phase="takeoff",
            action="execution_strategy",
            status="accepted",
            message=(
                f"策略已解析: {strategy['description']}，"
                f"推荐编队: {strategy['recommended_formation_type']}，"
                f"分配算法: {strategy['allocation_method']}"
            ),
            correlation_id=correlation_id,
        )
        self._append_log(
            task_id=task_id,
            phase="takeoff",
            action="command_scope",
            status="accepted",
            message=f"指令作用范围: 仅{friendly_label}生效（敌方保持自主行为）",
            correlation_id=correlation_id,
        )
        self._append_log(
            task_id=task_id,
            phase="patrol",
            action="mission_plan",
            status="executing",
            message=f"任务规划已创建: {mission_id}",
            correlation_id=correlation_id,
        )
        if force_config:
            blue_count = int((force_config.get("blue") or {}).get("aircraft_count", 0))
            red_count = int((force_config.get("red") or {}).get("aircraft_count", 0))
            self._append_log(
                task_id=task_id,
                phase="takeoff",
                action="force_config",
                status="accepted",
                message=f"红蓝编成已加载: 蓝方{blue_count}架 / 红方{red_count}架",
                correlation_id=correlation_id,
            )
        elif aircraft_configs:
            blue_count = sum(1 for cfg in aircraft_configs.values() if str(cfg.get("color", "")).lower() == "blue")
            red_count = sum(1 for cfg in aircraft_configs.values() if str(cfg.get("color", "")).lower() == "red")
            self._append_log(
                task_id=task_id,
                phase="takeoff",
                action="aircraft_configs",
                status="accepted",
                message=f"已加载完整飞机配置: 蓝方{blue_count}架 / 红方{red_count}架",
                correlation_id=correlation_id,
            )
        self._transition_phase(task, "patrol")
        self._append_log(
            task_id=task_id,
            phase=task.phase,
            action="patrol",
            status="executing",
            message="编队进入巡逻阶段，沿任务航线飞行",
            correlation_id=correlation_id,
        )
        return self._ok(task_id, task.phase, correlation_id, "task accepted")

    def _get_task_profile(self, task: ClusterTask) -> ClusterMissionProfile:
        return get_mission_profile(task.preset_mission_type)

    def _transition_phase(self, task: ClusterTask, next_phase: ClusterTaskPhase) -> None:
        profile = self._get_task_profile(task)
        if next_phase == task.phase:
            return
        if not profile.can_transition(task.phase, next_phase):
            raise ValueError(
                f"预设任务「{profile.display_name}」不允许阶段流转: {task.phase} -> {next_phase}"
            )
        task.phase = next_phase

    def _set_state_completed(self, task: ClusterTask) -> None:
        task.state = "completed"

    def _set_state_running(self, task: ClusterTask) -> None:
        if task.state not in ("completed", "cancelled", "failed"):
            task.state = "running"

    def _set_state_paused(self, task: ClusterTask) -> None:
        if task.state not in ("completed", "cancelled", "failed"):
            task.state = "paused"

    def pause_task(self, task_id: int) -> Dict[str, object]:
        task = self._require_task(task_id)
        self._set_state_paused(task)
        correlation_id = self._new_correlation_id()
        self._append_log(
            task_id=task_id,
            phase=task.phase,
            action="pause",
            status="executing",
            message="任务已暂停",
            correlation_id=correlation_id,
        )
        return self._ok(task_id, task.phase, correlation_id, "task paused")

    def resume_task(self, task_id: int) -> Dict[str, object]:
        task = self._require_task(task_id)
        self._set_state_running(task)
        correlation_id = self._new_correlation_id()
        self._append_log(
            task_id=task_id,
            phase=task.phase,
            action="resume",
            status="executing",
            message="任务已继续",
            correlation_id=correlation_id,
        )
        return self._ok(task_id, task.phase, correlation_id, "task resumed")

    def stop_task(self, task_id: int) -> Dict[str, object]:
        task = self._require_task(task_id)
        correlation_id = self._new_correlation_id()
        if task.state in ("completed", "cancelled", "failed"):
            return self._ok(task_id, task.phase, correlation_id, "task already ended")
        task.state = "cancelled"
        self._append_log(
            task_id=task_id,
            phase=task.phase,
            action="stop_control",
            status="cancelled",
            message="集群控制已结束",
            correlation_id=correlation_id,
        )
        return self._ok(task_id, task.phase, correlation_id, "cluster control stopped")

    def set_time_scale(self, task_id: int, time_scale: float) -> Dict[str, object]:
        task = self._require_task(task_id)
        if time_scale <= 0:
            raise ValueError("time_scale must be positive")
        task.time_scale = min(8.0, max(0.25, float(time_scale)))
        correlation_id = self._new_correlation_id()
        self._append_log(
            task_id=task_id,
            phase=task.phase,
            action="time_scale",
            status="accepted",
            message=f"任务倍速已设置为 {task.time_scale:.2f}x",
            correlation_id=correlation_id,
        )
        return self._ok(task_id, task.phase, correlation_id, "time scale updated")

    def _refresh_execution_strategy(
        self,
        task: ClusterTask,
        cluster_config: Any,
        context: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        if cluster_config is None:
            from envs.JSBSim.system_configs.cluster_control_config import get_cluster_control_config

            cluster_config = get_cluster_control_config()
        mission = self._mission_planner.get_mission(task.mission_id) if task.mission_id else self._mission_planner.get_active_mission()
        profile: ClusterExecutionStrategyProfile = self._strategy_resolver.resolve(
            execution_mode=task.execution_mode,
            current_phase=task.phase,
            current_formation_type=task.formation_type,
            preset_type=task.preset_mission_type,
            decision_mode=task.decision_mode,
            mission_planner=self._mission_planner,
            mission=mission,
            cluster_config=cluster_config,
            context=context,
        )
        task.execution_strategy = profile.to_dict()
        return task.execution_strategy

    def change_formation(self, task_id: int, formation_type: str, formation_id: Optional[str] = None) -> Dict[str, object]:
        task = self._require_task(task_id)
        normalized = FormationType.normalized_name(formation_type)
        if formation_id:
            updated = False
            for group in task.formations_plan:
                gid = str(group.get("formation_id") or group.get("sub_id") or "")
                if gid == formation_id:
                    group["formation_type"] = normalized
                    updated = True
            for sub in task.sub_formations:
                if sub.sub_id == formation_id:
                    sub.formation_type = normalized
                    updated = True
            if not updated:
                return self._fail(task_id, task.phase, self._new_correlation_id(), f"formation {formation_id} not found")
            task.formation_type = normalized
        else:
            task.formation_type = normalized
            for group in task.formations_plan:
                group["formation_type"] = normalized
            for sub in task.sub_formations:
                sub.formation_type = normalized
        self._set_state_running(task)
        self._transition_phase(task, "patrol")
        self._refresh_execution_strategy(task, None)
        correlation_id = self._new_correlation_id()
        self._append_log(
            task_id=task_id,
            phase=task.phase,
            action="formation_change",
            status="executing",
            message=f"编队已切换为 {normalized}" + (f"，目标编队: {formation_id}" if formation_id else ""),
            correlation_id=correlation_id,
        )
        return self._ok(task_id, task.phase, correlation_id, "formation updated")

    def detect(self, task_id: int) -> Dict[str, object]:
        task = self._require_task(task_id)
        profile = self._get_task_profile(task)
        correlation_id = self._new_correlation_id()
        if task.preset_mission_type == "cluster_avoidance":
            self._append_log(
                task_id=task_id,
                phase=task.phase,
                action="detect",
                status="failed",
                message=f"当前预设任务「{profile.display_name}」不支持探测阶段",
                reason="DETECT_NOT_ALLOWED",
                correlation_id=correlation_id,
            )
            return self._fail(task_id, task.phase, correlation_id, "detect not allowed for preset mission")
        self._set_state_running(task)
        self._transition_phase(task, "detect")
        self._refresh_execution_strategy(task, None)
        correlation_id = self._new_correlation_id()
        if len(task.patrol_waypoints) == 0:
            reason = "NO_PATROL_WAYPOINTS"
            self._append_log(
                task_id=task_id,
                phase=task.phase,
                action="detect",
                status="failed",
                message="探测失败：未配置巡逻点，无法建立搜索航线",
                reason=reason,
                correlation_id=correlation_id,
            )
            return self._fail(task_id, task.phase, correlation_id, "detect failed: no patrol waypoints")

        planning_result = self._run_detect_planning(task)
        self._append_log(
            task_id=task_id,
            phase=task.phase,
            action="detect",
            status="executing",
            message=f"{planning_result}（仅我方蓝方执行探测，探测数据来自 JSBSim 传感器系统）",
            correlation_id=correlation_id,
        )
        return self._ok(task_id, task.phase, correlation_id, "detect executing")

    def engage(self, task_id: int, command: str = "strike") -> Dict[str, object]:
        task = self._require_task(task_id)
        profile = self._get_task_profile(task)
        correlation_id = self._new_correlation_id()
        if not profile.allow_engage:
            self._append_log(
                task_id=task_id,
                phase=task.phase,
                action="engage",
                status="failed",
                message=f"当前预设任务「{profile.display_name}」不允许交战",
                reason="ENGAGE_NOT_ALLOWED",
                correlation_id=correlation_id,
            )
            return self._fail(task_id, task.phase, correlation_id, "engage not allowed for preset mission")
        self._set_state_running(task)
        self._transition_phase(task, "engage")
        self._refresh_execution_strategy(task, None)
        if len(task.detected_targets) == 0:
            reason = "NO_DETECTED_TARGETS"
            self._append_log(
                task_id=task_id,
                phase=task.phase,
                action="engage",
                status="failed",
                message="交战失败：尚未发现可用目标",
                reason=reason,
                correlation_id=correlation_id,
            )
            return self._fail(task_id, task.phase, correlation_id, "engage failed: no detected targets")
        gate_result = self._command_gate.submit(
            task_id=task_id,
            action="engage",
            payload={"command": command},
            decision_mode=task.decision_mode,
            preset_type=task.preset_mission_type,
        )
        if gate_result.pending is not None:
            pending_dict = gate_result.pending.to_dict()
            task.pending_human_commands.append(pending_dict)
            self._append_log(
                task_id=task_id,
                phase=task.phase,
                action="engage",
                status="accepted",
                message=f"交战指令待人工确认: {command}",
                correlation_id=correlation_id,
            )
            response = self._ok(task_id, task.phase, correlation_id, "engage pending approval")
            response["pending_command_id"] = gate_result.pending.command_id
            return response
        self._append_log(
            task_id=task_id,
            phase=task.phase,
            action="engage",
            status="accepted",
            message=f"交战动作已受理: {command}（仅我方蓝方，弹药状态由 JSBSim 管理）",
            correlation_id=correlation_id,
        )
        engage_result = self._run_engage_decision(task, command=command)
        self._append_log(
            task_id=task_id,
            phase=task.phase,
            action="engage",
            status="executing",
            message=engage_result,
            correlation_id=correlation_id,
        )
        self._append_log(
            task_id=task_id,
            phase=task.phase,
            action="engage",
            status="completed",
            message=f"交战动作执行完成: {command}（仅我方蓝方）",
            correlation_id=correlation_id,
        )
        return self._ok(task_id, task.phase, correlation_id, "engage executing")

    def rtb(self, task_id: int) -> Dict[str, object]:
        task = self._require_task(task_id)
        self._set_state_running(task)
        self._transition_phase(task, "rtb")
        self._refresh_execution_strategy(task, None)
        correlation_id = self._new_correlation_id()
        self._close_mission(task)
        self._append_log(
            task_id=task_id,
            phase=task.phase,
            action="rtb",
            status="executing",
            message="返航指令已执行（仅我方蓝方），敌方继续自主飞行",
            correlation_id=correlation_id,
        )
        self._transition_phase(task, "completed")
        self._set_state_completed(task)
        self._append_log(
            task_id=task_id,
            phase=task.phase,
            action="mission_complete",
            status="completed",
            message="任务完成",
            correlation_id=correlation_id,
        )
        return self._ok(task_id, task.phase, correlation_id, "rtb completed")

    def request_rtb(self, task_id: int) -> Dict[str, object]:
        """Issue RTB for SessionRunner search — sim completes after physical return."""
        task = self._require_task(task_id)
        if task.phase == "completed":
            correlation_id = self._new_correlation_id()
            return self._ok(task_id, task.phase, correlation_id, "task already completed")
        self._set_state_running(task)
        if task.phase != "rtb":
            self._transition_phase(task, "rtb")
        correlation_id = self._new_correlation_id()
        self._append_log(
            task_id=task_id,
            phase=task.phase,
            action="rtb",
            status="executing",
            message="返航指令已下发（红方返航，仿真继续推进）",
            correlation_id=correlation_id,
        )
        return self._ok(task_id, task.phase, correlation_id, "rtb requested")

    def get_task(self, task_id: int) -> ClusterTask:
        return self._require_task(task_id)

    def get_logs(self, task_id: int, limit: int = 200) -> List[ClusterTaskLog]:
        self._require_task(task_id)
        logs = self._logs.get(task_id, [])
        if limit <= 0:
            return list(logs)
        return list(logs[-limit:])

    @staticmethod
    def _normalize_formations_plan(
        formations_plan: Optional[List[Dict[str, Any]]],
        aircraft_configs: Dict[str, Dict[str, Any]],
        default_formation_type: str,
        preset_mission_type: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        friendly = friendly_coalition_for_preset(preset_mission_type)
        friendly_label = friendly_coalition_label(preset_mission_type)
        id_prefix = "red" if friendly == "red" else "blue"
        default_group_id = f"{id_prefix}_main" if id_prefix == "blue" else "red_a"
        friendly_uids = [
            uid for uid, cfg in aircraft_configs.items()
            if str(cfg.get("color", "")).lower() == friendly
        ]
        if formations_plan:
            normalized: List[Dict[str, Any]] = []
            assigned: set = set()
            for idx, group in enumerate(formations_plan):
                member_ids = [str(uid) for uid in (group.get("member_ids") or []) if str(uid) in aircraft_configs]
                for uid in member_ids:
                    if uid in assigned:
                        raise ValueError(f"飞机 {uid} 被重复分配到多个编队")
                    assigned.add(uid)
                if not member_ids:
                    continue
                leader_id = group.get("leader_id")
                if leader_id not in member_ids:
                    leader_id = next(
                        (
                            uid for uid in member_ids
                            if str(aircraft_configs.get(uid, {}).get("formation_role", "")).lower() == "leader"
                        ),
                        member_ids[0],
                    )
                leader_id = str(leader_id)
                ordered_member_ids = [leader_id] + [uid for uid in member_ids if uid != leader_id]
                fid = str(
                    group.get("formation_id")
                    or group.get("sub_id")
                    or self._default_sub_formation_id(preset_mission_type, idx)
                )
                normalized.append({
                    "formation_id": fid,
                    "sub_id": fid,
                    "formation_type": FormationType.normalized_name(str(group.get("formation_type") or default_formation_type)),
                    "member_ids": ordered_member_ids,
                    "leader_id": leader_id,
                    "spacing_m": float(group.get("spacing_m") or 50.0),
                })
            if friendly_uids and assigned != set(friendly_uids):
                missing = set(friendly_uids) - assigned
                extra = assigned - set(friendly_uids)
                if missing or extra:
                    raise ValueError(f"编队成员必须覆盖全部{friendly_label}飞机且无重复")
            return normalized

        groups: Dict[str, List[str]] = {}
        for uid in friendly_uids:
            fid = str(aircraft_configs.get(uid, {}).get("formation_id") or default_group_id)
            groups.setdefault(fid, []).append(uid)
        plan: List[Dict[str, Any]] = []
        for idx, (fid, member_ids) in enumerate(groups.items()):
            leader_id = next(
                (
                    uid for uid in member_ids
                    if str(aircraft_configs.get(uid, {}).get("formation_role", "")).lower() == "leader"
                ),
                member_ids[0],
            )
            leader_id = str(leader_id)
            ordered_member_ids = [leader_id] + [uid for uid in member_ids if uid != leader_id]
            plan.append({
                "formation_id": fid,
                "sub_id": fid,
                "formation_type": default_formation_type,
                "member_ids": ordered_member_ids,
                "leader_id": leader_id,
                "spacing_m": 50.0,
            })
        return plan

    def _require_task(self, task_id: int) -> ClusterTask:
        if task_id not in self._tasks:
            raise KeyError(f"cluster task not found: {task_id}")
        return self._tasks[task_id]

    @staticmethod
    def _new_correlation_id() -> str:
        return uuid.uuid4().hex

    def approve_command(self, task_id: int, command_id: str, operator: str = "operator") -> Dict[str, object]:
        task = self._require_task(task_id)
        correlation_id = self._new_correlation_id()
        approved = self._command_gate.approve(task_id, command_id, operator=operator)
        if approved is None:
            return self._fail(task_id, task.phase, correlation_id, "command not found or already resolved")
        for item in task.pending_human_commands:
            if item.get("command_id") == command_id:
                item.update(approved.to_dict())
        self._append_log(
            task_id=task_id,
            phase=task.phase,
            action=approved.action,
            status="executing",
            message=f"人工已批准指令: {approved.action}",
            correlation_id=correlation_id,
        )
        if approved.action == "engage":
            command = str(approved.payload.get("command", "strike"))
            self._run_engage_decision(task, command=command)
        response = self._ok(task_id, task.phase, correlation_id, "command approved")
        response["pending_command_id"] = command_id
        return response

    def reject_command(self, task_id: int, command_id: str, reason: str = "", operator: str = "operator") -> Dict[str, object]:
        task = self._require_task(task_id)
        correlation_id = self._new_correlation_id()
        rejected = self._command_gate.reject(task_id, command_id, reason=reason, operator=operator)
        if rejected is None:
            return self._fail(task_id, task.phase, correlation_id, "command not found or already resolved")
        for item in task.pending_human_commands:
            if item.get("command_id") == command_id:
                item.update(rejected.to_dict())
        self._append_log(
            task_id=task_id,
            phase=task.phase,
            action=rejected.action,
            status="cancelled",
            message=f"人工已拒绝指令: {rejected.action}",
            reason=reason or None,
            correlation_id=correlation_id,
        )
        return self._ok(task_id, task.phase, correlation_id, "command rejected")

    def list_pending_commands(self, task_id: int) -> List[Dict[str, Any]]:
        self._require_task(task_id)
        return [cmd.to_dict() for cmd in self._command_gate.list_pending(task_id)]

    def is_engage_approved(self, task_id: int) -> bool:
        return self._command_gate.has_approved_action(task_id, "engage")

    def _ok(self, task_id: int, phase: ClusterTaskPhase, correlation_id: str, message: str) -> Dict[str, object]:
        task = self._require_task(task_id)
        return {
            "accepted": True,
            "task_id": task_id,
            "task_phase": phase,
            "task_state": task.state,
            "preset_mission_type": task.preset_mission_type,
            "execution_mode": task.execution_mode,
            "decision_mode": task.decision_mode,
            "execution_strategy": task.execution_strategy,
            "time_scale": task.time_scale,
            "correlation_id": correlation_id,
            "message": message,
        }

    def _fail(self, task_id: int, phase: ClusterTaskPhase, correlation_id: str, message: str) -> Dict[str, object]:
        task = self._require_task(task_id)
        if task.state not in ("completed", "cancelled"):
            task.state = "failed"
        return {
            "accepted": False,
            "task_id": task_id,
            "task_phase": phase,
            "task_state": "failed",
            "preset_mission_type": task.preset_mission_type,
            "execution_mode": task.execution_mode,
            "decision_mode": task.decision_mode,
            "execution_strategy": task.execution_strategy,
            "time_scale": task.time_scale,
            "correlation_id": correlation_id,
            "message": message,
        }

    def _append_log(
        self,
        task_id: int,
        phase: ClusterTaskPhase,
        action: str,
        status: ClusterCommandStatus,
        message: str,
        reason: Optional[str] = None,
        correlation_id: Optional[str] = None,
    ) -> None:
        log = ClusterTaskLog(
            id=uuid.uuid4().hex,
            task_id=task_id,
            timestamp=datetime.now(timezone.utc).isoformat(),
            phase=phase,
            action=action,
            status=status,
            message=message,
            reason=reason,
            correlation_id=correlation_id,
        )
        logs = self._logs.setdefault(task_id, [])
        logs.append(log)
        if len(logs) > self._max_logs_per_task:
            del logs[: len(logs) - self._max_logs_per_task]

    def _create_mission_plan(self, task: ClusterTask) -> None:
        mission_id = task.mission_id or f"cluster_task_{task.id}"
        profile = self._get_task_profile(task)
        objective_descriptions = {
            "search": "按照巡逻点执行区域搜索与目标识别",
            "cluster_avoidance": "编队协同穿越威胁区并到达终点",
            "track_strike": "搜索跟踪目标并实施打击",
        }
        objective = MissionObjective(
            objective_id=f"{mission_id}_main",
            description=objective_descriptions.get(task.preset_mission_type, "集群任务执行"),
            target_ids=[],
            completion_criteria=dict(profile.completion_criteria or {"arrival_radius": 3000.0}),
        )
        self._mission_planner.create_mission(
            mission_id=mission_id,
            mission_type=profile.mission_type,
            objectives=[objective],
            priority=MissionPriority.HIGH,
        )
        self._mission_planner.set_active_mission(mission_id)

    def _run_detect_planning(self, task: ClusterTask) -> str:
        if task.mission_id:
            self._mission_planner.set_active_mission(task.mission_id)
        context = {
            "threat_level": 2,
            "fuel_norm": 0.8,
            "missiles_remaining": 4,
        }
        self._mission_planner.update(dt=1.0, context=context, all_aircraft=None)
        status = self._mission_planner.get_mission_status(task.mission_id)
        phase = str(status.get("current_phase", "SEARCH")).lower()
        return f"开始执行区域探测识别，任务规划阶段: {phase}"

    def _run_engage_decision(self, task: ClusterTask, command: str) -> str:
        # 当前阶段先在控制器内形成“立即可执行”的战术命令，
        # 后续接入真实长机/僚机对象后由决策系统 decide() 直接驱动。
        cmd_type = CommandType.ATTACK if command in ("strike", "track", "encircle") else CommandType.PATROL
        cmd = Command(
            cmd_type=cmd_type,
            payload={"command": command, "task_id": task.id},
            priority=9,
            level=DecisionLevel.TACTICAL,
            timestamp=datetime.now(timezone.utc).timestamp(),
            requires_ack=True,
        )
        task.pending_commands.append(cmd.to_dict())
        task.target_assignments = {"formation": command}
        return f"交战动作已下发: {command}，战术指令队列长度: {len(task.pending_commands)}"

    def _sync_sub_formations_from_plan(self, task: ClusterTask) -> None:
        task.sub_formations = [
            SubFormation(
                sub_id=str(group.get("formation_id") or group.get("sub_id") or self._default_sub_formation_id(task.preset_mission_type, idx)),
                formation_type=str(group.get("formation_type") or task.formation_type),
                member_ids=list(group.get("member_ids") or []),
                leader_id=group.get("leader_id"),
            )
            for idx, group in enumerate(task.formations_plan)
        ]

    @staticmethod
    def _pick_leader_id(member_ids: List[str], preferred: Optional[str] = None) -> str:
        if preferred and preferred in member_ids:
            return preferred
        if not member_ids:
            raise ValueError("编队无成员")
        return member_ids[0]

    def _assert_friendly_formation_members(self, task: ClusterTask, member_ids: Iterable[str]) -> None:
        """拆分/组合仅允许操作友方飞机。"""
        friendly = friendly_coalition_for_preset(task.preset_mission_type)
        label = friendly_coalition_label(task.preset_mission_type)
        for uid in member_ids:
            cfg = task.aircraft_configs.get(str(uid), {})
            if str(cfg.get("color", "")).lower() != friendly:
                raise ValueError(f"仅可对{label}编队进行拆分/组合")

    def _apply_formations_plan(self, task: ClusterTask, plan: List[Dict[str, Any]]) -> None:
        friendly = friendly_coalition_for_preset(task.preset_mission_type)
        friendly_label = friendly_coalition_label(task.preset_mission_type)
        friendly_uids = [
            uid for uid, cfg in task.aircraft_configs.items()
            if str(cfg.get("color", "")).lower() == friendly
        ]
        normalized = self._normalize_formations_plan(
            plan,
            task.aircraft_configs,
            task.formation_type,
            task.preset_mission_type,
        )
        for group in normalized:
            if len(group.get("member_ids") or []) < 1:
                raise ValueError("每个编队至少需要1架飞机")
        if friendly_uids and {uid for g in normalized for uid in g.get("member_ids", [])} != set(friendly_uids):
            raise ValueError(f"编队成员必须覆盖全部{friendly_label}飞机且无重复")
        task.formations_plan = normalized
        self._sync_sub_formations_from_plan(task)

    def extract_formation(self, task_id: int, payload: Dict[str, Any]) -> Dict[str, object]:
        """从指定编队拆出若干飞机，组成新编队（支持单机编队）。"""
        task = self._require_task(task_id)
        correlation_id = self._new_correlation_id()
        source_id = str(payload.get("source_formation_id") or "")
        extract_ids = [str(uid) for uid in (payload.get("extract_member_ids") or [])]
        new_fid = str(payload.get("new_formation_id") or "")
        new_type = FormationType.normalized_name(str(payload.get("new_formation_type") or task.formation_type))
        new_leader = str(payload.get("new_leader_id") or "")
        spacing_m = float(payload.get("spacing_m") or 50.0)

        if len(extract_ids) < 1:
            raise ValueError("至少拆出1架飞机")
        if len(set(extract_ids)) != len(extract_ids):
            raise ValueError("拆出飞机不能重复")

        current = list(task.formations_plan)
        source_idx = next((i for i, g in enumerate(current) if str(g.get("formation_id") or g.get("sub_id")) == source_id), None)
        if source_idx is None:
            raise ValueError(f"源编队 {source_id} 不存在")

        source = dict(current[source_idx])
        source_members = [str(uid) for uid in (source.get("member_ids") or [])]
        self._assert_friendly_formation_members(task, source_members)
        extract_set = set(extract_ids)
        if not extract_set.issubset(set(source_members)):
            raise ValueError("拆出飞机必须全部来自源编队")
        if len(source_members) < 2:
            raise ValueError("源编队至少2架飞机才可拆分")

        remaining = [uid for uid in source_members if uid not in extract_set]
        if len(remaining) < 1:
            raise ValueError("源编队至少保留1架飞机")
        if new_leader not in extract_set:
            raise ValueError("新编队长机必须在拆出成员中")
        if any(str(g.get("formation_id") or g.get("sub_id")) == new_fid for g in current):
            raise ValueError(f"编队ID {new_fid} 已存在")

        source_leader = self._pick_leader_id(
            remaining,
            source.get("leader_id") if source.get("leader_id") not in extract_set else None,
        )
        updated_source = {
            **source,
            "member_ids": remaining,
            "leader_id": source_leader,
        }
        new_group = {
            "formation_id": new_fid,
            "sub_id": new_fid,
            "formation_type": new_type,
            "member_ids": extract_ids,
            "leader_id": new_leader,
            "spacing_m": spacing_m,
        }
        next_plan = [dict(g) for g in current]
        next_plan[source_idx] = updated_source
        next_plan.append(new_group)
        self._apply_formations_plan(task, next_plan)

        self._append_log(
            task_id=task_id,
            phase=task.phase,
            action="split",
            status="completed",
            message=f"从 {source_id} 拆出 {len(extract_ids)} 架组成 {new_fid}（{new_type}）",
            correlation_id=correlation_id,
        )
        return self._ok(task_id, task.phase, correlation_id, "formation extract completed")

    def merge_formations(self, task_id: int, payload: Dict[str, Any]) -> Dict[str, object]:
        """合并选中的多个编队为一个新编队（须指定长机与队形）。"""
        task = self._require_task(task_id)
        correlation_id = self._new_correlation_id()
        merge_ids = {str(fid) for fid in (payload.get("formation_ids") or [])}
        formation_type = FormationType.normalized_name(str(payload.get("formation_type") or task.formation_type))
        leader_id = str(payload.get("leader_id") or "")
        friendly = friendly_coalition_for_preset(task.preset_mission_type)
        default_merged_id = f"{'red' if friendly == 'red' else 'blue'}_merged"
        new_fid = str(payload.get("new_formation_id") or default_merged_id)
        spacing_m = float(payload.get("spacing_m") or 50.0)

        if len(merge_ids) < 2:
            raise ValueError("至少选择2个编队进行合并")

        current = list(task.formations_plan)
        if not current:
            raise ValueError("当前无编队计划")

        merged_members: List[str] = []
        kept: List[Dict[str, Any]] = []
        merged_types: List[str] = []
        for group in current:
            fid = str(group.get("formation_id") or group.get("sub_id") or "")
            if fid in merge_ids:
                for uid in group.get("member_ids") or []:
                    uid_str = str(uid)
                    if uid_str not in merged_members:
                        merged_members.append(uid_str)
                merged_types.append(str(group.get("formation_type") or task.formation_type))
            else:
                kept.append(dict(group))

        if len(merged_members) < 1:
            raise ValueError("合并后编队至少1架飞机")
        self._assert_friendly_formation_members(task, merged_members)
        if leader_id not in merged_members:
            raise ValueError("合并编队长机必须在合并成员中")
        if any(str(g.get("formation_id") or g.get("sub_id")) == new_fid for g in kept):
            raise ValueError(f"编队ID {new_fid} 已存在")

        found_merge = len(merged_types)
        if found_merge < 2:
            raise ValueError("至少选择2个有效编队进行合并")

        merged_group = {
            "formation_id": new_fid,
            "sub_id": new_fid,
            "formation_type": formation_type,
            "member_ids": merged_members,
            "leader_id": leader_id,
            "spacing_m": spacing_m,
        }
        next_plan = kept + [merged_group]
        self._apply_formations_plan(task, next_plan)
        task.formation_type = formation_type

        self._append_log(
            task_id=task_id,
            phase=task.phase,
            action="combine",
            status="completed",
            message=f"已将 {found_merge} 个编队合并为 {new_fid}（{formation_type}，{len(merged_members)}架）",
            correlation_id=correlation_id,
        )
        return self._ok(task_id, task.phase, correlation_id, "formation merge completed")

    def split_formation(self, task_id: int, group_plan: List[Dict[str, Any]]) -> Dict[str, object]:
        """拆分编队为多个子编队。

        group_plan: [{"sub_id": "A", "member_ids": ["1","2"], "formation_type": "wedge"}, ...]
        """
        task = self._require_task(task_id)
        correlation_id = self._new_correlation_id()
        if len(group_plan) < 2:
            self._append_log(
                task_id=task_id, phase=task.phase, action="split",
                status="failed", message="拆分失败：至少需要2个子编队",
                correlation_id=correlation_id,
            )
            return self._fail(task_id, task.phase, correlation_id, "split failed: need >= 2 groups")
        sub_formations: List[SubFormation] = []
        for group in group_plan:
            sub = SubFormation(
                sub_id=group.get("sub_id", uuid.uuid4().hex[:6]),
                formation_type=FormationType.normalized_name(str(group.get("formation_type", task.formation_type))),
                member_ids=group.get("member_ids", []),
                leader_id=group.get("leader_id") or (group["member_ids"][0] if group.get("member_ids") else None),
            )
            sub_formations.append(sub)
        self._apply_formations_plan(task, [
            {
                "formation_id": sub.sub_id,
                "sub_id": sub.sub_id,
                "formation_type": sub.formation_type,
                "member_ids": list(sub.member_ids),
                "leader_id": sub.leader_id,
            }
            for sub in sub_formations
        ])
        sub_formations = task.sub_formations
        summary = "; ".join(
            f"子队{s.sub_id}({s.formation_type},{len(s.member_ids)}架)"
            for s in sub_formations
        )
        self._append_log(
            task_id=task_id, phase=task.phase, action="split",
            status="completed",
            message=f"编队已拆分为{len(sub_formations)}个子编队: {summary}",
            correlation_id=correlation_id,
        )
        return self._ok(task_id, task.phase, correlation_id, "formation split completed")

    def combine_formations_legacy(self, task_id: int, formation_type: Optional[str] = None) -> Dict[str, object]:
        """合并所有子编队为单一编队（兼容旧接口）。"""
        task = self._require_task(task_id)
        merge_ids = [
            str(g.get("formation_id") or g.get("sub_id") or "")
            for g in task.formations_plan
            if g.get("member_ids")
        ]
        if len(merge_ids) < 2:
            raise ValueError("至少2个编队才能合并")
        member_ids: List[str] = []
        for group in task.formations_plan:
            for uid in group.get("member_ids") or []:
                uid_str = str(uid)
                if uid_str not in member_ids:
                    member_ids.append(uid_str)
        leader_id = member_ids[0] if member_ids else None
        for group in task.formations_plan:
            lid = group.get("leader_id")
            if lid in member_ids:
                leader_id = lid
                break
        friendly = friendly_coalition_for_preset(task.preset_mission_type)
        default_merged_id = "red_a" if friendly == "red" else "blue_main"
        return self.merge_formations(task_id, {
            "formation_ids": merge_ids,
            "formation_type": FormationType.normalized_name(formation_type or task.formation_type),
            "leader_id": leader_id,
            "new_formation_id": default_merged_id,
        })

    def import_coordinates(
        self, task_id: int, coordinates: List[Dict[str, Any]],
    ) -> Dict[str, object]:
        """导入多机型坐标数据。

        coordinates: [{"id": "uav_1", "model": "fighter", "lat": ..., "lon": ..., "alt": ...}, ...]
        """
        task = self._require_task(task_id)
        correlation_id = self._new_correlation_id()
        if not coordinates:
            self._append_log(
                task_id=task_id, phase=task.phase, action="import_coordinates",
                status="failed", message="导入失败：坐标数据为空",
                correlation_id=correlation_id,
            )
            return self._fail(task_id, task.phase, correlation_id, "import failed: empty coordinates")
        models = set()
        for coord in coordinates:
            models.add(coord.get("model", "unknown"))
        task.imported_coordinates = coordinates
        self._append_log(
            task_id=task_id, phase=task.phase, action="import_coordinates",
            status="completed",
            message=f"已导入{len(coordinates)}架无人机坐标，涉及机型: {', '.join(sorted(models))}",
            correlation_id=correlation_id,
        )
        return self._ok(task_id, task.phase, correlation_id, f"imported {len(coordinates)} coordinates")

    def auto_reposition(self, task_id: int) -> Dict[str, object]:
        """自动补位：当编队成员损失时，自动调整队形填补空位。"""
        task = self._require_task(task_id)
        correlation_id = self._new_correlation_id()
        repositioned = []
        friendly = friendly_coalition_for_preset(task.preset_mission_type)
        friendly_label = friendly_coalition_label(task.preset_mission_type)
        if isinstance(task.aircraft_configs, dict) and task.aircraft_configs:
            friendly_uids = [
                uid for uid, cfg in task.aircraft_configs.items()
                if str(cfg.get("color", "")).lower() == friendly
            ]
            total_count = len(friendly_uids)
        else:
            side_config = task.force_config.get(friendly, {}) if isinstance(task.force_config, dict) else {}
            total_count = int(side_config.get("aircraft_count", 0)) if isinstance(side_config, dict) else 0
        if total_count == 0:
            self._append_log(
                task_id=task_id, phase=task.phase, action="auto_reposition",
                status="failed", message=f"自动补位失败：无{friendly_label}飞机配置",
                correlation_id=correlation_id,
            )
            return self._fail(task_id, task.phase, correlation_id, "reposition failed")
        prefix = "A" if friendly == "red" else "B"
        for i in range(total_count):
            member_id = f"{prefix}{str(i + 1).zfill(4)}"
            repositioned.append(member_id)
        task.reposition_log.append(f"{datetime.now(timezone.utc).isoformat()}: 补位{len(repositioned)}架")
        self._append_log(
            task_id=task_id, phase=task.phase, action="auto_reposition",
            status="completed",
            message=f"自动补位完成，已调整{len(repositioned)}架飞机队形位置",
            correlation_id=correlation_id,
        )
        return self._ok(task_id, task.phase, correlation_id, "auto reposition completed")

    def inject_comm_loss(self, task_id: int, agent_uid: Optional[str] = None) -> Dict[str, object]:
        """注入单机通信中断：该机返航，其余机自动补位。"""
        task = self._require_task(task_id)
        correlation_id = self._new_correlation_id()
        target = str(agent_uid or "").strip() or "leader"
        self._append_log(
            task_id=task_id,
            phase=task.phase,
            action="inject_comm_loss",
            status="executing",
            message=f"注入通信中断：目标 {target}，触发单机返航与编队补位",
            correlation_id=correlation_id,
        )
        return self._ok(
            task_id,
            task.phase,
            correlation_id,
            f"comm loss injected for {target}",
        )

    def set_detection_enabled(self, task_id: int, enabled: bool) -> Dict[str, object]:
        """切换探测开关。"""
        task = self._require_task(task_id)
        correlation_id = self._new_correlation_id()
        task.detection_enabled = bool(enabled)
        state_label = "开启" if task.detection_enabled else "关闭"
        self._append_log(
            task_id=task_id,
            phase=task.phase,
            action="detection_toggle",
            status="completed",
            message=f"探测已{state_label}（作用距离≥10km，同步容量≥10目标）",
            correlation_id=correlation_id,
        )
        return self._ok(task_id, task.phase, correlation_id, f"detection {state_label}")

    def set_recognition_enabled(self, task_id: int, enabled: bool) -> Dict[str, object]:
        """切换识别开关。"""
        task = self._require_task(task_id)
        correlation_id = self._new_correlation_id()
        task.recognition_enabled = bool(enabled)
        state_label = "开启" if task.recognition_enabled else "关闭"
        self._append_log(
            task_id=task_id,
            phase=task.phase,
            action="recognition_toggle",
            status="completed",
            message=f"目标识别已{state_label}（匹配目标后弹出视频回传窗口）",
            correlation_id=correlation_id,
        )
        return self._ok(task_id, task.phase, correlation_id, f"recognition {state_label}")

    def get_detection_info(self, task_id: int) -> Dict[str, Any]:
        """获取探测信息：范围、容量、目标误差（数据来自 JSBSim）。"""
        task = self._require_task(task_id)
        targets = []
        for t in task.detected_target_details:
            targets.append({
                "target_id": t.target_id,
                "position": t.position,
                "velocity": t.velocity,
                "position_error": t.position_error,
                "fine_position_error": t.fine_position_error,
                "velocity_error": t.velocity_error,
                "target_type": t.target_type,
                "confidence": t.confidence,
                "recognized": t.recognized,
            })
        return {
            "task_id": task_id,
            "detection_enabled": task.detection_enabled,
            "recognition_enabled": task.recognition_enabled,
            "detection_range_m": 10000.0,
            "detection_range_km": 10.0,
            "detection_capacity": 10,
            "position_error_spec": {"min": -1.0, "max": 1.0, "unit": "m"},
            "fine_position_error_spec": {"min": -0.5, "max": 0.5, "unit": "m"},
            "velocity_error_spec": {"min": -0.5, "max": 0.5, "unit": "m/s"},
            "detected_count": len(targets),
            "targets": targets,
        }

    def update_detection_info(self, task_id: int, info: Dict[str, Any]) -> None:
        """Update detection info from JSBSim runner."""
        task = self._require_task(task_id)
        if "detection_enabled" in info:
            task.detection_enabled = bool(info.get("detection_enabled"))
        if "recognition_enabled" in info:
            task.recognition_enabled = bool(info.get("recognition_enabled"))

        # Convert targets to DetectedTargetInfo
        targets = []
        for t in info.get("targets", []):
            target = DetectedTargetInfo(
                target_id=t.get("target_id", ""),
                position=t.get("position", {}),
                velocity=t.get("velocity", {}),
                position_error=t.get("position_error", {}),
                fine_position_error=t.get("fine_position_error", {}),
                velocity_error=t.get("velocity_error", {}),
                target_type=t.get("target_type", "unknown"),
                confidence=t.get("confidence", 0.0),
                recognized=t.get("recognized", False),
                video_feed_url=None,
            )
            targets.append(target)
        
        task.detected_targets = [t.target_id for t in targets]
        task.detected_target_details = targets

    def get_recognition_windows(self, task_id: int) -> List[Dict[str, Any]]:
        """获取识别小窗口数据：每个已识别目标的窗口信息。"""
        task = self._require_task(task_id)
        if not task.recognition_enabled:
            return []
        windows = []
        for idx, target in enumerate(task.detected_target_details):
            if not target.recognized:
                continue
            if idx >= 8:
                break
            windows.append({
                "window_id": f"rw_{task_id}_{idx}",
                "target_id": target.target_id,
                "target_type": target.target_type,
                "confidence": target.confidence,
                "recognized": target.recognized,
                "position": target.position,
                "video_feed_url": target.video_feed_url or f"/api/v1/cluster/tasks/{task_id}/video/{target.target_id}",
                "thumbnail_url": f"/api/v1/cluster/tasks/{task_id}/thumbnail/{target.target_id}",
            })
        return windows

    def update_recognition_windows(self, task_id: int, windows: List[Dict[str, Any]]) -> None:
        """Update recognition windows from JSBSim runner."""
        task = self._require_task(task_id)
        
        # Update detected target details with recognition info
        for window in windows:
            target_id = window.get("target_id")
            for target in task.detected_target_details:
                if target.target_id == target_id:
                    target.target_type = window.get("target_type", target.target_type)
                    target.confidence = window.get("confidence", target.confidence)
                    target.recognized = window.get("recognized", target.recognized)
                    target.position = window.get("position", target.position)
                    target.video_feed_url = window.get("video_feed_url", target.video_feed_url)
                    break

    def get_sub_formations(self, task_id: int) -> List[Dict[str, Any]]:
        """获取当前子编队列表。"""
        task = self._require_task(task_id)
        return [
            {
                "sub_id": sf.sub_id,
                "formation_type": sf.formation_type,
                "member_ids": sf.member_ids,
                "leader_id": sf.leader_id,
            }
            for sf in task.sub_formations
        ]

    def update_sub_formations(self, task_id: int, sub_formations: List[Dict[str, Any]]) -> None:
        """Update sub-formations from JSBSim runner."""
        task = self._require_task(task_id)
        
        # Convert to SubFormation objects
        subs = []
        for sf in sub_formations:
            sub = SubFormation(
                sub_id=sf.get("sub_id", ""),
                formation_type=sf.get("formation_type", "wedge"),
                member_ids=sf.get("member_ids", []),
                leader_id=sf.get("leader_id"),
            )
            subs.append(sub)
        
        task.sub_formations = subs

    def _close_mission(self, task: ClusterTask) -> None:
        if task.mission_id:
            self._mission_planner.abort_mission(task.mission_id, reason="RTB")
