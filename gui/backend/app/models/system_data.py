"""数据资产与导入导出任务"""
from datetime import datetime

from sqlalchemy import Column, DateTime, Float, ForeignKey, Integer, String, Text

from database.base import Base


class DataAsset(Base):
    __tablename__ = "data_assets"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(255), nullable=False, index=True)
    asset_type = Column(String(50), nullable=False, index=True)
    owner_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    source_type = Column(String(50), nullable=True)
    schema_version = Column(String(20), nullable=True, default="1.0")
    version = Column(Integer, nullable=False, default=1)
    storage_path = Column(String(1000), nullable=False)
    file_name = Column(String(255), nullable=True)
    file_size = Column(Integer, nullable=True)
    content_type = Column(String(100), nullable=True)
    checksum_sha256 = Column(String(64), nullable=True, index=True)
    metadata_json = Column(Text, nullable=True)
    status = Column(String(50), nullable=False, default="ready")
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class DataJob(Base):
    __tablename__ = "data_jobs"

    id = Column(Integer, primary_key=True, index=True)
    job_type = Column(String(20), nullable=False, index=True)  # import / export / archive
    requested_by = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    asset_type = Column(String(50), nullable=True)
    status = Column(String(30), nullable=False, default="pending", index=True)
    progress = Column(Float, nullable=False, default=0.0)
    source_asset_id = Column(Integer, ForeignKey("data_assets.id"), nullable=True)
    result_asset_id = Column(Integer, ForeignKey("data_assets.id"), nullable=True)
    options_json = Column(Text, nullable=True)
    error_message = Column(Text, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    started_at = Column(DateTime, nullable=True)
    completed_at = Column(DateTime, nullable=True)


class SystemLogSetting(Base):
    """全局日志保留策略（单行配置）。"""

    __tablename__ = "system_log_settings"

    id = Column(Integer, primary_key=True, index=True)
    retention_days = Column(Integer, nullable=False, default=30)
    archive_enabled = Column(Integer, nullable=False, default=1)  # bool-as-int for sqlite
    updated_by = Column(Integer, ForeignKey("users.id"), nullable=True)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
