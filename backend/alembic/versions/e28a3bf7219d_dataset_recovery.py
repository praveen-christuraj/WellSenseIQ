"""Preserve replaced records, including their typed cells, in place."""
from alembic import op
import sqlalchemy as sa

revision = "e28a3bf7219d"
down_revision = "d61c2f87b014"
branch_labels = depends_on = None


def upgrade():
    op.add_column("custom_dataset_rows", sa.Column("retired_by_import", sa.String(36)))
    op.add_column("custom_dataset_imports", sa.Column("recovery_state", sa.String(64)))


def downgrade():
    if op.get_bind().scalar(sa.text("SELECT 1 FROM custom_dataset_imports WHERE recovery_state IS NOT NULL LIMIT 1")):
        raise RuntimeError("Downgrade would remove replacement recovery evidence. Keep the additive schema.")
    op.drop_column("custom_dataset_imports", "recovery_state")
    op.drop_column("custom_dataset_rows", "retired_by_import")
