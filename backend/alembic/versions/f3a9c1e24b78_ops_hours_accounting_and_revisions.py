"""Well Operations hours-based accounting, split lineage, overrun source FK, and revision snapshots.

Additive migration (PostgreSQL 18.6 and SQLite compatible, zero JSON columns,
zero foreign keys to or from Costing tables):

* ``ops_activity_blocks``: adds ``slow_progress_minutes`` (backfilled from
  ``slow_progress_hours``) and cross-boundary split lineage columns
  (``split_group_id``, ``split_part``, ``split_count``, ``origin_started_at``,
  ``origin_ended_at``).
* ``ops_daily_metrics``: adds ``alloc_upa_minutes``, ``alloc_npt_minutes``, and
  ``legacy_sp_minutes`` so cached daily metrics mirror both axes cleanly.
* ``ops_plan_items``: adds ``closed_by_report_id`` (FK to ``ops_daily_reports``
  with ``ON DELETE SET NULL``) replacing substring matching on ``close_note``.
* ``ops_settings``: clamps any existing ``max_daily_hours > 24`` to ``24``
  (leaves historical reports untouched).
* ``ops_report_revisions`` and ``ops_report_revision_blocks``: normalized,
  immutable snapshots written immediately before ``reopen_report`` returns a
  submitted/approved report to draft.
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "f3a9c1e24b78"
down_revision: Union[str, None] = "c9e4b2a17f83"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

NUM3 = sa.Numeric(28, 3)


def upgrade() -> None:
    # 1. ops_activity_blocks
    op.add_column(
        "ops_activity_blocks",
        sa.Column("slow_progress_minutes", sa.Integer(), nullable=False, server_default="0"),
    )
    op.add_column("ops_activity_blocks", sa.Column("split_group_id", sa.String(36), nullable=True))
    op.add_column("ops_activity_blocks", sa.Column("split_part", sa.Integer(), nullable=True))
    op.add_column("ops_activity_blocks", sa.Column("split_count", sa.Integer(), nullable=True))
    op.add_column(
        "ops_activity_blocks",
        sa.Column("origin_started_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "ops_activity_blocks",
        sa.Column("origin_ended_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_ops_blocks_split_group", "ops_activity_blocks", ["split_group_id"])
    op.execute(
        sa.text(
            "UPDATE ops_activity_blocks "
            "SET slow_progress_minutes = CAST(ROUND(slow_progress_hours * 60) AS INTEGER) "
            "WHERE slow_progress_hours IS NOT NULL AND slow_progress_hours > 0"
        )
    )

    # 2. ops_daily_metrics
    op.add_column(
        "ops_daily_metrics",
        sa.Column("alloc_upa_minutes", sa.Integer(), nullable=False, server_default="0"),
    )
    op.add_column(
        "ops_daily_metrics",
        sa.Column("alloc_npt_minutes", sa.Integer(), nullable=False, server_default="0"),
    )
    op.add_column(
        "ops_daily_metrics",
        sa.Column("legacy_sp_minutes", sa.Integer(), nullable=False, server_default="0"),
    )

    # 3. ops_plan_items.closed_by_report_id
    with op.batch_alter_table("ops_plan_items") as batch:
        batch.add_column(sa.Column("closed_by_report_id", sa.String(36), nullable=True))
        batch.create_foreign_key(
            "fk_ops_plan_items_closed_by_report",
            "ops_daily_reports",
            ["closed_by_report_id"],
            ["id"],
            ondelete="SET NULL",
        )
    op.create_index(
        "ix_ops_plan_items_closed_by_report_id",
        "ops_plan_items",
        ["closed_by_report_id"],
    )

    # 4. Clamp workspace ceiling to 24 h (config only; historical reports unchanged).
    op.execute(sa.text("UPDATE ops_settings SET max_daily_hours = 24 WHERE max_daily_hours > 24"))

    # 5. Normalized immutable revision snapshot tables.
    op.create_table(
        "ops_report_revisions",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column(
            "organization_id",
            sa.String(36),
            sa.ForeignKey("organizations.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "report_id",
            sa.String(36),
            sa.ForeignKey("ops_daily_reports.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("revision_no", sa.Integer(), nullable=False),
        sa.Column("status_snapshot", sa.String(20), nullable=False),
        sa.Column("report_type", sa.String(10), nullable=False, server_default="DDR"),
        sa.Column("report_date", sa.Date(), nullable=False),
        sa.Column("scope", sa.String(20), nullable=False, server_default="drilling"),
        sa.Column("period_start_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("period_end_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("period_minutes", sa.Integer(), nullable=False, server_default="1440"),
        sa.Column("baseline_plan_id", sa.String(36), nullable=True),
        sa.Column("completed_plan_item_id", sa.String(36), nullable=True),
        sa.Column("depth_start_m", NUM3, nullable=True),
        sa.Column("depth_end_m", NUM3, nullable=True),
        sa.Column("tvd_m", NUM3, nullable=True),
        sa.Column("progress_m", NUM3, nullable=True),
        sa.Column("rotating_hours", NUM3, nullable=True),
        sa.Column("operation_summary", sa.Text(), nullable=False, server_default=""),
        sa.Column("forward_plan", sa.Text(), nullable=False, server_default=""),
        sa.Column("hse_summary", sa.Text(), nullable=False, server_default=""),
        sa.Column("remarks", sa.Text(), nullable=False, server_default=""),
        sa.Column("submitted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("submitted_by", sa.String(255), nullable=False, server_default=""),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("approved_by", sa.String(255), nullable=False, server_default=""),
        sa.Column("logged_minutes", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("planned_minutes", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("upa_minutes", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("npt_minutes", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("pt_minutes", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("alloc_upa_minutes", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("alloc_npt_minutes", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("legacy_sp_minutes", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("sp_minutes", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("unaccounted_minutes", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("block_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("reopen_reason", sa.String(500), nullable=False, server_default=""),
        sa.Column("captured_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("captured_by", sa.String(255), nullable=False, server_default=""),
        sa.UniqueConstraint("report_id", "revision_no", name="uq_ops_report_revisions_report_rev"),
    )
    op.create_index("ix_ops_report_revisions_organization_id", "ops_report_revisions", ["organization_id"])
    op.create_index("ix_ops_report_revisions_report_id", "ops_report_revisions", ["report_id"])
    op.create_index("ix_ops_report_revisions_org_report", "ops_report_revisions", ["organization_id", "report_id"])

    op.create_table(
        "ops_report_revision_blocks",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column(
            "organization_id",
            sa.String(36),
            sa.ForeignKey("organizations.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "revision_id",
            sa.String(36),
            sa.ForeignKey("ops_report_revisions.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("source_block_id", sa.String(36), nullable=True),
        sa.Column("sequence_no", sa.Integer(), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ended_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("duration_minutes", sa.Integer(), nullable=False),
        sa.Column("hole_section_id", sa.String(36), nullable=True),
        sa.Column("phase_id", sa.String(36), nullable=True),
        sa.Column("sub_phase_id", sa.String(36), nullable=True),
        sa.Column("activity_id", sa.String(36), nullable=True),
        sa.Column("classification", sa.String(10), nullable=False),
        sa.Column("allocation", sa.String(10), nullable=False),
        sa.Column("is_productive", sa.Boolean(), nullable=False),
        sa.Column("slow_progress_minutes", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("slow_progress_hours", NUM3, nullable=False, server_default="0"),
        sa.Column("cause_code", sa.String(50), nullable=False, server_default=""),
        sa.Column("operation_id", sa.String(36), nullable=True),
        sa.Column("operation_snapshot", sa.String(50), nullable=False, server_default=""),
        sa.Column("responsible_agency_id", sa.String(36), nullable=True),
        sa.Column("vendor_id", sa.String(36), nullable=True),
        sa.Column("responsible_party", sa.String(200), nullable=False, server_default=""),
        sa.Column("timeline_plan_item_id", sa.String(36), nullable=True),
        sa.Column("timeline_code", sa.String(20), nullable=True),
        sa.Column("timeline_actual_hours", NUM3, nullable=True),
        sa.Column("depth_from_m", NUM3, nullable=True),
        sa.Column("depth_to_m", NUM3, nullable=True),
        sa.Column("tvd_from_m", NUM3, nullable=True),
        sa.Column("tvd_to_m", NUM3, nullable=True),
        sa.Column("footage_m", NUM3, nullable=True),
        sa.Column("rotating_hours", NUM3, nullable=True),
        sa.Column("reason", sa.String(500), nullable=False, server_default=""),
        sa.Column("narrative", sa.Text(), nullable=False, server_default=""),
        sa.Column("review_state", sa.String(20), nullable=False, server_default="accepted"),
        sa.Column("split_group_id", sa.String(36), nullable=True),
        sa.Column("split_part", sa.Integer(), nullable=True),
        sa.Column("split_count", sa.Integer(), nullable=True),
    )
    op.create_index("ix_ops_report_revision_blocks_organization_id", "ops_report_revision_blocks", ["organization_id"])
    op.create_index("ix_ops_report_revision_blocks_revision_id", "ops_report_revision_blocks", ["revision_id"])
    op.create_index("ix_ops_report_rev_blocks_rev_seq", "ops_report_revision_blocks", ["revision_id", "sequence_no"])
    op.create_index("ix_ops_report_rev_blocks_org_rev", "ops_report_revision_blocks", ["organization_id", "revision_id"])


def downgrade() -> None:
    op.drop_table("ops_report_revision_blocks")
    op.drop_table("ops_report_revisions")

    op.drop_index("ix_ops_plan_items_closed_by_report_id", table_name="ops_plan_items")
    with op.batch_alter_table("ops_plan_items") as batch:
        batch.drop_constraint("fk_ops_plan_items_closed_by_report", type_="foreignkey")
        batch.drop_column("closed_by_report_id")

    with op.batch_alter_table("ops_daily_metrics") as batch:
        batch.drop_column("legacy_sp_minutes")
        batch.drop_column("alloc_npt_minutes")
        batch.drop_column("alloc_upa_minutes")

    op.drop_index("ix_ops_blocks_split_group", table_name="ops_activity_blocks")
    with op.batch_alter_table("ops_activity_blocks") as batch:
        batch.drop_column("origin_ended_at")
        batch.drop_column("origin_started_at")
        batch.drop_column("split_count")
        batch.drop_column("split_part")
        batch.drop_column("split_group_id")
        batch.drop_column("slow_progress_minutes")
