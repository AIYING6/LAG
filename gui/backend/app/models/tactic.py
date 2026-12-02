"""
战术模型 - 数据库持久化存储自定义战术
"""
from datetime import datetime

from sqlalchemy import Column, Integer, String, Float, Boolean, DateTime, Text, JSON
from database.base import Base


class CustomTactic(Base):
    """自定义战术表"""
    __tablename__ = "custom_tactics"

    id = Column(Integer, primary_key=True, index=True)
    tactic_id = Column(String(64), unique=True, nullable=False, index=True)
    name = Column(String(128), nullable=False)
    tactic_type = Column(String(32), nullable=False, default="OFFENSIVE")
    description = Column(Text, nullable=True, default="")

    # 行为树引用
    behavior_tree_id = Column(String(64), nullable=True)
    # 行为树结构 (JSON)
    behavior_tree = Column(JSON, nullable=True)

    # 前置条件 (JSON)
    preconditions = Column(JSON, nullable=True, default={})

    # 适用场景
    applicable_scenarios = Column(JSON, nullable=True, default=[])

    # 统计数据
    success_rate = Column(Float, default=0.0)
    average_reward = Column(Float, default=0.0)
    usage_count = Column(Integer, default=0)
    outcome_count = Column(Integer, default=0)
    elo_rating = Column(Float, default=1000.0)

    # 元数据
    is_builtin = Column(Boolean, default=False)
    source = Column(String(32), default="user")  # user / imported / discovered
    tags = Column(JSON, nullable=True, default=[])
    deployed = Column(Boolean, default=False)  # 是否已部署到训练环境

    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    def to_dict(self):
        return {
            "id": self.id,
            "tactic_id": self.tactic_id,
            "name": self.name,
            "tactic_type": self.tactic_type,
            "description": self.description or "",
            "behavior_tree_id": self.behavior_tree_id,
            "behavior_tree": self.behavior_tree,
            "preconditions": self.preconditions or {},
            "applicable_scenarios": self.applicable_scenarios or [],
            "success_rate": self.success_rate,
            "average_reward": self.average_reward,
            "usage_count": self.usage_count,
            "outcome_count": self.outcome_count,
            "elo_rating": self.elo_rating,
            "is_builtin": self.is_builtin,
            "source": self.source,
            "tags": self.tags or [],
            "deployed": self.deployed or False,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
        }
