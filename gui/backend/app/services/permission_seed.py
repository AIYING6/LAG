"""权限字典与角色默认权限初始化。"""
from __future__ import annotations

from loguru import logger
from sqlalchemy.orm import Session

from app.core.permission_codes import PERMISSION_CATALOG, ROLE_DEFAULT_PERMISSIONS
from app.models.permission import Permission, RolePermission


def seed_permissions(db: Session) -> None:
    """幂等写入权限目录与角色默认矩阵。"""
    code_to_id = {}
    for code, module, resource, action, description in PERMISSION_CATALOG:
        row = db.query(Permission).filter(Permission.code == code).first()
        if row is None:
            row = Permission(
                code=code,
                module=module,
                resource=resource,
                action=action,
                description=description,
            )
            db.add(row)
            db.flush()
        else:
            row.module = module
            row.resource = resource
            row.action = action
            row.description = description
        code_to_id[code] = row.id

    for role, grants in ROLE_DEFAULT_PERMISSIONS.items():
        for code, scope in grants:
            perm_id = code_to_id.get(code)
            if perm_id is None:
                continue
            existing = (
                db.query(RolePermission)
                .filter(
                    RolePermission.role == role,
                    RolePermission.permission_id == perm_id,
                )
                .first()
            )
            if existing is None:
                db.add(
                    RolePermission(
                        role=role,
                        permission_id=perm_id,
                        data_scope=scope,
                    )
                )
            else:
                existing.data_scope = scope

    db.commit()
    logger.info("权限字典与角色默认权限已初始化")
