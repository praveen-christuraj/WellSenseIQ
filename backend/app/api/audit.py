"""Auditing module: paginated, filterable audit trail (read-only)."""
import codecs
import csv
from contextlib import closing
from datetime import date
from functools import partial
from tempfile import SpooledTemporaryFile
from typing import IO

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import StreamingResponse
from sqlalchemy import func, select
from starlette.types import Receive, Scope, Send

from app.api.deps import Current, Db, require
from app.core.spreadsheets import safe_csv_cell
from app.core.time import format_wat, wat_day_bounds_utc
from app.models import AuditLog
from app.schemas.rbac import AuditPage
from app.services import audit

router = APIRouter(tags=["Auditing"])
PAGE_SIZES = (20, 50, 100)
AUDIT_EXPORT_CAP = 250_000
AUDIT_EXPORT_FETCH_ROWS = 1_000
AUDIT_EXPORT_SPOOL_BYTES = 1024 * 1024
AUDIT_EXPORT_CHUNK_BYTES = 64 * 1024
AUDIT_EXPORT_COLUMNS = (
    AuditLog.created_at, AuditLog.actor_name, AuditLog.actor_email, AuditLog.action,
    AuditLog.entity_type, AuditLog.entity_label, AuditLog.summary, AuditLog.ip_address,
)


class _AuditCsvResponse(StreamingResponse):
    def __init__(self, spool: IO[bytes]):
        self._spool = spool
        super().__init__(
            iter(partial(spool.read, AUDIT_EXPORT_CHUNK_BYTES), b""),
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": 'attachment; filename="audit-log.csv"'},
        )

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        # A disconnect can stop ASGI sending even before the body iterator runs.
        try:
            await super().__call__(scope, receive, send)
        finally:
            self._spool.close()


def _where(user: Current, action: str | None, entity_type: str | None, actor: str | None,
           date_from: date | None, date_to: date | None):
    where = [AuditLog.organization_id == user.organization_id]
    if action:
        where.append(AuditLog.action == action)
    if entity_type:
        where.append(AuditLog.entity_type == entity_type)
    if actor and actor.strip():
        pattern = f"%{actor.strip().lower()}%"
        where.append(func.lower(AuditLog.actor_email).like(pattern) | func.lower(AuditLog.actor_name).like(pattern))
    start, end = wat_day_bounds_utc(date_from, date_to)
    if start:
        where.append(AuditLog.created_at >= start)
    if end:
        where.append(AuditLog.created_at < end)
    return where


@router.get("/audit", response_model=AuditPage, dependencies=[Depends(require("audit:read"))])
def list_audit(
    db: Db, user: Current, action: str | None = None, entity_type: str | None = None,
    actor: str | None = None, date_from: date | None = None, date_to: date | None = None,
    page: int = Query(1, ge=1), page_size: int = Query(20, ge=1),
):
    """Audit entries for the caller's organization, with server-side filters and paging."""
    if page_size not in PAGE_SIZES:
        page_size = 20
    where = _where(user, action, entity_type, actor, date_from, date_to)
    total = db.scalar(select(func.count(AuditLog.id)).where(*where)) or 0
    items = db.scalars(select(AuditLog).where(*where).order_by(AuditLog.created_at.desc(), AuditLog.id.desc())
                       .offset((page - 1) * page_size).limit(page_size)).all()
    return {"items": items, "total": total, "page": page, "page_size": page_size}


@router.get("/audit/export.csv", dependencies=[Depends(require("audit:read"))])
def export_audit_csv(
    db: Db, user: Current, request: Request, action: str | None = None,
    entity_type: str | None = None, actor: str | None = None,
    date_from: date | None = None, date_to: date | None = None,
):
    """Export one bounded snapshot of the matching audit rows."""
    where = _where(user, action, entity_type, actor, date_from, date_to)
    statement = (
        select(*AUDIT_EXPORT_COLUMNS).where(*where)
        .order_by(AuditLog.created_at.desc(), AuditLog.id.desc())
        .limit(AUDIT_EXPORT_CAP + 1)
        .execution_options(yield_per=AUDIT_EXPORT_FETCH_ROWS)
    )
    spool = SpooledTemporaryFile(max_size=AUDIT_EXPORT_SPOOL_BYTES, mode="w+b")
    try:
        spool.write(codecs.BOM_UTF8)
        writer = csv.writer(codecs.getwriter("utf-8")(spool), lineterminator="\r\n")
        writer.writerow([column.key for column in AUDIT_EXPORT_COLUMNS])
        count = 0
        # One statement determines both the CSV membership and the receipt count.
        # Consume it before the receipt or any response bytes, including the cap sentinel.
        with closing(db.execute(statement)) as rows:
            for count, row in enumerate(rows, start=1):
                if count > AUDIT_EXPORT_CAP:
                    raise HTTPException(
                        422, f"This audit export exceeds the {AUDIT_EXPORT_CAP:,}-row safety limit. Narrow the filters."
                    )
                created_at, *values = row
                writer.writerow([
                    format_wat(created_at, "%Y-%m-%d %H:%M:%S") + " WAT",
                    *(safe_csv_cell(value) for value in values),
                ])

        spool.seek(0)
        response = _AuditCsvResponse(spool)
        audit.record(db, organization_id=user.organization_id, actor=user, action="export", entity_type="audit",
                     entity_label="Audit log", summary=f"Requested filtered audit CSV export ({count:,} rows)", request=request)
        db.commit()
        return response
    except BaseException:
        spool.close()
        raise
