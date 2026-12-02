"""Add strike_tracking_algorithm to cluster_task_records."""

from alembic import op
import sqlalchemy as sa


revision = "20260801_0003"
down_revision = "20260801_0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    cols = {c["name"] for c in inspector.get_columns("cluster_task_records")} if "cluster_task_records" in inspector.get_table_names() else set()
    if "strike_tracking_algorithm" in cols:
        return
    with op.batch_alter_table("cluster_task_records") as batch_op:
        batch_op.add_column(
            sa.Column("strike_tracking_algorithm", sa.String(length=50), nullable=True)
        )


def downgrade() -> None:
    with op.batch_alter_table("cluster_task_records") as batch_op:
        batch_op.drop_column("strike_tracking_algorithm")
