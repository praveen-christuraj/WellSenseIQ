"""Backdated Records: named datasets with an upload pipeline, a server-paged
grid and manual editing (§5).

Two design points worth remembering:

* **Reads go through POST** for the grid (`/rows/query`) — a page carries
  filters, sorts and search that do not fit a query string. Exports are the
  exception: `downloadFile()` in the frontend only speaks GET, so the export
  takes the same body url-encoded as ``?q=``.
* **Uploads are sent twice** — preview then commit — so validation always runs
  against the exact bytes that get committed, and no temp file survives the
  request.
"""

from __future__ import annotations

import json
from typing import Literal

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, Response, UploadFile
from pydantic import ValidationError

from app.core.config import get_settings
from app.api.deps import Current, Db, require
from app.schemas.custom_data import (
    CommitIn,
    CommitOut,
    DatasetCreate,
    DatasetOut,
    DatasetSummaryOut,
    DatasetUpdate,
    DeletedDatasetOut,
    EntitiesOut,
    ImportListOut,
    MatchRunIn,
    OverviewOut,
    PreviewOut,
    ReportingDictionaryOut,
    ReportingExtractOut,
    RowHistoryOut,
    GrantOut,
    GrantsOut,
    GrantsPut,
    PasteIn,
    PublicationIn,
    RowIn,
    RowOut,
    RowsPageOut,
    RowsQuery,
    SchemaPut,
    SetTargetIn,
    StarterTemplateOut,
)
from app.services import custom_data as svc
from app.services import custom_data_import as import_svc

router = APIRouter(prefix="/custom-data", tags=["Backdated Records"])

Read = Depends(require("custom-data:read"))
Create = Depends(require("custom-data:create"))
Update = Depends(require("custom-data:update"))
Delete = Depends(require("custom-data:delete"))
Restore = Depends(require("custom-data:restore"))
Import = Depends(require("custom-data:import"))
Export = Depends(require("custom-data:export"))
Purge = Depends(require("custom-data:permanent-delete"))


# --------------------------------------------------------------------------#
# Dataset library
# --------------------------------------------------------------------------#
@router.get("/starter-templates", response_model=list[StarterTemplateOut], dependencies=[Read])
def starter_templates() -> list[StarterTemplateOut]:
    """The three starter templates: well summary, NPT & UPA history, rig availability."""
    return svc.starter_templates()


@router.get("/overview", response_model=OverviewOut, dependencies=[Read])
def overview(db: Db, user: Current) -> OverviewOut:
    return svc.overview(db, user)


@router.get("/datasets", response_model=list[DatasetSummaryOut], dependencies=[Read])
def list_datasets(
    db: Db,
    user: Current,
    search: str = "",
    status: Literal["", "draft", "active", "archived"] = "",
) -> list[DatasetSummaryOut]:
    return svc.list_datasets(db, user, search=search, status=status)


@router.get("/datasets/deleted", response_model=list[DeletedDatasetOut], dependencies=[Read])
def deleted_datasets(db: Db, user: Current) -> list[DeletedDatasetOut]:
    """Soft-deleted datasets — the recycle bin (§3.5)."""
    return svc.deleted_datasets(db, user)


@router.post("/datasets", response_model=DatasetOut, status_code=201, dependencies=[Create])
def create_dataset(data: DatasetCreate, request: Request, db: Db, user: Current) -> DatasetOut:
    return svc.create_dataset(db, user, data, request)


@router.get("/datasets/{dataset_id}", response_model=DatasetOut, dependencies=[Read])
def get_dataset(dataset_id: str, db: Db, user: Current) -> DatasetOut:
    return svc.dataset_out(db, user, dataset_id)


@router.put("/datasets/{dataset_id}", response_model=DatasetOut, dependencies=[Update])
def update_dataset(dataset_id: str, data: DatasetUpdate, request: Request, db: Db, user: Current) -> DatasetOut:
    return svc.update_dataset(db, user, dataset_id, data, request)


@router.post("/datasets/{dataset_id}/restore", response_model=DatasetOut, dependencies=[Restore])
def restore_dataset(dataset_id: str, request: Request, db: Db, user: Current) -> DatasetOut:
    return svc.restore_dataset(db, user, dataset_id, request)


@router.delete("/datasets/{dataset_id}", status_code=204, dependencies=[Delete])
def delete_dataset(dataset_id: str, request: Request, db: Db, user: Current) -> Response:
    svc.delete_dataset(db, user, dataset_id, request)
    return Response(status_code=204)


@router.delete("/datasets/{dataset_id}/permanent", status_code=204, dependencies=[Purge])
def purge_dataset(dataset_id: str, request: Request, db: Db, user: Current) -> Response:
    svc.purge_dataset(db, user, dataset_id, request)
    return Response(status_code=204)


@router.get("/datasets/{dataset_id}/grants", response_model=GrantsOut, dependencies=[Update])
def get_grants(dataset_id: str, db: Db, user: Current) -> GrantsOut:
    """Who a restricted dataset is shared with (write access required)."""
    return svc.list_grants(db, user, dataset_id)


@router.put("/datasets/{dataset_id}/grants", response_model=GrantsOut, dependencies=[Update])
def put_grants(dataset_id: str, data: GrantsPut, request: Request, db: Db, user: Current) -> GrantsOut:
    """Replace the sharing list. The service additionally requires the
    ``custom-data:schema`` right (owners always hold it)."""
    return svc.replace_grants(db, user, dataset_id, data.grants, request)


@router.put("/datasets/{dataset_id}/schema", response_model=DatasetOut, dependencies=[Update])
def put_schema(dataset_id: str, data: SchemaPut, request: Request, db: Db, user: Current) -> DatasetOut:
    """The designer's save: columns, types, keys, link targets (§4.1)."""
    return svc.put_schema(db, user, dataset_id, data, request)


# --------------------------------------------------------------------------#
# The grid
# --------------------------------------------------------------------------#
@router.post("/datasets/{dataset_id}/rows/query", response_model=RowsPageOut, dependencies=[Read])
def query_rows(dataset_id: str, data: RowsQuery, db: Db, user: Current) -> RowsPageOut:
    return svc.query_rows(db, user, dataset_id, data)


@router.get("/datasets/{dataset_id}/rows/{row_id}", response_model=RowOut, dependencies=[Read])
def get_row(dataset_id: str, row_id: str, db: Db, user: Current) -> RowOut:
    return svc.get_row(db, user, dataset_id, row_id)


@router.post("/datasets/{dataset_id}/rows", response_model=RowOut, status_code=201, dependencies=[Create])
def create_row(dataset_id: str, data: RowIn, request: Request, db: Db, user: Current) -> RowOut:
    return svc.create_row(db, user, dataset_id, data, request)


@router.put("/datasets/{dataset_id}/rows/{row_id}", response_model=RowOut, dependencies=[Update])
def update_row(dataset_id: str, row_id: str, data: RowIn, request: Request, db: Db, user: Current) -> RowOut:
    return svc.update_row(db, user, dataset_id, row_id, data, request)


@router.delete("/datasets/{dataset_id}/rows/{row_id}", status_code=204, dependencies=[Delete])
def delete_row(dataset_id: str, row_id: str, request: Request, db: Db, user: Current, expected_revision: int) -> Response:
    svc.delete_row(db, user, dataset_id, row_id, expected_revision, request)
    return Response(status_code=204)


@router.post("/datasets/{dataset_id}/rows/{row_id}/restore", response_model=RowOut, dependencies=[Restore])
def restore_row(dataset_id: str, row_id: str, request: Request, db: Db, user: Current, expected_revision: int) -> RowOut:
    return svc.restore_row(db, user, dataset_id, row_id, expected_revision, request)


# --------------------------------------------------------------------------#
# Entity matching (§6)
# --------------------------------------------------------------------------#
@router.get("/datasets/{dataset_id}/entities", response_model=EntitiesOut, dependencies=[Read])
def entities(dataset_id: str, column: str, db: Db, user: Current) -> EntitiesOut:
    return svc.entities(db, user, dataset_id, column)


@router.put("/datasets/{dataset_id}/rows/{row_id}/target", response_model=EntitiesOut, dependencies=[Update])
def set_target(dataset_id: str, row_id: str, data: SetTargetIn, request: Request, db: Db, user: Current) -> EntitiesOut:
    """Attach one value of a link column to an existing well/rig/block, or clear it.

    ``row_id`` is accepted for provenance (the rail is where this happens) but
    the link is column-wide: every row carrying the value follows.
    """
    return svc.set_target(db, user, dataset_id, data, request)


@router.post("/datasets/{dataset_id}/match", dependencies=[Update])
def run_match(dataset_id: str, data: MatchRunIn, request: Request, db: Db, user: Current) -> dict:
    """Re-run automatic matching for one column (an empty key = every link column)."""
    return svc.refresh_links(db, user, dataset_id, column_key=data.column.strip())


# --------------------------------------------------------------------------#
# Imports (§5.3)
# --------------------------------------------------------------------------#
def _read_upload(file: UploadFile) -> bytes:
    limit = get_settings().max_multipart_body_mb * 1024**2
    content = file.file.read(limit + 1)
    if len(content) > limit:
        raise HTTPException(413, "Dataset exceeds the configured upload limit.")
    return content


@router.post(
    "/datasets/{dataset_id}/imports/preview",
    response_model=PreviewOut,
    dependencies=[Import],
)
def preview_import(
    dataset_id: str,
    db: Db,
    user: Current,
    file: UploadFile = File(...),
    date_order: str = Form(default=""),
    mapping: str = Form(default=""),
) -> PreviewOut:
    content = _read_upload(file)
    try:
        parsed = json.loads(mapping) if mapping.strip() else None
    except json.JSONDecodeError as error:
        raise HTTPException(422, "Invalid header mapping.") from error
    if mapping.strip() and (not isinstance(parsed, dict) or any(not isinstance(v, str) for v in parsed.values())):
        raise HTTPException(422, "Expected a mapping of headers to column keys.")
    return import_svc.preview(db, user, dataset_id, file.filename or "", content, date_order, parsed)


@router.post(
    "/datasets/{dataset_id}/imports/commit",
    response_model=CommitOut,
    dependencies=[Import],
)
def commit_import(
    dataset_id: str,
    db: Db,
    user: Current,
    request: Request,
    file: UploadFile = File(...),
    mapping: str = Form(default="{}"),
    mode: str = Form(default="append"),
    error_policy: str = Form(default="block"),
    date_order: str = Form(default="dmy"),
    idempotency_key: str = Form(default=""),
    expected_schema_version: int | None = Form(default=None),
    confirm_replace: bool = Form(default=False),
    expected_deletions: int | None = Form(default=None),
) -> CommitOut:
    content = _read_upload(file)
    try:
        payload = CommitIn(
            mapping=json.loads(mapping or "{}"),
            mode=mode,
            error_policy=error_policy,
            date_order=date_order,
            idempotency_key=idempotency_key,
            expected_schema_version=expected_schema_version,
            confirm_replace=confirm_replace,
            expected_deletions=expected_deletions,
        )
    except (json.JSONDecodeError, ValidationError) as error:
        raise HTTPException(status_code=409, detail=f"Import options are not valid: {error}") from error
    return import_svc.commit(db, user, dataset_id, file.filename or "", content, payload, request)


@router.get("/datasets/{dataset_id}/imports", response_model=ImportListOut, dependencies=[Read])
def list_imports(dataset_id: str, db: Db, user: Current) -> ImportListOut:
    return import_svc.list_imports(db, user, dataset_id)


@router.post("/datasets/{dataset_id}/imports/{batch_id}/restore", dependencies=[Import, Restore])
def restore_replacement(dataset_id: str, batch_id: str, db: Db, user: Current, request: Request):
    return import_svc.restore_replacement(db, user, dataset_id, batch_id, request)


@router.get("/datasets/{dataset_id}/imports/{batch_id}/errors.csv", dependencies=[Export])
def export_import_errors(dataset_id: str, batch_id: str, db: Db, user: Current):
    """The rows one batch skipped, as a CSV — the fix list for the next upload."""
    return import_svc.export_errors_csv(db, user, dataset_id, batch_id)


# --------------------------------------------------------------------------#
# Exports (§5.4)
# --------------------------------------------------------------------------#
@router.get(
    "/datasets/{dataset_id}/rows/{row_id}/history",
    response_model=RowHistoryOut,
    dependencies=[Read],
)
def row_history(dataset_id: str, row_id: str, db: Db, user: Current) -> RowHistoryOut:
    """Provenance + audited changes for one row (grid history drawer)."""
    return svc.row_history(db, user, dataset_id, row_id)


@router.get(
    "/datasets/{dataset_id}/reporting/dictionary",
    response_model=ReportingDictionaryOut,
    dependencies=[Export],
)
def reporting_dictionary(dataset_id: str, db: Db, user: Current) -> ReportingDictionaryOut:
    """The flat-projection data dictionary for BI tools (Package E §5.4)."""
    return svc.reporting_dictionary(db, user, dataset_id)


@router.get(
    "/datasets/{dataset_id}/reporting/extract",
    response_model=ReportingExtractOut,
    dependencies=[Export],
)
def reporting_extract(
    dataset_id: str,
    db: Db,
    user: Current,
    since: str = "",
    through: str = "",
    cursor: str = "",
    limit: int = 1000,
    include_deleted: bool = False,
) -> ReportingExtractOut:
    """Bounded, incremental-safe flat extract. Page with (next_since,
    next_cursor) until has_more is false; include_deleted=true yields
    tombstones for delete-aware refreshes. No live connection exists."""
    return svc.reporting_extract(
        db, user, dataset_id, since=since, through=through, cursor=cursor,
        limit=limit, include_deleted=include_deleted,
    )


@router.get("/datasets/{dataset_id}/export/{fmt}", dependencies=[Export])
def export_rows(
    dataset_id: str,
    fmt: Literal["csv", "xlsx"],
    db: Db,
    user: Current,
    request: Request,
    q: str = "",
) -> Response:
    """The grid as CSV or XLSX. ``q`` is the url-encoded RowsQuery JSON."""
    try:
        query = RowsQuery(**(json.loads(q) if q else {}))
    except (json.JSONDecodeError, ValidationError) as error:
        raise HTTPException(status_code=409, detail=f"Export options are not valid: {error}") from error
    return svc.export_rows(db, user, dataset_id, query, fmt, request)


@router.post("/datasets/{dataset_id}/rows/paste", response_model=CommitOut, dependencies=[Create])
def paste_rows(dataset_id: str, data: PasteIn, request: Request, db: Db, user: Current):
    return import_svc.paste_rows(db, user, dataset_id, data, request)


@router.put("/datasets/{dataset_id}/reporting/publication", response_model=DatasetOut,
            dependencies=[Depends(require("custom-data:publish-reporting")), Export])
def publication(dataset_id: str, data: PublicationIn, request: Request, db: Db, user: Current):
    return svc.set_publication(db, user, dataset_id, data, request)


@router.post("/datasets/{dataset_id}/export/print", response_model=list[RowOut], dependencies=[Export])
def printable_rows(dataset_id: str, query: RowsQuery, db: Db, user: Current, request: Request):
    return svc.printable_rows(db, user, dataset_id, query, request)
