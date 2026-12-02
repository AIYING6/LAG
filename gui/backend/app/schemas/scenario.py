"""
场景相关Schema
"""
from typing import Optional, List, Dict, Any
from datetime import datetime
from pydantic import BaseModel, Field


class ScenarioBase(BaseModel):
    """场景基础"""
    name: str = Field(..., min_length=1, max_length=100)
    description: Optional[str] = None
    scenario_type: str = "1v1"
    config: Optional[Dict[str, Any]] = None
    is_public: bool = False
    tags: Optional[List[str]] = None
    thumbnail_url: Optional[str] = None


class ScenarioCreate(ScenarioBase):
    """创建场景"""
    pass


class ScenarioUpdate(BaseModel):
    """更新场景"""
    name: Optional[str] = Field(None, min_length=1, max_length=100)
    description: Optional[str] = None
    scenario_type: Optional[str] = None
    config: Optional[Dict[str, Any]] = None
    is_public: Optional[bool] = None
    tags: Optional[List[str]] = None
    thumbnail_url: Optional[str] = None


class ScenarioResponse(ScenarioBase):
    """场景响应"""
    id: int
    user_id: Optional[int] = None
    created_at: datetime
    updated_at: datetime
    
    class Config:
        from_attributes = True


class ScenarioList(BaseModel):
    """场景列表"""
    scenarios: List[ScenarioResponse]
    total: int


# ========== 文件系统相关Schema ==========

class ScenarioFileInfo(BaseModel):
    """场景文件信息"""
    name: str  # 文件名
    path: str  # 相对路径
    full_path: str  # 完整路径
    directory: str  # 所在目录
    size: int  # 文件大小（字节）
    modified_time: datetime  # 修改时间
    scenario_type: Optional[str] = None  # 场景类型（从目录推断）


class ScenarioFileContent(BaseModel):
    """场景文件内容"""
    name: str
    path: str
    content: str


class ScenarioFileUpdate(BaseModel):
    """更新场景文件内容"""
    content: str


class ScenarioStats(BaseModel):
    """场景统计信息"""
    total_files: int  # 总文件数
    total_db_scenarios: int  # 数据库场景数
    by_type: Dict[str, int]  # 按类型分组的数量


class ScenarioValidationResult(BaseModel):
    """场景验证结果"""
    is_valid: bool
    errors: List[str]
    warnings: List[str]
    aircraft_info: Optional[Dict[str, Any]] = None
