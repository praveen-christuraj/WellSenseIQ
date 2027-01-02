"""Protect historical SOW funding and revision evidence during rollback."""

from pathlib import Path
from runpy import run_path

import pytest
import sqlalchemy as sa
from alembic.migration import MigrationContext
from alembic.operations import Operations


VERSIONS = Path(__file__).resolve().parents[1] / "alembic" / "versions"


@pytest.mark.parametrize("plan_base,sow_base", [(2, None), (None, 3)])
def test_downgrade_keeps_plan_and_sow_lineage(plan_base, sow_base):
    migration = run_path(str(VERSIONS / "f39b4ca832ae_plan_sow_link.py"))
    with sa.create_engine("sqlite://").begin() as db:
        sql = db.exec_driver_sql
        sql("CREATE TABLE well_plan_adjustments (id TEXT)")
        sql("CREATE TABLE afe_sow_adjustments (organization_id TEXT, afe_id TEXT, status TEXT)")
        with Operations.context(MigrationContext.configure(db)):
            migration["upgrade"]()
            sql("INSERT INTO well_plan_adjustments (base_plan_revision) VALUES (?)", (plan_base,))
            sql("INSERT INTO afe_sow_adjustments (base_revision) VALUES (?)", (sow_base,))
            with pytest.raises(RuntimeError, match="erase revision lineage"):
                migration["downgrade"]()
        assert sql("SELECT base_plan_revision FROM well_plan_adjustments").one() == (plan_base,)
        assert sql("SELECT base_revision FROM afe_sow_adjustments").one() == (sow_base,)


def test_downgrade_keeps_sow_funding_selection():
    migration = run_path(str(VERSIONS / "a8413f2bd970_sow_plan_coverage.py"))
    with sa.create_engine("sqlite://").begin() as db:
        sql = db.exec_driver_sql
        sql("PRAGMA foreign_keys=ON")
        sql("CREATE TABLE organizations (id TEXT PRIMARY KEY)")
        sql("CREATE TABLE afe_sow_adjustments (id TEXT PRIMARY KEY)")
        sql("CREATE TABLE afe_path_assignments (id TEXT PRIMARY KEY)")
        sql("INSERT INTO organizations VALUES ('org')")
        sql("INSERT INTO afe_sow_adjustments VALUES ('sow')")
        sql("INSERT INTO afe_path_assignments VALUES ('assignment')")
        with Operations.context(MigrationContext.configure(db)):
            migration["upgrade"]()
            selection = ("org", "sow", "pair", "assignment")
            sql("INSERT INTO afe_sow_plan_coverage "
                "(organization_id, adjustment_id, pair_key, assignment_id) VALUES (?, ?, ?, ?)", selection)
            with pytest.raises(RuntimeError, match="erase SOW funding history"):
                migration["downgrade"]()
        assert sql("SELECT organization_id, adjustment_id, pair_key, assignment_id "
                   "FROM afe_sow_plan_coverage").one() == selection
