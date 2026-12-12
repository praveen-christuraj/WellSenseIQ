"""Durable advice: what the application told a user, on what evidence.

The notification centre answers "what just arrived". This module answers the
other question — "what was said, on what basis, and can I dismiss it" — for
every advisory the guide produces. A record is created only from a
deterministic finding; the model may rephrase it later, never originate it.

Three tables, each with one job:

* ``advice_records`` — the advice itself: subject, rule, fingerprint, summary,
  detail, optional model phrasing, and dismissal state.
* ``advice_evidence`` — the typed references behind a record (an entry-check
  finding, a computed fact, a knowledge passage). Number-bearing claims are
  checked against these, so this is the safety boundary of the whole feature.
* ``advice_dismissals`` — per-user suppression. A dismissal hides the advice
  for that reader without hiding it for everyone else, and it never deletes
  the record, so the audit trail survives.

All columns are typed; nothing is stored as JSON, matching the platform's
column-wise convention. Workspace scoping lives in ``organization_id`` and is
re-applied in every query, never inferred from a route dependency.
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.models.entities import now, uid

# What kind of advisory this is. ``caution`` and ``suggestion`` come from
# deterministic findings; ``guidance`` is page context; ``autofill`` is a
# proposed value set that has not been applied.
ADVICE_TYPES = ("caution", "suggestion", "guidance", "autofill")
ADVICE_SEVERITIES = ("info", "success", "warning", "error")
# Where a claim's evidence lives. ``derived`` marks a value computed by the
# application rather than read from a row (for example a percentage).
EVIDENCE_KINDS = ("entry_check", "fact", "passage", "record", "derived")


class AdviceRecord(Base):
    """One advisory shown to a user, with its evidence and dismissal state."""

    __tablename__ = "advice_records"
    __table_args__ = (
        UniqueConstraint("organization_id", "dedupe_key", name="uq_advice_records_dedupe"),
        CheckConstraint(
            "advice_type IN ('caution', 'suggestion', 'guidance', 'autofill')",
            name="ck_advice_records_type",
        ),
        CheckConstraint("severity IN ('info', 'success', 'warning', 'error')", name="ck_advice_records_severity"),
        Index("ix_advice_records_org_created", "organization_id", "created_at"),
        Index("ix_advice_records_org_subject", "organization_id", "subject_type", "subject_id"),
        Index("ix_advice_records_org_dismissed", "organization_id", "dismissed_at"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    organization_id: Mapped[str] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    # The record the advice is about: a daily sheet, a well, an AFE, or a page.
    subject_type: Mapped[str] = mapped_column(String(50), nullable=False)
    subject_id: Mapped[str] = mapped_column(String(36), default="", server_default="", nullable=False)
    subject_label: Mapped[str] = mapped_column(String(255), default="", server_default="", nullable=False)
    advice_type: Mapped[str] = mapped_column(String(20), default="caution", server_default="caution", nullable=False)
    severity: Mapped[str] = mapped_column(String(20), default="info", server_default="info", nullable=False)
    # The rule that produced the finding (for example ``unusual-quantity``).
    rule_code: Mapped[str] = mapped_column(String(60), default="", server_default="", nullable=False)
    # Identity of the exact value the finding describes. A changed value yields a
    # different fingerprint, so a dismissal never hides a fresh finding.
    fingerprint: Mapped[str] = mapped_column(String(80), default="", server_default="", nullable=False)
    # Stable identity used to suppress re-generation of the same finding.
    dedupe_key: Mapped[str] = mapped_column(String(240), nullable=False)
    # One line, deterministic. Never contains a figure the model introduced.
    summary: Mapped[str] = mapped_column(String(240), nullable=False)
    # The full deterministic explanation: what was compared, with what.
    detail: Mapped[str] = mapped_column(Text, default="", server_default="", nullable=False)
    # Optional model-authored paraphrase. Stored separately from ``detail`` so
    # the verified wording can always be shown again; never authoritative.
    model_text: Mapped[str] = mapped_column(Text, default="", server_default="", nullable=False)
    # Who should hear about this: a capability key resolved to recipients.
    audience_permission: Mapped[str] = mapped_column(String(100), default="", server_default="", nullable=False)
    action_path: Mapped[str] = mapped_column(String(300), default="", server_default="", nullable=False)
    model_name: Mapped[str] = mapped_column(String(120), default="", server_default="", nullable=False)
    prompt_version: Mapped[str] = mapped_column(String(40), default="", server_default="", nullable=False)
    actor_user_id: Mapped[str | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=now, onupdate=now, nullable=False
    )
    # Set on the first dismissal: the finding is accepted as reviewed and will
    # not be regenerated until the value changes (new fingerprint).
    dismissed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    dismissed_by_user_id: Mapped[str | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    dismissal_reason: Mapped[str] = mapped_column(
        String(300), default="", server_default="", nullable=False
    )


class AdviceEvidence(Base):
    """One typed reference behind an advice record."""

    __tablename__ = "advice_evidence"
    __table_args__ = (
        UniqueConstraint("advice_id", "ordinal", name="uq_advice_evidence_ordinal"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    organization_id: Mapped[str] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    advice_id: Mapped[str] = mapped_column(
        ForeignKey("advice_records.id", ondelete="CASCADE"), nullable=False, index=True
    )
    ordinal: Mapped[int] = mapped_column(Integer, nullable=False)
    ref_kind: Mapped[str] = mapped_column(String(30), nullable=False)
    ref_value: Mapped[str] = mapped_column(String(255), nullable=False)
    label: Mapped[str] = mapped_column(String(255), default="", server_default="", nullable=False)
    route: Mapped[str] = mapped_column(String(300), default="", server_default="", nullable=False)


class AdviceDismissal(Base):
    """A reader dismissed one advice record; others still see it."""

    __tablename__ = "advice_dismissals"
    __table_args__ = (
        UniqueConstraint("advice_id", "user_id", name="uq_advice_dismissals_user"),
        Index("ix_advice_dismissals_org_user", "organization_id", "user_id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    organization_id: Mapped[str] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    advice_id: Mapped[str] = mapped_column(
        ForeignKey("advice_records.id", ondelete="CASCADE"), nullable=False, index=True
    )
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    dismissed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now, nullable=False)
    reason: Mapped[str] = mapped_column(String(300), default="", server_default="", nullable=False)
