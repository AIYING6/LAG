"""
集群控制 API
"""

import logging
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, get_db
from app.api.permissions import authorize_resource, require_permission
from app.api.v1.websocket import broadcast_cluster_log, broadcast_sync
from app.core.permission_codes import (
    CLUSTER_DATA_EXPORT,
    CLUSTER_DATA_IMPORT,
    CLUSTER_LOG_READ,
    CLUSTER_TASK_CONTROL,
    CLUSTER_TASK_CREATE,
    CLUSTER_TASK_DELETE,
    CLUSTER_TASK_READ,
    CLUSTER_TEMPLATE_DELETE,
    CLUSTER_TEMPLATE_READ,
    CLUSTER_TEMPLATE_SAVE,
)
from app.models.user import User
from app.services.audit_service import audit_service
from app.services.cluster_record_service import cluster_record_service
from app.schemas.cluster import (
    ClusterCombineRequest,
    ClusterCommandApproveRequest,
    ClusterCommandRejectRequest,
    ClusterCommandResponse,
    ClusterEngageRequest,
    ClusterFormationChangeRequest,
    ClusterFormationExtractRequest,
    ClusterMissionProfileResponse,
    ClusterSplitRequest,
    ClusterTaskCreateRequest,
    ClusterTaskLogResponse,
    ClusterTemplateIndexResponse,
    ClusterTemplateLoadResponse,
    ClusterTemplateRenameRequest,
    ClusterTemplateSaveRequest,
    ClusterTimeScaleRequest,
    CoordinateImportRequest,
    DetectionInfoResponse,
    DetectionToggleRequest,
    FormationTypeResponse,
    InjectCommLossRequest,
    MeshNetworkStatusResponse,
    PendingCommandResponse,
    RecognitionToggleRequest,
    RecognitionWindowResponse,
    RuntimeAvoidanceRouteUpdateRequest,
    RuntimeThreatUpdateRequest,
    SubFormationResponse,
)
from app.services.cluster_templates import ClusterTemplateStore
from app.core.config import settings
from app.core.cluster_control_defaults import get_cluster_control_config
from database.session import SessionLocal
from envs.JSBSim.systems.cluster_control import ClusterMissionController, list_mission_profiles

if settings.LAG_USE_SESSION_RUNNER:
    from app.services.lag_session_cluster_runner import LagSessionClusterRunner as _ClusterRunnerImpl
else:
    from app.services.cluster_jsbsim_runner import ClusterJSBSimRunner as _ClusterRunnerImpl

router = APIRouter()

logger = logging.getLogger(__name__)

_cluster_controller = ClusterMissionController()
_cluster_runner = _ClusterRunnerImpl()
_template_store = ClusterTemplateStore()
_task_log_offsets: Dict[int, int] = {}

_TERMINAL_TASK_STATES = frozenset({"completed", "cancelled", "failed"})
_ACTIVE_TASK_STATES = frozenset({"created", "running", "paused"})

# 单方（红/蓝）最大无人机数量上限，与 ClusterForceUnitIn.aircraft_count 的 le 约束一致
MAX_CLUSTER_SIDE_COUNT = 15



def _persist_task_record_state(
    db: Session,
    task_id: int,
    *,
    state: Optional[str] = None,
    phase: Optional[str] = None,
) -> None:
    """Write controller/runner lifecycle state into cluster_task_records."""
    cluster_record_service.update_state(
        db,
        task_id,
        state=state,
        phase=phase,
        completed=bool(state and state in _TERMINAL_TASK_STATES),
    )


def _sync_controller_task_state(task_id: int, state: str, phase: Optional[str] = None) -> None:
    try:
        task = _cluster_controller.get_task(task_id)
    except Exception:
        return
    if state:
        task.state = state
    if phase:
        task.phase = phase


def _on_runner_terminal(task_id: int, state: str, phase: Optional[str] = None) -> None:
    """Persist terminal states emitted by background simulation threads."""
    _sync_controller_task_state(task_id, state, phase)
    db = SessionLocal()
    try:
        _persist_task_record_state(db, task_id, state=state, phase=phase)
    except Exception:
        logger.debug(
            "Failed to persist terminal state task=%s state=%s",
            task_id,
            state,
            exc_info=True,
        )
    finally:
        db.close()


_cluster_runner.set_terminal_callback(_on_runner_terminal)


def reconcile_stale_cluster_task_records(db: Session, owner_id: int) -> None:
    """Heal historical rows stuck in running after stop/refresh/backend restart."""
    rows = cluster_record_service.list_by_owner(db, owner_id, limit=200, offset=0)
    for row in rows:
        if str(row.state or "") not in _ACTIVE_TASK_STATES:
            continue
        task_id = int(row.runtime_task_id)
        if _cluster_runner.has_active_worker(task_id):
            continue
        try:
            task = _cluster_controller.get_task(task_id)
        except Exception:
            task = None
        if task is not None and str(task.state or "") in _TERMINAL_TASK_STATES:
            _persist_task_record_state(db, task_id, state=task.state, phase=task.phase)
            continue
        # No live worker: treat as cancelled (page refresh / crash / manual end without persist).
        _persist_task_record_state(
            db,
            task_id,
            state="cancelled",
            phase=getattr(task, "phase", None) or row.phase,
        )
        if task is not None and str(task.state or "") in _ACTIVE_TASK_STATES:
            task.state = "cancelled"


def _sync_runtime_task_id_allocator(db: Session) -> None:
    """Keep in-memory IDs above persisted records after restart/hot-reload."""
    _cluster_controller.ensure_next_task_id(
        cluster_record_service.max_runtime_task_id(db) + 1
    )


def _authorize_task(
    db: Session,
    current_user: User,
    task_id: int,
    permission_code: str,
):
    record = cluster_record_service.get_by_runtime_task_id(db, task_id)
    if record is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="集群任务不存在")
    authorize_resource(
        db=db,
        user=current_user,
        permission_code=permission_code,
        owner_id=record.owner_id,
        resource_type="cluster_task",
        resource_id=record.id,
    )
    return record


def _normalize_formation_store(subs: Any) -> List[Dict[str, Any]]:
    rows: List[Dict[str, Any]] = []
    if not isinstance(subs, list):
        return rows
    for item in subs:
        if isinstance(item, dict):
            member_ids = item.get("member_ids") or item.get("members") or item.get("wingmen_uids") or []
            if not isinstance(member_ids, list):
                member_ids = []
            leader_id = item.get("leader_id") or item.get("leader_uid")
            spacing = item.get("spacing_m")
            if spacing is None:
                spacing = item.get("spacing")
            row: Dict[str, Any] = {
                "sub_id": item.get("sub_id") or item.get("formation_id") or item.get("id"),
                "formation_type": item.get("formation_type") or item.get("type"),
                "leader_id": leader_id,
                "member_ids": list(member_ids),
                "member_count": len(member_ids),
            }
            if spacing is not None:
                try:
                    row["spacing_m"] = float(spacing)
                except (TypeError, ValueError):
                    pass
            if item.get("max_slot_deviation_m") is not None:
                row["max_slot_deviation_m"] = item.get("max_slot_deviation_m")
            if item.get("patrol_index") is not None:
                row["patrol_index"] = item.get("patrol_index")
            rows.append(row)
            continue
        member_ids = getattr(item, "member_ids", None) or []
        row = {
            "sub_id": getattr(item, "sub_id", None),
            "formation_type": getattr(item, "formation_type", None),
            "leader_id": getattr(item, "leader_id", None),
            "member_ids": list(member_ids),
            "member_count": len(member_ids),
        }
        spacing = getattr(item, "spacing_m", None)
        if spacing is None:
            spacing = getattr(item, "spacing", None)
        if spacing is not None:
            try:
                row["spacing_m"] = float(spacing)
            except (TypeError, ValueError):
                pass
        rows.append(row)
    return rows


def _persist_formation_store(db: Session, task_id: int, *, log: bool = True) -> None:
    """将当前子编队快照写入任务 config_snapshot.formation_store。"""
    try:
        subs = _cluster_runner.get_sub_formations(task_id)
        _cluster_controller.update_sub_formations(task_id, subs)
    except Exception:
        logger.debug("Failed to read sub-formations for task %s", task_id, exc_info=True)
        task = _cluster_controller.get_task(task_id)
        plan = getattr(task, "formations_plan", None) or []
        store = _normalize_formation_store(plan)
    else:
        store = _normalize_formation_store(subs)
    try:
        cluster_record_service.merge_config_snapshot(
            db,
            task_id,
            {"formation_store": store},
        )
        if log:
            cluster_record_service.append_log(
                db,
                runtime_task_id=task_id,
                action="formation_store",
                status="updated",
                message=f"编队快照已更新（{len(store)} 编队）",
                payload={"formation_store": store},
            )
    except Exception:
        logger.debug("Failed to persist formation_store for task %s", task_id, exc_info=True)


def _persist_and_broadcast_logs(db: Session, task_id: int) -> None:
    logs = _cluster_controller.get_logs(task_id, limit=0)
    offset = _task_log_offsets.get(task_id, 0)
    if offset < 0:
        offset = 0
    if offset > len(logs):
        offset = len(logs)
    new_logs = logs[offset:]
    for log in new_logs:
        payload = dict(log.__dict__)
        broadcast_sync(broadcast_cluster_log(task_id, payload))
        try:
            cluster_record_service.append_log(
                db,
                runtime_task_id=task_id,
                phase=getattr(log, "phase", None),
                action=getattr(log, "action", None),
                status=getattr(log, "status", None),
                message=getattr(log, "message", None),
                reason=getattr(log, "reason", None),
                correlation_id=getattr(log, "correlation_id", None),
                payload=payload,
            )
        except Exception:
            logger.debug("Failed to persist cluster log for task %s", task_id, exc_info=True)
    _task_log_offsets[task_id] = len(logs)


def _broadcast_new_logs(task_id: int, db: Optional[Session] = None) -> None:
    if db is not None:
        _persist_and_broadcast_logs(db, task_id)
        return
    logs = _cluster_controller.get_logs(task_id, limit=0)
    offset = _task_log_offsets.get(task_id, 0)
    if offset < 0:
        offset = 0
    if offset > len(logs):
        offset = len(logs)
    new_logs = logs[offset:]
    for log in new_logs:
        broadcast_sync(broadcast_cluster_log(task_id, log.__dict__))
    _task_log_offsets[task_id] = len(logs)


def _sync_detection_to_controller(task_id: int) -> None:
    info = _cluster_runner.get_detection_info(task_id)
    _cluster_controller.update_detection_info(task_id, info)


def _start_runner_for_task(
    task_id: int,
    task,
    config,
    *,
    search_route_mode: Optional[str] = None,
    avoidance_path_algorithm: Optional[str] = None,
    strike_tracking_algorithm: Optional[str] = None,
    opponent_behavior: Optional[str] = None,
) -> None:
    from clustercontrol.config import assert_cluster_preset_uses_session_runner

    if not settings.LAG_USE_SESSION_RUNNER:
        try:
            assert_cluster_preset_uses_session_runner(task.preset_mission_type)
        except RuntimeError as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    _cluster_runner.start_task(
        task_id=task_id,
        mission_id=str(task.mission_id or f"cluster_task_{task_id}"),
        formation_type=task.formation_type,
        execution_mode=task.execution_mode,
        preset_mission_type=task.preset_mission_type,
        decision_mode=task.decision_mode,
        time_scale=task.time_scale,
        patrol_waypoints=task.patrol_waypoints,
        operational_bbox=task.operational_bbox,
        aircraft_configs=task.aircraft_configs,
        force_config=task.force_config,
        threat_zones=task.threat_zones,
        auto_avoid_threat_zones=task.auto_avoid_threat_zones,
        cluster_config=config,
        formations_plan=task.formations_plan,
        search_route_mode=search_route_mode,
        avoidance_path_algorithm=(
            avoidance_path_algorithm
            or getattr(task, "avoidance_path_algorithm", "weighted_astar")
        ),
        strike_tracking_algorithm=(
            strike_tracking_algorithm
            or getattr(task, "strike_tracking_algorithm", "lead_pursuit")
        ),
        opponent_behavior=(
            opponent_behavior
            or getattr(task, "opponent_behavior", "strike_game")
        ),
    )
    if task.phase and task.phase != "idle":
        _cluster_runner.set_phase(task_id, task.phase)


def _ensure_runner_for_task(task_id: int) -> None:
    if _cluster_runner.has_active_worker(task_id):
        return
    if _cluster_runner.ensure_worker_running(task_id):
        return
    task = _cluster_controller.get_task(task_id)
    config = get_cluster_control_config()
    _start_runner_for_task(task_id, task, config)
    if task.state == "paused":
        _cluster_runner.pause_task(task_id)
    else:
        _cluster_runner.resume_task(task_id)


@router.get("/mission-profiles", response_model=List[ClusterMissionProfileResponse])
def list_cluster_mission_profiles(
    current_user: User = Depends(get_current_user),
):
    return [ClusterMissionProfileResponse(**item) for item in list_mission_profiles()]


@router.post("/tasks", response_model=ClusterCommandResponse)
def create_cluster_task(
    request: ClusterTaskCreateRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission(CLUSTER_TASK_CREATE)),
):
    config = get_cluster_control_config()
    waypoint_count = len(request.patrol_waypoints)
    if waypoint_count < int(config.min_patrol_waypoints) or waypoint_count > int(config.max_patrol_waypoints):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"巡逻点数量需在 {config.min_patrol_waypoints} - {config.max_patrol_waypoints} 之间",
        )
    bbox = request.operational_bbox.model_dump()
    if not config.validate_operational_bbox(bbox):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="作战范围无效")
    aircraft_configs = request.aircraft_configs
    if aircraft_configs is None and request.force_config is not None:
        aircraft_configs = None
    if request.force_config is not None:
        blue_count = request.force_config.blue.aircraft_count
        red_count = request.force_config.red.aircraft_count
        preset = str(request.preset_mission_type or "search").lower()
        if red_count <= 0:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="红方飞机数量必须大于0")
        if preset != "cluster_avoidance" and blue_count <= 0:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="红蓝双方飞机数量必须大于0")
        if red_count > MAX_CLUSTER_SIDE_COUNT:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"红方无人机数量不能超过{MAX_CLUSTER_SIDE_COUNT}",
            )
        if blue_count > MAX_CLUSTER_SIDE_COUNT:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"蓝方无人机数量不能超过{MAX_CLUSTER_SIDE_COUNT}",
            )

    try:
        _sync_runtime_task_id_allocator(db)
        response = _cluster_controller.create_task(
            formation_type=request.formation_type,
            operational_bbox=bbox,
            patrol_waypoints=[point.model_dump() for point in request.patrol_waypoints],
            aircraft_configs={k: v.model_dump() for k, v in aircraft_configs.items()} if aircraft_configs is not None else None,
            force_config=request.force_config.model_dump() if request.force_config is not None else None,
            execution_mode=request.execution_mode,
            preset_mission_type=request.preset_mission_type,
            decision_mode=request.decision_mode,
            threat_zones=[zone.model_dump() for zone in request.threat_zones] if request.threat_zones else None,
            auto_avoid_threat_zones=request.auto_avoid_threat_zones,
            formations_plan=[plan.model_dump() for plan in request.formations_plan] if request.formations_plan else None,
            avoidance_path_algorithm=request.avoidance_path_algorithm,
            strike_tracking_algorithm=request.strike_tracking_algorithm,
            opponent_behavior=request.opponent_behavior,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    task_id = int(response["task_id"])
    task = _cluster_controller.get_task(task_id)
    response["mission_id"] = task.mission_id
    cluster_record_service.create_record(
        db,
        runtime_task_id=task_id,
        owner_id=current_user.id,
        mission_id=task.mission_id,
        preset_mission_type=task.preset_mission_type,
        decision_mode=task.decision_mode,
        avoidance_path_algorithm=getattr(task, "avoidance_path_algorithm", None),
        strike_tracking_algorithm=getattr(task, "strike_tracking_algorithm", None),
        execution_mode=task.execution_mode,
        state=task.state,
        phase=task.phase,
        config_snapshot={
            **request.model_dump(),
            "formation_store": _normalize_formation_store(
                [plan.model_dump() for plan in request.formations_plan]
                if request.formations_plan
                else []
            ),
        },
    )
    _task_log_offsets[task_id] = 0
    try:
        _start_runner_for_task(
            task_id,
            task,
            config,
            search_route_mode=request.search_route_mode,
            avoidance_path_algorithm=request.avoidance_path_algorithm,
            strike_tracking_algorithm=request.strike_tracking_algorithm,
            opponent_behavior=request.opponent_behavior,
        )
    except Exception as exc:
        logger.exception("Failed to start cluster JSBSim runner for task %s", task_id)
        task.state = "failed"
        _cluster_controller._append_log(
            task_id,
            phase=task.phase,
            action="jsbsim",
            status="failed",
            message=f"JSBSim 启动失败: {str(exc)}",
            correlation_id=None,
        )
        response["accepted"] = False
        response["task_state"] = "failed"
        response["message"] = f"JSBSim 仿真启动失败: {str(exc)}"
        cluster_record_service.update_state(db, task_id, state="failed", phase=task.phase)
        _broadcast_new_logs(task_id, db)
        audit_service.append(
            db,
            user=current_user,
            module="cluster",
            action="task.create",
            resource_type="cluster_task",
            resource_id=task_id,
            result="failure",
            status_code=200,
            after_data={"message": response["message"]},
        )
        return ClusterCommandResponse(**response)
    _broadcast_new_logs(task_id, db)
    audit_service.append(
        db,
        user=current_user,
        module="cluster",
        action="task.create",
        resource_type="cluster_task",
        resource_id=task_id,
        result="success",
        status_code=200,
        after_data={"mission_id": task.mission_id, "preset": task.preset_mission_type},
    )
    return ClusterCommandResponse(**response)


@router.post("/tasks/{task_id}/pause", response_model=ClusterCommandResponse)
def pause_cluster_task(
    task_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission(CLUSTER_TASK_CONTROL)),
):
    _authorize_task(db, current_user, task_id, CLUSTER_TASK_CONTROL)
    response = _cluster_controller.pause_task(task_id)
    _cluster_runner.pause_task(task_id)
    task = _cluster_controller.get_task(task_id)
    response["mission_id"] = task.mission_id
    _persist_task_record_state(db, task_id, state=task.state, phase=task.phase)
    _broadcast_new_logs(task_id, db)
    return ClusterCommandResponse(**response)


@router.post("/tasks/{task_id}/resume", response_model=ClusterCommandResponse)
def resume_cluster_task(
    task_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission(CLUSTER_TASK_CONTROL)),
):
    _authorize_task(db, current_user, task_id, CLUSTER_TASK_CONTROL)
    _ensure_runner_for_task(task_id)
    response = _cluster_controller.resume_task(task_id)
    _cluster_runner.resume_task(task_id)
    task = _cluster_controller.get_task(task_id)
    response["mission_id"] = task.mission_id
    _persist_task_record_state(db, task_id, state=task.state, phase=task.phase)
    _broadcast_new_logs(task_id, db)
    return ClusterCommandResponse(**response)


@router.post("/tasks/{task_id}/stop", response_model=ClusterCommandResponse)
def stop_cluster_task(
    task_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission(CLUSTER_TASK_CONTROL)),
):
    _authorize_task(db, current_user, task_id, CLUSTER_TASK_CONTROL)
    response = _cluster_controller.stop_task(task_id)
    _cluster_runner.stop_task(task_id)
    task = _cluster_controller.get_task(task_id)
    response["mission_id"] = task.mission_id
    _persist_task_record_state(db, task_id, state=task.state, phase=task.phase)
    _broadcast_new_logs(task_id, db)
    return ClusterCommandResponse(**response)


@router.post("/tasks/{task_id}/speed", response_model=ClusterCommandResponse)
def set_cluster_task_speed(
    task_id: int,
    request: ClusterTimeScaleRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission(CLUSTER_TASK_CONTROL)),
):
    _authorize_task(db, current_user, task_id, CLUSTER_TASK_CONTROL)
    response = _cluster_controller.set_time_scale(task_id, request.time_scale)
    _cluster_runner.set_time_scale(task_id, request.time_scale)
    task = _cluster_controller.get_task(task_id)
    response["mission_id"] = task.mission_id
    _broadcast_new_logs(task_id, db)
    return ClusterCommandResponse(**response)


@router.post("/tasks/{task_id}/formation", response_model=ClusterCommandResponse)
def change_cluster_formation(
    task_id: int,
    request: ClusterFormationChangeRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission(CLUSTER_TASK_CONTROL)),
):
    _authorize_task(db, current_user, task_id, CLUSTER_TASK_CONTROL)
    # 语义约束：集群控制命令仅作用我方，敌方保持自主基线行为。
    response = _cluster_controller.change_formation(task_id, request.formation_type, request.formation_id)
    try:
        _cluster_runner.update_formation(task_id, request.formation_type, request.formation_id)
    except Exception as exc:
        logger.warning("update_formation failed task=%s: %s", task_id, exc, exc_info=True)
        task = _cluster_controller.get_task(task_id)
        fail = {
            "accepted": False,
            "mission_id": task.mission_id,
            "task_phase": task.phase,
            "task_state": task.state,
            "message": f"编队变换未生效: {exc}",
        }
        _broadcast_new_logs(task_id, db)
        return ClusterCommandResponse(**{**response, **fail})
    task = _cluster_controller.get_task(task_id)
    response["mission_id"] = task.mission_id
    _persist_formation_store(db, task_id)
    _broadcast_new_logs(task_id, db)
    return ClusterCommandResponse(**response)


@router.post("/tasks/{task_id}/detect", response_model=ClusterCommandResponse)
def cluster_detect(
    task_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission(CLUSTER_TASK_CONTROL)),
):
    _authorize_task(db, current_user, task_id, CLUSTER_TASK_CONTROL)
    # 语义约束：探测识别由我方执行，敌方不接收该指令。
    response = _cluster_controller.detect(task_id)
    _cluster_runner.set_phase(task_id, "detect")
    try:
        _sync_detection_to_controller(task_id)
    except Exception:
        logger.debug("Failed to sync detection info after detect for task %s", task_id, exc_info=True)
    task = _cluster_controller.get_task(task_id)
    response["mission_id"] = task.mission_id
    _broadcast_new_logs(task_id, db)
    return ClusterCommandResponse(**response)


@router.post("/tasks/{task_id}/engage", response_model=ClusterCommandResponse)
def cluster_engage(
    task_id: int,
    request: ClusterEngageRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission(CLUSTER_TASK_CONTROL)),
):
    _authorize_task(db, current_user, task_id, CLUSTER_TASK_CONTROL)
    # 语义约束：打击指令仅作用我方火力链路。
    try:
        _sync_detection_to_controller(task_id)
    except Exception:
        logger.debug("Failed to sync detection info before engage for task %s", task_id, exc_info=True)
    response = _cluster_controller.engage(task_id, request.command)
    pending_command_id = response.get("pending_command_id")
    if pending_command_id:
        task = _cluster_controller.get_task(task_id)
        response["mission_id"] = task.mission_id
        _broadcast_new_logs(task_id, db)
        return ClusterCommandResponse(**response)
    if response.get("accepted", True):
        _cluster_runner.set_phase(task_id, "engage", engage_command=request.command, engage_approved=True)
    task = _cluster_controller.get_task(task_id)
    response["mission_id"] = task.mission_id
    _broadcast_new_logs(task_id, db)
    return ClusterCommandResponse(**response)


@router.post("/tasks/{task_id}/restrike/approve", response_model=ClusterCommandResponse)
def cluster_approve_restrike(
    task_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission(CLUSTER_TASK_CONTROL)),
):
    _authorize_task(db, current_user, task_id, CLUSTER_TASK_CONTROL)
    _cluster_runner.approve_restrike(task_id)
    task = _cluster_controller.get_task(task_id)
    return ClusterCommandResponse(
        accepted=True,
        task_id=task_id,
        task_phase=task.phase,
        task_state=task.state,
        preset_mission_type=task.preset_mission_type,
        execution_mode=task.execution_mode,
        decision_mode=task.decision_mode,
        execution_strategy=task.execution_strategy,
        time_scale=task.time_scale,
        correlation_id="restrike_approve",
        message="二次打击已批准",
        mission_id=task.mission_id,
    )


@router.post("/tasks/{task_id}/route-replan/approve", response_model=ClusterCommandResponse)
def cluster_approve_route_replan(
    task_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission(CLUSTER_TASK_CONTROL)),
):
    _authorize_task(db, current_user, task_id, CLUSTER_TASK_CONTROL)
    _cluster_runner.approve_route_replan(task_id)
    task = _cluster_controller.get_task(task_id)
    correlation_id = "route_replan_approve"
    return ClusterCommandResponse(
        accepted=True,
        task_id=task_id,
        task_phase=task.phase,
        task_state=task.state,
        preset_mission_type=task.preset_mission_type,
        execution_mode=task.execution_mode,
        decision_mode=task.decision_mode,
        execution_strategy=task.execution_strategy,
        time_scale=task.time_scale,
        correlation_id=correlation_id,
        message="航路重规划已批准，集群将执行新航路",
        mission_id=task.mission_id,
    )


@router.post("/tasks/{task_id}/route-replan/reject", response_model=ClusterCommandResponse)
def cluster_reject_route_replan(
    task_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission(CLUSTER_TASK_CONTROL)),
):
    _authorize_task(db, current_user, task_id, CLUSTER_TASK_CONTROL)
    _cluster_runner.clear_route_replan_pending(task_id)
    task = _cluster_controller.get_task(task_id)
    return ClusterCommandResponse(
        accepted=True,
        task_id=task_id,
        task_phase=task.phase,
        task_state=task.state,
        preset_mission_type=task.preset_mission_type,
        execution_mode=task.execution_mode,
        decision_mode=task.decision_mode,
        execution_strategy=task.execution_strategy,
        time_scale=task.time_scale,
        correlation_id="route_replan_reject",
        message="航路重规划已拒绝",
        mission_id=task.mission_id,
    )


@router.get("/tasks/{task_id}/pending-commands", response_model=List[PendingCommandResponse])
def cluster_pending_commands(
    task_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission(CLUSTER_TASK_READ)),
):
    _authorize_task(db, current_user, task_id, CLUSTER_TASK_READ)
    items = list(_cluster_controller.list_pending_commands(task_id))
    if settings.LAG_USE_SESSION_RUNNER and hasattr(_cluster_runner, "list_pending_commands"):
        seen = {item.get("command_id") for item in items}
        for item in _cluster_runner.list_pending_commands(task_id):
            if item.get("command_id") not in seen:
                items.append(item)
    return [PendingCommandResponse(**item) for item in items]


@router.post("/tasks/{task_id}/commands/{command_id}/approve", response_model=ClusterCommandResponse)
def cluster_approve_command(
    task_id: int,
    command_id: str,
    request: ClusterCommandApproveRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission(CLUSTER_TASK_CONTROL)),
):
    _authorize_task(db, current_user, task_id, CLUSTER_TASK_CONTROL)
    response = _cluster_controller.approve_command(task_id, command_id, operator=request.operator)
    approved = _cluster_controller.get_task(task_id)
    session_approved = False
    approved_action: Optional[str] = None
    if settings.LAG_USE_SESSION_RUNNER and hasattr(_cluster_runner, "list_pending_commands"):
        approved_action = next(
            (
                str(item.get("action") or "")
                for item in _cluster_runner.list_pending_commands(task_id)
                if str(item.get("command_id") or "") == command_id
            ),
            None,
        )
    if settings.LAG_USE_SESSION_RUNNER and hasattr(_cluster_runner, "approve_command"):
        session_approved = _cluster_runner.approve_command(task_id, command_id)
    if response.get("accepted") and approved:
        pending = next(
            (item for item in approved.pending_human_commands if item.get("command_id") == command_id),
            None,
        )
        if pending and pending.get("action") == "engage":
            command = str((pending.get("payload") or {}).get("command", "strike"))
            _cluster_runner.set_engage_approved(task_id, engage_command=command)
    elif session_approved:
        response["accepted"] = True
        if approved_action == "focus_recon":
            response["message"] = response.get("message") or "漏扫补位已批准，飞机将前往缺口区域"
        elif approved_action == "engage":
            response["message"] = response.get("message") or "simulation engage approved"
            _cluster_runner.set_engage_approved(task_id, engage_command="strike")
        elif approved_action == "route_replan":
            response["message"] = response.get("message") or "航路重规划已批准，集群将执行新航路"
        else:
            response["message"] = response.get("message") or "指令已批准"
    response["mission_id"] = approved.mission_id
    _broadcast_new_logs(task_id, db)
    return ClusterCommandResponse(**response)


@router.post("/tasks/{task_id}/commands/{command_id}/reject", response_model=ClusterCommandResponse)
def cluster_reject_command(
    task_id: int,
    command_id: str,
    request: ClusterCommandRejectRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission(CLUSTER_TASK_CONTROL)),
):
    _authorize_task(db, current_user, task_id, CLUSTER_TASK_CONTROL)
    response = _cluster_controller.reject_command(
        task_id,
        command_id,
        reason=request.reason,
        operator=request.operator,
    )
    task = _cluster_controller.get_task(task_id)
    response["mission_id"] = task.mission_id
    _broadcast_new_logs(task_id, db)
    return ClusterCommandResponse(**response)


@router.post("/tasks/{task_id}/rtb", response_model=ClusterCommandResponse)
def cluster_rtb(
    task_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission(CLUSTER_TASK_CONTROL)),
):
    _authorize_task(db, current_user, task_id, CLUSTER_TASK_CONTROL)
    task = _cluster_controller.get_task(task_id)
    if settings.LAG_USE_SESSION_RUNNER and task.preset_mission_type in (
        "search",
        "track_strike",
        "cluster_avoidance",
    ):
        try:
            response = _cluster_controller.request_rtb(task_id)
        except ValueError as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
        _ensure_runner_for_task(task_id)
        _cluster_runner.set_phase(task_id, "rtb")
    else:
        response = _cluster_controller.rtb(task_id)
        _cluster_runner.set_phase(task_id, "rtb")
    task = _cluster_controller.get_task(task_id)
    response["mission_id"] = task.mission_id
    response["task_phase"] = task.phase
    response["task_state"] = task.state
    _broadcast_new_logs(task_id, db)
    return ClusterCommandResponse(**response)


@router.get("/tasks/{task_id}/logs", response_model=List[ClusterTaskLogResponse])
def get_cluster_logs(
    task_id: int,
    limit: int = 200,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission(CLUSTER_LOG_READ)),
):
    _authorize_task(db, current_user, task_id, CLUSTER_LOG_READ)
    logs = _cluster_controller.get_logs(task_id, limit=limit)
    return [ClusterTaskLogResponse(**log.__dict__) for log in logs]


@router.get("/tasks/{task_id}/trace")
def get_cluster_task_trace(
    task_id: int,
    tail: int = 50,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission(CLUSTER_TASK_READ)),
):
    """Tail search mission trace JSONL (SessionRunner only)."""
    _authorize_task(db, current_user, task_id, CLUSTER_TASK_READ)
    if not hasattr(_cluster_runner, "get_trace_tail"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Mission trace requires SessionRunner (LAG_USE_SESSION_RUNNER=1)",
        )
    path = _cluster_runner.get_trace_path(task_id) if hasattr(_cluster_runner, "get_trace_path") else None
    records = _cluster_runner.get_trace_tail(task_id, tail=tail)
    return {"task_id": task_id, "path": path, "tail": tail, "records": records}


@router.post("/tasks/{task_id}/split", response_model=ClusterCommandResponse)
def cluster_split_formation(
    task_id: int,
    request: ClusterSplitRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission(CLUSTER_TASK_CONTROL)),
):
    _authorize_task(db, current_user, task_id, CLUSTER_TASK_CONTROL)
    group_plan = [g.model_dump() for g in request.group_plan]
    try:
        response = _cluster_controller.split_formation(task_id, group_plan)
        task = _cluster_controller.get_task(task_id)
        _cluster_runner.apply_formations_plan(task_id, task.formations_plan)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    task = _cluster_controller.get_task(task_id)
    response["mission_id"] = task.mission_id
    _persist_formation_store(db, task_id)
    _broadcast_new_logs(task_id, db)
    return ClusterCommandResponse(**response)


@router.post("/tasks/{task_id}/formations/extract", response_model=ClusterCommandResponse)
def cluster_extract_formation(
    task_id: int,
    request: ClusterFormationExtractRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission(CLUSTER_TASK_CONTROL)),
):
    _authorize_task(db, current_user, task_id, CLUSTER_TASK_CONTROL)
    try:
        response = _cluster_controller.extract_formation(task_id, request.model_dump())
        task = _cluster_controller.get_task(task_id)
        _cluster_runner.apply_formations_plan(task_id, task.formations_plan)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    task = _cluster_controller.get_task(task_id)
    response["mission_id"] = task.mission_id
    _persist_formation_store(db, task_id)
    _broadcast_new_logs(task_id, db)
    return ClusterCommandResponse(**response)


@router.post("/tasks/{task_id}/combine", response_model=ClusterCommandResponse)
def cluster_combine_formations(
    task_id: int,
    request: ClusterCombineRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission(CLUSTER_TASK_CONTROL)),
):
    _authorize_task(db, current_user, task_id, CLUSTER_TASK_CONTROL)
    try:
        response = _cluster_controller.merge_formations(task_id, request.model_dump())
        task = _cluster_controller.get_task(task_id)
        _cluster_runner.apply_formations_plan(task_id, task.formations_plan)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    task = _cluster_controller.get_task(task_id)
    response["mission_id"] = task.mission_id
    _persist_formation_store(db, task_id)
    _broadcast_new_logs(task_id, db)
    return ClusterCommandResponse(**response)


@router.post("/tasks/{task_id}/import-coordinates", response_model=ClusterCommandResponse)
def cluster_import_coordinates(
    task_id: int,
    request: CoordinateImportRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission(CLUSTER_DATA_IMPORT)),
):
    _authorize_task(db, current_user, task_id, CLUSTER_TASK_CONTROL)
    coordinates = [c.model_dump() for c in request.coordinates]
    response = _cluster_controller.import_coordinates(task_id, coordinates)
    try:
        cluster_record_service.merge_config_snapshot(
            db,
            task_id,
            {"imported_coordinates": coordinates},
        )
        cluster_record_service.append_log(
            db,
            runtime_task_id=task_id,
            action="import_coordinates",
            status="ok",
            message=f"已导入 {len(coordinates)} 条坐标",
            payload={"imported_coordinates": coordinates},
        )
    except Exception:
        logger.debug("Failed to persist imported coordinates for task %s", task_id, exc_info=True)
    _broadcast_new_logs(task_id, db)
    return ClusterCommandResponse(**response)


@router.post("/tasks/{task_id}/auto-reposition", response_model=ClusterCommandResponse)
def cluster_auto_reposition(
    task_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission(CLUSTER_TASK_CONTROL)),
):
    _authorize_task(db, current_user, task_id, CLUSTER_TASK_CONTROL)
    response = _cluster_controller.auto_reposition(task_id)
    # Sync to JSBSim for real path replanning
    try:
        _cluster_runner.auto_reposition(task_id)
    except Exception:
        logger.debug("Failed to sync auto reposition to JSBSim for task %s", task_id, exc_info=True)
    _broadcast_new_logs(task_id, db)
    return ClusterCommandResponse(**response)


@router.post("/tasks/{task_id}/inject-comm-loss", response_model=ClusterCommandResponse)
def cluster_inject_comm_loss(
    task_id: int,
    request: InjectCommLossRequest = InjectCommLossRequest(),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission(CLUSTER_TASK_CONTROL)),
):
    """Inject single-aircraft datalink loss: that aircraft RTBs; remaining auto-fill."""
    _authorize_task(db, current_user, task_id, CLUSTER_TASK_CONTROL)
    response = _cluster_controller.inject_comm_loss(task_id, request.agent_uid)
    try:
        result = _cluster_runner.inject_comm_loss(task_id, request.agent_uid)
        if isinstance(result, dict) and result.get("ok") is False:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=str(result.get("error") or "inject_comm_loss_failed"),
            )
        if isinstance(result, dict):
            response["message"] = str(result.get("message") or response.get("message") or "")
            agent_uid = result.get("agent_uid")
            if agent_uid:
                response["message"] = (
                    f"{result.get('message') or f'{agent_uid} 通信中断并返航'}"
                    f"；补位 {len(result.get('rejoined') or [])} 架"
                )
    except HTTPException:
        raise
    except Exception as exc:
        logger.exception("inject_comm_loss failed for task %s", task_id)
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc) or "inject_comm_loss_failed",
        ) from exc
    task = _cluster_controller.get_task(task_id)
    response["mission_id"] = task.mission_id
    response["task_phase"] = task.phase
    response["task_state"] = task.state
    _broadcast_new_logs(task_id, db)
    return ClusterCommandResponse(**response)


@router.get("/formation-types", response_model=List[FormationTypeResponse])
def list_formation_types(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission(CLUSTER_TASK_CONTROL)),
):
    return [
        FormationTypeResponse(id="line", label="线形编队", description="区域搜索、广域巡逻"),
        FormationTypeResponse(id="column", label="纵队编队", description="狭窄通道、尾随跟进"),
        FormationTypeResponse(id="diamond", label="菱形编队", description="前尖+左右+后尖，四边菱形全向警戒"),
        FormationTypeResponse(id="square", label="方形编队", description="矩形网格展开，区域覆盖与协同占位"),
    ]


@router.post("/tasks/{task_id}/detection-toggle", response_model=ClusterCommandResponse)
def cluster_detection_toggle(
    task_id: int,
    request: DetectionToggleRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission(CLUSTER_TASK_CONTROL)),
):
    _authorize_task(db, current_user, task_id, CLUSTER_TASK_CONTROL)
    response = _cluster_controller.set_detection_enabled(task_id, request.enabled)
    try:
        _cluster_runner.set_detection_enabled(task_id, request.enabled)
    except Exception:
        logger.debug("Failed to sync detection toggle to JSBSim for task %s", task_id, exc_info=True)
    task = _cluster_controller.get_task(task_id)
    response["mission_id"] = task.mission_id
    _broadcast_new_logs(task_id, db)
    return ClusterCommandResponse(**response)


@router.post("/tasks/{task_id}/recognition-toggle", response_model=ClusterCommandResponse)
def cluster_recognition_toggle(
    task_id: int,
    request: RecognitionToggleRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission(CLUSTER_TASK_CONTROL)),
):
    _authorize_task(db, current_user, task_id, CLUSTER_TASK_CONTROL)
    response = _cluster_controller.set_recognition_enabled(task_id, request.enabled)
    try:
        _cluster_runner.set_recognition_enabled(task_id, request.enabled)
    except Exception:
        logger.debug("Failed to sync recognition toggle to JSBSim for task %s", task_id, exc_info=True)
    task = _cluster_controller.get_task(task_id)
    response["mission_id"] = task.mission_id
    _broadcast_new_logs(task_id, db)
    return ClusterCommandResponse(**response)


@router.get("/tasks/{task_id}/mesh-status", response_model=MeshNetworkStatusResponse)
def cluster_mesh_status(
    task_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission(CLUSTER_TASK_READ)),
):
    _authorize_task(db, current_user, task_id, CLUSTER_TASK_READ)
    return MeshNetworkStatusResponse(**_cluster_runner.get_mesh_network_status(task_id))


@router.get("/tasks/{task_id}/detection-info", response_model=DetectionInfoResponse)
def cluster_detection_info(
    task_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission(CLUSTER_TASK_READ)),
):
    _authorize_task(db, current_user, task_id, CLUSTER_TASK_READ)
    info = _cluster_runner.get_detection_info(task_id)
    _cluster_controller.update_detection_info(task_id, info)
    return DetectionInfoResponse(**info)


@router.get("/tasks/{task_id}/recognition-windows", response_model=List[RecognitionWindowResponse])
def cluster_recognition_windows(
    task_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission(CLUSTER_TASK_READ)),
):
    _authorize_task(db, current_user, task_id, CLUSTER_TASK_READ)
    windows = _cluster_runner.get_recognition_windows(task_id)
    _cluster_controller.update_recognition_windows(task_id, windows)
    return [RecognitionWindowResponse(**w) for w in windows]


@router.get("/tasks/{task_id}/sub-formations", response_model=List[SubFormationResponse])
def cluster_sub_formations(
    task_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission(CLUSTER_TASK_READ)),
):
    _authorize_task(db, current_user, task_id, CLUSTER_TASK_READ)
    subs = _cluster_runner.get_sub_formations(task_id)
    _cluster_controller.update_sub_formations(task_id, subs)
    try:
        cluster_record_service.merge_config_snapshot(
            db,
            task_id,
            {"formation_store": _normalize_formation_store(subs)},
        )
    except Exception:
        logger.debug("Failed to sync formation_store on read for task %s", task_id, exc_info=True)
    return [SubFormationResponse(**s) for s in subs]


@router.get("/templates", response_model=List[ClusterTemplateIndexResponse])
def list_cluster_templates(
    current_user: User = Depends(require_permission(CLUSTER_TEMPLATE_READ)),
):
    items = _template_store.list_templates(current_user.id)
    return [ClusterTemplateIndexResponse(name=item.name, updated_at=item.updated_at) for item in items]


@router.post("/templates/{template_name}", response_model=ClusterTemplateIndexResponse)
def save_cluster_template(
    template_name: str,
    request: ClusterTemplateSaveRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission(CLUSTER_TEMPLATE_SAVE)),
):
    try:
        payload = request.payload.model_dump()
        item = _template_store.save_template(current_user.id, template_name, payload)
        audit_service.append(
            db,
            user=current_user,
            module="cluster",
            action="template.save",
            resource_type="cluster_template",
            resource_id=template_name,
            result="success",
            status_code=200,
        )
        return ClusterTemplateIndexResponse(name=item.name, updated_at=item.updated_at)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.get("/templates/{template_name}", response_model=ClusterTemplateLoadResponse)
def load_cluster_template(
    template_name: str,
    current_user: User = Depends(require_permission(CLUSTER_TEMPLATE_READ)),
):
    try:
        item, payload, yaml_text = _template_store.load_template(current_user.id, template_name)
        return ClusterTemplateLoadResponse(
            name=item.name,
            updated_at=item.updated_at,
            payload=ClusterTaskCreateRequest(**payload),
            yaml_text=yaml_text,
        )
    except FileNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.delete("/templates/{template_name}")
def delete_cluster_template(
    template_name: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission(CLUSTER_TEMPLATE_DELETE)),
):
    try:
        _template_store.delete_template(current_user.id, template_name)
        return {"deleted": True}
    except FileNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.post("/templates/{template_name}/rename", response_model=ClusterTemplateIndexResponse)
def rename_cluster_template(
    template_name: str,
    request: ClusterTemplateRenameRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission(CLUSTER_TEMPLATE_DELETE)),
):
    try:
        item = _template_store.rename_template(current_user.id, template_name, request.new_name)
        return ClusterTemplateIndexResponse(name=item.name, updated_at=item.updated_at)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except FileExistsError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc


class SearchOverrideRequest(BaseModel):
    command: str
    payload: Dict[str, Any] = Field(default_factory=dict)


@router.put("/tasks/{task_id}/threat-zones", response_model=ClusterCommandResponse)
def update_cluster_threat_zones(
    task_id: int,
    request: RuntimeThreatUpdateRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission(CLUSTER_TASK_CONTROL)),
):
    _authorize_task(db, current_user, task_id, CLUSTER_TASK_CONTROL)
    task = _cluster_controller.get_task(task_id)
    if task.preset_mission_type != "cluster_avoidance":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="仅避障任务支持运行时更新威胁区",
        )
    zones = [zone.model_dump() for zone in request.threat_zones]
    try:
        _cluster_runner.update_avoidance_threats(task_id, zones)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    task.threat_zones = zones
    if task.decision_mode == "open_loop":
        message = "威胁区已更新（开环不重规划，保持既有航路）"
    elif task.decision_mode == "human_in_loop":
        message = "威胁区已更新，绕障重规划已排队（人环需批准候选航路）"
    else:
        message = "威胁区已更新，闭环绕障重规划已排队"
    return ClusterCommandResponse(
        accepted=True,
        task_id=task_id,
        task_phase=task.phase,
        task_state=task.state,
        preset_mission_type=task.preset_mission_type,
        execution_mode=task.execution_mode,
        decision_mode=task.decision_mode,
        execution_strategy=task.execution_strategy,
        time_scale=task.time_scale,
        correlation_id="threat_zones_update",
        message=message,
        mission_id=task.mission_id,
    )


@router.put("/tasks/{task_id}/avoidance-route", response_model=ClusterCommandResponse)
def update_cluster_avoidance_route(
    task_id: int,
    request: RuntimeAvoidanceRouteUpdateRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission(CLUSTER_TASK_CONTROL)),
):
    """闭环/人机：运行时更新突防航点终点并按决策模式重规划。"""
    _authorize_task(db, current_user, task_id, CLUSTER_TASK_CONTROL)
    task = _cluster_controller.get_task(task_id)
    if task.preset_mission_type != "cluster_avoidance":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="仅避障任务支持运行时更新航路",
        )
    waypoints = [point.model_dump() for point in request.patrol_waypoints]
    if len(waypoints) < 2:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="航路至少需要起点与终点",
        )
    try:
        replanned = bool(
            _cluster_runner.update_avoidance_route(
                task_id,
                waypoints,
                force_replan=bool(request.force_replan),
            )
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    except AttributeError as exc:
        raise HTTPException(
            status_code=status.HTTP_501_NOT_IMPLEMENTED,
            detail="当前 Runner 不支持运行时更新避障航路（需要 LAG_USE_SESSION_RUNNER=1）",
        ) from exc
    task.patrol_waypoints = waypoints
    mode = str(task.decision_mode or "")
    if mode == "open_loop":
        message = "终点已更新；开环模式航路冻结，未触发重规划"
    elif mode == "human_in_loop" and request.force_replan:
        message = "终点已更新；人在回路候选航路待批准" if not replanned else "终点已更新并已提出重规划"
    elif request.force_replan and replanned:
        message = "终点已更新并已自动重规划"
    else:
        message = "终点已更新"
    return ClusterCommandResponse(
        accepted=True,
        task_id=task_id,
        task_phase=task.phase,
        task_state=task.state,
        preset_mission_type=task.preset_mission_type,
        execution_mode=task.execution_mode,
        decision_mode=task.decision_mode,
        execution_strategy=task.execution_strategy,
        time_scale=task.time_scale,
        correlation_id="avoidance_route_update",
        message=message,
        mission_id=task.mission_id,
    )


@router.post("/tasks/{task_id}/search/override")
def cluster_search_override(
    task_id: int,
    request: SearchOverrideRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission(CLUSTER_TASK_CONTROL)),
):
    """H1–H5 search overrides — direct apply, no Pending (U1)."""
    _authorize_task(db, current_user, task_id, CLUSTER_TASK_CONTROL)
    if not settings.LAG_USE_SESSION_RUNNER:
        raise HTTPException(
            status_code=status.HTTP_501_NOT_IMPLEMENTED,
            detail="search override requires LAG_USE_SESSION_RUNNER=1",
        )
    result = _cluster_runner.apply_search_override(task_id, request.command, request.payload)
    if not result.get("ok"):
        err = str(result.get("error") or "override_failed")
        code = status.HTTP_409_CONFLICT if "locked" in err else status.HTTP_400_BAD_REQUEST
        raise HTTPException(status_code=code, detail=err)
    return result
