"""
训练任务安全兜底路由

该模块用于在历史脏数据或响应模型不兼容时，优先提供不触发 Pydantic 响应校验的训练任务列表接口。
"""
from datetime import datetime
from typing import Optional

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, get_db
from app.models.training import TrainingTask
from app.models.user import User

router = APIRouter()


def _serialize_task(task: TrainingTask) -> dict:
    created_at = task.created_at or datetime.utcnow()
    updated_at = task.updated_at or created_at
    return {
        "id": task.id,
        "name": task.name,
        "description": task.description,
        "status": task.status,
        "algorithm": task.algorithm,
        "scenario_id": task.scenario_id,
        "config": task.config,
        "total_episodes": int(task.total_episodes or 0),
        "current_episode": int(task.current_episode or 0),
        "progress_percent": float(task.progress_percent or 0.0),
        "best_reward": task.best_reward,
        "avg_reward": task.avg_reward,
        "win_rate": task.win_rate,
        "checkpoint_path": task.checkpoint_path,
        "error_message": task.error_message,
        "started_at": task.started_at,
        "finished_at": task.finished_at,
        "created_at": created_at,
        "updated_at": updated_at,
    }


@router.get("/tasks")
def list_tasks(
    skip: int = 0,
    limit: int = 50,
    status_filter: Optional[str] = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    query = db.query(TrainingTask).filter(TrainingTask.user_id == current_user.id)
    if status_filter:
        query = query.filter(TrainingTask.status == status_filter)
    tasks = query.order_by(TrainingTask.created_at.desc()).offset(skip).limit(limit).all()
    return [_serialize_task(task) for task in tasks]
