"""系统管理：权限、审计、任务记录、数据资产

Revision ID: 20260801_0002
Revises: 20260203_0001
Create Date: 2026-08-01
"""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect


revision: str = "20260801_0002"
down_revision: str | None = "20260203_0001"
branch_labels: str | None = None
depends_on: str | None = None


def _inspector():
    return inspect(op.get_bind())


def _table_exists(table_name: str) -> bool:
    return table_name in _inspector().get_table_names()


def upgrade() -> None:
    if not _table_exists("permissions"):
        op.create_table(
            "permissions",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("code", sa.String(length=100), nullable=False),
            sa.Column("module", sa.String(length=50), nullable=False),
            sa.Column("resource", sa.String(length=50), nullable=False),
            sa.Column("action", sa.String(length=50), nullable=False),
            sa.Column("description", sa.String(length=255), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=True),
        )
        op.create_index("ix_permissions_id", "permissions", ["id"])
        op.create_index("ix_permissions_code", "permissions", ["code"], unique=True)

    if not _table_exists("role_permissions"):
        op.create_table(
            "role_permissions",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("role", sa.String(length=20), nullable=False),
            sa.Column("permission_id", sa.Integer(), sa.ForeignKey("permissions.id"), nullable=False),
            sa.Column("data_scope", sa.String(length=20), nullable=False),
            sa.UniqueConstraint("role", "permission_id", name="uq_role_permission"),
        )
        op.create_index("ix_role_permissions_role", "role_permissions", ["role"])
        op.create_index("ix_role_permissions_permission_id", "role_permissions", ["permission_id"])

    if not _table_exists("user_permissions"):
        op.create_table(
            "user_permissions",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
            sa.Column("permission_id", sa.Integer(), sa.ForeignKey("permissions.id"), nullable=False),
            sa.Column("effect", sa.String(length=10), nullable=False),
            sa.Column("data_scope", sa.String(length=20), nullable=True),
            sa.Column("granted_by", sa.Integer(), sa.ForeignKey("users.id"), nullable=True),
            sa.Column("granted_at", sa.DateTime(), nullable=True),
            sa.Column("expires_at", sa.DateTime(), nullable=True),
            sa.UniqueConstraint("user_id", "permission_id", name="uq_user_permission"),
        )
        op.create_index("ix_user_permissions_user_id", "user_permissions", ["user_id"])
        op.create_index("ix_user_permissions_permission_id", "user_permissions", ["permission_id"])

    if not _table_exists("resource_assignments"):
        op.create_table(
            "resource_assignments",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("resource_type", sa.String(length=50), nullable=False),
            sa.Column("resource_id", sa.Integer(), nullable=False),
            sa.Column("assigned_user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
            sa.Column("assigned_by", sa.Integer(), sa.ForeignKey("users.id"), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=True),
            sa.Column("expires_at", sa.DateTime(), nullable=True),
            sa.UniqueConstraint(
                "resource_type",
                "resource_id",
                "assigned_user_id",
                name="uq_resource_assignment",
            ),
        )
        op.create_index("ix_resource_assignments_resource_type", "resource_assignments", ["resource_type"])
        op.create_index("ix_resource_assignments_resource_id", "resource_assignments", ["resource_id"])
        op.create_index("ix_resource_assignments_assigned_user_id", "resource_assignments", ["assigned_user_id"])

    if not _table_exists("cluster_task_records"):
        op.create_table(
            "cluster_task_records",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("runtime_task_id", sa.Integer(), nullable=False),
            sa.Column("mission_id", sa.String(length=100), nullable=True),
            sa.Column("owner_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
            sa.Column("preset_mission_type", sa.String(length=50), nullable=True),
            sa.Column("decision_mode", sa.String(length=50), nullable=True),
            sa.Column("avoidance_path_algorithm", sa.String(length=50), nullable=True),
            sa.Column("execution_mode", sa.String(length=50), nullable=True),
            sa.Column("state", sa.String(length=50), nullable=True),
            sa.Column("phase", sa.String(length=50), nullable=True),
            sa.Column("config_snapshot", sa.Text(), nullable=True),
            sa.Column("result_summary", sa.Text(), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=True),
            sa.Column("updated_at", sa.DateTime(), nullable=True),
            sa.Column("completed_at", sa.DateTime(), nullable=True),
        )
        op.create_index("ix_cluster_task_records_runtime_task_id", "cluster_task_records", ["runtime_task_id"], unique=True)
        op.create_index("ix_cluster_task_records_owner_id", "cluster_task_records", ["owner_id"])
        op.create_index("ix_cluster_task_records_mission_id", "cluster_task_records", ["mission_id"])

    if not _table_exists("cluster_task_logs"):
        op.create_table(
            "cluster_task_logs",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("task_record_id", sa.Integer(), sa.ForeignKey("cluster_task_records.id"), nullable=False),
            sa.Column("runtime_task_id", sa.Integer(), nullable=False),
            sa.Column("timestamp", sa.DateTime(), nullable=True),
            sa.Column("phase", sa.String(length=50), nullable=True),
            sa.Column("action", sa.String(length=100), nullable=True),
            sa.Column("status", sa.String(length=50), nullable=True),
            sa.Column("message", sa.Text(), nullable=True),
            sa.Column("reason", sa.Text(), nullable=True),
            sa.Column("correlation_id", sa.String(length=100), nullable=True),
            sa.Column("payload", sa.Text(), nullable=True),
        )
        op.create_index("ix_cluster_task_logs_task_record_id", "cluster_task_logs", ["task_record_id"])
        op.create_index("ix_cluster_task_logs_runtime_task_id", "cluster_task_logs", ["runtime_task_id"])
        op.create_index("ix_cluster_task_logs_timestamp", "cluster_task_logs", ["timestamp"])
        op.create_index("ix_cluster_task_logs_correlation_id", "cluster_task_logs", ["correlation_id"])

    if not _table_exists("audit_logs"):
        op.create_table(
            "audit_logs",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("user_id", sa.Integer(), nullable=True),
            sa.Column("username", sa.String(length=50), nullable=True),
            sa.Column("module", sa.String(length=50), nullable=False),
            sa.Column("action", sa.String(length=100), nullable=False),
            sa.Column("resource_type", sa.String(length=50), nullable=True),
            sa.Column("resource_id", sa.String(length=100), nullable=True),
            sa.Column("request_method", sa.String(length=10), nullable=True),
            sa.Column("request_path", sa.String(length=500), nullable=True),
            sa.Column("request_id", sa.String(length=100), nullable=True),
            sa.Column("correlation_id", sa.String(length=100), nullable=True),
            sa.Column("result", sa.String(length=50), nullable=True),
            sa.Column("status_code", sa.Integer(), nullable=True),
            sa.Column("ip_address", sa.String(length=64), nullable=True),
            sa.Column("user_agent", sa.String(length=500), nullable=True),
            sa.Column("before_data", sa.Text(), nullable=True),
            sa.Column("after_data", sa.Text(), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=True),
        )
        op.create_index("ix_audit_logs_user_id", "audit_logs", ["user_id"])
        op.create_index("ix_audit_logs_username", "audit_logs", ["username"])
        op.create_index("ix_audit_logs_module", "audit_logs", ["module"])
        op.create_index("ix_audit_logs_action", "audit_logs", ["action"])
        op.create_index("ix_audit_logs_created_at", "audit_logs", ["created_at"])

    if not _table_exists("data_assets"):
        op.create_table(
            "data_assets",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("name", sa.String(length=255), nullable=False),
            sa.Column("asset_type", sa.String(length=50), nullable=False),
            sa.Column("owner_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
            sa.Column("source_type", sa.String(length=50), nullable=True),
            sa.Column("schema_version", sa.String(length=20), nullable=True),
            sa.Column("version", sa.Integer(), nullable=False),
            sa.Column("storage_path", sa.String(length=1000), nullable=False),
            sa.Column("file_name", sa.String(length=255), nullable=True),
            sa.Column("file_size", sa.Integer(), nullable=True),
            sa.Column("content_type", sa.String(length=100), nullable=True),
            sa.Column("checksum_sha256", sa.String(length=64), nullable=True),
            sa.Column("metadata_json", sa.Text(), nullable=True),
            sa.Column("status", sa.String(length=50), nullable=False),
            sa.Column("created_at", sa.DateTime(), nullable=True),
            sa.Column("updated_at", sa.DateTime(), nullable=True),
        )
        op.create_index("ix_data_assets_name", "data_assets", ["name"])
        op.create_index("ix_data_assets_asset_type", "data_assets", ["asset_type"])
        op.create_index("ix_data_assets_owner_id", "data_assets", ["owner_id"])

    if not _table_exists("data_jobs"):
        op.create_table(
            "data_jobs",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("job_type", sa.String(length=20), nullable=False),
            sa.Column("requested_by", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
            sa.Column("asset_type", sa.String(length=50), nullable=True),
            sa.Column("status", sa.String(length=30), nullable=False),
            sa.Column("progress", sa.Float(), nullable=False),
            sa.Column("source_asset_id", sa.Integer(), sa.ForeignKey("data_assets.id"), nullable=True),
            sa.Column("result_asset_id", sa.Integer(), sa.ForeignKey("data_assets.id"), nullable=True),
            sa.Column("options_json", sa.Text(), nullable=True),
            sa.Column("error_message", sa.Text(), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=True),
            sa.Column("started_at", sa.DateTime(), nullable=True),
            sa.Column("completed_at", sa.DateTime(), nullable=True),
        )
        op.create_index("ix_data_jobs_job_type", "data_jobs", ["job_type"])
        op.create_index("ix_data_jobs_requested_by", "data_jobs", ["requested_by"])
        op.create_index("ix_data_jobs_status", "data_jobs", ["status"])

    if not _table_exists("system_log_settings"):
        op.create_table(
            "system_log_settings",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("retention_days", sa.Integer(), nullable=False),
            sa.Column("archive_enabled", sa.Integer(), nullable=False),
            sa.Column("updated_by", sa.Integer(), sa.ForeignKey("users.id"), nullable=True),
            sa.Column("updated_at", sa.DateTime(), nullable=True),
        )


def downgrade() -> None:
    for table in (
        "system_log_settings",
        "data_jobs",
        "data_assets",
        "audit_logs",
        "cluster_task_logs",
        "cluster_task_records",
        "resource_assignments",
        "user_permissions",
        "role_permissions",
        "permissions",
    ):
        if _table_exists(table):
            op.drop_table(table)
