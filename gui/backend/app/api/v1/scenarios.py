"""
场景配置API
"""
import os
import yaml
from typing import List, Optional
from datetime import datetime
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, status, Query
from fastapi.responses import Response
from pydantic import BaseModel
from sqlalchemy.orm import Session
from sqlalchemy import func

from app.api.deps import get_db, get_current_user
from app.models.user import User
from app.models.scenario import Scenario
from app.models.training import TrainingTask
from app.schemas.scenario import (
    ScenarioCreate, 
    ScenarioResponse, 
    ScenarioUpdate,
    ScenarioFileInfo,
    ScenarioStats,
    ScenarioValidationResult,
)

router = APIRouter()

RADAR_GUIDED_MISSILE_MODELS = {
    "AIM-7M",
    "AIM-7F",
    "PL-11",
    "AIM-120A",
    "AIM-120C",
    "AIM-120D",
    "PL-12",
    "PL-15",
}


class FileContentRequest(BaseModel):
    """文件内容请求体"""
    content: str


class YamlContentRequest(BaseModel):
    """YAML内容验证请求体"""
    yaml_content: str


# 场景配置文件目录（相对于项目根目录）
# 获取项目根目录 (web/backend -> CAC)
PROJECT_ROOT = Path(__file__).parent.parent.parent.parent.parent.parent
SCENARIOS_DIR = PROJECT_ROOT / "envs" / "JSBSim" / "configs"


def get_scenario_type_from_path(path: str) -> Optional[str]:
    """从文件路径推断场景类型"""
    parts = path.split("/")
    if len(parts) > 0:
        first_part = parts[0]
        # 场景类型通常是目录名，如 1v1, 2v2, 1
        if first_part in ["1", "1v1", "2v2", "3v2", "3v5", "4v4"]:
            return first_part
    return None


# ========== 静态路由必须在动态路由之前 ==========

@router.get("/files", response_model=List[ScenarioFileInfo])
def get_scenario_files(
    scenario_type: Optional[str] = Query(None, description="按场景类型筛选"),
    current_user: User = Depends(get_current_user)
):
    """获取场景配置文件列表"""
    files = []
    
    if not SCENARIOS_DIR.exists():
        return files
    
    # 扫描所有YAML文件
    for yaml_file in SCENARIOS_DIR.glob("**/*.yaml"):
        try:
            stat = yaml_file.stat()
            relative_path = str(yaml_file.relative_to(SCENARIOS_DIR)).replace("\\", "/")
            directory = str(yaml_file.parent.relative_to(SCENARIOS_DIR)).replace("\\", "/")
            file_scenario_type = get_scenario_type_from_path(relative_path)
            
            # 类型筛选
            if scenario_type and file_scenario_type != scenario_type:
                continue
            
            files.append(ScenarioFileInfo(
                name=yaml_file.name,
                path=relative_path,
                full_path=str(yaml_file),
                directory=directory if directory != "." else "",
                size=stat.st_size,
                modified_time=datetime.fromtimestamp(stat.st_mtime),
                scenario_type=file_scenario_type,
            ))
        except Exception as e:
            # 跳过无法访问的文件
            continue
    
    # 按修改时间倒序排序
    files.sort(key=lambda f: f.modified_time, reverse=True)
    return files


@router.get("/files/content")
def get_file_content(
    path: str = Query(..., description="相对于configs目录的文件路径"),
    current_user: User = Depends(get_current_user)
):
    """获取场景文件内容"""
    file_path = SCENARIOS_DIR / path
    
    if not file_path.exists():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="文件不存在"
        )
    
    # 安全检查：确保路径在SCENARIOS_DIR内
    try:
        file_path.resolve().relative_to(SCENARIOS_DIR.resolve())
    except ValueError:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="访问被拒绝"
        )

    
    try:
        content = file_path.read_text(encoding="utf-8")
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"读取文件失败: {str(e)}"
        )
    
    return {
        "name": file_path.name,
        "path": path,
        "content": content
    }


@router.put("/files/content")
def update_file_content(
    request: FileContentRequest,
    path: str = Query(..., description="相对于configs目录的文件路径"),
    fail_if_exists: bool = Query(False, description="Reject overwrite when target file already exists"),
    current_user: User = Depends(get_current_user)
):
    """更新场景文件内容"""
    file_path = SCENARIOS_DIR / path
    content = request.content
    
    # 安全检查
    try:
        file_path.resolve().relative_to(SCENARIOS_DIR.resolve())
    except ValueError:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="访问被拒绝"
        )

    if fail_if_exists and file_path.exists():
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="File already exists"
        )
    
    # 创建父目录（如果需要）
    file_path.parent.mkdir(parents=True, exist_ok=True)
    
    # 验证YAML格式
    try:
        yaml.safe_load(content)
    except yaml.YAMLError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"YAML格式错误: {str(e)}"
        )
    
    try:
        file_path.write_text(content, encoding="utf-8")
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"保存文件失败: {str(e)}"
        )
    
    return {"message": "文件保存成功", "path": path}


@router.delete("/files")
def delete_file(
    path: str = Query(..., description="相对于configs目录的文件路径"),
    current_user: User = Depends(get_current_user)
):
    """删除场景配置文件"""
    file_path = SCENARIOS_DIR / path
    
    if not file_path.exists():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="文件不存在"
        )
    
    # 安全检查
    try:
        file_path.resolve().relative_to(SCENARIOS_DIR.resolve())
    except ValueError:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="访问被拒绝"
        )
    
    try:
        file_path.unlink()
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"删除文件失败: {str(e)}"
        )
    
    return {"message": "文件已删除", "path": path}


@router.get("/files/download")
def download_file(
    path: str = Query(..., description="相对于configs目录的文件路径"),
    current_user: User = Depends(get_current_user)
):
    """下载场景配置文件"""
    file_path = SCENARIOS_DIR / path
    
    if not file_path.exists():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="文件不存在"
        )
    
    # 安全检查
    try:
        file_path.resolve().relative_to(SCENARIOS_DIR.resolve())
    except ValueError:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="访问被拒绝"
        )
    
    content = file_path.read_text(encoding="utf-8")
    
    return Response(
        content=content,
        media_type="application/x-yaml",
        headers={
            "Content-Disposition": f'attachment; filename="{file_path.name}"'
        }
    )


class FileCopyRequest(BaseModel):
    """文件复制请求体"""
    source_path: str
    target_path: str


@router.post("/files/copy")
def copy_file(
    request: FileCopyRequest,
    current_user: User = Depends(get_current_user),
):
    """复制场景配置文件（文件系统层面）"""
    import shutil

    source = SCENARIOS_DIR / request.source_path
    target = SCENARIOS_DIR / request.target_path

    if not source.exists():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="源文件不存在",
        )

    # 安全检查
    try:
        source.resolve().relative_to(SCENARIOS_DIR.resolve())
        # 目标路径也必须在 SCENARIOS_DIR 内
        target_resolved = (SCENARIOS_DIR / request.target_path).resolve()
        target_resolved.relative_to(SCENARIOS_DIR.resolve())
    except ValueError:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="访问被拒绝：路径超出场景配置目录",
        )

    if target.exists():
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="目标文件已存在",
        )

    # 创建目标目录
    target.parent.mkdir(parents=True, exist_ok=True)

    try:
        shutil.copy2(str(source), str(target))
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"复制文件失败: {str(e)}",
        )

    return {
        "message": "文件复制成功",
        "source_path": request.source_path,
        "target_path": request.target_path,
    }


@router.get("/stats", response_model=ScenarioStats)
def get_scenario_stats(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """获取场景统计信息"""
    # 数据库场景数量
    db_count = db.query(func.count(Scenario.id)).scalar() or 0
    
    # 文件系统统计
    total_files = 0
    by_type: dict = {}
    
    if SCENARIOS_DIR.exists():
        for yaml_file in SCENARIOS_DIR.glob("**/*.yaml"):
            total_files += 1
            relative_path = str(yaml_file.relative_to(SCENARIOS_DIR)).replace("\\", "/")
            scenario_type = get_scenario_type_from_path(relative_path)
            if scenario_type:
                by_type[scenario_type] = by_type.get(scenario_type, 0) + 1
    
    return ScenarioStats(
        total_files=total_files,
        total_db_scenarios=db_count,
        by_type=by_type
    )


@router.post("/validate", response_model=ScenarioValidationResult)
def validate_scenario(
    request: YamlContentRequest,
    current_user: User = Depends(get_current_user)
):
    """验证场景配置"""
    yaml_content = request.yaml_content
    errors = []
    warnings = []
    aircraft_info = None
    
    try:
        config = yaml.safe_load(yaml_content)
    except yaml.YAMLError as e:
        return ScenarioValidationResult(
            is_valid=False,
            errors=[f"YAML格式错误: {str(e)}"],
            warnings=[],
            aircraft_info=None
        )
    
    if not config:
        return ScenarioValidationResult(
            is_valid=False,
            errors=["配置内容为空"],
            warnings=[],
            aircraft_info=None
        )
    
    # 检查必需字段
    if "task" not in config:
        errors.append("缺少必需字段: task")
    task_name = str(config.get("task") or "").strip().lower()
    is_missile_task = ("shoot" in task_name) or ("dodge" in task_name) or ("missile" in task_name)
    
    if "aircraft_configs" not in config:
        errors.append("缺少必需字段: aircraft_configs")
    elif not config["aircraft_configs"]:
        errors.append("aircraft_configs 不能为空")
    else:
        # 分析飞机配置
        aircraft_configs = config.get("aircraft_configs", {})
        default_missile_model = str(config.get("default_missile_model") or "").strip()
        radar_guided_models = set()
        red_missiles = 0
        blue_missiles = 0
        blue_count = 0
        red_count = 0
        aircraft_list = []
        
        for aircraft_id, cfg in aircraft_configs.items():
            if not isinstance(cfg, dict):
                errors.append(f"飞机 {aircraft_id}: 配置必须为对象")
                continue

            color = cfg.get("color", "Unknown")
            if color == "Blue":
                blue_count += 1
            elif color == "Red":
                red_count += 1
            
            aircraft_list.append({
                "id": aircraft_id,
                "color": color,
                "model": cfg.get("model", "Unknown")
            })
            
            # 验证初始状态
            if "init_state" not in cfg:
                errors.append(f"飞机 {aircraft_id}: 缺少初始状态配置")

            # 雷达制导导弹检测（用于提示）
            missile_loadout = cfg.get("missile_loadout")
            if isinstance(missile_loadout, list):
                for model in missile_loadout:
                    model_text = str(model).strip().upper()
                    if model_text in RADAR_GUIDED_MISSILE_MODELS:
                        radar_guided_models.add(model_text)
                missile_count = len(missile_loadout)
            else:
                missile_raw = cfg.get("missile", 0)
                try:
                    missile_count = int(float(missile_raw))
                except (TypeError, ValueError):
                    missile_count = 0
            missile_count = max(0, missile_count)

            if color == "Red":
                red_missiles += missile_count
            elif color == "Blue":
                blue_missiles += missile_count

            if missile_count > 0:
                missile_model = str(
                    cfg.get("missile_type")
                    or default_missile_model
                    or ""
                ).strip().upper()
                if missile_model in RADAR_GUIDED_MISSILE_MODELS:
                    radar_guided_models.add(missile_model)
        
        aircraft_info = {
            "total_count": len(aircraft_configs),
            "blue_count": blue_count,
            "red_count": red_count,
            "aircraft_list": aircraft_list
        }
        
        # 警告
        if blue_count == 0:
            warnings.append("未配置蓝方飞机")
        if red_count == 0:
            warnings.append("未配置红方飞机")
        total_missiles = red_missiles + blue_missiles
        if is_missile_task and total_missiles <= 0:
            errors.append(f"场景任务 '{task_name or 'unknown'}' 为导弹相关任务，但飞机导弹总数为 0")
        if "shoot" in task_name and total_missiles > 0:
            if red_missiles == 0:
                warnings.append("射击任务中红方导弹数为 0，红方将无法发射")
            if blue_missiles == 0:
                warnings.append("射击任务中蓝方导弹数为 0，蓝方将无法发射")
        if "dodge" in task_name and red_missiles > 0 and blue_missiles == 0:
            warnings.append("躲弹任务仅红方有导弹，通常应由蓝方携弹以训练红方规避")

        if radar_guided_models and not bool(config.get("enable_sensor_system", False)):
            models_text = ", ".join(sorted(radar_guided_models))
            warnings.append(
                f"检测到雷达制导导弹（{models_text}），但未开启 enable_sensor_system（雷达），可能导致导弹无法正常搜索/制导"
            )

    # 观测开关与子系统开关一致性
    if bool(config.get("use_sensor_obs", False)) and not bool(config.get("enable_sensor_system", False)):
        warnings.append("use_sensor_obs=true 但 enable_sensor_system=false，传感器观测可能与预期不符")
    if bool(config.get("use_tactical_obs", False)) and not bool(config.get("enable_situation_awareness", False)):
        warnings.append("use_tactical_obs=true 但 enable_situation_awareness=false，战术观测将退化为简化信息")
    if bool(config.get("use_situation_obs", False)) and not bool(config.get("enable_situation_awareness", False)):
        warnings.append("use_situation_obs=true 但 enable_situation_awareness=false，态势观测可能为空")
    if bool(config.get("use_mission_obs", False)) and not bool(config.get("enable_command_decision", False)):
        warnings.append("use_mission_obs=true 但 enable_command_decision=false，任务观测可能为空")
    if bool(config.get("use_path_obs", False)) and not bool(config.get("enable_path_planning", False)):
        warnings.append("use_path_obs=true 但 enable_path_planning=false，路径观测可能为空")
    if bool(config.get("use_formation_rewards", False)) and not bool(config.get("use_formation_obs", False)):
        warnings.append("use_formation_rewards=true 但 use_formation_obs=false，编队奖励效果可能受限")
    if bool(config.get("use_formation_rewards", False)) and not bool(config.get("use_comm_obs", False)):
        warnings.append("use_formation_rewards=true 但 use_comm_obs=false，编队奖励效果可能受限")
    if bool(config.get("enable_tactics_module", False)) and not bool(config.get("enable_situation_awareness", False)):
        warnings.append("enable_tactics_module=true 但 enable_situation_awareness=false，战术推荐效果可能受限")
    
    errors = list(dict.fromkeys(errors))
    warnings = list(dict.fromkeys(warnings))

    return ScenarioValidationResult(
        is_valid=len(errors) == 0,
        errors=errors,
        warnings=warnings,
        aircraft_info=aircraft_info
    )


@router.get("/", response_model=List[ScenarioResponse])
def list_scenarios(
    skip: int = 0,
    limit: int = 50,
    scenario_type: Optional[str] = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """获取场景列表"""
    query = db.query(Scenario)
    
    # 用户只能看到自己的和公开的场景
    query = query.filter(
        (Scenario.user_id == current_user.id) | (Scenario.is_public == True)
    )
    
    if scenario_type:
        query = query.filter(Scenario.scenario_type == scenario_type)
    
    scenarios = query.order_by(Scenario.created_at.desc()).offset(skip).limit(limit).all()
    return scenarios


@router.get("/{scenario_id}", response_model=ScenarioResponse)
def get_scenario(
    scenario_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """获取场景详情"""
    scenario = db.query(Scenario).filter(Scenario.id == scenario_id).first()
    
    if not scenario:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="场景不存在"
        )
    
    # 检查访问权限
    if scenario.user_id != current_user.id and not scenario.is_public:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="无权访问此场景"
        )
    
    return scenario


@router.post("/", response_model=ScenarioResponse, status_code=status.HTTP_201_CREATED)
def create_scenario(
    scenario_in: ScenarioCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """创建场景"""
    scenario = Scenario(
        **scenario_in.model_dump(),
        user_id=current_user.id
    )
    db.add(scenario)
    try:
        db.commit()
        db.refresh(scenario)
    except Exception as e:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"创建场景失败: {str(e)}"
        )
    return scenario


@router.put("/{scenario_id}", response_model=ScenarioResponse)
def update_scenario(
    scenario_id: int,
    scenario_update: ScenarioUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """更新场景"""
    scenario = db.query(Scenario).filter(Scenario.id == scenario_id).first()
    
    if not scenario:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="场景不存在"
        )
    
    if scenario.user_id != current_user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="无权修改此场景"
        )
    
    update_data = scenario_update.model_dump(exclude_unset=True)
    for field, value in update_data.items():
        setattr(scenario, field, value)
    
    try:
        db.commit()
        db.refresh(scenario)
    except Exception as e:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"更新场景失败: {str(e)}"
        )
    return scenario


@router.delete("/{scenario_id}")
def delete_scenario(
    scenario_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """删除场景"""
    scenario = db.query(Scenario).filter(Scenario.id == scenario_id).first()
    
    if not scenario:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="场景不存在"
        )
    
    if scenario.user_id != current_user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="无权删除此场景"
        )

    # 兼容外键约束：训练任务的 scenario_id 为可空字段，删除场景前先解除引用
    db.query(TrainingTask).filter(TrainingTask.scenario_id == scenario_id).update(
        {TrainingTask.scenario_id: None},
        synchronize_session=False,
    )

    try:
        db.delete(scenario)
        db.commit()
    except Exception as e:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"删除场景失败: {str(e)}"
        )
    return {"message": "场景已删除"}


@router.post("/{scenario_id}/duplicate", response_model=ScenarioResponse)
def duplicate_scenario(
    scenario_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """复制场景"""
    original = db.query(Scenario).filter(Scenario.id == scenario_id).first()
    
    if not original:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="场景不存在"
        )
    
    # 检查访问权限
    if original.user_id != current_user.id and not original.is_public:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="无权复制此场景"
        )
    
    # 创建数据库副本
    new_scenario = Scenario(
        name=f"{original.name} (副本)",
        description=original.description,
        scenario_type=original.scenario_type,
        config=original.config,
        is_public=False,
        user_id=current_user.id
    )
    
    db.add(new_scenario)
    db.commit()
    db.refresh(new_scenario)

    # 如果场景 config 中包含 YAML 文件路径，尝试复制文件
    import shutil
    if original.config and isinstance(original.config, dict):
        yaml_path = original.config.get("yaml_path") or original.config.get("config_file")
        if yaml_path:
            source = SCENARIOS_DIR / yaml_path
            if source.exists():
                # 生成新文件名（添加 _copy 后缀）
                stem = source.stem
                suffix = source.suffix
                target = source.parent / f"{stem}_copy_{new_scenario.id}{suffix}"
                try:
                    shutil.copy2(str(source), str(target))
                    new_config = dict(new_scenario.config)
                    config_key = "yaml_path" if "yaml_path" in original.config else "config_file"
                    new_config[config_key] = str(target.relative_to(SCENARIOS_DIR)).replace("\\", "/")
                    new_scenario.config = new_config
                    db.commit()
                    db.refresh(new_scenario)
                except Exception:
                    pass  # 文件复制失败不阻塞数据库复制

    return new_scenario
