"""Path and wellbore-occurrence identity on Operations lines and surveys.

Additive forward migration on top of ``c5d6e7f8a9b0`` (which itself follows
the single head ``b41f7c9d2e63``), preserving the path for databases that
already applied either earlier revision.

* **Section 10 — one chronological Operations history per path.**
  ``ops_activity_blocks`` gains ``path_id`` and ``section_instance_id`` so an
  activity line's work belongs to a permanent wellbore occurrence instead of
  being re-derived from the hole-section master (which recurs on every path).
  Existing rows keep NULL — never a guessed attribution; the engineer assigns
  identity on review, and split parts inherit the parent's identity.
* **Section 11 — stations bound to path, run and occurrence.**
  ``ops_surveys`` (actual stations) and ``ops_plan_survey_stations`` (planned
  stations) gain the same two references so equal-MD stations on different
  branches stay distinct and each branch's programme draws independently.

Every column is nullable with ``ON DELETE SET NULL``: purging a well never
blocks on Operations history, and the historical content itself is
preserved exactly as recorded.

Revision ID: f7a8b9c0d1e2
Revises: c5d6e7f8a9b0
Create Date: 2026-12-19 13:00:00.000000
"""
from __future__ import annotations

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "f7a8b9c0d1e2"
down_revision: Union[str, None] = "c5d6e7f8a9b0"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_TARGETS = ("ops_activity_blocks", "ops_surveys", "ops_plan_survey_stations")


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    for table in _TARGETS:
        columns = {column["name"] for column in inspector.get_columns(table)}
        for column_name in ("path_id", "section_instance_id"):
            if column_name in columns:
                continue
            if bind.dialect.name == "postgresql":
                op.add_column(table, sa.Column(column_name, sa.String(36), nullable=True))
                op.create_foreign_key(
                    f"fk_{table}_{column_name}",
                    table,
                    "well_drilling_paths" if column_name == "path_id" else "well_section_instances",
                    [column_name],
                    ["id"],
                    ondelete="SET NULL",
                )
                if column_name == "path_id":
                    op.create_index(f"ix_{table}_path_id", table, ["path_id"])
            else:
                with op.batch_alter_table(table) as batch:
                    batch.add_column(sa.Column(column_name, sa.String(36), nullable=True))
                    batch.create_foreign_key(
                        f"fk_{table}_{column_name}",
                        "well_drilling_paths" if column_name == "path_id" else "well_section_instances",
                        [column_name],
                        ["id"],
                        ondelete="SET NULL",
                    )
                    if column_name == "path_id":
                        batch.create_index(f"ix_{table}_path_id", ["path_id"])


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    for table in _TARGETS:
        columns = {column["name"] for column in inspector.get_columns(table)}
        if bind.dialect.name == "sqlite":
            if columns.isdisjoint({"path_id", "section_instance_id"}):
                continue
            with op.batch_alter_table(table) as batch:
                if "path_id" in columns:
                    batch.drop_index(f"ix_{table}_path_id")
                    batch.drop_constraint(f"fk_{table}_path_id", type_="foreignkey")
                    batch.drop_column("path_id")
                if "section_instance_id" in columns:
                    batch.drop_constraint(f"fk_{table}_section_instance_id", type_="foreignkey")
                    batch.drop_column("section_instance_id")
            continue
        if "path_id" in columns:
            op.drop_index(f"ix_{table}_path_id", table_name=table)
            op.drop_constraint(f"fk_{table}_path_id", table, type_="foreignkey")
            op.drop_column(table, "path_id")
        if "section_instance_id" in columns:
            op.drop_constraint(f"fk_{table}_section_instance_id", table, type_="foreignkey")
            op.drop_column(table, "section_instance_id")
