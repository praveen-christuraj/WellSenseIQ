"""Funding-level cost positions, with signed source amounts kept in their original currency."""
from collections import defaultdict
from dataclasses import dataclass, field
from decimal import Decimal
from hashlib import sha256

from fastapi import HTTPException
from sqlalchemy import func, select

from app.models.drilling_path import DailyCostPathWorksheet

from app.models import CostReconciliation
from app.models.mud_cost import MudCostEntry
from app.models.rig_well import WellCloseoutSource

ZERO = Decimal("0")
ONE_TIME_TYPES = ("LIH", "HOLE_PROBLEM", "FISHING", "SIDE_TRACK", "EQUIPMENT_DAMAGE",
                  "THIRD_PARTY_CLAIM", "PENALTY")


def funding(baseline, adjustments):
    sow = adjustments.get(baseline.afe_id)
    if sow and sow.standard_currency == baseline.standard_currency:
        return sow.adjusted_total, sow.adjusted_tangibles_total, sow
    return baseline.total_amount, baseline.tangibles_total, None


def outstanding(plans, booked):
    """A tangible overrun on one AFE cannot consume a different AFE's provision."""
    return sum((max(ZERO, limit - booked.get(key, ZERO)) for key, limit in plans.items()), ZERO)


def scope_days(baselines, scopes):
    # Each locked AFE can contain a copy of the same configuration. Preserve
    # distinct PH/MH/ST occurrences and use the latest copy of a repeated key.
    sections = {}
    for baseline in sorted(baselines, key=lambda b: (b.locked_at, b.id)):
        for section in baseline.well_sections:
            sections[scopes[baseline.afe_id], section.scope_key] = section.total_days
    totals = defaultdict(Decimal)
    for (scope, _), days in sections.items():
        totals[scope] += days
    return dict(totals)


@dataclass
class Position:
    currency: str
    sources: list = field(default_factory=list)
    sheets: list = field(default_factory=list)
    groups: dict = field(default_factory=lambda: defaultdict(Decimal))
    plans: dict = field(default_factory=dict)
    booked: dict = field(default_factory=lambda: defaultdict(Decimal))
    budgets: dict = field(default_factory=dict)
    actuals: dict = field(default_factory=lambda: defaultdict(Decimal))
    codes: dict = field(default_factory=dict)

    def source(self, afe, kind, key, revision, amount=ZERO, tangibles=ZERO, path=None):
        self.sources.append(WellCloseoutSource(
            afe_id=afe, afe_code=self.codes.get(afe, ""), path_id=path, kind=kind,
            source_id=key, revision_ref=str(revision), amount=amount, tangibles=tangibles,
        ))

    def review(self):
        allocations = [
            dict(afe_id=key, afe_code=self.codes[key], budget=self.budgets[key],
                 actual=self.actuals[key], planned=self.plans[key], booked=self.booked[key],
                 remaining=self.plans[key] - self.booked[key], currency=self.currency)
            for key in sorted(self.plans)
        ]
        evidence = sorted((s.afe_id, s.kind, s.source_id, s.revision_ref, s.path_id or "",
                           str(s.amount), str(s.tangibles)) for s in self.sources)
        planned = sum(self.plans.values(), ZERO) if self.plans else None
        booked = sum(self.booked.values(), ZERO)
        return dict(currency=self.currency, planned=planned, booked=booked,
                    remaining=planned - booked if planned is not None else None,
                    actual=sum(self.actuals.values(), ZERO), budget=sum(self.budgets.values(), ZERO),
                    acknowledgement_required=any(a["remaining"] for a in allocations),
                    allocations=allocations, evidence=sha256(repr(evidence).encode()).hexdigest())


def priced_lines(db, org, well_id, scope, include_draft, date_to):
    """Use the analysis ledger including service components and legacy fallback."""
    from app.services.daily_cost import _line_union
    lines = _line_union(org, well_id, date_from=None, date_to=date_to, include_draft=include_draft,
                        scope=scope, identify_sheet=True)
    groups = defaultdict(lambda: defaultdict(Decimal))
    worksheets = defaultdict(lambda: defaultdict(Decimal))
    cols = (lines.c.entry_id, lines.c.worksheet_id, lines.c.cost_group)
    for entry, worksheet, group, amount in db.execute(
        select(*cols, func.sum(lines.c.standard_amount)).group_by(*cols)
    ):
        name = group.lower().replace(" ", "_")
        groups[entry][name] += amount
        if worksheet:
            worksheets[worksheet][name] += amount
    return groups, worksheets


def positions(db, well, scope, entries):
    from app.services import cost_reconciliation, daily_cost
    org = well.organization_id
    result = {}
    baselines = {e.afe_id: e.baseline for e in entries}
    if not entries:
        return [Position("")]
    priced, worksheets = priced_lines(db, org, well.id, scope, False, None)
    adjustments = daily_cost._effective_sow_map(db, org, list(baselines))
    for key, baseline in baselines.items():
        currency = baseline.standard_currency
        pos = result.setdefault(currency, Position(currency))
        pos.codes[key] = baseline.afe_code_snapshot
        budget, planned, sow = funding(baseline, adjustments)
        if key in adjustments and not sow:
            raise HTTPException(409, "Approved SOW currency differs from the locked AFE. Review before completion.")
        pos.budgets[key], pos.plans[key] = budget, planned
        pos.source(key, "baseline", baseline.id, baseline.locked_at.isoformat(),
                   baseline.total_amount, baseline.tangibles_total)
        if sow:
            pos.source(key, "approved_sow", sow.id, sow.revision_number, budget, planned)
    for row in entries:
        key = row.afe_id
        if row.standard_currency != baselines[key].standard_currency:
            raise HTTPException(409, "A cost sheet currency differs from its locked AFE.")
        pos = result[row.standard_currency]
        pos.sheets.append(row)
        if row.total_cost and row.id not in priced:
            raise HTTPException(409, "A non-zero submitted sheet has no priced lines. Review it before sign-off.")
        amounts = priced[row.id]
        actual = sum(amounts.values(), ZERO)
        pos.source(key, "sheet", row.id, row.updated_at.isoformat(), actual, amounts["tangibles"], row.path_id)
        pos.actuals[key] += actual
        pos.booked[key] += amounts["tangibles"]
        for group, amount in amounts.items():
            pos.groups[group] += amount

    # Worksheet amounts explain a sheet. They never add to the signed total.
    by_id = {row.id: row for row in entries}
    for sheet in db.scalars(select(DailyCostPathWorksheet).where(
        DailyCostPathWorksheet.organization_id == org,
        DailyCostPathWorksheet.entry_id.in_(by_id),
    )):
        row = by_id[sheet.entry_id]
        amounts = worksheets[sheet.id]
        result[row.standard_currency].source(row.afe_id, "worksheet", sheet.id, sheet.revision,
                                            sum(amounts.values(), ZERO), amounts["tangibles"], sheet.path_id)
    end = max(row.cost_date for row in entries)
    mud_entries = db.execute(select(MudCostEntry.id, MudCostEntry.updated_at).where(
        MudCostEntry.organization_id == org, MudCostEntry.well_id == well.id,
        MudCostEntry.section_scope == scope, MudCostEntry.is_deleted.is_(False),
        MudCostEntry.entry_date <= end,
    )).all()
    for currency, pos in sorted(result.items()):
        resolved = cost_reconciliation.resolve_well_cost_reconciliation(
            db, org, well.id, scope=scope, currency=currency, include_draft=False,
        )
        revisions = dict(db.execute(select(CostReconciliation.id, CostReconciliation.revision).where(
            CostReconciliation.organization_id == org, CostReconciliation.well_id == well.id,
            CostReconciliation.id.in_({f.reconciliation_id for f in resolved.facts}),
        )).all())
        for fact in resolved.facts:
            key = fact.afe_id
            if key not in pos.plans or fact.standard_currency != currency:
                raise HTTPException(409, "Review the funding and currency of unallocated reconciliation items.")
            delta = fact.delta_standard
            tangible = delta if fact.cost_group == "Tangibles" else ZERO
            pos.groups[fact.cost_group.lower().replace(" ", "_")] += delta
            pos.actuals[key] += delta
            pos.booked[key] += tangible
            pos.source(key, "reconciliation", fact.reconciliation_id,
                       revisions[fact.reconciliation_id], delta, tangible)
        if mud_entries:
            mud = daily_cost._resolve_well_mud_reconciliation(
                db, org, well, currency=currency, scope=scope, date_to=end, include_draft=False,
            )
            if any(w.code == "mud-reconciliation-unavailable" for w in mud.warnings):
                raise HTTPException(409, "Resolve the mud reconciliation before sign-off.")
            if mud.available:
                allocation = dict(mud.afe_adjustment)
                if len(pos.plans) == 1:
                    allocation = {next(iter(pos.plans)): mud.adjustment}
                if sum(allocation.values(), ZERO) != mud.adjustment or not allocation.keys() <= pos.plans.keys():
                    raise HTTPException(409, "Mud adjustments need a complete allocation by AFE and currency.")
                for key, delta in allocation.items():
                    pos.actuals[key] += delta
                    pos.groups["consumables"] += delta
                    pos.source(key, "mud_adjustment", key, end.isoformat(), delta)
                for key, updated in mud_entries:
                    pos.source("", "mud_source", key, updated.isoformat())
    return [result[c] for c in sorted(result)]
