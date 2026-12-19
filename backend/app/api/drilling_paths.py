"""Drilling path, wellbore register and engineering meterage APIs.

Mounted under the existing ``/rig-well`` prefix (section 8 of the Revision 2
plan): reads need ``rig-well:read``; path administration needs the narrowly
scoped ``rig-well:paths`` grant; interval record/verify needs
``rig-well:verify``. Enhanced writes additionally require the organization's
rollout switch (default off — legacy behaviour preserved).

No financial data leaves these routes and no route writes into Costing or
Operations history — the shared foundation is read-only for both.
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy import select

from app.api.deps import Current, Db, owner, require  # noqa: F401 - owner used below
from app.models import User
from app.models.drilling_path import WellDrilledInterval, WellDrillingPath
from app.models.rig_well import Well
from app.schemas.drilling_paths import (
    IntervalCorrectIn,
    IntervalCreateIn,
    IntervalVerifyIn,
    IntervalWithdrawIn,
    PathCreateIn,
    PathTransitionIn,
    RolloutSettingIn,
    RolloutSettingOut,
    SidetrackCreateIn,
)
from app.services import drilling_meterage, drilling_paths

router = APIRouter(prefix="/rig-well", tags=["Drilling Paths & Meterage"])


def _well_or_404(db: Db, user: Current, well_id: str) -> Well:
    return drilling_paths.well_or_404(db, user.organization_id, well_id)


# --------------------------------------------------------------------------- #
# Rollout switch (section 9.1)
# --------------------------------------------------------------------------- #


@router.get("/rollout", response_model=RolloutSettingOut)
def get_rollout(db: Db, user: Current) -> RolloutSettingOut:
    setting = drilling_paths.rollout_setting(db, user.organization_id)
    return RolloutSettingOut(
        organization_id=setting.organization_id,
        enhanced_writes=setting.enhanced_writes,
        enhanced_reporting=setting.enhanced_reporting,
        updated_by=setting.updated_by,
        updated_at=setting.updated_at,
    )


@router.put("/rollout", response_model=RolloutSettingOut)
def update_rollout(
    data: RolloutSettingIn, request: Request, db: Db, user: Current
) -> RolloutSettingOut:
    if not owner(user):
        raise HTTPException(status_code=403, detail="Permission denied. This action needs an owner account.")
    setting = drilling_paths.rollout_setting(db, user.organization_id)
    setting.enhanced_writes = data.enhanced_writes
    if data.enhanced_reporting is not None:
        setting.enhanced_reporting = data.enhanced_reporting
    setting.updated_by = user.full_name or user.email
    db.flush()
    from app.services.audit import record as record_audit

    record_audit(
        db,
        organization_id=user.organization_id,
        actor=user,
        action="update",
        entity_type="wellbore_rollout",
        entity_id=setting.id,
        entity_label="Wellbore register rollout",
        summary=(
            f"Enhanced writes {'enabled' if setting.enhanced_writes else 'disabled'}; "
            f"enhanced reporting {'enabled' if setting.enhanced_reporting else 'disabled'}"
        ),
        request=request,
    )
    db.commit()
    return RolloutSettingOut(
        organization_id=setting.organization_id,
        enhanced_writes=setting.enhanced_writes,
        enhanced_reporting=setting.enhanced_reporting,
        updated_by=setting.updated_by,
        updated_at=setting.updated_at,
    )


# --------------------------------------------------------------------------- #
# Paths
# --------------------------------------------------------------------------- #


@router.get("/wells/{well_id}/paths")
def get_paths(well_id: str, db: Db, user: Current) -> dict[str, Any]:
    """Path tree, permanent section instances and rollout state (no financials)."""
    well = _well_or_404(db, user, well_id)
    drilling_paths.require_enhanced_reporting(db, user.organization_id)
    return drilling_paths.path_tree(db, user.organization_id, well)


@router.post("/wells/{well_id}/paths", status_code=201, dependencies=[Depends(require("rig-well:paths"))])
def post_path(
    well_id: str, data: PathCreateIn, request: Request, db: Db, user: Current
) -> dict[str, Any]:
    """Create a PH or MH path. A sidetrack is refused here, always."""
    well = _well_or_404(db, user, well_id)
    path = drilling_paths.create_path(
        db,
        user.organization_id,
        well,
        path_type=data.path_type,
        actor=user,
        origin=data.origin,
        plan_adjustment_id=data.plan_adjustment_id,
        planned_td=data.planned_td,
        planned_td_unit=data.planned_td_unit,
        remarks=data.remarks,
        programme_order=data.programme_order,
        request=request,
    )
    db.commit()
    return drilling_paths.path_out(path)


@router.post(
    "/wells/{well_id}/paths/{path_id}/sidetracks",
    status_code=201,
    dependencies=[Depends(require("rig-well:paths"))],
)
def post_sidetrack(
    well_id: str,
    path_id: str,
    data: SidetrackCreateIn,
    request: Request,
    db: Db,
    user: Current,
) -> dict[str, Any]:
    """Record an actual field decision and open the sidetrack it authorizes."""
    well = _well_or_404(db, user, well_id)
    payload: dict[str, Any] = data.model_dump(mode="json")
    path, origin_row = drilling_paths.initiate_sidetrack(
        db, user.organization_id, well, path_id, payload, actor=user, request=request
    )
    db.commit()
    out = drilling_paths.path_out(path)
    out["origin_row"] = {
        "id": origin_row.id,
        "parent_path_id": origin_row.parent_path_id,
        "parent_section_instance_id": origin_row.parent_section_instance_id,
        "kickoff_md_m": str(origin_row.kickoff_md_m) if origin_row.kickoff_md_m is not None else None,
        "kickoff_tvd_m": str(origin_row.kickoff_tvd_m) if origin_row.kickoff_tvd_m is not None else None,
        "incident_depth_m": str(origin_row.incident_depth_m) if origin_row.incident_depth_m is not None else None,
        "incident_description": origin_row.incident_description,
        "evidence": origin_row.evidence,
        "reason": origin_row.reason,
        "approval": origin_row.approval,
    }
    return out


@router.post("/wells/{well_id}/paths/{path_id}/transition", dependencies=[Depends(require("rig-well:paths"))])
def post_transition(
    well_id: str,
    path_id: str,
    data: PathTransitionIn,
    request: Request,
    db: Db,
    user: Current,
) -> dict[str, Any]:
    well = _well_or_404(db, user, well_id)
    path = drilling_paths.transition_path(
        db,
        user.organization_id,
        well,
        path_id,
        to_status=data.status,
        reason=data.reason,
        effective_at=data.effective_at,
        expected_revision=data.expected_revision,
        actor=user,
        request=request,
    )
    db.commit()
    return drilling_paths.path_out(path)


# --------------------------------------------------------------------------- #
# Engineering meterage (shared foundation — section 4.7)
# --------------------------------------------------------------------------- #


@router.get("/wells/{well_id}/meterage")
def get_meterage(
    well_id: str,
    db: Db,
    user: Current,
    period_from: date | None = Query(default=None),
    period_to: date | None = Query(default=None),
    as_of: datetime | None = Query(
        default=None,
        description="Reproduce the effective evidence as it stood at this instant (F07).",
    ),
) -> dict[str, Any]:
    well = _well_or_404(db, user, well_id)
    drilling_paths.require_enhanced_reporting(db, user.organization_id)
    return drilling_meterage.meterage_rollup(
        db,
        user.organization_id,
        well,
        period_from=period_from,
        period_to=period_to,
        as_of=as_of,
    )


@router.get("/wells/{well_id}/intervals")
def list_intervals(well_id: str, db: Db, user: Current) -> list[dict[str, Any]]:
    well = _well_or_404(db, user, well_id)
    drilling_paths.require_enhanced_reporting(db, user.organization_id)
    rows = db.scalars(
        select(WellDrilledInterval)
        .where(
            WellDrilledInterval.organization_id == user.organization_id,
            WellDrilledInterval.well_id == well.id,
        )
        .order_by(WellDrilledInterval.created_at)
    ).all()
    return [
        {
            "id": row.id,
            "path_id": row.path_id,
            "section_instance_id": row.section_instance_id,
            "from_md_m": str(row.from_md_m),
            "to_md_m": str(row.to_md_m),
            "from_md_input": str(row.from_md_input) if row.from_md_input is not None else None,
            "to_md_input": str(row.to_md_input) if row.to_md_input is not None else None,
            "input_unit": row.input_unit,
            "from_input_unit": row.from_input_unit or row.input_unit,
            "to_input_unit": row.to_input_unit or row.input_unit,
            "superseded_at": row.superseded_at.isoformat() if row.superseded_at else None,
            "withdrawn_at": row.withdrawn_at.isoformat() if row.withdrawn_at else None,
            "effective": row.verification_state == "verified" and row.superseded_at is None,
            "datum": row.datum,
            "work_kind": row.work_kind,
            "verification_state": row.verification_state,
            "wat_report_date": row.wat_report_date.isoformat() if row.wat_report_date else None,
            "effective_from": row.effective_from.isoformat(),
            "evidence": row.evidence,
            "source": row.source,
            "supersedes_id": row.supersedes_id,
        }
        for row in rows
    ]


@router.post("/wells/{well_id}/intervals", status_code=201, dependencies=[Depends(require("rig-well:verify"))])
def post_interval(
    well_id: str, data: IntervalCreateIn, request: Request, db: Db, user: Current
) -> dict[str, Any]:
    well = _well_or_404(db, user, well_id)
    interval = drilling_meterage.record_interval(
        db, user.organization_id, well, data.model_dump(mode="json"), actor=user, request=request
    )
    db.commit()
    return {"id": interval.id, "verification_state": interval.verification_state}


@router.post(
    "/wells/{well_id}/intervals/{interval_id}/verify",
    dependencies=[Depends(require("rig-well:verify"))],
)
def post_interval_verify(
    well_id: str,
    interval_id: str,
    data: IntervalVerifyIn,
    request: Request,
    db: Db,
    user: Current,
) -> dict[str, Any]:
    well = _well_or_404(db, user, well_id)
    interval = drilling_meterage.set_interval_verification(
        db,
        user.organization_id,
        well,
        interval_id,
        state=data.state,
        reason=data.reason,
        actor=user,
        request=request,
    )
    db.commit()
    return {"id": interval.id, "verification_state": interval.verification_state}


@router.post(
    "/wells/{well_id}/intervals/{interval_id}/correct",
    dependencies=[Depends(require("rig-well:verify"))],
)
def post_interval_correct(
    well_id: str,
    interval_id: str,
    data: IntervalCorrectIn,
    request: Request,
    db: Db,
    user: Current,
) -> dict[str, Any]:
    well = _well_or_404(db, user, well_id)
    interval = drilling_meterage.correct_interval(
        db,
        user.organization_id,
        well,
        interval_id,
        data.model_dump(mode="json"),
        actor=user,
        request=request,
    )
    db.commit()
    return {"id": interval.id, "verification_state": interval.verification_state, "supersedes_id": interval.supersedes_id}


@router.post(
    "/wells/{well_id}/intervals/{interval_id}/withdraw",
    dependencies=[Depends(require("rig-well:verify"))],
)
def post_interval_withdraw(
    well_id: str,
    interval_id: str,
    data: IntervalWithdrawIn,
    request: Request,
    db: Db,
    user: Current,
) -> dict[str, Any]:
    """Withdraw an open correction proposal. Approved evidence keeps counting."""
    well = _well_or_404(db, user, well_id)
    interval = drilling_meterage.withdraw_interval(
        db,
        user.organization_id,
        well,
        interval_id,
        reason=data.reason,
        actor=user,
        request=request,
    )
    db.commit()
    return {"id": interval.id, "verification_state": interval.verification_state}


# --------------------------------------------------------------------------- #
# Legacy mapping (F01/F10/F27): preview, apply, repeat
# --------------------------------------------------------------------------- #


@router.get("/mapping/preview")
def get_mapping_preview(db: Db, user: Current) -> dict[str, Any]:
    """Dry run of the legacy read mapping for this workspace. Writes nothing."""
    drilling_paths.require_enhanced_reporting(db, user.organization_id)
    return drilling_paths.mapping_preview(db, user.organization_id)


@router.post(
    "/mapping/apply",
    dependencies=[Depends(require("rig-well:import"))],
)
def post_mapping_apply(request: Request, db: Db, user: Current) -> dict[str, Any]:
    """Apply the reviewed mapping once. A repeat run creates nothing new."""
    result = drilling_paths.mapping_apply(db, user.organization_id, actor=user, request=request)
    db.commit()
    return result


# --------------------------------------------------------------------------- #
# Rig assignments and per-path policy history (F23 / section 03)
# --------------------------------------------------------------------------- #


@router.get("/wells/{well_id}/rig-assignments")
def get_rig_assignments(
    well_id: str,
    db: Db,
    user: Current,
    at: datetime | None = Query(
        default=None,
        description="Resolve only the assignment applicable at this instant (event date).",
    ),
) -> dict[str, Any]:
    well = _well_or_404(db, user, well_id)
    drilling_paths.require_enhanced_reporting(db, user.organization_id)
    rows = drilling_paths.rig_assignments(db, user.organization_id, well.id, at=at)
    return {
        "well_id": well.id,
        "well_code": well.well_code,
        "assignments": [drilling_paths.rig_assignment_out(row) for row in rows],
        "resolved_at": at.isoformat() if at else None,
    }


@router.post("/wells/{well_id}/rig-assignments", status_code=201, dependencies=[Depends(require("rig-well:paths"))])
def post_rig_assignment(
    well_id: str, data: dict[str, Any], request: Request, db: Db, user: Current
) -> dict[str, Any]:
    well = _well_or_404(db, user, well_id)
    row = drilling_paths.create_rig_assignment(
        db, user.organization_id, well, data, actor=user, request=request
    )
    db.commit()
    return drilling_paths.rig_assignment_out(row)


@router.post(
    "/wells/{well_id}/rig-assignments/{assignment_id}/close",
    dependencies=[Depends(require("rig-well:paths"))],
)
def close_rig_assignment(
    well_id: str,
    assignment_id: str,
    data: dict[str, Any],
    request: Request,
    db: Db,
    user: Current,
) -> dict[str, Any]:
    well = _well_or_404(db, user, well_id)
    raw_to = data.get("effective_to")
    if not raw_to:
        raise HTTPException(status_code=422, detail="effective_to is required")
    try:
        effective_to = datetime.fromisoformat(str(raw_to).replace("Z", "+00:00"))
    except ValueError as error:
        raise HTTPException(status_code=422, detail="effective_to must be an ISO date-time") from error
    row = drilling_paths.close_rig_assignment(
        db,
        user.organization_id,
        well,
        assignment_id,
        effective_to=effective_to,
        reason=str(data.get("reason") or ""),
        actor=user,
        request=request,
    )
    db.commit()
    return drilling_paths.rig_assignment_out(row)


@router.get("/wells/{well_id}/policy-history")
def get_policy_history(
    well_id: str,
    db: Db,
    user: Current,
    path_id: str | None = Query(default=None),
    at: datetime | None = Query(default=None, description="Rows applicable at this instant."),
) -> dict[str, Any]:
    well = _well_or_404(db, user, well_id)
    drilling_paths.require_enhanced_reporting(db, user.organization_id)
    rows = drilling_paths.policy_history(
        db, user.organization_id, well, path_id=path_id, at=at
    )
    return {
        "well_id": well.id,
        "well_code": well.well_code,
        "well_policy_id": well.drilling_casing_policy_id,
        "policy_history": rows,
        "resolved_at": at.isoformat() if at else None,
    }


@router.post(
    "/wells/{well_id}/paths/{path_id}/policy",
    dependencies=[Depends(require("rig-well:paths"))],
)
def post_path_policy(
    well_id: str,
    path_id: str,
    data: dict[str, Any],
    request: Request,
    db: Db,
    user: Current,
) -> dict[str, Any]:
    well = _well_or_404(db, user, well_id)
    row = drilling_paths.set_path_policy(
        db, user.organization_id, well, path_id, data, actor=user, request=request
    )
    db.commit()
    return drilling_paths.policy_out(row)


@router.get("/wells/{well_id}/paths/{path_id}/policy-at")
def get_policy_at(
    well_id: str,
    path_id: str,
    db: Db,
    user: Current,
    at: datetime = Query(..., description="Event instant to resolve the applicable policy."),
) -> dict[str, Any]:
    well = _well_or_404(db, user, well_id)
    drilling_paths.require_enhanced_reporting(db, user.organization_id)
    return drilling_paths.resolve_policy_at(db, user.organization_id, well, path_id, at)


@router.get("/wellbore-annual")
def wellbore_annual(
    db: Db,
    user: Current,
    year: int = Query(..., ge=2000, le=2100, description="Calendar year of the annual register."),
) -> dict[str, Any]:
    """Annual WB register counts: distinct physical wells and occurrences (section 12).

    Physical wells count once regardless of path count; occurrences count at
    first verified start and outcomes in their own event year.
    """
    drilling_paths.require_enhanced_reporting(db, user.organization_id)
    return drilling_paths.annual_wb_counts(db, user.organization_id, year)
