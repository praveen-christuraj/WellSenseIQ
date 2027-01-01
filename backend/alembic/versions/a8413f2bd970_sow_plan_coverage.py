"""Freeze approved funding selections for plan-linked SOW revisions."""
from alembic import op
import sqlalchemy as sa

revision = "a8413f2bd970"
down_revision = "f39b4ca832ae"
depends_on = None


def upgrade():
    op.create_table(
        "afe_sow_plan_coverage",
        sa.Column("organization_id", sa.String(36), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("adjustment_id", sa.String(36), sa.ForeignKey("afe_sow_adjustments.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("pair_key", sa.String(64), primary_key=True),
        sa.Column("assignment_id", sa.String(36), sa.ForeignKey("afe_path_assignments.id", ondelete="RESTRICT"), nullable=False),
    )
    op.create_index("ix_afe_sow_plan_coverage_organization_id", "afe_sow_plan_coverage", ["organization_id"])


def downgrade():
    if op.get_bind().scalar(sa.select(sa.literal(1)).select_from(sa.table("afe_sow_plan_coverage")).limit(1)):
        raise RuntimeError("Downgrade would erase SOW funding history.")
    op.drop_table("afe_sow_plan_coverage")
