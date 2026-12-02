"""
Alembic 环境配置

- 从 app.core.config.settings 动态读取数据库连接
- 自动导入所有模型，确保 Base.metadata 包含完整表结构
"""

from __future__ import annotations

from logging.config import fileConfig

from alembic import context
from sqlalchemy import engine_from_config, pool

from database.base import Base
from database.session import engine

# 导入所有模型，确保被注册到 Base.metadata（用于 autogenerate）
from app.models.user import User  # noqa: F401
from app.models.training import TrainingTask, TrainingEpisode, TrainingConfig, Checkpoint  # noqa: F401
from app.models.scenario import Scenario  # noqa: F401
from app.models.aircraft import AircraftModel, MissileModel, RadarModel  # noqa: F401
from app.models.tactic_stats import TacticStat  # noqa: F401


# Alembic Config 对象，提供对 alembic.ini 中值的访问
config = context.config

# 解释 config 文件中的日志配置
# 使用 UTF-8 编码读取，避免中文 Windows 默认 GBK 导致 UnicodeDecodeError
if config.config_file_name is not None:
    import configparser as _cp
    _parser = _cp.ConfigParser()
    with open(config.config_file_name, encoding="utf-8") as _f:
        _parser.read_file(_f)
    fileConfig(_parser)

# 迁移目标元数据
target_metadata = Base.metadata


def get_url() -> str:
    """获取数据库连接 URL（优先读取 .env / 环境变量覆盖）。"""
    # 复用与应用一致的解析结果（包含 sqlite 相对路径的兼容处理）
    return str(engine.url)


def run_migrations_offline() -> None:
    """离线模式运行迁移：生成 SQL 脚本而不连接数据库。"""
    url = get_url()
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        compare_type=True,
    )

    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    """在线模式运行迁移：连接数据库并执行迁移。"""
    configuration = config.get_section(config.config_ini_section) or {}
    configuration["sqlalchemy.url"] = get_url()

    connectable = engine_from_config(
        configuration,
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )

    with connectable.connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
            compare_type=True,
        )

        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
