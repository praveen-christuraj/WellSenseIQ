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
from bisect import bisect_left, bisect_right
from collections.abc import Iterator
from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Any

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.time import as_utc as _as_utc, wat_day_bounds_utc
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
from app.models.sow_adjustment import WellPlanAdjustment
from app.services.audit import record as record_audit
from app.services.drilling_paths import _original_plan_events, path_or_404, require_enhanced_writes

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


def _raw_decimal(value: Any) -> Decimal | None:
    """The entered value exactly as the caller supplied it (never converted)."""
    if value is None or str(value).strip() == "":
        return None
    return Decimal(str(value))


def _endpoint_unit(interval: WellDrilledInterval, endpoint: str) -> str:
    """The unit one endpoint of a stored interval was entered in (F06)."""
    stored = getattr(interval, f"{endpoint}_input_unit", None)
    return normalize_depth_unit(stored or interval.input_unit or "m")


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
    # Interval certification is an enhanced write (rollout switch, section 9.1).
    require_enhanced_writes(db, organization_id)

    path_id = payload.get("path_id")
    if not path_id:
        raise HTTPException(status_code=422, detail="path_id is required")
    path = path_or_404(db, organization_id, well.id, path_id)
    if path.status not in ("active", "suspended"):
        raise HTTPException(
            status_code=409,
            detail=f"{path.path_code} is {path.status}; record new physical advances only while a path is active or suspended.",
            headers={"X-Error-Code": "PATH_STATE_CONFLICT"},
        )
    from app.services import well_lifecycle
    blocker = well_lifecycle.planning_blocker(well, "drilling", "recording a drilling advance")
    if blocker:
        raise HTTPException(status_code=409, detail=blocker, headers={"X-Error-Code": "INVALID_SCOPE"})

    work_kind = str(payload.get("work_kind") or "new_hole")
    if work_kind not in WORK_KINDS:
        raise HTTPException(status_code=422, detail=f"Unknown work_kind '{work_kind}'")

    unit = normalize_depth_unit(payload.get("input_unit") or "m")
    # Mixed-unit entries carry one unit per endpoint; an omitted endpoint unit
    # inherits the row's declared unit (F06).
    from_unit = normalize_depth_unit(payload.get("from_unit") or unit)
    to_unit = normalize_depth_unit(payload.get("to_unit") or unit)
    from_input = payload.get("from_md")
    to_input = payload.get("to_md")
    if from_input is None or to_input is None:
        raise HTTPException(status_code=422, detail="from_md and to_md are required")
    try:
        from_md = depth_to_meters(from_input, from_unit, quant=DEPTH_STORE_QUANT)
        to_md = depth_to_meters(to_input, to_unit, quant=DEPTH_STORE_QUANT)
    except Exception as error:  # noqa: BLE001
        raise HTTPException(status_code=422, detail=f"Invalid depth: {error}") from error
    assert from_md is not None and to_md is not None
    if from_md < 0 or to_md < 0:
        raise HTTPException(status_code=422, detail="Measured depth must not be negative")
    if to_md < from_md or (work_kind == "new_hole" and to_md == from_md):
        raise HTTPException(status_code=422, detail="A new-hole advance must have positive length; to_md cannot be less than from_md")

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

    def parse_instant(field: str) -> datetime | None:
        raw = payload.get(field)
        if raw is None:
            return None
        try:
            return _as_utc(datetime.fromisoformat(str(raw).replace("Z", "+00:00")))
        except ValueError as error:
            raise HTTPException(status_code=422, detail=f"{field} must be an ISO date-time") from error

    now = _now()
    effective_from = parse_instant("effective_from") or now
    effective_to = parse_instant("effective_to")
    if effective_from > now or (effective_to is not None and effective_to > now):
        raise HTTPException(status_code=422, detail="An interval cannot take effect in the future")
    if effective_to is not None and effective_to < effective_from:
        raise HTTPException(status_code=422, detail="effective_to must not be earlier than effective_from")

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
        # Raw input is preserved exactly as entered, in its own unit. The
        # canonical metres above are derived once and never re-derived from a
        # field tagged with the wrong unit (F06).
        from_md_input=_raw_decimal(from_input),
        to_md_input=_raw_decimal(to_input),
        input_unit=unit,
        from_input_unit=from_unit,
        to_input_unit=to_unit,
        datum=str(payload.get("datum") or "DR").strip().upper()[:50],
        work_kind=work_kind,
        effective_from=effective_from,
        effective_to=effective_to,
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
    """Approve or reject evidence; an approval supersedes its predecessor once.

    * Approving a replacement locks the predecessor, checks it is still the
      effective version and marks it superseded in the same transaction, so
      two competing approvals cannot both take effect (F07).
    * Rejecting a replacement closes only the proposal — the approved original
      keeps counting.
    """
    # Interval certification is an enhanced write (rollout switch, section 9.1).
    require_enhanced_writes(db, organization_id)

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
    if interval.verification_state != "pending":
        raise HTTPException(
            status_code=409,
            detail=(
                f"This evidence is already {interval.verification_state}; "
                "decisions are made once and are never replayed."
            ),
        )

    predecessor: WellDrilledInterval | None = None
    if interval.supersedes_id:
        # Lock the predecessor first so concurrent competing approvals
        # serialize on the same row, then re-read its state inside the lock.
        _lock_interval(db, interval.supersedes_id)
        predecessor = db.get(WellDrilledInterval, interval.supersedes_id)
        if predecessor is not None and state == "verified":
            if predecessor.verification_state != "verified" or predecessor.superseded_at is not None:
                raise HTTPException(
                    status_code=409,
                    detail=(
                        "This correction can no longer take effect: the evidence it replaces "
                        "is not the current effective version. Reload and re-propose against "
                        "the version in force."
                    ),
                )

    interval.verification_state = state
    interval.verified_at = _now()
    interval.verified_by = _actor_name(actor)
    if state == "verified":
        if not interval.evidence:
            interval.evidence = reason[:1000]
        if predecessor is not None:
            # The predecessor keeps its own state and evidence; it simply stops
            # being the effective version from this instant (as-of reads still
            # return it for any earlier instant).
            predecessor.superseded_at = interval.verified_at
    db.flush()
    record_audit(
        db,
        organization_id=organization_id,
        actor=actor,
        action="update",
        entity_type="well_drilled_interval",
        entity_id=interval.id,
        entity_label=f"{interval.from_md_m}–{interval.to_md_m} m",
        summary=(
            f"Interval {state}: {reason[:200]}"
            + (f" (supersedes {predecessor.id})" if predecessor is not None and state == "verified" else "")
        ),
        request=request,
    )
    return interval


def _lock_interval(db: Session, interval_id: str) -> None:
    """Take a row lock where the dialect supports it (PostgreSQL)."""
    with_row_lock = getattr(db, "execute", None)
    if with_row_lock is None:
        return
    try:
        db.execute(
            select(WellDrilledInterval.id)
            .where(WellDrilledInterval.id == interval_id)
            .with_for_update()
        ).scalar()
    except Exception:  # noqa: BLE001 - SQLite ignores FOR UPDATE silently; never fail the save
        pass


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
    """Propose a documented correction to the current effective evidence (F07).

    The approved predecessor is **never** touched on submission.  A correction
    is a proposal: it carries the corrected bounds, links ``supersedes_id`` and
    stays ``pending`` until a verifier approves it.  While it is pending,
    rejected or withdrawn the approved original keeps counting, so certified
    metres never disappear because somebody suggested a change.

    Only an approved replacement supersedes the predecessor, exactly once, in
    ``set_interval_verification``.
    """
    # Interval certification is an enhanced write (rollout switch, section 9.1).
    require_enhanced_writes(db, organization_id)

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
    if original.verification_state != "verified" or original.superseded_at is not None:
        raise HTTPException(
            status_code=409,
            detail=(
                "A correction must target the current effective (approved) evidence. "
                "This interval is not the effective version — correct the version that is "
                "in force, or wait for the open proposal to be decided."
            ),
        )
    open_proposal = db.scalar(
        select(WellDrilledInterval.id).where(
            WellDrilledInterval.organization_id == organization_id,
            WellDrilledInterval.well_id == well.id,
            WellDrilledInterval.supersedes_id == original.id,
            WellDrilledInterval.verification_state == "pending",
        ).limit(1)
    )
    if open_proposal is not None:
        raise HTTPException(
            status_code=409,
            detail=(
                "A correction to this interval is already awaiting a decision. "
                "Withdraw it or have it approved before proposing another one."
            ),
        )

    # Resolve each bound from raw input. An untouched endpoint keeps its own
    # raw value *and its own unit* — converting it again through a different
    # unit is the double-conversion defect (F06).
    from_input = payload.get("from_md")
    to_input = payload.get("to_md")
    from_unit = normalize_depth_unit(
        payload.get("from_unit")
        or payload.get("input_unit")
        or _endpoint_unit(original, "from")
    )
    to_unit = normalize_depth_unit(
        payload.get("to_unit")
        or payload.get("input_unit")
        or _endpoint_unit(original, "to")
    )
    if from_input is None:
        from_input = original.from_md_input
        if from_input is None:  # pre-provenance row: the canonical value *is* the input
            from_input, from_unit = original.from_md_m, "m"
        else:
            from_unit = _endpoint_unit(original, "from")
    if to_input is None:
        to_input = original.to_md_input
        if to_input is None:
            to_input, to_unit = original.to_md_m, "m"
        else:
            to_unit = _endpoint_unit(original, "to")

    corrected = record_interval(
        db,
        organization_id,
        well,
        {
            "path_id": original.path_id,
            "section_instance_id": original.section_instance_id,
            "from_md": from_input,
            "to_md": to_input,
            "input_unit": from_unit,
            "from_unit": from_unit,
            "to_unit": to_unit,
            "work_kind": original.work_kind,
            "datum": original.datum,
            "effective_from": original.effective_from,
            "effective_to": original.effective_to,
            "wat_report_date": original.wat_report_date.isoformat() if original.wat_report_date else None,
            "evidence": payload.get("evidence") or original.evidence,
            "source": "correction",
        },
        actor=actor,
        request=request,
    )
    corrected.supersedes_id = original.id
    db.flush()
    record_audit(
        db,
        organization_id=organization_id,
        actor=actor,
        action="update",
        entity_type="well_drilled_interval",
        entity_id=corrected.id,
        entity_label=f"{corrected.from_md_m}–{corrected.to_md_m} m",
        summary=(
            f"Proposed correction to interval {original.id} "
            f"({original.from_md_m}–{original.to_md_m} m -> "
            f"{corrected.from_md_m}–{corrected.to_md_m} m): "
            f"{str(payload.get('reason'))[:160]} — the approved original stays effective until approval"
        ),
        request=request,
    )
    return corrected


def withdraw_interval(
    db: Session,
    organization_id: str,
    well: Well,
    interval_id: str,
    *,
    reason: str,
    actor: User,
    request: Any = None,
) -> WellDrilledInterval:
    """Withdraw an open proposal. The predecessor keeps counting (F07)."""
    # Interval certification is an enhanced write (rollout switch, section 9.1).
    require_enhanced_writes(db, organization_id)

    interval = db.scalar(
        select(WellDrilledInterval).where(
            WellDrilledInterval.id == interval_id,
            WellDrilledInterval.organization_id == organization_id,
            WellDrilledInterval.well_id == well.id,
        )
    )
    if interval is None:
        raise HTTPException(status_code=404, detail="Drilled interval not found")
    if interval.verification_state != "pending":
        raise HTTPException(
            status_code=409,
            detail="Only a pending proposal can be withdrawn; decided evidence keeps its record",
        )
    if len((reason or "").strip()) < 3:
        raise HTTPException(status_code=422, detail="A withdrawal reason is required")
    interval.verification_state = "withdrawn"
    interval.withdrawn_at = _now()
    interval.verified_at = _now()
    interval.verified_by = _actor_name(actor)
    db.flush()
    record_audit(
        db,
        organization_id=organization_id,
        actor=actor,
        action="update",
        entity_type="well_drilled_interval",
        entity_id=interval.id,
        entity_label=f"{interval.from_md_m}–{interval.to_md_m} m",
        summary=f"Proposal withdrawn: {reason[:200]}",
        request=request,
    )
    return interval


# --------------------------------------------------------------------------- #
# Union maths (§4.7 algorithm)
# --------------------------------------------------------------------------- #


def _positive_ranges(ranges: list[tuple[Decimal, Decimal]]) -> list[tuple[Decimal, Decimal]]:
    """Keep only genuine positive-length ranges, ordered.

    A trip, a survey or a repeated station is a zero-length event: it must
    never crash the rollup and must never earn metreage (F08).
    """
    cleaned: list[tuple[Decimal, Decimal]] = []
    for raw_from, raw_to in ranges:
        from_md = Decimal(raw_from)
        to_md = Decimal(raw_to)
        if to_md > from_md:
            cleaned.append((from_md, to_md))
    return sorted(cleaned)


def union_length(ranges: list[tuple[Decimal, Decimal]]) -> Decimal:
    """Total length of the union of [from, to) ranges — overlaps count once.

    Empty input, an all-degenerate input (a day of trips only) and nested or
    adjoining ranges all resolve without indexing an empty list.
    """
    ordered = _positive_ranges(ranges)
    if not ordered:
        return Decimal("0")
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
    pieces: list[tuple[Decimal, Decimal]] = _positive_ranges(base)
    for cut_from, cut_to in _positive_ranges(covered):
        remaining: list[tuple[Decimal, Decimal]] = []
        for piece_from, piece_to in pieces:
            if cut_to <= piece_from or cut_from >= piece_to:
                remaining.append((piece_from, piece_to))
                continue
            if cut_from > piece_from:
                remaining.append((piece_from, cut_from))
            if cut_to < piece_to:
                remaining.append((cut_to, piece_to))
        pieces = remaining
        if not pieces:
            break
    return pieces


def outside_ranges(
    actual: list[tuple[Decimal, Decimal]], planned: list[tuple[Decimal, Decimal]]
) -> list[tuple[Decimal, Decimal]]:
    """Parts of ``actual`` that lie outside ``planned`` on the same path."""
    return subtract_ranges(actual, planned)


# --------------------------------------------------------------------------- #
# Rollup
# --------------------------------------------------------------------------- #


def _planned_ranges_by_path(db: Session, organization_id: str, well: Well) -> dict[str, list[tuple[Decimal, Decimal, str]]]:
    """Configuration-side ranges per path, before any signed recovery overlay."""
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
        from_m = depth_to_meters(from_depth, unit, quant=None) or Decimal("0")
        to_m = depth_to_meters(to_depth, unit, quant=None) or Decimal("0")
        result.setdefault(path_id, []).append((from_m, to_m, kind or "new_hole"))
    return result


def _original_planned_by_path(db: Session, organization_id: str, well: Well) -> dict[str, list[tuple[Decimal, Decimal]]]:
    """Frozen new-drilling ranges from first authorization (or legacy snapshots)."""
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


def _recovery_ranges_by_revision(
    db: Session, organization_id: str, well: Well, cutoff: datetime | None,
) -> list[dict[str, list[tuple[Decimal, Decimal, str]]]]:
    from app.services.sow_adjustment import published_recovery_plans

    publications = published_recovery_plans(db, organization_id, well.id, cutoff=cutoff)
    if not publications:
        return []
    identities = set(db.execute(select(
        WellSectionInstance.id, WellSectionInstance.path_id, WellSectionInstance.hole_section_id,
    ).join(WellDrillingPath, WellDrillingPath.id == WellSectionInstance.path_id).where(
        WellSectionInstance.organization_id == organization_id,
        WellSectionInstance.well_id == well.id,
        WellDrillingPath.organization_id == organization_id,
        WellDrillingPath.well_id == well.id,
    )))
    snapshots = []
    for revision, unit, _anchor in publications:
        ranges: dict[str, list[tuple[Decimal, Decimal, str]]] = {}
        for row in revision.sections:
            if (row.plan_side != "after" or row.organization_id != organization_id
                    or row.work_kind not in ("new_hole", "enlargement", "other")
                    or (row.section_instance_id, row.path_id, row.hole_section_id) not in identities):
                continue
            start = depth_to_meters(row.from_depth, unit, quant=None)
            end = depth_to_meters(row.to_depth, unit, quant=None)
            assert start is not None and end is not None
            ranges.setdefault(row.path_id, []).append((start, end, row.work_kind))
        snapshots.append(ranges)
    return snapshots


def _first_authorized_by_path(
    db: Session,
    organization_id: str,
    well: Well,
    paths: list[WellDrillingPath],
    original: dict[str, list[tuple[Decimal, Decimal]]],
    authorized_originals: set[str],
    cutoff: datetime | None,
    recovery: list[dict[str, list[tuple[Decimal, Decimal, str]]]],
) -> dict[str, Decimal | None]:
    """First authorized target per path, derived from real version history (F13).

    * An original path keeps its frozen first-authorization ranges; when those
      are missing the authority is genuinely unknown — never zero, never the
      current plan.
    * A late MH or ST has zero original contribution. Its first target comes
      from the additive MH approval or the first published ST grid. Only a
      legacy MH linked to its own approval can fall back to its stored TD.
    """
    unit = well.scope_value("drilling", "depth_unit")
    adjustment_filter = [
        WellPlanAdjustment.organization_id == organization_id,
        WellPlanAdjustment.well_id == well.id,
        WellPlanAdjustment.configuration_scope == "drilling",
        WellPlanAdjustment.status == "approved",
        WellPlanAdjustment.approved_at.is_not(None),
        WellPlanAdjustment.adds_path_type == "MH",
    ]
    if cutoff is not None:
        adjustment_filter.append(WellPlanAdjustment.approved_at <= cutoff)
    adjustments = db.scalars(select(WellPlanAdjustment).where(*adjustment_filter)
                              .order_by(WellPlanAdjustment.revision_number)).all()
    result: dict[str, Decimal | None] = {}
    for path in paths:
        if path.origin == "original":
            result[path.id] = (union_length(original.get(path.id, []))
                               if path.id in original or path.id in authorized_originals else None)
            continue
        if path.path_type == "ST":
            # A proposed TD or pre-publication signed grid is not proof that
            # an occurrence was authorized. Use the first published grid only.
            first = next((snapshot[path.id] for snapshot in recovery if path.id in snapshot), None)
            result[path.id] = None if first is None else union_length([
                (start, end) for start, end, kind in first if kind == "new_hole"
            ])
            continue
        # Late MH: its original additive approval, not a successor grid.
        authority: Decimal | None = None
        for adjustment in adjustments:
            if adjustment.id != path.plan_adjustment_id:
                continue
            ranges: list[tuple[Decimal, Decimal]] = []
            linked = False
            revision_unit = path.planned_td_unit if adjustment.id == path.plan_adjustment_id and path.planned_td_m is not None else unit
            for row in adjustment.sections:
                if row.plan_side != "after" or row.organization_id != organization_id:
                    continue
                row_path = row.path_id
                if row_path is None and row.section_instance_id:
                    row_path = db.scalar(
                        select(WellSectionInstance.path_id).where(
                            WellSectionInstance.id == row.section_instance_id,
                            WellSectionInstance.organization_id == organization_id,
                            WellSectionInstance.well_id == well.id,
                        )
                    )
                if row_path != path.id:
                    continue
                linked = True
                if row.work_kind != "new_hole":
                    continue
                from_m = depth_to_meters(row.from_depth, revision_unit, quant=None)
                to_m = depth_to_meters(row.to_depth, revision_unit, quant=None)
                if from_m is not None and to_m is not None and to_m > from_m:
                    ranges.append((from_m, to_m))
            if linked:
                authority = union_length(ranges)
                break
        # A field-decision proposed ST depth is not engineering authority.
        # Use a late MH's documented approved target only as a legacy fallback.
        if authority is None and any(a.id == path.plan_adjustment_id for a in adjustments):
            authority = path.planned_td_m
        result[path.id] = authority
    return result


def _kickoff_by_path(db: Session, organization_id: str, well: Well) -> dict[str, Decimal]:
    rows = db.execute(
        select(WellPathOrigin.path_id, WellPathOrigin.kickoff_md_m)
        .join(WellDrillingPath, WellDrillingPath.id == WellPathOrigin.path_id)
        .where(
            WellPathOrigin.organization_id == organization_id,
            WellPathOrigin.kickoff_md_m.is_not(None),
            WellDrillingPath.organization_id == organization_id,
            WellDrillingPath.well_id == well.id,
        )
    )
    return {path_id: Decimal(value) for path_id, value in rows}


def _verified_intervals(
    db: Session, organization_id: str, well: Well, *, as_of: datetime | None = None
) -> list[WellDrilledInterval]:
    """Effective approved evidence as of an instant (F07 / F12).

    A row counts when a verifier approved it and nothing has replaced it —
    or, for an as-of read, when it had not yet been replaced at that instant
    **and** it was already part of the known evidence then: verification must
    have happened at or before the cut-off (an approval recorded after the
    instant cannot justify a decision taken before it existed), and the
    physical advance must already have been effective at the instant.
    Rejected, withdrawn and pending proposals never count. Undated legacy
    evidence falls back to its recording instant for the knowledge check.
    """
    rows = list(
        db.scalars(
            select(WellDrilledInterval).where(
                WellDrilledInterval.organization_id == organization_id,
                WellDrilledInterval.well_id == well.id,
                WellDrilledInterval.verification_state == "verified",
                WellDrilledInterval.withdrawn_at.is_(None),
            )
        ).all()
    )
    if as_of is None:
        return [row for row in rows if row.superseded_at is None]
    instant = _as_utc(as_of)

    def _knowledge_at(row: WellDrilledInterval) -> datetime | None:
        return _as_utc(row.verified_at) or _as_utc(row.created_at)

    # Reconstruction keys off two windows together: the supersession instant
    # (what was certified) and the verification/knowledge instant (when it
    # became knowable). An interval approved before the instant and not yet
    # replaced by it was part of the certified figure — but one approved
    # *after* the instant never was (F12: no later progress may justify an
    # earlier decision).
    effective: list[WellDrilledInterval] = []
    for row in rows:
        if row.superseded_at is not None and _as_utc(row.superseded_at) <= instant:
            continue
        known_at = _knowledge_at(row)
        if known_at is not None and known_at > instant:
            continue
        if _as_utc(row.effective_from) is not None and _as_utc(row.effective_from) > instant:
            continue  # physical progress not yet effective at the cut-off
        effective.append(row)
    return effective


def credited_new_hole(
    intervals: list[WellDrilledInterval], kickoff: Decimal | None,
) -> Iterator[tuple[WellDrilledInterval, list[tuple[Decimal, Decimal]]]]:
    """Yield (source, novel MD ranges) in physical order for one path.

    The plan and branch tie-ins use the driller's MD datum (DR). Other datums
    cannot be combined or clipped without a reviewed datum transformation.
    The union is kept ordered and compact, including ranges before a requested
    period. Late evidence and approved corrections therefore recredit history.
    """
    covered: list[tuple[Decimal, Decimal]] = []
    for row in sorted(intervals, key=lambda i: (_as_utc(i.effective_from), i.id)):
        if row.work_kind != "new_hole" or (row.datum or "").strip().upper() != "DR":
            continue
        start, end = Decimal(row.from_md_m), Decimal(row.to_md_m)
        if kickoff is not None:
            start = max(start, kickoff)
        if end <= start:
            continue
        lo = bisect_left(covered, start, key=lambda span: span[1])
        hi = bisect_right(covered, end, lo=lo, key=lambda span: span[0])
        novel = subtract_ranges([(start, end)], covered[lo:hi])
        if not novel:
            continue
        if lo < hi:
            start = min(start, covered[lo][0])
            end = max(end, covered[hi - 1][1])
        covered[lo:hi] = [(start, end)]
        yield row, novel


def activity_window(row: WellDrilledInterval) -> tuple[datetime, datetime]:
    # A valid advance without a duration records a single measured event. It
    # does not imply ongoing drilling in every following reporting period.
    start = _as_utc(row.effective_from)
    assert start is not None
    return start, _as_utc(row.effective_to) or start


def activity_overlaps(
    start: datetime, end: datetime, lower: datetime | None, upper: datetime | None,
) -> bool:
    return (upper is None or start < upper) and (
        lower is None or end > lower or start == end == lower
    )


def _pending_proposed_by_path(
    db: Session, organization_id: str, well: Well
) -> dict[str, Any]:
    """Approved-but-pending plan proposal (F13).

    A draft plan adjustment is a *proposal*: it is reported next to the
    approved figure as a separate signed delta and never replaces it.  Its
    ``after`` rows are the proposed grid, so the proposal's new-hole length is
    the union of those ranges, attributed to the configured path of the same
    hole-section master (per physical occurrence).
    """
    from app.models.rig_well import WellSection
    from app.models.sow_adjustment import WellPlanAdjustment, WellPlanAdjustmentSection

    unit = well.scope_value("drilling", "depth_unit")
    drafts = list(
        db.scalars(
            select(WellPlanAdjustment).where(
                WellPlanAdjustment.organization_id == organization_id,
                WellPlanAdjustment.well_id == well.id,
                WellPlanAdjustment.configuration_scope == "drilling",
                WellPlanAdjustment.status == "draft",
            )
        ).all()
    )
    if not drafts:
        return {
            "pending_new_m": Decimal("0"),
            "pending_by_path": {},
            "pending_delta_m": Decimal("0"),
            "proposal_count": 0,
        }
    paths_by_section: dict[str, set[str]] = {}
    for row in db.execute(
        select(WellSection.hole_section_id, WellSection.path_id).where(
            WellSection.organization_id == organization_id,
            WellSection.well_id == well.id,
            WellSection.scope == "drilling",
        )
    ).all():
        if row.path_id:
            paths_by_section.setdefault(row.hole_section_id, set()).add(row.path_id)
    proposal_ranges: dict[str, list[tuple[Decimal, Decimal]]] = {}
    proposal_count = 0
    for draft in drafts:
        rows = list(
            db.scalars(
                select(WellPlanAdjustmentSection).where(
                    WellPlanAdjustmentSection.adjustment_id == draft.id,
                    WellPlanAdjustmentSection.organization_id == organization_id,
                    WellPlanAdjustmentSection.plan_side == "after",
                )
            ).all()
        )
        if not rows:
            continue
        proposal_count += 1
        for row in rows:
            if row.work_kind != "new_hole":
                continue
            start = depth_to_meters(row.from_depth, unit, quant=None)
            end = depth_to_meters(row.to_depth, unit, quant=None)
            if start is None or end is None or end <= start:
                continue
            if row.path_id:
                path_id = row.path_id
            elif draft.adds_path_type == "MH" and row.pair_key.startswith("new-mh-s"):
                path_id = ""  # New path has no active ID while awaiting approval.
            else:
                candidates = paths_by_section.get(row.hole_section_id, set())
                path_id = next(iter(candidates)) if len(candidates) == 1 else ""
            proposal_ranges.setdefault(path_id, []).append((start, end))
    proposed_by_path = {key: union_length(ranges) for key, ranges in proposal_ranges.items()}
    pending_total = sum(proposed_by_path.values(), Decimal("0"))
    return {
        "pending_new_m": pending_total,
        "pending_by_path": proposed_by_path,
        "proposal_count": proposal_count,
    }


def meterage_rollup(
    db: Session,
    organization_id: str,
    well: Well,
    *,
    period_from: date | None = None,
    period_to: date | None = None,
    as_of: datetime | None = None,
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
    cutoff = _as_utc(as_of)
    authorized_originals: set[str] = set()
    for path_id, events in _original_plan_events(db, well).items():
        authorized_at = _as_utc(events.get("verify"))
        if authorized_at is not None and (cutoff is None or authorized_at <= cutoff):
            authorized_originals.add(path_id)
        else:
            original.pop(path_id, None)
            planned.pop(path_id, None)
        if well.config_status == "draft" and path_id in authorized_originals:
            # A reopened draft cannot masquerade as an approved target.
            planned[path_id] = [(a, b, "new_hole") for a, b in original.get(path_id, [])]
    recovery = _recovery_ranges_by_revision(db, organization_id, well, cutoff)
    if recovery:
        # The signed after-grid replaces the previous geometry, rather than
        # extending it. An omitted or shortened range therefore stops counting.
        planned = recovery[-1]
    else:
        for path in paths:
            if path.path_type == "ST":
                # A live identity projection must not leak into readings before
                # its engineering approval (or stand in for missing authority).
                planned.pop(path.id, None)
    kickoffs = _kickoff_by_path(db, organization_id, well)
    intervals = _verified_intervals(db, organization_id, well, as_of=as_of)
    pending = _pending_proposed_by_path(db, organization_id, well)
    first_authorized = _first_authorized_by_path(
        db, organization_id, well, paths, original, authorized_originals, cutoff, recovery,
    )
    if cutoff is not None:
        for path in paths:
            not_created = path.origin != "original" and _as_utc(path.created_at) > cutoff
            not_authorized = path.origin == "added_by_revision" and first_authorized.get(path.id) is None
            if not_created or not_authorized:
                planned.pop(path.id, None)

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

    lower, upper = wat_day_bounds_utc(period_from, period_to)
    intervals_by_path: dict[str, list[WellDrilledInterval]] = {}
    for interval in intervals:
        intervals_by_path.setdefault(interval.path_id, []).append(interval)
    for path in paths:
        kickoff = kickoffs.get(path.id)
        path_intervals = intervals_by_path.get(path.id, [])
        new_ranges: list[tuple[Decimal, Decimal]] = []
        enlargement_ranges: list[tuple[Decimal, Decimal]] = []
        other_ranges: list[tuple[Decimal, Decimal]] = []
        period_new: list[tuple[Decimal, Decimal]] = []
        missing_boundary_split = False
        unresolved_kickoff = path.path_type == "ST" and kickoff is None
        for interval, novel in credited_new_hole([] if unresolved_kickoff else path_intervals, kickoff):
            start, end = activity_window(interval)
            if cutoff is not None and end > cutoff:
                missing_boundary_split = True
                continue
            new_ranges.extend(novel)
            if (lower is not None or upper is not None) and activity_overlaps(start, end, lower, upper):
                if (lower is not None and start < lower) or (upper is not None and end > upper):
                    missing_boundary_split = True
                else:
                    period_new.extend(novel)
        unresolved_datum_intervals = 0
        for interval in path_intervals:
            if (interval.datum or "").strip().upper() != "DR":
                unresolved_datum_intervals += 1
                continue
            if cutoff is not None and activity_window(interval)[1] > cutoff:
                continue
            span = (Decimal(interval.from_md_m), Decimal(interval.to_md_m))
            if interval.work_kind == "enlargement":
                enlargement_ranges.append(span)
            elif interval.work_kind != "new_hole":
                other_ranges.append(span)

        planned_new = [(a, b) for a, b, kind in planned.get(path.id, []) if kind == "new_hole"]
        planned_all = [(a, b) for a, b, _kind in planned.get(path.id, [])]
        # An incident's proposed TD remains on the path record, not in the
        # approved meterage reading. Published TD follows the signed grid.
        if recovery or path.path_type == "ST":
            planned_td = _quant(max(b for _, b in planned_all)) if planned_all else None
        else:
            planned_td = path.planned_td_m
        original_new = original.get(path.id, [])

        actual_new_length = union_length(new_ranges)
        planned_length = union_length(planned_new)
        original_length = union_length(original_new)
        remaining_ranges = subtract_ranges(planned_new, new_ranges)
        remaining_length = union_length(remaining_ranges)
        out_ranges = outside_ranges(new_ranges, planned_new)
        out_length = union_length(out_ranges)

        deepest = max((Decimal(i.to_md_m) for i in path_intervals
                       if (i.datum or "").strip().upper() == "DR"
                       and (cutoff is None or activity_window(i)[1] <= cutoff)), default=None)
        per_path[path.id] = {
            "path_id": path.id,
            "path_code": path.path_code,
            "path_type": path.path_type,
            "origin": path.origin,
            "kickoff_md_m": str(kickoff) if kickoff is not None else None,
            # First approved target of THIS path: the frozen original for an
            # original path, the earliest approving revision for a late MH/ST,
            # and null when no authority can be proven (F13).
            "first_authorized_target_m": (
                str(_quant(first_authorized[path.id]))
                if first_authorized.get(path.id) is not None
                else None
            ),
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
            "planned_td_m": str(planned_td) if planned_td is not None else None,
            "actual_td_m": str(path.actual_td_m) if path.actual_td_m is not None else None,
            "work_in_period_new_m": str(_quant(union_length(period_new))) if (period_from or period_to) else None,
            "pending_proposed_new_m": str(
                _quant(pending["pending_by_path"].get(path.id, Decimal("0")))
            ),
            "missing_boundary_split": missing_boundary_split,
            "unresolved_datum_intervals": unresolved_datum_intervals,
            "unresolved_kickoff": unresolved_kickoff,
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
        # Sum of each path's own first authorized target — not a copy of the
        # original total (a late MH/ST has its own approval and zero original
        # contribution). Unknown authorities are reported per path; the
        # well-level figure only adds what is proven.
        "first_authorized_target_m": (
            str(_quant(sum(value for value in first_authorized.values() if value is not None)))
            if any(value is not None for value in first_authorized.values())
            else None
        ),
        "first_authorized_unknown_paths": sum(
            1 for value in first_authorized.values() if value is None
        ),
        "revised_planned_new_m": str(_quant(revised_total)),
        "pending_planned_new_m": str(_quant(pending["pending_new_m"])),
        "pending_delta_m": str(_quant(pending["pending_new_m"] - revised_total if pending["proposal_count"] else Decimal("0"))),
        "pending_proposal_count": int(pending["proposal_count"]),
        "as_of": as_of.isoformat() if as_of else None,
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
