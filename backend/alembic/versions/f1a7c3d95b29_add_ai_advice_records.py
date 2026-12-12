"""Add durable advice records and their evidence.

The in-application guide can now explain a deterministic finding — an entry
check, a computed workspace figure — in plain language, remember that it did
so, and let the reader dismiss it. This revision adds the three small typed
tables that persistence needs:

* ``advice_records`` -- one advisory: its subject, the rule that produced it,
  the fingerprint of the exact value it describes, the verified summary and
  detail, an optional model paraphrase, and the dismissal state.
* ``advice_evidence`` -- the typed references behind a record (an entry-check
  finding, a computed fact, a knowledge passage). Figures quoted in model
  phrasing are checked against these, so this is the safety boundary of the
  feature rather than a convenience.
* ``advice_dismissals`` -- per-reader suppression, so a dismissal hides the
  advisory for one person without hiding it for everyone else and without
  erasing the record.

Nothing here changes an existing table and moves no data. The records are
created on demand from existing findings; an empty table simply means no
advice has been generated yet.

No new permission is added: reading advice uses ``assistant:read``, which is
already the guide's gate.

Revision ID: f1a7c3d95b29
Revises: e5f7a9c3d1b4
Create Date: 2026-12-12
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "f1a7c3d95b29"  # pragma: allowlist secret - Alembic revision ID, not a credential.
down_revision: Union[str, None] = "e5f7a9c3d1b4"  # pragma: allowlist secret - Parent revision ID.
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "advice_records",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("organization_id", sa.String(36), sa.ForeignKey("organizations.id", ondelete="CASCADE"),
                  nullable=False, index=True),
        sa.Column("subject_type", sa.String(50), nullable=False),
        sa.Column("subject_id", sa.String(36), nullable=False, server_default=""),
        sa.Column("subject_label", sa.String(255), nullable=False, server_default=""),
        sa.Column("advice_type", sa.String(20), nullable=False, server_default="caution"),
        sa.Column("severity", sa.String(20), nullable=False, server_default="info"),
        sa.Column("rule_code", sa.String(60), nullable=False, server_default=""),
        sa.Column("fingerprint", sa.String(80), nullable=False, server_default=""),
        sa.Column("dedupe_key", sa.String(240), nullable=False),
        sa.Column("summary", sa.String(240), nullable=False),
        sa.Column("detail", sa.Text(), nullable=False, server_default=""),
        sa.Column("model_text", sa.Text(), nullable=False, server_default=""),
        sa.Column("audience_permission", sa.String(100), nullable=False, server_default=""),
        sa.Column("action_path", sa.String(300), nullable=False, server_default=""),
        sa.Column("model_name", sa.String(120), nullable=False, server_default=""),
        sa.Column("prompt_version", sa.String(40), nullable=False, server_default=""),
        sa.Column("actor_user_id", sa.String(36), sa.ForeignKey("users.id", ondelete="SET NULL"),
                  nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("dismissed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("dismissed_by_user_id", sa.String(36), sa.ForeignKey("users.id", ondelete="SET NULL"),
                  nullable=True),
        sa.Column("dismissal_reason", sa.String(300), nullable=False, server_default=""),
        sa.CheckConstraint(
            "advice_type IN ('caution', 'suggestion', 'guidance', 'autofill')",
            name="ck_advice_records_type",
        ),
        sa.CheckConstraint(
            "severity IN ('info', 'success', 'warning', 'error')",
            name="ck_advice_records_severity",
        ),
        sa.UniqueConstraint("organization_id", "dedupe_key", name="uq_advice_records_dedupe"),
        sa.Index("ix_advice_records_org_created", "organization_id", "created_at"),
        sa.Index("ix_advice_records_org_subject", "organization_id", "subject_type", "subject_id"),
        sa.Index("ix_advice_records_org_dismissed", "organization_id", "dismissed_at"),
    )
    op.create_table(
        "advice_evidence",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("organization_id", sa.String(36), sa.ForeignKey("organizations.id", ondelete="CASCADE"),
                  nullable=False, index=True),
        sa.Column("advice_id", sa.String(36), sa.ForeignKey("advice_records.id", ondelete="CASCADE"),
                  nullable=False, index=True),
        sa.Column("ordinal", sa.Integer(), nullable=False),
        sa.Column("ref_kind", sa.String(30), nullable=False),
        sa.Column("ref_value", sa.String(255), nullable=False),
        sa.Column("label", sa.String(255), nullable=False, server_default=""),
        sa.Column("route", sa.String(300), nullable=False, server_default=""),
        sa.UniqueConstraint("advice_id", "ordinal", name="uq_advice_evidence_ordinal"),
    )
    op.create_table(
        "advice_dismissals",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("organization_id", sa.String(36), sa.ForeignKey("organizations.id", ondelete="CASCADE"),
                  nullable=False, index=True),
        sa.Column("advice_id", sa.String(36), sa.ForeignKey("advice_records.id", ondelete="CASCADE"),
                  nullable=False, index=True),
        sa.Column("user_id", sa.String(36), sa.ForeignKey("users.id", ondelete="CASCADE"),
                  nullable=False, index=True),
        sa.Column("dismissed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("reason", sa.String(300), nullable=False, server_default=""),
        sa.UniqueConstraint("advice_id", "user_id", name="uq_advice_dismissals_user"),
        sa.Index("ix_advice_dismissals_org_user", "organization_id", "user_id"),
    )


def downgrade() -> None:
    op.drop_table("advice_dismissals")
    op.drop_table("advice_evidence")
    op.drop_table("advice_records")
