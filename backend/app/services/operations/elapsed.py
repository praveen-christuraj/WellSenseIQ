"""Elapsed days by hole section, phase, sub-phase and activity (Operations).

Decision D5/D6: elapsed days = sum of the logged block durations ÷ 1440. NPT and
UPA time are included (they are part of the elapsed well time). Only confirmed
reports count unless drafts are included. Final output is days only (D6): no
hours are returned.

This module reads ``ops_*`` tables and master-data labels only. It never reads
the Costing (``daily_cost_*`` / ``afe*``) tables; see docs/operations-costing-decoupling.md.
Minutes are summed as integers and converted once, so totals are exact.
"""

from datetime import date

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.time import WAT_LABEL, WAT_TZ_NAME, wat_now
from app.models.operations import OpsActivityBlock, OpsDailyReport
from app.models.rig_well import Rig, Well
from app.services.operations.report_labels import report_labels


def _days(minutes: int) -> float:
    return round(minutes / 1440.0, 3)


def _share(part: int, whole: int) -> float:
    return round(part / whole * 100.0, 2) if whole else 0.0


def _bucket(block: OpsActivityBlock) -> str:
    """Same precedence as the Operation Summary: NPT first, then UPA, otherwise PT (slow progress included)."""
    if block.classification == "NPT" or block.allocation == "NPT":
        return "npt"
    if block.classification == "UPA" or block.allocation == "UPA":
        return "upa"
    return "pt"


def elapsed_days_summary(
    db: Session,
    organization_id: str,
    well_id: str,
    *,
    scope: str | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    include_drafts: bool = True,
) -> dict:
    well = db.scalar(select(Well).where(
        Well.id == well_id,
        Well.organization_id == organization_id,
        Well.is_deleted.is_(False),
    ))
    if well is None:
        raise HTTPException(404, "Well not found in this workspace.")
    rig = db.get(Rig, well.rig_id) if getattr(well, "rig_id", None) else None

    statement = (
        select(OpsActivityBlock, OpsDailyReport.report_date, OpsDailyReport.id)
        .join(OpsDailyReport, OpsActivityBlock.report_id == OpsDailyReport.id)
        .where(
            OpsActivityBlock.organization_id == organization_id,
            OpsActivityBlock.is_deleted.is_(False),
            OpsDailyReport.organization_id == organization_id,
            OpsDailyReport.well_id == well_id,
            OpsDailyReport.is_deleted.is_(False),
        )
    )
    if scope:
        statement = statement.where(OpsDailyReport.scope == scope)
    if not include_drafts:
        statement = statement.where(OpsDailyReport.status.in_(("submitted", "approved")))
    if date_from:
        statement = statement.where(OpsDailyReport.report_date >= date_from)
    if date_to:
        statement = statement.where(OpsDailyReport.report_date <= date_to)
    found = db.execute(statement).all()

    labels = report_labels(db, organization_id)
    groups: dict[tuple, dict] = {}
    total_minutes = 0
    bucket_minutes = {"pt": 0, "upa": 0, "npt": 0}
    report_ids: set[str] = set()
    days_with_logs: set[date] = set()
    first_date: date | None = None
    last_date: date | None = None
    for block, report_date, report_id in found:
        minutes = int(block.duration_minutes or 0)
        key = (block.hole_section_id, block.phase_id, block.sub_phase_id, block.activity_id)
        group = groups.setdefault(key, {
            "hole_section_label": labels["hole_section"].get(block.hole_section_id, "") if block.hole_section_id else "",
            "phase_label": labels["phase"].get(block.phase_id, "") if block.phase_id else "",
            "sub_phase_label": labels["sub_phase"].get(block.sub_phase_id, "") if block.sub_phase_id else "",
            "activity_label": labels["activity"].get(block.activity_id, "") if block.activity_id else "",
            "activity_type": labels["activity_type"].get(block.activity_id, "") if block.activity_id else "",
            "minutes": 0, "pt": 0, "upa": 0, "npt": 0, "entries": 0, "reports": set(),
            "first_sort": (report_date, block.sequence_no),
        })
        group["minutes"] += minutes
        group["entries"] += 1
        group["reports"].add(report_id)
        group["first_sort"] = min(group["first_sort"], (report_date, block.sequence_no))
        bucket = _bucket(block)
        group[bucket] += minutes
        bucket_minutes[bucket] += minutes
        total_minutes += minutes
        report_ids.add(report_id)
        days_with_logs.add(report_date)
        first_date = report_date if first_date is None or report_date < first_date else first_date
        last_date = report_date if last_date is None or report_date > last_date else last_date

    rows = []
    for group in sorted(groups.values(), key=lambda g: g["first_sort"]):
        rows.append({
            "hole_section_label": group["hole_section_label"],
            "phase_label": group["phase_label"],
            "sub_phase_label": group["sub_phase_label"],
            "activity_label": group["activity_label"],
            "activity_type": group["activity_type"],
            "entries": group["entries"],
            "reports": len(group["reports"]),
            "elapsed_days": _days(group["minutes"]),
            "share_pct": _share(group["minutes"], total_minutes),
            "pt_days": _days(group["pt"]),
            "upa_days": _days(group["upa"]),
            "npt_days": _days(group["npt"]),
        })

    phase_ids = {block.phase_id for block, _, _ in found if block.phase_id}
    activity_ids = {block.activity_id for block, _, _ in found if block.activity_id}
    return {
        "generated_at": wat_now(),
        "timezone": WAT_TZ_NAME,
        "timezone_label": WAT_LABEL,
        "well_id": well.id,
        "well_code": well.well_code,
        "well_name": well.well_name,
        "rig_code": rig.rig_code if rig else "",
        "scope": scope or "",
        "date_from": date_from,
        "date_to": date_to,
        "include_drafts": include_drafts,
        "kpis": {
            "total_days": _days(total_minutes),
            "entries": len(found),
            "reports": len(report_ids),
            "days_with_logs": len(days_with_logs),
            "phases": len(phase_ids),
            "activities": len(activity_ids),
            "pt_share_pct": _share(bucket_minutes["pt"], total_minutes),
            "upa_share_pct": _share(bucket_minutes["upa"], total_minutes),
            "npt_share_pct": _share(bucket_minutes["npt"], total_minutes),
            "first_date": first_date,
            "last_date": last_date,
        },
        "rows": rows,
    }
