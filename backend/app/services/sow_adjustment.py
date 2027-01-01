"""AFE SOW adjustments, well plan adjustments and daily cost amendments.

All helpers are additive: original AFE estimates, well configurations and
daily baselines are never rewritten. When no *approved* adjustment exists,
callers fall back to the original totals and planned days.

Adjustments are not simple aggregate edits. Each revision is entered through
the same modules as the record it revises — the section/phase grid for a well
plan, the service/consumable/tangible estimate lines for an AFE — and stored
as two-sided line rows: a ``before`` snapshot of the entered values and an
``after`` side holding the revised entries, linked by ``pair_key`` so every
revised line reads against the value it replaces. Planned days, section counts
and cost-group totals are derived from those lines server-side.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Any, Iterable, Sequence

from fastapi import HTTPException, Request
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload, selectinload

from app.core.time import as_utc
from app.core.units import depth_to_meters
from app.domain import afe_costing as engine
from app.models import (
    Afe,
    AuditLog,
    DailyCostEntry,
    HoleSection,
    Phase,
    Rig,
    Well,
    WellSection,
)
from app.models.drilling_path import WellDrillingPath, WellOccurrenceEvent, WellPathOrigin, WellSectionInstance
from app.models.rig_well import WellPhase
from app.models.entities import User
from app.models.sow_adjustment import (
    AfeSowAdjustment,
    AfeSowConsumableLine,
    AfeSowExchangeRate,
    AfeSowPlanCoverage,
    AfeSowServiceCharge,
    AfeSowServiceLine,
    AfeSowServiceRate,
    AfeSowServiceScopeDays,
    AfeSowServiceScopeRate,
    AfeSowServiceSectionRate,
    AfeSowTangibleLine,
    DailyCostAmendment,
    WellPlanAdjustment,
    WellPlanAdjustmentPhase,
    WellPlanAdjustmentSection,
)
from app.schemas.afe import (
    ConsumableLineIn,
    EstimateIn,
    ServiceLineIn,
    TangibleLineIn,
)
from app.schemas.sow_adjustment import (
    AfeSowAdjustmentCreate,
    AfeSowAdjustmentOut,
    AfeSowAdjustmentPreviewOut,
    AfeSowAdjustmentUpdate,
    AfeSowBundleOut,
    DailyCostAmendmentOut,
    PlanSectionIn,
    PlanSectionOut,
    PlanPhaseOut,
    SowApprovalIn,
    WellAdjustedSummary,
    WellPlanAdjustmentCreate,
    WellPlanAdjustmentOut,
    WellPlanAdjustmentUpdate,
)
from app.services import afe as afe_service
from app.services import audit
from app.services import well_lifecycle

# Reopening a submitted sheet whose cost date is older than this needs the
# dedicated daily-cost:amend capability in addition to daily-cost:reopen.
AMENDMENT_THRESHOLD_DAYS = 30


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _actor_name(user: User) -> str:
    return user.full_name or user.email


def _commit(db: Session) -> None:
    try:
        db.commit()
    except IntegrityError as error:
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail="This adjustment conflicts with an existing record. Refresh and retry.",
        ) from error


def _record_audit(
    db: Session,
    *,
    user: User,
    action: str,
    entity_type: str,
    record_id: str | None,
    entity_label: str,
    summary: str,
    request: Request | None,
) -> None:
    audit.record(
        db,
        organization_id=user.organization_id,
        actor=user,
        action=action,
        entity_type=entity_type,
        entity_id=record_id,
        entity_label=entity_label,
        summary=summary,
        request=request,
    )


def _money(value: Decimal | None) -> Decimal | None:
    return None if value is None else Decimal(value)


# ---------------------------------------------------------------------------
# Lookups
# ---------------------------------------------------------------------------


def _afe_or_404(db: Session, afe_id: str, organization_id: str) -> Afe:
    afe = db.scalar(
        select(Afe).where(Afe.id == afe_id, Afe.organization_id == organization_id)
    )
    if afe is None:
        raise HTTPException(status_code=404, detail="AFE not found in this workspace")
    if afe.is_deleted:
        raise HTTPException(status_code=409, detail="Restore this AFE before recording SOW adjustments")
    return afe


def _well_or_404(db: Session, well_id: str, organization_id: str) -> Well:
    well = db.scalars(
        select(Well)
        .options(
            joinedload(Well.rig),
            selectinload(Well.sections).selectinload(WellSection.phases),
        )
        .where(Well.id == well_id, Well.organization_id == organization_id)
    ).unique().first()
    if well is None:
        raise HTTPException(status_code=404, detail="Well not found in this workspace")
    return well


def _require_open_scope(db: Session, organization_id: str, afe: Afe, purpose: str) -> None:
    """An AFE revision changes the budget of a scope that is still being executed.

    The estimate behind it is priced against the well's signed-off plan, so the
    scope must be upcoming or active on a configured plan — the same rule that
    guards the AFE estimate itself and daily costs. Voiding is never blocked.
    """
    well = db.scalars(
        select(Well)
        .options(
            selectinload(Well.sections).selectinload(WellSection.phases),
            selectinload(Well.completion_sections).selectinload(WellSection.phases),
        )
        .where(Well.id == afe.well_id, Well.organization_id == organization_id)
    ).unique().first()
    if well is None:
        return
    blocker = well_lifecycle.planning_blocker(well, afe.configuration_scope, purpose)
    if blocker:
        raise HTTPException(status_code=409, detail=blocker)


def _well_scope_days(well: Well, scope: str) -> tuple[Decimal, int]:
    sections = well.sections_for_scope(scope)
    total = sum((phase.days for section in sections for phase in section.phases), Decimal("0"))
    return Decimal(total), len(sections)


def _original_totals(db: Session, organization_id: str, afe: Afe) -> tuple[Decimal | None, ...]:
    """Snapshot the saved estimate totals; nulls mean pending conversion."""
    try:
        estimate = afe_service.get_estimate(db, organization_id, afe.id)
    except HTTPException:
        raise
    except Exception as error:  # noqa: BLE001 - malformed legacy estimates surface as validation
        raise HTTPException(
            status_code=422,
            detail=f"The saved estimate for {afe.afe_code} cannot be read. Open the AFE and resave its estimate first.",
        ) from error
    summary = estimate.summary
    services = _money(summary.services_total)
    consumables = _money(summary.consumables_total)
    tangibles = _money(summary.tangibles_total)
    total = _money(summary.total)
    currency = summary.currency.standard_currency or ""
    converted = summary.currency.converted
    if not converted:
        return None, None, None, None, currency
    return services, consumables, tangibles, total, currency


# ---------------------------------------------------------------------------
# Pair keys: link each revised (after) line to the entered (before) value
# ---------------------------------------------------------------------------


def _assign_pair_keys(
    payloads: Sequence[Any], prefix: str, before_keys: set[str], kind: str
) -> list[str]:
    """Pair keys for the after rows, in payload order.

    Rows carrying a ``pair_key`` keep it (linking to the before row they
    replace). Keyless rows fall back to the before key at the same position
    when that one is still unclaimed, else they are recorded as additions.
    """
    keys: list[str] = []
    used: set[str] = set()
    any_explicit = any((getattr(payload, "pair_key", "") or "").strip() for payload in payloads)
    for index, payload in enumerate(payloads):
        incoming = (getattr(payload, "pair_key", "") or "").strip()
        if incoming:
            key = incoming
        elif any_explicit:
            # Mixed payloads: keyless rows are additions, never positional pairs.
            key = f"new-{prefix}{index}"
        else:
            key = f"{prefix}{index}" if f"{prefix}{index}" in before_keys and f"{prefix}{index}" not in used else f"new-{prefix}{index}"
        if key in used:
            raise HTTPException(
                status_code=422,
                detail=f"Duplicate {kind} line key '{key}' in the revised entries",
            )
        used.add(key)
        keys.append(key)
    return keys


# ---------------------------------------------------------------------------
# Well plan adjustments — the well-configuration grid, entered as a revision
# ---------------------------------------------------------------------------


def _validate_adds_path_type(
    db: Session,
    organization_id: str,
    well: Well | None,
    adds_path_type: str | None,
    configuration_scope: str,
) -> None:
    """A revision can only add a drilling path the well does not have (F11)."""
    if not adds_path_type:
        return
    if configuration_scope != "drilling":
        raise HTTPException(
            status_code=422,
            detail="Only a drilling plan adjustment can add a drilling path",
        )
    if well is None:
        raise HTTPException(status_code=404, detail="Well not found in this workspace")
    if adds_path_type == "PH":
        raise HTTPException(
            status_code=422,
            detail=(
                "A Pilot Hole is part of the original plan and is chosen when the well is "
                "configured — a later revision only adds a Main Hole."
            ),
        )
    if adds_path_type == "ST":
        # A sidetrack is never pre-planned (F12): it exists only after actual
        # parent drilling and a recorded field decision through the explicit
        # Initiate Sidetrack command. No revision, template, import or bulk
        # action may originate one.
        raise HTTPException(
            status_code=422,
            detail=(
                "A sidetrack cannot be added by a plan revision. It originates only from a "
                "recorded field decision after actual drilling — use Initiate Sidetrack on the "
                "parent path."
            ),
        )
    if adds_path_type != "MH":
        raise HTTPException(
            status_code=422,
            detail="adds_path_type must be MH (or omitted) — only a Main Hole is added by revision",
        )
    existing = db.scalar(
        select(WellDrillingPath.id).where(
            WellDrillingPath.organization_id == organization_id,
            WellDrillingPath.well_id == well.id,
            WellDrillingPath.path_type == adds_path_type,
        ).limit(1)
    )
    if existing is not None:
        raise HTTPException(
            status_code=409,
            detail=f"This well already has a {adds_path_type} path; a revision cannot add a second one",
        )


def _validate_plan_grid(
    db: Session,
    organization_id: str,
    sections: Sequence[PlanSectionIn],
    *,
    well: Well | None = None,
    adds_main_hole: bool = False,
    scope: str = "drilling",
) -> None:
    """Validate the revised grid per drilling path (F14).

    Ordering is a property of one path, not of the whole grid: a PH row ending
    at 1,000 m and an MH row beginning at 0 m are both valid because they
    describe different physical paths. Duplicate occurrences, duplicate phases
    within an occurrence and a silent path move are refused.
    """

    def record_or_422(model: Any, record_id: str, label: str) -> Any:
        record = db.scalar(
            select(model).where(model.id == record_id, model.organization_id == organization_id)
        )
        if record is None:
            raise HTTPException(status_code=422, detail=f"{label} not found in this workspace")
        return record

    configured_paths: dict[str, str] = {}
    if well is not None and scope == "drilling":
        for row in db.execute(
            select(WellSection.hole_section_id, WellSection.path_id, WellSection.scope).where(
                WellSection.organization_id == organization_id,
                WellSection.well_id == well.id,
                WellSection.scope == "drilling",
            )
        ).all():
            if row.path_id:
                configured_paths[row.hole_section_id] = row.path_id

    # The same master may occur once per drilling path in the revised plan (the
    # Revision 2 multi-path model — PH, MH, later ST each carry their own
    # occurrence). One physical occurrence is still a hard collision: the same
    # identity AND range appearing twice on the same path.
    seen_intervals: set[tuple[str, Decimal, Decimal, str]] = set()
    seen_occurrences: set[str] = set()
    previous_by_path: dict[str, Decimal] = {}
    for section_index, section_input in enumerate(sections, start=1):
        if scope != "drilling" and (section_input.path_id or section_input.section_instance_id):
            raise HTTPException(status_code=422, detail="Drilling path and occurrence IDs are only valid in a drilling plan.")
        section = record_or_422(HoleSection, section_input.hole_section_id, "Hole Section")
        path_key = section_input.path_id or ""
        if section_input.path_id:
            path_or_422 = db.scalar(
                select(WellDrillingPath).where(
                    WellDrillingPath.id == section_input.path_id,
                    WellDrillingPath.organization_id == organization_id,
                    WellDrillingPath.well_id == well.id if well is not None else True,
                )
            )
            if path_or_422 is None:
                raise HTTPException(
                    status_code=422,
                    detail=f"Section {section_index}: drilling path not found on this well",
                )
            if (path_or_422.path_type == "ST" and not section_input.section_instance_id
                    and section_input.work_kind is None):
                raise HTTPException(status_code=422, detail="A new sidetrack occurrence needs an explicit work_kind.")
        if section_input.section_instance_id:
            if section_input.section_instance_id in seen_occurrences:
                raise HTTPException(
                    status_code=422,
                    detail=(
                        f"Section {section_index}: wellbore occurrence "
                        f"{section_input.section_instance_id} appears twice in the revised plan"
                    ),
                )
            seen_occurrences.add(section_input.section_instance_id)
            if well is not None:
                instance = db.scalar(
                    select(WellSectionInstance).where(
                        WellSectionInstance.id == section_input.section_instance_id,
                        WellSectionInstance.organization_id == organization_id,
                        WellSectionInstance.well_id == well.id,
                    )
                )
                if instance is None:
                    raise HTTPException(
                        status_code=422,
                        detail=f"Section {section_index}: wellbore occurrence not found on this well",
                    )
                if instance.hole_section_id != section.id:
                    raise HTTPException(status_code=422, detail=f"Section {section_index}: occurrence belongs to a different hole section")
                if instance.path_id and section_input.path_id and instance.path_id != section_input.path_id:
                    raise HTTPException(
                        status_code=422,
                        detail=(
                            f"Section {section_index}: occurrence {instance.wb_code} belongs to "
                            "another drilling path and cannot be moved by a plan revision"
                        ),
                    )
                if instance.path_id and not section_input.path_id:
                    path_key = instance.path_id
        elif section_input.path_id is None and not adds_main_hole:
            # In a conventional revision, a legacy unlinked row can inherit
            # its configured path. A late-MH row is a new occurrence instead.
            path_key = configured_paths.get(section.id, "")
        interval_key = (
            section.id,
            Decimal(section_input.from_depth),
            Decimal(section_input.to_depth),
            path_key,
        )
        if interval_key in seen_intervals:
            raise HTTPException(status_code=422, detail=f"Hole Section '{section.section_code}' is duplicated")
        seen_intervals.add(interval_key)
        if Decimal(section_input.from_depth) > Decimal(section_input.to_depth):
            raise HTTPException(status_code=422, detail=f"Section {section_index}: from depth must not exceed to depth")
        previous_to_depth = previous_by_path.get(path_key)
        if previous_to_depth is not None and Decimal(section_input.from_depth) < previous_to_depth:
            raise HTTPException(
                status_code=422,
                detail=(
                    f"Section {section_index}: on this path the from depth must be at least the "
                    f"previous section's to depth ({previous_to_depth})"
                ),
            )
        previous_by_path[path_key] = Decimal(section_input.to_depth)
        seen_phases: set[str] = set()
        for phase_input in section_input.phases:
            phase = record_or_422(Phase, phase_input.phase_id, "Phase")
            if phase.id in seen_phases:
                raise HTTPException(
                    status_code=422,
                    detail=f"Section '{section.section_code}': phase '{phase.phase_code}' is duplicated",
                )
            seen_phases.add(phase.id)


# The event ties a signed grid to its publication and records its input unit.
# An old signed adjustment without this event is not a published recovery.
RECOVERY_AUTHORITIES = {unit: f"drilling_recovery_plan:{unit}" for unit in ("m", "ft")}


def published_recovery_plans(
    db: Session, organization_id: str, well_id: str, *, cutoff: datetime | None = None,
) -> list[tuple[WellPlanAdjustment, str, str]]:
    """Published (revision, input unit, ST anchor) in revision order."""
    filters = [
        WellPlanAdjustment.organization_id == organization_id,
        WellPlanAdjustment.well_id == well_id,
        WellPlanAdjustment.configuration_scope == "drilling",
        WellPlanAdjustment.status == "approved",
        WellPlanAdjustment.approved_at == WellOccurrenceEvent.effective_at,
        WellOccurrenceEvent.organization_id == organization_id,
        WellOccurrenceEvent.well_id == well_id,
        WellOccurrenceEvent.event_type == "verify",
        WellOccurrenceEvent.authority.in_(tuple(RECOVERY_AUTHORITIES.values())),
        WellDrillingPath.organization_id == organization_id,
        WellDrillingPath.well_id == well_id,
        WellDrillingPath.path_type == "ST",
    ]
    if cutoff is not None:
        filters.append(WellPlanAdjustment.approved_at <= cutoff)
    rows = db.execute(
        select(WellPlanAdjustment, WellOccurrenceEvent.authority, WellOccurrenceEvent.path_id)
        .join(WellOccurrenceEvent, WellOccurrenceEvent.evidence_ref == WellPlanAdjustment.id)
        .join(WellDrillingPath, WellDrillingPath.id == WellOccurrenceEvent.path_id)
        .where(*filters).order_by(WellPlanAdjustment.revision_number)
    )
    unit_by_authority = {authority: unit for unit, authority in RECOVERY_AUTHORITIES.items()}
    return [(revision, unit_by_authority[authority], path_id) for revision, authority, path_id in rows]


def _before_plan_rows(
    well: Well, scope: str, organization_id: str, adjustment_id: str,
    *, source: Sequence[WellPlanAdjustmentSection] | None = None,
) -> list[WellPlanAdjustmentSection]:
    rows: list[WellPlanAdjustmentSection] = []
    sections = sorted(well.sections_for_scope(scope) if source is None else source, key=lambda row: row.sort_order)
    for section_index, section in enumerate(sections):
        row = WellPlanAdjustmentSection(
            organization_id=organization_id,
            adjustment_id=adjustment_id,
            plan_side="before",
            pair_key=f"s{section_index}",
            hole_section_id=section.hole_section_id,
            path_id=getattr(section, "path_id", None),
            section_instance_id=section.instance_id if source is None else section.section_instance_id,
            work_kind=(section.drilling_kind if source is None else section.work_kind) or "new_hole",
            from_depth=section.from_depth,
            to_depth=section.to_depth,
            remarks=section.remarks or "",
            sort_order=section_index,
        )
        row.phases = [
            WellPlanAdjustmentPhase(
                organization_id=organization_id,
                adjustment_id=adjustment_id,
                plan_side="before",
                pair_key=f"p{section_index}-{phase_index}",
                phase_id=phase.phase_id,
                days=phase.days,
                remarks=phase.remarks or "",
                sort_order=phase_index,
            )
            for phase_index, phase in enumerate(sorted(section.phases, key=lambda row: row.sort_order))
        ]
        rows.append(row)
    return rows


def _after_plan_rows(
    sections: Sequence[PlanSectionIn],
    before_rows: Sequence[WellPlanAdjustmentSection],
    organization_id: str,
    adjustment_id: str,
) -> list[WellPlanAdjustmentSection]:
    before_section_keys = {row.pair_key for row in before_rows}
    before_by_instance = {row.section_instance_id: row for row in before_rows if row.section_instance_id}
    before_phase_keys = {
        phase.pair_key for row in before_rows for phase in row.phases
    }
    priors = [before_by_instance.get(payload.section_instance_id) for payload in sections]
    keyed_sections = [
        payload.model_copy(update={"pair_key": prior.pair_key if prior else f"new-s{i}"})
        if not payload.pair_key and payload.section_instance_id else payload
        for i, (payload, prior) in enumerate(zip(sections, priors, strict=True))
    ]
    section_keys = _assign_pair_keys(keyed_sections, "s", before_section_keys, "section")
    rows: list[WellPlanAdjustmentSection] = []
    for section_index, (payload, section_key, prior) in enumerate(zip(sections, section_keys, priors, strict=True)):
        phase_keys = _assign_pair_keys(payload.phases, f"p{section_index}-", before_phase_keys, "phase")
        row = WellPlanAdjustmentSection(
            organization_id=organization_id,
            adjustment_id=adjustment_id,
            plan_side="after",
            pair_key=section_key,
            hole_section_id=payload.hole_section_id,
            path_id=payload.path_id or (prior.path_id if prior else None),
            section_instance_id=payload.section_instance_id,
            work_kind=payload.work_kind or (prior.work_kind if prior else None) or "new_hole",
            from_depth=Decimal(payload.from_depth),
            to_depth=Decimal(payload.to_depth),
            remarks=payload.remarks or "",
            sort_order=section_index,
        )
        row.phases = [
            WellPlanAdjustmentPhase(
                organization_id=organization_id,
                adjustment_id=adjustment_id,
                plan_side="after",
                pair_key=phase_key,
                phase_id=phase_payload.phase_id,
                days=Decimal(phase_payload.days),
                remarks=phase_payload.remarks or "",
                sort_order=phase_index,
            )
            for phase_index, (phase_payload, phase_key) in enumerate(
                zip(payload.phases, phase_keys, strict=True)
            )
        ]
        rows.append(row)
    return rows


def _plan_geometry(row: Any) -> tuple[Any, ...]:
    """Business values of a plan row, independent of side or pairing key."""
    return (
        row.hole_section_id, row.from_depth, row.to_depth, row.remarks or "",
        tuple((phase.phase_id, phase.days, phase.remarks or "") for phase in row.phases),
    )


def _late_mh_after_rows(
    sections: Sequence[PlanSectionIn], well: Well, revision: WellPlanAdjustment,
    before: Sequence[WellPlanAdjustmentSection],
) -> list[WellPlanAdjustmentSection]:
    # An addition does not alter any existing path. Existing rows may be absent
    # from an addition payload or round-tripped unchanged with their identity.
    by_instance = {s.section_instance_id: s for s in before if s.section_instance_id}
    before_keys = {s.pair_key for s in before}
    additions = []
    for section in sections:
        if section.path_id or section.section_instance_id:
            prior = by_instance.get(section.section_instance_id)
            if (prior is None or (section.path_id is not None and section.path_id != prior.path_id)
                    or _plan_geometry(section) != _plan_geometry(prior)
                    or (section.work_kind is not None and section.work_kind != prior.work_kind)):
                raise HTTPException(status_code=422, detail="Adding a Main Hole cannot change existing path rows. Send only new MH sections or keep existing occurrences unchanged.")
            continue
        if section.pair_key in before_keys or section.work_kind is None or section.from_depth >= section.to_depth:
            raise HTTPException(status_code=422, detail="Each new Main Hole section needs its own positive depth range and explicit work_kind; do not pair it with an existing occurrence.")
        additions.append(section.model_copy(update={
            "pair_key": None, "phases": [phase.model_copy(update={"pair_key": None}) for phase in section.phases],
        }))
    if not additions:
        raise HTTPException(status_code=422, detail="Specify at least one new Main Hole section.")
    # A late MH is additive to the signed grid, including any approved PH day changes.
    carried = _before_plan_rows(well, revision.configuration_scope, revision.organization_id, revision.id,
                                source=before)
    for section in carried:
        section.plan_side = "after"
        for phase in section.phases:
            phase.plan_side = "after"
    extra = _after_plan_rows(additions, before, revision.organization_id, revision.id)
    for i, section in enumerate(extra, start=len(carried)):
        section.sort_order = i
        section.pair_key = f"new-mh-s{i}"
        for j, phase in enumerate(section.phases):
            phase.pair_key = f"new-mh-p{i}-{j}"
    return [*carried, *extra]


def _materialize_main_hole(
    db: Session, well: Well, revision: WellPlanAdjustment, user: User, previous: WellPlanAdjustment | None,
) -> WellDrillingPath:
    """Publish a typed additive MH projection without modifying existing rows."""
    from app.core.time import as_utc
    from app.services.drilling_paths import _next_wb_number, paths_for_well, require_enhanced_writes

    org = revision.organization_id
    require_enhanced_writes(db, org)
    _validate_adds_path_type(db, org, well, revision.adds_path_type, revision.configuration_scope)
    paths = paths_for_well(db, org, well.id)
    if not any(path.path_type == "PH" and path.status == "active" for path in paths):
        raise HTTPException(status_code=409, detail="A late Main Hole requires an active Pilot Hole.")

    before = [s for s in revision.sections if s.plan_side == "before"]
    current = sorted(well.sections_for_scope("drilling"), key=lambda s: s.sort_order)
    proposal_time = as_utc(revision.created_at)

    def signature(section):
        return (section.path_id, section.section_instance_id, section.work_kind, _plan_geometry(section))

    # Separate the signed engineering baseline from the physical configuration.
    # An approved duration change must not require rewriting the original PH.
    signed = ([s for s in previous.sections if s.plan_side == "after"] if previous else
              _before_plan_rows(well, "drilling", org, revision.id))
    carried = [s for s in revision.sections if s.plan_side == "after" and not s.pair_key.startswith("new-mh-s")]
    expected = [signature(s) for s in signed]
    live = {s.instance_id: s for s in current}
    if ([signature(s) for s in before] != expected or [signature(s) for s in carried] != expected
            or len(before) != len(current) or len(live) != len(current)
            or {s.section_instance_id for s in before} != set(live)
            or any(not s.section_instance_id or s.path_id != live[s.section_instance_id].path_id
                   or s.hole_section_id != live[s.section_instance_id].hole_section_id
                   or s.work_kind != live[s.section_instance_id].drilling_kind
                   or s.from_depth != live[s.section_instance_id].from_depth
                   or s.to_depth != live[s.section_instance_id].to_depth for s in before)
            or any(as_utc(s.updated_at) > proposal_time or any(
                as_utc(phase.updated_at) > proposal_time for phase in s.phases) for s in current)):
        raise HTTPException(status_code=409, detail="The configured drilling plan changed after this proposal. Void it and re-propose against the current plan.", headers={"X-Error-Code": "PLAN_SUPERSEDED"})
    additions = [s for s in revision.sections if s.plan_side == "after" and s.pair_key.startswith("new-mh-s")]
    if not additions or any(s.organization_id != org or s.path_id or s.section_instance_id for s in additions):
        raise HTTPException(status_code=422, detail="This proposal lacks unambiguous Main Hole geometry. Re-save it with explicitly classified new MH sections before approval.")
    td = max(s.to_depth for s in additions)
    path = WellDrillingPath(
        organization_id=org, well_id=well.id, path_type="MH", path_number=1, path_code="MH-01",
        programme_order=max(p.programme_order for p in paths) + 1,
        origin="added_by_revision", status="planned", plan_adjustment_id=revision.id,
        planned_td_m=depth_to_meters(td, well.depth_unit, quant=None),
        planned_td_input=td, planned_td_unit=well.depth_unit,
        remarks=f"Main Hole authorized by plan adjustment Rev {revision.revision_number}",
        created_by=_actor_name(user),
    )
    db.add(path)
    db.flush()
    wb = _next_wb_number(db, org, well.id)
    order = max((s.sort_order for s in current), default=-1) + 1
    for i, proposed in enumerate(additions):
        _publish_occurrence(db, well, path, proposed, wb + i, order + i, "added_by_revision")
    db.flush()
    return path


def _publish_occurrence(
    db: Session, well: Well, path: WellDrillingPath, proposed: WellPlanAdjustmentSection,
    wb: int, order: int, origin: str,
) -> None:
    instance = WellSectionInstance(
        organization_id=well.organization_id, well_id=well.id, path_id=path.id,
        hole_section_id=proposed.hole_section_id, wb_number=wb, wb_code=f"WB-{wb:03d}", origin=origin,
    )
    db.add(instance)
    db.flush()
    # Seed the configuration-side identity for consumers that require a section
    # and phases. Later revisions change the signed grid, not this base row.
    section = WellSection(
        organization_id=well.organization_id, well_id=well.id, scope="drilling", path_id=path.id,
        instance_id=instance.id, hole_section_id=proposed.hole_section_id,
        from_depth=proposed.from_depth, to_depth=proposed.to_depth,
        drilling_kind=proposed.work_kind, remarks=proposed.remarks, sort_order=order,
    )
    section.phases = [WellPhase(
        organization_id=well.organization_id, phase_id=phase.phase_id, days=phase.days,
        remarks=phase.remarks, sort_order=phase.sort_order,
    ) for phase in proposed.phases]
    db.add(section)
    proposed.path_id = path.id
    proposed.section_instance_id = instance.id


def _publish_recovery_plan(
    db: Session, well: Well, revision: WellPlanAdjustment, user: User, approved_at: datetime,
    previous: WellPlanAdjustment | None,
) -> bool:
    """Publish a full recovery grid without rewriting earlier configuration or approvals."""
    from app.services.drilling_paths import _flush, _next_wb_number, paths_for_well, require_enhanced_writes

    if revision.configuration_scope != "drilling":
        return False
    org = revision.organization_id
    after = [row for row in revision.sections if row.plan_side == "after"]
    paths = {path.id: path for path in paths_for_well(db, org, well.id)}
    st_ids = {row.path_id for row in after if row.path_id in paths and paths[row.path_id].path_type == "ST"}
    history = published_recovery_plans(db, org, well.id)
    if not st_ids and not history:
        return False  # Conventional planned-days adjustments retain their existing behavior.
    require_enhanced_writes(db, org)
    unit = well.scope_value("drilling", "depth_unit")
    current = well.sections_for_scope("drilling")
    # Rebuild the same comparison grid used at draft creation. Legacy drafts
    # only used published recovery geometry or the original configuration.
    if revision.base_plan_revision is None:
        previous = history[-1][0] if history else None
    live_before = _before_plan_rows(
        well, "drilling", org, revision.id,
        source=[s for s in previous.sections if s.plan_side == "after"] if previous else None,
    )
    before = [row for row in revision.sections if row.plan_side == "before"]

    def signature(row: WellPlanAdjustmentSection) -> tuple[Any, ...]:
        return (row.path_id, row.section_instance_id, row.work_kind, _plan_geometry(row))

    if ([signature(row) for row in before] != [signature(row) for row in live_before]
            or (history and unit != history[-1][1])
            or (not history and any(as_utc(s.updated_at) > as_utc(revision.created_at) for s in current))):
        raise HTTPException(409, "The drilling plan changed after this proposal. Void it and submit a new full recovery grid.",
                            headers={"X-Error-Code": "PLAN_SUPERSEDED"})

    origins = {row.path_id: row for row in db.scalars(select(WellPathOrigin).where(
        WellPathOrigin.organization_id == org, WellPathOrigin.path_id.in_(st_ids),
    ))}
    instances = {row.id: row for row in db.scalars(select(WellSectionInstance).where(
        WellSectionInstance.organization_id == org, WellSectionInstance.well_id == well.id,
    ))}
    configured_ids = {row.instance_id for row in current if row.organization_id == org}
    before_by_pair = {row.pair_key: row for row in before}
    seen: set[str] = set()
    additions: list[WellPlanAdjustmentSection] = []
    if not after:
        raise HTTPException(422, "A recovery plan requires a full occurrence-aware drilling grid.")
    _validate_plan_grid(db, org, [PlanSectionIn.model_validate(row, from_attributes=True) for row in after], well=well)
    for row in after:
        path = paths.get(row.path_id)
        if row.organization_id != org or path is None or row.work_kind not in ("new_hole", "enlargement", "other"):
            raise HTTPException(422, "Every recovery section needs a path on this well and an explicit work kind.")
        prior = before_by_pair.get(row.pair_key)
        if prior is not None and prior.section_instance_id != row.section_instance_id:
            raise HTTPException(422, "A recovery revision cannot replace an existing occurrence's identity. Use a new row for an addition.")
        if row.section_instance_id:
            instance = instances.get(row.section_instance_id)
            if (instance is None or instance.id not in configured_ids or instance.path_id != path.id
                    or instance.hole_section_id != row.hole_section_id or instance.id in seen):
                raise HTTPException(422, "A recovery row must keep its own drilling path and section occurrence on this well.")
            seen.add(instance.id)
        elif path.path_type != "ST" or path.status not in ("field_decision", "active", "suspended") or row.from_depth >= row.to_depth:
            raise HTTPException(422, "Only an open sidetrack can add an occurrence, with a positive depth range. Keep existing path occurrence IDs.")
        else:
            if any(s.path_id == path.id and s.from_depth < row.to_depth and row.from_depth < s.to_depth for s in current):
                raise HTTPException(422, "This sidetrack range overlaps a known occurrence. Keep its existing ID rather than adding a replacement.")
            additions.append(row)
        if path.path_type == "ST":
            origin = origins.get(path.id)
            parent = instances.get(origin.parent_section_instance_id) if origin else None
            if (origin is None or origin.approval not in ("pending", "approved") or origin.depth_reference != "MD"
                    or origin.kickoff_md_m is None or origin.parent_path_id != path.parent_path_id
                    or origin.parent_path_id not in paths or parent is None or parent.path_id != origin.parent_path_id):
                raise HTTPException(409, "The sidetrack has no eligible recorded field decision and parent occurrence.")
            if row.work_kind == "new_hole" and depth_to_meters(row.from_depth, unit, quant=None) < origin.kickoff_md_m:
                raise HTTPException(422, "A sidetrack's new-hole range cannot begin above its recorded kick-off.")

    anchor = min(st_ids) if st_ids else history[-1][2]
    if additions:
        wb = _next_wb_number(db, org, well.id)
        order = max((s.sort_order for s in current), default=-1) + 1
        for i, row in enumerate(additions):
            _publish_occurrence(db, well, paths[row.path_id], row, wb + i, order + i, "field_decision")
    db.add(WellOccurrenceEvent(
        organization_id=org, well_id=well.id, path_id=anchor, event_type="verify",
        effective_at=approved_at, actor=_actor_name(user), authority=RECOVERY_AUTHORITIES[unit],
        evidence_ref=revision.id, reason=revision.reason,
    ))
    _flush(db, "publishing the drilling recovery plan")
    return True


def _plan_grid_totals(rows: Sequence[WellPlanAdjustmentSection]) -> tuple[Decimal, int]:
    days = sum(
        (Decimal(phase.days) for row in rows for phase in row.phases),
        Decimal("0"),
    )
    return Decimal(days), len(rows)


def _plan_labels(
    db: Session, organization_id: str, rows: Sequence[WellPlanAdjustmentSection]
) -> tuple[dict[str, HoleSection], dict[str, Phase]]:
    section_ids = {row.hole_section_id for row in rows}
    phase_ids = {phase.phase_id for row in rows for phase in row.phases}
    lookups = afe_service._load_lookups(
        db, organization_id, hole_section_ids=section_ids, phase_ids=phase_ids
    )
    return lookups.hole_sections, lookups.phases


def _plan_out(
    db: Session, row: WellPlanAdjustment, well: Well | None = None, *, signed_unit: str | None = None,
) -> WellPlanAdjustmentOut:
    before_rows = sorted(
        (section for section in row.sections if section.plan_side == "before"),
        key=lambda section: section.sort_order,
    )
    after_rows = sorted(
        (section for section in row.sections if section.plan_side == "after"),
        key=lambda section: section.sort_order,
    )
    section_labels, phase_labels = _plan_labels(db, row.organization_id, [*before_rows, *after_rows])
    before_sections = {section.pair_key: section for section in before_rows}
    after_sections = {section.pair_key: section for section in after_rows}
    before_phases = {phase.pair_key: phase for section in before_rows for phase in section.phases}
    after_phases = {phase.pair_key: phase for section in after_rows for phase in section.phases}

    def phase_signature(phase: WellPlanAdjustmentPhase, section_key: str) -> tuple[Any, ...]:
        return (phase.phase_id, Decimal(phase.days), phase.remarks or "", section_key)

    def section_signature(section: WellPlanAdjustmentSection) -> tuple[Any, ...]:
        return (
            section.hole_section_id,
            Decimal(section.from_depth),
            Decimal(section.to_depth),
            section.remarks or "",
        )

    def phase_change(
        phase: WellPlanAdjustmentPhase, section_key: str, side: str
    ) -> str:
        counterpart = before_phases if side == "after" else after_phases
        other = counterpart.get(phase.pair_key)
        if other is None:
            return "added" if side == "after" else "removed"
        other_section_key = next(
            (s.pair_key for s in (before_rows if side == "after" else after_rows) if other in s.phases),
            "",
        )
        if phase_signature(phase, section_key) != phase_signature(other, other_section_key):
            return "modified"
        return "kept"

    def build(side: str) -> list[PlanSectionOut]:
        rows = after_rows if side == "after" else before_rows
        counterparts = before_sections if side == "after" else after_sections
        result: list[PlanSectionOut] = []
        for section in rows:
            phase_change_any = False
            other = counterparts.get(section.pair_key)
            if other is None:
                change = "added" if side == "after" else "removed"
            else:
                change = "kept"
                if section_signature(section) != section_signature(other):
                    change = "modified"
            phase_rows: list[PlanPhaseOut] = []
            for phase in sorted(section.phases, key=lambda row: row.sort_order):
                change_phase = phase_change(phase, section.pair_key, side)
                if change_phase != "kept":
                    phase_change_any = True
                record = phase_labels.get(phase.phase_id)
                phase_rows.append(
                    PlanPhaseOut(
                        pair_key=phase.pair_key,
                        plan_side=side,
                        phase_id=phase.phase_id,
                        phase_code=record.phase_code if record else "",
                        phase_name=record.phase_name if record else "Removed phase",
                        days=Decimal(phase.days),
                        remarks=phase.remarks or "",
                        change=change_phase,
                    )
                )
            if change == "kept" and phase_change_any:
                change = "modified"
            hole = section_labels.get(section.hole_section_id)
            result.append(
                PlanSectionOut(
                    pair_key=section.pair_key,
                    plan_side=side,
                    hole_section_id=section.hole_section_id,
                    path_id=getattr(section, "path_id", None),
                    section_instance_id=getattr(section, "section_instance_id", None),
                    work_kind=getattr(section, "work_kind", None),
                    section_code=hole.section_code if hole else "",
                    section_name=hole.section_name if hole else "Removed section",
                    from_depth=Decimal(section.from_depth),
                    to_depth=Decimal(section.to_depth),
                    remarks=section.remarks or "",
                    total_days=sum((Decimal(phase.days) for phase in section.phases), Decimal("0")),
                    change=change,
                    phases=phase_rows,
                )
            )
        return result

    # Removed lines still matter to the before side: a before phase whose pair
    # moved to another section or changed values is 'modified', and one with no
    # after pair at all is 'removed' — both computed inside build().
    return WellPlanAdjustmentOut(
        id=row.id,
        well_id=row.well_id,
        configuration_scope=row.configuration_scope,
        revision_number=row.revision_number,
        status=row.status,
        reason=row.reason,
        sow_summary=row.sow_summary or "",
        planned_days_before=Decimal(row.planned_days_before),
        planned_days_after=Decimal(row.planned_days_after),
        delta_days=Decimal(row.planned_days_after) - Decimal(row.planned_days_before),
        section_count_before=row.section_count_before,
        section_count_after=row.section_count_after,
        sections_before=build("before"),
        sections_after=build("after"),
        depth_unit=signed_unit or (well.scope_value(row.configuration_scope, "depth_unit") if well else "m"),
        well_code=well.well_code if well else "",
        well_name=well.well_name if well else "",
        # The approved revision's path authority (MH only) so the register can
        # show which revision authorized a late Main Hole.
        adds_path_type=row.adds_path_type,
        created_by=row.created_by or "",
        approved_by=row.approved_by or "",
        approved_at=row.approved_at,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


def list_well_plan_adjustments(
    db: Session, organization_id: str, well_id: str, scope: str | None = None
) -> list[WellPlanAdjustmentOut]:
    well = _well_or_404(db, well_id, organization_id)
    statement = select(WellPlanAdjustment).where(
        WellPlanAdjustment.organization_id == organization_id,
        WellPlanAdjustment.well_id == well_id,
    )
    if scope:
        statement = statement.where(WellPlanAdjustment.configuration_scope == scope)
    rows = list(db.scalars(statement.order_by(WellPlanAdjustment.revision_number.desc())).all())
    signed_units = {revision.id: unit for revision, unit, _ in published_recovery_plans(db, organization_id, well_id)} if scope != "completion" else {}
    return [_plan_out(db, row, well, signed_unit=signed_units.get(row.id)) for row in rows]


def original_drilling_grids(db: Session, organization_id: str, well_ids: Sequence[str], cutoff: datetime):
    """Before the first signed plan, exclude later MH/ST rows published into configuration.

    Call only for wells with no approved drilling revision at the requested cutoff.
    """
    if not well_ids:
        return {}
    first = select(func.min(WellPlanAdjustment.revision_number).label("revision"),
                   WellPlanAdjustment.well_id.label("well_id")).where(
        WellPlanAdjustment.organization_id == organization_id,
        WellPlanAdjustment.well_id.in_(well_ids),
        WellPlanAdjustment.configuration_scope == "drilling",
        WellPlanAdjustment.status == "approved",
        WellPlanAdjustment.approved_at > cutoff,
    ).group_by(WellPlanAdjustment.well_id).subquery()
    rows = db.scalars(select(WellPlanAdjustment).join(first, (
        (WellPlanAdjustment.well_id == first.c.well_id)
        & (WellPlanAdjustment.revision_number == first.c.revision)
    )).where(WellPlanAdjustment.organization_id == organization_id,
             WellPlanAdjustment.configuration_scope == "drilling"))
    return {r.well_id: [s for s in r.sections if s.plan_side == "before"] for r in rows}


def effective_well_plan_adjustment(
    db: Session, organization_id: str, well_id: str, scope: str
) -> WellPlanAdjustment | None:
    return db.scalar(
        select(WellPlanAdjustment)
        .where(
            WellPlanAdjustment.organization_id == organization_id,
            WellPlanAdjustment.well_id == well_id,
            WellPlanAdjustment.configuration_scope == scope,
            WellPlanAdjustment.status == "approved",
        )
        .order_by(WellPlanAdjustment.revision_number.desc())
        .limit(1)
    )


def create_well_plan_adjustment(
    db: Session,
    organization_id: str,
    well_id: str,
    data: WellPlanAdjustmentCreate,
    user: User,
    request: Request | None,
) -> WellPlanAdjustmentOut:
    from app.services.drilling_paths import lock_well

    well = _well_or_404(db, well_id, organization_id)
    lock_well(db, well)
    # An adjustment revises a signed-off plan that is still being executed. A
    # draft plan is simply edited; a scope in final review or completed has a
    # closed plan and must be returned to Active first.
    blocker = well_lifecycle.planning_blocker(well, data.configuration_scope, "recording a plan adjustment")
    if blocker:
        raise HTTPException(status_code=409, detail=blocker)
    if data.adds_path_type:
        # Naming a path a revision will add is an enhanced write (rollout
        # switch, section 9.1): conventional revisions never carry one.
        from app.services.drilling_paths import require_enhanced_writes

        require_enhanced_writes(db, organization_id)
    open_draft = db.scalar(
        select(WellPlanAdjustment.revision_number).where(
            WellPlanAdjustment.organization_id == organization_id,
            WellPlanAdjustment.well_id == well_id,
            WellPlanAdjustment.configuration_scope == data.configuration_scope,
            WellPlanAdjustment.status == "draft",
        )
    )
    if open_draft is not None:
        raise HTTPException(
            status_code=409,
            detail=f"Revision {open_draft} for {well.well_code} ({data.configuration_scope}) is still a draft. Approve or void it before starting another.",
        )
    _validate_plan_grid(db, organization_id, data.sections, well=well,
                        adds_main_hole=data.adds_path_type == "MH", scope=data.configuration_scope)
    _validate_adds_path_type(db, organization_id, well, data.adds_path_type, data.configuration_scope)
    revision = int(
        db.scalar(
            select(func.coalesce(func.max(WellPlanAdjustment.revision_number), 0)).where(
                WellPlanAdjustment.organization_id == organization_id,
                WellPlanAdjustment.well_id == well_id,
                WellPlanAdjustment.configuration_scope == data.configuration_scope,
            )
        )
        or 0
    ) + 1
    previous = effective_well_plan_adjustment(db, organization_id, well.id, data.configuration_scope)
    base = previous.revision_number if previous else 0
    if data.base_plan_revision is not None and data.base_plan_revision != base:
        raise HTTPException(409, "The approved plan changed. Reload before revising it.")
    row = WellPlanAdjustment(
        base_plan_revision=base,
        organization_id=organization_id,
        well_id=well.id,
        configuration_scope=data.configuration_scope,
        revision_number=revision,
        status="draft",
        reason=data.reason.strip(),
        adds_path_type=data.adds_path_type,
        sow_summary=data.sow_summary.strip(),
        created_by=_actor_name(user),
        created_by_user_id=user.id,
    )
    db.add(row)
    db.flush()
    before_rows = _before_plan_rows(
        well, data.configuration_scope, organization_id, row.id,
        source=[section for section in previous.sections if section.plan_side == "after"] if previous else None,
    )
    after_rows = (_late_mh_after_rows(data.sections, well, row, before_rows)
                  if row.adds_path_type == "MH" else _after_plan_rows(data.sections, before_rows, organization_id, row.id))
    for section in [*before_rows, *after_rows]:
        db.add(section)
    before_days, before_count = _plan_grid_totals(before_rows)
    after_days, after_count = _plan_grid_totals(after_rows)
    row.planned_days_before = before_days
    row.planned_days_after = after_days
    row.section_count_before = before_count
    row.section_count_after = after_count
    _record_audit(
        db, user=user, action="create", entity_type="well_plan_adjustment", record_id=row.id,
        entity_label=f"{well.well_code} {data.configuration_scope} Rev {revision}",
        summary=(
            f"Recorded {data.configuration_scope} plan adjustment Rev {revision} (draft) for well {well.well_code}: "
            f"{after_days:,.3f} days across {after_count} section(s) vs configured {before_days:,.3f} days "
            f"across {before_count} section(s). Reason: {row.reason}"
        ),
        request=request,
    )
    _commit(db)
    db.refresh(row)
    return _plan_out(db, row, well)


def _lock_well_plan_adjustment(
    db: Session, organization_id: str, adjustment_id: str,
) -> tuple[Well, WellPlanAdjustment]:
    from app.services.drilling_paths import lock_well

    scope = (WellPlanAdjustment.id == adjustment_id, WellPlanAdjustment.organization_id == organization_id)
    well_id = db.scalar(select(WellPlanAdjustment.well_id).where(*scope))
    if well_id is None:
        raise HTTPException(status_code=404, detail="Plan adjustment not found in this workspace")
    well = _well_or_404(db, well_id, organization_id)
    lock_well(db, well)
    revision = db.scalar(select(WellPlanAdjustment).where(*scope).with_for_update()
                         .execution_options(populate_existing=True))
    if revision is None:
        raise HTTPException(status_code=404, detail="Plan adjustment not found in this workspace")
    return well, revision


def update_well_plan_adjustment(
    db: Session,
    organization_id: str,
    adjustment_id: str,
    data: WellPlanAdjustmentUpdate,
    user: User,
    request: Request | None,
) -> WellPlanAdjustmentOut:
    well, row = _lock_well_plan_adjustment(db, organization_id, adjustment_id)
    if row.status != "draft":
        raise HTTPException(status_code=409, detail="Only a draft plan adjustment can be edited. Record a new revision instead.")
    payload = data.model_dump(exclude_unset=True)
    changed: list[str] = []
    for field in ("reason", "sow_summary"):
        if payload.get(field) is not None and payload[field] != getattr(row, field):
            setattr(row, field, payload[field])
            changed.append(field)
    if "adds_path_type" in payload:
        _validate_adds_path_type(db, organization_id, well, data.adds_path_type, row.configuration_scope)
        if data.adds_path_type != row.adds_path_type:
            if data.sections is None:
                raise HTTPException(status_code=422, detail="Changing Main Hole authority requires a replacement plan grid.")
            from app.services.drilling_paths import require_enhanced_writes

            require_enhanced_writes(db, organization_id)
            row.adds_path_type = data.adds_path_type
            changed.append("added path authority")
    if data.sections is not None:
        _validate_plan_grid(db, organization_id, data.sections, well=well,
                            adds_main_hole=row.adds_path_type == "MH", scope=row.configuration_scope)
        before_rows = [section for section in row.sections if section.plan_side == "before"]
        for stale in [section for section in row.sections if section.plan_side == "after"]:
            db.delete(stale)
        db.flush()
        after_rows = (_late_mh_after_rows(data.sections, well, row, before_rows)
                      if row.adds_path_type == "MH" else _after_plan_rows(data.sections, before_rows, organization_id, row.id))
        for section in after_rows:
            db.add(section)
        after_days, after_count = _plan_grid_totals(after_rows)
        row.planned_days_after = after_days
        row.section_count_after = after_count
        changed.append("revised plan grid")
    well = db.get(Well, row.well_id)
    if changed:
        _record_audit(
            db, user=user, action="update", entity_type="well_plan_adjustment", record_id=row.id,
            entity_label=f"{well.well_code if well else row.well_id} Rev {row.revision_number}",
            summary=f"Updated plan adjustment Rev {row.revision_number} for well {well.well_code if well else ''}: {', '.join(changed)}",
            request=request,
        )
        _commit(db)
        db.refresh(row)
    return _plan_out(db, row, well)


def _set_well_plan_status(
    db: Session,
    organization_id: str,
    adjustment_id: str,
    status: str,
    user: User,
    request: Request | None,
    remarks: str = "",
) -> WellPlanAdjustmentOut:
    well, row = _lock_well_plan_adjustment(db, organization_id, adjustment_id)
    label = f"{well.well_code} {row.configuration_scope} Rev {row.revision_number}"
    if status == "approved":
        is_owner = any(role.is_owner for role in user.roles)
        creator_id = row.created_by_user_id
        is_creator = creator_id == user.id if creator_id else row.created_by == _actor_name(user)
        if is_creator and (not is_owner or row.adds_path_type == "MH"):
            raise HTTPException(status_code=403, detail="The person who created this plan adjustment cannot approve it.")
        if row.adds_path_type == "MH" and row.status == "approved":
            from app.services.drilling_paths import _resolve_mh_authority

            _resolve_mh_authority(db, organization_id, well, row.id)
            if not any(s.plan_side == "after" and s.pair_key.startswith("new-mh-s")
                       and s.path_id and s.section_instance_id for s in row.sections):
                raise HTTPException(status_code=409, detail="The previously approved Main Hole has unresolved geometry. It requires a reviewed repair, not a replay.")
            return _plan_out(db, row, well)
        if row.status != "draft":
            raise HTTPException(status_code=409, detail="Only a draft plan adjustment can be approved")
        blocker = well_lifecycle.planning_blocker(well, row.configuration_scope, "approving a plan adjustment")
        if blocker:
            raise HTTPException(status_code=409, detail=blocker)
        activation_note = ""
        current = effective_well_plan_adjustment(db, organization_id, well.id, row.configuration_scope)
        if row.base_plan_revision is not None and row.base_plan_revision != (current.revision_number if current else 0):
            raise HTTPException(409, "Plan baseline changed. Void this draft and prepare a new revision.")
        if current is not None and current.revision_number > row.revision_number:
            raise HTTPException(status_code=409, detail="A newer approved plan supersedes this proposal.", headers={"X-Error-Code": "PLAN_SUPERSEDED"})
        if row.adds_path_type == "MH":
            mh = _materialize_main_hole(db, well, row, user, current)
            activation_note = f" Main Hole {mh.path_code} and its sections authorized by this revision."
        approved_at = _now()
        if not row.adds_path_type and _publish_recovery_plan(db, well, row, user, approved_at, current):
            activation_note = " Published the authorized recovery ranges and any new sidetrack occurrences."
        row.status = "approved"
        row.approved_by = _actor_name(user)
        row.approved_at = approved_at
        action, summary = "approve", (
            f"Approved {row.configuration_scope} plan adjustment Rev {row.revision_number} for well "
            f"{well.well_code if well else ''}: {Decimal(row.planned_days_after):,.3f} days"
            + activation_note
            + (f". {remarks.strip()}" if remarks.strip() else "")
        )
    else:
        if row.status == "approved" and row.adds_path_type == "MH":
            raise HTTPException(status_code=409, detail="An authorized Main Hole must be resolved through a reviewed successor plan; void cannot orphan its occurrences.")
        if (row.status == "approved" and row.configuration_scope == "drilling" and any(
            revision.id == row.id for revision, _, _ in published_recovery_plans(db, organization_id, well.id)
        )):
            raise HTTPException(409, "A published recovery plan requires a reviewed successor; void cannot remove its signed authority.")
        if row.status == "void":
            raise HTTPException(status_code=409, detail="This plan adjustment is already void")
        if row.status == "approved" and db.scalar(select(AfeSowAdjustment.id).where(
            AfeSowAdjustment.organization_id == organization_id,
            AfeSowAdjustment.well_id == well.id,
            AfeSowAdjustment.configuration_scope == row.configuration_scope,
            AfeSowAdjustment.pricing_plan_revision == row.revision_number,
            AfeSowAdjustment.status == "approved",
        )):
            raise HTTPException(409, "An approved SOW uses this plan. Prepare a successor revision.")
        if row.status == "approved" and db.scalar(select(WellPlanAdjustment.id).where(
            WellPlanAdjustment.organization_id == organization_id,
            WellPlanAdjustment.well_id == well.id,
            WellPlanAdjustment.configuration_scope == row.configuration_scope,
            WellPlanAdjustment.status == "approved",
            WellPlanAdjustment.base_plan_revision == row.revision_number,
        )):
            raise HTTPException(409, "A later approved plan depends on this revision. Prepare a successor revision.")
        row.status = "void"
        action, summary = "void", f"Voided plan adjustment {label}" + (f": {remarks.strip()}" if remarks.strip() else "")
    _record_audit(
        db, user=user, action=action, entity_type="well_plan_adjustment", record_id=row.id,
        entity_label=label, summary=summary, request=request,
    )
    _commit(db)
    db.refresh(row)
    return _plan_out(db, row, well)


def approve_well_plan_adjustment(
    db: Session, organization_id: str, adjustment_id: str, user: User, request: Request | None, remarks: str = ""
) -> WellPlanAdjustmentOut:
    return _set_well_plan_status(db, organization_id, adjustment_id, "approved", user, request, remarks)


def void_well_plan_adjustment(
    db: Session, organization_id: str, adjustment_id: str, user: User, request: Request | None, remarks: str = ""
) -> WellPlanAdjustmentOut:
    return _set_well_plan_status(db, organization_id, adjustment_id, "void", user, request, remarks)


# ---------------------------------------------------------------------------
# AFE SOW adjustments — the AFE estimate modules, entered as a revision
# ---------------------------------------------------------------------------


def _estimate_payload(data: Any) -> EstimateIn:
    """Strip pairing keys and hand the estimate modules to theAFE pipeline."""

    return EstimateIn(
        standard_currency=data.standard_currency or "",
        exchange_rates=[
            {"currency_code": rate.currency_code, "rate": rate.rate} for rate in data.exchange_rates
        ],
        services=[ServiceLineIn.model_validate(line.model_dump(exclude={"pair_key"})) for line in data.services],
        consumables=[
            ConsumableLineIn.model_validate(line.model_dump(exclude={"pair_key"})) for line in data.consumables
        ],
        tangibles=[TangibleLineIn.model_validate(line.model_dump(exclude={"pair_key"})) for line in data.tangibles],
    )


def _source_rows(afe: Afe, revision: AfeSowAdjustment | None, collection: str, prefix: str):
    """Use the actual approved pair keys, including additions and gaps after removals."""
    if revision is not None:
        return [(line.pair_key, line) for line in getattr(revision, collection) if line.plan_side == "after"]
    return [(f"{prefix}{i}", line) for i, line in enumerate(getattr(afe, collection))]


def _before_afe_rows(afe: Afe, adjustment: AfeSowAdjustment,
                     previous: AfeSowAdjustment | None) -> None:
    """Freeze the effective line baseline independently of the original AFE totals."""
    organization_id = adjustment.organization_id

    def line_meta(pair_key: str) -> dict[str, Any]:
        return {
            "organization_id": organization_id,
            "adjustment_id": adjustment.id,
            "plan_side": "before",
            "pair_key": pair_key,
        }

    rows: list[Any] = []
    for index, (key, line) in enumerate(_source_rows(afe, previous, "service_lines", "sv")):
        row = AfeSowServiceLine(
            **line_meta(key),
            service_id=line.service_id,
            charging_basis=line.charging_basis,
            hole_section_id=line.hole_section_id,
            phase_id=line.phase_id,
            currency=line.currency,
            service_amount=Decimal(line.service_amount),
            remarks=line.remarks or "",
            sort_order=index,
        )
        row.rates = [
            AfeSowServiceRate(
                organization_id=organization_id,
                plan_side="before",
                pair_key=row.pair_key,
                charge_category=rate.charge_category,
                unit_rate=Decimal(rate.unit_rate),
                sort_order=rate.sort_order,
            )
            for rate in line.rates
        ]
        row.charges = [
            AfeSowServiceCharge(
                organization_id=organization_id,
                plan_side="before",
                pair_key=row.pair_key,
                charge_category=charge.charge_category,
                quantity=Decimal(charge.quantity),
                quantity_unit=charge.quantity_unit,
                sort_order=charge.sort_order,
            )
            for charge in line.charges
        ]
        row.section_rates = [
            AfeSowServiceSectionRate(
                organization_id=organization_id,
                plan_side="before",
                pair_key=row.pair_key,
                hole_section_id=entry.hole_section_id,
                phase_id=entry.phase_id,
                amount=Decimal(entry.amount),
                sort_order=entry.sort_order,
            )
            for entry in line.section_rates
        ]
        row.scope_rates = [
            AfeSowServiceScopeRate(
                organization_id=organization_id,
                plan_side="before",
                pair_key=row.pair_key,
                hole_section_id=entry.hole_section_id,
                phase_id=entry.phase_id,
                charge_category=entry.charge_category,
                unit_rate=Decimal(entry.unit_rate),
                sort_order=entry.sort_order,
            )
            for entry in line.scope_rates
        ]
        row.scope_days = [
            AfeSowServiceScopeDays(
                organization_id=organization_id,
                plan_side="before",
                pair_key=row.pair_key,
                charge_category=entry.charge_category,
                hole_section_id=entry.hole_section_id,
                phase_id=entry.phase_id,
                quantity=Decimal(entry.quantity),
                quantity_unit=entry.quantity_unit,
                sort_order=entry.sort_order,
            )
            for entry in line.scope_days
        ]
        rows.append(row)
    for index, (key, line) in enumerate(_source_rows(afe, previous, "consumable_lines", "cs")):
        rows.append(
            AfeSowConsumableLine(
                **line_meta(key),
                category=line.category,
                hole_section_id=line.hole_section_id,
                phase_id=line.phase_id,
                drill_bit_id=line.drill_bit_id,
                quantity=Decimal(line.quantity),
                captured_rate=Decimal(line.captured_rate),
                override_rate=Decimal(line.override_rate) if line.override_rate is not None else None,
                estimated_amount=Decimal(line.estimated_amount) if line.estimated_amount is not None else None,
                currency=line.currency,
                remarks=line.remarks or "",
                sort_order=index,
            )
        )
    for index, (key, line) in enumerate(_source_rows(afe, previous, "tangible_lines", "tg")):
        rows.append(
            AfeSowTangibleLine(
                **line_meta(key),
                tangible_id=line.tangible_id,
                quantity=Decimal(line.quantity),
                captured_rate=Decimal(line.captured_rate),
                override_rate=Decimal(line.override_rate) if line.override_rate is not None else None,
                currency=line.currency,
                uom=line.uom or "",
                remarks=line.remarks or "",
                sort_order=index,
            )
        )
    _attach_lines(adjustment, rows)


def _after_afe_rows(
    adjustment: AfeSowAdjustment,
    resolved: afe_service.Resolved,
    keys: dict[str, list[str]],
) -> None:
    """Store the validated revised lines on the after side of the revision."""

    organization_id = adjustment.organization_id
    rows: list[Any] = []
    for index, row in enumerate(resolved.services):
        pair_key = keys["services"][index]
        line = AfeSowServiceLine(
            organization_id=organization_id,
            adjustment_id=adjustment.id,
            plan_side="after",
            pair_key=pair_key,
            service_id=row.service.id,
            charging_basis=row.basis,
            hole_section_id=row.section_id,
            phase_id=row.phase_id,
            currency=row.currency,
            service_amount=Decimal(row.service_amount),
            remarks=row.remarks or "",
            sort_order=index,
        )
        line.rates = [
            AfeSowServiceRate(
                organization_id=organization_id,
                plan_side="after",
                pair_key=pair_key,
                charge_category=category,
                unit_rate=rate,
                sort_order=order,
            )
            for order, (category, rate) in enumerate(row.rates)
        ]
        line.charges = [
            AfeSowServiceCharge(
                organization_id=organization_id,
                plan_side="after",
                pair_key=pair_key,
                charge_category=category,
                quantity=quantity,
                quantity_unit=unit,
                sort_order=order,
            )
            for order, (category, quantity, unit) in enumerate(row.charges)
        ]
        line.section_rates = [
            AfeSowServiceSectionRate(
                organization_id=organization_id,
                plan_side="after",
                pair_key=pair_key,
                hole_section_id=section_id,
                phase_id=phase_id,
                amount=amount,
                sort_order=order,
            )
            for order, (section_id, phase_id, amount) in enumerate(row.section_rates)
        ]
        line.scope_rates = [
            AfeSowServiceScopeRate(
                organization_id=organization_id,
                plan_side="after",
                pair_key=pair_key,
                hole_section_id=section_id,
                phase_id=phase_id,
                charge_category=category,
                unit_rate=rate,
                sort_order=order,
            )
            for order, (section_id, phase_id, category, rate) in enumerate(row.scope_rates)
        ]
        line.scope_days = [
            AfeSowServiceScopeDays(
                organization_id=organization_id,
                plan_side="after",
                pair_key=pair_key,
                charge_category=category,
                hole_section_id=section_id,
                phase_id=phase_id,
                quantity=quantity,
                quantity_unit=unit,
                sort_order=order,
            )
            for order, (section_id, phase_id, category, quantity, unit) in enumerate(row.scope_days)
        ]
        rows.append(line)
    for index, row in enumerate(resolved.consumables):
        rows.append(
            AfeSowConsumableLine(
                organization_id=organization_id,
                adjustment_id=adjustment.id,
                plan_side="after",
                pair_key=keys["consumables"][index],
                category=row.category,
                hole_section_id=row.section_id,
                phase_id=row.phase_id,
                drill_bit_id=row.drill_bit.id if row.drill_bit else None,
                quantity=Decimal(row.quantity),
                captured_rate=Decimal(row.captured_rate),
                override_rate=Decimal(row.override_rate) if row.override_rate is not None else None,
                estimated_amount=Decimal(row.estimated_amount) if row.estimated_amount is not None else None,
                currency=row.currency,
                remarks=row.remarks or "",
                sort_order=index,
            )
        )
    for index, row in enumerate(resolved.tangibles):
        rows.append(
            AfeSowTangibleLine(
                organization_id=organization_id,
                adjustment_id=adjustment.id,
                plan_side="after",
                pair_key=keys["tangibles"][index],
                tangible_id=row.tangible.id,
                quantity=Decimal(row.quantity),
                captured_rate=Decimal(row.captured_rate),
                override_rate=Decimal(row.override_rate) if row.override_rate is not None else None,
                currency=row.currency,
                uom=row.uom or "",
                remarks=row.remarks or "",
                sort_order=index,
            )
        )
    _attach_lines(adjustment, rows)


def _attach_lines(adjustment: AfeSowAdjustment, rows: list[Any]) -> None:
    for row in rows:
        if isinstance(row, AfeSowServiceLine):
            adjustment.service_lines.append(row)
        elif isinstance(row, AfeSowConsumableLine):
            adjustment.consumable_lines.append(row)
        else:
            adjustment.tangible_lines.append(row)


def _sow_resolved(
    services: Sequence[AfeSowServiceLine],
    consumables: Sequence[AfeSowConsumableLine],
    tangibles: Sequence[AfeSowTangibleLine],
    lookups: afe_service.Lookups,
) -> afe_service.Resolved:
    """Rebuild priced-line inputs from stored revision rows (pair keys kept)."""

    resolved = afe_service.Resolved()
    for row in services:
        service = lookups.services.get(row.service_id)
        rates = tuple((rate.charge_category, Decimal(rate.unit_rate)) for rate in row.rates)
        charges = tuple(
            (charge.charge_category, Decimal(charge.quantity), charge.quantity_unit) for charge in row.charges
        )
        section_rates = tuple(
            (entry.hole_section_id, entry.phase_id, Decimal(entry.amount)) for entry in row.section_rates
        )
        scope_rates = tuple(
            (entry.hole_section_id, entry.phase_id, entry.charge_category, Decimal(entry.unit_rate))
            for entry in row.scope_rates
        )
        scope_days = tuple(
            (entry.hole_section_id, entry.phase_id, entry.charge_category, Decimal(entry.quantity), entry.quantity_unit)
            for entry in row.scope_days
        )
        resolved.services.append(
            afe_service.RService(
                key=row.pair_key,
                id=row.id,
                service=service,
                basis=row.charging_basis,
                section_id=row.hole_section_id,
                phase_id=row.phase_id,
                currency=row.currency,
                service_amount=Decimal(row.service_amount),
                remarks=row.remarks,
                rates=rates,
                charges=charges,
                section_rates=section_rates,
                scope_rates=scope_rates,
                scope_days=scope_days,
                scopes=afe_service._service_scopes(
                    row.charging_basis, row.hole_section_id, row.phase_id, scope_rates, scope_days, section_rates
                ),
                line=engine.ServiceLine(
                    key=row.pair_key,
                    label=afe_service._service_label(service),
                    charging_basis=row.charging_basis,
                    currency=row.currency,
                    section_id=row.hole_section_id,
                    phase_id=row.phase_id,
                    service_amount=Decimal(row.service_amount),
                    rates=tuple(engine.RateInput(category, rate) for category, rate in rates),
                    charges=tuple(engine.ChargeInput(category, qty, unit) for category, qty, unit in charges),
                    section_rates=tuple(
                        engine.SectionRateInput(section_id, phase_id, amount)
                        for section_id, phase_id, amount in section_rates
                    ),
                    service_rates=tuple(
                        engine.ServiceRateInput(category, rate, section_id, phase_id)
                        for section_id, phase_id, category, rate in scope_rates
                    ),
                    scope_days=tuple(
                        engine.ScopeDaysInput(category, qty, unit, section_id, phase_id)
                        for section_id, phase_id, category, qty, unit in scope_days
                    ),
                ),
            )
        )
    for row in consumables:
        drill_bit = lookups.drill_bits.get(row.drill_bit_id or "")
        label = afe_service._label(drill_bit.bit_code, drill_bit.bit_name) if drill_bit else "Drill bit removed from master data"
        if row.category != engine.CONSUMABLE_DRILL_BITS:
            label = row.category
        resolved.consumables.append(
            afe_service.RConsumable(
                key=row.pair_key,
                id=row.id,
                category=row.category,
                section_id=row.hole_section_id,
                phase_id=row.phase_id,
                drill_bit=drill_bit,
                quantity=Decimal(row.quantity),
                captured_rate=Decimal(row.captured_rate),
                override_rate=Decimal(row.override_rate) if row.override_rate is not None else None,
                estimated_amount=Decimal(row.estimated_amount) if row.estimated_amount is not None else None,
                currency=row.currency,
                remarks=row.remarks,
                line=engine.ConsumableLine(
                    key=row.pair_key,
                    label=label,
                    category=row.category,
                    section_id=row.hole_section_id,
                    phase_id=row.phase_id,
                    quantity=Decimal(row.quantity),
                    captured_rate=Decimal(row.captured_rate),
                    override_rate=Decimal(row.override_rate) if row.override_rate is not None else None,
                    estimated_amount=Decimal(row.estimated_amount) if row.estimated_amount is not None else None,
                    currency=row.currency,
                ),
            )
        )
    for row in tangibles:
        tangible = lookups.tangibles.get(row.tangible_id)
        label = afe_service._label(tangible.tangible_code, tangible.tangible_name) if tangible else "Tangible removed from master data"
        resolved.tangibles.append(
            afe_service.RTangible(
                key=row.pair_key,
                id=row.id,
                tangible=tangible,
                quantity=Decimal(row.quantity),
                captured_rate=Decimal(row.captured_rate),
                override_rate=Decimal(row.override_rate) if row.override_rate is not None else None,
                currency=row.currency,
                uom=row.uom,
                remarks=row.remarks,
                line=engine.TangibleLine(
                    key=row.pair_key,
                    label=label,
                    quantity=Decimal(row.quantity),
                    captured_rate=Decimal(row.captured_rate),
                    override_rate=Decimal(row.override_rate) if row.override_rate is not None else None,
                    currency=row.currency,
                    uom=row.uom,
                ),
            )
        )
    return resolved


def _sow_line_lookups(
    db: Session,
    organization_id: str,
    services: Sequence[AfeSowServiceLine],
    consumables: Sequence[AfeSowConsumableLine],
    tangibles: Sequence[AfeSowTangibleLine],
) -> afe_service.Lookups:
    return afe_service._load_lookups(
        db,
        organization_id,
        service_ids=[row.service_id for row in services],
        drill_bit_ids=[row.drill_bit_id or "" for row in consumables],
        tangible_ids=[row.tangible_id for row in tangibles],
        hole_section_ids=[
            value
            for value in (
                *(row.hole_section_id or "" for row in services),
                *(row.hole_section_id for row in consumables),
                *(entry.hole_section_id for row in services for entry in row.section_rates),
            )
        ],
        phase_ids=[
            value
            for value in (
                *(row.phase_id or "" for row in services),
                *(row.phase_id or "" for row in consumables),
                *(entry.phase_id or "" for row in services for entry in row.section_rates),
            )
        ],
    )


def _side_rates(rows: Sequence[AfeSowExchangeRate], side: str) -> dict[str, Decimal]:
    return {
        row.currency_code: Decimal(row.rate)
        for row in rows
        if row.plan_side == side
    }


def plan_grid(sections, coverage=None):
    """Project funded occurrences onto the rate card's section and phase keys."""
    selected = [s for s in sections if not coverage or s.pair_key in coverage]
    if coverage and len(selected) != len(coverage):
        raise HTTPException(409, "The saved SOW coverage no longer matches the signed plan.")
    groups = {}
    for section in selected:
        key = section.hole_section_id
        if key in groups and not coverage:
            raise HTTPException(409, "Repeated sections require approved path or wellbore coverage before pricing.")
        _, phases = groups.setdefault(key, (section.section_name, {}))
        if len({p.phase_id for p in section.phases}) != len(section.phases):
            raise HTTPException(409, "Repeated phases in one occurrence require review before pricing.")
        for phase in section.phases:
            prior = phases.get(phase.phase_id)
            days = phase.days + (prior.days if prior else Decimal(0))
            phases[phase.phase_id] = engine.PhaseScope(phase.phase_id, phase.phase_name, days)
    return engine.WellScope(tuple(engine.SectionScope(key, label, tuple(phases.values()))
                                  for key, (label, phases) in groups.items()))


def check_unassigned_occurrences(before, after):
    original = {s.hole_section_id: s.section_instance_id for s in before if s.section_instance_id}
    if any(s.section_instance_id and original.get(s.hole_section_id, s.section_instance_id)
           != s.section_instance_id for s in after):
        raise HTTPException(409, "Section occurrence changed. Review path assignments before pricing.")


def plan_coverage(db, afe, sections, *, state=None, allow_empty=False):
    """Resolve only current, approved awards. Never infer an occurrence from its name."""
    if afe.configuration_scope != "drilling":
        return {}
    state = state or afe_service._funding_state_for_afe(db, afe)
    if afe.id not in state.managed:
        return {}
    today = afe_service.wat_today()
    eligible, _ = afe_service._effective_awards(state, today, afe_service._funding_cutoff(today))
    if afe.id not in eligible:
        raise HTTPException(409, "AFE coverage is not currently effective. Review approval, dates and replacements.")
    awards = {(a.path_id, a.section_instance_id): a.id for a in state.rows[afe.id]}
    instances = afe_service._funding_targets(db, WellSectionInstance, afe.organization_id,
                                             {s.section_instance_id for s in sections if s.section_instance_id})
    selected = {}
    seen = set()
    for section in sections:
        instance = instances.get(section.section_instance_id)
        if (not instance or instance.well_id != afe.well_id or instance.path_id != section.path_id
                or instance.hole_section_id != section.hole_section_id or instance.id in seen):
            raise HTTPException(409, "Confirm a distinct path and wellbore for each plan section before pricing.")
        seen.add(instance.id)
        assignment = awards.get((instance.path_id, instance.id)) or awards.get((instance.path_id, None))
        if assignment:
            if instance.execution_state == "cancelled" or state.paths[instance.path_id].status == "cancelled":
                raise HTTPException(409, "Review funding for the cancelled path or wellbore before pricing.")
            selected[section.pair_key] = assignment
    if not selected and not allow_empty:
        raise HTTPException(409, "No plan sections match this AFE's approved coverage. Review the funding assignment.")
    return selected


def _stored_coverage(db, adjustment):
    return dict(db.execute(select(AfeSowPlanCoverage.pair_key, AfeSowPlanCoverage.assignment_id).where(
        AfeSowPlanCoverage.organization_id == adjustment.organization_id,
        AfeSowPlanCoverage.adjustment_id == adjustment.id,
    )).all())


def _pricing_scope(db, well, scope, revision, *, afe=None, snapshot=None):
    """Use live funding for writes and frozen selection for historical reads."""
    if not revision:
        return afe_service._scope_for_well(well, scope), {}
    plan = db.scalar(select(WellPlanAdjustment).where(
        WellPlanAdjustment.organization_id == well.organization_id,
        WellPlanAdjustment.well_id == well.id, WellPlanAdjustment.configuration_scope == scope,
        WellPlanAdjustment.revision_number == revision, WellPlanAdjustment.approved_at.is_not(None),
    ))
    if not plan:
        raise HTTPException(409, "The signed plan used for pricing is unavailable.")
    signed = _plan_out(db, plan, well)
    sections = signed.sections_after
    coverage = _stored_coverage(db, snapshot) if snapshot is not None else plan_coverage(db, afe, sections)
    if snapshot is None and not coverage:
        check_unassigned_occurrences(signed.sections_before, sections)
    return plan_grid(sections, coverage), coverage


def _pricing_source(db, adjustment, side):
    if side == "after":
        return adjustment
    if not adjustment.base_revision:
        return None
    return db.scalar(select(AfeSowAdjustment).where(
        AfeSowAdjustment.organization_id == adjustment.organization_id,
        AfeSowAdjustment.afe_id == adjustment.afe_id,
        AfeSowAdjustment.revision_number == adjustment.base_revision,
    ))


def _bundle_out(
    db: Session,
    organization_id: str,
    adjustment: AfeSowAdjustment,
    side: str,
) -> AfeSowBundleOut:
    """Reprice one side of the revision exactly as its lines were entered."""

    services = sorted(
        (row for row in adjustment.service_lines if row.plan_side == side), key=lambda row: row.sort_order
    )
    consumables = sorted(
        (row for row in adjustment.consumable_lines if row.plan_side == side), key=lambda row: row.sort_order
    )
    tangibles = sorted(
        (row for row in adjustment.tangible_lines if row.plan_side == side), key=lambda row: row.sort_order
    )
    lookups = _sow_line_lookups(db, organization_id, services, consumables, tangibles)
    resolved = _sow_resolved(services, consumables, tangibles, lookups)
    well = db.get(Well, adjustment.well_id)
    source = _pricing_source(db, adjustment, side)
    scope, _ = _pricing_scope(db, well, adjustment.configuration_scope,
                              source.pricing_plan_revision if source else None, snapshot=source)
    priced = afe_service._price(
        scope,
        resolved,
        lookups,
        adjustment.standard_currency or "",
        _side_rates(adjustment.exchange_rates, side),
    )
    return AfeSowBundleOut(
        services=priced.services,
        consumables=priced.consumables,
        tangibles=priced.tangibles,
        summary=priced.summary,
    )


def _adjustment_out(
    db: Session,
    row: AfeSowAdjustment,
    afe: Afe | None = None,
    well: Well | None = None,
    *,
    include_lines: bool = True,
) -> AfeSowAdjustmentOut:
    original = row.original_total if row.original_total is not None else None
    delta = (Decimal(row.adjusted_total) - Decimal(original)) if original is not None else Decimal(row.adjusted_total)
    before = _bundle_out(db, row.organization_id, row, "before") if include_lines else None
    previous_total = before.summary.total if before and before.summary.currency.converted else None
    return AfeSowAdjustmentOut(
        funded_section_keys=sorted(_stored_coverage(db, row)) if row.pricing_plan_revision else [],
        base_revision=row.base_revision,
        observed_plan_revision=row.observed_plan_revision,
        pricing_plan_revision=row.pricing_plan_revision,
        applied_plan_revision=row.applied_plan_revision,
        id=row.id,
        afe_id=row.afe_id,
        well_id=row.well_id,
        rig_id=row.rig_id,
        configuration_scope=row.configuration_scope,
        revision_number=row.revision_number,
        status=row.status,
        reason=row.reason,
        sow_summary=row.sow_summary or "",
        standard_currency=row.standard_currency or "",
        original_services_total=row.original_services_total,
        original_consumables_total=row.original_consumables_total,
        original_tangibles_total=row.original_tangibles_total,
        original_total=row.original_total,
        adjusted_services_total=Decimal(row.adjusted_services_total),
        adjusted_consumables_total=Decimal(row.adjusted_consumables_total),
        adjusted_tangibles_total=Decimal(row.adjusted_tangibles_total),
        adjusted_total=Decimal(row.adjusted_total),
        delta_total=delta,
        before=before,
        incremental_delta=(Decimal(row.adjusted_total) - previous_total if previous_total is not None else None),
        after=_bundle_out(db, row.organization_id, row, "after") if include_lines else None,
        afe_code=afe.afe_code if afe else "",
        afe_name=afe.afe_name if afe else "",
        well_code=well.well_code if well else "",
        well_name=well.well_name if well else "",
        created_by=row.created_by or "",
        approved_by=row.approved_by or "",
        approved_at=row.approved_at,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


def list_afe_adjustments(db: Session, organization_id: str, afe_id: str) -> list[AfeSowAdjustmentOut]:
    afe = _afe_or_404(db, afe_id, organization_id)
    well = db.get(Well, afe.well_id)
    rows = list(
        db.scalars(
            select(AfeSowAdjustment)
            .where(AfeSowAdjustment.organization_id == organization_id, AfeSowAdjustment.afe_id == afe_id)
            .order_by(AfeSowAdjustment.revision_number.desc())
        ).all()
    )
    return [_adjustment_out(db, row, afe, well) for row in rows]


def effective_afe_adjustment(db: Session, organization_id: str, afe_id: str) -> AfeSowAdjustment | None:
    """The latest approved adjustment for one AFE, or None when there is none."""
    return db.scalar(
        select(AfeSowAdjustment)
        .where(
            AfeSowAdjustment.organization_id == organization_id,
            AfeSowAdjustment.afe_id == afe_id,
            AfeSowAdjustment.status == "approved",
        )
        .order_by(AfeSowAdjustment.revision_number.desc())
        .limit(1)
    )


def effective_afe_adjustments_for_well(
    db: Session, organization_id: str, well_id: str
) -> dict[str, AfeSowAdjustment]:
    """Latest approved AFE adjustment per AFE of one well, keyed by AFE id."""
    rows = list(
        db.scalars(
            select(AfeSowAdjustment)
            .where(
                AfeSowAdjustment.organization_id == organization_id,
                AfeSowAdjustment.well_id == well_id,
                AfeSowAdjustment.status == "approved",
            )
            .order_by(AfeSowAdjustment.afe_id, AfeSowAdjustment.revision_number.desc())
        ).all()
    )
    effective: dict[str, AfeSowAdjustment] = {}
    for row in rows:
        effective.setdefault(row.afe_id, row)
    return effective


def _retain_captured_rates(afe: Afe, previous: AfeSowAdjustment | None, data: Any,
                           resolved: afe_service.Resolved) -> None:
    """A quantity edit must not recapture today's catalogue price for a paired item."""
    for module, collection, prefix, identity in (
        ("consumables", "consumable_lines", "cs", "drill_bit_id"),
        ("tangibles", "tangible_lines", "tg", "tangible_id"),
    ):
        baseline = dict(_source_rows(afe, previous, collection, prefix))
        for entry, row in zip(getattr(data, module), getattr(resolved, module), strict=True):
            prior = baseline.get(entry.pair_key)
            item_id = getattr(entry, identity)
            if prior is None or not item_id or item_id != getattr(prior, identity):
                continue
            row.captured_rate = Decimal(prior.captured_rate)
            row.currency = prior.currency
            row.line = replace(row.line, captured_rate=row.captured_rate, currency=row.currency)
            if module == "tangibles":
                row.uom = prior.uom
                row.line = replace(row.line, uom=row.uom)


def _price_revision(
    db: Session,
    afe: Afe,
    data: Any,
    original_currency: str,
    previous: AfeSowAdjustment | None,
    plan_revision: int | None,
) -> tuple[afe_service.Resolved, afe_service.Lookups, afe_service.Priced, str, dict[str, str]]:
    """Validate and price the revised estimate lines through the AFE pipeline.

    The revision must price to the same standard currency as the saved
    estimate so original and adjusted totals compare like for like.
    """
    requested_standard = (data.standard_currency or "").strip()
    if requested_standard and original_currency and requested_standard != original_currency:
        raise HTTPException(
            status_code=422,
            detail=f"The revision must use the same standard currency as the saved estimate ({original_currency}).",
        )
    standard_currency = original_currency or requested_standard
    well = db.get(Well, afe.well_id)
    scope, coverage = _pricing_scope(db, well, afe.configuration_scope, plan_revision, afe=afe)
    payload = _estimate_payload(data)
    resolved = afe_service._validate_request(db, afe.organization_id, scope, payload)
    _retain_captured_rates(afe, previous, data, resolved)
    lookups = afe_service._load_lookups(
        db,
        afe.organization_id,
        service_ids=[row.service.id for row in resolved.services if row.service],
        drill_bit_ids=[row.drill_bit.id for row in resolved.consumables if row.drill_bit],
        tangible_ids=[row.tangible.id for row in resolved.tangibles if row.tangible],
        hole_section_ids=[row.section_id for row in resolved.consumables] + [row.section_id for row in resolved.services if row.section_id],
        phase_ids=[row.phase_id or "" for row in resolved.consumables] + [row.phase_id or "" for row in resolved.services],
    )
    rates = {rate.currency_code: Decimal(rate.rate) for rate in data.exchange_rates}
    priced = afe_service._price(scope, resolved, lookups, standard_currency, rates)
    if not priced.result.currency.converted:
        raise HTTPException(
            status_code=422,
            detail=f"The revised estimate is not fully convertible. {afe_service._conversion_problem(priced.result.currency)}",
        )
    return resolved, lookups, priced, standard_currency, coverage


def _derive_totals(priced: afe_service.Priced) -> tuple[Decimal, Decimal, Decimal, Decimal]:
    services = _money(priced.result.services_total) or Decimal("0")
    consumables = _money(priced.result.consumables_total) or Decimal("0")
    tangibles = _money(priced.result.tangibles_total) or Decimal("0")
    return services, consumables, tangibles, services + consumables + tangibles


def _revision_base(db: Session, organization_id: str, afe_id: str,
                   data: AfeSowAdjustmentCreate) -> AfeSowAdjustment | None:
    previous = effective_afe_adjustment(db, organization_id, afe_id)
    if data.base_revision is not None and data.base_revision != (previous.revision_number if previous else 0):
        raise HTTPException(409, "The approved SOW changed. Reload the latest approved lines before continuing.")
    return previous


def _open_sow_draft(db: Session, organization_id: str, afe_id: str) -> AfeSowAdjustment | None:
    return db.scalar(select(AfeSowAdjustment).where(
        AfeSowAdjustment.organization_id == organization_id,
        AfeSowAdjustment.afe_id == afe_id,
        AfeSowAdjustment.status == "draft",
    ))


def _plan_number(db, afe):
    plan = effective_well_plan_adjustment(db, afe.organization_id, afe.well_id, afe.configuration_scope)
    return plan.revision_number if plan else 0


def _pricing_context(db, afe, data, previous):
    observed = _plan_number(db, afe)
    if data.observed_plan_revision is not None and data.observed_plan_revision != observed:
        raise HTTPException(409, "The engineering plan changed. Reload the SOW before continuing.")
    requested = data.apply_plan_revision
    if requested is None:
        return observed, (previous.pricing_plan_revision or 0) if previous else 0
    if requested != observed or afe.status != "approval":
        raise HTTPException(409, "Apply only the latest approved plan to an approved AFE.")
    if db.scalar(select(AfeSowAdjustment.id).where(
        AfeSowAdjustment.organization_id == afe.organization_id,
        AfeSowAdjustment.afe_id == afe.id, AfeSowAdjustment.status == "approved",
        AfeSowAdjustment.applied_plan_revision == requested,
    )):
        raise HTTPException(409, "This AFE has already applied the plan revision.")
    return observed, requested


def _lock_sow(db, org, adjustment_id):
    from app.services.drilling_paths import lock_well

    criteria = (AfeSowAdjustment.organization_id == org, AfeSowAdjustment.id == adjustment_id)
    well_id = db.scalar(select(AfeSowAdjustment.well_id).where(*criteria))
    if well_id is None:
        raise HTTPException(404, "SOW adjustment not found in this workspace")
    lock_well(db, _well_or_404(db, well_id, org))
    row = db.scalar(select(AfeSowAdjustment).where(*criteria).with_for_update(of=AfeSowAdjustment)
                    .execution_options(populate_existing=True))
    if not row:
        raise HTTPException(404, "SOW adjustment not found in this workspace")
    return row


def _check_draft_base(db, afe, row):
    current = effective_afe_adjustment(db, row.organization_id, row.afe_id)
    if ((row.base_revision or 0) != (current.revision_number if current else 0)
            or (row.observed_plan_revision or 0) != _plan_number(db, afe)
            or (row.applied_plan_revision and afe.status != "approval")):
        raise HTTPException(409, "Plan or financial baseline changed. Void the outdated draft and review a new SOW.")
    if row.pricing_plan_revision:
        _, live = _pricing_scope(db, db.get(Well, row.well_id), row.configuration_scope,
                                 row.pricing_plan_revision, afe=afe)
        if live != _stored_coverage(db, row):
            raise HTTPException(409, "Funding coverage changed. Void the draft and review the revised allocation.")


def preview_afe_adjustment(
    db: Session,
    organization_id: str,
    afe_id: str,
    data: AfeSowAdjustmentCreate,
) -> AfeSowAdjustmentPreviewOut:
    """Price a revision without saving it — the same derivation the save uses."""

    afe = _afe_or_404(db, afe_id, organization_id)
    if afe.estimate_saved_at is None:
        raise HTTPException(status_code=422, detail=f"Save the estimate for {afe.afe_code} before recording an SOW adjustment")
    services, consumables, tangibles, total, currency = _original_totals(db, organization_id, afe)
    if total is None:
        raise HTTPException(
            status_code=422,
            detail=f"The saved estimate for {afe.afe_code} mixes currencies without a complete conversion. Save it with a standard currency and rates first.",
        )
    previous = _revision_base(db, organization_id, afe_id, data)
    # Only one draft may exist. Match PATCH when it already captured new catalogue items.
    draft = _open_sow_draft(db, organization_id, afe_id)
    if draft:
        _check_draft_base(db, afe, draft)
        pricing_plan = draft.pricing_plan_revision
    else:
        _, pricing_plan = _pricing_context(db, afe, data, previous)
    resolved, _lookups, priced, standard_currency, coverage = _price_revision(
        db, afe, data, currency, draft or previous, pricing_plan)

    adjusted_services, adjusted_consumables, adjusted_tangibles, adjusted_total = _derive_totals(priced)
    return AfeSowAdjustmentPreviewOut(
        funded_section_keys=sorted(coverage),
        standard_currency=standard_currency,
        services=priced.services,
        consumables=priced.consumables,
        tangibles=priced.tangibles,
        summary=priced.summary,
        adjusted_services_total=adjusted_services,
        adjusted_consumables_total=adjusted_consumables,
        adjusted_tangibles_total=adjusted_tangibles,
        adjusted_total=adjusted_total,
    )


def create_afe_adjustment(
    db: Session,
    organization_id: str,
    afe_id: str,
    data: AfeSowAdjustmentCreate,
    user: User,
    request: Request | None,
) -> AfeSowAdjustmentOut:
    afe = _afe_or_404(db, afe_id, organization_id)
    from app.services.drilling_paths import lock_well

    lock_well(db, _well_or_404(db, afe.well_id, organization_id))
    db.refresh(afe)
    if afe.status == "draft":
        raise HTTPException(
            status_code=409,
            detail=f"{afe.afe_code} is still a Draft — edit the estimate directly instead of recording an SOW adjustment",
        )
    _require_open_scope(db, organization_id, afe, "recording an SOW adjustment")
    if afe.estimate_saved_at is None:
        raise HTTPException(status_code=422, detail=f"Save the estimate for {afe.afe_code} before recording an SOW adjustment")
    services, consumables, tangibles, total, currency = _original_totals(db, organization_id, afe)
    if total is None:
        raise HTTPException(
            status_code=422,
            detail=f"The saved estimate for {afe.afe_code} mixes currencies without a complete conversion. Save it with a standard currency and rates first.",
        )
    open_draft = _open_sow_draft(db, organization_id, afe_id)
    if open_draft is not None:
        raise HTTPException(
            status_code=409,
            detail=f"Revision {open_draft.revision_number} for {afe.afe_code} is still a draft. Approve or void it before starting another.",
        )
    previous = _revision_base(db, organization_id, afe_id, data)
    observed, pricing_plan = _pricing_context(db, afe, data, previous)
    resolved, _lookups, priced, standard_currency, coverage = _price_revision(db, afe, data, currency, previous, pricing_plan)
    adjusted_services, adjusted_consumables, adjusted_tangibles, adjusted_total = _derive_totals(priced)
    revision = int(
        db.scalar(
            select(func.coalesce(func.max(AfeSowAdjustment.revision_number), 0)).where(
                AfeSowAdjustment.organization_id == organization_id,
                AfeSowAdjustment.afe_id == afe_id,
            )
        )
        or 0
    ) + 1
    row = AfeSowAdjustment(
        base_revision=previous.revision_number if previous else 0,
        observed_plan_revision=observed,
        pricing_plan_revision=pricing_plan,
        applied_plan_revision=data.apply_plan_revision,
        organization_id=organization_id,
        afe_id=afe.id,
        well_id=afe.well_id,
        rig_id=afe.rig_id,
        configuration_scope=afe.configuration_scope,
        revision_number=revision,
        status="draft",
        reason=data.reason.strip(),
        sow_summary=data.sow_summary.strip(),
        standard_currency=standard_currency,
        original_services_total=services,
        original_consumables_total=consumables,
        original_tangibles_total=tangibles,
        original_total=total,
        adjusted_services_total=adjusted_services,
        adjusted_consumables_total=adjusted_consumables,
        adjusted_tangibles_total=adjusted_tangibles,
        adjusted_total=adjusted_total,
        created_by=_actor_name(user),
        created_by_user_id=user.id,
    )
    db.add(row)
    db.flush()
    for key, assignment_id in coverage.items():
        db.add(AfeSowPlanCoverage(organization_id=organization_id, adjustment_id=row.id,
                                  pair_key=key, assignment_id=assignment_id))
    _before_afe_rows(afe, row, previous)
    before_keys = {
        "services": {item.pair_key for item in row.service_lines},
        "consumables": {item.pair_key for item in row.consumable_lines},
        "tangibles": {item.pair_key for item in row.tangible_lines},
    }
    keys = {
        "services": _assign_pair_keys(data.services, "sv", before_keys["services"], "service"),
        "consumables": _assign_pair_keys(data.consumables, "cs", before_keys["consumables"], "consumable"),
        "tangibles": _assign_pair_keys(data.tangibles, "tg", before_keys["tangibles"], "tangible"),
    }
    _after_afe_rows(row, resolved, keys)
    source_rates = ([r for r in previous.exchange_rates if r.plan_side == "after"]
                    if previous else afe.exchange_rates)
    for index, rate in enumerate(sorted(source_rates, key=lambda item: item.sort_order)):
        row.exchange_rates.append(
            AfeSowExchangeRate(
                organization_id=organization_id,
                plan_side="before",
                currency_code=rate.currency_code,
                rate=Decimal(rate.rate),
                sort_order=index,
            )
        )
    for index, rate in enumerate(data.exchange_rates):
        row.exchange_rates.append(
            AfeSowExchangeRate(
                organization_id=organization_id,
                plan_side="after",
                currency_code=rate.currency_code,
                rate=Decimal(rate.rate),
                sort_order=index,
            )
        )
    well = db.get(Well, afe.well_id)
    _record_audit(
        db, user=user, action="create", entity_type="afe_sow_adjustment", record_id=row.id,
        entity_label=f"{afe.afe_code} Rev {revision}",
        summary=(
            f"Recorded SOW adjustment Rev {revision} (draft) for AFE {afe.afe_code} using plan Rev {pricing_plan}: "
            f"{standard_currency} {adjusted_total:,.3f} vs original {standard_currency} {Decimal(total):,.3f} "
            f"({len(data.services)} service, {len(data.consumables)} consumable, {len(data.tangibles)} tangible revised line(s)). "
            f"Reason: {row.reason}"
        ),
        request=request,
    )
    _commit(db)
    db.refresh(row)
    return _adjustment_out(db, row, afe, well)


def update_afe_adjustment(
    db: Session,
    organization_id: str,
    adjustment_id: str,
    data: AfeSowAdjustmentUpdate,
    user: User,
    request: Request | None,
) -> AfeSowAdjustmentOut:
    row = _lock_sow(db, organization_id, adjustment_id)
    if row.status != "draft":
        raise HTTPException(status_code=409, detail="Only a draft SOW adjustment can be edited. Record a new revision instead.")
    afe = db.get(Afe, row.afe_id)
    well = db.get(Well, row.well_id)
    _check_draft_base(db, afe, row)
    changed: list[str] = []
    provided = data.model_fields_set
    for field in ("reason", "sow_summary"):
        value = getattr(data, field)
        if value is not None and value != getattr(row, field):
            setattr(row, field, value)
            changed.append(field)

    modules = ("services", "consumables", "tangibles")
    modules_provided = [module for module in modules if module in provided]
    if modules_provided and len(modules_provided) < len(modules):
        raise HTTPException(
            status_code=422,
            detail="Send all three estimate modules (services, consumables, tangibles) when updating the revised lines.",
        )

    if modules_provided:
        # Full replacement of the after side: validate the revised modules
        # through the estimate pipeline, then store the resolved lines.
        before_keys = {
            "services": {item.pair_key for item in row.service_lines if item.plan_side == "before"},
            "consumables": {item.pair_key for item in row.consumable_lines if item.plan_side == "before"},
            "tangibles": {item.pair_key for item in row.tangible_lines if item.plan_side == "before"},
        }
        keys = {
            "services": _assign_pair_keys(data.services, "sv", before_keys["services"], "service"),
            "consumables": _assign_pair_keys(data.consumables, "cs", before_keys["consumables"], "consumable"),
            "tangibles": _assign_pair_keys(data.tangibles, "tg", before_keys["tangibles"], "tangible"),
        }
        pricing_data = data if "exchange_rates" in provided else _RevisionView(data, row)
        resolved, _lookups, priced, standard_currency, _ = _price_revision(
            db, afe, pricing_data, row.standard_currency or "", row, row.pricing_plan_revision
        )
        for columns in ("service_lines", "consumable_lines", "tangible_lines"):
            for stale in [item for item in getattr(row, columns) if item.plan_side == "after"]:
                db.delete(stale)
        db.flush()
        _after_afe_rows(row, resolved, keys)
        changed.append("revised estimate lines")

        if "exchange_rates" in provided:
            for stale in [item for item in row.exchange_rates if item.plan_side == "after"]:
                db.delete(stale)
            db.flush()
            for index, rate in enumerate(data.exchange_rates):
                row.exchange_rates.append(
                    AfeSowExchangeRate(
                        organization_id=organization_id,
                        plan_side="after",
                        currency_code=rate.currency_code,
                        rate=Decimal(rate.rate),
                        sort_order=index,
                    )
                )
            changed.append("revised exchange rates")

        # Totals always derive from the full revised line set.
        adjusted_services, adjusted_consumables, adjusted_tangibles, adjusted_total = _derive_totals(priced)
        row.adjusted_services_total = adjusted_services
        row.adjusted_consumables_total = adjusted_consumables
        row.adjusted_tangibles_total = adjusted_tangibles
        row.adjusted_total = adjusted_total
        if standard_currency:
            row.standard_currency = standard_currency
    elif "exchange_rates" in provided:
        # Rates-only edit: the stored after lines are repriced with the new
        # conversion setup and the derived totals follow.
        for stale in [item for item in row.exchange_rates if item.plan_side == "after"]:
            db.delete(stale)
        db.flush()
        for index, rate in enumerate(data.exchange_rates):
            row.exchange_rates.append(
                AfeSowExchangeRate(
                    organization_id=organization_id,
                    plan_side="after",
                    currency_code=rate.currency_code,
                    rate=Decimal(rate.rate),
                    sort_order=index,
                )
            )
        after_services = [item for item in row.service_lines if item.plan_side == "after"]
        after_consumables = [item for item in row.consumable_lines if item.plan_side == "after"]
        after_tangibles = [item for item in row.tangible_lines if item.plan_side == "after"]
        lookups = _sow_line_lookups(db, organization_id, after_services, after_consumables, after_tangibles)
        resolved_rows = _sow_resolved(after_services, after_consumables, after_tangibles, lookups)
        scope, _ = _pricing_scope(db, well, row.configuration_scope, row.pricing_plan_revision, snapshot=row)
        rates = {rate.currency_code: Decimal(rate.rate) for rate in data.exchange_rates}
        priced = afe_service._price(
            scope, resolved_rows, lookups, row.standard_currency or "", rates
        )
        if not priced.result.currency.converted:
            raise HTTPException(
                status_code=422,
                detail=f"The revised estimate is not fully convertible. {afe_service._conversion_problem(priced.result.currency)}",
            )
        adjusted_services, adjusted_consumables, adjusted_tangibles, adjusted_total = _derive_totals(priced)
        row.adjusted_services_total = adjusted_services
        row.adjusted_consumables_total = adjusted_consumables
        row.adjusted_tangibles_total = adjusted_tangibles
        row.adjusted_total = adjusted_total
        changed.append("revised exchange rates")

    if changed:
        _record_audit(
            db, user=user, action="update", entity_type="afe_sow_adjustment", record_id=row.id,
            entity_label=f"{afe.afe_code if afe else row.afe_id} Rev {row.revision_number}",
            summary=f"Updated SOW adjustment Rev {row.revision_number} for AFE {afe.afe_code if afe else ''}: {', '.join(changed)}",
            request=request,
        )
        _commit(db)
        db.refresh(row)
    return _adjustment_out(db, row, afe, well)


class _RevisionView:
    """A revision payload whose conversion rates come from stored after rows.

    Used when a draft edit replaces the estimate modules but leaves the
    exchange-rate setup untouched.
    """

    def __init__(self, data: Any, row: AfeSowAdjustment) -> None:
        self.standard_currency = data.standard_currency or row.standard_currency or ""
        self.exchange_rates = [item for item in row.exchange_rates if item.plan_side == "after"]
        self.services = data.services
        self.consumables = data.consumables
        self.tangibles = data.tangibles


def _set_afe_adjustment_status(
    db: Session,
    organization_id: str,
    adjustment_id: str,
    status: str,
    user: User,
    request: Request | None,
    remarks: str = "",
) -> AfeSowAdjustmentOut:
    row = _lock_sow(db, organization_id, adjustment_id)
    afe = db.get(Afe, row.afe_id)
    well = db.get(Well, row.well_id)
    if status == "approved":
        is_owner = any(role.is_owner for role in user.roles)
        creator_id = row.created_by_user_id
        is_creator = creator_id == user.id if creator_id else row.created_by == _actor_name(user)
        if is_creator and not is_owner:
            raise HTTPException(status_code=403, detail="The person who created this SOW adjustment cannot approve it.")
        if row.status != "draft":
            raise HTTPException(status_code=409, detail="Only a draft SOW adjustment can be approved")
        _check_draft_base(db, afe, row)
        if row.original_total is None:
            raise HTTPException(status_code=422, detail="This adjustment has no converted original total and cannot be approved")
        if afe is not None:
            _require_open_scope(db, organization_id, afe, "approving an SOW adjustment")
        row.status = "approved"
        row.approved_by = _actor_name(user)
        row.approved_at = _now()
        action, summary = "approve", (
            f"Approved SOW adjustment Rev {row.revision_number} for AFE {afe.afe_code if afe else ''} using plan Rev {row.pricing_plan_revision or 0}: "
            f"{row.standard_currency} {Decimal(row.adjusted_total):,.3f}"
            + (f". {remarks.strip()}" if remarks.strip() else "")
        )
    else:
        if row.status == "void":
            raise HTTPException(status_code=409, detail="This SOW adjustment is already void")
        if row.status == "approved" and db.scalar(select(AfeSowAdjustment.id).where(
            AfeSowAdjustment.organization_id == organization_id, AfeSowAdjustment.afe_id == row.afe_id,
            AfeSowAdjustment.status == "approved", AfeSowAdjustment.base_revision == row.revision_number,
        )):
            raise HTTPException(409, "A later approved SOW depends on this revision.")
        row.status = "void"
        action, summary = "void", (
            f"Voided SOW adjustment Rev {row.revision_number} for AFE {afe.afe_code if afe else ''}"
            + (f": {remarks.strip()}" if remarks.strip() else "")
        )
    _record_audit(
        db, user=user, action=action, entity_type="afe_sow_adjustment", record_id=row.id,
        entity_label=f"{afe.afe_code if afe else row.afe_id} Rev {row.revision_number}",
        summary=summary, request=request,
    )
    _commit(db)
    db.refresh(row)
    return _adjustment_out(db, row, afe, well)


def approve_afe_adjustment(
    db: Session, organization_id: str, adjustment_id: str, user: User, request: Request | None, remarks: str = ""
) -> AfeSowAdjustmentOut:
    return _set_afe_adjustment_status(db, organization_id, adjustment_id, "approved", user, request, remarks)


def void_afe_adjustment(
    db: Session, organization_id: str, adjustment_id: str, user: User, request: Request | None, remarks: str = ""
) -> AfeSowAdjustmentOut:
    return _set_afe_adjustment_status(db, organization_id, adjustment_id, "void", user, request, remarks)


def well_adjusted_summary(
    db: Session, organization_id: str, well_id: str, scope: str = "drilling"
) -> WellAdjustedSummary:
    """Effective adjustments for one well: latest approved plan + per-AFE costs."""
    well = _well_or_404(db, well_id, organization_id)
    plan = effective_well_plan_adjustment(db, organization_id, well_id, scope)
    afe_rows = effective_afe_adjustments_for_well(db, organization_id, well_id)
    afes = {
        row.id: row
        for row in db.scalars(
            select(Afe).where(Afe.organization_id == organization_id, Afe.id.in_(list(afe_rows) or [""]))
        ).all()
    }
    return WellAdjustedSummary(
        well_id=well.id,
        configuration_scope=scope,
        planned_days_before=Decimal(plan.planned_days_before) if plan else None,
        planned_days_after=Decimal(plan.planned_days_after) if plan else None,
        has_plan_adjustment=plan is not None,
        plan_revision=plan.revision_number if plan else None,
        afe_adjustments={
            afe_id: _adjustment_out(db, row, afes.get(afe_id), well, include_lines=False)
            for afe_id, row in afe_rows.items()
        },
    )


# ---------------------------------------------------------------------------
# Daily cost amendments (late reopens tracked separately)
# ---------------------------------------------------------------------------


def amendment_threshold_exceeded(cost_date: date, today: date | None = None) -> bool:
    today = today or date.today()
    return (today - cost_date).days > AMENDMENT_THRESHOLD_DAYS


def list_amendments(db: Session, organization_id: str, entry_id: str) -> list[DailyCostAmendmentOut]:
    rows = list(
        db.scalars(
            select(DailyCostAmendment)
            .where(DailyCostAmendment.organization_id == organization_id, DailyCostAmendment.entry_id == entry_id)
            .order_by(DailyCostAmendment.amendment_number)
        ).all()
    )
    return [DailyCostAmendmentOut.model_validate(row) for row in rows]


def record_amendment(
    db: Session,
    *,
    entry: DailyCostEntry,
    user: User,
    reason: str,
) -> DailyCostAmendment | None:
    """Log a late reopen separately. Returns None when the sheet is not late."""
    if not amendment_threshold_exceeded(entry.cost_date):
        return None
    number = int(
        db.scalar(
            select(func.coalesce(func.max(DailyCostAmendment.amendment_number), 0)).where(
                DailyCostAmendment.organization_id == entry.organization_id,
                DailyCostAmendment.entry_id == entry.id,
            )
        )
        or 0
    ) + 1
    row = DailyCostAmendment(
        organization_id=entry.organization_id,
        entry_id=entry.id,
        well_id=entry.well_id,
        afe_id=entry.afe_id,
        amendment_number=number,
        cost_date=entry.cost_date,
        days_after_cost_date=(date.today() - entry.cost_date).days,
        reason=reason.strip(),
        reopened_by=_actor_name(user),
        reopened_at=_now(),
    )
    db.add(row)
    db.flush()
    return row
