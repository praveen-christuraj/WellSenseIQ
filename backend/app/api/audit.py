"""Auditing module: paginated, filterable audit trail (read-only)."""
import csv
import io
from datetime import date
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import StreamingResponse
from sqlalchemy import func, select
from app.api.deps import Current, Db, require
from app.core.spreadsheets import safe_csv_cell
from app.core.time import format_wat, wat_day_bounds_utc
from app.models import AuditLog
from app.schemas.rbac import AuditPage
from app.services import audit

router = APIRouter(tags=["Auditing"])
PAGE_SIZES = (20, 50, 100)
AUDIT_EXPORT_CAP = 250_000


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
    """Export all matching rows, bounded to avoid an unbounded audit-table read."""
    where = _where(user, action, entity_type, actor, date_from, date_to)
    # Select the export's immutable row set before writing the export audit event.
    # A count followed by a second query can include the newly-created export event,
    # omit concurrent inserts, or otherwise make the CSV disagree with its receipt.
    # Fetch one sentinel row so exactly AUDIT_EXPORT_CAP rows remain exportable.
    rows = db.scalars(
        select(AuditLog).where(*where)
        .order_by(AuditLog.created_at.desc(), AuditLog.id.desc())
        .limit(AUDIT_EXPORT_CAP + 1)
    ).all()
    if len(rows) > AUDIT_EXPORT_CAP:
        raise HTTPException(422, f"This audit export exceeds the {AUDIT_EXPORT_CAP:,}-row safety limit. Narrow the filters.")
    count = len(rows)
    audit.record(db, organization_id=user.organization_id, actor=user, action="export", entity_type="audit",
                 entity_label="Audit log", summary=f"Requested filtered audit CSV export ({count:,} rows)", request=request)
    db.commit()
    columns = ("created_at", "actor_name", "actor_email", "action", "entity_type", "entity_label", "summary", "ip_address")
    def stream():
        output = io.StringIO(newline="")
        writer = csv.writer(output, lineterminator="\r\n")
        writer.writerow(columns)
        yield "\ufeff" + output.getvalue()
        output.seek(0); output.truncate(0)
        for row in rows:
            values = [format_wat(row.created_at, "%Y-%m-%d %H:%M:%S") + " WAT", row.actor_name, row.actor_email,
                      row.action, row.entity_type, row.entity_label, row.summary, row.ip_address]
            writer.writerow([safe_csv_cell(value) for value in values])
            yield output.getvalue()
            output.seek(0); output.truncate(0)
    return StreamingResponse(stream(), media_type="text/csv; charset=utf-8",
                             headers={"Content-Disposition": 'attachment; filename="audit-log.csv"'})
