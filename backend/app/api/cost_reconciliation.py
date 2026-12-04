"""Tenant-scoped Services & Consumables Cost Reconciliation REST endpoints."""

from datetime import date
import csv
import io

from fastapi import APIRouter, Depends, Query, Request, Response, status

from app.api.deps import Current, Db, granted, owner, require
from app.schemas.cost_reconciliation import (
    CostReconciliationBulkResult,
    CostReconciliationCreate,
    CostReconciliationExportAudit,
    CostReconciliationFinalizeIn,
    CostReconciliationIDs,
    CostReconciliationImportRequest,
    CostReconciliationImportResponse,
    CostReconciliationItemDatesOut,
    CostReconciliationLedgerRow,
    CostReconciliationOut,
    CostReconciliationOverviewOut,
    CostReconciliationPreviewIn,
    CostReconciliationPreviewOut,
    CostReconciliationReference,
    CostReconciliationReopenIn,
    CostReconciliationUpdate,
    CostReconciliationWorkspaceOut,
    ReconInvoiceOption,
)
from app.services import cost_reconciliation as service

router = APIRouter(prefix="/cost-reconciliation", tags=["Cost Reconciliation"])

IMPORT_TEMPLATE_COLUMNS = [
    "well_code",
    "afe_code",
    "cost_group",
    "target_kind",
    "consumable_category",
    "item_code",
    "unplanned_section_code",
    "hole_section_code",
    "charge_category",
    "reconciliation_mode",
    "allocation_method",
    "effective_date",
    "cost_date",
    "input_currency",
    "exchange_rate",
    "usd_exchange_rate",
    "reconciled_amount",
    "invoice_stage",
    "proforma_reference",
    "proforma_amount",
    "invoice_number",
    "invoice_date",
    "remarks",
]


def _has_permission(user: Current, key: str) -> bool:
    return owner(user) or key in granted(user)


@router.get("/reference", response_model=CostReconciliationReference, dependencies=[Depends(require("daily-cost:read"))])
def get_reference(db: Db, user: Current) -> CostReconciliationReference:
    return service.reference(db, user, can_link_invoices=_has_permission(user, "invoice-processing:read"))


@router.get("/workspace", response_model=CostReconciliationWorkspaceOut, dependencies=[Depends(require("daily-cost:read"))])
def get_workspace(
    db: Db,
    user: Current,
    well_id: str = Query(min_length=1, max_length=36),
    afe_id: str | None = Query(default=None, max_length=36),
    scope: str | None = Query(default=None, pattern="^(drilling|completion)$"),
    include_draft: bool = Query(default=True),
    include_mud_notice: bool = Query(default=True),
) -> CostReconciliationWorkspaceOut:
    return service.workspace(
        db,
        user,
        well_id=well_id,
        afe_id=afe_id,
        scope=scope,
        include_draft=include_draft,
        include_mud_notice=include_mud_notice,
    )


@router.get("/item-dates", response_model=CostReconciliationItemDatesOut, dependencies=[Depends(require("daily-cost:read"))])
def get_item_dates(
    db: Db,
    user: Current,
    well_id: str = Query(min_length=1, max_length=36),
    afe_id: str = Query(min_length=1, max_length=36),
    cost_group: str = Query(pattern="^(Services|Consumables)$"),
    target_kind: str = Query(pattern="^(service|consumable_item|consumable_category)$"),
    service_id: str | None = Query(default=None, max_length=36),
    consumable_category: str = Query(default="", max_length=40),
    item_kind: str = Query(default="", max_length=30),
    item_id: str | None = Query(default=None, max_length=36),
    unplanned_section_id: str | None = Query(default=None, max_length=36),
    hole_section_id: str | None = Query(default=None, max_length=36),
    charge_category: str = Query(default="", max_length=40),
    include_draft: bool = Query(default=True),
) -> CostReconciliationItemDatesOut:
    return service.item_dates(
        db,
        user,
        well_id=well_id,
        afe_id=afe_id,
        cost_group=cost_group,
        target_kind=target_kind,
        service_id=service_id,
        consumable_category=consumable_category,
        item_kind=item_kind,
        item_id=item_id,
        unplanned_section_id=unplanned_section_id,
        hole_section_id=hole_section_id,
        charge_category=charge_category,
        include_draft=include_draft,
    )


@router.get(
    "/invoices",
    response_model=list[ReconInvoiceOption],
    dependencies=[Depends(require("daily-cost:read")), Depends(require("invoice-processing:read"))],
)
def get_well_invoices(
    db: Db,
    user: Current,
    well_id: str = Query(min_length=1, max_length=36),
    vendor_id: str | None = Query(default=None, max_length=36),
) -> list[ReconInvoiceOption]:
    return service.list_well_invoices(db, user, well_id, vendor_id=vendor_id)


@router.get("/overview", response_model=CostReconciliationOverviewOut, dependencies=[Depends(require("daily-cost:read"))])
def get_overview(
    db: Db,
    user: Current,
    scope: str | None = Query(default=None, pattern="^(drilling|completion)$"),
    date_from: date | None = Query(default=None, alias="from"),
    date_to: date | None = Query(default=None, alias="to"),
    include_draft: bool = Query(default=True),
) -> CostReconciliationOverviewOut:
    return service.cost_reconciliation_overview(
        db,
        user.organization_id,
        scope=scope,
        date_from=date_from,
        date_to=date_to,
        include_draft=include_draft,
    )


@router.get("/entries", response_model=list[CostReconciliationOut], dependencies=[Depends(require("daily-cost:read"))])
def get_entries(
    db: Db,
    user: Current,
    rig_id: str | None = Query(default=None, max_length=36),
    well_id: str | None = Query(default=None, max_length=36),
    afe_id: str | None = Query(default=None, max_length=36),
    scope: str | None = Query(default=None, pattern="^(drilling|completion)$"),
    cost_group: str | None = Query(default=None, pattern="^(Services|Consumables)$"),
    mode: str | None = Query(default=None, pattern="^(lump_sum|date_wise)$"),
    status_filter: str | None = Query(default=None, alias="status", pattern="^(draft|finalized)$"),
    invoice_stage: str | None = Query(default=None, max_length=30),
    date_from: date | None = Query(default=None, alias="from"),
    date_to: date | None = Query(default=None, alias="to"),
    deleted: bool = Query(default=False),
    include_draft_sheets: bool = Query(default=True),
) -> list[CostReconciliationOut]:
    return service.list_entries(
        db,
        user,
        rig_id=rig_id,
        well_id=well_id,
        afe_id=afe_id,
        scope=scope,
        cost_group=cost_group,
        mode=mode,
        status_filter=status_filter,
        invoice_stage=invoice_stage,
        date_from=date_from,
        date_to=date_to,
        deleted=deleted,
        include_draft_sheets=include_draft_sheets,
    )


@router.get("/entries/deleted", response_model=list[CostReconciliationOut], dependencies=[Depends(require("daily-cost:read"))])
def get_deleted_entries(
    db: Db,
    user: Current,
    well_id: str | None = Query(default=None, max_length=36),
) -> list[CostReconciliationOut]:
    return service.list_entries(db, user, well_id=well_id, deleted=True)


@router.get("/ledger", response_model=list[CostReconciliationLedgerRow], dependencies=[Depends(require("daily-cost:read"))])
def get_date_ledger(
    db: Db,
    user: Current,
    rig_id: str | None = Query(default=None, max_length=36),
    well_id: str | None = Query(default=None, max_length=36),
    afe_id: str | None = Query(default=None, max_length=36),
    scope: str | None = Query(default=None, pattern="^(drilling|completion)$"),
    date_from: date | None = Query(default=None, alias="from"),
    date_to: date | None = Query(default=None, alias="to"),
) -> list[CostReconciliationLedgerRow]:
    return service.list_date_ledger(
        db,
        user,
        rig_id=rig_id,
        well_id=well_id,
        afe_id=afe_id,
        scope=scope,
        date_from=date_from,
        date_to=date_to,
    )


@router.get("/import-template", dependencies=[Depends(require("daily-cost:read"))])
def download_import_template() -> Response:
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(IMPORT_TEMPLATE_COLUMNS)
    writer.writerow([
        "WELL-01", "AFE-001", "Services", "service", "", "RIG-01", "", "", "",
        "lump_sum", "proportional", "2026-11-15", "", "USD", "1.000", "1.000",
        "50155.000", "actual_invoice", "PF-1001", "50000.000", "INV-2026-441", "2026-11-20",
        "Actual vendor invoice replacing proforma day-rate total",
    ])
    writer.writerow([
        "WELL-01", "AFE-001", "Services", "service", "", "CEMENT-01", "", "", "",
        "date_wise", "proportional", "", "2026-11-12", "USD", "1.000", "1.000",
        "10155.000", "actual_invoice", "", "", "INV-2026-449", "2026-11-21",
        "Day 3 actual ticket rate reconciliation",
    ])
    return Response(
        content=buf.getvalue(),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="cost-reconciliation-template.csv"'},
    )


@router.get("/entries/{entry_id}", response_model=CostReconciliationOut, dependencies=[Depends(require("daily-cost:read"))])
def get_entry(entry_id: str, db: Db, user: Current) -> CostReconciliationOut:
    return service.get_entry(db, user, entry_id)


@router.post("/entries/preview", response_model=CostReconciliationPreviewOut, dependencies=[Depends(require("daily-cost:read"))])
def preview_entry(payload: CostReconciliationPreviewIn, db: Db, user: Current) -> CostReconciliationPreviewOut:
    return service.preview_entry(db, user, payload)


@router.post(
    "/entries",
    response_model=CostReconciliationOut,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require("daily-cost:reconcile"))],
)
def create_entry(payload: CostReconciliationCreate, request: Request, db: Db, user: Current) -> CostReconciliationOut:
    return service.create_entry(
        db,
        user,
        payload,
        can_finalize=_has_permission(user, "daily-cost:reconcile-finalize"),
        can_read_invoices=_has_permission(user, "invoice-processing:read"),
        request=request,
    )


@router.put(
    "/entries/{entry_id}",
    response_model=CostReconciliationOut,
    dependencies=[Depends(require("daily-cost:reconcile"))],
)
def update_entry(
    entry_id: str,
    payload: CostReconciliationUpdate,
    request: Request,
    db: Db,
    user: Current,
) -> CostReconciliationOut:
    return service.update_entry(
        db,
        user,
        entry_id,
        payload,
        can_finalize=_has_permission(user, "daily-cost:reconcile-finalize"),
        can_read_invoices=_has_permission(user, "invoice-processing:read"),
        request=request,
    )


@router.post(
    "/entries/{entry_id}/finalize",
    response_model=CostReconciliationOut,
    dependencies=[Depends(require("daily-cost:reconcile-finalize"))],
)
def finalize_entry(
    entry_id: str,
    payload: CostReconciliationFinalizeIn,
    request: Request,
    db: Db,
    user: Current,
) -> CostReconciliationOut:
    return service.finalize_entry(
        db,
        user,
        entry_id,
        remarks=payload.remarks,
        expected_revision=payload.expected_revision,
        request=request,
    )


@router.post(
    "/entries/{entry_id}/reopen",
    response_model=CostReconciliationOut,
    dependencies=[Depends(require("daily-cost:reconcile-finalize"))],
)
def reopen_entry(
    entry_id: str,
    payload: CostReconciliationReopenIn,
    request: Request,
    db: Db,
    user: Current,
) -> CostReconciliationOut:
    return service.reopen_entry(
        db,
        user,
        entry_id,
        remarks=payload.remarks,
        expected_revision=payload.expected_revision,
        request=request,
    )


@router.post(
    "/entries/bulk-finalize",
    response_model=CostReconciliationBulkResult,
    dependencies=[Depends(require("daily-cost:reconcile-finalize"))],
)
def bulk_finalize(payload: CostReconciliationIDs, request: Request, db: Db, user: Current) -> CostReconciliationBulkResult:
    return service.bulk_finalize(db, user, payload.ids, remarks=payload.remarks, request=request)


@router.delete(
    "/entries/{entry_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[Depends(require("daily-cost:reconcile"))],
)
def delete_entry(entry_id: str, request: Request, db: Db, user: Current) -> Response:
    service.soft_delete_entry(db, user, entry_id, request=request)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/entries/bulk-delete",
    response_model=CostReconciliationBulkResult,
    dependencies=[Depends(require("daily-cost:reconcile"))],
)
def bulk_delete(payload: CostReconciliationIDs, request: Request, db: Db, user: Current) -> CostReconciliationBulkResult:
    return service.bulk_soft_delete(db, user, payload.ids, request=request)


@router.post(
    "/entries/{entry_id}/restore",
    response_model=CostReconciliationOut,
    dependencies=[Depends(require("daily-cost:restore"))],
)
def restore_entry(entry_id: str, request: Request, db: Db, user: Current) -> CostReconciliationOut:
    return service.restore_entry(db, user, entry_id, request=request)


@router.post(
    "/entries/bulk-restore",
    response_model=CostReconciliationBulkResult,
    dependencies=[Depends(require("daily-cost:restore"))],
)
def bulk_restore(payload: CostReconciliationIDs, request: Request, db: Db, user: Current) -> CostReconciliationBulkResult:
    return service.bulk_restore(db, user, payload.ids, request=request)


@router.delete(
    "/entries/{entry_id}/permanent",
    status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[Depends(require("daily-cost:permanent-delete"))],
)
def permanent_delete_entry(entry_id: str, request: Request, db: Db, user: Current) -> Response:
    service.permanent_delete_entry(db, user, entry_id, request=request)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/entries/bulk-permanent-delete",
    response_model=CostReconciliationBulkResult,
    dependencies=[Depends(require("daily-cost:permanent-delete"))],
)
def bulk_permanent_delete(
    payload: CostReconciliationIDs, request: Request, db: Db, user: Current
) -> CostReconciliationBulkResult:
    return service.bulk_permanent_delete(db, user, payload.ids, request=request)


@router.post(
    "/import",
    response_model=CostReconciliationImportResponse,
    dependencies=[Depends(require("daily-cost:import")), Depends(require("daily-cost:reconcile"))],
)
def import_reconciliations(
    payload: CostReconciliationImportRequest, request: Request, db: Db, user: Current
) -> CostReconciliationImportResponse:
    return service.import_rows(
        db,
        user,
        payload,
        can_finalize=_has_permission(user, "daily-cost:reconcile-finalize"),
        request=request,
    )


@router.post(
    "/export-audit",
    status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[Depends(require("daily-cost:export"))],
)
def export_audit(payload: CostReconciliationExportAudit, request: Request, db: Db, user: Current) -> Response:
    service.record_export_audit(db, user, payload, request=request)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
