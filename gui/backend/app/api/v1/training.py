"""
训练任务API
"""
from typing import List, Optional
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, status, BackgroundTasks
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from app.api.deps import get_db, get_current_user
from app.models.user import User
from app.models.training import TrainingTask, TrainingEpisode, TrainingEpisodeResult, Checkpoint
from app.schemas.training import (
    TaskCreate, TaskResponse, TaskUpdate,
    EpisodeResponse, EpisodeResultResponse, TaskStats,
    LogEntry, CheckpointDetail, RuntimeStatus,
    EvalRenderRequest, EvalRenderStatus,
    TacticsStatsResponse, BattleStatsResponse,
    SimulationStatePayload,
)
from app.services.training_service import TrainingService
from app.api.v1.websocket import broadcast_simulation_state

router = APIRouter()


@router.get("/tasks", response_model=List[TaskResponse])
def list_tasks(
    skip: int = 0,
    limit: int = 50,
    status_filter: Optional[str] = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """获取训练任务列表"""
    query = db.query(TrainingTask).filter(TrainingTask.user_id == current_user.id)
    
    if status_filter:
        query = query.filter(TrainingTask.status == status_filter)
    
    tasks = query.order_by(TrainingTask.created_at.desc()).offset(skip).limit(limit).all()
    return tasks


@router.post("/tasks", response_model=TaskResponse, status_code=status.HTTP_201_CREATED)
def create_task(
    task_in: TaskCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """创建训练任务"""
    service = TrainingService(db)
    task = service.create_task(current_user.id, task_in)
    return task


@router.get("/tasks/{task_id}", response_model=TaskResponse)
def get_task(
    task_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """获取任务详情"""
    task = db.query(TrainingTask).filter(
        TrainingTask.id == task_id,
        TrainingTask.user_id == current_user.id
    ).first()
    
    if not task:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="任务不存在"
        )
    
    return task


@router.put("/tasks/{task_id}", response_model=TaskResponse)
def update_task(
    task_id: int,
    task_update: TaskUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """更新任务配置"""
    task = db.query(TrainingTask).filter(
        TrainingTask.id == task_id,
        TrainingTask.user_id == current_user.id
    ).first()
    
    if not task:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="任务不存在"
        )
    
    if task.status == "running":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="运行中的任务不能修改"
        )
    
    update_data = task_update.model_dump(exclude_unset=True)
    for field, value in update_data.items():
        setattr(task, field, value)
    
    try:
        db.commit()
        db.refresh(task)
    except Exception as e:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"更新任务失败: {str(e)}"
        )
    
    return task


@router.delete("/tasks/{task_id}", response_model=dict)
def delete_task(
    task_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """删除任务"""
    service = TrainingService(db)
    task = db.query(TrainingTask).filter(
        TrainingTask.id == task_id,
        TrainingTask.user_id == current_user.id
    ).first()
    
    if not task:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="任务不存在"
        )
    
    if task.status == "running":
        # 先停止任务
        service.stop_task(task_id)
    
    try:
        db.delete(task)
        db.commit()
    except Exception as e:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"删除任务失败: {str(e)}"
        )
    
    return {"message": "任务已删除"}


@router.post("/tasks/{task_id}/start", response_model=TaskResponse)
def start_task(
    task_id: int,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """启动训练任务"""
    service = TrainingService(db)
    task = service.start_task(task_id, current_user.id, background_tasks)
    return task


@router.post("/tasks/{task_id}/stop", response_model=TaskResponse)
def stop_task(
    task_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """停止训练任务"""
    service = TrainingService(db)
    task = service.stop_task(task_id, current_user.id)
    return task


@router.post("/tasks/{task_id}/pause", response_model=TaskResponse)
def pause_task(
    task_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """暂停训练任务"""
    service = TrainingService(db)
    task = service.pause_task(task_id, current_user.id)
    return task


@router.post("/tasks/{task_id}/resume", response_model=TaskResponse)
def resume_task(
    task_id: int,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """恢复训练任务"""
    service = TrainingService(db)
    task = service.resume_task(task_id, current_user.id, background_tasks)
    return task


@router.get("/tasks/{task_id}/episodes", response_model=List[EpisodeResponse])
def get_task_episodes(
    task_id: int,
    skip: int = 0,
    limit: int = 100,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """获取任务的训练回合数据"""
    task = db.query(TrainingTask).filter(
        TrainingTask.id == task_id,
        TrainingTask.user_id == current_user.id
    ).first()
    
    if not task:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="任务不存在"
        )
    
    episodes = db.query(TrainingEpisode).filter(
        TrainingEpisode.task_id == task_id
    ).order_by(TrainingEpisode.episode_num.desc()).offset(skip).limit(limit).all()
    
    return episodes


@router.get("/tasks/{task_id}/episode-results", response_model=List[EpisodeResultResponse])
def get_task_episode_results(
    task_id: int,
    skip: int = 0,
    limit: int = 100,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """Get per-episode reward/length results for charts."""
    task = db.query(TrainingTask).filter(
        TrainingTask.id == task_id,
        TrainingTask.user_id == current_user.id
    ).first()

    if not task:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="任务不存在",
        )

    results = db.query(TrainingEpisodeResult).filter(
        TrainingEpisodeResult.task_id == task_id
    ).order_by(TrainingEpisodeResult.episode_num.desc()).offset(skip).limit(limit).all()

    return results


@router.get("/tasks/{task_id}/stats", response_model=TaskStats)
def get_task_stats(
    task_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """获取任务统计信息"""
    service = TrainingService(db)
    stats = service.get_task_stats(task_id, current_user.id)
    return stats


# ============================================================
#  Phase 1 新增端点：日志 / 检查点 / 运行时状态
# ============================================================

@router.get("/tasks/{task_id}/logs", response_model=List[LogEntry])
def get_task_logs(
    task_id: int,
    limit: int = 200,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """获取训练日志"""
    service = TrainingService(db)
    return service.get_training_logs(task_id, current_user.id, limit)


@router.get("/tasks/{task_id}/checkpoints", response_model=List[CheckpointDetail])
def get_task_checkpoints(
    task_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """获取检查点列表"""
    service = TrainingService(db)
    return service.get_checkpoints(task_id, current_user.id)


@router.post("/tasks/{task_id}/checkpoints/scan", response_model=List[CheckpointDetail])
def scan_task_checkpoints(
    task_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """手动扫描检查点"""
    service = TrainingService(db)
    return service.scan_checkpoints(task_id, current_user.id)


@router.get("/tasks/{task_id}/checkpoints/{checkpoint_id}/download")
def download_checkpoint(
    task_id: int,
    checkpoint_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """下载检查点文件"""
    # 权限校验
    task = db.query(TrainingTask).filter(
        TrainingTask.id == task_id,
        TrainingTask.user_id == current_user.id
    ).first()
    if not task:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="任务不存在")

    checkpoint = db.query(Checkpoint).filter(
        Checkpoint.id == checkpoint_id,
        Checkpoint.task_id == task_id
    ).first()
    if not checkpoint:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="检查点不存在")

    file_path = Path(checkpoint.file_path)
    if not file_path.exists():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="检查点文件不存在")

    return FileResponse(
        path=str(file_path),
        filename=file_path.name,
        media_type="application/octet-stream",
    )


@router.get("/tasks/{task_id}/status", response_model=RuntimeStatus)
def get_task_runtime_status(
    task_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """获取任务实时运行状态（进程存活、资源使用）"""
    service = TrainingService(db)
    return service.get_task_runtime_status(task_id, current_user.id)


# ============================================================
#  Phase 2 新增端点：评估渲染 / 战术统计 / 战场统计
# ============================================================

@router.post("/tasks/{task_id}/eval-render", response_model=EvalRenderStatus)
def start_eval_render(
    task_id: int,
    request: EvalRenderRequest,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """启动评估渲染，生成ACMI文件"""
    service = TrainingService(db)
    return service.start_eval_render(
        task_id, current_user.id, request, background_tasks
    )


@router.post("/eval-render/direct", response_model=EvalRenderStatus)
def start_direct_eval_render(
    request: EvalRenderRequest,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """启动独立于训练任务的评估渲染。"""
    service = TrainingService(db)
    return service.start_direct_eval_render(
        current_user.id, request, background_tasks
    )


@router.get("/tasks/{task_id}/eval-render/{render_id}", response_model=EvalRenderStatus)
def get_eval_render_status(
    task_id: int,
    render_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """获取评估渲染状态"""
    service = TrainingService(db)
    return service.get_eval_render_status(task_id, current_user.id, render_id)


@router.get("/eval-render/{render_id}", response_model=EvalRenderStatus)
def get_direct_eval_render_status(
    render_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """获取独立评估渲染状态。"""
    service = TrainingService(db)
    return service.get_direct_eval_render_status(current_user.id, render_id)


@router.get("/tasks/{task_id}/eval-render/{render_id}/acmi/{filename}")
def download_acmi_file(
    task_id: int,
    render_id: str,
    filename: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """下载ACMI文件"""
    service = TrainingService(db)
    file_path = service.get_acmi_file_path(
        task_id, current_user.id, render_id, filename
    )
    if not file_path or not file_path.exists():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="ACMI文件不存在"
        )
    return FileResponse(
        path=str(file_path),
        filename=filename,
        media_type="application/octet-stream",
    )


@router.get("/eval-render/{render_id}/acmi/{filename}")
def download_direct_acmi_file(
    render_id: str,
    filename: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """下载独立评估生成的 ACMI 文件。"""
    service = TrainingService(db)
    file_path = service.get_direct_acmi_file_path(
        current_user.id, render_id, filename
    )
    if not file_path or not file_path.exists():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="ACMI文件不存在"
        )
    return FileResponse(
        path=str(file_path),
        filename=filename,
        media_type="application/octet-stream",
    )


@router.get("/tasks/{task_id}/tactics-stats", response_model=TacticsStatsResponse)
def get_tactics_stats(
    task_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """获取战术统计信息"""
    service = TrainingService(db)
    return service.get_tactics_stats(task_id, current_user.id)


@router.get("/tasks/{task_id}/battle-stats", response_model=BattleStatsResponse)
def get_battle_stats(
    task_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """获取战场统计信息"""
    service = TrainingService(db)
    return service.get_battle_stats(task_id, current_user.id)


# ============================================================
#  实时仿真状态广播 API（供训练进程回调）
# ============================================================

@router.post("/tasks/{task_id}/simulation-state")
async def post_simulation_state(
    task_id: int,
    state: SimulationStatePayload,
):
    """接收训练进程推送的仿真状态，广播到 WebSocket
    
    此端点由训练进程调用，无需用户认证（训练进程内部调用）。
    训练进程通过 --task-id 参数获取任务 ID。
    
    Args:
        task_id: 训练任务 ID
        state: 仿真状态数据
    """
    # 转换为字典并广播
    state_dict = state.model_dump()
    await broadcast_simulation_state(task_id, state_dict)
    return {"status": "ok"}


# ============================================================
#  批量操作 API
# ============================================================

from pydantic import BaseModel
from typing import List as ListType


class BatchTaskIds(BaseModel):
    """批量操作请求体"""
    task_ids: ListType[int]


class BatchResult(BaseModel):
    """批量操作结果"""
    success: ListType[int] = []
    failed: ListType[dict] = []


@router.post("/tasks/batch-start", response_model=BatchResult)
def batch_start_tasks(
    body: BatchTaskIds,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """批量启动训练任务"""
    service = TrainingService(db)
    result = BatchResult()
    for tid in body.task_ids:
        try:
            service.start_task(tid, current_user.id, background_tasks)
            result.success.append(tid)
        except HTTPException as e:
            result.failed.append({"task_id": tid, "error": e.detail})
        except Exception as e:
            result.failed.append({"task_id": tid, "error": str(e)})
    return result


@router.post("/tasks/batch-stop", response_model=BatchResult)
def batch_stop_tasks(
    body: BatchTaskIds,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """批量停止训练任务"""
    service = TrainingService(db)
    result = BatchResult()
    for tid in body.task_ids:
        try:
            service.stop_task(tid, current_user.id)
            result.success.append(tid)
        except HTTPException as e:
            result.failed.append({"task_id": tid, "error": e.detail})
        except Exception as e:
            result.failed.append({"task_id": tid, "error": str(e)})
    return result


@router.post("/tasks/batch-delete", response_model=BatchResult)
def batch_delete_tasks(
    body: BatchTaskIds,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """批量删除训练任务（事务保护：全部成功或全部回滚）"""
    result = BatchResult()
    
    # 第一阶段：验证所有任务
    tasks_to_delete = []
    for tid in body.task_ids:
        task = db.query(TrainingTask).filter(
            TrainingTask.id == tid,
            TrainingTask.user_id == current_user.id,
        ).first()
        if not task:
            result.failed.append({"task_id": tid, "error": "任务不存在"})
            continue
        if task.status in ("running", "starting"):
            result.failed.append({"task_id": tid, "error": "运行中的任务不能删除"})
            continue
        tasks_to_delete.append((tid, task))
    
    # 第二阶段：在单个事务中删除所有验证通过的任务
    if tasks_to_delete:
        try:
            for tid, task in tasks_to_delete:
                db.query(TrainingEpisode).filter(TrainingEpisode.task_id == tid).delete()
                db.query(Checkpoint).filter(Checkpoint.task_id == tid).delete()
                db.delete(task)
                result.success.append(tid)
            db.commit()
        except Exception as e:
            db.rollback()
            # 全部回滚：将已标记成功的移到失败
            for tid in result.success:
                result.failed.append({"task_id": tid, "error": f"事务回滚: {str(e)}"})
            result.success.clear()
    
    return result
