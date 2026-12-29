"""Document vault service."""

import hashlib
from collections import OrderedDict
from datetime import UTC, date, datetime
from threading import Lock
from time import monotonic

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session, defer

from app.models import User
from app.models.operations import (
    OpsDailyReport,
    OpsDocument,
    OpsExtractionJob,
    OpsSettings,
)
from app.services.audit import record as audit_record
from app.services.operations.scope import document_types, resolve


def list_documents(
    db: Session,
    organization_id: str,
    well_id: str | None = None,
    scope: str | None = None,
    document_type: str | None = None,
    status: str | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    include_deleted: bool = False,
    limit: int | None = None,
):
    if limit is not None and not 1 <= limit <= 250:
        raise HTTPException(422, "Document result limit must be between 1 and 250")
    q = (
        select(OpsDocument)
        .options(defer(OpsDocument.content))
        .where(OpsDocument.organization_id == organization_id)
    )
    if not include_deleted:
        q = q.where(OpsDocument.is_deleted.is_(False))
    if well_id:
        q = q.where(OpsDocument.well_id == well_id)
    if scope:
        q = q.where(OpsDocument.scope == scope)
    if document_type:
        q = q.where(OpsDocument.document_type == document_type)
    if status:
        q = q.where(OpsDocument.status == status)
    if date_from:
        q = q.where(OpsDocument.document_date >= date_from)
    if date_to:
        q = q.where(OpsDocument.document_date <= date_to)
    q = q.order_by(OpsDocument.created_at.desc())
    if limit is not None:
        q = q.limit(limit)
    return db.scalars(q).all()


def upload_limit(db, org):
    mb = db.scalar(select(OpsSettings.document_max_mb).where(OpsSettings.organization_id == org))
    return (mb or 25) * 1024**2


def upload_document(
    db: Session,
    organization_id: str,
    file_bytes: bytes,
    file_name: str,
    content_type: str,
    well_id: str | None,
    rig_id: str | None,
    scope: str,
    document_type: str,
    document_date: date | None,
    report_no_text: str,
    notes: str,
    user: User,
    request=None,
) -> tuple[OpsDocument, bool, str | None]:
    limit = upload_limit(db, organization_id)
    if len(file_bytes) > limit:
        raise HTTPException(413, f"File too large. Max {limit // (1024 * 1024)} MB.")
    if len(file_bytes) == 0:
        raise HTTPException(422, "Empty file.")

    if len(file_name) > 255 or any(ord(c) < 32 for c in file_name):
        raise HTTPException(422, "Choose a filename of 255 characters or less without control characters.")
    from app.core.file_safety import detected_mime
    content_type = detected_mime(file_name, file_bytes)[:100]
    lower_name = file_name.lower()

    well, rig = resolve(db, organization_id, well_id, scope, rig_id)
    if document_type not in document_types(db, organization_id):
        raise HTTPException(422, "Select a document type configured in Operations settings.")
    checksum = hashlib.sha256(file_bytes).hexdigest()
    existing = db.scalar(
        select(OpsDocument).where(
            OpsDocument.organization_id == organization_id,
            OpsDocument.well_id == well.id,
            OpsDocument.scope == scope,
            OpsDocument.document_type == document_type,
            OpsDocument.checksum_sha256 == checksum,
            OpsDocument.is_deleted.is_(False),
        )
    )
    if existing:
        return existing, True, existing.id

    from app.services.storage_quota import reserve_storage
    reserve_storage(db, organization_id, len(file_bytes))
    doc = OpsDocument(
        organization_id=organization_id,
        well_id=well.id if well else None,
        rig_id=rig.id if rig else None,
        scope=scope or "drilling",
        document_type=document_type,
        file_name=file_name,
        content_type=content_type or "application/octet-stream",
        size_bytes=len(file_bytes),
        checksum_sha256=checksum,
        content=file_bytes,
        document_date=document_date,
        report_no_text=report_no_text or "",
        status="uploaded",
        notes=notes or "",
        well_code_snapshot=well.well_code if well else "",
        well_name_snapshot=well.well_name if well else "",
        rig_code_snapshot=rig.rig_code if rig else "",
        rig_name_snapshot=rig.rig_name if rig else "",
        uploaded_by=str(user.id),
        uploaded_by_name=user.full_name or user.email,
    )
    db.add(doc)
    db.flush()
    audit_record(
        db,
        organization_id=organization_id,
        actor=user,
        action="create",
        entity_type="ops_document",
        entity_id=doc.id,
        entity_label=file_name,
        summary=f"Uploaded document {file_name}",
        request=request,
    )
    db.commit()
    db.refresh(doc)
    return doc, False, None


def get_document(db: Session, organization_id: str, doc_id: str) -> OpsDocument:
    row = db.scalar(
        select(OpsDocument).where(
            OpsDocument.id == doc_id,
            OpsDocument.organization_id == organization_id,
            OpsDocument.is_deleted.is_(False),
        )
    )
    if not row:
        raise HTTPException(404, "Document not found")
    return row


def delete_documents(db: Session, organization_id: str, ids: list[str], user: User, request=None):
    rows = db.scalars(
        select(OpsDocument).where(OpsDocument.organization_id == organization_id, OpsDocument.id.in_(ids))
    ).all()
    if len(rows) != len(set(ids)):
        raise HTTPException(404, "One or more documents not found")
    now = datetime.now(UTC)
    affected = 0
    for r in rows:
        if not r.is_deleted:
            r.is_deleted = True
            r.deleted_at = now
            affected += 1
    audit_record(
        db,
        organization_id=organization_id,
        actor=user,
        action="delete",
        entity_type="ops_document",
        entity_id=None,
        entity_label=f"{affected} document(s)",
        summary=f"Deleted {affected} document(s)",
        request=request,
    )
    db.commit()
    _discard_pages(organization_id, set(ids))
    return {"affected_count": affected}


def restore_documents(db: Session, organization_id: str, ids: list[str], user: User, request=None):
    rows = db.scalars(
        select(OpsDocument).where(OpsDocument.organization_id == organization_id, OpsDocument.id.in_(ids))
    ).all()
    if len(rows) != len(set(ids)):
        raise HTTPException(404, "One or more documents not found")
    affected = 0
    for r in rows:
        if r.is_deleted:
            r.is_deleted = False
            r.deleted_at = None
            affected += 1
    audit_record(
        db,
        organization_id=organization_id,
        actor=user,
        action="restore",
        entity_type="ops_document",
        entity_id=None,
        entity_label=f"{affected} document(s)",
        summary=f"Restored {affected} document(s)",
        request=request,
    )
    db.commit()
    return {"affected_count": affected}


def purge_documents(db: Session, organization_id: str, ids: list[str], user: User, request=None):
    rows = db.scalars(
        select(OpsDocument).where(OpsDocument.organization_id == organization_id, OpsDocument.id.in_(ids)).order_by(OpsDocument.id).with_for_update()
    ).all()
    if len(rows) != len(set(ids)):
        raise HTTPException(404, "One or more documents not found")
    affected = 0
    for r in rows:
        if not r.is_deleted:
            raise HTTPException(409, "Only deleted documents can be permanently removed")
        if r.legal_hold:
            raise HTTPException(409, "Document is on legal hold")
        if db.scalar(
            select(OpsDailyReport.id)
            .where(
                OpsDailyReport.organization_id == organization_id,
                (OpsDailyReport.source_document_id == r.id)
                | OpsDailyReport.id.in_(
                    select(OpsExtractionJob.report_id).where(OpsExtractionJob.document_id == r.id)
                ),
            )
            .limit(1)
        ):
            raise HTTPException(
                409, "A report still references this original. Restore it rather than removing its evidence."
            )
        db.delete(r)
        affected += 1
    from app.services.storage_quota import release_storage
    release_storage(db, organization_id, sum(row.size_bytes for row in rows))
    audit_record(
        db,
        organization_id=organization_id,
        actor=user,
        action="permanent-delete",
        entity_type="ops_document",
        entity_id=None,
        entity_label=f"{affected} document(s)",
        summary=f"Purged {affected} document(s)",
        request=request,
    )
    db.commit()
    _discard_pages(organization_id, set(ids))
    return {"affected_count": affected}


def download_document(db: Session, organization_id: str, doc_id: str):
    doc = get_document(db, organization_id, doc_id)
    if not doc.content:
        raise HTTPException(404, "Document has no stored content")
    return doc


#: Rendered pages are capped exactly like uploads: 25 MB, never more.
PAGE_IMAGE_LIMIT_BYTES = 25 * 1024 * 1024


# No shared temporary files. Cache only small previews in this worker.
# Every lookup still requires a live document in the caller's workspace.
_PAGE_CACHE_BYTES = 16 * 1024 * 1024
_PAGE_CACHE_ENTRIES = 64
_PAGE_TTL = 300
_PageKey = tuple[str, str, bytes, int]
_pages: OrderedDict[_PageKey, tuple[float, bytes]] = OrderedDict()
_page_lock = Lock()


def _discard_pages(org: str, ids: set[str]) -> None:
    with _page_lock:
        for key in list(_pages):
            if key[0] == org and key[1] in ids:
                del _pages[key]


def _cached_page(key: _PageKey) -> bytes | None:
    with _page_lock:
        now = monotonic()
        while _pages and next(iter(_pages.values()))[0] <= now:
            _pages.popitem(last=False)
        entry = _pages.get(key)
        return entry[1] if entry else None


def _remember_page(key: _PageKey, png: bytes) -> None:
    if len(png) > _PAGE_CACHE_BYTES:
        return
    with _page_lock:
        _pages.pop(key, None)
        used = sum(len(data) for _, data in _pages.values())
        while len(_pages) >= _PAGE_CACHE_ENTRIES or used + len(png) > _PAGE_CACHE_BYTES:
            _, (_, oldest) = _pages.popitem(last=False)
            used -= len(oldest)
        _pages[key] = (monotonic() + _PAGE_TTL, png)


def page_image(
    db: Session, organization_id: str, doc_id: str, page_no: int
) -> tuple[bytes, str, int | None]:
    """Render one page of a filed document to a PNG (B4, figure 16).

    The source pane of the extraction review shows the page the lines were read
    from, with the flagged region shaded on the client. Small rendered pages can
    be reused for five minutes within this worker. If this server cannot
    rasterize (no imaging library, or the format is not renderable), it answers
    501 and the pane falls back to the stored text evidence — it never invents a
    picture and never blocks the review.
    """
    if page_no < 1:
        raise HTTPException(422, "Page numbers start at 1.")
    doc = get_document(db, organization_id, doc_id)
    content = doc.content
    if not content:
        raise HTTPException(404, "Document has no stored content")
    content_type = (doc.content_type or "").lower()
    name = (doc.file_name or "").lower()

    # An image document is its own page — no rasterizer needed.
    if content_type.startswith("image/"):
        if page_no != 1:
            raise HTTPException(
                404,
                "An image document has exactly one page.",
                headers={"X-Document-Page-Count": "1"},
            )
        return bytes(content), content_type, 1

    is_pdf = "pdf" in content_type or name.endswith(".pdf")
    if not is_pdf:
        raise HTTPException(
            501,
            "Page images are not rendered for this document type on this server. "
            "The lines below were read from the page; the pane shows the stored evidence instead.",
        )

    # pypdf is a required extraction dependency, so page count remains available
    # even where the optional rasterizer is not installed. This lets the source
    # pane keep its pager honest without making rendering itself mandatory.
    from app.core.pdf_safety import parse_pdf_bounded
    try:
        page_texts, _ = parse_pdf_bounded(bytes(content))
        page_count = len(page_texts)
    except ValueError as error:
        raise HTTPException(422, str(error)) from error

    if page_count is not None and page_no > page_count:
        raise HTTPException(
            404,
            f"This document has {page_count} page(s).",
            headers={"X-Document-Page-Count": str(page_count)},
        )

    from importlib.util import find_spec
    if find_spec("fitz") is None:
        raise HTTPException(501, "Page images are not available on this server.",
                            headers={"X-Document-Page-Count": str(page_count)})

    key = (organization_id, doc_id, hashlib.sha256(content).digest(), page_no)
    cached = _cached_page(key)
    if cached is not None:
        return cached, "image/png", page_count

    from app.core.pdf_safety import render_pdf_page
    try:
        png = render_pdf_page(bytes(content), page_no, PAGE_IMAGE_LIMIT_BYTES)
    except ImportError as error:
        raise HTTPException(501, "Page images are not available on this server.") from error
    except ValueError as error:
        raise HTTPException(422, str(error)) from error

    if len(png) > PAGE_IMAGE_LIMIT_BYTES:
        raise HTTPException(413, "The rendered page exceeds the 25 MB limit for page images.")

    _remember_page(key, png)
    return png, "image/png", page_count
