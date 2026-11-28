"""Sequence budget, skip dispositions, overrun auto-confirm and lag provenance.

One additive migration for the Well Operations daily-report rework
(``docs/reviews/well-operations-daily-report-rework-plan.md`` §5.1). Column-wise, no
JSON, no value rewritten, no data migration: a schema upgrade must not recompute a
submitted day.

``ops_plan_items``
    * ``skip_disposition`` — *why* an activity was skipped: ``not_needed`` (nothing
      was done and nothing replaces it), ``completed_elsewhere`` (the work happened
      under another programme row) or ``charge_time`` (the sequence will not be done
      but the shift time stays on record). "Skipped" on its own has three different
      effects on the arithmetic, so the reason a person chose is stored once, with the
      frozen text of the reason itself.
    * ``skip_relief_item_id`` — the receiving sequence for ``completed_elsewhere``,
      kept for audit and for re-display. Nullable, ``ON DELETE SET NULL``: removing a
      programme row must never cascade into another row's skip record.

``ops_activity_blocks``
    * ``timeline_contribution_hours`` — this line's own share of its code's plan. The
      code's verdict was previously copied onto every line of the code, so three lines
      of one closed activity each printed "Lead 3.500 h". The line now carries its own
      contribution (display only); the verdict stays on the programme row, printed
      once. ``timeline_variance_hours`` keeps its meaning for the one comparison a line
      owns alone: an uncoded line's negative hours. No stored value is rewritten and no
      line is recomputed by the upgrade — the next save of a draft fills the new
      column, exactly as the state column was filled.

``ops_settings``
    * ``sequence_auto_confirm_overrun`` — default **true**. A code that has run over
      its plan and whose lines have been accepted on a submitted report is closed by
      the submission itself (``close_source = "system-overrun"``, the report id in the
      note), so the month has a verdict. A draft never closes anything: the rule reads
      confirmed hours only.
    * ``sequence_lag_provenance`` — ``shown`` (default) or ``hidden``: whether the
      SP / NPT / UPA split is printed beside the outcome.

Every existing row keeps its meaning: a row that is not skipped has an empty
disposition, and a workspace that has never opened the new switch reads the default
behaviour. ``downgrade`` drops exactly what this revision added.
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "d5b3e8a71f42"
down_revision: Union[str, None] = "c8e4a2f91b30"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "ops_plan_items",
        sa.Column("skip_disposition", sa.String(24), nullable=False, server_default=""),
    )
    # A self-referencing FK, added by batch so SQLite can recreate the table safely.
    with op.batch_alter_table("ops_plan_items") as batch:
        batch.add_column(sa.Column("skip_relief_item_id", sa.String(36), nullable=True))
        batch.create_foreign_key(
            "fk_ops_plan_items_skip_relief",
            "ops_plan_items",
            ["skip_relief_item_id"],
            ["id"],
            ondelete="SET NULL",
        )

    op.add_column(
        "ops_activity_blocks",
        sa.Column("timeline_contribution_hours", sa.Numeric(28, 3), nullable=True),
    )

    op.add_column(
        "ops_settings",
        sa.Column(
            "sequence_auto_confirm_overrun",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("true"),
        ),
    )
    op.add_column(
        "ops_settings",
        sa.Column("sequence_lag_provenance", sa.String(12), nullable=False, server_default="shown"),
    )


def downgrade() -> None:
    op.drop_column("ops_settings", "sequence_lag_provenance")
    op.drop_column("ops_settings", "sequence_auto_confirm_overrun")
    op.drop_column("ops_activity_blocks", "timeline_contribution_hours")

    # ``drop_constraint`` is a no-op on SQLite; batch mode recreates the table without
    # the constraint, which is the only place it would otherwise survive.
    with op.batch_alter_table("ops_plan_items") as batch:
        batch.drop_constraint("fk_ops_plan_items_skip_relief", type_="foreignkey")
        batch.drop_column("skip_relief_item_id")
    op.drop_column("ops_plan_items", "skip_disposition")
