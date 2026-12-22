"""F24 core on real Alembic schema, using only test-local SQLite connections."""

from datetime import date
from pathlib import Path

import pytest
import sqlalchemy as sa
from alembic.config import Config
from alembic.runtime.environment import EnvironmentContext
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.models import Organization, Role, User
from app.models.drilling_path import WellDrillingPath, WellSectionInstance
from app.models.operations import OpsDailyReport, OpsPlanSurveyStation, OpsPlanVersion, OpsSurvey
from app.models.rig_well import Block, HoleSection, Rig, Well
from app.schemas.operations import (
    OpsPlanSurveyIn, OpsPlanSurveyOut, OpsReportRevisionOut, OpsReportSaveIn, OpsTrajectoryComparison, OpsWellPathOut,
)
from app.services.operations import plan_surveys, reports, well_path
from app.services.operations.survey_import import survey_preview

PARENT = "b2f3048dc591"
HEAD = "d91c6e3b104a"


def migrate(engine, target, *, downgrade=False):
    config = Config()
    config.set_main_option("script_location", str(Path(__file__).resolve().parents[1] / "alembic"))
    script = ScriptDirectory.from_config(config)
    assert script.get_heads() == [HEAD]
    revisions = script._downgrade_revs if downgrade else script._upgrade_revs
    with engine.begin() as connection, EnvironmentContext(
        config, script, fn=lambda current, _: revisions(target, current), destination_rev=target,
    ) as context:
        context.configure(connection=connection)
        with context.begin_transaction():
            context.run_migrations()
        assert MigrationContext.configure(connection).get_current_heads() == (target,)
        if connection.dialect.name == "sqlite":
            assert not connection.exec_driver_sql("PRAGMA foreign_key_check").all()


@pytest.fixture
def sqlite_engine(tmp_path):
    engine = sa.create_engine(sa.URL.create("sqlite", database=str(tmp_path / "surveys.sqlite3")))
    yield engine
    engine.dispose()


def seed(db):
    org = Organization(slug="survey", name="Survey Test")
    db.add(org)
    db.flush()
    role = Role(organization_id=org.id, name="Owner", is_owner=True)
    user = User(organization_id=org.id, email="engineer@example.com", full_name="Engineer", password_hash="not-used", roles=[role])
    rig = Rig(organization_id=org.id, rig_code="R1", rig_name="Rig 1")
    block = Block(organization_id=org.id, block_code="B1", block_name="Block 1")
    hole = HoleSection(organization_id=org.id, section_code="H1", section_name="Hole 1")
    db.add_all([user, rig, block, hole])
    db.flush()
    common = dict(organization_id=org.id, rig_id=rig.id, block_id=block.id,
                  well_location="North", objective="Test", config_status="configured")
    well = Well(well_code="W1", well_name="Well 1", **common)
    other = Well(well_code="W2", well_name="Well 2", **common)
    db.add_all([well, other])
    db.flush()
    ph = WellDrillingPath(organization_id=org.id, well_id=well.id, path_code="PH-01", path_type="PH", path_number=1, origin="original")
    wrong = WellDrillingPath(organization_id=org.id, well_id=other.id, path_code="PH-01", path_type="PH", path_number=1, origin="original")
    db.add_all([ph, wrong])
    db.flush()
    st = WellDrillingPath(organization_id=org.id, well_id=well.id, path_code="ST-01", path_type="ST", path_number=1,
                          origin="unplanned_field_decision", parent_path_id=ph.id)
    db.add(st)
    db.flush()
    occurrences = [WellSectionInstance(organization_id=org.id, well_id=well.id, path_id=path.id,
                                       wb_number=i, wb_code=f"WB-{i:03}", hole_section_id=hole.id, origin="original")
                   for i, path in enumerate((ph, ph, st), 1)]
    plan = OpsPlanVersion(organization_id=org.id, well_id=well.id, label="Design")
    db.add_all([plan, *occurrences])
    db.commit()
    return org.id, well, user, ph, st, wrong, occurrences, plan


@pytest.fixture
def data(sqlite_engine):
    migrate(sqlite_engine, HEAD)
    with Session(sqlite_engine, autoflush=False, expire_on_commit=False) as db:
        yield db, *seed(db)


def test_populated_migration_preserves_rows_and_enforces_both_unique_keys(sqlite_engine):
    migrate(sqlite_engine, PARENT)
    with Session(sqlite_engine) as db:
        org, well, _, ph, st, _, _, plan = seed(db)
        ids = org, plan.id, ph.id, st.id
        db.add(OpsPlanSurveyStation(id="legacy", organization_id=org, plan_version_id=plan.id,
                                    md_m=400, inc_deg=0, tool="", source="import", source_file="legacy.xlsx", source_sheet="Sheet"))
        db.add(OpsSurvey(id="legacy-actual", organization_id=org, well_id=well.id, md_m=400, source_page=7))
        db.commit()
    migrate(sqlite_engine, HEAD)
    migrate(sqlite_engine, PARENT, downgrade=True)
    migrate(sqlite_engine, HEAD)
    org, plan_id, ph_id, st_id = ids
    with Session(sqlite_engine) as db:
        old = db.get(OpsPlanSurveyStation, "legacy")
        assert (old.path_id, old.source_file, old.source_sheet) == (None, "legacy.xlsx", "Sheet")
        actual = db.get(OpsSurvey, "legacy-actual")
        assert (actual.path_id, actual.report_id, actual.source_page) == (None, None, 7)
        fields = dict(organization_id=org, plan_version_id=plan_id, md_m=400, inc_deg=0,
                      tool="", source="manual", source_file="", source_sheet="")
        db.add_all([OpsPlanSurveyStation(path_id=path, **fields) for path in [ph_id, st_id]])
        db.commit()
        for path in (None, ph_id, st_id):
            db.add(OpsPlanSurveyStation(path_id=path, **fields))
            with pytest.raises(sa.exc.IntegrityError):
                db.flush()
            db.rollback()
    with pytest.raises(RuntimeError, match="equal-depth"):
        migrate(sqlite_engine, PARENT, downgrade=True)
    migrate(sqlite_engine, HEAD)


def test_planned_same_md_separate_curves_reject_repeat_and_invalid_placement(data):
    db, org, _, user, ph, st, wrong, (ph_first, ph_next, st_first), plan = data
    stations = [
        dict(md_m=400, inc_deg=10, azi_deg=0, section_instance_id=ph_first.id, tvd_m=395, ns_m=7, ew_m=1),
        dict(md_m=400, inc_deg=30, azi_deg=90, path_id=st.id, section_instance_id=st_first.id),
        dict(md_m=410, inc_deg=10, azi_deg=0, path_id=ph.id, section_instance_id=ph_next.id),
        dict(md_m=410, inc_deg=30, azi_deg=90, path_id=st.id),
        dict(md_m=0, inc_deg=0),
    ]

    def save(rows):
        return plan_surveys.replace(db, org, plan.id, OpsPlanSurveyIn(
            expected_updated_at=plan.updated_at, stations=rows, shared_reference=True,
        ), user, None)

    saved = OpsPlanSurveyOut.model_validate(save(stations))
    assert {row.path_id for row in saved.stations if row.md_m == 400} == {ph.id, st.id}
    for bad, message in [
        (dict(md_m=400, inc_deg=0, path_id=ph.id, section_instance_id=ph_next.id, source_file="new.xlsx"), "duplicate MD"),
        (dict(md_m=425, inc_deg=0, path_id=ph.id, section_instance_id=st_first.id), "section_instance_id"),
        (dict(md_m=425, inc_deg=0, path_id=wrong.id), "path_id"),
        (dict(md_m=0, inc_deg=0), "duplicate MD"),
    ]:
        with pytest.raises(HTTPException, match=message) as error:
            save([*stations, bad])
        assert error.value.status_code == 422
    comparison = OpsTrajectoryComparison.model_validate(well_path.plan_comparison(db, plan, include_actual=False))
    assert comparison.actual_visible is False and not comparison.survey_branches
    assert [point.md_m for point in comparison.planned_trajectory.curve] == [0]
    branches = {run.path_id: run for run in comparison.planned_trajectory.branches}
    assert [point.md_m for point in branches[ph.id].curve] == [400, 410]
    assert branches[ph.id].curve[-1].ew_m == 1
    assert branches[st.id].curve == []
    assert "Unresolved tie-in" in branches[st.id].anchor_basis
    assert len(branches[st.id].stations) == 2
    stations[1].update(tvd_m=380, ns_m=70, ew_m=90)
    save(stations)
    saved = OpsPlanSurveyOut.model_validate(save(stations))
    assert len(saved.stations) == 5  # repeated full replacement is not an append
    comparison = OpsTrajectoryComparison.model_validate(well_path.plan_comparison(db, plan, include_actual=False))
    branches = {run.path_id: run for run in comparison.planned_trajectory.branches}
    assert branches[ph.id].curve[0].ew_m == 1
    assert branches[st.id].curve[0].ew_m == 90
    assert branches[st.id].curve[-1].ew_m == 95
    assert not comparison.comparable
    plan.status = "active"
    db.commit()
    with pytest.raises(HTTPException) as error:
        save([])
    assert error.value.status_code == 409


def _report(db, org, well, day, datum, **kwargs):
    report_date = date(2026, 1, day)
    start, end = reports._resolve_period(report_date, org, db)
    report = OpsDailyReport(organization_id=org, well_id=well.id, rig_id=well.rig_id, report_date=report_date,
                            datum=datum, period_start_at=start, period_end_at=end, **kwargs)
    db.add(report)
    db.commit()
    return report


def test_downgrade_refuses_signed_datum_without_snapshot_stations(data, sqlite_engine):
    db, org, well, user, *_ = data
    report = _report(db, org, well, 1, "KB", status="approved")
    reports.reopen_report(db, org, report.id, "Reviewed datum correction", user, can_amend=True)
    report.datum = "RT"
    db.commit()
    revision = OpsReportRevisionOut.model_validate(reports.list_revisions(db, org, report.id)[0])
    assert (revision.status_snapshot, revision.survey_datum_snapshot, revision.surveys) == ("approved", "KB", [])
    db.rollback()

    @sa.event.listens_for(sqlite_engine, "before_execute")
    def reject_ddl(conn, clauseelement, multiparams, params, execution_options):
        assert not isinstance(clauseelement, sa.schema.ExecutableDDLElement), "downgrade attempted DDL before refusing"

    with pytest.raises(RuntimeError, match="signed survey datum snapshots would be lost"):
        migrate(sqlite_engine, PARENT, downgrade=True)

    with sqlite_engine.connect() as connection:
        assert MigrationContext.configure(connection).get_current_heads() == (HEAD,)
        assert connection.scalar(sa.text("SELECT survey_datum_snapshot FROM ops_report_revisions")) == "KB"
        assert connection.scalar(sa.text("SELECT COUNT(*) FROM ops_report_revision_surveys")) == 0


def test_actual_branches_dls_and_reopen_keep_signed_evidence(data):
    db, org, well, user, ph, st, wrong, _, _ = data
    report = _report(db, org, well, 1, "KB", depth_end_m=410, tvd_m=390, bit_depth_m=405)

    def save(rows, **header):
        return reports.save_report(db, org, report.id, OpsReportSaveIn(report=header, surveys=rows), user)

    def branch(path, md, *, anchor=False):
        return dict(path_id=path, md_m=md, inc_deg=0, azi_deg=0, **(dict(tvd_m=380, ns_m=5, ew_m=6) if anchor else {}))

    rows = [branch(ph.id, 400, anchor=True), branch(st.id, 400, anchor=True),
            branch(ph.id, 410) | {"dls_deg_per_30m": 1}, branch(st.id, 410) | {"dls_deg_per_30m": 2}]
    for bad, message in [(branch(ph.id, 400), "duplicate MD"), (branch(wrong.id, 400), "path_id")]:
        with pytest.raises(HTTPException, match=message):
            save([*rows, bad])
    saved = save(rows)
    assert len(saved._surveys) == 4
    source = next(row for row in saved._surveys if row.path_id == st.id and row.md_m == 400)
    source.source_page = 7
    report.status = "approved"
    db.commit()
    with pytest.raises(HTTPException) as error:
        save([])
    assert error.value.status_code == 409

    # Same attributed path and depth on another report is a separate run, even with a matching datum.
    later = _report(db, org, well, 2, "KB")
    db.add(OpsSurvey(organization_id=org, well_id=well.id, report_id=later.id, path_id=ph.id, md_m=400, inc_deg=0))
    db.add_all([OpsSurvey(organization_id=org, well_id=well.id, md_m=md, inc_deg=0) for md in (0, 400)])
    db.commit()
    output = OpsWellPathOut.model_validate(well_path.well_path(db, org, well.id))
    runs = {(run.path_id, run.report_id): run for run in output.survey_branches}
    assert [(point.md_m, point.tvd_m) for point in output.curve] == [(0, 0), (400, 400)]
    for path, dls in [(ph.id, 1), (st.id, 2)]:
        run = runs[path, report.id]
        assert [(point.md_m, point.tvd_m) for point in run.curve] == [(400, 380), (410, 390)]
        assert run.intervals[0].recorded_dls_deg_per_30m == dls
    assert not runs[ph.id, later.id].curve
    assert output.position.marker_md_m == 410 and output.position.marker_tvd_basis == "report header"
    assert output.position.gap_m is None
    assert output.snapshot.status == "approved" and output.snapshot.off_bottom_m == 5

    reports.reopen_report(db, org, report.id, "Reviewed station correction", user, can_amend=True)
    save([dict(id=source.id, md_m=402, inc_deg=0, tvd_m=381)], datum="RT")
    assert source.path_id == st.id and source.source_page == 7
    revision = OpsReportRevisionOut.model_validate(reports.list_revisions(db, org, report.id)[0])
    assert revision.status_snapshot == "approved" and revision.survey_datum_snapshot == "KB"
    assert len(revision.surveys) == 4
    archived = next(row for row in revision.surveys if row.source_survey_id == source.id)
    assert (archived.path_id, archived.md_m, archived.tvd_m, archived.source_page) == (st.id, 400, 380, 7)


def test_distinct_legacy_datums_do_not_share_geometry(data):
    db, org, well, _, _, _, _, _, _ = data
    for day, datum, md in [(1, "KB", 0), (2, "KB", 100), (3, "MSL", 100)]:
        report = _report(db, org, well, day, datum)
        db.add(OpsSurvey(organization_id=org, well_id=well.id, report_id=report.id, md_m=md, inc_deg=0))
    db.commit()
    output = OpsWellPathOut.model_validate(well_path.well_path(db, org, well.id))
    assert not output.curve
    runs = {run.datum: run for run in output.survey_branches}
    assert [row.md_m for row in runs["KB"].curve] == [0, 100]
    assert not runs["MSL"].curve
    assert runs["MSL"].stations[0].md_m == 100


def test_preview_explicit_mixed_units_and_ambiguous_reference():
    preview = survey_preview("survey.csv", b"MD (ft),INC,AZI,TVD (m),N/S (ft),E/W (m)\n1000,15,90,300,10,42\n")
    row = preview["stations"][0]
    assert (row["md_m"], row["tvd_m"], row["ns_m"], row["ew_m"]) == ("304.800", "300.000", "3.048", "42.000")
    with pytest.raises(ValueError, match="Ambiguous survey columns: AZI"):
        survey_preview("ambiguous.csv", b"MD (m),INC,Grid Azimuth,Mag Azimuth\n100,15,90,80\n")
    with pytest.raises(ValueError, match="explicit unit"):
        survey_preview("unknown.csv", b"MD (ft),INC,TVD (m),N/S\n1000,15,300,5\n")
