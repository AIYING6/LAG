"""
飞机/导弹/雷达模型
"""
from datetime import datetime

from sqlalchemy import Column, Integer, String, Float, Boolean, DateTime, Text, JSON

from database.base import Base


class AircraftModel(Base):
    """飞机模型库"""
    __tablename__ = "aircraft_models"
    
    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(100), nullable=False, unique=True)
    display_name = Column(String(100), nullable=True)  # 显示名称
    description = Column(Text, nullable=True)
    
    # 飞机类型
    aircraft_type = Column(String(50), default="manned")  # manned, unmanned
    generation = Column(String(20), nullable=True)  # 4th, 5th等
    
    # JSBSim配置文件路径
    jsbsim_model = Column(String(100), nullable=True)  # JSBSim模型名
    
    # 性能参数
    max_speed = Column(Float, nullable=True)  # 最大速度 m/s
    max_altitude = Column(Float, nullable=True)  # 最大高度 m
    max_g = Column(Float, nullable=True)  # 最大过载
    max_turn_rate = Column(Float, nullable=True)  # 最大转弯率 deg/s
    
    # 武器挂载
    max_missiles = Column(Integer, default=4)
    missile_types = Column(JSON, nullable=True)  # 可用导弹类型列表
    
    # 雷达配置
    radar_range = Column(Float, nullable=True)  # 雷达探测距离 km
    radar_fov = Column(Float, nullable=True)  # 雷达视场角 degrees
    
    # 其他
    image_url = Column(String(500), nullable=True)
    is_active = Column(Boolean, default=True, index=True)
    
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    
    def __repr__(self):
        return f"<AircraftModel(id={self.id}, name='{self.name}')>"


class MissileModel(Base):
    """导弹模型库"""
    __tablename__ = "missile_models"
    
    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(100), nullable=False, unique=True)
    display_name = Column(String(100), nullable=True)
    description = Column(Text, nullable=True)
    
    # 导弹类型
    missile_type = Column(String(50), default="aam")  # aam, agm, sam
    guidance = Column(String(50), default="active")  # active, semi-active, infrared, mixed
    
    # 性能参数
    max_speed = Column(Float, nullable=True)  # 最大速度 m/s
    max_range = Column(Float, nullable=True)  # 最大射程 km
    min_range = Column(Float, nullable=True)  # 最小射程 km
    max_g = Column(Float, nullable=True)  # 最大过载
    
    # 引导参数
    seeker_fov = Column(Float, nullable=True)  # 导引头视场角
    seeker_range = Column(Float, nullable=True)  # 导引头锁定距离
    
    # 战斗部
    warhead_weight = Column(Float, nullable=True)  # 战斗部重量 kg
    kill_radius = Column(Float, nullable=True)  # 杀伤半径 m
    
    is_active = Column(Boolean, default=True, index=True)
    
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    
    def __repr__(self):
        return f"<MissileModel(id={self.id}, name='{self.name}')>"


class RadarModel(Base):
    """雷达模型库"""
    __tablename__ = "radar_models"
    
    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(100), nullable=False, unique=True)
    display_name = Column(String(100), nullable=True)
    description = Column(Text, nullable=True)
    
    # 雷达类型
    radar_type = Column(String(50), default="airborne")  # airborne, ground, naval
    
    # 性能参数
    detection_range = Column(Float, nullable=True)  # 探测距离 km
    tracking_range = Column(Float, nullable=True)  # 跟踪距离 km
    azimuth_fov = Column(Float, nullable=True)  # 方位角视场
    elevation_fov = Column(Float, nullable=True)  # 俯仰角视场
    
    # 多目标能力
    max_tracked_targets = Column(Integer, default=10)
    max_engaged_targets = Column(Integer, default=2)
    
    # 扫描参数
    scan_rate = Column(Float, nullable=True)  # 扫描速率
    
    is_active = Column(Boolean, default=True, index=True)
    
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    
    def __repr__(self):
        return f"<RadarModel(id={self.id}, name='{self.name}')>"
