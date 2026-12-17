"""Accounts submission tracking, manual Epicor provenance & CSV/XLSX Epicor reconciliation."""

from __future__ import annotations

import csv
import hashlib
import io
import zipfile
from collections import defaultdict
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

from fastapi import HTTPException, Request, UploadFile
from openpyxl import load_workbook
from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from app.core.file_safety import detected_mime
from app.core.spreadsheets import safe_csv_cell
from app.domain.invoice_lifecycle import (
    ZERO,
    accounts_status_after_event,
    normalize_epicor_status,
    normalize_invoice_number,
    payment_external_fingerprint,
    q,
    reconciliation_row_fingerprint,
)
from app.integrations.epicor_connector import get_epicor_connector
from app.models.invoice_management import (
    CanonicalInvoice,
    InvoiceAccountsEvent,
    InvoiceEpicorEvent,
    InvoiceException,
    InvoicePayment,
    InvoiceReconciliationBatch,
    InvoiceReconciliationMapping,
    InvoiceReconciliationRow,
)
from app.models.invoice_processing import Invoice
from app.models.entities import User
from app.schemas.invoice_management import (
    AccountsEventIn,
    AccountsEventOut,
    EpicorEventOut,
    EpicorManualUpdateIn,
    PaymentAllocationLineIn,
    PaymentCreateIn,
    ReconciliationBatchDetailOut,
    ReconciliationBatchOut,
    ReconciliationCommitIn,
    ReconciliationMappingIn,
    ReconciliationMappingOut,
    ReconciliationReviewBatchIn,
    ReconciliationRowOut,
)
from app.services import audit
from app.services.invoice_payments import create_payment
from app.services.invoice_shared import (
    actor_name,
    canonical_or_404,
    compute_invoice_currency_balances,
    next_code,
    now_utc,
    recompute_canonical_state,
    record_lifecycle_event,
    require_cap,
    today_wat,
)

MAX_RECON_BYTES = 10 * 1024 * 1024
MAX_RECON_ROWS = 5_000
MAX_RECON_COLS = 200
MAX_ZIP_ENTRIES = 2_000
MAX_ZIP_EXPANDED = 50 * 1024 * 1024
HEADER_SEP = "\x1f"

MAPPING_FIELDS = (
    "col_ap_ref", "col_invoice_number", "col_vendor_code", "col_vendor_name",
    "col_invoice_date", "col_currency", "col_invoice_amount", "col_status",
    "col_registered_date", "col_approved_date", "col_payment_ref", "col_payment_date",
    "col_paid_amount", "col_payment_currency", "col_scheduled_date", "col_company", "col_remarks",
)

AUTO_HEADER_HINTS: dict[str, tuple[str, ...]] = {
    "col_ap_ref": ("ap invoice", "ap ref", "epicor ref", "ap_ref", "voucher", "invoicenum_erp", "group id", "legalnumber"),
    "col_invoice_number": ("invoice number", "invoice no", "invoice #", "inv no", "invoicenum", "vendor invoice"),
    "col_vendor_code": ("vendor code", "supplier code", "vendor id", "supplier id", "vendornum"),
    "col_vendor_name": ("vendor name", "supplier name", "vendor", "supplier"),
    "col_invoice_date": ("invoice date", "inv date", "invoicedate", "doc date"),
    "col_currency": ("currency", "curr", "currencycode", "ccy"),
    "col_invoice_amount": ("invoice amount", "docinvoiceamt", "gross amount", "amount", "invoice total", "inv amt"),
    "col_status": ("status", "ap status", "epicor status", "approval status", "posted"),
    "col_registered_date": ("registered date", "entry date", "apply date", "receipt date", "created date"),
    "col_approved_date": ("approved date", "post date", "posted date", "approval date"),
    "col_payment_ref": ("payment ref", "payment reference", "check num", "cheque", "headnum", "payment no"),
    "col_payment_date": ("payment date", "paid date", "check date", "settlement date"),
    "col_paid_amount": ("paid amount", "payment amount", "amount paid", "doccheckamt", "settled"),
    "col_payment_currency": ("payment currency", "pay curr", "pay ccy"),
    "col_scheduled_date": ("scheduled date", "due date", "pay due", "schedule"),
    "col_company": ("company", "company code", "epicor company"),
    "col_remarks": ("remarks", "description", "comment", "notes", "reference"),
}


# ---------------------------------------------------------------------------
# Accounts submission tracking (append-only multi-event log)
# ---------------------------------------------------------------------------


def record_accounts_event(
    db: Session,
    organization_id: str,
    invoice_id: str,
    data: AccountsEventIn,
    user: User,
    request: Request | None,
) -> AccountsEventOut:
    """Append an Accounts submission / acknowledgement / return / resubmission / completion event."""
    require_cap(user, "invoice-processing:accounts-track")
    canonical = canonical_or_404(db, organization_id, invoice_id, for_update=True)
    if canonical.is_closed or canonical.intake_status in ("cancelled", "rejected"):
        raise HTTPException(409, "Cannot record Accounts events on a closed, cancelled or rejected invoice")
    if data.event_type == "returned" and len(data.return_reason.strip()) < 3:
        raise HTTPException(422, "Provide a return reason when logging an Accounts return")
    if data.event_type in ("submitted", "resubmitted"):
        if canonical.is_on_hold:
            raise HTTPException(409, "Release the invoice hold before submitting to Accounts")
        blk = db.scalar(
            select(InvoiceException.exception_number).where(
                InvoiceException.organization_id == organization_id,
                InvoiceException.canonical_invoice_id == canonical.id,
                InvoiceException.is_deleted.is_(False),
                InvoiceException.status.in_(("open", "under_investigation")),
                InvoiceException.is_blocking.is_(True),
                InvoiceException.blocks_accounts_submit.is_(True),
            )
        )
        if blk:
            raise HTTPException(409, f"Unresolved blocking exception {blk} prevents submitting to Accounts")
        if not canonical.idvs_exempt and canonical.idvs_status != "approved":
            raise HTTPException(
                409,
                f"Invoice cannot be submitted to Accounts until its linked IDVS is approved "
                f"(currently {canonical.idvs_status}) or an IDVS exemption is granted.",
            )

    actor = actor_name(user)
    ev = InvoiceAccountsEvent(
        organization_id=organization_id,
        canonical_invoice_id=canonical.id,
        event_type=data.event_type,
        event_date=data.event_date,
        submitted_by=data.submitted_by or actor,
        submitted_to=data.submitted_to,
        submission_reference=data.submission_reference,
        submission_method=data.submission_method,
        return_reason=data.return_reason,
        current_responsibility=data.current_responsibility,
        next_follow_up_date=data.next_follow_up_date,
        attachment_id=data.attachment_id,
        remarks=data.remarks,
        actor_user_id=user.id,
        actor_name=actor,
        created_at=now_utc(),
    )
    db.add(ev)

    prev = canonical.accounts_status
    canonical.accounts_status = accounts_status_after_event(data.event_type)
    if data.event_type in ("submitted", "resubmitted") and canonical.accounts_first_submitted_date is None:
        canonical.accounts_first_submitted_date = data.event_date
    if data.next_follow_up_date is not None:
        canonical.next_follow_up_date = data.next_follow_up_date
    if data.event_type == "returned":
        canonical.pending_action = f"Address Accounts return: {data.return_reason[:120]}"
    elif data.event_type in ("submitted", "resubmitted"):
        canonical.pending_action = "Await Accounts acknowledgement"
    elif data.event_type == "acknowledged":
        canonical.pending_action = "Track Epicor registration"
    elif data.event_type == "completed":
        canonical.pending_action = "Track payment settlement"
    canonical.revision += 1
    canonical.updated_by = actor

    # Mirror submission date onto active IDVS only if blank (never overwrite historical dates)
    if data.event_type == "submitted":
        idvs = db.scalar(
            select(Invoice).where(
                Invoice.canonical_invoice_id == canonical.id,
                Invoice.is_active_idvs.is_(True),
                Invoice.is_deleted.is_(False),
            )
        )
        if idvs and idvs.sent_to_accounts_date is None and idvs.status == "submitted":
            idvs.sent_to_accounts_date = data.event_date
            idvs.status = "sent_to_accounts"

    db.flush()
    recompute_canonical_state(db, canonical)
    record_lifecycle_event(
        db, canonical, category="accounts", event_type=f"accounts_{data.event_type}",
        from_state=prev, to_state=canonical.accounts_status,
        summary=f"Accounts {data.event_type} on {data.event_date.isoformat()}"
        + (f" (ref {data.submission_reference})" if data.submission_reference else ""),
        details=data.return_reason or data.remarks, user=user, reference_code=data.submission_reference,
    )
    audit.record(
        db, organization_id=organization_id, actor=user, action=f"accounts_{data.event_type}"[:40],
        entity_type="invoice_record", entity_id=canonical.id, entity_label=canonical.tracking_number,
        summary=f"Accounts {data.event_type} on {data.event_date.isoformat()} for {canonical.tracking_number}",
        request=request,
    )
    db.commit()
    return AccountsEventOut(
        id=ev.id, canonical_invoice_id=ev.canonical_invoice_id, event_type=ev.event_type,
        event_date=ev.event_date, submitted_by=ev.submitted_by, submitted_to=ev.submitted_to,
        submission_reference=ev.submission_reference, submission_method=ev.submission_method,
        return_reason=ev.return_reason, current_responsibility=ev.current_responsibility,
        next_follow_up_date=ev.next_follow_up_date, attachment_id=ev.attachment_id,
        remarks=ev.remarks, actor_name=ev.actor_name, created_at=ev.created_at,
    )


# ---------------------------------------------------------------------------
# Manual Epicor tracking (reported vs verified ERP provenance)
# ---------------------------------------------------------------------------


def record_epicor_update(
    db: Session,
    organization_id: str,
    invoice_id: str,
    data: EpicorManualUpdateIn,
    user: User,
    request: Request | None,
) -> EpicorEventOut:
    require_cap(user, "invoice-processing:epicor-track")
    if data.provenance == "verified_erp":
        require_cap(user, "invoice-processing:reconcile-commit", "Marking Epicor data as verified_erp requires reconcile-commit permission")
    canonical = canonical_or_404(db, organization_id, invoice_id, for_update=True)
    actor = actor_name(user)
    ts = now_utc()
    prev = canonical.epicor_status

    ev_type = data.epicor_status if data.epicor_status in ("registered", "approved", "rejected", "cancelled") else "manual_update"
    ev = InvoiceEpicorEvent(
        organization_id=organization_id,
        canonical_invoice_id=canonical.id,
        event_type=ev_type,
        provenance=data.provenance,
        epicor_company=data.epicor_company,
        epicor_supplier_code=data.epicor_supplier_code,
        epicor_ap_ref=data.epicor_ap_ref,
        external_status=data.epicor_status,
        external_amount=q(data.external_amount) if data.external_amount is not None else None,
        external_currency=data.external_currency,
        event_date=data.approved_date or data.registered_date or data.payment_scheduled_date or today_wat(),
        source_description=data.source_description or ("Verified ERP update" if data.provenance == "verified_erp" else "Manual reported update"),
        attachment_id=data.attachment_id,
        remarks=data.remarks,
        actor_user_id=user.id,
        actor_name=actor,
        created_at=ts,
    )
    db.add(ev)

    canonical.epicor_status = data.epicor_status
    if data.epicor_company:
        canonical.epicor_company = data.epicor_company
    if data.epicor_supplier_code:
        canonical.epicor_supplier_code = data.epicor_supplier_code
    if data.epicor_ap_ref:
        canonical.epicor_ap_ref = data.epicor_ap_ref
    if data.registered_date is not None:
        canonical.epicor_registered_date = data.registered_date
    if data.approved_date is not None:
        canonical.epicor_approved_date = data.approved_date
    if data.payment_scheduled_date is not None:
        canonical.epicor_payment_scheduled_date = data.payment_scheduled_date
    if data.payment_ref:
        canonical.epicor_payment_ref = data.payment_ref
    # Do not downgrade a previously verified_erp provenance with a merely reported update
    if data.provenance == "verified_erp" or canonical.epicor_provenance != "verified_erp":
        canonical.epicor_provenance = data.provenance
    canonical.epicor_source = ev.source_description
    if data.provenance == "verified_erp":
        canonical.epicor_last_verified_at = ts
        canonical.epicor_last_verified_by = actor
    canonical.revision += 1
    canonical.updated_by = actor

    db.flush()
    recompute_canonical_state(db, canonical)
    record_lifecycle_event(
        db, canonical, category="epicor", event_type=f"epicor_{data.epicor_status}",
        from_state=prev, to_state=data.epicor_status,
        summary=f"Epicor status set to {data.epicor_status} ({data.provenance})"
        + (f" — AP ref {data.epicor_ap_ref}" if data.epicor_ap_ref else ""),
        details=data.remarks, user=user, reference_code=data.epicor_ap_ref,
    )
    audit.record(
        db, organization_id=organization_id, actor=user, action="epicor_update",
        entity_type="invoice_record", entity_id=canonical.id, entity_label=canonical.tracking_number,
        summary=f"Epicor {data.epicor_status} ({data.provenance}) on {canonical.tracking_number}",
        request=request,
    )
    db.commit()
    return _epicor_ev_out(ev)


def _epicor_ev_out(e: InvoiceEpicorEvent) -> EpicorEventOut:
    return EpicorEventOut(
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


def connector_status() -> dict[str, Any]:
    conn = get_epicor_connector()
    return {
        "connector_name": conn.connector_name,
        "is_configured": conn.is_configured,
        "mode": "read_only_boundary",
        "note": "No live Epicor API endpoints are configured or called. Use CSV/XLSX reconciliation exports or manual tracking.",
    }


# ---------------------------------------------------------------------------
# Epicor Reconciliation Mappings
# ---------------------------------------------------------------------------


def list_mappings(db: Session, organization_id: str, user: User) -> list[ReconciliationMappingOut]:
    require_cap(user, "invoice-processing:read")
    rows = db.scalars(
        select(InvoiceReconciliationMapping)
        .where(InvoiceReconciliationMapping.organization_id == organization_id, InvoiceReconciliationMapping.is_deleted.is_(False))
        .order_by(desc(InvoiceReconciliationMapping.is_default), InvoiceReconciliationMapping.name)
    ).all()
    return [_mapping_out(r) for r in rows]


def save_mapping(
    db: Session, organization_id: str, data: ReconciliationMappingIn, user: User, *, mapping_id: str | None = None
) -> ReconciliationMappingOut:
    require_cap(user, "invoice-processing:reconcile")
    actor = actor_name(user)
    if data.is_default:
        db.execute(
            InvoiceReconciliationMapping.__table__.update()
            .where(InvoiceReconciliationMapping.organization_id == organization_id)
            .values(is_default=False)
        )
    if mapping_id:
        row = db.scalar(
            select(InvoiceReconciliationMapping).where(
                InvoiceReconciliationMapping.id == mapping_id,
                InvoiceReconciliationMapping.organization_id == organization_id,
                InvoiceReconciliationMapping.is_deleted.is_(False),
            )
        )
        if row is None:
            raise HTTPException(404, "Reconciliation mapping not found")
        for k, v in data.model_dump().items():
            setattr(row, k, v)
        row.updated_by = actor
    else:
        row = InvoiceReconciliationMapping(
            organization_id=organization_id, created_by=actor, updated_by=actor, **data.model_dump()
        )
        db.add(row)
    db.commit()
    db.refresh(row)
    return _mapping_out(row)


def delete_mapping(db: Session, organization_id: str, mapping_id: str, user: User) -> None:
    require_cap(user, "invoice-processing:reconcile")
    row = db.scalar(
        select(InvoiceReconciliationMapping).where(
            InvoiceReconciliationMapping.id == mapping_id,
            InvoiceReconciliationMapping.organization_id == organization_id,
            InvoiceReconciliationMapping.is_deleted.is_(False),
        )
    )
    if row is None:
        raise HTTPException(404, "Reconciliation mapping not found")
    row.is_deleted = True
    row.deleted_at = now_utc()
    row.updated_by = actor_name(user)
    db.commit()


def _mapping_out(r: InvoiceReconciliationMapping) -> ReconciliationMappingOut:
    return ReconciliationMappingOut(
        id=r.id, name=r.name, description=r.description, is_default=r.is_default,
        epicor_company_default=r.epicor_company_default,
        created_at=r.created_at, updated_at=r.updated_at,
        **{f: getattr(r, f) for f in MAPPING_FIELDS},
    )


# ---------------------------------------------------------------------------
# File parsing & normalization helpers
# ---------------------------------------------------------------------------


def _parse_date_str(raw: str) -> tuple[date | None, str | None]:
    s = raw.strip()
    if not s:
        return None, None
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%m/%d/%Y", "%d-%m-%Y", "%Y/%m/%d", "%d-%b-%Y", "%d %b %Y"):
        try:
            return datetime.strptime(s[:20], fmt).date(), None
        except ValueError:
            continue
    return None, f"Unrecognized date '{s}'"


def _parse_decimal_str(raw: str) -> tuple[Decimal | None, str | None]:
    s = raw.strip().replace(",", "").replace(" ", "")
    if not s:
        return None, None
    # Strip common currency symbols
    for sym in ("$", "₦", "€", "£"):
        s = s.replace(sym, "")
    if s.startswith("(") and s.endswith(")"):
        s = "-" + s[1:-1]
    try:
        return q(Decimal(s)), None
    except (InvalidOperation, ValueError):
        return None, f"Invalid number '{raw}'"


def _read_tabular_file(file_name: str, content: bytes) -> tuple[str, list[str], list[dict[str, str]]]:
    ext = Path(file_name).suffix.lower()
    if ext not in (".csv", ".xlsx"):
        raise HTTPException(422, "Only .csv and .xlsx Epicor export files are supported")
    from app.core.file_safety import checked_rows
    if len(content) > MAX_RECON_BYTES:
        raise HTTPException(413, "File exceeds reconciliation upload limit.")
    # Validate magic bytes (rejects .xlsm / VBA macros / spoofed HTML)
    detected_mime(file_name, content)

    if ext == ".csv":
        try:
            text = content.decode("utf-8-sig")
        except UnicodeDecodeError:
            text = content.decode("latin-1")
        reader = checked_rows(csv.reader(io.StringIO(text)), MAX_RECON_ROWS + 1, MAX_RECON_COLS)
        try:
            headers = [h.strip() for h in next(reader)]
        except StopIteration as exc:
            raise HTTPException(422, "CSV file is empty") from exc
        if len(headers) > MAX_RECON_COLS:
            raise HTTPException(422, f"File exceeds maximum column limit ({MAX_RECON_COLS})")
        rows: list[dict[str, str]] = []
        for idx, vals in enumerate(reader):
            if idx >= MAX_RECON_ROWS:
                raise HTTPException(422, f"File exceeds maximum row limit ({MAX_RECON_ROWS})")
            if not any(v.strip() for v in vals):
                continue
            rows.append({headers[i]: (vals[i].strip() if i < len(vals) else "") for i in range(len(headers)) if headers[i]})
        return "csv", [h for h in headers if h], rows

    # XLSX: ZIP bomb & macro guard before openpyxl
    try:
        with zipfile.ZipFile(io.BytesIO(content)) as zf:
            infos = zf.infolist()
            if len(infos) > MAX_ZIP_ENTRIES:
                raise HTTPException(422, "Workbook contains too many archive entries")
            if sum(i.file_size for i in infos) > MAX_ZIP_EXPANDED:
                raise HTTPException(422, "Workbook expanded size exceeds safety limit")
    except zipfile.BadZipFile as exc:
        raise HTTPException(422, "Uploaded .xlsx file is not a valid workbook") from exc

    wb = load_workbook(io.BytesIO(content), read_only=True, data_only=True, keep_links=False)
    try:
        ws = wb.active
        it = checked_rows(ws.iter_rows(values_only=True), MAX_RECON_ROWS + 1, MAX_RECON_COLS)
        try:
            raw_hdr = next(it)
        except StopIteration as exc:
            raise HTTPException(422, "Workbook sheet is empty") from exc
        headers = ["" if c is None else str(c).strip() for c in raw_hdr]
        if len(headers) > MAX_RECON_COLS:
            raise HTTPException(422, f"Workbook exceeds maximum column limit ({MAX_RECON_COLS})")
        rows = []
        for idx, vals in enumerate(it):
            if idx >= MAX_RECON_ROWS:
                raise HTTPException(422, f"Workbook exceeds maximum row limit ({MAX_RECON_ROWS})")
            def fmt_cell(c: Any) -> str:
                if c is None:
                    return ""
                if isinstance(c, datetime):
                    return c.date().isoformat()
                if isinstance(c, date):
                    return c.isoformat()
                return str(c).strip()
            formatted = [fmt_cell(c) for c in vals]
            if not any(formatted):
                continue
            rows.append({headers[i]: (formatted[i] if i < len(formatted) else "") for i in range(len(headers)) if headers[i]})
        return "xlsx", [h for h in headers if h], rows
    finally:
        wb.close()


def _resolve_column_map(headers: list[str], mapping: InvoiceReconciliationMapping | None, overrides: dict[str, str]) -> dict[str, str]:
    """Map logical field names to actual file column headers (case-insensitive)."""
    hdr_lower = {h.lower(): h for h in headers}
    resolved: dict[str, str] = {}
    for field in MAPPING_FIELDS:
        chosen = (overrides.get(field) or (getattr(mapping, field) if mapping else "") or "").strip()
        if chosen and chosen.lower() in hdr_lower:
            resolved[field] = hdr_lower[chosen.lower()]
            continue
        # Auto-detect by exact / substring hint only if not explicitly mapped
        for hint in AUTO_HEADER_HINTS.get(field, ()):
            match = next((orig for low, orig in hdr_lower.items() if low == hint), None)
            if match is None:
                match = next((orig for low, orig in hdr_lower.items() if hint in low), None)
            if match is not None and match not in resolved.values():
                resolved[field] = match
                break
    return resolved


# ---------------------------------------------------------------------------
# Upload, preview, match, review & commit reconciliation batch
# ---------------------------------------------------------------------------


def upload_and_preview_batch(
    db: Session,
    organization_id: str,
    upload: UploadFile,
    *,
    mapping_id: str | None = None,
    column_overrides: dict[str, str] | None = None,
    remarks: str = "",
    user: User,
    request: Request | None,
) -> ReconciliationBatchDetailOut:
    """Upload an Epicor CSV/XLSX export, normalize, validate, match and produce a preview batch."""
    require_cap(user, "invoice-processing:reconcile")
    file_name = Path(upload.filename or "epicor_export.csv").name.replace("\x00", "")[:300]
    content = upload.file.read(MAX_RECON_BYTES + 1)
    if not content:
        raise HTTPException(422, "Uploaded file is empty")
    if len(content) > MAX_RECON_BYTES:
        raise HTTPException(413, "Uploaded file exceeds the 10 MB reconciliation limit")

    file_sha = hashlib.sha256(content).hexdigest()
    prior_same_file = db.scalar(
        select(InvoiceReconciliationBatch.id).where(
            InvoiceReconciliationBatch.organization_id == organization_id,
            InvoiceReconciliationBatch.file_sha256 == file_sha,
            InvoiceReconciliationBatch.status == "committed",
            InvoiceReconciliationBatch.is_deleted.is_(False),
        )
    )

    fmt, headers, raw_rows = _read_tabular_file(file_name, content)
    mapping = None
    if mapping_id:
        mapping = db.scalar(
            select(InvoiceReconciliationMapping).where(
                InvoiceReconciliationMapping.id == mapping_id,
                InvoiceReconciliationMapping.organization_id == organization_id,
                InvoiceReconciliationMapping.is_deleted.is_(False),
            )
        )
        if mapping is None:
            raise HTTPException(404, "Selected reconciliation mapping was not found")

    col_map = _resolve_column_map(headers, mapping, column_overrides or {})
    if "col_invoice_number" not in col_map and "col_ap_ref" not in col_map:
        raise HTTPException(
            422,
            f"Could not locate an Invoice Number or Epicor AP Reference column. Detected headers: {', '.join(headers[:25])}",
        )

    actor = actor_name(user)
    bnum = next_code(db, InvoiceReconciliationBatch, InvoiceReconciliationBatch.batch_number, organization_id, f"REC-{today_wat().year}", 4)
    batch = InvoiceReconciliationBatch(
        organization_id=organization_id,
        batch_number=bnum,
        file_name=file_name,
        file_sha256=file_sha,
        file_size_bytes=len(content),
        file_format=fmt,
        mapping_id=mapping.id if mapping else None,
        mapping_name_snapshot=mapping.name if mapping else "Auto-mapped",
        detected_headers=HEADER_SEP.join(headers)[:4000],
        status="previewed",
        is_duplicate_file=prior_same_file is not None,
        remarks=remarks,
        created_by=actor,
        updated_by=actor,
    )
    db.add(batch)
    db.flush()

    # Pre-index canonical invoices for fast O(1) deterministic matching (no N+1)
    all_invs = list(
        db.scalars(
            select(CanonicalInvoice).where(
                CanonicalInvoice.organization_id == organization_id,
                CanonicalInvoice.is_deleted.is_(False),
            )
        ).all()
    )
    by_ap_ref: dict[str, list[CanonicalInvoice]] = defaultdict(list)
    by_vendor_num: dict[tuple[str, str], list[CanonicalInvoice]] = defaultdict(list)
    by_num: dict[str, list[CanonicalInvoice]] = defaultdict(list)
    for inv in all_invs:
        if inv.epicor_ap_ref:
            by_ap_ref[inv.epicor_ap_ref.strip().upper()].append(inv)
        if inv.normalized_invoice_number:
            by_num[inv.normalized_invoice_number].append(inv)
            if inv.vendor_code_snapshot:
                by_vendor_num[(inv.vendor_code_snapshot.strip().upper(), inv.normalized_invoice_number)].append(inv)
            if inv.epicor_supplier_code:
                by_vendor_num[(inv.epicor_supplier_code.strip().upper(), inv.normalized_invoice_number)].append(inv)

    bal_map, _ = compute_invoice_currency_balances(db, organization_id, [i.id for i in all_invs])

    # Previously committed row fingerprints for idempotency
    committed_fps = set(
        db.scalars(
            select(InvoiceReconciliationRow.row_fingerprint)
            .join(InvoiceReconciliationBatch, InvoiceReconciliationBatch.id == InvoiceReconciliationRow.batch_id)
            .where(
                InvoiceReconciliationRow.organization_id == organization_id,
                InvoiceReconciliationBatch.status == "committed",
                InvoiceReconciliationRow.applied_at.is_not(None),
                InvoiceReconciliationRow.row_fingerprint != "",
            )
        ).all()
    )
    seen_batch_fps: set[str] = set()

    def cell(r: dict[str, str], field: str, limit: int = 150) -> str:
        hdr = col_map.get(field)
        return (r.get(hdr, "") if hdr else "").strip()[:limit]

    counts = defaultdict(int)
    for idx, raw in enumerate(raw_rows, start=1):
        r_ap = cell(raw, "col_ap_ref", 150)
        r_inv = cell(raw, "col_invoice_number", 150)
        r_vcode = cell(raw, "col_vendor_code", 100)
        r_vname = cell(raw, "col_vendor_name", 200)
        r_idate = cell(raw, "col_invoice_date", 50)
        r_ccy = cell(raw, "col_currency", 20)
        r_amt = cell(raw, "col_invoice_amount", 60)
        r_stat = cell(raw, "col_status", 80)
        r_reg = cell(raw, "col_registered_date", 50)
        r_app = cell(raw, "col_approved_date", 50)
        r_pref = cell(raw, "col_payment_ref", 150)
        r_pdate = cell(raw, "col_payment_date", 50)
        r_pamt = cell(raw, "col_paid_amount", 60)
        r_pccy = cell(raw, "col_payment_currency", 20)
        r_sched = cell(raw, "col_scheduled_date", 50)
        r_comp = cell(raw, "col_company", 80) or (mapping.epicor_company_default if mapping else "")
        r_rem = cell(raw, "col_remarks", 500)

        errs: list[str] = []
        if not r_inv and not r_ap:
            errs.append("Missing both invoice number and Epicor AP reference")
        p_idate, e = _parse_date_str(r_idate)
        if e:
            errs.append(f"Invoice date: {e}")
        p_reg, e = _parse_date_str(r_reg)
        if e:
            errs.append(f"Registered date: {e}")
        p_app, e = _parse_date_str(r_app)
        if e:
            errs.append(f"Approved date: {e}")
        p_pdate, e = _parse_date_str(r_pdate)
        if e:
            errs.append(f"Payment date: {e}")
        p_sched, e = _parse_date_str(r_sched)
        if e:
            errs.append(f"Scheduled date: {e}")
        p_amt, e = _parse_decimal_str(r_amt)
        if e:
            errs.append(f"Invoice amount: {e}")
        p_pamt, e = _parse_decimal_str(r_pamt)
        if e:
            errs.append(f"Paid amount: {e}")

        p_ccy = r_ccy.strip().upper()[:10]
        norm_num = normalize_invoice_number(r_inv)
        norm_stat = normalize_epicor_status(r_stat) or ""
        fp = reconciliation_row_fingerprint(
            organization_id, r_ap, r_vcode, r_inv,
            p_idate.isoformat() if p_idate else r_idate,
            p_ccy, str(p_amt) if p_amt is not None else r_amt,
            norm_stat or r_stat, r_pref,
            str(p_pamt) if p_pamt is not None else r_pamt,
            p_pdate.isoformat() if p_pdate else r_pdate,
        )

        match_status = "valid_unmatched"
        matched_id: str | None = None
        match_method = ""
        cand_ids: list[str] = []
        conflicts: list[str] = []
        conflict_notes: list[str] = []
        decision = "pending"

        if errs:
            match_status = "invalid"
            decision = "skip"
            counts["invalid"] += 1
        elif fp in seen_batch_fps:
            match_status = "duplicate_in_batch"
            conflicts.append("duplicate_external_ref")
            conflict_notes.append("Duplicate row inside the same uploaded file")
            decision = "skip"
            counts["duplicate"] += 1
        elif fp in committed_fps:
            match_status = "already_imported"
            decision = "skip"
            counts["duplicate"] += 1
        else:
            seen_batch_fps.add(fp)
            counts["valid"] += 1
            # Deterministic matching ladder
            cands: list[CanonicalInvoice] = []
            if r_ap and r_ap.upper() in by_ap_ref:
                cands = by_ap_ref[r_ap.upper()]
                match_method = "epicor_ap_ref"
            if not cands and r_vcode and norm_num:
                cands = by_vendor_num.get((r_vcode.upper(), norm_num), [])
                match_method = "vendor_code_and_invoice_number"
            if not cands and norm_num:
                cands = by_num.get(norm_num, [])
                match_method = "invoice_number_only"

            # Deduplicate candidates by id
            uniq = {c.id: c for c in cands}
            cands = list(uniq.values())

            if len(cands) == 1:
                inv = cands[0]
                match_status = "matched"
                matched_id = inv.id
                counts["matched"] += 1
                # Compare values
                if not r_ap:
                    conflicts.append("missing_erp_ref")
                    conflict_notes.append("Row has no Epicor AP reference")
                if p_ccy and inv.currency_code and p_ccy != inv.currency_code:
                    conflicts.append("currency_mismatch")
                    conflict_notes.append(f"File currency {p_ccy} != invoice currency {inv.currency_code}")
                if r_vcode and inv.vendor_code_snapshot and r_vcode.upper() not in {
                    inv.vendor_code_snapshot.upper(), inv.epicor_supplier_code.upper()
                }:
                    conflicts.append("vendor_mismatch")
                    conflict_notes.append(f"File vendor {r_vcode} != {inv.vendor_code_snapshot}")
                if p_amt is not None and inv.original_amount is not None and abs(p_amt - q(inv.original_amount)) > Decimal("0.010"):
                    # Also compare against active obligation in matching currency
                    bal = next((b for b in bal_map.get(inv.id, []) if b.currency_code == (p_ccy or inv.currency_code)), None)
                    if bal is None or abs(p_amt - bal.obligation_amount) > Decimal("0.010"):
                        conflicts.append("amount_mismatch")
                        conflict_notes.append(f"File amount {p_amt} != invoice {inv.original_amount}")
                if norm_stat and inv.epicor_status not in ("not_registered", norm_stat):
                    conflicts.append("status_mismatch")
                    conflict_notes.append(f"File status {norm_stat} != current {inv.epicor_status}")
                if p_pamt is not None and p_pamt > ZERO:
                    pay_ccy = (r_pccy or p_ccy or inv.currency_code).upper()
                    bal = next((b for b in bal_map.get(inv.id, []) if b.currency_code == pay_ccy), None)
                    if bal is not None and p_pamt > bal.obligation_amount and bal.obligation_amount > ZERO:
                        conflicts.append("payment_mismatch")
                        conflict_notes.append(f"Paid amount {p_pamt} exceeds obligation {bal.obligation_amount} {pay_ccy}")
                if conflicts:
                    counts["conflict"] += 1
                    decision = "pending"
                else:
                    decision = "apply"
            elif len(cands) > 1:
                match_status = "ambiguous"
                cand_ids = [c.id for c in cands[:10]]
                conflicts.append("ambiguous_match")
                conflict_notes.append(f"Matches {len(cands)} invoices: {', '.join(c.tracking_number for c in cands[:5])}")
                counts["ambiguous"] += 1
                counts["conflict"] += 1
                decision = "pending"
            else:
                match_status = "valid_unmatched"
                counts["unmatched"] += 1
                decision = "skip"

        db.add(
            InvoiceReconciliationRow(
                organization_id=organization_id,
                batch_id=batch.id,
                row_number=idx,
                row_fingerprint=fp,
                raw_ap_ref=r_ap, raw_invoice_number=r_inv, raw_vendor_code=r_vcode,
                raw_vendor_name=r_vname, raw_invoice_date=r_idate, raw_currency=r_ccy,
                raw_invoice_amount=r_amt, raw_status=r_stat, raw_registered_date=r_reg,
                raw_approved_date=r_app, raw_payment_ref=r_pref, raw_payment_date=r_pdate,
                raw_paid_amount=r_pamt, raw_payment_currency=r_pccy, raw_scheduled_date=r_sched,
                raw_company=r_comp, raw_remarks=r_rem,
                norm_invoice_number=norm_num, parsed_invoice_date=p_idate, parsed_currency=p_ccy,
                parsed_invoice_amount=p_amt, parsed_registered_date=p_reg, parsed_approved_date=p_app,
                parsed_payment_date=p_pdate, parsed_paid_amount=p_pamt, parsed_scheduled_date=p_sched,
                normalized_status=norm_stat, validation_error="; ".join(errs)[:500],
                match_status=match_status, matched_invoice_id=matched_id, match_method=match_method,
                candidate_invoice_ids=",".join(cand_ids)[:500],
                conflict_codes=",".join(conflicts)[:300],
                conflict_detail="; ".join(conflict_notes)[:1000],
                review_decision=decision,
            )
        )

    batch.total_rows = len(raw_rows)
    batch.valid_rows = counts["valid"]
    batch.invalid_rows = counts["invalid"]
    batch.matched_rows = counts["matched"]
    batch.unmatched_rows = counts["unmatched"]
    batch.ambiguous_rows = counts["ambiguous"]
    batch.conflict_rows = counts["conflict"]
    batch.duplicate_rows = counts["duplicate"]

    audit.record(
        db, organization_id=organization_id, actor=user, action="recon_upload",
        entity_type="invoice_recon_batch", entity_id=batch.id, entity_label=bnum,
        summary=f"Uploaded Epicor reconciliation {bnum} ({file_name}): {batch.total_rows} row(s), "
        f"{batch.matched_rows} matched, {batch.conflict_rows} conflict(s)",
        request=request,
    )
    db.commit()
    return get_batch_detail(db, organization_id, batch.id, user)


def review_batch_rows(
    db: Session, organization_id: str, batch_id: str, data: ReconciliationReviewBatchIn, user: User
) -> ReconciliationBatchDetailOut:
    require_cap(user, "invoice-processing:reconcile")
    batch = _batch_or_404(db, organization_id, batch_id)
    if batch.status == "committed":
        raise HTTPException(409, "Committed reconciliation batches cannot be modified")
    actor = actor_name(user)
    ts = now_utc()
    rows_by_id = {
        r.id: r
        for r in db.scalars(
            select(InvoiceReconciliationRow).where(
                InvoiceReconciliationRow.batch_id == batch.id,
                InvoiceReconciliationRow.organization_id == organization_id,
            )
        ).all()
    }
    for d in data.decisions:
        r = rows_by_id.get(d.row_id)
        if r is None:
            raise HTTPException(404, f"Reconciliation row {d.row_id} not found in batch")
        if r.match_status in ("invalid", "duplicate_in_batch", "already_imported") and d.review_decision != "skip":
            raise HTTPException(422, f"Row {r.row_number} ({r.match_status}) can only be skipped")
        if d.review_decision == "link_manual":
            if not d.matched_invoice_id:
                raise HTTPException(422, f"Row {r.row_number}: select a target invoice to manually link")
            canonical_or_404(db, organization_id, d.matched_invoice_id)
            r.matched_invoice_id = d.matched_invoice_id
            r.match_method = "manual_review"
            r.review_decision = "apply"
        else:
            if d.review_decision == "apply" and not r.matched_invoice_id:
                raise HTTPException(422, f"Row {r.row_number} has no matched invoice; link it manually or skip it")
            r.review_decision = d.review_decision
        r.reviewed_by = actor
        r.reviewed_at = ts
    db.commit()
    return get_batch_detail(db, organization_id, batch.id, user)


def commit_batch(
    db: Session,
    organization_id: str,
    batch_id: str,
    data: ReconciliationCommitIn,
    user: User,
    request: Request | None,
) -> ReconciliationBatchDetailOut:
    """Commit approved rows of a reconciliation batch idempotently & atomically."""
    require_cap(user, "invoice-processing:reconcile-commit")
    if data.auto_verify_imported_payments:
        require_cap(user, "invoice-processing:payment-verify")
    batch = _batch_or_404(db, organization_id, batch_id)
    if batch.status == "committed":
        return get_batch_detail(db, organization_id, batch.id, user)
    if batch.status != "previewed":
        raise HTTPException(409, f"Batch {batch.batch_number} is {batch.status} and cannot be committed")

    rows = list(
        db.scalars(
            select(InvoiceReconciliationRow)
            .where(InvoiceReconciliationRow.batch_id == batch.id)
            .order_by(InvoiceReconciliationRow.row_number)
        ).all()
    )
    actor = actor_name(user)
    ts = now_utc()
    committed_cnt = 0
    skipped_cnt = 0
    touched_invs: set[str] = set()

    for r in rows:
        if r.review_decision != "apply" or not r.matched_invoice_id or r.applied_at is not None:
            skipped_cnt += 1
            continue
        canonical = canonical_or_404(db, organization_id, r.matched_invoice_id, for_update=True)
        actions: list[str] = []

        # Update Epicor fields with verified_erp provenance
        if r.raw_company:
            canonical.epicor_company = r.raw_company
        if r.raw_vendor_code and not canonical.epicor_supplier_code:
            canonical.epicor_supplier_code = r.raw_vendor_code
        if r.raw_ap_ref:
            canonical.epicor_ap_ref = r.raw_ap_ref
        if r.parsed_registered_date:
            canonical.epicor_registered_date = r.parsed_registered_date
        if r.parsed_approved_date:
            canonical.epicor_approved_date = r.parsed_approved_date
        if r.parsed_scheduled_date:
            canonical.epicor_payment_scheduled_date = r.parsed_scheduled_date
        if r.raw_payment_ref:
            canonical.epicor_payment_ref = r.raw_payment_ref
        if r.normalized_status:
            canonical.epicor_status = r.normalized_status
            if r.normalized_status == "approved" and canonical.accounts_status in ("submitted", "acknowledged"):
                canonical.accounts_status = "processing_completed"
        canonical.epicor_provenance = "verified_erp"
        canonical.epicor_source = f"Batch {batch.batch_number} ({batch.file_name})"
        canonical.epicor_last_verified_at = ts
        canonical.epicor_last_verified_by = actor
        has_conflict = bool(r.conflict_codes.strip())
        canonical.reconciliation_status = "mismatch" if has_conflict else "reconciled"
        canonical.revision += 1
        canonical.updated_by = actor
        actions.append("epicor_updated")

        db.add(
            InvoiceEpicorEvent(
                organization_id=organization_id,
                canonical_invoice_id=canonical.id,
                reconciliation_batch_id=batch.id,
                event_type="reconciled",
                provenance="verified_erp",
                epicor_company=r.raw_company,
                epicor_supplier_code=r.raw_vendor_code,
                epicor_ap_ref=r.raw_ap_ref,
                external_status=r.normalized_status or r.raw_status,
                external_amount=r.parsed_invoice_amount,
                external_currency=r.parsed_currency,
                external_paid_amount=r.parsed_paid_amount,
                event_date=r.parsed_payment_date or r.parsed_approved_date or r.parsed_registered_date or today_wat(),
                source_description=f"Epicor batch {batch.batch_number}",
                remarks=r.conflict_detail or r.raw_remarks,
                actor_user_id=user.id,
                actor_name=actor,
                created_at=ts,
            )
        )

        # Optionally import payment transaction & allocation (strictly idempotent via fingerprint)
        if (
            data.create_payments_when_present
            and r.parsed_paid_amount is not None
            and r.parsed_paid_amount > ZERO
            and canonical.vendor_id
            and r.raw_payment_ref
        ):
            pay_ccy = (r.raw_payment_currency or r.parsed_currency or canonical.currency_code or "").upper()
            pay_date = r.parsed_payment_date or today_wat()
            fp = payment_external_fingerprint(
                organization_id, "epicor_import", canonical.vendor_id,
                r.raw_payment_ref, pay_date.isoformat(), pay_ccy, r.parsed_paid_amount,
            )
            existing_pay = db.scalar(
                select(InvoicePayment).where(
                    InvoicePayment.organization_id == organization_id,
                    InvoicePayment.external_fingerprint == fp,
                    InvoicePayment.is_deleted.is_(False),
                    InvoicePayment.is_reversed.is_(False),
                )
            )
            if existing_pay is not None:
                r.applied_payment_id = existing_pay.id
                actions.append(f"matched_existing_payment:{existing_pay.payment_number}")
            else:
                try:
                    p_out = create_payment(
                        db,
                        organization_id,
                        PaymentCreateIn(
                            vendor_id=canonical.vendor_id,
                            company_name=canonical.company_name,
                            payment_reference=r.raw_payment_ref,
                            epicor_payment_reference=r.raw_payment_ref,
                            payment_date=pay_date,
                            currency_code=pay_ccy,
                            gross_amount=r.parsed_paid_amount,
                            source="epicor_import",
                            remarks=f"Imported via Epicor batch {batch.batch_number}",
                            allocations=[
                                PaymentAllocationLineIn(
                                    canonical_invoice_id=canonical.id,
                                    allocated_amount=r.parsed_paid_amount,
                                    remarks=f"Auto-allocated from batch {batch.batch_number}",
                                )
                            ],
                        ),
                        user,
                        request,
                        auto_verify=data.auto_verify_imported_payments,
                        reconciliation_batch_id=batch.id,
                        commit=False,
                    )
                    r.applied_payment_id = p_out.id
                    actions.append(f"created_payment:{p_out.payment_number}")
                except HTTPException as exc:
                    actions.append(f"payment_skipped:{exc.detail[:100]}")

        r.applied_action = "; ".join(actions)[:200]
        r.applied_at = ts
        committed_cnt += 1
        touched_invs.add(canonical.id)
        record_lifecycle_event(
            db, canonical, category="reconciliation", event_type="epicor_batch_committed",
            to_state=canonical.reconciliation_status,
            summary=f"Reconciled via batch {batch.batch_number}: {r.applied_action}",
            user=user, reference_code=batch.batch_number,
        )

    for cid in touched_invs:
        c = db.get(CanonicalInvoice, cid)
        if c:
            recompute_canonical_state(db, c)

    batch.status = "committed"
    batch.committed_rows = committed_cnt
    batch.skipped_rows = skipped_cnt
    batch.committed_by_user_id = user.id
    batch.committed_by_name = actor
    batch.committed_at = ts
    if data.remarks:
        batch.remarks = (batch.remarks + f" | {data.remarks}").strip(" |")[:1000]
    batch.updated_by = actor

    audit.record(
        db, organization_id=organization_id, actor=user, action="recon_commit",
        entity_type="invoice_recon_batch", entity_id=batch.id, entity_label=batch.batch_number,
        summary=f"Committed Epicor batch {batch.batch_number}: {committed_cnt} applied, {skipped_cnt} skipped",
        request=request,
    )
    db.commit()
    return get_batch_detail(db, organization_id, batch.id, user)


def list_batches(db: Session, organization_id: str, user: User) -> list[ReconciliationBatchOut]:
    require_cap(user, "invoice-processing:read")
    rows = db.scalars(
        select(InvoiceReconciliationBatch)
        .where(InvoiceReconciliationBatch.organization_id == organization_id, InvoiceReconciliationBatch.is_deleted.is_(False))
        .order_by(desc(InvoiceReconciliationBatch.created_at))
        .limit(100)
    ).all()
    return [_batch_out(b) for b in rows]


def get_batch_detail(db: Session, organization_id: str, batch_id: str, user: User) -> ReconciliationBatchDetailOut:
    require_cap(user, "invoice-processing:read")
    b = _batch_or_404(db, organization_id, batch_id)
    rows = list(
        db.scalars(
            select(InvoiceReconciliationRow)
            .where(InvoiceReconciliationRow.batch_id == b.id)
            .order_by(InvoiceReconciliationRow.row_number)
        ).all()
    )
    m_ids = {r.matched_invoice_id for r in rows if r.matched_invoice_id}
    inv_info = {
        i[0]: (i[1], i[2])
        for i in db.execute(
            select(CanonicalInvoice.id, CanonicalInvoice.tracking_number, CanonicalInvoice.invoice_number)
            .where(CanonicalInvoice.id.in_(m_ids))
        ).all()
    } if m_ids else {}

    # Count open invoices already sent to Accounts/Epicor that were absent from this report (informational only!)
    absent_stmt = select(CanonicalInvoice.id).where(
        CanonicalInvoice.organization_id == organization_id,
        CanonicalInvoice.is_deleted.is_(False),
        CanonicalInvoice.is_closed.is_(False),
        CanonicalInvoice.accounts_status.in_(("submitted", "acknowledged")),
    )
    if m_ids:
        absent_stmt = absent_stmt.where(CanonicalInvoice.id.notin_(m_ids))
    absent_count = len(db.scalars(absent_stmt).all())

    return ReconciliationBatchDetailOut(
        **_batch_out(b).model_dump(),
        absent_invoice_count=absent_count,
        rows=[
            ReconciliationRowOut(
                id=r.id, row_number=r.row_number, raw_ap_ref=r.raw_ap_ref,
                raw_invoice_number=r.raw_invoice_number, raw_vendor_code=r.raw_vendor_code,
                raw_vendor_name=r.raw_vendor_name, raw_currency=r.raw_currency,
                raw_invoice_amount=r.raw_invoice_amount, raw_status=r.raw_status,
                raw_payment_ref=r.raw_payment_ref, raw_paid_amount=r.raw_paid_amount,
                raw_payment_date=r.raw_payment_date, parsed_currency=r.parsed_currency,
                parsed_invoice_amount=r.parsed_invoice_amount, parsed_paid_amount=r.parsed_paid_amount,
                parsed_payment_date=r.parsed_payment_date, normalized_status=r.normalized_status,
                validation_error=r.validation_error, match_status=r.match_status,
                matched_invoice_id=r.matched_invoice_id,
                matched_tracking_number=inv_info.get(r.matched_invoice_id, ("", ""))[0] if r.matched_invoice_id else "",
                matched_invoice_number=inv_info.get(r.matched_invoice_id, ("", ""))[1] if r.matched_invoice_id else "",
                match_method=r.match_method,
                candidate_invoice_ids=[x for x in r.candidate_invoice_ids.split(",") if x],
                conflict_codes=[x for x in r.conflict_codes.split(",") if x],
                conflict_detail=r.conflict_detail, review_decision=r.review_decision,
                reviewed_by=r.reviewed_by, applied_action=r.applied_action,
                applied_payment_id=r.applied_payment_id,
            )
            for r in rows
        ],
    )


def export_batch_csv(db: Session, organization_id: str, batch_id: str, user: User, *, errors_only: bool = False) -> tuple[str, bytes]:
    require_cap(user, "invoice-processing:export")
    detail = get_batch_detail(db, organization_id, batch_id, user)
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow([
        "Row", "AP Ref", "Vendor Code", "Invoice Number", "Currency", "Invoice Amount",
        "Status", "Payment Ref", "Paid Amount", "Payment Date", "Match Status",
        "Matched Tracking #", "Match Method", "Conflicts", "Conflict Detail",
        "Validation Error", "Review Decision", "Applied Action",
    ])
    for r in detail.rows:
        if errors_only and not r.validation_error and not r.conflict_codes and r.match_status in ("matched", "already_imported"):
            continue
        writer.writerow([
            safe_csv_cell(v) for v in (
                r.row_number, r.raw_ap_ref, r.raw_vendor_code, r.raw_invoice_number,
                r.parsed_currency or r.raw_currency, str(r.parsed_invoice_amount or r.raw_invoice_amount),
                r.normalized_status or r.raw_status, r.raw_payment_ref,
                str(r.parsed_paid_amount or r.raw_paid_amount), r.raw_payment_date,
                r.match_status, r.matched_tracking_number, r.match_method,
                ", ".join(r.conflict_codes), r.conflict_detail, r.validation_error,
                r.review_decision, r.applied_action,
            )
        ])
    suffix = "errors" if errors_only else "report"
    return f"{detail.batch_number}-{suffix}.csv", buf.getvalue().encode("utf-8-sig")


def _batch_or_404(db: Session, organization_id: str, batch_id: str) -> InvoiceReconciliationBatch:
    b = db.scalar(
        select(InvoiceReconciliationBatch).where(
            InvoiceReconciliationBatch.id == batch_id,
            InvoiceReconciliationBatch.organization_id == organization_id,
            InvoiceReconciliationBatch.is_deleted.is_(False),
        )
    )
    if b is None:
        raise HTTPException(404, "Reconciliation batch not found")
    return b


def _batch_out(b: InvoiceReconciliationBatch) -> ReconciliationBatchOut:
    return ReconciliationBatchOut(
        id=b.id, batch_number=b.batch_number, file_name=b.file_name, file_sha256=b.file_sha256,
        file_size_bytes=b.file_size_bytes, file_format=b.file_format, mapping_id=b.mapping_id,
        mapping_name_snapshot=b.mapping_name_snapshot,
        detected_headers=[h for h in b.detected_headers.split(HEADER_SEP) if h],
        status=b.status, total_rows=b.total_rows, valid_rows=b.valid_rows, invalid_rows=b.invalid_rows,
        matched_rows=b.matched_rows, unmatched_rows=b.unmatched_rows, ambiguous_rows=b.ambiguous_rows,
        conflict_rows=b.conflict_rows, duplicate_rows=b.duplicate_rows,
        committed_rows=b.committed_rows, skipped_rows=b.skipped_rows,
        is_duplicate_file=b.is_duplicate_file, committed_by_name=b.committed_by_name,
        committed_at=b.committed_at, remarks=b.remarks, created_by=b.created_by, created_at=b.created_at,
    )
