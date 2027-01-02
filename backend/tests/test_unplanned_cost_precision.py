"""Unplanned Daily Cost storage and input precision on isolated tables."""

import os
from decimal import Decimal
from pathlib import Path
from runpy import run_path

import pytest
import sqlalchemy as sa
from alembic.migration import MigrationContext
from alembic.operations import Operations
from pydantic import ValidationError

import app.models  # noqa: F401
from app.core.database import Base
from app.schemas.daily_cost import DailyCostUnplannedSectionIn, DailyCostUnplannedSectionUpdate


@pytest.mark.parametrize("schema", [DailyCostUnplannedSectionIn, DailyCostUnplannedSectionUpdate])
def test_depth_entry_precision(schema):
    values = {"reason": "Additional interval"}
    if schema is DailyCostUnplannedSectionIn:
        values.update(well_id="well", hole_section_id="hole", scope="drilling")
    assert schema(**values).from_depth is None
    assert schema(**values, from_depth="0", to_depth="123.456").to_depth == Decimal("123.456")
    for field in ("from_depth", "to_depth"):
        for invalid in ("-0.001", "1.0001"):
            with pytest.raises(ValidationError):
                schema(**values, **{field: invalid})


def test_migration_preserves_unplanned_values_and_matches_models():
    migration = run_path(str(Path(__file__).parents[1] / "alembic/versions/b74d2c1e905f_unplanned_cost_precision.py"))
    url = os.getenv("TEST_DATABASE_URL", "sqlite://")
    postgres = sa.engine.make_url(url).get_backend_name() == "postgresql"
    engine = sa.create_engine(url if postgres else "sqlite://")
    with engine.begin() as db, Operations.context(MigrationContext.configure(db)):
        sql = db.exec_driver_sql
        if postgres:
            sql("SET LOCAL search_path TO pg_temp")
        metadata = sa.MetaData()
        prefixes = ["TEMPORARY"] if postgres else []
        sa.Table("daily_cost_entries", metadata, sa.Column("id", sa.Integer, primary_key=True),
                 sa.Column("unplanned_services_total", sa.Numeric(28, 10), nullable=False, server_default="0"),
                 sa.Column("unplanned_consumables_total", sa.Numeric(28, 10), nullable=False, server_default="0"),
                 prefixes=prefixes)
        sa.Table("daily_cost_unplanned_sections", metadata, sa.Column("id", sa.Integer, primary_key=True),
                 sa.Column("from_depth", sa.Numeric(28, 10)), sa.Column("to_depth", sa.Numeric(28, 10)),
                 prefixes=prefixes)
        metadata.create_all(db, checkfirst=False)
        sql("INSERT INTO daily_cost_entries VALUES (1, 1.1234567891, 2.0001)")
        sql("INSERT INTO daily_cost_unplanned_sections VALUES (1, 3.0001, 4.0001), (2, NULL, NULL)")
        entries = "SELECT * FROM daily_cost_entries ORDER BY id"
        sections = "SELECT * FROM daily_cost_unplanned_sections ORDER BY id"
        before = sql(entries).all(), sql(sections).all()
        with pytest.raises(RuntimeError, match="Cannot safely convert") as error:
            migration["upgrade"]()
        assert (sql(entries).all(), sql(sections).all()) == before
        for table, columns in migration["FIELDS"].items():
            for field in columns:
                assert f"{table}.{field} (1)" in str(error.value)
        sql("UPDATE daily_cost_entries SET unplanned_services_total=123.456, unplanned_consumables_total=0.001")
        sql("UPDATE daily_cost_unplanned_sections SET from_depth=0, to_depth=1234.567 WHERE id=1")
        expected = sql(entries).all(), sql(sections).all()
        migration["upgrade"]()
        assert (sql(entries).all(), sql(sections).all()) == expected
        for table, columns in migration["FIELDS"].items():
            actual = {col["name"]: col["type"] for col in sa.inspect(db).get_columns(table)}
            for field in columns:
                model = Base.metadata.tables[table].c[field].type
                assert (actual[field].precision, actual[field].scale) == (model.precision, model.scale) == (28, 3)
        sql("UPDATE daily_cost_entries SET unplanned_services_total=1000000000000000000")
        with pytest.raises(RuntimeError, match="unplanned_services_total"):
            migration["downgrade"]()
        sql("UPDATE daily_cost_entries SET unplanned_services_total=123.456")
        migration["downgrade"]()
        assert (sql(entries).all(), sql(sections).all()) == expected
