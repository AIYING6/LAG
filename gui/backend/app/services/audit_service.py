"""审计日志服务（只追加）。"""
from __future__ import annotations

import json
from datetime import datetime
from typing import Any, Dict, List, Optional

from sqlalchemy.orm import Session

from app.models.audit import AuditLog
from app.models.user import User


def _to_json(data: Any) -> Optional[str]:
    if data is None:
        return None
    try:
        return json.dumps(data, ensure_ascii=False, default=str)
    except Exception:
        return str(data)


class AuditService:
    def append(
        self,
        db: Session,
        *,
        user: Optional[User] = None,
        user_id: Optional[int] = None,
        username: Optional[str] = None,
        module: str,
        action: str,
        resource_type: Optional[str] = None,
        resource_id: Optional[Any] = None,
        request_method: Optional[str] = None,
        request_path: Optional[str] = None,
        request_id: Optional[str] = None,
        correlation_id: Optional[str] = None,
        result: str = "success",
        status_code: Optional[int] = None,
        ip_address: Optional[str] = None,
        user_agent: Optional[str] = None,
        before_data: Any = None,
        after_data: Any = None,
        commit: bool = True,
    ) -> AuditLog:
        row = AuditLog(
            user_id=user.id if user is not None else user_id,
            username=(user.username if user is not None else username),
            module=module,
            action=action,
            resource_type=resource_type,
            resource_id=str(resource_id) if resource_id is not None else None,
            request_method=request_method,
            request_path=request_path,
            request_id=request_id,
            correlation_id=correlation_id,
            result=result,
            status_code=status_code,
            ip_address=ip_address,
            user_agent=user_agent,
            before_data=_to_json(before_data),
            after_data=_to_json(after_data),
            created_at=datetime.utcnow(),
        )
        db.add(row)
        if commit:
            db.commit()
            db.refresh(row)
        else:
            db.flush()
        return row

    def list_logs(
        self,
        db: Session,
        *,
        user_id: Optional[int] = None,
        module: Optional[str] = None,
        action: Optional[str] = None,
        resource_type: Optional[str] = None,
        result: Optional[str] = None,
        start: Optional[datetime] = None,
        end: Optional[datetime] = None,
        keyword: Optional[str] = None,
        limit: int = 100,
        offset: int = 0,
    ) -> List[AuditLog]:
        q = db.query(AuditLog)
        if user_id is not None:
            q = q.filter(AuditLog.user_id == user_id)
        if module:
            q = q.filter(AuditLog.module == module)
        if action:
            q = q.filter(AuditLog.action == action)
        if resource_type:
            q = q.filter(AuditLog.resource_type == resource_type)
        if result:
            q = q.filter(AuditLog.result == result)
        if start is not None:
            q = q.filter(AuditLog.created_at >= start)
        if end is not None:
            q = q.filter(AuditLog.created_at <= end)
        if keyword:
            like = f"%{keyword}%"
            q = q.filter(
                (AuditLog.username.ilike(like))
                | (AuditLog.action.ilike(like))
                | (AuditLog.request_path.ilike(like))
                | (AuditLog.resource_id.ilike(like))
            )
        return q.order_by(AuditLog.id.desc()).offset(offset).limit(min(limit, 1000)).all()

    def to_dict(self, row: AuditLog) -> Dict[str, Any]:
        return {
            "id": row.id,
            "user_id": row.user_id,
            "username": row.username,
            "module": row.module,
            "action": row.action,
            "resource_type": row.resource_type,
            "resource_id": row.resource_id,
            "request_method": row.request_method,
            "request_path": row.request_path,
            "request_id": row.request_id,
            "correlation_id": row.correlation_id,
            "result": row.result,
            "status_code": row.status_code,
            "ip_address": row.ip_address,
            "user_agent": row.user_agent,
            "before_data": row.before_data,
            "after_data": row.after_data,
            "created_at": row.created_at.isoformat() if row.created_at else None,
        }


audit_service = AuditService()
