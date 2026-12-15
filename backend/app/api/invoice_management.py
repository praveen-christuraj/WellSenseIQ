"""Enterprise Invoice Inbox, Lifecycle, Payment, Epicor Reconciliation & Governance APIs."""

from __future__ import annotations

import json
from datetime import date
from urllib.parse import quote

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, Response, UploadFile
from fastapi.responses import Response as FileResponse
from pydantic import BaseModel, ConfigDict

from app.api.deps import Current, Db, require, require_any
from app.schemas.invoice_management import (
    AccountsEventIn,
    AccountsEventOut,
    AdjustmentCreateIn,
    AdjustmentDecisionIn,
    AdjustmentOut,
    AgeingAnalysisOut,
    AnalyticsOut,
    AssignInvoiceIn,
    AttachmentSummaryOut,
    BulkAssignIn,
    CancelIdvsDraftIn,
    CanonicalInvoiceCreateIn,
    CanonicalInvoiceDetailOut,
    CanonicalInvoiceUpdateIn,
    CloseInvoiceIn,
    ControlCentreOut,
    CreateIdvsFromInvoiceIn,
    CreateIdvsFromInvoiceOut,
    DocumentChecklistItemIn,
    DuplicateCheckIn,
    DuplicateCheckOut,
    DuplicateFlagIn,
    EpicorEventOut,
    EpicorManualUpdateIn,
    ExceptionCreateIn,
    ExceptionOut,
    ExceptionUpdateIn,
    FollowupCreateIn,
    FollowupOut,
    FollowupUpdateIn,
    HoldActionIn,
    HolidayIn,
    HolidayOut,
    IdvsExemptIn,
    InboxQueueCountsOut,
    IntakeTransitionIn,
    MyPendingActionsOut,
    ObligationOut,
    ObligationUpsertIn,
    OperationalAllocationIn,
    PaginatedInvoicesOut,
    PaymentAllocateIn,
    PaymentCreateIn,
    PaymentOut,
    PaymentVerifyIn,
    ReconciliationBatchDetailOut,
    ReconciliationBatchOut,
    ReconciliationCommitIn,
    ReconciliationMappingIn,
    ReconciliationMappingOut,
    ReconciliationReviewBatchIn,
    ReleaseHoldIn,
    ReverseReasonIn,
    SavedViewIn,
    SavedViewOut,
    SlaRuleIn,
    SlaRuleOut,
    SlaSweepOut,
    VendorStatementOut,
    WorkspaceSettingsIn,
    WorkspaceSettingsOut,
)
from app.services import invoice_governance, invoice_inbox, invoice_payments, invoice_tracking

router = APIRouter(prefix="/invoice-processing", tags=["invoice-management"])


class BulkCountOut(BaseModel):
    model_config = ConfigDict(extra="forbid")
    affected_count: int


class ConnectorStatusOut(BaseModel):
    model_config = ConfigDict(extra="forbid")
    connector_name: str
    is_configured: bool
    mode: str
    note: str


# ---------------------------------------------------------------------------
# Invoice Inbox & Canonical Invoice Workspace
# ---------------------------------------------------------------------------


@router.get("/inbox/queues", response_model=InboxQueueCountsOut, dependencies=[Depends(require("invoice-processing:read"))])
def inbox_queues(db: Db, user: Current):
    return invoice_inbox.inbox_queue_counts(db, user.organization_id, user)


@router.post("/inbox/check-duplicates", response_model=DuplicateCheckOut, dependencies=[Depends(require("invoice-processing:read"))])
def check_duplicates(data: DuplicateCheckIn, db: Db, user: Current):
    return invoice_inbox.check_duplicates(db, user.organization_id, data)


@router.get("/canonical", response_model=PaginatedInvoicesOut, dependencies=[Depends(require("invoice-processing:read"))])
def list_canonical(
    db: Db,
    user: Current,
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
    date_field: str = "receipt_date",
    date_from: date | None = None,
    date_to: date | None = None,
    sort_by: str = "created_at",
    sort_dir: str = "desc",
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
):
    return invoice_inbox.list_canonical_invoices(
        db,
        user.organization_id,
        user,
        queue=queue,
        search=search,
        lifecycle_stage=lifecycle_stage,
        intake_status=intake_status,
        idvs_status=idvs_status,
        accounts_status=accounts_status,
        epicor_status=epicor_status,
        payment_status=payment_status,
        exception_status=exception_status,
        reconciliation_status=reconciliation_status,
        due_status=due_status,
        vendor_id=vendor_id,
        currency_code=currency_code,
        block_id=block_id,
        rig_id=rig_id,
        well_id=well_id,
        assigned_user_id=assigned_user_id,
        on_hold=on_hold,
        overdue=overdue,
        legacy_unreconciled=legacy_unreconciled,
        date_field=date_field,
        date_from=date_from,
        date_to=date_to,
        sort_by=sort_by,
        sort_dir=sort_dir,
        page=page,
        page_size=page_size,
    )


@router.post("/canonical", response_model=CanonicalInvoiceDetailOut, status_code=201, dependencies=[Depends(require("invoice-processing:inbox-register"))])
def register_canonical(data: CanonicalInvoiceCreateIn, request: Request, db: Db, user: Current):
    return invoice_inbox.register_invoice(db, user.organization_id, data, user, request)


@router.post("/canonical/bulk-assign", response_model=BulkCountOut, dependencies=[Depends(require("invoice-processing:inbox-register"))])
def bulk_assign_canonical(data: BulkAssignIn, request: Request, db: Db, user: Current):
    return BulkCountOut(affected_count=invoice_inbox.bulk_assign(db, user.organization_id, data, user, request))


@router.get("/canonical/{invoice_id}", response_model=CanonicalInvoiceDetailOut, dependencies=[Depends(require("invoice-processing:read"))])
def get_canonical(invoice_id: str, db: Db, user: Current):
    return invoice_inbox.get_canonical_invoice_detail(db, user.organization_id, invoice_id, user)


@router.patch("/canonical/{invoice_id}", response_model=CanonicalInvoiceDetailOut, dependencies=[Depends(require("invoice-processing:inbox-register"))])
def update_canonical(invoice_id: str, data: CanonicalInvoiceUpdateIn, request: Request, db: Db, user: Current):
    return invoice_inbox.update_invoice(db, user.organization_id, invoice_id, data, user, request)


@router.post("/canonical/{invoice_id}/intake-transition", response_model=CanonicalInvoiceDetailOut, dependencies=[Depends(require("invoice-processing:inbox-screen"))])
def transition_intake(invoice_id: str, data: IntakeTransitionIn, request: Request, db: Db, user: Current):
    return invoice_inbox.transition_intake(db, user.organization_id, invoice_id, data, user, request)


@router.post("/canonical/{invoice_id}/assign", response_model=CanonicalInvoiceDetailOut, dependencies=[Depends(require("invoice-processing:inbox-register"))])
def assign_canonical(invoice_id: str, data: AssignInvoiceIn, request: Request, db: Db, user: Current):
    return invoice_inbox.assign_invoice(db, user.organization_id, invoice_id, data, user, request)


@router.post("/canonical/{invoice_id}/hold", response_model=CanonicalInvoiceDetailOut, dependencies=[Depends(require("invoice-processing:exception-manage"))])
def hold_canonical(invoice_id: str, data: HoldActionIn, request: Request, db: Db, user: Current):
    return invoice_inbox.hold_invoice(db, user.organization_id, invoice_id, data, user, request)


@router.post("/canonical/{invoice_id}/release-hold", response_model=CanonicalInvoiceDetailOut, dependencies=[Depends(require("invoice-processing:exception-manage"))])
def release_hold_canonical(invoice_id: str, data: ReleaseHoldIn, request: Request, db: Db, user: Current):
    return invoice_inbox.release_hold(db, user.organization_id, invoice_id, data, user, request)


@router.post("/canonical/{invoice_id}/flag-duplicate", response_model=CanonicalInvoiceDetailOut, dependencies=[Depends(require("invoice-processing:inbox-screen"))])
def flag_duplicate_canonical(invoice_id: str, data: DuplicateFlagIn, request: Request, db: Db, user: Current):
    return invoice_inbox.flag_duplicate(db, user.organization_id, invoice_id, data, user, request)


@router.put("/canonical/{invoice_id}/allocations", response_model=CanonicalInvoiceDetailOut, dependencies=[Depends(require("invoice-processing:inbox-register"))])
def save_allocations(invoice_id: str, items: list[OperationalAllocationIn], request: Request, db: Db, user: Current):
    return invoice_inbox.save_operational_allocations(db, user.organization_id, invoice_id, items, user, request)


@router.put("/canonical/{invoice_id}/checklist", response_model=CanonicalInvoiceDetailOut, dependencies=[Depends(require("invoice-processing:inbox-screen"))])
def save_checklist(invoice_id: str, items: list[DocumentChecklistItemIn], db: Db, user: Current):
    return invoice_inbox.save_checklist(db, user.organization_id, invoice_id, items, user)


@router.post("/canonical/{invoice_id}/attachments", response_model=list[AttachmentSummaryOut], status_code=201, dependencies=[Depends(require("invoice-processing:document-upload"))])
def upload_canonical_attachments(
    invoice_id: str,
    request: Request,
    db: Db,
    user: Current,
    files: list[UploadFile] = File(...),
    document_type: str = Form("vendor_invoice"),
    label: str = Form(""),
    notes: str = Form(""),
    supersedes_attachment_id: str | None = Form(None),
):
    return invoice_inbox.upload_canonical_attachments(
        db,
        user.organization_id,
        invoice_id,
        files,
        document_type=document_type,
        label=label,
        notes=notes,
        supersedes_attachment_id=supersedes_attachment_id or None,
        user=user,
        request=request,
    )


@router.post("/canonical/{invoice_id}/create-idvs", response_model=CreateIdvsFromInvoiceOut, dependencies=[Depends(require("invoice-processing:create"))])
def create_idvs_from_invoice(invoice_id: str, data: CreateIdvsFromInvoiceIn, request: Request, db: Db, user: Current):
    return invoice_inbox.create_idvs_from_invoice(db, user.organization_id, invoice_id, data, user, request)


@router.post("/canonical/{invoice_id}/cancel-idvs-draft", response_model=CanonicalInvoiceDetailOut, dependencies=[Depends(require("invoice-processing:idvs-cancel"))])
def cancel_idvs_draft(invoice_id: str, data: CancelIdvsDraftIn, request: Request, db: Db, user: Current):
    return invoice_inbox.cancel_idvs_draft(db, user.organization_id, invoice_id, data, user, request)


@router.post("/canonical/{invoice_id}/idvs-exempt", response_model=CanonicalInvoiceDetailOut, dependencies=[Depends(require("invoice-processing:idvs-cancel"))])
def grant_idvs_exemption(invoice_id: str, data: IdvsExemptIn, request: Request, db: Db, user: Current):
    return invoice_inbox.grant_idvs_exemption(db, user.organization_id, invoice_id, data, user, request)


@router.post("/canonical/{invoice_id}/close", response_model=CanonicalInvoiceDetailOut, dependencies=[Depends(require("invoice-processing:close"))])
def close_canonical(invoice_id: str, data: CloseInvoiceIn, request: Request, db: Db, user: Current):
    return invoice_inbox.close_invoice(db, user.organization_id, invoice_id, data, user, request)


# ---------------------------------------------------------------------------
# Saved Register / Inbox Views
# ---------------------------------------------------------------------------


@router.get("/saved-views", response_model=list[SavedViewOut], dependencies=[Depends(require("invoice-processing:read"))])
def list_saved_views(db: Db, user: Current, scope: str = "register"):
    return invoice_inbox.list_saved_views(db, user.organization_id, user, scope)


@router.post("/saved-views", response_model=SavedViewOut, status_code=201, dependencies=[Depends(require("invoice-processing:read"))])
def create_saved_view(data: SavedViewIn, db: Db, user: Current):
    return invoice_inbox.create_saved_view(db, user.organization_id, data, user)


@router.delete("/saved-views/{view_id}", status_code=204, dependencies=[Depends(require("invoice-processing:read"))])
def delete_saved_view(view_id: str, db: Db, user: Current):
    invoice_inbox.delete_saved_view(db, user.organization_id, view_id, user)
    return Response(status_code=204)


# ---------------------------------------------------------------------------
# Accounts Handover & Manual Epicor Tracking
# ---------------------------------------------------------------------------


@router.post("/canonical/{invoice_id}/accounts-events", response_model=AccountsEventOut, status_code=201, dependencies=[Depends(require("invoice-processing:accounts-track"))])
def record_accounts_event(invoice_id: str, data: AccountsEventIn, request: Request, db: Db, user: Current):
    return invoice_tracking.record_accounts_event(db, user.organization_id, invoice_id, data, user, request)


@router.post("/canonical/{invoice_id}/epicor-events", response_model=EpicorEventOut, status_code=201, dependencies=[Depends(require("invoice-processing:epicor-track"))])
def record_epicor_event(invoice_id: str, data: EpicorManualUpdateIn, request: Request, db: Db, user: Current):
    return invoice_tracking.record_epicor_update(db, user.organization_id, invoice_id, data, user, request)


# ---------------------------------------------------------------------------
# Epicor Reconciliation (CSV/XLSX mappings, preview, review, commit, export)
# ---------------------------------------------------------------------------


@router.get("/reconciliation/connector-status", response_model=ConnectorStatusOut, dependencies=[Depends(require("invoice-processing:read"))])
def get_connector_status(_user: Current):
    return ConnectorStatusOut(**invoice_tracking.connector_status())


@router.get("/reconciliation/mappings", response_model=list[ReconciliationMappingOut], dependencies=[Depends(require("invoice-processing:read"))])
def list_recon_mappings(db: Db, user: Current):
    return invoice_tracking.list_mappings(db, user.organization_id, user)


@router.post("/reconciliation/mappings", response_model=ReconciliationMappingOut, status_code=201, dependencies=[Depends(require("invoice-processing:reconcile"))])
def create_recon_mapping(data: ReconciliationMappingIn, db: Db, user: Current):
    return invoice_tracking.save_mapping(db, user.organization_id, data, user, mapping_id=None)


@router.put("/reconciliation/mappings/{mapping_id}", response_model=ReconciliationMappingOut, dependencies=[Depends(require("invoice-processing:reconcile"))])
def update_recon_mapping(mapping_id: str, data: ReconciliationMappingIn, db: Db, user: Current):
    return invoice_tracking.save_mapping(db, user.organization_id, data, user, mapping_id=mapping_id)


@router.delete("/reconciliation/mappings/{mapping_id}", status_code=204, dependencies=[Depends(require("invoice-processing:reconcile"))])
def delete_recon_mapping(mapping_id: str, db: Db, user: Current):
    invoice_tracking.delete_mapping(db, user.organization_id, mapping_id, user)
    return Response(status_code=204)


@router.get("/reconciliation/batches", response_model=list[ReconciliationBatchOut], dependencies=[Depends(require("invoice-processing:read"))])
def list_recon_batches(db: Db, user: Current):
    return invoice_tracking.list_batches(db, user.organization_id, user)


@router.post("/reconciliation/batches/upload", response_model=ReconciliationBatchDetailOut, status_code=201, dependencies=[Depends(require("invoice-processing:reconcile"))])
def upload_recon_batch(
    request: Request,
    db: Db,
    user: Current,
    file: UploadFile = File(...),
    mapping_id: str | None = Form(None),
    column_overrides_json: str = Form(""),
    remarks: str = Form(""),
):
    overrides: dict[str, str] | None = None
    if column_overrides_json.strip():
        try:
            parsed = json.loads(column_overrides_json)
            if not isinstance(parsed, dict):
                raise ValueError("must be an object")
            overrides = {str(k): str(v) for k, v in parsed.items() if v}
        except (ValueError, TypeError) as exc:
            raise HTTPException(422, f"Invalid column_overrides_json: {exc}") from exc
    return invoice_tracking.upload_and_preview_batch(
        db,
        user.organization_id,
        file,
        mapping_id=mapping_id or None,
        column_overrides=overrides,
        remarks=remarks,
        user=user,
        request=request,
    )


@router.get("/reconciliation/batches/{batch_id}", response_model=ReconciliationBatchDetailOut, dependencies=[Depends(require("invoice-processing:read"))])
def get_recon_batch(batch_id: str, db: Db, user: Current):
    return invoice_tracking.get_batch_detail(db, user.organization_id, batch_id, user)


@router.post("/reconciliation/batches/{batch_id}/review", response_model=ReconciliationBatchDetailOut, dependencies=[Depends(require("invoice-processing:reconcile"))])
def review_recon_batch(batch_id: str, data: ReconciliationReviewBatchIn, db: Db, user: Current):
    return invoice_tracking.review_batch_rows(db, user.organization_id, batch_id, data, user)


@router.post("/reconciliation/batches/{batch_id}/commit", response_model=ReconciliationBatchDetailOut, dependencies=[Depends(require("invoice-processing:reconcile-commit"))])
def commit_recon_batch(batch_id: str, data: ReconciliationCommitIn, request: Request, db: Db, user: Current):
    return invoice_tracking.commit_batch(db, user.organization_id, batch_id, data, user, request)


@router.get("/reconciliation/batches/{batch_id}/export", dependencies=[Depends(require("invoice-processing:export"))])
def export_recon_batch(batch_id: str, db: Db, user: Current, errors_only: bool = False):
    fname, payload = invoice_tracking.export_batch_csv(db, user.organization_id, batch_id, user, errors_only=errors_only)
    encoded = quote(fname)
    return FileResponse(
        content=payload,
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": f"attachment; filename=\"{encoded}\"; filename*=UTF-8''{encoded}",
            "X-Content-Type-Options": "nosniff",
        },
    )


# ---------------------------------------------------------------------------
# Settlement Obligations, Payments, Allocations, Adjustments & Vendor Statements
# ---------------------------------------------------------------------------


@router.get("/obligations", response_model=list[ObligationOut], dependencies=[Depends(require("invoice-processing:read"))])
def list_obligations(
    db: Db,
    user: Current,
    canonical_invoice_id: str = "",
    currency_code: str = "",
    status: str = "",
    vendor_id: str = "",
):
    return invoice_payments.list_obligations(
        db, user.organization_id, user,
        canonical_invoice_id=canonical_invoice_id, currency_code=currency_code, status=status, vendor_id=vendor_id,
    )


@router.post("/obligations", response_model=ObligationOut, status_code=201, dependencies=[Depends(require_any("invoice-processing:payment-record", "invoice-processing:payment-verify"))])
def upsert_obligation(data: ObligationUpsertIn, request: Request, db: Db, user: Current):
    return invoice_payments.upsert_obligation(db, user.organization_id, data, user, request)


@router.post("/obligations/{obligation_id}/confirm", response_model=ObligationOut, dependencies=[Depends(require("invoice-processing:payment-verify"))])
def confirm_obligation(obligation_id: str, request: Request, db: Db, user: Current):
    return invoice_payments.confirm_obligation(db, user.organization_id, obligation_id, user, request)


@router.get("/payments", response_model=list[PaymentOut], dependencies=[Depends(require("invoice-processing:read"))])
def list_payments(
    db: Db,
    user: Current,
    vendor_id: str = "",
    currency_code: str = "",
    verification_status: str = "",
    include_reversed: bool = False,
    unallocated_only: bool = False,
):
    return invoice_payments.list_payments(
        db, user.organization_id, user,
        vendor_id=vendor_id, currency_code=currency_code,
        verification_status=verification_status, include_reversed=include_reversed,
        unallocated_only=unallocated_only,
    )


@router.post("/payments", response_model=PaymentOut, status_code=201, dependencies=[Depends(require("invoice-processing:payment-record"))])
def create_payment(data: PaymentCreateIn, request: Request, db: Db, user: Current, auto_verify: bool = False):
    return invoice_payments.create_payment(
        db, user.organization_id, data, user, request, auto_verify=auto_verify, reconciliation_batch_id=None, commit=True
    )


@router.post("/payments/{payment_id}/allocate", response_model=PaymentOut, dependencies=[Depends(require("invoice-processing:payment-record"))])
def allocate_payment(payment_id: str, data: PaymentAllocateIn, request: Request, db: Db, user: Current):
    return invoice_payments.allocate_payment(db, user.organization_id, payment_id, data, user, request)


@router.post("/payments/{payment_id}/verify", response_model=PaymentOut, dependencies=[Depends(require("invoice-processing:payment-verify"))])
def verify_payment(payment_id: str, data: PaymentVerifyIn, request: Request, db: Db, user: Current):
    return invoice_payments.verify_payment(db, user.organization_id, payment_id, data, user, request)


@router.post("/payments/{payment_id}/reverse", response_model=PaymentOut, dependencies=[Depends(require("invoice-processing:payment-reverse"))])
def reverse_payment(payment_id: str, data: ReverseReasonIn, request: Request, db: Db, user: Current):
    return invoice_payments.reverse_payment(db, user.organization_id, payment_id, data, user, request)


@router.post("/payment-allocations/{allocation_id}/reverse", response_model=PaymentOut, dependencies=[Depends(require("invoice-processing:payment-reverse"))])
def reverse_allocation(allocation_id: str, data: ReverseReasonIn, request: Request, db: Db, user: Current):
    return invoice_payments.reverse_allocation(db, user.organization_id, allocation_id, data, user, request)


@router.get("/adjustments", response_model=list[AdjustmentOut], dependencies=[Depends(require("invoice-processing:read"))])
def list_adjustments(db: Db, user: Current, canonical_invoice_id: str = "", status: str = ""):
    return invoice_payments.list_adjustments(
        db, user.organization_id, user, canonical_invoice_id=canonical_invoice_id, status=status
    )


@router.post("/adjustments", response_model=AdjustmentOut, status_code=201, dependencies=[Depends(require("invoice-processing:adjustment-manage"))])
def create_adjustment(data: AdjustmentCreateIn, request: Request, db: Db, user: Current):
    return invoice_payments.create_adjustment(db, user.organization_id, data, user, request)


@router.post("/adjustments/{adjustment_id}/decide", response_model=AdjustmentOut, dependencies=[Depends(require("invoice-processing:adjustment-manage"))])
def decide_adjustment(adjustment_id: str, data: AdjustmentDecisionIn, request: Request, db: Db, user: Current):
    return invoice_payments.decide_adjustment(db, user.organization_id, adjustment_id, data, user, request)


@router.post("/adjustments/{adjustment_id}/reverse", response_model=AdjustmentOut, dependencies=[Depends(require("invoice-processing:payment-reverse"))])
def reverse_adjustment(adjustment_id: str, data: ReverseReasonIn, request: Request, db: Db, user: Current):
    return invoice_payments.reverse_adjustment(db, user.organization_id, adjustment_id, data, user, request)


@router.get("/statements/{vendor_id}", response_model=VendorStatementOut, dependencies=[Depends(require("invoice-processing:read"))])
def get_vendor_statement(
    vendor_id: str,
    db: Db,
    user: Current,
    currency_code: str = "",
    date_from: date | None = None,
    date_to: date | None = None,
):
    return invoice_payments.vendor_statement(
        db, user.organization_id, user,
        vendor_id=vendor_id, currency_code=currency_code, date_from=date_from, date_to=date_to,
    )


# ---------------------------------------------------------------------------
# Exceptions, Follow-ups, SLAs & Governance
# ---------------------------------------------------------------------------


@router.get("/exceptions", response_model=list[ExceptionOut], dependencies=[Depends(require("invoice-processing:read"))])
def list_exceptions(
    db: Db,
    user: Current,
    canonical_invoice_id: str = "",
    status: str = "",
    category: str = "",
    severity: str = "",
    blocking_only: bool = False,
):
    return invoice_governance.list_exceptions(
        db, user.organization_id, user,
        canonical_invoice_id=canonical_invoice_id, status=status, category=category,
        severity=severity, blocking_only=blocking_only,
    )


@router.post("/exceptions", response_model=ExceptionOut, status_code=201, dependencies=[Depends(require("invoice-processing:exception-manage"))])
def create_exception(data: ExceptionCreateIn, request: Request, db: Db, user: Current):
    return invoice_governance.create_exception(db, user.organization_id, data, user, request)


@router.patch("/exceptions/{exception_id}", response_model=ExceptionOut, dependencies=[Depends(require("invoice-processing:exception-manage"))])
def update_exception(exception_id: str, data: ExceptionUpdateIn, request: Request, db: Db, user: Current):
    return invoice_governance.update_exception(db, user.organization_id, exception_id, data, user, request)


@router.get("/followups", response_model=list[FollowupOut], dependencies=[Depends(require("invoice-processing:read"))])
def list_followups(
    db: Db,
    user: Current,
    canonical_invoice_id: str = "",
    status: str = "",
    assigned_user_id: str = "",
    mine_only: bool = False,
):
    return invoice_governance.list_followups(
        db, user.organization_id, user,
        canonical_invoice_id=canonical_invoice_id, status=status,
        assigned_user_id=assigned_user_id, mine_only=mine_only,
    )


@router.post("/followups", response_model=FollowupOut, status_code=201, dependencies=[Depends(require("invoice-processing:followup-manage"))])
def create_followup(data: FollowupCreateIn, request: Request, db: Db, user: Current):
    return invoice_governance.create_followup(db, user.organization_id, data, user, request)


@router.patch("/followups/{followup_id}", response_model=FollowupOut, dependencies=[Depends(require("invoice-processing:followup-manage"))])
def update_followup(followup_id: str, data: FollowupUpdateIn, request: Request, db: Db, user: Current):
    return invoice_governance.update_followup(db, user.organization_id, followup_id, data, user, request)


@router.post("/sla/sweep", response_model=SlaSweepOut, dependencies=[Depends(require("invoice-processing:followup-manage"))])
def trigger_sla_sweep(request: Request, db: Db, user: Current):
    return invoice_governance.run_sla_sweep(db, user.organization_id, user, request)


@router.get("/my-pending-actions", response_model=MyPendingActionsOut, dependencies=[Depends(require("invoice-processing:read"))])
def get_my_pending_actions(db: Db, user: Current):
    return invoice_governance.my_pending_actions(db, user.organization_id, user)


# ---------------------------------------------------------------------------
# Workspace Settings, SLA Rules & Holidays
# ---------------------------------------------------------------------------


@router.get("/workspace-settings", response_model=WorkspaceSettingsOut, dependencies=[Depends(require("invoice-processing:read"))])
def get_workspace_settings(db: Db, user: Current):
    return invoice_governance.get_settings(db, user.organization_id, user)


@router.put("/workspace-settings", response_model=WorkspaceSettingsOut, dependencies=[Depends(require("invoice-processing:configure"))])
def put_workspace_settings(data: WorkspaceSettingsIn, request: Request, db: Db, user: Current):
    return invoice_governance.update_settings(db, user.organization_id, data, user, request)


@router.get("/sla-rules", response_model=list[SlaRuleOut], dependencies=[Depends(require("invoice-processing:read"))])
def get_sla_rules(db: Db, user: Current):
    return invoice_governance.list_sla_rules(db, user.organization_id, user)


@router.put("/sla-rules", response_model=SlaRuleOut, dependencies=[Depends(require("invoice-processing:configure"))])
def put_sla_rule(data: SlaRuleIn, request: Request, db: Db, user: Current):
    return invoice_governance.upsert_sla_rule(db, user.organization_id, data, user, request)


@router.get("/holidays", response_model=list[HolidayOut], dependencies=[Depends(require("invoice-processing:read"))])
def get_holidays(db: Db, user: Current):
    return invoice_governance.list_holidays(db, user.organization_id, user)


@router.post("/holidays", response_model=HolidayOut, status_code=201, dependencies=[Depends(require("invoice-processing:configure"))])
def post_holiday(data: HolidayIn, db: Db, user: Current):
    return invoice_governance.create_holiday(db, user.organization_id, data, user)


@router.delete("/holidays/{holiday_id}", status_code=204, dependencies=[Depends(require("invoice-processing:configure"))])
def delete_holiday(holiday_id: str, db: Db, user: Current):
    invoice_governance.delete_holiday(db, user.organization_id, holiday_id, user)
    return Response(status_code=204)


# ---------------------------------------------------------------------------
# Control Centre, Ageing Analysis & Reports / Analytics
# ---------------------------------------------------------------------------


@router.get("/control-centre", response_model=ControlCentreOut, dependencies=[Depends(require("invoice-processing:read"))])
def get_control_centre(db: Db, user: Current):
    return invoice_governance.control_centre_dashboard(db, user.organization_id, user)


@router.get("/ageing", response_model=AgeingAnalysisOut, dependencies=[Depends(require("invoice-processing:read"))])
def get_ageing(
    db: Db,
    user: Current,
    basis: str = "due_date",
    currency_code: str = "",
    open_only: bool = True,
):
    return invoice_governance.ageing_analysis(
        db, user.organization_id, user, basis=basis, currency_code=currency_code, open_only=open_only
    )


@router.get("/reports/analytics", response_model=AnalyticsOut, dependencies=[Depends(require("invoice-processing:read"))])
def get_analytics(db: Db, user: Current, currency_code: str = ""):
    return invoice_governance.reports_analytics(db, user.organization_id, user, currency_code=currency_code)
