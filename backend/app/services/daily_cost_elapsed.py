"""Elapsed Hours (Costing): elapsed days by date, hole section, phase and activity.

Costing module only. Reads ``daily_cost_*`` tables and the AFE configuration
scope. It never reads ``ops_*`` tables (docs/operations-costing-decoupling.md).

Measure, as amended by D6 (docs/casing-policy-elapsed-time-unplanned-section-plan.md §10.1):
- hour-booked Day Rate service line: hours ÷ 24 (days);
- day-booked Day Rate service line: days as entered;
- Mobilization, Demobilization and Fixed Charge contribute nothing.

Within one allocation (well, date, classification, sheet, activity, sub-activity,
hole section, phase) the greatest value is counted once, so repeated service
charges do not double count. Hour-booked lines are capped at 24 h, day-booked at
1.000 day. Output is days only, to three decimals.

A sheet date with no allocation is listed as "No activity recorded" (§10.1).
Unplanned-section service lines are Day Rate lines like any other and count here.

The shared ``record_service_allocation`` (services/operational_time.py) is hours-only
and is used by the dashboard and the usage report, so it is not changed; this module
applies the same key rule to both units.
"""

from collections import defaultdict
from datetime import date
from decimal import ROUND_HALF_UP, Decimal

from fastapi import HTTPException
from sqlalchemy import exists, select, union_all
from sqlalchemy.orm import Session

from app.core.time import WAT_LABEL, WAT_TZ_NAME, wat_now
from app.models.afe import Afe
from app.models.daily_cost import DailyCostEntry, DailyCostServiceLine, DailyCostServiceRateItem
from app.models.rig_well import Rig, Well
from app.services.operational_time import ONE_TIME_SERVICE_CATEGORIES

ZERO = Decimal("0")
ONE = Decimal("1")
HOURS_PER_DAY = Decimal("24")
NO_ACTIVITY = "No activity recorded"
CLASSIFICATIONS = ("Planned", "UPA", "NPT")


def _q3(value: Decimal) -> Decimal:
    return value.quantize(Decimal("0.001"), rounding=ROUND_HALF_UP)


def _day_value(quantity_unit: str | None, quantity: Decimal | None) -> Decimal | None:
    """Days for one Day Rate line, or None when it is not an elapsed-time line (D6)."""
    amount = Decimal(str(quantity or 0))
    if quantity_unit == "hours":
        return min(amount, HOURS_PER_DAY) / HOURS_PER_DAY
    if quantity_unit == "days":
        return min(amount, ONE)
    return None


def _service_lines(
    db: Session,
    organization_id: str,
    well_id: str,
    *,
    scope: str | None,
    date_from: date | None,
    date_to: date | None,
    include_draft: bool,
):
    conditions = [
        DailyCostEntry.organization_id == organization_id,
        DailyCostEntry.is_deleted.is_(False),
        DailyCostEntry.well_id == well_id,
        DailyCostServiceLine.organization_id == organization_id,
    ]
    if scope:
        conditions.append(Afe.configuration_scope == scope)
    if date_from is not None:
        conditions.append(DailyCostEntry.cost_date >= date_from)
    if date_to is not None:
        conditions.append(DailyCostEntry.cost_date <= date_to)
    if not include_draft:
        conditions.append(DailyCostEntry.status == "submitted")

    labels = (
        DailyCostServiceLine.activity_name_snapshot,
        DailyCostServiceLine.sub_activity_code_snapshot,
        DailyCostServiceLine.sub_activity_name_snapshot,
        DailyCostServiceLine.section_name_snapshot,
        DailyCostServiceLine.phase_name_snapshot,
    )
    # The sheet holds no depth; each cost line records the actual depth it was booked at.
    common = (
        DailyCostEntry.id, DailyCostEntry.cost_date, DailyCostServiceLine.classification,
        DailyCostServiceLine.activity_id, DailyCostServiceLine.sub_activity_id,
        DailyCostServiceLine.hole_section_id, DailyCostServiceLine.phase_id, *labels,
        DailyCostServiceLine.actual_depth,
    )
    joined = (
        select(*common, DailyCostServiceRateItem.charge_category, DailyCostServiceRateItem.quantity_unit,
               DailyCostServiceRateItem.quantity)
        .select_from(DailyCostServiceLine)
        .join(DailyCostEntry, DailyCostServiceLine.entry_id == DailyCostEntry.id)
        .join(Afe, DailyCostEntry.afe_id == Afe.id)
        .join(DailyCostServiceRateItem, DailyCostServiceRateItem.service_line_id == DailyCostServiceLine.id)
    )
    # Lines with rate items carry the Day Rate basis and category on each rate item.
    component = joined.where(
        *conditions,
        DailyCostServiceRateItem.charging_basis == "Day Rate",
        DailyCostServiceRateItem.charge_category.not_in(tuple(ONE_TIME_SERVICE_CATEGORIES)),
    )
    # Legacy lines (no rate items) carry them on the line itself.
    legacy = (
        select(*common, DailyCostServiceLine.charge_category, DailyCostServiceLine.quantity_unit,
               DailyCostServiceLine.quantity)
        .select_from(DailyCostServiceLine)
        .join(DailyCostEntry, DailyCostServiceLine.entry_id == DailyCostEntry.id)
        .join(Afe, DailyCostEntry.afe_id == Afe.id)
        .where(
            *conditions,
            DailyCostServiceLine.charging_basis == "Day Rate",
            DailyCostServiceLine.charge_category.not_in(tuple(ONE_TIME_SERVICE_CATEGORIES)),
            ~exists(select(1).where(DailyCostServiceRateItem.service_line_id == DailyCostServiceLine.id)),
        )
    )
    return db.execute(union_all(component, legacy)).all()


def elapsed_hours_summary(
    db: Session,
    organization_id: str,
    well_id: str,
    *,
    scope: str | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    include_draft: bool = True,
) -> dict:
    well = db.scalar(select(Well).where(
        Well.id == well_id,
        Well.organization_id == organization_id,
        Well.is_deleted.is_(False),
    ))
    if well is None:
        raise HTTPException(404, "Well not found in this workspace.")
    rig = db.get(Rig, well.rig_id) if getattr(well, "rig_id", None) else None

    # Sheets in the window, for the depth column and the "no activity recorded" days.
    sheet_conditions = [
        DailyCostEntry.organization_id == organization_id,
        DailyCostEntry.is_deleted.is_(False),
        DailyCostEntry.well_id == well_id,
    ]
    sheet_statement = select(DailyCostEntry.id, DailyCostEntry.cost_date).join(
        Afe, DailyCostEntry.afe_id == Afe.id
    )
    if scope:
        sheet_conditions.append(Afe.configuration_scope == scope)
    if date_from is not None:
        sheet_conditions.append(DailyCostEntry.cost_date >= date_from)
    if date_to is not None:
        sheet_conditions.append(DailyCostEntry.cost_date <= date_to)
    if not include_draft:
        sheet_conditions.append(DailyCostEntry.status == "submitted")
    sheets = db.execute(sheet_statement.where(*sheet_conditions)).all()
    sheet_dates: set[date] = {cost_date for _entry_id, cost_date in sheets}
    depth_by_date: dict[date, Decimal] = {}

    # One value per allocation: the greatest, counted once (D6 / §10.1).
    allocations: dict[tuple, Decimal] = {}
    names: dict[tuple, dict[str, str]] = {}
    for row in _service_lines(db, organization_id, well_id, scope=scope, date_from=date_from,
                              date_to=date_to, include_draft=include_draft):
        (entry_id, cost_date, classification, activity_id, sub_activity_id, section_id, phase_id,
         activity_name, sub_code, sub_name, section_name, phase_name, depth, _category, unit, quantity) = row
        value = _day_value(unit, quantity)
        if value is None:
            continue
        key = (cost_date, str(classification), entry_id, activity_id or "", sub_activity_id or "",
               section_id or "", phase_id or "")
        allocations[key] = max(allocations.get(key, ZERO), value)
        if depth is not None and (cost_date not in depth_by_date or depth > depth_by_date[cost_date]):
            depth_by_date[cost_date] = Decimal(str(depth))
        names.setdefault(key, {
            "activity": activity_name or "", "sub_code": sub_code or "", "sub_name": sub_name or "",
            "section": section_name or "", "phase": phase_name or "",
        })

    # Group by date × hole section × phase × activity & sub-activity (classification summed here).
    groups: dict[tuple, dict] = {}
    class_days: dict[str, Decimal] = defaultdict(lambda: ZERO)
    day_totals: dict[date, Decimal] = defaultdict(lambda: ZERO)
    for key, value in allocations.items():
        cost_date, classification, _entry, activity_id, sub_id, section_id, phase_id = key
        group_key = (cost_date, section_id, phase_id, activity_id, sub_id)
        group = groups.setdefault(group_key, {"days": ZERO, "names": names[key]})
        group["days"] += value
        class_days[classification] += value
        day_totals[cost_date] += value

    rows = []
    for group_key in sorted(groups, key=lambda k: (k[0], str(k[1] or ""), str(k[2] or ""), str(k[3] or ""), str(k[4] or ""))):
        cost_date, _section, _phase, _activity, _sub = group_key
        group = groups[group_key]
        n = group["names"]
        activity = n["activity"]
        sub = " ".join(part for part in (n["sub_code"], n["sub_name"]) if part)
        rows.append({
            "date": cost_date,
            "depth_m": float(depth_by_date[cost_date]) if cost_date in depth_by_date else None,
            "hole_section_label": n["section"],
            "phase_label": n["phase"],
            "activity_label": activity,
            "sub_activity_label": sub,
            "activity_sub_label": " — ".join(part for part in (activity, sub) if part),
            "no_activity": False,
            "elapsed_days": float(_q3(group["days"])),
        })

    # Sheet dates with no allocation: shown, not hidden (§10.1).
    for cost_date in sorted(sheet_dates - set(day_totals)):
        rows.append({
            "date": cost_date,
            "depth_m": float(depth_by_date[cost_date]) if cost_date in depth_by_date else None,
            "hole_section_label": "",
            "phase_label": "",
            "activity_label": NO_ACTIVITY,
            "sub_activity_label": "",
            "activity_sub_label": NO_ACTIVITY,
            "no_activity": True,
            "elapsed_days": 0.0,
        })
    rows.sort(key=lambda r: (r["date"], r["no_activity"], r["hole_section_label"], r["phase_label"], r["activity_label"]))

    total = sum(day_totals.values(), ZERO)
    allocated_dates = [d for d, v in day_totals.items() if v > ZERO]
    partial_days = [d for d in allocated_dates if day_totals[d] < ONE]
    sections = {r["hole_section_label"] for r in rows if not r["no_activity"] and r["hole_section_label"]}
    phases = {r["phase_label"] for r in rows if not r["no_activity"] and r["phase_label"]}
    activities = {r["activity_label"] for r in rows if not r["no_activity"] and r["activity_label"]}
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
        "include_draft": include_draft,
        "kpis": {
            "total_days": float(_q3(total)),
            "days_with_allocation": len(allocated_dates),
            "avg_days_per_allocated_day": float(_q3(total / len(allocated_dates))) if allocated_dates else 0.0,
            "planned_days": float(_q3(class_days["Planned"])),
            "upa_days": float(_q3(class_days["UPA"])),
            "npt_days": float(_q3(class_days["NPT"])),
            "sections": len(sections),
            "phases": len(phases),
            "activities": len(activities),
            "partial_days": len(partial_days),
            "no_activity_days": len(sheet_dates - set(day_totals)),
            "first_date": min(allocated_dates or sheet_dates, default=None),
            "last_date": max(allocated_dates or sheet_dates, default=None),
        },
        "rows": rows,
    }
