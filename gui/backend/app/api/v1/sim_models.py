"""
仿真模型API - 从仿真代码读取飞机/导弹/雷达模型配置

包含默认导弹配置（数量和型号）
"""
import sys
from pathlib import Path
from typing import List, Dict, Any, Optional
from math import ceil
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Query

from app.api.deps import get_current_user
from app.models.user import User

router = APIRouter()

# 添加仿真代码路径到 sys.path
PROJECT_ROOT = Path(__file__).parent.parent.parent.parent.parent.parent
ENVS_PATH = PROJECT_ROOT / "envs"
if str(ENVS_PATH) not in sys.path:
    sys.path.insert(0, str(ENVS_PATH))
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))


def _normalize_aircraft_type(raw_type: Optional[str]) -> str:
    """
    将历史机型值归一化为 fixed_wing / rotary_wing。
    """
    if raw_type is None:
        return "fixed_wing"
    value = str(raw_type).strip().lower().replace("-", "_").replace(" ", "_")
    compact = value.replace("_", "")
    if value in ("fixed_wing", "fixedwing", "fixed", "f16", "fighter", "翼龙_1", "翼龙1", "yilong_1", "yilong1", "wing_loong_1", "wingloong1"):
        return "fixed_wing"
    if "翼龙" in value or "yilong" in value or "wingloong" in compact or "wing_loong" in value:
        return "fixed_wing"
    if value in ("rotary_wing", "rotarywing", "rotary", "helicopter", "helo", "rotor", "rotorcraft"):
        return "rotary_wing"
    rotary_aliases = {
        "ah1s",
        "ah_1s",
        "ah64",
        "uh60",
        "彩虹_811",
        "彩虹811",
        "caihong_811",
        "caihong811",
        "ch_811",
        "ch811",
    }
    if value in rotary_aliases or compact in rotary_aliases:
        return "rotary_wing"
    if "彩虹" in value or "caihong" in value or compact.startswith("ch811"):
        return "rotary_wing"
    return "fixed_wing"


def _airframe_type_labels(airframe_type: str) -> str:
    return "翼龙-1" if airframe_type == "fixed_wing" else "彩虹-811"


def _get_aircraft_configs() -> Dict[str, Dict]:
    """获取飞机配置"""
    try:
        from JSBSim.system_configs.aircraft_config import AIRCRAFT_DEFAULTS
        return AIRCRAFT_DEFAULTS
    except ImportError as e:
        print(f"无法导入飞机配置: {e}")
        return {}


def _get_aircraft_field_metadata() -> Dict[str, Dict[str, Any]]:
    """Return aircraft config field metadata for UI parameter descriptions."""
    try:
        from JSBSim.system_configs.aircraft_config import AircraftConfig
    except ImportError as e:
        print(f"无法导入飞机字段元数据: {e}")
        return {}

    metadata: Dict[str, Dict[str, Any]] = {}
    for field_name, field_meta in AircraftConfig._field_metadata.items():
        type_name = getattr(getattr(field_meta, "type", None), "__name__", "unknown")
        metadata[field_name] = {
            "type": type_name,
            "default": getattr(field_meta, "default", None),
            "min_value": getattr(field_meta, "min_value", None),
            "max_value": getattr(field_meta, "max_value", None),
            "choices": getattr(field_meta, "choices", None),
            "unit": getattr(field_meta, "unit", ""),
            "description": getattr(field_meta, "description", ""),
            "category": getattr(field_meta, "category", "general"),
            "editable": bool(getattr(field_meta, "editable", True)),
        }
    return metadata


def _get_missile_configs() -> Dict[str, Any]:
    """获取导弹配置"""
    try:
        from JSBSim.systems.missiles.missile_configs import MISSILE_CONFIGS
        return MISSILE_CONFIGS
    except ImportError as e:
        print(f"无法导入导弹配置: {e}")
        return {}


def _get_radar_configs() -> Dict[str, Any]:
    """获取雷达配置"""
    try:
        from JSBSim.systems.radar.radar_configs import RADAR_CONFIGS
        return RADAR_CONFIGS
    except ImportError as e:
        print(f"无法导入雷达配置: {e}")
        return {}


def _get_sensor_configs() -> Dict[str, Dict[str, Any]]:
    """获取传感器配置（IRST、RWR、MAWS、EO等）"""
    try:
        from JSBSim.systems.sensors.sensor_configs import SENSOR_CONFIGS
        return SENSOR_CONFIGS
    except ImportError as e:
        print(f"无法导入传感器配置: {e}")
        return {}


def _paginate(items: List[Dict], page: int, page_size: int) -> Dict[str, Any]:
    """分页处理"""
    total = len(items)
    total_pages = ceil(total / page_size) if page_size > 0 else 0
    start = (page - 1) * page_size
    end = start + page_size
    return {
        "items": items[start:end],
        "total": total,
        "page": page,
        "page_size": page_size,
        "total_pages": total_pages
    }


def _search_filter(items: List[Dict], search: Optional[str], fields: List[str]) -> List[Dict]:
    """搜索过滤"""
    if not search:
        return items
    search_lower = search.lower()
    return [
        item for item in items
        if any(search_lower in str(item.get(field, '')).lower() for field in fields)
    ]


# ============ 飞机模型 ============

@router.get("/aircraft")
def list_sim_aircraft(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    search: Optional[str] = None,
    country: Optional[str] = None,
    generation: Optional[str] = None,
    is_manned: Optional[str] = None,  # 兼容旧参数，映射到 fixed_wing
    airframe_type: Optional[str] = None,  # fixed_wing / rotary_wing
    sort_field: Optional[str] = Query(None, regex="^(name|created_at)$"),
    sort_order: Optional[str] = Query(None, regex="^(asc|desc)$"),
    current_user: User = Depends(get_current_user)
):
    """获取仿真飞机模型列表"""
    configs = _get_aircraft_configs()
    field_metadata = _get_aircraft_field_metadata()

    items = []
    for idx, (model_id, config) in enumerate(configs.items()):
        # 先根据字段元数据补全飞机参数，避免手工字段列表与配置定义漂移。
        config_fields: Dict[str, Any] = {}
        for field_name, meta in field_metadata.items():
            default_value = meta.get("default")
            config_fields[field_name] = config.get(field_name, default_value)

        # 解析飞机类型
        aircraft_type = _normalize_aircraft_type(config_fields.get("aircraft_type", "fixed_wing"))
        is_fixed_wing = aircraft_type == "fixed_wing"

        config_name = config_fields.get("name", model_id)
        config_model = config_fields.get("model", model_id)

        item = {
            "id": idx + 1,
            **config_fields,
            # 对外维持现有标识语义：name 为模型代号；真实配置名单独保留。
            "name": model_id,
            "aircraft_config_name": config_name,
            "display_name": config_name,
            "model": config_model,
            "description": f"{config_name} - {_airframe_type_labels(aircraft_type)}",
            # 身份标识
            "aircraft_type": aircraft_type,
            "airframe_type": aircraft_type,
            "is_fixed_wing": is_fixed_wing,
            "is_rotary_wing": not is_fixed_wing,
            "is_manned": is_fixed_wing,  # 兼容旧前端字段
            "country": config_fields.get("country"),
            "generation": config_fields.get("generation"),
            "field_metadata": field_metadata,
            # 状态
            "is_active": True,
            "source": "simulation",
            "created_at": datetime.now().isoformat(),
        }
        items.append(item)
    
    # 搜索过滤
    items = _search_filter(items, search, ["name", "display_name", "model"])
    
    # 国家过滤
    if country:
        items = [item for item in items if item.get("country") == country]
    
    # 代数过滤
    if generation:
        items = [item for item in items if item.get("generation") == generation]
    
    # 构型过滤
    filter_type = airframe_type or (("fixed_wing" if is_manned.lower() == "true" else "rotary_wing") if is_manned is not None else None)
    if filter_type is not None:
        normalized_filter = _normalize_aircraft_type(filter_type)
        items = [item for item in items if item.get("aircraft_type") == normalized_filter]
    
    # 排序
    if sort_field:
        reverse = (sort_order == "desc") if sort_order else True
        if sort_field == "name":
            items.sort(key=lambda x: (x.get("name") or "").lower(), reverse=reverse)
        elif sort_field == "created_at":
            items.sort(key=lambda x: x.get("created_at", ""), reverse=reverse)
    
    return _paginate(items, page, page_size)


@router.get("/aircraft/{model_id}")
def get_sim_aircraft(
    model_id: str,
    current_user: User = Depends(get_current_user)
):
    """获取单个仿真飞机模型"""
    configs = _get_aircraft_configs()
    
    if model_id not in configs:
        raise HTTPException(status_code=404, detail=f"飞机模型 {model_id} 不存在")
    
    config = configs[model_id]
    return {
        "id": list(configs.keys()).index(model_id) + 1,
        "name": model_id,
        "display_name": config.get("name", model_id),
        "model": config.get("model", model_id),
        "config": config,
        "field_metadata": _get_aircraft_field_metadata(),
        "source": "simulation",
    }


# ============ 导弹模型 ============

@router.get("/missiles")
def list_sim_missiles(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    search: Optional[str] = None,
    guidance_type: Optional[str] = None,
    current_user: User = Depends(get_current_user)
):
    """获取仿真导弹模型列表"""
    configs = _get_missile_configs()
    
    items = []
    for idx, (model_id, config) in enumerate(configs.items()):
        # 处理 dataclass 对象
        if hasattr(config, '__dict__'):
            config_dict = {k: v for k, v in config.__dict__.items() if not k.startswith('_')}
        else:
            config_dict = config
        
        item = {
            "id": idx + 1,
            "name": model_id,
            "display_name": config_dict.get("name", model_id),
            "model": config_dict.get("model", model_id),
            "description": f"{config_dict.get('name', model_id)} - {config_dict.get('guidance_type', 'Unknown')} 制导导弹",
            # 基本信息
            "guidance_type": config_dict.get("guidance_type", "IR"),
            "missile_type": "AAM",
            # 射程参数
            "max_range": config_dict.get("max_range", 20000),
            "min_range": config_dict.get("min_range", 300),
            "no_escape_range": config_dict.get("no_escape_range", 5000),
            # 飞行性能
            "max_speed": config_dict.get("max_speed", 850),
            "cruise_speed": config_dict.get("cruise_speed", 700),
            "max_overload": config_dict.get("max_overload", 30),
            "flight_time": config_dict.get("flight_time", 60),
            # 导引头
            "seeker_fov": config_dict.get("seeker_fov", 40),
            "seeker_range": config_dict.get("seeker_range", 18000),
            "lock_angle": config_dict.get("lock_angle", 30),
            # 杀伤
            "kill_radius": config_dict.get("kill_radius", 10),
            "warhead_mass": config_dict.get("warhead_mass", 10),
            # 物理参数
            "mass": config_dict.get("mass", 85),
            "length": config_dict.get("length", 2.9),
            "diameter": config_dict.get("diameter", 0.127),
            "thrust_time": config_dict.get("thrust_time", 3),
            # 抗干扰
            "ecm_resistance": config_dict.get("ecm_resistance", 0.3),
            "flare_resistance": config_dict.get("flare_resistance", 0.3),
            "chaff_resistance": config_dict.get("chaff_resistance", 0.0),
            # ARH 特有
            "pitbull_range": config_dict.get("pitbull_range", 0),
            "datalink_enabled": config_dict.get("datalink_enabled", False),
            # 状态
            "is_active": True,
            "source": "simulation",
            "created_at": datetime.now().isoformat(),
        }
        items.append(item)
    
    # 搜索过滤
    items = _search_filter(items, search, ["name", "display_name", "model"])
    
    # 制导类型过滤
    if guidance_type:
        items = [item for item in items if item.get("guidance_type") == guidance_type]
    
    return _paginate(items, page, page_size)


@router.get("/missiles/{model_id}")
def get_sim_missile(
    model_id: str,
    current_user: User = Depends(get_current_user)
):
    """获取单个仿真导弹模型"""
    configs = _get_missile_configs()
    
    if model_id not in configs:
        raise HTTPException(status_code=404, detail=f"导弹模型 {model_id} 不存在")
    
    config = configs[model_id]
    if hasattr(config, '__dict__'):
        config_dict = {k: v for k, v in config.__dict__.items() if not k.startswith('_')}
    else:
        config_dict = config
    
    return {
        "id": list(configs.keys()).index(model_id) + 1,
        "name": model_id,
        "display_name": config_dict.get("name", model_id),
        "model": config_dict.get("model", model_id),
        "config": config_dict,
        "source": "simulation",
    }


# ============ 雷达模型 ============

@router.get("/radars")
def list_sim_radars(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    search: Optional[str] = None,
    current_user: User = Depends(get_current_user)
):
    """获取仿真雷达模型列表"""
    configs = _get_radar_configs()
    
    items = []
    for idx, (model_id, config) in enumerate(configs.items()):
        # 处理 dataclass 对象
        if hasattr(config, '__dict__'):
            config_dict = {k: v for k, v in config.__dict__.items() if not k.startswith('_')}
        else:
            config_dict = config
        
        item = {
            "id": idx + 1,
            "name": model_id,
            "display_name": config_dict.get("name", model_id),
            "model": config_dict.get("model", model_id),
            "description": f"{config_dict.get('name', model_id)} - 机载雷达",
            # 探测参数
            "max_range": config_dict.get("max_range", 80000),
            "max_range_look_down": config_dict.get("max_range_look_down", 60000),
            "min_range": config_dict.get("min_range", 500),
            # 视场
            "azimuth_fov": config_dict.get("azimuth_fov", 120),
            "elevation_fov": config_dict.get("elevation_fov", 60),
            # 扫描
            "scan_rate": config_dict.get("scan_rate", 60),
            "bar_scan_patterns": config_dict.get("bar_scan_patterns", 4),
            # 跟踪能力
            "max_tws_tracks": config_dict.get("max_tws_tracks", 10),
            "max_stt_targets": config_dict.get("max_stt_targets", 1),
            # 锁定
            "lock_range": config_dict.get("lock_range", 70000),
            "lock_time": config_dict.get("lock_time", 3.0),
            # 抗干扰
            "burn_through_range": config_dict.get("burn_through_range", 15000),
            "eccm_capability": config_dict.get("eccm_capability", 0.6),
            # 功率
            "average_power": config_dict.get("average_power", 5.0),
            "peak_power": config_dict.get("peak_power", 10.0),
            # RCS
            "min_detectable_rcs": config_dict.get("min_detectable_rcs", 1.0),
            # 类型信息
            "radar_type": config_dict.get("radar_type", "pulse_doppler"),
            "frequency_band": config_dict.get("frequency_band", "X"),
            # 分辨率
            "range_resolution": config_dict.get("range_resolution", 100.0),
            "angle_resolution": config_dict.get("angle_resolution", 2.0),
            # 跟踪（前端字段名映射）
            "max_tracks": config_dict.get("max_tws_tracks", 10),
            "max_locks": config_dict.get("max_stt_targets", 1),
            "track_update_rate": config_dict.get("track_update_rate", 1.0),
            "tws_capable": config_dict.get("max_tws_tracks", 0) > 0,
            "stt_capable": True,
            # 状态
            "is_active": True,
            "source": "simulation",
            "created_at": datetime.now().isoformat(),
        }
        items.append(item)
    
    # 搜索过滤
    items = _search_filter(items, search, ["name", "display_name", "model"])
    
    return _paginate(items, page, page_size)


@router.get("/radars/{model_id}")
def get_sim_radar(
    model_id: str,
    current_user: User = Depends(get_current_user)
):
    """获取单个仿真雷达模型"""
    configs = _get_radar_configs()
    
    if model_id not in configs:
        raise HTTPException(status_code=404, detail=f"雷达模型 {model_id} 不存在")
    
    config = configs[model_id]
    if hasattr(config, '__dict__'):
        config_dict = {k: v for k, v in config.__dict__.items() if not k.startswith('_')}
    else:
        config_dict = config
    
    return {
        "id": list(configs.keys()).index(model_id) + 1,
        "name": model_id,
        "display_name": config_dict.get("name", model_id),
        "model": config_dict.get("model", model_id),
        "config": config_dict,
        "source": "simulation",
    }


# ============ 传感器模型 ============

@router.get("/sensors")
def list_sim_sensors(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    search: Optional[str] = None,
    sensor_type: Optional[str] = None,  # irst, rwr, maws, eo
    current_user: User = Depends(get_current_user)
):
    """获取仿真传感器模型列表"""
    all_configs = _get_sensor_configs()
    
    items = []
    item_id = 1
    
    # 遍历所有传感器类型
    for stype, sensors in all_configs.items():
        # 如果指定了类型过滤
        if sensor_type and stype != sensor_type:
            continue
            
        for model_id, config in sensors.items():
            # 处理 dataclass
            if hasattr(config, '__dict__'):
                config_dict = {k: v for k, v in config.__dict__.items() if not k.startswith('_')}
            else:
                config_dict = dict(config) if isinstance(config, dict) else {}
            
            # 传感器类型显示名称
            type_names = {
                'irst': 'IRST（红外搜索跟踪）',
                'rwr': 'RWR（雷达告警接收机）',
                'maws': 'MAWS（导弹逼近告警）',
                'eo': 'EO（光电传感器）'
            }
            
            item = {
                "id": item_id,
                "name": model_id,
                "display_name": config_dict.get("name", model_id),
                "model": config_dict.get("model", model_id),
                "sensor_type": stype,
                "sensor_type_name": type_names.get(stype, stype.upper()),
                "description": f"{config_dict.get('name', model_id)} - {type_names.get(stype, stype)}",
                # 通用参数
                "max_range": config_dict.get("max_range", 0),
                "min_range": config_dict.get("min_range", 0),
                # 视场参数
                "azimuth_fov": config_dict.get("azimuth_fov", config_dict.get("azimuth_coverage", 0)),
                "elevation_fov": config_dict.get("elevation_fov", config_dict.get("elevation_coverage", 0)),
                # IRST 参数
                "scan_rate": config_dict.get("scan_rate", 0),
                "max_tracks": config_dict.get("max_tracks", config_dict.get("max_contacts", 0)),
                "detection_threshold": config_dict.get("detection_threshold"),
                "lock_time": config_dict.get("lock_time"),
                # RWR 参数
                "bearing_accuracy": config_dict.get("bearing_accuracy"),
                "sensitivity": config_dict.get("sensitivity"),
                "max_contacts": config_dict.get("max_contacts"),
                # MAWS 参数
                "coverage": config_dict.get("coverage"),
                "update_rate": config_dict.get("update_rate"),
                "imminent_distance": config_dict.get("imminent_distance"),
                "imminent_time": config_dict.get("imminent_time"),
                # EO/DAS 参数
                "wide_fov": config_dict.get("wide_fov"),
                "narrow_fov": config_dict.get("narrow_fov"),
                "das_coverage": config_dict.get("das_coverage"),
                "angular_resolution": config_dict.get("angular_resolution"),
                "identification_range": config_dict.get("identification_range"),
                "laser_range": config_dict.get("laser_range"),
                # 状态
                "is_active": True,
                "source": "simulation",
            }
            items.append(item)
            item_id += 1
    
    # 搜索过滤
    items = _search_filter(items, search, ["name", "display_name", "model", "sensor_type"])
    
    return _paginate(items, page, page_size)


@router.get("/sensors/{sensor_type}/{model_id}")
def get_sim_sensor(
    sensor_type: str,
    model_id: str,
    current_user: User = Depends(get_current_user)
):
    """获取单个仿真传感器模型"""
    all_configs = _get_sensor_configs()
    
    if sensor_type not in all_configs:
        raise HTTPException(status_code=404, detail=f"传感器类型 {sensor_type} 不存在")
    
    sensors = all_configs[sensor_type]
    if model_id not in sensors:
        raise HTTPException(status_code=404, detail=f"传感器模型 {model_id} 不存在")
    
    config = sensors[model_id]
    if hasattr(config, '__dict__'):
        config_dict = {k: v for k, v in config.__dict__.items() if not k.startswith('_')}
    else:
        config_dict = config
    
    return {
        "name": model_id,
        "display_name": config_dict.get("name", model_id),
        "model": config_dict.get("model", model_id),
        "sensor_type": sensor_type,
        "config": config_dict,
        "source": "simulation",
    }


# ============ 干扰弹模型 ============

def _get_countermeasure_configs() -> List[Dict[str, Any]]:
    """获取干扰弹预设配置"""
    try:
        from JSBSim.systems.countermeasures import (
            FLARE_CONFIG_STANDARD, FLARE_CONFIG_ADVANCED, CHAFF_CONFIG_STANDARD,
            CountermeasureType,
        )
        
        def _config_to_dict(config, model_id: str, name: str, variant: str, targets: str) -> Dict:
            cm_type = "flare" if config.cm_type == CountermeasureType.FLARE else "chaff"
            return {
                "id": model_id,
                "name": name,
                "model": model_id,
                "model_name": getattr(config, 'model_name', '') or model_id,
                "cm_type": cm_type,
                "variant": variant,
                "targets": targets,
                "capacity": config.capacity,
                "cooldown_steps": config.cooldown_steps,
                "cooldown_seconds": round(config.cooldown_steps * 0.2, 1),
                "salvo_size": config.salvo_size,
                "intensity": config.intensity,
                "effective_duration_steps": config.effective_duration,
                "effective_duration_seconds": round(config.effective_duration * 0.2, 1),
                "dispersion_radius": config.dispersion_radius,
            }
        
        return [
            _config_to_dict(FLARE_CONFIG_STANDARD, "flare_standard", "标准热焰弹", "standard", "IR红外制导导弹"),
            _config_to_dict(FLARE_CONFIG_ADVANCED, "flare_advanced", "高级热焰弹", "advanced", "IR红外制导导弹"),
            _config_to_dict(CHAFF_CONFIG_STANDARD, "chaff_standard", "标准箔条", "standard", "SARH/ARH雷达制导导弹"),
        ]
    except Exception:
        return []


@router.get("/countermeasures")
def list_sim_countermeasures(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    search: Optional[str] = None,
    cm_type: Optional[str] = None,
    current_user: User = Depends(get_current_user)
):
    """获取干扰弹配置列表"""
    items = _get_countermeasure_configs()
    
    if cm_type:
        items = [i for i in items if i["cm_type"] == cm_type.lower()]
    
    if search:
        search_lower = search.lower()
        items = [i for i in items if search_lower in i["name"].lower() or search_lower in i["model"].lower()]
    
    total = len(items)
    start = (page - 1) * page_size
    end = start + page_size
    
    return {
        "items": items[start:end],
        "total": total,
        "page": page,
        "page_size": page_size,
        "total_pages": ceil(total / page_size) if total > 0 else 1,
        "source": "simulation",
    }


@router.get("/countermeasures/{model_id}")
def get_sim_countermeasure(
    model_id: str,
    current_user: User = Depends(get_current_user)
):
    """获取单个干扰弹配置详情"""
    items = _get_countermeasure_configs()
    for item in items:
        if item["id"] == model_id:
            return item
    raise HTTPException(status_code=404, detail=f"干扰弹配置 '{model_id}' 不存在")


# ============ 统计信息 ============

@router.get("/stats")
def get_sim_stats(
    current_user: User = Depends(get_current_user)
):
    """获取仿真模型统计信息"""
    aircraft_configs = _get_aircraft_configs()
    missile_configs = _get_missile_configs()
    radar_configs = _get_radar_configs()
    sensor_configs = _get_sensor_configs()
    
    aircraft_count = len(aircraft_configs)
    missiles_count = len(missile_configs)
    radars_count = len(radar_configs)
    
    # 统计传感器数量（按类型汇总）
    sensors_count = sum(len(sensors) for sensors in sensor_configs.values())
    irst_count = len(sensor_configs.get('irst', {}))
    rwr_count = len(sensor_configs.get('rwr', {}))
    maws_count = len(sensor_configs.get('maws', {}))
    eo_count = len(sensor_configs.get('eo', {}))
    
    countermeasures = _get_countermeasure_configs()
    countermeasures_count = len(countermeasures)
    
    total = aircraft_count + missiles_count + radars_count + sensors_count + countermeasures_count
    
    # 导弹按制导类型分类
    ir_missiles = sum(1 for c in missile_configs.values() 
                      if getattr(c, 'guidance_type', None) == 'IR' or 
                      (isinstance(c, dict) and c.get('guidance_type') == 'IR'))
    sarh_missiles = sum(1 for c in missile_configs.values() 
                        if getattr(c, 'guidance_type', None) == 'SARH' or 
                        (isinstance(c, dict) and c.get('guidance_type') == 'SARH'))
    arh_missiles = sum(1 for c in missile_configs.values() 
                       if getattr(c, 'guidance_type', None) == 'ARH' or 
                       (isinstance(c, dict) and c.get('guidance_type') == 'ARH'))
    
    return {
        "aircraft": {
            "total": aircraft_count,
            "active": aircraft_count,
            "inactive": 0
        },
        "missiles": {
            "total": missiles_count,
            "active": missiles_count,
            "inactive": 0,
            "by_type": {
                "IR": ir_missiles,
                "SARH": sarh_missiles,
                "ARH": arh_missiles
            }
        },
        "radars": {
            "total": radars_count,
            "active": radars_count,
            "inactive": 0
        },
        "sensors": {
            "total": sensors_count,
            "active": sensors_count,
            "inactive": 0,
            "by_type": {
                "IRST": irst_count,
                "RWR": rwr_count,
                "MAWS": maws_count,
                "EO": eo_count
            }
        },
        "countermeasures": {
            "total": countermeasures_count,
            "active": countermeasures_count,
            "inactive": 0,
            "by_type": {
                "flare": sum(1 for c in countermeasures if c["cm_type"] == "flare"),
                "chaff": sum(1 for c in countermeasures if c["cm_type"] == "chaff"),
            }
        },
        "maps": {
            "total": 0,
            "active": 0,
            "inactive": 0
        },
        "summary": {
            "total": total,
            "active": total,
            "inactive": 0
        },
        "source": "simulation"
    }


# ============ 获取所有可用模型 ============

@router.get("/available")
def get_available_models(
    current_user: User = Depends(get_current_user)
):
    """获取所有可用模型列表"""
    aircraft_configs = _get_aircraft_configs()
    missile_configs = _get_missile_configs()
    radar_configs = _get_radar_configs()
    sensor_configs = _get_sensor_configs()
    
    countermeasures = _get_countermeasure_configs()
    
    return {
        "aircraft": list(aircraft_configs.keys()),
        "missiles": list(missile_configs.keys()),
        "radars": list(radar_configs.keys()),
        "sensors": {
            sensor_type: list(sensors.keys()) 
            for sensor_type, sensors in sensor_configs.items()
        },
        "countermeasures": [c["id"] for c in countermeasures],
    }
