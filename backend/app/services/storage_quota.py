"""Atomic per-workspace reservation for database-backed attachment storage."""
from __future__ import annotations

from datetime import datetime, timezone

from fastapi import HTTPException
from sqlalchemy import case, func, select, update
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models import WorkspaceStorageUsage


def _existing_usage(db: Session, organization_id: str) -> int:
    """One-time backfill when a workspace first enters the quota ledger."""
    from app.models.invoice_processing import InvoiceAttachment
    from app.models.operations import OpsDocument
    from app.models.vendor_master import OrderDocument

    total = 0
    for model in (InvoiceAttachment, OpsDocument, OrderDocument):
        value = db.scalar(
            select(func.coalesce(func.sum(model.size_bytes), 0)).where(
                model.organization_id == organization_id
            )
        )
        total += int(value or 0)
    return total


def initial_limit(db, organization_id, configured, used):
    """Only a missing ledger qualifies. Never infer intent from an existing limit."""
    if used < configured:
        return configured
    from app.services.operations.documents import upload_limit
    settings = get_settings()
    headroom = settings.workspace_legacy_headroom_mb
    if headroom is None:
        extra = max(upload_limit(db, organization_id), max(25, settings.document_max_size_mb) * 1024**2)
    else:
        extra = max(0, headroom) * 1024**2
    return used + min(extra, settings.max_multipart_body_mb * 1024**2)


def reconcile(db: Session, organization_id: str, *, apply=False):
    """Measure in maintenance mode. Caller owns commit. Existing caps are never raised."""
    query = select(WorkspaceStorageUsage).where(WorkspaceStorageUsage.organization_id == organization_id)
    ledger = db.scalar(query.with_for_update() if apply else query)
    measured = _existing_usage(db, organization_id)
    configured = max(1, get_settings().workspace_storage_limit_mb) * 1024**2
    limit = ledger.limit_bytes if ledger else initial_limit(db, organization_id, configured, measured)
    report = {"measured": measured, "recorded": ledger.used_bytes if ledger else None,
              "limit": limit, "remaining": limit - measured,
              "review_cap": ledger is not None and limit <= measured}
    if apply:
        if ledger is None:
            _ensure_usage_row(db, organization_id)
        elif ledger.used_bytes != measured:
            ledger.used_bytes = measured
    return report


def _ensure_usage_row(db: Session, organization_id: str) -> None:
    if db.get(WorkspaceStorageUsage, organization_id) is not None:
        return
    used = _existing_usage(db, organization_id)
    configured = max(1, int(get_settings().workspace_storage_limit_mb)) * 1024 * 1024
    limit = initial_limit(db, organization_id, configured, used)
    values = {
        "organization_id": organization_id,
        "used_bytes": used,
        "limit_bytes": limit,
        "updated_at": datetime.now(timezone.utc),
    }
    dialect = db.get_bind().dialect.name
    if dialect == "sqlite":
        from sqlalchemy.dialects.sqlite import insert
        stmt = insert(WorkspaceStorageUsage).values(**values).on_conflict_do_nothing(
            index_elements=[WorkspaceStorageUsage.organization_id]
        )
    elif dialect == "postgresql":
        from sqlalchemy.dialects.postgresql import insert
        stmt = insert(WorkspaceStorageUsage).values(**values).on_conflict_do_nothing(
            index_elements=[WorkspaceStorageUsage.organization_id]
        )
    else:
        db.add(WorkspaceStorageUsage(**values))
        db.flush()
        return
    db.execute(stmt)


def reserve_storage(db: Session, organization_id: str, size_bytes: int) -> None:
    """Reserve bytes atomically or reject the upload with HTTP 413.

    The reservation and the attachment insert share the caller's transaction;
    rollback releases a reservation automatically if the insert/commit fails.
    """
    size = int(size_bytes)
    if size <= 0:
        return
    _ensure_usage_row(db, organization_id)
    result = db.execute(
        update(WorkspaceStorageUsage)
        .where(
            WorkspaceStorageUsage.organization_id == organization_id,
            WorkspaceStorageUsage.used_bytes + size <= WorkspaceStorageUsage.limit_bytes,
        )
        .values(
            used_bytes=WorkspaceStorageUsage.used_bytes + size,
            updated_at=datetime.now(timezone.utc),
        )
    )
    if result.rowcount != 1:
        raise HTTPException(413, "Workspace attachment storage quota exceeded. Permanently remove unused files or ask an administrator to raise the quota.")


def release_storage(db: Session, organization_id: str, size_bytes: int) -> None:
    """Release bytes after the backing attachment row is permanently removed."""
    size = max(0, int(size_bytes))
    if size <= 0:
        return
    db.execute(
        update(WorkspaceStorageUsage)
        .where(WorkspaceStorageUsage.organization_id == organization_id)
        .values(
            used_bytes=case(
                (WorkspaceStorageUsage.used_bytes >= size, WorkspaceStorageUsage.used_bytes - size),
                else_=0,
            ),
            updated_at=datetime.now(timezone.utc),
        )
    )


def main() -> None:
    """Offline operator command. Stop attachment writes before applying reconciliation."""
    import argparse

    from app.core.database import SessionLocal
    from app.models import Organization
    from app.services import audit

    parser = argparse.ArgumentParser(description="Check a single workspace attachment ledger.")
    parser.add_argument("workspace_id")
    parser.add_argument("--apply", action="store_true", help="Apply after pausing uploads and deletes.")
    args = parser.parse_args()
    with SessionLocal() as db:
        if db.get(Organization, args.workspace_id) is None:
            parser.error("Unknown workspace.")
        report = reconcile(db, args.workspace_id, apply=args.apply)
        if args.apply and report["measured"] != report["recorded"]:
            audit.record(db, organization_id=args.workspace_id, actor_name="Maintenance",
                         action="update", entity_type="workspace_storage_usage",
                         summary="Reconciled workspace attachment byte usage.")
            db.commit()
        print("Applied" if args.apply else "Dry run", report)


if __name__ == "__main__":
    main()
