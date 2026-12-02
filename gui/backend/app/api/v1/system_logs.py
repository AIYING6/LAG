"""系统日志与审计 API"""
from __future__ import annotations

from datetime import datetime
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.api.deps import get_db
from app.api.permissions import require_permission
from app.core.permission_codes import (
    SYSTEM_LOG_DELETE,
    SYSTEM_LOG_EXPORT,
    SYSTEM_LOG_MANAGE,
    SYSTEM_LOG_READ,
)
from app.models.cluster_record import ClusterTaskLog
from app.models.user import User
from app.services.audit_service import audit_service
from app.services.system_log_service import system_log_service

router = APIRouter()


class LogExportRequest(BaseModel):
    file_ids: Optional[List[str]] = None


class LogSettingsUpdate(BaseModel):
    retention_days: int = Field(default=30, ge=1, le=3650)
    archive_enabled: bool = True


@router.get("/logs/files")
def list_log_files(
    current_user: User = Depends(require_permission(SYSTEM_LOG_READ)),
):
    return system_log_service.list_files()


@router.get("/logs/files/{file_id}")
def get_log_file(
    file_id: str,
    keyword: Optional[str] = None,
    level: Optional[str] = None,
    limit: int = 200,
    offset: int = 0,
    current_user: User = Depends(require_permission(SYSTEM_LOG_READ)),
):
    try:
        return system_log_service.read_file(
            file_id, keyword=keyword, level=level, limit=limit, offset=offset
        )
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/logs/files/{file_id}/download")
def download_log_file(
    file_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission(SYSTEM_LOG_EXPORT)),
):
    try:
        name, data, media = system_log_service.download_bytes(file_id)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    audit_service.append(
        db,
        user=current_user,
        module="system",
        action="log.download",
        resource_type="system_log",
        resource_id=name,
        result="success",
        status_code=200,
    )
    return Response(
        content=data,
        media_type=media,
        headers={"Content-Disposition": f'attachment; filename="{name}"'},
    )


@router.post("/logs/export")
def export_logs(
    request: LogExportRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission(SYSTEM_LOG_EXPORT)),
):
    name, data = system_log_service.export_zip(request.file_ids)
    audit_service.append(
        db,
        user=current_user,
        module="system",
        action="log.export",
        resource_type="system_log",
        resource_id=name,
        result="success",
        status_code=200,
        after_data={"file_ids": request.file_ids},
    )
    return Response(
        content=data,
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="{name}"'},
    )


@router.post("/logs/archive")
def archive_logs(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission(SYSTEM_LOG_MANAGE)),
):
    settings = system_log_service.get_settings_dict(db)
    result = system_log_service.archive_old(settings["retention_days"])
    audit_service.append(
        db,
        user=current_user,
        module="system",
        action="log.archive",
        resource_type="system_log",
        result="success",
        status_code=200,
        after_data=result,
    )
    return result


@router.delete("/logs/files/{file_id}")
def delete_log_file(
    file_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission(SYSTEM_LOG_DELETE)),
):
    try:
        system_log_service.delete_file(file_id)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    audit_service.append(
        db,
        user=current_user,
        module="system",
        action="log.delete",
        resource_type="system_log",
        resource_id=file_id,
        result="success",
        status_code=200,
    )
    return {"deleted": True, "file_id": file_id}


@router.get("/audit-logs")
def list_audit_logs(
    user_id: Optional[int] = None,
    module: Optional[str] = None,
    action: Optional[str] = None,
    resource_type: Optional[str] = None,
    result: Optional[str] = None,
    keyword: Optional[str] = None,
    limit: int = 100,
    offset: int = 0,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission(SYSTEM_LOG_READ)),
):
    rows = audit_service.list_logs(
        db,
        user_id=user_id,
        module=module,
        action=action,
        resource_type=resource_type,
        result=result,
        keyword=keyword,
        limit=limit,
        offset=offset,
    )
    return [audit_service.to_dict(r) for r in rows]


@router.post("/audit-logs/export")
def export_audit_logs(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission(SYSTEM_LOG_EXPORT)),
):
    rows = audit_service.list_logs(db, limit=5000)
    import csv
    import io

    buf = io.StringIO()
    writer = csv.DictWriter(
        buf,
        fieldnames=[
            "id",
            "user_id",
            "username",
            "module",
            "action",
            "resource_type",
            "resource_id",
            "result",
            "status_code",
            "created_at",
        ],
    )
    writer.writeheader()
    for row in rows:
        d = audit_service.to_dict(row)
        writer.writerow({k: d.get(k) for k in writer.fieldnames})
    data = buf.getvalue().encode("utf-8")
    audit_service.append(
        db,
        user=current_user,
        module="system",
        action="audit.export",
        resource_type="audit_log",
        result="success",
        status_code=200,
        after_data={"count": len(rows)},
    )
    return Response(
        content=data,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="audit_logs.csv"'},
    )


@router.get("/cluster-task-logs")
def list_cluster_task_logs(
    task_id: Optional[int] = None,
    keyword: Optional[str] = None,
    limit: int = 200,
    offset: int = 0,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission(SYSTEM_LOG_READ)),
):
    q = db.query(ClusterTaskLog)
    if task_id is not None:
        q = q.filter(ClusterTaskLog.runtime_task_id == int(task_id))
    if keyword:
        like = f"%{keyword}%"
        q = q.filter(
            (ClusterTaskLog.message.ilike(like))
            | (ClusterTaskLog.action.ilike(like))
            | (ClusterTaskLog.correlation_id.ilike(like))
        )
    rows = q.order_by(ClusterTaskLog.id.desc()).offset(offset).limit(min(limit, 1000)).all()
    from app.services.cluster_record_service import cluster_record_service

    return [cluster_record_service.log_to_dict(r) for r in rows]


@router.get("/log-settings")
def get_log_settings(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission(SYSTEM_LOG_READ)),
):
    return system_log_service.get_settings_dict(db)


@router.put("/log-settings")
def update_log_settings(
    request: LogSettingsUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission(SYSTEM_LOG_MANAGE)),
):
    before = system_log_service.get_settings_dict(db)
    after = system_log_service.update_settings(
        db,
        retention_days=request.retention_days,
        archive_enabled=request.archive_enabled,
        updated_by=current_user.id,
    )
    audit_service.append(
        db,
        user=current_user,
        module="system",
        action="log.settings.update",
        resource_type="log_settings",
        result="success",
        status_code=200,
        before_data=before,
        after_data=after,
    )
    return after
