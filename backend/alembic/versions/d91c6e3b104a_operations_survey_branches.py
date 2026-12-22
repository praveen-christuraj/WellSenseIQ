"""Separate survey branches and retain survey evidence on report revision.

Revision ID: d91c6e3b104a
Revises: b2f3048dc591
"""

import sqlalchemy as sa
from alembic import op

revision = "d91c6e3b104a"
down_revision = "b2f3048dc591"
branch_labels = None
depends_on = None

_PLAN = "ops_plan_survey_stations"
_SNAPSHOT = "ops_report_revision_surveys"


def upgrade() -> None:
    with op.batch_alter_table(_PLAN) as batch:
        batch.drop_constraint("uq_ops_plan_survey_md", type_="unique")
        batch.create_unique_constraint("uq_ops_plan_survey_path_md", ["plan_version_id", "path_id", "md_m"])
    unassigned = sa.text("path_id IS NULL")
    op.create_index("uq_ops_plan_survey_unassigned_md", _PLAN, ["plan_version_id", "md_m"], unique=True,
                    sqlite_where=unassigned, postgresql_where=unassigned)
    op.add_column("ops_report_revisions", sa.Column("survey_datum_snapshot", sa.String(100)))
    op.create_table(
        _SNAPSHOT,
        sa.Column("revision_id", sa.String(36), sa.ForeignKey("ops_report_revisions.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("source_survey_id", sa.String(36), primary_key=True),
        sa.Column("organization_id", sa.String(36), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("path_id", sa.String(36)),
        sa.Column("section_instance_id", sa.String(36)),
        sa.Column("station_no", sa.Integer()),
        *(sa.Column(field, sa.Numeric(28, 3)) for field in (
            "md_m", "inc_deg", "azi_deg", "tvd_m", "ns_m", "ew_m", "vsec_m", "dls_deg_per_30m",
        )),
        sa.Column("tool", sa.String(100), nullable=False),
        sa.Column("source", sa.String(20), nullable=False),
        sa.Column("source_page", sa.Integer()),
        sa.Column("confidence", sa.Numeric(28, 3), nullable=False),
        sa.Column("survey_at", sa.DateTime(timezone=True)),
    )
    op.create_index("ix_ops_revision_survey_org_revision", _SNAPSHOT, ["organization_id", "revision_id"])


def downgrade() -> None:
    conn = op.get_bind()
    if conn.execute(sa.text(f"SELECT 1 FROM {_PLAN} GROUP BY plan_version_id, md_m HAVING COUNT(*) > 1 LIMIT 1")).first():
        raise RuntimeError("Cannot downgrade: equal-depth planned survey branches cannot fit the legacy uniqueness rule.")
    if conn.execute(sa.text(f"SELECT 1 FROM {_SNAPSHOT} LIMIT 1")).first():
        raise RuntimeError("Cannot downgrade: signed survey snapshots would be lost.")
    # Revisions can capture a datum without stations. NULL and empty mean no datum was recorded.
    if conn.execute(sa.text("SELECT 1 FROM ops_report_revisions WHERE survey_datum_snapshot <> '' LIMIT 1")).first():
        raise RuntimeError("Cannot downgrade: signed survey datum snapshots would be lost.")
    op.drop_table(_SNAPSHOT)
    op.drop_column("ops_report_revisions", "survey_datum_snapshot")
    op.drop_index("uq_ops_plan_survey_unassigned_md", table_name=_PLAN)
    with op.batch_alter_table(_PLAN) as batch:
        batch.drop_constraint("uq_ops_plan_survey_path_md", type_="unique")
        batch.create_unique_constraint("uq_ops_plan_survey_md", ["plan_version_id", "md_m"])
