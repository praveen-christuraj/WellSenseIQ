"""Preserve future closeout allocations without rewriting existing signed records."""
import sqlalchemy as sa
from alembic import op

revision = "d61c2f87b014"
down_revision = "c8d3e5a71b42"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "well_closeout_sources",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("organization_id", sa.String(36), nullable=False),
        sa.Column("closeout_id", sa.String(36), sa.ForeignKey("well_closeouts.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("afe_id", sa.String(36), nullable=False),
        sa.Column("afe_code", sa.String(50), nullable=False),
        sa.Column("path_id", sa.String(36)),
        sa.Column("kind", sa.String(24), nullable=False),
        sa.Column("source_id", sa.String(36), nullable=False),
        sa.Column("revision_ref", sa.String(64), nullable=False),
        sa.Column("amount", sa.Numeric(28, 3), nullable=False),
        sa.Column("tangibles", sa.Numeric(28, 3), nullable=False),
    )
    op.create_index("ix_well_closeout_sources_closeout_id", "well_closeout_sources", ["closeout_id"])


def downgrade():
    if op.get_bind().scalar(sa.text("SELECT 1 FROM well_closeout_sources LIMIT 1")):
        raise RuntimeError("Downgrade would discard signed closeout evidence. Retain the additive schema.")
    op.drop_table("well_closeout_sources")
