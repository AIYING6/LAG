"""
战术管理API - 战术库查询、战术发现、行为树管理、自定义战术CRUD
"""
import os
import sys
import json
from typing import Any, Dict, List, Optional
from datetime import datetime

from fastapi import APIRouter, HTTPException, status, Query, Depends, UploadFile, File
from pydantic import BaseModel
from sqlalchemy.orm import Session

# 添加项目根路径以导入战术模块
_project_root = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..', '..', '..', '..'))
if _project_root not in sys.path:
    sys.path.insert(0, _project_root)

try:
    from envs.JSBSim.systems.tactics import (
        TacticLibrary,
        TacticValidator,
        TacticVisualizer,
    )
    from envs.JSBSim.systems.tactics.tactic_definition import (
        Tactic, TacticPrecondition, TacticType,
    )
    from envs.JSBSim.systems.tactics.behavior_tree import TacticTreeBuilder
    from envs.JSBSim.systems.tactics import tactic_io
    HAS_TACTICS = True
except ImportError:
    HAS_TACTICS = False

router = APIRouter()


# ============ 响应模型 ============

class TacticResponse(BaseModel):
    """战术响应"""
    tactic_id: str
    name: str
    tactic_type: str
    description: str
    behavior_tree_id: Optional[str] = None
    behavior_tree: Optional[Dict[str, Any]] = None
    preconditions: Dict[str, Any] = {}
    success_rate: float = 0.0
    average_reward: float = 0.0
    usage_count: int = 0
    outcome_count: int = 0
    elo_rating: float = 1000.0


class TacticCreateRequest(BaseModel):
    """创建战术请求"""
    tactic_id: str
    name: str
    tactic_type: str = "OFFENSIVE"
    description: str = ""
    behavior_tree_id: Optional[str] = None
    behavior_tree: Optional[Dict[str, Any]] = None
    preconditions: Dict[str, Any] = {}
    applicable_scenarios: Optional[List[str]] = None
    tags: Optional[List[str]] = None


class BehaviorTreeInfo(BaseModel):
    """行为树信息"""
    tree_id: str
    description: str = ""


class ValidationResponse(BaseModel):
    """验证响应"""
    valid: bool
    issues: List[Dict[str, Any]] = []


class TacticStatItem(BaseModel):
    """战术统计条目（用于战术库展示）"""
    tactic_id: str
    usage_count: int = 0
    win_count: int = 0
    outcome_count: int = 0
    success_rate: float = 0.0
    average_reward: float = 0.0
    elo_rating: Optional[float] = None


class TacticsStatsScopeResponse(BaseModel):
    """战术统计范围响应"""
    scope: str
    task_id: Optional[int] = None
    updated_at: Optional[str] = None
    stats: Dict[str, TacticStatItem] = {}


def _normalize_simple_value(value: Any) -> Optional[Any]:
    """将值规范化为可 JSON 序列化的简单类型，不可序列化返回 None。"""
    if value is None or isinstance(value, (bool, int, float, str)):
        return value
    if hasattr(value, "item"):  # numpy scalar
        try:
            return value.item()
        except Exception:
            return None
    if isinstance(value, (list, tuple)):
        normalized = []
        for item in value:
            norm = _normalize_simple_value(item)
            if norm is None:
                return None
            normalized.append(norm)
        return normalized
    if isinstance(value, dict):
        normalized_dict: Dict[str, Any] = {}
        for k, v in value.items():
            if not isinstance(k, str):
                return None
            norm = _normalize_simple_value(v)
            if norm is None:
                return None
            normalized_dict[k] = norm
        return normalized_dict
    return None


def _classify_bt_node(node: Any) -> str:
    """将运行时行为树节点映射到前端节点类型。"""
    cls_name = type(node).__name__.lower()
    if cls_name in ("sequence", "selector", "parallel"):
        return cls_name
    if cls_name == "priorityselector":
        return "selector"
    if hasattr(node, "children"):
        return "sequence"
    if hasattr(node, "child"):
        return "decorator"
    if "condition" in cls_name:
        return "condition"
    return "action"


def _serialize_bt_node(node: Any, counter: List[int]) -> Dict[str, Any]:
    """序列化运行时 BTNode 为前端可视化 JSON 节点。"""
    counter[0] += 1
    node_id = f"node_{counter[0]}"
    payload: Dict[str, Any] = {
        "id": node_id,
        "type": _classify_bt_node(node),
        "name": getattr(node, "name", type(node).__name__),
    }

    params: Dict[str, Any] = {}
    for key, value in getattr(node, "__dict__", {}).items():
        if key.startswith("_") or key in ("name", "status", "children", "child", "condition"):
            continue
        normalized = _normalize_simple_value(value)
        if normalized is not None:
            params[key] = normalized
    if params:
        payload["parameters"] = params

    children: List[Dict[str, Any]] = []
    if hasattr(node, "children") and isinstance(node.children, list):
        for child in node.children:
            children.append(_serialize_bt_node(child, counter))
    elif hasattr(node, "child") and getattr(node, "child", None) is not None:
        children.append(_serialize_bt_node(node.child, counter))
    if children:
        payload["children"] = children

    return payload


def _serialize_behavior_tree(tree: Optional[Any]) -> Optional[Dict[str, Any]]:
    """序列化行为树对象。"""
    if tree is None or not hasattr(tree, "root"):
        return None
    try:
        return _serialize_bt_node(tree.root, [0])
    except Exception:
        return None


def _classify_config_node(node_type: str, has_children: bool) -> str:
    """将 YAML 配置中的节点类型映射到前端节点类型。"""
    lower = str(node_type or "").lower()
    if lower in ("sequence", "selector", "parallel"):
        return lower
    if lower in ("priorityselector",):
        return "selector"
    if lower in ("inverter", "repeat", "timeout", "condition", "reactivecondition"):
        return "decorator"
    if lower.endswith("condition"):
        return "condition"
    if has_children:
        return "sequence"
    return "action"


def _serialize_tree_from_config(tree_def: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """将 YAML 行为树定义转换为前端节点 JSON。"""
    if not tree_def or not isinstance(tree_def, dict):
        return None
    root_def = tree_def.get("root")
    if not isinstance(root_def, dict):
        return None

    def _walk(node_def: Dict[str, Any], counter: List[int]) -> Dict[str, Any]:
        counter[0] += 1
        node_type_name = str(node_def.get("type", "Action"))
        children_defs = node_def.get("children", [])
        has_children = isinstance(children_defs, list) and len(children_defs) > 0
        payload: Dict[str, Any] = {
            "id": f"node_{counter[0]}",
            "type": _classify_config_node(node_type_name, has_children),
            "name": str(node_def.get("name") or node_type_name),
        }
        params = node_def.get("params", {})
        normalized = _normalize_simple_value(params)
        if isinstance(normalized, dict) and normalized:
            payload["parameters"] = normalized
        if has_children:
            payload["children"] = [
                _walk(child_def, counter)
                for child_def in children_defs
                if isinstance(child_def, dict)
            ]
        return payload

    try:
        return _walk(root_def, [0])
    except Exception:
        return None


def _tactic_to_response(tactic: "Tactic", behavior_tree: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """将 Tactic 对象转为响应字典"""
    return {
        "tactic_id": tactic.tactic_id,
        "name": tactic.name,
        "tactic_type": tactic.tactic_type.name,
        "description": tactic.description,
        "behavior_tree_id": tactic.behavior_tree_id,
        "behavior_tree": behavior_tree,
        "preconditions": {
            "min_altitude": tactic.preconditions.min_altitude,
            "max_altitude": tactic.preconditions.max_altitude,
            "min_speed": tactic.preconditions.min_speed,
            "max_threat_level": tactic.preconditions.max_threat_level,
            "min_fuel_percent": tactic.preconditions.min_fuel_percent,
            "max_fuel_percent": tactic.preconditions.max_fuel_percent,
            "min_missiles": tactic.preconditions.min_missiles,
            "requires_radar_lock": tactic.preconditions.requires_radar_lock,
            "requires_wingman": tactic.preconditions.requires_wingman,
            "max_enemies": tactic.preconditions.max_enemies,
            "min_energy_advantage": tactic.preconditions.min_energy_advantage,
        },
        "success_rate": tactic.success_rate,
        "average_reward": tactic.average_reward,
        "usage_count": tactic.usage_count,
        "outcome_count": tactic.outcome_count,
        "elo_rating": tactic.elo_rating,
    }


# ============ 数据库依赖 ============

def _get_db():
    """获取数据库会话"""
    try:
        from database.session import SessionLocal
        db = SessionLocal()
        try:
            yield db
        finally:
            db.close()
    except Exception:
        # 数据库不可用时 yield None
        yield None

# ============ 预定义战术查询 ============

@router.get("/predefined", summary="获取所有预定义战术")
def get_predefined_tactics():
    """获取系统内置的所有预定义战术（代码定义 + YAML 配置）"""
    if not HAS_TACTICS:
        raise HTTPException(status_code=503, detail="Tactics module not available")

    tactics_by_id: Dict[str, Dict[str, Any]] = {}
    yaml_tree_defs: Dict[str, Dict[str, Any]] = {}

    # 1. 从 TacticLibrary 获取代码定义的预定义战术
    try:
        lib = TacticLibrary(owner=None, config=None)
        for tactic in lib._registry.all():
            bt = lib.behavior_trees.get(tactic.behavior_tree_id) if tactic.behavior_tree_id else None
            tactics_by_id[tactic.tactic_id] = _tactic_to_response(
                tactic, behavior_tree=_serialize_behavior_tree(bt)
            )
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to load predefined tactics: {e}")

    # 2. 合并默认 YAML 配置中的预定义战术（若存在同 ID，YAML 版本覆盖）
    try:
        data = tactic_io.load_tactics_config("default_tactics")
        yaml_tree_defs = data.get("behavior_trees", {}) or {}
        for spec in data.get("tactics", []):
            try:
                tactic = tactic_io.build_tactic_from_config(spec)
                tree_json = None
                tree_id = tactic.behavior_tree_id
                if tree_id:
                    bt = lib.behavior_trees.get(tree_id)
                    tree_json = _serialize_behavior_tree(bt)
                    if tree_json is None:
                        tree_json = _serialize_tree_from_config(yaml_tree_defs.get(tree_id))
                tactics_by_id[tactic.tactic_id] = _tactic_to_response(tactic, behavior_tree=tree_json)
            except Exception:
                continue
    except Exception:
        # 保持接口可用性：即使 YAML 加载失败，仍返回代码内置战术。
        pass

    tactics = list(tactics_by_id.values())
    return {"tactics": tactics, "count": len(tactics)}


@router.get("/from-config", summary="从配置文件加载战术")
def get_tactics_from_config(config_name: str = Query("default_tactics", description="配置文件名")):
    """从 YAML 配置文件加载战术定义"""
    if not HAS_TACTICS:
        raise HTTPException(status_code=503, detail="Tactics module not available")

    try:
        data = tactic_io.load_tactics_config(config_name)
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail=f"Config file not found: {config_name}")
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to load config: {e}")

    tactics = []
    tree_defs = data.get("behavior_trees", {}) or {}
    for spec in data.get("tactics", []):
        try:
            tactic = tactic_io.build_tactic_from_config(spec)
            tree_json = None
            if tactic.behavior_tree_id:
                tree_json = _serialize_tree_from_config(tree_defs.get(tactic.behavior_tree_id))
            tactics.append(_tactic_to_response(tactic, behavior_tree=tree_json))
        except Exception:
            continue

    behavior_trees = list(data.get("behavior_trees", {}).keys())

    return {
        "config_name": config_name,
        "tactics": tactics,
        "behavior_trees": behavior_trees,
        "count": len(tactics),
    }


# ============ 行为树查询 ============

@router.get("/behavior-trees", summary="获取所有可用的预定义行为树")
def get_available_behavior_trees():
    """获取所有通过代码定义的预定义行为树 ID 列表"""
    if not HAS_TACTICS:
        raise HTTPException(status_code=503, detail="Tactics module not available")

    builders = TacticTreeBuilder.get_all_builders()
    trees = []
    for tree_id in builders:
        trees.append({
            "tree_id": tree_id,
            "category": _categorize_tree(tree_id),
        })

    return {"behavior_trees": trees, "count": len(trees)}


def _categorize_tree(tree_id: str) -> str:
    """根据行为树 ID 推断类别"""
    if "bvr" in tree_id:
        return "BVR"
    if "wvr" in tree_id or "dogfight" in tree_id or "gun" in tree_id or "energy" in tree_id:
        return "WVR"
    if "defensive" in tree_id or "evade" in tree_id or "evasion" in tree_id or "notch" in tree_id or "break" in tree_id:
        return "Defense"
    if "cooperative" in tree_id or "drag" in tree_id or "high_low" in tree_id or "mutual" in tree_id or "handoff" in tree_id:
        return "Cooperative"
    if "ambush" in tree_id or "reconnaissance" in tree_id or "disengage" in tree_id or "reactive" in tree_id:
        return "Special"
    return "Other"


# ============ 战术类型和常量 ============

@router.get("/types", summary="获取所有战术类型")
def get_tactic_types():
    """获取系统支持的战术类型枚举"""
    if not HAS_TACTICS:
        raise HTTPException(status_code=503, detail="Tactics module not available")

    types = [{"name": t.name, "value": t.value} for t in TacticType]
    return {"types": types}


# ============ 战术验证 ============

@router.post("/validate", summary="验证战术配置")
def validate_tactic(request: TacticCreateRequest):
    """验证战术配置是否有效"""
    if not HAS_TACTICS:
        raise HTTPException(status_code=503, detail="Tactics module not available")

    validator = TacticValidator()

    # 构建 Tactic 对象用于验证
    try:
        tactic_type = TacticType[request.tactic_type.upper()]
    except KeyError:
        return ValidationResponse(
            valid=False,
            issues=[{"severity": "error", "message": f"Unknown tactic type: {request.tactic_type}"}],
        )

    tactic = Tactic(
        tactic_id=request.tactic_id,
        name=request.name,
        tactic_type=tactic_type,
        description=request.description,
        behavior_tree_id=request.behavior_tree_id,
        preconditions=TacticPrecondition(**request.preconditions) if request.preconditions else TacticPrecondition(),
    )

    result = validator.validate(tactic)

    issues = []
    for issue in result.issues:
        issues.append({
            "severity": issue.severity,
            "field": issue.field,
            "message": issue.message,
        })

    return ValidationResponse(valid=result.is_valid, issues=issues)


# ============ YAML 配置管理 ============

@router.get("/configs", summary="列出可用的战术配置文件")
def list_tactic_configs():
    """列出 system_configs 目录下所有战术配置 YAML 文件"""
    configs = []

    # 搜索 system_configs 目录
    system_configs_dir = os.path.join(_project_root, "envs", "JSBSim", "system_configs")
    if os.path.isdir(system_configs_dir):
        for fname in os.listdir(system_configs_dir):
            if fname.endswith(('.yaml', '.yml')) and 'tactic' in fname.lower():
                fpath = os.path.join(system_configs_dir, fname)
                configs.append({
                    "name": os.path.splitext(fname)[0],
                    "filename": fname,
                    "size": os.path.getsize(fpath),
                })

    return {"configs": configs, "count": len(configs)}


@router.get("/visualize/{tactic_id}", summary="可视化行为树")
def visualize_behavior_tree(tactic_id: str):
    """获取指定战术的行为树可视化（文本格式）"""
    if not HAS_TACTICS:
        raise HTTPException(status_code=503, detail="Tactics module not available")

    builders = TacticTreeBuilder.get_all_builders()
    if tactic_id not in builders:
        raise HTTPException(status_code=404, detail=f"Behavior tree not found: {tactic_id}")

    try:
        tree = builders[tactic_id]()
        visualizer = TacticVisualizer()
        text_viz = visualizer.visualize_behavior_tree(tree)
        graphviz_viz = visualizer.export_graphviz(tree)

        return {
            "tactic_id": tactic_id,
            "text": text_viz,
            "graphviz": graphviz_viz,
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Visualization failed: {e}")


# ============ 战术统计 ============

def _safe_int(value: Any, default: int = 0) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _safe_float(value: Any, default: float = 0.0) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _aggregate_tactics_from_episodes(episodes) -> Dict[str, Dict[str, Any]]:
    stats: Dict[str, Dict[str, Any]] = {}

    for ep in episodes:
        extra = ep.extra_data or {}
        tactics_blob = extra.get("tactics")
        tactics_success = extra.get("tactics_success")
        tactics_reward = extra.get("tactics_reward")

        if isinstance(tactics_blob, dict) and tactics_blob:
            for tid, raw_count in tactics_blob.items():
                cnt = _safe_int(raw_count, default=1)
                if cnt <= 0:
                    continue

                entry = stats.setdefault(tid, {
                    "usage_count": 0,
                    "win_count": 0,
                    "outcome_count": 0,
                    "reward_sum": 0.0,
                    "reward_count": 0,
                })

                win_inc = 0
                if isinstance(tactics_success, dict) and tid in tactics_success:
                    win_inc = _safe_int(tactics_success.get(tid), default=0)
                elif extra.get("success") is not None:
                    win_inc = cnt if bool(extra.get("success")) else 0

                entry["usage_count"] += cnt
                entry["outcome_count"] += cnt
                entry["win_count"] += max(win_inc, 0)

                if isinstance(tactics_reward, dict) and tid in tactics_reward:
                    avg_reward = _safe_float(tactics_reward.get(tid), default=None)
                    if avg_reward is not None:
                        entry["reward_sum"] += avg_reward * cnt
                        entry["reward_count"] += cnt
        else:
            tactic = extra.get("tactic_name") or extra.get("tactic")
            if tactic:
                entry = stats.setdefault(tactic, {
                    "usage_count": 0,
                    "win_count": 0,
                    "outcome_count": 0,
                    "reward_sum": 0.0,
                    "reward_count": 0,
                })
                entry["usage_count"] += 1
                entry["outcome_count"] += 1
                if extra.get("success") is True or ep.win is True:
                    entry["win_count"] += 1

    # finalize rates
    result: Dict[str, Dict[str, Any]] = {}
    for tid, entry in stats.items():
        usage = entry.get("usage_count", 0)
        wins = entry.get("win_count", 0)
        reward_count = entry.get("reward_count", 0)
        result[tid] = {
            "tactic_id": tid,
            "usage_count": usage,
            "win_count": wins,
            "outcome_count": entry.get("outcome_count", usage),
            "success_rate": round(wins / usage, 6) if usage > 0 else 0.0,
            "average_reward": round(entry["reward_sum"] / reward_count, 6) if reward_count > 0 else 0.0,
        }

    return result


@router.get("/stats", summary="获取战术统计（全局/最近任务）")
def get_tactics_stats_scope(
    scope: str = Query("global", description="统计范围: global | recent"),
    db: Session = Depends(_get_db),
):
    if db is None:
        return {"scope": scope, "stats": {}}

    scope = str(scope or "global").lower()
    if scope not in ("global", "recent"):
        raise HTTPException(status_code=400, detail="Invalid scope; use 'global' or 'recent'")

    if scope == "global":
        try:
            from app.models.tactic_stats import TacticStat
        except Exception:
            return {"scope": scope, "stats": {}}

        rows = db.query(TacticStat).all()
        stats = {
            row.tactic_id: {
                "tactic_id": row.tactic_id,
                "usage_count": row.usage_count,
                "win_count": row.win_count,
                "outcome_count": row.outcome_count,
                "success_rate": float(row.success_rate or 0.0),
                "average_reward": float(row.average_reward or 0.0),
                "elo_rating": float(row.elo_rating) if row.elo_rating is not None else None,
            }
            for row in rows
        }
        updated_at = None
        if rows:
            latest = max((r.updated_at for r in rows if r.updated_at), default=None)
            updated_at = latest.isoformat() if latest else None
        else:
            # Fallback: compute from existing episodes if global stats not yet built.
            from app.models.training import TrainingEpisode
            episodes = db.query(TrainingEpisode).all()
            stats = _aggregate_tactics_from_episodes(episodes)
            if episodes:
                latest_ep = max((ep.created_at for ep in episodes if ep.created_at), default=None)
                updated_at = latest_ep.isoformat() if latest_ep else None

        return {
            "scope": scope,
            "task_id": None,
            "updated_at": updated_at,
            "stats": stats,
        }

    # recent scope
    from app.models.training import TrainingEpisode, TrainingTask

    latest_ep = db.query(TrainingEpisode).order_by(TrainingEpisode.created_at.desc()).first()
    if latest_ep is None:
        return {"scope": scope, "task_id": None, "stats": {}}

    task_id = latest_ep.task_id
    episodes = db.query(TrainingEpisode).filter(TrainingEpisode.task_id == task_id).all()
    stats = _aggregate_tactics_from_episodes(episodes)
    if stats:
        try:
            from app.models.tactic_stats import TacticStat
            rows = db.query(TacticStat).filter(TacticStat.tactic_id.in_(list(stats.keys()))).all()
            for row in rows:
                if row.tactic_id in stats:
                    stats[row.tactic_id]["elo_rating"] = float(row.elo_rating) if row.elo_rating is not None else None
        except Exception:
            pass

    task = db.query(TrainingTask).filter(TrainingTask.id == task_id).first()
    updated_at = None
    if task and task.updated_at:
        updated_at = task.updated_at.isoformat()
    elif latest_ep and latest_ep.created_at:
        updated_at = latest_ep.created_at.isoformat()

    return {
        "scope": scope,
        "task_id": task_id,
        "updated_at": updated_at,
        "stats": stats,
    }



# ============ 自定义战术 CRUD ============

class TacticUpdateRequest(BaseModel):
    """更新战术请求"""
    name: Optional[str] = None
    description: Optional[str] = None
    tactic_type: Optional[str] = None
    behavior_tree_id: Optional[str] = None
    behavior_tree: Optional[Dict[str, Any]] = None
    preconditions: Optional[Dict[str, Any]] = None
    applicable_scenarios: Optional[List[str]] = None
    tags: Optional[List[str]] = None


@router.get("/custom", summary="获取所有自定义战术")
def list_custom_tactics(
    type: Optional[str] = Query(None, description="按类型过滤"),
    search: Optional[str] = Query(None, description="搜索关键词"),
    sort_by: str = Query("created_at", description="排序字段"),
    sort_order: str = Query("desc", description="排序方向"),
    db: Session = Depends(_get_db),
):
    """获取所有用户自定义战术"""
    if db is None:
        return {"tactics": [], "count": 0, "message": "Database not available"}

    try:
        from app.models.tactic import CustomTactic
    except ImportError:
        return {"tactics": [], "count": 0, "message": "Tactic model not available"}

    query = db.query(CustomTactic)

    if type:
        query = query.filter(CustomTactic.tactic_type == type.upper())
    if search:
        search_term = f"%{search}%"
        query = query.filter(
            (CustomTactic.name.ilike(search_term)) |
            (CustomTactic.tactic_id.ilike(search_term)) |
            (CustomTactic.description.ilike(search_term))
        )

    # 排序
    sort_col = getattr(CustomTactic, sort_by, CustomTactic.created_at)
    if sort_order == "desc":
        query = query.order_by(sort_col.desc())
    else:
        query = query.order_by(sort_col.asc())

    tactics = query.all()
    return {
        "tactics": [t.to_dict() for t in tactics],
        "count": len(tactics),
    }


@router.get("/custom/{tactic_id}", summary="获取单个自定义战术")
def get_custom_tactic(tactic_id: str, db: Session = Depends(_get_db)):
    """获取单个自定义战术详情"""
    if db is None:
        raise HTTPException(status_code=503, detail="Database not available")

    from app.models.tactic import CustomTactic
    tactic = db.query(CustomTactic).filter(CustomTactic.tactic_id == tactic_id).first()
    if not tactic:
        raise HTTPException(status_code=404, detail=f"Tactic not found: {tactic_id}")

    return tactic.to_dict()


@router.post("/custom", summary="创建自定义战术", status_code=201)
def create_custom_tactic(request: TacticCreateRequest, db: Session = Depends(_get_db)):
    """创建新的自定义战术"""
    if db is None:
        raise HTTPException(status_code=503, detail="Database not available")

    from app.models.tactic import CustomTactic

    # 检查 ID 唯一性
    existing = db.query(CustomTactic).filter(CustomTactic.tactic_id == request.tactic_id).first()
    if existing:
        raise HTTPException(status_code=409, detail=f"Tactic ID already exists: {request.tactic_id}")

    tactic = CustomTactic(
        tactic_id=request.tactic_id,
        name=request.name,
        tactic_type=request.tactic_type.upper(),
        description=request.description,
        behavior_tree_id=request.behavior_tree_id,
        behavior_tree=request.behavior_tree,
        preconditions=request.preconditions,
        applicable_scenarios=request.applicable_scenarios or [],
        tags=request.tags or [],
        source="user",
    )

    db.add(tactic)
    db.commit()
    db.refresh(tactic)
    return tactic.to_dict()


@router.put("/custom/{tactic_id}", summary="更新自定义战术")
def update_custom_tactic(tactic_id: str, request: TacticUpdateRequest, db: Session = Depends(_get_db)):
    """更新已有的自定义战术"""
    if db is None:
        raise HTTPException(status_code=503, detail="Database not available")

    from app.models.tactic import CustomTactic
    tactic = db.query(CustomTactic).filter(CustomTactic.tactic_id == tactic_id).first()
    if not tactic:
        raise HTTPException(status_code=404, detail=f"Tactic not found: {tactic_id}")

    if tactic.is_builtin:
        raise HTTPException(status_code=403, detail="Cannot modify built-in tactic")

    # 只更新提供的字段
    update_data = request.dict(exclude_unset=True)
    for key, value in update_data.items():
        if value is not None:
            if key == "tactic_type":
                value = value.upper()
            setattr(tactic, key, value)

    tactic.updated_at = datetime.utcnow()
    db.commit()
    db.refresh(tactic)
    return tactic.to_dict()


@router.delete("/custom/{tactic_id}", summary="删除自定义战术")
def delete_custom_tactic(tactic_id: str, db: Session = Depends(_get_db)):
    """删除自定义战术"""
    if db is None:
        raise HTTPException(status_code=503, detail="Database not available")

    from app.models.tactic import CustomTactic
    tactic = db.query(CustomTactic).filter(CustomTactic.tactic_id == tactic_id).first()
    if not tactic:
        raise HTTPException(status_code=404, detail=f"Tactic not found: {tactic_id}")

    if tactic.is_builtin:
        raise HTTPException(status_code=403, detail="Cannot delete built-in tactic")

    db.delete(tactic)
    db.commit()
    return {"message": f"Tactic {tactic_id} deleted"}


@router.post("/custom/{tactic_id}/duplicate", summary="复制战术")
def duplicate_custom_tactic(
    tactic_id: str,
    new_id: str = Query(..., description="新战术ID"),
    new_name: str = Query(..., description="新战术名称"),
    db: Session = Depends(_get_db),
):
    """复制一个战术为新的自定义战术"""
    if db is None:
        raise HTTPException(status_code=503, detail="Database not available")

    from app.models.tactic import CustomTactic

    # 检查新 ID 唯一性
    if db.query(CustomTactic).filter(CustomTactic.tactic_id == new_id).first():
        raise HTTPException(status_code=409, detail=f"Tactic ID already exists: {new_id}")

    # 查找源战术（可以是数据库中的，也可以是预定义的）
    source = db.query(CustomTactic).filter(CustomTactic.tactic_id == tactic_id).first()
    source_dict = source.to_dict() if source else None

    # 如果数据库中没有，尝试从预定义战术中查找
    if source_dict is None and HAS_TACTICS:
        try:
            lib = TacticLibrary(owner=None, config=None)
            tactic_obj = lib._registry.get(tactic_id)
            if tactic_obj:
                source_dict = _tactic_to_response(tactic_obj)
        except Exception:
            pass

    if source_dict is None:
        raise HTTPException(status_code=404, detail=f"Source tactic not found: {tactic_id}")

    new_tactic = CustomTactic(
        tactic_id=new_id,
        name=new_name,
        tactic_type=source_dict.get("tactic_type", "OFFENSIVE"),
        description=source_dict.get("description", ""),
        behavior_tree_id=source_dict.get("behavior_tree_id"),
        behavior_tree=source_dict.get("behavior_tree"),
        preconditions=source_dict.get("preconditions", {}),
        applicable_scenarios=source_dict.get("applicable_scenarios", []),
        source="user",
        tags=source_dict.get("tags", []),
    )

    db.add(new_tactic)
    db.commit()
    db.refresh(new_tactic)
    return new_tactic.to_dict()


# ============ 导入/导出 ============

@router.post("/import-yaml", summary="从 YAML 导入战术")
async def import_tactic_yaml(
    file: UploadFile = File(..., description="YAML 文件"),
    db: Session = Depends(_get_db),
):
    """从 YAML 文件导入战术配置"""
    if db is None:
        raise HTTPException(status_code=503, detail="Database not available")

    content = await file.read()
    try:
        import yaml
        data = yaml.safe_load(content.decode("utf-8"))
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"Invalid YAML: {e}")

    if not isinstance(data, dict):
        raise HTTPException(status_code=400, detail="YAML must contain a dictionary")

    from app.models.tactic import CustomTactic

    imported = []

    # 支持单个战术或批量战术
    tactics_list = data.get("tactics", [data]) if "tactics" in data else [data]

    for spec in tactics_list:
        tactic_id = spec.get("tactic_id") or spec.get("id")
        if not tactic_id:
            continue

        # 检查是否已存在
        existing = db.query(CustomTactic).filter(CustomTactic.tactic_id == tactic_id).first()
        if existing:
            # 更新已有
            for key in ["name", "description", "tactic_type", "behavior_tree_id", "preconditions",
                        "applicable_scenarios"]:
                if key in spec:
                    val = spec[key]
                    if key == "tactic_type":
                        val = str(val).upper()
                    setattr(existing, key, val)
            existing.updated_at = datetime.utcnow()
            imported.append(tactic_id)
        else:
            # 创建新的
            tactic = CustomTactic(
                tactic_id=tactic_id,
                name=spec.get("name", tactic_id),
                tactic_type=str(spec.get("tactic_type", "OFFENSIVE")).upper(),
                description=spec.get("description", ""),
                behavior_tree_id=spec.get("behavior_tree_id"),
                preconditions=spec.get("preconditions", {}),
                applicable_scenarios=spec.get("applicable_scenarios", []),
                source="imported",
            )
            db.add(tactic)
            imported.append(tactic_id)

    db.commit()
    return {"imported": imported, "count": len(imported)}


@router.post("/batch-delete", summary="批量删除战术")
def batch_delete_tactics(
    tactic_ids: List[str],
    db: Session = Depends(_get_db),
):
    """批量删除自定义战术"""
    if db is None:
        raise HTTPException(status_code=503, detail="Database not available")

    from app.models.tactic import CustomTactic

    deleted = []
    skipped = []

    for tid in tactic_ids:
        tactic = db.query(CustomTactic).filter(CustomTactic.tactic_id == tid).first()
        if tactic and not tactic.is_builtin:
            db.delete(tactic)
            deleted.append(tid)
        else:
            skipped.append(tid)

    db.commit()
    return {"deleted": deleted, "skipped": skipped}


# ============ 部署到训练 ============

class DeployRequest(BaseModel):
    """部署请求"""
    tactic_ids: List[str]
    deployed: bool = True


class SyncStatsRequest(BaseModel):
    """统计同步请求"""
    stats: List[Dict[str, Any]]


@router.post("/deploy", summary="部署/取消部署战术到训练环境")
def deploy_tactics(request: DeployRequest, db: Session = Depends(_get_db)):
    """
    设置战术的部署状态。已部署的战术在训练启动时会自动加载到仿真环境中。

    部署后，需在训练命令中加上 --use-custom-tactics 参数才能生效。
    """
    if db is None:
        raise HTTPException(status_code=503, detail="Database not available")

    from app.models.tactic import CustomTactic

    updated = []
    not_found = []

    for tid in request.tactic_ids:
        tactic = db.query(CustomTactic).filter(CustomTactic.tactic_id == tid).first()
        if tactic:
            tactic.deployed = request.deployed
            tactic.updated_at = datetime.utcnow()
            updated.append(tid)
        else:
            not_found.append(tid)

    db.commit()

    return {
        "updated": updated,
        "not_found": not_found,
        "deployed": request.deployed,
        "message": f"{'Deployed' if request.deployed else 'Undeployed'} {len(updated)} tactics",
    }


@router.get("/deployed", summary="获取已部署的战术")
def get_deployed_tactics(db: Session = Depends(_get_db)):
    """获取所有已部署到训练环境的战术"""
    if db is None:
        return {"tactics": [], "count": 0, "message": "Database not available"}

    from app.models.tactic import CustomTactic

    tactics = db.query(CustomTactic).filter(CustomTactic.deployed == True).all()
    return {
        "tactics": [t.to_dict() for t in tactics],
        "count": len(tactics),
    }


@router.post("/sync-stats", summary="从训练环境同步统计数据")
def sync_training_stats(request: SyncStatsRequest, db: Session = Depends(_get_db)):
    """
    接收训练产生的统计数据并更新到数据库。

    通常由训练脚本在保存检查点时自动调用，也可手动触发。
    """
    if db is None:
        raise HTTPException(status_code=503, detail="Database not available")

    from app.models.tactic import CustomTactic

    updated = 0
    for stat in request.stats:
        tactic_id = stat.get("tactic_id")
        if not tactic_id:
            continue

        tactic = db.query(CustomTactic).filter(CustomTactic.tactic_id == tactic_id).first()
        if not tactic:
            continue

        for field in ("success_rate", "average_reward", "usage_count",
                      "outcome_count", "elo_rating"):
            if field in stat:
                setattr(tactic, field, stat[field])

        tactic.updated_at = datetime.utcnow()
        updated += 1

    db.commit()
    return {"updated": updated, "total": len(request.stats)}


@router.get("/training-command", summary="生成训练命令")
def get_training_command(db: Session = Depends(_get_db)):
    """
    生成包含自定义战术的训练命令行参数示例。

    方便用户复制粘贴到训练脚本中。
    """
    if db is None:
        return {"command_args": "", "deployed_count": 0}

    from app.models.tactic import CustomTactic
    deployed_count = db.query(CustomTactic).filter(CustomTactic.deployed == True).count()

    if deployed_count == 0:
        return {
            "command_args": "",
            "deployed_count": 0,
            "message": "No tactics deployed. Deploy tactics first.",
        }

    return {
        "command_args": "--enable-tactics-module --use-custom-tactics",
        "deployed_count": deployed_count,
        "message": f"{deployed_count} tactics will be loaded into training.",
    }
