"""集群任务持久化记录"""
from datetime import datetime

from sqlalchemy import Column, DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import relationship

from database.base import Base


class ClusterTaskRecord(Base):
    __tablename__ = "cluster_task_records"

    id = Column(Integer, primary_key=True, index=True)
    runtime_task_id = Column(Integer, unique=True, nullable=False, index=True)
    mission_id = Column(String(100), nullable=True, index=True)
    owner_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    preset_mission_type = Column(String(50), nullable=True)
    decision_mode = Column(String(50), nullable=True)
    avoidance_path_algorithm = Column(String(50), nullable=True)
    strike_tracking_algorithm = Column(String(50), nullable=True)
    execution_mode = Column(String(50), nullable=True)
    state = Column(String(50), nullable=True)
    phase = Column(String(50), nullable=True)
    config_snapshot = Column(Text, nullable=True)  # JSON
    result_summary = Column(Text, nullable=True)  # JSON
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    completed_at = Column(DateTime, nullable=True)

    logs = relationship("ClusterTaskLog", back_populates="task_record", cascade="all, delete-orphan")


class ClusterTaskLog(Base):
    __tablename__ = "cluster_task_logs"

    id = Column(Integer, primary_key=True, index=True)
    task_record_id = Column(Integer, ForeignKey("cluster_task_records.id"), nullable=False, index=True)
    runtime_task_id = Column(Integer, nullable=False, index=True)
    timestamp = Column(DateTime, default=datetime.utcnow, index=True)
    phase = Column(String(50), nullable=True)
    action = Column(String(100), nullable=True)
    status = Column(String(50), nullable=True)
    message = Column(Text, nullable=True)
    reason = Column(Text, nullable=True)
    correlation_id = Column(String(100), nullable=True, index=True)
    payload = Column(Text, nullable=True)  # JSON

    task_record = relationship("ClusterTaskRecord", back_populates="logs")
