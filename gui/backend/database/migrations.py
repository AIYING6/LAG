"""
数据库迁移工具（Alembic）

说明：
- 迁移以“后向兼容”为原则：优先新增列/索引，避免破坏性变更
- 可在应用启动时自动执行 upgrade head
"""

from __future__ import annotations

import logging
from pathlib import Path

logger = logging.getLogger(__name__)


def _get_backend_root() -> Path:
    # database/ -> backend/
    return Path(__file__).resolve().parent.parent


def _get_alembic_ini() -> Path:
    return _get_backend_root() / "alembic.ini"


def upgrade_head() -> None:
    """升级数据库到最新版本（head）。"""
    alembic_ini = _get_alembic_ini()
    if not alembic_ini.exists():
        logger.warning(f"Alembic 配置不存在，跳过迁移: {alembic_ini}")
        return

    try:
        from alembic import command
        from alembic.config import Config

        # 使用与应用一致的数据库 URL
        from database.session import engine

        # 显式指定 UTF-8 编码读取 alembic.ini，避免中文 Windows
        # 默认 GBK 编码导致 UnicodeDecodeError。
        # 注意：file_config 是惰性属性，首次访问时会自动读取文件，
        # 因此必须在 config_file_name 为 None 时先访问它（得到空 ConfigParser），
        # 手动 read_file 后再设置 config_file_name 供路径解析使用。
        cfg = Config()
        with open(str(alembic_ini), encoding="utf-8") as f:
            cfg.file_config.read_file(f)
        cfg.config_file_name = str(alembic_ini)
        cfg.set_main_option("sqlalchemy.url", str(engine.url))

        logger.info("正在执行数据库迁移: alembic upgrade head")
        command.upgrade(cfg, "head")
        logger.info("数据库迁移完成")
    except Exception as e:
        # 不吞异常：避免服务在“数据库结构不一致”情况下继续运行
        logger.error(f"数据库迁移失败: {e}")
        raise
