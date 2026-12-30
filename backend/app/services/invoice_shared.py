"""Shared helpers, sequence generators, state recomputation and N+1-free summary loading.

Keeps cross-service synchronization in one place so ``invoice_processing``,
``invoice_inbox``, ``invoice_payments``, ``invoice_tracking`` and
``invoice_governance`` never drift or create circular imports.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from typing import Any

from fastapi import HTTPException
from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import Session

from app.api.deps import granted, owner
from app.domain.invoice_lifecycle import (
    ZERO,
    calculate_outstanding,
    compute_sla_state,
    derive_due_status,
    derive_exception_status,
    derive_idvs_status,
    derive_lifecycle_stage,
    derive_payment_status,
    ensure_utc,
    is_active_inbox,
    map_stage_to_sla_key,
    normalize_invoice_number,
    parse_weekend_days,
    q,
    should_hand_over_from_idvs,
)
from app.models.invoice_management import (
    CanonicalInvoice,
    InvoiceAccountsEvent,
    InvoiceAdjustment,
    InvoiceEpicorEvent,
    InvoiceException,
    InvoiceFollowup,
    InvoiceHoliday,
    InvoiceLifecycleEvent,
    InvoicePayment,
    InvoicePaymentAllocation,
    InvoiceSettlementObligation,
    InvoiceSlaRule,
    InvoiceWorkspaceSettings,
)
from app.models.invoice_processing import Invoice, InvoiceAttachment
from app.models.entities import User
from app.models.rig_well import Block, Rig, Well
from app.schemas.invoice_management import (
    CanonicalInvoiceSummaryOut,
    CurrencyBalanceOut,
)

WAT = timezone(timedelta(hours=1))

STAGE_LABELS: dict[str, str] = {
    "inbox_screening": "Inbox — Screening",
    "inbox_clarification": "Inbox — Clarification / Missing Info",
    "ready_for_idvs": "Ready for IDVS",
    "idvs_draft": "IDVS Draft",
    "idvs_returned": "IDVS Returned",
    "idvs_approval": "IDVS Under Approval",
    "ready_for_accounts": "Approved — Ready for Accounts",
    "with_accounts": "With Accounts",
    "accounts_returned": "Returned by Accounts",
    "epicor_processing": "Epicor Processing",
    "epicor_rejected": "Epicor Rejected / Cancelled",
    "awaiting_payment": "Awaiting Payment",
    "partially_paid": "Partially Settled",
    "payment_exception": "Payment Exception (Overallocated)",
    "settled": "Fully Settled",
    "closed": "Closed",
    "rejected": "Rejected",
    "cancelled": "Cancelled",
}


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def today_wat() -> date:
    return datetime.now(WAT).date()


def actor_name(user: User | None) -> str:
    if user is None:
        return "System"
    return (user.full_name or user.email or "User").strip()[:160]


def has_cap(user: User, capability: str) -> bool:
    return owner(user) or capability in granted(user)


def can_decide_adjustment(user: User, row) -> bool:
    return bool(
        row.organization_id == user.organization_id and row.status == "pending"
        and row.created_by_user_id and row.created_by_user_id != user.id
        and has_cap(user, "invoice-processing:adjustment-decide")
        and has_cap(user, "invoice-processing:read")
    )


def require_cap(user: User, capability: str, message: str | None = None) -> None:
    if not has_cap(user, capability):
        raise HTTPException(403, message or f"Missing required permission: {capability}")


def lock_for_update(db: Session, stmt: Any) -> Any:
    """Apply ``FOR UPDATE`` on PostgreSQL; SQLite serializes writers at transaction level."""
    bind = db.get_bind()
    if bind is not None and bind.dialect.name != "sqlite":
        return stmt.with_for_update()
    return stmt


def next_code(db: Session, model: Any, col: Any, organization_id: str, prefix: str, width: int = 5) -> str:
    """Generate a deterministic, tenant-scoped sequential code like ``INV-2026-00001``."""
    like_pat = f"{prefix}-%"
    existing = db.scalars(
        select(col).where(model.organization_id == organization_id, col.like(like_pat))
    ).all()
    best = 0
    for code in existing:
        tail = str(code)[len(prefix) + 1 :]
        if tail.isdigit():
            best = max(best, int(tail))
    return f"{prefix}-{best + 1:0{width}d}"


def get_workspace_settings(db: Session, organization_id: str) -> InvoiceWorkspaceSettings:
    """Return workspace invoice settings, creating a defaults row lazily if absent."""
    row = db.scalar(
        select(InvoiceWorkspaceSettings).where(InvoiceWorkspaceSettings.organization_id == organization_id)
    )
    if row is None:
        row = InvoiceWorkspaceSettings(
            organization_id=organization_id,
            updated_by="system",
            updated_at=now_utc(),
        )
        db.add(row)
        db.flush()
    return row


def canonical_or_404(
    db: Session, organization_id: str, invoice_id: str, *, include_deleted: bool = False, for_update: bool = False
) -> CanonicalInvoice:
    stmt = select(CanonicalInvoice).where(
        CanonicalInvoice.id == invoice_id,
        CanonicalInvoice.organization_id == organization_id,
    )
    if not include_deleted:
        stmt = stmt.where(CanonicalInvoice.is_deleted.is_(False))
    if for_update:
        stmt = lock_for_update(db, stmt)
    row = db.scalar(stmt)
    if row is None:
        raise HTTPException(404, "Canonical invoice not found in this workspace")
    return row


def record_lifecycle_event(
    db: Session,
    canonical: CanonicalInvoice,
    *,
    category: str,
    event_type: str,
    summary: str,
    user: User | None = None,
    from_state: str = "",
    to_state: str = "",
    details: str = "",
    reference_code: str = "",
    idvs_id: str | None = None,
) -> InvoiceLifecycleEvent:
    ev = InvoiceLifecycleEvent(
        organization_id=canonical.organization_id,
        canonical_invoice_id=canonical.id,
        idvs_id=idvs_id,
        category=category[:30],
        event_type=event_type[:50],
        from_state=from_state[:60],
        to_state=to_state[:60],
        summary=summary[:500],
        details=details[:2000],
        reference_code=reference_code[:150],
        actor_user_id=user.id if user else None,
        actor_name=actor_name(user),
        created_at=now_utc(),
    )
    db.add(ev)
    return ev


def compute_invoice_currency_balances(
    db: Session, organization_id: str, invoice_ids: list[str]
) -> tuple[dict[str, list[CurrencyBalanceOut]], dict[str, date | None]]:
    """Batch-compute per-currency balances and last verified payment dates for ``invoice_ids``.

    Never joins multiple child tables together (eliminates Cartesian fan-out /
    double-counting). Returns native per-currency rows without ever summing
    distinct currencies.
    """
    if not invoice_ids:
        return {}, {}

    oblig_rows = db.scalars(
        select(InvoiceSettlementObligation).where(
            InvoiceSettlementObligation.organization_id == organization_id,
            InvoiceSettlementObligation.canonical_invoice_id.in_(invoice_ids),
            InvoiceSettlementObligation.is_deleted.is_(False),
            InvoiceSettlementObligation.status.in_(("draft", "confirmed")),
        )
    ).all()

    oblig_by_id = {o.id: o for o in oblig_rows}
    oblig_map: dict[tuple[str, str], InvoiceSettlementObligation] = {
        (o.canonical_invoice_id, o.currency_code): o for o in oblig_rows
    }

    alloc_rows = db.execute(
        select(
            InvoicePaymentAllocation.canonical_invoice_id,
            InvoicePaymentAllocation.obligation_id,
            InvoicePaymentAllocation.currency_code,
            InvoicePaymentAllocation.allocated_amount,
            InvoicePaymentAllocation.obligation_equivalent_amount,
            InvoicePayment.verification_status,
            InvoicePayment.payment_date,
        )
        .join(InvoicePayment, InvoicePayment.id == InvoicePaymentAllocation.payment_id)
        .where(
            InvoicePaymentAllocation.organization_id == organization_id,
            InvoicePaymentAllocation.canonical_invoice_id.in_(invoice_ids),
            InvoicePaymentAllocation.status == "active",
            InvoicePayment.is_deleted.is_(False),
            InvoicePayment.is_reversed.is_(False),
        )
    ).all()

    verified_paid: dict[tuple[str, str], Decimal] = defaultdict(lambda: ZERO)
    unverified_paid: dict[tuple[str, str], Decimal] = defaultdict(lambda: ZERO)
    last_pay_date: dict[str, date | None] = {}
    currencies_by_inv: dict[str, set[str]] = defaultdict(set)

    for inv_id, ccy in oblig_map:
        currencies_by_inv[inv_id].add(ccy)

    for inv_id, oblig_id, alloc_ccy, alloc_amt, eq_amt, verif, pdate in alloc_rows:
        target_ccy = alloc_ccy
        effective_amt = q(alloc_amt)
        if oblig_id and oblig_id in oblig_by_id:
            target_ccy = oblig_by_id[oblig_id].currency_code
            if eq_amt is not None and target_ccy != alloc_ccy:
                effective_amt = q(eq_amt)
        currencies_by_inv[inv_id].add(target_ccy)
        if verif == "verified":
            verified_paid[(inv_id, target_ccy)] = q(verified_paid[(inv_id, target_ccy)] + effective_amt)
            if pdate and (last_pay_date.get(inv_id) is None or pdate > last_pay_date[inv_id]):  # type: ignore[operator]
                last_pay_date[inv_id] = pdate
        elif verif == "unverified":
            unverified_paid[(inv_id, target_ccy)] = q(unverified_paid[(inv_id, target_ccy)] + effective_amt)

    adj_rows = db.execute(
        select(
            InvoiceAdjustment.canonical_invoice_id,
            InvoiceAdjustment.currency_code,
            func.coalesce(func.sum(InvoiceAdjustment.signed_amount), 0),
        )
        .where(
            InvoiceAdjustment.organization_id == organization_id,
            InvoiceAdjustment.canonical_invoice_id.in_(invoice_ids),
            InvoiceAdjustment.is_deleted.is_(False),
            InvoiceAdjustment.status == "approved",
        )
        .group_by(InvoiceAdjustment.canonical_invoice_id, InvoiceAdjustment.currency_code)
    ).all()

    adj_map: dict[tuple[str, str], Decimal] = {}
    for inv_id, ccy, total in adj_rows:
        adj_map[(inv_id, ccy)] = q(total)
        currencies_by_inv[inv_id].add(ccy)

    result: dict[str, list[CurrencyBalanceOut]] = {}
    for inv_id in invoice_ids:
        items: list[CurrencyBalanceOut] = []
        for ccy in sorted(currencies_by_inv.get(inv_id, set())):
            ob = oblig_map.get((inv_id, ccy))
            ob_amt = q(ob.obligation_amount) if ob else ZERO
            vp = verified_paid.get((inv_id, ccy), ZERO)
            up = unverified_paid.get((inv_id, ccy), ZERO)
            adj = adj_map.get((inv_id, ccy), ZERO)
            items.append(
                CurrencyBalanceOut(
                    currency_code=ccy,
                    obligation_amount=ob_amt,
                    obligation_status=ob.status if ob else "",
                    obligation_basis=ob.obligation_basis if ob else "",
                    verified_paid_amount=vp,
                    unverified_paid_amount=up,
                    approved_adjustments=adj,
                    outstanding_amount=calculate_outstanding(ob_amt, adj, vp),
                )
            )
        result[inv_id] = items
    return result, last_pay_date


def _apply_sla_pause_transition(canonical: CanonicalInvoice, should_pause: bool, ts: datetime) -> None:
    """Track cumulative SLA-paused seconds accurately when holds/pausing exceptions toggle."""
    if should_pause and canonical.sla_pause_started_at is None:
        canonical.sla_pause_started_at = ts
    elif not should_pause and canonical.sla_pause_started_at is not None:
        started = ensure_utc(canonical.sla_pause_started_at)
        if started and ts > started:
            canonical.sla_paused_seconds = int(canonical.sla_paused_seconds or 0) + int((ts - started).total_seconds())
        canonical.sla_pause_started_at = None


def recompute_canonical_state(db: Session, canonical: CanonicalInvoice, *, touch_activity: bool = True) -> None:
    """Recompute all derived persisted dimensions on ``canonical`` atomically."""
    ts = now_utc()

    # 1. IDVS dimension from active / cancelled linked IDVS records
    linked_rows = db.execute(
        select(Invoice.is_active_idvs, Invoice.approval_status, Invoice.status, Invoice.is_deleted)
        .where(
            Invoice.organization_id == canonical.organization_id,
            Invoice.canonical_invoice_id == canonical.id,
        )
    ).all()
    active_idvs = next((r for r in linked_rows if r[0] and not r[3]), None)
    has_cancelled = any((not r[0]) and not r[3] for r in linked_rows)
    canonical.idvs_status = derive_idvs_status(
        idvs_exempt=canonical.idvs_exempt,
        has_active_idvs=active_idvs is not None,
        has_cancelled_idvs=has_cancelled,
        approval_status=active_idvs[1] if active_idvs else None,
        milestone_status=active_idvs[2] if active_idvs else None,
    )

    # Consistent handover rule: move to handed_over when active IDVS is submitted into workflow/approval.
    if (
        active_idvs is not None
        and canonical.intake_status not in ("handed_over", "rejected", "cancelled")
        and should_hand_over_from_idvs(active_idvs[1], active_idvs[2])
    ):
        canonical.intake_status = "handed_over"

    # 2. Exception & hold status + SLA pause tracking
    exc_rows = db.execute(
        select(InvoiceException.category, InvoiceException.status, InvoiceException.pauses_sla)
        .where(
            InvoiceException.organization_id == canonical.organization_id,
            InvoiceException.canonical_invoice_id == canonical.id,
            InvoiceException.is_deleted.is_(False),
        )
    ).all()
    open_exc = [r for r in exc_rows if r[1] in ("open", "under_investigation")]
    had_resolved = any(r[1] == "resolved" for r in exc_rows)
    had_cancelled_exc = any(r[1] == "cancelled" for r in exc_rows)
    has_open_hold_exc = any(r[0] == "hold" for r in open_exc)
    canonical.exception_status = derive_exception_status(
        is_on_hold=canonical.is_on_hold or has_open_hold_exc,
        open_categories=[r[0] for r in open_exc],
        open_statuses=[r[1] for r in open_exc],
        had_resolved=had_resolved,
        had_cancelled=had_cancelled_exc,
    )
    should_pause = canonical.is_on_hold or any(bool(r[2]) for r in open_exc)
    _apply_sla_pause_transition(canonical, should_pause, ts)

    # 3. Payment status from confirmed obligations (or any active balances if verified payments exist)
    balances_map, _ = compute_invoice_currency_balances(db, canonical.organization_id, [canonical.id])
    balances = balances_map.get(canonical.id, [])
    confirmed_tuples = [
        (b.currency_code, b.obligation_amount, b.verified_paid_amount, b.approved_adjustments)
        for b in balances
        if b.obligation_status == "confirmed"
    ]
    if not confirmed_tuples:
        # Include draft obligations only if a verified payment has already been allocated against them
        draft_with_pay = [
            (b.currency_code, b.obligation_amount, b.verified_paid_amount, b.approved_adjustments)
            for b in balances
            if b.obligation_status == "draft" and b.verified_paid_amount > ZERO
        ]
        confirmed_tuples = draft_with_pay

    if any(b.verified_paid_amount > ZERO for b in balances) and canonical.legacy_paid_unreconciled:
        # Verified evidence now exists; clear legacy-unreconciled warning once any verified payment is logged
        canonical.legacy_paid_unreconciled = False

    canonical.payment_status = derive_payment_status(
        currency_balances=confirmed_tuples,
        legacy_paid_unreconciled=canonical.legacy_paid_unreconciled,
    )

    # 4. Derived lifecycle stage & stage entry clock reset on stage transition
    new_stage = derive_lifecycle_stage(
        intake_status=canonical.intake_status,
        idvs_status=canonical.idvs_status,
        accounts_status=canonical.accounts_status,
        epicor_status=canonical.epicor_status,
        payment_status=canonical.payment_status,
        is_closed=canonical.is_closed,
    )
    if new_stage != canonical.current_stage_cached:
        canonical.current_stage_cached = new_stage
        canonical.stage_entered_at = ts
        canonical.sla_paused_seconds = 0
        canonical.sla_pause_started_at = ts if should_pause else None
        canonical.escalation_state = "none"

    if touch_activity:
        canonical.last_activity_at = ts


def sync_obligations_from_idvs(db: Session, canonical: CanonicalInvoice, idvs: Invoice, user: User | None) -> None:
    """Create or refresh draft/confirmed settlement obligations when an IDVS is saved or approved.

    Never overwrites an already-confirmed obligation or one with active payments
    without explicit user action. Uses ``workspace_settings.default_obligation_basis``
    for single-currency invoices and ``invoice_idvs_payment_splits`` for multi-
    currency split invoices (preserving existing WellSenseIQ split math).
    """
    settings = get_workspace_settings(db, canonical.organization_id)
    is_approved = idvs.approval_status == "approved" or (
        idvs.approval_status == "not_required" and idvs.status != "draft"
    )
    desired_status = "confirmed" if is_approved else "draft"

    desired: list[tuple[str, Decimal, str, Decimal | None]] = []
    if idvs.payment_splits:
        by_ccy: dict[str, tuple[Decimal, Decimal]] = {}
        for sp in idvs.payment_splits:
            prev_amt, _ = by_ccy.get(sp.currency_code, (ZERO, sp.exchange_rate))
            by_ccy[sp.currency_code] = (q(prev_amt + q(sp.amount)), q(sp.exchange_rate))
        for ccy, (amt, fx) in by_ccy.items():
            desired.append((ccy, amt, "payment_split", fx))
    else:
        basis = settings.default_obligation_basis
        amt = q(idvs.net_payable_amount) if basis == "net_payable" else q(idvs.adjusted_verified_amount)
        desired.append((idvs.currency_code, amt, basis, Decimal("1.000")))

    existing = {
        o.currency_code: o
        for o in db.scalars(
            select(InvoiceSettlementObligation).where(
                InvoiceSettlementObligation.organization_id == canonical.organization_id,
                InvoiceSettlementObligation.canonical_invoice_id == canonical.id,
                InvoiceSettlementObligation.is_deleted.is_(False),
                InvoiceSettlementObligation.status.in_(("draft", "confirmed")),
            )
        ).all()
    }
    ts = now_utc()
    actor = actor_name(user)

    for ccy, amt, basis, fx in desired:
        row = existing.get(ccy)
        if row is None:
            row = InvoiceSettlementObligation(
                organization_id=canonical.organization_id,
                canonical_invoice_id=canonical.id,
                currency_code=ccy,
                obligation_amount=amt,
                obligation_basis=basis,
                source_idvs_id=idvs.id,
                status=desired_status,
                confirmed_by_user_id=user.id if (is_approved and user) else None,
                confirmed_by_name=actor if is_approved else "",
                confirmed_at=ts if is_approved else None,
                fx_rate_to_invoice=fx,
                remarks=f"Derived from {idvs.idvs_number}",
                created_by=actor,
                updated_by=actor,
            )
            db.add(row)
        elif row.status == "draft" and row.source_idvs_id in (None, idvs.id):
            row.obligation_amount = amt
            row.obligation_basis = basis
            row.source_idvs_id = idvs.id
            row.fx_rate_to_invoice = fx
            row.updated_by = actor
            if is_approved:
                row.status = "confirmed"
                row.confirmed_by_user_id = user.id if user else None
                row.confirmed_by_name = actor
                row.confirmed_at = ts
    db.flush()


def ensure_canonical_for_direct_idvs(
    db: Session,
    idvs: Invoice,
    user: User | None,
    *,
    source_method: str = "direct_idvs",
) -> CanonicalInvoice:
    """Guarantee every directly created or imported IDVS has a canonical invoice parent.

    If a matching non-deleted canonical invoice already exists for
    ``(org, vendor_id, normalized_invoice_number)`` with no active IDVS and is not
    rejected/cancelled, link to it; otherwise create a new canonical record.
    """
    if idvs.canonical_invoice_id:
        existing = db.get(CanonicalInvoice, idvs.canonical_invoice_id)
        if existing is not None:
            return existing

    norm = normalize_invoice_number(idvs.invoice_number)
    candidate = None
    if norm and idvs.vendor_id:
        candidates = db.scalars(
            select(CanonicalInvoice).where(
                CanonicalInvoice.organization_id == idvs.organization_id,
                CanonicalInvoice.vendor_id == idvs.vendor_id,
                CanonicalInvoice.normalized_invoice_number == norm,
                CanonicalInvoice.is_deleted.is_(False),
                CanonicalInvoice.intake_status.notin_(("rejected", "cancelled")),
            )
        ).all()
        for c in candidates:
            has_active = db.scalar(
                select(Invoice.id).where(
                    Invoice.organization_id == idvs.organization_id,
                    Invoice.canonical_invoice_id == c.id,
                    Invoice.is_active_idvs.is_(True),
                    Invoice.is_deleted.is_(False),
                    Invoice.id != idvs.id,
                )
            )
            if not has_active:
                candidate = c
                break

    ts = now_utc()
    actor = actor_name(user)
    if candidate is None:
        yr = (idvs.invoice_received_date or today_wat()).year
        tracking = next_code(db, CanonicalInvoice, CanonicalInvoice.tracking_number, idvs.organization_id, f"INV-{yr}")
        handed = should_hand_over_from_idvs(idvs.approval_status, idvs.status)
        candidate = CanonicalInvoice(
            organization_id=idvs.organization_id,
            tracking_number=tracking,
            invoice_number=idvs.invoice_number,
            normalized_invoice_number=norm,
            invoice_date=idvs.invoice_date,
            receipt_date=idvs.invoice_received_date,
            receipt_method=source_method,
            received_by=actor,
            vendor_id=idvs.vendor_id,
            vendor_code_snapshot=idvs.vendor_code_snapshot,
            vendor_name_snapshot=idvs.vendor_name_snapshot,
            order_id=idvs.order_id,
            order_number_snapshot=idvs.order_number_snapshot,
            block_id=idvs.block_id,
            rig_id=idvs.rig_id,
            well_id=idvs.well_id,
            location_id=idvs.location_id,
            description_category_id=idvs.description_category_id,
            service_category=idvs.description_category_snapshot,
            service_description=idvs.service_description,
            service_from=idvs.service_from,
            service_to=idvs.service_to,
            currency_code=idvs.currency_code,
            original_amount=idvs.invoice_total,
            estimated_tax_amount=idvs.invoice_tax_total,
            payment_term_id=idvs.payment_term_id,
            payment_tenure_days=idvs.payment_tenure_days,
            due_date=idvs.due_date,
            due_date_confirmed=idvs.due_date is not None,
            due_date_source="idvs_direct" if idvs.due_date is not None else "",
            remarks=idvs.remarks,
            intake_status="handed_over" if handed else "ready_for_idvs",
            stage_entered_at=ts,
            last_activity_at=ts,
            created_by=actor,
            updated_by=actor,
        )
        if idvs.is_duplicate_override:
            candidate.duplicate_status = "exact_override"
        db.add(candidate)
        db.flush()
        record_lifecycle_event(
            db,
            candidate,
            category="intake",
            event_type="registered_via_idvs",
            summary=f"Canonical invoice auto-created from direct IDVS {idvs.idvs_number}",
            user=user,
            to_state=candidate.intake_status,
            reference_code=idvs.idvs_number,
            idvs_id=idvs.id,
        )

    idvs.canonical_invoice_id = candidate.id
    db.flush()
    return candidate


def sync_canonical_from_idvs(
    db: Session,
    idvs: Invoice,
    user: User | None,
    *,
    trigger: str = "idvs_updated",
    action_date: date | None = None,
    remarks: str = "",
) -> None:
    """Propagate an IDVS save, approval, milestone, payment or delete event to its canonical parent."""
    if not idvs.canonical_invoice_id:
        return
    canonical = db.get(CanonicalInvoice, idvs.canonical_invoice_id)
    if canonical is None:
        return

    actor = actor_name(user)
    ev_date = action_date or today_wat()

    if trigger in ("idvs_created", "idvs_updated"):
        # Sync non-destructive commercial metadata while preserving canonical original_amount
        if canonical.original_amount is None:
            canonical.original_amount = idvs.invoice_total
        if not canonical.currency_code:
            canonical.currency_code = idvs.currency_code
        if not canonical.due_date_confirmed and idvs.due_date is not None:
            canonical.due_date = idvs.due_date
            canonical.due_date_confirmed = True
            canonical.due_date_source = "idvs_sync"
        canonical.payment_term_id = canonical.payment_term_id or idvs.payment_term_id
        canonical.payment_tenure_days = (
            idvs.payment_tenure_days if canonical.payment_tenure_days is None else canonical.payment_tenure_days
        )
        if idvs.is_active_idvs and not idvs.is_deleted:
            sync_obligations_from_idvs(db, canonical, idvs, user)

    elif trigger == "idvs_approval":
        if idvs.approval_status == "approved":
            sync_obligations_from_idvs(db, canonical, idvs, user)
            # Lock existing supporting evidence against accidental deletion
            db.execute(
                InvoiceAttachment.__table__.update()
                .where(
                    InvoiceAttachment.organization_id == canonical.organization_id,
                    or_(
                        InvoiceAttachment.invoice_id == idvs.id,
                        InvoiceAttachment.canonical_invoice_id == canonical.id,
                    ),
                )
                .values(is_locked_evidence=True)
            )
        elif idvs.approval_status == "returned" and canonical.intake_status == "handed_over":
            # Keep record visible for correction when returned from approval
            canonical.intake_status = "under_clarification"
        record_lifecycle_event(
            db,
            canonical,
            category="idvs",
            event_type=f"idvs_approval_{idvs.approval_status}",
            summary=f"IDVS {idvs.idvs_number} approval status is now {idvs.approval_status}",
            details=remarks,
            user=user,
            to_state=idvs.approval_status,
            reference_code=idvs.idvs_number,
            idvs_id=idvs.id,
        )

    elif trigger == "send_to_accounts":
        canonical.accounts_status = "submitted"
        if canonical.accounts_first_submitted_date is None:
            canonical.accounts_first_submitted_date = ev_date
        db.add(
            InvoiceAccountsEvent(
                organization_id=canonical.organization_id,
                canonical_invoice_id=canonical.id,
                event_type="submitted",
                event_date=ev_date,
                submitted_by=actor,
                submission_method="idvs_milestone",
                submission_reference=idvs.idvs_number,
                remarks=remarks or "Recorded via IDVS Sent to Accounts milestone",
                actor_user_id=user.id if user else None,
                actor_name=actor,
            )
        )
        record_lifecycle_event(
            db,
            canonical,
            category="accounts",
            event_type="submitted_via_idvs",
            summary=f"Submitted to Accounts on {ev_date.isoformat()} via IDVS {idvs.idvs_number}",
            details=remarks,
            user=user,
            to_state="submitted",
            reference_code=idvs.idvs_number,
            idvs_id=idvs.id,
        )

    elif trigger == "receive_epicor":
        canonical.epicor_status = "registered"
        canonical.epicor_registered_date = ev_date
        if canonical.epicor_provenance == "none":
            canonical.epicor_provenance = "reported"
        db.add(
            InvoiceEpicorEvent(
                organization_id=canonical.organization_id,
                canonical_invoice_id=canonical.id,
                event_type="registered",
                provenance="reported",
                external_status="registered",
                event_date=ev_date,
                source_description="IDVS Received in Epicor milestone",
                remarks=remarks,
                actor_user_id=user.id if user else None,
                actor_name=actor,
            )
        )
        record_lifecycle_event(
            db,
            canonical,
            category="epicor",
            event_type="registered_via_idvs",
            summary=f"Epicor registration recorded on {ev_date.isoformat()} (reported)",
            details=remarks,
            user=user,
            to_state="registered",
            idvs_id=idvs.id,
        )

    elif trigger == "approve_epicor":
        canonical.epicor_status = "approved"
        canonical.epicor_approved_date = ev_date
        if canonical.epicor_provenance == "none":
            canonical.epicor_provenance = "reported"
        if canonical.accounts_status in ("submitted", "acknowledged"):
            canonical.accounts_status = "processing_completed"
        db.add(
            InvoiceEpicorEvent(
                organization_id=canonical.organization_id,
                canonical_invoice_id=canonical.id,
                event_type="approved",
                provenance="reported",
                external_status="approved",
                event_date=ev_date,
                source_description="IDVS Approved in Epicor milestone",
                remarks=remarks,
                actor_user_id=user.id if user else None,
                actor_name=actor,
            )
        )
        record_lifecycle_event(
            db,
            canonical,
            category="epicor",
            event_type="approved_via_idvs",
            summary=f"Epicor approval recorded on {ev_date.isoformat()} (reported)",
            details=remarks,
            user=user,
            to_state="approved",
            idvs_id=idvs.id,
        )

    elif trigger == "submit":
        sync_obligations_from_idvs(db, canonical, idvs, user)
        record_lifecycle_event(
            db,
            canonical,
            category="idvs",
            event_type="idvs_milestone_submitted",
            summary=f"IDVS {idvs.idvs_number} milestone submitted on {ev_date.isoformat()}",
            details=remarks,
            user=user,
            to_state="submitted",
            idvs_id=idvs.id,
        )

    elif trigger == "legacy_payment":
        # Preserve legacy paid_date metadata without fabricating payment amounts
        canonical.legacy_paid_date = idvs.paid_date
        canonical.legacy_payment_reference = idvs.payment_reference or ""
        canonical.legacy_paid_unreconciled = idvs.paid_date is not None
        record_lifecycle_event(
            db,
            canonical,
            category="payment",
            event_type="legacy_paid_date_updated",
            summary=(
                f"Legacy IDVS paid date recorded ({idvs.paid_date}) — awaiting verified payment transaction"
                if idvs.paid_date
                else "Legacy IDVS paid date cleared"
            ),
            details=remarks,
            user=user,
            reference_code=idvs.payment_reference or "",
            idvs_id=idvs.id,
        )

    recompute_canonical_state(db, canonical)
    db.flush()


def batch_build_summaries(
    db: Session,
    organization_id: str,
    rows: list[CanonicalInvoice],
    *,
    as_of: date | None = None,
    settings: InvoiceWorkspaceSettings | None = None,
    sla_rules: dict[str, InvoiceSlaRule] | None = None,
    holidays: set[date] | None = None,
) -> list[CanonicalInvoiceSummaryOut]:
    """Serialize a batch of ``CanonicalInvoice`` rows with zero N+1 queries."""
    if not rows:
        return []
    ts = now_utc()
    ref_date = as_of or today_wat()
    ws = settings or get_workspace_settings(db, organization_id)
    weekend_days = parse_weekend_days(ws.weekend_days)

    if sla_rules is None:
        sla_rules = {
            r.stage_key: r
            for r in db.scalars(
                select(InvoiceSlaRule).where(
                    InvoiceSlaRule.organization_id == organization_id,
                    InvoiceSlaRule.is_deleted.is_(False),
                    InvoiceSlaRule.is_active.is_(True),
                )
            ).all()
        }
    if holidays is None:
        holidays = set(
            db.scalars(
                select(InvoiceHoliday.holiday_date).where(
                    InvoiceHoliday.organization_id == organization_id,
                    InvoiceHoliday.is_deleted.is_(False),
                    InvoiceHoliday.is_active.is_(True),
                )
            ).all()
        )

    ids = [r.id for r in rows]

    # Active IDVS lookup
    idvs_rows = db.execute(
        select(
            Invoice.canonical_invoice_id,
            Invoice.id,
            Invoice.idvs_number,
            Invoice.approval_status,
            Invoice.status,
            Invoice.created_at,
            Invoice.approval_completed_at,
            Invoice.verified_total,
            Invoice.net_payable_amount,
        ).where(
            Invoice.organization_id == organization_id,
            Invoice.canonical_invoice_id.in_(ids),
            Invoice.is_active_idvs.is_(True),
            Invoice.is_deleted.is_(False),
        )
    ).all()
    active_idvs_map = {r[0]: r for r in idvs_rows if r[0]}
    idvs_id_to_canon = {r[1]: r[0] for r in idvs_rows if r[0]}

    # Master-data names
    block_ids = {r.block_id for r in rows if r.block_id}
    rig_ids = {r.rig_id for r in rows if r.rig_id}
    well_ids = {r.well_id for r in rows if r.well_id}
    block_names = dict(db.execute(select(Block.id, Block.block_name).where(Block.id.in_(block_ids))).all()) if block_ids else {}
    rig_names = dict(db.execute(select(Rig.id, Rig.rig_name).where(Rig.id.in_(rig_ids))).all()) if rig_ids else {}
    well_names = dict(db.execute(select(Well.id, Well.well_name).where(Well.id.in_(well_ids))).all()) if well_ids else {}

    # Attachment counts (distinct attachment ids attached to canonical or active IDVS)
    att_counts: dict[str, set[str]] = defaultdict(set)
    att_filter = [InvoiceAttachment.canonical_invoice_id.in_(ids)]
    if idvs_id_to_canon:
        att_filter.append(InvoiceAttachment.invoice_id.in_(list(idvs_id_to_canon.keys())))
    for aid, cid, iid in db.execute(
        select(InvoiceAttachment.id, InvoiceAttachment.canonical_invoice_id, InvoiceAttachment.invoice_id).where(
            InvoiceAttachment.organization_id == organization_id,
            InvoiceAttachment.is_deleted.is_(False),
            or_(*att_filter),
        )
    ).all():
        target = cid or idvs_id_to_canon.get(iid)
        if target:
            att_counts[target].add(aid)

    # Open exception & blocking exception counts
    open_exc_counts: dict[str, int] = defaultdict(int)
    block_exc_counts: dict[str, int] = defaultdict(int)
    for cid, is_blk in db.execute(
        select(InvoiceException.canonical_invoice_id, InvoiceException.is_blocking).where(
            InvoiceException.organization_id == organization_id,
            InvoiceException.canonical_invoice_id.in_(ids),
            InvoiceException.is_deleted.is_(False),
            InvoiceException.status.in_(("open", "under_investigation")),
        )
    ).all():
        open_exc_counts[cid] += 1
        if is_blk:
            block_exc_counts[cid] += 1

    # Open follow-up counts
    fu_counts = dict(
        db.execute(
            select(InvoiceFollowup.canonical_invoice_id, func.count(InvoiceFollowup.id))
            .where(
                InvoiceFollowup.organization_id == organization_id,
                InvoiceFollowup.canonical_invoice_id.in_(ids),
                InvoiceFollowup.is_deleted.is_(False),
                InvoiceFollowup.status.in_(("open", "in_progress")),
            )
            .group_by(InvoiceFollowup.canonical_invoice_id)
        ).all()
    )

    balances_map, last_pay_map = compute_invoice_currency_balances(db, organization_id, ids)

    out: list[CanonicalInvoiceSummaryOut] = []
    for r in rows:
        due_status, days_overdue = derive_due_status(
            due_date=r.due_date,
            due_date_confirmed=r.due_date_confirmed,
            payment_status=r.payment_status,
            intake_status=r.intake_status,
            is_closed=r.is_closed,
            as_of=ref_date,
            due_soon_days=ws.due_soon_days,
        )
        stage = derive_lifecycle_stage(
            intake_status=r.intake_status,
            idvs_status=r.idvs_status,
            accounts_status=r.accounts_status,
            epicor_status=r.epicor_status,
            payment_status=r.payment_status,
            is_closed=r.is_closed,
        )
        entered = ensure_utc(r.stage_entered_at) or ts
        last_act = ensure_utc(r.last_activity_at) or ts
        days_in_stage = max(0, (ts - entered).days)
        days_since_update = max(0, (ts - last_act).days)
        days_since_receipt = max(0, (ref_date - r.receipt_date).days) if r.receipt_date else None

        sla_key = map_stage_to_sla_key(
            intake_status=r.intake_status,
            idvs_status=r.idvs_status,
            accounts_status=r.accounts_status,
            epicor_status=r.epicor_status,
            payment_status=r.payment_status,
            is_closed=r.is_closed,
        )
        rule = sla_rules.get(sla_key) if sla_key else None
        sla_state, sla_elapsed, sla_rem = compute_sla_state(
            stage_entered_at=entered,
            now_utc=ts,
            target_days=rule.target_days if rule else None,
            warning_days=rule.warning_days if rule else None,
            escalation_days=rule.escalation_days if rule else None,
            day_basis=rule.day_basis if rule else "working",
            pause_on_hold=rule.pause_on_hold if rule else True,
            is_on_hold=r.is_on_hold,
            sla_paused_seconds=r.sla_paused_seconds,
            sla_pause_started_at=r.sla_pause_started_at,
            weekend_days=weekend_days,
            holidays=holidays,
        )

        ai = active_idvs_map.get(r.id)
        out.append(
            CanonicalInvoiceSummaryOut(
                id=r.id,
                tracking_number=r.tracking_number,
                invoice_number=r.invoice_number,
                invoice_date=r.invoice_date,
                receipt_date=r.receipt_date,
                receipt_method=r.receipt_method,
                vendor_id=r.vendor_id,
                vendor_code=r.vendor_code_snapshot,
                vendor_name=r.vendor_name_snapshot,
                order_id=r.order_id,
                order_number=r.order_number_snapshot,
                contract_reference=r.contract_reference,
                company_name=r.company_name,
                department=r.department,
                project=r.project,
                cost_centre=r.cost_centre,
                service_category=r.service_category,
                block_id=r.block_id,
                block_name=block_names.get(r.block_id, "") if r.block_id else "",
                rig_id=r.rig_id,
                rig_name=rig_names.get(r.rig_id, "") if r.rig_id else "",
                well_id=r.well_id,
                well_name=well_names.get(r.well_id, "") if r.well_id else "",
                location_id=r.location_id,
                service_description=r.service_description,
                currency_code=r.currency_code,
                original_amount=r.original_amount,
                estimated_tax_amount=r.estimated_tax_amount,
                due_date=r.due_date,
                due_date_confirmed=r.due_date_confirmed,
                due_status=due_status,
                days_overdue=days_overdue,
                days_since_receipt=days_since_receipt,
                days_in_stage=days_in_stage,
                days_since_update=days_since_update,
                priority=r.priority,
                assigned_user_id=r.assigned_user_id,
                assigned_user_name=r.assigned_user_name,
                assigned_team=r.assigned_team,
                coordinator_name=r.coordinator_name,
                next_follow_up_date=r.next_follow_up_date,
                pending_action=r.pending_action,
                lifecycle_stage=stage,
                is_in_active_inbox=is_active_inbox(r.intake_status, r.is_deleted),
                intake_status=r.intake_status,
                idvs_status=r.idvs_status,
                accounts_status=r.accounts_status,
                epicor_status=r.epicor_status,
                payment_status=r.payment_status,
                exception_status=r.exception_status,
                reconciliation_status=r.reconciliation_status,
                duplicate_status=r.duplicate_status,
                is_on_hold=r.is_on_hold,
                idvs_exempt=r.idvs_exempt,
                is_closed=r.is_closed,
                legacy_paid_date=r.legacy_paid_date,
                legacy_paid_unreconciled=r.legacy_paid_unreconciled,
                backfilled_from_idvs=r.backfilled_from_idvs,
                active_idvs_id=ai[1] if ai else None,
                active_idvs_number=ai[2] if ai else "",
                active_idvs_approval_status=ai[3] if ai else "",
                active_idvs_milestone_status=ai[4] if ai else "",
                idvs_created_at=ai[5] if ai else None,
                idvs_approved_at=ai[6] if ai else None,
                verified_amount=ai[7] if ai else None,
                net_payable_amount=ai[8] if ai else None,
                accounts_first_submitted_date=r.accounts_first_submitted_date,
                epicor_ap_ref=r.epicor_ap_ref,
                epicor_registered_date=r.epicor_registered_date,
                epicor_approved_date=r.epicor_approved_date,
                epicor_provenance=r.epicor_provenance,
                balances=balances_map.get(r.id, []),
                last_payment_date=last_pay_map.get(r.id),
                attachment_count=len(att_counts.get(r.id, set())),
                open_exception_count=open_exc_counts.get(r.id, 0),
                blocking_exception_count=block_exc_counts.get(r.id, 0),
                open_followup_count=int(fu_counts.get(r.id, 0)),
                sla_state=sla_state,
                sla_stage_key=sla_key,
                sla_elapsed_days=sla_elapsed,
                sla_target_days=rule.target_days if rule else None,
                sla_days_remaining=sla_rem,
                revision=r.revision,
                is_deleted=r.is_deleted,
                last_activity_at=last_act,
                created_at=r.created_at,
                updated_at=r.updated_at,
            )
        )
    return out
