"""Strict Pydantic v2 request/response contracts for Enterprise Invoice Management.

Every input schema sets ``extra="forbid"`` to reject unknown fields (mass
assignment protection). Every monetary decimal uses ``Decimal3`` /
``plain_decimal`` so no scientific notation (``1E+2`` / ``0E-3``) is emitted.
"""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, PlainSerializer, field_validator

from app.core.precision import Decimal3, plain_decimal

PlainDecimal = Annotated[
    Decimal,
    PlainSerializer(lambda v: plain_decimal(v), return_type=str, when_used="json"),
]
OptPlainDecimal = Annotated[
    Decimal | None,
    PlainSerializer(lambda v: None if v is None else plain_decimal(v), return_type=str | None, when_used="json"),
]


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")

    @field_validator("*", mode="before")
    @classmethod
    def _strip_strings(cls, value: Any) -> Any:
        return value.strip() if isinstance(value, str) else value


def _upper_opt(value: str | None) -> str:
    return (value or "").strip().upper()


# ---------------------------------------------------------------------------
# Workspace settings, SLA rules, holidays & saved views
# ---------------------------------------------------------------------------


class WorkspaceSettingsIn(_Strict):
    default_obligation_basis: Literal["net_payable", "adjusted_verified"] = "net_payable"
    due_soon_days: int = Field(default=7, ge=0, le=365)
    stale_update_days: int = Field(default=14, ge=1, le=365)
    require_screening_before_idvs: bool = True
    require_required_docs_before_idvs: bool = False
    dup_check_invoice_number: bool = True
    dup_check_amount_date: bool = True
    dup_check_po_amount: bool = True
    dup_check_file_hash: bool = True
    dup_date_window_days: int = Field(default=3, ge=0, le=90)
    reporting_currency: str = Field(default="", max_length=10)
    fx_policy_note: str = Field(default="", max_length=500)
    weekend_days: str = Field(default="sat,sun", max_length=20)

    @field_validator("reporting_currency")
    @classmethod
    def _uc(cls, v: str) -> str:
        return v.upper()


class WorkspaceSettingsOut(_Strict):
    default_obligation_basis: str
    due_soon_days: int
    stale_update_days: int
    require_screening_before_idvs: bool
    require_required_docs_before_idvs: bool
    dup_check_invoice_number: bool
    dup_check_amount_date: bool
    dup_check_po_amount: bool
    dup_check_file_hash: bool
    dup_date_window_days: int
    reporting_currency: str
    fx_policy_note: str
    weekend_days: str
    updated_by: str
    updated_at: datetime | None = None


class SlaRuleIn(_Strict):
    stage_key: Literal[
        "screening", "missing_documents", "idvs_preparation", "idvs_checking",
        "idvs_verification", "idvs_approval", "accounts_acknowledgement",
        "epicor_registration", "epicor_approval", "payment_followup", "stale_update",
    ]
    label: str = Field(min_length=1, max_length=120)
    target_days: int | None = Field(default=None, ge=0, le=365)
    warning_days: int | None = Field(default=None, ge=0, le=365)
    escalation_days: int | None = Field(default=None, ge=0, le=365)
    day_basis: Literal["calendar", "working"] = "working"
    pause_on_hold: bool = True
    reminder_cooldown_hours: int = Field(default=24, ge=1, le=720)
    escalate_to_permission: str = Field(default="", max_length=100)
    is_active: bool = False
    description: str = Field(default="", max_length=500)


class SlaRuleOut(_Strict):
    id: str
    stage_key: str
    label: str
    target_days: int | None
    warning_days: int | None
    escalation_days: int | None
    day_basis: str
    pause_on_hold: bool
    reminder_cooldown_hours: int
    escalate_to_permission: str
    is_active: bool
    description: str
    updated_at: datetime


class HolidayIn(_Strict):
    holiday_date: date
    name: str = Field(min_length=1, max_length=150)
    is_active: bool = True


class HolidayOut(_Strict):
    id: str
    holiday_date: date
    name: str
    is_active: bool


class SavedViewIn(_Strict):
    scope: Literal["register", "inbox"] = "register"
    name: str = Field(min_length=1, max_length=120)
    is_shared: bool = False
    filter_search: str = Field(default="", max_length=200)
    filter_lifecycle_stage: str = Field(default="", max_length=40)
    filter_intake_status: str = Field(default="", max_length=30)
    filter_idvs_status: str = Field(default="", max_length=30)
    filter_accounts_status: str = Field(default="", max_length=30)
    filter_epicor_status: str = Field(default="", max_length=30)
    filter_payment_status: str = Field(default="", max_length=30)
    filter_exception_status: str = Field(default="", max_length=30)
    filter_reconciliation_status: str = Field(default="", max_length=30)
    filter_due_status: str = Field(default="", max_length=30)
    filter_vendor_id: str = Field(default="", max_length=36)
    filter_currency: str = Field(default="", max_length=10)
    filter_block_id: str = Field(default="", max_length=36)
    filter_rig_id: str = Field(default="", max_length=36)
    filter_well_id: str = Field(default="", max_length=36)
    filter_assigned_user_id: str = Field(default="", max_length=36)
    filter_date_field: str = Field(default="", max_length=30)
    filter_date_from: date | None = None
    filter_date_to: date | None = None
    filter_on_hold: bool | None = None
    filter_overdue: bool | None = None
    sort_by: str = Field(default="receipt_date", max_length=40)
    sort_dir: Literal["asc", "desc"] = "desc"
    hidden_columns: str = Field(default="", max_length=1000)
    pinned_columns: str = Field(default="", max_length=500)
    is_default: bool = False


class SavedViewOut(SavedViewIn):
    id: str
    user_id: str | None
    created_at: datetime
    updated_at: datetime


# ---------------------------------------------------------------------------
# Duplicate detection
# ---------------------------------------------------------------------------


class DuplicateCheckIn(_Strict):
    vendor_id: str | None = None
    invoice_number: str = Field(default="", max_length=120)
    invoice_date: date | None = None
    original_amount: Decimal3 | None = Field(default=None, ge=0)
    currency_code: str = Field(default="", max_length=10)
    order_id: str | None = None
    file_sha256: str = Field(default="", max_length=64)
    exclude_invoice_id: str | None = None


class DuplicateMatchOut(_Strict):
    invoice_id: str
    tracking_number: str
    invoice_number: str
    vendor_name: str
    invoice_date: date | None
    currency_code: str
    original_amount: OptPlainDecimal
    intake_status: str
    match_type: Literal["exact", "potential"]
    reasons: list[str]


class DuplicateCheckOut(_Strict):
    has_exact: bool
    has_potential: bool
    matches: list[DuplicateMatchOut]


# ---------------------------------------------------------------------------
# Canonical Invoice (Inbox registration, edit, screening, register, detail)
# ---------------------------------------------------------------------------


class OperationalAllocationIn(_Strict):
    block_id: str | None = None
    rig_id: str | None = None
    well_id: str | None = None
    afe_id: str | None = None
    cost_centre: str = Field(default="", max_length=100)
    project: str = Field(default="", max_length=150)
    allocation_percent: Decimal3 = Field(ge=0, le=100)
    allocated_amount: Decimal3 | None = Field(default=None, ge=0)
    currency_code: str = Field(default="", max_length=10)
    notes: str = Field(default="", max_length=500)


class OperationalAllocationOut(_Strict):
    id: str
    block_id: str | None
    block_name: str = ""
    rig_id: str | None
    rig_name: str = ""
    well_id: str | None
    well_name: str = ""
    afe_id: str | None
    afe_code: str = ""
    cost_centre: str
    project: str
    allocation_percent: PlainDecimal
    allocated_amount: OptPlainDecimal
    currency_code: str
    notes: str
    sort_order: int


class DocumentChecklistItemIn(_Strict):
    document_type: Literal[
        "original_invoice", "po_so", "service_completion", "delivery_note",
        "timesheet", "job_ticket", "accounts_ack", "epicor_evidence",
        "payment_advice", "credit_note", "correspondence", "other",
    ]
    is_required: bool = False
    status: Literal["pending", "received", "missing", "not_applicable", "verified"] = "pending"
    attachment_id: str | None = None
    remarks: str = Field(default="", max_length=500)


class DocumentChecklistItemOut(_Strict):
    id: str
    document_type: str
    is_required: bool
    status: str
    attachment_id: str | None
    remarks: str
    updated_by: str
    updated_at: datetime


class CanonicalInvoiceCreateIn(_Strict):
    """Partial-intake registration: only minimal tracking info is required at receipt."""

    invoice_number: str = Field(default="", max_length=120)
    invoice_date: date | None = None
    receipt_date: date | None = None
    receipt_time: str = Field(default="", max_length=10)
    receipt_method: Literal[
        "email", "portal", "hard_copy", "courier", "hand_delivered", "direct_idvs", "import", "other"
    ] = "email"
    received_by: str = Field(default="", max_length=160)
    vendor_id: str | None = None
    vendor_name_fallback: str = Field(default="", max_length=200)
    order_id: str | None = None
    contract_reference: str = Field(default="", max_length=120)
    company_name: str = Field(default="", max_length=200)
    department: str = Field(default="", max_length=150)
    project: str = Field(default="", max_length=150)
    cost_centre: str = Field(default="", max_length=100)
    service_category: str = Field(default="", max_length=150)
    block_id: str | None = None
    rig_id: str | None = None
    well_id: str | None = None
    afe_id: str | None = None
    location_id: str | None = None
    description_category_id: str | None = None
    service_description: str = Field(default="", max_length=500)
    service_from: date | None = None
    service_to: date | None = None
    currency_code: str = Field(default="", max_length=10)
    original_amount: Decimal3 | None = Field(default=None, ge=0)
    estimated_tax_amount: Decimal3 | None = Field(default=None, ge=0)
    payment_term_id: str | None = None
    payment_tenure_days: int | None = Field(default=None, ge=0, le=3650)
    due_date: date | None = None
    due_date_confirmed: bool = False
    due_date_source: str = Field(default="", max_length=40)
    priority: Literal["low", "normal", "high", "critical"] = "normal"
    assigned_user_id: str | None = None
    assigned_team: str = Field(default="", max_length=120)
    coordinator_user_id: str | None = None
    source_reference: str = Field(default="", max_length=200)
    missing_doc_notes: str = Field(default="", max_length=1000)
    remarks: str = Field(default="", max_length=2000)
    next_follow_up_date: date | None = None
    pending_action: str = Field(default="", max_length=200)
    override_duplicate: bool = False
    duplicate_override_reason: str = Field(default="", max_length=500)
    idempotency_key: str = Field(default="", max_length=120)
    initial_checklist: list[DocumentChecklistItemIn] = Field(default_factory=list, max_length=20)
    operational_allocations: list[OperationalAllocationIn] = Field(default_factory=list, max_length=50)

    @field_validator("currency_code")
    @classmethod
    def _uc(cls, v: str) -> str:
        return v.upper()


class CanonicalInvoiceUpdateIn(_Strict):
    invoice_number: str | None = Field(default=None, max_length=120)
    invoice_date: date | None = None
    receipt_date: date | None = None
    receipt_time: str | None = Field(default=None, max_length=10)
    receipt_method: Literal[
        "email", "portal", "hard_copy", "courier", "hand_delivered", "direct_idvs", "import", "other"
    ] | None = None
    received_by: str | None = Field(default=None, max_length=160)
    vendor_id: str | None = None
    order_id: str | None = None
    contract_reference: str | None = Field(default=None, max_length=120)
    company_name: str | None = Field(default=None, max_length=200)
    department: str | None = Field(default=None, max_length=150)
    project: str | None = Field(default=None, max_length=150)
    cost_centre: str | None = Field(default=None, max_length=100)
    service_category: str | None = Field(default=None, max_length=150)
    block_id: str | None = None
    rig_id: str | None = None
    well_id: str | None = None
    afe_id: str | None = None
    location_id: str | None = None
    description_category_id: str | None = None
    service_description: str | None = Field(default=None, max_length=500)
    service_from: date | None = None
    service_to: date | None = None
    currency_code: str | None = Field(default=None, max_length=10)
    original_amount: Decimal3 | None = Field(default=None, ge=0)
    estimated_tax_amount: Decimal3 | None = Field(default=None, ge=0)
    payment_term_id: str | None = None
    payment_tenure_days: int | None = Field(default=None, ge=0, le=3650)
    due_date: date | None = None
    due_date_confirmed: bool | None = None
    due_date_source: str | None = Field(default=None, max_length=40)
    priority: Literal["low", "normal", "high", "critical"] | None = None
    assigned_user_id: str | None = None
    assigned_team: str | None = Field(default=None, max_length=120)
    coordinator_user_id: str | None = None
    source_reference: str | None = Field(default=None, max_length=200)
    missing_doc_notes: str | None = Field(default=None, max_length=1000)
    remarks: str | None = Field(default=None, max_length=2000)
    next_follow_up_date: date | None = None
    pending_action: str | None = Field(default=None, max_length=200)
    expected_revision: int | None = None

    @field_validator("currency_code")
    @classmethod
    def _uc(cls, v: str | None) -> str | None:
        return v.upper() if isinstance(v, str) else v


class IntakeTransitionIn(_Strict):
    target_status: Literal[
        "screening_pending", "missing_information", "missing_documents",
        "under_clarification", "validated", "ready_for_idvs", "rejected", "cancelled",
    ]
    remarks: str = Field(default="", max_length=1000)
    missing_doc_notes: str | None = Field(default=None, max_length=1000)


class AssignInvoiceIn(_Strict):
    assigned_user_id: str | None = None
    assigned_team: str = Field(default="", max_length=120)
    coordinator_user_id: str | None = None
    pending_action: str | None = Field(default=None, max_length=200)
    next_follow_up_date: date | None = None
    remarks: str = Field(default="", max_length=500)


class HoldActionIn(_Strict):
    reason: str = Field(min_length=3, max_length=500)
    pauses_sla: bool = True
    blocks_idvs_create: bool = True
    blocks_accounts_submit: bool = True
    blocks_payment: bool = True


class ReleaseHoldIn(_Strict):
    remarks: str = Field(min_length=2, max_length=500)


class DuplicateFlagIn(_Strict):
    duplicate_status: Literal["none", "potential", "exact_override", "confirmed_duplicate"]
    duplicate_of_id: str | None = None
    reason: str = Field(default="", max_length=500)


class CreateIdvsFromInvoiceIn(_Strict):
    """Optional overrides when converting a canonical invoice to a linked IDVS draft."""

    location_id: str | None = None
    idvs_date: date | None = None
    payment_term_id: str | None = None
    payment_tenure_days: int | None = Field(default=None, ge=0, le=3650)
    remarks: str = Field(default="", max_length=1000)
    idempotency_key: str = Field(default="", max_length=120)


class CreateIdvsFromInvoiceOut(_Strict):
    canonical_invoice_id: str
    idvs_id: str
    idvs_number: str
    editor_route: str
    already_existed: bool


class CancelIdvsDraftIn(_Strict):
    idvs_id: str | None = None
    reason: str = Field(min_length=3, max_length=500)


class IdvsExemptIn(_Strict):
    reason: str = Field(min_length=3, max_length=500)
    hand_over_now: bool = True
    confirm_obligation_from_original: bool = False


class CloseInvoiceIn(_Strict):
    remarks: str = Field(min_length=2, max_length=1000)
    allow_legacy_reconciled_override: bool = False


class BulkAssignIn(_Strict):
    ids: list[str] = Field(min_length=1, max_length=200)
    assigned_user_id: str | None = None
    assigned_team: str = Field(default="", max_length=120)


# ---------------------------------------------------------------------------
# Financial balance summaries & canonical invoice output
# ---------------------------------------------------------------------------


class CurrencyBalanceOut(_Strict):
    currency_code: str
    obligation_amount: PlainDecimal
    obligation_status: str = ""
    obligation_basis: str = ""
    verified_paid_amount: PlainDecimal
    unverified_paid_amount: PlainDecimal
    approved_adjustments: PlainDecimal
    outstanding_amount: PlainDecimal


class LinkedIdvsOut(_Strict):
    id: str
    idvs_number: str
    idvs_date: date
    is_active_idvs: bool
    status: str
    approval_status: str
    currency_code: str
    invoice_total: PlainDecimal
    verified_total: PlainDecimal
    adjusted_verified_amount: PlainDecimal
    net_payable_amount: PlainDecimal
    paid_date: date | None
    payment_reference: str
    cancelled_at: datetime | None
    cancelled_by: str
    cancellation_reason: str
    created_at: datetime
    editor_route: str
    view_route: str


class LifecycleEventOut(_Strict):
    id: str
    category: str
    event_type: str
    from_state: str
    to_state: str
    summary: str
    details: str
    reference_code: str
    idvs_id: str | None
    actor_name: str
    created_at: datetime


class CanonicalInvoiceSummaryOut(_Strict):
    id: str
    tracking_number: str
    invoice_number: str
    invoice_date: date | None
    receipt_date: date | None
    receipt_method: str
    vendor_id: str | None
    vendor_code: str
    vendor_name: str
    order_id: str | None
    order_number: str
    contract_reference: str
    company_name: str
    department: str
    project: str
    cost_centre: str
    service_category: str
    block_id: str | None
    block_name: str = ""
    rig_id: str | None
    rig_name: str = ""
    well_id: str | None
    well_name: str = ""
    location_id: str | None
    service_description: str
    currency_code: str
    original_amount: OptPlainDecimal
    estimated_tax_amount: OptPlainDecimal
    due_date: date | None
    due_date_confirmed: bool
    due_status: str
    days_overdue: int | None
    days_since_receipt: int | None
    days_in_stage: int
    days_since_update: int
    priority: str
    assigned_user_id: str | None
    assigned_user_name: str
    assigned_team: str
    coordinator_name: str
    next_follow_up_date: date | None
    pending_action: str
    # Independent status dimensions + derived stage
    lifecycle_stage: str
    is_in_active_inbox: bool
    intake_status: str
    idvs_status: str
    accounts_status: str
    epicor_status: str
    payment_status: str
    exception_status: str
    reconciliation_status: str
    duplicate_status: str
    is_on_hold: bool
    idvs_exempt: bool
    is_closed: bool
    legacy_paid_date: date | None
    legacy_paid_unreconciled: bool
    backfilled_from_idvs: bool
    # Active IDVS snapshot
    active_idvs_id: str | None = None
    active_idvs_number: str = ""
    active_idvs_approval_status: str = ""
    active_idvs_milestone_status: str = ""
    idvs_created_at: datetime | None = None
    idvs_approved_at: datetime | None = None
    verified_amount: OptPlainDecimal = None
    net_payable_amount: OptPlainDecimal = None
    # Accounts & Epicor snapshot
    accounts_first_submitted_date: date | None = None
    epicor_ap_ref: str = ""
    epicor_registered_date: date | None = None
    epicor_approved_date: date | None = None
    epicor_provenance: str = "none"
    # Per-currency balances (never summed across currencies)
    balances: list[CurrencyBalanceOut] = Field(default_factory=list)
    last_payment_date: date | None = None
    # Counts & SLA
    attachment_count: int = 0
    open_exception_count: int = 0
    blocking_exception_count: int = 0
    open_followup_count: int = 0
    sla_state: str = "unconfigured"
    sla_stage_key: str | None = None
    sla_elapsed_days: int = 0
    sla_target_days: int | None = None
    sla_days_remaining: int | None = None
    revision: int
    is_deleted: bool
    last_activity_at: datetime
    created_at: datetime
    updated_at: datetime


class PaginatedInvoicesOut(_Strict):
    items: list[CanonicalInvoiceSummaryOut]
    total: int
    page: int
    page_size: int
    total_pages: int


class InboxQueueCountsOut(_Strict):
    all_incoming: int
    newly_received: int
    awaiting_screening: int
    missing_documents: int
    awaiting_clarification: int
    duplicate_review: int
    ready_for_idvs: int
    idvs_draft_created: int
    returned_for_correction: int
    on_hold: int
    rejected_or_cancelled: int
    transferred_to_processing: int
    my_assigned: int
    inbox_history: int


# ---------------------------------------------------------------------------
# Accounts & Epicor tracking
# ---------------------------------------------------------------------------


class AccountsEventIn(_Strict):
    event_type: Literal["submitted", "acknowledged", "returned", "resubmitted", "completed"]
    event_date: date
    submitted_by: str = Field(default="", max_length=160)
    submitted_to: str = Field(default="", max_length=160)
    submission_reference: str = Field(default="", max_length=150)
    submission_method: str = Field(default="", max_length=60)
    return_reason: str = Field(default="", max_length=1000)
    current_responsibility: str = Field(default="", max_length=160)
    next_follow_up_date: date | None = None
    attachment_id: str | None = None
    remarks: str = Field(default="", max_length=1000)


class AccountsEventOut(_Strict):
    id: str
    canonical_invoice_id: str
    event_type: str
    event_date: date
    submitted_by: str
    submitted_to: str
    submission_reference: str
    submission_method: str
    return_reason: str
    current_responsibility: str
    next_follow_up_date: date | None
    attachment_id: str | None
    remarks: str
    actor_name: str
    created_at: datetime


class EpicorManualUpdateIn(_Strict):
    epicor_status: Literal["not_registered", "registered", "pending_approval", "approved", "rejected", "cancelled"]
    provenance: Literal["reported", "verified_erp"] = "reported"
    epicor_company: str = Field(default="", max_length=80)
    epicor_supplier_code: str = Field(default="", max_length=80)
    epicor_ap_ref: str = Field(default="", max_length=120)
    registered_date: date | None = None
    approved_date: date | None = None
    payment_scheduled_date: date | None = None
    payment_ref: str = Field(default="", max_length=150)
    external_amount: Decimal3 | None = Field(default=None, ge=0)
    external_currency: str = Field(default="", max_length=10)
    source_description: str = Field(default="", max_length=200)
    attachment_id: str | None = None
    remarks: str = Field(default="", max_length=1000)

    @field_validator("external_currency")
    @classmethod
    def _uc(cls, v: str) -> str:
        return v.upper()


class EpicorEventOut(_Strict):
    id: str
    canonical_invoice_id: str
    reconciliation_batch_id: str | None
    event_type: str
    provenance: str
    epicor_company: str
    epicor_supplier_code: str
    epicor_ap_ref: str
    external_status: str
    external_amount: OptPlainDecimal
    external_currency: str
    external_paid_amount: OptPlainDecimal
    event_date: date | None
    source_description: str
    attachment_id: str | None
    remarks: str
    actor_name: str
    created_at: datetime


# ---------------------------------------------------------------------------
# Payments, Obligations & Adjustments
# ---------------------------------------------------------------------------


class ObligationUpsertIn(_Strict):
    canonical_invoice_id: str
    currency_code: str = Field(min_length=2, max_length=10)
    obligation_amount: Decimal3 = Field(ge=0)
    obligation_basis: Literal[
        "net_payable", "adjusted_verified", "payment_split", "original_invoice", "manual_confirmed"
    ] = "manual_confirmed"
    fx_rate_to_invoice: Decimal3 | None = Field(default=None, gt=0)
    confirm_now: bool = False
    remarks: str = Field(default="", max_length=500)

    @field_validator("currency_code")
    @classmethod
    def _uc(cls, v: str) -> str:
        return v.upper()


class ObligationOut(_Strict):
    id: str
    canonical_invoice_id: str
    tracking_number: str = ""
    invoice_number: str = ""
    vendor_name: str = ""
    currency_code: str
    obligation_amount: PlainDecimal
    obligation_basis: str
    source_idvs_id: str | None
    status: str
    confirmed_by_name: str
    confirmed_at: datetime | None
    fx_rate_to_invoice: OptPlainDecimal
    verified_paid_amount: PlainDecimal = Decimal("0.000")
    approved_adjustments: PlainDecimal = Decimal("0.000")
    outstanding_amount: PlainDecimal = Decimal("0.000")
    remarks: str
    updated_at: datetime


class PaymentAllocationLineIn(_Strict):
    canonical_invoice_id: str
    obligation_id: str | None = None
    allocated_amount: Decimal3 = Field(gt=0)
    fx_rate_applied: Decimal3 | None = Field(default=None, gt=0)
    override_overallocation: bool = False
    remarks: str = Field(default="", max_length=500)


class PaymentCreateIn(_Strict):
    vendor_id: str
    company_name: str = Field(default="", max_length=200)
    payment_reference: str = Field(min_length=1, max_length=150)
    epicor_payment_reference: str = Field(default="", max_length=150)
    payment_date: date
    currency_code: str = Field(min_length=2, max_length=10)
    gross_amount: Decimal3 = Field(gt=0)
    exchange_rate_to_base: Decimal3 | None = Field(default=None, gt=0)
    source: Literal["manual", "epicor_import", "bank_advice", "vendor_advice", "legacy_migration"] = "manual"
    attachment_id: str | None = None
    remarks: str = Field(default="", max_length=1000)
    allocations: list[PaymentAllocationLineIn] = Field(default_factory=list, max_length=100)

    @field_validator("currency_code")
    @classmethod
    def _uc(cls, v: str) -> str:
        return v.upper()


class PaymentAllocateIn(_Strict):
    allocations: list[PaymentAllocationLineIn] = Field(min_length=1, max_length=100)


class PaymentVerifyIn(_Strict):
    decision: Literal["verified", "rejected"]
    remarks: str = Field(default="", max_length=500)


class ReverseReasonIn(_Strict):
    reason: str = Field(min_length=3, max_length=500)


class PaymentAllocationOut(_Strict):
    id: str
    payment_id: str
    payment_number: str = ""
    payment_reference: str = ""
    payment_date: date | None = None
    payment_verification_status: str = ""
    canonical_invoice_id: str
    tracking_number: str = ""
    invoice_number: str = ""
    obligation_id: str | None
    currency_code: str
    allocated_amount: PlainDecimal
    fx_rate_applied: OptPlainDecimal
    obligation_equivalent_amount: OptPlainDecimal
    status: str
    reversed_at: datetime | None
    reversed_by: str
    reversal_reason: str
    is_overallocation_override: bool
    remarks: str
    created_by: str
    created_at: datetime


class PaymentOut(_Strict):
    id: str
    payment_number: str
    vendor_id: str
    vendor_code: str
    vendor_name: str
    company_name: str
    payment_reference: str
    epicor_payment_reference: str
    payment_date: date
    currency_code: str
    gross_amount: PlainDecimal
    allocated_amount: PlainDecimal
    unallocated_amount: PlainDecimal
    exchange_rate_to_base: OptPlainDecimal
    source: str
    verification_status: str
    verified_by_name: str
    verified_at: datetime | None
    is_reversed: bool
    reversed_at: datetime | None
    reversed_by: str
    reversal_reason: str
    attachment_id: str | None
    reconciliation_batch_id: str | None
    remarks: str
    created_by: str
    created_at: datetime
    allocations: list[PaymentAllocationOut] = Field(default_factory=list)


class AdjustmentCreateIn(_Strict):
    canonical_invoice_id: str
    obligation_id: str | None = None
    adjustment_type: Literal[
        "credit_note", "debit_note", "retention", "retention_release",
        "advance_recovery", "withholding_adjustment", "penalty", "write_off", "other",
    ]
    currency_code: str = Field(min_length=2, max_length=10)
    signed_amount: Decimal3
    adjustment_date: date
    reference_number: str = Field(default="", max_length=150)
    attachment_id: str | None = None
    reason: str = Field(min_length=3, max_length=1000)

    @field_validator("currency_code")
    @classmethod
    def _uc(cls, v: str) -> str:
        return v.upper()


class AdjustmentDecisionIn(_Strict):
    decision: Literal["approved", "rejected"]
    remarks: str = Field(default="", max_length=500)


class AdjustmentOut(_Strict):
    id: str
    adjustment_number: str
    canonical_invoice_id: str
    tracking_number: str = ""
    invoice_number: str = ""
    obligation_id: str | None
    adjustment_type: str
    currency_code: str
    signed_amount: PlainDecimal
    adjustment_date: date
    reference_number: str
    status: str
    can_decide: bool
    approved_by_name: str
    approved_at: datetime | None
    reversed_at: datetime | None
    reversed_by: str
    reversal_reason: str
    reason: str
    created_by: str
    created_at: datetime


# ---------------------------------------------------------------------------
# Epicor Reconciliation
# ---------------------------------------------------------------------------


class ReconciliationMappingIn(_Strict):
    name: str = Field(min_length=1, max_length=120)
    description: str = Field(default="", max_length=500)
    is_default: bool = False
    epicor_company_default: str = Field(default="", max_length=80)
    col_ap_ref: str = Field(default="", max_length=120)
    col_invoice_number: str = Field(default="", max_length=120)
    col_vendor_code: str = Field(default="", max_length=120)
    col_vendor_name: str = Field(default="", max_length=120)
    col_invoice_date: str = Field(default="", max_length=120)
    col_currency: str = Field(default="", max_length=120)
    col_invoice_amount: str = Field(default="", max_length=120)
    col_status: str = Field(default="", max_length=120)
    col_registered_date: str = Field(default="", max_length=120)
    col_approved_date: str = Field(default="", max_length=120)
    col_payment_ref: str = Field(default="", max_length=120)
    col_payment_date: str = Field(default="", max_length=120)
    col_paid_amount: str = Field(default="", max_length=120)
    col_payment_currency: str = Field(default="", max_length=120)
    col_scheduled_date: str = Field(default="", max_length=120)
    col_company: str = Field(default="", max_length=120)
    col_remarks: str = Field(default="", max_length=120)


class ReconciliationMappingOut(ReconciliationMappingIn):
    id: str
    created_at: datetime
    updated_at: datetime


class ReconciliationRowOut(_Strict):
    id: str
    row_number: int
    raw_ap_ref: str
    raw_invoice_number: str
    raw_vendor_code: str
    raw_vendor_name: str
    raw_currency: str
    raw_invoice_amount: str
    raw_status: str
    raw_payment_ref: str
    raw_paid_amount: str
    raw_payment_date: str
    parsed_currency: str
    parsed_invoice_amount: OptPlainDecimal
    parsed_paid_amount: OptPlainDecimal
    parsed_payment_date: date | None
    normalized_status: str
    validation_error: str
    match_status: str
    matched_invoice_id: str | None
    matched_tracking_number: str = ""
    matched_invoice_number: str = ""
    match_method: str
    candidate_invoice_ids: list[str]
    conflict_codes: list[str]
    conflict_detail: str
    review_decision: str
    reviewed_by: str
    applied_action: str
    applied_payment_id: str | None


class ReconciliationBatchOut(_Strict):
    id: str
    batch_number: str
    file_name: str
    file_sha256: str
    file_size_bytes: int
    file_format: str
    mapping_id: str | None
    mapping_name_snapshot: str
    detected_headers: list[str]
    status: str
    total_rows: int
    valid_rows: int
    invalid_rows: int
    matched_rows: int
    unmatched_rows: int
    ambiguous_rows: int
    conflict_rows: int
    duplicate_rows: int
    committed_rows: int
    skipped_rows: int
    is_duplicate_file: bool
    committed_by_name: str
    committed_at: datetime | None
    remarks: str
    created_by: str
    created_at: datetime


class ReconciliationBatchDetailOut(ReconciliationBatchOut):
    rows: list[ReconciliationRowOut]
    absent_invoice_count: int = 0


class ReconciliationRowReviewIn(_Strict):
    row_id: str
    review_decision: Literal["pending", "apply", "skip", "link_manual"]
    matched_invoice_id: str | None = None


class ReconciliationReviewBatchIn(_Strict):
    decisions: list[ReconciliationRowReviewIn] = Field(min_length=1, max_length=1000)


class ReconciliationCommitIn(_Strict):
    create_payments_when_present: bool = True
    auto_verify_imported_payments: bool = False
    remarks: str = Field(default="", max_length=1000)


# ---------------------------------------------------------------------------
# Exceptions & Follow-ups
# ---------------------------------------------------------------------------


class ExceptionCreateIn(_Strict):
    canonical_invoice_id: str
    category: Literal[
        "missing_documents", "duplicate_review", "incorrect_vendor", "po_mismatch",
        "contract_mismatch", "amount_discrepancy", "rate_discrepancy",
        "service_period_discrepancy", "commercial_dispute", "accounts_return",
        "epicor_rejection", "payment_discrepancy", "payment_reversal", "hold", "other",
    ]
    severity: Literal["low", "medium", "high", "critical"] = "medium"
    is_blocking: bool = True
    blocks_idvs_create: bool = True
    blocks_accounts_submit: bool = True
    blocks_payment: bool = False
    blocks_closure: bool = True
    pauses_sla: bool = False
    title: str = Field(min_length=2, max_length=200)
    description: str = Field(default="", max_length=2000)
    assigned_user_id: str | None = None
    target_resolution_date: date | None = None
    attachment_id: str | None = None


class ExceptionUpdateIn(_Strict):
    status: Literal["open", "under_investigation", "resolved", "cancelled"]
    severity: Literal["low", "medium", "high", "critical"] | None = None
    assigned_user_id: str | None = None
    resolution_remarks: str = Field(default="", max_length=2000)


class ExceptionOut(_Strict):
    id: str
    exception_number: str
    canonical_invoice_id: str
    tracking_number: str = ""
    invoice_number: str = ""
    vendor_name: str = ""
    category: str
    severity: str
    is_blocking: bool
    blocks_idvs_create: bool
    blocks_accounts_submit: bool
    blocks_payment: bool
    blocks_closure: bool
    pauses_sla: bool
    status: str
    title: str
    description: str
    raised_by_name: str
    raised_at: datetime
    assigned_user_id: str | None
    assigned_user_name: str
    target_resolution_date: date | None
    resolution_remarks: str
    resolved_by_name: str
    resolved_at: datetime | None


class FollowupCreateIn(_Strict):
    canonical_invoice_id: str
    followup_type: Literal[
        "screening", "missing_docs", "idvs", "accounts", "epicor",
        "payment", "dispute", "sla_reminder", "general",
    ] = "general"
    title: str = Field(min_length=2, max_length=200)
    notes: str = Field(default="", max_length=2000)
    priority: Literal["low", "normal", "high", "critical"] = "normal"
    assigned_user_id: str | None = None
    assigned_team: str = Field(default="", max_length=120)
    due_date: date | None = None


class FollowupUpdateIn(_Strict):
    status: Literal["open", "in_progress", "completed", "cancelled"]
    completion_evidence: str = Field(default="", max_length=1000)
    due_date: date | None = None


class FollowupOut(_Strict):
    id: str
    followup_number: str
    canonical_invoice_id: str
    tracking_number: str = ""
    invoice_number: str = ""
    vendor_name: str = ""
    followup_type: str
    title: str
    notes: str
    priority: str
    assigned_user_id: str | None
    assigned_user_name: str
    assigned_team: str
    due_date: date | None
    status: str
    completion_evidence: str
    completed_at: datetime | None
    created_at: datetime


class SlaSweepOut(_Strict):
    evaluated_invoices: int
    warnings: int
    breaches: int
    escalations: int
    reminders_created: int
    reminders_skipped_dedupe: int


# ---------------------------------------------------------------------------
# Workspace detail (full canonical invoice)
# ---------------------------------------------------------------------------


class AttachmentSummaryOut(_Strict):
    id: str
    invoice_id: str | None
    canonical_invoice_id: str | None
    file_name: str
    content_type: str
    size_bytes: int
    checksum_sha256: str
    document_type: str
    version_number: int
    supersedes_attachment_id: str | None
    is_locked_evidence: bool
    label: str
    notes: str
    uploaded_by_name: str
    is_pdf: bool
    can_inline: bool
    created_at: datetime


class CanonicalInvoiceDetailOut(CanonicalInvoiceSummaryOut):
    receipt_time: str
    received_by: str
    afe_id: str | None
    afe_code: str = ""
    description_category_id: str | None
    service_from: date | None
    service_to: date | None
    payment_term_id: str | None
    payment_tenure_days: int | None
    due_date_source: str
    coordinator_user_id: str | None
    source_reference: str
    missing_doc_notes: str
    remarks: str
    hold_reason: str
    hold_since: datetime | None
    hold_by: str
    idvs_exempt_reason: str
    idvs_exempt_by: str
    idvs_exempt_at: datetime | None
    closed_at: datetime | None
    closed_by: str
    closure_remarks: str
    duplicate_of_id: str | None
    duplicate_override_reason: str
    duplicate_override_by: str
    duplicate_override_at: datetime | None
    epicor_company: str
    epicor_supplier_code: str
    epicor_payment_scheduled_date: date | None
    epicor_payment_ref: str
    epicor_source: str
    epicor_last_verified_at: datetime | None
    epicor_last_verified_by: str
    legacy_payment_reference: str
    escalation_state: str
    sla_paused_seconds: int
    created_by: str
    updated_by: str
    can_create_idvs: bool = False
    create_idvs_blockers: list[str] = Field(default_factory=list)
    linked_idvs: list[LinkedIdvsOut] = Field(default_factory=list)
    operational_allocations: list[OperationalAllocationOut] = Field(default_factory=list)
    checklist: list[DocumentChecklistItemOut] = Field(default_factory=list)
    attachments: list[AttachmentSummaryOut] = Field(default_factory=list)
    accounts_events: list[AccountsEventOut] = Field(default_factory=list)
    epicor_events: list[EpicorEventOut] = Field(default_factory=list)
    obligations: list[ObligationOut] = Field(default_factory=list)
    allocations: list[PaymentAllocationOut] = Field(default_factory=list)
    adjustments: list[AdjustmentOut] = Field(default_factory=list)
    exceptions: list[ExceptionOut] = Field(default_factory=list)
    followups: list[FollowupOut] = Field(default_factory=list)
    events: list[LifecycleEventOut] = Field(default_factory=list)


# ---------------------------------------------------------------------------
# Dashboard, Statements, Ageing & Analytics
# ---------------------------------------------------------------------------


class CurrencyAmountRowOut(_Strict):
    currency_code: str
    invoice_count: int
    total_obligation: PlainDecimal
    total_paid: PlainDecimal
    total_adjustments: PlainDecimal
    total_outstanding: PlainDecimal
    total_overdue: PlainDecimal
    overdue_count: int


class StageCountOut(_Strict):
    stage: str
    label: str
    count: int
    avg_days_in_stage: PlainDecimal


class ControlCentreOut(_Strict):
    as_of: date
    total_received: int
    active_inbox: int
    awaiting_screening: int
    missing_documents: int
    ready_for_idvs: int
    idvs_drafts: int
    idvs_awaiting_approval: int
    invoices_approved: int
    with_accounts: int
    pending_epicor_registration: int
    pending_epicor_approval: int
    awaiting_payment: int
    partially_settled: int
    fully_settled: int
    closed_invoices: int
    on_hold: int
    open_disputes: int
    reconciliation_mismatches: int
    requiring_followup: int
    stale_without_update: int
    legacy_paid_unreconciled: int
    currency_exposure: list[CurrencyAmountRowOut]
    by_stage: list[StageCountOut]
    stale_update_days: int
    due_soon_days: int
    reporting_currency: str
    fx_policy_note: str


class VendorStatementLineOut(_Strict):
    canonical_invoice_id: str
    tracking_number: str
    invoice_date: date | None
    receipt_date: date | None
    invoice_number: str
    idvs_number: str
    epicor_ap_ref: str
    currency_code: str
    obligation_amount: PlainDecimal
    verified_paid_amount: PlainDecimal
    approved_adjustments: PlainDecimal
    outstanding_amount: PlainDecimal
    due_date: date | None
    due_date_confirmed: bool
    due_status: str
    days_overdue: int | None
    lifecycle_stage: str
    is_on_hold: bool
    has_open_dispute: bool
    legacy_paid_unreconciled: bool


class VendorStatementOut(_Strict):
    disclaimer: str
    vendor_id: str
    vendor_code: str
    vendor_name: str
    currency_code: str
    date_from: date | None
    date_to: date | None
    opening_balance_supported: bool
    opening_balance_note: str
    opening_balance: OptPlainDecimal
    period_obligations: PlainDecimal
    period_payments: PlainDecimal
    period_adjustments: PlainDecimal
    closing_outstanding: PlainDecimal
    lines: list[VendorStatementLineOut]
    available_currencies: list[str]


class AgeingBucketOut(_Strict):
    bucket: str
    invoice_count: int
    outstanding_amount: PlainDecimal
    original_amount: PlainDecimal


class AgeingItemOut(_Strict):
    canonical_invoice_id: str
    tracking_number: str
    invoice_number: str
    vendor_name: str
    currency_code: str
    reference_date: date | None
    age_days: int | None
    bucket: str
    lifecycle_stage: str
    due_status: str
    is_on_hold: bool
    outstanding_amount: PlainDecimal
    original_amount: OptPlainDecimal


class AgeingAnalysisOut(_Strict):
    as_of: date
    basis: str
    currency_code: str
    available_currencies: list[str]
    buckets: list[AgeingBucketOut]
    items: list[AgeingItemOut]


class TrendPointOut(_Strict):
    period: str
    received_count: int
    idvs_created_count: int
    approved_count: int
    settled_count: int


class TurnaroundMetricOut(_Strict):
    metric: str
    label: str
    sample_count: int
    avg_days: OptPlainDecimal
    min_days: int | None
    max_days: int | None


class ExposureRowOut(_Strict):
    dimension_id: str
    dimension_code: str
    dimension_name: str
    category: str = ""
    currency_code: str
    invoice_count: int
    original_amount: PlainDecimal
    verified_amount: PlainDecimal
    obligation_amount: PlainDecimal
    verified_paid_amount: PlainDecimal
    outstanding_amount: PlainDecimal


class AnalyticsOut(_Strict):
    currency_code: str
    available_currencies: list[str]
    metric_note: str
    trends: list[TrendPointOut]
    turnarounds: list[TurnaroundMetricOut]
    bottlenecks: list[StageCountOut]
    by_vendor: list[ExposureRowOut]
    by_well: list[ExposureRowOut]
    by_rig: list[ExposureRowOut]
    by_block: list[ExposureRowOut]
    by_order: list[ExposureRowOut]
    by_service_category: list[ExposureRowOut]


class MyPendingActionsOut(_Strict):
    assigned_invoices: list[CanonicalInvoiceSummaryOut]
    open_followups: list[FollowupOut]
    assigned_exceptions: list[ExceptionOut]
