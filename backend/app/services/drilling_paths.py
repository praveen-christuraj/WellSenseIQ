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
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.units import depth_to_meters, normalize_depth_unit
from app.models import User
from app.models.drilling_path import (
    PATH_ORIGINS,
    PATH_STATUSES,
    PATH_TYPES,
    WellDrilledInterval,
    WellDrillingPath,
    WellOccurrenceEvent,
    WellPathOrigin,
    WellRigAssignment,
    WellPathPolicyHistory,
    WellSectionInstance,
    WellboreRolloutSetting,
)
from app.models.master_data import CasingCompletionPolicy, HoleSection
from app.models.rig_well import Rig, Well, WellSection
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


def rollout_setting(db: Session, organization_id: str) -> WellboreRolloutSetting | None:
    """Read the saved workspace flags without creating or mutating a row.

    A missing row is the safe disabled default. First use is persisted only by
    the owner's explicit PUT, so concurrent readers cannot race on insertion.
    """
    return db.scalar(
        select(WellboreRolloutSetting).where(
            WellboreRolloutSetting.organization_id == organization_id
        )
    )


def create_rollout_setting(db: Session, organization_id: str) -> WellboreRolloutSetting:
    setting = WellboreRolloutSetting(id=_uid(), organization_id=organization_id)
    db.add(setting)
    db.flush()
    return setting


def require_enhanced_writes(db: Session, organization_id: str) -> WellboreRolloutSetting | None:
    setting = rollout_setting(db, organization_id)
    if not setting or not setting.enhanced_writes:
        raise HTTPException(
            status_code=409,
            detail=(
                "Enhanced wellbore writes are disabled for this workspace. A workspace owner can enable management under Rig & Well Management → Wellbore Settings."
            ),
            headers={"X-Error-Code": "WELLBORE_WRITES_DISABLED"},
        )
    return setting


def require_enhanced_reporting(db: Session, organization_id: str) -> WellboreRolloutSetting | None:
    """Gate the read-only wellbore register preview (section 9.1).

    The enhanced report surface is separately controllable from enhanced
    writes: until the workspace opts in, the new register's read endpoints
    answer 409 with the same review-and-enable message.
    """
    setting = rollout_setting(db, organization_id)
    if not setting or not setting.enhanced_reporting:
        raise HTTPException(
            status_code=409,
            detail="Wellbore reporting is off for this workspace. A workspace owner can enable it under Rig & Well Management → Wellbore Settings.",
            headers={"X-Error-Code": "WELLBORE_REPORTING_DISABLED"},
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


def validate_supplied_identities(
    db: Session,
    organization_id: str,
    well: Well,
    rows: Sequence[Any],
) -> None:
    """Pre-flight validation of every client-supplied wellbore identity (F03).

    Runs before the save deletes or inserts anything, so a duplicate, an unknown
    reference or a silent path move fails atomically with a row error instead of
    surfacing as a foreign-key conflict after partial work.
    """
    by_id: dict[str, list[Any]] = {}
    for row in rows:
        instance_id = getattr(row, "instance_id", None)
        if instance_id:
            by_id.setdefault(instance_id, []).append(row)
    duplicates = sorted(instance_id for instance_id, group in by_id.items() if len(group) > 1)
    if duplicates:
        raise HTTPException(
            status_code=422,
            detail=(
                "Section row error: the same wellbore identity "
                f"({', '.join(duplicates)}) is supplied for more than one row. "
                "Each occurrence appears once per configuration."
            ),
        )
    if not by_id:
        return
    known = {inst.id: inst for inst in instances_for_well(db, organization_id, well.id)}
    foreign = sorted(instance_id for instance_id in by_id if instance_id not in known)
    if foreign:
        raise HTTPException(
            status_code=422,
            detail=(
                "Section row error: unknown section identity "
                f"({', '.join(foreign)}) for this well. A supplied instance_id must be an "
                "existing occurrence of this well; reload before saving."
            ),
        )
    for instance_id, group in by_id.items():
        instance = known[instance_id]
        requested_path = getattr(group[0], "path_id", None)
        if requested_path and instance.path_id and instance.path_id != requested_path:
            raise HTTPException(
                status_code=422,
                detail=(
                    f"Section row error: {instance.wb_code} already belongs to another drilling "
                    "path. A wellbore occurrence cannot change path during a configuration save — "
                    "remove the row from this path or record the change as a reviewed revision."
                ),
            )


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
    supplied = [row.instance_id for row in sections if row.instance_id]
    referenced = set(supplied)
    # A supplied identity may appear once per save. Reusing it twice — the
    # reported "same occurrence id accepted on PH and MH" defect — is refused
    # before anything is written, so the save is atomic (F03).
    duplicates = sorted({instance_id for instance_id in referenced if supplied.count(instance_id) > 1})
    if duplicates:
        raise HTTPException(
            status_code=422,
            detail=(
                "Section row error: the same wellbore identity "
                f"({', '.join(duplicates)}) is supplied for more than one row. "
                "Each occurrence appears once per configuration."
            ),
        )
    foreign = sorted(instance_id for instance_id in referenced if instance_id not in known)
    if foreign:
        raise HTTPException(
            status_code=422,
            detail=(
                "Section row error: unknown section identity "
                f"({', '.join(foreign)}) for this well. A supplied instance_id must be an "
                "existing occurrence of this well; reload before saving."
            ),
        )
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
                # An occurrence belongs to the path that owns its history.
                # Moving it silently would reparent drilled metres, frozen
                # baselines and costs, so the save fails with a row error
                # instead (F03). A genuine move is a documented revision with
                # its own command — never an incidental configuration save.
                raise HTTPException(
                    status_code=422,
                    detail=(
                        f"Section row error: {instance.wb_code} already belongs to another "
                        "drilling path. A wellbore occurrence cannot change path during a "
                        "configuration save — remove the row from this path or record the "
                        "change as a reviewed revision."
                    ),
                )
            if row.path_id is None and instance.path_id:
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


def _resolve_mh_authority(
    db: Session,
    organization_id: str,
    well: Well,
    plan_adjustment_id: str | None,
) -> Any:
    """Resolve the approved revision that authorizes a late Main Hole (F09).

    Refuses a missing, blank, unknown, cross-workspace, cross-well, pending,
    rejected/void or superseded reference, and a revision that does not
    explicitly add a Main Hole. Financial authority stays separate: this
    never touches AFE coverage or allowance.
    """
    from app.models.sow_adjustment import WellPlanAdjustment

    reference = str(plan_adjustment_id or "").strip()
    if not reference:
        raise HTTPException(
            status_code=422,
            detail=(
                "A Main Hole added after configuration must reference the approved "
                "plan adjustment that authorizes it (plan_adjustment_id)."
            ),
        )
    adjustment = db.scalar(
        select(WellPlanAdjustment).where(WellPlanAdjustment.id == reference)
    )
    if adjustment is None:
        raise HTTPException(
            status_code=422,
            detail=f"The referenced plan adjustment '{reference}' does not exist.",
        )
    if adjustment.organization_id != organization_id:
        raise HTTPException(status_code=404, detail="The referenced plan adjustment is not in this workspace")
    if adjustment.well_id != well.id:
        raise HTTPException(
            status_code=422,
            detail="The referenced plan adjustment belongs to a different well.",
        )
    if adjustment.configuration_scope != "drilling":
        raise HTTPException(
            status_code=422,
            detail="The referenced plan adjustment is not a drilling revision.",
        )
    if adjustment.status != "approved":
        raise HTTPException(
            status_code=409,
            detail=(
                f"Plan adjustment Rev {adjustment.revision_number} is {adjustment.status}, "
                "not approved. A Main Hole can only be activated by an approved revision."
            ),
            headers={"X-Error-Code": "PLAN_NOT_APPROVED"},
        )
    if (adjustment.adds_path_type or "").upper() != "MH":
        raise HTTPException(
            status_code=422,
            detail=(
                f"Plan adjustment Rev {adjustment.revision_number} does not add a Main Hole. "
                "Record the revision with adds_path_type = MH so the authority is unambiguous."
            ),
        )
    later = db.scalar(
        select(func.max(WellPlanAdjustment.revision_number)).where(
            WellPlanAdjustment.organization_id == organization_id,
            WellPlanAdjustment.well_id == well.id,
            WellPlanAdjustment.configuration_scope == "drilling",
            WellPlanAdjustment.status == "approved",
            WellPlanAdjustment.revision_number > adjustment.revision_number,
        )
    )
    if later is not None:
        raise HTTPException(
            status_code=409,
            detail=(
                f"Plan adjustment Rev {adjustment.revision_number} has been superseded by "
                f"approved Rev {later}; apply the current revision instead."
            ),
            headers={"X-Error-Code": "PLAN_SUPERSEDED"},
        )
    return adjustment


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
    # Lock before checking eligibility, not only while allocating the number.
    # The second caller then observes the first caller's committed path.
    _lock_row_id(db, Well, Well.id == well.id, Well.organization_id == organization_id)
    existing = paths_for_well(db, organization_id, well.id)
    if origin not in ("original", "added_by_revision"):
        raise HTTPException(status_code=422, detail="origin must be original or added_by_revision")
    if origin == "added_by_revision" and path_type != "MH":
        raise HTTPException(
            status_code=422,
            detail="Plan Adjustments may add only a Main Hole. A Pilot Hole is selected only during first configuration.",
            headers={"X-Error-Code": "PATH_REVISION_REQUIRED"},
        )
    if path_type == "PH" and any(p.path_type == "PH" for p in existing):
        raise HTTPException(status_code=409, detail="This well already has a Pilot Hole path. Open the existing path instead of creating another.", headers={"X-Error-Code": "PATH_ALREADY_EXISTS"})
    existing_mh = next((path for path in existing if path.path_type == "MH"), None)
    if path_type == "MH" and existing_mh is not None:
        # Retry-safe activation: the same approved revision returns its prior
        # identity; an unrelated request cannot create or replace another MH.
        reference = str(plan_adjustment_id or "").strip()
        if origin == "added_by_revision" and reference and existing_mh.plan_adjustment_id == reference:
            return existing_mh
        raise HTTPException(status_code=409, detail="This well already has a Main Hole path. Open the existing path or use Plan Adjustments for a later addition.", headers={"X-Error-Code": "PATH_ALREADY_EXISTS"})
    if existing and origin != "added_by_revision":
        raise HTTPException(
            status_code=422,
            detail="This well already has drilling paths. A new path is an engineering plan addition and must be recorded through Plan Adjustments.",
            headers={"X-Error-Code": "PATH_REVISION_REQUIRED"},
        )
    if not existing and origin != "original":
        raise HTTPException(status_code=422, detail="A well's first path is always the original plan", headers={"X-Error-Code": "PATH_REVISION_REQUIRED"})
    if path_type == "MH" and origin == "added_by_revision":
        # A non-empty reference is not authority (F09): the revision itself is
        # resolved, checked and only then does it activate the Main Hole.
        _resolve_mh_authority(db, organization_id, well, plan_adjustment_id)

    # A standalone original path is only valid on a configured, open drilling
    # scope. First configuration (including PH, MH, or PH+MH) belongs to the
    # atomic Well Configuration workflow.
    from app.services import well_lifecycle
    blocker = well_lifecycle.planning_blocker(well, "drilling", "adding a drilling path")
    if blocker:
        raise HTTPException(status_code=409, detail=blocker, headers={"X-Error-Code": "INVALID_SCOPE"})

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
    try:
        db.flush()
    except IntegrityError as error:
        constraint = getattr(getattr(getattr(error, "orig", None), "diag", None), "constraint_name", None)
        db.rollback()
        if constraint in {"uq_well_drilling_paths_type_number", "uq_well_drilling_paths_code"}:
            collision = db.scalar(
                select(WellDrillingPath).where(
                    WellDrillingPath.organization_id == organization_id,
                    WellDrillingPath.well_id == well.id,
                    WellDrillingPath.path_type == path_type,
                    WellDrillingPath.path_number == number,
                )
            )
            same_identity = collision is not None and (
                origin == "original" or collision.plan_adjustment_id == plan_adjustment_id
            )
            if same_identity:
                raise HTTPException(
                    status_code=409,
                    detail=f"This well already has the {path_type} identity {collision.path_code}. Open the existing path instead of creating another.",
                    headers={"X-Error-Code": "PATH_ALREADY_EXISTS"},
                ) from error
            raise HTTPException(
                status_code=409,
                detail=f"A path changed concurrently while saving {path_type}. Refresh the well and review its current paths.",
                headers={"X-Error-Code": "PATH_CONCURRENT_CHANGE"},
            ) from error
        raise
    except Exception:
        db.rollback()
        raise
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
    if parent.status not in ("active", "suspended"):
        raise HTTPException(status_code=409, detail="A sidetrack can only be opened from an active or suspended parent path.", headers={"X-Error-Code": "PATH_STATE_CONFLICT"})
    from app.services import well_lifecycle
    blocker = well_lifecycle.planning_blocker(well, "drilling", "initiating a sidetrack")
    if blocker:
        raise HTTPException(status_code=409, detail=blocker, headers={"X-Error-Code": "INVALID_SCOPE"})

    # Execution evidence gate: no physical drilling, no sidetrack.
    from app.models.drilling_path import WellDrilledInterval

    verified = db.scalar(
        select(WellDrilledInterval.id).where(
            WellDrilledInterval.organization_id == organization_id,
            WellDrilledInterval.path_id == parent.id,
            WellDrilledInterval.verification_state == "verified",
            WellDrilledInterval.superseded_at.is_(None),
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
    depth_reference = str(payload.get("depth_reference") or "MD")[:20].upper()
    if depth_reference != "MD":
        # A kick-off is a measured-depth event; a TVD value cannot be checked
        # against MD interval coverage without a trajectory (datum guard).
        raise HTTPException(
            status_code=422,
            detail="kickoff_md must be referenced to MD (measured depth); TVD cannot place a kick-off",
        )
    kickoff_md = depth_to_meters(kickoff_input, unit, quant=None)
    assert kickoff_md is not None
    if kickoff_md < 0:
        raise HTTPException(status_code=422, detail="kickoff_md must not be negative")

    # Kick-off must be *covered* by verified new-hole drilling as it stood at
    # the decision instant (F12). Min/max bounds are not enough: a gap between
    # two verified advances is not drillable, evidence verified later than the
    # decision cannot justify a decision taken before it existed, and an
    # advance still open at the decision instant (straddling the cut-off) only
    # counts once a measured boundary at or before the decision exists.
    from app.services import drilling_meterage  # local import: shared ledger, no cycle at import time

    effective = drilling_meterage._verified_intervals(  # noqa: SLF001 - shared ledger
        db, organization_id, well, as_of=decision_at
    )
    covered: list[tuple[Decimal, Decimal]] = []
    straddling: list[tuple[Decimal, Decimal]] = []
    for interval in effective:
        if interval.path_id != parent.id or interval.work_kind != "new_hole":
            continue
        span = (Decimal(interval.from_md_m), Decimal(interval.to_md_m))
        effective_to = drilling_meterage._as_utc(interval.effective_to)  # noqa: SLF001
        if effective_to is not None and effective_to > drilling_meterage._as_utc(decision_at):  # noqa: SLF001
            straddling.append(span)
            continue  # measured boundary of this advance lies after the cut-off
        covered.append(span)
    if covered:
        inside = any(from_md <= kickoff_md <= to_md for from_md, to_md in covered)
        if not inside:
            boundaries = ", ".join(f"{a}–{b} m" for a, b in sorted(covered))
            raise HTTPException(
                status_code=422,
                detail=(
                    f"kickoff_md {kickoff_md} m is not inside the parent's verified drilling "
                    f"as of the decision time ({decision_at.isoformat()}). Verified coverage: "
                    f"{boundaries}. A kick-off must be covered by actual evidence — a gap, an "
                    "undrilled interval or a later-reading survey cannot be used."
                ),
            )
    if not covered:
        if straddling:
            spans = ", ".join(f"{a}–{b} m" for a, b in sorted(straddling))
            raise HTTPException(
                status_code=422,
                detail=(
                    f"The only candidate advance ({spans}) was still open at the decision "
                    "instant, so its extent at that time is unmeasured. Record and verify a "
                    "measured interval boundary at or before the decision time, then retry."
                ),
            )
        raise HTTPException(
            status_code=409,
            detail=(
                "The parent path has no verified new-hole evidence effective at the decision "
                "instant, so the kick-off cannot be placed. Record and verify the drilling "
                "evidence first."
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
    else:
        # Resolve the owning parent section from the configured plan of the
        # parent path. A kick-off exactly on a boundary shared by two sections
        # (or matching none) is ambiguous: the caller must select explicitly
        # rather than let the server guess (F12).
        from app.core.units import depth_to_meters as _to_m
        from app.models.rig_well import WellSection

        unit_name = well.scope_value("drilling", "depth_unit")
        containing: list[str] = []
        for plan_row in db.scalars(
            select(WellSection).where(
                WellSection.organization_id == organization_id,
                WellSection.well_id == well.id,
                WellSection.scope == "drilling",
                WellSection.path_id == parent.id,
            )
        ).all():
            from_m = _to_m(plan_row.from_depth, unit_name, quant=None)
            to_m = _to_m(plan_row.to_depth, unit_name, quant=None)
            if from_m is None or to_m is None:
                continue
            # Inclusive bounds: a kick-off on the depth shared by two sections
            # matches both, which is exactly the ambiguity that must be resolved
            # by an explicit selection instead of a server-side guess.
            if from_m <= kickoff_md <= to_m and plan_row.instance_id:
                containing.append(plan_row.instance_id)
        if len(containing) != 1:
            raise HTTPException(
                status_code=422,
                detail=(
                    f"kickoff_md {kickoff_md} m matches {len(containing)} parent sections. "
                    "Select parent_section_instance_id explicitly (required at shared "
                    "boundaries)."
                ),
            )
        parent_section_id = containing[0]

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
        depth_reference=depth_reference[:20],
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
            detail=f"{path.path_code} changed since you loaded it (revision {path.revision}). Reload and review before retrying.",
            headers={"X-Error-Code": "PATH_REVISION_CONFLICT"},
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
    setting = rollout_setting(db, organization_id)
    return {
        "well_id": well.id,
        "well_code": well.well_code,
        "enhanced_writes": bool(setting and setting.enhanced_writes),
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


# --------------------------------------------------------------------------- #
# Legacy mapping: preview, apply and repeat (F01/F10/F27)
# --------------------------------------------------------------------------- #

MAPPING_VERSION = "r3.1"


def _mapping_candidates(db: Session, organization_id: str) -> list[dict[str, Any]]:
    """Per-well mapping proposal for the workspace (read-only; F10).

    Only ordinary confirmed drilling gets a default MH and one occurrence per
    configured section. A well with no configured drilling section, a deleted or
    purged scope, or a history that already carries paths is reported as an
    exception or as already mapped — never a blanket assignment.
    """
    wells = list(
        db.scalars(
            select(Well).where(Well.organization_id == organization_id).order_by(Well.well_code)
        ).all()
    )
    proposals: list[dict[str, Any]] = []
    for well in wells:
        sections = [
            row
            for row in db.scalars(
                select(WellSection).where(
                    WellSection.organization_id == organization_id,
                    WellSection.well_id == well.id,
                    WellSection.scope == "drilling",
                )
            ).all()
        ]
        existing_paths = paths_for_well(db, organization_id, well.id)
        mapped_sections = {
            inst.hole_section_id
            for inst in instances_for_well(db, organization_id, well.id)
        }
        deleted = bool(well.scope_is_deleted("drilling"))
        purged = bool(getattr(well, "drilling_purged", False))
        exception = ""
        confidence = "high"
        if purged:
            exception = "Scope purged — never remapped"
            confidence = "n/a"
        elif deleted:
            exception = "Scope deleted — lifecycle preserved, no new path"
            confidence = "n/a"
        elif not sections:
            exception = "No configured drilling sections — unknown baseline, left unmapped"
            confidence = "unknown"
        elif existing_paths:
            missing = [
                section.hole_section_id
                for section in sections
                if section.hole_section_id not in mapped_sections
            ]
            if not missing:
                continue  # already fully mapped; repeating the run is a no-op
            exception = f"{len(missing)} configured section(s) without a wellbore occurrence"
            confidence = "review"
        proposals.append(
            {
                "well_id": well.id,
                "well_code": well.well_code,
                "source": "configured_drilling_sections",
                "prior_revision": existing_paths[0].path_code if existing_paths else None,
                "proposed_path": None if existing_paths else "MH-01",
                "sections_configured": len(sections),
                "sections_without_occurrence": [
                    section.hole_section_id
                    for section in sections
                    if section.hole_section_id not in mapped_sections
                ],
                "confidence": confidence,
                "exception": exception,
                "deleted": deleted,
                "purged": purged,
            }
        )
    return proposals


def mapping_preview(db: Session, organization_id: str) -> dict[str, Any]:
    """Dry run: what the mapping would do, per well, without writing (F10)."""
    proposals = _mapping_candidates(db, organization_id)
    return {
        "organization_id": organization_id,
        "mapping_version": MAPPING_VERSION,
        "mode": "preview",
        "proposal_count": len(proposals),
        "proposals": proposals,
        "exceptions": [p for p in proposals if p["exception"]],
    }


def mapping_apply(
    db: Session,
    organization_id: str,
    *,
    actor: User,
    request: Any = None,
) -> dict[str, Any]:
    """Apply the reviewed mapping once; a repeat run creates nothing (F10/F27)."""
    from app.models.drilling_path import WellboreMappingBatch
    from datetime import datetime, timezone
    from uuid import uuid4

    require_enhanced_writes(db, organization_id)
    proposals = _mapping_candidates(db, organization_id)
    batch = WellboreMappingBatch(
        id=str(uuid4()),
        organization_id=organization_id,
        batch_key=f"{MAPPING_VERSION}:{uuid4()}",
        source="manual_review",
        mapping_version=MAPPING_VERSION,
        mode="applied",
        status="running",
        started_at=datetime.now(timezone.utc),
        created_by=_actor_name(actor),
    )
    db.add(batch)
    _flush(db, "opening the mapping batch")
    paths_created = 0
    instances_created = 0
    exception_lines: list[str] = []
    details: list[str] = []
    for proposal in proposals:
        if proposal["exception"] and not proposal["sections_without_occurrence"]:
            exception_lines.append(f"{proposal['well_code']}: {proposal['exception']}")
            continue
        well = well_or_404(db, organization_id, proposal["well_id"])
        paths, created = ensure_default_paths(db, organization_id, well, actor=actor)
        if created:
            paths_created += 1
        target_path = next((p for p in paths if p.path_type == "MH"), paths[0])
        missing = set(proposal["sections_without_occurrence"])
        for section in db.scalars(
            select(WellSection).where(
                WellSection.organization_id == organization_id,
                WellSection.well_id == well.id,
                WellSection.scope == "drilling",
            )
        ).all():
            if section.hole_section_id not in missing:
                continue
            number = _next_wb_number(db, organization_id, well.id)
            instance = WellSectionInstance(
                id=_uid(),
                organization_id=organization_id,
                well_id=well.id,
                path_id=target_path.id,
                wb_number=number,
                wb_code=f"WB-{number:03d}",
                hole_section_id=section.hole_section_id,
                origin="original",
                execution_state="planned",
                evidence_state="pending",
                remarks="Occurrence assigned by the reviewed legacy mapping",
            )
            db.add(instance)
            _flush(db, "allocating a wellbore identity during mapping")
            section.instance_id = instance.id
            section.path_id = section.path_id or target_path.id
            instances_created += 1
            missing.discard(section.hole_section_id)
        details.append(
            f"{proposal['well_code']}: path {target_path.path_code}, "
            f"{len(proposal['sections_without_occurrence'])} occurrence(s)"
        )
        if missing:
            exception_lines.append(
                f"{proposal['well_code']}: {len(missing)} section(s) could not be mapped"
            )
    batch.paths_created = paths_created
    batch.instances_created = instances_created
    batch.wells_examined = len(proposals)
    batch.exceptions = "\n".join(exception_lines)
    batch.details = "\n".join(details)
    batch.status = "completed"
    batch.finished_at = datetime.now(timezone.utc)
    record_audit(
        db,
        organization_id=organization_id,
        actor=actor,
        action="create",
        entity_type="wellbore_mapping",
        entity_id=batch.id,
        entity_label=batch.batch_key,
        summary=(
            f"Applied wellbore mapping {MAPPING_VERSION}: {len(proposals)} well(s) examined, "
            f"{paths_created} default path(s) and {instances_created} occurrence(s) created"
        ),
        request=request,
    )
    return {
        "batch_id": batch.id,
        "batch_key": batch.batch_key,
        "mapping_version": MAPPING_VERSION,
        "mode": "applied",
        "wells_examined": batch.wells_examined,
        "paths_created": paths_created,
        "instances_created": instances_created,
        "exceptions": exception_lines,
        "details": details,
    }


# --------------------------------------------------------------------------- #
# Effective-dated rig assignments and per-path policy history (F23 / section 03)
# --------------------------------------------------------------------------- #


def rig_assignments(
    db: Session, organization_id: str, well_id: str, *, at: datetime | None = None
) -> list[WellRigAssignment]:
    """Assignment history for one well, newest first; ``at`` resolves the row
    applicable to that instant (the rig of an event)."""
    rows = list(
        db.scalars(
            select(WellRigAssignment)
            .where(
                WellRigAssignment.organization_id == organization_id,
                WellRigAssignment.well_id == well_id,
            )
            .order_by(WellRigAssignment.effective_from.desc(), WellRigAssignment.id)
        ).all()
    )
    if at is None:
        return rows
    instant = at.replace(tzinfo=timezone.utc) if at.tzinfo is None else at
    applicable = [
        row
        for row in rows
        if row.effective_from <= instant and (row.effective_to is None or row.effective_to > instant)
    ]
    return applicable[:1] or []


def _dependency_review(db: Session, well: Well, effective_from: datetime, new_rig_id: str) -> list[str]:
    """Unresolved dependencies a rig handover would move under (F22.4).

    Mud stock entries are rig-scoped: a handover effective on or before dates
    that already carry mud movements under another rig needs an explicit,
    reviewed confirmation — earlier records are never transferred.
    """
    from datetime import date as _date

    from app.models.mud_cost import MudCostEntry

    effective_day = effective_from.date()
    rows = list(
        db.execute(
            select(MudCostEntry.rig_id, func.count()).where(
                MudCostEntry.organization_id == well.organization_id,
                MudCostEntry.well_id == well.id,
                MudCostEntry.entry_date >= effective_day,
            ).group_by(MudCostEntry.rig_id)
    ).all())
    conflicts = []
    for rig_id, count in rows:
        if rig_id != new_rig_id and count:
            rig_code = db.scalar(select(Rig.rig_code).where(Rig.id == rig_id)) or rig_id
            conflicts.append(f"{count} mud movement(s) under rig {rig_code} on/after {effective_day.isoformat()}")
    return conflicts


def create_rig_assignment(
    db: Session,
    organization_id: str,
    well: Well,
    payload: dict[str, Any],
    *,
    actor: User,
    request: Any = None,
) -> WellRigAssignment:
    """Open a dated rig assignment, closing the previous one at the handover.

    Conflict rules: the new window starts at or after the current one, exactly
    one open row exists per (well, scope), the rig exists in the workspace and
    is not deleted, and dependencies (mud movements) are reviewed explicitly
    when the handover would move work under a different rig.
    """
    require_enhanced_writes(db, organization_id)
    scope = str(payload.get("scope") or "drilling").strip()
    if scope not in ("drilling", "completion"):
        raise HTTPException(status_code=422, detail="scope must be drilling or completion")
    rig_id = str(payload.get("rig_id") or "").strip()
    if not rig_id:
        raise HTTPException(status_code=422, detail="rig_id is required")
    rig = db.scalar(
        select(Rig).where(
            Rig.id == rig_id, Rig.organization_id == organization_id, Rig.is_deleted.is_(False)
        )
    )
    if rig is None:
        raise HTTPException(status_code=422, detail="Rig not found in this workspace")
    raw_from = payload.get("effective_from")
    if not raw_from:
        raise HTTPException(status_code=422, detail="effective_from is required")
    try:
        effective_from = datetime.fromisoformat(str(raw_from).replace("Z", "+00:00"))
    except ValueError as error:
        raise HTTPException(status_code=422, detail="effective_from must be an ISO date-time") from error
    if effective_from.tzinfo is None:
        effective_from = effective_from.replace(tzinfo=timezone.utc)
    if effective_from > _now():
        raise HTTPException(status_code=422, detail="A rig assignment cannot take effect in the future")
    path_id = payload.get("path_id")
    if path_id:
        path_or_404(db, organization_id, well.id, str(path_id))
    reason = str(payload.get("reason") or "").strip()
    if len(reason) < 3:
        raise HTTPException(status_code=422, detail="A reason of at least 3 characters is required")

    open_row = db.scalar(
        select(WellRigAssignment).where(
            WellRigAssignment.organization_id == organization_id,
            WellRigAssignment.well_id == well.id,
            WellRigAssignment.scope == scope,
            WellRigAssignment.path_id.is_(None) if path_id is None else WellRigAssignment.path_id == path_id,
            WellRigAssignment.effective_to.is_(None),
        )
    )
    if open_row is not None:
        if effective_from <= open_row.effective_from:
            raise HTTPException(
                status_code=409,
                detail=(
                    f"The current assignment already starts at {open_row.effective_from.isoformat()}; "
                    "a handover must begin after it (windows never overlap)."
                ),
            )
        if rig.id == open_row.rig_id and not payload.get("confirm_dependencies"):
            raise HTTPException(
                status_code=409,
                detail="This rig is already assigned; record a different rig or an explicit reason.",
            )
        conflicts = _dependency_review(db, well, effective_from, rig.id)
        if conflicts and not payload.get("confirm_dependencies"):
            raise HTTPException(
                status_code=409,
                detail=(
                    "Handover needs a dependency review: " + "; ".join(conflicts)
                    + ". Confirm the handover (confirm_dependencies) to proceed — earlier "
                    "records are never transferred to the new rig."
                ),
            )
        open_row.effective_to = effective_from
        open_row.revision = int(open_row.revision or 1) + 1
    elif not payload.get("confirm_dependencies"):
        conflicts = _dependency_review(db, well, effective_from, rig.id)
        if conflicts:
            raise HTTPException(
                status_code=409,
                detail=(
                    "Assignment needs a dependency review: " + "; ".join(conflicts)
                    + ". Confirm explicitly to proceed."
                ),
            )

    row = WellRigAssignment(
        id=_uid(),
        organization_id=organization_id,
        well_id=well.id,
        rig_id=rig.id,
        scope=scope,
        path_id=str(path_id) if path_id else None,
        effective_from=effective_from,
        effective_to=None,
        source=str(payload.get("source") or "manual")[:30],
        verification="pending",
        reason=reason[:1000],
        actor=_actor_name(actor),
    )
    db.add(row)
    _flush(db, "recording the rig assignment")
    record_audit(
        db,
        organization_id=organization_id,
        actor=actor,
        action="create",
        entity_type="well_rig_assignment",
        entity_id=row.id,
        entity_label=f"{well.well_code} → {rig.rig_code}",
        summary=(
            f"Rig assignment: {rig.rig_code} effective {effective_from.isoformat()} "
            f"for {well.well_code} ({scope}) — {reason[:120]}"
        ),
        request=request,
    )
    return row


def close_rig_assignment(
    db: Session,
    organization_id: str,
    well: Well,
    assignment_id: str,
    *,
    effective_to: datetime,
    reason: str,
    actor: User,
    request: Any = None,
) -> WellRigAssignment:
    """Close an open assignment window with a reason (handover or release)."""
    require_enhanced_writes(db, organization_id)
    row = db.scalar(
        select(WellRigAssignment).where(
            WellRigAssignment.id == assignment_id,
            WellRigAssignment.organization_id == organization_id,
            WellRigAssignment.well_id == well.id,
        )
    )
    if row is None:
        raise HTTPException(status_code=404, detail="Rig assignment not found on this well")
    if row.effective_to is not None:
        raise HTTPException(status_code=409, detail="This assignment window is already closed")
    if effective_to.tzinfo is None:
        effective_to = effective_to.replace(tzinfo=timezone.utc)
    if effective_to <= row.effective_from:
        raise HTTPException(status_code=422, detail="effective_to must be after effective_from")
    if len((reason or "").strip()) < 3:
        raise HTTPException(status_code=422, detail="A reason is required")
    row.effective_to = effective_to
    row.revision = int(row.revision or 1) + 1
    row.reason = (reason or "")[:1000]
    _flush(db, "closing the rig assignment")
    record_audit(
        db,
        organization_id=organization_id,
        actor=actor,
        action="update",
        entity_type="well_rig_assignment",
        entity_id=row.id,
        entity_label=well.well_code,
        summary=f"Rig assignment closed at {effective_to.isoformat()} — {reason[:120]}",
        request=request,
    )
    return row


def rig_assignment_out(row: WellRigAssignment) -> dict[str, Any]:
    rig_code = row.rig.rig_code if row.rig else ""
    rig_name = row.rig.rig_name if row.rig else ""
    return {
        "id": row.id,
        "well_id": row.well_id,
        "rig_id": row.rig_id,
        "rig_code": rig_code,
        "rig_name": rig_name,
        "scope": row.scope,
        "path_id": row.path_id,
        "effective_from": row.effective_from.isoformat(),
        "effective_to": row.effective_to.isoformat() if row.effective_to else None,
        "source": row.source,
        "verification": row.verification,
        "reason": row.reason,
        "actor": row.actor,
        "revision": int(row.revision or 1),
        "created_at": row.created_at.isoformat() if row.created_at else None,
    }


def policy_history(
    db: Session, organization_id: str, well: Well, *, path_id: str | None = None, at: datetime | None = None
) -> list[dict[str, Any]]:
    """Effective-dated policy rows for the well's paths (or one path).

    Rows with no explicit override are absent: the inherited default is the
    well/scope casing policy, which the resolver returns alongside the rows so
    a reader never has to guess which policy applied at an event date.
    """
    statement = select(WellPathPolicyHistory).where(
        WellPathPolicyHistory.organization_id == organization_id
    )
    if path_id:
        path_or_404(db, organization_id, well.id, path_id)
        statement = statement.where(WellPathPolicyHistory.path_id == path_id)
    else:
        path_ids = [path.id for path in paths_for_well(db, organization_id, well.id)]
        statement = statement.where(WellPathPolicyHistory.path_id.in_(path_ids or [""]))
    rows = list(
        db.scalars(
            statement.order_by(WellPathPolicyHistory.effective_from.desc(), WellPathPolicyHistory.id)
        ).all()
    )
    if at is not None:
        instant = at if at.tzinfo is not None else at.replace(tzinfo=timezone.utc)
        rows = [
            row
            for row in rows
            if row.effective_from <= instant and (row.effective_to is None or row.effective_to > instant)
        ]
    inherited_id = well.drilling_casing_policy_id
    return [
        {
            **policy_out(row),
            "resolved_policy_id": row.policy_id,
            "is_inherited_default": bool(row.inherited),
        }
        for row in rows
    ] + (
        []
        if rows or path_id or not inherited_id
        else [
            {
                "id": None,
                "path_id": None,
                "policy_id": inherited_id,
                "inherited": True,
                "effective_from": None,
                "effective_to": None,
                "approval": "inherited",
                "reason": "Well/scope casing policy — no path override recorded",
                "policy_code_snapshot": "",
                "policy_name_snapshot": "",
                "revision": 0,
                "resolved_policy_id": inherited_id,
                "is_inherited_default": True,
            }
        ]
    )


def policy_out(row: WellPathPolicyHistory) -> dict[str, Any]:
    return {
        "id": row.id,
        "path_id": row.path_id,
        "policy_id": row.policy_id,
        "inherited": bool(row.inherited),
        "effective_from": row.effective_from.isoformat(),
        "effective_to": row.effective_to.isoformat() if row.effective_to else None,
        "approval": row.approval,
        "reason": row.reason,
        "policy_code_snapshot": row.policy_code_snapshot,
        "policy_name_snapshot": row.policy_name_snapshot,
        "revision": int(row.revision or 1),
    }


def set_path_policy(
    db: Session,
    organization_id: str,
    well: Well,
    path_id: str,
    payload: dict[str, Any],
    *,
    actor: User,
    request: Any = None,
) -> WellPathPolicyHistory:
    """Set (or explicitly override) the casing policy of one path, dated.

    The previous effective row closes at the new effective_from; a change never
    reclassifies work already issued under the earlier policy, and the spud or
    any earlier transaction is untouched.
    """
    require_enhanced_writes(db, organization_id)
    path = path_or_404(db, organization_id, well.id, path_id)
    policy_id = str(payload.get("policy_id") or "").strip()
    if not policy_id:
        raise HTTPException(status_code=422, detail="policy_id is required")
    policy = db.scalar(
        select(CasingCompletionPolicy).where(
            CasingCompletionPolicy.id == policy_id,
            CasingCompletionPolicy.organization_id == organization_id,
            CasingCompletionPolicy.is_deleted.is_(False),
        )
    )
    if policy is None:
        raise HTTPException(status_code=422, detail="Policy not found in this workspace")
    if policy.policy_scope != "Drilling":
        raise HTTPException(
            status_code=422,
            detail="A drilling path takes a Drilling casing policy (Completion policies track completion scope)",
        )
    raw_from = payload.get("effective_from")
    if not raw_from:
        raise HTTPException(status_code=422, detail="effective_from is required")
    try:
        effective_from = datetime.fromisoformat(str(raw_from).replace("Z", "+00:00"))
    except ValueError as error:
        raise HTTPException(status_code=422, detail="effective_from must be an ISO date-time") from error
    if effective_from.tzinfo is None:
        effective_from = effective_from.replace(tzinfo=timezone.utc)
    if effective_from > _now():
        raise HTTPException(status_code=422, detail="A policy cannot take effect in the future")
    reason = str(payload.get("reason") or "").strip()
    if len(reason) < 3:
        raise HTTPException(status_code=422, detail="A reason of at least 3 characters is required")
    expected_revision = payload.get("expected_revision")
    open_row = db.scalar(
        select(WellPathPolicyHistory).where(
            WellPathPolicyHistory.organization_id == organization_id,
            WellPathPolicyHistory.path_id == path.id,
            WellPathPolicyHistory.effective_to.is_(None),
        )
    )
    if open_row is not None:
        if expected_revision is not None and int(expected_revision) != int(open_row.revision or 1):
            raise HTTPException(
                status_code=409,
                detail=f"The effective policy changed since you loaded it (revision {open_row.revision}). Reload and retry.",
            )
        if effective_from <= open_row.effective_from:
            raise HTTPException(
                status_code=409,
                detail=(
                    f"The current policy already starts at {open_row.effective_from.isoformat()}; "
                    "a change must begin after it (windows never overlap)."
                ),
            )
        open_row.effective_to = effective_from
        open_row.revision = int(open_row.revision or 1) + 1
    row = WellPathPolicyHistory(
        id=_uid(),
        organization_id=organization_id,
        path_id=path.id,
        policy_id=policy.id,
        inherited=bool(payload.get("inherited", False)),
        effective_from=effective_from,
        effective_to=None,
        approval="approved",
        reason=reason[:1000],
        policy_code_snapshot=policy.policy_code,
        policy_name_snapshot=policy.policy_name,
    )
    db.add(row)
    _flush(db, "setting the path policy")
    record_audit(
        db,
        organization_id=organization_id,
        actor=actor,
        action="create",
        entity_type="well_path_policy_history",
        entity_id=row.id,
        entity_label=f"{path.path_code} · {policy.policy_code}",
        summary=(
            f"Policy {policy.policy_code} effective {effective_from.isoformat()} for "
            f"{path.path_code} on {well.well_code} — {reason[:120]}"
        ),
        request=request,
    )
    return row


def resolve_policy_at(
    db: Session, organization_id: str, well: Well, path_id: str, at: datetime
) -> dict[str, Any]:
    """The policy in force for one path at an instant (event-date resolution)."""
    path = path_or_404(db, organization_id, well.id, path_id)
    instant = at if at.tzinfo is not None else at.replace(tzinfo=timezone.utc)
    row = db.scalar(
        select(WellPathPolicyHistory)
        .where(
            WellPathPolicyHistory.organization_id == organization_id,
            WellPathPolicyHistory.path_id == path.id,
            WellPathPolicyHistory.effective_from <= instant,
        )
        .order_by(WellPathPolicyHistory.effective_from.desc())
        .limit(1)
    )
    if row is not None and (row.effective_to is None or row.effective_to > instant):
        return {
            "path_id": path.id,
            "at": instant.isoformat(),
            "policy_id": row.policy_id,
            "policy_code": row.policy_code_snapshot,
            "policy_name": row.policy_name_snapshot,
            "inherited": bool(row.inherited),
            "source": "path_override",
            "revision": int(row.revision or 1),
        }
    inherited = well.drilling_casing_policy
    return {
        "path_id": path.id,
        "at": instant.isoformat(),
        "policy_id": well.drilling_casing_policy_id,
        "policy_code": inherited.policy_code if inherited else "",
        "policy_name": inherited.policy_name if inherited else "",
        "inherited": True,
        "source": "well_default",
        "revision": 0,
    }


# --------------------------------------------------------------------------- #
# Section 12 — annual wellbore register counts (F23 / F25)
# --------------------------------------------------------------------------- #


def annual_wb_counts(db: Session, organization_id: str, year: int) -> dict[str, Any]:
    """Distinct physical-well and wellbore-occurrence counts for one year.

    Counting rules (section 12): a physical well is counted once no matter
    how many paths it carries; each drilling occurrence counts once at its
    first verified physical drilling start, and a start that is later
    abandoned stays counted. Plans, cancelled-before-start rows, trips and
    reaming contribute nothing. Outcomes are counted in the event year of
    their own verified finish, and activity year never becomes completion
    cohort. Unknown denominators are returned as ``None`` — never zero.
    """
    from datetime import timezone as _tz

    year_start = datetime(year, 1, 1, tzinfo=_tz.utc)
    year_end = datetime(year + 1, 1, 1, tzinfo=_tz.utc)

    def _in_year(column: Any) -> Any:
        return (column >= year_start) & (column < year_end)

    # Distinct physical wells spudded in the year (either scope's spud).
    spudded: set[str] = set()
    for column_name in ("drilling_spud_at", "completion_spud_at"):
        column = getattr(Well, column_name, None)
        if column is None:
            continue
        spudded.update(
            db.scalars(
                select(Well.id).where(
                    Well.organization_id == organization_id,
                    Well.is_deleted.is_(False),
                    column.isnot(None),
                    _in_year(column),
                )
            ).all()
        )

    # Occurrences counted once at first verified physical start.
    started_rows = db.execute(
        select(
            WellSectionInstance.id,
            WellSectionInstance.well_id,
            WellSectionInstance.path_id,
            WellSectionInstance.execution_state,
            WellSectionInstance.verified_finish_at,
        ).where(
            WellSectionInstance.organization_id == organization_id,
            WellSectionInstance.verified_start_at.isnot(None),
            _in_year(WellSectionInstance.verified_start_at),
        )
    ).all()
    occurrences_started = {row[0] for row in started_rows}
    wells_worked: set[str] = {row[1] for row in started_rows}

    # Outcomes in their own event year: finishes recorded this year, whether
    # or not the start happened in this year (an abandoned start counted in
    # its start year still reports its outcome here).
    finished_rows = db.execute(
        select(
            WellSectionInstance.id,
            WellSectionInstance.well_id,
            WellSectionInstance.execution_state,
        ).where(
            WellSectionInstance.organization_id == organization_id,
            WellSectionInstance.verified_finish_at.isnot(None),
            _in_year(WellSectionInstance.verified_finish_at),
        )
    ).all()
    outcomes = {"completed": 0, "abandoned": 0, "cancelled": 0, "other": 0}
    wells_finished: set[str] = set()
    for _instance_id, _well_id, state in finished_rows:
        outcomes[state if state in outcomes else "other"] += 1
        wells_finished.add(_well_id)

    # Wells worked also include verified meterage advanced in the year even
    # when the occurrence started earlier (legacy wells without instances).
    interval_wells = db.scalars(
        select(WellDrilledInterval.well_id)
        .where(
            WellDrilledInterval.organization_id == organization_id,
            WellDrilledInterval.verification_state == "verified",
            WellDrilledInterval.superseded_at.is_(None),
            WellDrilledInterval.withdrawn_at.is_(None),
            WellDrilledInterval.effective_from < year_end,
        )
        .distinct()
    ).all()
    wells_worked.update(interval_wells)

    # Path starts by type: a path counts in the year of its earliest verified
    # occurrence start; ST incidence counts field decisions in the year.
    first_start = db.execute(
        select(
            WellSectionInstance.path_id,
            func.min(WellSectionInstance.verified_start_at),
        )
        .where(
            WellSectionInstance.organization_id == organization_id,
            WellSectionInstance.verified_start_at.isnot(None),
        )
        .group_by(WellSectionInstance.path_id)
    ).all()
    path_ids_in_year = [path_id for path_id, earliest in first_start if earliest and year_start <= earliest < year_end]
    path_types = (
        dict(
            db.execute(
                select(WellDrillingPath.path_type, func.count(func.distinct(WellDrillingPath.id)))
                .where(
                    WellDrillingPath.organization_id == organization_id,
                    WellDrillingPath.id.in_(path_ids_in_year),
                )
                .group_by(WellDrillingPath.path_type)
            ).all()
        )
        if path_ids_in_year
        else {}
    )
    st_decisions = db.scalar(
        select(func.count(func.distinct(WellDrillingPath.id))).where(
            WellDrillingPath.organization_id == organization_id,
            WellDrillingPath.path_type == "ST",
            WellDrillingPath.decision_at.isnot(None),
            _in_year(WellDrillingPath.decision_at),
        )
    ) or 0

    return {
        "year": year,
        "wells_spudded": len(spudded),
        "wells_worked": len(wells_worked),
        "wells_drilling_completed": len(
            {row[1] for row in finished_rows if row[2] == "completed"}
        ),
        "occurrences_started": len(occurrences_started),
        "occurrences_finished": len({row[0] for row in finished_rows}),
        "wb_outcomes": outcomes,
        "path_starts_by_type": {
            "PH": path_types.get("PH", 0),
            "MH": path_types.get("MH", 0),
            "ST": path_types.get("ST", 0),
        },
        "st_decisions": st_decisions,
        # Distinct-denominator hygiene: physical wells are never summed from
        # their path counts (one well with PH, MH and two STs counts once).
        "distinct_wells_in_scope": None,
    }
