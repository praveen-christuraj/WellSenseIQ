"""One atomic acknowledgement per browser-generated export, even on lost responses."""
import hashlib
import json
from datetime import datetime, timezone
from uuid import UUID, uuid4

from fastapi import HTTPException, Request
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import Session

from app.models import AuditLog, ExportEvent


async def capture_export(request: Request) -> None:
    """Use FastAPI's cached JSON. Endpoint validation and authorization still precede recording."""
    if request.method != "POST":
        return
    path = request.url.path.rstrip("/")
    if path.endswith("/report-builder/export-audit") or not path.endswith(("/export-audit", "/cost-intelligence/exports")):
        return
    try:
        payload = await request.json()
    except ValueError:
        return  # Let the endpoint report missing or invalid input.
    if isinstance(payload, dict):
        request.state.export_payload = payload


def acknowledge(db: Session, request: Request, entry: AuditLog, payload: dict) -> AuditLog:
    # Older clients send no key. Give each of those submissions a distinct server receipt.
    raw = request.headers.get("X-Export-Key")
    try:
        key = UUID(raw) if raw is not None else uuid4()
    except ValueError:
        raise HTTPException(422, "Invalid export key.") from None
    receipt_id = "c1-" + hashlib.sha256(key.bytes).hexdigest()[:32]
    selection = json.dumps([request.url.path, request.url.query, payload, entry.entity_id, entry.action],
                           sort_keys=True, separators=(",", ":"))
    count = payload.get("record_count", payload.get("row_count", 0))
    if type(count) is not int or not 0 <= count <= 2_147_483_647:
        raise HTTPException(422, "Invalid export row count.")
    fields = dict(
        organization_id=entry.organization_id, actor_user_id=entry.actor_user_id,
        entity_type=entry.entity_type, entity_label=entry.entity_label,
        entity_id=hashlib.sha256(selection.encode()).hexdigest()[:36],
        format=str(payload.get("format", "csv"))[:10], row_count=count, stage="client_generated",
    )
    # A single insert elects the writer. The event and its audit row commit together.
    insert = sqlite_insert if db.get_bind().dialect.name == "sqlite" else pg_insert
    result = db.execute(insert(ExportEvent).values(
        id=receipt_id, completed_at=datetime.now(timezone.utc), **fields,
    ).on_conflict_do_nothing(index_elements=["id"]).returning(ExportEvent.id))
    if result.scalar_one_or_none() is None:
        existing = db.get(ExportEvent, receipt_id)
        if existing and all(getattr(existing, k) == v for k, v in fields.items()):
            original = db.get(AuditLog, receipt_id)
            if original:
                return original
        raise HTTPException(409, "Export key does not match this receipt.")
    entry.id = receipt_id
    entry.summary = f"{entry.summary[:460]} [{receipt_id}]"
    db.add(entry)
    return entry
