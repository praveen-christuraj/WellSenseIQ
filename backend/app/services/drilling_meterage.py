"""Engineering meterage: verified drilled intervals and the §4.7 rollup.

Contract highlights implemented here:

* Every actual advance has its own identity, path, section, from/to MD, raw
  input and unit, datum, work kind, evidence state and correction link.
* **Actual new metres** = the union of verified ``new_hole`` intervals per
  physical path — clipped at the branch origin for a child path, deduplicated
  against repeats on the same path, and counted once per physical occurrence.
  Equal MD ranges on distinct physical branches never collapse together.
* Reaming, pilot enlargement, repeated passes and trips are reported
  separately and earn **zero** new metres.  A trip back to a shallower MD
  never subtracts prior progress; a second pass gains zero.
* Original planned metres come from the frozen first-authorized ranges on the
  wellbore instances; revised planned metres come from the current approved
  plan rows (new-hole kind only).  Variances are signed; remaining and
  out-of-plan are computed per path so excess on one path never cancels
  unfinished work on another.
* The server recomputes metres from raw input with the exact international
  foot (1 ft = 0.3048 m); conflicting derived values are rejected.
"""

from __future__ import annotations

import threading
from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Any

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.units import DEPTH_STORE_QUANT, depth_to_meters, normalize_depth_unit
from app.models import User
from app.models.drilling_path import (
    WORK_KINDS,
    WellDrilledInterval,
    WellDrillingPath,
    WellPathOrigin,
    WellSectionInstance,
)
from app.models.rig_well import Well, WellSection
from app.services.audit import record as record_audit
from app.services.drilling_paths import path_or_404, require_enhanced_writes

_WRITE_LOCK = threading.RLock()


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _actor_name(user: User | None) -> str:
    if user is None:
        return ""
    return getattr(user, "full_name", "") or getattr(user, "email", "") or str(getattr(user, "id", ""))


def _uid() -> str:
    from uuid import uuid4

    return str(uuid4())


def _quant(value: Decimal) -> Decimal:
    return value.quantize(DEPTH_STORE_QUANT)


# --------------------------------------------------------------------------- #
# Interval recording / verification
# --------------------------------------------------------------------------- #


def record_interval(
    db: Session,
    organization_id: str,
    well: Well,
    payload: dict[str, Any],
    *,
    actor: User,
    request: Any = None,
) -> WellDrilledInterval:
    """Record one physical advance (pending verification by default)."""
    path_id = payload.get("path_id")
    if not path_id:
        raise HTTPException(status_code=422, detail="path_id is required")
    path = path_or_404(db, organization_id, well.id, path_id)

    work_kind = str(payload.get("work_kind") or "new_hole")
    if work_kind not in WORK_KINDS:
        raise HTTPException(status_code=422, detail=f"Unknown work_kind '{work_kind}'")

    unit = normalize_depth_unit(payload.get("input_unit") or "m")
    from_input = payload.get("from_md")
    to_input = payload.get("to_md")
    if from_input is None or to_input is None:
        raise HTTPException(status_code=422, detail="from_md and to_md are required")
    try:
        from_md = depth_to_meters(from_input, unit, quant=DEPTH_STORE_QUANT)
        to_md = depth_to_meters(to_input, unit, quant=DEPTH_STORE_QUANT)
    except Exception as error:  # noqa: BLE001
        raise HTTPException(status_code=422, detail=f"Invalid depth: {error}") from error
    assert from_md is not None and to_md is not None
    if from_md < 0 or to_md < 0:
        raise HTTPException(status_code=422, detail="Measured depth must not be negative")
    if to_md < from_md:
        raise HTTPException(status_code=422, detail="to_md must not be less than from_md")

    section_instance_id = payload.get("section_instance_id")
    if section_instance_id:
        section = db.scalar(
            select(WellSectionInstance).where(
                WellSectionInstance.id == section_instance_id,
                WellSectionInstance.organization_id == organization_id,
                WellSectionInstance.well_id == well.id,
            )
        )
        if section is None:
            raise HTTPException(status_code=422, detail="section_instance_id does not belong to this well")
        if section.path_id != path.id:
            raise HTTPException(
                status_code=422,
                detail="The section instance belongs to a different path — never attribute an interval across branches",
            )

    effective_raw = payload.get("effective_from")
    if effective_raw:
        try:
            effective_from = datetime.fromisoformat(str(effective_raw).replace("Z", "+00:00"))
        except ValueError as error:
            raise HTTPException(status_code=422, detail="effective_from must be an ISO date-time") from error
        if effective_from.tzinfo is None:
            effective_from = effective_from.replace(tzinfo=timezone.utc)
    else:
        effective_from = _now()
    if effective_from > _now():
        raise HTTPException(status_code=422, detail="An interval cannot take effect in the future")

    wat_date: date | None = None
    if payload.get("wat_report_date"):
        try:
            wat_date = date.fromisoformat(str(payload["wat_report_date"])[:10])
        except ValueError as error:
            raise HTTPException(status_code=422, detail="wat_report_date must be an ISO date") from error

    interval = WellDrilledInterval(
        id=_uid(),
        organization_id=organization_id,
        well_id=well.id,
        path_id=path.id,
        section_instance_id=section_instance_id,
        from_md_m=from_md,
        to_md_m=to_md,
        from_md_input=depth_to_meters(from_input, unit, quant=DEPTH_STORE_QUANT),
        to_md_input=depth_to_meters(to_input, unit, quant=DEPTH_STORE_QUANT),
        input_unit=unit,
        datum=str(payload.get("datum") or "DR")[:50],
        work_kind=work_kind,
        effective_from=effective_from,
        wat_report_date=wat_date,
        verification_state="pending",
        evidence=str(payload.get("evidence") or "")[:1000],
        source=str(payload.get("source") or "manual")[:50],
        created_by=_actor_name(actor),
    )
    db.add(interval)
    try:
        db.flush()
    except Exception as error:  # noqa: BLE001
        db.rollback()
        raise HTTPException(status_code=409, detail="Concurrent interval save — reload and retry") from error
    record_audit(
        db,
        organization_id=organization_id,
        actor=actor,
        action="create",
        entity_type="well_drilled_interval",
        entity_id=interval.id,
        entity_label=f"{path.path_code} {from_md}–{to_md} m",
        summary=(
            f"Recorded {work_kind} interval on {well.well_code}/{path.path_code}: "
            f"{from_md}–{to_md} m ({unit} input, pending verification)"
        ),
        request=request,
    )
    return interval


def set_interval_verification(
    db: Session,
    organization_id: str,
    well: Well,
    interval_id: str,
    *,
    state: str,
    reason: str,
    actor: User,
    request: Any = None,
) -> WellDrilledInterval:
    if state not in ("verified", "rejected"):
        raise HTTPException(status_code=422, detail="state must be verified or rejected")
    if len((reason or "").strip()) < 3:
        raise HTTPException(status_code=422, detail="A reason is required")
    interval = db.scalar(
        select(WellDrilledInterval).where(
            WellDrilledInterval.id == interval_id,
            WellDrilledInterval.organization_id == organization_id,
            WellDrilledInterval.well_id == well.id,
        )
    )
    if interval is None:
        raise HTTPException(status_code=404, detail="Drilled interval not found")
    interval.verification_state = state
    interval.verified_at = _now()
    interval.verified_by = _actor_name(actor)
    if state == "verified" and not interval.evidence:
        interval.evidence = reason[:1000]
    db.flush()
    record_audit(
        db,
        organization_id=organization_id,
        actor=actor,
        action="update",
        entity_type="well_drilled_interval",
        entity_id=interval.id,
        entity_label=f"{interval.from_md_m}–{interval.to_md_m} m",
        summary=f"Interval {state}: {reason[:200]}",
        request=request,
    )
    return interval


def correct_interval(
    db: Session,
    organization_id: str,
    well: Well,
    interval_id: str,
    payload: dict[str, Any],
    *,
    actor: User,
    request: Any = None,
) -> WellDrilledInterval:
    """A documented correction supersedes the earlier evidence (§4.7).

    The original row is never rewritten: a new interval row carries the
    corrected bounds, links ``supersedes_id`` and triggers an audited
    recomputation on the next rollup read.
    """
    original = db.scalar(
        select(WellDrilledInterval).where(
            WellDrilledInterval.id == interval_id,
            WellDrilledInterval.organization_id == organization_id,
            WellDrilledInterval.well_id == well.id,
        )
    )
    if original is None:
        raise HTTPException(status_code=404, detail="Drilled interval not found")
    if len(str(payload.get("reason") or "").strip()) < 3:
        raise HTTPException(status_code=422, detail="A correction reason is required")
    corrected = record_interval(
        db,
        organization_id,
        well,
        {
            "path_id": original.path_id,
            "section_instance_id": original.section_instance_id,
            # The route serialises the schema with model_dump(mode="json"),
            # so an omitted bound arrives as an explicit None — treat it as
            # "keep the original bound" rather than failing the "required"
            # check inside record_interval.
            "from_md": (
                payload.get("from_md")
                if payload.get("from_md") is not None
                else str(original.from_md_input or original.from_md_m)
            ),
            "to_md": (
                payload.get("to_md")
                if payload.get("to_md") is not None
                else str(original.to_md_input or original.to_md_m)
            ),
            "input_unit": payload.get("input_unit", original.input_unit),
            "work_kind": original.work_kind,
            "effective_from": original.effective_from.isoformat(),
            "wat_report_date": original.wat_report_date.isoformat() if original.wat_report_date else None,
            "evidence": payload.get("evidence") or original.evidence,
            "source": "correction",
        },
        actor=actor,
        request=request,
    )
    corrected.supersedes_id = original.id
    # The superseded row stops counting; its evidence remains readable.
    original.verification_state = "rejected"
    original.verified_at = _now()
    original.verified_by = _actor_name(actor)
    db.flush()
    record_audit(
        db,
        organization_id=organization_id,
        actor=actor,
        action="update",
        entity_type="well_drilled_interval",
        entity_id=corrected.id,
        entity_label=f"{corrected.from_md_m}–{corrected.to_md_m} m",
        summary=f"Corrected interval {original.id}: {str(payload.get('reason'))[:200]}",
        request=request,
    )
    return corrected


# --------------------------------------------------------------------------- #
# Union maths (§4.7 algorithm)
# --------------------------------------------------------------------------- #


def union_length(ranges: list[tuple[Decimal, Decimal]]) -> Decimal:
    """Total length of the union of [from, to) ranges — overlaps count once."""
    if not ranges:
        return Decimal("0")
    ordered = sorted((Decimal(a), Decimal(b)) for a, b in ranges if Decimal(b) > Decimal(a))
    total = Decimal("0")
    current_from, current_to = ordered[0]
    for from_md, to_md in ordered[1:]:
        if from_md <= current_to:
            if to_md > current_to:
                current_to = to_md
        else:
            total += current_to - current_from
            current_from, current_to = from_md, to_md
    total += current_to - current_from
    return total


def subtract_ranges(
    base: list[tuple[Decimal, Decimal]], covered: list[tuple[Decimal, Decimal]]
) -> list[tuple[Decimal, Decimal]]:
    """``base`` ranges with ``covered`` ranges removed (per physical path)."""
    result: list[tuple[Decimal, Decimal]] = []
    for from_md, to_md in sorted((Decimal(a), Decimal(b)) for a, b in base):
        pieces = [(from_md, to_md)]
        for cut_from, cut_from_md in [(Decimal(a), Decimal(b)) for a, b in covered]:
            next_pieces: list[tuple[Decimal, Decimal]] = []
            for piece_from, piece_to in pieces:
                if cut_from_md <= piece_from or cut_from >= piece_to:
                    next_pieces.append((piece_from, piece_to))
                    continue
                if cut_from > piece_from:
                    next_pieces.append((piece_from, cut_from))
                if cut_from_md < piece_to:
                    next_pieces.append((cut_from_md, piece_to))
            pieces = next_pieces
        result.extend(pieces)
    return result


def outside_ranges(
    actual: list[tuple[Decimal, Decimal]], planned: list[tuple[Decimal, Decimal]]
) -> list[tuple[Decimal, Decimal]]:
    """Parts of ``actual`` that lie outside ``planned`` on the same path."""
    return subtract_ranges(actual, planned)


# --------------------------------------------------------------------------- #
# Rollup
# --------------------------------------------------------------------------- #


def _planned_ranges_by_path(db: Session, organization_id: str, well: Well) -> dict[str, list[tuple[Decimal, Decimal, str]]]:
    """Current approved plan rows per path: (from, to, drilling_kind)."""
    rows = db.execute(
        select(
            WellSection.path_id,
            WellSection.from_depth,
            WellSection.to_depth,
            WellSection.scope,
            WellSection.drilling_kind,
        ).where(
            WellSection.organization_id == organization_id,
            WellSection.well_id == well.id,
            WellSection.scope == "drilling",
            WellSection.path_id.is_not(None),
        )
    ).all()
    unit_by_path: dict[str, str] = {}
    for path in db.scalars(
        select(WellDrillingPath).where(
            WellDrillingPath.organization_id == organization_id, WellDrillingPath.well_id == well.id
        )
    ).all():
        unit_by_path[path.id] = well.scope_value("drilling", "depth_unit")
    result: dict[str, list[tuple[Decimal, Decimal, str]]] = {}
    for path_id, from_depth, to_depth, _scope, kind in rows:
        if path_id is None:
            continue
        unit = unit_by_path.get(path_id) or well.depth_unit
        from_m = depth_to_meters(from_depth, unit) or Decimal("0")
        to_m = depth_to_meters(to_depth, unit) or Decimal("0")
        result.setdefault(path_id, []).append((from_m, to_m, kind or "new_hole"))
    return result


def _original_planned_by_path(db: Session, organization_id: str, well: Well) -> dict[str, list[tuple[Decimal, Decimal]]]:
    """Frozen first-authorized new-drilling ranges (captured at instance creation)."""
    rows = db.execute(
        select(
            WellSectionInstance.path_id,
            WellSectionInstance.original_planned_from_m,
            WellSectionInstance.original_planned_to_m,
        ).where(
            WellSectionInstance.organization_id == organization_id,
            WellSectionInstance.well_id == well.id,
            WellSectionInstance.origin == "original",
            WellSectionInstance.original_planned_from_m.is_not(None),
            WellSectionInstance.original_planned_to_m.is_not(None),
        )
    ).all()
    result: dict[str, list[tuple[Decimal, Decimal]]] = {}
    for path_id, from_m, to_m in rows:
        result.setdefault(path_id, []).append((Decimal(from_m), Decimal(to_m)))
    return result


def _kickoff_by_path(db: Session, organization_id: str, well: Well) -> dict[str, Decimal]:
    rows = db.execute(
        select(WellPathOrigin.path_id, WellPathOrigin.kickoff_md_m).where(
            WellPathOrigin.organization_id == organization_id,
            WellPathOrigin.kickoff_md_m.is_not(None),
        )
    ).all()
    path_ids = {
        path.id
        for path in db.scalars(
            select(WellDrillingPath).where(
                WellDrillingPath.organization_id == organization_id, WellDrillingPath.well_id == well.id
            )
        ).all()
    }
    return {path_id: Decimal(value) for path_id, value in rows if path_id in path_ids and value is not None}


def _verified_intervals(
    db: Session, organization_id: str, well: Well
) -> list[WellDrilledInterval]:
    return list(
        db.scalars(
            select(WellDrilledInterval).where(
                WellDrilledInterval.organization_id == organization_id,
                WellDrilledInterval.well_id == well.id,
                # The superseded row is forced to "rejected" when the
                # correction is recorded, so state alone keeps chains from
                # double counting — and a verified replacement
                # (supersedes_id set) must still count.
                WellDrilledInterval.verification_state == "verified",
            ).order_by(WellDrilledInterval.from_md_m, WellDrilledInterval.to_md_m)
        ).all()
    )


def meterage_rollup(
    db: Session,
    organization_id: str,
    well: Well,
    *,
    period_from: date | None = None,
    period_to: date | None = None,
) -> dict[str, Any]:
    """Original / revised / actual new metres, variances, remaining and MDs."""
    paths = list(
        db.scalars(
            select(WellDrillingPath).where(
                WellDrillingPath.organization_id == organization_id, WellDrillingPath.well_id == well.id
            ).order_by(WellDrillingPath.programme_order, WellDrillingPath.path_number)
        ).all()
    )
    planned = _planned_ranges_by_path(db, organization_id, well)
    original = _original_planned_by_path(db, organization_id, well)
    kickoffs = _kickoff_by_path(db, organization_id, well)
    intervals = _verified_intervals(db, organization_id, well)

    per_path: dict[str, dict[str, Any]] = {}
    totals = {
        "original_planned_m": Decimal("0"),
        "revised_planned_m": Decimal("0"),
        "actual_new_m": Decimal("0"),
        "enlargement_m": Decimal("0"),
        "other_work_m": Decimal("0"),
        "remaining_m": Decimal("0"),
        "out_of_plan_m": Decimal("0"),
    }
    pending_count = db.scalar(
        select(func.count()).select_from(WellDrilledInterval).where(
            WellDrilledInterval.organization_id == organization_id,
            WellDrilledInterval.well_id == well.id,
            WellDrilledInterval.verification_state == "pending",
        )
    ) or 0

    for path in paths:
        kickoff = kickoffs.get(path.id)
        # Actual new hole: clip inherited portions at the branch origin.
        new_ranges: list[tuple[Decimal, Decimal]] = []
        enlargement_ranges: list[tuple[Decimal, Decimal]] = []
        other_ranges: list[tuple[Decimal, Decimal]] = []
        period_new: list[tuple[Decimal, Decimal]] = []
        missing_boundary_split = False
        for interval in intervals:
            if interval.path_id != path.id:
                continue
            from_md, to_md = Decimal(interval.from_md_m), Decimal(interval.to_md_m)
            if interval.work_kind == "new_hole":
                if kickoff is not None and from_md < kickoff:
                    from_md = kickoff  # inherited parent interval contributes nothing
                if to_md > from_md:
                    new_ranges.append((from_md, to_md))
                    if period_from is not None or period_to is not None:
                        start = interval.effective_from.date()
                        open_ended = interval.effective_to is None
                        end = (interval.effective_to or interval.effective_from).date()
                        if open_ended and period_from is not None and start < period_from:
                            # The advance started before this window and has no
                            # measured end: flag the missing split and never
                            # assume a time-based distance (section 4.7).
                            missing_boundary_split = True
                        else:
                            overlaps = (
                                (period_from is None or end >= period_from)
                                and (period_to is None or start <= period_to)
                            )
                            if overlaps:
                                period_new.append((from_md, to_md))
            elif interval.work_kind == "enlargement":
                enlargement_ranges.append((from_md, to_md))
            else:
                other_ranges.append((from_md, to_md))

        planned_new = [(a, b) for a, b, kind in planned.get(path.id, []) if kind == "new_hole"]
        planned_all = [(a, b) for a, b, _kind in planned.get(path.id, [])]
        original_new = original.get(path.id, [])

        actual_new_length = union_length(new_ranges)
        planned_length = union_length(planned_new)
        original_length = union_length(original_new)
        remaining_ranges = subtract_ranges(planned_new, new_ranges)
        remaining_length = union_length(remaining_ranges)
        out_ranges = outside_ranges(new_ranges, planned_new)
        out_length = union_length(out_ranges)

        deepest = max((Decimal(i.to_md_m) for i in intervals if i.path_id == path.id), default=None)
        per_path[path.id] = {
            "path_id": path.id,
            "path_code": path.path_code,
            "path_type": path.path_type,
            "origin": path.origin,
            "kickoff_md_m": str(kickoff) if kickoff is not None else None,
            "original_planned_new_m": str(_quant(original_length)),
            "revised_planned_new_m": str(_quant(planned_length)),
            "actual_new_m": str(_quant(actual_new_length)),
            "enlargement_m": str(_quant(union_length(enlargement_ranges))),
            "other_work_m": str(_quant(union_length(other_ranges))),
            "variance_vs_original_m": str(_quant(actual_new_length - original_length)),
            "variance_vs_revised_m": str(_quant(actual_new_length - planned_length)),
            "remaining_m": str(_quant(remaining_length)),
            "out_of_plan_m": str(_quant(out_length)),
            "planned_ranges_m": [[str(_quant(a)), str(_quant(b))] for a, b in sorted(planned_all)],
            "final_md_m": str(_quant(deepest)) if deepest is not None else None,
            "planned_td_m": str(path.planned_td_m) if path.planned_td_m is not None else None,
            "actual_td_m": str(path.actual_td_m) if path.actual_td_m is not None else None,
            "work_in_period_new_m": str(_quant(union_length(period_new))) if (period_from or period_to) else None,
            "missing_boundary_split": missing_boundary_split,
        }
        totals["original_planned_m"] += original_length
        totals["revised_planned_m"] += planned_length
        totals["actual_new_m"] += actual_new_length
        totals["enlargement_m"] += union_length(enlargement_ranges)
        totals["other_work_m"] += union_length(other_ranges)
        totals["remaining_m"] += remaining_length
        totals["out_of_plan_m"] += out_length

    # No paths at all: a conventional well's plan rows still describe its
    # single implied path so reports never regress to zero.
    if not paths and planned:
        fallback_length = union_length(
            [(a, b) for ranges in planned.values() for a, b, kind in ranges if kind == "new_hole"]
        )
        totals["revised_planned_m"] = fallback_length

    actual = totals["actual_new_m"]
    original_total = totals["original_planned_m"]
    revised_total = totals["revised_planned_m"]
    return {
        "well_id": well.id,
        "well_code": well.well_code,
        "unit": "m",
        "conversion": "intl-ft-0.3048",
        "original_planned_new_m": str(_quant(original_total)),
        "first_authorized_target_m": str(_quant(original_total)),
        "revised_planned_new_m": str(_quant(revised_total)),
        "pending_planned_new_m": "0",
        "actual_new_m": str(_quant(actual)),
        "enlargement_m": str(_quant(totals["enlargement_m"])),
        "other_work_m": str(_quant(totals["other_work_m"])),
        "variance_vs_original_m": str(_quant(actual - original_total)),
        "variance_vs_revised_m": str(_quant(actual - revised_total)),
        "remaining_m": str(_quant(totals["remaining_m"])),
        "out_of_plan_m": str(_quant(totals["out_of_plan_m"])),
        "pending_evidence_count": int(pending_count),
        "period_from": period_from.isoformat() if period_from else None,
        "period_to": period_to.isoformat() if period_to else None,
        "paths": list(per_path.values()),
    }
