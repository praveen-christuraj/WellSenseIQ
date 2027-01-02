"""Schema and migration regressions for the Revision 3.1 remediation.

These tests exercise the real Alembic chain against a disposable database — not
model-generated tables — because the defects they cover (a blocked upgrade and
missing inherited columns) are invisible when the schema comes from metadata.

PostgreSQL 18.6 evidence: set ``TEST_POSTGRES_URL`` to a disposable PostgreSQL
18.6 database to run the same chain there. The assertions are dialect-neutral;
the version gate records ``SHOW server_version_num`` so certification evidence
names the server that produced it.
"""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest
import sqlalchemy as sa
from alembic.config import Config

BACKEND = Path(__file__).resolve().parents[1]
MIGRATIONS = BACKEND / "alembic" / "versions"


def _database_url() -> str:
    return os.environ.get("TEST_POSTGRES_URL") or f"sqlite:///{tempfile.mktemp(suffix='.sqlite3')}"


def _alembic(url: str, *args: str) -> subprocess.CompletedProcess:
    """Run the real Alembic CLI against an explicit database URL.

    A subprocess is used deliberately: ``alembic/env.py`` resolves the URL from
    the application settings, so this is the only way to be certain the chain
    ran against the disposable database and not the shared test one.
    """
    environment = dict(os.environ)
    environment["DATABASE_URL"] = url
    environment["SECRET_KEY"] = environment.get(
        "SECRET_KEY", "test-only-secret-do-not-deploy-12345"
    )
    result = subprocess.run(
        [sys.executable, "-m", "alembic", *args],
        cwd=str(BACKEND),
        env=environment,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    return result


def _seed_legacy_database(engine: sa.Engine) -> dict[str, str]:
    """A pre-drilling database: one ordinary well with two configured sections.

    The historical schema is used exactly as the old migrations built it, so the
    insert statements are written against that shape (no later column).
    """
    import uuid

    ids = {key: str(uuid.uuid4()) for key in (
        "org", "role", "user", "rig", "block", "well", "hole_a", "hole_b",
        "section_a", "section_b",
    )}
    with engine.begin() as conn:
        conn.execute(sa.text(
            "INSERT INTO organizations (id, slug, name, created_at)"
            " VALUES (:id, 'north', 'North Energy', CURRENT_TIMESTAMP)"
        ), {"id": ids["org"]})
        conn.execute(
            sa.text(
                "INSERT INTO roles (id, organization_id, name, description, is_owner, created_at)"
                " VALUES (:id, :org, 'Owner', '', :owner, CURRENT_TIMESTAMP)"
            ).bindparams(sa.bindparam("owner", value=True)),
            {"id": ids["role"], "org": ids["org"]},
        )
        conn.execute(
            sa.text(
                "INSERT INTO users (id, organization_id, email, full_name, password_hash,"
                " is_active, token_version, failed_logins, created_at)"
                " VALUES (:id, :org, 'owner@example.com', 'Owner', 'x', :active, 1, 0,"
                " CURRENT_TIMESTAMP)"
            ).bindparams(sa.bindparam("active", value=True)),
            {"id": ids["user"], "org": ids["org"]},
        )
        conn.execute(sa.text(
            "INSERT INTO rigs (id, organization_id, rig_code, rig_name, remarks, created_at, updated_at)"
            " VALUES (:id, :org, 'RIG-1', 'Rig One', '', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"
        ), {"id": ids["rig"], "org": ids["org"]})
        conn.execute(sa.text(
            "INSERT INTO blocks (id, organization_id, block_code, block_name, description,"
            " created_at, updated_at)"
            " VALUES (:id, :org, 'B1', 'Block 1', '', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"
        ), {"id": ids["block"], "org": ids["org"]})
        conn.execute(
            sa.text(
                "INSERT INTO wells (id, organization_id, rig_id, block_id, well_code, well_name,"
                " well_location, objective, remarks, drilling_is_deleted, drilling_purged,"
                " completion_is_deleted, completion_purged, created_at, updated_at)"
                " VALUES (:id, :org, :rig, :block, 'WELL-101', 'Well 101', 'Field A', 'Appraisal',"
                " '', :del, :purged, :del, :purged, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"
            ).bindparams(sa.bindparam("del", value=False), sa.bindparam("purged", value=False)),
            {"id": ids["well"], "org": ids["org"], "rig": ids["rig"], "block": ids["block"]},
        )
        for key, code, name in (("hole_a", "17-1/2", "Surface"), ("hole_b", "12-1/4", "Intermediate")):
            conn.execute(sa.text(
                "INSERT INTO hole_sections (id, organization_id, section_code, section_name,"
                " description, is_deleted, created_at, updated_at)"
                " VALUES (:id, :org, :code, :name, '', :deleted, CURRENT_TIMESTAMP,"
                " CURRENT_TIMESTAMP)"
            ).bindparams(sa.bindparam("deleted", value=False)),
                {"id": ids[key], "org": ids["org"], "code": code, "name": name})
        for key, hole_key, from_depth, to_depth, order in (
            ("section_a", "hole_a", 0, 1000, 0),
            ("section_b", "hole_b", 1000, 3000, 1),
        ):
            conn.execute(sa.text(
                "INSERT INTO well_sections (id, organization_id, well_id, scope, hole_section_id,"
                " from_depth, to_depth, remarks, sort_order, created_at, updated_at)"
                " VALUES (:id, :org, :well, 'drilling', :hole, :from_depth, :to_depth, '', :order,"
                " CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"
            ), {
                "id": ids[key], "org": ids["org"], "well": ids["well"], "hole": ids[hole_key],
                "from_depth": from_depth, "to_depth": to_depth, "order": order,
            })
    return ids


def test_sqlite_occurrence_downgrade_preserves_legacy_rows_and_constraints(tmp_path):
    from alembic.runtime.environment import EnvironmentContext
    from alembic.runtime.migration import MigrationContext
    from alembic.script import ScriptDirectory

    config = Config()
    config.set_main_option("script_location", str(MIGRATIONS.parent))
    script = ScriptDirectory.from_config(config)
    database = tmp_path / "occurrence-round-trip.sqlite3"
    engine = sa.create_engine(sa.URL.create("sqlite", database=str(database)))

    def migrate(target, *, downgrade=False):
        revisions = script._downgrade_revs if downgrade else script._upgrade_revs
        with engine.begin() as connection, EnvironmentContext(
            config, script, fn=lambda current, _: revisions(target, current), destination_rev=target,
        ) as env:
            # Use the scratch connection directly, not env.py or application settings.
            env.configure(connection=connection)
            with env.begin_transaction():
                env.run_migrations()
            assert MigrationContext.configure(connection).get_current_heads() == (
                script.get_current_head() if target == "head" else target,
            )
            assert connection.exec_driver_sql("PRAGMA foreign_key_check").all() == []

    try:
        migrate("f3a9c1e24b78")
        ids = _seed_legacy_database(engine)
        migrate("d91c6e3b104a")
        with engine.begin() as connection:
            connection.execute(sa.text(
                "INSERT INTO ops_plan_versions (id, organization_id, well_id, scope, version_no, label, basis, "
                "status, planned_days, prepared_by, approved_by, notes, is_deleted, created_at, updated_at, "
                "created_by, updated_by) VALUES ('plan', :org, :well, 'drilling', 1, 'Plan', 'engineer', "
                "'draft', 1, '', '', '', false, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP, '', '')"
            ), ids)
            connection.execute(sa.text(
                "INSERT INTO ops_plan_survey_stations (id, organization_id, plan_version_id, md_m, inc_deg, "
                "tool, source, source_file, source_sheet, path_id, section_instance_id) "
                "SELECT 'station', organization_id, 'plan', 125.125, 1, 'MWD', 'import', 'plan.xlsx', 'Survey', "
                "path_id, id FROM well_section_instances WHERE well_id = :well AND hole_section_id = :hole_a"
            ), ids)
            links = connection.exec_driver_sql(
                "SELECT path_id, section_instance_id FROM ops_plan_survey_stations WHERE id = 'station'"
            ).one()
            assert all(links)
            for statement in (
                "INSERT INTO afes (id, organization_id, well_id, rig_id, afe_code, afe_name, afe_type, "
                "created_at, updated_at) VALUES ('afe', :org, :well, :rig, 'AFE', 'Estimate', 'Drilling', "
                "CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)",
                "INSERT INTO daily_cost_well_rate_baselines (id, organization_id, well_id, locked_at, created_at) "
                "VALUES ('rate', :org, :well, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)",
                "INSERT INTO daily_cost_baselines (id, organization_id, well_id, afe_id, rate_baseline_id, "
                "afe_code_snapshot, afe_name_snapshot, standard_currency, locked_at, created_at) "
                "VALUES ('baseline', :org, :well, 'afe', 'rate', 'AFE', 'Estimate', 'USD', "
                "CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)",
                "INSERT INTO daily_cost_baseline_sections (id, organization_id, baseline_id, hole_section_id, "
                "section_code_snapshot, section_name_snapshot, from_depth, to_depth, scope_key) VALUES "
                "('original', :org, 'baseline', :hole_a, 'H1', 'Surface', 0, 125.125, 'fixture:original'), "
                "('repeat', :org, 'baseline', :hole_a, 'H1', 'Surface', 0, 130, 'fixture:repeat')",
            ):
                connection.execute(sa.text(statement), ids)

        migrate("c5d6e7f8a9b0", downgrade=True)
        # Two records for one legacy key cannot be represented at the parent revision.
        with pytest.raises(RuntimeError, match="multiple occurrences of the same hole section"):
            migrate("b41f7c9d2e63", downgrade=True)
        with engine.begin() as connection:
            assert MigrationContext.configure(connection).get_current_heads() == ("c5d6e7f8a9b0",)
            assert connection.exec_driver_sql(
                "SELECT id, scope_key, to_depth FROM daily_cost_baseline_sections ORDER BY id"
            ).all() == [("original", "fixture:original", 125.125), ("repeat", "fixture:repeat", 130)]
            assert {"uq_daily_cost_baseline_section_scope"} == {
                item["name"] for item in sa.inspect(connection).get_unique_constraints("daily_cost_baseline_sections")
            }
            # Remove only the synthetic conflict to exercise the representable path.
            connection.exec_driver_sql("DELETE FROM daily_cost_baseline_sections WHERE id = 'repeat'")

        migrate("b41f7c9d2e63", downgrade=True)
        with engine.connect() as connection:
            inspector = sa.inspect(connection)
            for table in ("ops_activity_blocks", "ops_surveys", "ops_plan_survey_stations"):
                assert {"path_id", "section_instance_id"}.isdisjoint(
                    column["name"] for column in inspector.get_columns(table)
                )
                assert f"ix_{table}_path_id" not in {index["name"] for index in inspector.get_indexes(table)}
            assert {"scope_key", "section_instance_id"}.isdisjoint(
                column["name"] for column in inspector.get_columns("daily_cost_baseline_sections")
            )
            unique_columns = {
                tuple(item["column_names"])
                for item in inspector.get_unique_constraints("daily_cost_baseline_sections")
            }
            assert unique_columns == {("baseline_id", "hole_section_id")}
            assert connection.exec_driver_sql(
                "SELECT id, baseline_id, to_depth FROM daily_cost_baseline_sections"
            ).all() == [("original", "baseline", 125.125)]
            assert connection.exec_driver_sql(
                "SELECT id, plan_version_id, md_m, source_file FROM ops_plan_survey_stations"
            ).all() == [("station", "plan", 125.125, "plan.xlsx")]

        migrate("head")
        migrate("head")
        with engine.connect() as connection:
            assert connection.exec_driver_sql(
                "SELECT id, md_m, path_id, section_instance_id FROM ops_plan_survey_stations"
            ).all() == [("station", 125.125, None, None)]
            inspector = sa.inspect(connection)
            assert {
                (tuple(fk["constrained_columns"]), fk["referred_table"], fk["options"]["ondelete"])
                for fk in inspector.get_foreign_keys("ops_plan_survey_stations")
            } >= {
                (("plan_version_id",), "ops_plan_versions", "CASCADE"),
                (("path_id",), "well_drilling_paths", "SET NULL"),
                (("section_instance_id",), "well_section_instances", "SET NULL"),
            }
    finally:
        engine.dispose()


@pytest.fixture(scope="module")
def migrated_database():
    url = _database_url()
    # A database stopped at the revision *before* the blocked drilling revision.
    _alembic(url, "upgrade", "f3a9c1e24b78")
    engine = sa.create_engine(url)
    ids = _seed_legacy_database(engine)
    yield url, engine, ids
    engine.dispose()


def test_f01_upgrade_reaches_one_head_and_is_idempotent(migrated_database):
    url, engine, _ids = migrated_database
    from alembic.script import ScriptDirectory

    _alembic(url, "upgrade", "head")
    _alembic(url, "upgrade", "head")  # a second run must not re-run or duplicate
    config = Config(str(BACKEND / "alembic.ini"))
    config.set_main_option("script_location", str(BACKEND / "alembic"))
    head = ScriptDirectory.from_config(config).get_current_head()
    with engine.connect() as conn:
        applied = conn.execute(sa.text("SELECT version_num FROM alembic_version")).scalar()
    assert applied == head

    # Model-only precision checks cannot detect a different type in Alembic.
    from app.core.database import Base
    import app.models  # noqa: F401

    inspector = sa.inspect(engine)
    for name, fields in {
        "daily_cost_entries": ("unplanned_services_total", "unplanned_consumables_total"),
        "daily_cost_unplanned_sections": ("from_depth", "to_depth"),
    }.items():
        actual = {column["name"]: column["type"] for column in inspector.get_columns(name)}
        for field in fields:
            model = Base.metadata.tables[name].c[field].type
            assert (actual[field].precision, actual[field].scale) == (model.precision, model.scale) == (28, 3)

    if engine.dialect.name == "postgresql":
        with engine.connect() as conn:
            version_num = conn.execute(sa.text("SHOW server_version_num")).scalar()
            print(f"server_version_num={version_num}")


def test_f01_mapping_is_recorded_and_creates_one_default_path(migrated_database):
    _url, engine, ids = migrated_database
    with engine.connect() as conn:
        batches = conn.execute(sa.text(
            "SELECT source, mapping_version, status, wells_examined, paths_created,"
            " instances_created FROM wellbore_mapping_batches"
        )).all()
        paths = conn.execute(sa.text(
            "SELECT path_type, path_code, origin FROM well_drilling_paths WHERE well_id = :well"
        ), {"well": ids["well"]}).all()
        instances = conn.execute(sa.text(
            "SELECT wb_code, hole_section_id FROM well_section_instances WHERE well_id = :well"
            " ORDER BY wb_number"
        ), {"well": ids["well"]}).all()
        sections = conn.execute(sa.text(
            "SELECT id, instance_id, path_id FROM well_sections WHERE well_id = :well"
        ), {"well": ids["well"]}).all()
    # The forward repair is recorded once and reports what it examined. This
    # fixture was already mapped by the historical revision, so the repair
    # correctly created nothing — that is the idempotency proof.
    assert len(batches) == 1
    assert batches[0].status == "completed"
    assert batches[0].wells_examined == 1
    assert batches[0].paths_created == 0
    assert batches[0].instances_created == 0
    # One default MH, one occurrence per configured section, none renumbered.
    assert [(row.path_type, row.path_code) for row in paths] == [("MH", "MH-01")]
    assert [row.wb_code for row in instances] == ["WB-001", "WB-002"]
    # Every configured row now names its occurrence and its path.
    assert all(row.instance_id and row.path_id for row in sections)
    assert len({row.instance_id for row in sections}) == 2


def test_f01_boolean_predicates_are_used_by_the_backfill():
    """The blocked upgrade compared a Boolean column to ``0``.

    PostgreSQL rejects ``boolean = integer`` outright, so the predicate is
    asserted at the source: the historical revision and the forward repair both
    use a typed Boolean test.
    """
    historical = (MIGRATIONS / "d1e2f3a4b5c6_drilling_paths_meterage_and_supplemental_rates.py").read_text()
    repair = (MIGRATIONS / "b41f7c9d2e63_remediation_r311_schema_and_evidence.py").read_text()
    for source in (historical, repair):
        assert "drilling_is_deleted = 0" not in source
        assert "drilling_purged = 0" not in source
        assert "IS NOT TRUE" in source


def test_f02_sow_scope_tables_match_the_model_and_round_trip(migrated_database):
    """Alembic-built scope tables must carry the inherited SowLineRecord columns."""
    url, engine, _ids = migrated_database
    from alembic.autogenerate import compare_metadata
    from alembic.migration import MigrationContext

    os.environ.setdefault("SECRET_KEY", "test-only-secret-do-not-deploy-12345")
    from app.core.database import Base
    import app.models  # noqa: F401  (register every mapped table)

    affected = {
        "afe_sow_service_scope_rates",
        "afe_sow_service_scope_days",
        "well_drilled_intervals",
        "well_plan_adjustment_sections",
        "wellbore_mapping_batches",
    }
    with engine.connect() as conn:
        differences = compare_metadata(MigrationContext.configure(conn), Base.metadata)
    relevant = [
        diff for diff in differences
        if any(f"'{table}'" in repr(diff) for table in affected)
    ]
    assert relevant == [], f"schema drift in affected tables: {relevant}"

    inspector = sa.inspect(engine)
    for table in ("afe_sow_service_scope_rates", "afe_sow_service_scope_days"):
        columns = {column["name"] for column in inspector.get_columns(table)}
        assert {"plan_side", "pair_key"} <= columns

    # Round-trip both child collections on the migrated schema through the ORM.
    from sqlalchemy.orm import Session

    from app.models.sow_adjustment import (
        AfeSowAdjustment,
        AfeSowServiceLine,
        AfeSowServiceScopeDays,
        AfeSowServiceScopeRate,
    )

    session = Session(engine)
    try:
        organization_id = session.execute(sa.text("SELECT id FROM organizations LIMIT 1")).scalar()
        rig_id = session.execute(sa.text("SELECT id FROM rigs LIMIT 1")).scalar()
        well_id = session.execute(sa.text("SELECT id FROM wells LIMIT 1")).scalar()
        hole_id = session.execute(sa.text("SELECT id FROM hole_sections LIMIT 1")).scalar()
        from sqlalchemy.orm import Session as OrmSession

        from app.models.afe import Afe
        from app.models.master_data import HoleSection  # noqa: F401
        from app.models.service_master import Service

        orm = OrmSession(engine)
        try:
            rig_id_row = orm.execute(sa.text("SELECT id FROM rigs LIMIT 1")).scalar()
            afe = Afe(
                organization_id=organization_id,
                rig_id=rig_id_row,
                well_id=well_id,
                afe_code="AFE-T1",
                afe_name="Schema round-trip AFE",
                configuration_scope="drilling",
                afe_type="Drilling",
                remarks="",
                status="draft",
                status_remarks="",
                status_changed_by="",
                standard_currency="USD",
            )
            orm.add(afe)
            service = Service(
                organization_id=organization_id,
                service_code="SVC-1",
                service_name="Service One",
                service_category="Drilling Services",
                provider_type="In House Services",
            )
            orm.add(service)
            orm.commit()
            afe_id = afe.id
            service_id = service.id
        finally:
            orm.close()
        adjustment = AfeSowAdjustment(
            organization_id=organization_id,
            afe_id=afe_id,
            well_id=well_id,
            rig_id=rig_id,
            configuration_scope="drilling",
            revision_number=1,
            status="draft",
            reason="Schema round-trip",
            sow_summary="",
            standard_currency="USD",
        )
        session.add(adjustment)
        session.flush()
        line = AfeSowServiceLine(
            organization_id=organization_id,
            adjustment_id=adjustment.id,
            plan_side="after",
            pair_key="s0",
            service_id=service_id,
            charging_basis="Day Rate",
            currency="USD",
            service_amount=0,
            remarks="",
        )
        line.scope_rates = [AfeSowServiceScopeRate(
            organization_id=organization_id,
            plan_side="after",
            pair_key="s0",
            hole_section_id=hole_id,
            charge_category="Operation",
            unit_rate=1250,
        )]
        line.scope_days = [AfeSowServiceScopeDays(
            organization_id=organization_id,
            plan_side="after",
            pair_key="s0",
            hole_section_id=hole_id,
            charge_category="Operation",
            quantity=8,
            quantity_unit="days",
        )]
        session.add(line)
        session.commit()

        reloaded = session.get(AfeSowServiceLine, line.id)
        assert reloaded is not None
        assert reloaded.scope_rates[0].plan_side == "after"
        assert reloaded.scope_rates[0].pair_key == "s0"
        assert reloaded.scope_rates[0].unit_rate == 1250
        assert reloaded.scope_days[0].plan_side == "after"
        assert reloaded.scope_days[0].quantity == 8
        assert reloaded.scope_days[0].quantity_unit == "days"
    finally:
        session.rollback()
        session.close()
