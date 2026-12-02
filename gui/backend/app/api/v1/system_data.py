"""数据资产管理 API"""
from __future__ import annotations

from typing import Any, Dict, Optional

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile, status
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, get_db, get_current_active_admin
from app.api.permissions import authorize_resource, require_permission
from app.core.permission_codes import (
    CLUSTER_DATA_EXPORT,
    SYSTEM_DATA_DELETE,
    SYSTEM_DATA_EXPORT,
    SYSTEM_DATA_IMPORT,
    SYSTEM_DATA_READ,
)
from app.models.user import User
from app.models.permission import ResourceAssignment
from app.services.audit_service import audit_service
from app.services.cluster_package_service import cluster_package_service
from app.services.data_asset_service import data_asset_service
from app.services.permission_service import permission_service

router = APIRouter()


class ImportCommitRequest(BaseModel):
    job_id: int
    conflict_strategy: str = Field(default="reject", pattern="^(reject|rename|new_version|overwrite)$")
    name: Optional[str] = None


class ExportRequest(BaseModel):
    runtime_task_id: Optional[int] = None
    asset_id: Optional[int] = None
    asset_type: str = "cluster_mission_package"
    metrics: Optional[Dict[str, Any]] = None


class AssetAssignmentsRequest(BaseModel):
    user_ids: list[int] = Field(default_factory=list)


@router.get("/assets")
def list_assets(
    asset_type: Optional[str] = None,
    limit: int = 100,
    offset: int = 0,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission(SYSTEM_DATA_READ)),
):
    rows = data_asset_service.list_assets(
        db, current_user, asset_type=asset_type, limit=limit, offset=offset
    )
    return [data_asset_service.asset_to_dict(r) for r in rows]


@router.get("/assets/{asset_id}")
def get_asset(
    asset_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission(SYSTEM_DATA_READ)),
):
    asset = data_asset_service.get_asset(db, asset_id)
    if asset is None or asset.status == "deleted":
        raise HTTPException(status_code=404, detail="数据资产不存在")
    authorize_resource(
        db,
        current_user,
        SYSTEM_DATA_READ,
        owner_id=asset.owner_id,
        resource_type="data_asset",
        resource_id=asset.id,
    )
    return data_asset_service.asset_to_dict(asset)


@router.get("/assets/{asset_id}/download")
def download_asset(
    asset_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission(SYSTEM_DATA_EXPORT)),
):
    asset = data_asset_service.get_asset(db, asset_id)
    if asset is None or asset.status == "deleted":
        raise HTTPException(status_code=404, detail="数据资产不存在")
    authorize_resource(
        db,
        current_user,
        SYSTEM_DATA_EXPORT,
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
        module="system",
        action="data.download",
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


@router.delete("/assets/{asset_id}")
def delete_asset(
    asset_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission(SYSTEM_DATA_DELETE)),
):
    asset = data_asset_service.get_asset(db, asset_id)
    if asset is None or asset.status == "deleted":
        raise HTTPException(status_code=404, detail="数据资产不存在")
    authorize_resource(
        db,
        current_user,
        SYSTEM_DATA_DELETE,
        owner_id=asset.owner_id,
        resource_type="data_asset",
        resource_id=asset.id,
    )
    data_asset_service.delete_asset(db, asset)
    audit_service.append(
        db,
        user=current_user,
        module="system",
        action="data.delete",
        resource_type="data_asset",
        resource_id=asset_id,
        result="success",
        status_code=200,
    )
    return {"deleted": True, "asset_id": asset_id}


@router.get("/assets/{asset_id}/assignments")
def get_asset_assignments(
    asset_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission(SYSTEM_DATA_READ)),
):
    """查看资产被分配给哪些成员；仅管理员可查看完整共享名单。"""
    asset = data_asset_service.get_asset(db, asset_id)
    if asset is None or asset.status == "deleted":
        raise HTTPException(status_code=404, detail="数据资产不存在")
    authorize_resource(db, current_user, SYSTEM_DATA_READ, asset.owner_id, "data_asset", asset.id)
    if not permission_service.is_admin(current_user):
        return {"asset_id": asset.id, "assignments": []}
    rows = (
        db.query(ResourceAssignment, User)
        .join(User, User.id == ResourceAssignment.assigned_user_id)
        .filter(ResourceAssignment.resource_type == "data_asset", ResourceAssignment.resource_id == asset.id)
        .order_by(User.username.asc())
        .all()
    )
    return {"asset_id": asset.id, "assignments": [{"user_id": u.id, "username": u.username, "expires_at": r.expires_at.isoformat() if r.expires_at else None} for r, u in rows]}


@router.put("/assets/{asset_id}/assignments")
def update_asset_assignments(
    asset_id: int,
    request: AssetAssignmentsRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_admin),
):
    """管理员维护资产共享对象，供 assigned 数据范围生效。"""
    asset = data_asset_service.get_asset(db, asset_id)
    if asset is None or asset.status == "deleted":
        raise HTTPException(status_code=404, detail="数据资产不存在")
    user_ids = sorted(set(int(item) for item in request.user_ids))
    existing_users = {row.id for row in db.query(User.id).filter(User.id.in_(user_ids)).all()} if user_ids else set()
    missing = set(user_ids) - existing_users
    if missing:
        raise HTTPException(status_code=400, detail=f"用户不存在: {sorted(missing)}")
    before = [row.assigned_user_id for row in db.query(ResourceAssignment).filter(ResourceAssignment.resource_type == "data_asset", ResourceAssignment.resource_id == asset.id).all()]
    db.query(ResourceAssignment).filter(ResourceAssignment.resource_type == "data_asset", ResourceAssignment.resource_id == asset.id).delete()
    for user_id in user_ids:
        db.add(ResourceAssignment(resource_type="data_asset", resource_id=asset.id, assigned_user_id=user_id, assigned_by=current_user.id))
    db.commit()
    audit_service.append(db, user=current_user, module="system", action="data.assign", resource_type="data_asset", resource_id=asset.id, result="success", status_code=200, before_data={"user_ids": before}, after_data={"user_ids": user_ids})
    return {"asset_id": asset.id, "user_ids": user_ids}


@router.post("/imports/validate")
async def validate_import(
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission(SYSTEM_DATA_IMPORT)),
):
    data = await file.read()
    try:
        result = data_asset_service.validate_import(
            db, current_user, filename=file.filename or "upload.clusterpkg", data=data
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    audit_service.append(
        db,
        user=current_user,
        module="system",
        action="data.import.validate",
        resource_type="data_job",
        resource_id=result.get("job_id"),
        result="success",
        status_code=200,
        after_data={"checksum": result.get("checksum_sha256")},
    )
    return result


@router.post("/imports/commit")
def commit_import(
    request: ImportCommitRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission(SYSTEM_DATA_IMPORT)),
):
    try:
        asset = data_asset_service.commit_import(
            db,
            current_user,
            job_id=request.job_id,
            conflict_strategy=request.conflict_strategy,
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
        module="system",
        action="data.import.commit",
        resource_type="data_asset",
        resource_id=asset.get("id"),
        result="success",
        status_code=200,
        after_data=asset,
    )
    return asset


@router.post("/exports")
def export_data(
    request: ExportRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    # 集群任务数据允许由拥有 cluster.data.export 的操作员导出，不能在依赖层提前拦截。
    if not permission_service.is_admin(current_user) and not (
        permission_service.has_permission(db, current_user, SYSTEM_DATA_EXPORT)
        or permission_service.has_permission(db, current_user, CLUSTER_DATA_EXPORT)
    ):
        raise HTTPException(status_code=403, detail="缺少权限：system.data.export 或 cluster.data.export")
    if request.runtime_task_id is not None:
        # cluster package export also accepts cluster.data.export for non-admin operators
        if not permission_service.is_admin(current_user):
            if not permission_service.has_permission(db, current_user, CLUSTER_DATA_EXPORT):
                if not permission_service.has_permission(db, current_user, SYSTEM_DATA_EXPORT):
                    raise HTTPException(status_code=403, detail="缺少权限：cluster.data.export")
        from app.services.cluster_record_service import cluster_record_service

        record = cluster_record_service.get_by_runtime_task_id(db, request.runtime_task_id)
        if record is None:
            raise HTTPException(status_code=404, detail="任务记录不存在")
        authorize_resource(
            db,
            current_user,
            CLUSTER_DATA_EXPORT if permission_service.has_permission(db, current_user, CLUSTER_DATA_EXPORT) else SYSTEM_DATA_EXPORT,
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
        audit_service.append(
            db,
            user=current_user,
            module="system",
            action="data.export",
            resource_type="cluster_task",
            resource_id=request.runtime_task_id,
            result="success",
            status_code=200,
            after_data={"asset_id": asset.get("id")},
        )
        return asset

    raise HTTPException(status_code=400, detail="请提供 runtime_task_id")


@router.get("/jobs")
def list_jobs(
    limit: int = 100,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission(SYSTEM_DATA_READ)),
):
    from app.models.system_data import DataJob

    q = db.query(DataJob)
    if not permission_service.is_admin(current_user):
        q = q.filter(DataJob.requested_by == current_user.id)
    rows = q.order_by(DataJob.id.desc()).limit(min(limit, 500)).all()
    return [data_asset_service.job_to_dict(r) for r in rows]


@router.get("/jobs/{job_id}")
def get_job(
    job_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission(SYSTEM_DATA_READ)),
):
    from app.models.system_data import DataJob

    job = db.query(DataJob).filter(DataJob.id == job_id).first()
    if job is None:
        raise HTTPException(status_code=404, detail="任务不存在")
    if job.requested_by != current_user.id and not permission_service.is_admin(current_user):
        raise HTTPException(status_code=403, detail="无权查看该任务")
    return data_asset_service.job_to_dict(job)


@router.post("/packages/verify")
async def verify_cluster_package(
    file: UploadFile = File(...),
    current_user: User = Depends(require_permission(SYSTEM_DATA_READ)),
):
    data = await file.read()
    try:
        return cluster_package_service.verify_package(data)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
