"""Occurrence-scoped daily baselines and versioned well history rows.

Additive forward migration on top of ``b41f7c9d2e63`` (the single head).

* **F04 — occurrence identity through approved cost baselines.**
  ``daily_cost_baseline_sections`` gains the permanent wellbore occurrence
  (``section_instance_id``) and a ``scope_key`` that makes the frozen-section
  uniqueness occurrence-aware: a PH 0–1,000 and an MH 0–3,000 using the same
  master size both survive AFE approval as separate frozen rows. Existing
  rows are backfilled with their legacy master key — never guessed from live
  configuration, because a later plan edit may already have moved the
  occurrence. The old ``(baseline_id, hole_section_id)`` constraint is
  replaced by ``(baseline_id, scope_key)``.
* **F23 — versioned rig/policy history.** ``well_rig_assignments`` and
  ``well_path_policy_history`` gain the optimistic-concurrency ``revision``
  the effective-dated close/update flows bump.

No data is rewritten: every backfill is a pure default for rows that predate
the column, and the path for databases that already applied earlier
revisions is preserved (this revision revises ``b41f7c9d2e63``).

Revision ID: c5d6e7f8a9b0
Revises: b41f7c9d2e63
Create Date: 2026-12-19 12:00:00.000000
"""
from __future__ import annotations

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "c5d6e7f8a9b0"
down_revision: Union[str, None] = "b41f7c9d2e63"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)

    # ------------------------------------------------------------------ #
    # F23: optimistic concurrency on the effective-dated history tables
    # ------------------------------------------------------------------ #
    for table in ("well_rig_assignments", "well_path_policy_history"):
        columns = {column["name"] for column in inspector.get_columns(table)}
        if "revision" not in columns:
            op.add_column(
                table,
                sa.Column("revision", sa.Integer(), nullable=False, server_default="1"),
            )

    # ------------------------------------------------------------------ #
    # F04: occurrence identity on frozen baseline sections
    # ------------------------------------------------------------------ #
    table = "daily_cost_baseline_sections"
    columns = {column["name"] for column in inspector.get_columns(table)}
    if "section_instance_id" not in columns:
        if bind.dialect.name == "postgresql":
            op.add_column(
                table,
                sa.Column("section_instance_id", sa.String(36), nullable=True),
            )
            op.create_foreign_key(
                "fk_daily_cost_baseline_sections_instance",
                table,
                "well_section_instances",
                ["section_instance_id"],
                ["id"],
                ondelete="SET NULL",
            )
            op.create_index(
                "ix_daily_cost_baseline_sections_instance",
                table,
                ["section_instance_id"],
            )
        else:
            # SQLite cannot ALTER in place: batch mode rebuilds the table so
            # the typed provenance FK travels with every legacy row unchanged.
            with op.batch_alter_table(table) as batch:
                batch.add_column(sa.Column("section_instance_id", sa.String(36), nullable=True))
                batch.create_foreign_key(
                    "fk_daily_cost_baseline_sections_instance",
                    "well_section_instances",
                    ["section_instance_id"],
                    ["id"],
                    ondelete="SET NULL",
                )
                batch.create_index(
                    "ix_daily_cost_baseline_sections_instance", ["section_instance_id"]
                )
    if "scope_key" not in columns:
        op.add_column(table, sa.Column("scope_key", sa.String(64), nullable=True))
        # Legacy rows keep exactly their old uniqueness: one frozen row per
        # master per baseline. No live-configuration guess is made here — a
        # collapsed historical baseline is surfaced for reviewed repair, not
        # re-attributed by a backfill (F04 "never invent pairings").
        bind.execute(
            sa.text(
                "UPDATE daily_cost_baseline_sections"
                " SET scope_key = 'legacy:' || hole_section_id"
                " WHERE scope_key IS NULL"
            )
        )
        with op.batch_alter_table(table) as batch:
            batch.alter_column("scope_key", existing_type=sa.String(64), nullable=False)
        existing_indexes = {index["name"] for index in inspector.get_indexes(table)}
        existing_uniques = {
            constraint["name"]
            for constraint in inspector.get_unique_constraints(table)
        }
        if "uq_daily_cost_baseline_section" in existing_uniques:
            with op.batch_alter_table(table) as batch:
                batch.drop_constraint("uq_daily_cost_baseline_section", type_="unique")
        elif "uq_daily_cost_baseline_section" in existing_indexes:
            op.drop_index(
                "uq_daily_cost_baseline_section", table_name=table
            )
        with op.batch_alter_table(table) as batch:
            batch.create_unique_constraint(
                "uq_daily_cost_baseline_section_scope", ["baseline_id", "scope_key"]
            )

    # ------------------------------------------------------------------ #
    # F04: the resolved occurrence travels on every source line as well
    # ------------------------------------------------------------------ #
    for line_table in (
        "daily_cost_service_lines",
        "daily_cost_consumable_lines",
        "daily_cost_tangible_lines",
        "daily_cost_other_expense_lines",
    ):
        line_columns = {column["name"] for column in inspector.get_columns(line_table)}
        if "section_instance_id" in line_columns:
            continue
        if bind.dialect.name == "postgresql":
            op.add_column(
                line_table,
                sa.Column("section_instance_id", sa.String(36), nullable=True),
            )
            op.create_foreign_key(
                f"fk_{line_table}_section_instance_id",
                line_table,
                "well_section_instances",
                ["section_instance_id"],
                ["id"],
                ondelete="SET NULL",
            )
            op.create_index(
                f"ix_{line_table}_section_instance_id", line_table, ["section_instance_id"]
            )
        else:
            with op.batch_alter_table(line_table) as batch:
                batch.add_column(sa.Column("section_instance_id", sa.String(36), nullable=True))
                batch.create_foreign_key(
                    f"fk_{line_table}_section_instance_id",
                    "well_section_instances",
                    ["section_instance_id"],
                    ["id"],
                    ondelete="SET NULL",
                )
                batch.create_index(
                    f"ix_{line_table}_section_instance_id", ["section_instance_id"]
                )


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    is_sqlite = bind.dialect.name == "sqlite"
    table = "daily_cost_baseline_sections"
    columns = {column["name"] for column in inspector.get_columns(table)}
    if "scope_key" in columns and is_sqlite:
        # SQLite DDL can leave a temporary table after a failed copy. Refuse
        # unrepresentable data before any changes in this revision's downgrade.
        duplicate = bind.execute(sa.text(
            "SELECT 1 FROM daily_cost_baseline_sections"
            " GROUP BY baseline_id, hole_section_id HAVING count(*) > 1 LIMIT 1"
        )).first()
        if duplicate is not None:
            raise RuntimeError(
                "Cannot downgrade c5d6e7f8a9b0: a baseline has multiple occurrences of the same hole section."
            )
        with op.batch_alter_table(table) as batch:
            batch.drop_constraint("uq_daily_cost_baseline_section_scope", type_="unique")
            batch.create_unique_constraint(
                "uq_daily_cost_baseline_section", ["baseline_id", "hole_section_id"]
            )
            batch.drop_index("ix_daily_cost_baseline_sections_instance")
            batch.drop_constraint("fk_daily_cost_baseline_sections_instance", type_="foreignkey")
            batch.drop_column("scope_key")
            batch.drop_column("section_instance_id")
    elif "scope_key" in columns:
        with op.batch_alter_table(table) as batch:
            batch.drop_constraint("uq_daily_cost_baseline_section_scope", type_="unique")
        with op.batch_alter_table(table) as batch:
            batch.create_unique_constraint(
                "uq_daily_cost_baseline_section", ["baseline_id", "hole_section_id"]
            )
        op.drop_index("ix_daily_cost_baseline_sections_instance", table_name=table)
        op.drop_constraint(
            "fk_daily_cost_baseline_sections_instance", table, type_="foreignkey"
        )
        op.drop_column(table, "scope_key")
        op.drop_column(table, "section_instance_id")
    for name in ("well_rig_assignments", "well_path_policy_history"):
        table_columns = {column["name"] for column in inspector.get_columns(name)}
        if "revision" in table_columns:
            op.drop_column(name, "revision")
    for line_table in (
        "daily_cost_service_lines",
        "daily_cost_consumable_lines",
        "daily_cost_tangible_lines",
        "daily_cost_other_expense_lines",
    ):
        line_columns = {column["name"] for column in inspector.get_columns(line_table)}
        if "section_instance_id" not in line_columns:
            continue
        if is_sqlite:
            with op.batch_alter_table(line_table) as batch:
                batch.drop_index(f"ix_{line_table}_section_instance_id")
                batch.drop_constraint(f"fk_{line_table}_section_instance_id", type_="foreignkey")
                batch.drop_column("section_instance_id")
        else:
            op.drop_index(f"ix_{line_table}_section_instance_id", table_name=line_table)
            op.drop_constraint(
                f"fk_{line_table}_section_instance_id", line_table, type_="foreignkey"
            )
            op.drop_column(line_table, "section_instance_id")
