"""Sequence codes: link a daily-report line to a programme activity.

Lead and lag are computed per sequence code, never from the wording of a narrative.
Every line of a baseline programme carries a ``sequence_no``; a daily-report line
opts in by carrying that code. The hours of all the lines sharing a code are summed
across the baseline's whole scope and compared with the programme's planned hours
for the code:

    variance (hours) = planned − Σ actual     positive = lead, negative = lag
    variance (days)  = variance (hours) / 24

**Only a closed code carries that verdict.** A plan of 100 h with 12 h logged is not
88 hours early — it is in progress, and the difference is the work still owed. A code
nobody has touched is not started, not "on plan". Hours against no code are Unplanned
Activity: they raise actual hours while planned hours stay put, so they can only
produce lag. A planned activity that will never be done is skipped, and its hours are
reported once as saved.

The arithmetic itself lives in ``app.domain.operations.sequence``. This module is the
write side around it: it validates, previews, applies, records one audit entry per
action, and asks the reports service to recompute the comparison for the baseline.

The bulk actions here apply one explicit instruction to many lines. Preview never
writes. Apply writes only editable reports, refreshes the comparison arithmetic
through the baseline recompute, marks the touched lines ``edited`` and records one
audit entry.
"""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import require
from app.core.precision import rounded
from app.domain.operations import sequence
from app.domain.operations.durations import utc
from app.models import User
from app.models.operations import (
    OpsActivityBlock,
    OpsActivityBlockCode,
    OpsDailyReport,
    OpsPlanItem,
    OpsPlanVersion,
)
from app.services.audit import record as audit_record
from app.services.operations import reports as reports_svc
from app.services.operations import sequence_policy
from app.services.operations.plans import active_plan as _active_plan

EDITABLE = ("draft", "in_review", "rejected")


def active_plan_for_scope(db, organization_id, well_id, scope):
    """Compatibility alias for the active timeline lookup (well + scope)."""
    return _active_plan(db, organization_id, well_id, scope)


def _actor(user: User) -> str:
    return user.email or user.full_name or str(user.id)


def _baseline_for_report(db: Session, report: OpsDailyReport) -> OpsPlanVersion | None:
    return reports_svc._baseline_for(db, report)


def _baseline_for_plan(db: Session, organization_id: str, plan_id: str) -> OpsPlanVersion:
    baseline = db.scalar(
        select(OpsPlanVersion).where(
            OpsPlanVersion.id == plan_id,
            OpsPlanVersion.organization_id == organization_id,
            OpsPlanVersion.is_deleted.is_(False),
        )
    )
    if baseline is None:
        raise HTTPException(404, "Timeline not found.")
    return baseline


def _hours(value) -> Decimal | None:
    return reports_svc._as_decimal(value)


def _ledger(
    db: Session,
    baseline: OpsPlanVersion,
    *,
    confirmed_only: bool = True,
    on_report_id: str | None = None,
) -> sequence.Ledger:
    """The ledger on this baseline, with the report whose budget is being previewed.

    ``on_report_id`` only splits the sum it returns (``held_hours``); it changes no
    arithmetic, so a preview and a saved figure cannot disagree. It is forwarded rather
    than re-implemented here so there is one place a ledger is built.
    """
    return reports_svc._ledger(
        db, baseline, confirmed_only=confirmed_only, on_report_id=on_report_id
    )


def _policy_out(policy: sequence.Policy) -> dict:
    return {
        "uncoded": policy.uncoded,
        "npt": policy.npt,
        "skipped_credit": policy.skipped_credit,
        "auto_close_tolerance_pct": policy.auto_close_tolerance_pct,
        "auto_close": policy.auto_close,
        "auto_confirm_overrun": policy.auto_confirm_overrun,
        "lag_provenance": policy.lag_provenance,
    }


def _budget_out(row: sequence.CodeRow, left_after=None) -> dict:
    """The five numbers the assignment picker prints, per code (§4.2).

    ``left_before`` is the code's own balance — planned minus every confirmed hour
    already logged against it across the whole scope — and ``left_after`` is what the
    line being assigned would leave behind (passed in by the caller, which knows the
    line's hours). Nothing here is a verdict: an open code's balance is hours still
    owed, not hours of lead.
    """
    return {
        "planned_hours": row.planned_hours,
        "logged_hours": row.actual_hours,
        "left_before": row.balance_hours,
        "left_after": left_after,
        "overrun_hours": row.overrun_hours,
        "slow_progress_hours": row.slow_progress_hours,
        "open": row.state in (sequence.NOT_STARTED, sequence.IN_PROGRESS, sequence.OVERRUN_OPEN),
        "closed": row.state == sequence.COMPLETE,
        "skipped": row.state == sequence.SKIPPED,
    }


def _code_out(row: sequence.CodeRow) -> dict:
    return {
        "sequence_no": row.sequence_no,
        "description": (row.description or "")[:500],
        "planned_hours": row.planned_hours,
        "target_depth_m": row.target_depth_m,
        "cum_planned_days": row.saved_cum_days,
        "item_id": row.item_id,
        "state": row.state,
        "remaining_hours": row.remaining_hours,
        "actual_hours": row.actual_hours,
        "is_skipped": row.state == sequence.SKIPPED,
        "closed": row.state == sequence.COMPLETE,
        "effective_cum_days": row.effective_cum_days,
        # --- the budget that carries forward (§3.2) ---
        "left_hours": row.balance_hours,
        "left_after_hours": None,  # per line; see ``budget()``
        "overrun_hours": row.overrun_hours,
        "slow_progress_hours": row.slow_progress_hours,
        "held_hours": row.held_hours,
        "auto_confirmed": row.auto_confirmed,
        "skip_disposition": row.skip_disposition,
        "selection_hours": None,  # B1: filled by ``report_codes`` when a selection is named
        "skip_credit": bool(getattr(row, "skip_credit", False)),
    }


def _resolve_item(db: Session, baseline: OpsPlanVersion, item_id: str | None, sequence_no: int | None) -> OpsPlanItem:
    """Find the programme row a request names, by identity first.

    ``item_id`` is the identity and is preferred. ``sequence_no`` stays for a code
    typed from a printed programme and is resolved **on this baseline only** — a
    code is never carried across wells, scopes or versions.
    """
    if item_id:
        item = db.scalar(
            select(OpsPlanItem).where(
                OpsPlanItem.id == item_id,
                OpsPlanItem.organization_id == baseline.organization_id,
                OpsPlanItem.plan_version_id == baseline.id,
            )
        )
        if item is None:
            raise HTTPException(422, "That sequence code is not a line of this well's baseline programme.")
        return item
    if sequence_no is None:
        raise HTTPException(422, "Choose the programme activity to code these lines against.")
    item = db.scalar(
        select(OpsPlanItem).where(
            OpsPlanItem.organization_id == baseline.organization_id,
            OpsPlanItem.plan_version_id == baseline.id,
            OpsPlanItem.sequence_no == sequence_no,
        )
    )
    if item is None:
        raise HTTPException(
            422, f"Sequence code {sequence_no} is not a line of this well's baseline programme."
        )
    return item


def _selection_hours(db: Session, organization_id: str, report_id: str, block_ids: list[str]) -> Decimal | None:
    """The hours the named selection carries (B1).

    Deliberately tolerant: any block that cannot be read is skipped rather than
    killing the read, because the picker prints from this and a screen must never
    die on a stale selection. The write path still refuses what it cannot lock.
    """
    wanted = [b for b in dict.fromkeys(block_ids or []) if b]
    if not wanted:
        return None
    blocks = list(
        db.scalars(
            select(OpsActivityBlock).where(
                OpsActivityBlock.organization_id == organization_id,
                OpsActivityBlock.report_id == report_id,
                OpsActivityBlock.is_deleted.is_(False),
                OpsActivityBlock.id.in_(wanted),
            )
        )
    )
    if not blocks:
        return None
    total = Decimal(0)
    for block in blocks:
        total += reports_svc._line_contribution(block) or Decimal(0)
    return sequence.rounded(total)


def report_codes(db: Session, organization_id: str, report_id: str, block_ids: list[str] | None = None) -> dict:
    """The programme a report is compared against, and its linkable codes.

    When the caller names a selection (``block_ids``), every code also returns
    ``selection_hours`` and ``left_after`` — the five numbers the assignment page
    prints per row — so the picker needs no second round-trip to answer "does this
    line fit?" (B1). Never guessed: hours come from the same contribution the
    ledger sums.
    """
    report = reports_svc.get_report(db, organization_id, report_id)
    baseline = _baseline_for_report(db, report)
    if baseline is None:
        return {
            "plan_version_id": None,
            "plan_label": "",
            "plan_status": "",
            "basis": "no active programme",
            "codes": [],
            "policy": None,
        }
    # One ledger, read once: the codes carry their budget (planned − logged, left,
    # overrun), their SP hours and the hours this report already holds on them.
    ledger = reports_svc._ledger(db, baseline, on_report_id=report.id)
    inclusive_states = {row.item_id: row.state for row in reports_svc._ledger(db, baseline, confirmed_only=False).codes}
    policy = ledger.policy
    selection = _selection_hours(db, organization_id, report.id, block_ids or [])
    targets = {item.id: item for item in db.scalars(select(OpsPlanItem).where(
        OpsPlanItem.organization_id == organization_id, OpsPlanItem.plan_version_id == baseline.id,
        OpsPlanItem.progress_target.is_not(None),
    ))} if baseline.scope == "completion" else {}
    codes = []
    for row in ledger.codes:
        out = _code_out(row)
        if row.item_id in targets:
            target = targets[row.item_id]
            out.update(progress_unit=target.progress_unit, progress_target=target.progress_target)
        out["inclusive_state"] = inclusive_states.get(row.item_id, row.state)
        if selection is not None:
            out["selection_hours"] = selection
            out["left_after_hours"] = (
                sequence.rounded(row.balance_hours - selection) if row.balance_hours is not None else None
            )
        codes.append(out)
    return {
        "plan_version_id": baseline.id,
        "plan_label": baseline.label or f"v{baseline.version_no}",
        "plan_status": baseline.status,
        "basis": f"programme {baseline.label or f'v{baseline.version_no}'}",
        "codes": codes,
        "policy": _policy_out(policy),
        "totals": _totals_out(ledger),
        "findings": [
            {"kind": f.kind, "message": f.message, "item_id": f.item_id, "severity": f.severity}
            for f in ledger.findings
        ],
        "schedule_position_days": _schedule_position(db, baseline, ledger)[0],
    }


def _scope_lead_lag_out(db: Session, baseline: OpsPlanVersion) -> dict | None:
    """Whole-scope confirmed lead/lag through the latest verified report."""
    latest = db.scalar(
        select(OpsDailyReport)
        .where(
            OpsDailyReport.organization_id == baseline.organization_id,
            OpsDailyReport.well_id == baseline.well_id,
            OpsDailyReport.scope == baseline.scope,
            OpsDailyReport.is_deleted.is_(False),
            OpsDailyReport.is_current.is_(True),
            OpsDailyReport.status.in_(reports_svc.CONFIRMED_STATUSES),
        )
        .order_by(OpsDailyReport.period_end_at.desc(), OpsDailyReport.report_date.desc())
        .limit(1)
    )
    if latest is None:
        return None
    reading, as_of = reports_svc._scope_total_lead_lag(db, latest)
    if reading is None:
        return None
    result = reading.as_dict()
    result["as_of"] = as_of.isoformat() if as_of is not None else None
    result["provisional"] = False
    return result


def sequence_summary(db: Session, organization_id: str, *, well_id: str, scope: str) -> dict:
    """The month grouped by programme activity, for the reports register (§4.4).

    One row per sequence — budget, logged, left, outcome, state — plus a row for the
    hours nobody could code and a totals strip carrying **sequence outcome and
    schedule position side by side**, because they answer different questions and the
    register used to print neither.

    Read-only and additive: it never writes, and the flat register stays the export
    surface. Figures come from the same ledger the report and the programme use, so a
    month cannot read differently in two places.
    """
    from app.services.operations import reports as reports_svc

    baseline = reports_svc.active_plan(db, organization_id, well_id, scope)
    if baseline is None:
        return {
            "plan_version_id": None,
            "plan_label": "",
            "plan_status": "",
            "codes": [],
            "unplanned": None,
            "totals": None,
            "policy": None,
            "schedule_position_days": None,
            "schedule_position_basis": "",
            "lead_lag": None,
            "message": "No baseline programme is active for this well and scope.",
        }
    ledger = reports_svc._ledger(db, baseline)
    policy = sequence_policy.policy_for(db, organization_id)
    totals = ledger.totals
    unplanned = None
    if ledger.unplanned is not None:
        row = ledger.unplanned
        unplanned = {
            "line_count": row.line_count,
            "actual_hours": float(row.actual_hours) if row.actual_hours is not None else None,
            "npt_hours": float(row.npt_hours) if row.npt_hours is not None else None,
            "upa_hours": float(row.upa_hours) if row.upa_hours is not None else None,
            "sp_hours": float(row.sp_hours) if row.sp_hours is not None else None,
        }
    position, position_basis = _schedule_position(db, baseline, ledger)
    if ledger.totals.realised_variance_days is not None:
        position = ledger.totals.realised_variance_days
        position_basis = "Finished codes · planned − confirmed hours ÷ 24 (SP label only)"
    return {
        "plan_version_id": baseline.id,
        "plan_label": baseline.label or f"v{baseline.version_no}",
        "plan_status": baseline.status,
        "codes": [
            {
                "item_id": row.item_id,
                "sequence_no": row.sequence_no,
                "description": row.description,
                "planned_hours": float(row.planned_hours) if row.planned_hours is not None else None,
                "logged_hours": float(row.actual_hours) if row.actual_hours is not None else None,
                "left_hours": float(row.balance_hours) if row.balance_hours is not None else None,
                "overrun_hours": float(row.overrun_hours) if row.overrun_hours is not None else None,
                "slow_progress_hours": float(row.slow_progress_hours)
                if row.slow_progress_hours is not None
                else None,
                "outcome_hours": float(row.variance_hours) if row.variance_hours is not None else None,
                "outcome_days": float(row.variance_days) if row.variance_days is not None else None,
                "comparison": row.comparison,
                "state": row.state,
                "auto_confirmed": bool(getattr(row, "auto_confirmed", False)),
                "skip_disposition": str(getattr(row, "skip_disposition", "") or ""),
                "line_count": row.line_count,
            }
            for row in ledger.codes
        ],
        "unplanned": unplanned,
        "totals": _totals_out(ledger),
        "provenance": _provenance_out(ledger.totals, ledger.unplanned, ledger),
        "policy": _policy_out(policy),
        "schedule_position_days": float(position) if position is not None else None,
        "schedule_position_basis": position_basis,
        "lead_lag": _scope_lead_lag_out(db, baseline),
        "message": "",
    }


def _provenance_out(totals, unplanned, ledger=None) -> dict:
    """Return additive lag buckets plus non-additive allocation context (B3).

    Planned overrun and uncoded NPT/UPA/other buckets form the additive split.
    SP and programme-coded NPT/UPA are context labels on hours already in the
    ledger; they must not be added to lag a second time.
    """
    return {
        "overrun": totals.planned_overrun_hours,
        "sp": totals.slow_progress_hours,
        # These three buckets partition uncoded lag. Programme-coded NPT/UPA
        # are reported separately as labels because their hours already count in
        # the code actual and must not be added to lag a second time.
        "npt": unplanned.npt_hours if unplanned is not None else None,
        "upa": unplanned.upa_hours if unplanned is not None else None,
        "other": unplanned.other_hours if unplanned is not None else None,
        "coded_npt": ledger.coded_npt_hours if ledger is not None else None,
        "coded_upa": ledger.coded_upa_hours if ledger is not None else None,
    }


def _totals_out(ledger: sequence.Ledger) -> dict:
    totals = ledger.totals
    return {
        "planned_in_scope": totals.planned_in_scope,
        "planned_saved": totals.planned_saved,
        "planned_released": totals.planned_released,
        "actual_total": totals.actual_total,
        "realised_variance": totals.realised_variance,
        "realised_variance_days": totals.realised_variance_days,
        "comparison": totals.comparison,
        "closed_code_count": totals.closed_code_count,
        "open_code_count": totals.open_code_count,
        "skipped_count": totals.skipped_count,
        "slow_progress_hours": totals.slow_progress_hours,
        "total_lag_hours": totals.total_lag_hours,
        "outcome_basis": totals.outcome_basis,
        "auto_confirmed_count": totals.auto_confirmed_count,
        "planned_overrun_hours": totals.planned_overrun_hours,
        "credited_hours": totals.credited_hours,
        "unplanned_hours": ledger.unplanned.actual_hours,
        "npt_hours": ledger.unplanned.npt_hours,
        "upa_hours": ledger.unplanned.upa_hours,
        "sp_hours": ledger.unplanned.sp_hours,
        "provenance": _provenance_out(totals, ledger.unplanned, ledger),
    }


def _blocks(db: Session, organization_id: str, block_ids: list[str]) -> list[OpsActivityBlock]:
    blocks = list(
        db.scalars(
            select(OpsActivityBlock)
            .join(OpsDailyReport, OpsDailyReport.id == OpsActivityBlock.report_id)
            .where(
                OpsActivityBlock.organization_id == organization_id,
                OpsActivityBlock.is_deleted.is_(False),
                OpsDailyReport.is_deleted.is_(False),
                OpsActivityBlock.id.in_(block_ids),
            )
            .order_by(OpsActivityBlock.sequence_no)
            # Lock only the lines, never the joined report: a join-level FOR UPDATE
            # is an error on PostgreSQL, and the report rows are read after this.
            .with_for_update(of=OpsActivityBlock)
        )
    )
    if len(blocks) != len(set(block_ids)):
        raise HTTPException(422, "One or more selected lines no longer exist in this workspace.")
    report_ids = {b.report_id for b in blocks}
    reports = db.scalars(
        select(OpsDailyReport).where(OpsDailyReport.id.in_(report_ids))
    ).all()
    locked = [r for r in reports if r.status not in EDITABLE]
    if locked:
        raise HTTPException(
            409,
            "Sequence codes can only change editable drafts. Reopen the submitted or approved "
            "report(s) first: " + ", ".join(sorted({r.well_code_snapshot or r.id for r in locked})),
        )
    return blocks


def _baselines_for_blocks(db: Session, organization_id: str, blocks) -> dict[str, OpsPlanVersion]:
    out: dict[str, OpsPlanVersion] = {}
    for report_id in {b.report_id for b in blocks}:
        report = reports_svc.get_report(db, organization_id, report_id)
        baseline = _baseline_for_report(db, report)
        if baseline is None:
            raise HTTPException(
                422,
                "No baseline programme is linked to "
                + (report.well_code_snapshot or report_id)
                + ". Activate a timeline first.",
            )
        out[report_id] = baseline
    return out


def preview(db: Session, organization_id: str, data) -> dict:
    """Show what linking the selected lines to one code would do. Never writes."""
    if not data.block_ids:
        raise HTTPException(422, "Select at least one line to code.")
    blocks = _blocks(db, organization_id, data.block_ids)
    baselines = _baselines_for_blocks(db, organization_id, blocks)
    items: dict[str, tuple[OpsPlanVersion, OpsPlanItem]] = {}
    for report_id, baseline in baselines.items():
        items[report_id] = (baseline, _resolve_item(db, baseline, data.item_id, data.sequence_no))
    item0 = items[blocks[0].report_id][1]
    same_baseline = len({b.id for b, _ in items.values()}) == 1
    # The code's budget on the same ledger the write will produce, with this report's
    # own hours marked, so "left before" and "left after this line" are the two numbers
    # the assignment is actually about (§4.2).
    ledger = _ledger(db, items[blocks[0].report_id][0], on_report_id=blocks[0].report_id)
    state = next((row for row in ledger.codes if row.item_id == item0.id), None)
    left_before = state.balance_hours if state else None
    out_lines = []
    running = left_before
    for block in blocks:
        _baseline, item = items[block.report_id]
        # A code can only be the *same* one across baselines by identity, so a
        # multi-baseline selection never pretends to share one budget.
        hours = reports_svc._line_contribution(block)
        left_after = None
        if same_baseline and running is not None and hours is not None:
            left_after = sequence.rounded(running - hours)
            running = left_after
        out_lines.append(
            {
                "block_id": block.id,
                "report_id": block.report_id,
                "sequence_no": block.sequence_no,
                "before": block.timeline_code,
                "after": str(item.sequence_no),
                "narrative": (block.narrative or "")[:200],
                "hours": hours,
                # For one line this is the answer; for many it is the running balance,
                # so the last row is the code's position once the whole selection lands.
                "left_before": left_before if same_baseline else None,
                "left_after": left_after,
            }
        )
    after_all = running if same_baseline else None
    warnings: list[str] = []
    if same_baseline and state is not None:
        if state.state == sequence.SKIPPED:
            warnings.append(
                f"Sequence {state.sequence_no} is skipped. Hours coded to it will not be attributed: "
                "un-skip the activity first, or code the work to the activity that did it."
            )
        elif state.state == sequence.IN_PROGRESS:
            warnings.append(
                f"Sequence {state.sequence_no} will still be in progress: "
                f"{state.actual_hours or 0} of {state.planned_hours or 0} h logged, "
                f"{state.remaining_hours or 0} h remaining. Close the activity to record a lead or a lag."
            )
        elif state.state == sequence.OVERRUN_OPEN:
            warnings.append(
                f"Sequence {state.sequence_no} is already over its plan by "
                f"{state.overrun_hours or 0} h and is not closed. These hours add to that overrun."
            )
        if after_all is not None and after_all < 0:
            warnings.append(
                f"These lines would take sequence {state.sequence_no} "
                f"{sequence.rounded(-after_all)} h over its planned "
                f"{state.planned_hours or 0} h — a lag of "
                f"{(sequence.rounded(-after_all) / sequence.HOURS_PER_DAY).quantize(sequence.QUANTUM)} d "
                "when it is closed."
            )
    return {
        "sequence_no": item0.sequence_no,
        "description": item0.description if same_baseline else "(multiple baselines)",
        "planned_hours": _hours(item0.planned_hours) if same_baseline else None,
        "eligible": len(out_lines),
        "lines": out_lines,
        "skipped": [],
        "summary": (
            f"code {item0.sequence_no} → {item0.description}" if same_baseline else f"code {item0.sequence_no}"
        ),
        "code_state": state.state if state else "",
        "actual_hours": state.actual_hours if state else None,
        "remaining_hours": state.remaining_hours if state else None,
        "variance_hours": state.variance_hours if state else None,
        "variance_days": state.variance_days if state else None,
        # The budget, before and after the whole selection.
        "left_before": left_before,
        "left_after": after_all,
        "overrun_hours": (
            None if after_all is None or after_all >= 0 else sequence.rounded(-after_all)
        ),
        "warnings": warnings,
    }


def apply(db: Session, organization_id: str, data, user: User, request=None) -> dict:
    """Link the selected lines to one programme code, then recompute the comparison."""
    if not data.block_ids:
        raise HTTPException(422, "Select at least one line to code.")
    blocks = _blocks(db, organization_id, data.block_ids)
    by_report: dict[str, list[OpsActivityBlock]] = {}
    for block in blocks:
        by_report.setdefault(block.report_id, []).append(block)
    now = datetime.now(UTC)
    applied = 0
    baselines: dict[str, OpsPlanVersion] = {}
    target_sequence: int | None = None
    target_item_id: str | None = None
    for report_id, rows in by_report.items():
        report = reports_svc.get_report(db, organization_id, report_id)
        baseline = _baseline_for_report(db, report)
        if baseline is None:
            raise HTTPException(422, "The report has no baseline programme. Activate a timeline first.")
        baselines[report_id] = baseline
        item = _resolve_item(db, baseline, data.item_id, data.sequence_no)
        target_sequence = item.sequence_no
        target_item_id = item.id
        for block in rows:
            if block.progress_reading is not None and block.timeline_plan_item_id != item.id:
                raise HTTPException(422, "Clear the progress reading before changing sequence.")
            if block.slow_progress_hours and block.timeline_plan_item_id != item.id:
                raise HTTPException(422, "Clear slow progress before changing this line’s sequence.")
            block.timeline_code = str(item.sequence_no)
            block.timeline_plan_item_id = item.id
            block.timeline_plan_step_no = item.sequence_no
            # Coding the line again reverses an earlier clear.
            block.timeline_split_state = ""
            block.review_state = "edited"
            block.reviewer_user_id = user.id
            block.reviewed_at = now
            # A line that carried a split keeps its allocation unless this action
            # is explicitly re-coding the whole line; the split rows are cleared
            # because they name the codes the hours used to belong to.
            if db.scalars(
                select(OpsActivityBlockCode).where(OpsActivityBlockCode.block_id == block.id).limit(1)
            ).first():
                db.execute(
                    OpsActivityBlockCode.__table__.delete().where(
                        OpsActivityBlockCode.block_id == block.id
                    )
                )
                block.timeline_split_state = ""
            applied += 1
        report.updated_by = _actor(user)
        report.updated_at = now
    ledger = None
    for baseline in {b.id: b for b in baselines.values()}.values():
        ledger = reports_svc._recompute_baseline(
            db, baseline, f"programme {baseline.label or f'v{baseline.version_no}'}"
        )
    state = None
    if ledger is not None and target_item_id:
        state = next((row for row in ledger.codes if row.item_id == target_item_id), None)
    audit_record(
        db,
        organization_id=organization_id,
        actor=user,
        action="update",
        entity_type="ops_plan_version",
        entity_id=(sorted({b.id for b in baselines.values()})[0] if baselines else str(target_sequence)),
        entity_label=f"sequence code {target_sequence}",
        summary=(
            f"Linked {applied} line(s) to sequence code {target_sequence} "
            f"across {len(baselines)} report(s) and recomputed plan-vs-timeline"
        ),
        request=request,
    )
    db.commit()
    return {
        "applied_count": applied,
        "sequence_no": target_sequence,
        "item_id": target_item_id,
        "skipped": [],
        "summary": (
            f"{applied} line(s) coded {target_sequence}"
            + (f" · {state.state}" if state is not None else "")
        ),
        "code_state": state.state if state is not None else "",
        "variance_hours": state.variance_hours if state is not None else None,
        "variance_days": state.variance_days if state is not None else None,
    }


def apply_split(db: Session, organization_id: str, data, user: User, request=None) -> dict:
    """Share one line's hours between several programme codes.

    A narrative line can genuinely do two programme activities. Picking one code
    would make the other code's actual wrong by construction, so the hours are
    split explicitly:

    * ``Σ allocations ≤ the line's own hours`` — enforced exactly, at three places,
      never "roughly";
    * the remainder stays in the unplanned bucket and is **named** in the response,
      so a split can never quietly lose an hour;
    * the same code twice is refused, and a code that is not on this baseline is
      refused, rather than creating an unattributable hour.
    """
    block = _blocks(db, organization_id, [data.block_id])[0]
    report = reports_svc.get_report(db, organization_id, block.report_id)
    baseline = _baseline_for_report(db, report)
    if baseline is None:
        raise HTTPException(422, "The report has no baseline programme. Activate a timeline first.")
    line_hours = reports_svc._line_contribution(block)
    if line_hours is None or line_hours <= 0:
        raise HTTPException(422, "This line has no hours to split.")

    if block.slow_progress_hours:
        raise HTTPException(422, "Clear slow progress before splitting this line between sequence codes.")

    resolved: list[tuple[OpsPlanItem, Decimal]] = []
    seen: set[str] = set()
    total = Decimal(0)
    for allocation in data.allocations:
        item = _resolve_item(db, baseline, allocation.item_id, allocation.sequence_no)
        if item.id in seen:
            raise HTTPException(422, f"Sequence code {item.sequence_no} appears twice in this split.")
        seen.add(item.id)
        hours = rounded(reports_svc._as_decimal(allocation.hours) or Decimal(0))
        total += hours
        resolved.append((item, hours))
    if total <= 0:
        raise HTTPException(422, "Allocate at least one hour to a sequence code.")
    if total > line_hours:
        raise HTTPException(
            422,
            f"The allocations total {total} h but this line logged {line_hours} h. "
            "Reduce an allocation; hours cannot be invented by splitting.",
        )
    if not data.remainder_to_unplanned and total != line_hours:
        raise HTTPException(
            422,
            f"The allocations total {total} h of {line_hours} h logged. Allocate the whole line, "
            "or allow the remainder to stay unplanned.",
        )

    now = datetime.now(UTC)
    db.execute(OpsActivityBlockCode.__table__.delete().where(OpsActivityBlockCode.block_id == block.id))
    for item, hours in resolved:
        db.add(
            OpsActivityBlockCode(
                organization_id=organization_id,
                block_id=block.id,
                plan_item_id=item.id,
                sequence_no_snapshot=item.sequence_no,
                hours=hours,
                created_by=_actor(user),
                updated_by=_actor(user),
            )
        )
    remainder = rounded(line_hours - total)
    if block.progress_reading is not None:
        raise HTTPException(422, "Clear the progress reading before splitting hours.")
    block.timeline_split_state = "split"
    block.review_state = "edited"
    block.reviewer_user_id = user.id
    block.reviewed_at = now
    report.updated_by = _actor(user)
    report.updated_at = now
    # The split is the assignment: a single stored code on the line would be a second,
    # competing claim on the same hours. The split rows alone carry it.
    block.timeline_code = None
    block.timeline_plan_item_id = None
    block.timeline_plan_step_no = None
    db.flush()
    reports_svc._recompute_baseline(
        db, baseline, f"programme {baseline.label or f'v{baseline.version_no}'}"
    )
    audit_record(
        db,
        organization_id=organization_id,
        actor=user,
        action="update",
        entity_type="ops_report",
        entity_id=report.id,
        entity_label=f"{report.well_code_snapshot} {report.report_date}",
        summary=(
            f"Split line {block.sequence_no} ({line_hours} h) across "
            + ", ".join(f"code {i.sequence_no} ({h} h)" for i, h in resolved)
            + (f"; {remainder} h left unplanned" if remainder else "")
        ),
        request=request,
    )
    db.commit()
    return {
        "block_id": block.id,
        "item_id": resolved[0][0].id if len(resolved) == 1 else None,
        "allocated_hours": rounded(total),
        "line_hours": line_hours,
        "remainder_hours": remainder,
        "allocations": [
            {"item_id": i.id, "sequence_no": i.sequence_no, "hours": h} for i, h in resolved
        ],
        "summary": (
            f"{rounded(total)} h of {line_hours} h allocated to {len(resolved)} code(s)"
            + (f"; {remainder} h remains unplanned" if remainder else "")
        ),
    }


def clear_codes(db: Session, organization_id: str, data, user: User, request=None) -> dict:
    """Remove the code from these lines, deliberately making the hours unplanned."""
    if not data.acknowledge_unplanned:
        raise HTTPException(
            422,
            "Clearing a code makes the line's hours Unplanned Activity, which reads as lag. "
            "Acknowledge that to continue.",
        )
    blocks = _blocks(db, organization_id, data.block_ids)
    baselines = _baselines_for_blocks(db, organization_id, blocks)
    now = datetime.now(UTC)
    cleared = 0
    for block in blocks:
        if block.slow_progress_hours:
            raise HTTPException(422, "Clear slow progress before clearing this line’s sequence.")
        if block.progress_reading is not None:
            raise HTTPException(422, "Clear the progress reading before removing its sequence.")
        block.timeline_code = None
        block.timeline_plan_item_id = None
        block.timeline_plan_step_no = None
        # Recorded as a decision, not as an absence: a suggestion must not put the
        # code back the next time the report is saved.
        block.timeline_split_state = "unplanned"
        block.review_state = "edited"
        block.reviewer_user_id = user.id
        block.reviewed_at = now
        db.execute(OpsActivityBlockCode.__table__.delete().where(OpsActivityBlockCode.block_id == block.id))
        cleared += 1
    db.flush()
    for report_id, baseline in baselines.items():
        report = reports_svc.get_report(db, organization_id, report_id)
        report.updated_by = _actor(user)
        report.updated_at = now
        reports_svc._recompute_baseline(
            db, baseline, f"programme {baseline.label or f'v{baseline.version_no}'}"
        )
    audit_record(
        db,
        organization_id=organization_id,
        actor=user,
        action="update",
        entity_type="ops_report",
        entity_id=blocks[0].report_id if blocks else None,
        entity_label=f"{cleared} line(s)",
        summary=f"Cleared the sequence code from {cleared} line(s); the hours are now unplanned activity",
        request=request,
    )
    db.commit()
    return {"cleared_count": cleared, "summary": f"{cleared} line(s) are now unplanned activity"}


def _coded_lines(db: Session, baseline: OpsPlanVersion, item_id: str) -> list[OpsActivityBlock]:
    """Every live line whose hours belong to this code — directly or through a split."""
    split_block_ids = set(
        db.scalars(
            select(OpsActivityBlockCode.block_id).where(OpsActivityBlockCode.plan_item_id == item_id)
        ).all()
    )
    direct = list(
        db.scalars(
            select(OpsActivityBlock).where(
                OpsActivityBlock.organization_id == baseline.organization_id,
                OpsActivityBlock.timeline_plan_item_id == item_id,
                OpsActivityBlock.is_deleted.is_(False),
            )
        ).all()
    )
    if split_block_ids:
        direct += list(
            db.scalars(
                select(OpsActivityBlock).where(
                    OpsActivityBlock.organization_id == baseline.organization_id,
                    OpsActivityBlock.id.in_(split_block_ids),
                    OpsActivityBlock.is_deleted.is_(False),
                )
            ).all()
        )
    unique: dict[str, OpsActivityBlock] = {block.id: block for block in direct}
    return list(unique.values())


def _require_editable(db: Session, organization_id: str, blocks: list[OpsActivityBlock]) -> list[OpsActivityBlock]:
    """The same lock rule the assignment paths use: drafts only."""
    if not blocks:
        return blocks
    reports = db.scalars(
        select(OpsDailyReport).where(
            OpsDailyReport.organization_id == organization_id,
            OpsDailyReport.id.in_({b.report_id for b in blocks}),
            OpsDailyReport.is_deleted.is_(False),
        ).order_by(OpsDailyReport.id).with_for_update().execution_options(populate_existing=True)
    ).all()
    if len(reports) != len({b.report_id for b in blocks}):
        raise HTTPException(409, "A daily report is no longer available. Reload the programme.")
    locked = [r for r in reports if r.status not in EDITABLE]
    if locked:
        raise HTTPException(
            409,
            "The lines on this activity belong to submitted or approved reports. Reopen them first: "
            + ", ".join(sorted({r.well_code_snapshot or r.id for r in locked})),
        )
    return blocks


def set_item_state(
    db: Session, organization_id: str, plan_id: str, item_id: str, data, user: User, request=None
) -> dict:
    """Skip a planned activity — with a disposition — or bring it back into the plan.

    A skipped activity will never be done. Its planned hours leave the plan's scope and
    are reported once as released; every later activity's *effective* cumulative
    position moves earlier by the saved time. The saved programme curve is never
    rewritten, so a submitted month keeps reading as it was signed.

    **Why** it was skipped is a decision with arithmetic behind it (§3.4), so it is
    chosen and stored, never inferred:

    * ``not_needed`` — nothing was done and nothing replaces it. Requires that no line
      is coded to the activity (the old, unconditional refusal is now *this*
      disposition's precondition, and only its).
    * ``completed_elsewhere`` — the work happened under another programme row. The
      chosen lines are re-coded to ``relief_item_id``, whose logged hours rise
      accordingly; a receiver with budget left simply consumes it, and one without
      goes over plan from a legal transfer.
    * ``charge_time`` — the sequence will not be done but the shift time was spent. The
      chosen lines lose their code and are recorded as unplanned, so they can only lag,
      and NPT/UPA only if the engineer allocated them so.
    """
    baseline = _baseline_for_plan(db, organization_id, plan_id)
    if baseline.status == "superseded":
        # A draft can be adjusted freely and an active programme is the live
        # schedule. A superseded version is history: adjust it by reopening it,
        # never in place, or the month it was compared against changes under it.
        raise HTTPException(409, "A superseded timeline is history. Reopen it, or adjust the active one.")
    item = db.scalar(
        select(OpsPlanItem)
        .where(
            OpsPlanItem.id == item_id,
            OpsPlanItem.organization_id == organization_id,
            OpsPlanItem.plan_version_id == baseline.id,
        )
        .with_for_update()
    )
    if item is None:
        raise HTTPException(404, "That activity is not a line of this timeline.")
    if data.expected_updated_at and utc(item.updated_at) != utc(data.expected_updated_at):
        raise HTTPException(409, "This activity changed since you opened it. Reload before applying the change.")
    reason = (data.reason or "").strip()
    before = getattr(item, "state", "planned")
    now = datetime.now(UTC)
    disposition = ""
    moved = 0
    receiver: OpsPlanItem | None = None
    if data.state == "skipped":
        if before == "skipped":
            raise HTTPException(409, "This activity is already skipped.")
        if getattr(item, "closed_at", None) is not None:
            raise HTTPException(
                409,
                "A closed activity cannot be skipped. Reopen the activity first — its hours were already "
                "reported as finished work.",
            )
        disposition = (getattr(data, "disposition", "") or "").strip() or sequence.SKIP_NOT_NEEDED
        if disposition not in sequence.SKIP_DISPOSITIONS:
            raise HTTPException(
                422,
                "Say what skipping means here: not needed, done inside another sequence, or time still counts.",
            )
        if len(reason) < 3:
            raise HTTPException(422, "Say why this activity is skipped (at least 3 characters). It is kept.")
        if disposition != sequence.SKIP_NOT_NEEDED:
            require("ops-report:update")(user)
        coded = _coded_lines(db, baseline, item.id)
        selected_ids = [b for b in (getattr(data, "block_ids", None) or []) if b]
        if disposition == sequence.SKIP_NOT_NEEDED:
            if coded:
                raise HTTPException(
                    409,
                    "Hours are already logged against this activity, so it was not simply 'not needed'. "
                    "Choose 'done inside another sequence' (re-code the lines to the activity that did the "
                    "work) or 'time still counts' (the hours stay on record as unplanned).",
                )
        else:
            if not coded:
                raise HTTPException(
                    422,
                    "No daily-report line is coded to this activity, so there is no time to carry. "
                    "Choose 'not needed' for an activity nothing replaced.",
                )
            _require_editable(db, organization_id, coded)
            if selected_ids:
                chosen = [b for b in coded if b.id in set(selected_ids)]
                if len(chosen) != len(set(selected_ids)):
                    raise HTTPException(
                        422, "A selected line is not coded to this activity. Reload and choose again."
                    )
            else:
                chosen = coded
            if any(block.progress_reading is not None for block in chosen):
                raise HTTPException(422, "Measured work cannot be reassigned by skipping its sequence.")
            if any(block.slow_progress_hours for block in chosen):
                raise HTTPException(422, "Clear slow progress before moving or unassigning these lines.")
            if disposition == sequence.SKIP_COMPLETED_ELSEWHERE:
                relief_id = getattr(data, "relief_item_id", None)
                if not relief_id:
                    raise HTTPException(
                        422, "Name the sequence the work was actually done under — its hours are moved there."
                    )
                if relief_id == item.id:
                    raise HTTPException(422, "The receiving sequence cannot be the one being skipped.")
                receiver = db.scalar(
                    select(OpsPlanItem)
                    .where(
                        OpsPlanItem.id == relief_id,
                        OpsPlanItem.organization_id == organization_id,
                        OpsPlanItem.plan_version_id == baseline.id,
                    )
                    .with_for_update()
                )
                if receiver is None:
                    raise HTTPException(422, "That receiving sequence is not a line of this timeline.")
                if getattr(receiver, "state", "planned") == "skipped":
                    raise HTTPException(
                        422, "The receiving sequence is itself skipped. Move the work to one that is live."
                    )
                for block in chosen:
                    block.timeline_plan_item_id = receiver.id
                    block.timeline_code = str(receiver.sequence_no)
                    block.timeline_plan_step_no = receiver.sequence_no
                    # A split row naming the old code would keep half the hours there.
                    db.execute(
                        OpsActivityBlockCode.__table__.delete().where(
                            OpsActivityBlockCode.block_id == block.id
                        )
                    )
                    block.timeline_split_state = ""
                    block.review_state = "edited"
                    block.reviewer_user_id = user.id
                    block.reviewed_at = now
                    moved += 1
            else:  # charge_time
                for block in chosen:
                    block.timeline_code = None
                    block.timeline_plan_item_id = None
                    block.timeline_plan_step_no = None
                    # Recorded as a decision, not an absence: the line's hours are
                    # deliberately unplanned, so a suggestion cannot re-file them.
                    block.timeline_split_state = "unplanned"
                    db.execute(
                        OpsActivityBlockCode.__table__.delete().where(
                            OpsActivityBlockCode.block_id == block.id
                        )
                    )
                    block.review_state = "edited"
                    block.reviewer_user_id = user.id
                    block.reviewed_at = now
                    moved += 1
        item.state = "skipped"
        item.skip_reason = reason[:500]
        item.skipped_by = _actor(user)[:255]
        item.skipped_at = now
        item.skip_disposition = disposition
        item.skip_relief_item_id = receiver.id if receiver is not None else None
        # The per-skip credit decision exists only on disposition A ("not needed"):
        # the released hours rise into the outcome as lead, this row once, because
        # the engineer chose it here — not because a workspace policy says so.
        item.skip_credit = bool(getattr(data, "credit", False)) if disposition == sequence.SKIP_NOT_NEEDED else False
    else:
        if before != "skipped":
            raise HTTPException(409, "This activity is not skipped.")
        _require_editable(db, organization_id, _coded_lines(db, baseline, item.id))
        item.state = "planned"
        item.skip_reason = ""
        item.skipped_by = ""
        item.skipped_at = None
        # Un-skipping clears the decision entirely; nothing is left half-answered.
        item.skip_disposition = ""
        item.skip_relief_item_id = None
        item.skip_credit = False
    item.updated_at = now
    db.flush()
    ledger = reports_svc._recompute_baseline(
        db, baseline, f"programme {baseline.label or f'v{baseline.version_no}'}"
    )
    state = next((row for row in ledger.codes if row.item_id == item.id), None)
    disposition_words = {
        sequence.SKIP_NOT_NEEDED: "not needed",
        sequence.SKIP_COMPLETED_ELSEWHERE: "done inside another sequence",
        sequence.SKIP_CHARGE_TIME: "time still counts",
    }.get(disposition, "")
    audit_record(
        db,
        organization_id=organization_id,
        actor=user,
        action="update",
        entity_type="ops_plan",
        entity_id=baseline.id,
        entity_label=baseline.label,
        summary=(
            (
                f"Skipped sequence {item.sequence_no} ({item.description[:80]}) — {disposition_words}"
                + (f"; {moved} line(s) re-coded to sequence {receiver.sequence_no}" if receiver else "")
                + (f"; {moved} line(s) left as unplanned activity" if disposition == sequence.SKIP_CHARGE_TIME else "")
                + ("; released hours counted as lead (credit chosen by the engineer)" if item.skip_credit else "")
                + f": {reason[:200]}"
            )
            if item.state == "skipped"
            else f"Un-skipped sequence {item.sequence_no} ({item.description[:80]})"
        ),
        request=request,
    )
    db.commit()
    released = state.saved_planned_hours if state else None
    if item.state == "skipped":
        summary = (
            f"Sequence {item.sequence_no} skipped ({disposition_words}); "
            f"{released if released is not None else 0} h of plan released"
        )
        if receiver is not None:
            summary += f"; {moved} line(s) moved to sequence {receiver.sequence_no}"
        elif disposition == sequence.SKIP_CHARGE_TIME:
            summary += f"; {moved} line(s) stay on record as unplanned activity"
        if item.skip_credit:
            summary += "; released hours counted as lead (credit chosen here)"
    else:
        summary = f"Sequence {item.sequence_no} is back in the plan"
    return {
        "item_id": item.id,
        "sequence_no": item.sequence_no,
        "state": state.state if state else "",
        "saved_planned_hours": released,
        "planned_in_scope": ledger.totals.planned_in_scope,
        "planned_saved": ledger.totals.planned_saved,
        "planned_released": ledger.totals.planned_released,
        "disposition": item.skip_disposition if item.state == "skipped" else "",
        "relief_item_id": item.skip_relief_item_id if item.state == "skipped" else None,
        "moved_lines": moved,
        "skip_credit": bool(item.skip_credit) if item.state == "skipped" else False,
        "credited_hours": ledger.totals.credited_hours,
        "summary": summary,
    }


def close_item(
    db: Session, organization_id: str, plan_id: str, item_id: str, data, user: User, request=None
) -> dict:
    """State that a planned activity is finished — the only route to a verdict.

    Closing is an explicit, audited act because 100 h finished in 90 and 100 h
    burned without finishing the hole are not the same event. Completion is never
    inferred from the hours, and never from a successor starting.
    """
    baseline = _baseline_for_plan(db, organization_id, plan_id)
    item = db.scalar(
        select(OpsPlanItem)
        .where(
            OpsPlanItem.id == item_id,
            OpsPlanItem.organization_id == organization_id,
            OpsPlanItem.plan_version_id == baseline.id,
        )
        .with_for_update()
    )
    if item is None:
        raise HTTPException(404, "That activity is not a line of this timeline.")
    if data.expected_updated_at and utc(item.updated_at) != utc(data.expected_updated_at):
        raise HTTPException(409, "This activity changed since you opened it. Reload before closing it.")
    if getattr(item, "state", "planned") == "skipped":
        raise HTTPException(
            409, "A skipped activity cannot be closed: it will never be done. Un-skip it first."
        )
    linked = None
    if data.link_only and (not data.completion_report_date or not item.closed_at
                           or item.close_source != "confirmed" or item.closed_by_report_id
                           or data.actual_hours is not None):
        raise HTTPException(409, "Only an unlinked manual close can be associated with a report.")
    if item.closed_at and not data.link_only:
        raise HTTPException(409, "This activity is already closed.")
    if data.completion_report_date:
        if baseline.scope != "completion":
            raise HTTPException(422, "Completion report dates apply only to completions.")
        candidates = db.scalars(select(OpsDailyReport).where(
            OpsDailyReport.organization_id == organization_id,
            OpsDailyReport.well_id == baseline.well_id,
            OpsDailyReport.scope == "completion",
            OpsDailyReport.report_date == data.completion_report_date,
            OpsDailyReport.is_current.is_(True),
            OpsDailyReport.is_deleted.is_(False),
            OpsDailyReport.status.in_(reports_svc.CONFIRMED_STATUSES),
        )).all()
        eligible = []
        for candidate in candidates:
            if not candidate.period_end_at or getattr(reports_svc._baseline_for(db, candidate), "id", None) != baseline.id:
                continue
            evidence = _ledger(db, baseline, on_report_id=candidate.id)
            if any(c.item_id == item.id and (c.held_hours or 0) > 0 for c in evidence.codes):
                eligible.append(candidate)
        if len(eligible) != 1:
            raise HTTPException(422, "Select a date with exactly one verified report logging this activity on this programme.")
        linked = eligible[0]

    # The evidence an engineer closes on is every hour recorded against the
    # activity, drafts included — they are closing what is on the screen. The close
    # then *stamps* that actual, so the verdict no longer depends on which reports
    # happen to be submitted yet.
    ledger_before = _ledger(db, baseline, confirmed_only=False)
    state_before = next((row for row in ledger_before.codes if row.item_id == item.id), None)
    if state_before is None:  # pragma: no cover - defensive: the row was just read
        raise HTTPException(409, "This activity is not part of the current programme.")

    note = (data.note or "").strip()
    actual = reports_svc._as_decimal(data.actual_hours) if data.actual_hours is not None else None
    if actual is None:
        actual = state_before.actual_hours
    if actual is None or actual <= 0:
        raise HTTPException(
            422,
            "This activity has no logged hours. Enter the hours it actually took before closing it: "
            "a finished activity with no hours is a claim, not a record.",
        )
    if state_before.line_count == 0 and not note:
        raise HTTPException(
            422,
            "No daily-report line is coded to this activity. Closing it on typed hours needs a note "
            "saying where those hours are recorded.",
        )
    if not note and data.actual_hours is not None and (
        state_before.actual_hours is None or rounded(actual) != state_before.actual_hours
    ):
        raise HTTPException(
            422, "Entering hours that differ from the log needs a note. It is kept with the close."
        )

    now = datetime.now(UTC)
    item.closed_by_report_id = linked.id if linked else None
    if not data.link_only:
        item.closed_at = now
        item.auto_close_suppressed = False
        item.closed_by = _actor(user)[:255]
        item.close_source = "confirmed"
        item.close_note = note[:500]
        # Hours typed at the close are kept only for an activity with no daily-report
        # line of its own. Where lines exist they are the record, so a correction or a
        # late submission keeps moving the verdict instead of being frozen here — which
        # is also why typing hours that disagree with the log asks for a note.
        item.closed_actual_hours = (
            rounded(actual) if state_before.line_count == 0 else None
        )
    item.updated_at = now
    if not data.link_only:
        reports_svc._recompute_baseline(
            db, baseline, f"programme {baseline.label or f'v{baseline.version_no}'}"
        )
    # Answer on the same evidence the close was made on: for an activity whose
    # hours sit on drafts, the confirmed-only ledger would show no actual at all and
    # report the whole plan as a lead.
    ledger = _ledger(db, baseline, confirmed_only=False)
    state = next((row for row in ledger.codes if row.item_id == item.id), None)
    audit_record(
        db,
        organization_id=organization_id,
        actor=user,
        action="review",
        entity_type="ops_plan",
        entity_id=baseline.id,
        entity_label=baseline.label,
        summary=(
            ("Linked existing closure " if data.link_only else "Closed ")
            + f"sequence {item.sequence_no} ({item.description[:80]}) at {actual} h: "
            + (f"report {linked.id} ({linked.report_date}) · " if linked else "")
            + f"variance {state.variance_hours if state else '—'} h"
            + (f" — {note[:200]}" if note else "")
        ),
        request=request,
    )
    db.commit()
    return {
        "item_id": item.id,
        "sequence_no": item.sequence_no,
        "state": state.state if state else "",
        "planned_hours": state.planned_hours if state else None,
        "actual_hours": state.actual_hours if state else None,
        "variance_hours": state.variance_hours if state else None,
        "variance_days": state.variance_days if state else None,
        "comparison": state.comparison if state else "on",
        # The preview the close form prints before the button is pressed, restated in
        # the response so the caller never re-derives it: planned, logged, the verdict,
        # the days and where any lag came from.
        "balance_hours": state.balance_hours if state else None,
        "overrun_hours": state.overrun_hours if state else None,
        "slow_progress_hours": state.slow_progress_hours if state else None,
        "provenance": _provenance(state),
        "summary": (
            f"Sequence {item.sequence_no} linked to {linked.report_date}" if data.link_only else
            f"Sequence {item.sequence_no} closed · {state.comparison if state else 'on'} "
            f"{abs(state.variance_hours) if state and state.variance_hours is not None else 0} h "
            f"({state.variance_days if state else 0} d)"
        ),
    }


def _provenance(state: sequence.CodeRow | None) -> str:
    """Where a closed code's lag came from, in words that cannot be double counted.

    A planned overrun is inferred from the hours; slow progress is the part of it the
    engineer flagged ``SP`` — the same hours, labelled, never added again.
    """
    if state is None or state.variance_hours is None:
        return ""
    if state.variance_hours > 0:
        return f"lead of {state.variance_hours} h — finished under the hours allowed"
    if state.variance_hours < 0:
        over = sequence.rounded(state.overrun_hours or -state.variance_hours)
        slow = sequence.rounded(state.slow_progress_hours or Decimal(0))
        if slow and slow >= over:
            return f"lag of {over} h, slow progress (SP on every overrun hour)"
        if slow:
            return f"lag of {over} h — {slow} h flagged slow progress, {sequence.rounded(over - slow)} h not"
        return f"lag of {over} h — planned overrun, no NPT or UPA required"
    return "on plan — finished exactly on its planned hours"


def reopen_item(
    db: Session, organization_id: str, plan_id: str, item_id: str, note: str, user: User, request=None
) -> dict:
    """Undo a close, with a reason. The hours stay; only the verdict is withdrawn."""
    baseline = _baseline_for_plan(db, organization_id, plan_id)
    item = db.scalar(
        select(OpsPlanItem)
        .where(
            OpsPlanItem.id == item_id,
            OpsPlanItem.organization_id == organization_id,
            OpsPlanItem.plan_version_id == baseline.id,
        )
        .with_for_update()
    )
    if item is None:
        raise HTTPException(404, "That activity is not a line of this timeline.")
    if getattr(item, "closed_at", None) is None:
        row = next((r for r in reports_svc._ledger(db, baseline, confirmed_only=False).codes if r.item_id == item.id), None)
        if row is None or row.state != sequence.COMPLETE:
            raise HTTPException(409, "This activity is not closed.")
    reason = (note or "").strip()
    if len(reason) < 3:
        raise HTTPException(422, "Say why the close is withdrawn (at least 3 characters). It is kept.")
    item.closed_at = None
    item.auto_close_suppressed = True
    item.closed_by = ""
    # A close made by the overrun policy is withdrawn the same way a manual one is;
    # the hours are untouched, so the code simply has no verdict again.
    item.close_source = ""
    item.close_note = ""
    item.closed_by_report_id = None
    item.closed_actual_hours = None
    item.updated_at = datetime.now(UTC)
    ledger = reports_svc._recompute_baseline(
        db, baseline, f"programme {baseline.label or f'v{baseline.version_no}'}"
    )
    audit_record(
        db,
        organization_id=organization_id,
        actor=user,
        action="reopen",
        entity_type="ops_plan",
        entity_id=baseline.id,
        entity_label=baseline.label,
        summary=f"Reopened sequence {item.sequence_no} ({item.description[:80]}): {reason[:200]}",
        request=request,
    )
    db.commit()
    return {
        "item_id": item.id,
        "sequence_no": item.sequence_no,
        "state": next((r.state for r in ledger.codes if r.item_id == item.id), ""),
        "summary": f"Sequence {item.sequence_no} reopened; it has no verdict until it is closed again",
    }


def ledger_detail(db: Session, organization_id: str, plan_id: str) -> dict:
    """The sequence ledger as one call (B2, figure 17).

    One row per sequence — budget, logged, left, spend, lines, outcome — with the
    lines that spend it (report, date, hours, confirmed/draft) and the provenance of
    any lag. Read-only; every figure comes from the same ledger the report, the
    programme and the register use, so the page cannot disagree with any of them.
    """
    baseline = _baseline_for_plan(db, organization_id, plan_id)
    if baseline.organization_id != organization_id:
        raise HTTPException(404, "Timeline not found.")
    blocks = reports_svc._scope_blocks(db, baseline)
    reports_svc._attach_report_context(db, blocks)
    rows = reports_svc._plan_rows(db, baseline)
    contributions = reports_svc._contributions(
        db, baseline, blocks, item_ids_by_block=reports_svc._suggested_items(blocks, rows)
    )
    policy = sequence_policy.policy_for(db, baseline.organization_id)
    ledger = sequence.build_ledger(rows, contributions, policy, confirmed_only=True)
    position, position_basis = _schedule_position(db, baseline, ledger)

    report_ids = {b.report_id for b in blocks if b.report_id}
    report_rows = (
        db.scalars(select(OpsDailyReport).where(OpsDailyReport.id.in_(report_ids))).all() if report_ids else []
    )
    reports_by_id = {r.id: r for r in report_rows}
    blocks_by_id = {b.id: b for b in blocks}

    # The lines that spend each code, in programme order of the reports' days.
    lines_by_item: dict[str, list[dict]] = {}
    for contribution in contributions:
        if contribution.item_id is None:
            continue
        block = blocks_by_id.get(contribution.block_id)
        report = reports_by_id.get(contribution.report_id)
        lines_by_item.setdefault(contribution.item_id, []).append(
            {
                "block_id": contribution.block_id,
                "report_id": contribution.report_id,
                "report_date": (
                    report.report_date.isoformat() if report is not None and report.report_date else None
                ),
                "report_type": report.report_type if report is not None else "",
                "report_no_text": report.report_no_text if report is not None else "",
                "day_number": report.day_number if report is not None else None,
                "line_seq_no": block.sequence_no if block is not None else None,
                "narrative": (block.narrative or "")[:160] if block is not None else "",
                "hours": contribution.hours,
                "allocation": contribution.allocation,
                "confirmed": contribution.confirmed,
            }
        )
    for lines in lines_by_item.values():
        lines.sort(key=lambda line: (line["report_date"] or "", line["line_seq_no"] or 0))

    codes = []
    for row in ledger.codes:
        out = _code_out(row)
        out.update(
            {
                "outcome_hours": row.variance_hours,
                "outcome_days": row.variance_days,
                "progress_pct": row.progress_pct,
                "comparison": row.comparison,
                "report_count": row.report_count,
                "saved_cum_days": row.saved_cum_days,
                "skip_reason": row.skip_reason,
                "skip_credit": bool(getattr(row, "skip_credit", False)),
                "closed_at": row.closed_at,
                "close_source": row.close_source,
                "close_note": row.close_note,
                "budget": _budget_out(row),
                "lines": lines_by_item.get(row.item_id, []),
            }
        )
        codes.append(out)

    return {
        "plan_version_id": baseline.id,
        "plan_label": baseline.label or f"v{baseline.version_no}",
        "plan_status": baseline.status,
        "basis": f"programme {baseline.label or f'v{baseline.version_no}'} · confirmed hours only",
        "codes": codes,
        "unplanned": _provenance_out(ledger.totals, ledger.unplanned, ledger) | {
            "code": ledger.unplanned.code,
            "actual_hours": ledger.unplanned.actual_hours,
            "upa_hours": ledger.unplanned.upa_hours,
            "npt_hours": ledger.unplanned.npt_hours,
            "other_hours": ledger.unplanned.other_hours,
            "variance_hours": ledger.unplanned.variance_hours,
            "variance_days": ledger.unplanned.variance_days,
            "comparison": ledger.unplanned.comparison,
            "line_count": ledger.unplanned.line_count,
            "provisional_hours": ledger.unplanned.provisional_hours,
            "unmatched_hours": ledger.unplanned.unmatched_hours,
            "sp_hours": ledger.unplanned.sp_hours,
        },
        "totals": _totals_out(ledger),
        "provenance": _provenance_out(ledger.totals, ledger.unplanned, ledger),
        "policy": _policy_out(policy),
        "schedule_position_days": position,
        "schedule_position_basis": position_basis,
        "lead_lag": _scope_lead_lag_out(db, baseline),
        "message": "",
    }


def timeline_rollup(db: Session, organization_id: str, plan_id: str, user: User) -> dict:
    """Per-code planned vs actual hours, states and honest totals for one baseline."""
    baseline = _baseline_for_plan(db, organization_id, plan_id)
    blocks = reports_svc._scope_blocks(db, baseline)
    reports_svc._attach_report_context(db, blocks)
    ledger = reports_svc._ledger(db, baseline)
    policy = ledger.policy
    totals = ledger.totals

    # The schedule position is a different question from the sequence variance: it
    # asks where the well is against the programme today, using elapsed days. It is
    # computed here from the same effective curve so the two can never disagree
    # about which activities were skipped.
    position, position_basis = _schedule_position(db, baseline, ledger)

    return {
        "plan_version_id": baseline.id,
        "plan_label": baseline.label or f"v{baseline.version_no}",
        "actual_hours": totals.actual_total,
        "planned_hours": totals.planned_in_scope,
        "variance_hours": totals.realised_variance,
        "comparison": totals.comparison,
        "codes": [
            {
                "sequence_no": row.sequence_no,
                "description": (row.description or "")[:500],
                "planned_hours": row.planned_hours,
                "target_depth_m": row.target_depth_m,
                "actual_hours": row.actual_hours,
                "variance_hours": row.variance_hours,
                "variance_days": row.variance_days,
                "comparison": row.comparison,
                "line_count": row.line_count,
                "report_count": row.report_count,
                "item_id": row.item_id,
                "state": row.state,
                "progress_pct": row.progress_pct,
                "remaining_hours": row.remaining_hours,
                "close_suggested": row.close_suggested,
                "closed_at": row.closed_at,
                "has_closure_report": bool(row.closed_by_report_id),
                "close_source": row.close_source,
                "close_note": row.close_note,
                "saved_planned_hours": row.saved_planned_hours,
                "skip_reason": row.skip_reason,
                "skipped_by": row.skipped_by,
                "skipped_at": row.skipped_at,
                "effective_cum_days": row.effective_cum_days,
                "cum_shift_days": row.cum_shift_days,
                "saved_cum_days": row.saved_cum_days,
                "provisional_actual_hours": row.provisional_actual_hours,
                # The budget that carries forward, and the provenance of any lag.
                "left_hours": row.balance_hours,
                "overrun_hours": row.overrun_hours,
                "slow_progress_hours": row.slow_progress_hours,
                "auto_confirmed": row.auto_confirmed,
                "skip_disposition": row.skip_disposition,
                "skip_relief_item_id": row.skip_relief_item_id,
                "skip_credit": bool(getattr(row, "skip_credit", False)),
                "budget": _budget_out(row),
            }
            for row in ledger.codes
        ],
        "uncoded_lines": ledger.unplanned.line_count,
        "unplanned": {
            "code": ledger.unplanned.code,
            "actual_hours": ledger.unplanned.actual_hours,
            "upa_hours": ledger.unplanned.upa_hours,
            "npt_hours": ledger.unplanned.npt_hours,
            "other_hours": ledger.unplanned.other_hours,
            "variance_hours": ledger.unplanned.variance_hours,
            "variance_days": ledger.unplanned.variance_days,
            "comparison": ledger.unplanned.comparison,
            "line_count": ledger.unplanned.line_count,
            "provisional_hours": ledger.unplanned.provisional_hours,
            "unmatched_hours": ledger.unplanned.unmatched_hours,
            "sp_hours": ledger.unplanned.sp_hours,
        },
        "totals": {
            "planned_in_scope": totals.planned_in_scope,
            "planned_in_scope_days": totals.planned_in_scope_days,
            "planned_saved": totals.planned_saved,
            "actual_coded": totals.actual_coded,
            "actual_unplanned": totals.actual_unplanned,
            "actual_total": totals.actual_total,
            "realised_variance": totals.realised_variance,
            "realised_variance_days": totals.realised_variance_days,
            "comparison": totals.comparison,
            "closed_coverage_pct": totals.closed_coverage_pct,
            "plan_coverage_pct": totals.plan_coverage_pct,
            "plan_coverage_days": totals.plan_coverage_days,
            "provisional_actual_hours": totals.provisional_actual_hours,
            "closed_code_count": totals.closed_code_count,
            "open_code_count": totals.open_code_count,
            "not_started_count": totals.not_started_count,
            "skipped_count": totals.skipped_count,
            "missing_planned_hours": totals.missing_planned_hours,
            "unattributed_hours": totals.unattributed_hours,
            "slow_progress_hours": totals.slow_progress_hours,
            "planned_released": totals.planned_released,
            "total_lag_hours": totals.total_lag_hours,
            "outcome_basis": totals.outcome_basis,
            "auto_confirmed_count": totals.auto_confirmed_count,
            "planned_overrun_hours": totals.planned_overrun_hours,
            "credited_hours": totals.credited_hours,
        },
        "provenance": _provenance_out(totals, ledger.unplanned, ledger),
        "findings": [
            {
                "kind": f.kind,
                "message": f.message,
                "item_id": f.item_id,
                "block_id": f.block_id,
                "severity": f.severity,
            }
            for f in ledger.findings
        ],
        "policy": _policy_out(policy),
        "confirmed_report_count": len(
            {b.report_id for b in blocks if getattr(b, "report_status", "") in reports_svc.CONFIRMED_STATUSES}
        ),
        "provisional_report_count": len(
            {b.report_id for b in blocks if getattr(b, "report_status", "") not in reports_svc.CONFIRMED_STATUSES}
        ),
        "schedule_position_days": position,
        "schedule_position_basis": position_basis,
        "lead_lag": _scope_lead_lag_out(db, baseline),
    }


def _schedule_position(
    db: Session, baseline: OpsPlanVersion, ledger: sequence.Ledger | None = None
) -> tuple[Decimal | None, str]:
    """Where the well is against the programme today, in days.

    One computation, owned by ``domain.operations.schedule``: the effective planned
    cumulative days at the confirmed checkpoint (or the deepest closed code) minus
    the elapsed days. Distinct from the sequence variance above, and labelled as
    such: this one answers "are we ahead today", which is a different question from
    "did the work we finished take the hours allowed".
    """
    from app.domain.operations import schedule
    from app.services.operations import analytics

    report = db.scalar(
        select(OpsDailyReport)
        .where(
            OpsDailyReport.organization_id == baseline.organization_id,
            OpsDailyReport.well_id == baseline.well_id,
            OpsDailyReport.scope == baseline.scope,
            OpsDailyReport.is_deleted.is_(False),
            OpsDailyReport.is_current.is_(True),
            OpsDailyReport.status.in_(analytics.VERIFIED),
        )
        .order_by(OpsDailyReport.report_date.desc())
        .limit(1)
    )
    if report is None:
        return None, "no approved report yet"
    rows = reports_svc._plan_rows(db, baseline)
    first = db.scalar(
        select(OpsDailyReport.period_start_at)
        .where(OpsDailyReport.organization_id == baseline.organization_id,
               OpsDailyReport.well_id == baseline.well_id,
               OpsDailyReport.scope == baseline.scope,
               OpsDailyReport.is_deleted.is_(False),
               OpsDailyReport.is_current.is_(True),
               OpsDailyReport.status.in_(analytics.VERIFIED))
        .order_by(OpsDailyReport.period_start_at.asc()).limit(1)
    )
    origin, _origin_label, _well = reports_svc._well_origin(
        db, baseline.organization_id, baseline.well_id, baseline.scope
    )
    elapsed, basis = schedule.elapsed_from(
        planned_start_at=baseline.planned_start_at,
        scope=report.scope,
        as_of=report.period_end_at,
        first_period_start=first,
        origin_at=origin,
    )
    if elapsed is None:
        if basis == schedule.BASIS_ACTUAL_DAYS:
            return None, "milestone origin is after this report end"
        return None, "no elapsed-days basis (enter the milestone origin on the first report)"
    if basis == schedule.BASIS_FIRST_REPORT:
        return None, "only relative elapsed days from the first submitted period; enter a milestone origin or programme start"
    if ledger is None:
        ledger = reports_svc._ledger(db, baseline)
    checkpoint = report.completed_plan_item_id
    source = ""
    if baseline.scope == "completion":
        history = db.scalars(select(OpsDailyReport).where(
            OpsDailyReport.organization_id == baseline.organization_id,
            OpsDailyReport.well_id == baseline.well_id,
            OpsDailyReport.scope == baseline.scope,
            OpsDailyReport.is_deleted.is_(False),
            OpsDailyReport.is_current.is_(True),
            OpsDailyReport.status.in_(analytics.VERIFIED),
        )).all()
        progress = analytics.completion_checkpoints(history, baseline, ledger)
        checkpoint, source = progress.get(report.id, (None, ""))
        ledger = None
    reading = schedule.position(
        rows,
        checkpoint_item_id=checkpoint,
        checkpoint_basis=source,
        elapsed_days=elapsed,
        elapsed_basis=basis,
        ledger=ledger,
        as_of=report.period_end_at,
        confirmed_report_id=report.id,
    )
    if not reading.known:
        return None, reading.basis
    return reading.days, reading.basis
