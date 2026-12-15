"""Exceptions, follow-ups, configurable SLAs, Control Centre dashboard, ageing & analytics."""

from __future__ import annotations

from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal
from typing import Any

from fastapi import HTTPException, Request
from sqlalchemy import asc, desc, or_, select
from sqlalchemy.orm import Session

from app.domain.invoice_lifecycle import (
    AGEING_BASES,
    HUNDRED,
    SLA_STAGE_KEYS,
    TERMINAL_OR_HANDED_OVER_INTAKE,
    ZERO,
    bucket_age,
    compute_sla_state,
    derive_due_status,
    derive_lifecycle_stage,
    ensure_utc,
    is_active_inbox,
    map_stage_to_sla_key,
    parse_weekend_days,
    q,
)
from app.models.invoice_management import (
    CanonicalInvoice,
    InvoiceException,
    InvoiceFollowup,
    InvoiceHoliday,
    InvoiceOperationalAllocation,
    InvoiceSlaRule,
)
from app.models.invoice_processing import Invoice, InvoiceBlockSetting
from app.models.entities import User
from app.models.rig_well import Block, Rig, Well
from app.schemas.invoice_management import (
    AgeingAnalysisOut,
    AgeingBucketOut,
    AgeingItemOut,
    AnalyticsOut,
    ControlCentreOut,
    CurrencyAmountRowOut,
    ExceptionCreateIn,
    ExceptionOut,
    ExceptionUpdateIn,
    ExposureRowOut,
    FollowupCreateIn,
    FollowupOut,
    FollowupUpdateIn,
    HolidayIn,
    HolidayOut,
    MyPendingActionsOut,
    SlaRuleIn,
    SlaRuleOut,
    SlaSweepOut,
    StageCountOut,
    TrendPointOut,
    TurnaroundMetricOut,
    WorkspaceSettingsIn,
    WorkspaceSettingsOut,
)
from app.services import audit, workflow
from app.services.invoice_shared import (
    STAGE_LABELS,
    actor_name,
    batch_build_summaries,
    canonical_or_404,
    compute_invoice_currency_balances,
    get_workspace_settings,
    next_code,
    now_utc,
    recompute_canonical_state,
    record_lifecycle_event,
    require_cap,
    today_wat,
)

SLA_STAGE_LABELS: dict[str, str] = {
    "screening": "Invoice Screening",
    "missing_documents": "Missing Document Resolution",
    "idvs_preparation": "IDVS Preparation",
    "idvs_checking": "IDVS Checking",
    "idvs_verification": "IDVS Verification",
    "idvs_approval": "IDVS Final Approval",
    "accounts_acknowledgement": "Accounts Acknowledgement",
    "epicor_registration": "Epicor Registration",
    "epicor_approval": "Epicor Approval",
    "payment_followup": "Payment Follow-up",
    "stale_update": "Stale Invoice Update",
}


# ---------------------------------------------------------------------------
# Workspace settings, SLA rules & holidays
# ---------------------------------------------------------------------------


def get_settings(db: Session, organization_id: str, user: User) -> WorkspaceSettingsOut:
    require_cap(user, "invoice-processing:read")
    ws = get_workspace_settings(db, organization_id)
    return _ws_out(ws)


def update_settings(
    db: Session, organization_id: str, data: WorkspaceSettingsIn, user: User, request: Request | None
) -> WorkspaceSettingsOut:
    require_cap(user, "invoice-processing:configure")
    ws = get_workspace_settings(db, organization_id)
    for k, v in data.model_dump().items():
        setattr(ws, k, v)
    ws.updated_by = actor_name(user)
    ws.updated_at = now_utc()
    audit.record(
        db, organization_id=organization_id, actor=user, action="update",
        entity_type="invoice_settings", entity_label="Workspace invoice settings",
        summary=f"Updated workspace invoice settings (obligation_basis={ws.default_obligation_basis}, due_soon={ws.due_soon_days}d)",
        request=request,
    )
    db.commit()
    return _ws_out(ws)


def _ws_out(ws: Any) -> WorkspaceSettingsOut:
    return WorkspaceSettingsOut(
        default_obligation_basis=ws.default_obligation_basis,
        due_soon_days=ws.due_soon_days,
        stale_update_days=ws.stale_update_days,
        require_screening_before_idvs=ws.require_screening_before_idvs,
        require_required_docs_before_idvs=ws.require_required_docs_before_idvs,
        dup_check_invoice_number=ws.dup_check_invoice_number,
        dup_check_amount_date=ws.dup_check_amount_date,
        dup_check_po_amount=ws.dup_check_po_amount,
        dup_check_file_hash=ws.dup_check_file_hash,
        dup_date_window_days=ws.dup_date_window_days,
        reporting_currency=ws.reporting_currency,
        fx_policy_note=ws.fx_policy_note,
        weekend_days=ws.weekend_days,
        updated_by=ws.updated_by,
        updated_at=ws.updated_at,
    )


def list_sla_rules(db: Session, organization_id: str, user: User) -> list[SlaRuleOut]:
    """Return configured SLA rules (unconfigured stages return blank/inactive without assumed days)."""
    require_cap(user, "invoice-processing:read")
    existing = {
        r.stage_key: r
        for r in db.scalars(
            select(InvoiceSlaRule).where(
                InvoiceSlaRule.organization_id == organization_id,
                InvoiceSlaRule.is_deleted.is_(False),
            )
        ).all()
    }
    ts = now_utc()
    out: list[SlaRuleOut] = []
    for key in SLA_STAGE_KEYS:
        r = existing.get(key)
        if r is not None:
            out.append(_sla_out(r))
        else:
            out.append(
                SlaRuleOut(
                    id="", stage_key=key, label=SLA_STAGE_LABELS.get(key, key),
                    target_days=None, warning_days=None, escalation_days=None,
                    day_basis="working", pause_on_hold=True, reminder_cooldown_hours=24,
                    escalate_to_permission="", is_active=False, description="", updated_at=ts,
                )
            )
    return out


def upsert_sla_rule(
    db: Session, organization_id: str, data: SlaRuleIn, user: User, request: Request | None
) -> SlaRuleOut:
    require_cap(user, "invoice-processing:configure")
    if data.is_active and data.target_days is None:
        raise HTTPException(422, "Set target days before activating an SLA rule (durations are never assumed automatically)")
    row = db.scalar(
        select(InvoiceSlaRule).where(
            InvoiceSlaRule.organization_id == organization_id,
            InvoiceSlaRule.stage_key == data.stage_key,
            InvoiceSlaRule.is_deleted.is_(False),
        )
    )
    actor = actor_name(user)
    if row is None:
        row = InvoiceSlaRule(organization_id=organization_id, created_by=actor, updated_by=actor, **data.model_dump())
        db.add(row)
    else:
        for k, v in data.model_dump().items():
            setattr(row, k, v)
        row.updated_by = actor
    audit.record(
        db, organization_id=organization_id, actor=user, action="sla_save",
        entity_type="invoice_sla_rule", entity_label=data.stage_key,
        summary=f"Saved SLA rule {data.stage_key}: active={data.is_active}, target={data.target_days} {data.day_basis}d",
        request=request,
    )
    db.commit()
    db.refresh(row)
    return _sla_out(row)


def _sla_out(r: InvoiceSlaRule) -> SlaRuleOut:
    return SlaRuleOut(
        id=r.id, stage_key=r.stage_key, label=r.label, target_days=r.target_days,
        warning_days=r.warning_days, escalation_days=r.escalation_days,
        day_basis=r.day_basis, pause_on_hold=r.pause_on_hold,
        reminder_cooldown_hours=r.reminder_cooldown_hours,
        escalate_to_permission=r.escalate_to_permission, is_active=r.is_active,
        description=r.description, updated_at=r.updated_at,
    )


def list_holidays(db: Session, organization_id: str, user: User) -> list[HolidayOut]:
    require_cap(user, "invoice-processing:read")
    rows = db.scalars(
        select(InvoiceHoliday)
        .where(InvoiceHoliday.organization_id == organization_id, InvoiceHoliday.is_deleted.is_(False))
        .order_by(asc(InvoiceHoliday.holiday_date))
    ).all()
    return [HolidayOut(id=r.id, holiday_date=r.holiday_date, name=r.name, is_active=r.is_active) for r in rows]


def create_holiday(db: Session, organization_id: str, data: HolidayIn, user: User) -> HolidayOut:
    require_cap(user, "invoice-processing:configure")
    actor = actor_name(user)
    existing = db.scalar(
        select(InvoiceHoliday).where(
            InvoiceHoliday.organization_id == organization_id,
            InvoiceHoliday.holiday_date == data.holiday_date,
        )
    )
    if existing is not None:
        existing.name = data.name
        existing.is_active = data.is_active
        existing.is_deleted = False
        existing.deleted_at = None
        existing.updated_by = actor
        row = existing
    else:
        row = InvoiceHoliday(
            organization_id=organization_id, holiday_date=data.holiday_date,
            name=data.name, is_active=data.is_active, created_by=actor, updated_by=actor,
        )
        db.add(row)
    db.commit()
    db.refresh(row)
    return HolidayOut(id=row.id, holiday_date=row.holiday_date, name=row.name, is_active=row.is_active)


def delete_holiday(db: Session, organization_id: str, holiday_id: str, user: User) -> None:
    require_cap(user, "invoice-processing:configure")
    row = db.scalar(
        select(InvoiceHoliday).where(
            InvoiceHoliday.id == holiday_id, InvoiceHoliday.organization_id == organization_id
        )
    )
    if row is None:
        raise HTTPException(404, "Holiday not found")
    db.delete(row)
    db.commit()


# ---------------------------------------------------------------------------
# Exceptions & disputes
# ---------------------------------------------------------------------------


def list_exceptions(
    db: Session,
    organization_id: str,
    user: User,
    *,
    canonical_invoice_id: str = "",
    status: str = "",
    category: str = "",
    severity: str = "",
    blocking_only: bool = False,
) -> list[ExceptionOut]:
    require_cap(user, "invoice-processing:read")
    stmt = (
        select(InvoiceException, CanonicalInvoice.tracking_number, CanonicalInvoice.invoice_number, CanonicalInvoice.vendor_name_snapshot)
        .join(CanonicalInvoice, CanonicalInvoice.id == InvoiceException.canonical_invoice_id)
        .where(
            InvoiceException.organization_id == organization_id,
            InvoiceException.is_deleted.is_(False),
            CanonicalInvoice.is_deleted.is_(False),
        )
    )
    if canonical_invoice_id:
        stmt = stmt.where(InvoiceException.canonical_invoice_id == canonical_invoice_id)
    if status:
        stmt = stmt.where(InvoiceException.status == status)
    if category:
        stmt = stmt.where(InvoiceException.category == category)
    if severity:
        stmt = stmt.where(InvoiceException.severity == severity)
    if blocking_only:
        stmt = stmt.where(InvoiceException.is_blocking.is_(True))
    return [
        _exc_out(e, tnum, inum, vname)
        for e, tnum, inum, vname in db.execute(stmt.order_by(desc(InvoiceException.created_at)).limit(500)).all()
    ]


def create_exception(
    db: Session, organization_id: str, data: ExceptionCreateIn, user: User, request: Request | None
) -> ExceptionOut:
    require_cap(user, "invoice-processing:exception-manage")
    canonical = canonical_or_404(db, organization_id, data.canonical_invoice_id, for_update=True)
    assignee = None
    if data.assigned_user_id:
        assignee = db.scalar(select(User).where(User.id == data.assigned_user_id, User.organization_id == organization_id))
        if assignee is None:
            raise HTTPException(422, "Assigned user not found in this workspace")
    ts = now_utc()
    actor = actor_name(user)
    enum = next_code(db, InvoiceException, InvoiceException.exception_number, organization_id, f"EXC-{today_wat().year}", 4)
    row = InvoiceException(
        organization_id=organization_id,
        exception_number=enum,
        canonical_invoice_id=canonical.id,
        category=data.category,
        severity=data.severity,
        is_blocking=data.is_blocking,
        blocks_idvs_create=data.blocks_idvs_create,
        blocks_accounts_submit=data.blocks_accounts_submit,
        blocks_payment=data.blocks_payment,
        blocks_closure=data.blocks_closure,
        pauses_sla=data.pauses_sla,
        status="open",
        title=data.title,
        description=data.description,
        raised_by_user_id=user.id,
        raised_by_name=actor,
        raised_at=ts,
        assigned_user_id=assignee.id if assignee else None,
        assigned_user_name=actor_name(assignee) if assignee else "",
        target_resolution_date=data.target_resolution_date,
        attachment_id=data.attachment_id,
        created_by=actor,
        updated_by=actor,
    )
    db.add(row)
    if data.category == "hold":
        canonical.is_on_hold = True
        canonical.hold_reason = data.title
        canonical.hold_since = ts
        canonical.hold_by = actor
    db.flush()
    recompute_canonical_state(db, canonical)
    record_lifecycle_event(
        db, canonical, category="exception", event_type="exception_raised",
        to_state=canonical.exception_status,
        summary=f"Raised {data.severity} exception {enum} ({data.category}): {data.title}",
        details=data.description, user=user, reference_code=enum,
    )
    if assignee and assignee.id != user.id:
        workflow.notify(
            db, organization_id=organization_id, recipients=[assignee],
            title=f"Exception {enum} assigned on {canonical.tracking_number}",
            message=data.title, severity="warning" if data.severity in ("high", "critical") else "info",
            action_path=f"/invoice-processing/canonical/{canonical.id}", actor=user,
            entity_type="invoice_exception", entity_id=row.id,
        )
    audit.record(
        db, organization_id=organization_id, actor=user, action="create",
        entity_type="invoice_exception", entity_id=row.id, entity_label=enum,
        summary=f"Raised exception {enum} on {canonical.tracking_number}: {data.title}",
        request=request,
    )
    db.commit()
    return _exc_out(row, canonical.tracking_number, canonical.invoice_number, canonical.vendor_name_snapshot)


def update_exception(
    db: Session, organization_id: str, exception_id: str, data: ExceptionUpdateIn, user: User, request: Request | None
) -> ExceptionOut:
    require_cap(user, "invoice-processing:exception-manage")
    row = db.scalar(
        select(InvoiceException).where(
            InvoiceException.id == exception_id,
            InvoiceException.organization_id == organization_id,
            InvoiceException.is_deleted.is_(False),
        )
    )
    if row is None:
        raise HTTPException(404, "Exception not found")
    canonical = canonical_or_404(db, organization_id, row.canonical_invoice_id, for_update=True)
    if data.status in ("resolved", "cancelled") and len(data.resolution_remarks.strip()) < 3:
        raise HTTPException(422, f"Provide resolution remarks when marking an exception {data.status}")
    prev = row.status
    actor = actor_name(user)
    ts = now_utc()
    row.status = data.status
    if data.severity is not None:
        row.severity = data.severity
    if data.assigned_user_id is not None:
        u = db.scalar(select(User).where(User.id == data.assigned_user_id, User.organization_id == organization_id))
        row.assigned_user_id = u.id if u else None
        row.assigned_user_name = actor_name(u) if u else ""
    if data.resolution_remarks:
        row.resolution_remarks = data.resolution_remarks
    if data.status in ("resolved", "cancelled"):
        row.resolved_by_user_id = user.id
        row.resolved_by_name = actor
        row.resolved_at = ts
    row.updated_by = actor
    db.flush()

    # If a hold exception was closed and no other open hold exceptions remain, clear canonical hold flag
    if row.category == "hold" and data.status in ("resolved", "cancelled"):
        other_hold = db.scalar(
            select(InvoiceException.id).where(
                InvoiceException.canonical_invoice_id == canonical.id,
                InvoiceException.category == "hold",
                InvoiceException.status.in_(("open", "under_investigation")),
                InvoiceException.is_deleted.is_(False),
            )
        )
        if other_hold is None:
            canonical.is_on_hold = False
            canonical.hold_reason = ""
            canonical.hold_since = None
            canonical.hold_by = ""
    recompute_canonical_state(db, canonical)
    record_lifecycle_event(
        db, canonical, category="exception", event_type=f"exception_{data.status}",
        from_state=prev, to_state=data.status,
        summary=f"Exception {row.exception_number} {prev} -> {data.status}",
        details=data.resolution_remarks, user=user, reference_code=row.exception_number,
    )
    audit.record(
        db, organization_id=organization_id, actor=user, action=f"exception_{data.status}"[:40],
        entity_type="invoice_exception", entity_id=row.id, entity_label=row.exception_number,
        summary=f"Exception {row.exception_number}: {prev} -> {data.status}", request=request,
    )
    db.commit()
    return _exc_out(row, canonical.tracking_number, canonical.invoice_number, canonical.vendor_name_snapshot)


def _exc_out(e: InvoiceException, tnum: str, inum: str, vname: str) -> ExceptionOut:
    return ExceptionOut(
        id=e.id, exception_number=e.exception_number, canonical_invoice_id=e.canonical_invoice_id,
        tracking_number=tnum, invoice_number=inum, vendor_name=vname, category=e.category,
        severity=e.severity, is_blocking=e.is_blocking, blocks_idvs_create=e.blocks_idvs_create,
        blocks_accounts_submit=e.blocks_accounts_submit, blocks_payment=e.blocks_payment,
        blocks_closure=e.blocks_closure, pauses_sla=e.pauses_sla, status=e.status,
        title=e.title, description=e.description, raised_by_name=e.raised_by_name,
        raised_at=e.raised_at, assigned_user_id=e.assigned_user_id,
        assigned_user_name=e.assigned_user_name, target_resolution_date=e.target_resolution_date,
        resolution_remarks=e.resolution_remarks, resolved_by_name=e.resolved_by_name,
        resolved_at=e.resolved_at,
    )


# ---------------------------------------------------------------------------
# Follow-ups & idempotent SLA sweep
# ---------------------------------------------------------------------------


def list_followups(
    db: Session,
    organization_id: str,
    user: User,
    *,
    canonical_invoice_id: str = "",
    status: str = "",
    assigned_user_id: str = "",
    mine_only: bool = False,
) -> list[FollowupOut]:
    require_cap(user, "invoice-processing:read")
    stmt = (
        select(InvoiceFollowup, CanonicalInvoice.tracking_number, CanonicalInvoice.invoice_number, CanonicalInvoice.vendor_name_snapshot)
        .join(CanonicalInvoice, CanonicalInvoice.id == InvoiceFollowup.canonical_invoice_id)
        .where(
            InvoiceFollowup.organization_id == organization_id,
            InvoiceFollowup.is_deleted.is_(False),
            CanonicalInvoice.is_deleted.is_(False),
        )
    )
    if canonical_invoice_id:
        stmt = stmt.where(InvoiceFollowup.canonical_invoice_id == canonical_invoice_id)
    if status:
        stmt = stmt.where(InvoiceFollowup.status == status)
    if assigned_user_id:
        stmt = stmt.where(InvoiceFollowup.assigned_user_id == assigned_user_id)
    if mine_only:
        stmt = stmt.where(InvoiceFollowup.assigned_user_id == user.id)
    return [
        _fu_out(f, tnum, inum, vname)
        for f, tnum, inum, vname in db.execute(stmt.order_by(asc(InvoiceFollowup.due_date), desc(InvoiceFollowup.created_at)).limit(500)).all()
    ]


def create_followup(
    db: Session, organization_id: str, data: FollowupCreateIn, user: User, request: Request | None
) -> FollowupOut:
    require_cap(user, "invoice-processing:followup-manage")
    canonical = canonical_or_404(db, organization_id, data.canonical_invoice_id)
    assignee = None
    if data.assigned_user_id:
        assignee = db.scalar(select(User).where(User.id == data.assigned_user_id, User.organization_id == organization_id))
        if assignee is None:
            raise HTTPException(422, "Assigned user not found in this workspace")
    else:
        assignee = user
    actor = actor_name(user)
    fnum = next_code(db, InvoiceFollowup, InvoiceFollowup.followup_number, organization_id, f"FUP-{today_wat().year}", 4)

    wt = workflow.create_task(
        db,
        organization_id=organization_id,
        title=f"[{canonical.tracking_number}] {data.title}"[:160],
        description=data.notes or data.title,
        task_type=f"invoice_followup:{fnum}",
        required_permission="invoice-processing:read",
        priority=data.priority,
        actor=user,
        assignee=assignee,
        entity_type="invoice_record",
        entity_id=canonical.id,
        entity_label=canonical.tracking_number,
        action_path=f"/invoice-processing/canonical/{canonical.id}",
    )
    row = InvoiceFollowup(
        organization_id=organization_id,
        followup_number=fnum,
        canonical_invoice_id=canonical.id,
        followup_type=data.followup_type,
        title=data.title,
        notes=data.notes,
        priority=data.priority,
        assigned_user_id=assignee.id if assignee else None,
        assigned_user_name=actor_name(assignee) if assignee else "",
        assigned_team=data.assigned_team,
        due_date=data.due_date,
        status="open",
        workflow_task_id=wt.id,
        created_by=actor,
        updated_by=actor,
    )
    db.add(row)
    if data.due_date and (canonical.next_follow_up_date is None or data.due_date < canonical.next_follow_up_date):
        canonical.next_follow_up_date = data.due_date
    canonical.last_activity_at = now_utc()
    record_lifecycle_event(
        db, canonical, category="followup", event_type="followup_created",
        summary=f"Created follow-up {fnum}: {data.title}",
        details=data.notes, user=user, reference_code=fnum,
    )
    audit.record(
        db, organization_id=organization_id, actor=user, action="create",
        entity_type="invoice_followup", entity_id=row.id, entity_label=fnum,
        summary=f"Created follow-up {fnum} on {canonical.tracking_number}", request=request,
    )
    db.commit()
    return _fu_out(row, canonical.tracking_number, canonical.invoice_number, canonical.vendor_name_snapshot)


def update_followup(
    db: Session, organization_id: str, followup_id: str, data: FollowupUpdateIn, user: User, request: Request | None
) -> FollowupOut:
    require_cap(user, "invoice-processing:followup-manage")
    row = db.scalar(
        select(InvoiceFollowup).where(
            InvoiceFollowup.id == followup_id,
            InvoiceFollowup.organization_id == organization_id,
            InvoiceFollowup.is_deleted.is_(False),
        )
    )
    if row is None:
        raise HTTPException(404, "Follow-up task not found")
    canonical = canonical_or_404(db, organization_id, row.canonical_invoice_id)
    prev = row.status
    actor = actor_name(user)
    row.status = data.status
    if data.due_date is not None:
        row.due_date = data.due_date
    if data.completion_evidence:
        row.completion_evidence = data.completion_evidence
    if data.status in ("completed", "cancelled"):
        row.completed_by_user_id = user.id
        row.completed_at = now_utc()
        if row.workflow_task_id:
            from app.models.security import WorkflowTask
            wt = db.get(WorkflowTask, row.workflow_task_id)
            if wt and wt.status in ("open", "in_progress"):
                wt.status = data.status
                wt.completed_at = row.completed_at
                wt.resolution_notes = data.completion_evidence[:1000]
    row.updated_by = actor
    canonical.last_activity_at = now_utc()
    record_lifecycle_event(
        db, canonical, category="followup", event_type=f"followup_{data.status}",
        from_state=prev, to_state=data.status,
        summary=f"Follow-up {row.followup_number} {prev} -> {data.status}",
        details=data.completion_evidence, user=user, reference_code=row.followup_number,
    )
    audit.record(
        db, organization_id=organization_id, actor=user, action=f"followup_{data.status}"[:40],
        entity_type="invoice_followup", entity_id=row.id, entity_label=row.followup_number,
        summary=f"Follow-up {row.followup_number}: {prev} -> {data.status}", request=request,
    )
    db.commit()
    return _fu_out(row, canonical.tracking_number, canonical.invoice_number, canonical.vendor_name_snapshot)


def _fu_out(f: InvoiceFollowup, tnum: str, inum: str, vname: str) -> FollowupOut:
    return FollowupOut(
        id=f.id, followup_number=f.followup_number, canonical_invoice_id=f.canonical_invoice_id,
        tracking_number=tnum, invoice_number=inum, vendor_name=vname,
        followup_type=f.followup_type, title=f.title, notes=f.notes, priority=f.priority,
        assigned_user_id=f.assigned_user_id, assigned_user_name=f.assigned_user_name,
        assigned_team=f.assigned_team, due_date=f.due_date, status=f.status,
        completion_evidence=f.completion_evidence, completed_at=f.completed_at,
        created_at=f.created_at,
    )


def run_sla_sweep(db: Session, organization_id: str, user: User, request: Request | None) -> SlaSweepOut:
    """Idempotent SLA evaluation across all open invoices with duplicate-reminder prevention."""
    require_cap(user, "invoice-processing:followup-manage")
    ws = get_workspace_settings(db, organization_id)
    wk = parse_weekend_days(ws.weekend_days)
    rules = {
        r.stage_key: r
        for r in db.scalars(
            select(InvoiceSlaRule).where(
                InvoiceSlaRule.organization_id == organization_id,
                InvoiceSlaRule.is_deleted.is_(False),
                InvoiceSlaRule.is_active.is_(True),
            )
        ).all()
    }
    holidays = set(
        db.scalars(
            select(InvoiceHoliday.holiday_date).where(
                InvoiceHoliday.organization_id == organization_id,
                InvoiceHoliday.is_deleted.is_(False),
                InvoiceHoliday.is_active.is_(True),
            )
        ).all()
    )
    ts = now_utc()
    today = today_wat()
    open_invs = list(
        db.scalars(
            select(CanonicalInvoice).where(
                CanonicalInvoice.organization_id == organization_id,
                CanonicalInvoice.is_deleted.is_(False),
                CanonicalInvoice.is_closed.is_(False),
                CanonicalInvoice.intake_status.notin_(("cancelled", "rejected")),
                CanonicalInvoice.payment_status != "fully_settled",
            )
        ).all()
    )
    warnings = breaches = escalations = created = skipped = 0
    for inv in open_invs:
        sla_key = map_stage_to_sla_key(
            intake_status=inv.intake_status, idvs_status=inv.idvs_status,
            accounts_status=inv.accounts_status, epicor_status=inv.epicor_status,
            payment_status=inv.payment_status, is_closed=inv.is_closed,
        )
        if not sla_key or sla_key not in rules:
            continue
        rule = rules[sla_key]
        state, elapsed, _rem = compute_sla_state(
            stage_entered_at=inv.stage_entered_at, now_utc=ts,
            target_days=rule.target_days, warning_days=rule.warning_days,
            escalation_days=rule.escalation_days, day_basis=rule.day_basis,
            pause_on_hold=rule.pause_on_hold, is_on_hold=inv.is_on_hold,
            sla_paused_seconds=inv.sla_paused_seconds, sla_pause_started_at=inv.sla_pause_started_at,
            weekend_days=wk, holidays=holidays,
        )
        if state == "warning":
            warnings += 1
        elif state == "breached":
            breaches += 1
        elif state == "escalated":
            escalations += 1
        else:
            continue

        # Duplicate-reminder prevention: cooldown + dedupe key per (invoice, stage, state, day)
        cooldown_h = max(1, int(rule.reminder_cooldown_hours or 24))
        last_rem = ensure_utc(inv.last_sla_reminder_at)
        if (
            inv.last_sla_reminder_stage == sla_key
            and inv.escalation_state == state
            and last_rem is not None
            and (ts - last_rem) < timedelta(hours=cooldown_h)
        ):
            skipped += 1
            continue

        dedupe_key = f"sla:{inv.id}:{sla_key}:{state}:{today.isoformat()}"
        exists = db.scalar(
            select(InvoiceFollowup.id).where(
                InvoiceFollowup.organization_id == organization_id,
                InvoiceFollowup.dedupe_key == dedupe_key,
                InvoiceFollowup.status.in_(("open", "in_progress")),
            )
        )
        if exists is not None:
            skipped += 1
            continue

        inv.escalation_state = state
        inv.last_sla_reminder_at = ts
        inv.last_sla_reminder_stage = sla_key
        fnum = next_code(db, InvoiceFollowup, InvoiceFollowup.followup_number, organization_id, f"FUP-{today.year}", 4)
        prio = "critical" if state == "escalated" else ("high" if state == "breached" else "normal")
        db.add(
            InvoiceFollowup(
                organization_id=organization_id,
                followup_number=fnum,
                canonical_invoice_id=inv.id,
                followup_type="sla_reminder",
                title=f"SLA {state}: {rule.label} ({elapsed}d / {rule.target_days}d target)",
                notes=f"Automated SLA reminder for {inv.tracking_number} ({inv.vendor_name_snapshot}).",
                priority=prio,
                assigned_user_id=inv.assigned_user_id or inv.coordinator_user_id,
                assigned_user_name=inv.assigned_user_name or inv.coordinator_name,
                due_date=today,
                status="open",
                dedupe_key=dedupe_key,
                last_reminded_at=ts,
                created_by="SLA Monitor",
                updated_by="SLA Monitor",
            )
        )
        # Notify assignee & escalation holders on escalation
        recipients: list[User] = []
        if inv.assigned_user_id:
            u = db.get(User, inv.assigned_user_id)
            if u and u.is_active:
                recipients.append(u)
        if state == "escalated" and rule.escalate_to_permission:
            recipients.extend(workflow.permission_holders(db, organization_id, rule.escalate_to_permission))
        if recipients:
            workflow.notify(
                db, organization_id=organization_id, recipients=recipients,
                title=f"Invoice SLA {state}: {inv.tracking_number}",
                message=f"{rule.label} has reached {elapsed} {rule.day_basis} day(s) (target {rule.target_days}).",
                severity="error" if state == "escalated" else ("warning" if state == "breached" else "info"),
                action_path=f"/invoice-processing/canonical/{inv.id}",
                actor=user, entity_type="invoice_record", entity_id=inv.id,
            )
        created += 1

    audit.record(
        db, organization_id=organization_id, actor=user, action="sla_sweep",
        entity_type="invoice_sla_rule", entity_label="SLA evaluation",
        summary=f"Evaluated {len(open_invs)} invoices: {warnings} warn, {breaches} breach, {escalations} escalated, {created} reminders created",
        request=request,
    )
    db.commit()
    return SlaSweepOut(
        evaluated_invoices=len(open_invs), warnings=warnings, breaches=breaches,
        escalations=escalations, reminders_created=created, reminders_skipped_dedupe=skipped,
    )


def my_pending_actions(db: Session, organization_id: str, user: User) -> MyPendingActionsOut:
    require_cap(user, "invoice-processing:read")
    inv_rows = list(
        db.scalars(
            select(CanonicalInvoice)
            .where(
                CanonicalInvoice.organization_id == organization_id,
                CanonicalInvoice.is_deleted.is_(False),
                CanonicalInvoice.is_closed.is_(False),
                CanonicalInvoice.intake_status.notin_(("cancelled", "rejected")),
                or_(CanonicalInvoice.assigned_user_id == user.id, CanonicalInvoice.coordinator_user_id == user.id),
            )
            .order_by(asc(CanonicalInvoice.next_follow_up_date), desc(CanonicalInvoice.last_activity_at))
            .limit(100)
        ).all()
    )
    followups = [
        f for f in list_followups(db, organization_id, user, mine_only=True)
        if f.status in ("open", "in_progress")
    ]
    exc_rows = [
        _exc_out(e, tnum, inum, vname)
        for e, tnum, inum, vname in db.execute(
            select(InvoiceException, CanonicalInvoice.tracking_number, CanonicalInvoice.invoice_number, CanonicalInvoice.vendor_name_snapshot)
            .join(CanonicalInvoice, CanonicalInvoice.id == InvoiceException.canonical_invoice_id)
            .where(
                InvoiceException.organization_id == organization_id,
                InvoiceException.assigned_user_id == user.id,
                InvoiceException.status.in_(("open", "under_investigation")),
                InvoiceException.is_deleted.is_(False),
            )
            .order_by(desc(InvoiceException.created_at))
            .limit(100)
        ).all()
    ]
    return MyPendingActionsOut(
        assigned_invoices=batch_build_summaries(db, organization_id, inv_rows),
        open_followups=followups,
        assigned_exceptions=exc_rows,
    )


# ---------------------------------------------------------------------------
# Control Centre Dashboard, Ageing Analysis & Reports / Analytics
# ---------------------------------------------------------------------------


def control_centre_dashboard(db: Session, organization_id: str, user: User) -> ControlCentreOut:
    """Operational Control Centre using distinct canonical invoice identities & per-currency totals."""
    require_cap(user, "invoice-processing:read")
    ws = get_workspace_settings(db, organization_id)
    ts = now_utc()
    today = today_wat()
    stale_cutoff = ts - timedelta(days=int(ws.stale_update_days or 14))

    rows = list(
        db.scalars(
            select(CanonicalInvoice).where(
                CanonicalInvoice.organization_id == organization_id,
                CanonicalInvoice.is_deleted.is_(False),
            )
        ).all()
    )
    ids = [r.id for r in rows]
    bal_map, _ = compute_invoice_currency_balances(db, organization_id, ids)

    open_dispute_invs = set(
        db.scalars(
            select(InvoiceException.canonical_invoice_id).where(
                InvoiceException.organization_id == organization_id,
                InvoiceException.canonical_invoice_id.in_(ids),
                InvoiceException.is_deleted.is_(False),
                InvoiceException.status.in_(("open", "under_investigation")),
                InvoiceException.category != "hold",
            )
        ).all()
    ) if ids else set()

    open_fu_invs = set(
        db.scalars(
            select(InvoiceFollowup.canonical_invoice_id).where(
                InvoiceFollowup.organization_id == organization_id,
                InvoiceFollowup.canonical_invoice_id.in_(ids),
                InvoiceFollowup.is_deleted.is_(False),
                InvoiceFollowup.status.in_(("open", "in_progress")),
            )
        ).all()
    ) if ids else set()

    k = defaultdict(int)
    stage_days: dict[str, list[int]] = defaultdict(list)
    ccy_tot: dict[str, dict[str, Any]] = {}

    for r in rows:
        k["total_received"] += 1
        if is_active_inbox(r.intake_status, r.is_deleted):
            k["active_inbox"] += 1
        if r.intake_status in ("received", "screening_pending"):
            k["awaiting_screening"] += 1
        if r.intake_status == "missing_documents":
            k["missing_documents"] += 1
        if r.intake_status == "ready_for_idvs" and r.idvs_status == "not_created":
            k["ready_for_idvs"] += 1
        if r.idvs_status == "draft":
            k["idvs_drafts"] += 1
        if r.idvs_status in ("under_checking", "under_verification", "under_approval"):
            k["idvs_awaiting_approval"] += 1
        if r.idvs_status == "approved" and r.accounts_status == "not_submitted" and not r.is_closed:
            k["invoices_approved"] += 1
        if r.accounts_status in ("submitted", "acknowledged") and r.epicor_status == "not_registered":
            k["with_accounts"] += 1
        if r.accounts_status in ("submitted", "acknowledged") and r.epicor_status == "not_registered":
            k["pending_epicor_registration"] += 1
        if r.epicor_status in ("registered", "pending_approval"):
            k["pending_epicor_approval"] += 1
        if (r.epicor_status == "approved" or r.accounts_status == "processing_completed") and r.payment_status in ("unpaid", "unknown_unreconciled") and not r.is_closed:
            k["awaiting_payment"] += 1
        if r.payment_status == "partially_settled":
            k["partially_settled"] += 1
        if r.payment_status == "fully_settled":
            k["fully_settled"] += 1
        if r.is_closed:
            k["closed_invoices"] += 1
        if r.is_on_hold:
            k["on_hold"] += 1
        if r.id in open_dispute_invs:
            k["open_disputes"] += 1
        if r.reconciliation_status in ("mismatch", "requires_review"):
            k["reconciliation_mismatches"] += 1
        if r.id in open_fu_invs or (r.next_follow_up_date is not None and r.next_follow_up_date <= today and not r.is_closed):
            k["requiring_followup"] += 1
        last_act = ensure_utc(r.last_activity_at) or ts
        if not r.is_closed and r.intake_status not in ("cancelled", "rejected") and r.payment_status != "fully_settled" and last_act < stale_cutoff:
            k["stale_without_update"] += 1
        if r.legacy_paid_unreconciled:
            k["legacy_paid_unreconciled"] += 1

        stage = derive_lifecycle_stage(
            intake_status=r.intake_status, idvs_status=r.idvs_status,
            accounts_status=r.accounts_status, epicor_status=r.epicor_status,
            payment_status=r.payment_status, is_closed=r.is_closed,
        )
        entered = ensure_utc(r.stage_entered_at) or ts
        stage_days[stage].append(max(0, (ts - entered).days))

        if r.intake_status in ("cancelled", "rejected"):
            continue
        due_st, _ = derive_due_status(
            due_date=r.due_date, due_date_confirmed=r.due_date_confirmed,
            payment_status=r.payment_status, intake_status=r.intake_status,
            is_closed=r.is_closed, as_of=today, due_soon_days=ws.due_soon_days,
        )
        for b in bal_map.get(r.id, []):
            entry = ccy_tot.setdefault(
                b.currency_code,
                {"ids": set(), "ob": ZERO, "paid": ZERO, "adj": ZERO, "out": ZERO, "od": ZERO, "od_ids": set()},
            )
            entry["ids"].add(r.id)
            entry["ob"] = q(entry["ob"] + b.obligation_amount)
            entry["paid"] = q(entry["paid"] + b.verified_paid_amount)
            entry["adj"] = q(entry["adj"] + b.approved_adjustments)
            entry["out"] = q(entry["out"] + b.outstanding_amount)
            if due_st == "overdue" and b.outstanding_amount > ZERO:
                entry["od"] = q(entry["od"] + b.outstanding_amount)
                entry["od_ids"].add(r.id)

    exposure = [
        CurrencyAmountRowOut(
            currency_code=ccy,
            invoice_count=len(v["ids"]),
            total_obligation=v["ob"],
            total_paid=v["paid"],
            total_adjustments=v["adj"],
            total_outstanding=v["out"],
            total_overdue=v["od"],
            overdue_count=len(v["od_ids"]),
        )
        for ccy, v in sorted(ccy_tot.items())
    ]
    by_stage = [
        StageCountOut(
            stage=st,
            label=STAGE_LABELS.get(st, st),
            count=len(days_list),
            avg_days_in_stage=q(Decimal(sum(days_list)) / Decimal(len(days_list))) if days_list else ZERO,
        )
        for st in STAGE_LABELS
        if (days_list := stage_days.get(st))
    ]

    return ControlCentreOut(
        as_of=today,
        total_received=k["total_received"],
        active_inbox=k["active_inbox"],
        awaiting_screening=k["awaiting_screening"],
        missing_documents=k["missing_documents"],
        ready_for_idvs=k["ready_for_idvs"],
        idvs_drafts=k["idvs_drafts"],
        idvs_awaiting_approval=k["idvs_awaiting_approval"],
        invoices_approved=k["invoices_approved"],
        with_accounts=k["with_accounts"],
        pending_epicor_registration=k["pending_epicor_registration"],
        pending_epicor_approval=k["pending_epicor_approval"],
        awaiting_payment=k["awaiting_payment"],
        partially_settled=k["partially_settled"],
        fully_settled=k["fully_settled"],
        closed_invoices=k["closed_invoices"],
        on_hold=k["on_hold"],
        open_disputes=k["open_disputes"],
        reconciliation_mismatches=k["reconciliation_mismatches"],
        requiring_followup=k["requiring_followup"],
        stale_without_update=k["stale_without_update"],
        legacy_paid_unreconciled=k["legacy_paid_unreconciled"],
        currency_exposure=exposure,
        by_stage=by_stage,
        stale_update_days=ws.stale_update_days,
        due_soon_days=ws.due_soon_days,
        reporting_currency=ws.reporting_currency,
        fx_policy_note=ws.fx_policy_note or "Balances are reported strictly per native currency; distinct currencies are never summed directly.",
    )


def ageing_analysis(
    db: Session,
    organization_id: str,
    user: User,
    *,
    basis: str = "due_date",
    currency_code: str = "",
    open_only: bool = True,
) -> AgeingAnalysisOut:
    """Distinct 5-basis ageing analysis keeping ``due_date_unknown`` separate from ``not_due``."""
    require_cap(user, "invoice-processing:read")
    if basis not in AGEING_BASES:
        raise HTTPException(422, f"Invalid ageing basis. Choose one of: {', '.join(AGEING_BASES)}")
    ws = get_workspace_settings(db, organization_id)
    today = today_wat()
    stmt = select(CanonicalInvoice).where(
        CanonicalInvoice.organization_id == organization_id,
        CanonicalInvoice.is_deleted.is_(False),
        CanonicalInvoice.intake_status.notin_(("cancelled", "rejected")),
    )
    if open_only:
        stmt = stmt.where(CanonicalInvoice.is_closed.is_(False), CanonicalInvoice.payment_status != "fully_settled")
    rows = list(db.scalars(stmt).all())
    ids = [r.id for r in rows]
    bal_map, _ = compute_invoice_currency_balances(db, organization_id, ids)

    avail = sorted({
        *(r.currency_code for r in rows if r.currency_code),
        *(b.currency_code for bl in bal_map.values() for b in bl),
    })
    selected_ccy = currency_code.upper() if currency_code else (avail[0] if avail else "")

    bucket_order = (
        ["due_date_unknown", "not_due", "1-15", "16-30", "31-60", "61-90", "90+"]
        if basis == "due_date"
        else ["unknown", "0", "1-15", "16-30", "31-60", "61-90", "90+"]
    )
    b_agg = {b: {"cnt": 0, "out": ZERO, "orig": ZERO} for b in bucket_order}
    items: list[AgeingItemOut] = []

    for r in rows:
        bal = next((b for b in bal_map.get(r.id, []) if b.currency_code == selected_ccy), None)
        if selected_ccy and bal is None and r.currency_code != selected_ccy:
            continue
        out_amt = bal.outstanding_amount if bal else ZERO
        orig_amt = q(r.original_amount) if (r.original_amount is not None and (not selected_ccy or r.currency_code == selected_ccy)) else ZERO

        ref_dt: date | None = None
        age_days: int | None = None
        if basis == "receipt_date":
            ref_dt = r.receipt_date
        elif basis == "stage_entry":
            ent = ensure_utc(r.stage_entered_at)
            ref_dt = ent.date() if ent else None
        elif basis == "submission_date":
            ref_dt = r.accounts_first_submitted_date
        elif basis == "last_update":
            la = ensure_utc(r.last_activity_at)
            ref_dt = la.date() if la else None
        elif basis == "due_date":
            ref_dt = r.due_date if r.due_date_confirmed else None

        if ref_dt is not None:
            age_days = (today - ref_dt).days
        bkt = bucket_age(age_days, basis=basis)
        b_agg.setdefault(bkt, {"cnt": 0, "out": ZERO, "orig": ZERO})
        b_agg[bkt]["cnt"] += 1
        b_agg[bkt]["out"] = q(b_agg[bkt]["out"] + out_amt)
        b_agg[bkt]["orig"] = q(b_agg[bkt]["orig"] + orig_amt)

        due_st, _ = derive_due_status(
            due_date=r.due_date, due_date_confirmed=r.due_date_confirmed,
            payment_status=r.payment_status, intake_status=r.intake_status,
            is_closed=r.is_closed, as_of=today, due_soon_days=ws.due_soon_days,
        )
        stage = derive_lifecycle_stage(
            intake_status=r.intake_status, idvs_status=r.idvs_status,
            accounts_status=r.accounts_status, epicor_status=r.epicor_status,
            payment_status=r.payment_status, is_closed=r.is_closed,
        )
        items.append(
            AgeingItemOut(
                canonical_invoice_id=r.id, tracking_number=r.tracking_number,
                invoice_number=r.invoice_number, vendor_name=r.vendor_name_snapshot,
                currency_code=selected_ccy or r.currency_code, reference_date=ref_dt,
                age_days=age_days, bucket=bkt, lifecycle_stage=stage, due_status=due_st,
                is_on_hold=r.is_on_hold, outstanding_amount=out_amt,
                original_amount=r.original_amount,
            )
        )

    return AgeingAnalysisOut(
        as_of=today,
        basis=basis,
        currency_code=selected_ccy,
        available_currencies=avail,
        buckets=[
            AgeingBucketOut(bucket=b, invoice_count=b_agg[b]["cnt"], outstanding_amount=b_agg[b]["out"], original_amount=b_agg[b]["orig"])
            for b in bucket_order
        ],
        items=sorted(items, key=lambda x: (x.age_days is None, -(x.age_days or 0))),
    )


def reports_analytics(
    db: Session,
    organization_id: str,
    user: User,
    *,
    currency_code: str = "",
) -> AnalyticsOut:
    """Trends, turnaround durations, bottlenecks & per-currency exposure without double-counting."""
    require_cap(user, "invoice-processing:read")
    ts = now_utc()
    rows = list(
        db.scalars(
            select(CanonicalInvoice).where(
                CanonicalInvoice.organization_id == organization_id,
                CanonicalInvoice.is_deleted.is_(False),
                CanonicalInvoice.intake_status.notin_(("cancelled", "rejected")),
            )
        ).all()
    )
    ids = [r.id for r in rows]
    bal_map, last_pay_map = compute_invoice_currency_balances(db, organization_id, ids)

    avail = sorted({
        *(r.currency_code for r in rows if r.currency_code),
        *(b.currency_code for bl in bal_map.values() for b in bl),
    })
    selected_ccy = currency_code.upper() if currency_code else (avail[0] if avail else "")

    idvs_rows = db.execute(
        select(
            Invoice.canonical_invoice_id, Invoice.created_at, Invoice.approval_completed_at,
            Invoice.verified_total, Invoice.currency_code,
        ).where(
            Invoice.organization_id == organization_id,
            Invoice.canonical_invoice_id.in_(ids),
            Invoice.is_active_idvs.is_(True),
            Invoice.is_deleted.is_(False),
        )
    ).all() if ids else []
    idvs_by_cid = {r[0]: r for r in idvs_rows if r[0]}

    # Operational allocations (split fractions per invoice to avoid double-counting multi-well invoices)
    op_rows = list(
        db.scalars(
            select(InvoiceOperationalAllocation).where(
                InvoiceOperationalAllocation.organization_id == organization_id,
                InvoiceOperationalAllocation.canonical_invoice_id.in_(ids),
            )
        ).all()
    ) if ids else []
    op_by_cid: dict[str, list[InvoiceOperationalAllocation]] = defaultdict(list)
    for a in op_rows:
        op_by_cid[a.canonical_invoice_id].append(a)

    block_rows = {b.id: b for b in db.scalars(select(Block).where(Block.organization_id == organization_id)).all()}
    block_cat = {
        s.block_id: s.category
        for s in db.scalars(select(InvoiceBlockSetting).where(InvoiceBlockSetting.organization_id == organization_id)).all()
    }
    rig_rows = {r.id: r for r in db.scalars(select(Rig).where(Rig.organization_id == organization_id)).all()}
    well_rows = {w.id: w for w in db.scalars(select(Well).where(Well.organization_id == organization_id)).all()}

    trends_map: dict[str, dict[str, int]] = defaultdict(lambda: {"rec": 0, "idvs": 0, "app": 0, "set": 0})
    ta_samples: dict[str, list[int]] = defaultdict(list)
    stage_days: dict[str, list[int]] = defaultdict(list)

    def new_bucket() -> dict[str, Any]:
        return {"ids": set(), "code": "", "name": "", "cat": "", "orig": ZERO, "ver": ZERO, "ob": ZERO, "paid": ZERO, "out": ZERO}

    exp_vendor: dict[str, dict[str, Any]] = defaultdict(new_bucket)
    exp_well: dict[str, dict[str, Any]] = defaultdict(new_bucket)
    exp_rig: dict[str, dict[str, Any]] = defaultdict(new_bucket)
    exp_block: dict[str, dict[str, Any]] = defaultdict(new_bucket)
    exp_order: dict[str, dict[str, Any]] = defaultdict(new_bucket)
    exp_cat: dict[str, dict[str, Any]] = defaultdict(new_bucket)

    def add_exp(target: dict[str, dict[str, Any]], key: str, code: str, name: str, inv_id: str, frac: Decimal, orig: Decimal, ver: Decimal, ob: Decimal, paid: Decimal, out: Decimal, cat: str = "") -> None:
        b = target[key]
        b["code"] = code
        b["name"] = name
        if cat:
            b["cat"] = cat
        b["ids"].add(inv_id)
        b["orig"] = q(b["orig"] + q(orig * frac))
        b["ver"] = q(b["ver"] + q(ver * frac))
        b["ob"] = q(b["ob"] + q(ob * frac))
        b["paid"] = q(b["paid"] + q(paid * frac))
        b["out"] = q(b["out"] + q(out * frac))

    for r in rows:
        if r.receipt_date:
            trends_map[r.receipt_date.strftime("%Y-%m")]["rec"] += 1
        idvs = idvs_by_cid.get(r.id)
        if idvs and idvs[1]:
            idvs_dt = ensure_utc(idvs[1])
            if idvs_dt:
                trends_map[idvs_dt.strftime("%Y-%m")]["idvs"] += 1
                if r.receipt_date:
                    ta_samples["idvs_prep"].append(max(0, (idvs_dt.date() - r.receipt_date).days))
        if idvs and idvs[2]:
            app_dt = ensure_utc(idvs[2])
            if app_dt:
                trends_map[app_dt.strftime("%Y-%m")]["app"] += 1
                idvs_dt = ensure_utc(idvs[1])
                if idvs_dt:
                    ta_samples["idvs_approval"].append(max(0, (app_dt.date() - idvs_dt.date()).days))
        if r.accounts_first_submitted_date and r.epicor_registered_date:
            ta_samples["accounts_processing"].append(max(0, (r.epicor_registered_date - r.accounts_first_submitted_date).days))
        if r.epicor_registered_date and r.epicor_approved_date:
            ta_samples["epicor_processing"].append(max(0, (r.epicor_approved_date - r.epicor_registered_date).days))
        lp = last_pay_map.get(r.id)
        if r.payment_status == "fully_settled" and lp:
            trends_map[lp.strftime("%Y-%m")]["set"] += 1
            if r.receipt_date:
                ta_samples["end_to_end"].append(max(0, (lp - r.receipt_date).days))

        stage = derive_lifecycle_stage(
            intake_status=r.intake_status, idvs_status=r.idvs_status,
            accounts_status=r.accounts_status, epicor_status=r.epicor_status,
            payment_status=r.payment_status, is_closed=r.is_closed,
        )
        ent = ensure_utc(r.stage_entered_at) or ts
        stage_days[stage].append(max(0, (ts - ent).days))

        if not selected_ccy:
            continue
        bal = next((b for b in bal_map.get(r.id, []) if b.currency_code == selected_ccy), None)
        orig = q(r.original_amount) if (r.original_amount is not None and r.currency_code == selected_ccy) else ZERO
        ver = q(idvs[3]) if (idvs and idvs[3] is not None and idvs[4] == selected_ccy) else ZERO
        ob = bal.obligation_amount if bal else ZERO
        paid = bal.verified_paid_amount if bal else ZERO
        out = bal.outstanding_amount if bal else ZERO
        if bal is None and r.currency_code != selected_ccy and not (idvs and idvs[4] == selected_ccy):
            continue

        add_exp(exp_vendor, r.vendor_id or "unassigned", r.vendor_code_snapshot or "—", r.vendor_name_snapshot or "Unassigned Vendor", r.id, Decimal("1"), orig, ver, ob, paid, out)
        add_exp(exp_order, r.order_id or "no_po", r.order_number_snapshot or "—", r.order_number_snapshot or "No PO/SO", r.id, Decimal("1"), orig, ver, ob, paid, out)
        add_exp(exp_cat, r.service_category or "uncategorized", "", r.service_category or "Uncategorized", r.id, Decimal("1"), orig, ver, ob, paid, out)

        allocs = op_by_cid.get(r.id)
        if allocs:
            for a in allocs:
                frac = q(a.allocation_percent) / HUNDRED
                w = well_rows.get(a.well_id) if a.well_id else None
                rg = rig_rows.get(a.rig_id) if a.rig_id else None
                bl = block_rows.get(a.block_id) if a.block_id else None
                if w:
                    add_exp(exp_well, w.id, w.well_code, w.well_name, r.id, frac, orig, ver, ob, paid, out)
                if rg:
                    add_exp(exp_rig, rg.id, rg.rig_code, rg.rig_name, r.id, frac, orig, ver, ob, paid, out)
                if bl:
                    add_exp(exp_block, bl.id, bl.block_code, bl.block_name, r.id, frac, orig, ver, ob, paid, out, block_cat.get(bl.id, "unspecified"))
        else:
            w = well_rows.get(r.well_id) if r.well_id else None
            rg = rig_rows.get(r.rig_id) if r.rig_id else None
            bl = block_rows.get(r.block_id) if r.block_id else None
            add_exp(exp_well, w.id if w else "unassigned", w.well_code if w else "—", w.well_name if w else "Unassigned Well", r.id, Decimal("1"), orig, ver, ob, paid, out)
            add_exp(exp_rig, rg.id if rg else "unassigned", rg.rig_code if rg else "—", rg.rig_name if rg else "Unassigned Rig", r.id, Decimal("1"), orig, ver, ob, paid, out)
            add_exp(exp_block, bl.id if bl else "unassigned", bl.block_code if bl else "—", bl.block_name if bl else "Unassigned Block", r.id, Decimal("1"), orig, ver, ob, paid, out, block_cat.get(bl.id, "unspecified") if bl else "")

    def fmt_exp(d: dict[str, dict[str, Any]]) -> list[ExposureRowOut]:
        return sorted(
            [
                ExposureRowOut(
                    dimension_id=k, dimension_code=v["code"], dimension_name=v["name"], category=v["cat"],
                    currency_code=selected_ccy, invoice_count=len(v["ids"]),
                    original_amount=v["orig"], verified_amount=v["ver"], obligation_amount=v["ob"],
                    verified_paid_amount=v["paid"], outstanding_amount=v["out"],
                )
                for k, v in d.items()
            ],
            key=lambda x: (-x.outstanding_amount, -x.original_amount, x.dimension_name),
        )

    ta_meta = [
        ("idvs_prep", "Receipt -> IDVS Creation"),
        ("idvs_approval", "IDVS Creation -> Digital Approval"),
        ("accounts_processing", "Accounts Submission -> Epicor Registration"),
        ("epicor_processing", "Epicor Registration -> Epicor Approval"),
        ("end_to_end", "Receipt -> Full Settlement"),
    ]
    turnarounds = [
        TurnaroundMetricOut(
            metric=m, label=lbl, sample_count=len(s := ta_samples.get(m, [])),
            avg_days=q(Decimal(sum(s)) / Decimal(len(s))) if s else None,
            min_days=min(s) if s else None,
            max_days=max(s) if s else None,
        )
        for m, lbl in ta_meta
    ]

    return AnalyticsOut(
        currency_code=selected_ccy,
        available_currencies=avail,
        metric_note=(
            "All monetary figures are strictly in the selected native currency. Original invoice amount, "
            "IDVS verified amount, settlement obligation, verified payments and outstanding balance are "
            "displayed separately and must never be summed together. Multi-well/rig/block invoices are "
            "weighted by their validated 100% operational allocation splits to prevent double-counting."
        ),
        trends=[
            TrendPointOut(period=p, received_count=v["rec"], idvs_created_count=v["idvs"], approved_count=v["app"], settled_count=v["set"])
            for p, v in sorted(trends_map.items())
        ],
        turnarounds=turnarounds,
        bottlenecks=[
            StageCountOut(
                stage=st, label=STAGE_LABELS.get(st, st), count=len(dl),
                avg_days_in_stage=q(Decimal(sum(dl)) / Decimal(len(dl))),
            )
            for st in STAGE_LABELS
            if st not in ("closed", "settled", "cancelled", "rejected") and (dl := stage_days.get(st))
        ],
        by_vendor=fmt_exp(exp_vendor),
        by_well=fmt_exp(exp_well),
        by_rig=fmt_exp(exp_rig),
        by_block=fmt_exp(exp_block),
        by_order=fmt_exp(exp_order),
        by_service_category=fmt_exp(exp_cat),
    )
