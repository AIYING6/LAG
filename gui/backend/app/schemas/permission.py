"""权限相关 Schema"""
from __future__ import annotations

from datetime import datetime
from typing import List, Optional

from pydantic import BaseModel, Field


class PermissionCatalogItem(BaseModel):
    code: str
    module: str
    resource: str
    action: str
    description: Optional[str] = None


class PermissionGrant(BaseModel):
    code: str
    scope: Optional[str] = "own"
    effect: Optional[str] = "allow"
    source: Optional[str] = None
    description: Optional[str] = None
    granted_by: Optional[int] = None
    granted_at: Optional[datetime] = None
    expires_at: Optional[datetime] = None


class UserPermissionOverrideIn(BaseModel):
    code: str
    effect: str = Field(default="allow", pattern="^(allow|deny)$")
    scope: Optional[str] = Field(default="own", pattern="^(own|assigned|all)$")
    expires_at: Optional[datetime] = None


class UserPermissionDetail(BaseModel):
    user_id: int
    role: str
    role_defaults: List[dict] = Field(default_factory=list)
    overrides: List[dict] = Field(default_factory=list)
    effective: List[PermissionGrant] = Field(default_factory=list)


class UserPermissionsUpdateRequest(BaseModel):
    grants: List[UserPermissionOverrideIn] = Field(default_factory=list)
