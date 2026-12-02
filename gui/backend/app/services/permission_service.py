"""权限解析服务：admin 通配 > 显式拒绝 > 显式允许 > 角色默认 > 默认拒绝。"""
from __future__ import annotations

from datetime import datetime
from typing import Any, Dict, List, Optional

from sqlalchemy.orm import Session

from app.core.permission_codes import (
    DATA_SCOPE_ALL,
    DATA_SCOPE_ASSIGNED,
    DATA_SCOPE_OWN,
    EFFECT_ALLOW,
    EFFECT_DENY,
    PERMISSION_CATALOG,
    SCOPED_PERMISSIONS,
    expand_permission_codes,
)
from app.models.permission import Permission, ResourceAssignment, RolePermission, UserPermission
from app.models.user import User


class PermissionService:
    def get_catalog(self) -> List[Dict[str, str]]:
        return [
            {
                "code": code,
                "module": module,
                "resource": resource,
                "action": action,
                "description": description,
            }
            for code, module, resource, action, description in PERMISSION_CATALOG
        ]

    def is_admin(self, user: User) -> bool:
        return str(getattr(user, "role", "") or "").lower() == "admin"

    def _active_override(
        self,
        db: Session,
        user_id: int,
        permission_id: int,
    ) -> Optional[UserPermission]:
        now = datetime.utcnow()
        row = (
            db.query(UserPermission)
            .filter(
                UserPermission.user_id == user_id,
                UserPermission.permission_id == permission_id,
            )
            .first()
        )
        if row is None:
            return None
        if row.expires_at is not None and row.expires_at <= now:
            return None
        return row

    def resolve_grant(
        self,
        db: Session,
        user: User,
        permission_code: str,
    ) -> Optional[Dict[str, Any]]:
        """返回生效授权 {effect, scope, source}；无权限返回 None。"""
        if self.is_admin(user):
            return {
                "code": permission_code,
                "effect": EFFECT_ALLOW,
                "scope": DATA_SCOPE_ALL,
                "source": "admin_wildcard",
            }

        perm = db.query(Permission).filter(Permission.code == permission_code).first()
        if perm is None:
            return None

        override = self._active_override(db, user.id, perm.id)
        if override is not None:
            if override.effect == EFFECT_DENY:
                return {
                    "code": permission_code,
                    "effect": EFFECT_DENY,
                    "scope": override.data_scope,
                    "source": "user_deny",
                    "granted_by": override.granted_by,
                    "granted_at": override.granted_at,
                    "expires_at": override.expires_at,
                }
            return {
                "code": permission_code,
                "effect": EFFECT_ALLOW,
                "scope": override.data_scope or DATA_SCOPE_OWN,
                "source": "user_allow",
                "granted_by": override.granted_by,
                "granted_at": override.granted_at,
                "expires_at": override.expires_at,
            }

        role_row = (
            db.query(RolePermission)
            .filter(
                RolePermission.role == user.role,
                RolePermission.permission_id == perm.id,
            )
            .first()
        )
        if role_row is not None:
            return {
                "code": permission_code,
                "effect": EFFECT_ALLOW,
                "scope": role_row.data_scope or DATA_SCOPE_OWN,
                "source": "role_default",
            }
        return None

    def has_permission(self, db: Session, user: User, permission_code: str) -> bool:
        for code in expand_permission_codes(permission_code):
            grant = self.resolve_grant(db, user, code)
            if grant and grant.get("effect") == EFFECT_ALLOW:
                return True
        return False

    def resolve_scope(self, db: Session, user: User, permission_code: str) -> Optional[str]:
        # 优先精确码；再尝试别名展开后的任一允许授权
        for code in expand_permission_codes(permission_code):
            grant = self.resolve_grant(db, user, code)
            if grant and grant.get("effect") == EFFECT_ALLOW:
                scope = grant.get("scope") or DATA_SCOPE_OWN
                if permission_code not in SCOPED_PERMISSIONS and code not in SCOPED_PERMISSIONS:
                    return scope
                return scope
        return None

    def get_user_permissions(self, db: Session, user: User) -> List[Dict[str, Any]]:
        if self.is_admin(user):
            return [
                {
                    "code": code,
                    "scope": DATA_SCOPE_ALL,
                    "effect": EFFECT_ALLOW,
                    "source": "admin_wildcard",
                    "description": description,
                }
                for code, _m, _r, _a, description in PERMISSION_CATALOG
            ]

        results: List[Dict[str, Any]] = []
        for code, _m, _r, _a, description in PERMISSION_CATALOG:
            grant = self.resolve_grant(db, user, code)
            if grant and grant.get("effect") == EFFECT_ALLOW:
                results.append(
                    {
                        "code": code,
                        "scope": grant.get("scope") or DATA_SCOPE_OWN,
                        "effect": EFFECT_ALLOW,
                        "source": grant.get("source"),
                        "description": description,
                        "granted_by": grant.get("granted_by"),
                        "granted_at": grant.get("granted_at"),
                        "expires_at": grant.get("expires_at"),
                    }
                )
        return results

    def get_user_permission_detail(self, db: Session, user: User) -> Dict[str, Any]:
        """权限管理页：角色默认 / 单独允许拒绝 / 最终生效。"""
        role_defaults: List[Dict[str, Any]] = []
        overrides: List[Dict[str, Any]] = []
        effective: List[Dict[str, Any]] = []

        if self.is_admin(user):
            effective = self.get_user_permissions(db, user)
            return {
                "user_id": user.id,
                "role": user.role,
                "role_defaults": role_defaults,
                "overrides": overrides,
                "effective": effective,
            }

        role_rows = (
            db.query(RolePermission, Permission)
            .join(Permission, RolePermission.permission_id == Permission.id)
            .filter(RolePermission.role == user.role)
            .all()
        )
        for rp, perm in role_rows:
            role_defaults.append(
                {
                    "code": perm.code,
                    "scope": rp.data_scope,
                    "description": perm.description,
                }
            )

        now = datetime.utcnow()
        user_rows = (
            db.query(UserPermission, Permission)
            .join(Permission, UserPermission.permission_id == Permission.id)
            .filter(UserPermission.user_id == user.id)
            .all()
        )
        for up, perm in user_rows:
            expired = up.expires_at is not None and up.expires_at <= now
            overrides.append(
                {
                    "code": perm.code,
                    "effect": up.effect,
                    "scope": up.data_scope,
                    "granted_by": up.granted_by,
                    "granted_at": up.granted_at,
                    "expires_at": up.expires_at,
                    "expired": expired,
                    "description": perm.description,
                }
            )

        effective = self.get_user_permissions(db, user)
        return {
            "user_id": user.id,
            "role": user.role,
            "role_defaults": role_defaults,
            "overrides": overrides,
            "effective": effective,
        }

    def set_user_permissions(
        self,
        db: Session,
        user: User,
        grants: List[Dict[str, Any]],
        granted_by: User,
    ) -> Dict[str, Any]:
        """全量替换用户单独授权（不改角色默认）。"""
        if self.is_admin(user):
            # 管理员通配，忽略单独授权写入
            return self.get_user_permission_detail(db, user)

        db.query(UserPermission).filter(UserPermission.user_id == user.id).delete()
        for item in grants:
            code = str(item.get("code") or "").strip()
            effect = str(item.get("effect") or EFFECT_ALLOW).strip().lower()
            scope = item.get("scope")
            if effect not in (EFFECT_ALLOW, EFFECT_DENY):
                continue
            perm = db.query(Permission).filter(Permission.code == code).first()
            if perm is None:
                continue
            expires_at = item.get("expires_at")
            if isinstance(expires_at, str) and expires_at:
                try:
                    expires_at = datetime.fromisoformat(expires_at.replace("Z", "+00:00")).replace(tzinfo=None)
                except ValueError:
                    expires_at = None
            elif not expires_at:
                expires_at = None
            db.add(
                UserPermission(
                    user_id=user.id,
                    permission_id=perm.id,
                    effect=effect,
                    data_scope=scope if scope in (DATA_SCOPE_OWN, DATA_SCOPE_ASSIGNED, DATA_SCOPE_ALL) else DATA_SCOPE_OWN,
                    granted_by=granted_by.id,
                    granted_at=datetime.utcnow(),
                    expires_at=expires_at,
                )
            )
        db.commit()
        return self.get_user_permission_detail(db, user)

    def revoke_user_permission(self, db: Session, user: User, permission_code: str) -> None:
        perm = db.query(Permission).filter(Permission.code == permission_code).first()
        if perm is None:
            return
        db.query(UserPermission).filter(
            UserPermission.user_id == user.id,
            UserPermission.permission_id == perm.id,
        ).delete()
        db.commit()

    def is_assigned(
        self,
        db: Session,
        user_id: int,
        resource_type: str,
        resource_id: int,
    ) -> bool:
        now = datetime.utcnow()
        row = (
            db.query(ResourceAssignment)
            .filter(
                ResourceAssignment.resource_type == resource_type,
                ResourceAssignment.resource_id == resource_id,
                ResourceAssignment.assigned_user_id == user_id,
            )
            .first()
        )
        if row is None:
            return False
        if row.expires_at is not None and row.expires_at <= now:
            return False
        return True


permission_service = PermissionService()
