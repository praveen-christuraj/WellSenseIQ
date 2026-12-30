"""Enterprise Invoice Management relational models (column-wise, zero JSON).

Extends the existing ``invoice_idvs`` and ``invoice_attachments`` tables in
:mod:`app.models.invoice_processing` without altering existing IDVS columns,
calculations, approval states or URLs.

Every table starts with ``invoice_`` so the database browser automatically
groups it under ``Invoice Processing`` gated by ``invoice-processing:read``.
Every ``Numeric`` column uses ``Numeric(28, DECIMAL_PLACES)`` (28, 3) per the
repository-wide precision contract. No JSON/JSONB columns are used. No foreign
keys reference ``ops_*`` tables.
"""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.core.precision import DECIMAL_PLACES
from app.domain.invoice_lifecycle import (
    ACCOUNTS_EVENT_TYPES,
    ACCOUNTS_STATUSES,
    ADJUSTMENT_STATUSES,
    ADJUSTMENT_TYPES,
    CHECKLIST_STATUSES,
    DOCUMENT_TYPES,
    DUPLICATE_STATUSES,
    EPICOR_EVENT_TYPES,
    EPICOR_PROVENANCES,
    EPICOR_STATUSES,
    EXCEPTION_CATEGORIES,
    EXCEPTION_RECORD_STATUSES,
    EXCEPTION_SEVERITIES,
    EXCEPTION_STATUSES,
    FOLLOWUP_STATUSES,
    FOLLOWUP_TYPES,
    IDVS_LIFECYCLE_STATUSES,
    INTAKE_STATUSES,
    OBLIGATION_BASES,
    OBLIGATION_STATUSES,
    PAYMENT_SOURCES,
    PAYMENT_STATUSES,
    PAYMENT_VERIFICATION_STATUSES,
    PRIORITIES,
    RECEIPT_METHODS,
    RECON_BATCH_STATUSES,
    RECON_MATCH_STATUSES,
    RECON_REVIEW_DECISIONS,
    RECONCILIATION_STATUSES,
    SLA_DAY_BASES,
    SLA_STAGE_KEYS,
)
from app.models.invoice_processing import InvoiceRecord
from app.models.entities import now, uid


def _in(column: str, values: tuple[str, ...]) -> str:
    return f"{column} IN ({', '.join(repr(v) for v in values)})"


class CanonicalInvoice(InvoiceRecord):
    """Single canonical vendor invoice identity across Inbox -> IDVS -> Accounts -> Epicor -> Payment.

    Supports partial intake registration (nullable optional fields), exact and
    potential duplicate tracking, independent status dimensions, explicit
    holds/closure, Epicor provenance, and a 1:0..1 active link to ``invoice_idvs``
    (preserving cancelled historical IDVS drafts).
    """

    __tablename__ = "invoice_records"
    __table_args__ = (
        UniqueConstraint("organization_id", "tracking_number", name="uq_invoice_records_org_tracking"),
        # Concurrent exact-duplicate protection per (org, vendor, normalized invoice #).
        # Unrelated vendors may share an invoice number; cancelled/rejected and explicitly
        # authorized exact-duplicate overrides do not block the index.
        Index(
            "uq_invoice_records_org_vendor_norm_num",
            "organization_id",
            "vendor_id",
            "normalized_invoice_number",
            unique=True,
            sqlite_where=text(
                "vendor_id IS NOT NULL AND normalized_invoice_number <> '' "
                "AND is_deleted = 0 "
                "AND intake_status NOT IN ('rejected', 'cancelled') "
                "AND duplicate_status NOT IN ('exact_override', 'confirmed_duplicate')"
            ),
            postgresql_where=text(
                "vendor_id IS NOT NULL AND normalized_invoice_number <> '' "
                "AND is_deleted = false "
                "AND intake_status NOT IN ('rejected', 'cancelled') "
                "AND duplicate_status NOT IN ('exact_override', 'confirmed_duplicate')"
            ),
        ),
        Index(
            "uq_invoice_records_org_idempotency",
            "organization_id",
            "idempotency_key",
            unique=True,
            sqlite_where=text("idempotency_key <> ''"),
            postgresql_where=text("idempotency_key <> ''"),
        ),
        CheckConstraint(_in("intake_status", INTAKE_STATUSES), name="ck_invoice_records_intake_status"),
        CheckConstraint(_in("idvs_status", IDVS_LIFECYCLE_STATUSES), name="ck_invoice_records_idvs_status"),
        CheckConstraint(_in("accounts_status", ACCOUNTS_STATUSES), name="ck_invoice_records_accounts_status"),
        CheckConstraint(_in("epicor_status", EPICOR_STATUSES), name="ck_invoice_records_epicor_status"),
        CheckConstraint(_in("payment_status", PAYMENT_STATUSES), name="ck_invoice_records_payment_status"),
        CheckConstraint(_in("exception_status", EXCEPTION_STATUSES), name="ck_invoice_records_exception_status"),
        CheckConstraint(_in("reconciliation_status", RECONCILIATION_STATUSES), name="ck_invoice_records_recon_status"),
        CheckConstraint(_in("duplicate_status", DUPLICATE_STATUSES), name="ck_invoice_records_dup_status"),
        CheckConstraint(_in("priority", PRIORITIES), name="ck_invoice_records_priority"),
        CheckConstraint(_in("receipt_method", RECEIPT_METHODS), name="ck_invoice_records_receipt_method"),
        CheckConstraint(_in("epicor_provenance", EPICOR_PROVENANCES), name="ck_invoice_records_epicor_prov"),
        CheckConstraint("original_amount IS NULL OR original_amount >= 0", name="ck_invoice_records_orig_amt"),
        CheckConstraint("estimated_tax_amount IS NULL OR estimated_tax_amount >= 0", name="ck_invoice_records_tax_amt"),
        CheckConstraint("payment_tenure_days IS NULL OR payment_tenure_days >= 0", name="ck_invoice_records_tenure"),
        CheckConstraint("sla_paused_seconds >= 0", name="ck_invoice_records_sla_paused"),
        Index("ix_invoice_records_org_intake", "organization_id", "is_deleted", "intake_status"),
        Index("ix_invoice_records_org_vendor", "organization_id", "vendor_id"),
        Index("ix_invoice_records_org_norm_num", "organization_id", "normalized_invoice_number"),
        Index("ix_invoice_records_org_receipt", "organization_id", "is_deleted", "receipt_date"),
        Index("ix_invoice_records_org_due", "organization_id", "is_deleted", "due_date"),
        Index("ix_invoice_records_org_assigned", "organization_id", "assigned_user_id"),
        Index("ix_invoice_records_org_epicor_ref", "organization_id", "epicor_ap_ref"),
        Index("ix_invoice_records_org_payment", "organization_id", "is_deleted", "payment_status"),
    )

    tracking_number: Mapped[str] = mapped_column(String(60), nullable=False)
    invoice_number: Mapped[str] = mapped_column(String(120), default="", server_default="", nullable=False)
    normalized_invoice_number: Mapped[str] = mapped_column(String(120), default="", server_default="", nullable=False)
    invoice_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    receipt_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    receipt_time: Mapped[str] = mapped_column(String(10), default="", server_default="", nullable=False)
    receipt_method: Mapped[str] = mapped_column(String(30), default="email", server_default="email", nullable=False)
    received_by: Mapped[str] = mapped_column(String(160), default="", server_default="", nullable=False)

    # Vendor & commercial references
    vendor_id: Mapped[str | None] = mapped_column(ForeignKey("vendors.id", ondelete="RESTRICT"), nullable=True)
    vendor_code_snapshot: Mapped[str] = mapped_column(String(50), default="", server_default="", nullable=False)
    vendor_name_snapshot: Mapped[str] = mapped_column(String(200), default="", server_default="", nullable=False)
    order_id: Mapped[str | None] = mapped_column(ForeignKey("po_so_orders.id", ondelete="RESTRICT"), nullable=True)
    order_number_snapshot: Mapped[str] = mapped_column(String(100), default="", server_default="", nullable=False)
    contract_reference: Mapped[str] = mapped_column(String(120), default="", server_default="", nullable=False)

    # Organizational & operational scope (primary; multi-well splits live in invoice_operational_allocations)
    company_name: Mapped[str] = mapped_column(String(200), default="", server_default="", nullable=False)
    department: Mapped[str] = mapped_column(String(150), default="", server_default="", nullable=False)
    project: Mapped[str] = mapped_column(String(150), default="", server_default="", nullable=False)
    cost_centre: Mapped[str] = mapped_column(String(100), default="", server_default="", nullable=False)
    service_category: Mapped[str] = mapped_column(String(150), default="", server_default="", nullable=False)
    block_id: Mapped[str | None] = mapped_column(ForeignKey("blocks.id", ondelete="RESTRICT"), nullable=True)
    rig_id: Mapped[str | None] = mapped_column(ForeignKey("rigs.id", ondelete="RESTRICT"), nullable=True)
    well_id: Mapped[str | None] = mapped_column(ForeignKey("wells.id", ondelete="RESTRICT"), nullable=True)
    afe_id: Mapped[str | None] = mapped_column(ForeignKey("afes.id", ondelete="RESTRICT"), nullable=True)
    location_id: Mapped[str | None] = mapped_column(ForeignKey("invoice_locations.id", ondelete="RESTRICT"), nullable=True)
    description_category_id: Mapped[str | None] = mapped_column(
        ForeignKey("invoice_description_categories.id", ondelete="RESTRICT"), nullable=True
    )

    service_description: Mapped[str] = mapped_column(String(500), default="", server_default="", nullable=False)
    service_from: Mapped[date | None] = mapped_column(Date, nullable=True)
    service_to: Mapped[date | None] = mapped_column(Date, nullable=True)

    # Original submitted invoice amount (distinct from verified IDVS amount & settlement obligation)
    currency_code: Mapped[str] = mapped_column(String(10), default="", server_default="", nullable=False)
    original_amount: Mapped[Decimal | None] = mapped_column(Numeric(28, DECIMAL_PLACES), nullable=True)
    estimated_tax_amount: Mapped[Decimal | None] = mapped_column(Numeric(28, DECIMAL_PLACES), nullable=True)

    payment_term_id: Mapped[str | None] = mapped_column(
        ForeignKey("invoice_payment_terms.id", ondelete="RESTRICT"), nullable=True
    )
    payment_tenure_days: Mapped[int | None] = mapped_column(Integer, nullable=True)
    due_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    due_date_confirmed: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false", nullable=False)
    due_date_source: Mapped[str] = mapped_column(String(40), default="", server_default="", nullable=False)

    # Tracking & ownership
    priority: Mapped[str] = mapped_column(String(20), default="normal", server_default="normal", nullable=False)
    assigned_user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    assigned_user_name: Mapped[str] = mapped_column(String(160), default="", server_default="", nullable=False)
    assigned_team: Mapped[str] = mapped_column(String(120), default="", server_default="", nullable=False)
    coordinator_user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    coordinator_name: Mapped[str] = mapped_column(String(160), default="", server_default="", nullable=False)
    source_reference: Mapped[str] = mapped_column(String(200), default="", server_default="", nullable=False)
    missing_doc_notes: Mapped[str] = mapped_column(String(1000), default="", server_default="", nullable=False)
    remarks: Mapped[str] = mapped_column(String(2000), default="", server_default="", nullable=False)

    # Independent status dimensions (due_status is derived at read time from due_date + as_of)
    intake_status: Mapped[str] = mapped_column(String(30), default="received", server_default="received", nullable=False)
    idvs_status: Mapped[str] = mapped_column(String(30), default="not_created", server_default="not_created", nullable=False)
    accounts_status: Mapped[str] = mapped_column(String(30), default="not_submitted", server_default="not_submitted", nullable=False)
    epicor_status: Mapped[str] = mapped_column(String(30), default="not_registered", server_default="not_registered", nullable=False)
    payment_status: Mapped[str] = mapped_column(String(30), default="unpaid", server_default="unpaid", nullable=False)
    exception_status: Mapped[str] = mapped_column(String(30), default="none", server_default="none", nullable=False)
    reconciliation_status: Mapped[str] = mapped_column(String(30), default="not_reconciled", server_default="not_reconciled", nullable=False)

    # Hold, exemption & closure controls
    is_on_hold: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false", nullable=False)
    hold_reason: Mapped[str] = mapped_column(String(500), default="", server_default="", nullable=False)
    hold_since: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    hold_by: Mapped[str] = mapped_column(String(160), default="", server_default="", nullable=False)

    idvs_exempt: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false", nullable=False)
    idvs_exempt_reason: Mapped[str] = mapped_column(String(500), default="", server_default="", nullable=False)
    idvs_exempt_by: Mapped[str] = mapped_column(String(160), default="", server_default="", nullable=False)
    idvs_exempt_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    is_closed: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false", nullable=False)
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    closed_by: Mapped[str] = mapped_column(String(160), default="", server_default="", nullable=False)
    closure_remarks: Mapped[str] = mapped_column(String(1000), default="", server_default="", nullable=False)

    # Duplicate tracking
    duplicate_status: Mapped[str] = mapped_column(String(30), default="none", server_default="none", nullable=False)
    duplicate_of_id: Mapped[str | None] = mapped_column(ForeignKey("invoice_records.id", ondelete="SET NULL"), nullable=True)
    duplicate_override_reason: Mapped[str] = mapped_column(String(500), default="", server_default="", nullable=False)
    duplicate_override_by: Mapped[str] = mapped_column(String(160), default="", server_default="", nullable=False)
    duplicate_override_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    # Stage timing, SLA pause & follow-up state
    current_stage_cached: Mapped[str] = mapped_column(String(40), default="inbox_screening", server_default="inbox_screening", nullable=False)
    stage_entered_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now, nullable=False)
    sla_paused_seconds: Mapped[int] = mapped_column(Integer, default=0, server_default="0", nullable=False)
    sla_pause_started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_activity_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now, nullable=False)
    accounts_first_submitted_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    next_follow_up_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    pending_action: Mapped[str] = mapped_column(String(200), default="", server_default="", nullable=False)
    escalation_state: Mapped[str] = mapped_column(String(30), default="none", server_default="none", nullable=False)
    last_sla_reminder_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_sla_reminder_stage: Mapped[str] = mapped_column(String(40), default="", server_default="", nullable=False)

    # Epicor tracking snapshot (full history in invoice_epicor_events)
    epicor_company: Mapped[str] = mapped_column(String(80), default="", server_default="", nullable=False)
    epicor_supplier_code: Mapped[str] = mapped_column(String(80), default="", server_default="", nullable=False)
    epicor_ap_ref: Mapped[str] = mapped_column(String(120), default="", server_default="", nullable=False)
    epicor_registered_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    epicor_approved_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    epicor_payment_scheduled_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    epicor_payment_ref: Mapped[str] = mapped_column(String(150), default="", server_default="", nullable=False)
    epicor_provenance: Mapped[str] = mapped_column(String(20), default="none", server_default="none", nullable=False)
    epicor_source: Mapped[str] = mapped_column(String(200), default="", server_default="", nullable=False)
    epicor_last_verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    epicor_last_verified_by: Mapped[str] = mapped_column(String(160), default="", server_default="", nullable=False)

    # Legacy provenance (never fabricate payment amounts from paid_date alone)
    legacy_paid_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    legacy_payment_reference: Mapped[str] = mapped_column(String(150), default="", server_default="", nullable=False)
    legacy_paid_unreconciled: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false", nullable=False)
    backfilled_from_idvs: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false", nullable=False)

    # Request idempotency & optimistic concurrency
    idempotency_key: Mapped[str] = mapped_column(String(120), default="", server_default="", nullable=False)
    revision: Mapped[int] = mapped_column(Integer, default=0, server_default="0", nullable=False)


class InvoiceOperationalAllocation(Base):
    """Multi-well / rig / block / AFE / cost-centre split for a canonical invoice.

    Prevents double-counting when reporting well-wise, rig-wise or block-wise
    exposure across invoices spanning multiple operational scopes.
    """

    __tablename__ = "invoice_operational_allocations"
    __table_args__ = (
        CheckConstraint("allocation_percent >= 0 AND allocation_percent <= 100", name="ck_inv_op_alloc_pct"),
        CheckConstraint("allocated_amount IS NULL OR allocated_amount >= 0", name="ck_inv_op_alloc_amt"),
        Index("ix_inv_op_alloc_invoice", "canonical_invoice_id", "sort_order"),
        Index("ix_inv_op_alloc_scope", "organization_id", "block_id", "rig_id", "well_id", "afe_id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    organization_id: Mapped[str] = mapped_column(ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True)
    canonical_invoice_id: Mapped[str] = mapped_column(ForeignKey("invoice_records.id", ondelete="CASCADE"), nullable=False)
    block_id: Mapped[str | None] = mapped_column(ForeignKey("blocks.id", ondelete="RESTRICT"), nullable=True)
    rig_id: Mapped[str | None] = mapped_column(ForeignKey("rigs.id", ondelete="RESTRICT"), nullable=True)
    well_id: Mapped[str | None] = mapped_column(ForeignKey("wells.id", ondelete="RESTRICT"), nullable=True)
    afe_id: Mapped[str | None] = mapped_column(ForeignKey("afes.id", ondelete="RESTRICT"), nullable=True)
    cost_centre: Mapped[str] = mapped_column(String(100), default="", server_default="", nullable=False)
    project: Mapped[str] = mapped_column(String(150), default="", server_default="", nullable=False)
    allocation_percent: Mapped[Decimal] = mapped_column(Numeric(28, DECIMAL_PLACES), nullable=False)
    allocated_amount: Mapped[Decimal | None] = mapped_column(Numeric(28, DECIMAL_PLACES), nullable=True)
    currency_code: Mapped[str] = mapped_column(String(10), default="", server_default="", nullable=False)
    notes: Mapped[str] = mapped_column(String(500), default="", server_default="", nullable=False)
    sort_order: Mapped[int] = mapped_column(Integer, default=0, server_default="0", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now, onupdate=now, nullable=False)


class InvoiceDocumentChecklist(Base):
    """Per-invoice supporting document requirement checklist (linked to invoice_attachments)."""

    __tablename__ = "invoice_document_checklist"
    __table_args__ = (
        UniqueConstraint("canonical_invoice_id", "document_type", name="uq_inv_doc_checklist_type"),
        CheckConstraint(_in("document_type", DOCUMENT_TYPES), name="ck_inv_doc_checklist_doc_type"),
        CheckConstraint(_in("status", CHECKLIST_STATUSES), name="ck_inv_doc_checklist_status"),
        Index("ix_inv_doc_checklist_org_inv", "organization_id", "canonical_invoice_id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    organization_id: Mapped[str] = mapped_column(ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True)
    canonical_invoice_id: Mapped[str] = mapped_column(ForeignKey("invoice_records.id", ondelete="CASCADE"), nullable=False)
    document_type: Mapped[str] = mapped_column(String(40), nullable=False)
    is_required: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false", nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="pending", server_default="pending", nullable=False)
    attachment_id: Mapped[str | None] = mapped_column(ForeignKey("invoice_attachments.id", ondelete="SET NULL"), nullable=True)
    remarks: Mapped[str] = mapped_column(String(500), default="", server_default="", nullable=False)
    updated_by: Mapped[str] = mapped_column(String(160), default="", server_default="", nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now, onupdate=now, nullable=False)


class InvoiceLifecycleEvent(Base):
    """Immutable unified activity & transition history for a canonical invoice."""

    __tablename__ = "invoice_lifecycle_events"
    __table_args__ = (
        Index("ix_inv_lifecycle_events_inv_time", "canonical_invoice_id", "created_at"),
        Index("ix_inv_lifecycle_events_org_cat", "organization_id", "category", "created_at"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    organization_id: Mapped[str] = mapped_column(ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True)
    canonical_invoice_id: Mapped[str] = mapped_column(ForeignKey("invoice_records.id", ondelete="CASCADE"), nullable=False)
    idvs_id: Mapped[str | None] = mapped_column(ForeignKey("invoice_idvs.id", ondelete="SET NULL"), nullable=True)
    category: Mapped[str] = mapped_column(String(30), nullable=False)
    event_type: Mapped[str] = mapped_column(String(50), nullable=False)
    from_state: Mapped[str] = mapped_column(String(60), default="", server_default="", nullable=False)
    to_state: Mapped[str] = mapped_column(String(60), default="", server_default="", nullable=False)
    summary: Mapped[str] = mapped_column(String(500), nullable=False)
    details: Mapped[str] = mapped_column(String(2000), default="", server_default="", nullable=False)
    reference_code: Mapped[str] = mapped_column(String(150), default="", server_default="", nullable=False)
    actor_user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    actor_name: Mapped[str] = mapped_column(String(160), default="", server_default="", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now, nullable=False)


class InvoiceAccountsEvent(Base):
    """Append-only Accounts submission / acknowledgement / return / resubmission log."""

    __tablename__ = "invoice_accounts_events"
    __table_args__ = (
        CheckConstraint(_in("event_type", ACCOUNTS_EVENT_TYPES), name="ck_inv_accounts_events_type"),
        Index("ix_inv_accounts_events_inv_date", "canonical_invoice_id", "event_date", "created_at"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    organization_id: Mapped[str] = mapped_column(ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True)
    canonical_invoice_id: Mapped[str] = mapped_column(ForeignKey("invoice_records.id", ondelete="CASCADE"), nullable=False)
    event_type: Mapped[str] = mapped_column(String(20), nullable=False)
    event_date: Mapped[date] = mapped_column(Date, nullable=False)
    submitted_by: Mapped[str] = mapped_column(String(160), default="", server_default="", nullable=False)
    submitted_to: Mapped[str] = mapped_column(String(160), default="", server_default="", nullable=False)
    submission_reference: Mapped[str] = mapped_column(String(150), default="", server_default="", nullable=False)
    submission_method: Mapped[str] = mapped_column(String(60), default="", server_default="", nullable=False)
    return_reason: Mapped[str] = mapped_column(String(1000), default="", server_default="", nullable=False)
    current_responsibility: Mapped[str] = mapped_column(String(160), default="", server_default="", nullable=False)
    next_follow_up_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    attachment_id: Mapped[str | None] = mapped_column(ForeignKey("invoice_attachments.id", ondelete="SET NULL"), nullable=True)
    remarks: Mapped[str] = mapped_column(String(1000), default="", server_default="", nullable=False)
    actor_user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    actor_name: Mapped[str] = mapped_column(String(160), default="", server_default="", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now, nullable=False)


class InvoiceReconciliationMapping(InvoiceRecord):
    """Saved column-mapping template for Epicor CSV/XLSX reconciliation exports."""

    __tablename__ = "invoice_reconciliation_mappings"
    __table_args__ = (
        UniqueConstraint("organization_id", "name", name="uq_inv_recon_mapping_name"),
    )

    name: Mapped[str] = mapped_column(String(120), nullable=False)
    description: Mapped[str] = mapped_column(String(500), default="", server_default="", nullable=False)
    is_default: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false", nullable=False)
    epicor_company_default: Mapped[str] = mapped_column(String(80), default="", server_default="", nullable=False)
    col_ap_ref: Mapped[str] = mapped_column(String(120), default="", server_default="", nullable=False)
    col_invoice_number: Mapped[str] = mapped_column(String(120), default="", server_default="", nullable=False)
    col_vendor_code: Mapped[str] = mapped_column(String(120), default="", server_default="", nullable=False)
    col_vendor_name: Mapped[str] = mapped_column(String(120), default="", server_default="", nullable=False)
    col_invoice_date: Mapped[str] = mapped_column(String(120), default="", server_default="", nullable=False)
    col_currency: Mapped[str] = mapped_column(String(120), default="", server_default="", nullable=False)
    col_invoice_amount: Mapped[str] = mapped_column(String(120), default="", server_default="", nullable=False)
    col_status: Mapped[str] = mapped_column(String(120), default="", server_default="", nullable=False)
    col_registered_date: Mapped[str] = mapped_column(String(120), default="", server_default="", nullable=False)
    col_approved_date: Mapped[str] = mapped_column(String(120), default="", server_default="", nullable=False)
    col_payment_ref: Mapped[str] = mapped_column(String(120), default="", server_default="", nullable=False)
    col_payment_date: Mapped[str] = mapped_column(String(120), default="", server_default="", nullable=False)
    col_paid_amount: Mapped[str] = mapped_column(String(120), default="", server_default="", nullable=False)
    col_payment_currency: Mapped[str] = mapped_column(String(120), default="", server_default="", nullable=False)
    col_scheduled_date: Mapped[str] = mapped_column(String(120), default="", server_default="", nullable=False)
    col_company: Mapped[str] = mapped_column(String(120), default="", server_default="", nullable=False)
    col_remarks: Mapped[str] = mapped_column(String(120), default="", server_default="", nullable=False)


class InvoiceReconciliationBatch(InvoiceRecord):
    """Uploaded Epicor reconciliation report batch (staged -> previewed -> committed)."""

    __tablename__ = "invoice_reconciliation_batches"
    __table_args__ = (
        UniqueConstraint("organization_id", "batch_number", name="uq_inv_recon_batch_num"),
        CheckConstraint(_in("status", RECON_BATCH_STATUSES), name="ck_inv_recon_batch_status"),
        CheckConstraint("file_format IN ('csv', 'xlsx')", name="ck_inv_recon_batch_fmt"),
        Index("ix_inv_recon_batch_org_sha", "organization_id", "file_sha256"),
        Index("ix_inv_recon_batch_org_status", "organization_id", "status", "created_at"),
    )

    batch_number: Mapped[str] = mapped_column(String(60), nullable=False)
    file_name: Mapped[str] = mapped_column(String(300), nullable=False)
    file_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    file_size_bytes: Mapped[int] = mapped_column(Integer, default=0, server_default="0", nullable=False)
    file_format: Mapped[str] = mapped_column(String(10), nullable=False)
    mapping_id: Mapped[str | None] = mapped_column(ForeignKey("invoice_reconciliation_mappings.id", ondelete="SET NULL"), nullable=True)
    mapping_name_snapshot: Mapped[str] = mapped_column(String(120), default="", server_default="", nullable=False)
    detected_headers: Mapped[str] = mapped_column(String(4000), default="", server_default="", nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="uploaded", server_default="uploaded", nullable=False)
    total_rows: Mapped[int] = mapped_column(Integer, default=0, server_default="0", nullable=False)
    valid_rows: Mapped[int] = mapped_column(Integer, default=0, server_default="0", nullable=False)
    invalid_rows: Mapped[int] = mapped_column(Integer, default=0, server_default="0", nullable=False)
    matched_rows: Mapped[int] = mapped_column(Integer, default=0, server_default="0", nullable=False)
    unmatched_rows: Mapped[int] = mapped_column(Integer, default=0, server_default="0", nullable=False)
    ambiguous_rows: Mapped[int] = mapped_column(Integer, default=0, server_default="0", nullable=False)
    conflict_rows: Mapped[int] = mapped_column(Integer, default=0, server_default="0", nullable=False)
    duplicate_rows: Mapped[int] = mapped_column(Integer, default=0, server_default="0", nullable=False)
    committed_rows: Mapped[int] = mapped_column(Integer, default=0, server_default="0", nullable=False)
    skipped_rows: Mapped[int] = mapped_column(Integer, default=0, server_default="0", nullable=False)
    is_duplicate_file: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false", nullable=False)
    committed_by_user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    committed_by_name: Mapped[str] = mapped_column(String(160), default="", server_default="", nullable=False)
    committed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    remarks: Mapped[str] = mapped_column(String(1000), default="", server_default="", nullable=False)


class InvoiceEpicorEvent(Base):
    """Append-only Epicor tracking & reconciliation event history with provenance."""

    __tablename__ = "invoice_epicor_events"
    __table_args__ = (
        CheckConstraint(_in("event_type", EPICOR_EVENT_TYPES), name="ck_inv_epicor_events_type"),
        CheckConstraint("provenance IN ('reported', 'verified_erp')", name="ck_inv_epicor_events_prov"),
        Index("ix_inv_epicor_events_inv_time", "canonical_invoice_id", "created_at"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    organization_id: Mapped[str] = mapped_column(ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True)
    canonical_invoice_id: Mapped[str] = mapped_column(ForeignKey("invoice_records.id", ondelete="CASCADE"), nullable=False)
    reconciliation_batch_id: Mapped[str | None] = mapped_column(
        ForeignKey("invoice_reconciliation_batches.id", ondelete="SET NULL"), nullable=True
    )
    event_type: Mapped[str] = mapped_column(String(30), nullable=False)
    provenance: Mapped[str] = mapped_column(String(20), nullable=False)
    epicor_company: Mapped[str] = mapped_column(String(80), default="", server_default="", nullable=False)
    epicor_supplier_code: Mapped[str] = mapped_column(String(80), default="", server_default="", nullable=False)
    epicor_ap_ref: Mapped[str] = mapped_column(String(120), default="", server_default="", nullable=False)
    external_status: Mapped[str] = mapped_column(String(60), default="", server_default="", nullable=False)
    external_amount: Mapped[Decimal | None] = mapped_column(Numeric(28, DECIMAL_PLACES), nullable=True)
    external_currency: Mapped[str] = mapped_column(String(10), default="", server_default="", nullable=False)
    external_paid_amount: Mapped[Decimal | None] = mapped_column(Numeric(28, DECIMAL_PLACES), nullable=True)
    event_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    source_description: Mapped[str] = mapped_column(String(200), default="", server_default="", nullable=False)
    attachment_id: Mapped[str | None] = mapped_column(ForeignKey("invoice_attachments.id", ondelete="SET NULL"), nullable=True)
    remarks: Mapped[str] = mapped_column(String(1000), default="", server_default="", nullable=False)
    actor_user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    actor_name: Mapped[str] = mapped_column(String(160), default="", server_default="", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now, nullable=False)


class InvoiceSettlementObligation(InvoiceRecord):
    """Per-currency settlement obligation for a canonical invoice.

    Explicitly separates the confirmed payable obligation from both the raw
    submitted invoice amount and the raw IDVS verified subtotal. Multi-currency
    invoices maintain one active obligation row per currency and are NEVER
    summed directly across currencies.
    """

    __tablename__ = "invoice_settlement_obligations"
    __table_args__ = (
        CheckConstraint(_in("obligation_basis", OBLIGATION_BASES), name="ck_inv_oblig_basis"),
        CheckConstraint(_in("status", OBLIGATION_STATUSES), name="ck_inv_oblig_status"),
        CheckConstraint("obligation_amount >= 0", name="ck_inv_oblig_amount"),
        Index(
            "uq_inv_oblig_active_per_ccy",
            "organization_id",
            "canonical_invoice_id",
            "currency_code",
            unique=True,
            sqlite_where=text("is_deleted = 0 AND status IN ('draft', 'confirmed')"),
            postgresql_where=text("is_deleted = false AND status IN ('draft', 'confirmed')"),
        ),
        Index("ix_inv_oblig_org_inv", "organization_id", "canonical_invoice_id"),
    )

    canonical_invoice_id: Mapped[str] = mapped_column(ForeignKey("invoice_records.id", ondelete="CASCADE"), nullable=False)
    currency_code: Mapped[str] = mapped_column(String(10), nullable=False)
    obligation_amount: Mapped[Decimal] = mapped_column(Numeric(28, DECIMAL_PLACES), nullable=False)
    obligation_basis: Mapped[str] = mapped_column(String(30), default="net_payable", server_default="net_payable", nullable=False)
    source_idvs_id: Mapped[str | None] = mapped_column(ForeignKey("invoice_idvs.id", ondelete="SET NULL"), nullable=True)
    status: Mapped[str] = mapped_column(String(20), default="draft", server_default="draft", nullable=False)
    confirmed_by_user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    confirmed_by_name: Mapped[str] = mapped_column(String(160), default="", server_default="", nullable=False)
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    fx_rate_to_invoice: Mapped[Decimal | None] = mapped_column(Numeric(28, DECIMAL_PLACES), nullable=True)
    remarks: Mapped[str] = mapped_column(String(500), default="", server_default="", nullable=False)
    revision: Mapped[int] = mapped_column(Integer, default=0, server_default="0", nullable=False)


class InvoicePayment(InvoiceRecord):
    """Departmental payment transaction record (tracking only; no bank execution)."""

    __tablename__ = "invoice_payments"
    __table_args__ = (
        UniqueConstraint("organization_id", "payment_number", name="uq_inv_payments_org_num"),
        CheckConstraint(_in("source", PAYMENT_SOURCES), name="ck_inv_payments_source"),
        CheckConstraint(_in("verification_status", PAYMENT_VERIFICATION_STATUSES), name="ck_inv_payments_verif"),
        CheckConstraint("gross_amount > 0", name="ck_inv_payments_gross_pos"),
        Index(
            "uq_inv_payments_ext_fp",
            "organization_id",
            "external_fingerprint",
            unique=True,
            sqlite_where=text("external_fingerprint <> '' AND is_deleted = 0 AND is_reversed = 0"),
            postgresql_where=text("external_fingerprint <> '' AND is_deleted = false AND is_reversed = false"),
        ),
        Index("ix_inv_payments_org_vendor", "organization_id", "vendor_id", "payment_date"),
        Index("ix_inv_payments_org_date", "organization_id", "is_deleted", "payment_date"),
    )

    payment_number: Mapped[str] = mapped_column(String(60), nullable=False)
    vendor_id: Mapped[str] = mapped_column(ForeignKey("vendors.id", ondelete="RESTRICT"), nullable=False)
    vendor_code_snapshot: Mapped[str] = mapped_column(String(50), default="", server_default="", nullable=False)
    vendor_name_snapshot: Mapped[str] = mapped_column(String(200), default="", server_default="", nullable=False)
    company_name: Mapped[str] = mapped_column(String(200), default="", server_default="", nullable=False)
    payment_reference: Mapped[str] = mapped_column(String(150), default="", server_default="", nullable=False)
    epicor_payment_reference: Mapped[str] = mapped_column(String(150), default="", server_default="", nullable=False)
    payment_date: Mapped[date] = mapped_column(Date, nullable=False)
    currency_code: Mapped[str] = mapped_column(String(10), nullable=False)
    gross_amount: Mapped[Decimal] = mapped_column(Numeric(28, DECIMAL_PLACES), nullable=False)
    exchange_rate_to_base: Mapped[Decimal | None] = mapped_column(Numeric(28, DECIMAL_PLACES), nullable=True)
    source: Mapped[str] = mapped_column(String(30), default="manual", server_default="manual", nullable=False)
    verification_status: Mapped[str] = mapped_column(String(20), default="unverified", server_default="unverified", nullable=False)
    verified_by_user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    verified_by_name: Mapped[str] = mapped_column(String(160), default="", server_default="", nullable=False)
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    is_reversed: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false", nullable=False)
    reversed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    reversed_by: Mapped[str] = mapped_column(String(160), default="", server_default="", nullable=False)
    reversal_reason: Mapped[str] = mapped_column(String(500), default="", server_default="", nullable=False)
    attachment_id: Mapped[str | None] = mapped_column(ForeignKey("invoice_attachments.id", ondelete="SET NULL"), nullable=True)
    reconciliation_batch_id: Mapped[str | None] = mapped_column(
        ForeignKey("invoice_reconciliation_batches.id", ondelete="SET NULL"), nullable=True
    )
    external_fingerprint: Mapped[str] = mapped_column(String(64), default="", server_default="", nullable=False)
    remarks: Mapped[str] = mapped_column(String(1000), default="", server_default="", nullable=False)
    revision: Mapped[int] = mapped_column(Integer, default=0, server_default="0", nullable=False)


class InvoicePaymentAllocation(Base):
    """Many-to-many allocation linking a payment transaction to a canonical invoice."""

    __tablename__ = "invoice_payment_allocations"
    __table_args__ = (
        CheckConstraint("allocated_amount > 0", name="ck_inv_pay_alloc_pos"),
        CheckConstraint("status IN ('active', 'reversed')", name="ck_inv_pay_alloc_status"),
        Index("ix_inv_pay_alloc_payment", "payment_id", "status"),
        Index("ix_inv_pay_alloc_invoice", "canonical_invoice_id", "status"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    organization_id: Mapped[str] = mapped_column(ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True)
    payment_id: Mapped[str] = mapped_column(ForeignKey("invoice_payments.id", ondelete="RESTRICT"), nullable=False)
    canonical_invoice_id: Mapped[str] = mapped_column(ForeignKey("invoice_records.id", ondelete="RESTRICT"), nullable=False)
    obligation_id: Mapped[str | None] = mapped_column(
        ForeignKey("invoice_settlement_obligations.id", ondelete="SET NULL"), nullable=True
    )
    currency_code: Mapped[str] = mapped_column(String(10), nullable=False)
    allocated_amount: Mapped[Decimal] = mapped_column(Numeric(28, DECIMAL_PLACES), nullable=False)
    fx_rate_applied: Mapped[Decimal | None] = mapped_column(Numeric(28, DECIMAL_PLACES), nullable=True)
    obligation_equivalent_amount: Mapped[Decimal | None] = mapped_column(Numeric(28, DECIMAL_PLACES), nullable=True)
    status: Mapped[str] = mapped_column(String(20), default="active", server_default="active", nullable=False)
    reversed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    reversed_by: Mapped[str] = mapped_column(String(160), default="", server_default="", nullable=False)
    reversal_reason: Mapped[str] = mapped_column(String(500), default="", server_default="", nullable=False)
    is_overallocation_override: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false", nullable=False)
    remarks: Mapped[str] = mapped_column(String(500), default="", server_default="", nullable=False)
    created_by_user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_by: Mapped[str] = mapped_column(String(160), default="", server_default="", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now, nullable=False)


class InvoiceAdjustment(InvoiceRecord):
    """Signed settlement adjustment (credit note, debit note, retention, write-off).

    Convention: negative ``signed_amount`` REDUCES the net payable obligation;
    positive ``signed_amount`` INCREASES it. Only ``approved`` adjustments are
    included in outstanding calculations.
    """

    __tablename__ = "invoice_adjustments"
    __table_args__ = (
        UniqueConstraint("organization_id", "adjustment_number", name="uq_inv_adj_org_num"),
        CheckConstraint(_in("adjustment_type", ADJUSTMENT_TYPES), name="ck_inv_adj_type"),
        CheckConstraint(_in("status", ADJUSTMENT_STATUSES), name="ck_inv_adj_status"),
        Index("ix_inv_adj_org_inv", "organization_id", "canonical_invoice_id", "status"),
    )

    adjustment_number: Mapped[str] = mapped_column(String(60), nullable=False)
    canonical_invoice_id: Mapped[str] = mapped_column(ForeignKey("invoice_records.id", ondelete="RESTRICT"), nullable=False)
    obligation_id: Mapped[str | None] = mapped_column(
        ForeignKey("invoice_settlement_obligations.id", ondelete="SET NULL"), nullable=True
    )
    adjustment_type: Mapped[str] = mapped_column(String(30), nullable=False)
    currency_code: Mapped[str] = mapped_column(String(10), nullable=False)
    signed_amount: Mapped[Decimal] = mapped_column(Numeric(28, DECIMAL_PLACES), nullable=False)
    adjustment_date: Mapped[date] = mapped_column(Date, nullable=False)
    reference_number: Mapped[str] = mapped_column(String(150), default="", server_default="", nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="pending", server_default="pending", nullable=False)
    created_by_user_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    approved_by_user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    approved_by_name: Mapped[str] = mapped_column(String(160), default="", server_default="", nullable=False)
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    reversed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    reversed_by: Mapped[str] = mapped_column(String(160), default="", server_default="", nullable=False)
    reversal_reason: Mapped[str] = mapped_column(String(500), default="", server_default="", nullable=False)
    attachment_id: Mapped[str | None] = mapped_column(ForeignKey("invoice_attachments.id", ondelete="SET NULL"), nullable=True)
    reason: Mapped[str] = mapped_column(String(1000), default="", server_default="", nullable=False)


class InvoiceReconciliationRow(Base):
    """Individual staged, normalized and matched row in an Epicor reconciliation batch."""

    __tablename__ = "invoice_reconciliation_rows"
    __table_args__ = (
        CheckConstraint(_in("match_status", RECON_MATCH_STATUSES), name="ck_inv_recon_row_match"),
        CheckConstraint(_in("review_decision", RECON_REVIEW_DECISIONS), name="ck_inv_recon_row_decision"),
        Index("ix_inv_recon_row_batch", "batch_id", "row_number"),
        Index("ix_inv_recon_row_org_fp", "organization_id", "row_fingerprint"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    organization_id: Mapped[str] = mapped_column(ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True)
    batch_id: Mapped[str] = mapped_column(ForeignKey("invoice_reconciliation_batches.id", ondelete="CASCADE"), nullable=False)
    row_number: Mapped[int] = mapped_column(Integer, nullable=False)
    row_fingerprint: Mapped[str] = mapped_column(String(64), default="", server_default="", nullable=False)

    # Raw string columns captured from mapped source cells
    raw_ap_ref: Mapped[str] = mapped_column(String(150), default="", server_default="", nullable=False)
    raw_invoice_number: Mapped[str] = mapped_column(String(150), default="", server_default="", nullable=False)
    raw_vendor_code: Mapped[str] = mapped_column(String(100), default="", server_default="", nullable=False)
    raw_vendor_name: Mapped[str] = mapped_column(String(200), default="", server_default="", nullable=False)
    raw_invoice_date: Mapped[str] = mapped_column(String(50), default="", server_default="", nullable=False)
    raw_currency: Mapped[str] = mapped_column(String(20), default="", server_default="", nullable=False)
    raw_invoice_amount: Mapped[str] = mapped_column(String(60), default="", server_default="", nullable=False)
    raw_status: Mapped[str] = mapped_column(String(80), default="", server_default="", nullable=False)
    raw_registered_date: Mapped[str] = mapped_column(String(50), default="", server_default="", nullable=False)
    raw_approved_date: Mapped[str] = mapped_column(String(50), default="", server_default="", nullable=False)
    raw_payment_ref: Mapped[str] = mapped_column(String(150), default="", server_default="", nullable=False)
    raw_payment_date: Mapped[str] = mapped_column(String(50), default="", server_default="", nullable=False)
    raw_paid_amount: Mapped[str] = mapped_column(String(60), default="", server_default="", nullable=False)
    raw_payment_currency: Mapped[str] = mapped_column(String(20), default="", server_default="", nullable=False)
    raw_scheduled_date: Mapped[str] = mapped_column(String(50), default="", server_default="", nullable=False)
    raw_company: Mapped[str] = mapped_column(String(80), default="", server_default="", nullable=False)
    raw_remarks: Mapped[str] = mapped_column(String(500), default="", server_default="", nullable=False)

    # Parsed / normalized fields
    norm_invoice_number: Mapped[str] = mapped_column(String(120), default="", server_default="", nullable=False)
    parsed_invoice_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    parsed_currency: Mapped[str] = mapped_column(String(10), default="", server_default="", nullable=False)
    parsed_invoice_amount: Mapped[Decimal | None] = mapped_column(Numeric(28, DECIMAL_PLACES), nullable=True)
    parsed_registered_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    parsed_approved_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    parsed_payment_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    parsed_paid_amount: Mapped[Decimal | None] = mapped_column(Numeric(28, DECIMAL_PLACES), nullable=True)
    parsed_scheduled_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    normalized_status: Mapped[str] = mapped_column(String(30), default="", server_default="", nullable=False)

    # Validation, matching, conflicts & review decision
    validation_error: Mapped[str] = mapped_column(String(500), default="", server_default="", nullable=False)
    match_status: Mapped[str] = mapped_column(String(30), default="valid_unmatched", server_default="valid_unmatched", nullable=False)
    matched_invoice_id: Mapped[str | None] = mapped_column(ForeignKey("invoice_records.id", ondelete="SET NULL"), nullable=True)
    match_method: Mapped[str] = mapped_column(String(60), default="", server_default="", nullable=False)
    candidate_invoice_ids: Mapped[str] = mapped_column(String(500), default="", server_default="", nullable=False)
    conflict_codes: Mapped[str] = mapped_column(String(300), default="", server_default="", nullable=False)
    conflict_detail: Mapped[str] = mapped_column(String(1000), default="", server_default="", nullable=False)
    review_decision: Mapped[str] = mapped_column(String(20), default="pending", server_default="pending", nullable=False)
    reviewed_by: Mapped[str] = mapped_column(String(160), default="", server_default="", nullable=False)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    applied_action: Mapped[str] = mapped_column(String(200), default="", server_default="", nullable=False)
    applied_payment_id: Mapped[str | None] = mapped_column(ForeignKey("invoice_payments.id", ondelete="SET NULL"), nullable=True)
    applied_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class InvoiceException(InvoiceRecord):
    """Exception, dispute or hold raised against a canonical invoice."""

    __tablename__ = "invoice_exceptions"
    __table_args__ = (
        UniqueConstraint("organization_id", "exception_number", name="uq_inv_exc_org_num"),
        CheckConstraint(_in("category", EXCEPTION_CATEGORIES), name="ck_inv_exc_category"),
        CheckConstraint(_in("severity", EXCEPTION_SEVERITIES), name="ck_inv_exc_severity"),
        CheckConstraint(_in("status", EXCEPTION_RECORD_STATUSES), name="ck_inv_exc_status"),
        Index("ix_inv_exc_org_inv_status", "organization_id", "canonical_invoice_id", "status"),
    )

    exception_number: Mapped[str] = mapped_column(String(60), nullable=False)
    canonical_invoice_id: Mapped[str] = mapped_column(ForeignKey("invoice_records.id", ondelete="CASCADE"), nullable=False)
    category: Mapped[str] = mapped_column(String(40), nullable=False)
    severity: Mapped[str] = mapped_column(String(20), default="medium", server_default="medium", nullable=False)
    is_blocking: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true", nullable=False)
    blocks_idvs_create: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true", nullable=False)
    blocks_accounts_submit: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true", nullable=False)
    blocks_payment: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false", nullable=False)
    blocks_closure: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true", nullable=False)
    pauses_sla: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false", nullable=False)
    status: Mapped[str] = mapped_column(String(30), default="open", server_default="open", nullable=False)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str] = mapped_column(String(2000), default="", server_default="", nullable=False)
    raised_by_user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    raised_by_name: Mapped[str] = mapped_column(String(160), default="", server_default="", nullable=False)
    raised_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now, nullable=False)
    assigned_user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    assigned_user_name: Mapped[str] = mapped_column(String(160), default="", server_default="", nullable=False)
    target_resolution_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    resolution_remarks: Mapped[str] = mapped_column(String(2000), default="", server_default="", nullable=False)
    resolved_by_user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    resolved_by_name: Mapped[str] = mapped_column(String(160), default="", server_default="", nullable=False)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    attachment_id: Mapped[str | None] = mapped_column(ForeignKey("invoice_attachments.id", ondelete="SET NULL"), nullable=True)


class InvoiceSlaRule(InvoiceRecord):
    """Workspace-configurable SLA rule per lifecycle stage (no hardcoded durations)."""

    __tablename__ = "invoice_sla_rules"
    __table_args__ = (
        UniqueConstraint("organization_id", "stage_key", name="uq_inv_sla_org_stage"),
        CheckConstraint(_in("stage_key", SLA_STAGE_KEYS), name="ck_inv_sla_stage"),
        CheckConstraint(_in("day_basis", SLA_DAY_BASES), name="ck_inv_sla_basis"),
        CheckConstraint("target_days IS NULL OR target_days >= 0", name="ck_inv_sla_target"),
        CheckConstraint("warning_days IS NULL OR warning_days >= 0", name="ck_inv_sla_warning"),
        CheckConstraint("escalation_days IS NULL OR escalation_days >= 0", name="ck_inv_sla_escalation"),
    )

    stage_key: Mapped[str] = mapped_column(String(40), nullable=False)
    label: Mapped[str] = mapped_column(String(120), nullable=False)
    target_days: Mapped[int | None] = mapped_column(Integer, nullable=True)
    warning_days: Mapped[int | None] = mapped_column(Integer, nullable=True)
    escalation_days: Mapped[int | None] = mapped_column(Integer, nullable=True)
    day_basis: Mapped[str] = mapped_column(String(20), default="working", server_default="working", nullable=False)
    pause_on_hold: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true", nullable=False)
    reminder_cooldown_hours: Mapped[int] = mapped_column(Integer, default=24, server_default="24", nullable=False)
    escalate_to_permission: Mapped[str] = mapped_column(String(100), default="", server_default="", nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false", nullable=False)
    description: Mapped[str] = mapped_column(String(500), default="", server_default="", nullable=False)


class InvoiceHoliday(InvoiceRecord):
    """Non-working holiday dates for working-day SLA calculations."""

    __tablename__ = "invoice_holidays"
    __table_args__ = (
        UniqueConstraint("organization_id", "holiday_date", name="uq_inv_holiday_org_date"),
    )

    holiday_date: Mapped[date] = mapped_column(Date, nullable=False)
    name: Mapped[str] = mapped_column(String(150), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true", nullable=False)


class InvoiceFollowup(InvoiceRecord):
    """Follow-up task or SLA reminder attached to a canonical invoice."""

    __tablename__ = "invoice_followups"
    __table_args__ = (
        UniqueConstraint("organization_id", "followup_number", name="uq_inv_followup_org_num"),
        CheckConstraint(_in("followup_type", FOLLOWUP_TYPES), name="ck_inv_followup_type"),
        CheckConstraint(_in("priority", PRIORITIES), name="ck_inv_followup_priority"),
        CheckConstraint(_in("status", FOLLOWUP_STATUSES), name="ck_inv_followup_status"),
        Index("ix_inv_followup_org_assigned", "organization_id", "assigned_user_id", "status"),
        Index("ix_inv_followup_org_inv", "organization_id", "canonical_invoice_id", "status"),
        Index("ix_inv_followup_dedupe", "organization_id", "dedupe_key"),
    )

    followup_number: Mapped[str] = mapped_column(String(60), nullable=False)
    canonical_invoice_id: Mapped[str] = mapped_column(ForeignKey("invoice_records.id", ondelete="CASCADE"), nullable=False)
    followup_type: Mapped[str] = mapped_column(String(30), default="general", server_default="general", nullable=False)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    notes: Mapped[str] = mapped_column(String(2000), default="", server_default="", nullable=False)
    priority: Mapped[str] = mapped_column(String(20), default="normal", server_default="normal", nullable=False)
    assigned_user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    assigned_user_name: Mapped[str] = mapped_column(String(160), default="", server_default="", nullable=False)
    assigned_team: Mapped[str] = mapped_column(String(120), default="", server_default="", nullable=False)
    due_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    status: Mapped[str] = mapped_column(String(20), default="open", server_default="open", nullable=False)
    completion_evidence: Mapped[str] = mapped_column(String(1000), default="", server_default="", nullable=False)
    completed_by_user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    dedupe_key: Mapped[str] = mapped_column(String(200), default="", server_default="", nullable=False)
    workflow_task_id: Mapped[str | None] = mapped_column(ForeignKey("workflow_tasks.id", ondelete="SET NULL"), nullable=True)
    last_reminded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class InvoiceWorkspaceSettings(Base):
    """Per-organization configurable rules for duplicate detection, due-soon and obligations."""

    __tablename__ = "invoice_workspace_settings"
    __table_args__ = (
        UniqueConstraint("organization_id", name="uq_inv_ws_settings_org"),
        CheckConstraint("default_obligation_basis IN ('net_payable', 'adjusted_verified')", name="ck_inv_ws_oblig_basis"),
        CheckConstraint("due_soon_days >= 0 AND due_soon_days <= 365", name="ck_inv_ws_due_soon"),
        CheckConstraint("stale_update_days >= 1 AND stale_update_days <= 365", name="ck_inv_ws_stale"),
        CheckConstraint("dup_date_window_days >= 0 AND dup_date_window_days <= 90", name="ck_inv_ws_dup_win"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    organization_id: Mapped[str] = mapped_column(ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True)
    default_obligation_basis: Mapped[str] = mapped_column(String(30), default="net_payable", server_default="net_payable", nullable=False)
    due_soon_days: Mapped[int] = mapped_column(Integer, default=7, server_default="7", nullable=False)
    stale_update_days: Mapped[int] = mapped_column(Integer, default=14, server_default="14", nullable=False)
    require_screening_before_idvs: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true", nullable=False)
    require_required_docs_before_idvs: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false", nullable=False)
    dup_check_invoice_number: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true", nullable=False)
    dup_check_amount_date: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true", nullable=False)
    dup_check_po_amount: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true", nullable=False)
    dup_check_file_hash: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true", nullable=False)
    dup_date_window_days: Mapped[int] = mapped_column(Integer, default=3, server_default="3", nullable=False)
    reporting_currency: Mapped[str] = mapped_column(String(10), default="", server_default="", nullable=False)
    fx_policy_note: Mapped[str] = mapped_column(String(500), default="", server_default="", nullable=False)
    weekend_days: Mapped[str] = mapped_column(String(20), default="sat,sun", server_default="sat,sun", nullable=False)
    updated_by: Mapped[str] = mapped_column(String(255), default="", server_default="", nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now, onupdate=now, nullable=False)


class InvoiceSavedView(Base):
    """Saved filter, sort and column-visibility view for Invoice Register / Inbox (column-wise)."""

    __tablename__ = "invoice_saved_views"
    __table_args__ = (
        CheckConstraint("scope IN ('register', 'inbox')", name="ck_inv_saved_view_scope"),
        CheckConstraint("sort_dir IN ('asc', 'desc')", name="ck_inv_saved_view_sort_dir"),
        Index("ix_inv_saved_view_org_scope", "organization_id", "scope", "user_id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    organization_id: Mapped[str] = mapped_column(ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True)
    user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=True)
    is_shared: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false", nullable=False)
    scope: Mapped[str] = mapped_column(String(20), default="register", server_default="register", nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    filter_search: Mapped[str] = mapped_column(String(200), default="", server_default="", nullable=False)
    filter_lifecycle_stage: Mapped[str] = mapped_column(String(40), default="", server_default="", nullable=False)
    filter_intake_status: Mapped[str] = mapped_column(String(30), default="", server_default="", nullable=False)
    filter_idvs_status: Mapped[str] = mapped_column(String(30), default="", server_default="", nullable=False)
    filter_accounts_status: Mapped[str] = mapped_column(String(30), default="", server_default="", nullable=False)
    filter_epicor_status: Mapped[str] = mapped_column(String(30), default="", server_default="", nullable=False)
    filter_payment_status: Mapped[str] = mapped_column(String(30), default="", server_default="", nullable=False)
    filter_exception_status: Mapped[str] = mapped_column(String(30), default="", server_default="", nullable=False)
    filter_reconciliation_status: Mapped[str] = mapped_column(String(30), default="", server_default="", nullable=False)
    filter_due_status: Mapped[str] = mapped_column(String(30), default="", server_default="", nullable=False)
    filter_vendor_id: Mapped[str] = mapped_column(String(36), default="", server_default="", nullable=False)
    filter_currency: Mapped[str] = mapped_column(String(10), default="", server_default="", nullable=False)
    filter_block_id: Mapped[str] = mapped_column(String(36), default="", server_default="", nullable=False)
    filter_rig_id: Mapped[str] = mapped_column(String(36), default="", server_default="", nullable=False)
    filter_well_id: Mapped[str] = mapped_column(String(36), default="", server_default="", nullable=False)
    filter_assigned_user_id: Mapped[str] = mapped_column(String(36), default="", server_default="", nullable=False)
    filter_date_field: Mapped[str] = mapped_column(String(30), default="", server_default="", nullable=False)
    filter_date_from: Mapped[date | None] = mapped_column(Date, nullable=True)
    filter_date_to: Mapped[date | None] = mapped_column(Date, nullable=True)
    filter_on_hold: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    filter_overdue: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    sort_by: Mapped[str] = mapped_column(String(40), default="receipt_date", server_default="receipt_date", nullable=False)
    sort_dir: Mapped[str] = mapped_column(String(4), default="desc", server_default="desc", nullable=False)
    hidden_columns: Mapped[str] = mapped_column(String(1000), default="", server_default="", nullable=False)
    pinned_columns: Mapped[str] = mapped_column(String(500), default="", server_default="", nullable=False)
    is_default: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now, onupdate=now, nullable=False)
