"""
仪表盘 API — 提供聚合统计和系统性能指标
"""
from datetime import datetime, timedelta
from typing import Dict, Any, List, Optional

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy.orm import Session
from sqlalchemy import func, text

from app.api.deps import get_db, get_current_user
from app.models.user import User
from app.models.training import TrainingTask
from app.api.v1.websocket import manager as training_ws_manager
from app.api.v1.websocket import global_stream, battlefield_manager, formation_manager

router = APIRouter()


# ==================== Schema ====================

class DashboardStats(BaseModel):
    """仪表盘统计数据"""
    total_tasks: int = 0
    running_tasks: int = 0
    completed_tasks: int = 0
    failed_tasks: int = 0
    pending_tasks: int = 0
    cancelled_tasks: int = 0
    paused_tasks: int = 0
    success_rate: float = 0.0
    trend_data: List[Dict[str, Any]] = []  # 7天趋势
    status_distribution: List[Dict[str, Any]] = []


class SystemMetrics(BaseModel):
    """系统性能指标"""
    cpu_percent: float = 0.0
    memory_percent: float = 0.0
    memory_used_gb: float = 0.0
    memory_total_gb: float = 0.0
    disk_percent: float = 0.0
    disk_used_gb: float = 0.0
    disk_total_gb: float = 0.0
    gpu_percent: Optional[float] = None
    gpu_memory_percent: Optional[float] = None
    gpu_name: Optional[str] = None
    process_count: int = 0
    boot_time: Optional[str] = None


class ServiceStatus(BaseModel):
    """服务状态"""
    status: str
    detail: Optional[str] = None
    connections: Optional[int] = None


class SystemStatus(BaseModel):
    """系统状态汇总"""
    system: ServiceStatus
    database: ServiceStatus
    websocket: ServiceStatus


# ==================== API ====================

@router.get("/stats", response_model=DashboardStats)
def get_dashboard_stats(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """获取仪表盘聚合统计（服务端计算，替代前端全量拉取）"""
    user_id = current_user.id

    # 按状态统计
    status_counts = (
        db.query(TrainingTask.status, func.count(TrainingTask.id))
        .filter(TrainingTask.user_id == user_id)
        .group_by(TrainingTask.status)
        .all()
    )
    counts: Dict[str, int] = {s: c for s, c in status_counts}
    total = sum(counts.values())
    completed = counts.get("completed", 0)
    failed = counts.get("failed", 0)
    running = counts.get("running", 0)
    pending = counts.get("pending", 0)
    cancelled = counts.get("cancelled", 0)
    paused = counts.get("paused", 0)

    success_rate = round(completed / total * 100, 1) if total > 0 else 0.0

    # 7天趋势数据
    now = datetime.utcnow()
    trend_data = []
    for i in range(6, -1, -1):
        day_start = (now - timedelta(days=i)).replace(hour=0, minute=0, second=0, microsecond=0)
        day_end = day_start + timedelta(days=1)

        day_total = (
            db.query(func.count(TrainingTask.id))
            .filter(
                TrainingTask.user_id == user_id,
                TrainingTask.created_at >= day_start,
                TrainingTask.created_at < day_end,
            )
            .scalar()
        ) or 0

        day_completed = (
            db.query(func.count(TrainingTask.id))
            .filter(
                TrainingTask.user_id == user_id,
                TrainingTask.created_at >= day_start,
                TrainingTask.created_at < day_end,
                TrainingTask.status == "completed",
            )
            .scalar()
        ) or 0

        trend_data.append({
            "date": day_start.strftime("%m/%d"),
            "tasks": day_total,
            "completed": day_completed,
        })

    # 状态分布
    status_distribution = [
        {"name": "运行中", "value": running, "color": "#22C55E"},
        {"name": "已完成", "value": completed, "color": "#3B82F6"},
        {"name": "失败", "value": failed, "color": "#EF4444"},
        {"name": "等待中", "value": pending, "color": "#9CA3AF"},
        {"name": "已取消", "value": cancelled, "color": "#6B7280"},
        {"name": "已暂停", "value": paused, "color": "#EAB308"},
    ]
    # 过滤掉值为0的
    status_distribution = [d for d in status_distribution if d["value"] > 0]

    return DashboardStats(
        total_tasks=total,
        running_tasks=running,
        completed_tasks=completed,
        failed_tasks=failed,
        pending_tasks=pending,
        cancelled_tasks=cancelled,
        paused_tasks=paused,
        success_rate=success_rate,
        trend_data=trend_data,
        status_distribution=status_distribution,
    )


@router.get("/system-metrics", response_model=SystemMetrics)
def get_system_metrics(
    current_user: User = Depends(get_current_user),
):
    """获取系统真实性能指标（CPU/内存/磁盘/GPU）"""
    metrics = SystemMetrics()

    try:
        import psutil

        # CPU
        metrics.cpu_percent = psutil.cpu_percent(interval=0.3)

        # 内存
        mem = psutil.virtual_memory()
        metrics.memory_percent = mem.percent
        metrics.memory_used_gb = round(mem.used / (1024 ** 3), 2)
        metrics.memory_total_gb = round(mem.total / (1024 ** 3), 2)

        # 磁盘（项目所在盘）
        try:
            from app.core.config import settings
            disk = psutil.disk_usage(str(settings.PROJECT_ROOT))
            metrics.disk_percent = disk.percent
            metrics.disk_used_gb = round(disk.used / (1024 ** 3), 2)
            metrics.disk_total_gb = round(disk.total / (1024 ** 3), 2)
        except Exception:
            pass

        # 进程数
        metrics.process_count = len(psutil.pids())

        # 启动时间
        metrics.boot_time = datetime.fromtimestamp(psutil.boot_time()).isoformat()

    except ImportError:
        pass

    # GPU（best effort）
    try:
        import pynvml
        pynvml.nvmlInit()
        handle = pynvml.nvmlDeviceGetHandleByIndex(0)
        util = pynvml.nvmlDeviceGetUtilizationRates(handle)
        mem_info = pynvml.nvmlDeviceGetMemoryInfo(handle)
        metrics.gpu_percent = float(util.gpu)
        metrics.gpu_memory_percent = round(mem_info.used / mem_info.total * 100, 2)
        metrics.gpu_name = pynvml.nvmlDeviceGetName(handle)
        if isinstance(metrics.gpu_name, bytes):
            metrics.gpu_name = metrics.gpu_name.decode("utf-8")
        pynvml.nvmlShutdown()
    except Exception:
        pass

    return metrics


@router.get("/system-status", response_model=SystemStatus)
def get_system_status(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """获取系统状态（系统/数据库/WebSocket）"""
    _ = current_user

    system_status = ServiceStatus(status="ok")

    db_status = ServiceStatus(status="ok")
    try:
        db.execute(text("SELECT 1"))
    except Exception:
        db_status.status = "down"
        db_status.detail = "db_unavailable"

    ws_status = ServiceStatus(status="ok")
    try:
        total_connections = 0
        total_connections += training_ws_manager.total_connections
        total_connections += len(global_stream.connections)
        total_connections += sum(len(v) for v in battlefield_manager.connections.values())
        total_connections += sum(len(v) for v in formation_manager.connections.values())
        ws_status.connections = total_connections
        if training_ws_manager.total_connections >= training_ws_manager.MAX_TOTAL_CONNECTIONS:
            ws_status.status = "degraded"
            ws_status.detail = "connection_limit"
    except Exception:
        ws_status.status = "down"
        ws_status.detail = "ws_unavailable"

    return SystemStatus(
        system=system_status,
        database=db_status,
        websocket=ws_status,
    )
