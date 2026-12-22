"""Capture path and occurrence on Operations revision activity snapshots.

Revision ID: a0e4f20c1d73
Revises: f7a8b9c0d1e2
"""

from alembic import op
import sqlalchemy as sa

revision = "a0e4f20c1d73"
down_revision = "f7a8b9c0d1e2"
branch_labels = None
depends_on = None

_TABLE = "ops_report_revision_blocks"


def upgrade() -> None:
    # Historical snapshots never contained these facts. Leave them NULL rather
    # than copying today's attribution from a mutable live block. Like the other
    # captured IDs, these are not FKs that a subsequent purge could rewrite.
    op.add_column(_TABLE, sa.Column("path_id", sa.String(36), nullable=True))
    op.add_column(_TABLE, sa.Column("section_instance_id", sa.String(36), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table(_TABLE) as batch:
        batch.drop_column("section_instance_id")
        batch.drop_column("path_id")
