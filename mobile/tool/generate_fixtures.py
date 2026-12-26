#!/usr/bin/env python3
"""Generate the pilot's synthetic fixture payloads.

This is **development tooling**, not application code and not a business
calculation service. It builds small, internally consistent payloads in the exact
shape of ``GET /api/v1/dashboard/business`` and its well-detail route so the
Flutter pilot can be demonstrated without a staging workspace.

Rules it follows:

* every payload carries ``synthetic: true`` and ``fixture_id`` so the app can
  label it on screen;
* money is written as a decimal **string** with three places, matching the API;
* aggregates are the sum of the generated rows they represent, so nothing on
  screen contradicts the trend the user can open;
* the vocabulary is the product's own (well statuses ``active`` / ``final_review``
  / ``upcoming``, AFE types ``Drilling`` / ``Completion``, AFE statuses
  ``draft`` / ``submitted`` / ``review`` / ``approval``).

Run from ``mobile/``: ``python3 tool/generate_fixtures.py``.
"""

from __future__ import annotations

import json
import pathlib
from decimal import Decimal

ROOT = pathlib.Path(__file__).resolve().parent.parent
OUT = ROOT / "assets" / "fixtures"
FIXTURE_ID = "PILOT-FIXTURE-001"
GENERATED_AT = "2026-03-31T18:05:00"


def money(value: Decimal) -> str:
    return f"{value.quantize(Decimal('0.001')):f}"


def pct(numerator: Decimal, denominator: Decimal) -> str | None:
    """Percentage with one decimal, or None when the denominator is zero.

    The API shows "unavailable" rather than 0% for a zero denominator; the
    fixture does the same so the pilot's "never show zero for unknown" rule is
    exercised by the synthetic data too.
    """
    if denominator == 0:
        return None
    return f"{(numerator / denominator * 100).quantize(Decimal('0.1')):f}"


WELLS = [
    {
        "well_id": "well-alpha-1",
        "well_code": "ALPHA-1",
        "well_name": "Alpha Deep 1",
        "well_location": "Alpha Field",
        "block": "OML-11",
        "status": "active",
        "config_status": "configured",
        "rig_id": "rig-11",
        "rig_code": "RIG-11",
        "rig_name": "Rig 11 Land",
        "depths": ("0.000", "3500.000", "3180.000"),
        "plan": ("30.000", "15.000"),
        "afe": [
            {
                "afe_id": "afe-alpha-drl",
                "afe_code": "AFE-A1-DRL",
                "afe_name": "Alpha Deep 1 - Drilling",
                "afe_type": "Drilling",
                "configuration_scope": "drilling",
                "status": "approval",
                "afe_amount": Decimal("3000000.000"),
                "sow_adjusted": Decimal("120000.000"),
                "sow_revision": 2,
                "currency": "USD",
                "first_day": 5,
                "days": 61,
                "base": Decimal("58000.000"),
                "npt_hours": Decimal("96.000"),
                "upa_hours": Decimal("48.000"),
                "services_share": Decimal("0.46"),
                "consumables_share": Decimal("0.22"),
                "tangibles_share": Decimal("0.18"),
            },
            {
                "afe_id": "afe-alpha-cmp",
                "afe_code": "AFE-A1-CMP",
                "afe_name": "Alpha Deep 1 - Completion",
                "afe_type": "Completion",
                "configuration_scope": "completion",
                "status": "submitted",
                "afe_amount": Decimal("1200000.000"),
                "sow_adjusted": Decimal("0.000"),
                "sow_revision": 0,
                "currency": "USD",
                "first_day": 60,
                "days": 21,
                "base": Decimal("21000.000"),
                "npt_hours": Decimal("24.000"),
                "upa_hours": Decimal("0.000"),
                "services_share": Decimal("0.52"),
                "consumables_share": Decimal("0.30"),
                "tangibles_share": Decimal("0.10"),
            },
        ],
        "draft_days": [40, 41],
    },
    {
        "well_id": "well-bravo-2",
        "well_code": "BRAVO-2",
        "well_name": "Bravo South 2",
        "well_location": "Bravo Field",
        "block": "OML-11",
        "status": "final_review",
        "config_status": "configured",
        "rig_id": "rig-11",
        "rig_code": "RIG-11",
        "rig_name": "Rig 11 Land",
        "depths": ("0.000", "4200.000", "4185.000"),
        "plan": ("42.000", "0.000"),
        "afe": [
            {
                "afe_id": "afe-bravo-drl",
                "afe_code": "AFE-B2-DRL",
                "afe_name": "Bravo South 2 - Drilling",
                "afe_type": "Drilling",
                "configuration_scope": "drilling",
                "status": "approval",
                "afe_amount": Decimal("6250000.000"),
                "sow_adjusted": Decimal("0.000"),
                "sow_revision": 0,
                "currency": "USD",
                "first_day": 2,
                "days": 88,
                "base": Decimal("74000.000"),
                "npt_hours": Decimal("168.000"),
                "upa_hours": Decimal("72.000"),
                "services_share": Decimal("0.44"),
                "consumables_share": Decimal("0.24"),
                "tangibles_share": Decimal("0.20"),
            },
            {
                "afe_id": "afe-bravo-ext",
                "afe_code": "AFE-B2-EXT",
                "afe_name": "Bravo South 2 - Extended reach trial",
                "afe_type": "Drilling",
                "configuration_scope": "drilling",
                "status": "review",
                "afe_amount": Decimal("850000.000"),
                "sow_adjusted": Decimal("0.000"),
                "sow_revision": 0,
                "currency": "EUR",
                "first_day": 60,
                "days": 12,
                "base": Decimal("9000.000"),
                "npt_hours": Decimal("0.000"),
                "upa_hours": Decimal("0.000"),
                "services_share": Decimal("0.60"),
                "consumables_share": Decimal("0.20"),
                "tangibles_share": Decimal("0.10"),
            },
        ],
        "draft_days": [86, 87, 88],
    },
    {
        "well_id": "well-charlie-3",
        "well_code": "CHARLIE-3",
        "well_name": "Charlie Prospect 3",
        "well_location": "Charlie Field",
        "block": "OML-07",
        "status": "upcoming",
        "config_status": "draft",
        "rig_id": "rig-07",
        "rig_code": "RIG-07",
        "rig_name": "Rig 07 Barge",
        "depths": ("0.000", "2800.000", None),
        "plan": ("26.000", "8.000"),
        "afe": [
            {
                "afe_id": "afe-charlie-drl",
                "afe_code": "AFE-C3-DRL",
                "afe_name": "Charlie Prospect 3 - Drilling",
                "afe_type": "Drilling",
                "configuration_scope": "drilling",
                "status": "draft",
                "afe_amount": Decimal("2400000.000"),
                "sow_adjusted": Decimal("0.000"),
                "sow_revision": 0,
                "currency": "USD",
                "first_day": 0,
                "days": 0,
                "base": Decimal("0.000"),
                "npt_hours": Decimal("0.000"),
                "upa_hours": Decimal("0.000"),
                "services_share": Decimal("0.50"),
                "consumables_share": Decimal("0.24"),
                "tangibles_share": Decimal("0.16"),
            },
        ],
        "draft_days": [],
    },
]

# A day index maps onto a real cost date so the trend axis is a date, not an index.
DAY_ONE = (2026, 1, 1)
MONTH_LENGTHS = [31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31]


def date_for(day_index: int) -> str:
    """Day 1 is 2026-01-01; the fixture period is the first quarter of 2026."""
    remaining = day_index
    month = 1
    while remaining > MONTH_LENGTHS[month - 1]:
        remaining -= MONTH_LENGTHS[month - 1]
        month += 1
    return f"2026-{month:02d}-{remaining:02d}"


def build_daily(well: dict, include_draft: bool) -> list[dict]:
    """Daily cost points for one well, submitted only or with drafts."""
    points: list[dict] = []
    cumulative = Decimal("0.000")
    for afe in well["afe"]:
        if afe["currency"] != "USD":
            # Kept out of the currency-filtered roll-up exactly as the API does,
            # so "excluded AFEs" is visible rather than silently merged.
            continue
        for offset in range(afe["days"]):
            day_index = afe["first_day"] + offset
            if day_index <= 0:
                continue
            is_draft = day_index in well["draft_days"]
            if is_draft and not include_draft:
                continue
            # A shallow decline plus a mid-well complication, so the chart has a
            # shape worth reading and the reconciliation flag has a cause.
            cost = afe["base"] * (Decimal("1.0") - Decimal(offset) / Decimal(400))
            if offset == 18:
                cost += Decimal("285000.000")
            if offset == 19:
                cost += Decimal("120000.000")
            if offset == 41:
                cost += Decimal("96000.000")
            cost = cost.quantize(Decimal("0.001"))
            npt = afe["npt_hours"] / Decimal(afe["days"]) if afe["npt_hours"] else Decimal("0")
            upa = afe["upa_hours"] / Decimal(afe["days"]) if afe["upa_hours"] else Decimal("0")
            cumulative += cost
            services = (cost * afe["services_share"]).quantize(Decimal("0.001"))
            consumables = (cost * afe["consumables_share"]).quantize(Decimal("0.001"))
            tangibles = (cost * afe["tangibles_share"]).quantize(Decimal("0.001"))
            other = cost - services - consumables - tangibles
            points.append(
                {
                    "cost_date": date_for(day_index),
                    "actual": money(cost),
                    "raw_actual": money(cost),
                    "reconciliation_adjustment": "0.000",
                    "lump_sum_reconciliation_adjustment": "0.000",
                    "cumulative": money(cumulative),
                    "npt": f"{npt.quantize(Decimal('0.001')):f}",
                    "upa": f"{upa.quantize(Decimal('0.001')):f}",
                    "tangibles": money(tangibles),
                    "operational": money(cost - tangibles - other),
                    "services": money(services),
                    "consumables": money(consumables),
                    "other_expenses": money(other),
                    "sheets": 1,
                    "status": "draft" if is_draft else "submitted",
                }
            )
    points.sort(key=lambda item: item["cost_date"])
    running = Decimal("0.000")
    for point in points:
        running += Decimal(point["actual"])
        point["cumulative"] = money(running)
        point.pop("status", None)
    return points


def sum_field(points: list[dict], field: str) -> Decimal:
    total = Decimal("0.000")
    for point in points:
        total += Decimal(point[field])
    return total


def build_scope(wells: list[dict], include_draft: bool) -> dict:
    daily = []
    well_rows = []
    afe_rows = []
    rig_totals: dict[str, dict] = {}
    total_planned_days = Decimal("0")
    total_actual_days = Decimal("0")
    total_npt_hours = Decimal("0")
    total_upa_hours = Decimal("0")
    total_depth_planned = Decimal("0")
    total_depth_actual = Decimal("0")
    currency_actual = Decimal("0.000")
    currency_afe = Decimal("0.000")
    currency_sow = Decimal("0.000")
    excluded_afes = 0
    excluded_entries = 0
    draft_sheets_total = 0

    for well in wells:
        well_daily = build_daily(well, include_draft)
        daily.extend(well_daily)
        actual = sum_field(well_daily, "actual")
        services = sum_field(well_daily, "services")
        consumables = sum_field(well_daily, "consumables")
        # Tangibles and other expenses stay in the roll-up but are not shown as
        # their own KPI on the mobile card set.
        npt_days = sum_field(well_daily, "npt")
        upa_days = sum_field(well_daily, "upa")
        usd_afes = [afe for afe in well["afe"] if afe["currency"] == "USD"]
        afe_amount = sum((afe["afe_amount"] for afe in usd_afes), Decimal("0.000"))
        sow_amount = sum((afe["sow_adjusted"] for afe in usd_afes), Decimal("0.000"))
        effective = afe_amount + sow_amount
        balance = effective - actual
        excluded_afes += len(well["afe"]) - len(usd_afes)
        excluded_entries += len(well["afe"]) - len(usd_afes)

        planned_days = Decimal(well["plan"][0]) + Decimal(well["plan"][1])
        actual_days = (
            Decimal(len(well_daily)) if well_daily else Decimal("0")
        )
        draft_sheets = 0
        if well_daily:
            last_date = well_daily[-1]["cost_date"]
            first_date = well_daily[0]["cost_date"]
            # Elapsed days between the first and last recorded cost date, the
            # basis the API labels `cost_dates` when no spud instant is recorded.
            from datetime import date

            first = date.fromisoformat(first_date)
            last = date.fromisoformat(last_date)
            actual_days = Decimal((last - first).days + 1)

        well_rows.append(
            {
                "well_id": well["well_id"],
                "well_code": well["well_code"],
                "well_name": well["well_name"],
                "well_location": well["well_location"],
                "block": well["block"],
                "status": well["status"],
                "config_status": well["config_status"],
                "depth_unit": "m",
                "configured_depth_unit": "m",
                "rig_id": well["rig_id"],
                "rig_code": well["rig_code"],
                "rig_name": well["rig_name"],
                "drilling_planned_days": well["plan"][0],
                "completion_planned_days": well["plan"][1],
                "planned_days": f"{planned_days.quantize(Decimal('0.001')):f}",
                "drilling_plan_adjusted": False,
                "completion_plan_adjusted": False,
                "section_count": 3,
                "planned_depth": well["depths"][1],
                "actual_depth": well["depths"][2],
                "depth_progress_percent": pct(Decimal(well["depths"][2] or "0"), Decimal(well["depths"][1])),
                "afe_count": len(usd_afes),
                "drilling_afe_count": len([a for a in usd_afes if a["afe_type"] == "Drilling"]),
                "completion_afe_count": len([a for a in usd_afes if a["afe_type"] == "Completion"]),
                "afe_amount": money(afe_amount),
                "sow_adjusted_amount": money(sow_amount) if sow_amount else None,
                "has_sow_adjustment": sow_amount > 0,
                "effective_afe_amount": money(effective),
                "afe_balance": money(balance) if well_daily else None,
                "utilisation_percent": pct(actual, effective) if well_daily else pct(Decimal("0"), effective),
                "over_budget": actual > effective,
                "actual_amount": money(actual) if well_daily else None,
                "raw_actual_amount": money(actual) if well_daily else None,
                "reconciled_amount": money(actual) if well_daily else None,
                "mud_reconciliation_adjustment": "0.000",
                "service_reconciliation_adjustment": "0.000",
                "consumable_reconciliation_adjustment": "0.000",
                "cost_reconciliation_adjustment": "0.000",
                "total_reconciliation_adjustment": "0.000",
                "has_cost_reconciliation": False,
                "has_any_reconciliation": False,
                "services_amount": money(services) if well_daily else None,
                "consumables_amount": money(consumables) if well_daily else None,
                "tangibles_amount": money(sum_field(well_daily, "tangibles")) if well_daily else None,
                "other_expenses_amount": money(sum_field(well_daily, "other_expenses")) if well_daily else None,
                "npt_amount": money(Decimal("0.000")) if well_daily else None,
                "upa_amount": money(Decimal("0.000")) if well_daily else None,
                "first_cost_date": well_daily[0]["cost_date"] if well_daily else None,
                "last_cost_date": well_daily[-1]["cost_date"] if well_daily else None,
                "actual_days": f"{actual_days.quantize(Decimal('0.001')):f}" if well_daily else None,
                "actual_days_basis": "cost_dates" if well_daily else "",
                "recorded_days": len({point["cost_date"] for point in well_daily}) if well_daily else None,
                "sheets": len(well_daily) if well_daily else None,
                "draft_sheets": draft_sheets,
                "npt_days": f"{npt_days.quantize(Decimal('0.001')):f}" if well_daily else None,
                "upa_days": f"{upa_days.quantize(Decimal('0.001')):f}" if well_daily else None,
                "currency": "USD",
            }
        )

        for afe in well["afe"]:
            is_excluded = afe["currency"] != "USD"
            # Each AFE's subtotal covers its own recorded days, so the sum of the
            # AFE positions equals the well total instead of double counting the
            # completion days inside the drilling position.
            afe_actual = sum_field(build_daily_for_afe(well, afe, include_draft), "actual")
            effective_afe = afe["afe_amount"] + afe["sow_adjusted"]
            afe_rows.append(
                {
                    "afe_id": afe["afe_id"],
                    "afe_code": afe["afe_code"],
                    "afe_name": afe["afe_name"],
                    "afe_type": afe["afe_type"],
                    "configuration_scope": afe["configuration_scope"],
                    "status": afe["status"],
                    "well_id": well["well_id"],
                    "well_code": well["well_code"],
                    "well_name": well["well_name"],
                    "rig_id": well["rig_id"],
                    "rig_code": well["rig_code"],
                    "rig_name": well["rig_name"],
                    "currency": afe["currency"],
                    "afe_amount": money(afe["afe_amount"]),
                    "sow_adjusted_amount": money(afe["sow_adjusted"]) if afe["sow_adjusted"] else None,
                    "has_sow_adjustment": afe["sow_adjusted"] > 0,
                    "sow_revision": afe["sow_revision"] or None,
                    "effective_afe_amount": money(effective_afe),
                    "actual_amount": None if is_excluded else money(afe_actual),
                    "raw_actual_amount": None if is_excluded else money(afe_actual),
                    "reconciled_amount": None if is_excluded else money(afe_actual),
                    "mud_reconciliation_adjustment": "0.000",
                    "cost_reconciliation_adjustment": "0.000",
                    "total_reconciliation_adjustment": "0.000",
                    "has_any_reconciliation": False,
                    "afe_balance": None if is_excluded else money(effective_afe - afe_actual),
                    "utilisation_percent": None if is_excluded else pct(afe_actual, effective_afe),
                    "over_budget": (not is_excluded) and afe_actual > effective_afe,
                    "conversion_pending": is_excluded,
                    "first_cost_date": well_daily[0]["cost_date"] if well_daily and not is_excluded else None,
                    "last_cost_date": well_daily[-1]["cost_date"] if well_daily and not is_excluded else None,
                    "actual_days": f"{actual_days.quantize(Decimal('0.001')):f}" if well_daily and not is_excluded else None,
                    "actual_days_basis": "cost_dates" if well_daily and not is_excluded else "",
                    "recorded_days": len({point["cost_date"] for point in well_daily}) if well_daily and not is_excluded else None,
                    "sheets": len(well_daily) if well_daily and not is_excluded else None,
                    "npt_days": f"{npt_days.quantize(Decimal('0.001')):f}" if well_daily and not is_excluded else None,
                    "upa_days": f"{upa_days.quantize(Decimal('0.001')):f}" if well_daily and not is_excluded else None,
                    "npt_amount": None,
                    "upa_amount": None,
                }
            )

        rig = rig_totals.setdefault(
            well["rig_id"],
            {
                "rig_id": well["rig_id"],
                "rig_code": well["rig_code"],
                "rig_name": well["rig_name"],
                "wells": 0,
                "active_wells": 0,
                "completed_wells": 0,
                "actual": Decimal("0.000"),
                "afe": Decimal("0.000"),
                "effective": Decimal("0.000"),
                "planned_days": Decimal("0"),
                "actual_days": Decimal("0"),
                "planned_depth": Decimal("0"),
                "actual_depth": Decimal("0"),
                "npt_days": Decimal("0"),
                "upa_days": Decimal("0"),
            },
        )
        rig["wells"] += 1
        rig["active_wells"] += 1 if well["status"] == "active" else 0
        rig["completed_wells"] += 1 if well["status"] == "completed" else 0
        rig["actual"] += actual
        rig["afe"] += afe_amount
        rig["effective"] += effective
        rig["planned_days"] += planned_days
        rig["actual_days"] += actual_days
        rig["planned_depth"] += Decimal(well["depths"][1])
        rig["actual_depth"] += Decimal(well["depths"][2] or "0")
        rig["npt_days"] += npt_days
        rig["upa_days"] += upa_days

        total_planned_days += planned_days
        total_actual_days += actual_days
        total_npt_hours += sum_field(well_daily, "npt") * 24
        total_upa_hours += sum_field(well_daily, "upa") * 24
        total_depth_planned += Decimal(well["depths"][1])
        total_depth_actual += Decimal(well["depths"][2] or "0")
        currency_actual += actual
        currency_afe += afe_amount
        currency_sow += sow_amount

    daily.sort(key=lambda item: item["cost_date"])
    running = Decimal("0.000")
    for point in daily:
        running += Decimal(point["actual"])
        point["cumulative"] = money(running)

    rigs = []
    for rig in rig_totals.values():
        rigs.append(
            {
                "rig_id": rig["rig_id"],
                "rig_code": rig["rig_code"],
                "rig_name": rig["rig_name"],
                "wells": rig["wells"],
                "active_wells": rig["active_wells"],
                "completed_wells": rig["completed_wells"],
                "planned_days": f"{rig['planned_days'].quantize(Decimal('0.001')):f}",
                "actual_days": f"{rig['actual_days'].quantize(Decimal('0.001')):f}",
                "actual_days_basis": "cost_dates",
                "recorded_days": None,
                "npt_days": f"{rig['npt_days'].quantize(Decimal('0.001')):f}",
                "upa_days": f"{rig['upa_days'].quantize(Decimal('0.001')):f}",
                "afe_amount": money(rig["afe"]),
                "effective_afe_amount": money(rig["effective"]),
                "actual_amount": money(rig["actual"]),
                "raw_actual_amount": money(rig["actual"]),
                "reconciled_amount": money(rig["actual"]),
                "total_reconciliation_adjustment": "0.000",
                "afe_balance": money(rig["effective"] - rig["actual"]),
                "planned_depth": f"{rig['planned_depth'].quantize(Decimal('0.001')):f}",
                "actual_depth": f"{rig['actual_depth'].quantize(Decimal('0.001')):f}",
                "draft_sheets": 0,
            }
        )

    effective_total = currency_afe + currency_sow
    services_total = sum_field(daily, "services")
    consumables_total = sum_field(daily, "consumables")
    tangibles_total = sum_field(daily, "tangibles")
    other_total = sum_field(daily, "other_expenses")

    classification = [
        {
            "key": "planned",
            "label": "Planned",
            "count": len(daily),
            "days": f"{(total_planned_days - total_npt_hours / 24 - total_upa_hours / 24).quantize(Decimal('0.001')):f}",
            "planned": None,
            "actual": money(currency_actual - Decimal("0.000")),
            "balance": None,
            "utilisation_percent": None,
            "share": "100.0",
        },
        {
            "key": "npt",
            "label": "NPT",
            "count": int(total_npt_hours // 8) if total_npt_hours else 0,
            "days": f"{(total_npt_hours / 24).quantize(Decimal('0.001')):f}",
            "planned": None,
            "actual": None,
            "balance": None,
            "utilisation_percent": None,
            "share": None,
        },
        {
            "key": "upa",
            "label": "UPA",
            "count": int(total_upa_hours // 8) if total_upa_hours else 0,
            "days": f"{(total_upa_hours / 24).quantize(Decimal('0.001')):f}",
            "planned": None,
            "actual": None,
            "balance": None,
            "utilisation_percent": None,
            "share": None,
        },
    ]

    cost_groups = [
        {
            "key": "services",
            "label": "Services",
            "count": len(daily),
            "days": None,
            "planned": None,
            "actual": money(services_total),
            "balance": None,
            "utilisation_percent": None,
            "share": pct(services_total, currency_actual) if currency_actual else None,
        },
        {
            "key": "consumables",
            "label": "Consumables",
            "count": len(daily),
            "days": None,
            "planned": None,
            "actual": money(consumables_total),
            "balance": None,
            "utilisation_percent": None,
            "share": pct(consumables_total, currency_actual) if currency_actual else None,
        },
        {
            "key": "tangibles",
            "label": "Tangibles",
            "count": len(daily),
            "days": None,
            "planned": None,
            "actual": money(tangibles_total),
            "balance": None,
            "utilisation_percent": None,
            "share": pct(tangibles_total, currency_actual) if currency_actual else None,
        },
        {
            "key": "other",
            "label": "Other expenses",
            "count": len(daily),
            "days": None,
            "planned": None,
            "actual": money(other_total),
            "balance": None,
            "utilisation_percent": None,
            "share": pct(other_total, currency_actual) if currency_actual else None,
        },
    ]

    well_statuses = []
    for status, label in (
        ("active", "Active"),
        ("final_review", "Final review"),
        ("upcoming", "Upcoming"),
        ("completed", "Completed"),
    ):
        matching = [well for well in well_rows if well["status"] == status]
        if not matching:
            continue
        well_statuses.append(
            {
                "key": status,
                "label": label,
                "count": len(matching),
                "days": None,
                "planned": None,
                "actual": money(
                    sum((Decimal(row["actual_amount"] or "0") for row in matching), Decimal("0.000"))
                ),
                "balance": None,
                "utilisation_percent": None,
                "share": None,
            }
        )

    kpis = {
        "rigs": len(rigs),
        "wells": len(well_rows),
        "active_wells": len([well for well in well_rows if well["status"] == "active"]),
        "completed_wells": len([well for well in well_rows if well["status"] == "completed"]),
        "configured_wells": len([well for well in well_rows if well["config_status"] == "configured"]),
        "draft_wells": len([well for well in well_rows if well["config_status"] == "draft"]),
        "afes": len(afe_rows),
        "wells_with_actuals": len([well for well in well_rows if well["actual_amount"]]),
        "planned_days": f"{total_planned_days.quantize(Decimal('0.001')):f}",
        "actual_days": f"{total_actual_days.quantize(Decimal('0.001')):f}",
        "actual_days_basis": "cost_dates",
        "recorded_days": len(daily),
        "npt_days": f"{(total_npt_hours / 24).quantize(Decimal('0.001')):f}",
        "upa_days": f"{(total_upa_hours / 24).quantize(Decimal('0.001')):f}",
        "day_variance": f"{(total_actual_days - total_planned_days).quantize(Decimal('0.001')):f}",
        "afe_amount": money(currency_afe),
        "sow_adjusted_amount": money(currency_sow) if currency_sow else None,
        "effective_afe_amount": money(effective_total),
        "actual_amount": money(currency_actual),
        "raw_actual_amount": money(currency_actual),
        "reconciled_amount": money(currency_actual),
        "mud_reconciliation_adjustment": "0.000",
        "service_reconciliation_adjustment": "0.000",
        "consumable_reconciliation_adjustment": "0.000",
        "cost_reconciliation_adjustment": "0.000",
        "total_reconciliation_adjustment": "0.000",
        "has_cost_reconciliation": False,
        "has_any_reconciliation": False,
        "afe_balance": money(effective_total - currency_actual),
        "utilisation_percent": pct(currency_actual, effective_total),
        "npt_amount": None,
        "upa_amount": None,
        "other_expenses_amount": money(other_total),
        "planned_depth": f"{total_depth_planned.quantize(Decimal('0.001')):f}",
        "actual_depth": f"{total_depth_actual.quantize(Decimal('0.001')):f}",
        "depth_progress_percent": pct(total_depth_actual, total_depth_planned),
        "depth_unit": "m",
        "over_budget_wells": len([well for well in well_rows if well["over_budget"]]),
        "over_budget_afes": len([afe for afe in afe_rows if afe["over_budget"]]),
        "conversion_pending_afes": excluded_afes,
    }

    alerts = []
    if excluded_afes:
        alerts.append(
            {
                "kind": "currency_excluded",
                "severity": "warning",
                "title": f"{excluded_afes} AFE held in another currency",
                "detail": "EUR positions are excluded from the USD roll-up. Open the well to see "
                "them in their own currency.",
                "well_id": None,
            }
        )
    if kpis["over_budget_wells"]:
        alerts.append(
            {
                "kind": "over_budget",
                "severity": "error",
                "title": f"{kpis['over_budget_wells']} well(s) over the effective AFE",
                "detail": "Recorded cost is above the effective AFE (estimate plus approved "
                "adjustments).",
                "well_id": None,
            }
        )
    alerts.append(
        {
            "kind": "plan_date_basis",
            "severity": "info",
            "title": "Planned days and AFE amounts are plan-level figures",
            "detail": "The date range applies to recorded actuals and the daily trend only.",
            "well_id": None,
        }
    )

    return {
        "generated_at": GENERATED_AT,
        "date_from": "2026-01-01",
        "date_to": "2026-03-31",
        "include_draft": include_draft,
        "currency": "USD",
        "available_currencies": ["USD", "EUR"],
        "default_currency": "USD",
        "synthetic": True,
        "fixture_id": FIXTURE_ID,
        "capabilities": {"plan": True, "budget": True, "actuals": True},
        "filters": {
            "rigs": [
                {"id": "rig-07", "code": "RIG-07", "name": "Rig 07 Barge"},
                {"id": "rig-11", "code": "RIG-11", "name": "Rig 11 Land"},
            ],
            "wells": [
                {
                    "id": well["well_id"],
                    "code": well["well_code"],
                    "name": well["well_name"],
                    "rig_id": well["rig_id"],
                    "rig_code": well["rig_code"],
                    "status": well["status"],
                }
                for well in WELLS
            ],
            "afes": [
                {
                    "id": afe["afe_id"],
                    "code": afe["afe_code"],
                    "name": afe["afe_name"],
                    "well_id": well["well_id"],
                    "rig_id": well["rig_id"],
                    "afe_type": afe["afe_type"],
                    "status": afe["status"],
                    "currency": afe["currency"],
                }
                for well in WELLS
                for afe in well["afe"]
            ],
            "currencies": ["USD", "EUR"],
            "default_currency": "USD",
            "afe_types": ["Drilling", "Completion"],
        },
        "kpis": kpis,
        "alerts": alerts,
        "well_statuses": well_statuses,
        "afe_statuses": [],
        "cost_groups": cost_groups,
        "classification": classification,
        "daily": daily,
        "rigs": rigs,
        "wells": well_rows,
        "afes": afe_rows,
        "excluded_afe_count": excluded_afes,
        "excluded_entry_count": excluded_entries,
        "conversion_pending_afes": excluded_afes,
    }


def build_daily_for_afe(well: dict, afe: dict, include_draft: bool) -> list[dict]:
    """Daily points for one AFE only, used to give each AFE its own subtotal."""
    points: list[dict] = []
    for offset in range(afe["days"]):
        day_index = afe["first_day"] + offset
        if day_index <= 0:
            continue
        is_draft = day_index in well["draft_days"]
        if is_draft and not include_draft:
            continue
        cost = afe["base"] * (Decimal("1.0") - Decimal(offset) / Decimal(400))
        if offset == 18:
            cost += Decimal("285000.000")
        if offset == 19:
            cost += Decimal("120000.000")
        if offset == 41:
            cost += Decimal("96000.000")
        cost = cost.quantize(Decimal("0.001"))
        points.append({"cost_date": date_for(day_index), "actual": money(cost)})
    return points


def build_well_detail(well: dict, include_draft: bool) -> dict:
    scope = build_scope([well], include_draft)
    row = scope["wells"][0]
    activities = [
        {
            "activity_id": "act-drilling",
            "activity_code": "DRL",
            "activity_name": "Drilling ahead",
            "classification": "Planned",
            "active_days": row["recorded_days"],
            "amount": row["actual_amount"],
            "share": "62.0",
            "sub_activity_count": 14,
        },
        {
            "activity_id": "act-casing",
            "activity_code": "CSG",
            "activity_name": "Casing and cementing",
            "classification": "Planned",
            "active_days": 6,
            "amount": money(Decimal(row["actual_amount"] or "0") * Decimal("0.21")),
            "share": "21.0",
            "sub_activity_count": 5,
        },
        {
            "activity_id": "act-npt",
            "activity_code": "NPT",
            "activity_name": "Stuck pipe recovery",
            "classification": "NPT",
            "active_days": 3,
            "amount": None,
            "share": None,
            "sub_activity_count": 2,
        },
    ]
    sections = [
        {
            "hole_section_id": "section-1",
            "section_code": "26\"",
            "section_name": "26 inch surface hole",
            "scope": "drilling",
            "from_depth": "0.000",
            "to_depth": "450.000",
            "actual_depth": "450.000",
            "depth_unit": "m",
            "planned_days": "3.500",
            "active_days": 4,
            "amount": money(Decimal(row["actual_amount"] or "0") * Decimal("0.08")),
            "share": "8.0",
            "reached": True,
            "planned_phase_count": 4,
        },
        {
            "hole_section_id": "section-2",
            "section_code": "17\u00bd\"",
            "section_name": "17.5 inch intermediate hole",
            "scope": "drilling",
            "from_depth": "450.000",
            "to_depth": "2100.000",
            "actual_depth": "2100.000",
            "depth_unit": "m",
            "planned_days": "12.000",
            "active_days": 14,
            "amount": money(Decimal(row["actual_amount"] or "0") * Decimal("0.42")),
            "share": "42.0",
            "reached": True,
            "planned_phase_count": 6,
        },
        {
            "hole_section_id": "section-3",
            "section_code": "12\u00bc\"",
            "section_name": "12.25 inch reservoir hole",
            "scope": "drilling",
            "from_depth": "2100.000",
            "to_depth": "3500.000",
            "actual_depth": row["actual_depth"],
            "depth_unit": "m",
            "planned_days": "14.500",
            "active_days": 11,
            "amount": money(Decimal(row["actual_amount"] or "0") * Decimal("0.50")),
            "share": "50.0",
            "reached": False,
            "planned_phase_count": 8,
        },
    ]
    sheets = []
    for point in scope["daily"][-6:]:
        sheets.append(
            {
                "entry_id": f"sheet-{well['well_code'].lower()}-{point['cost_date']}",
                "cost_date": point["cost_date"],
                "afe_code": well["afe"][0]["afe_code"],
                "status": "submitted",
                "total": point["actual"],
                "npt": point["npt"],
                "upa": point["upa"],
                "actual_depth": row["actual_depth"],
                "depth_unit": "m",
                "warning_count": 0,
            }
        )
    return {
        "well": row,
        "afes": scope["afes"],
        "daily": scope["daily"],
        "sheets": sheets,
        "classification": scope["classification"],
        "cost_groups": scope["cost_groups"],
        "activities": activities,
        "sections": sections,
        "notes": [
            "Synthetic pilot data. Not a real well and not a real AFE.",
            "Actual days follow the recorded cost dates; no spud instant is present in this fixture.",
        ],
        "synthetic": True,
        "fixture_id": FIXTURE_ID,
    }


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    scopes = []
    for include_draft in (False, True):
        scopes.append(
            {
                "match": {"rig_id": "", "well_id": "", "include_draft": include_draft},
                "payload": build_scope(WELLS, include_draft),
            }
        )
        for rig_id in ("rig-11", "rig-07"):
            subset = [well for well in WELLS if well["rig_id"] == rig_id]
            scopes.append(
                {
                    "match": {"rig_id": rig_id, "well_id": "", "include_draft": include_draft},
                    "payload": build_scope(subset, include_draft),
                }
            )
        for well in WELLS:
            scopes.append(
                {
                    "match": {"rig_id": "", "well_id": well["well_id"], "include_draft": include_draft},
                    "payload": build_scope([well], include_draft),
                }
            )

    details = []
    for include_draft in (False, True):
        for well in WELLS:
            details.append(
                {
                    "match": {"well_id": well["well_id"], "include_draft": include_draft},
                    "payload": build_well_detail(well, include_draft),
                }
            )

    profiles = {
        "fixture_id": FIXTURE_ID,
        "synthetic": True,
        "password": "Pilot-readonly-2026",
        "profiles": [
            {
                "organization": "pilot-demo",
                "email": "manager@wellsenseiq.example",
                "full_name": "Pilot Finance Manager",
                "role_names": ["Finance Manager"],
                "is_owner": False,
                "capabilities": {"plan": True, "budget": True, "actuals": True},
                "permission_keys": ["rig-well:read", "afe:read", "daily-cost:read", "custom-reports:read"],
                "must_change_password": False,
                "password_expired": False,
            },
            {
                "organization": "pilot-demo",
                "email": "rigreader@wellsenseiq.example",
                "full_name": "Pilot Rig Reader",
                "role_names": ["Rig Reader"],
                "is_owner": False,
                "capabilities": {"plan": True, "budget": False, "actuals": False},
                "permission_keys": ["rig-well:read"],
                "must_change_password": False,
                "password_expired": False,
            },
            {
                "organization": "pilot-demo",
                "email": "expired@wellsenseiq.example",
                "full_name": "Pilot Expired Account",
                "role_names": ["Finance Manager"],
                "is_owner": False,
                "capabilities": {"plan": True, "budget": True, "actuals": True},
                "permission_keys": ["rig-well:read", "afe:read", "daily-cost:read"],
                "must_change_password": True,
                "password_expired": True,
            },
        ],
    }

    (OUT / "dashboard_scopes.json").write_text(
        json.dumps({"fixture_id": FIXTURE_ID, "synthetic": True, "scopes": scopes}, indent=1) + "\n",
        encoding="utf-8",
    )
    (OUT / "well_details.json").write_text(
        json.dumps({"fixture_id": FIXTURE_ID, "synthetic": True, "wells": details}, indent=1) + "\n",
        encoding="utf-8",
    )
    (OUT / "identity_profiles.json").write_text(
        json.dumps(profiles, indent=1) + "\n", encoding="utf-8"
    )
    print("wrote", len(scopes), "dashboard scopes and", len(details), "well details")


if __name__ == "__main__":
    main()
