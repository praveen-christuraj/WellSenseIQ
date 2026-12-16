"""Elapsed time by hole section, phase, sub-phase and activity (Operations).

Exact integer minutes are summed per group via ``accounting.TimeBreakdown`` and
converted once:
  * Exact hours (``ROUND_HALF_UP``, 3 decimal places) are returned alongside
    reconciled 3-decimal days (Hamilton largest-remainder with deterministic
    tie-break: largest remainder -> largest raw minutes -> canonical order).
  * Both axes are tracked cleanly: Allocation (PT + UPA + NPT == elapsed; SP is
    a strictly non-additive subset of PT) and Activity type (Planned + UPA +
    NPT == elapsed). Legacy full-line ``allocation='SP'`` folds into PT and is
    surfaced separately in ``legacy_sp_hours``.
  * Defaults to confirmed reports only (``include_drafts=False``). Rejected
    reports are excluded from draft totals and counted separately.
  * When ``scope`` is omitted, drilling and completion are kept in separate
    ``scope_sections`` and labelled with ``well-scope-days`` / ``well-scope-hours``
    when both scopes are present, instead of silently merging them.

This module reads ``ops_*`` tables and master-data labels only. It never reads
Costing tables.
"""

from datetime import date

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.time import WAT_LABEL, WAT_TZ_NAME, wat_now
from app.domain.operations.accounting import (
    TimeBreakdown,
    day_unit_label,
    days_float,
    hour_unit_label,
    hours_float,
    pct_float,
    reconcile_days,
    reconcile_hours,
    reconcile_pcts,
    report_included_statuses,
)
from app.models.operations import OpsActivityBlock, OpsDailyReport
from app.models.rig_well import Rig, Well
from app.services.operations.report_labels import report_labels


def _build_section(
    found: list[tuple[OpsActivityBlock, date, str, str]],
    labels: dict,
    *,
    scope_count: int,
    confirmed_reports: int,
    draft_reports: int,
    rejected_reports: int,
    include_scope_in_key: bool,
) -> tuple[dict, list[dict]]:
    groups: dict[tuple, dict] = {}
    total_tb = TimeBreakdown()
    report_ids: set[str] = set()
    days_with_logs: set[date] = set()
    first_date: date | None = None
    last_date: date | None = None
    phase_ids: set[str] = set()
    activity_ids: set[str] = set()

    for block, report_date, report_id, r_scope in found:
        key = (
            r_scope if include_scope_in_key else "",
            block.hole_section_id,
            block.phase_id,
            block.sub_phase_id,
            block.activity_id,
        )
        group = groups.setdefault(
            key,
            {
                "scope": r_scope,
                "hole_section_label": labels["hole_section"].get(block.hole_section_id, "") if block.hole_section_id else "",
                "phase_label": labels["phase"].get(block.phase_id, "") if block.phase_id else "",
                "sub_phase_label": labels["sub_phase"].get(block.sub_phase_id, "") if block.sub_phase_id else "",
                "activity_label": labels["activity"].get(block.activity_id, "") if block.activity_id else "",
                "activity_type": labels["activity_type"].get(block.activity_id, "") if block.activity_id else "",
                "tb": TimeBreakdown(),
                "entries": 0,
                "reports": set(),
                "first_sort": (r_scope, report_date, block.sequence_no),
            },
        )
        group["tb"].add_block(block)
        group["entries"] += 1
        group["reports"].add(report_id)
        group["first_sort"] = min(group["first_sort"], (r_scope, report_date, block.sequence_no))
        total_tb.add_block(block)
        report_ids.add(report_id)
        days_with_logs.add(report_date)
        if block.phase_id:
            phase_ids.add(block.phase_id)
        if block.activity_id:
            activity_ids.add(block.activity_id)
        first_date = report_date if first_date is None or report_date < first_date else first_date
        last_date = report_date if last_date is None or report_date > last_date else last_date

    ordered = sorted(groups.values(), key=lambda g: g["first_sort"])
    row_keys = [str(i) for i in range(len(ordered))]
    row_min_map = {str(i): g["tb"].logged_minutes for i, g in enumerate(ordered)}
    total_days_dec, row_days_map = reconcile_days(row_min_map, row_keys, total_minutes=total_tb.logged_minutes)
    total_hours_dec, row_hours_map = reconcile_hours(row_min_map, row_keys, total_minutes=total_tb.logged_minutes)
    row_shares_map = reconcile_pcts(row_min_map, row_keys, places=2)

    rows: list[dict] = []
    for i, group in enumerate(ordered):
        rk = str(i)
        tb: TimeBreakdown = group["tb"]
        _, alloc_days = reconcile_days(
            tb.allocation_map, ("PT", "UPA", "NPT"), target_total_days=row_days_map[rk]
        )
        _, alloc_hours = reconcile_hours(
            tb.allocation_map, ("PT", "UPA", "NPT"), target_total_hours=row_hours_map[rk]
        )
        _, act_days = reconcile_days(
            tb.activity_map, ("Planned", "UPA", "NPT"), target_total_days=row_days_map[rk]
        )
        _, act_hours = reconcile_hours(
            tb.activity_map, ("Planned", "UPA", "NPT"), target_total_hours=row_hours_map[rk]
        )
        rows.append(
            {
                "scope": group["scope"],
                "hole_section_label": group["hole_section_label"],
                "phase_label": group["phase_label"],
                "sub_phase_label": group["sub_phase_label"],
                "activity_label": group["activity_label"],
                "activity_type": group["activity_type"],
                "entries": group["entries"],
                "reports": len(group["reports"]),
                "elapsed_minutes": tb.logged_minutes,
                "elapsed_hours": float(row_hours_map[rk]),
                "elapsed_days": float(row_days_map[rk]),
                "share_pct": float(row_shares_map[rk]),
                "pt_hours": float(alloc_hours["PT"]),
                "pt_days": float(alloc_days["PT"]),
                "upa_hours": float(alloc_hours["UPA"]),
                "upa_days": float(alloc_days["UPA"]),
                "npt_hours": float(alloc_hours["NPT"]),
                "npt_days": float(alloc_days["NPT"]),
                "sp_hours": hours_float(tb.sp_minutes),
                "sp_days": days_float(tb.sp_minutes),
                "legacy_sp_hours": hours_float(tb.legacy_sp_minutes),
                "planned_hours": float(act_hours["Planned"]),
                "planned_days": float(act_days["Planned"]),
                "act_upa_hours": float(act_hours["UPA"]),
                "act_upa_days": float(act_days["UPA"]),
                "act_npt_hours": float(act_hours["NPT"]),
                "act_npt_days": float(act_days["NPT"]),
            }
        )

    _, tot_alloc_days = reconcile_days(
        total_tb.allocation_map, ("PT", "UPA", "NPT"), target_total_days=total_days_dec
    )
    _, tot_alloc_hours = reconcile_hours(
        total_tb.allocation_map, ("PT", "UPA", "NPT"), target_total_hours=total_hours_dec
    )
    alloc_pcts = total_tb.allocation_pcts(places=2)

    kpis = {
        "total_minutes": total_tb.logged_minutes,
        "total_hours": float(total_hours_dec),
        "total_days": float(total_days_dec),
        "entries": len(found),
        "reports": len(report_ids),
        "confirmed_reports": confirmed_reports,
        "draft_reports": draft_reports,
        "rejected_reports": rejected_reports,
        "days_with_logs": len(days_with_logs),
        "phases": len(phase_ids),
        "activities": len(activity_ids),
        "pt_hours": float(tot_alloc_hours["PT"]),
        "pt_days": float(tot_alloc_days["PT"]),
        "upa_hours": float(tot_alloc_hours["UPA"]),
        "upa_days": float(tot_alloc_days["UPA"]),
        "npt_hours": float(tot_alloc_hours["NPT"]),
        "npt_days": float(tot_alloc_days["NPT"]),
        "sp_hours": hours_float(total_tb.sp_minutes),
        "sp_days": days_float(total_tb.sp_minutes),
        "sp_share_of_pt_pct": pct_float(total_tb.sp_minutes, total_tb.pt_minutes, places=2),
        "legacy_sp_hours": hours_float(total_tb.legacy_sp_minutes),
        "pt_share_pct": float(alloc_pcts["PT"]),
        "upa_share_pct": float(alloc_pcts["UPA"]),
        "npt_share_pct": float(alloc_pcts["NPT"]),
        "time_unit_label": day_unit_label(1, scope_count),
        "hour_unit_label": hour_unit_label(1, scope_count),
        "first_date": first_date,
        "last_date": last_date,
    }
    return kpis, rows


def elapsed_days_summary(
    db: Session,
    organization_id: str,
    well_id: str,
    *,
    scope: str | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    include_drafts: bool = False,
) -> dict:
    well = db.scalar(
        select(Well).where(
            Well.id == well_id,
            Well.organization_id == organization_id,
            Well.is_deleted.is_(False),
        )
    )
    if well is None:
        raise HTTPException(404, "Well not found in this workspace.")
    rig = db.get(Rig, well.rig_id) if getattr(well, "rig_id", None) else None

    included_statuses = report_included_statuses(include_drafts)
    base_filters = [
        OpsDailyReport.organization_id == organization_id,
        OpsDailyReport.well_id == well_id,
        OpsDailyReport.is_deleted.is_(False),
        OpsDailyReport.is_current.is_(True),
    ]
    if scope:
        base_filters.append(OpsDailyReport.scope == scope)
    if date_from:
        base_filters.append(OpsDailyReport.report_date >= date_from)
    if date_to:
        base_filters.append(OpsDailyReport.report_date <= date_to)

    # Count report statuses separately so rejected rows never fold into draft totals.
    status_rows = db.execute(
        select(OpsDailyReport.scope, OpsDailyReport.status, func.count(OpsDailyReport.id))
        .where(*base_filters)
        .group_by(OpsDailyReport.scope, OpsDailyReport.status)
    ).all()
    counts_by_scope: dict[str, dict[str, int]] = {}
    for r_scope, r_status, cnt in status_rows:
        bucket = counts_by_scope.setdefault(r_scope, {"confirmed": 0, "draft": 0, "rejected": 0})
        if r_status in ("submitted", "approved"):
            bucket["confirmed"] += int(cnt)
        elif r_status in ("draft", "in_review"):
            bucket["draft"] += int(cnt)
        elif r_status == "rejected":
            bucket["rejected"] += int(cnt)

    statement = (
        select(OpsActivityBlock, OpsDailyReport.report_date, OpsDailyReport.id, OpsDailyReport.scope)
        .join(OpsDailyReport, OpsActivityBlock.report_id == OpsDailyReport.id)
        .where(
            OpsActivityBlock.organization_id == organization_id,
            OpsActivityBlock.is_deleted.is_(False),
            OpsDailyReport.status.in_(included_statuses),
            *base_filters,
        )
    )
    found = [(b, rd, rid, sc) for b, rd, rid, sc in db.execute(statement).all()]
    labels = report_labels(db, organization_id)

    scopes_present = sorted({sc for _, _, _, sc in found} | set(counts_by_scope.keys()))
    if scope:
        scopes_present = [scope] if scope in scopes_present or found else []

    scope_sections: list[dict] = []
    for sc in scopes_present:
        sc_found = [item for item in found if item[3] == sc]
        sc_counts = counts_by_scope.get(sc, {"confirmed": 0, "draft": 0, "rejected": 0})
        sc_kpis, sc_rows = _build_section(
            sc_found,
            labels,
            scope_count=1,
            confirmed_reports=sc_counts["confirmed"],
            draft_reports=sc_counts["draft"],
            rejected_reports=sc_counts["rejected"],
            include_scope_in_key=False,
        )
        scope_sections.append({"scope": sc, "kpis": sc_kpis, "rows": sc_rows})

    tot_confirmed = sum(c["confirmed"] for c in counts_by_scope.values())
    tot_draft = sum(c["draft"] for c in counts_by_scope.values())
    tot_rejected = sum(c["rejected"] for c in counts_by_scope.values())
    scope_count = max(1, len(scopes_present)) if not scope else 1
    kpis, rows = _build_section(
        found,
        labels,
        scope_count=scope_count,
        confirmed_reports=tot_confirmed,
        draft_reports=tot_draft,
        rejected_reports=tot_rejected,
        include_scope_in_key=not bool(scope),
    )

    return {
        "generated_at": wat_now(),
        "timezone": WAT_TZ_NAME,
        "timezone_label": WAT_LABEL,
        "well_id": well.id,
        "well_code": well.well_code,
        "well_name": well.well_name,
        "rig_code": rig.rig_code if rig else "",
        "scope": scope or "",
        "scopes_present": scopes_present,
        "scope_sections": scope_sections,
        "date_from": date_from,
        "date_to": date_to,
        "include_drafts": include_drafts,
        "kpis": kpis,
        "rows": rows,
    }
