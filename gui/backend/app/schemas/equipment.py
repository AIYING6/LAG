"""
模型库相关Schema
"""
from typing import Optional, List, Any
from datetime import datetime
from pydantic import BaseModel, Field


# ============ 飞机模型 ============

class AircraftBase(BaseModel):
    """飞机基础"""
    name: str = Field(..., min_length=1, max_length=100)
    display_name: Optional[str] = None
    description: Optional[str] = None
    aircraft_type: str = "manned"
    generation: Optional[str] = None
    jsbsim_model: Optional[str] = None
    max_speed: Optional[float] = None
    max_altitude: Optional[float] = None
    max_g: Optional[float] = None
    max_turn_rate: Optional[float] = None
    max_missiles: int = 4
    missile_types: Optional[List[str]] = None
    radar_range: Optional[float] = None
    radar_fov: Optional[float] = None
    image_url: Optional[str] = None


class AircraftCreate(AircraftBase):
    """创建飞机模型"""
    pass


class AircraftUpdate(BaseModel):
    """更新飞机模型"""
    display_name: Optional[str] = None
    description: Optional[str] = None
    aircraft_type: Optional[str] = None
    generation: Optional[str] = None
    jsbsim_model: Optional[str] = None
    max_speed: Optional[float] = None
    max_altitude: Optional[float] = None
    max_g: Optional[float] = None
    max_turn_rate: Optional[float] = None
    max_missiles: Optional[int] = None
    missile_types: Optional[List[str]] = None
    radar_range: Optional[float] = None
    radar_fov: Optional[float] = None
    image_url: Optional[str] = None
    is_active: Optional[bool] = None


class AircraftResponse(AircraftBase):
    """飞机模型响应"""
    id: int
    is_active: bool
    created_at: datetime
    updated_at: datetime
    
    class Config:
        from_attributes = True


# ============ 导弹模型 ============

class MissileBase(BaseModel):
    """导弹基础"""
    name: str = Field(..., min_length=1, max_length=100)
    display_name: Optional[str] = None
    description: Optional[str] = None
    missile_type: str = "aam"
    guidance: str = "active"
    max_speed: Optional[float] = None
    max_range: Optional[float] = None
    min_range: Optional[float] = None
    max_g: Optional[float] = None
    seeker_fov: Optional[float] = None
    seeker_range: Optional[float] = None
    warhead_weight: Optional[float] = None
    kill_radius: Optional[float] = None


class MissileCreate(MissileBase):
    """创建导弹模型"""
    pass


class MissileUpdate(BaseModel):
    """更新导弹模型"""
    display_name: Optional[str] = None
    description: Optional[str] = None
    missile_type: Optional[str] = None
    guidance: Optional[str] = None
    max_speed: Optional[float] = None
    max_range: Optional[float] = None
    min_range: Optional[float] = None
    max_g: Optional[float] = None
    seeker_fov: Optional[float] = None
    seeker_range: Optional[float] = None
    warhead_weight: Optional[float] = None
    kill_radius: Optional[float] = None
    is_active: Optional[bool] = None


class MissileResponse(MissileBase):
    """导弹模型响应"""
    id: int
    is_active: bool
    created_at: datetime
    updated_at: datetime
    
    class Config:
        from_attributes = True


# ============ 雷达模型 ============

class RadarBase(BaseModel):
    """雷达基础"""
    name: str = Field(..., min_length=1, max_length=100)
    display_name: Optional[str] = None
    description: Optional[str] = None
    radar_type: str = "airborne"
    detection_range: Optional[float] = None
    tracking_range: Optional[float] = None
    azimuth_fov: Optional[float] = None
    elevation_fov: Optional[float] = None
    max_tracked_targets: int = 10
    max_engaged_targets: int = 2
    scan_rate: Optional[float] = None


class RadarCreate(RadarBase):
    """创建雷达模型"""
    pass


class RadarUpdate(BaseModel):
    """更新雷达模型"""
    display_name: Optional[str] = None
    description: Optional[str] = None
    radar_type: Optional[str] = None
    detection_range: Optional[float] = None
    tracking_range: Optional[float] = None
    azimuth_fov: Optional[float] = None
    elevation_fov: Optional[float] = None
    max_tracked_targets: Optional[int] = None
    max_engaged_targets: Optional[int] = None
    scan_rate: Optional[float] = None
    is_active: Optional[bool] = None


class RadarResponse(RadarBase):
    """雷达模型响应"""
    id: int
    is_active: bool
    created_at: datetime
    updated_at: datetime
    
    class Config:
        from_attributes = True
