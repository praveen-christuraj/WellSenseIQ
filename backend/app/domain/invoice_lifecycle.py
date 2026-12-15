"""Pure domain logic for the enterprise invoice lifecycle, payments, SLAs and ageing.

Zero database, FastAPI or I/O dependencies so every rule is deterministic,
easily audited and shared consistently between the Inbox, Register, Dashboard,
Payment Register, Ageing Analysis and Epicor Reconciliation services.

All monetary values use :class:`decimal.Decimal` quantized to
``DECIMAL_PLACES`` (3 decimal places, ROUND_HALF_UP) via the repository-wide
precision convention in :mod:`app.core.precision`.
"""

from __future__ import annotations

import hashlib
import re
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, ROUND_HALF_UP
from typing import Iterable

from app.core.precision import DECIMAL_QUANT

ZERO = Decimal("0.000")
HUNDRED = Decimal("100.000")

# ---------------------------------------------------------------------------
# Controlled vocabularies (independent status dimensions)
# ---------------------------------------------------------------------------

INTAKE_STATUSES = (
    "received",
    "screening_pending",
    "missing_information",
    "missing_documents",
    "under_clarification",
    "validated",
    "ready_for_idvs",
    "handed_over",
    "rejected",
    "cancelled",
)
TERMINAL_OR_HANDED_OVER_INTAKE = frozenset({"handed_over", "rejected", "cancelled"})

IDVS_LIFECYCLE_STATUSES = (
    "not_created",
    "not_required",
    "draft",
    "under_checking",
    "under_verification",
    "under_approval",
    "returned",
    "approved",
    "cancelled",
)

ACCOUNTS_STATUSES = (
    "not_submitted",
    "submitted",
    "acknowledged",
    "returned",
    "processing_completed",
)

EPICOR_STATUSES = (
    "not_registered",
    "registered",
    "pending_approval",
    "approved",
    "rejected",
    "cancelled",
)

PAYMENT_STATUSES = (
    "unknown_unreconciled",
    "unpaid",
    "partially_settled",
    "fully_settled",
    "overallocated_exception",
)

EXCEPTION_STATUSES = (
    "none",
    "on_hold",
    "disputed",
    "under_investigation",
    "resolved",
    "cancelled",
)

RECONCILIATION_STATUSES = (
    "not_reconciled",
    "matched",
    "mismatch",
    "requires_review",
    "reconciled",
)

DUE_STATUSES = (
    "due_date_unknown",
    "not_due",
    "due_soon",
    "overdue",
)

DUPLICATE_STATUSES = (
    "none",
    "potential",
    "exact_override",
    "confirmed_duplicate",
)

PRIORITIES = ("low", "normal", "high", "critical")

RECEIPT_METHODS = (
    "email",
    "portal",
    "hard_copy",
    "courier",
    "hand_delivered",
    "direct_idvs",
    "import",
    "other",
)

DOCUMENT_TYPES = (
    "original_invoice",
    "po_so",
    "service_completion",
    "delivery_note",
    "timesheet",
    "job_ticket",
    "accounts_ack",
    "epicor_evidence",
    "payment_advice",
    "credit_note",
    "correspondence",
    "other",
)

CHECKLIST_STATUSES = ("pending", "received", "missing", "not_applicable", "verified")

ACCOUNTS_EVENT_TYPES = ("submitted", "acknowledged", "returned", "resubmitted", "completed")

EPICOR_EVENT_TYPES = (
    "manual_update",
    "registered",
    "approved",
    "rejected",
    "cancelled",
    "payment_scheduled",
    "reconciled",
)

EPICOR_PROVENANCES = ("none", "reported", "verified_erp")

OBLIGATION_BASES = (
    "net_payable",
    "adjusted_verified",
    "payment_split",
    "original_invoice",
    "manual_confirmed",
)

OBLIGATION_STATUSES = ("draft", "confirmed", "superseded", "cancelled")

PAYMENT_SOURCES = (
    "manual",
    "epicor_import",
    "bank_advice",
    "vendor_advice",
    "legacy_migration",
)

PAYMENT_VERIFICATION_STATUSES = ("unverified", "verified", "rejected")

ADJUSTMENT_TYPES = (
    "credit_note",
    "debit_note",
    "retention",
    "retention_release",
    "advance_recovery",
    "withholding_adjustment",
    "penalty",
    "write_off",
    "other",
)

ADJUSTMENT_STATUSES = ("pending", "approved", "rejected", "reversed")

EXCEPTION_CATEGORIES = (
    "missing_documents",
    "duplicate_review",
    "incorrect_vendor",
    "po_mismatch",
    "contract_mismatch",
    "amount_discrepancy",
    "rate_discrepancy",
    "service_period_discrepancy",
    "commercial_dispute",
    "accounts_return",
    "epicor_rejection",
    "payment_discrepancy",
    "payment_reversal",
    "hold",
    "other",
)

EXCEPTION_SEVERITIES = ("low", "medium", "high", "critical")
EXCEPTION_RECORD_STATUSES = ("open", "under_investigation", "resolved", "cancelled")

SLA_STAGE_KEYS = (
    "screening",
    "missing_documents",
    "idvs_preparation",
    "idvs_checking",
    "idvs_verification",
    "idvs_approval",
    "accounts_acknowledgement",
    "epicor_registration",
    "epicor_approval",
    "payment_followup",
    "stale_update",
)

SLA_DAY_BASES = ("calendar", "working")

FOLLOWUP_TYPES = (
    "screening",
    "missing_docs",
    "idvs",
    "accounts",
    "epicor",
    "payment",
    "dispute",
    "sla_reminder",
    "general",
)

FOLLOWUP_STATUSES = ("open", "in_progress", "completed", "cancelled")

AGEING_BASES = (
    "receipt_date",
    "stage_entry",
    "submission_date",
    "last_update",
    "due_date",
)

RECON_BATCH_STATUSES = ("uploaded", "previewed", "committed", "failed", "cancelled")
RECON_MATCH_STATUSES = (
    "valid_unmatched",
    "matched",
    "ambiguous",
    "invalid",
    "duplicate_in_batch",
    "already_imported",
)
RECON_REVIEW_DECISIONS = ("pending", "apply", "skip", "link_manual")

WEEKDAY_MAP = {"mon": 0, "tue": 1, "wed": 2, "thu": 3, "fri": 4, "sat": 5, "sun": 6}

# Allowed manual intake status transitions (handed_over happens via IDVS submit or exemption).
INTAKE_TRANSITIONS: dict[str, frozenset[str]] = {
    "received": frozenset({
        "screening_pending", "missing_information", "missing_documents",
        "under_clarification", "validated", "ready_for_idvs", "rejected", "cancelled",
    }),
    "screening_pending": frozenset({
        "missing_information", "missing_documents", "under_clarification",
        "validated", "ready_for_idvs", "rejected", "cancelled",
    }),
    "missing_information": frozenset({
        "screening_pending", "missing_documents", "under_clarification",
        "validated", "ready_for_idvs", "rejected", "cancelled",
    }),
    "missing_documents": frozenset({
        "screening_pending", "missing_information", "under_clarification",
        "validated", "ready_for_idvs", "rejected", "cancelled",
    }),
    "under_clarification": frozenset({
        "screening_pending", "missing_information", "missing_documents",
        "validated", "ready_for_idvs", "rejected", "cancelled",
    }),
    "validated": frozenset({
        "screening_pending", "missing_information", "missing_documents",
        "under_clarification", "ready_for_idvs", "rejected", "cancelled",
    }),
    "ready_for_idvs": frozenset({
        "screening_pending", "missing_information", "missing_documents",
        "under_clarification", "validated", "rejected", "cancelled",
    }),
    # Once handed over, return to screening happens if IDVS is returned/cancelled; never silently edited away.
    "handed_over": frozenset({"cancelled"}),
    "rejected": frozenset({"screening_pending"}),
    "cancelled": frozenset(),
}

_NON_ALNUM = re.compile(r"[^A-Z0-9]+")


# ---------------------------------------------------------------------------
# Normalization & quantization helpers
# ---------------------------------------------------------------------------


def q(value: Decimal | int | str | None) -> Decimal:
    """Quantize a numeric value to 3 decimal places using ROUND_HALF_UP."""
    if value is None:
        return ZERO
    dec = value if isinstance(value, Decimal) else Decimal(str(value))
    return dec.quantize(DECIMAL_QUANT, rounding=ROUND_HALF_UP)


def normalize_invoice_number(raw: str | None) -> str:
    """Uppercase and strip separators/whitespace for duplicate detection and ERP matching."""
    if not raw:
        return ""
    return _NON_ALNUM.sub("", raw.strip().upper())


def sha256_hex(parts: Iterable[str]) -> str:
    """Deterministic SHA-256 hex digest over normalized string components."""
    h = hashlib.sha256()
    for part in parts:
        h.update(part.encode("utf-8", errors="replace"))
        h.update(b"\x1f")
    return h.hexdigest()


def reconciliation_row_fingerprint(
    organization_id: str,
    ap_ref: str,
    vendor_code: str,
    invoice_number: str,
    invoice_date: str,
    currency: str,
    amount: str,
    status: str,
    payment_ref: str,
    paid_amount: str,
    payment_date: str,
) -> str:
    return sha256_hex([
        organization_id.strip(),
        ap_ref.strip().upper(),
        vendor_code.strip().upper(),
        normalize_invoice_number(invoice_number),
        invoice_date.strip(),
        currency.strip().upper(),
        amount.strip(),
        status.strip().upper(),
        payment_ref.strip().upper(),
        paid_amount.strip(),
        payment_date.strip(),
    ])


def payment_external_fingerprint(
    organization_id: str,
    source: str,
    vendor_id: str,
    epicor_payment_ref: str,
    payment_date: str,
    currency: str,
    amount: Decimal,
) -> str:
    """Stable idempotency fingerprint for imported external payment transactions."""
    if not epicor_payment_ref.strip():
        return ""
    return sha256_hex([
        organization_id.strip(),
        source.strip().lower(),
        vendor_id.strip(),
        epicor_payment_ref.strip().upper(),
        payment_date.strip(),
        currency.strip().upper(),
        str(q(amount)),
    ])


# ---------------------------------------------------------------------------
# Status derivation (deterministic, independent dimensions preserved)
# ---------------------------------------------------------------------------


def is_active_inbox(intake_status: str, is_deleted: bool = False) -> bool:
    """Consistent handover rule shared by Inbox UI, API, Dashboard and Reports.

    An invoice stays in the active Inbox queue until it is handed over (when its
    linked IDVS is submitted into approval, or via authorized IDVS exemption),
    rejected, or cancelled.
    """
    return (not is_deleted) and (intake_status not in TERMINAL_OR_HANDED_OVER_INTAKE)


def derive_idvs_status(
    *,
    idvs_exempt: bool,
    has_active_idvs: bool,
    has_cancelled_idvs: bool,
    approval_status: str | None = None,
    milestone_status: str | None = None,
) -> str:
    """Map existing IDVS state fields to the canonical IDVS lifecycle dimension."""
    if idvs_exempt and not has_active_idvs:
        return "not_required"
    if not has_active_idvs:
        return "cancelled" if has_cancelled_idvs else "not_created"
    if approval_status == "pending_check":
        return "under_checking"
    if approval_status == "pending_verification":
        return "under_verification"
    if approval_status == "pending_approval":
        return "under_approval"
    if approval_status == "returned":
        return "returned"
    if approval_status == "approved":
        return "approved"
    if approval_status == "not_required":
        # Legacy IDVS created before digital approvals: draft stays draft, submitted+ counts as approved.
        return "draft" if milestone_status in (None, "", "draft") else "approved"
    return "draft"


def should_hand_over_from_idvs(approval_status: str | None, milestone_status: str | None) -> bool:
    """Return True when the linked IDVS has been submitted into workflow/approval."""
    if approval_status in ("pending_check", "pending_verification", "pending_approval", "approved"):
        return True
    if milestone_status in ("submitted", "sent_to_accounts", "epicor_pending", "approved"):
        return True
    return False


def derive_due_status(
    *,
    due_date: date | None,
    due_date_confirmed: bool,
    payment_status: str,
    intake_status: str,
    is_closed: bool,
    as_of: date,
    due_soon_days: int = 7,
) -> tuple[str, int | None]:
    """Return ``(due_status, days_overdue)``.

    Invoices without a confirmed due date are classified strictly as
    ``due_date_unknown`` (never ``not_due`` or ``overdue``). Settled/closed/
    cancelled/rejected invoices are never reported as overdue.
    """
    if due_date is None or not due_date_confirmed:
        return "due_date_unknown", None
    if is_closed or payment_status == "fully_settled" or intake_status in ("cancelled", "rejected"):
        return "not_due", 0
    delta = (as_of - due_date).days
    if delta > 0:
        return "overdue", delta
    if delta >= -max(0, due_soon_days):
        return "due_soon", 0
    return "not_due", 0


def derive_payment_status(
    *,
    currency_balances: list[tuple[str, Decimal, Decimal, Decimal]],
    legacy_paid_unreconciled: bool,
) -> str:
    """Derive payment status across per-currency ``(currency, obligation, verified_paid, approved_adj)``.

    Signed adjustment convention: negative adjustments (e.g. credit notes,
    retention) REDUCE net obligation; positive adjustments (e.g. debit notes)
    INCREASE net obligation.
    ``outstanding = obligation + approved_adj - verified_paid``.
    A multi-currency invoice is ``fully_settled`` ONLY when EVERY confirmed
    currency obligation is settled (``outstanding == 0``).
    """
    if not currency_balances:
        return "unknown_unreconciled" if legacy_paid_unreconciled else "unpaid"

    any_overallocated = False
    any_settled_or_partial = False
    all_settled = True
    any_nonzero_net = False

    for _ccy, obligation, paid, adj in currency_balances:
        net_due = q(obligation) + q(adj)
        paid_q = q(paid)
        outstanding = net_due - paid_q
        if net_due > ZERO:
            any_nonzero_net = True
        if outstanding < ZERO:
            any_overallocated = True
            all_settled = False
        elif outstanding > ZERO:
            all_settled = False
            if paid_q > ZERO:
                any_settled_or_partial = True
        else:
            if paid_q > ZERO or net_due == ZERO:
                any_settled_or_partial = True

    if any_overallocated:
        return "overallocated_exception"
    if all_settled and (any_settled_or_partial or not any_nonzero_net):
        return "fully_settled"
    if any_settled_or_partial:
        return "partially_settled"
    return "unknown_unreconciled" if legacy_paid_unreconciled else "unpaid"


def calculate_outstanding(
    obligation_amount: Decimal,
    approved_adjustments: Decimal,
    verified_allocations: Decimal,
) -> Decimal:
    """Backend authoritative outstanding formula for one currency obligation."""
    return q(q(obligation_amount) + q(approved_adjustments) - q(verified_allocations))


def derive_exception_status(
    *,
    is_on_hold: bool,
    open_categories: Iterable[str],
    open_statuses: Iterable[str],
    had_resolved: bool,
    had_cancelled: bool,
) -> str:
    cats = list(open_categories)
    statuses = list(open_statuses)
    if is_on_hold or "hold" in cats:
        return "on_hold"
    if any(c in ("commercial_dispute", "amount_discrepancy", "rate_discrepancy", "service_period_discrepancy") for c in cats):
        return "disputed"
    if any(s == "under_investigation" for s in statuses):
        return "under_investigation"
    if cats:
        return "disputed"
    if had_resolved:
        return "resolved"
    if had_cancelled:
        return "cancelled"
    return "none"


def derive_lifecycle_stage(
    *,
    intake_status: str,
    idvs_status: str,
    accounts_status: str,
    epicor_status: str,
    payment_status: str,
    is_closed: bool,
) -> str:
    """Deterministic derived stage for dashboards, queues and reporting.

    Concurrent overlays (``is_on_hold``, ``exception_status``, ``due_status``,
    ``reconciliation_status``) are always exposed alongside this stage so an
    invoice can be ``partially_paid``, ``overdue`` and ``on_hold`` at once.
    """
    if intake_status == "cancelled":
        return "cancelled"
    if intake_status == "rejected":
        return "rejected"
    if is_closed:
        return "closed"
    if payment_status == "fully_settled":
        return "settled"
    if payment_status == "overallocated_exception":
        return "payment_exception"
    if payment_status == "partially_settled":
        return "partially_paid"
    if epicor_status == "approved" or accounts_status == "processing_completed":
        return "awaiting_payment"
    if epicor_status in ("rejected", "cancelled"):
        return "epicor_rejected"
    if epicor_status in ("registered", "pending_approval"):
        return "epicor_processing"
    if accounts_status == "returned":
        return "accounts_returned"
    if accounts_status in ("submitted", "acknowledged"):
        return "with_accounts"
    if idvs_status in ("approved", "not_required") and intake_status == "handed_over":
        return "ready_for_accounts"
    if idvs_status in ("under_checking", "under_verification", "under_approval"):
        return "idvs_approval"
    if idvs_status == "returned":
        return "idvs_returned"
    if idvs_status == "draft":
        return "idvs_draft"
    if intake_status == "ready_for_idvs":
        return "ready_for_idvs"
    if intake_status in ("missing_information", "missing_documents", "under_clarification"):
        return "inbox_clarification"
    return "inbox_screening"


def map_stage_to_sla_key(
    *,
    intake_status: str,
    idvs_status: str,
    accounts_status: str,
    epicor_status: str,
    payment_status: str,
    is_closed: bool,
) -> str | None:
    """Map the current invoice state to its configurable SLA rule key (if pending)."""
    if is_closed or intake_status in ("cancelled", "rejected") or payment_status == "fully_settled":
        return None
    if intake_status == "missing_documents":
        return "missing_documents"
    if intake_status in ("received", "screening_pending", "missing_information", "under_clarification", "validated"):
        return "screening"
    if intake_status == "ready_for_idvs" or idvs_status in ("draft", "returned"):
        return "idvs_preparation"
    if idvs_status == "under_checking":
        return "idvs_checking"
    if idvs_status == "under_verification":
        return "idvs_verification"
    if idvs_status == "under_approval":
        return "idvs_approval"
    if accounts_status == "submitted":
        return "accounts_acknowledgement"
    if accounts_status == "acknowledged" and epicor_status == "not_registered":
        return "epicor_registration"
    if epicor_status in ("registered", "pending_approval"):
        return "epicor_approval"
    if epicor_status == "approved" or accounts_status == "processing_completed":
        return "payment_followup"
    return None


def accounts_status_after_event(event_type: str) -> str:
    return {
        "submitted": "submitted",
        "resubmitted": "submitted",
        "acknowledged": "acknowledged",
        "returned": "returned",
        "completed": "processing_completed",
    }[event_type]


# ---------------------------------------------------------------------------
# Calendar / working days, SLA & ageing helpers
# ---------------------------------------------------------------------------


def parse_weekend_days(spec: str) -> set[int]:
    days = set()
    for token in (spec or "sat,sun").lower().split(","):
        t = token.strip()[:3]
        if t in WEEKDAY_MAP:
            days.add(WEEKDAY_MAP[t])
    return days or {5, 6}


def working_days_between(
    start_date: date,
    end_date: date,
    weekend_days: set[int] | None = None,
    holidays: set[date] | None = None,
) -> int:
    """Count elapsed working days in ``(start_date, end_date]`` (0 if end <= start)."""
    if end_date <= start_date:
        return 0
    wk = weekend_days if weekend_days is not None else {5, 6}
    hol = holidays or set()
    total = 0
    cur = start_date + timedelta(days=1)
    while cur <= end_date:
        if cur.weekday() not in wk and cur not in hol:
            total += 1
        cur += timedelta(days=1)
    return total


def ensure_utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def compute_sla_state(
    *,
    stage_entered_at: datetime | None,
    now_utc: datetime,
    target_days: int | None,
    warning_days: int | None,
    escalation_days: int | None,
    day_basis: str,
    pause_on_hold: bool,
    is_on_hold: bool,
    sla_paused_seconds: int,
    sla_pause_started_at: datetime | None,
    weekend_days: set[int] | None = None,
    holidays: set[date] | None = None,
) -> tuple[str, int, int | None]:
    """Return ``(sla_state, elapsed_days, days_remaining)``.

    ``sla_state`` is one of: ``unconfigured``, ``paused``, ``ok``, ``warning``,
    ``breached``, ``escalated``.
    """
    if target_days is None or stage_entered_at is None:
        return "unconfigured", 0, None
    entered = ensure_utc(stage_entered_at) or now_utc
    now_u = ensure_utc(now_utc) or now_utc
    paused_sec = max(0, int(sla_paused_seconds or 0))
    if pause_on_hold and is_on_hold and sla_pause_started_at is not None:
        ps = ensure_utc(sla_pause_started_at)
        if ps and now_u > ps:
            paused_sec += int((now_u - ps).total_seconds())

    if day_basis == "working":
        raw_days = working_days_between(entered.date(), now_u.date(), weekend_days, holidays)
        elapsed_days = max(0, raw_days - (paused_sec // 86400))
    else:
        raw_sec = max(0, int((now_u - entered).total_seconds()) - paused_sec)
        elapsed_days = raw_sec // 86400

    remaining = target_days - elapsed_days
    if pause_on_hold and is_on_hold:
        return "paused", elapsed_days, remaining
    if escalation_days is not None and elapsed_days >= escalation_days:
        return "escalated", elapsed_days, remaining
    if elapsed_days > target_days:
        return "breached", elapsed_days, remaining
    if warning_days is not None and elapsed_days >= warning_days:
        return "warning", elapsed_days, remaining
    return "ok", elapsed_days, remaining


def bucket_age(days: int | None, *, basis: str) -> str:
    """Bucket an age in days into standard operational ageing bands.

    For ``due_date``, negative values mean not yet due and ``None`` is strictly
    ``due_date_unknown`` (never conflated with ``not_due``).
    """
    if days is None:
        return "due_date_unknown" if basis == "due_date" else "unknown"
    if basis == "due_date" and days <= 0:
        return "not_due"
    if days <= 0:
        return "0"
    if days <= 15:
        return "1-15"
    if days <= 30:
        return "16-30"
    if days <= 60:
        return "31-60"
    if days <= 90:
        return "61-90"
    return "90+"


def normalize_epicor_status(raw: str | None) -> str | None:
    """Map common free-text Epicor export status labels to canonical Epicor states."""
    if not raw:
        return None
    s = re.sub(r"[\s_-]+", " ", raw.strip().lower())
    if not s:
        return None
    if any(k in s for k in ("cancel", "void")):
        return "cancelled"
    if any(k in s for k in ("reject", "declin", "disapprov")):
        return "rejected"
    if any(k in s for k in ("approv", "posted", "paid", "settled", "cleared")):
        return "approved"
    if any(k in s for k in ("pending", "await", "review", "in approval", "hold")):
        return "pending_approval"
    if any(k in s for k in ("regist", "entered", "open", "unposted", "received", "created")):
        return "registered"
    return None
