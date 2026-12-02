"""
战术统计模型 - 用于全局累计统计
"""
from datetime import datetime

from sqlalchemy import Column, Integer, String, Float, DateTime

from database.base import Base


class TacticStat(Base):
    """战术全局统计表"""
    __tablename__ = "tactic_stats"

    id = Column(Integer, primary_key=True, index=True)
    tactic_id = Column(String(64), unique=True, nullable=False, index=True)

    usage_count = Column(Integer, default=0)
    win_count = Column(Integer, default=0)
    outcome_count = Column(Integer, default=0)

    reward_sum = Column(Float, default=0.0)
    reward_count = Column(Integer, default=0)
    average_reward = Column(Float, default=0.0)
    success_rate = Column(Float, default=0.0)
    elo_rating = Column(Float, default=1000.0)

    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    def to_dict(self):
        return {
            "tactic_id": self.tactic_id,
            "usage_count": self.usage_count,
            "win_count": self.win_count,
            "outcome_count": self.outcome_count,
            "reward_sum": self.reward_sum,
            "reward_count": self.reward_count,
            "average_reward": self.average_reward,
            "success_rate": self.success_rate,
            "elo_rating": self.elo_rating,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
        }
