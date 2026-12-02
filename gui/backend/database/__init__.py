"""
数据库模块
"""
from database.base import Base
from database.session import engine, SessionLocal, get_db

# 注意: init_database 需要在使用时延迟导入，避免循环导入
def init_database():
    """延迟导入并初始化数据库"""
    from database.init_db import init_database as _init_database
    _init_database()

__all__ = ["Base", "engine", "SessionLocal", "get_db", "init_database"]
