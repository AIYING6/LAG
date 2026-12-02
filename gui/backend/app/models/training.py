"""
训练任务模型
"""
from datetime import datetime
from typing import Optional

from sqlalchemy import Column, Integer, String, Float, Boolean, DateTime, ForeignKey, Text, JSON, Index
from sqlalchemy.orm import relationship

from database.base import Base


class TrainingTask(Base):
    """训练任务表"""
    __tablename__ = "training_tasks"
    
    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(100), nullable=False)
    description = Column(Text, nullable=True)
    
    # 任务状态: pending, running, paused, completed, failed, cancelled
    status = Column(String(20), default="pending", index=True)
    
    # 训练配置
    algorithm = Column(String(20), default="ppo")  # ppo, mappo, sac, td3
    scenario_id = Column(Integer, ForeignKey("scenarios.id"), nullable=True, index=True)
    config = Column(JSON, nullable=True)  # 额外配置参数
    
    # 进度信息
    total_episodes = Column(Integer, default=1000)
    current_episode = Column(Integer, default=0)
    progress_percent = Column(Float, default=0.0)
    
    # 训练统计
    best_reward = Column(Float, nullable=True)
    avg_reward = Column(Float, nullable=True)
    win_rate = Column(Float, nullable=True)
    
    # 运行信息
    process_id = Column(Integer, nullable=True)  # 训练进程ID
    started_at = Column(DateTime, nullable=True)
    finished_at = Column(DateTime, nullable=True)
    error_message = Column(Text, nullable=True)
    
    # 检查点
    checkpoint_path = Column(String(500), nullable=True)
    
    # 关联
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    user = relationship("User", back_populates="training_tasks")
    
    episodes = relationship("TrainingEpisode", back_populates="task", cascade="all, delete-orphan")
    episode_results = relationship("TrainingEpisodeResult", back_populates="task", cascade="all, delete-orphan")
    checkpoints = relationship("Checkpoint", back_populates="task", cascade="all, delete-orphan")
    
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    
    def __repr__(self):
        return f"<TrainingTask(id={self.id}, name='{self.name}', status='{self.status}')>"


class TrainingEpisode(Base):
    """训练回合数据"""
    __tablename__ = "training_episodes"
    __table_args__ = (
        Index("ix_training_episodes_task_episode", "task_id", "episode_num"),
    )
    
    id = Column(Integer, primary_key=True, index=True)
    task_id = Column(Integer, ForeignKey("training_tasks.id"), nullable=False, index=True)
    
    episode_num = Column(Integer, nullable=False)
    
    # 回合数据
    reward = Column(Float, nullable=True)
    length = Column(Integer, nullable=True)  # 步数
    win = Column(Boolean, nullable=True)
    
    # 详细指标
    actor_loss = Column(Float, nullable=True)
    critic_loss = Column(Float, nullable=True)
    entropy = Column(Float, nullable=True)
    kl_divergence = Column(Float, nullable=True)
    
    # 额外数据
    extra_data = Column(JSON, nullable=True)
    
    created_at = Column(DateTime, default=datetime.utcnow)
    
    # 关联
    task = relationship("TrainingTask", back_populates="episodes")
    
    def __repr__(self):
        return f"<TrainingEpisode(task_id={self.task_id}, episode={self.episode_num})>"


class TrainingEpisodeResult(Base):
    """Single environment episode result (reward/length)."""
    __tablename__ = "training_episode_results"
    __table_args__ = (
        Index("ix_training_episode_results_task_episode", "task_id", "episode_num"),
    )

    id = Column(Integer, primary_key=True, index=True)
    task_id = Column(Integer, ForeignKey("training_tasks.id"), nullable=False, index=True)

    episode_num = Column(Integer, nullable=False)

    reward = Column(Float, nullable=False)
    length = Column(Integer, nullable=True)

    created_at = Column(DateTime, default=datetime.utcnow)

    task = relationship("TrainingTask", back_populates="episode_results")

    def __repr__(self):
        return f"<TrainingEpisodeResult(task_id={self.task_id}, episode={self.episode_num})>"


class TrainingConfig(Base):
    """训练配置模板"""
    __tablename__ = "training_configs"
    
    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(100), nullable=False)
    description = Column(Text, nullable=True)
    
    algorithm = Column(String(20), nullable=False)
    config = Column(JSON, nullable=False)  # 完整配置
    
    is_default = Column(Boolean, default=False)
    
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class Checkpoint(Base):
    """模型检查点"""
    __tablename__ = "checkpoints"
    
    id = Column(Integer, primary_key=True, index=True)
    task_id = Column(Integer, ForeignKey("training_tasks.id"), nullable=False, index=True)
    
    name = Column(String(100), nullable=True)
    file_path = Column(String(500), nullable=False)
    episode = Column(Integer, nullable=False, index=True)
    
    # 检查点时的指标
    reward = Column(Float, nullable=True)
    win_rate = Column(Float, nullable=True)
    
    is_best = Column(Boolean, default=False)
    
    created_at = Column(DateTime, default=datetime.utcnow)
    
    # 关联
    task = relationship("TrainingTask", back_populates="checkpoints")
    
    def __repr__(self):
        return f"<Checkpoint(task_id={self.task_id}, episode={self.episode})>"
