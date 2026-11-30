"""Widen ops_plan_items.close_source so system-overrun fits on PostgreSQL.

``b4f8c2d91a07`` created ``ops_plan_items.close_source`` as ``VARCHAR(12)`` when
the only values were ``""``, ``"confirmed"`` (9) and ``"auto"`` (4). The sequence
budget rework (``d5b3e8a71f42``) added ``CLOSE_SYSTEM_OVERRUN = "system-overrun"``
(14 characters) for over-plan activities closed automatically on daily-report
submission. SQLite ignores ``VARCHAR`` length bounds, so only PostgreSQL raised
``StringDataRightTruncation`` during ``auto_confirm_overruns()``.

Widening ``VARCHAR(12)`` to ``VARCHAR(24)`` is a metadata-only ``ALTER COLUMN``
on PostgreSQL, rewrites no stored value, and leaves historical reports untouched.
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "c9e4d1a82f10"
down_revision: Union[str, None] = "b7c1f2a83d56"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("ops_plan_items") as batch:
        batch.alter_column(
            "close_source",
            existing_type=sa.String(12),
            type_=sa.String(24),
            existing_nullable=False,
            existing_server_default="",
        )


def downgrade() -> None:
    op.execute(
        sa.text(
            "UPDATE ops_plan_items SET close_source = SUBSTR(close_source, 1, 12) "
            "WHERE LENGTH(close_source) > 12"
        )
    )
    with op.batch_alter_table("ops_plan_items") as batch:
        batch.alter_column(
            "close_source",
            existing_type=sa.String(24),
            type_=sa.String(12),
            existing_nullable=False,
            existing_server_default="",
        )
