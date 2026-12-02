"""
数据库迁移脚本（兼容入口）

历史上该脚本仅用于给 users 表补字段；现在已统一切换为 Alembic 管理迁移。

推荐运行方式：
  cd web/backend && alembic upgrade head

兼容运行方式（保持旧命令可用）：
  cd web/backend && python -m database.migrate_user_fields
"""


def migrate() -> None:
    """执行迁移（升级到最新版本）。"""
    from database.migrations import upgrade_head

    upgrade_head()


if __name__ == "__main__":
    migrate()
