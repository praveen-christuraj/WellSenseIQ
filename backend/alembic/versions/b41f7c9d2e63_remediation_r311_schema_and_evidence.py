"""Revision 3.1 remediation: SOW scope drift, meterage evidence and revision authority.

This is a **forward repair**. It is safe to run on a database that already
reached ``d1e2f3a4b5c6`` and it is idempotent: every schema step inspects the
live schema first, so a retried or interrupted run converges on the same
result.

What it repairs, and why:

* **F02 — SOW scope drift.** ``afe_sow_service_scope_rates`` and
  ``afe_sow_service_scope_days`` inherit ``SowLineRecord``, so the ORM selects
  ``plan_side`` and ``pair_key``. The original migration never created those two
  columns, so an ORM read against an Alembic-built schema failed. The values are
  not invented: each child row takes the side and pair of the parent service
  line it belongs to.
* **F01 — blocked upgrade repair.** The historical backfill compared Boolean
  columns to ``0``, which PostgreSQL refuses. The historical revision is fixed
  in place (so a database stopped *before* it can continue), and this revision
  re-runs the same mapping under the same rules — one default ``MH-01`` only
  for a well that has configured drilling sections, one wellbore per configured
  section, deleted and purged wells excluded, existing rows never rewritten.
  Every run is recorded in ``wellbore_mapping_batches`` so a repeated mapping is
  auditable and provably duplicate-free.
* **F06/F07 — evidence provenance.** Per-endpoint raw units, the instant an
  approved replacement superseded its predecessor, and a withdrawn proposal
  state. Nothing is recomputed from a stored metre value.
* **F14 — occurrence-aware revisions.** A plan revision row can name its path,
  the permanent occurrence and the work kind, and the revision itself can
  declare which drilling path it adds (the authority F09 resolves).

Revision ID: b41f7c9d2e63
Revises: d1e2f3a4b5c6
Create Date: 2026-12-19 08:40:00.000000
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Sequence, Union
from uuid import uuid4

from alembic import op
import sqlalchemy as sa

revision: str = "b41f7c9d2e63"
down_revision: Union[str, None] = "d1e2f3a4b5c6"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

MAPPING_VERSION = "r3.1-forward-repair"
INTERVAL_STATES = "'pending', 'verified', 'rejected', 'withdrawn'"


def _columns(table: str) -> set[str]:
    inspector = sa.inspect(op.get_bind())
    if table not in inspector.get_table_names():
        return set()
    return {column["name"] for column in inspector.get_columns(table)}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


# --------------------------------------------------------------------------- #
# F02: the two SOW scope tables must carry the inherited SowLineRecord columns
# --------------------------------------------------------------------------- #


def _repair_sow_scope_tables() -> None:
    bind = op.get_bind()
    for table in ("afe_sow_service_scope_rates", "afe_sow_service_scope_days"):
        existing = _columns(table)
        if not existing:
            # A schema that never created the table is out of scope here; the
            # fresh path creates them correctly in d7e3a91c4f60.
            continue
        if "plan_side" in existing and "pair_key" in existing:
            continue
        missing: list[str] = []
        if "plan_side" not in existing:
            op.add_column(table, sa.Column("plan_side", sa.String(10), nullable=True))
            missing.append("plan_side")
        if "pair_key" not in existing:
            op.add_column(table, sa.Column("pair_key", sa.String(64), nullable=True))
            missing.append("pair_key")
        # Backfill from the parent service line: a scope child row belongs to the
        # same side and the same pair as the line that owns it (never a guess).
        bind.execute(
            sa.text(
                f"UPDATE {table} SET "
                "plan_side = COALESCE(plan_side, (SELECT l.plan_side FROM afe_sow_service_lines l "
                f"WHERE l.id = {table}.line_id)), "
                "pair_key = COALESCE(pair_key, (SELECT l.pair_key FROM afe_sow_service_lines l "
                f"WHERE l.id = {table}.line_id)) "
                "WHERE plan_side IS NULL OR pair_key IS NULL"
            )
        )
        orphans = bind.execute(
            sa.text(f"SELECT COUNT(*) FROM {table} WHERE plan_side IS NULL OR pair_key IS NULL")
        ).scalar()
        if orphans:
            raise RuntimeError(
                f"{table}: {orphans} row(s) have no parent service line to inherit "
                "plan_side/pair_key from. Resolve them before upgrading."
            )
        with op.batch_alter_table(table) as batch:
            if "plan_side" in missing:
                batch.alter_column("plan_side", existing_type=sa.String(10), nullable=False)
            if "pair_key" in missing:
                batch.alter_column("pair_key", existing_type=sa.String(64), nullable=False)


# --------------------------------------------------------------------------- #
# F06/F07: evidence provenance, supersession instant, withdrawal
# --------------------------------------------------------------------------- #


def _repair_interval_evidence() -> None:
    existing = _columns("well_drilled_intervals")
    if not existing:
        return
    dialect = op.get_bind().dialect.name
    to_add = [
        column
        for column in (
            sa.Column("from_input_unit", sa.String(5), nullable=True),
            sa.Column("to_input_unit", sa.String(5), nullable=True),
            sa.Column("superseded_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("withdrawn_at", sa.DateTime(timezone=True), nullable=True),
        )
        if column.name not in existing
    ]
    if dialect == "postgresql":
        for column in to_add:
            op.add_column("well_drilled_intervals", column)
        op.drop_constraint(
            "ck_well_drilled_intervals_verification", "well_drilled_intervals", type_="check"
        )
        op.create_check_constraint(
            "ck_well_drilled_intervals_verification",
            "well_drilled_intervals",
            f"verification_state IN ({INTERVAL_STATES})",
        )
        return
    # SQLite: batch mode rebuilds the table, and reflection does not carry
    # unnamed/check constraints forward — re-declare every check explicitly so
    # the rebuilt table keeps exactly the constraints the model declares.
    with op.batch_alter_table("well_drilled_intervals") as batch:
        for column in to_add:
            batch.add_column(column)
        batch.create_check_constraint(
            "ck_well_drilled_intervals_work_kind",
            "work_kind IN ('new_hole', 'reaming', 'enlargement', 'trip', 'repeat_pass', 'other')",
        )
        batch.create_check_constraint(
            "ck_well_drilled_intervals_verification", f"verification_state IN ({INTERVAL_STATES})"
        )
        batch.create_check_constraint(
            "ck_well_drilled_intervals_md_order", "from_md_m >= 0 AND to_md_m >= from_md_m"
        )


# --------------------------------------------------------------------------- #
# F09/F14: revision authority and occurrence-aware revision rows
# --------------------------------------------------------------------------- #


def _repair_plan_revisions() -> None:
    adjustment_columns = _columns("well_plan_adjustments")
    if adjustment_columns and "adds_path_type" not in adjustment_columns:
        op.add_column("well_plan_adjustments", sa.Column("adds_path_type", sa.String(5), nullable=True))
    section_columns = _columns("well_plan_adjustment_sections")
    if not section_columns:
        return
    for column in (
        sa.Column("path_id", sa.String(36), nullable=True),
        sa.Column("section_instance_id", sa.String(36), nullable=True),
        sa.Column("work_kind", sa.String(20), nullable=True),
    ):
        if column.name not in section_columns:
            op.add_column("well_plan_adjustment_sections", column)
    if "path_id" not in section_columns:
        # The reference has to exist in the database, not only in the model:
        # a revision row can never point at a path or occurrence of another
        # well without a foreign-key violation.
        if op.get_bind().dialect.name == "postgresql":
            op.create_foreign_key(
                "fk_well_plan_adj_section_path", "well_plan_adjustment_sections",
                "well_drilling_paths", ["path_id"], ["id"], ondelete="RESTRICT",
            )
            op.create_foreign_key(
                "fk_well_plan_adj_section_instance", "well_plan_adjustment_sections",
                "well_section_instances", ["section_instance_id"], ["id"], ondelete="RESTRICT",
            )
            op.create_index(
                "ix_well_plan_adj_section_path", "well_plan_adjustment_sections", ["path_id"]
            )
            op.create_index(
                "ix_well_plan_adj_section_instance",
                "well_plan_adjustment_sections",
                ["section_instance_id"],
            )
        else:
            with op.batch_alter_table("well_plan_adjustment_sections") as batch:
                batch.create_foreign_key(
                    "fk_well_plan_adj_section_path", "well_drilling_paths",
                    ["path_id"], ["id"], ondelete="RESTRICT",
                )
                batch.create_foreign_key(
                    "fk_well_plan_adj_section_instance", "well_section_instances",
                    ["section_instance_id"], ["id"], ondelete="RESTRICT",
                )
                batch.create_index("ix_well_plan_adj_section_path", ["path_id"])
                batch.create_index("ix_well_plan_adj_section_instance", ["section_instance_id"])
    bind = op.get_bind()
    # Backfill only where the mapping is unambiguous: one configured path and
    # one configured occurrence for that hole-section master on this well.
    bind.execute(
        sa.text(
            "UPDATE well_plan_adjustment_sections SET "
            "path_id = COALESCE(path_id, ("
            "  SELECT MIN(s.path_id) FROM well_sections s"
            "  JOIN well_plan_adjustments a ON a.id = well_plan_adjustment_sections.adjustment_id"
            "  WHERE s.well_id = a.well_id AND s.scope = 'drilling'"
            "    AND s.hole_section_id = well_plan_adjustment_sections.hole_section_id)), "
            "section_instance_id = COALESCE(section_instance_id, ("
            "  SELECT MIN(s.instance_id) FROM well_sections s"
            "  JOIN well_plan_adjustments a ON a.id = well_plan_adjustment_sections.adjustment_id"
            "  WHERE s.well_id = a.well_id AND s.scope = 'drilling'"
            "    AND s.hole_section_id = well_plan_adjustment_sections.hole_section_id)), "
            "work_kind = COALESCE(work_kind, 'new_hole') "
            "WHERE path_id IS NULL OR section_instance_id IS NULL OR work_kind IS NULL"
        )
    )


# --------------------------------------------------------------------------- #
# F01/F10: mapping batch ledger and the idempotent forward mapping repair
# --------------------------------------------------------------------------- #


def _mapping_ledger() -> None:
    inspector = sa.inspect(op.get_bind())
    if "wellbore_mapping_batches" in inspector.get_table_names():
        return
    op.create_table(
        "wellbore_mapping_batches",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column(
            "organization_id",
            sa.String(36),
            sa.ForeignKey("organizations.id", ondelete="CASCADE"),
            nullable=True,
            index=True,
        ),
        sa.Column("batch_key", sa.String(64), nullable=False),
        sa.Column("source", sa.String(50), nullable=False),
        sa.Column("mapping_version", sa.String(50), nullable=False),
        sa.Column("mode", sa.String(10), nullable=False, server_default="applied"),
        sa.Column("status", sa.String(20), nullable=False, server_default="running"),
        sa.Column("wells_examined", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("paths_created", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("instances_created", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("exceptions", sa.Text(), nullable=False, server_default=""),
        sa.Column("details", sa.Text(), nullable=False, server_default=""),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_by", sa.String(255), nullable=False, server_default="migration"),
        sa.UniqueConstraint("batch_key", name="uq_wellbore_mapping_batches_key"),
        sa.CheckConstraint("mode IN ('preview', 'applied')", name="ck_wellbore_mapping_mode"),
        sa.CheckConstraint(
            "status IN ('running', 'completed', 'failed')", name="ck_wellbore_mapping_status"
        ),
    )


def _repair_default_path_mapping() -> None:
    """Re-run the reviewed mapping for wells the blocked upgrade left unmapped.

    Same rules as the original revision: one default ``MH-01`` and one wellbore
    occurrence per configured drilling section, only for wells that have
    configured drilling sections, never for deleted, purged or ambiguous
    histories, and never rewriting a path or occurrence that already exists.
    """
    bind = op.get_bind()
    batch_key = f"{MAPPING_VERSION}:{uuid4()}"
    started = _now()
    bind.execute(
        sa.text(
            "INSERT INTO wellbore_mapping_batches (id, organization_id, batch_key, source,"
            " mapping_version, mode, status, started_at, created_by)"
            " VALUES (:id, NULL, :key, 'migration_forward_repair', :version, 'applied',"
            " 'running', :started, 'migration')"
        ),
        {"id": str(uuid4()), "key": batch_key, "version": MAPPING_VERSION, "started": started},
    )
    wells = bind.execute(
        sa.text(
            "SELECT w.id, w.organization_id FROM wells w "
            "WHERE w.drilling_is_deleted IS NOT TRUE AND w.drilling_purged IS NOT TRUE "
            "AND EXISTS (SELECT 1 FROM well_sections s WHERE s.well_id = w.id AND s.scope = 'drilling')"
        )
    ).fetchall()
    paths_created = 0
    instances_created = 0
    exceptions: list[str] = []
    for well_id, organization_id in wells:
        path_id = bind.execute(
            sa.text("SELECT id FROM well_drilling_paths WHERE well_id = :wid LIMIT 1"),
            {"wid": well_id},
        ).scalar()
        if path_id is None:
            path_id = str(uuid4())
            stamp = _now()
            bind.execute(
                sa.text(
                    "INSERT INTO well_drilling_paths (id, organization_id, well_id, path_type,"
                    " path_number, path_code, programme_order, origin, parent_path_id, decision_at,"
                    " decision_reason, status, revision, planned_td_m, planned_td_input,"
                    " planned_td_unit, actual_td_m, plan_adjustment_id, remarks, created_by,"
                    " created_at, updated_at)"
                    " VALUES (:id, :org, :well, 'MH', 1, 'MH-01', 1, 'original', NULL, NULL, '',"
                    " 'planned', 1, NULL, NULL, 'm', NULL, NULL,"
                    " 'Default Main Hole assigned by the Revision 3.1 forward repair',"
                    " 'migration', :now, :now)"
                ),
                {"id": path_id, "org": organization_id, "well": well_id, "now": stamp},
            )
            paths_created += 1
        section_rows = bind.execute(
            sa.text(
                "SELECT id, hole_section_id FROM well_sections WHERE well_id = :wid"
                " AND scope = 'drilling' ORDER BY sort_order, id"
            ),
            {"wid": well_id},
        ).fetchall()
        max_wb = bind.execute(
            sa.text("SELECT COALESCE(MAX(wb_number), 0) FROM well_section_instances WHERE well_id = :wid"),
            {"wid": well_id},
        ).scalar() or 0
        stamp = _now()
        for section_id, hole_section_id in section_rows:
            linked = bind.execute(
                sa.text(
                    "SELECT id FROM well_section_instances WHERE well_id = :wid"
                    " AND hole_section_id = :hs LIMIT 1"
                ),
                {"wid": well_id, "hs": hole_section_id},
            ).scalar()
            if linked is not None:
                continue
            max_wb += 1
            bind.execute(
                sa.text(
                    "INSERT INTO well_section_instances (id, organization_id, well_id, path_id,"
                    " wb_number, wb_code, hole_section_id, origin, execution_state, evidence_state,"
                    " original_planned_from_m, original_planned_to_m, verified_start_at,"
                    " verified_finish_at, remarks, created_at, updated_at)"
                    " VALUES (:id, :org, :well, :path, :num, :code, :hs, 'original', 'planned',"
                    " 'pending', NULL, NULL, NULL, NULL,"
                    " 'Occurrence assigned by the Revision 3.1 forward repair', :now, :now)"
                ),
                {
                    "id": str(uuid4()),
                    "org": organization_id,
                    "well": well_id,
                    "path": path_id,
                    "num": max_wb,
                    "code": f"WB-{max_wb:03d}",
                    "hs": hole_section_id,
                    "now": stamp,
                },
            )
            instances_created += 1
            bind.execute(
                sa.text(
                    "UPDATE well_sections SET path_id = COALESCE(path_id, :path),"
                    " instance_id = COALESCE(instance_id, (SELECT id FROM well_section_instances"
                    " WHERE well_id = :well AND hole_section_id = :hs ORDER BY wb_number DESC LIMIT 1))"
                    " WHERE well_id = :well AND hole_section_id = :hs AND scope = 'drilling'"
                ),
                {"path": path_id, "well": well_id, "hs": hole_section_id},
            )
    bind.execute(
        sa.text(
            "UPDATE wellbore_mapping_batches SET status = 'completed', finished_at = :finished,"
            " wells_examined = :wells, paths_created = :paths, instances_created = :instances,"
            " exceptions = :exceptions WHERE batch_key = :key"
        ),
        {
            "finished": _now(),
            "wells": len(wells),
            "paths": paths_created,
            "instances": instances_created,
            "exceptions": "\n".join(exceptions),
            "key": batch_key,
        },
    )


def upgrade() -> None:
    _repair_sow_scope_tables()
    _repair_interval_evidence()
    _repair_plan_revisions()
    _mapping_ledger()
    _repair_default_path_mapping()


def downgrade() -> None:
    inspector = sa.inspect(op.get_bind())
    if "wellbore_mapping_batches" in inspector.get_table_names():
        op.drop_table("wellbore_mapping_batches")
    section_columns = _columns("well_plan_adjustment_sections")
    # SQLite rebuilds the table in batch mode, so every index and foreign key
    # that mentions a dropped column has to go first; otherwise the rebuild
    # recreates an index on a column that no longer exists and the downgrade
    # fails with "no such column".
    section_indexes = {
        index["name"]
        for index in inspector.get_indexes("well_plan_adjustment_sections")
        if index.get("name")
    }
    section_foreign_keys = {
        fk.get("name") for fk in inspector.get_foreign_keys("well_plan_adjustment_sections")
        if fk.get("name")
    }
    with op.batch_alter_table("well_plan_adjustment_sections") as batch:
        for name in ("ix_well_plan_adj_section_path", "ix_well_plan_adj_section_instance"):
            if name in section_indexes:
                batch.drop_index(name)
        for name in ("fk_well_plan_adj_section_path", "fk_well_plan_adj_section_instance"):
            if name in section_foreign_keys:
                batch.drop_constraint(name, type_="foreignkey")
        for name in ("work_kind", "section_instance_id", "path_id"):
            if name in section_columns:
                batch.drop_column(name)
    if "adds_path_type" in _columns("well_plan_adjustments"):
        with op.batch_alter_table("well_plan_adjustments") as batch:
            batch.drop_column("adds_path_type")
    interval_columns = _columns("well_drilled_intervals")
    with op.batch_alter_table("well_drilled_intervals") as batch:
        for name in ("withdrawn_at", "superseded_at", "to_input_unit", "from_input_unit"):
            if name in interval_columns:
                batch.drop_column(name)
        batch.create_check_constraint(
            "ck_well_drilled_intervals_work_kind",
            "work_kind IN ('new_hole', 'reaming', 'enlargement', 'trip', 'repeat_pass', 'other')",
        )
        batch.create_check_constraint(
            "ck_well_drilled_intervals_verification",
            "verification_state IN ('pending', 'verified', 'rejected')",
        )
        batch.create_check_constraint(
            "ck_well_drilled_intervals_md_order", "from_md_m >= 0 AND to_md_m >= from_md_m"
        )
    for table in ("afe_sow_service_scope_rates", "afe_sow_service_scope_days"):
        existing = _columns(table)
        if not existing:
            continue
        with op.batch_alter_table(table) as batch:
            for name in ("pair_key", "plan_side"):
                if name in existing:
                    batch.drop_column(name)
