"""Record slow progress as a subset of productive line hours.

Revision ID: a19f4c8e7b12
Revises: e2a7d0c91b63
"""
from alembic import op
import sqlalchemy as sa

revision = "a19f4c8e7b12"
down_revision = "e2a7d0c91b63"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("ops_plan_items", sa.Column("auto_close_suppressed", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.add_column("ops_activity_blocks", sa.Column("slow_progress_hours", sa.Numeric(28, 3), nullable=False, server_default="0"))
    # Legacy uncoded and split lines remain SP: they cannot be attributed to a
    # single sequence without inventing a distribution.
    op.execute(sa.text("""UPDATE ops_activity_blocks SET slow_progress_hours =
        CASE WHEN timeline_actual_edited AND timeline_actual_hours IS NOT NULL
             THEN timeline_actual_hours ELSE duration_minutes / 60.0 END,
        allocation = 'PT'
        WHERE allocation = 'SP' AND timeline_plan_item_id IS NOT NULL
          AND is_productive AND classification <> 'NPT'
          AND NOT EXISTS (SELECT 1 FROM ops_activity_block_codes c WHERE c.block_id = ops_activity_blocks.id)"""))


def downgrade():
    # A partial subset cannot be converted to the legacy whole-line allocation.
    # Refuse instead of silently changing the meaning of existing data.
    partial = op.get_bind().execute(sa.text("""SELECT COUNT(*) FROM ops_activity_blocks
        WHERE slow_progress_hours > 0 AND slow_progress_hours <
        CASE WHEN timeline_actual_edited AND timeline_actual_hours IS NOT NULL
             THEN timeline_actual_hours ELSE duration_minutes / 60.0 END - 0.0005""")).scalar()
    reopened = op.get_bind().execute(sa.text("SELECT COUNT(*) FROM ops_plan_items WHERE auto_close_suppressed = :flag"), {"flag": True}).scalar()
    if partial or reopened:
        raise RuntimeError("Cannot downgrade: partial slow-progress hours or reopened automatic activities cannot be represented by the legacy model.")
    op.execute(sa.text("UPDATE ops_activity_blocks SET allocation = 'SP' WHERE slow_progress_hours > 0"))
    op.drop_column("ops_activity_blocks", "slow_progress_hours")
    op.drop_column("ops_plan_items", "auto_close_suppressed")
