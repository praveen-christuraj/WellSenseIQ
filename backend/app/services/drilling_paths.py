"""Physical well, drilling path and wellbore register services.

Rules enforced here (Revision 2, sections 2–4):

* One physical well always remains one well.  A path is a durable identity —
  type, number and code never change after use.
* A conventional configuration defaults to MH-01 with no extra user steps; a
  PH-only configuration is valid and never receives a dummy MH placeholder.
* A Main Hole can be added while the Pilot Hole is in progress through the
  plan-adjustment-linked command, preserving PH data, spud and history.
* **A sidetrack can never be planned in advance.**  It exists only after
  actual drilling has begun on the parent and a real field decision has been
  recorded; the server stamps the immutable ``unplanned_field_decision``
  origin itself.  The generic create route refuses ST outright.
* Path state transitions follow the documented ladder with reasons and
  authorized corrections; execution evidence is tracked independently.

The rollout switch (``wellbore_rollout_settings``) defaults to legacy
behaviour: enhanced writes stay off until the workspace opts in.
"""

from __future__ import annotations

import threading
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any, Sequence

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.units import depth_to_meters, normalize_depth_unit
from app.models import User
from app.models.drilling_path import (
    PATH_ORIGINS,
    PATH_STATUSES,
    PATH_TYPES,
    WellDrillingPath,
    WellOccurrenceEvent,
    WellPathOrigin,
    WellSectionInstance,
    WellboreRolloutSetting,
)
from app.models.master_data import CasingCompletionPolicy, HoleSection
from app.models.rig_well import Well, WellSection
from app.services.audit import record as record_audit

_WRITE_LOCK = threading.RLock()

# Transitions that require a reason and an authorized correction for terminal
# states (section 4.3.6).  ``planned`` is only ever set on PH/MH.
_ALLOWED_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "planned": ("active", "cancelled"),
    "field_decision": ("active", "cancelled"),
    "active": ("suspended", "completed", "abandoned"),
    "suspended": ("active", "completed", "abandoned"),
    "completed": (),
    "abandoned": (),
    "cancelled": (),
}

TERMINAL_STATUSES = ("completed", "abandoned", "cancelled")


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _actor_name(user: User | None) -> str:
    if user is None:
        return ""
    return getattr(user, "full_name", "") or getattr(user, "email", "") or str(getattr(user, "id", ""))


def _lock_row_id(db: Session, model: type[Any], *criteria: Any) -> str | None:
    """Single-table row lock PostgreSQL accepts (see daily_cost._lock_row_id)."""
    return db.scalar(select(model.id).where(*criteria).with_for_update())  # type: ignore[attr-defined]


# --------------------------------------------------------------------------- #
# Rollout switch (section 9.1)
# --------------------------------------------------------------------------- #


def rollout_setting(db: Session, organization_id: str) -> WellboreRolloutSetting:
    setting = db.scalar(
        select(WellboreRolloutSetting).where(
            WellboreRolloutSetting.organization_id == organization_id
        )
    )
    if setting is None:
        setting = WellboreRolloutSetting(id=_uid(), organization_id=organization_id)
        db.add(setting)
        db.flush()
    return setting


def require_enhanced_writes(db: Session, organization_id: str) -> WellboreRolloutSetting:
    setting = rollout_setting(db, organization_id)
    if not setting.enhanced_writes:
        raise HTTPException(
            status_code=409,
            detail=(
                "Enhanced wellbore writes are disabled for this workspace. "
                "Review the wellbore register in read-only mode and enable enhanced writes "
                "from Workspace settings when the pilot is approved."
            ),
        )
    return setting


def _uid() -> str:
    from uuid import uuid4

    return str(uuid4())


# --------------------------------------------------------------------------- #
# Well helpers
# --------------------------------------------------------------------------- #


def well_or_404(db: Session, organization_id: str, well_id: str) -> Well:
    well = db.scalar(
        select(Well).where(
            Well.id == well_id, Well.organization_id == organization_id, Well.is_deleted.is_(False)
        )
    )
    if well is None:
        raise HTTPException(status_code=404, detail="Well not found in this workspace")
    return well


def paths_for_well(db: Session, organization_id: str, well_id: str) -> list[WellDrillingPath]:
    return list(
        db.scalars(
            select(WellDrillingPath)
            .where(
                WellDrillingPath.organization_id == organization_id,
                WellDrillingPath.well_id == well_id,
            )
            .order_by(WellDrillingPath.programme_order, WellDrillingPath.path_type, WellDrillingPath.path_number)
        ).all()
    )


def path_or_404(db: Session, organization_id: str, well_id: str, path_id: str) -> WellDrillingPath:
    path = db.scalar(
        select(WellDrillingPath).where(
            WellDrillingPath.id == path_id,
            WellDrillingPath.organization_id == organization_id,
            WellDrillingPath.well_id == well_id,
        )
    )
    if path is None:
        raise HTTPException(status_code=404, detail="Drilling path not found on this well")
    return path


def instances_for_well(db: Session, organization_id: str, well_id: str) -> list[WellSectionInstance]:
    return list(
        db.scalars(
            select(WellSectionInstance)
            .where(
                WellSectionInstance.organization_id == organization_id,
                WellSectionInstance.well_id == well_id,
            )
            .order_by(WellSectionInstance.wb_number)
        ).all()
    )


# --------------------------------------------------------------------------- #
# Numbering (lock the well row, then allocate — section 3)
# --------------------------------------------------------------------------- #


def _next_path_number(db: Session, organization_id: str, well_id: str, path_type: str) -> int:
    _lock_row_id(db, Well, Well.id == well_id, Well.organization_id == organization_id)
    current = db.scalar(
        select(WellDrillingPath.path_number)
        .where(
            WellDrillingPath.organization_id == organization_id,
            WellDrillingPath.well_id == well_id,
            WellDrillingPath.path_type == path_type,
        )
        .order_by(WellDrillingPath.path_number.desc())
        .limit(1)
    )
    return int(current or 0) + 1


def _next_wb_number(db: Session, organization_id: str, well_id: str) -> int:
    _lock_row_id(db, Well, Well.id == well_id, Well.organization_id == organization_id)
    current = db.scalar(
        select(WellSectionInstance.wb_number)
        .where(
            WellSectionInstance.organization_id == organization_id,
            WellSectionInstance.well_id == well_id,
        )
        .order_by(WellSectionInstance.wb_number.desc())
        .limit(1)
    )
    return int(current or 0) + 1


def _flush(db: Session, operation: str) -> None:
    try:
        db.flush()
    except HTTPException:
        raise
    except Exception as error:  # noqa: BLE001 - map unique races to 409
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail=(
                f"Concurrent change while {operation}. Reload the well and retry — "
                "identical retries never duplicate identities."
            ),
        ) from error


# --------------------------------------------------------------------------- #
# Default MH provisioning and section-instance reconciliation
# --------------------------------------------------------------------------- #


def ensure_default_paths(
    db: Session,
    organization_id: str,
    well: Well,
    *,
    path_selection: str | None = None,
    actor: User | None = None,
) -> tuple[list[WellDrillingPath], bool]:
    """Provision the conventional default path set once, on first configuration.

    ``path_selection`` is ``mh`` (conventional default), ``ph`` (pilot only)
    or ``ph_mh`` (both planned together).  A legacy client that sends no
    selection gets exactly the conventional MH-01 — no extra clicks, no
    behavioural change.  A PH-only selection never creates an MH placeholder.

    Returns ``(paths, created)`` — ``created`` is True only when this call
    provisioned the set, which is the only moment a ``path_role`` section hint
    may name a not-yet-existing path.
    """
    existing = paths_for_well(db, organization_id, well.id)
    if existing:
        return existing, False
    selection = (path_selection or "mh").strip().lower()
    if selection not in ("mh", "ph", "ph_mh"):
        raise HTTPException(
            status_code=422,
            detail="path_selection must be one of: mh, ph, ph_mh",
        )
    created: list[WellDrillingPath] = []
    wanted: list[str] = ["PH", "MH"] if selection == "ph_mh" else (["PH"] if selection == "ph" else ["MH"])
    for order, path_type in enumerate(wanted, start=1):
        number = _next_path_number(db, organization_id, well.id, path_type)
        path = WellDrillingPath(
            id=_uid(),
            organization_id=organization_id,
            well_id=well.id,
            path_type=path_type,
            path_number=number,
            path_code=f"{path_type}-{number:02d}",
            programme_order=order,
            origin="original",
            status="planned",
            created_by=_actor_name(actor),
        )
        db.add(path)
        created.append(path)
    _flush(db, "provisioning the well's default drilling path")
    return paths_for_well(db, organization_id, well.id), True


def reconcile_section_instances(
    db: Session,
    organization_id: str,
    well: Well,
    sections: Sequence[WellSection],
    *,
    actor: User | None = None,
) -> None:
    """Attach durable wellbore identities to the editable plan rows.

    Unchanged rows keep their instance through the save cycle (matched by the
    client-supplied ``instance_id``); a new planned occurrence reserves the
    next WB identity.  Instances are never deleted when a draft projection is
    rebuilt — referenced instances are protected from cascading removes.
    """
    if well.scope_is_deleted("drilling"):
        return
    paths = paths_for_well(db, organization_id, well.id)
    if not paths:
        return
    default_path = next((p for p in paths if p.path_type == "MH"), paths[0])
    known = {inst.id: inst for inst in instances_for_well(db, organization_id, well.id)}
    # Only the well's FIRST configuration may mint original occurrences and
    # freeze first-authorized ranges (section 4.7). A later save never extends
    # the frozen original — a late MH or ST contributes zero original metres.
    first_configuration = not known
    # Only occurrences that existed BEFORE this save may be adopted by an
    # identity-less row — an instance minted earlier in this same loop belongs
    # to its own row and must never be stolen (and re-pathed) by a later one.
    pre_existing = set(known)
    referenced = {row.instance_id for row in sections if row.instance_id}
    reused: set[str] = set()
    enhanced = len(paths) > 1 or any(p.origin != "original" for p in paths)
    for row in sections:
        if row.scope != "drilling":
            continue
        instance: WellSectionInstance | None = None
        if row.instance_id:
            instance = known.get(row.instance_id)
        if instance is not None:
            if row.path_id and instance.path_id != row.path_id:
                instance.path_id = row.path_id
            elif row.path_id is None and instance.path_id:
                # A round-tripped row inherits its instance's path so the
                # well_sections.path_id join (daily cost, meterage) stays whole.
                row.path_id = instance.path_id
            continue
        # No client identity: an older full-save may round-trip safely only
        # when exactly one unreferenced occurrence of this master exists
        # (unambiguous conventional record, section 9.4).
        candidates = [
            inst
            for inst in known.values()
            if inst.id in pre_existing
            and inst.hole_section_id == row.hole_section_id
            and inst.id not in referenced
            and inst.id not in reused
            and (row.path_id is None or inst.path_id == row.path_id)
        ]
        if len(candidates) == 1:
            instance = candidates[0]
            reused.add(instance.id)
            if row.path_id:
                instance.path_id = row.path_id
            else:
                row.path_id = instance.path_id
            row.instance_id = instance.id
            continue
        if len(candidates) > 1 or (
            enhanced and not first_configuration and row.path_id is None and row.instance_id is None
        ):
            # Either several unreferenced occurrences could adopt this row, or
            # an enhanced well's identity-less row does not say which path it
            # belongs to — an older full-replacement payload cannot be
            # resolved unambiguously (section 9.4).
            raise HTTPException(
                status_code=422,
                detail=(
                    "This well carries durable wellbore identities. Send each section's "
                    "instance_id (and path_id when it changes path) with the save — an "
                    "older full-replacement payload cannot be resolved unambiguously."
                ),
            )
        if len(paths) > 1 and row.path_id is None and not first_configuration:
            raise HTTPException(
                status_code=422,
                detail=(
                    "A multi-path well never defaults a section to its first path. "
                    "Send path_id for this section."
                ),
            )
        target_path_id = row.path_id or default_path.id
        number = _next_wb_number(db, organization_id, well.id)
        master = db.get(HoleSection, row.hole_section_id)
        # Freeze the first-authorized new-hole range only on the well's first
        # configuration (section 4.7). Everything minted later is an approved
        # revision or a field decision — zero original contribution, forever.
        # Enlargement/shared intervals are not eligible new-drilling length.
        frozen_from = frozen_to = None
        if first_configuration and getattr(row, "drilling_kind", "new_hole") == "new_hole":
            unit = well.scope_value("drilling", "depth_unit")
            frozen_from = depth_to_meters(row.from_depth, unit, quant=None)
            frozen_to = depth_to_meters(row.to_depth, unit, quant=None)
        instance = WellSectionInstance(
            id=_uid(),
            organization_id=organization_id,
            well_id=well.id,
            path_id=target_path_id,
            wb_number=number,
            wb_code=f"WB-{number:03d}",
            hole_section_id=row.hole_section_id,
            origin="original" if first_configuration else "added_by_revision",
            execution_state="planned",
            evidence_state="pending",
            original_planned_from_m=frozen_from,
            original_planned_to_m=frozen_to,
            remarks=f"Planned occurrence of {master.section_code if master else 'section'}",
        )
        db.add(instance)
        _flush(db, "allocating a wellbore identity")
        row.path_id = target_path_id
        row.instance_id = instance.id
        known[instance.id] = instance


# --------------------------------------------------------------------------- #
# Path creation (PH/MH only — ST is refused here, always)
# --------------------------------------------------------------------------- #


def create_path(
    db: Session,
    organization_id: str,
    well: Well,
    *,
    path_type: str,
    actor: User,
    origin: str = "original",
    plan_adjustment_id: str | None = None,
    planned_td: Decimal | None = None,
    planned_td_unit: str = "m",
    remarks: str = "",
    programme_order: int | None = None,
    request: Any = None,
) -> WellDrillingPath:
    """Create a PH or MH path.  A sidetrack is impossible through this route."""
    path_type = (path_type or "").strip().upper()
    if path_type not in ("PH", "MH"):
        raise HTTPException(
            status_code=422,
            detail=(
                "Only PH (Pilot Hole) and MH (Main Hole) paths can be created here. "
                "A sidetrack only originates from a recorded field decision after "
                "drilling has begun — use Initiate Sidetrack on the parent path."
            ),
        )
    require_enhanced_writes(db, organization_id)
    existing = paths_for_well(db, organization_id, well.id)
    if origin not in ("original", "added_by_revision"):
        raise HTTPException(status_code=422, detail="origin must be original or added_by_revision")
    if existing and origin != "added_by_revision":
        raise HTTPException(
            status_code=422,
            detail=(
                "This well already has drilling paths. A new path is an engineering "
                "plan addition and must be recorded as added_by_revision through the "
                "plan adjustment workflow."
            ),
        )
    if not existing and origin != "original":
        raise HTTPException(status_code=422, detail="A well's first path is always the original plan")
    if path_type == "MH" and origin == "added_by_revision" and plan_adjustment_id is None:
        raise HTTPException(
            status_code=422,
            detail=(
                "A Main Hole added after configuration must reference the approved "
                "plan adjustment that authorizes it (plan_adjustment_id)."
            ),
        )
    if path_type == "PH" and any(p.path_type == "PH" for p in existing):
        raise HTTPException(status_code=409, detail="This well already has a Pilot Hole path")
    if path_type == "MH" and any(p.path_type == "MH" for p in existing):
        raise HTTPException(status_code=409, detail="This well already has a Main Hole path")

    number = _next_path_number(db, organization_id, well.id, path_type)
    unit = normalize_depth_unit(planned_td_unit)
    planned_m = depth_to_meters(planned_td, unit, quant=None) if planned_td is not None else None
    path = WellDrillingPath(
        id=_uid(),
        organization_id=organization_id,
        well_id=well.id,
        path_type=path_type,
        path_number=number,
        path_code=f"{path_type}-{number:02d}",
        programme_order=programme_order if programme_order is not None else (len(existing) + 1),
        origin=origin,
        status="planned",
        planned_td_m=planned_m,
        planned_td_input=planned_td,
        planned_td_unit=unit,
        plan_adjustment_id=plan_adjustment_id,
        remarks=remarks[:1000],
        created_by=_actor_name(actor),
    )
    db.add(path)
    _flush(db, "creating the drilling path")
    record_audit(
        db,
        organization_id=organization_id,
        actor=actor,
        action="create",
        entity_type="well_drilling_path",
        entity_id=path.id,
        entity_label=path.path_code,
        summary=(
            f"Created {path_type} path {path.path_code} on well {well.well_code} "
            f"({origin.replace('_', ' ')})"
        ),
        request=request,
    )
    return path


def initiate_sidetrack(
    db: Session,
    organization_id: str,
    well: Well,
    parent_path_id: str,
    payload: dict[str, Any],
    *,
    actor: User,
    request: Any = None,
) -> tuple[WellDrillingPath, WellPathOrigin]:
    """Record an actual field decision and open the sidetrack it authorizes.

    Every gate of section 4.3 / 4.5 lives here: the parent must have physical
    execution, the decision must exist and be current, the kick-off must fall
    inside the parent's verified range, and the origin is stamped
    ``unplanned_field_decision`` on the server — never user-selectable.
    """
    require_enhanced_writes(db, organization_id)
    parent = path_or_404(db, organization_id, well.id, parent_path_id)

    # Execution evidence gate: no physical drilling, no sidetrack.
    from app.models.drilling_path import WellDrilledInterval

    verified = db.scalar(
        select(WellDrilledInterval.id).where(
            WellDrilledInterval.organization_id == organization_id,
            WellDrilledInterval.path_id == parent.id,
            WellDrilledInterval.verification_state == "verified",
            WellDrilledInterval.work_kind == "new_hole",
        ).limit(1)
    )
    started_instance = db.scalar(
        select(WellSectionInstance.id).where(
            WellSectionInstance.organization_id == organization_id,
            WellSectionInstance.path_id == parent.id,
            WellSectionInstance.execution_state.in_(("started", "completed", "abandoned")),
            WellSectionInstance.verified_start_at.is_not(None),
        ).limit(1)
    )
    if verified is None and started_instance is None:
        raise HTTPException(
            status_code=409,
            detail=(
                f"Parent path {parent.path_code} has no verified physical drilling yet. "
                "A sidetrack can only originate from an actual drilling situation."
            ),
        )

    decision_raw = payload.get("decision_at")
    if not decision_raw:
        raise HTTPException(status_code=422, detail="decision_at (the field decision time) is required")
    try:
        decision_at = datetime.fromisoformat(str(decision_raw).replace("Z", "+00:00"))
    except ValueError as error:
        raise HTTPException(status_code=422, detail="decision_at must be an ISO date-time") from error
    if decision_at.tzinfo is None:
        decision_at = decision_at.replace(tzinfo=timezone.utc)
    if decision_at > _now():
        raise HTTPException(
            status_code=422,
            detail="A sidetrack cannot be initiated in the future — record the decision when it happened.",
        )

    reason = str(payload.get("reason") or "").strip()
    if len(reason) < 3:
        raise HTTPException(status_code=422, detail="A reason of at least 3 characters is required")
    evidence = str(payload.get("evidence") or "").strip()
    if not evidence:
        raise HTTPException(
            status_code=422,
            detail="Field evidence (report, incident note or document reference) is required",
        )

    kickoff_input = payload.get("kickoff_md")
    if kickoff_input is None:
        raise HTTPException(status_code=422, detail="kickoff_md (the kick-off measured depth) is required")
    unit = normalize_depth_unit(payload.get("kickoff_unit") or "m")
    kickoff_md = depth_to_meters(kickoff_input, unit, quant=None)
    assert kickoff_md is not None
    if kickoff_md < 0:
        raise HTTPException(status_code=422, detail="kickoff_md must not be negative")

    # Kick-off must fall inside the parent's verified physical range.
    from sqlalchemy import func

    bounds = db.execute(
        select(
            func.min(WellDrilledInterval.from_md_m),
            func.max(WellDrilledInterval.to_md_m),
        ).where(
            WellDrilledInterval.organization_id == organization_id,
            WellDrilledInterval.path_id == parent.id,
            WellDrilledInterval.verification_state == "verified",
            WellDrilledInterval.work_kind == "new_hole",
        )
    ).one()
    if bounds[0] is not None and not (Decimal(bounds[0]) <= kickoff_md <= Decimal(bounds[1])):
        raise HTTPException(
            status_code=422,
            detail=(
                f"kickoff_md {kickoff_md} m is outside the parent's verified drilled range "
                f"({bounds[0]}–{bounds[1]} m)"
            ),
        )

    parent_section_id = payload.get("parent_section_instance_id")
    if parent_section_id:
        section = db.scalar(
            select(WellSectionInstance).where(
                WellSectionInstance.id == parent_section_id,
                WellSectionInstance.organization_id == organization_id,
                WellSectionInstance.path_id == parent.id,
            )
        )
        if section is None:
            raise HTTPException(
                status_code=422,
                detail="The parent section must belong to the parent path in this workspace",
            )

    number = _next_path_number(db, organization_id, well.id, "ST")
    proposed_td = payload.get("proposed_td")
    proposed_unit = normalize_depth_unit(payload.get("proposed_td_unit") or "m")
    planned_m = depth_to_meters(proposed_td, proposed_unit, quant=None) if proposed_td is not None else None

    path = WellDrillingPath(
        id=_uid(),
        organization_id=organization_id,
        well_id=well.id,
        path_type="ST",
        path_number=number,
        path_code=f"ST-{number:02d}",
        programme_order=int(payload.get("programme_order") or (len(paths_for_well(db, organization_id, well.id)) + 1)),
        # Immutable unplanned origin, stamped by the server (section 4.5).
        origin="unplanned_field_decision",
        parent_path_id=parent.id,
        decision_at=decision_at,
        decision_reason=reason[:1000],
        status="field_decision",
        planned_td_m=planned_m,
        planned_td_input=proposed_td if proposed_td is not None else None,
        planned_td_unit=proposed_unit,
        remarks=str(payload.get("remarks") or "")[:1000],
        created_by=_actor_name(actor),
    )
    db.add(path)
    _flush(db, "initiating the sidetrack")

    origin_row = WellPathOrigin(
        id=_uid(),
        organization_id=organization_id,
        path_id=path.id,
        parent_path_id=parent.id,
        parent_section_instance_id=parent_section_id,
        kickoff_md_m=kickoff_md,
        kickoff_tvd_m=depth_to_meters(payload.get("kickoff_tvd"), unit, quant=None),
        depth_reference=str(payload.get("depth_reference") or "MD")[:20],
        incident_depth_m=depth_to_meters(payload.get("incident_depth"), unit, quant=None),
        incident_description=str(payload.get("incident_description") or "")[:1000],
        survey_tie_in_ref=str(payload.get("survey_tie_in_ref") or "")[:200],
        evidence=evidence[:1000],
        reason=reason[:1000],
        approval="pending",
    )
    db.add(origin_row)

    db.add(
        WellOccurrenceEvent(
            id=_uid(),
            organization_id=organization_id,
            well_id=well.id,
            path_id=path.id,
            event_type="decision",
            previous_state="",
            new_state="field_decision",
            effective_at=decision_at,
            recorded_at=_now(),
            reason=reason[:1000],
            actor=_actor_name(actor),
            evidence_ref=evidence[:500],
        )
    )
    _flush(db, "recording the field decision")
    record_audit(
        db,
        organization_id=organization_id,
        actor=actor,
        action="create",
        entity_type="well_drilling_path",
        entity_id=path.id,
        entity_label=path.path_code,
        summary=(
            f"Field decision recorded on well {well.well_code}: initiated {path.path_code} "
            f"from {parent.path_code} at {kickoff_md} m — origin unplanned"
        ),
        request=request,
    )
    return path, origin_row


# --------------------------------------------------------------------------- #
# State transitions (section 4.3.6)
# --------------------------------------------------------------------------- #


def transition_path(
    db: Session,
    organization_id: str,
    well: Well,
    path_id: str,
    *,
    to_status: str,
    reason: str,
    effective_at: datetime | None = None,
    expected_revision: int | None = None,
    actor: User,
    request: Any = None,
) -> WellDrillingPath:
    require_enhanced_writes(db, organization_id)
    path = path_or_404(db, organization_id, well.id, path_id)
    to_status = (to_status or "").strip().lower()
    if to_status not in PATH_STATUSES:
        raise HTTPException(status_code=422, detail=f"Unknown path status '{to_status}'")
    if to_status == "planned":
        raise HTTPException(
            status_code=422,
            detail="A path never returns to Planned; use the plan adjustment workflow for plan changes.",
        )
    if path.path_type != "ST" and to_status == "field_decision":
        raise HTTPException(status_code=422, detail="Only a sidetrack starts from a field decision")
    if to_status not in _ALLOWED_TRANSITIONS.get(path.status, ()):
        raise HTTPException(
            status_code=409,
            detail=(
                f"{path.path_code} is {path.status}; it cannot move to {to_status}. "
                f"Allowed next: {', '.join(_ALLOWED_TRANSITIONS.get(path.status, ())) or 'none (terminal)'}."
            ),
        )
    if expected_revision is not None and expected_revision != path.revision:
        raise HTTPException(
            status_code=409,
            detail=f"{path.path_code} changed since you loaded it (revision {path.revision}). Reload and retry.",
        )
    reason = (reason or "").strip()
    if to_status in TERMINAL_STATUSES or to_status == "suspended":
        if len(reason) < 3:
            raise HTTPException(status_code=422, detail="A reason is required for this transition")
    effective = effective_at or _now()
    if effective.tzinfo is None:
        effective = effective.replace(tzinfo=timezone.utc)
    if effective > _now():
        raise HTTPException(status_code=422, detail="A path transition cannot take effect in the future")

    previous = path.status
    path.status = to_status
    path.revision += 1
    db.add(
        WellOccurrenceEvent(
            id=_uid(),
            organization_id=organization_id,
            well_id=well.id,
            path_id=path.id,
            event_type={
                "active": "start",
                "suspended": "suspend",
                "completed": "complete",
                "abandoned": "abandon",
                "cancelled": "cancel",
            }.get(to_status, "correct"),
            previous_state=previous,
            new_state=to_status,
            effective_at=effective,
            recorded_at=_now(),
            reason=reason[:1000],
            actor=_actor_name(actor),
        )
    )
    _flush(db, "transitioning the path")
    record_audit(
        db,
        organization_id=organization_id,
        actor=actor,
        action="update",
        entity_type="well_drilling_path",
        entity_id=path.id,
        entity_label=path.path_code,
        summary=f"Path {path.path_code}: {previous} → {to_status} ({reason[:120]})",
        request=request,
    )
    return path


# --------------------------------------------------------------------------- #
# Reads
# --------------------------------------------------------------------------- #


def path_out(path: WellDrillingPath, instance_count: int = 0) -> dict[str, Any]:
    return {
        "id": path.id,
        "well_id": path.well_id,
        "path_type": path.path_type,
        "path_number": path.path_number,
        "path_code": path.path_code,
        "programme_order": path.programme_order,
        "origin": path.origin,
        "parent_path_id": path.parent_path_id,
        "decision_at": path.decision_at.isoformat() if path.decision_at else None,
        "decision_reason": path.decision_reason,
        "status": path.status,
        "revision": path.revision,
        "planned_td_m": str(path.planned_td_m) if path.planned_td_m is not None else None,
        "planned_td_input": str(path.planned_td_input) if path.planned_td_input is not None else None,
        "planned_td_unit": path.planned_td_unit,
        "actual_td_m": str(path.actual_td_m) if path.actual_td_m is not None else None,
        "plan_adjustment_id": path.plan_adjustment_id,
        "remarks": path.remarks,
        "section_instance_count": instance_count,
    }


def instance_out(instance: WellSectionInstance) -> dict[str, Any]:
    return {
        "id": instance.id,
        "well_id": instance.well_id,
        "path_id": instance.path_id,
        "wb_number": instance.wb_number,
        "wb_code": instance.wb_code,
        "hole_section_id": instance.hole_section_id,
        "origin": instance.origin,
        "execution_state": instance.execution_state,
        "verified_start_at": instance.verified_start_at.isoformat() if instance.verified_start_at else None,
        "verified_finish_at": instance.verified_finish_at.isoformat() if instance.verified_finish_at else None,
        "actual_md_from_m": str(instance.actual_md_from_m) if instance.actual_md_from_m is not None else None,
        "actual_md_to_m": str(instance.actual_md_to_m) if instance.actual_md_to_m is not None else None,
        "evidence_state": instance.evidence_state,
        # Frozen first-authorized new-hole range (section 4.7); NULL for a
        # late MH/ST occurrence or an unknown historical baseline.
        "original_planned_from_m": str(instance.original_planned_from_m)
        if instance.original_planned_from_m is not None
        else None,
        "original_planned_to_m": str(instance.original_planned_to_m)
        if instance.original_planned_to_m is not None
        else None,
        "revision": instance.revision,
        "remarks": instance.remarks,
    }


def path_tree(db: Session, organization_id: str, well: Well) -> dict[str, Any]:
    paths = paths_for_well(db, organization_id, well.id)
    instances = instances_for_well(db, organization_id, well.id)
    counts: dict[str, int] = {}
    for instance in instances:
        counts[instance.path_id] = counts.get(instance.path_id, 0) + 1
    return {
        "well_id": well.id,
        "well_code": well.well_code,
        "enhanced_writes": rollout_setting(db, organization_id).enhanced_writes,
        "paths": [path_out(path, counts.get(path.id, 0)) for path in paths],
        "sections": [instance_out(instance) for instance in instances],
    }


# --------------------------------------------------------------------------- #
# Purge helpers (well deletion must never be blocked by the new registers)
# --------------------------------------------------------------------------- #


def purge_well_path_data(db: Session, organization_id: str, well_id: str) -> dict[str, int]:
    """Remove every path-register row owned by one well being purged."""
    removed = {"path": 0, "instance": 0, "event": 0, "origin": 0, "interval": 0, "assignment": 0, "policy": 0}
    path_ids = list(
        db.scalars(
            select(WellDrillingPath.id).where(
                WellDrillingPath.organization_id == organization_id,
                WellDrillingPath.well_id == well_id,
            )
        ).all()
    )
    if not path_ids and not db.scalar(
        select(WellSectionInstance.id).where(
            WellSectionInstance.organization_id == organization_id,
            WellSectionInstance.well_id == well_id
        ).limit(1)
    ):
        return removed
    from app.models.drilling_path import (
        AfePathAssignment,
        WellDrilledInterval,
        WellPathPolicyHistory,
    )

    instance_ids = list(
        db.scalars(
            select(WellSectionInstance.id).where(
                WellSectionInstance.organization_id == organization_id,
                WellSectionInstance.well_id == well_id,
            )
        ).all()
    )

    # Children first so RESTRICT foreign keys never block the well purge.
    # A correction chain links rows to their superseded originals through a
    # RESTRICT self-reference: drop the links first so one bulk delete can take
    # the whole chain (the history dies with the well anyway).
    db.query(WellDrilledInterval).filter(
        WellDrilledInterval.organization_id == organization_id,
        WellDrilledInterval.well_id == well_id,
    ).update({"supersedes_id": None}, synchronize_session=False)
    removed["interval"] = db.query(WellDrilledInterval).filter(
        WellDrilledInterval.organization_id == organization_id,
        WellDrilledInterval.well_id == well_id,
    ).delete(synchronize_session=False)
    if path_ids:
        removed["event"] = db.query(WellOccurrenceEvent).filter(
            WellOccurrenceEvent.organization_id == organization_id,
            WellOccurrenceEvent.path_id.in_(path_ids),
        ).delete(synchronize_session=False)
        # Events may also target instances directly.
        if instance_ids:
            removed["event"] += db.query(WellOccurrenceEvent).filter(
                WellOccurrenceEvent.section_instance_id.in_(instance_ids),
            ).delete(synchronize_session=False)
            removed["origin"] = db.query(WellPathOrigin).filter(
                WellPathOrigin.parent_section_instance_id.in_(instance_ids),
            ).delete(synchronize_session=False)
            removed["assignment"] += db.query(AfePathAssignment).filter(
                AfePathAssignment.section_instance_id.in_(instance_ids),
            ).delete(synchronize_session=False)
        removed["origin"] += db.query(WellPathOrigin).filter(
            WellPathOrigin.path_id.in_(path_ids),
        ).delete(synchronize_session=False)
        removed["assignment"] += db.query(AfePathAssignment).filter(
            AfePathAssignment.path_id.in_(path_ids),
        ).delete(synchronize_session=False)
        removed["policy"] = db.query(WellPathPolicyHistory).filter(
            WellPathPolicyHistory.path_id.in_(path_ids),
        ).delete(synchronize_session=False)
        # Worksheets and rig assignments referencing this well's paths keep
        # their rows but drop the path link (entries are purged first by the
        # caller's snapshot cleanup order).
        from app.models.drilling_path import DailyCostPathWorksheet, WellRigAssignment

        db.query(DailyCostPathWorksheet).filter(
            DailyCostPathWorksheet.path_id.in_(path_ids),
        ).update({"path_id": None}, synchronize_session=False)
        db.query(WellRigAssignment).filter(
            WellRigAssignment.path_id.in_(path_ids),
        ).update({"path_id": None}, synchronize_session=False)
        # Permanent instances reference their path (RESTRICT), so every
        # instance goes before the paths that own them...
        removed["instance"] = db.query(WellSectionInstance).filter(
            WellSectionInstance.organization_id == organization_id,
            WellSectionInstance.well_id == well_id,
        ).delete(synchronize_session=False)
        # ...and a sidetrack points back at its parent path (RESTRICT), so
        # parent links are dropped before the paths themselves go. The whole
        # register dies with the well, so no link is worth preserving here.
        db.query(WellDrillingPath).filter(
            WellDrillingPath.id.in_(path_ids),
        ).update({"parent_path_id": None}, synchronize_session=False)
        removed["path"] = db.query(WellDrillingPath).filter(
            WellDrillingPath.id.in_(path_ids),
        ).delete(synchronize_session=False)
    else:
        removed["instance"] = db.query(WellSectionInstance).filter(
            WellSectionInstance.organization_id == organization_id,
            WellSectionInstance.well_id == well_id,
        ).delete(synchronize_session=False)
    db.flush()
    return removed
