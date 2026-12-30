"""Departmental payment tracking, settlement obligations, adjustments & vendor statements.

Tracks payment transactions, many-to-many allocations, signed adjustments and
per-currency settlement obligations without executing bank payments and without
allowing ordinary users to blindly mark invoices fully paid.

Every monetary calculation uses ``Decimal`` quantized to 3 decimal places on
the backend. Concurrency-safe allocation checks lock the payment transaction
row (``FOR UPDATE`` on PostgreSQL) and re-sum active allocations inside the
transaction before committing so concurrent requests cannot overspend a payment.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import date
from decimal import Decimal

from fastapi import HTTPException, Request
from sqlalchemy import desc, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.domain.invoice_lifecycle import (
    ZERO,
    derive_due_status,
    derive_lifecycle_stage,
    payment_external_fingerprint,
    q,
)
from app.models.invoice_management import (
    CanonicalInvoice,
    InvoiceAdjustment,
    InvoiceException,
    InvoicePayment,
    InvoicePaymentAllocation,
    InvoiceSettlementObligation,
)
from app.models.invoice_processing import Invoice
from app.models.master_data import Currency
from app.models.entities import User
from app.models.vendor_master import Vendor
from app.schemas.invoice_management import (
    AdjustmentCreateIn,
    AdjustmentDecisionIn,
    AdjustmentOut,
    ObligationOut,
    ObligationUpsertIn,
    PaymentAllocateIn,
    PaymentAllocationLineIn,
    PaymentAllocationOut,
    PaymentCreateIn,
    PaymentOut,
    PaymentVerifyIn,
    ReverseReasonIn,
    VendorStatementLineOut,
    VendorStatementOut,
)
from app.services import audit
from app.services.invoice_shared import (
    actor_name,
    canonical_or_404,
    compute_invoice_currency_balances,
    get_workspace_settings,
    can_decide_adjustment,
    has_cap,
    lock_for_update,
    next_code,
    now_utc,
    recompute_canonical_state,
    record_lifecycle_event,
    require_cap,
    today_wat,
)

STATEMENT_DISCLAIMER = (
    "DEPARTMENTAL TRACKING STATEMENT — Prepared from WellSenseIQ invoice tracking, "
    "confirmed settlement obligations, verified departmental payment allocations and approved adjustments. "
    "This is NOT an official Epicor ERP or statutory general-ledger accounting statement."
)


def _check_currency(db: Session, organization_id: str, code: str) -> str:
    ccy = code.strip().upper()
    if not db.scalar(
        select(Currency.id).where(
            Currency.organization_id == organization_id,
            Currency.currency_code == ccy,
            Currency.is_deleted.is_(False),
        )
    ):
        raise HTTPException(422, f"Currency {ccy} is not configured in Master Data")
    return ccy


def _vendor_or_422(db: Session, organization_id: str, vendor_id: str) -> Vendor:
    v = db.scalar(
        select(Vendor).where(
            Vendor.id == vendor_id,
            Vendor.organization_id == organization_id,
            Vendor.is_deleted.is_(False),
        )
    )
    if v is None:
        raise HTTPException(422, "Selected vendor was not found in this workspace")
    return v


def _payment_or_404(db: Session, organization_id: str, payment_id: str, *, for_update: bool = False) -> InvoicePayment:
    stmt = select(InvoicePayment).where(
        InvoicePayment.id == payment_id,
        InvoicePayment.organization_id == organization_id,
        InvoicePayment.is_deleted.is_(False),
    )
    if for_update:
        stmt = lock_for_update(db, stmt)
    row = db.scalar(stmt)
    if row is None:
        raise HTTPException(404, "Payment transaction not found in this workspace")
    return row


def _payment_allocated_total(db: Session, payment_id: str) -> Decimal:
    total = db.scalar(
        select(func.coalesce(func.sum(InvoicePaymentAllocation.allocated_amount), 0)).where(
            InvoicePaymentAllocation.payment_id == payment_id,
            InvoicePaymentAllocation.status == "active",
        )
    )
    return q(total)


# ---------------------------------------------------------------------------
# Settlement obligations
# ---------------------------------------------------------------------------


def list_obligations(
    db: Session,
    organization_id: str,
    user: User,
    *,
    canonical_invoice_id: str = "",
    currency_code: str = "",
    status: str = "",
    vendor_id: str = "",
) -> list[ObligationOut]:
    require_cap(user, "invoice-processing:read")
    stmt = (
        select(InvoiceSettlementObligation, CanonicalInvoice)
        .join(CanonicalInvoice, CanonicalInvoice.id == InvoiceSettlementObligation.canonical_invoice_id)
        .where(
            InvoiceSettlementObligation.organization_id == organization_id,
            InvoiceSettlementObligation.is_deleted.is_(False),
            CanonicalInvoice.is_deleted.is_(False),
        )
    )
    if canonical_invoice_id:
        stmt = stmt.where(InvoiceSettlementObligation.canonical_invoice_id == canonical_invoice_id)
    if currency_code:
        stmt = stmt.where(InvoiceSettlementObligation.currency_code == currency_code.upper())
    if status:
        stmt = stmt.where(InvoiceSettlementObligation.status == status)
    if vendor_id:
        stmt = stmt.where(CanonicalInvoice.vendor_id == vendor_id)
    rows = db.execute(stmt.order_by(desc(InvoiceSettlementObligation.updated_at)).limit(500)).all()
    inv_ids = list({c.id for _, c in rows})
    bal_map, _ = compute_invoice_currency_balances(db, organization_id, inv_ids)
    out: list[ObligationOut] = []
    for o, c in rows:
        bal = next((b for b in bal_map.get(c.id, []) if b.currency_code == o.currency_code), None)
        is_live = o.status in ("draft", "confirmed") and bal is not None
        out.append(
            ObligationOut(
                id=o.id,
                canonical_invoice_id=o.canonical_invoice_id,
                tracking_number=c.tracking_number,
                invoice_number=c.invoice_number,
                vendor_name=c.vendor_name_snapshot,
                currency_code=o.currency_code,
                obligation_amount=q(o.obligation_amount),
                obligation_basis=o.obligation_basis,
                source_idvs_id=o.source_idvs_id,
                status=o.status,
                confirmed_by_name=o.confirmed_by_name,
                confirmed_at=o.confirmed_at,
                fx_rate_to_invoice=o.fx_rate_to_invoice,
                verified_paid_amount=bal.verified_paid_amount if is_live else ZERO,
                approved_adjustments=bal.approved_adjustments if is_live else ZERO,
                outstanding_amount=bal.outstanding_amount if is_live else q(o.obligation_amount),
                remarks=o.remarks,
                updated_at=o.updated_at,
            )
        )
    return out


def upsert_obligation(
    db: Session,
    organization_id: str,
    data: ObligationUpsertIn,
    user: User,
    request: Request | None,
) -> ObligationOut:
    if data.confirm_now:
        require_cap(user, "invoice-processing:payment-verify", "Permission invoice-processing:payment-verify is required to confirm a settlement obligation")
    else:
        require_cap(user, "invoice-processing:payment-record")
    ccy = _check_currency(db, organization_id, data.currency_code)
    canonical = canonical_or_404(db, organization_id, data.canonical_invoice_id, for_update=True)
    if canonical.is_closed:
        raise HTTPException(409, "Cannot modify settlement obligations on a closed invoice")

    existing = db.scalar(
        select(InvoiceSettlementObligation).where(
            InvoiceSettlementObligation.organization_id == organization_id,
            InvoiceSettlementObligation.canonical_invoice_id == canonical.id,
            InvoiceSettlementObligation.currency_code == ccy,
            InvoiceSettlementObligation.is_deleted.is_(False),
            InvoiceSettlementObligation.status.in_(("draft", "confirmed")),
        )
    )
    ts = now_utc()
    actor = actor_name(user)
    if existing is not None:
        if existing.status == "confirmed" and not has_cap(user, "invoice-processing:payment-verify"):
            raise HTTPException(403, "Only users with payment-verify permission may revise a confirmed obligation")
        existing.obligation_amount = q(data.obligation_amount)
        existing.obligation_basis = data.obligation_basis
        existing.fx_rate_to_invoice = q(data.fx_rate_to_invoice) if data.fx_rate_to_invoice is not None else existing.fx_rate_to_invoice
        existing.remarks = data.remarks
        existing.revision += 1
        existing.updated_by = actor
        if data.confirm_now and existing.status != "confirmed":
            existing.status = "confirmed"
            existing.confirmed_by_user_id = user.id
            existing.confirmed_by_name = actor
            existing.confirmed_at = ts
        row = existing
    else:
        row = InvoiceSettlementObligation(
            organization_id=organization_id,
            canonical_invoice_id=canonical.id,
            currency_code=ccy,
            obligation_amount=q(data.obligation_amount),
            obligation_basis=data.obligation_basis,
            status="confirmed" if data.confirm_now else "draft",
            confirmed_by_user_id=user.id if data.confirm_now else None,
            confirmed_by_name=actor if data.confirm_now else "",
            confirmed_at=ts if data.confirm_now else None,
            fx_rate_to_invoice=q(data.fx_rate_to_invoice) if data.fx_rate_to_invoice is not None else None,
            remarks=data.remarks,
            created_by=actor,
            updated_by=actor,
        )
        db.add(row)
    db.flush()
    recompute_canonical_state(db, canonical)
    record_lifecycle_event(
        db, canonical, category="payment", event_type="obligation_upserted",
        to_state=row.status,
        summary=f"Settlement obligation {row.status}: {row.obligation_amount} {ccy} ({row.obligation_basis})",
        details=data.remarks, user=user,
    )
    audit.record(
        db, organization_id=organization_id, actor=user, action="obligation_save",
        entity_type="invoice_obligation", entity_id=row.id, entity_label=f"{canonical.tracking_number} {ccy}",
        summary=f"Set {row.status} obligation {row.obligation_amount} {ccy} on {canonical.tracking_number}",
        request=request,
    )
    db.commit()
    return list_obligations(db, organization_id, user, canonical_invoice_id=canonical.id, currency_code=ccy)[0]


def confirm_obligation(
    db: Session, organization_id: str, obligation_id: str, user: User, request: Request | None
) -> ObligationOut:
    require_cap(user, "invoice-processing:payment-verify")
    row = db.scalar(
        select(InvoiceSettlementObligation).where(
            InvoiceSettlementObligation.id == obligation_id,
            InvoiceSettlementObligation.organization_id == organization_id,
            InvoiceSettlementObligation.is_deleted.is_(False),
        )
    )
    if row is None:
        raise HTTPException(404, "Settlement obligation not found")
    if row.status != "draft":
        raise HTTPException(409, f"Only draft obligations can be confirmed (currently {row.status})")
    canonical = canonical_or_404(db, organization_id, row.canonical_invoice_id, for_update=True)
    actor = actor_name(user)
    row.status = "confirmed"
    row.confirmed_by_user_id = user.id
    row.confirmed_by_name = actor
    row.confirmed_at = now_utc()
    row.updated_by = actor
    db.flush()
    recompute_canonical_state(db, canonical)
    record_lifecycle_event(
        db, canonical, category="payment", event_type="obligation_confirmed",
        from_state="draft", to_state="confirmed",
        summary=f"Confirmed settlement obligation: {row.obligation_amount} {row.currency_code}",
        user=user,
    )
    audit.record(
        db, organization_id=organization_id, actor=user, action="obligation_confirm",
        entity_type="invoice_obligation", entity_id=row.id, entity_label=f"{canonical.tracking_number} {row.currency_code}",
        summary=f"Confirmed obligation {row.obligation_amount} {row.currency_code}", request=request,
    )
    db.commit()
    return list_obligations(db, organization_id, user, canonical_invoice_id=canonical.id, currency_code=row.currency_code)[0]


# ---------------------------------------------------------------------------
# Payments & allocations
# ---------------------------------------------------------------------------


def _apply_allocations(
    db: Session,
    organization_id: str,
    payment: InvoicePayment,
    lines: list[PaymentAllocationLineIn],
    user: User,
) -> set[str]:
    """Validate and insert allocations for a locked ``payment`` row. Returns touched canonical invoice ids."""
    if payment.is_reversed:
        raise HTTPException(409, "Cannot allocate a reversed payment transaction")
    if payment.verification_status == "rejected":
        raise HTTPException(409, "Cannot allocate a rejected payment transaction")

    already_allocated = _payment_allocated_total(db, payment.id)
    new_total = q(sum((q(line.allocated_amount) for line in lines), ZERO))
    if q(already_allocated + new_total) > q(payment.gross_amount):
        rem = q(q(payment.gross_amount) - already_allocated)
        raise HTTPException(
            409,
            f"Allocation total ({new_total} {payment.currency_code}) exceeds remaining unallocated "
            f"payment balance ({rem} {payment.currency_code}).",
        )

    touched: set[str] = set()
    actor = actor_name(user)
    for line in lines:
        canonical = canonical_or_404(db, organization_id, line.canonical_invoice_id, for_update=True)
        if canonical.vendor_id and canonical.vendor_id != payment.vendor_id:
            raise HTTPException(
                422,
                f"Invoice {canonical.tracking_number} belongs to a different vendor than payment {payment.payment_number}",
            )
        if canonical.intake_status in ("cancelled", "rejected"):
            raise HTTPException(409, f"Cannot allocate payment to {canonical.intake_status} invoice {canonical.tracking_number}")
        if canonical.is_closed:
            raise HTTPException(409, f"Cannot allocate payment to closed invoice {canonical.tracking_number}")

        # Respect payment-blocking exceptions (unless overallocation override? Never bypass blocking exception!)
        blk = db.scalar(
            select(InvoiceException.exception_number).where(
                InvoiceException.organization_id == organization_id,
                InvoiceException.canonical_invoice_id == canonical.id,
                InvoiceException.is_deleted.is_(False),
                InvoiceException.status.in_(("open", "under_investigation")),
                InvoiceException.is_blocking.is_(True),
                InvoiceException.blocks_payment.is_(True),
            )
        )
        if blk:
            raise HTTPException(409, f"Invoice {canonical.tracking_number} has payment-blocking exception {blk}")

        obligation = None
        if line.obligation_id:
            obligation = db.scalar(
                select(InvoiceSettlementObligation).where(
                    InvoiceSettlementObligation.id == line.obligation_id,
                    InvoiceSettlementObligation.organization_id == organization_id,
                    InvoiceSettlementObligation.canonical_invoice_id == canonical.id,
                    InvoiceSettlementObligation.is_deleted.is_(False),
                    InvoiceSettlementObligation.status.in_(("draft", "confirmed")),
                )
            )
            if obligation is None:
                raise HTTPException(422, f"Selected settlement obligation not found on {canonical.tracking_number}")
        else:
            obligation = db.scalar(
                select(InvoiceSettlementObligation).where(
                    InvoiceSettlementObligation.organization_id == organization_id,
                    InvoiceSettlementObligation.canonical_invoice_id == canonical.id,
                    InvoiceSettlementObligation.currency_code == payment.currency_code,
                    InvoiceSettlementObligation.is_deleted.is_(False),
                    InvoiceSettlementObligation.status.in_(("draft", "confirmed")),
                )
            )

        alloc_amt = q(line.allocated_amount)
        eq_amt = alloc_amt
        fx_used = line.fx_rate_applied
        target_ccy = obligation.currency_code if obligation else payment.currency_code

        if obligation is not None and obligation.currency_code != payment.currency_code:
            if fx_used is None:
                raise HTTPException(
                    422,
                    f"Payment currency ({payment.currency_code}) differs from obligation currency "
                    f"({obligation.currency_code}) on {canonical.tracking_number}. Provide an explicit exchange rate.",
                )
            eq_amt = q(alloc_amt * q(fx_used))
        elif obligation is None and canonical.currency_code and canonical.currency_code != payment.currency_code:
            raise HTTPException(
                422,
                f"No {payment.currency_code} settlement obligation exists on {canonical.tracking_number} "
                f"(invoice currency is {canonical.currency_code}). Create the matching obligation first.",
            )

        # Check invoice-level overallocation (requires explicit payment-reverse/override capability)
        if obligation is not None:
            bal_map, _ = compute_invoice_currency_balances(db, organization_id, [canonical.id])
            bal = next((b for b in bal_map.get(canonical.id, []) if b.currency_code == target_ccy), None)
            if bal is not None:
                projected_outstanding = q(bal.outstanding_amount - eq_amt)
                if projected_outstanding < ZERO and not line.override_overallocation:
                    raise HTTPException(
                        409,
                        f"Allocating {eq_amt} {target_ccy} exceeds outstanding balance "
                        f"({bal.outstanding_amount} {target_ccy}) on {canonical.tracking_number}. "
                        "Reduce the amount or use an authorized overallocation override.",
                    )
                if projected_outstanding < ZERO and line.override_overallocation:
                    require_cap(user, "invoice-processing:payment-reverse", "Overallocation override requires payment-reverse permission")

        db.add(
            InvoicePaymentAllocation(
                organization_id=organization_id,
                payment_id=payment.id,
                canonical_invoice_id=canonical.id,
                obligation_id=obligation.id if obligation else None,
                currency_code=payment.currency_code,
                allocated_amount=alloc_amt,
                fx_rate_applied=q(fx_used) if fx_used is not None else None,
                obligation_equivalent_amount=eq_amt if obligation and obligation.currency_code != payment.currency_code else None,
                status="active",
                is_overallocation_override=bool(line.override_overallocation),
                remarks=line.remarks,
                created_by_user_id=user.id,
                created_by=actor,
            )
        )
        record_lifecycle_event(
            db, canonical, category="payment", event_type="payment_allocated",
            summary=f"Allocated {alloc_amt} {payment.currency_code} from payment {payment.payment_number} ({payment.verification_status})",
            details=line.remarks, user=user, reference_code=payment.payment_number,
        )
        touched.add(canonical.id)

    db.flush()
    # Final concurrency guard check inside the transaction
    if _payment_allocated_total(db, payment.id) > q(payment.gross_amount):
        raise HTTPException(409, "Concurrent allocation exceeded payment gross amount. Retry after reloading.")
    return touched


def _recompute_touched(db: Session, touched_ids: set[str]) -> None:
    for cid in touched_ids:
        c = db.get(CanonicalInvoice, cid)
        if c is not None:
            recompute_canonical_state(db, c)


def create_payment(
    db: Session,
    organization_id: str,
    data: PaymentCreateIn,
    user: User,
    request: Request | None,
    *,
    auto_verify: bool = False,
    reconciliation_batch_id: str | None = None,
    commit: bool = True,
) -> PaymentOut:
    require_cap(user, "invoice-processing:payment-record")
    if auto_verify:
        require_cap(user, "invoice-processing:payment-verify")
    vendor = _vendor_or_422(db, organization_id, data.vendor_id)
    ccy = _check_currency(db, organization_id, data.currency_code)
    gross = q(data.gross_amount)
    fp = payment_external_fingerprint(
        organization_id, data.source, vendor.id, data.epicor_payment_reference,
        data.payment_date.isoformat(), ccy, gross,
    )
    if fp:
        dup = db.scalar(
            select(InvoicePayment).where(
                InvoicePayment.organization_id == organization_id,
                InvoicePayment.external_fingerprint == fp,
                InvoicePayment.is_deleted.is_(False),
                InvoicePayment.is_reversed.is_(False),
            )
        )
        if dup is not None:
            raise HTTPException(409, f"An identical external payment already exists ({dup.payment_number})")

    ts = now_utc()
    actor = actor_name(user)
    pnum = next_code(db, InvoicePayment, InvoicePayment.payment_number, organization_id, f"PAY-{data.payment_date.year}")
    payment = InvoicePayment(
        organization_id=organization_id,
        payment_number=pnum,
        vendor_id=vendor.id,
        vendor_code_snapshot=vendor.vendor_code,
        vendor_name_snapshot=vendor.vendor_name,
        company_name=data.company_name,
        payment_reference=data.payment_reference,
        epicor_payment_reference=data.epicor_payment_reference,
        payment_date=data.payment_date,
        currency_code=ccy,
        gross_amount=gross,
        exchange_rate_to_base=q(data.exchange_rate_to_base) if data.exchange_rate_to_base is not None else None,
        source=data.source,
        verification_status="verified" if auto_verify else "unverified",
        verified_by_user_id=user.id if auto_verify else None,
        verified_by_name=actor if auto_verify else "",
        verified_at=ts if auto_verify else None,
        attachment_id=data.attachment_id,
        reconciliation_batch_id=reconciliation_batch_id,
        external_fingerprint=fp,
        remarks=data.remarks,
        created_by=actor,
        updated_by=actor,
    )
    try:
        with db.begin_nested():
            db.add(payment)
            db.flush()
    except IntegrityError as exc:
        if commit:
            db.rollback()
        raise HTTPException(409, "A duplicate payment transaction already exists.") from exc

    touched: set[str] = set()
    if data.allocations:
        touched = _apply_allocations(db, organization_id, payment, data.allocations, user)
        _recompute_touched(db, touched)

    audit.record(
        db, organization_id=organization_id, actor=user, action="create",
        entity_type="invoice_payment", entity_id=payment.id, entity_label=payment.payment_number,
        summary=f"Recorded payment {payment.payment_number}: {gross} {ccy} to {vendor.vendor_name} ({payment.verification_status})",
        request=request,
    )
    if commit:
        db.commit()
    return _payment_out(db, organization_id, payment)


def allocate_payment(
    db: Session,
    organization_id: str,
    payment_id: str,
    data: PaymentAllocateIn,
    user: User,
    request: Request | None,
) -> PaymentOut:
    require_cap(user, "invoice-processing:payment-record")
    payment = _payment_or_404(db, organization_id, payment_id, for_update=True)
    touched = _apply_allocations(db, organization_id, payment, data.allocations, user)
    payment.revision += 1
    payment.updated_by = actor_name(user)
    _recompute_touched(db, touched)
    audit.record(
        db, organization_id=organization_id, actor=user, action="payment_allocate",
        entity_type="invoice_payment", entity_id=payment.id, entity_label=payment.payment_number,
        summary=f"Added {len(data.allocations)} allocation(s) on {payment.payment_number}", request=request,
    )
    db.commit()
    return _payment_out(db, organization_id, payment)


def verify_payment(
    db: Session,
    organization_id: str,
    payment_id: str,
    data: PaymentVerifyIn,
    user: User,
    request: Request | None,
) -> PaymentOut:
    require_cap(user, "invoice-processing:payment-verify")
    payment = _payment_or_404(db, organization_id, payment_id, for_update=True)
    if payment.is_reversed:
        raise HTTPException(409, "Cannot verify or reject a reversed payment")
    if payment.verification_status == data.decision:
        raise HTTPException(409, f"Payment is already {data.decision}")
    actor = actor_name(user)
    prev = payment.verification_status
    payment.verification_status = data.decision
    payment.verified_by_user_id = user.id
    payment.verified_by_name = actor
    payment.verified_at = now_utc()
    if data.remarks:
        payment.remarks = (payment.remarks + f" | [{data.decision}] {data.remarks}").strip(" |")[:1000]
    payment.revision += 1
    payment.updated_by = actor
    db.flush()

    touched = set(
        db.scalars(
            select(InvoicePaymentAllocation.canonical_invoice_id).where(
                InvoicePaymentAllocation.payment_id == payment.id,
                InvoicePaymentAllocation.status == "active",
            )
        ).all()
    )
    _recompute_touched(db, touched)
    for cid in touched:
        c = db.get(CanonicalInvoice, cid)
        if c:
            record_lifecycle_event(
                db, c, category="payment", event_type=f"payment_{data.decision}",
                from_state=prev, to_state=data.decision,
                summary=f"Payment {payment.payment_number} marked {data.decision}",
                details=data.remarks, user=user, reference_code=payment.payment_number,
            )
    audit.record(
        db, organization_id=organization_id, actor=user, action=f"payment_{data.decision}",
        entity_type="invoice_payment", entity_id=payment.id, entity_label=payment.payment_number,
        summary=f"Payment {payment.payment_number} {prev} -> {data.decision}", request=request,
    )
    db.commit()
    return _payment_out(db, organization_id, payment)


def reverse_payment(
    db: Session,
    organization_id: str,
    payment_id: str,
    data: ReverseReasonIn,
    user: User,
    request: Request | None,
) -> PaymentOut:
    """Auditable reversal of a payment and all its active allocations (never silently deleted)."""
    require_cap(user, "invoice-processing:payment-reverse")
    payment = _payment_or_404(db, organization_id, payment_id, for_update=True)
    if payment.is_reversed:
        raise HTTPException(409, "Payment is already reversed")
    ts = now_utc()
    actor = actor_name(user)
    payment.is_reversed = True
    payment.reversed_at = ts
    payment.reversed_by = actor
    payment.reversal_reason = data.reason
    payment.revision += 1
    payment.updated_by = actor

    allocs = db.scalars(
        select(InvoicePaymentAllocation).where(
            InvoicePaymentAllocation.payment_id == payment.id,
            InvoicePaymentAllocation.status == "active",
        )
    ).all()
    touched: set[str] = set()
    for a in allocs:
        a.status = "reversed"
        a.reversed_at = ts
        a.reversed_by = actor
        a.reversal_reason = data.reason
        touched.add(a.canonical_invoice_id)
    db.flush()
    _recompute_touched(db, touched)
    for cid in touched:
        c = db.get(CanonicalInvoice, cid)
        if c:
            record_lifecycle_event(
                db, c, category="payment", event_type="payment_reversed",
                summary=f"Payment {payment.payment_number} reversed: {data.reason}",
                user=user, reference_code=payment.payment_number,
            )
    audit.record(
        db, organization_id=organization_id, actor=user, action="payment_reverse",
        entity_type="invoice_payment", entity_id=payment.id, entity_label=payment.payment_number,
        summary=f"Reversed payment {payment.payment_number}: {data.reason}", request=request,
    )
    db.commit()
    return _payment_out(db, organization_id, payment)


def reverse_allocation(
    db: Session,
    organization_id: str,
    allocation_id: str,
    data: ReverseReasonIn,
    user: User,
    request: Request | None,
) -> PaymentOut:
    require_cap(user, "invoice-processing:payment-reverse")
    alloc = db.scalar(
        select(InvoicePaymentAllocation).where(
            InvoicePaymentAllocation.id == allocation_id,
            InvoicePaymentAllocation.organization_id == organization_id,
        )
    )
    if alloc is None:
        raise HTTPException(404, "Payment allocation not found")
    if alloc.status == "reversed":
        raise HTTPException(409, "Allocation is already reversed")
    payment = _payment_or_404(db, organization_id, alloc.payment_id, for_update=True)
    actor = actor_name(user)
    alloc.status = "reversed"
    alloc.reversed_at = now_utc()
    alloc.reversed_by = actor
    alloc.reversal_reason = data.reason
    db.flush()
    c = db.get(CanonicalInvoice, alloc.canonical_invoice_id)
    if c:
        recompute_canonical_state(db, c)
        record_lifecycle_event(
            db, c, category="payment", event_type="allocation_reversed",
            summary=f"Reversed allocation of {alloc.allocated_amount} {alloc.currency_code} from {payment.payment_number}: {data.reason}",
            user=user, reference_code=payment.payment_number,
        )
    audit.record(
        db, organization_id=organization_id, actor=user, action="allocation_reverse",
        entity_type="invoice_payment", entity_id=payment.id, entity_label=payment.payment_number,
        summary=f"Reversed allocation {alloc.id} ({alloc.allocated_amount} {alloc.currency_code}): {data.reason}",
        request=request,
    )
    db.commit()
    return _payment_out(db, organization_id, payment)


def list_payments(
    db: Session,
    organization_id: str,
    user: User,
    *,
    vendor_id: str = "",
    currency_code: str = "",
    verification_status: str = "",
    include_reversed: bool = True,
    unallocated_only: bool = False,
) -> list[PaymentOut]:
    require_cap(user, "invoice-processing:read")
    stmt = select(InvoicePayment).where(
        InvoicePayment.organization_id == organization_id,
        InvoicePayment.is_deleted.is_(False),
    )
    if vendor_id:
        stmt = stmt.where(InvoicePayment.vendor_id == vendor_id)
    if currency_code:
        stmt = stmt.where(InvoicePayment.currency_code == currency_code.upper())
    if verification_status:
        stmt = stmt.where(InvoicePayment.verification_status == verification_status)
    if not include_reversed:
        stmt = stmt.where(InvoicePayment.is_reversed.is_(False))
    rows = list(db.scalars(stmt.order_by(desc(InvoicePayment.payment_date), desc(InvoicePayment.created_at)).limit(500)).all())
    out = _batch_payment_out(db, organization_id, rows)
    if unallocated_only:
        out = [p for p in out if not p.is_reversed and p.unallocated_amount > ZERO]
    return out


def _payment_out(db: Session, organization_id: str, payment: InvoicePayment) -> PaymentOut:
    return _batch_payment_out(db, organization_id, [payment])[0]


def _batch_payment_out(db: Session, organization_id: str, rows: list[InvoicePayment]) -> list[PaymentOut]:
    if not rows:
        return []
    pids = [p.id for p in rows]
    alloc_rows = db.execute(
        select(InvoicePaymentAllocation, CanonicalInvoice.tracking_number, CanonicalInvoice.invoice_number)
        .join(CanonicalInvoice, CanonicalInvoice.id == InvoicePaymentAllocation.canonical_invoice_id)
        .where(
            InvoicePaymentAllocation.organization_id == organization_id,
            InvoicePaymentAllocation.payment_id.in_(pids),
        )
        .order_by(desc(InvoicePaymentAllocation.created_at))
    ).all()
    p_by_id = {p.id: p for p in rows}
    allocs_by_pid: dict[str, list[PaymentAllocationOut]] = defaultdict(list)
    active_sum: dict[str, Decimal] = defaultdict(lambda: ZERO)
    for a, tnum, inum in alloc_rows:
        p = p_by_id[a.payment_id]
        if a.status == "active":
            active_sum[a.payment_id] = q(active_sum[a.payment_id] + q(a.allocated_amount))
        allocs_by_pid[a.payment_id].append(
            PaymentAllocationOut(
                id=a.id, payment_id=a.payment_id, payment_number=p.payment_number,
                payment_reference=p.payment_reference, payment_date=p.payment_date,
                payment_verification_status=p.verification_status,
                canonical_invoice_id=a.canonical_invoice_id, tracking_number=tnum,
                invoice_number=inum, obligation_id=a.obligation_id,
                currency_code=a.currency_code, allocated_amount=q(a.allocated_amount),
                fx_rate_applied=a.fx_rate_applied, obligation_equivalent_amount=a.obligation_equivalent_amount,
                status=a.status, reversed_at=a.reversed_at, reversed_by=a.reversed_by,
                reversal_reason=a.reversal_reason, is_overallocation_override=a.is_overallocation_override,
                remarks=a.remarks, created_by=a.created_by, created_at=a.created_at,
            )
        )
    out: list[PaymentOut] = []
    for p in rows:
        allocated = ZERO if p.is_reversed else active_sum[p.id]
        unallocated = ZERO if p.is_reversed else q(q(p.gross_amount) - allocated)
        out.append(
            PaymentOut(
                id=p.id, payment_number=p.payment_number, vendor_id=p.vendor_id,
                vendor_code=p.vendor_code_snapshot, vendor_name=p.vendor_name_snapshot,
                company_name=p.company_name, payment_reference=p.payment_reference,
                epicor_payment_reference=p.epicor_payment_reference, payment_date=p.payment_date,
                currency_code=p.currency_code, gross_amount=q(p.gross_amount),
                allocated_amount=allocated, unallocated_amount=unallocated,
                exchange_rate_to_base=p.exchange_rate_to_base, source=p.source,
                verification_status=p.verification_status, verified_by_name=p.verified_by_name,
                verified_at=p.verified_at, is_reversed=p.is_reversed, reversed_at=p.reversed_at,
                reversed_by=p.reversed_by, reversal_reason=p.reversal_reason,
                attachment_id=p.attachment_id, reconciliation_batch_id=p.reconciliation_batch_id,
                remarks=p.remarks, created_by=p.created_by, created_at=p.created_at,
                allocations=allocs_by_pid.get(p.id, []),
            )
        )
    return out


# ---------------------------------------------------------------------------
# Adjustments & credit notes
# ---------------------------------------------------------------------------


def list_adjustments(
    db: Session, organization_id: str, user: User, *, canonical_invoice_id: str = "", status: str = ""
) -> list[AdjustmentOut]:
    require_cap(user, "invoice-processing:read")
    stmt = (
        select(InvoiceAdjustment, CanonicalInvoice.tracking_number, CanonicalInvoice.invoice_number)
        .join(CanonicalInvoice, CanonicalInvoice.id == InvoiceAdjustment.canonical_invoice_id)
        .where(
            InvoiceAdjustment.organization_id == organization_id,
            InvoiceAdjustment.is_deleted.is_(False),
        )
    )
    if canonical_invoice_id:
        stmt = stmt.where(InvoiceAdjustment.canonical_invoice_id == canonical_invoice_id)
    if status:
        stmt = stmt.where(InvoiceAdjustment.status == status)
    return [
        AdjustmentOut(
            can_decide=can_decide_adjustment(user, a),
            id=a.id, adjustment_number=a.adjustment_number, canonical_invoice_id=a.canonical_invoice_id,
            tracking_number=tnum, invoice_number=inum, obligation_id=a.obligation_id,
            adjustment_type=a.adjustment_type, currency_code=a.currency_code,
            signed_amount=q(a.signed_amount), adjustment_date=a.adjustment_date,
            reference_number=a.reference_number, status=a.status,
            approved_by_name=a.approved_by_name, approved_at=a.approved_at,
            reversed_at=a.reversed_at, reversed_by=a.reversed_by, reversal_reason=a.reversal_reason,
            reason=a.reason, created_by=a.created_by, created_at=a.created_at,
        )
        for a, tnum, inum in db.execute(stmt.order_by(desc(InvoiceAdjustment.created_at)).limit(500)).all()
    ]


def create_adjustment(
    db: Session, organization_id: str, data: AdjustmentCreateIn, user: User, request: Request | None
) -> AdjustmentOut:
    require_cap(user, "invoice-processing:adjustment-manage")
    require_cap(user, "invoice-processing:read")
    if q(data.signed_amount) == ZERO:
        raise HTTPException(422, "Adjustment amount cannot be zero")
    ccy = _check_currency(db, organization_id, data.currency_code)
    canonical = canonical_or_404(db, organization_id, data.canonical_invoice_id, for_update=True)
    if canonical.is_closed:
        raise HTTPException(409, "Cannot create an adjustment on a closed invoice")
    actor = actor_name(user)
    anum = next_code(db, InvoiceAdjustment, InvoiceAdjustment.adjustment_number, organization_id, f"ADJ-{data.adjustment_date.year}", 4)
    row = InvoiceAdjustment(
        organization_id=organization_id,
        adjustment_number=anum,
        canonical_invoice_id=canonical.id,
        obligation_id=data.obligation_id,
        adjustment_type=data.adjustment_type,
        currency_code=ccy,
        signed_amount=q(data.signed_amount),
        adjustment_date=data.adjustment_date,
        reference_number=data.reference_number,
        status="pending",
        attachment_id=data.attachment_id,
        reason=data.reason,
        created_by_user_id=user.id,
        created_by=actor,
        updated_by=actor,
    )
    db.add(row)
    db.flush()
    record_lifecycle_event(
        db, canonical, category="payment", event_type="adjustment_created",
        to_state="pending",
        summary=f"Created {data.adjustment_type} {anum}: {row.signed_amount} {ccy} (pending approval)",
        details=data.reason, user=user, reference_code=anum,
    )
    audit.record(
        db, organization_id=organization_id, actor=user, action="create",
        entity_type="invoice_adjustment", entity_id=row.id, entity_label=anum,
        summary=f"Created adjustment {anum} ({row.signed_amount} {ccy}) on {canonical.tracking_number}",
        request=request,
    )
    db.commit()
    return list_adjustments(db, organization_id, user, canonical_invoice_id=canonical.id)[0]


def decide_adjustment(
    db: Session, organization_id: str, adjustment_id: str, data: AdjustmentDecisionIn, user: User, request: Request | None
) -> AdjustmentOut:
    require_cap(user, "invoice-processing:adjustment-decide")
    require_cap(user, "invoice-processing:read")
    row = db.scalar(
        select(InvoiceAdjustment).where(
            InvoiceAdjustment.id == adjustment_id,
            InvoiceAdjustment.organization_id == organization_id,
            InvoiceAdjustment.is_deleted.is_(False),
        ).with_for_update().execution_options(populate_existing=True)
    )
    if row is None:
        raise HTTPException(404, "Adjustment not found")
    if row.status != "pending":
        raise HTTPException(409, f"Adjustment is already {row.status}")
    if not row.created_by_user_id:
        raise HTTPException(409, "The original adjustment creator must be verified before a decision.")
    if not can_decide_adjustment(user, row):
        raise HTTPException(403, "A different authorized user must decide this adjustment.")
    canonical = canonical_or_404(db, organization_id, row.canonical_invoice_id, for_update=True)
    actor = actor_name(user)
    row.status = data.decision
    row.approved_by_user_id = user.id
    row.approved_by_name = actor
    row.approved_at = now_utc()
    row.updated_by = actor
    db.flush()
    recompute_canonical_state(db, canonical)
    record_lifecycle_event(
        db, canonical, category="payment", event_type=f"adjustment_{data.decision}",
        from_state="pending", to_state=data.decision,
        summary=f"Adjustment {row.adjustment_number} ({row.signed_amount} {row.currency_code}) {data.decision}",
        details=data.remarks, user=user, reference_code=row.adjustment_number,
    )
    audit.record(
        db, organization_id=organization_id, actor=user, action=f"adjustment_{data.decision}",
        entity_type="invoice_adjustment", entity_id=row.id, entity_label=row.adjustment_number,
        summary=f"Adjustment {row.adjustment_number} {data.decision}", request=request,
    )
    db.commit()
    return next(a for a in list_adjustments(db, organization_id, user, canonical_invoice_id=canonical.id) if a.id == row.id)


def reverse_adjustment(
    db: Session, organization_id: str, adjustment_id: str, data: ReverseReasonIn, user: User, request: Request | None
) -> AdjustmentOut:
    require_cap(user, "invoice-processing:payment-reverse")
    row = db.scalar(
        select(InvoiceAdjustment).where(
            InvoiceAdjustment.id == adjustment_id,
            InvoiceAdjustment.organization_id == organization_id,
            InvoiceAdjustment.is_deleted.is_(False),
        )
    )
    if row is None:
        raise HTTPException(404, "Adjustment not found")
    if row.status != "approved":
        raise HTTPException(409, "Only approved adjustments can be reversed")
    canonical = canonical_or_404(db, organization_id, row.canonical_invoice_id, for_update=True)
    actor = actor_name(user)
    row.status = "reversed"
    row.reversed_at = now_utc()
    row.reversed_by = actor
    row.reversal_reason = data.reason
    row.updated_by = actor
    db.flush()
    recompute_canonical_state(db, canonical)
    record_lifecycle_event(
        db, canonical, category="payment", event_type="adjustment_reversed",
        from_state="approved", to_state="reversed",
        summary=f"Reversed adjustment {row.adjustment_number}: {data.reason}",
        user=user, reference_code=row.adjustment_number,
    )
    audit.record(
        db, organization_id=organization_id, actor=user, action="adjustment_reverse",
        entity_type="invoice_adjustment", entity_id=row.id, entity_label=row.adjustment_number,
        summary=f"Reversed adjustment {row.adjustment_number}: {data.reason}", request=request,
    )
    db.commit()
    return next(a for a in list_adjustments(db, organization_id, user, canonical_invoice_id=canonical.id) if a.id == row.id)


# ---------------------------------------------------------------------------
# Vendor Statements (native currency, never fabricated opening balance)
# ---------------------------------------------------------------------------


def vendor_statement(
    db: Session,
    organization_id: str,
    user: User,
    *,
    vendor_id: str,
    currency_code: str = "",
    date_from: date | None = None,
    date_to: date | None = None,
) -> VendorStatementOut:
    require_cap(user, "invoice-processing:read")
    vendor = db.scalar(
        select(Vendor).where(
            Vendor.id == vendor_id,
            Vendor.organization_id == organization_id,
            Vendor.is_deleted.is_(False),
        )
    )
    if vendor is None:
        raise HTTPException(404, "Vendor was not found")
    ws = get_workspace_settings(db, organization_id)
    ref_date = today_wat()

    inv_rows = list(
        db.scalars(
            select(CanonicalInvoice)
            .where(
                CanonicalInvoice.organization_id == organization_id,
                CanonicalInvoice.vendor_id == vendor.id,
                CanonicalInvoice.is_deleted.is_(False),
                CanonicalInvoice.intake_status.notin_(("cancelled", "rejected")),
            )
            .order_by(CanonicalInvoice.invoice_date, CanonicalInvoice.receipt_date, CanonicalInvoice.tracking_number)
        ).all()
    )
    inv_ids = [r.id for r in inv_rows]
    bal_map, _ = compute_invoice_currency_balances(db, organization_id, inv_ids)
    avail_ccy: set[str] = set()
    for r in inv_rows:
        if r.currency_code:
            avail_ccy.add(r.currency_code)
        for b in bal_map.get(r.id, []):
            avail_ccy.add(b.currency_code)
    sorted_ccy = sorted(avail_ccy)
    selected_ccy = currency_code.upper() if currency_code else (sorted_ccy[0] if sorted_ccy else "")

    idvs_map = dict(
        db.execute(
            select(Invoice.canonical_invoice_id, Invoice.idvs_number).where(
                Invoice.organization_id == organization_id,
                Invoice.canonical_invoice_id.in_(inv_ids),
                Invoice.is_active_idvs.is_(True),
                Invoice.is_deleted.is_(False),
            )
        ).all()
    ) if inv_ids else {}

    dispute_invs = set(
        db.scalars(
            select(InvoiceException.canonical_invoice_id).where(
                InvoiceException.organization_id == organization_id,
                InvoiceException.canonical_invoice_id.in_(inv_ids),
                InvoiceException.is_deleted.is_(False),
                InvoiceException.status.in_(("open", "under_investigation")),
            )
        ).all()
    ) if inv_ids else set()

    # Determine opening balance ONLY when date_from is provided AND prior records have no unreconciled legacy gaps
    opening_supported = False
    opening_balance: Decimal | None = None
    opening_note = (
        "No prior-period cutoff selected; showing all recorded native-currency items. "
        "Opening balances are never fabricated from incomplete historical data."
    )
    if date_from is not None:
        prior_rows = [r for r in inv_rows if (r.invoice_date or r.receipt_date) and (r.invoice_date or r.receipt_date) < date_from]  # type: ignore[operator]
        has_legacy_gap = any(r.legacy_paid_unreconciled for r in prior_rows)
        has_missing_oblig = any(
            not any(b.currency_code == selected_ccy and b.obligation_status == "confirmed" for b in bal_map.get(r.id, []))
            for r in prior_rows
            if r.currency_code == selected_ccy
        )
        if not has_legacy_gap and not has_missing_oblig:
            ob_sum = ZERO
            for r in prior_rows:
                b = next((x for x in bal_map.get(r.id, []) if x.currency_code == selected_ccy), None)
                if b:
                    ob_sum = q(ob_sum + b.outstanding_amount)
            opening_supported = True
            opening_balance = ob_sum
            opening_note = f"Computed from confirmed prior-period obligations before {date_from.isoformat()} (no unreconciled legacy gaps)."
        else:
            opening_note = (
                f"Opening balance before {date_from.isoformat()} is withheld because prior-period "
                "records contain unreconciled legacy paid dates or unconfirmed obligations."
            )

    lines: list[VendorStatementLineOut] = []
    tot_oblig = ZERO
    tot_paid = ZERO
    tot_adj = ZERO
    tot_out = ZERO

    for r in inv_rows:
        eff_date = r.invoice_date or r.receipt_date
        if date_from is not None and (eff_date is None or eff_date < date_from):
            continue
        if date_to is not None and (eff_date is None or eff_date > date_to):
            continue
        b = next((x for x in bal_map.get(r.id, []) if x.currency_code == selected_ccy), None)
        if b is None:
            if selected_ccy and r.currency_code != selected_ccy:
                continue
            ob_amt = ZERO
            paid_amt = ZERO
            adj_amt = ZERO
            out_amt = ZERO
        else:
            ob_amt = b.obligation_amount
            paid_amt = b.verified_paid_amount
            adj_amt = b.approved_adjustments
            out_amt = b.outstanding_amount

        due_st, days_od = derive_due_status(
            due_date=r.due_date, due_date_confirmed=r.due_date_confirmed,
            payment_status=r.payment_status, intake_status=r.intake_status,
            is_closed=r.is_closed, as_of=ref_date, due_soon_days=ws.due_soon_days,
        )
        stage = derive_lifecycle_stage(
            intake_status=r.intake_status, idvs_status=r.idvs_status,
            accounts_status=r.accounts_status, epicor_status=r.epicor_status,
            payment_status=r.payment_status, is_closed=r.is_closed,
        )
        lines.append(
            VendorStatementLineOut(
                canonical_invoice_id=r.id,
                tracking_number=r.tracking_number,
                invoice_date=r.invoice_date,
                receipt_date=r.receipt_date,
                invoice_number=r.invoice_number,
                idvs_number=idvs_map.get(r.id, ""),
                epicor_ap_ref=r.epicor_ap_ref,
                currency_code=selected_ccy or r.currency_code,
                obligation_amount=ob_amt,
                verified_paid_amount=paid_amt,
                approved_adjustments=adj_amt,
                outstanding_amount=out_amt,
                due_date=r.due_date,
                due_date_confirmed=r.due_date_confirmed,
                due_status=due_st,
                days_overdue=days_od,
                lifecycle_stage=stage,
                is_on_hold=r.is_on_hold,
                has_open_dispute=r.id in dispute_invs,
                legacy_paid_unreconciled=r.legacy_paid_unreconciled,
            )
        )
        tot_oblig = q(tot_oblig + ob_amt)
        tot_paid = q(tot_paid + paid_amt)
        tot_adj = q(tot_adj + adj_amt)
        tot_out = q(tot_out + out_amt)

    closing = q((opening_balance or ZERO) + tot_out) if opening_supported else tot_out
    return VendorStatementOut(
        disclaimer=STATEMENT_DISCLAIMER,
        vendor_id=vendor.id,
        vendor_code=vendor.vendor_code,
        vendor_name=vendor.vendor_name,
        currency_code=selected_ccy,
        date_from=date_from,
        date_to=date_to,
        opening_balance_supported=opening_supported,
        opening_balance_note=opening_note,
        opening_balance=opening_balance,
        period_obligations=tot_oblig,
        period_payments=tot_paid,
        period_adjustments=tot_adj,
        closing_outstanding=closing,
        lines=lines,
        available_currencies=sorted_ccy,
    )
