"""Read-only engineering sensitivity using the current authorized rate cards."""
from decimal import Decimal

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.domain import afe_costing as engine
from app.models.afe import Afe
from app.models.sow_adjustment import WellPlanAdjustment
from app.schemas.sow_adjustment import AfePlanImpact, PhaseImpact, PlanImpact, ServiceImpact
from app.services import afe as pricing
from app.services import sow_adjustment as sow


def _grid(sections):
    return engine.WellScope(tuple(
        engine.SectionScope(s.hole_section_id, s.section_name, tuple(
            engine.PhaseScope(p.phase_id, p.phase_name, p.days) for p in s.phases
        )) for s in sections
    ))


def _changes(before, after):
    """Compare by master identity, independently of order and total duration."""
    def index(grid):
        return {(s.section_id, p.phase_id): (s, p) for s in grid.sections for p in s.phases}

    old, new = index(before), index(after)
    changes = {}
    for key in dict.fromkeys([*old, *new]):
        section, phase = new[key] if key in new else old[key]
        previous = old[key][1].days if key in old else Decimal(0)
        proposed = new[key][1].days if key in new else Decimal(0)
        if key not in old:
            change = "Phase added" if before.section(key[0]) else "Section added"
        elif key not in new:
            change = "Phase removed" if after.section(key[0]) else "Section removed"
        elif previous != proposed:
            change = "Duration changed"
        else:
            continue
        changes[key] = PhaseImpact(section=section.label, phase=phase.label, change=change,
                                   previous_days=previous, proposed_days=proposed, coverage=[])
    return changes


def _rate_card(db, org, afe, revision):
    if revision is None:
        lookups = pricing._lookups_for_afes(db, org, [afe])
        return (pricing._stored_resolved(afe, lookups), lookups,
                afe.standard_currency, pricing._stored_rates(afe))

    def revised(lines):
        return sorted((r for r in lines if r.plan_side == "after"), key=lambda r: r.sort_order)

    groups = (revised(revision.service_lines), revised(revision.consumable_lines),
              revised(revision.tangible_lines))
    lookups = sow._sow_line_lookups(db, org, *groups)
    return (sow._sow_resolved(*groups, lookups), lookups, revision.standard_currency,
            sow._side_rates(revision.exchange_rates, "after"))


def _price_impact(db, org, afe, revision, before, after, changes):
    resolved, lookups, currency, rates = _rate_card(db, org, afe, revision)
    old = pricing._price(before, resolved, lookups, currency, rates)
    new = pricing._price(after, resolved, lookups, currency, rates)
    services = []
    for source, prior, proposed in zip(resolved.services, old.services, new.services, strict=True):
        day_rate = prior.charging_basis == engine.BASIS_DAY_RATE
        scopes = engine._covered_scopes(source.line, before)
        if not day_rate:
            scopes = [(r.hole_section_id, r.phase_id) for r in prior.section_rates] or scopes
            if not any("removed" in change.change and (key in scopes or (key[0], None) in scopes)
                       for key, change in changes.items()):
                continue
        affected = [key for key in changes if not scopes or key in scopes or (key[0], None) in scopes]
        if not affected and prior.amount == proposed.amount:
            continue
        name = f"{prior.service_code} · {prior.service_name}"
        review = []
        if prior.charges or prior.scope_days:
            review.append("Check entered quantities")
        for key in affected:
            change = changes[key]
            if "removed" in change.change:
                review.append("Review removal and commitments")
            if "added" in change.change:
                review.append("Confirm new coverage")
            components = prior.components if "removed" in change.change else proposed.components
            if day_rate and any(c.section_id == key[0] and c.phase_id in (None, key[1]) and c.rate for c in components):
                change.coverage.append(f"{afe.afe_code} / {name}")
        review.extend(proposed.warnings)
        services.append(ServiceImpact(
            service=name, currency=prior.currency, previous_amount=prior.amount,
            proposed_amount=proposed.amount, delta=proposed.amount - prior.amount,
            review=list(dict.fromkeys(review)),
        ))
    converted = old.summary.currency.converted and new.summary.currency.converted
    return AfePlanImpact(
        afe_code=afe.afe_code, sow_revision=revision.revision_number if revision else None,
        currency=old.summary.currency.standard_currency,
        delta=new.summary.services_total - old.summary.services_total if converted else None,
        services=services,
    )


def assess(db: Session, org: str, well_id: str, scope: str, plan_id: str | None,
           afe_id: str | None) -> PlanImpact | None:
    well = sow._well_or_404(db, well_id, org)
    plans = select(WellPlanAdjustment).where(
        WellPlanAdjustment.organization_id == org, WellPlanAdjustment.well_id == well.id,
        WellPlanAdjustment.configuration_scope == scope,
    )
    latest = sow.effective_well_plan_adjustment(db, org, well.id, scope)
    plan = db.scalar(plans.where(WellPlanAdjustment.id == plan_id)) if plan_id else latest
    if plan is None:
        if plan_id:
            raise HTTPException(404, "Plan revision not found")
        return None
    if plan.status == "void" or (latest and latest.revision_number > plan.revision_number):
        raise HTTPException(409, "Review the current plan revision instead.")
    previous = db.scalar(plans.where(
        WellPlanAdjustment.status == "approved",
        WellPlanAdjustment.revision_number < plan.revision_number,
    ).order_by(WellPlanAdjustment.revision_number.desc()).limit(1))
    proposal = sow._plan_out(db, plan, well)
    base = sow._plan_out(db, previous, well).sections_after if previous else proposal.sections_before
    before, after = _grid(base), _grid(proposal.sections_after)
    result = PlanImpact(revision=plan.revision_number, status=plan.status,
                        previous_revision=previous.revision_number if previous else None,
                        phases=[], afes=[], warnings=[])
    for grid in (before, after):
        if (len({s.section_id for s in grid.sections}) != len(grid.sections)
                or any(len({p.phase_id for p in s.phases}) != len(s.phases) for s in grid.sections)):
            result.warnings.append("Repeated section or phase. Review occurrence coverage before pricing.")
            return result
    instances = {s.hole_section_id: s.section_instance_id for s in base if s.section_instance_id}
    if any(s.section_instance_id and instances.get(s.hole_section_id, s.section_instance_id)
           != s.section_instance_id for s in proposal.sections_after):
        result.warnings.append("Section occurrence changed. Review path assignments before pricing.")
        return result
    changes = _changes(before, after)
    query = select(Afe).where(
        Afe.organization_id == org, Afe.well_id == well.id, Afe.configuration_scope == scope,
        Afe.is_deleted.is_(False), Afe.status == "approval", Afe.estimate_saved_at.is_not(None),
    )
    if afe_id:
        query = query.where(Afe.id == afe_id)
    afes = db.scalars(query.order_by(Afe.afe_code)).unique().all()
    if not afes:
        result.warnings.append("No approved estimate in the selected scope. Review AFE coverage.")
    if len(afes) > 1:
        result.warnings.append("Check shared coverage before allocating costs across AFEs. Do not sum these estimates.")
    for afe in afes:
        revision = sow.effective_afe_adjustment(db, org, afe.id)
        result.afes.append(_price_impact(db, org, afe, revision, before, after, changes))
    result.phases = list(changes.values())
    return result
