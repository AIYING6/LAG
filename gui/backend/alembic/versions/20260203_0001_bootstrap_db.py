"""数据库兼容性迁移（幂等）

Revision ID: 20260203_0001
Revises: None
Create Date: 2026-02-03

本迁移的设计目标：
- 对“已有数据库（可能缺少部分字段/索引）”可安全升级
- 对“新数据库（由 SQLAlchemy create_all 创建）”可安全重复执行（无副作用）
- 只做增量变更：新增列、新增索引（避免破坏历史数据）
"""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect


# revision identifiers, used by Alembic.
revision: str = "20260203_0001"
down_revision: str | None = None
branch_labels: str | None = None
depends_on: str | None = None


def _inspector():
    return inspect(op.get_bind())


def _table_exists(table_name: str) -> bool:
    return table_name in _inspector().get_table_names()


def _column_exists(table_name: str, column_name: str) -> bool:
    cols = _inspector().get_columns(table_name)
    return any(c.get("name") == column_name for c in cols)


def _index_exists(table_name: str, index_name: str) -> bool:
    idxs = _inspector().get_indexes(table_name)
    return any(i.get("name") == index_name for i in idxs)


def upgrade() -> None:
    # ========== users：补齐用户扩展字段 ==========
    if _table_exists("users"):
        if not _column_exists("users", "full_name"):
            op.add_column("users", sa.Column("full_name", sa.String(length=100), nullable=True))

        if not _column_exists("users", "is_verified"):
            # 兼容旧库：非空字段需提供默认值
            op.add_column(
                "users",
                sa.Column("is_verified", sa.Boolean(), nullable=False, server_default=sa.false()),
            )

        if not _column_exists("users", "bio"):
            op.add_column("users", sa.Column("bio", sa.Text(), nullable=True))

        if not _column_exists("users", "phone"):
            op.add_column("users", sa.Column("phone", sa.String(length=20), nullable=True))

        if not _column_exists("users", "last_login_at"):
            op.add_column("users", sa.Column("last_login_at", sa.DateTime(), nullable=True))

        if not _column_exists("users", "avatar"):
            op.add_column("users", sa.Column("avatar", sa.String(length=500), nullable=True))

    # ========== 索引：只新增非唯一索引（后向兼容） ==========
    # training_tasks
    if _table_exists("training_tasks"):
        if not _index_exists("training_tasks", "ix_training_tasks_user_id"):
            op.create_index("ix_training_tasks_user_id", "training_tasks", ["user_id"], unique=False)
        if not _index_exists("training_tasks", "ix_training_tasks_scenario_id"):
            op.create_index("ix_training_tasks_scenario_id", "training_tasks", ["scenario_id"], unique=False)

    # training_episodes
    if _table_exists("training_episodes"):
        if not _index_exists("training_episodes", "ix_training_episodes_task_id"):
            op.create_index("ix_training_episodes_task_id", "training_episodes", ["task_id"], unique=False)
        if not _index_exists("training_episodes", "ix_training_episodes_task_episode"):
            op.create_index(
                "ix_training_episodes_task_episode",
                "training_episodes",
                ["task_id", "episode_num"],
                unique=False,
            )

    # checkpoints
    if _table_exists("checkpoints"):
        if not _index_exists("checkpoints", "ix_checkpoints_task_id"):
            op.create_index("ix_checkpoints_task_id", "checkpoints", ["task_id"], unique=False)
        if not _index_exists("checkpoints", "ix_checkpoints_episode"):
            op.create_index("ix_checkpoints_episode", "checkpoints", ["episode"], unique=False)

    # scenarios
    if _table_exists("scenarios"):
        if not _index_exists("scenarios", "ix_scenarios_user_id"):
            op.create_index("ix_scenarios_user_id", "scenarios", ["user_id"], unique=False)
        if not _index_exists("scenarios", "ix_scenarios_is_public"):
            op.create_index("ix_scenarios_is_public", "scenarios", ["is_public"], unique=False)
        if not _index_exists("scenarios", "ix_scenarios_is_default"):
            op.create_index("ix_scenarios_is_default", "scenarios", ["is_default"], unique=False)

    # equipment models
    if _table_exists("aircraft_models") and not _index_exists("aircraft_models", "ix_aircraft_models_is_active"):
        op.create_index("ix_aircraft_models_is_active", "aircraft_models", ["is_active"], unique=False)
    if _table_exists("missile_models") and not _index_exists("missile_models", "ix_missile_models_is_active"):
        op.create_index("ix_missile_models_is_active", "missile_models", ["is_active"], unique=False)
    if _table_exists("radar_models") and not _index_exists("radar_models", "ix_radar_models_is_active"):
        op.create_index("ix_radar_models_is_active", "radar_models", ["is_active"], unique=False)


def downgrade() -> None:
    # 为保证后向兼容与 SQLite 限制，本项目暂不提供自动降级（避免删列导致数据丢失）。
    pass
