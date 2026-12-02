"""
训练相关 Schema
"""
from typing import Optional, List, Dict, Any
from datetime import datetime
from pydantic import BaseModel, Field


class TaskCreate(BaseModel):
    """创建训练任务"""
    name: str = Field(..., min_length=1, max_length=100, description="任务名称")
    description: Optional[str] = Field(None, description="任务描述")
    algorithm: str = Field("ppo", description="算法类型: ppo, mappo, sac, td3, masac, matd3")
    scenario_id: Optional[int] = Field(None, description="场景 ID")
    total_episodes: int = Field(1000, ge=1, description="总训练回合数")
    config: Optional[Dict[str, Any]] = Field(None, description="训练配置")


class TaskUpdate(BaseModel):
    """更新训练任务"""
    name: Optional[str] = Field(None, min_length=1, max_length=100)
    description: Optional[str] = None
    total_episodes: Optional[int] = Field(None, ge=1)
    config: Optional[Dict[str, Any]] = None


class TaskResponse(BaseModel):
    """任务响应"""
    id: int
    name: str
    description: Optional[str] = None
    status: str
    algorithm: str
    scenario_id: Optional[int] = None
    config: Optional[Dict[str, Any]] = None
    
    total_episodes: int
    current_episode: int
    progress_percent: float
    
    best_reward: Optional[float] = None
    avg_reward: Optional[float] = None
    win_rate: Optional[float] = None
    
    checkpoint_path: Optional[str] = None
    error_message: Optional[str] = None
    
    started_at: Optional[datetime] = None
    finished_at: Optional[datetime] = None
    created_at: datetime
    updated_at: datetime
    
    class Config:
        from_attributes = True


class TaskList(BaseModel):
    """任务列表"""
    tasks: List[TaskResponse]
    total: int


class EpisodeResponse(BaseModel):
    """训练回合响应"""
    id: int
    task_id: int
    episode_num: int
    reward: Optional[float] = None
    length: Optional[int] = None
    win: Optional[bool] = None
    actor_loss: Optional[float] = None
    critic_loss: Optional[float] = None
    entropy: Optional[float] = None
    extra_data: Optional[Dict[str, Any]] = None
    created_at: datetime
    
    class Config:
        from_attributes = True


class EpisodeResultResponse(BaseModel):
    """Per-episode reward/length (single completed episode)."""
    id: int
    task_id: int
    episode_num: int
    reward: float
    length: Optional[int] = None
    created_at: datetime

    class Config:
        from_attributes = True


class TaskStats(BaseModel):
    """任务统计信息"""
    task_id: int
    total_episodes: int
    completed_episodes: int
    
    # 奖励统计
    avg_reward: float = 0
    max_reward: float = 0
    min_reward: float = 0
    
    # 胜率统计
    win_rate: float = 0
    
    # 回合长度统计
    avg_episode_length: float = 0
    
    # 奖励历史曲线数据
    reward_history: List[Dict[str, Any]] = []


class CheckpointResponse(BaseModel):
    """检查点响应"""
    id: int
    task_id: int
    name: Optional[str] = None
    file_path: str
    episode: int
    reward: Optional[float] = None
    win_rate: Optional[float] = None
    is_best: bool
    created_at: datetime
    
    class Config:
        from_attributes = True


# ============================================================
#  Phase 1 训练日志 / 检查点 / 运行状态相关 Schema
# ============================================================

class LogEntry(BaseModel):
    """训练日志条目"""
    id: int
    timestamp: str
    level: str = "info"   # info / warning / error / debug
    message: str


class CheckpointDetail(BaseModel):
    """检查点详情，包含文件大小等补充信息"""
    id: int
    task_id: int
    name: Optional[str] = None
    file_path: str
    episode: int
    reward: Optional[float] = None
    win_rate: Optional[float] = None
    is_best: bool
    size: Optional[str] = None        # 格式化后的文件大小，如 "12.3 MB"
    created_at: datetime

    class Config:
        from_attributes = True


class RuntimeStatus(BaseModel):
    """Runtime status for a training task."""
    task_id: int
    running: bool = False
    pid: Optional[int] = None
    elapsed_time: Optional[str] = None  # "2h 15m" 格式
    resource_usage: Optional[Dict[str, Any]] = None  # cpu_percent, memory_percent, gpu_percent ??


# ============================================================
#  Phase 2 评估渲染 / 战术统计 / 对战统计相关 Schema
# ============================================================

class EvalRenderRequest(BaseModel):
    """Evaluation render request."""
    checkpoint_id: Optional[int] = Field(None, description="Checkpoint ID")
    checkpoint_path: Optional[str] = Field(None, description="Local checkpoint file path or directory path")
    algorithm: Optional[str] = Field(None, description="Override algorithm for direct render")
    num_episodes: int = Field(1, ge=1, le=20, description="Evaluation episodes")
    use_selfplay: bool = Field(False, description="Whether to use self-play opponent")
    enemy_checkpoint_id: Optional[int] = Field(None, description="Enemy checkpoint ID")
    scenario_name: Optional[str] = Field(None, description="Override scenario config during render")


class EvalRenderStatus(BaseModel):
    """Evaluation render status."""
    task_id: Optional[int] = None
    stream_task_id: Optional[int] = Field(None, description="Realtime simulation stream task ID")
    scope: str = "task"
    render_id: str  # Unique render task identifier
    scenario_name: Optional[str] = Field(None, description="Override scenario config during render")
    status: str = "pending"  # pending / running / completed / failed
    progress: float = 0
    acmi_files: List[str] = []  # Generated ACMI files
    error: Optional[str] = None
    started_at: Optional[str] = None
    finished_at: Optional[str] = None


class TacticsStatsResponse(BaseModel):
    """Tactics statistics response."""
    task_id: int
    total_episodes: int = 0
    tactics_usage: Dict[str, int] = {}
    tactics_win_rate: Dict[str, float] = {}
    phase_stats: Dict[str, Dict[str, Any]] = {}
    maneuver_counts: Dict[str, int] = {}
    weapon_stats: Dict[str, Any] = {}


class BattleStatsResponse(BaseModel):
    """Battle statistics response."""
    task_id: int
    total_episodes: int = 0
    wins: int = 0
    losses: int = 0
    draws: int = 0
    win_rate: float = 0
    exchange_ratio: float = 0
    survival_rate: float = 0
    first_shot_kill_rate: float = 0
    phase_win_rates: List[Dict[str, Any]] = []
    reward_distribution: Dict[str, int] = {}
    length_distribution: Dict[str, int] = {}
    elo_history: List[Dict[str, Any]] = []


class AircraftStatePayload(BaseModel):
    """Aircraft state payload for websocket broadcast."""
    id: str
    name: Optional[str] = None
    position: Dict[str, float]
    attitude: Dict[str, float]
    velocity: Dict[str, float]
    coalition: str
    type: str
    status: str = "active"

    class Config:
        extra = "allow"


class MissileStatePayload(BaseModel):
    """Missile state payload for websocket broadcast."""
    id: str
    position: Dict[str, float]
    velocity: Dict[str, float]
    coalition: str
    target_id: Optional[str] = None
    parent_id: Optional[str] = None
    status: str = "active"

    class Config:
        extra = "allow"


class SimulationStatePayload(BaseModel):
    """Simulation state payload pushed to frontend."""
    step: int
    episode: int
    sim_time: float
    aircrafts: List[AircraftStatePayload] = Field(default_factory=list)
    missiles: List[MissileStatePayload] = Field(default_factory=list)
    threat_zones: List[Dict[str, Any]] = Field(default_factory=list)
    events: List[Dict[str, Any]] = Field(default_factory=list)
    comm_links: List[Dict[str, Any]] = Field(default_factory=list)
    comm_messages: List[Dict[str, Any]] = Field(default_factory=list)
    capabilities: Dict[str, Any] = Field(default_factory=dict)
