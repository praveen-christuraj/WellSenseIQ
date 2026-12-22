"""Survey identity is explicit; source filenames and section changes are not runs."""

from collections import defaultdict

from fastapi import HTTPException
from sqlalchemy import select

from app.models.drilling_path import WellDrillingPath, WellSectionInstance


class SurveyPaths:
    def __init__(self, db, org, well_id, scope, rows):
        paths = {row.path_id for row in rows if row.path_id is not None}
        occurrences = {row.section_instance_id for row in rows if row.section_instance_id is not None}
        self.paths = {}
        self.occurrences = {}
        if scope != "drilling" or not (paths or occurrences):
            return
        if occurrences:
            self.occurrences = dict(db.execute(select(WellSectionInstance.id, WellSectionInstance.path_id).where(
                WellSectionInstance.organization_id == org, WellSectionInstance.well_id == well_id,
                WellSectionInstance.id.in_(occurrences),
            )).all())
        self.paths = dict(db.execute(select(WellDrillingPath.id, WellDrillingPath.parent_path_id).where(
            WellDrillingPath.organization_id == org, WellDrillingPath.well_id == well_id,
            WellDrillingPath.id.in_(paths | set(self.occurrences.values())),
        )).all())

    def path_for(self, row):
        """Resolve a supplied occurrence, never infer a path from depth or time."""
        path, occurrence = row.path_id, row.section_instance_id
        if occurrence is not None:
            owner = self.occurrences.get(occurrence)
            if owner is None or (path is not None and owner != path):
                raise ValueError("section_instance_id does not belong to the selected drilling well and path.")
            path = owner
        if path is not None and path not in self.paths:
            raise ValueError("path_id does not belong to this drilling well.")
        return path


def validate_batch(db, org, well_id, scope, stations):
    """Validate one source/version. Distinct occurrences on a path share MD space."""
    paths = SurveyPaths(db, org, well_id, scope, stations)
    groups = defaultdict(list)
    seen = set()
    for i, station in enumerate(stations, 1):
        try:
            path = paths.path_for(station)
        except ValueError as exc:
            raise HTTPException(422, f"Station {i}: {exc}") from exc
        md = station.md_m
        if md is not None:
            if md < 0:
                raise HTTPException(422, f"Station {i}: measured depth must be non-negative.")
            key = (path, md)
            if key in seen:
                raise HTTPException(422, f"Station {i}: duplicate MD {md} m in the same survey run.")
            seen.add(key)
        groups[path].append((i, station))
    return groups


_RECORDED_FIELDS = (
    "path_id", "section_instance_id", "station_no", "md_m", "inc_deg", "azi_deg", "tvd_m", "ns_m", "ew_m",
    "vsec_m", "dls_deg_per_30m", "tool", "source", "source_page", "confidence", "survey_at",
)


def recorded_evidence(row):
    return {field: getattr(row, field) for field in _RECORDED_FIELDS} | {"source_survey_id": row.id}


def prepare_report_surveys(db, report, stations):
    existing = {row.id: row for row in report._surveys}
    retained = set()
    merged = []
    for i, station in enumerate(stations, 1):
        if station.id is not None:
            old = existing.get(station.id)
            if old is None or station.id in retained:
                raise HTTPException(422, f"Station {i}: survey id does not identify a distinct station in this draft.")
            retained.add(station.id)
            station = station.model_copy(update={
                field: getattr(old, field) for field in ("path_id", "section_instance_id")
                if field not in station.model_fields_set
            })
        merged.append(station)
    groups = validate_batch(db, report.organization_id, report.well_id, report.scope, merged)
    return existing, retained, groups


def replace_report_surveys(db, report, prepared):
    from app.models.operations import OpsSurvey, now

    existing, retained, groups = prepared
    for old_id in existing.keys() - retained:
        existing[old_id].is_deleted = True
        existing[old_id].deleted_at = now()
    for path, group in groups.items():
        for index, station in group:
            row = existing.get(station.id)
            if row is None:
                row = OpsSurvey(organization_id=report.organization_id, report_id=report.id,
                                well_id=report.well_id, scope=report.scope)
                db.add(row)
            values = station.model_dump(exclude={"id"}) | {"path_id": path, "station_no": index}
            for field, value in values.items():
                setattr(row, field, value)
