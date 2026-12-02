"""
模型库API - 飞机/导弹/雷达/传感器/地图模型
"""
from typing import List, Optional, Dict, Any
from math import ceil
import sys
import os

from fastapi import APIRouter, Depends, HTTPException, status, Query
from sqlalchemy.orm import Session
from sqlalchemy import func

from app.api.deps import get_db, get_current_user, get_current_active_admin
from app.models.user import User
from app.models.aircraft import AircraftModel, MissileModel, RadarModel
from app.schemas.equipment import (
    AircraftCreate, AircraftResponse, AircraftUpdate,
    MissileCreate, MissileResponse, MissileUpdate,
    RadarCreate, RadarResponse, RadarUpdate,
)

# 添加 envs 路径以导入 system_configs
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', '..', '..', '..', '..', 'envs'))
try:
    from JSBSim.system_configs import get_config_api
    HAS_SYSTEM_CONFIGS = True
except ImportError:
    HAS_SYSTEM_CONFIGS = False

router = APIRouter()


# ============ 分页响应模型 ============

def paginated_response(items: list, total: int, page: int, page_size: int) -> Dict[str, Any]:
    """构造分页响应"""
    return {
        "items": items,
        "total": total,
        "page": page,
        "page_size": page_size,
        "total_pages": ceil(total / page_size) if page_size > 0 else 0
    }


# ============ 统计接口 ============

@router.get("/stats")
def get_equipment_stats(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """获取装备统计信息"""
    # 飞机统计
    aircraft_total = db.query(func.count(AircraftModel.id)).scalar() or 0
    aircraft_active = db.query(func.count(AircraftModel.id)).filter(AircraftModel.is_active == True).scalar() or 0
    
    # 导弹统计
    missiles_total = db.query(func.count(MissileModel.id)).scalar() or 0
    missiles_active = db.query(func.count(MissileModel.id)).filter(MissileModel.is_active == True).scalar() or 0
    
    # 雷达统计
    radars_total = db.query(func.count(RadarModel.id)).scalar() or 0
    radars_active = db.query(func.count(RadarModel.id)).filter(RadarModel.is_active == True).scalar() or 0
    
    # 传感器和地图暂时返回0（需要创建对应模型）
    sensors_total = 0
    sensors_active = 0
    maps_total = 0
    maps_active = 0
    
    total = aircraft_total + missiles_total + radars_total + sensors_total + maps_total
    active = aircraft_active + missiles_active + radars_active + sensors_active + maps_active
    
    return {
        "aircraft": {
            "total": aircraft_total,
            "active": aircraft_active,
            "inactive": aircraft_total - aircraft_active
        },
        "missiles": {
            "total": missiles_total,
            "active": missiles_active,
            "inactive": missiles_total - missiles_active
        },
        "radars": {
            "total": radars_total,
            "active": radars_active,
            "inactive": radars_total - radars_active
        },
        "sensors": {
            "total": sensors_total,
            "active": sensors_active,
            "inactive": sensors_total - sensors_active
        },
        "maps": {
            "total": maps_total,
            "active": maps_active,
            "inactive": maps_total - maps_active
        },
        "summary": {
            "total": total,
            "active": active,
            "inactive": total - active
        }
    }


# ============ 飞机模型 ============

@router.get("/aircraft")
def list_aircraft(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    search: Optional[str] = None,
    country: Optional[str] = None,
    aircraft_type: Optional[str] = Query(None, alias="type"),
    is_active: Optional[bool] = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """获取飞机模型列表（分页）"""
    query = db.query(AircraftModel)
    
    # 搜索过滤
    if search:
        query = query.filter(
            (AircraftModel.name.ilike(f"%{search}%")) |
            (AircraftModel.display_name.ilike(f"%{search}%")) |
            (AircraftModel.description.ilike(f"%{search}%"))
        )
    
    # 飞机类型过滤
    if aircraft_type:
        query = query.filter(AircraftModel.aircraft_type == aircraft_type)
    
    # 状态过滤
    if is_active is not None:
        query = query.filter(AircraftModel.is_active == is_active)
    
    # 获取总数
    total = query.count()
    
    # 分页
    offset = (page - 1) * page_size
    aircraft = query.order_by(AircraftModel.created_at.desc()).offset(offset).limit(page_size).all()
    
    return paginated_response(aircraft, total, page, page_size)


@router.get("/aircraft/{aircraft_id}", response_model=AircraftResponse)
def get_aircraft(
    aircraft_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """获取飞机模型详情"""
    aircraft = db.query(AircraftModel).filter(AircraftModel.id == aircraft_id).first()
    if not aircraft:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="飞机模型不存在"
        )
    return aircraft


@router.post("/aircraft", response_model=AircraftResponse, status_code=status.HTTP_201_CREATED)
def create_aircraft(
    aircraft_in: AircraftCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """创建飞机模型"""
    # 检查名称是否已存在
    existing = db.query(AircraftModel).filter(AircraftModel.name == aircraft_in.name).first()
    if existing:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"飞机模型名称 '{aircraft_in.name}' 已存在"
        )
    
    aircraft = AircraftModel(**aircraft_in.model_dump())
    db.add(aircraft)
    try:
        db.commit()
        db.refresh(aircraft)
    except Exception as e:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"创建飞机模型失败: {str(e)}"
        )
    return aircraft


@router.patch("/aircraft/{aircraft_id}", response_model=AircraftResponse)
def update_aircraft(
    aircraft_id: int,
    aircraft_update: AircraftUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """更新飞机模型"""
    aircraft = db.query(AircraftModel).filter(AircraftModel.id == aircraft_id).first()
    if not aircraft:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="飞机模型不存在"
        )
    
    update_data = aircraft_update.model_dump(exclude_unset=True)
    for field, value in update_data.items():
        setattr(aircraft, field, value)
    
    db.commit()
    db.refresh(aircraft)
    return aircraft


@router.delete("/aircraft/{aircraft_id}")
def delete_aircraft(
    aircraft_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """删除飞机模型"""
    aircraft = db.query(AircraftModel).filter(AircraftModel.id == aircraft_id).first()
    if not aircraft:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="飞机模型不存在"
        )
    db.delete(aircraft)
    db.commit()
    return {"message": "飞机模型已删除"}


@router.post("/aircraft/batch-delete")
def batch_delete_aircraft(
    data: dict,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """批量删除飞机模型"""
    # 支持 ids 或 aircraft_ids 两种参数名（向后兼容）
    ids = data.get("ids") or data.get("aircraft_ids", [])
    if not ids:
        raise HTTPException(status_code=400, detail="请提供要删除的ID列表")
    
    deleted = db.query(AircraftModel).filter(AircraftModel.id.in_(ids)).delete(synchronize_session=False)
    db.commit()
    
    return {"message": f"成功删除 {deleted} 个飞机模型", "deleted_count": deleted}


# ============ 导弹模型 ============

@router.get("/missiles")
def list_missiles(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    search: Optional[str] = None,
    type: Optional[str] = None,
    is_active: Optional[bool] = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """获取导弹模型列表（分页）"""
    query = db.query(MissileModel)
    
    if search:
        query = query.filter(
            (MissileModel.name.ilike(f"%{search}%")) |
            (MissileModel.display_name.ilike(f"%{search}%"))
        )
    
    if is_active is not None:
        query = query.filter(MissileModel.is_active == is_active)
    
    total = query.count()
    offset = (page - 1) * page_size
    missiles = query.order_by(MissileModel.created_at.desc()).offset(offset).limit(page_size).all()
    
    return paginated_response(missiles, total, page, page_size)


@router.get("/missiles/{missile_id}", response_model=MissileResponse)
def get_missile(
    missile_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """获取导弹模型详情"""
    missile = db.query(MissileModel).filter(MissileModel.id == missile_id).first()
    if not missile:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="导弹模型不存在"
        )
    return missile


@router.post("/missiles", response_model=MissileResponse, status_code=status.HTTP_201_CREATED)
def create_missile(
    missile_in: MissileCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """创建导弹模型"""
    missile = MissileModel(**missile_in.model_dump())
    db.add(missile)
    db.commit()
    db.refresh(missile)
    return missile


@router.patch("/missiles/{missile_id}", response_model=MissileResponse)
def update_missile(
    missile_id: int,
    missile_update: MissileUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """更新导弹模型"""
    missile = db.query(MissileModel).filter(MissileModel.id == missile_id).first()
    if not missile:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="导弹模型不存在"
        )
    
    update_data = missile_update.model_dump(exclude_unset=True)
    for field, value in update_data.items():
        setattr(missile, field, value)
    
    db.commit()
    db.refresh(missile)
    return missile


@router.delete("/missiles/{missile_id}")
def delete_missile(
    missile_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """删除导弹模型"""
    missile = db.query(MissileModel).filter(MissileModel.id == missile_id).first()
    if not missile:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="导弹模型不存在"
        )
    db.delete(missile)
    db.commit()
    return {"message": "导弹模型已删除"}


@router.post("/missiles/batch-delete")
def batch_delete_missiles(
    data: dict,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """批量删除导弹模型"""
    ids = data.get("ids", [])
    if not ids:
        raise HTTPException(status_code=400, detail="请提供要删除的ID列表")
    
    deleted = db.query(MissileModel).filter(MissileModel.id.in_(ids)).delete(synchronize_session=False)
    db.commit()
    
    return {"message": f"成功删除 {deleted} 个导弹模型", "deleted_count": deleted}


# ============ 雷达模型 ============

@router.get("/radars")
def list_radars(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    search: Optional[str] = None,
    is_active: Optional[bool] = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """获取雷达模型列表（分页）"""
    query = db.query(RadarModel)
    
    if search:
        query = query.filter(
            (RadarModel.name.ilike(f"%{search}%")) |
            (RadarModel.display_name.ilike(f"%{search}%"))
        )
    
    if is_active is not None:
        query = query.filter(RadarModel.is_active == is_active)
    
    total = query.count()
    offset = (page - 1) * page_size
    radars = query.order_by(RadarModel.created_at.desc()).offset(offset).limit(page_size).all()
    
    return paginated_response(radars, total, page, page_size)


@router.get("/radars/{radar_id}", response_model=RadarResponse)
def get_radar(
    radar_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """获取雷达模型详情"""
    radar = db.query(RadarModel).filter(RadarModel.id == radar_id).first()
    if not radar:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="雷达模型不存在"
        )
    return radar


@router.post("/radars", response_model=RadarResponse, status_code=status.HTTP_201_CREATED)
def create_radar(
    radar_in: RadarCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """创建雷达模型"""
    radar = RadarModel(**radar_in.model_dump())
    db.add(radar)
    db.commit()
    db.refresh(radar)
    return radar


@router.patch("/radars/{radar_id}", response_model=RadarResponse)
def update_radar(
    radar_id: int,
    radar_update: RadarUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """更新雷达模型"""
    radar = db.query(RadarModel).filter(RadarModel.id == radar_id).first()
    if not radar:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="雷达模型不存在"
        )
    
    update_data = radar_update.model_dump(exclude_unset=True)
    for field, value in update_data.items():
        setattr(radar, field, value)
    
    db.commit()
    db.refresh(radar)
    return radar


@router.delete("/radars/{radar_id}")
def delete_radar(
    radar_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """删除雷达模型"""
    radar = db.query(RadarModel).filter(RadarModel.id == radar_id).first()
    if not radar:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="雷达模型不存在"
        )
    db.delete(radar)
    db.commit()
    return {"message": "雷达模型已删除"}


@router.post("/radars/batch-delete")
def batch_delete_radars(
    data: dict,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """批量删除雷达模型"""
    ids = data.get("ids", [])
    if not ids:
        raise HTTPException(status_code=400, detail="请提供要删除的ID列表")
    
    deleted = db.query(RadarModel).filter(RadarModel.id.in_(ids)).delete(synchronize_session=False)
    db.commit()
    
    return {"message": f"成功删除 {deleted} 个雷达模型", "deleted_count": deleted}


# ============ 传感器模型（只读，数据来源于仿真配置系统） ============

@router.get("/sensors")
def list_sensors(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    search: Optional[str] = None,
    sensor_type: Optional[str] = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """获取传感器模型列表（从仿真配置系统读取）"""
    items = []
    if HAS_SYSTEM_CONFIGS:
        try:
            api = get_config_api()
            raw_sensors = api.get_sensors(sensor_type)
            if isinstance(raw_sensors, list):
                items = raw_sensors
            elif isinstance(raw_sensors, dict):
                items = list(raw_sensors.values())
        except Exception as e:
            logger.warning(f"读取传感器配置失败: {e}")
    
    # 搜索过滤
    if search:
        search_lower = search.lower()
        items = [s for s in items if search_lower in str(s.get("name", "")).lower() 
                 or search_lower in str(s.get("model", "")).lower()
                 or search_lower in str(s.get("sensor_type", "")).lower()]
    
    # 为每个传感器添加标准化字段
    for idx, item in enumerate(items):
        if "id" not in item:
            item["id"] = f"sim-sensor-{idx}"
        if "is_active" not in item:
            item["is_active"] = True
        if "source" not in item:
            item["source"] = "simulation"
    
    total = len(items)
    start = (page - 1) * page_size
    end = start + page_size
    return paginated_response(items[start:end], total, page, page_size)


@router.post("/sensors")
def create_sensor(
    data: dict,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """创建传感器模型（传感器为只读数据，来源于仿真配置系统）"""
    raise HTTPException(
        status_code=status.HTTP_400_BAD_REQUEST,
        detail="传感器数据来源于仿真配置系统，不支持通过API创建。请在 envs/JSBSim/systems/sensors/ 中配置。"
    )


@router.delete("/sensors/{sensor_id}")
def delete_sensor(
    sensor_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """删除传感器模型（传感器为只读数据，来源于仿真配置系统）"""
    raise HTTPException(
        status_code=status.HTTP_400_BAD_REQUEST,
        detail="传感器数据来源于仿真配置系统，不支持通过API删除。"
    )


# ============ 地图模型（当前版本暂无地图数据源） ============

@router.get("/maps")
def list_maps(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    search: Optional[str] = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """获取地图模型列表（当前版本暂无独立地图模型，战场环境由场景配置定义）"""
    return paginated_response([], 0, page, page_size)


@router.post("/maps")
def create_map(
    data: dict,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """创建地图模型（当前版本暂不支持）"""
    raise HTTPException(
        status_code=status.HTTP_400_BAD_REQUEST,
        detail="当前版本暂不支持独立地图模型，战场环境由场景 YAML 配置定义。"
    )


@router.delete("/maps/{map_id}")
def delete_map(
    map_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """删除地图模型（当前版本暂不支持）"""
    raise HTTPException(
        status_code=status.HTTP_400_BAD_REQUEST,
        detail="当前版本暂不支持独立地图模型。"
    )


# ============ 场景编辑器配置选项 API ============
# 这些端点从 system_configs 获取预定义配置，供场景编辑器使用

@router.get("/options/aircraft")
def get_aircraft_options(
    current_user: User = Depends(get_current_user)
):
    """获取飞机型号选项（用于场景编辑器）"""
    if not HAS_SYSTEM_CONFIGS:
        return {
            "items": [
                {
                    "id": "fixed_wing",
                    "name": "翼龙-1",
                    "model": "FixedWing",
                    "aircraft_type": "fixed_wing",
                    "jsbsim_model": "f16",
                    "max_missiles": 6,
                    "max_cannon_ammo": 500,
                    "max_chaff": 40,
                    "default_chaff_type": "RR-180",
                    "max_flare": 40,
                    "default_flare_type": "MJU-10/B",
                    "default_radar": "APG-68",
                },
                {
                    "id": "rotary_wing",
                    "name": "彩虹-811",
                    "model": "RotaryWing",
                    "aircraft_type": "rotary_wing",
                    "jsbsim_model": "ah1s",
                    "max_missiles": 4,
                    "max_cannon_ammo": 1200,
                    "max_chaff": 30,
                    "default_chaff_type": "RR-170",
                    "max_flare": 30,
                    "default_flare_type": "MJU-7/B",
                    "default_radar": "Generic",
                },
            ]
        }

    api = get_config_api()
    raw_items = api.get_aircraft()
    normalized = []
    for airframe_id, config_key, label in (
        ("fixed_wing", "FixedWing", "固定翼"),
        ("rotary_wing", "RotaryWing", "旋翼"),
    ):
        source = next(
            (item for item in raw_items if str(item.get("id")) == config_key or str(item.get("model")) == config_key),
            None,
        )
        if source:
            normalized.append({
                **source,
                "id": airframe_id,
                "name": label,
                "model": config_key,
                "aircraft_type": airframe_id,
            })
        else:
            normalized.append({
                "id": airframe_id,
                "name": label,
                "model": config_key,
                "aircraft_type": airframe_id,
            })
    return {"items": normalized}


@router.get("/options/missiles")
def get_missile_options(
    guidance_type: Optional[str] = None,
    current_user: User = Depends(get_current_user)
):
    """获取导弹型号选项（用于场景编辑器）"""
    if not HAS_SYSTEM_CONFIGS:
        return {
            "items": [
                {"id": "AIM-9L", "name": "AIM-9L Sidewinder", "model": "AIM-9L", "guidance_type": "IR", "max_range": 18000},
            ]
        }
    
    api = get_config_api()
    items = api.get_missiles(guidance_type)
    return {"items": items}


@router.get("/options/radars")
def get_radar_options(
    current_user: User = Depends(get_current_user)
):
    """获取雷达型号选项（用于场景编辑器）"""
    if not HAS_SYSTEM_CONFIGS:
        return {
            "items": [
                {"id": "APG-68", "name": "AN/APG-68", "model": "APG-68", "max_range": 80000},
            ]
        }
    
    api = get_config_api()
    items = api.get_radars()
    return {"items": items}


@router.get("/options/sensors")
def get_sensor_options(
    sensor_type: Optional[str] = None,
    current_user: User = Depends(get_current_user)
):
    """获取传感器型号选项（用于场景编辑器）"""
    if not HAS_SYSTEM_CONFIGS:
        return {
            "items": [
                {"id": "Generic", "name": "Generic Sensor", "model": "Generic", "sensor_type": "IRST", "max_range": 50000},
            ]
        }
    
    api = get_config_api()
    items = api.get_sensors(sensor_type)
    return {"items": items}


@router.get("/options/all")
def get_all_equipment_options(
    current_user: User = Depends(get_current_user)
):
    """获取所有装备配置选项（一次性加载）"""
    if not HAS_SYSTEM_CONFIGS:
        return {
            "aircraft": [],
            "missiles": [],
            "radars": [],
            "sensors": []
        }
    
    api = get_config_api()
    return {
        "aircraft": api.get_aircraft(),
        "missiles": api.get_missiles(),
        "radars": api.get_radars(),
        "sensors": api.get_sensors()
    }


@router.get("/options/aircraft/{model}")
def get_aircraft_detail(
    model: str,
    current_user: User = Depends(get_current_user)
):
    """获取飞机型号详细配置"""
    if not HAS_SYSTEM_CONFIGS:
        raise HTTPException(status_code=404, detail="配置系统未初始化")
    
    api = get_config_api()
    config = api.get_config('aircraft', model)
    if config is None:
        raise HTTPException(status_code=404, detail=f"飞机型号 {model} 不存在")
    return config


@router.get("/options/missiles/{model}")
def get_missile_detail(
    model: str,
    current_user: User = Depends(get_current_user)
):
    """获取导弹型号详细配置"""
    if not HAS_SYSTEM_CONFIGS:
        raise HTTPException(status_code=404, detail="配置系统未初始化")
    
    api = get_config_api()
    config = api.get_config('missile', model)
    if config is None:
        raise HTTPException(status_code=404, detail=f"导弹型号 {model} 不存在")
    return config


@router.get("/options/radars/{model}")
def get_radar_detail(
    model: str,
    current_user: User = Depends(get_current_user)
):
    """获取雷达型号详细配置"""
    if not HAS_SYSTEM_CONFIGS:
        raise HTTPException(status_code=404, detail="配置系统未初始化")
    
    api = get_config_api()
    config = api.get_config('radar', model)
    if config is None:
        raise HTTPException(status_code=404, detail=f"雷达型号 {model} 不存在")
    return config


@router.get("/options/sensors/{model}")
def get_sensor_detail(
    model: str,
    current_user: User = Depends(get_current_user)
):
    """获取传感器型号详细配置"""
    if not HAS_SYSTEM_CONFIGS:
        raise HTTPException(status_code=404, detail="配置系统未初始化")
    
    api = get_config_api()
    config = api.get_config('sensor', model)
    if config is None:
        raise HTTPException(status_code=404, detail=f"传感器型号 {model} 不存在")
    return config
