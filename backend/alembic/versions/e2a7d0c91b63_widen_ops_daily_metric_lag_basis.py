"""Allow a schedule reading to record its elapsed and checkpoint provenance.

Revision ID: e2a7d0c91b63
Revises: c9e4d1a82f10
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "e2a7d0c91b63"
down_revision: Union[str, None] = "c9e4d1a82f10"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("ops_daily_metrics") as batch:
        batch.alter_column("lag_basis", existing_type=sa.String(50),
                           type_=sa.String(255), existing_nullable=False)


def downgrade() -> None:
    op.execute(sa.text("UPDATE ops_daily_metrics SET lag_basis = SUBSTR(lag_basis, 1, 50) "
                       "WHERE LENGTH(lag_basis) > 50"))
    with op.batch_alter_table("ops_daily_metrics") as batch:
        batch.alter_column("lag_basis", existing_type=sa.String(255),
                           type_=sa.String(50), existing_nullable=False)
