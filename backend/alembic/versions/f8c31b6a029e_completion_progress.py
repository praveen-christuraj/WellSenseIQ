"""Optional completion targets and cumulative observations at activity cut-offs."""
from alembic import op
import sqlalchemy as sa

revision = "f8c31b6a029e"
down_revision = "e7b290ca583d"
branch_labels = depends_on = None


def upgrade():
    op.add_column("ops_plan_items", sa.Column("progress_target", sa.Numeric(28, 3), nullable=True))
    op.add_column("ops_plan_items", sa.Column("progress_unit", sa.String(32), nullable=True))
    for table in ("ops_activity_blocks", "ops_report_revision_blocks"):
        op.add_column(table, sa.Column("progress_reading", sa.Numeric(28, 3), nullable=True))


def downgrade():
    for table in ("ops_activity_blocks", "ops_report_revision_blocks"):
        op.drop_column(table, "progress_reading")
    op.drop_column("ops_plan_items", "progress_unit")
    op.drop_column("ops_plan_items", "progress_target")
