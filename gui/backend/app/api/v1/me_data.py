"""当前用户业务数据接口（/me/data）：受 cluster.* 权限与数据范围约束。"""
from __future__ import annotations

from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile, status
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, get_db
from app.api.permissions import authorize_resource, require_permission
from app.core.permission_codes import (
    CLUSTER_DATA_EXPORT,
    CLUSTER_DATA_IMPORT,
    CLUSTER_LOG_EXPORT,
    CLUSTER_LOG_READ,
    CLUSTER_RESULT_SAVE,
    CLUSTER_TASK_READ,
    CLUSTER_TEMPLATE_READ,
    CLUSTER_TEMPLATE_SAVE,
)
from app.models.system_data import DataAsset, DataJob
from app.models.user import User
from app.services.audit_service import audit_service
from app.services.cluster_package_service import cluster_package_service
from app.services.cluster_record_service import cluster_record_service
from app.services.data_asset_service import data_asset_service
from app.services.permission_service import permission_service

router = APIRouter()

USER_ASSET_TYPES = {
    "cluster_template",
    "cluster_mission_package",
    "cluster_result_package",
    "cluster_telemetry",
    "cluster_replay",
    "audit_log_export",
}


class MeImportCommitRequest(BaseModel):
    job_id: int
    conflict_strategy: str = Field(default="new_version", pattern="^(reject|rename|new_version|overwrite)$")
    name: Optional[str] = None


class MeExportRequest(BaseModel):
    runtime_task_id: int
    # 统一为一次性导出任务的完整数据（配置/编队/航线/结果/日志/轨迹）。
    export_kind: str = Field(
        default="full_package",
        pattern="^(full_package|mission_package|result_package|config_only)$",
    )
    metrics: Optional[Dict[str, Any]] = None


class MeSaveResultRequest(BaseModel):
    runtime_task_id: int
    name: Optional[str] = None
    metrics: Optional[Dict[str, Any]] = None


def _list_my_assets(
    db: Session,
    user: User,
    *,
    asset_type: Optional[str] = None,
    limit: int = 100,
) -> List[DataAsset]:
    q = db.query(DataAsset).filter(
        DataAsset.owner_id == user.id,
        DataAsset.status != "deleted",
    )
    if not permission_service.is_admin(user):
        # 非管理员强制本人资产；管理员走 /system/data 看全局，这里仍可看自己的
        pass
    if asset_type:
        q = q.filter(DataAsset.asset_type == asset_type)
    else:
        q = q.filter(DataAsset.asset_type.in_(list(USER_ASSET_TYPES)))
    return q.order_by(DataAsset.id.desc()).limit(min(limit, 500)).all()


@router.get("/assets")
def list_my_assets(
    asset_type: Optional[str] = None,
    limit: int = 100,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """我的数据资产目录（模板/配置包/结果包/导出记录）。"""
    rows = _list_my_assets(db, current_user, asset_type=asset_type, limit=limit)
    return [data_asset_service.asset_to_dict(r) for r in rows]


@router.get("/tasks")
def list_my_tasks(
    limit: int = 100,
    offset: int = 0,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission(CLUSTER_TASK_READ)),
):
    """当前用户的集群任务记录列表。"""
    from app.api.v1.cluster import reconcile_stale_cluster_task_records

    reconcile_stale_cluster_task_records(db, current_user.id)
    rows = cluster_record_service.list_by_owner(
        db,
        current_user.id,
        limit=limit,
        offset=offset,
    )
    return [
        cluster_record_service.record_to_dict(r, include_snapshot=False)
        for r in rows
    ]


@router.get("/tasks/{runtime_task_id}")
def get_my_task(
    runtime_task_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission(CLUSTER_TASK_READ)),
):
    record = cluster_record_service.get_by_runtime_task_id(db, runtime_task_id)
    if record is None:
        raise HTTPException(status_code=404, detail="任务记录不存在")
    authorize_resource(
        db,
        current_user,
        permission_code=CLUSTER_TASK_READ,
        owner_id=record.owner_id,
        resource_type="cluster_task",
        resource_id=record.id,
    )
    return cluster_record_service.record_to_dict(record, include_snapshot=True)


@router.get("/tasks/{runtime_task_id}/logs")
def list_my_task_logs(
    runtime_task_id: int,
    limit: int = 200,
    offset: int = 0,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission(CLUSTER_LOG_READ)),
):
    record = cluster_record_service.get_by_runtime_task_id(db, runtime_task_id)
    if record is None:
        raise HTTPException(status_code=404, detail="任务记录不存在")
    authorize_resource(
        db,
        current_user,
        permission_code=CLUSTER_LOG_READ,
        owner_id=record.owner_id,
        resource_type="cluster_task",
        resource_id=record.id,
    )
    logs = cluster_record_service.list_logs(
        db, runtime_task_id, limit=limit, offset=offset
    )
    return [cluster_record_service.log_to_dict(r) for r in logs]


@router.get("/tasks/{runtime_task_id}/telemetry")
def get_my_task_telemetry(
    runtime_task_id: int,
    limit: int = 300,
    stride: int = 1,
    aircraft_id: Optional[str] = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission(CLUSTER_TASK_READ)),
):
    """返回任务运行中录制的飞机轨迹采样（约 1Hz）。"""
    from app.services.cluster_trajectory_service import cluster_trajectory_service

    record = cluster_record_service.get_by_runtime_task_id(db, runtime_task_id)
    if record is None:
        raise HTTPException(status_code=404, detail="任务记录不存在")
    authorize_resource(
        db,
        current_user,
        permission_code=CLUSTER_TASK_READ,
        owner_id=record.owner_id,
        resource_type="cluster_task",
        resource_id=record.id,
    )
    _try_seed_telemetry_from_live_runner(runtime_task_id)
    return cluster_trajectory_service.read_samples(
        runtime_task_id,
        limit=limit,
        stride=stride,
        aircraft_id=aircraft_id,
    )


def _try_seed_telemetry_from_live_runner(runtime_task_id: int) -> None:
    """若磁盘尚无采样，尝试从仍在跑的 runner 拉一帧写入。"""
    from app.services.cluster_trajectory_service import cluster_trajectory_service

    if cluster_trajectory_service.summary(runtime_task_id).get("available"):
        return
    try:
        from app.api.v1 import cluster as cluster_api

        runner = getattr(cluster_api, "_cluster_runner", None)
        if runner is None or not hasattr(runner, "latest_state"):
            return
        state = runner.latest_state(runtime_task_id)
        if not isinstance(state, dict) or not state.get("aircrafts"):
            return
        payload = dict(state)
        payload["runtime_task_id"] = int(runtime_task_id)
        cluster_trajectory_service.record_from_ws_state(runtime_task_id, payload, force=True)
    except Exception:
        return


@router.get("/assets/{asset_id}")
def get_my_asset(
    asset_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    asset = data_asset_service.get_asset(db, asset_id)
    if asset is None or asset.status == "deleted":
        raise HTTPException(status_code=404, detail="数据资产不存在")
    if asset.owner_id != current_user.id and not permission_service.is_admin(current_user):
        raise HTTPException(status_code=403, detail="无权访问该资产")
    return data_asset_service.asset_to_dict(asset)


@router.get("/assets/{asset_id}/download")
def download_my_asset(
    asset_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission(CLUSTER_DATA_EXPORT)),
):
    asset = data_asset_service.get_asset(db, asset_id)
    if asset is None or asset.status == "deleted":
        raise HTTPException(status_code=404, detail="数据资产不存在")
    authorize_resource(
        db,
        current_user,
        CLUSTER_DATA_EXPORT,
        owner_id=asset.owner_id,
        resource_type="data_asset",
        resource_id=asset.id,
    )
    from pathlib import Path

    path = Path(asset.storage_path)
    if not path.exists():
        raise HTTPException(status_code=404, detail="资产文件缺失")
    audit_service.append(
        db,
        user=current_user,
        module="me_data",
        action="asset.download",
        resource_type="data_asset",
        resource_id=asset.id,
        result="success",
        status_code=200,
    )
    return FileResponse(
        path,
        filename=asset.file_name or path.name,
        media_type=asset.content_type or "application/octet-stream",
    )


@router.get("/templates")
def list_my_templates(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission(CLUSTER_TEMPLATE_READ)),
):
    from app.services.cluster_templates import ClusterTemplateStore

    store = ClusterTemplateStore()
    items = store.list_templates(current_user.id)
    return [{"name": i.name, "updated_at": i.updated_at} for i in items]


@router.post("/imports/validate")
async def validate_my_import(
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission(CLUSTER_DATA_IMPORT)),
):
    data = await file.read()
    try:
        result = data_asset_service.validate_import(
            db,
            current_user,
            filename=file.filename or "upload.clusterpkg",
            data=data,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    audit_service.append(
        db,
        user=current_user,
        module="me_data",
        action="import.validate",
        resource_type="data_job",
        resource_id=result.get("job_id"),
        result="success",
        status_code=200,
    )
    return result


@router.post("/imports/commit")
def commit_my_import(
    request: MeImportCommitRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission(CLUSTER_DATA_IMPORT)),
):
    strategy = request.conflict_strategy
    if strategy == "overwrite" and not permission_service.is_admin(current_user):
        raise HTTPException(status_code=403, detail="普通用户不可覆盖导入，请使用 new_version 或 rename")
    try:
        asset = data_asset_service.commit_import(
            db,
            current_user,
            job_id=request.job_id,
            conflict_strategy=strategy,
            name=request.name,
        )
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    audit_service.append(
        db,
        user=current_user,
        module="me_data",
        action="import.commit",
        resource_type="data_asset",
        resource_id=asset.get("id"),
        result="success",
        status_code=200,
        after_data=asset,
    )
    return asset


@router.post("/imports/restore")
async def restore_my_import(
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission(CLUSTER_DATA_IMPORT)),
):
    """把完整数据包还原成一条新的任务记录（配置 / 结果 / 日志 / 轨迹）。"""
    from app.api.v1.cluster import _sync_runtime_task_id_allocator

    data = await file.read()
    try:
        record = cluster_package_service.restore_as_task(
            db,
            current_user,
            filename=file.filename or "upload.clusterpkg",
            data=data,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    # 让内存中的任务号分配器跳过刚导入的记录，避免后续新建任务撞号
    _sync_runtime_task_id_allocator(db)

    audit_service.append(
        db,
        user=current_user,
        module="me_data",
        action="import.restore",
        resource_type="cluster_task",
        resource_id=record.get("runtime_task_id"),
        result="success",
        status_code=200,
        after_data={
            "runtime_task_id": record.get("runtime_task_id"),
            "log_count": record.get("restored_log_count"),
            "telemetry": record.get("restored_telemetry"),
        },
    )
    return record


@router.get("/imports")
def list_my_imports(
    limit: int = 50,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    q = db.query(DataJob).filter(
        DataJob.requested_by == current_user.id,
        DataJob.job_type == "import",
    )
    rows = q.order_by(DataJob.id.desc()).limit(min(limit, 200)).all()
    return [data_asset_service.job_to_dict(r) for r in rows]


@router.post("/exports")
def create_my_export(
    request: MeExportRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission(CLUSTER_DATA_EXPORT)),
):
    record = cluster_record_service.get_by_runtime_task_id(db, request.runtime_task_id)
    if record is None:
        raise HTTPException(status_code=404, detail="任务记录不存在")
    authorize_resource(
        db,
        current_user,
        CLUSTER_DATA_EXPORT,
        owner_id=record.owner_id,
        resource_type="cluster_task",
        resource_id=record.id,
    )
    try:
        asset = cluster_package_service.export_and_register(
            db,
            current_user,
            runtime_task_id=request.runtime_task_id,
            metrics=request.metrics,
        )
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    job = data_asset_service.create_job(
        db,
        job_type="export",
        user=current_user,
        asset_type=asset.get("asset_type"),
        options={"runtime_task_id": request.runtime_task_id, "kind": request.export_kind},
    )
    job.status = "completed"
    job.progress = 1.0
    job.result_asset_id = asset.get("id")
    from datetime import datetime

    job.completed_at = datetime.utcnow()
    db.commit()

    audit_service.append(
        db,
        user=current_user,
        module="me_data",
        action="export.create",
        resource_type="cluster_task",
        resource_id=request.runtime_task_id,
        result="success",
        status_code=200,
        after_data={"asset_id": asset.get("id"), "job_id": job.id},
    )
    return {"asset": asset, "job": data_asset_service.job_to_dict(job)}


@router.get("/exports")
def list_my_exports(
    limit: int = 50,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    q = db.query(DataJob).filter(
        DataJob.requested_by == current_user.id,
        DataJob.job_type == "export",
    )
    rows = q.order_by(DataJob.id.desc()).limit(min(limit, 200)).all()
    return [data_asset_service.job_to_dict(r) for r in rows]


@router.get("/exports/{export_id}/download")
def download_my_export(
    export_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission(CLUSTER_DATA_EXPORT)),
):
    job = db.query(DataJob).filter(DataJob.id == export_id, DataJob.job_type == "export").first()
    if job is None:
        raise HTTPException(status_code=404, detail="导出任务不存在")
    if job.requested_by != current_user.id and not permission_service.is_admin(current_user):
        raise HTTPException(status_code=403, detail="无权下载该导出")
    if not job.result_asset_id:
        raise HTTPException(status_code=404, detail="导出结果尚未生成")
    return download_my_asset(job.result_asset_id, db, current_user)


@router.post("/results/save")
def save_my_result(
    request: MeSaveResultRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission(CLUSTER_RESULT_SAVE)),
):
    record = cluster_record_service.get_by_runtime_task_id(db, request.runtime_task_id)
    if record is None:
        raise HTTPException(status_code=404, detail="任务记录不存在")
    authorize_resource(
        db,
        current_user,
        CLUSTER_RESULT_SAVE,
        owner_id=record.owner_id,
        resource_type="cluster_task",
        resource_id=record.id,
    )
    filename, data, manifest = cluster_package_service.build_package(
        db,
        current_user,
        runtime_task_id=request.runtime_task_id,
        metrics=request.metrics,
        replay_mode=True,
    )
    name = request.name or f"result_{request.runtime_task_id}"
    asset = data_asset_service.register_bytes_asset(
        db,
        current_user,
        name=name,
        asset_type="cluster_result_package",
        data=data,
        file_name=filename.replace(".clusterpkg", "_result.clusterpkg"),
        metadata={**manifest, "saved_as": "result"},
        source_type="result_save",
    )
    audit_service.append(
        db,
        user=current_user,
        module="me_data",
        action="result.save",
        resource_type="cluster_task",
        resource_id=request.runtime_task_id,
        result="success",
        status_code=200,
        after_data={"asset_id": asset.id},
    )
    return data_asset_service.asset_to_dict(asset)


@router.post("/logs/export")
def export_my_task_logs(
    runtime_task_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission(CLUSTER_LOG_EXPORT)),
):
    import io
    import json
    from datetime import datetime

    record = cluster_record_service.get_by_runtime_task_id(db, runtime_task_id)
    if record is None:
        raise HTTPException(status_code=404, detail="任务记录不存在")
    authorize_resource(
        db,
        current_user,
        CLUSTER_LOG_EXPORT,
        owner_id=record.owner_id,
        resource_type="cluster_task",
        resource_id=record.id,
    )
    logs = cluster_record_service.list_logs(db, runtime_task_id, limit=5000)
    lines = [json.dumps(cluster_record_service.log_to_dict(r), ensure_ascii=False) for r in logs]
    payload = ("\n".join(lines) + ("\n" if lines else "")).encode("utf-8")
    asset = data_asset_service.register_bytes_asset(
        db,
        current_user,
        name=f"task_{runtime_task_id}_logs",
        asset_type="audit_log_export",
        data=payload,
        file_name=f"task_{runtime_task_id}_logs_{datetime.utcnow().strftime('%Y%m%d%H%M%S')}.jsonl",
        metadata={"runtime_task_id": runtime_task_id, "count": len(logs)},
        source_type="log_export",
    )
    # fix content type for jsonl
    asset.content_type = "application/x-ndjson"
    db.commit()
    audit_service.append(
        db,
        user=current_user,
        module="me_data",
        action="log.export",
        resource_type="cluster_task",
        resource_id=runtime_task_id,
        result="success",
        status_code=200,
        after_data={"asset_id": asset.id, "count": len(logs)},
    )
    return data_asset_service.asset_to_dict(asset)
