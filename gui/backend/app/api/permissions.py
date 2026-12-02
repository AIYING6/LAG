"""FastAPI 权限依赖与对象级鉴权。"""
from __future__ import annotations

from typing import Callable

from fastapi import Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, get_db
from app.core.permission_codes import DATA_SCOPE_ALL, DATA_SCOPE_ASSIGNED, DATA_SCOPE_OWN
from app.models.user import User
from app.services.permission_service import permission_service


def require_permission(permission_code: str) -> Callable:
    def dependency(
        db: Session = Depends(get_db),
        current_user: User = Depends(get_current_user),
    ) -> User:
        if permission_service.is_admin(current_user):
            return current_user
        if not permission_service.has_permission(db, current_user, permission_code):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"缺少权限：{permission_code}",
            )
        return current_user

    return dependency


def authorize_resource(
    db: Session,
    user: User,
    permission_code: str,
    owner_id: int,
    resource_type: str,
    resource_id: int,
) -> None:
    if permission_service.is_admin(user):
        return

    if not permission_service.has_permission(db, user, permission_code):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"缺少权限：{permission_code}",
        )

    scope = permission_service.resolve_scope(db, user, permission_code)
    if scope == DATA_SCOPE_ALL:
        return
    if scope == DATA_SCOPE_OWN and int(owner_id) == int(user.id):
        return
    if scope == DATA_SCOPE_ASSIGNED and permission_service.is_assigned(
        db, user.id, resource_type, resource_id
    ):
        return

    raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="无权访问该资源")
