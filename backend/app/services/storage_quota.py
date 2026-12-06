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


def _ensure_usage_row(db: Session, organization_id: str) -> None:
    if db.get(WorkspaceStorageUsage, organization_id) is not None:
        return
    used = _existing_usage(db, organization_id)
    configured = max(1, int(get_settings().workspace_storage_limit_mb)) * 1024 * 1024
    limit = max(configured, used)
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
