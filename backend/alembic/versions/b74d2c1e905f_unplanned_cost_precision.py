"""Align unplanned Daily Cost totals and metre inputs without rounding history."""

from decimal import Decimal

import sqlalchemy as sa
from alembic import op

revision = "b74d2c1e905f"
down_revision = "a8413f2bd970"
branch_labels = depends_on = None

FIELDS = {
    "daily_cost_entries": ("unplanned_services_total", "unplanned_consumables_total"),
    "daily_cost_unplanned_sections": ("from_depth", "to_depth"),
}


def _preflight(db, scale):
    limit = 10 ** (28 - scale)
    conflicts = []
    for name, fields in FIELDS.items():
        table = sa.table(name, *(sa.column(field) for field in fields))
        if db.dialect.name == "postgresql":
            # Keep PostgreSQL NUMERIC comparisons exact, including the 25-digit
            # integer bound. A downgrade restores only 18 integer places.
            counts = db.execute(sa.select(*(
                sa.func.count().filter(sa.or_(
                    column != sa.func.trunc(column, scale),
                    sa.func.abs(column) >= sa.literal(Decimal(limit), type_=sa.Numeric()),
                )) for column in table.c
            ))).one()
        else:
            # SQLite round() converts to binary floating point. Compare the
            # stored decimal representation without applying a rounding rule.
            counts = [0, 0]
            for row in db.execute(sa.select(table)):
                for index, raw in enumerate(row):
                    if raw is None:
                        continue
                    value = Decimal(str(raw))
                    if not value.is_finite() or abs(value) >= limit or value != value.quantize(Decimal(1).scaleb(-scale)):
                        counts[index] += 1
        conflicts.extend(f"{name}.{field} ({count})" for field, count in zip(fields, counts) if count)
    if conflicts:
        raise RuntimeError(
            f"Cannot safely convert to NUMERIC(28, {scale}). Review affected values before retrying: "
            + ", ".join(conflicts)
        )


def _convert(old_scale, new_scale):
    db = op.get_bind()
    if db.dialect.name == "postgresql":
        # Prevent concurrent edits between validation and the type changes.
        db.exec_driver_sql("LOCK TABLE daily_cost_entries, daily_cost_unplanned_sections IN ACCESS EXCLUSIVE MODE")
    elif db.dialect.name == "sqlite":
        # Batch recreation drops the source table. Never cascade into child rows.
        if db.exec_driver_sql("PRAGMA foreign_keys").scalar():
            raise RuntimeError("Use the isolated SQLite Alembic connection with foreign keys disabled for batch rebuilds.")
        if not db.connection.driver_connection.in_transaction:
            db.exec_driver_sql("BEGIN IMMEDIATE")
    _preflight(db, new_scale)
    for name, fields in FIELDS.items():
        with op.batch_alter_table(name) as batch:
            for field in fields:
                batch.alter_column(field, existing_type=sa.Numeric(28, old_scale), type_=sa.Numeric(28, new_scale))


def upgrade():
    _convert(10, 3)


def downgrade():
    _convert(3, 10)
