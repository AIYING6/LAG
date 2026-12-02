"""
数据库会话管理
"""
from __future__ import annotations

from pathlib import Path

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from typing import Generator

from app.core.config import settings
from sqlalchemy.engine import make_url


# 创建数据库引擎
# 注意：SQLite 与其他数据库（PostgreSQL/MySQL）需要的 connect_args 不同
db_url = make_url(settings.DATABASE_URL)

# 兼容：默认 sqlite:///./cac.db 会受启动 cwd 影响
# 这里在“未显式配置 DATABASE_URL”或使用相对路径时，尽量复用已有数据库文件，
# 若不存在则默认落盘到 web/backend/cac.db（更稳定）。
if db_url.drivername.startswith("sqlite") and db_url.database not in (None, "", ":memory:"):
    db_path = Path(db_url.database)
    if not db_path.is_absolute():
        backend_root = Path(__file__).resolve().parent.parent
        cwd_candidate = (Path.cwd() / db_path).resolve()
        backend_candidate = (backend_root / db_path).resolve()

        # 选择已有文件，避免“无意中新建第二份 cac.db”
        if cwd_candidate.exists() and not backend_candidate.exists():
            chosen = cwd_candidate
        elif backend_candidate.exists() and not cwd_candidate.exists():
            chosen = backend_candidate
        elif cwd_candidate.exists() and backend_candidate.exists():
            # 两者都存在时，优先选择 cwd 对应的旧行为（更后向兼容）
            chosen = cwd_candidate
        else:
            # 两者都不存在时，选择 backend 目录，路径更稳定
            chosen = backend_candidate

        db_url = db_url.set(database=chosen.as_posix())

engine_kwargs = {
    # 避免长连接失效导致的偶发错误（对大多数数据库有效；SQLite 影响很小）
    "pool_pre_ping": True,
}

# SQLite 需要 check_same_thread；并设置 timeout 缓解 “database is locked”
if db_url.drivername.startswith("sqlite"):
    engine_kwargs["connect_args"] = {
        "check_same_thread": False,
        "timeout": 30,
    }

engine = create_engine(str(db_url), **engine_kwargs)

# 创建会话工厂
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


def get_db() -> Generator:
    """获取数据库会话"""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
