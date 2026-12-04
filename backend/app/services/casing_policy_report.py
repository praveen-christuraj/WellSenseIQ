"""Casing & completion policy comparison (Phase D, plan §4).

One response per configuration scope: a summary row for every policy of that
scope (plus a "Not assigned" row for wells without one), and one row per well
carrying the scope, so the page can drill through without a second request.

Every figure is computed here with Decimal, and each one reuses the register's
own rule so it matches the Well-wise cost comparison:

- planned days: ``_progress_planned_days`` (approved plan adjustment wins over
  the configured phase days);
- actual days: ``progress_days_for_wells`` (exact elapsed time from spud);
- planned cost: the AFE of the scope, at the approved SOW-adjusted total where
  one exists, otherwise the saved total (pending conversions are flagged, not
  guessed);
- actual cost: daily cost entries of AFEs in the scope (submitted, plus drafts
  when included), plus the mud reconciliation adjustment, plus LIH. Mud
  reconciliation is per well and is attributed to the drilling scope, since mud
  chemicals are a drilling cost. LIH has no draft state, so the draft switch does
  not change it; LIH without an AFE is counted in the drilling scope.
- LIH and unplanned-section cost are each reported on their own as well ("of
  which"), and are already inside actual cost. Unplanned-section cost (Phase C)
  never changes the AFE, so it is not in planned cost.

Money is kept per currency and is never added across currencies. A utilisation
percentage is given only when the row has one currency.

Reads ``rig-well``, ``afe`` and ``daily-cost`` tables only; no ``ops_*`` access.
"""

from collections import defaultdict
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.afe import Afe
from app.models.daily_cost import DailyCostConsumableLine, DailyCostEntry, DailyCostServiceLine
from app.models.lih_cost import LihCostEntry
from app.models.master_data import CasingCompletionPolicy
from app.models.rig_well import Rig, Well
from app.schemas.casing_policy_report import (
    CasingPolicyComparisonOut,
    CasingPolicyComparisonWellOut,
    CasingPolicySummaryOut,
    CurrencyAmountOut,
)
from app.services.afe import list_afes
from app.services import cost_reconciliation as cost_reconciliation_service
from app.services.daily_cost import _progress_planned_days, mud_reconciliation_overview, progress_days_for_wells

ZERO = Decimal("0")
SCOPE_NAME = {"drilling": "Drilling", "completion": "Completion"}
POLICY_FIELD = {"drilling": "drilling_casing_policy_id", "completion": "completion_casing_policy_id"}
NOT_ASSIGNED = "Not assigned"


def _q3(value: Decimal) -> Decimal:
    return value.quantize(Decimal("0.001"), rounding=ROUND_HALF_UP)


def _q1(value: Decimal) -> Decimal:
    return value.quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)


def _dec(value: Any) -> Decimal:
    if value is None:
        return ZERO
    return value if isinstance(value, Decimal) else Decimal(str(value))


def _amounts(bucket: dict[str, Decimal]) -> list[CurrencyAmountOut]:
    return [CurrencyAmountOut(currency=currency, amount=amount) for currency, amount in sorted(bucket.items())]


def _add(bucket: dict[str, Decimal], currency: str, amount: Decimal) -> None:
    bucket[currency] = bucket.get(currency, ZERO) + amount


def _variance(planned: dict[str, Decimal], actual: dict[str, Decimal]) -> dict[str, Decimal]:
    return {c: actual.get(c, ZERO) - planned.get(c, ZERO) for c in set(planned) | set(actual)}


def _utilisation(planned: dict[str, Decimal], actual: dict[str, Decimal]) -> Decimal | None:
    currencies = set(planned) | set(actual)
    if len(currencies) != 1:
        return None
    (currency,) = currencies
    budget = planned.get(currency, ZERO)
    if budget <= ZERO:
        return None
    return _q1(actual.get(currency, ZERO) / budget * Decimal("100"))


def _scope_is_live(well: Well, scope: str) -> bool:
    return not well.scope_is_deleted(scope)


def _load_policies(db: Session, organization_id: str, scope: str) -> dict[str, CasingCompletionPolicy]:
    rows = db.scalars(
        select(CasingCompletionPolicy).where(
            CasingCompletionPolicy.organization_id == organization_id,
            CasingCompletionPolicy.is_deleted.is_(False),
            CasingCompletionPolicy.policy_scope == SCOPE_NAME[scope],
        )
    ).all()
    return {row.id: row for row in rows}


def _entry_totals(
    db: Session,
    organization_id: str,
    well_ids: list[str],
    *,
    date_from: date | None,
    date_to: date | None,
    include_draft: bool,
) -> dict[tuple[str, str], dict[str, Any]]:
    """Per (well, scope): actual cost by currency, plus first and last cost date."""
    stmt = (
        select(
            DailyCostEntry.well_id,
            Afe.configuration_scope,
            DailyCostEntry.standard_currency,
            func.sum(DailyCostEntry.total_cost),
            func.min(DailyCostEntry.cost_date),
            func.max(DailyCostEntry.cost_date),
        )
        .join(Afe, Afe.id == DailyCostEntry.afe_id)
        .where(
            DailyCostEntry.organization_id == organization_id,
            DailyCostEntry.is_deleted.is_(False),
            DailyCostEntry.well_id.in_(well_ids),
        )
        .group_by(DailyCostEntry.well_id, Afe.configuration_scope, DailyCostEntry.standard_currency)
    )
    if date_from:
        stmt = stmt.where(DailyCostEntry.cost_date >= date_from)
    if date_to:
        stmt = stmt.where(DailyCostEntry.cost_date <= date_to)
    if not include_draft:
        stmt = stmt.where(DailyCostEntry.status == "submitted")
    out: dict[tuple[str, str], dict[str, Any]] = {}
    for well_id, scope, currency, total, first, last in db.execute(stmt).all():
        bucket = out.setdefault((well_id, scope), {"actual": {}, "first": None, "last": None})
        _add(bucket["actual"], currency, _dec(total))
        bucket["first"] = first if bucket["first"] is None else min(bucket["first"], first)
        bucket["last"] = last if bucket["last"] is None else max(bucket["last"], last)
    return out


def _lih_totals(
    db: Session,
    organization_id: str,
    well_ids: list[str],
    *,
    date_from: date | None,
    date_to: date | None,
) -> dict[tuple[str, str], dict[str, Decimal]]:
    """LIH cost per (well, scope) by currency. No AFE means the drilling scope."""
    scope_expr = func.coalesce(Afe.configuration_scope, "drilling")
    stmt = (
        select(LihCostEntry.well_id, scope_expr, LihCostEntry.currency, func.sum(LihCostEntry.total_cost))
        .outerjoin(Afe, Afe.id == LihCostEntry.afe_id)
        .where(
            LihCostEntry.organization_id == organization_id,
            LihCostEntry.is_deleted.is_(False),
            LihCostEntry.well_id.in_(well_ids),
        )
        .group_by(LihCostEntry.well_id, scope_expr, LihCostEntry.currency)
    )
    if date_from:
        stmt = stmt.where(LihCostEntry.cost_date >= date_from)
    if date_to:
        stmt = stmt.where(LihCostEntry.cost_date <= date_to)
    out: dict[tuple[str, str], dict[str, Decimal]] = {}
    for well_id, scope, currency, total in db.execute(stmt).all():
        _add(out.setdefault((well_id, str(scope)), {}), currency, _dec(total))
    return out


def _unplanned_totals(
    db: Session,
    organization_id: str,
    well_ids: list[str],
    *,
    date_from: date | None,
    date_to: date | None,
    include_draft: bool,
) -> dict[tuple[str, str], dict[str, Decimal]]:
    """Unplanned-section service and consumable cost (Phase C) per (well, scope) by currency."""
    out: dict[tuple[str, str], dict[str, Decimal]] = {}
    for line_model in (DailyCostServiceLine, DailyCostConsumableLine):
        stmt = (
            select(
                DailyCostEntry.well_id,
                Afe.configuration_scope,
                DailyCostEntry.standard_currency,
                func.sum(line_model.standard_amount),
            )
            .join(DailyCostEntry, DailyCostEntry.id == line_model.entry_id)
            .outerjoin(Afe, Afe.id == DailyCostEntry.afe_id)
            .where(
                line_model.organization_id == organization_id,
                line_model.unplanned_section_id.is_not(None),
                DailyCostEntry.organization_id == organization_id,
                DailyCostEntry.is_deleted.is_(False),
                DailyCostEntry.well_id.in_(well_ids),
            )
            .group_by(DailyCostEntry.well_id, Afe.configuration_scope, DailyCostEntry.standard_currency)
        )
        if date_from:
            stmt = stmt.where(DailyCostEntry.cost_date >= date_from)
        if date_to:
            stmt = stmt.where(DailyCostEntry.cost_date <= date_to)
        if not include_draft:
            stmt = stmt.where(DailyCostEntry.status == "submitted")
        for well_id, scope, currency, total in db.execute(stmt).all():
            _add(out.setdefault((well_id, str(scope or "drilling")), {}), currency, _dec(total))
    return out


def _planned_totals(
    afes: list[Any], scope: str,
) -> tuple[dict[str, Decimal], bool]:
    """Planned cost by currency for one well and scope, and whether a conversion is pending."""
    planned: dict[str, Decimal] = {}
    pending = False
    for afe in afes:
        if afe.configuration_scope != scope:
            continue
        if afe.conversion_pending or afe.total_cost is None:
            pending = True
            continue
        effective = afe.adjusted_total if afe.has_sow_adjustment and afe.adjusted_total is not None else afe.total_cost
        _add(planned, afe.standard_currency, _dec(effective))
    return planned, pending


def comparison(
    db: Session,
    organization_id: str,
    *,
    scope: str,
    policy_id: str = "",
    date_from: date | None = None,
    date_to: date | None = None,
    include_draft: bool = True,
    show_afe: bool = True,
    show_daily: bool = True,
) -> CasingPolicyComparisonOut:
    """``show_afe`` / ``show_daily`` mirror the caller's afe:read and daily-cost:read.

    A figure the caller may not read comes back as null, never as zero, so the
    server does not return data the Well-wise page would hide.
    """
    if scope not in SCOPE_NAME:
        raise HTTPException(status_code=422, detail="Scope must be drilling or completion")
    if date_from and date_to and date_from > date_to:
        raise HTTPException(status_code=422, detail="The start date must not be after the end date")

    wells = [
        well for well in db.scalars(
            select(Well).where(Well.organization_id == organization_id, Well.is_deleted.is_(False))
            .order_by(Well.well_code)
        ).all()
        if _scope_is_live(well, scope)
    ]
    policies = _load_policies(db, organization_id, scope)
    rigs = {rig.id: rig for rig in db.scalars(select(Rig).where(Rig.organization_id == organization_id)).all()}
    well_ids = [well.id for well in wells]

    days = progress_days_for_wells(
        db, organization_id, wells, date_from=date_from, date_to=date_to, include_draft=include_draft,
    ) if wells else {}
    entries = _entry_totals(
        db, organization_id, well_ids, date_from=date_from, date_to=date_to, include_draft=include_draft,
    ) if wells else {}
    well_set = set(well_ids)
    afes_by_well: dict[str, list[Any]] = defaultdict(list)
    for afe in list_afes(db, organization_id, deleted=False):
        if afe.well_id in well_set:
            afes_by_well[afe.well_id].append(afe)
    lih_by_key = _lih_totals(db, organization_id, well_ids, date_from=date_from, date_to=date_to) if wells else {}
    unplanned_by_key = _unplanned_totals(
        db, organization_id, well_ids, date_from=date_from, date_to=date_to, include_draft=include_draft,
    ) if wells else {}
    mud_by_well = {
        item.well_id: item for item in mud_reconciliation_overview(
            db, organization_id, date_from=date_from, date_to=date_to, include_draft=include_draft,
        )
    } if (scope == "drilling" and wells) else {}
    cost_recon_by_well: dict[str, list[Any]] = defaultdict(list)
    if wells:
        cr_ov = cost_reconciliation_service.cost_reconciliation_overview(
            db,
            organization_id,
            scope=scope,
            date_from=date_from,
            date_to=date_to,
            include_draft=include_draft,
        )
        for item in cr_ov.wells:
            cost_recon_by_well[item.well_id].append(item)

    all_rows: list[CasingPolicyComparisonWellOut] = []
    for well in wells:
        policy_key = getattr(well, POLICY_FIELD[scope]) or None
        policy = policies.get(policy_key) if policy_key else None

        scope_days = ((days.get(well.id) or {}).get("scopes") or {}).get(scope) or {}
        actual_days = scope_days.get("actual_days")
        planned_days = _progress_planned_days(db, organization_id, well, scope)
        configured = sum(
            (_dec(phase.days) for section in well.sections_for_scope(scope) for phase in section.phases),
            ZERO,
        )
        adjusted = planned_days if planned_days != configured else None

        planned_cost, pending = _planned_totals(afes_by_well.get(well.id, []), scope)
        bucket = entries.get((well.id, scope), {"actual": {}, "first": None, "last": None})
        raw_cost = dict(bucket["actual"])
        lih_cost = dict(lih_by_key.get((well.id, scope), {}))
        for currency, amount in lih_cost.items():
            _add(raw_cost, currency, amount)
        actual_cost = dict(raw_cost)
        recon_adj_cost: dict[str, Decimal] = {}
        mud = mud_by_well.get(well.id)
        if mud is not None and mud.has_mud_reconciliation and mud.currency:
            m_delta = _dec(mud.mud_cost_adjustment)
            _add(actual_cost, mud.currency, m_delta)
            _add(recon_adj_cost, mud.currency, m_delta)
        unplanned_cost = dict(unplanned_by_key.get((well.id, scope), {}))
        for cr_item in cost_recon_by_well.get(well.id, []):
            if cr_item.currency and cr_item.total_adjustment != 0:
                cr_delta = _dec(cr_item.total_adjustment)
                _add(actual_cost, cr_item.currency, cr_delta)
                _add(recon_adj_cost, cr_item.currency, cr_delta)
            if cr_item.currency and cr_item.unplanned_section_adjustment != 0:
                _add(unplanned_cost, cr_item.currency, _dec(cr_item.unplanned_section_adjustment))

        rig = rigs.get(well.rig_id)
        if not show_daily:
            actual_days = None
        all_rows.append(CasingPolicyComparisonWellOut(
            well_id=well.id,
            well_code=well.well_code,
            well_name=well.well_name,
            rig_id=well.rig_id,
            rig_name=rig.rig_name if rig else "",
            block_name=well.block,
            well_status=well.scope_value(scope, "status") or "",
            policy_id=policy.id if policy else None,
            policy_code=policy.policy_code if policy else "",
            policy_name=policy.policy_name if policy else "",
            planned_days=_q3(planned_days),
            configured_planned_days=_q3(configured),
            adjusted_planned_days=_q3(adjusted) if adjusted is not None else None,
            actual_days=_q3(_dec(actual_days)) if actual_days is not None else None,
            days_variance=_q3(_dec(actual_days) - planned_days) if actual_days is not None else None,
            planned_amounts=_amounts(planned_cost) if show_afe else None,
            actual_amounts=_amounts(actual_cost) if show_daily else None,
            raw_actual_amounts=_amounts(raw_cost) if show_daily else None,
            reconciled_amounts=_amounts(actual_cost) if show_daily else None,
            reconciliation_adjustment_amounts=_amounts(recon_adj_cost) if show_daily else None,
            lih_amounts=_amounts(lih_cost) if show_daily else None,
            unplanned_amounts=_amounts(unplanned_cost) if show_daily else None,
            variance_amounts=_amounts(_variance(planned_cost, actual_cost)) if show_afe and show_daily else None,
            utilisation_pct=_utilisation(planned_cost, actual_cost) if show_afe and show_daily else None,
            cost_pending=pending if show_afe else False,
            first_cost_date=bucket["first"],
            last_cost_date=bucket["last"],
        ))

    # Summaries always cover the whole scope, so totals reconcile whatever the
    # drill-through filter is set to. The filter only narrows the well list.
    summaries = _summaries(all_rows, policies, show_afe=show_afe, show_daily=show_daily)
    if policy_id == "__none__":
        visible = [row for row in all_rows if row.policy_id is None]
    elif policy_id:
        visible = [row for row in all_rows if row.policy_id == policy_id]
    else:
        visible = all_rows
    return CasingPolicyComparisonOut(
        scope=scope,
        date_from=date_from,
        date_to=date_to,
        include_draft=include_draft,
        policies=summaries,
        wells=visible,
    )


def _summaries(
    well_rows: list[CasingPolicyComparisonWellOut],
    policies: dict[str, CasingCompletionPolicy],
    *,
    show_afe: bool = True,
    show_daily: bool = True,
) -> list[CasingPolicySummaryOut]:
    """One summary row per live policy (even with no wells), then Not assigned."""
    groups: dict[str | None, list[CasingPolicyComparisonWellOut]] = defaultdict(list)
    for row in well_rows:
        groups[row.policy_id].append(row)

    out: list[CasingPolicySummaryOut] = []
    for pid, policy in sorted(policies.items(), key=lambda item: (item[1].policy_code, item[1].policy_name)):
        out.append(_summary(pid, policy.policy_code, policy.policy_name, groups.get(pid, []), show_afe, show_daily))
    out.append(_summary(None, "", NOT_ASSIGNED, groups.get(None, []), show_afe, show_daily))
    return out


def _summary(
    policy_id: str | None,
    code: str,
    name: str,
    rows: list[CasingPolicyComparisonWellOut],
    show_afe: bool,
    show_daily: bool,
) -> CasingPolicySummaryOut:
    planned_days = sum((row.planned_days for row in rows), ZERO)
    actual_rows = [row for row in rows if row.actual_days is not None]
    actual_days = sum((row.actual_days for row in actual_rows), ZERO) if actual_rows else None
    days_variance = sum((row.days_variance for row in actual_rows), ZERO) if actual_rows else None
    planned_cost: dict[str, Decimal] = {}
    actual_cost: dict[str, Decimal] = {}
    raw_cost: dict[str, Decimal] = {}
    recon_adj_cost: dict[str, Decimal] = {}
    lih_cost: dict[str, Decimal] = {}
    unplanned_cost: dict[str, Decimal] = {}
    for row in rows:
        for amount in row.planned_amounts or []:
            _add(planned_cost, amount.currency, amount.amount)
        for amount in row.actual_amounts or []:
            _add(actual_cost, amount.currency, amount.amount)
        for amount in row.raw_actual_amounts or []:
            _add(raw_cost, amount.currency, amount.amount)
        for amount in row.reconciliation_adjustment_amounts or []:
            _add(recon_adj_cost, amount.currency, amount.amount)
        for amount in row.lih_amounts or []:
            _add(lih_cost, amount.currency, amount.amount)
        for amount in row.unplanned_amounts or []:
            _add(unplanned_cost, amount.currency, amount.amount)
    cost_visible = show_afe and show_daily
    if not show_daily:
        actual_days = None
        days_variance = None
    return CasingPolicySummaryOut(
        policy_id=policy_id,
        policy_code=code,
        policy_name=name,
        well_count=len(rows),
        rig_count=len({row.rig_id for row in rows}),
        planned_days=_q3(planned_days),
        actual_days=_q3(actual_days) if actual_days is not None else None,
        days_variance=_q3(days_variance) if days_variance is not None else None,
        average_actual_days=_q3(actual_days / len(actual_rows)) if actual_rows and actual_days is not None else None,
        planned_amounts=_amounts(planned_cost) if show_afe else None,
        actual_amounts=_amounts(actual_cost) if show_daily else None,
        raw_actual_amounts=_amounts(raw_cost) if show_daily else None,
        reconciled_amounts=_amounts(actual_cost) if show_daily else None,
        reconciliation_adjustment_amounts=_amounts(recon_adj_cost) if show_daily else None,
        lih_amounts=_amounts(lih_cost) if show_daily else None,
        unplanned_amounts=_amounts(unplanned_cost) if show_daily else None,
        variance_amounts=_amounts(_variance(planned_cost, actual_cost)) if cost_visible else None,
        utilisation_pct=_utilisation(planned_cost, actual_cost) if cost_visible else None,
        cost_pending=any(row.cost_pending for row in rows) if show_afe else False,
    )
