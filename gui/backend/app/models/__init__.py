"""数据模型"""
from app.models.user import User
from app.models.training import TrainingTask, TrainingEpisode, TrainingConfig, Checkpoint
from app.models.aircraft import AircraftModel, MissileModel, RadarModel
from app.models.scenario import Scenario
from app.models.tactic import CustomTactic
from app.models.permission import Permission, RolePermission, UserPermission, ResourceAssignment
from app.models.cluster_record import ClusterTaskRecord, ClusterTaskLog
from app.models.audit import AuditLog
from app.models.system_data import DataAsset, DataJob, SystemLogSetting

__all__ = [
    "User",
    "TrainingTask",
    "TrainingEpisode",
    "TrainingConfig",
    "Checkpoint",
    "AircraftModel",
    "MissileModel",
    "RadarModel",
    "Scenario",
    "CustomTactic",
    "Permission",
    "RolePermission",
    "UserPermission",
    "ResourceAssignment",
    "ClusterTaskRecord",
    "ClusterTaskLog",
    "AuditLog",
    "DataAsset",
    "DataJob",
    "SystemLogSetting",
]
