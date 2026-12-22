"""The shared identity boundary. No costing figures or costing permissions here."""

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.drilling_path import WellDrillingPath, WellSectionInstance
from app.models.operations import OpsActivityBlock, OpsDailyReport, OpsDocumentType
from app.models.rig_well import Rig, Well

DEFAULT_TYPES = ("DDR", "DCR", "DMR", "RMR", "Other")


def document_types(db, org):
    return list(
        db.scalars(
            select(OpsDocumentType.code)
            .where(OpsDocumentType.organization_id == org)
            .order_by(OpsDocumentType.sort_order)
        )
    ) or list(DEFAULT_TYPES)


def available(well, scope):
    return not well.scope_is_deleted(scope) and well.scope_value(scope, "config_status") in (
        "configured",
        "completed",
    )


def resolve(db: Session, org: str, well_id: str, scope: str, rig_id: str | None = None):
    well = db.scalar(
        select(Well).where(Well.organization_id == org, Well.id == well_id, Well.is_deleted.is_(False))
    )
    if not well:
        raise HTTPException(404, "Well not found")
    if scope not in ("drilling", "completion") or not available(well, scope):
        raise HTTPException(422, "Configure this well scope in Rig & Well before starting operations.")
    if rig_id and rig_id != well.rig_id:
        raise HTTPException(422, "The selected rig does not own this well.")
    rig = db.scalar(select(Rig).where(Rig.organization_id == org, Rig.id == well.rig_id, Rig.is_deleted.is_(False)))
    if not rig:
        raise HTTPException(404, "Rig not found")
    return well, rig


def validate_activity_attribution(
    db: Session,
    org: str,
    well_id: str,
    scope: str | None,
    path_id: str | None,
    section_instance_id: str | None,
    *,
    label: str = "",
) -> str | None:
    """Validate stable drilling identities, returning the occurrence's master ID.

    Check ownership without requiring the path to be active today: a completed
    or superseded branch remains a valid subject of historical Operations reads.
    """
    if path_id is None and section_instance_id is None:
        return None
    if scope not in (None, "drilling"):
        raise HTTPException(422, f"{label}Path and occurrence attribution is only available for drilling.")
    owned_path = (WellDrillingPath.organization_id == org, WellDrillingPath.well_id == well_id)
    if path_id is not None and db.scalar(select(WellDrillingPath.id).where(*owned_path, WellDrillingPath.id == path_id)) is None:
        raise HTTPException(422, f"{label}path_id does not belong to this drilling well.")
    if section_instance_id is None:
        return None
    occurrence = db.execute(
        select(WellSectionInstance.path_id, WellSectionInstance.hole_section_id)
        .join(WellDrillingPath, WellDrillingPath.id == WellSectionInstance.path_id)
        .where(
            *owned_path,
            WellSectionInstance.organization_id == org,
            WellSectionInstance.well_id == well_id,
            WellSectionInstance.id == section_instance_id,
        )
    ).one_or_none()
    if occurrence is None:
        raise HTTPException(422, f"{label}section_instance_id does not belong to this drilling well.")
    if path_id is not None and occurrence.path_id != path_id:
        raise HTTPException(422, f"{label}section_instance_id does not belong to the selected path_id.")
    return occurrence.hole_section_id


def attribution_predicates(model, path_id: str | None, section_instance_id: str | None):
    """Match stored IDs exactly; unassigned work stays in the unfiltered view."""
    return [
        getattr(model, field) == value
        for field, value in (("path_id", path_id), ("section_instance_id", section_instance_id))
        if value is not None
    ]


def report_has_attributed_activity(org: str, path_id: str | None, section_instance_id: str | None):
    """Correlated filter that selects a daily header once, even if several lines match."""
    return select(OpsActivityBlock.id).where(
        OpsActivityBlock.organization_id == org,
        OpsActivityBlock.report_id == OpsDailyReport.id,
        OpsActivityBlock.is_deleted.is_(False),
        *attribution_predicates(OpsActivityBlock, path_id, section_instance_id),
    ).exists()


def reference(db, org):
    rigs = db.scalars(
        select(Rig).where(Rig.organization_id == org, Rig.is_deleted.is_(False)).order_by(Rig.rig_code)
    ).all()
    wells = db.scalars(
        select(Well)
        .where(Well.organization_id == org, Well.is_deleted.is_(False), Well.rig_id.in_([r.id for r in rigs]))
        .order_by(Well.well_code)
    ).all()
    return {
        "rigs": [
            {
                "id": r.id,
                "rig_code": r.rig_code,
                "rig_name": r.rig_name,
                "display_name": f"{r.rig_code} — {r.rig_name}",
            }
            for r in rigs
        ],
        "wells": [
            {
                "id": w.id,
                "rig_id": w.rig_id,
                "block_id": w.block_id,
                "well_code": w.well_code,
                "well_name": w.well_name,
                "display_name": f"{w.well_code} — {w.well_name}",
                "drilling_available": available(w, "drilling"),
                "completion_available": available(w, "completion"),
            }
            for w in wells
            if any(available(w, s) for s in ("drilling", "completion"))
        ],
        "document_types": document_types(db, org),
    }
