"""Record the engineering and financial revisions used to price each SOW."""
from alembic import op
import sqlalchemy as sa

revision = "f39b4ca832ae"
down_revision = "e28a3bf7219d"
branch_labels = depends_on = None

FIELDS = ("base_revision", "observed_plan_revision", "pricing_plan_revision", "applied_plan_revision")
LIVE = sa.text("status <> 'void' AND applied_plan_revision IS NOT NULL")


def upgrade():
    op.add_column("well_plan_adjustments", sa.Column("base_plan_revision", sa.Integer()))
    for name in FIELDS:
        op.add_column("afe_sow_adjustments", sa.Column(name, sa.Integer()))
    op.create_index("uq_sow_live_plan", "afe_sow_adjustments",
                    ["organization_id", "afe_id", "applied_plan_revision"],
                    unique=True, postgresql_where=LIVE, sqlite_where=LIVE)


def downgrade():
    for table, column in (("well_plan_adjustments", "base_plan_revision"),
                          ("afe_sow_adjustments", "base_revision")):
        if op.get_bind().scalar(sa.select(sa.literal(1)).select_from(sa.table(table))
                                .where(sa.column(column).is_not(None)).limit(1)):
            raise RuntimeError("Downgrade would erase revision lineage. Keep the additive schema.")
    op.drop_index("uq_sow_live_plan", table_name="afe_sow_adjustments")
    for name in reversed(FIELDS):
        op.drop_column("afe_sow_adjustments", name)
    op.drop_column("well_plan_adjustments", "base_plan_revision")
