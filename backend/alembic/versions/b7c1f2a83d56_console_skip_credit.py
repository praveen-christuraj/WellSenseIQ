"""Console rework: the skip credit decision and the board's starting choice.

Two additive columns for the Well Operations console rework
(``docs/reviews/well-operations-console-plan.md``, B3 / B5 / R4 / D5). No JSON, no
value rewritten, no data migration — a schema upgrade must not change a signed month.

``ops_plan_items``
    * ``skip_credit`` — a per-skip decision, recorded in the audit log: count this
      skipped row's released hours as lead in the realised outcome. Only ever set
      by the engineer choosing *credit* on the skip decision board for a row skipped
      as ``not_needed``; un-skipping clears it. The workspace policy
      (``sequence_skipped_credit``) is untouched: under its default ``separate``,
      only the rows an engineer credited rise into the outcome, each by its own
      released hours.

``ops_settings``
    * ``sequence_skip_credit_default`` — ``separate`` (default; the board opens on
      *write off*, the honest default) or ``net`` (the board opens on *credit*).
      This pre-selects a radio on the board; it changes nothing in the ledger. The
      existing ``sequence_skipped_credit`` behaviour is unchanged.

``downgrade`` drops exactly what this revision added.
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "b7c1f2a83d56"
down_revision: Union[str, None] = "d5b3e8a71f42"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "ops_plan_items",
        sa.Column(
            "skip_credit",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("false"),
        ),
    )
    op.add_column(
        "ops_settings",
        sa.Column(
            "sequence_skip_credit_default",
            sa.String(12),
            nullable=False,
            server_default="separate",
        ),
    )


def downgrade() -> None:
    op.drop_column("ops_settings", "sequence_skip_credit_default")
    op.drop_column("ops_plan_items", "skip_credit")
