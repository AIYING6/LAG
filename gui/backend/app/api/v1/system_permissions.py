"""系统权限管理 API"""
from __future__ import annotations

from typing import List

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, get_db
from app.api.permissions import require_permission
from app.core.permission_codes import SYSTEM_PERMISSION_READ, SYSTEM_PERMISSION_WRITE
from app.models.audit import AuditLog
from app.models.user import User
from app.schemas.permission import (
    PermissionCatalogItem,
    PermissionGrant,
    UserPermissionDetail,
    UserPermissionsUpdateRequest,
)
from app.services.audit_service import audit_service
from app.services.permission_service import permission_service

router = APIRouter()


@router.get("/catalog", response_model=List[PermissionCatalogItem])
def get_permission_catalog(
    current_user: User = Depends(require_permission(SYSTEM_PERMISSION_READ)),
):
    return permission_service.get_catalog()


@router.get("/users/{user_id}", response_model=UserPermissionDetail)
def get_user_permissions(
    user_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission(SYSTEM_PERMISSION_READ)),
):
    user = db.query(User).filter(User.id == user_id).first()
    if user is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="用户不存在")
    detail = permission_service.get_user_permission_detail(db, user)
    return UserPermissionDetail(**detail)


@router.put("/users/{user_id}", response_model=UserPermissionDetail)
def update_user_permissions(
    user_id: int,
    request: UserPermissionsUpdateRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission(SYSTEM_PERMISSION_WRITE)),
):
    user = db.query(User).filter(User.id == user_id).first()
    if user is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="用户不存在")
    before = permission_service.get_user_permission_detail(db, user)
    grants = [g.model_dump() for g in request.grants]
    detail = permission_service.set_user_permissions(db, user, grants, current_user)
    audit_service.append(
        db,
        user=current_user,
        module="system",
        action="permission.update",
        resource_type="user",
        resource_id=user_id,
        result="success",
        status_code=200,
        before_data={"overrides": before.get("overrides")},
        after_data={"overrides": detail.get("overrides")},
    )
    return UserPermissionDetail(**detail)


@router.delete("/users/{user_id}/{permission_code}")
def revoke_user_permission(
    user_id: int,
    permission_code: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission(SYSTEM_PERMISSION_WRITE)),
):
    user = db.query(User).filter(User.id == user_id).first()
    if user is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="用户不存在")
    permission_service.revoke_user_permission(db, user, permission_code)
    audit_service.append(
        db,
        user=current_user,
        module="system",
        action="permission.revoke",
        resource_type="user",
        resource_id=user_id,
        result="success",
        status_code=200,
        after_data={"permission_code": permission_code},
    )
    return {"ok": True, "permission_code": permission_code}


@router.get("/history")
def permission_history(
    limit: int = 100,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission(SYSTEM_PERMISSION_READ)),
):
    rows = (
        db.query(AuditLog)
        .filter(AuditLog.module == "system", AuditLog.action.like("permission.%"))
        .order_by(AuditLog.id.desc())
        .limit(min(limit, 500))
        .all()
    )
    return [audit_service.to_dict(r) for r in rows]


@router.get("/me", response_model=List[PermissionGrant])
def get_my_permissions_alias(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """兼容别名。前端应优先使用 /auth/me/permissions（无需额外权限）。"""
    return permission_service.get_user_permissions(db, current_user)
