"""Persistence and orchestration for advice.

Everything here follows one rule: a record is created from a deterministic
candidate, and the model can only restate it afterwards. The service never
invents a finding, never writes to a business table, and never lets a failed
model call remove advice that was already computed.

Writes are committed by the caller (the API layer), matching the rest of the
application: the audit row and the advice row land in the same transaction, so
a failure rolls back both.
"""

from __future__ import annotations

import hashlib
import logging
from dataclasses import replace
from datetime import datetime, timezone
from typing import Iterable, Sequence

from sqlalchemy import func, select

from app.core.config import get_settings
from app.models.advice import AdviceDismissal, AdviceEvidence, AdviceRecord
from app.models.daily_cost import DailyCostEntry
from app.models.entities import User
from app.services import audit, workflow
from app.services.advisory import candidates as candidate_module
from app.services.advisory.candidates import candidate_from_check
from app.services.advisory.dedupe import existing_for_key, suppressed, user_dismissed
from app.services.advisory.formatter import Explanation, deterministic_text, explain
from app.services.advisory.models import Candidate, Evidence
from app.services.advisory.prompt import PROMPT_VERSION
from app.services.entry_checks import checks_for_entry

log = logging.getLogger("app.advisory")


# ---------------------------------------------------------------------------
# Identity helpers
# ---------------------------------------------------------------------------


def _fingerprint_for(candidate: Candidate) -> str:
    """A stable fingerprint when a caller did not supply one.

    Entry-check findings always carry one. Other candidate sources may not, and
    an empty fingerprint would collapse unrelated advice onto a single
    dedupe key, so the fallback hashes the verified wording.
    """
    if candidate.fingerprint:
        return candidate.fingerprint[:80]
    digest = hashlib.sha256(f"{candidate.summary}\n{candidate.detail}".encode("utf-8")).hexdigest()[:40]
    return digest


def _ensure_identity(candidate: Candidate) -> Candidate:
    return replace(candidate, fingerprint=_fingerprint_for(candidate))


# ---------------------------------------------------------------------------
# Persistence
# ---------------------------------------------------------------------------


def _store(
    db,
    organization_id: str,
    candidate: Candidate,
    actor: User | None,
    *,
    model_text: str = "",
    model_name: str = "",
    prompt_version: str = "",
) -> AdviceRecord:
    row = AdviceRecord(
        organization_id=organization_id,
        subject_type=candidate.subject_type,
        subject_id=candidate.subject_id,
        subject_label=candidate.subject_label[:255],
        advice_type=candidate.kind,
        severity=candidate.severity,
        rule_code=candidate.rule_code[:60],
        fingerprint=candidate.fingerprint[:80],
        dedupe_key=candidate.dedupe_key[:240],
        summary=candidate.summary[:240],
        detail=candidate.detail,
        model_text=model_text,
        audience_permission=candidate.audience_permission[:100],
        action_path=candidate.action_path[:300],
        model_name=model_name[:120],
        prompt_version=prompt_version[:40],
        actor_user_id=actor.id if actor else None,
    )
    db.add(row)
    db.flush()
    for ordinal, item in enumerate(candidate.evidence):
        db.add(AdviceEvidence(
            organization_id=organization_id,
            advice_id=row.id,
            ordinal=ordinal,
            ref_kind=item.kind[:30],
            ref_value=item.value[:255],
            label=item.label[:255],
            route=item.route[:300],
        ))
    return row


def record_candidates(
    db,
    organization_id: str,
    candidates: Iterable[Candidate],
    actor: User | None = None,
    *,
    limit: int | None = None,
    notify: bool = False,
) -> tuple[list[AdviceRecord], int]:
    """Store new candidates, skipping repeats and dismissed findings.

    Returns ``(stored_records, notifications_created)``. The cap bounds a single
    refresh: a sheet with forty findings must not bury the notification centre
    or fill the advice tab in one pass.
    """
    cfg = get_settings()
    ceiling = max(1, int(limit if limit is not None else cfg.advisory_max_per_run))
    stored: list[AdviceRecord] = []
    for candidate in candidates:
        if len(stored) >= ceiling:
            break
        candidate = _ensure_identity(candidate)
        if existing_for_key(db, organization_id, candidate.dedupe_key) is not None:
            continue
        if suppressed(db, organization_id, candidate.dedupe_key):
            continue
        row = _store(db, organization_id, candidate, actor)
        stored.append(row)
    notified = materialize_notifications(db, organization_id, stored, actor) if notify and stored else 0
    return stored, notified


def materialize_notifications(
    db,
    organization_id: str,
    records: Sequence[AdviceRecord],
    actor: User | None = None,
) -> int:
    """Create one notification per new warning, once per advice record.

    Recipients are the people holding the capability the advice concerns — not
    everyone who can read the guide — so an entry-check caution reaches the
    costing team rather than a workspace-wide audience. The existing
    ``UserNotification`` row is the dedupe marker: advice that already produced
    a notification is never notified twice.
    """
    cfg = get_settings()
    ceiling = max(0, int(cfg.advisory_notify_max_per_run))
    created = 0
    for row in records:
        if created >= ceiling:
            break
        if row.severity not in ("warning", "error"):
            continue
        if not row.audience_permission:
            continue
        already = db.scalar(select(workflow.UserNotification.id).where(
            workflow.UserNotification.organization_id == organization_id,
            workflow.UserNotification.related_entity_type == "advice",
            workflow.UserNotification.related_entity_id == row.id,
        ))
        if already is not None:
            continue
        recipients = workflow.permission_holders(db, organization_id, row.audience_permission)
        if not recipients:
            continue
        workflow.notify(
            db,
            organization_id=organization_id,
            recipients=recipients,
            title=row.summary[:160],
            message=(row.detail or row.summary)[:1000],
            severity=row.severity,
            notification_type="advice",
            action_path=row.action_path,
            actor=actor,
            entity_type="advice",
            entity_id=row.id,
        )
        created += 1
    return created


# ---------------------------------------------------------------------------
# Refresh: entry checks -> advice
# ---------------------------------------------------------------------------


def refresh_entry(db, organization_id: str, entry_id: str, actor: User | None = None, *, notify: bool = True):
    """Record the open findings on one saved sheet as advice.

    Reviewed findings are skipped: a check the user already kept as entered is
    a decision, not an outstanding caution. The sheet's own ``checks_for_entry``
    call remains the single source of findings, so this function cannot drift
    from what the daily sheet displays.
    """
    result = checks_for_entry(db, organization_id, entry_id)
    candidates = [
        candidate_from_check(
            check,
            subject_id=str(result.entry_id),
            subject_label=f"{result.entry_id} · {check.title}",
            action_path=f"/daily-cost/{result.entry_id}",
        )
        for check in result.checks
        if not check.reviewed
    ]
    stored, notified = record_candidates(db, organization_id, candidates, actor, notify=notify)
    return result, stored, notified


def refresh_recent(db, organization_id: str, actor: User | None = None, *, limit: int = 20, notify: bool = True):
    """Record findings across a bounded set of recently used sheets.

    Bounded on purpose: a full workspace scan would turn a background refresh
    into an unbounded read of the cost ledger. The caller (the UI's refresh
    action) can pass explicit entry ids for a targeted pass.
    """
    cfg = get_settings()
    wanted = max(1, min(int(limit), cfg.advisory_max_per_run * 2))
    rows = db.scalars(
        select(DailyCostEntry.id)
        .where(
            DailyCostEntry.organization_id == organization_id,
            DailyCostEntry.is_deleted.is_(False),
        )
        .order_by(DailyCostEntry.cost_date.desc(), DailyCostEntry.daily_cost_code)
        .limit(wanted)
    ).all()
    stored: list[AdviceRecord] = []
    notified = 0
    seen = 0
    for entry_id in rows:
        try:
            result, batch, batch_notified = refresh_entry(db, organization_id, str(entry_id), actor, notify=notify)
        except Exception:  # noqa: BLE001 - one unreadable sheet must not abort the refresh
            log.exception("Advice refresh failed for daily cost entry %s", entry_id)
            continue
        stored.extend(batch)
        notified += batch_notified
        seen += len(result.checks)
    return stored, notified, seen, len(rows)


# ---------------------------------------------------------------------------
# Reading and dismissing
# ---------------------------------------------------------------------------


def _visible_advice(organization_id: str, user: User):
    """Apply the audience before returning a record, evidence, totals or a page."""
    statement = select(AdviceRecord).where(
        AdviceRecord.organization_id == organization_id,
        AdviceRecord.organization_id == user.organization_id,
    )
    if any(role.is_owner for role in user.roles):
        return statement
    capabilities = {permission.key for role in user.roles for permission in role.permissions}
    # An empty audience has no additional restriction beyond the guide route.
    return statement.where(AdviceRecord.audience_permission.in_(capabilities | {""}))


def get_advice(db, organization_id: str, advice_id: str, user: User) -> AdviceRecord | None:
    """One record, scoped to the workspace. Never returns another tenant's row."""
    return db.scalar(_visible_advice(organization_id, user).where(AdviceRecord.id == advice_id))


def _evidence_for(db, organization_id: str, advice_id: str) -> list[AdviceEvidence]:
    return list(db.scalars(select(AdviceEvidence).where(
        AdviceEvidence.advice_id == advice_id,
        AdviceEvidence.organization_id == organization_id,
    ).order_by(AdviceEvidence.ordinal)).all())


def list_advice(
    db,
    organization_id: str,
    user: User,
    *,
    undismissed_only: bool = True,
    subject_type: str | None = None,
    severity: str | None = None,
    limit: int = 20,
    offset: int = 0,
) -> tuple[list[AdviceRecord], int]:
    """Paginated advice list, excluding what this reader dismissed."""
    statement = _visible_advice(organization_id, user)
    if subject_type:
        statement = statement.where(AdviceRecord.subject_type == subject_type)
    if severity:
        statement = statement.where(AdviceRecord.severity == severity)
    if undismissed_only:
        statement = statement.where(
            AdviceRecord.dismissed_at.is_(None),
            AdviceRecord.id.notin_(
                select(AdviceDismissal.advice_id).where(AdviceDismissal.user_id == user.id)
            ),
        )
    total = db.scalar(select(func.count()).select_from(statement.subquery())) or 0
    rows = db.scalars(
        statement.order_by(AdviceRecord.created_at.desc()).offset(max(0, offset)).limit(max(1, limit))
    ).all()
    return list(rows), int(total)


def dismiss_advice(
    db,
    organization_id: str,
    user: User,
    advice_id: str,
    reason: str = "",
    *,
    request=None,
) -> AdviceRecord:
    """Record a reader's dismissal and suppress regeneration of the finding."""
    row = get_advice(db, organization_id, advice_id, user)
    if row is None:
        raise LookupError("That advice is not in this workspace.")
    moment = datetime.now(timezone.utc)
    first_dismissal = row.dismissed_at is None
    if first_dismissal:
        row.dismissed_at = moment
        row.dismissed_by_user_id = user.id
    row.dismissal_reason = reason[:300]
    existing = db.scalar(select(AdviceDismissal.id).where(
        AdviceDismissal.advice_id == advice_id,
        AdviceDismissal.user_id == user.id,
    ))
    if existing is None:
        db.add(AdviceDismissal(
            organization_id=organization_id,
            advice_id=advice_id,
            user_id=user.id,
            dismissed_at=moment,
            reason=reason[:300],
        ))
    db.flush()
    if first_dismissal:
        audit.record(
            db,
            organization_id=organization_id,
            action="ai-advice-dismissed",
            entity_type="advice",
            actor=user,
            entity_id=advice_id,
            entity_label=row.summary[:255],
            summary=f"Dismissed advice ({row.rule_code or row.advice_type}): {row.summary}"[:500],
            request=request,
        )
    return row


# ---------------------------------------------------------------------------
# Explanation
# ---------------------------------------------------------------------------


def _candidate_from_record(db, organization_id: str, row: AdviceRecord) -> Candidate:
    evidence = tuple(
        Evidence(
            item.ref_kind,
            item.ref_value,
            item.label,
            item.route,
        )
        for item in _evidence_for(db, organization_id, row.id)
    )
    return Candidate(
        kind=row.advice_type,  # type: ignore[arg-type]
        severity=row.severity,  # type: ignore[arg-type]
        subject_type=row.subject_type,
        subject_id=row.subject_id,
        subject_label=row.subject_label,
        rule_code=row.rule_code,
        fingerprint=row.fingerprint,
        summary=row.summary,
        detail=row.detail,
        evidence=evidence,
        audience_permission=row.audience_permission,
        action_path=row.action_path,
    )


def explain_advice(
    db,
    organization_id: str,
    user: User,
    advice_id: str,
    *,
    use_ai: bool = True,
) -> Explanation:
    """Return a rendering of one record, optionally rephrased by the model.

    When ``use_ai`` is false, or the model is unavailable, the deterministic
    wording is returned and no model call is made. A successful paraphrase is
    persisted in ``model_text`` alongside — never instead of — the verified
    detail, so turning the model off later does not lose the explanation.
    """
    row = get_advice(db, organization_id, advice_id, user)
    if row is None:
        raise LookupError("That advice is not in this workspace.")
    candidate = _candidate_from_record(db, organization_id, row)
    if not use_ai:
        return Explanation(text=row.detail or row.summary, source="deterministic")
    result = explain(candidate)
    if result.source == "model":
        row.model_text = result.text
        row.model_name = result.model
        row.prompt_version = PROMPT_VERSION
        db.flush()
    return result
