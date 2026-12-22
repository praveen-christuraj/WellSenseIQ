"""Store per-sheet Common cost distribution rules without moving ledger costs.

Revision ID: b2f3048dc591
Revises: a0e4f20c1d73
"""

import sqlalchemy as sa
from alembic import op

revision = "b2f3048dc591"
down_revision = "a0e4f20c1d73"
branch_labels = None
depends_on = None

_TABLE = "daily_cost_common_allocations"


def upgrade() -> None:
    op.create_table(
        _TABLE,
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("organization_id", sa.String(36), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("entry_id", sa.String(36), sa.ForeignKey("daily_cost_entries.id", ondelete="CASCADE"), nullable=False),
        sa.Column("worksheet_id", sa.String(36), sa.ForeignKey("daily_cost_path_worksheets.id", ondelete="CASCADE"), nullable=False),
        sa.Column("percent", sa.Numeric(6, 3), nullable=False),
        sa.CheckConstraint("percent > 0 AND percent <= 100", name="ck_daily_cost_common_allocation_percent"),
        sa.UniqueConstraint("entry_id", "worksheet_id", name="uq_daily_cost_common_allocation_target"),
    )
    op.create_index("ix_daily_cost_common_allocations_worksheet_id", _TABLE, ["worksheet_id"])


def downgrade() -> None:
    op.drop_table(_TABLE)
