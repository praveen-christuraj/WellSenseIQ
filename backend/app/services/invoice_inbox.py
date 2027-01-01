"""Invoice Inbox, canonical invoice CRUD, duplicate detection, IDVS handover & unified register."""

from __future__ import annotations

import hashlib
import math
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any

from fastapi import HTTPException, Request, UploadFile
from sqlalchemy import and_, asc, desc, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.file_safety import detected_mime
from app.domain.invoice_lifecycle import (
    HUNDRED,
    INTAKE_TRANSITIONS,
    TERMINAL_OR_HANDED_OVER_INTAKE,
    ZERO,
    normalize_invoice_number,
    q,
)
from app.models.afe import Afe
from app.models.invoice_management import (
    CanonicalInvoice,
    InvoiceAccountsEvent,
    InvoiceAdjustment,
    InvoiceDocumentChecklist,
    InvoiceEpicorEvent,
    InvoiceException,
    InvoiceFollowup,
    InvoiceLifecycleEvent,
    InvoiceOperationalAllocation,
    InvoicePayment,
    InvoicePaymentAllocation,
    InvoiceSavedView,
    InvoiceSettlementObligation,
)
from app.models.invoice_processing import (
    Invoice,
    InvoiceAttachment,
    InvoiceDescriptionCategory,
    InvoiceLocation,
    InvoicePaymentTerm,
)
from app.models.master_data import Currency
from app.models.entities import User
from app.models.rig_well import Block, Rig, Well
from app.models.vendor_master import PurchaseOrder, Vendor
from app.schemas.invoice_management import (
    AccountsEventOut,
    AdjustmentOut,
    AssignInvoiceIn,
    AttachmentSummaryOut,
    BulkAssignIn,
    CancelIdvsDraftIn,
    CanonicalInvoiceCreateIn,
    CanonicalInvoiceDetailOut,
    CanonicalInvoiceUpdateIn,
    CloseInvoiceIn,
    CreateIdvsFromInvoiceIn,
    CreateIdvsFromInvoiceOut,
    DocumentChecklistItemIn,
    DocumentChecklistItemOut,
    DuplicateCheckIn,
    DuplicateCheckOut,
    DuplicateFlagIn,
    DuplicateMatchOut,
    EpicorEventOut,
    ExceptionOut,
    FollowupOut,
    HoldActionIn,
    IdvsExemptIn,
    InboxQueueCountsOut,
    IntakeTransitionIn,
    LifecycleEventOut,
    LinkedIdvsOut,
    ObligationOut,
    OperationalAllocationIn,
    OperationalAllocationOut,
    PaginatedInvoicesOut,
    PaymentAllocationOut,
    ReleaseHoldIn,
    SavedViewIn,
    SavedViewOut,
)
from app.schemas.invoice_processing import InvoiceLineIn, InvoiceSave
from app.services import audit, workflow
from app.services.invoice_shared import (
    actor_name,
    batch_build_summaries,
    canonical_or_404,
    get_workspace_settings,
    can_decide_adjustment,
    has_cap,
    next_code,
    now_utc,
    recompute_canonical_state,
    record_lifecycle_event,
    require_cap,
    sync_obligations_from_idvs,
    today_wat,
)
from app.services.storage_quota import reserve_storage

ALLOWED_DOC_EXTENSIONS = {
    ".pdf", ".png", ".jpg", ".jpeg", ".webp", ".gif", ".tif", ".tiff", ".bmp",
    ".xlsx", ".xls", ".csv", ".doc", ".docx", ".txt",
}
MAX_DOC_BYTES = 25 * 1024 * 1024

DEFAULT_CHECKLIST_TYPES = (
    ("original_invoice", True),
    ("po_so", False),
    ("service_completion", False),
    ("delivery_note", False),
    ("timesheet", False),
    ("job_ticket", False),
)


def _clean(text: str) -> str:
    return " ".join(text.replace("\x00", "").split()).strip()


def _resolve_optional(db: Session, model: Any, row_id: str | None, org_id: str, label: str) -> Any | None:
    if not row_id:
        return None
    stmt = select(model).where(model.id == row_id, model.organization_id == org_id)
    if hasattr(model, "is_deleted"):
        stmt = stmt.where(model.is_deleted.is_(False))
    obj = db.scalar(stmt)
    if obj is None:
        raise HTTPException(422, f"Selected {label} was not found in this workspace")
    return obj


def _active_idvs_for(db: Session, org_id: str, canonical_id: str) -> Invoice | None:
    return db.scalar(
        select(Invoice).where(
            Invoice.organization_id == org_id,
            Invoice.canonical_invoice_id == canonical_id,
            Invoice.is_active_idvs.is_(True),
            Invoice.is_deleted.is_(False),
        )
    )


def _has_blocking_exception(db: Session, org_id: str, canonical_id: str, gate: str) -> list[InvoiceException]:
    col = getattr(InvoiceException, gate)
    return list(
        db.scalars(
            select(InvoiceException).where(
                InvoiceException.organization_id == org_id,
                InvoiceException.canonical_invoice_id == canonical_id,
                InvoiceException.is_deleted.is_(False),
                InvoiceException.status.in_(("open", "under_investigation")),
                InvoiceException.is_blocking.is_(True),
                col.is_(True),
            )
        ).all()
    )


def check_duplicates(db: Session, organization_id: str, data: DuplicateCheckIn) -> DuplicateCheckOut:
    """Configurable exact and potential duplicate detection (never silently merges)."""
    ws = get_workspace_settings(db, organization_id)
    norm_num = normalize_invoice_number(data.invoice_number)
    matches: dict[str, tuple[CanonicalInvoice, str, list[str]]] = {}

    def add_match(row: CanonicalInvoice, kind: str, reason: str) -> None:
        if data.exclude_invoice_id and row.id == data.exclude_invoice_id:
            return
        if row.id in matches:
            prev_row, prev_kind, prev_reasons = matches[row.id]
            new_kind = "exact" if (prev_kind == "exact" or kind == "exact") else "potential"
            if reason not in prev_reasons:
                prev_reasons.append(reason)
            matches[row.id] = (prev_row, new_kind, prev_reasons)
        else:
            matches[row.id] = (row, kind, [reason])

    base_filter = [
        CanonicalInvoice.organization_id == organization_id,
        CanonicalInvoice.is_deleted.is_(False),
        CanonicalInvoice.intake_status.notin_(("rejected", "cancelled")),
    ]

    if ws.dup_check_invoice_number and norm_num:
        rows = db.scalars(
            select(CanonicalInvoice).where(*base_filter, CanonicalInvoice.normalized_invoice_number == norm_num)
        ).all()
        for r in rows:
            if data.vendor_id and r.vendor_id == data.vendor_id:
                add_match(r, "exact", "Same vendor and normalized invoice number")
            elif not data.vendor_id or not r.vendor_id:
                add_match(r, "potential", "Same normalized invoice number (vendor not yet confirmed)")

    if ws.dup_check_amount_date and data.vendor_id and data.original_amount is not None and data.currency_code:
        amt = q(data.original_amount)
        ccy = data.currency_code.upper()
        stmt = select(CanonicalInvoice).where(
            *base_filter,
            CanonicalInvoice.vendor_id == data.vendor_id,
            CanonicalInvoice.currency_code == ccy,
            CanonicalInvoice.original_amount == amt,
        )
        if data.invoice_date is not None:
            win = timedelta(days=int(ws.dup_date_window_days or 0))
            stmt = stmt.where(
                CanonicalInvoice.invoice_date >= data.invoice_date - win,
                CanonicalInvoice.invoice_date <= data.invoice_date + win,
            )
        for r in db.scalars(stmt).all():
            add_match(r, "potential", f"Same vendor, currency ({ccy}) and amount ({amt}) within {ws.dup_date_window_days}d")

    if ws.dup_check_po_amount and data.order_id and data.original_amount is not None and data.currency_code:
        amt = q(data.original_amount)
        ccy = data.currency_code.upper()
        for r in db.scalars(
            select(CanonicalInvoice).where(
                *base_filter,
                CanonicalInvoice.order_id == data.order_id,
                CanonicalInvoice.currency_code == ccy,
                CanonicalInvoice.original_amount == amt,
            )
        ).all():
            add_match(r, "potential", f"Same PO/SO order, currency ({ccy}) and amount ({amt})")

    if ws.dup_check_file_hash and data.file_sha256:
        cids = db.scalars(
            select(InvoiceAttachment.canonical_invoice_id).where(
                InvoiceAttachment.organization_id == organization_id,
                InvoiceAttachment.checksum_sha256 == data.file_sha256,
                InvoiceAttachment.is_deleted.is_(False),
                InvoiceAttachment.canonical_invoice_id.is_not(None),
            )
        ).all()
        if cids:
            for r in db.scalars(select(CanonicalInvoice).where(*base_filter, CanonicalInvoice.id.in_(cids))).all():
                add_match(r, "potential", "Identical supporting document file checksum (SHA-256)")

    out_items = [
        DuplicateMatchOut(
            invoice_id=r.id,
            tracking_number=r.tracking_number,
            invoice_number=r.invoice_number,
            vendor_name=r.vendor_name_snapshot,
            invoice_date=r.invoice_date,
            currency_code=r.currency_code,
            original_amount=r.original_amount,
            intake_status=r.intake_status,
            match_type=kind,  # type: ignore[arg-type]
            reasons=reasons,
        )
        for r, kind, reasons in sorted(matches.values(), key=lambda x: (0 if x[1] == "exact" else 1, x[0].created_at))
    ]
    return DuplicateCheckOut(
        has_exact=any(m.match_type == "exact" for m in out_items),
        has_potential=any(m.match_type == "potential" for m in out_items),
        matches=out_items,
    )


def _validate_and_write_allocations(
    db: Session,
    canonical: CanonicalInvoice,
    items: list[OperationalAllocationIn],
) -> None:
    if not items:
        return
    total_pct = q(sum((q(i.allocation_percent) for i in items), ZERO))
    if total_pct != HUNDRED:
        raise HTTPException(
            422,
            f"Operational allocation percentages must total 100.000% (currently {total_pct}%)",
        )
    db.execute(
        InvoiceOperationalAllocation.__table__.delete().where(
            InvoiceOperationalAllocation.canonical_invoice_id == canonical.id
        )
    )
    ref_amt = canonical.original_amount
    for idx, item in enumerate(items):
        block = _resolve_optional(db, Block, item.block_id, canonical.organization_id, "block")
        rig = _resolve_optional(db, Rig, item.rig_id, canonical.organization_id, "rig")
        well = _resolve_optional(db, Well, item.well_id, canonical.organization_id, "well")
        afe = _resolve_optional(db, Afe, item.afe_id, canonical.organization_id, "AFE")
        if well:
            if rig and well.rig_id != rig.id:
                raise HTTPException(422, f"Allocation row {idx + 1}: well does not belong to selected rig")
            if block and well.block_id != block.id:
                raise HTTPException(422, f"Allocation row {idx + 1}: well does not belong to selected block")
        alloc_amt = item.allocated_amount
        if alloc_amt is None and ref_amt is not None:
            alloc_amt = q(ref_amt * q(item.allocation_percent) / HUNDRED)
        db.add(
            InvoiceOperationalAllocation(
                organization_id=canonical.organization_id,
                canonical_invoice_id=canonical.id,
                block_id=block.id if block else None,
                rig_id=rig.id if rig else None,
                well_id=well.id if well else None,
                afe_id=afe.id if afe else None,
                cost_centre=item.cost_centre,
                project=item.project,
                allocation_percent=q(item.allocation_percent),
                allocated_amount=q(alloc_amt) if alloc_amt is not None else None,
                currency_code=(item.currency_code or canonical.currency_code).upper(),
                notes=item.notes,
                sort_order=idx,
            )
        )


def register_invoice(
    db: Session,
    organization_id: str,
    data: CanonicalInvoiceCreateIn,
    user: User,
    request: Request | None,
) -> CanonicalInvoiceDetailOut:
    """Register a newly received vendor invoice in Invoice Inbox (partial intake allowed)."""
    require_cap(user, "invoice-processing:inbox-register")

    # Idempotency check (safe retries / double-clicks)
    if data.idempotency_key:
        existing = db.scalar(
            select(CanonicalInvoice).where(
                CanonicalInvoice.organization_id == organization_id,
                CanonicalInvoice.idempotency_key == data.idempotency_key,
            )
        )
        if existing is not None:
            return get_canonical_invoice_detail(db, organization_id, existing.id, user)

    if not data.invoice_number and not data.vendor_id and not data.vendor_name_fallback and not data.service_description:
        raise HTTPException(
            422,
            "Provide at least one identifying detail (vendor, vendor invoice number, or service description) to register an invoice",
        )

    vendor = _resolve_optional(db, Vendor, data.vendor_id, organization_id, "vendor")
    order = _resolve_optional(db, PurchaseOrder, data.order_id, organization_id, "PO/SO order")
    if order and vendor and order.vendor_id != vendor.id:
        raise HTTPException(422, "Selected PO/SO order does not belong to the selected vendor")
    block = _resolve_optional(db, Block, data.block_id, organization_id, "block")
    rig = _resolve_optional(db, Rig, data.rig_id, organization_id, "rig")
    well = _resolve_optional(db, Well, data.well_id, organization_id, "well")
    if well:
        if rig and well.rig_id != rig.id:
            raise HTTPException(422, "Selected well does not belong to the selected rig")
        if block and well.block_id != block.id:
            raise HTTPException(422, "Selected well does not belong to the selected block")
        rig = well.rig
        block = well.block_record
    afe = _resolve_optional(db, Afe, data.afe_id, organization_id, "AFE")
    location = _resolve_optional(db, InvoiceLocation, data.location_id, organization_id, "invoice location")
    desc_cat = _resolve_optional(db, InvoiceDescriptionCategory, data.description_category_id, organization_id, "description category")
    term = _resolve_optional(db, InvoicePaymentTerm, data.payment_term_id, organization_id, "payment term")
    if data.currency_code:
        if not db.scalar(
            select(Currency.id).where(
                Currency.organization_id == organization_id,
                Currency.currency_code == data.currency_code.upper(),
                Currency.is_deleted.is_(False),
            )
        ):
            raise HTTPException(422, f"Currency {data.currency_code} is not available in Master Data")
    assignee = _resolve_optional(db, User, data.assigned_user_id, organization_id, "assigned user")
    coordinator = _resolve_optional(db, User, data.coordinator_user_id, organization_id, "coordinator")

    # Duplicate check
    dup = check_duplicates(
        db,
        organization_id,
        DuplicateCheckIn(
            vendor_id=vendor.id if vendor else None,
            invoice_number=data.invoice_number,
            invoice_date=data.invoice_date,
            original_amount=data.original_amount,
            currency_code=data.currency_code,
            order_id=order.id if order else None,
        ),
    )
    dup_status = "none"
    dup_of_id = None
    override_by = ""
    override_at = None
    override_reason = ""
    if dup.has_exact:
        if not data.override_duplicate:
            first = dup.matches[0]
            raise HTTPException(
                409,
                f"Exact duplicate detected: matches {first.tracking_number} ({first.invoice_number}). "
                "Review the existing invoice or submit with authorized duplicate override and reason.",
            )
        require_cap(user, "invoice-processing:duplicate-override", "You do not have permission to override an exact duplicate invoice")
        if len(data.duplicate_override_reason.strip()) < 5:
            raise HTTPException(422, "Provide a written reason (at least 5 characters) when overriding an exact duplicate")
        dup_status = "exact_override"
        dup_of_id = dup.matches[0].invoice_id
        override_by = actor_name(user)
        override_at = now_utc()
        override_reason = data.duplicate_override_reason.strip()
    elif dup.has_potential:
        dup_status = "potential"
        dup_of_id = dup.matches[0].invoice_id

    ts = now_utc()
    actor = actor_name(user)
    receipt_dt = data.receipt_date or today_wat()
    yr = receipt_dt.year
    tracking = next_code(db, CanonicalInvoice, CanonicalInvoice.tracking_number, organization_id, f"INV-{yr}")

    # Due date calculation policy: never fabricate if unknown; only set confirmed when explicit
    # or explicitly derived from invoice_date + confirmed payment term / tenure.
    tenure = data.payment_tenure_days
    if tenure is None and term is not None:
        tenure = term.payment_days
    due_date = data.due_date
    due_confirmed = data.due_date_confirmed
    due_source = data.due_date_source
    if due_date is not None and not due_source:
        due_confirmed = True
        due_source = "manual_intake"
    elif due_date is None and data.invoice_date is not None and tenure is not None and data.due_date_confirmed:
        due_date = data.invoice_date + timedelta(days=int(tenure))
        due_source = "payment_term"

    row = CanonicalInvoice(
        organization_id=organization_id,
        tracking_number=tracking,
        invoice_number=data.invoice_number,
        normalized_invoice_number=normalize_invoice_number(data.invoice_number),
        invoice_date=data.invoice_date,
        receipt_date=receipt_dt,
        receipt_time=data.receipt_time,
        receipt_method=data.receipt_method,
        received_by=data.received_by or actor,
        vendor_id=vendor.id if vendor else None,
        vendor_code_snapshot=vendor.vendor_code if vendor else "",
        vendor_name_snapshot=vendor.vendor_name if vendor else data.vendor_name_fallback,
        order_id=order.id if order else None,
        order_number_snapshot=order.order_number if order else "",
        contract_reference=data.contract_reference,
        company_name=data.company_name,
        department=data.department,
        project=data.project,
        cost_centre=data.cost_centre,
        service_category=data.service_category or (desc_cat.category_name if desc_cat else ""),
        block_id=block.id if block else None,
        rig_id=rig.id if rig else None,
        well_id=well.id if well else None,
        afe_id=afe.id if afe else None,
        location_id=location.id if location else None,
        description_category_id=desc_cat.id if desc_cat else None,
        service_description=data.service_description,
        service_from=data.service_from,
        service_to=data.service_to,
        currency_code=data.currency_code.upper(),
        original_amount=q(data.original_amount) if data.original_amount is not None else None,
        estimated_tax_amount=q(data.estimated_tax_amount) if data.estimated_tax_amount is not None else None,
        payment_term_id=term.id if term else None,
        payment_tenure_days=tenure,
        due_date=due_date,
        due_date_confirmed=due_confirmed,
        due_date_source=due_source,
        priority=data.priority,
        assigned_user_id=assignee.id if assignee else user.id,
        assigned_user_name=actor_name(assignee) if assignee else actor,
        assigned_team=data.assigned_team,
        coordinator_user_id=coordinator.id if coordinator else user.id,
        coordinator_name=actor_name(coordinator) if coordinator else actor,
        source_reference=data.source_reference,
        missing_doc_notes=data.missing_doc_notes,
        remarks=data.remarks,
        intake_status="received",
        duplicate_status=dup_status,
        duplicate_of_id=dup_of_id,
        duplicate_override_reason=override_reason,
        duplicate_override_by=override_by,
        duplicate_override_at=override_at,
        next_follow_up_date=data.next_follow_up_date,
        pending_action=data.pending_action or "Screen invoice and verify supporting documents",
        stage_entered_at=ts,
        last_activity_at=ts,
        idempotency_key=data.idempotency_key,
        created_by=actor,
        updated_by=actor,
    )
    db.add(row)
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        if data.idempotency_key:
            again = db.scalar(
                select(CanonicalInvoice).where(
                    CanonicalInvoice.organization_id == organization_id,
                    CanonicalInvoice.idempotency_key == data.idempotency_key,
                )
            )
            if again is not None:
                return get_canonical_invoice_detail(db, organization_id, again.id, user)
        raise HTTPException(409, "A duplicate invoice was registered concurrently. Reload and inspect the existing record.") from exc

    # Seed document checklist
    if data.initial_checklist:
        for item in data.initial_checklist:
            db.add(
                InvoiceDocumentChecklist(
                    organization_id=organization_id,
                    canonical_invoice_id=row.id,
                    document_type=item.document_type,
                    is_required=item.is_required,
                    status=item.status,
                    attachment_id=item.attachment_id,
                    remarks=item.remarks,
                    updated_by=actor,
                )
            )
    else:
        for doc_type, req in DEFAULT_CHECKLIST_TYPES:
            db.add(
                InvoiceDocumentChecklist(
                    organization_id=organization_id,
                    canonical_invoice_id=row.id,
                    document_type=doc_type,
                    is_required=req,
                    status="pending",
                    updated_by=actor,
                )
            )

    if data.operational_allocations:
        _validate_and_write_allocations(db, row, data.operational_allocations)

    record_lifecycle_event(
        db,
        row,
        category="intake",
        event_type="registered",
        summary=f"Registered invoice {row.invoice_number or '(number pending)'} in Invoice Inbox as {row.tracking_number}",
        details=f"Duplicate status: {dup_status}" + (f" — {override_reason}" if override_reason else ""),
        user=user,
        to_state="received",
        reference_code=row.tracking_number,
    )
    if dup_status == "exact_override":
        audit.record(
            db, organization_id=organization_id, actor=user, action="duplicate_override",
            entity_type="invoice_record", entity_id=row.id, entity_label=row.tracking_number,
            summary=f"Overrode exact duplicate warning for {row.tracking_number}: {override_reason}",
            request=request,
        )
    elif dup_status == "potential":
        # Create a non-blocking duplicate-review exception so it appears in duplicate review queue
        exc_num = next_code(db, InvoiceException, InvoiceException.exception_number, organization_id, f"EXC-{yr}", 4)
        db.add(
            InvoiceException(
                organization_id=organization_id,
                exception_number=exc_num,
                canonical_invoice_id=row.id,
                category="duplicate_review",
                severity="medium",
                is_blocking=False,
                blocks_idvs_create=False,
                blocks_accounts_submit=True,
                blocks_payment=False,
                blocks_closure=True,
                pauses_sla=False,
                status="open",
                title="Potential duplicate invoice requires review",
                description="; ".join(dup.matches[0].reasons) if dup.matches else "Potential duplicate detected at intake",
                raised_by_user_id=user.id,
                raised_by_name=actor,
                raised_at=ts,
                created_by=actor,
                updated_by=actor,
            )
        )

    recompute_canonical_state(db, row)
    audit.record(
        db, organization_id=organization_id, actor=user, action="create",
        entity_type="invoice_record", entity_id=row.id, entity_label=row.tracking_number,
        summary=f"Registered canonical invoice {row.tracking_number} ({row.vendor_name_snapshot or 'vendor pending'})",
        request=request,
    )
    db.commit()
    return get_canonical_invoice_detail(db, organization_id, row.id, user)


def update_invoice(
    db: Session,
    organization_id: str,
    invoice_id: str,
    data: CanonicalInvoiceUpdateIn,
    user: User,
    request: Request | None,
) -> CanonicalInvoiceDetailOut:
    """Edit permitted intake/tracking fields, locking core commercial identity once IDVS is submitted."""
    require_cap(user, "invoice-processing:inbox-register")
    row = canonical_or_404(db, organization_id, invoice_id, for_update=True)
    if row.is_closed or row.intake_status == "cancelled":
        raise HTTPException(409, "Closed or cancelled invoices cannot be edited")
    if data.expected_revision is not None and data.expected_revision != row.revision:
        raise HTTPException(409, "This invoice was modified in another session. Reload before saving.")

    active_idvs = _active_idvs_for(db, organization_id, row.id)
    commercial_locked = active_idvs is not None and (
        active_idvs.approval_status not in ("draft", "returned") or active_idvs.status != "draft"
    )
    patch = data.model_dump(exclude_unset=True, exclude={"expected_revision"})
    locked_fields = {"vendor_id", "invoice_number", "currency_code", "original_amount", "invoice_date"}
    if commercial_locked:
        changed_locked = [f for f in locked_fields if f in patch and patch[f] != getattr(row, f)]
        if changed_locked:
            raise HTTPException(
                409,
                f"Cannot modify {', '.join(changed_locked)} after the linked IDVS has been submitted or approved. "
                "Record a credit/debit adjustment or return the IDVS instead.",
            )

    if "vendor_id" in patch:
        v = _resolve_optional(db, Vendor, patch["vendor_id"], organization_id, "vendor")
        row.vendor_id = v.id if v else None
        row.vendor_code_snapshot = v.vendor_code if v else ""
        row.vendor_name_snapshot = v.vendor_name if v else ""
    if "order_id" in patch:
        o = _resolve_optional(db, PurchaseOrder, patch["order_id"], organization_id, "PO/SO order")
        if o and row.vendor_id and o.vendor_id != row.vendor_id:
            raise HTTPException(422, "Selected PO/SO order does not belong to the invoice vendor")
        row.order_id = o.id if o else None
        row.order_number_snapshot = o.order_number if o else ""
    for fk_field, model, lbl in (
        ("block_id", Block, "block"),
        ("rig_id", Rig, "rig"),
        ("well_id", Well, "well"),
        ("afe_id", Afe, "AFE"),
        ("location_id", InvoiceLocation, "invoice location"),
        ("description_category_id", InvoiceDescriptionCategory, "description category"),
        ("payment_term_id", InvoicePaymentTerm, "payment term"),
    ):
        if fk_field in patch:
            obj = _resolve_optional(db, model, patch[fk_field], organization_id, lbl)
            setattr(row, fk_field, obj.id if obj else None)
    if "currency_code" in patch and patch["currency_code"]:
        ccy = str(patch["currency_code"]).upper()
        if not db.scalar(
            select(Currency.id).where(Currency.organization_id == organization_id, Currency.currency_code == ccy, Currency.is_deleted.is_(False))
        ):
            raise HTTPException(422, f"Currency {ccy} is not available in Master Data")
        row.currency_code = ccy
    if "assigned_user_id" in patch:
        u = _resolve_optional(db, User, patch["assigned_user_id"], organization_id, "assigned user")
        row.assigned_user_id = u.id if u else None
        row.assigned_user_name = actor_name(u) if u else ""
    if "coordinator_user_id" in patch:
        u = _resolve_optional(db, User, patch["coordinator_user_id"], organization_id, "coordinator")
        row.coordinator_user_id = u.id if u else None
        row.coordinator_name = actor_name(u) if u else ""

    handled = {
        "vendor_id", "order_id", "block_id", "rig_id", "well_id", "afe_id", "location_id",
        "description_category_id", "payment_term_id", "currency_code", "assigned_user_id", "coordinator_user_id",
    }
    for key, val in patch.items():
        if key in handled:
            continue
        if key in ("original_amount", "estimated_tax_amount") and val is not None:
            val = q(val)
        setattr(row, key, val)
    if "invoice_number" in patch:
        row.normalized_invoice_number = normalize_invoice_number(row.invoice_number)

    row.revision += 1
    row.updated_by = actor_name(user)
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(409, "Updating this invoice conflicts with an existing invoice for the same vendor and number.") from exc

    recompute_canonical_state(db, row)
    record_lifecycle_event(
        db, row, category="intake", event_type="updated",
        summary=f"Updated intake fields: {', '.join(sorted(patch.keys())) or 'no changes'}",
        user=user,
    )
    audit.record(
        db, organization_id=organization_id, actor=user, action="update",
        entity_type="invoice_record", entity_id=row.id, entity_label=row.tracking_number,
        summary=f"Updated canonical invoice {row.tracking_number}", request=request,
    )
    db.commit()
    return get_canonical_invoice_detail(db, organization_id, row.id, user)


def transition_intake(
    db: Session,
    organization_id: str,
    invoice_id: str,
    data: IntakeTransitionIn,
    user: User,
    request: Request | None,
) -> CanonicalInvoiceDetailOut:
    require_cap(user, "invoice-processing:inbox-screen")
    row = canonical_or_404(db, organization_id, invoice_id, for_update=True)
    if row.is_closed:
        raise HTTPException(409, "Closed invoices cannot transition intake status")
    if data.target_status not in INTAKE_TRANSITIONS.get(row.intake_status, frozenset()):
        raise HTTPException(409, f"Cannot transition intake status from {row.intake_status} to {data.target_status}")
    if data.target_status in ("rejected", "cancelled") and len(data.remarks.strip()) < 3:
        raise HTTPException(422, f"Provide a written reason when marking an invoice {data.target_status}")
    if data.target_status == "cancelled":
        has_verified_pay = db.scalar(
            select(InvoicePaymentAllocation.id)
            .join(InvoicePayment, InvoicePayment.id == InvoicePaymentAllocation.payment_id)
            .where(
                InvoicePaymentAllocation.canonical_invoice_id == row.id,
                InvoicePaymentAllocation.status == "active",
                InvoicePayment.verification_status == "verified",
                InvoicePayment.is_reversed.is_(False),
            )
        )
        if has_verified_pay:
            raise HTTPException(409, "Reverse active verified payment allocations before cancelling this invoice")
    if data.target_status == "ready_for_idvs":
        missing = _missing_idvs_readiness_fields(db, row, require_screening=False)
        if missing:
            raise HTTPException(422, "Cannot mark Ready for IDVS: " + "; ".join(missing))

    prev = row.intake_status
    row.intake_status = data.target_status
    if data.missing_doc_notes is not None:
        row.missing_doc_notes = data.missing_doc_notes
    if data.target_status == "missing_documents":
        row.pending_action = "Obtain missing supporting documents"
    elif data.target_status == "ready_for_idvs":
        row.pending_action = "Create IDVS draft"
    elif data.target_status in ("rejected", "cancelled"):
        row.pending_action = ""
    row.revision += 1
    row.updated_by = actor_name(user)
    recompute_canonical_state(db, row)
    record_lifecycle_event(
        db, row, category="intake", event_type=f"intake_{data.target_status}",
        from_state=prev, to_state=data.target_status,
        summary=f"Intake status changed from {prev} to {data.target_status}",
        details=data.remarks, user=user,
    )
    audit.record(
        db, organization_id=organization_id, actor=user, action="intake_transition",
        entity_type="invoice_record", entity_id=row.id, entity_label=row.tracking_number,
        summary=f"{row.tracking_number}: {prev} -> {data.target_status}" + (f" — {data.remarks}" if data.remarks else ""),
        request=request,
    )
    db.commit()
    return get_canonical_invoice_detail(db, organization_id, row.id, user)


def assign_invoice(
    db: Session, organization_id: str, invoice_id: str, data: AssignInvoiceIn, user: User, request: Request | None
) -> CanonicalInvoiceDetailOut:
    require_cap(user, "invoice-processing:inbox-register")
    row = canonical_or_404(db, organization_id, invoice_id, for_update=True)
    assignee = _resolve_optional(db, User, data.assigned_user_id, organization_id, "assigned user")
    coord = _resolve_optional(db, User, data.coordinator_user_id, organization_id, "coordinator") if data.coordinator_user_id is not None else None
    row.assigned_user_id = assignee.id if assignee else None
    row.assigned_user_name = actor_name(assignee) if assignee else ""
    row.assigned_team = data.assigned_team
    if data.coordinator_user_id is not None:
        row.coordinator_user_id = coord.id if coord else None
        row.coordinator_name = actor_name(coord) if coord else ""
    if data.pending_action is not None:
        row.pending_action = data.pending_action
    if data.next_follow_up_date is not None:
        row.next_follow_up_date = data.next_follow_up_date
    row.revision += 1
    row.updated_by = actor_name(user)
    row.last_activity_at = now_utc()
    record_lifecycle_event(
        db, row, category="intake", event_type="assigned",
        summary=f"Assigned to {row.assigned_user_name or 'unassigned'}" + (f" ({row.assigned_team})" if row.assigned_team else ""),
        details=data.remarks, user=user,
    )
    if assignee and assignee.id != user.id:
        workflow.notify(
            db,
            organization_id=organization_id,
            recipients=[assignee],
            title=f"Invoice {row.tracking_number} assigned to you",
            message=f"{row.vendor_name_snapshot or 'Vendor pending'} — {row.invoice_number or 'number pending'}",
            action_path=f"/invoice-processing/canonical/{row.id}",
            actor=user,
            entity_type="invoice_record",
            entity_id=row.id,
        )
    audit.record(
        db, organization_id=organization_id, actor=user, action="assign",
        entity_type="invoice_record", entity_id=row.id, entity_label=row.tracking_number,
        summary=f"Assigned {row.tracking_number} to {row.assigned_user_name or 'unassigned'}", request=request,
    )
    db.commit()
    return get_canonical_invoice_detail(db, organization_id, row.id, user)


def bulk_assign(db: Session, organization_id: str, data: BulkAssignIn, user: User, request: Request | None) -> int:
    require_cap(user, "invoice-processing:inbox-register")
    assignee = _resolve_optional(db, User, data.assigned_user_id, organization_id, "assigned user")
    rows = db.scalars(
        select(CanonicalInvoice).where(
            CanonicalInvoice.organization_id == organization_id,
            CanonicalInvoice.id.in_(data.ids),
            CanonicalInvoice.is_deleted.is_(False),
        )
    ).all()
    ts = now_utc()
    actor = actor_name(user)
    for r in rows:
        r.assigned_user_id = assignee.id if assignee else None
        r.assigned_user_name = actor_name(assignee) if assignee else ""
        r.assigned_team = data.assigned_team
        r.updated_by = actor
        r.last_activity_at = ts
    audit.record(
        db, organization_id=organization_id, actor=user, action="bulk_assign",
        entity_type="invoice_record", entity_label=f"{len(rows)} invoice(s)",
        summary=f"Assigned {len(rows)} invoice(s) to {actor_name(assignee) if assignee else 'unassigned'}",
        request=request,
    )
    db.commit()
    return len(rows)


def hold_invoice(
    db: Session, organization_id: str, invoice_id: str, data: HoldActionIn, user: User, request: Request | None
) -> CanonicalInvoiceDetailOut:
    require_cap(user, "invoice-processing:exception-manage")
    row = canonical_or_404(db, organization_id, invoice_id, for_update=True)
    if row.is_closed or row.intake_status in ("cancelled", "rejected"):
        raise HTTPException(409, "Cannot place a closed, cancelled or rejected invoice on hold")
    ts = now_utc()
    actor = actor_name(user)
    row.is_on_hold = True
    row.hold_reason = data.reason
    row.hold_since = ts
    row.hold_by = actor
    row.revision += 1
    row.updated_by = actor
    exc_num = next_code(db, InvoiceException, InvoiceException.exception_number, organization_id, f"EXC-{today_wat().year}", 4)
    db.add(
        InvoiceException(
            organization_id=organization_id,
            exception_number=exc_num,
            canonical_invoice_id=row.id,
            category="hold",
            severity="high",
            is_blocking=True,
            blocks_idvs_create=data.blocks_idvs_create,
            blocks_accounts_submit=data.blocks_accounts_submit,
            blocks_payment=data.blocks_payment,
            blocks_closure=True,
            pauses_sla=data.pauses_sla,
            status="open",
            title="Invoice placed on hold",
            description=data.reason,
            raised_by_user_id=user.id,
            raised_by_name=actor,
            raised_at=ts,
            created_by=actor,
            updated_by=actor,
        )
    )
    db.flush()
    recompute_canonical_state(db, row)
    record_lifecycle_event(
        db, row, category="exception", event_type="hold_placed",
        to_state="on_hold", summary=f"Placed on hold: {data.reason}",
        details=f"SLA paused: {data.pauses_sla}", user=user, reference_code=exc_num,
    )
    audit.record(
        db, organization_id=organization_id, actor=user, action="hold",
        entity_type="invoice_record", entity_id=row.id, entity_label=row.tracking_number,
        summary=f"Placed {row.tracking_number} on hold: {data.reason}", request=request,
    )
    db.commit()
    return get_canonical_invoice_detail(db, organization_id, row.id, user)


def release_hold(
    db: Session, organization_id: str, invoice_id: str, data: ReleaseHoldIn, user: User, request: Request | None
) -> CanonicalInvoiceDetailOut:
    require_cap(user, "invoice-processing:exception-manage")
    row = canonical_or_404(db, organization_id, invoice_id, for_update=True)
    if not row.is_on_hold:
        raise HTTPException(409, "Invoice is not currently on hold")
    ts = now_utc()
    actor = actor_name(user)
    row.is_on_hold = False
    row.hold_reason = ""
    row.hold_since = None
    row.hold_by = ""
    row.revision += 1
    row.updated_by = actor
    open_holds = db.scalars(
        select(InvoiceException).where(
            InvoiceException.organization_id == organization_id,
            InvoiceException.canonical_invoice_id == row.id,
            InvoiceException.category == "hold",
            InvoiceException.status.in_(("open", "under_investigation")),
            InvoiceException.is_deleted.is_(False),
        )
    ).all()
    for h in open_holds:
        h.status = "resolved"
        h.resolution_remarks = data.remarks
        h.resolved_by_user_id = user.id
        h.resolved_by_name = actor
        h.resolved_at = ts
        h.updated_by = actor
    db.flush()
    recompute_canonical_state(db, row)
    record_lifecycle_event(
        db, row, category="exception", event_type="hold_released",
        from_state="on_hold", to_state=row.exception_status,
        summary=f"Hold released: {data.remarks}", user=user,
    )
    audit.record(
        db, organization_id=organization_id, actor=user, action="hold_release",
        entity_type="invoice_record", entity_id=row.id, entity_label=row.tracking_number,
        summary=f"Released hold on {row.tracking_number}: {data.remarks}", request=request,
    )
    db.commit()
    return get_canonical_invoice_detail(db, organization_id, row.id, user)


def flag_duplicate(
    db: Session, organization_id: str, invoice_id: str, data: DuplicateFlagIn, user: User, request: Request | None
) -> CanonicalInvoiceDetailOut:
    require_cap(user, "invoice-processing:inbox-screen")
    if data.duplicate_status == "exact_override":
        require_cap(user, "invoice-processing:duplicate-override")
        if len(data.reason.strip()) < 5:
            raise HTTPException(422, "Provide a reason for overriding an exact duplicate")
    row = canonical_or_404(db, organization_id, invoice_id, for_update=True)
    if data.duplicate_of_id:
        if data.duplicate_of_id == row.id:
            raise HTTPException(422, "An invoice cannot be flagged as a duplicate of itself")
        canonical_or_404(db, organization_id, data.duplicate_of_id)
    prev = row.duplicate_status
    row.duplicate_status = data.duplicate_status
    row.duplicate_of_id = data.duplicate_of_id
    if data.duplicate_status == "exact_override":
        row.duplicate_override_reason = data.reason.strip()
        row.duplicate_override_by = actor_name(user)
        row.duplicate_override_at = now_utc()
    row.revision += 1
    row.updated_by = actor_name(user)
    record_lifecycle_event(
        db, row, category="duplicate", event_type=f"duplicate_{data.duplicate_status}",
        from_state=prev, to_state=data.duplicate_status,
        summary=f"Duplicate classification set to {data.duplicate_status}",
        details=data.reason, user=user,
    )
    db.commit()
    return get_canonical_invoice_detail(db, organization_id, row.id, user)


def save_operational_allocations(
    db: Session, organization_id: str, invoice_id: str, items: list[OperationalAllocationIn], user: User, request: Request | None
) -> CanonicalInvoiceDetailOut:
    require_cap(user, "invoice-processing:inbox-register")
    row = canonical_or_404(db, organization_id, invoice_id, for_update=True)
    if not items:
        db.execute(
            InvoiceOperationalAllocation.__table__.delete().where(
                InvoiceOperationalAllocation.canonical_invoice_id == row.id
            )
        )
    else:
        _validate_and_write_allocations(db, row, items)
    row.revision += 1
    row.updated_by = actor_name(user)
    row.last_activity_at = now_utc()
    record_lifecycle_event(
        db, row, category="intake", event_type="allocations_updated",
        summary=f"Saved {len(items)} operational allocation split(s)", user=user,
    )
    audit.record(
        db, organization_id=organization_id, actor=user, action="update",
        entity_type="invoice_record", entity_id=row.id, entity_label=row.tracking_number,
        summary=f"Updated {len(items)} operational allocation row(s)", request=request,
    )
    db.commit()
    return get_canonical_invoice_detail(db, organization_id, row.id, user)


def save_checklist(
    db: Session, organization_id: str, invoice_id: str, items: list[DocumentChecklistItemIn], user: User
) -> CanonicalInvoiceDetailOut:
    require_cap(user, "invoice-processing:inbox-screen")
    row = canonical_or_404(db, organization_id, invoice_id, for_update=True)
    actor = actor_name(user)
    existing = {
        c.document_type: c
        for c in db.scalars(
            select(InvoiceDocumentChecklist).where(InvoiceDocumentChecklist.canonical_invoice_id == row.id)
        ).all()
    }
    for item in items:
        c = existing.get(item.document_type)
        if c is None:
            c = InvoiceDocumentChecklist(
                organization_id=organization_id,
                canonical_invoice_id=row.id,
                document_type=item.document_type,
            )
            db.add(c)
        c.is_required = item.is_required
        c.status = item.status
        c.attachment_id = item.attachment_id
        c.remarks = item.remarks
        c.updated_by = actor
        c.updated_at = now_utc()
    row.last_activity_at = now_utc()
    db.commit()
    return get_canonical_invoice_detail(db, organization_id, row.id, user)


def upload_canonical_attachments(
    db: Session,
    organization_id: str,
    invoice_id: str,
    files: list[UploadFile],
    *,
    document_type: str = "other",
    label: str = "",
    notes: str = "",
    supersedes_attachment_id: str | None = None,
    user: User,
    request: Request | None,
) -> list[AttachmentSummaryOut]:
    """Upload supporting documents to existing ``invoice_attachments`` (zero duplication across Inbox/IDVS)."""
    require_cap(user, "invoice-processing:document-upload")
    row = canonical_or_404(db, organization_id, invoice_id)
    if not files:
        raise HTTPException(422, "Choose at least one supporting document")
    if len(files) > 20:
        raise HTTPException(422, "Upload at most 20 documents at a time")

    active_idvs = _active_idvs_for(db, organization_id, row.id)
    version_num = 1
    if supersedes_attachment_id:
        prev = db.scalar(
            select(InvoiceAttachment).where(
                InvoiceAttachment.id == supersedes_attachment_id,
                InvoiceAttachment.organization_id == organization_id,
                InvoiceAttachment.canonical_invoice_id == row.id,
            )
        )
        if prev is None:
            raise HTTPException(404, "Superseded attachment not found on this invoice")
        version_num = int(prev.version_number or 1) + 1

    existing_checksums = set(
        db.scalars(
            select(InvoiceAttachment.checksum_sha256).where(
                InvoiceAttachment.organization_id == organization_id,
                or_(
                    InvoiceAttachment.canonical_invoice_id == row.id,
                    InvoiceAttachment.invoice_id == (active_idvs.id if active_idvs else "__none__"),
                ),
                InvoiceAttachment.is_deleted.is_(False),
            )
        ).all()
    )
    saved: list[InvoiceAttachment] = []
    actor = actor_name(user)
    ws = get_workspace_settings(db, organization_id)

    for upload in files:
        file_name = _clean(Path(upload.filename or "").name)[:300]
        suffix = Path(file_name).suffix.lower()
        if not file_name or suffix not in ALLOWED_DOC_EXTENSIONS:
            raise HTTPException(422, f"{file_name or 'File'} has an unsupported file type")
        content = upload.file.read(MAX_DOC_BYTES + 1)
        if not content:
            raise HTTPException(422, f"{file_name} is empty")
        if len(content) > MAX_DOC_BYTES:
            raise HTTPException(413, f"{file_name} exceeds the 25 MB per-document limit")
        checksum = hashlib.sha256(content).hexdigest()
        if checksum in existing_checksums:
            raise HTTPException(409, f"{file_name} is already attached to this invoice")
        existing_checksums.add(checksum)
        reserve_storage(db, organization_id, len(content))
        content_type = detected_mime(file_name, content)[:120]
        att = InvoiceAttachment(
            organization_id=organization_id,
            invoice_id=active_idvs.id if active_idvs else None,
            canonical_invoice_id=row.id,
            file_name=file_name,
            content_type=content_type,
            size_bytes=len(content),
            checksum_sha256=checksum,
            document_type=document_type[:40],
            version_number=version_num,
            supersedes_attachment_id=supersedes_attachment_id,
            label=_clean(label)[:200],
            notes=_clean(notes)[:500],
            content=content,
            uploaded_by_user_id=user.id,
            uploaded_by_name=actor,
            created_by=actor,
            updated_by=actor,
        )
        db.add(att)
        saved.append(att)

        # Cross-invoice SHA-256 duplicate flag
        if ws.dup_check_file_hash and row.duplicate_status == "none":
            other = db.scalar(
                select(InvoiceAttachment.canonical_invoice_id).where(
                    InvoiceAttachment.organization_id == organization_id,
                    InvoiceAttachment.checksum_sha256 == checksum,
                    InvoiceAttachment.canonical_invoice_id != row.id,
                    InvoiceAttachment.canonical_invoice_id.is_not(None),
                    InvoiceAttachment.is_deleted.is_(False),
                )
            )
            if other:
                row.duplicate_status = "potential"
                row.duplicate_of_id = other

    db.flush()
    # Mark matching checklist item as received if still pending/missing
    if saved and document_type != "other":
        chk = db.scalar(
            select(InvoiceDocumentChecklist).where(
                InvoiceDocumentChecklist.canonical_invoice_id == row.id,
                InvoiceDocumentChecklist.document_type == document_type,
            )
        )
        if chk and chk.status in ("pending", "missing"):
            chk.status = "received"
            chk.attachment_id = saved[0].id
            chk.updated_by = actor
            chk.updated_at = now_utc()

    for att in saved:
        record_lifecycle_event(
            db, row, category="document", event_type="uploaded",
            summary=f"Uploaded {att.file_name} (v{att.version_number}, {att.document_type})",
            user=user, reference_code=att.file_name,
        )
        audit.record(
            db, organization_id=organization_id, actor=user, action="document_upload",
            entity_type="invoice_attachment", entity_id=att.id, entity_label=att.file_name,
            summary=f"Attached {att.file_name} to canonical invoice {row.tracking_number}",
            request=request,
        )
    row.last_activity_at = now_utc()
    db.commit()
    return [_att_summary(a) for a in saved]


def _att_summary(a: InvoiceAttachment) -> AttachmentSummaryOut:
    is_pdf = a.content_type.lower() == "application/pdf"
    return AttachmentSummaryOut(
        id=a.id,
        invoice_id=a.invoice_id,
        canonical_invoice_id=a.canonical_invoice_id,
        file_name=a.file_name,
        content_type=a.content_type,
        size_bytes=a.size_bytes,
        checksum_sha256=a.checksum_sha256,
        document_type=a.document_type or "other",
        version_number=int(a.version_number or 1),
        supersedes_attachment_id=a.supersedes_attachment_id,
        is_locked_evidence=bool(a.is_locked_evidence),
        label=a.label,
        notes=a.notes,
        uploaded_by_name=a.uploaded_by_name,
        is_pdf=is_pdf,
        can_inline=is_pdf,
        created_at=a.created_at,
    )


# ---------------------------------------------------------------------------
# Primary workflow: Invoice Inbox -> Create IDVS (atomic, concurrency-safe)
# ---------------------------------------------------------------------------


def _missing_idvs_readiness_fields(
    db: Session,
    row: CanonicalInvoice,
    *,
    location_override: str | None = None,
    require_screening: bool | None = None,
) -> list[str]:
    ws = get_workspace_settings(db, row.organization_id)
    need_screen = ws.require_screening_before_idvs if require_screening is None else require_screening
    blockers: list[str] = []
    if row.is_closed:
        blockers.append("Invoice is closed")
    if row.intake_status in ("rejected", "cancelled"):
        blockers.append(f"Invoice is {row.intake_status}")
    if row.idvs_exempt:
        blockers.append("Invoice is marked IDVS-exempt")
    if row.duplicate_status == "confirmed_duplicate":
        blockers.append("Invoice is flagged as a confirmed duplicate")
    if row.is_on_hold:
        blockers.append("Invoice is currently on hold")
    if need_screen and row.intake_status not in ("validated", "ready_for_idvs", "handed_over"):
        blockers.append(f"Invoice must be screened as Validated or Ready for IDVS (currently {row.intake_status})")
    if not row.vendor_id:
        blockers.append("Vendor is required")
    if not row.invoice_number:
        blockers.append("Vendor invoice number is required")
    if not row.invoice_date:
        blockers.append("Invoice date is required")
    if not row.currency_code:
        blockers.append("Invoice currency is required")
    if not (location_override or row.location_id):
        blockers.append("Invoice location is required")
    if not row.service_description:
        blockers.append("Service description is required")
    if ws.require_required_docs_before_idvs:
        missing_docs = db.scalars(
            select(InvoiceDocumentChecklist.document_type).where(
                InvoiceDocumentChecklist.canonical_invoice_id == row.id,
                InvoiceDocumentChecklist.is_required.is_(True),
                InvoiceDocumentChecklist.status.notin_(("received", "verified", "not_applicable")),
            )
        ).all()
        if missing_docs:
            blockers.append(f"Required supporting documents missing: {', '.join(missing_docs)}")
    blk_exc = _has_blocking_exception(db, row.organization_id, row.id, "blocks_idvs_create")
    if blk_exc:
        blockers.append(f"Unresolved blocking exception(s): {', '.join(e.exception_number for e in blk_exc[:5])}")
    return blockers


def create_idvs_from_invoice(
    db: Session,
    organization_id: str,
    invoice_id: str,
    data: CreateIdvsFromInvoiceIn,
    user: User,
    request: Request | None,
) -> CreateIdvsFromInvoiceOut:
    """Backend-enforced, atomic, idempotent, concurrency-safe Inbox -> IDVS creation.

    Implements every step of §9.1:
    1-5. Auth, tenant scope, invoice read + IDVS create permission, load canonical row (locked).
    6-9. Validate eligibility, required fields, screening rules, unresolved blocking exceptions.
    10. If an active linked IDVS already exists, return it idempotently (``already_existed=True``).
    11-13. Invoke the existing ``invoice_processing._write_invoice`` service to create the draft,
           prepopulating compatible fields and establishing the permanent ``canonical_invoice_id`` link.
    14-16. Link pre-uploaded ``invoice_attachments`` (zero byte copy), record audit + lifecycle
           event, recompute state, and commit atomically.
    17-18. Return ``idvs_id`` and existing editor route ``/invoice-processing/idvs/{id}``.
    """
    require_cap(user, "invoice-processing:read")
    require_cap(user, "invoice-processing:create", "IDVS creation permission (invoice-processing:create) is required")

    row = canonical_or_404(db, organization_id, invoice_id, for_update=True)

    # Step 10: Check existing active linked IDVS (idempotent / double-click safe)
    existing = _active_idvs_for(db, organization_id, row.id)
    if existing is not None:
        return CreateIdvsFromInvoiceOut(
            canonical_invoice_id=row.id,
            idvs_id=existing.id,
            idvs_number=existing.idvs_number,
            editor_route=f"/invoice-processing/idvs/{existing.id}",
            already_existed=True,
        )

    # Validate eligibility & readiness
    blockers = _missing_idvs_readiness_fields(db, row, location_override=data.location_id)
    if blockers:
        raise HTTPException(422, "Cannot create IDVS: " + "; ".join(blockers))

    loc_id = data.location_id or row.location_id
    if not (loc_id and row.vendor_id and row.invoice_date):
        raise HTTPException(status_code=422, detail="Location, vendor and invoice date are required for IDVS")
    if data.location_id and not row.location_id:
        row.location_id = data.location_id

    initial_price = q(row.original_amount) if row.original_amount is not None else ZERO
    payload = InvoiceSave(
        idvs_date=data.idvs_date or today_wat(),
        invoice_number=row.invoice_number,
        invoice_date=row.invoice_date,
        invoice_received_date=row.receipt_date or today_wat(),
        vendor_id=row.vendor_id,
        order_id=row.order_id,
        block_id=row.block_id,
        rig_id=row.rig_id,
        well_id=row.well_id,
        location_id=loc_id,
        description_category_id=row.description_category_id,
        service_description=row.service_description,
        service_from=row.service_from,
        service_to=row.service_to,
        currency_code=row.currency_code,
        payment_term_id=data.payment_term_id or row.payment_term_id,
        payment_tenure_days=(
            data.payment_tenure_days if data.payment_tenure_days is not None else row.payment_tenure_days
        ),
        remarks=data.remarks or row.remarks,
        lines=[
            InvoiceLineIn(
                description=row.service_description[:500] or f"Invoice {row.invoice_number}",
                invoice_quantity=Decimal("1.000"),
                invoice_unit_price=initial_price,
                verified_quantity=Decimal("1.000"),
                verified_unit_price=initial_price,
            )
        ],
    )

    from app.services.invoice_processing import _write_invoice

    try:
        idvs = _write_invoice(
            db,
            organization_id,
            payload,
            user,
            request,
            canonical_invoice_id=row.id,
            allow_duplicate_override=(row.duplicate_status == "exact_override"),
        )
        # Attach pre-uploaded inbox documents directly to the new IDVS without duplicating bytes
        db.execute(
            InvoiceAttachment.__table__.update()
            .where(
                InvoiceAttachment.organization_id == organization_id,
                InvoiceAttachment.canonical_invoice_id == row.id,
                InvoiceAttachment.invoice_id.is_(None),
                InvoiceAttachment.is_deleted.is_(False),
            )
            .values(invoice_id=idvs.id)
        )
        # Keep intake_status = 'ready_for_idvs' until the IDVS is submitted into approval (consistent handover rule)
        if row.intake_status == "validated":
            row.intake_status = "ready_for_idvs"
        row.pending_action = f"Complete & submit {idvs.idvs_number}"
        row.revision += 1
        row.updated_by = actor_name(user)
        sync_obligations_from_idvs(db, row, idvs, user)
        recompute_canonical_state(db, row)
        record_lifecycle_event(
            db,
            row,
            category="idvs",
            event_type="idvs_created_from_inbox",
            summary=f"Created linked IDVS draft {idvs.idvs_number} from Invoice Inbox",
            user=user,
            to_state="draft",
            reference_code=idvs.idvs_number,
            idvs_id=idvs.id,
        )
        audit.record(
            db, organization_id=organization_id, actor=user, action="create_idvs",
            entity_type="invoice_record", entity_id=row.id, entity_label=row.tracking_number,
            summary=f"Created linked IDVS {idvs.idvs_number} for {row.tracking_number}",
            request=request,
        )
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        # Concurrent request won the partial unique index uq_invoice_idvs_one_active_per_canonical
        winner = _active_idvs_for(db, organization_id, row.id)
        if winner is not None:
            return CreateIdvsFromInvoiceOut(
                canonical_invoice_id=row.id,
                idvs_id=winner.id,
                idvs_number=winner.idvs_number,
                editor_route=f"/invoice-processing/idvs/{winner.id}",
                already_existed=True,
            )
        raise HTTPException(409, "Could not create IDVS due to a concurrent duplicate conflict.") from exc

    return CreateIdvsFromInvoiceOut(
        canonical_invoice_id=row.id,
        idvs_id=idvs.id,
        idvs_number=idvs.idvs_number,
        editor_route=f"/invoice-processing/idvs/{idvs.id}",
        already_existed=False,
    )


def cancel_idvs_draft(
    db: Session,
    organization_id: str,
    invoice_id: str,
    data: CancelIdvsDraftIn,
    user: User,
    request: Request | None,
) -> CanonicalInvoiceDetailOut:
    """Cancel an active draft/returned IDVS while preserving audit history so a new IDVS may be created."""
    require_cap(user, "invoice-processing:idvs-cancel")
    row = canonical_or_404(db, organization_id, invoice_id, for_update=True)
    idvs = _active_idvs_for(db, organization_id, row.id)
    if idvs is None:
        raise HTTPException(404, "No active IDVS is linked to this invoice")
    if data.idvs_id and idvs.id != data.idvs_id:
        raise HTTPException(409, "The specified IDVS is not the active IDVS for this invoice")
    if idvs.status != "draft" or idvs.approval_status not in ("draft", "returned", "not_required"):
        raise HTTPException(409, "Only an unsubmitted Draft or Returned IDVS can be cancelled")

    ts = now_utc()
    actor = actor_name(user)
    idvs.is_active_idvs = False
    idvs.cancelled_at = ts
    idvs.cancelled_by = actor
    idvs.cancellation_reason = data.reason
    idvs.updated_by = actor

    # Keep canonical attachments detached from the cancelled IDVS so a replacement draft inherits them cleanly
    db.execute(
        InvoiceAttachment.__table__.update()
        .where(
            InvoiceAttachment.organization_id == organization_id,
            InvoiceAttachment.canonical_invoice_id == row.id,
            InvoiceAttachment.invoice_id == idvs.id,
        )
        .values(invoice_id=None)
    )
    # Supersede any draft obligations sourced from this cancelled IDVS
    db.execute(
        InvoiceSettlementObligation.__table__.update()
        .where(
            InvoiceSettlementObligation.organization_id == organization_id,
            InvoiceSettlementObligation.source_idvs_id == idvs.id,
            InvoiceSettlementObligation.status == "draft",
        )
        .values(status="superseded", updated_by=actor)
    )
    if row.intake_status == "handed_over":
        row.intake_status = "ready_for_idvs"
    row.pending_action = "Create replacement IDVS draft"
    row.revision += 1
    row.updated_by = actor
    recompute_canonical_state(db, row)
    record_lifecycle_event(
        db, row, category="idvs", event_type="idvs_draft_cancelled",
        from_state="draft", to_state="cancelled",
        summary=f"Cancelled draft IDVS {idvs.idvs_number}: {data.reason}",
        user=user, reference_code=idvs.idvs_number, idvs_id=idvs.id,
    )
    audit.record(
        db, organization_id=organization_id, actor=user, action="idvs_cancel",
        entity_type="invoice_idvs", entity_id=idvs.id, entity_label=idvs.idvs_number,
        summary=f"Cancelled draft IDVS {idvs.idvs_number}: {data.reason}", request=request,
    )
    db.commit()
    return get_canonical_invoice_detail(db, organization_id, row.id, user)


def grant_idvs_exemption(
    db: Session,
    organization_id: str,
    invoice_id: str,
    data: IdvsExemptIn,
    user: User,
    request: Request | None,
) -> CanonicalInvoiceDetailOut:
    """Mark a legitimate invoice as not requiring an IDVS and optionally hand over to Accounts."""
    require_cap(user, "invoice-processing:idvs-cancel")
    row = canonical_or_404(db, organization_id, invoice_id, for_update=True)
    if _active_idvs_for(db, organization_id, row.id) is not None:
        raise HTTPException(409, "Cannot mark IDVS-exempt while an active IDVS exists")
    if row.is_closed or row.intake_status in ("rejected", "cancelled"):
        raise HTTPException(409, "Closed, cancelled or rejected invoices cannot be exempted")

    ts = now_utc()
    actor = actor_name(user)
    row.idvs_exempt = True
    row.idvs_exempt_reason = data.reason
    row.idvs_exempt_by = actor
    row.idvs_exempt_at = ts
    if data.hand_over_now:
        row.intake_status = "handed_over"
        row.pending_action = "Submit to Accounts"
    if data.confirm_obligation_from_original:
        require_cap(user, "invoice-processing:payment-verify")
        if not row.currency_code or row.original_amount is None:
            raise HTTPException(422, "Currency and original amount are required to confirm obligation")
        existing_ob = db.scalar(
            select(InvoiceSettlementObligation).where(
                InvoiceSettlementObligation.organization_id == organization_id,
                InvoiceSettlementObligation.canonical_invoice_id == row.id,
                InvoiceSettlementObligation.currency_code == row.currency_code,
                InvoiceSettlementObligation.is_deleted.is_(False),
                InvoiceSettlementObligation.status.in_(("draft", "confirmed")),
            )
        )
        if existing_ob is None:
            db.add(
                InvoiceSettlementObligation(
                    organization_id=organization_id,
                    canonical_invoice_id=row.id,
                    currency_code=row.currency_code,
                    obligation_amount=q(row.original_amount),
                    obligation_basis="original_invoice",
                    status="confirmed",
                    confirmed_by_user_id=user.id,
                    confirmed_by_name=actor,
                    confirmed_at=ts,
                    remarks=f"Confirmed on IDVS exemption: {data.reason}",
                    created_by=actor,
                    updated_by=actor,
                )
            )
    row.revision += 1
    row.updated_by = actor
    recompute_canonical_state(db, row)
    record_lifecycle_event(
        db, row, category="intake", event_type="idvs_exempt",
        to_state=row.intake_status, summary=f"Marked IDVS-exempt: {data.reason}", user=user,
    )
    audit.record(
        db, organization_id=organization_id, actor=user, action="idvs_exempt",
        entity_type="invoice_record", entity_id=row.id, entity_label=row.tracking_number,
        summary=f"Exempted {row.tracking_number} from IDVS: {data.reason}", request=request,
    )
    db.commit()
    return get_canonical_invoice_detail(db, organization_id, row.id, user)


def close_invoice(
    db: Session,
    organization_id: str,
    invoice_id: str,
    data: CloseInvoiceIn,
    user: User,
    request: Request | None,
) -> CanonicalInvoiceDetailOut:
    """Formally close an invoice after confirmed settlement and zero blocking exceptions."""
    require_cap(user, "invoice-processing:close")
    row = canonical_or_404(db, organization_id, invoice_id, for_update=True)
    if row.is_closed:
        raise HTTPException(409, "Invoice is already closed")
    recompute_canonical_state(db, row, touch_activity=False)
    blk = _has_blocking_exception(db, organization_id, row.id, "blocks_closure")
    if blk:
        raise HTTPException(409, f"Resolve blocking exception(s) before closing: {', '.join(e.exception_number for e in blk)}")
    if row.payment_status != "fully_settled":
        if data.allow_legacy_reconciled_override and row.legacy_paid_unreconciled:
            require_cap(user, "invoice-processing:payment-verify")
        else:
            raise HTTPException(
                409,
                f"Invoice cannot be closed until every confirmed currency obligation is fully settled "
                f"(current payment status: {row.payment_status}).",
            )
    ts = now_utc()
    actor = actor_name(user)
    row.is_closed = True
    row.closed_at = ts
    row.closed_by = actor
    row.closure_remarks = data.remarks
    row.pending_action = ""
    row.revision += 1
    row.updated_by = actor
    recompute_canonical_state(db, row)
    record_lifecycle_event(
        db, row, category="closure", event_type="closed",
        to_state="closed", summary=f"Invoice closed: {data.remarks}", user=user,
    )
    audit.record(
        db, organization_id=organization_id, actor=user, action="close",
        entity_type="invoice_record", entity_id=row.id, entity_label=row.tracking_number,
        summary=f"Closed canonical invoice {row.tracking_number}: {data.remarks}", request=request,
    )
    db.commit()
    return get_canonical_invoice_detail(db, organization_id, row.id, user)


# ---------------------------------------------------------------------------
# Inbox queue counts & unified server-side paginated listing
# ---------------------------------------------------------------------------


def _apply_inbox_queue(stmt: Any, queue: str, user_id: str) -> Any:
    active_inbox_cond = CanonicalInvoice.intake_status.notin_(list(TERMINAL_OR_HANDED_OVER_INTAKE))
    if queue == "all_incoming":
        return stmt.where(active_inbox_cond)
    if queue == "newly_received":
        return stmt.where(CanonicalInvoice.intake_status == "received")
    if queue == "awaiting_screening":
        return stmt.where(CanonicalInvoice.intake_status.in_(("received", "screening_pending")))
    if queue == "missing_documents":
        return stmt.where(CanonicalInvoice.intake_status == "missing_documents")
    if queue == "awaiting_clarification":
        return stmt.where(CanonicalInvoice.intake_status.in_(("missing_information", "under_clarification")))
    if queue == "duplicate_review":
        return stmt.where(CanonicalInvoice.duplicate_status.in_(("potential", "confirmed_duplicate")))
    if queue == "ready_for_idvs":
        return stmt.where(CanonicalInvoice.intake_status == "ready_for_idvs", CanonicalInvoice.idvs_status == "not_created")
    if queue == "idvs_draft_created":
        return stmt.where(active_inbox_cond, CanonicalInvoice.idvs_status == "draft")
    if queue == "returned_for_correction":
        return stmt.where(or_(CanonicalInvoice.idvs_status == "returned", CanonicalInvoice.accounts_status == "returned"))
    if queue == "on_hold":
        return stmt.where(CanonicalInvoice.is_on_hold.is_(True))
    if queue == "rejected_or_cancelled":
        return stmt.where(CanonicalInvoice.intake_status.in_(("rejected", "cancelled")))
    if queue == "transferred_to_processing":
        return stmt.where(CanonicalInvoice.intake_status == "handed_over")
    if queue == "my_assigned":
        return stmt.where(active_inbox_cond, or_(CanonicalInvoice.assigned_user_id == user_id, CanonicalInvoice.coordinator_user_id == user_id))
    # inbox_history -> all non-deleted records
    return stmt


def inbox_queue_counts(db: Session, organization_id: str, user: User) -> InboxQueueCountsOut:
    def cnt(qname: str) -> int:
        stmt = select(func.count(func.distinct(CanonicalInvoice.id))).where(
            CanonicalInvoice.organization_id == organization_id,
            CanonicalInvoice.is_deleted.is_(False),
        )
        stmt = _apply_inbox_queue(stmt, qname, user.id)
        return int(db.scalar(stmt) or 0)

    return InboxQueueCountsOut(
        all_incoming=cnt("all_incoming"),
        newly_received=cnt("newly_received"),
        awaiting_screening=cnt("awaiting_screening"),
        missing_documents=cnt("missing_documents"),
        awaiting_clarification=cnt("awaiting_clarification"),
        duplicate_review=cnt("duplicate_review"),
        ready_for_idvs=cnt("ready_for_idvs"),
        idvs_draft_created=cnt("idvs_draft_created"),
        returned_for_correction=cnt("returned_for_correction"),
        on_hold=cnt("on_hold"),
        rejected_or_cancelled=cnt("rejected_or_cancelled"),
        transferred_to_processing=cnt("transferred_to_processing"),
        my_assigned=cnt("my_assigned"),
        inbox_history=cnt("inbox_history"),
    )


_SORT_COLUMNS: dict[str, Any] = {
    "tracking_number": CanonicalInvoice.tracking_number,
    "invoice_number": CanonicalInvoice.invoice_number,
    "vendor_name": CanonicalInvoice.vendor_name_snapshot,
    "invoice_date": CanonicalInvoice.invoice_date,
    "receipt_date": CanonicalInvoice.receipt_date,
    "due_date": CanonicalInvoice.due_date,
    "original_amount": CanonicalInvoice.original_amount,
    "currency_code": CanonicalInvoice.currency_code,
    "intake_status": CanonicalInvoice.intake_status,
    "idvs_status": CanonicalInvoice.idvs_status,
    "accounts_status": CanonicalInvoice.accounts_status,
    "epicor_status": CanonicalInvoice.epicor_status,
    "payment_status": CanonicalInvoice.payment_status,
    "lifecycle_stage": CanonicalInvoice.current_stage_cached,
    "stage_entered_at": CanonicalInvoice.stage_entered_at,
    "last_activity_at": CanonicalInvoice.last_activity_at,
    "priority": CanonicalInvoice.priority,
    "created_at": CanonicalInvoice.created_at,
}


def list_canonical_invoices(
    db: Session,
    organization_id: str,
    user: User,
    *,
    queue: str = "",
    search: str = "",
    lifecycle_stage: str = "",
    intake_status: str = "",
    idvs_status: str = "",
    accounts_status: str = "",
    epicor_status: str = "",
    payment_status: str = "",
    exception_status: str = "",
    reconciliation_status: str = "",
    due_status: str = "",
    vendor_id: str = "",
    currency_code: str = "",
    block_id: str = "",
    rig_id: str = "",
    well_id: str = "",
    assigned_user_id: str = "",
    on_hold: bool | None = None,
    overdue: bool | None = None,
    legacy_unreconciled: bool | None = None,
    date_field: str = "",
    date_from: date | None = None,
    date_to: date | None = None,
    sort_by: str = "receipt_date",
    sort_dir: str = "desc",
    page: int = 1,
    page_size: int = 20,
) -> PaginatedInvoicesOut:
    """Server-side filtered, sorted and paginated canonical invoice register (zero N+1)."""
    require_cap(user, "invoice-processing:read")
    page = max(1, page)
    page_size = min(200, max(1, page_size))
    ws = get_workspace_settings(db, organization_id)
    ref_date = today_wat()

    stmt = select(CanonicalInvoice).where(
        CanonicalInvoice.organization_id == organization_id,
        CanonicalInvoice.is_deleted.is_(False),
    )
    if queue:
        stmt = _apply_inbox_queue(stmt, queue, user.id)
    if search.strip():
        pat = f"%{search.strip().lower()}%"
        idvs_match = select(Invoice.canonical_invoice_id).where(
            Invoice.organization_id == organization_id,
            Invoice.canonical_invoice_id.is_not(None),
            func.lower(Invoice.idvs_number).like(pat),
        )
        stmt = stmt.where(
            or_(
                func.lower(CanonicalInvoice.tracking_number).like(pat),
                func.lower(CanonicalInvoice.invoice_number).like(pat),
                func.lower(CanonicalInvoice.vendor_name_snapshot).like(pat),
                func.lower(CanonicalInvoice.vendor_code_snapshot).like(pat),
                func.lower(CanonicalInvoice.order_number_snapshot).like(pat),
                func.lower(CanonicalInvoice.epicor_ap_ref).like(pat),
                func.lower(CanonicalInvoice.service_description).like(pat),
                CanonicalInvoice.id.in_(idvs_match),
            )
        )
    if lifecycle_stage:
        stmt = stmt.where(CanonicalInvoice.current_stage_cached == lifecycle_stage)
    if intake_status:
        stmt = stmt.where(CanonicalInvoice.intake_status == intake_status)
    if idvs_status:
        stmt = stmt.where(CanonicalInvoice.idvs_status == idvs_status)
    if accounts_status:
        stmt = stmt.where(CanonicalInvoice.accounts_status == accounts_status)
    if epicor_status:
        stmt = stmt.where(CanonicalInvoice.epicor_status == epicor_status)
    if payment_status:
        stmt = stmt.where(CanonicalInvoice.payment_status == payment_status)
    if exception_status:
        stmt = stmt.where(CanonicalInvoice.exception_status == exception_status)
    if reconciliation_status:
        stmt = stmt.where(CanonicalInvoice.reconciliation_status == reconciliation_status)
    if vendor_id:
        stmt = stmt.where(CanonicalInvoice.vendor_id == vendor_id)
    if currency_code:
        stmt = stmt.where(CanonicalInvoice.currency_code == currency_code.upper())
    if block_id:
        stmt = stmt.where(CanonicalInvoice.block_id == block_id)
    if rig_id:
        stmt = stmt.where(CanonicalInvoice.rig_id == rig_id)
    if well_id:
        stmt = stmt.where(CanonicalInvoice.well_id == well_id)
    if assigned_user_id:
        stmt = stmt.where(CanonicalInvoice.assigned_user_id == assigned_user_id)
    if on_hold is not None:
        stmt = stmt.where(CanonicalInvoice.is_on_hold.is_(on_hold))
    if legacy_unreconciled is not None:
        stmt = stmt.where(CanonicalInvoice.legacy_paid_unreconciled.is_(legacy_unreconciled))

    if due_status == "due_date_unknown":
        stmt = stmt.where(or_(CanonicalInvoice.due_date.is_(None), CanonicalInvoice.due_date_confirmed.is_(False)))
    elif due_status == "overdue" or overdue is True:
        stmt = stmt.where(
            CanonicalInvoice.due_date.is_not(None),
            CanonicalInvoice.due_date_confirmed.is_(True),
            CanonicalInvoice.due_date < ref_date,
            CanonicalInvoice.is_closed.is_(False),
            CanonicalInvoice.payment_status != "fully_settled",
            CanonicalInvoice.intake_status.notin_(("cancelled", "rejected")),
        )
    elif due_status == "due_soon":
        soon_end = ref_date + timedelta(days=int(ws.due_soon_days or 0))
        stmt = stmt.where(
            CanonicalInvoice.due_date.is_not(None),
            CanonicalInvoice.due_date_confirmed.is_(True),
            CanonicalInvoice.due_date >= ref_date,
            CanonicalInvoice.due_date <= soon_end,
            CanonicalInvoice.is_closed.is_(False),
            CanonicalInvoice.payment_status != "fully_settled",
        )
    elif due_status == "not_due":
        soon_end = ref_date + timedelta(days=int(ws.due_soon_days or 0))
        stmt = stmt.where(
            CanonicalInvoice.due_date.is_not(None),
            CanonicalInvoice.due_date_confirmed.is_(True),
            or_(
                CanonicalInvoice.due_date > soon_end,
                CanonicalInvoice.payment_status == "fully_settled",
                CanonicalInvoice.is_closed.is_(True),
            ),
        )

    date_col_map = {
        "invoice_date": CanonicalInvoice.invoice_date,
        "receipt_date": CanonicalInvoice.receipt_date,
        "due_date": CanonicalInvoice.due_date,
        "accounts_submitted": CanonicalInvoice.accounts_first_submitted_date,
        "epicor_registered": CanonicalInvoice.epicor_registered_date,
        "epicor_approved": CanonicalInvoice.epicor_approved_date,
    }
    dcol = date_col_map.get(date_field or "receipt_date")
    if dcol is not None:
        if date_from is not None:
            stmt = stmt.where(dcol >= date_from)
        if date_to is not None:
            stmt = stmt.where(dcol <= date_to)

    total = int(db.scalar(select(func.count()).select_from(stmt.subquery())) or 0)
    scol = _SORT_COLUMNS.get(sort_by, CanonicalInvoice.receipt_date)
    order_expr = asc(scol) if sort_dir.lower() == "asc" else desc(scol)
    rows = list(
        db.scalars(stmt.order_by(order_expr, desc(CanonicalInvoice.created_at)).offset((page - 1) * page_size).limit(page_size)).all()
    )
    items = batch_build_summaries(db, organization_id, rows, as_of=ref_date, settings=ws)
    return PaginatedInvoicesOut(
        items=items,
        total=total,
        page=page,
        page_size=page_size,
        total_pages=max(1, math.ceil(total / page_size)),
    )


def get_canonical_invoice_detail(
    db: Session, organization_id: str, invoice_id: str, user: User
) -> CanonicalInvoiceDetailOut:
    require_cap(user, "invoice-processing:read")
    row = canonical_or_404(db, organization_id, invoice_id)
    summary = batch_build_summaries(db, organization_id, [row])[0]

    afe_code = ""
    if row.afe_id:
        afe_code = db.scalar(select(Afe.afe_code).where(Afe.id == row.afe_id)) or ""

    linked_idvs_rows = db.scalars(
        select(Invoice)
        .where(Invoice.organization_id == organization_id, Invoice.canonical_invoice_id == row.id, Invoice.is_deleted.is_(False))
        .order_by(desc(Invoice.is_active_idvs), desc(Invoice.created_at))
    ).all()
    linked_idvs = [
        LinkedIdvsOut(
            id=i.id,
            idvs_number=i.idvs_number,
            idvs_date=i.idvs_date,
            is_active_idvs=bool(i.is_active_idvs),
            status=i.status,
            approval_status=i.approval_status,
            currency_code=i.currency_code,
            invoice_total=q(i.invoice_total),
            verified_total=q(i.verified_total),
            adjusted_verified_amount=q(i.adjusted_verified_amount),
            net_payable_amount=q(i.net_payable_amount),
            paid_date=i.paid_date,
            payment_reference=i.payment_reference,
            cancelled_at=i.cancelled_at,
            cancelled_by=i.cancelled_by,
            cancellation_reason=i.cancellation_reason,
            created_at=i.created_at,
            editor_route=f"/invoice-processing/idvs/{i.id}",
            view_route=f"/invoice-processing/idvs/{i.id}/view",
        )
        for i in linked_idvs_rows
    ]
    has_active = any(i.is_active_idvs for i in linked_idvs_rows)
    blockers = [] if has_active else _missing_idvs_readiness_fields(db, row)
    can_create = (not has_active) and (not blockers) and has_cap(user, "invoice-processing:create")

    # Operational allocations
    op_rows = db.scalars(
        select(InvoiceOperationalAllocation)
        .where(InvoiceOperationalAllocation.canonical_invoice_id == row.id)
        .order_by(InvoiceOperationalAllocation.sort_order)
    ).all()
    b_ids = {a.block_id for a in op_rows if a.block_id}
    r_ids = {a.rig_id for a in op_rows if a.rig_id}
    w_ids = {a.well_id for a in op_rows if a.well_id}
    a_ids = {a.afe_id for a in op_rows if a.afe_id}
    b_map = dict(db.execute(select(Block.id, Block.block_name).where(Block.id.in_(b_ids))).all()) if b_ids else {}
    r_map = dict(db.execute(select(Rig.id, Rig.rig_name).where(Rig.id.in_(r_ids))).all()) if r_ids else {}
    w_map = dict(db.execute(select(Well.id, Well.well_name).where(Well.id.in_(w_ids))).all()) if w_ids else {}
    a_map = dict(db.execute(select(Afe.id, Afe.afe_code).where(Afe.id.in_(a_ids))).all()) if a_ids else {}
    op_out = [
        OperationalAllocationOut(
            id=a.id,
            block_id=a.block_id, block_name=b_map.get(a.block_id, "") if a.block_id else "",
            rig_id=a.rig_id, rig_name=r_map.get(a.rig_id, "") if a.rig_id else "",
            well_id=a.well_id, well_name=w_map.get(a.well_id, "") if a.well_id else "",
            afe_id=a.afe_id, afe_code=a_map.get(a.afe_id, "") if a.afe_id else "",
            cost_centre=a.cost_centre, project=a.project,
            allocation_percent=q(a.allocation_percent),
            allocated_amount=q(a.allocated_amount) if a.allocated_amount is not None else None,
            currency_code=a.currency_code, notes=a.notes, sort_order=a.sort_order,
        )
        for a in op_rows
    ]

    # Checklist
    chk_out = [
        DocumentChecklistItemOut(
            id=c.id, document_type=c.document_type, is_required=c.is_required,
            status=c.status, attachment_id=c.attachment_id, remarks=c.remarks,
            updated_by=c.updated_by, updated_at=c.updated_at,
        )
        for c in db.scalars(
            select(InvoiceDocumentChecklist).where(InvoiceDocumentChecklist.canonical_invoice_id == row.id)
        ).all()
    ]

    # Attachments (canonical + any linked IDVS, deduplicated by id)
    idvs_ids = [i.id for i in linked_idvs_rows]
    att_cond = [InvoiceAttachment.canonical_invoice_id == row.id]
    if idvs_ids:
        att_cond.append(InvoiceAttachment.invoice_id.in_(idvs_ids))
    att_rows = db.scalars(
        select(InvoiceAttachment)
        .where(InvoiceAttachment.organization_id == organization_id, InvoiceAttachment.is_deleted.is_(False), or_(*att_cond))
        .order_by(desc(InvoiceAttachment.created_at))
    ).all()

    # Accounts events
    acc_out = [
        AccountsEventOut(
            id=e.id, canonical_invoice_id=e.canonical_invoice_id, event_type=e.event_type,
            event_date=e.event_date, submitted_by=e.submitted_by, submitted_to=e.submitted_to,
            submission_reference=e.submission_reference, submission_method=e.submission_method,
            return_reason=e.return_reason, current_responsibility=e.current_responsibility,
            next_follow_up_date=e.next_follow_up_date, attachment_id=e.attachment_id,
            remarks=e.remarks, actor_name=e.actor_name, created_at=e.created_at,
        )
        for e in db.scalars(
            select(InvoiceAccountsEvent)
            .where(InvoiceAccountsEvent.canonical_invoice_id == row.id)
            .order_by(desc(InvoiceAccountsEvent.event_date), desc(InvoiceAccountsEvent.created_at))
        ).all()
    ]

    # Epicor events
    epi_out = [
        EpicorEventOut(
            id=e.id, canonical_invoice_id=e.canonical_invoice_id,
            reconciliation_batch_id=e.reconciliation_batch_id, event_type=e.event_type,
            provenance=e.provenance, epicor_company=e.epicor_company,
            epicor_supplier_code=e.epicor_supplier_code, epicor_ap_ref=e.epicor_ap_ref,
            external_status=e.external_status, external_amount=e.external_amount,
            external_currency=e.external_currency, external_paid_amount=e.external_paid_amount,
            event_date=e.event_date, source_description=e.source_description,
            attachment_id=e.attachment_id, remarks=e.remarks, actor_name=e.actor_name,
            created_at=e.created_at,
        )
        for e in db.scalars(
            select(InvoiceEpicorEvent)
            .where(InvoiceEpicorEvent.canonical_invoice_id == row.id)
            .order_by(desc(InvoiceEpicorEvent.created_at))
        ).all()
    ]

    # Obligations with live computed balance
    bal_by_ccy = {b.currency_code: b for b in summary.balances}
    ob_rows = db.scalars(
        select(InvoiceSettlementObligation)
        .where(
            InvoiceSettlementObligation.canonical_invoice_id == row.id,
            InvoiceSettlementObligation.is_deleted.is_(False),
        )
        .order_by(desc(InvoiceSettlementObligation.created_at))
    ).all()
    ob_out = []
    for o in ob_rows:
        b = bal_by_ccy.get(o.currency_code)
        is_live = o.status in ("draft", "confirmed") and b is not None
        ob_out.append(
            ObligationOut(
                id=o.id, canonical_invoice_id=o.canonical_invoice_id,
                tracking_number=row.tracking_number, invoice_number=row.invoice_number,
                vendor_name=row.vendor_name_snapshot, currency_code=o.currency_code,
                obligation_amount=q(o.obligation_amount), obligation_basis=o.obligation_basis,
                source_idvs_id=o.source_idvs_id, status=o.status,
                confirmed_by_name=o.confirmed_by_name, confirmed_at=o.confirmed_at,
                fx_rate_to_invoice=o.fx_rate_to_invoice,
                verified_paid_amount=b.verified_paid_amount if is_live else ZERO,
                approved_adjustments=b.approved_adjustments if is_live else ZERO,
                outstanding_amount=b.outstanding_amount if is_live else q(o.obligation_amount),
                remarks=o.remarks, updated_at=o.updated_at,
            )
        )

    # Payment allocations
    pa_rows = db.execute(
        select(InvoicePaymentAllocation, InvoicePayment)
        .join(InvoicePayment, InvoicePayment.id == InvoicePaymentAllocation.payment_id)
        .where(InvoicePaymentAllocation.canonical_invoice_id == row.id)
        .order_by(desc(InvoicePaymentAllocation.created_at))
    ).all()
    pa_out = [
        PaymentAllocationOut(
            id=pa.id, payment_id=pa.payment_id, payment_number=p.payment_number,
            payment_reference=p.payment_reference, payment_date=p.payment_date,
            payment_verification_status=p.verification_status,
            canonical_invoice_id=pa.canonical_invoice_id, tracking_number=row.tracking_number,
            invoice_number=row.invoice_number, obligation_id=pa.obligation_id,
            currency_code=pa.currency_code, allocated_amount=q(pa.allocated_amount),
            fx_rate_applied=pa.fx_rate_applied, obligation_equivalent_amount=pa.obligation_equivalent_amount,
            status=pa.status, reversed_at=pa.reversed_at, reversed_by=pa.reversed_by,
            reversal_reason=pa.reversal_reason, is_overallocation_override=pa.is_overallocation_override,
            remarks=pa.remarks, created_by=pa.created_by, created_at=pa.created_at,
        )
        for pa, p in pa_rows
    ]

    # Adjustments
    adj_out = [
        AdjustmentOut(
            can_decide=can_decide_adjustment(user, a),
            id=a.id, adjustment_number=a.adjustment_number, canonical_invoice_id=a.canonical_invoice_id,
            tracking_number=row.tracking_number, invoice_number=row.invoice_number,
            obligation_id=a.obligation_id, adjustment_type=a.adjustment_type,
            currency_code=a.currency_code, signed_amount=q(a.signed_amount),
            adjustment_date=a.adjustment_date, reference_number=a.reference_number,
            status=a.status, approved_by_name=a.approved_by_name, approved_at=a.approved_at,
            reversed_at=a.reversed_at, reversed_by=a.reversed_by, reversal_reason=a.reversal_reason,
            reason=a.reason, created_by=a.created_by, created_at=a.created_at,
        )
        for a in db.scalars(
            select(InvoiceAdjustment)
            .where(InvoiceAdjustment.canonical_invoice_id == row.id, InvoiceAdjustment.is_deleted.is_(False))
            .order_by(desc(InvoiceAdjustment.created_at))
        ).all()
    ]

    # Exceptions
    exc_out = [
        ExceptionOut(
            id=e.id, exception_number=e.exception_number, canonical_invoice_id=e.canonical_invoice_id,
            tracking_number=row.tracking_number, invoice_number=row.invoice_number,
            vendor_name=row.vendor_name_snapshot, category=e.category, severity=e.severity,
            is_blocking=e.is_blocking, blocks_idvs_create=e.blocks_idvs_create,
            blocks_accounts_submit=e.blocks_accounts_submit, blocks_payment=e.blocks_payment,
            blocks_closure=e.blocks_closure, pauses_sla=e.pauses_sla, status=e.status,
            title=e.title, description=e.description, raised_by_name=e.raised_by_name,
            raised_at=e.raised_at, assigned_user_id=e.assigned_user_id,
            assigned_user_name=e.assigned_user_name, target_resolution_date=e.target_resolution_date,
            resolution_remarks=e.resolution_remarks, resolved_by_name=e.resolved_by_name,
            resolved_at=e.resolved_at,
        )
        for e in db.scalars(
            select(InvoiceException)
            .where(InvoiceException.canonical_invoice_id == row.id, InvoiceException.is_deleted.is_(False))
            .order_by(desc(InvoiceException.created_at))
        ).all()
    ]

    # Follow-ups
    fu_out = [
        FollowupOut(
            id=f.id, followup_number=f.followup_number, canonical_invoice_id=f.canonical_invoice_id,
            tracking_number=row.tracking_number, invoice_number=row.invoice_number,
            vendor_name=row.vendor_name_snapshot, followup_type=f.followup_type,
            title=f.title, notes=f.notes, priority=f.priority,
            assigned_user_id=f.assigned_user_id, assigned_user_name=f.assigned_user_name,
            assigned_team=f.assigned_team, due_date=f.due_date, status=f.status,
            completion_evidence=f.completion_evidence, completed_at=f.completed_at,
            created_at=f.created_at,
        )
        for f in db.scalars(
            select(InvoiceFollowup)
            .where(InvoiceFollowup.canonical_invoice_id == row.id, InvoiceFollowup.is_deleted.is_(False))
            .order_by(desc(InvoiceFollowup.created_at))
        ).all()
    ]

    # Lifecycle events
    ev_out = [
        LifecycleEventOut(
            id=e.id, category=e.category, event_type=e.event_type,
            from_state=e.from_state, to_state=e.to_state, summary=e.summary,
            details=e.details, reference_code=e.reference_code, idvs_id=e.idvs_id,
            actor_name=e.actor_name, created_at=e.created_at,
        )
        for e in db.scalars(
            select(InvoiceLifecycleEvent)
            .where(InvoiceLifecycleEvent.canonical_invoice_id == row.id)
            .order_by(desc(InvoiceLifecycleEvent.created_at))
            .limit(300)
        ).all()
    ]

    return CanonicalInvoiceDetailOut(
        **summary.model_dump(),
        receipt_time=row.receipt_time,
        received_by=row.received_by,
        afe_id=row.afe_id,
        afe_code=afe_code,
        description_category_id=row.description_category_id,
        service_from=row.service_from,
        service_to=row.service_to,
        payment_term_id=row.payment_term_id,
        payment_tenure_days=row.payment_tenure_days,
        due_date_source=row.due_date_source,
        coordinator_user_id=row.coordinator_user_id,
        source_reference=row.source_reference,
        missing_doc_notes=row.missing_doc_notes,
        remarks=row.remarks,
        hold_reason=row.hold_reason,
        hold_since=row.hold_since,
        hold_by=row.hold_by,
        idvs_exempt_reason=row.idvs_exempt_reason,
        idvs_exempt_by=row.idvs_exempt_by,
        idvs_exempt_at=row.idvs_exempt_at,
        closed_at=row.closed_at,
        closed_by=row.closed_by,
        closure_remarks=row.closure_remarks,
        duplicate_of_id=row.duplicate_of_id,
        duplicate_override_reason=row.duplicate_override_reason,
        duplicate_override_by=row.duplicate_override_by,
        duplicate_override_at=row.duplicate_override_at,
        epicor_company=row.epicor_company,
        epicor_supplier_code=row.epicor_supplier_code,
        epicor_payment_scheduled_date=row.epicor_payment_scheduled_date,
        epicor_payment_ref=row.epicor_payment_ref,
        epicor_source=row.epicor_source,
        epicor_last_verified_at=row.epicor_last_verified_at,
        epicor_last_verified_by=row.epicor_last_verified_by,
        legacy_payment_reference=row.legacy_payment_reference,
        escalation_state=row.escalation_state,
        sla_paused_seconds=int(row.sla_paused_seconds or 0),
        created_by=row.created_by,
        updated_by=row.updated_by,
        can_create_idvs=can_create,
        create_idvs_blockers=blockers,
        linked_idvs=linked_idvs,
        operational_allocations=op_out,
        checklist=chk_out,
        attachments=[_att_summary(a) for a in att_rows],
        accounts_events=acc_out,
        epicor_events=epi_out,
        obligations=ob_out,
        allocations=pa_out,
        adjustments=adj_out,
        exceptions=exc_out,
        followups=fu_out,
        events=ev_out,
    )


# ---------------------------------------------------------------------------
# Saved views
# ---------------------------------------------------------------------------


def list_saved_views(db: Session, organization_id: str, user: User, scope: str = "register") -> list[SavedViewOut]:
    require_cap(user, "invoice-processing:read")
    rows = db.scalars(
        select(InvoiceSavedView)
        .where(
            InvoiceSavedView.organization_id == organization_id,
            InvoiceSavedView.scope == scope,
            or_(InvoiceSavedView.user_id == user.id, InvoiceSavedView.is_shared.is_(True)),
        )
        .order_by(desc(InvoiceSavedView.is_default), asc(InvoiceSavedView.name))
    ).all()
    return [_view_out(r) for r in rows]


def create_saved_view(db: Session, organization_id: str, data: SavedViewIn, user: User) -> SavedViewOut:
    require_cap(user, "invoice-processing:read")
    if data.is_shared:
        require_cap(user, "invoice-processing:configure", "Configuration permission is required to save shared views")
    row = InvoiceSavedView(
        organization_id=organization_id,
        user_id=user.id,
        **data.model_dump(),
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return _view_out(row)


def delete_saved_view(db: Session, organization_id: str, view_id: str, user: User) -> None:
    row = db.scalar(
        select(InvoiceSavedView).where(
            InvoiceSavedView.id == view_id, InvoiceSavedView.organization_id == organization_id
        )
    )
    if row is None:
        raise HTTPException(404, "Saved view not found")
    if row.user_id != user.id:
        require_cap(user, "invoice-processing:configure")
    db.delete(row)
    db.commit()


def _view_out(r: InvoiceSavedView) -> SavedViewOut:
    return SavedViewOut(
        id=r.id, user_id=r.user_id, is_shared=r.is_shared, scope=r.scope, name=r.name,  # type: ignore[arg-type]
        filter_search=r.filter_search, filter_lifecycle_stage=r.filter_lifecycle_stage,
        filter_intake_status=r.filter_intake_status, filter_idvs_status=r.filter_idvs_status,
        filter_accounts_status=r.filter_accounts_status, filter_epicor_status=r.filter_epicor_status,
        filter_payment_status=r.filter_payment_status, filter_exception_status=r.filter_exception_status,
        filter_reconciliation_status=r.filter_reconciliation_status, filter_due_status=r.filter_due_status,
        filter_vendor_id=r.filter_vendor_id, filter_currency=r.filter_currency,
        filter_block_id=r.filter_block_id, filter_rig_id=r.filter_rig_id,
        filter_well_id=r.filter_well_id, filter_assigned_user_id=r.filter_assigned_user_id,
        filter_date_field=r.filter_date_field, filter_date_from=r.filter_date_from,
        filter_date_to=r.filter_date_to, filter_on_hold=r.filter_on_hold,
        filter_overdue=r.filter_overdue, sort_by=r.sort_by, sort_dir=r.sort_dir,  # type: ignore[arg-type]
        hidden_columns=r.hidden_columns, pinned_columns=r.pinned_columns,
        is_default=r.is_default, created_at=r.created_at, updated_at=r.updated_at,
    )
