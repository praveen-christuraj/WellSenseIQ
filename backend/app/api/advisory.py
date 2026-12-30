"""Durable advice and page guidance.

The guide can already explain a workflow from memory. These endpoints let it
record an explanation of something the application has *computed* — an entry
check, a workspace figure — keep it dismissible and auditable, and show
orientation on the page the reader is currently on.

Every route is tenant-scoped twice: once by the ``assistant:read`` dependency,
and again inside each query by ``organization_id``. The dependency proves the
caller may use the guide; it says nothing about which workspace's rows they
may see, so the service re-filters on every read and write.

Nothing here mutates a business record. ``/advice/refresh`` reads findings and
writes advice rows; it never touches a daily sheet, an AFE or a rate.
"""

from __future__ import annotations

import logging

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy import select

from app.api.deps import Current, Db, require
from app.models import AdviceEvidence, AdviceRecord
from app.schemas.advisory import (
    AdviceEvidenceOut,
    AdviceExplainOut,
    AdviceOut,
    AdvicePage,
    AdviceRefreshIn,
    AdviceRefreshOut,
    PageGuidanceOut,
)
from app.services import advisory as advisory_service
from app.services.advisory import page_guidance as guidance

router = APIRouter(prefix="/assistant", tags=["In-application guide"])


def _out(db: Db, organization_id: str, row: AdviceRecord) -> AdviceOut:
    evidence = list(db.scalars(select(AdviceEvidence).where(
        AdviceEvidence.advice_id == row.id,
        AdviceEvidence.organization_id == organization_id,
    ).order_by(AdviceEvidence.ordinal)).all())
    return AdviceOut(
        id=row.id,
        subject_type=row.subject_type,
        subject_id=row.subject_id,
        subject_label=row.subject_label,
        advice_type=row.advice_type,
        severity=row.severity,
        rule_code=row.rule_code,
        fingerprint=row.fingerprint,
        summary=row.summary,
        detail=row.detail,
        model_text=row.model_text,
        has_model_text=bool(row.model_text),
        evidence=[AdviceEvidenceOut(
            kind=item.ref_kind,
            value=item.ref_value,
            label=item.label,
            route=item.route,
        ) for item in evidence],
        action_path=row.action_path,
        audience_permission=row.audience_permission,
        model_name=row.model_name,
        prompt_version=row.prompt_version,
        created_at=row.created_at,
        dismissed_at=row.dismissed_at,
        dismissed=row.dismissed_at is not None,
    )


@router.get("/advice", response_model=AdvicePage, dependencies=[Depends(require("assistant:read"))])
def list_advice(
    db: Db,
    user: Current,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    subject_type: str = Query(default="", max_length=50),
    severity: str = Query(default="", max_length=20),
    include_dismissed: bool = Query(default=False),
):
    """Recent advice for this workspace, newest first.

    Dismissed advice is hidden by default because dismissal is a reader's
    decision; ``include_dismissed`` exists for administrators reviewing what
    was shown, never for ordinary page rendering.
    """
    items, total = advisory_service.list_advice(
        db,
        user.organization_id,
        user,
        undismissed_only=not include_dismissed,
        subject_type=subject_type or None,
        severity=severity or None,
        limit=page_size,
        offset=(page - 1) * page_size,
    )
    return AdvicePage(
        items=[_out(db, user.organization_id, row) for row in items],
        total=total,
        page=page,
        page_size=page_size,
    )


@router.post("/advice/refresh", response_model=AdviceRefreshOut, dependencies=[Depends(require("assistant:read")), Depends(require("daily-cost:read"))])
def refresh(
    db: Db,
    user: Current,
    request: Request,
    payload: AdviceRefreshIn | None = None,
):
    """Recompute advice from existing deterministic findings.

    This is the whole write path: it reads entry-check results and stores them.
    It never edits a sheet, a rate or a plan. Notifications are opt-out
    (``notify`` defaults to true) but bounded and deduplicated per advice
    record, so a repeated refresh cannot spam the bell.
    """
    payload = payload or AdviceRefreshIn()
    recorded: list = []
    notifications = 0
    seen = 0
    if payload.entry_ids:
        for entry_id in payload.entry_ids:
            try:
                result, batch, batch_notified = advisory_service.refresh_entry(
                    db, user.organization_id, entry_id, user, notify=payload.notify,
                )
            except Exception:  # noqa: BLE001 - one unreadable sheet must not abort the pass
                logging.getLogger("app.advisory").exception("Advice refresh failed for entry %s", entry_id)
                continue
            seen += len(result.checks)
            recorded.extend(batch)
            notifications += batch_notified
        skipped = max(0, seen - len(recorded))
    else:
        stored, notifications, seen, _scanned = advisory_service.refresh_recent(
            db, user.organization_id, user, notify=payload.notify,
        )
        recorded = stored
        skipped = max(0, seen - len(recorded))
    if recorded:
        audit.record(
            db,
            organization_id=user.organization_id,
            action="ai-advice-generated",
            entity_type="advice",
            actor=user,
            summary=f"Recorded {len(recorded)} advice item(s) from existing findings",
            request=request,
        )
    db.commit()
    return AdviceRefreshOut(
        recorded=len(recorded),
        notifications=notifications,
        skipped=skipped,
        advice=[_out(db, user.organization_id, row) for row in recorded[:10]],
    )


@router.get("/advice/{advice_id}", response_model=AdviceOut, dependencies=[Depends(require("assistant:read"))])
def get_advice(advice_id: str, db: Db, user: Current):
    """One advisory with its full evidence trail."""
    row = advisory_service.get_advice(db, user.organization_id, advice_id, user)
    if row is None:
        raise HTTPException(status_code=404, detail="That advice is not in this workspace.")
    return _out(db, user.organization_id, row)


@router.post("/advice/{advice_id}/dismiss", response_model=AdviceOut, dependencies=[Depends(require("assistant:read"))])
def dismiss(
    advice_id: str,
    db: Db,
    user: Current,
    request: Request,
    reason: str = Query(default="", max_length=300),
):
    """Record a reader's dismissal.

    Dismissal hides the advice for this reader and suppresses regeneration of
    the same finding; it does not delete the record, so the audit trail and
    other readers' views are unaffected.
    """
    try:
        row = advisory_service.dismiss_advice(
            db, user.organization_id, user, advice_id, reason, request=request,
        )
    except LookupError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    db.commit()
    return _out(db, user.organization_id, row)


@router.post("/advice/{advice_id}/explain", response_model=AdviceExplainOut, dependencies=[Depends(require("assistant:read"))])
def explain(
    advice_id: str,
    db: Db,
    user: Current,
    use_ai: bool = Query(default=True),
):
    """Return a rendering of one advisory, optionally model-authored.

    The deterministic wording is always the fallback; a model answer that adds
    a figure not present in the evidence is discarded rather than shown.
    """
    try:
        result = advisory_service.explain_advice(db, user.organization_id, user, advice_id, use_ai=use_ai)
    except LookupError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    db.commit()
    return AdviceExplainOut(
        advice_id=advice_id,
        text=result.text,
        source=result.source,
        model=result.model,
        duration_ms=result.duration_ms,
        grounded=result.grounded,
        note=result.note,
    )


@router.get("/page-guidance", response_model=PageGuidanceOut, dependencies=[Depends(require("assistant:read"))])
def page_guidance(
    db: Db,
    user: Current,
    page: str = Query(..., min_length=1, max_length=300, description="Route path, for example /daily-cost"),
):
    """Orientation for the page the caller is looking at.

    The registry is static and permission-filtered: actions the caller may not
    take are omitted rather than rendered and allowed to fail. ``known`` is
    false for an unregistered route, which the UI treats as a reason to show
    nothing rather than to show a wrong explanation.
    """
    result = guidance.resolve(page, [permission.key for role in user.roles for permission in role.permissions])
    return PageGuidanceOut(
        page=result.page,
        known=result.known,
        title=result.title,
        summary=result.summary,
        capabilities=list(result.capabilities),
        actions=[
            {"label": action.label, "route": action.route, "permission": action.permission}
            for action in result.actions
        ],
    )
