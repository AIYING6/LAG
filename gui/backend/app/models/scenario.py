"""
场景模型
"""
from datetime import datetime

from sqlalchemy import Column, Integer, String, Boolean, DateTime, ForeignKey, Text, JSON
from sqlalchemy.orm import relationship

from database.base import Base


class Scenario(Base):
    """场景配置表"""
    __tablename__ = "scenarios"
    
    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(100), nullable=False)
    description = Column(Text, nullable=True)
    
    # 场景类型
    scenario_type = Column(String(50), default="1v1")  # 1v1, 2v2, 1v2, etc.
    
    # 场景配置（JSON格式）
    config = Column(JSON, nullable=True)
    """
    示例配置结构:
    {
        "environment": {
            "heading_task": "SingleCombatShootTask",
            "time_limit": 200
        },
        "blue_team": {
            "aircraft": ["f16"],
            "init_positions": [...],
            "tactics": "aggressive"
        },
        "red_team": {
            "aircraft": ["f16"],
            "init_positions": [...],
            "tactics": "defensive"
        },
        "rewards": {
            "win_reward": 200,
            "lose_penalty": -200,
            ...
        }
    }
    """
    
    # 关联的配置文件
    config_file = Column(String(500), nullable=True)  # 对应的YAML配置文件路径
    
    # 可见性
    is_public = Column(Boolean, default=False, index=True)
    is_default = Column(Boolean, default=False, index=True)  # 是否为默认场景
    
    # 创建者
    user_id = Column(Integer, ForeignKey("users.id"), nullable=True, index=True)
    user = relationship("User", back_populates="scenarios")
    
    # 标签
    tags = Column(JSON, nullable=True)  # ["beginner", "missile", "dogfight"]
    
    # 缩略图
    thumbnail_url = Column(String(500), nullable=True)
    
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    
    def __repr__(self):
        return f"<Scenario(id={self.id}, name='{self.name}')>"
