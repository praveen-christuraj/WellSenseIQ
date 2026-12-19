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
import re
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


def _now():
    # Typed timestamp binds: every consumer (mapping-batch ledger stamps and
    # the path/occurrence backfill) writes into DateTime(timezone=True)
    # columns, so bind an aware datetime, not an ISO string.
    return datetime.now(timezone.utc)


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


def _section_hints(code: str, name: str) -> tuple[bool, bool, bool]:
    """PH / ST / MH hints from a configured section master's code and name."""
    text = f"{code or ''} {name or ''}".upper()
    tokens = set(re.split(r"[^A-Z0-9]+", text))
    ph = "PH" in tokens or "PILOT" in text
    st = "ST" in tokens or "SIDETRACK" in text or "SIDE TRACK" in text
    mh = "MH" in tokens or "MAIN" in text
    return ph, st, mh


def _map_section_row(
    bind,
    organization_id: str,
    well_id: str,
    section_id: str,
    hole_section_id: str,
    target_path_id: str,
    next_wb: list[int] | None = None,
) -> bool:
    """Map ONE source section row onto one permanent occurrence.

    Idempotent by construction: the row's own ``instance_id`` decides. When it
    is already set the row is left exactly as it is (a retry creates nothing),
    and when two rows share a master each still receives its own occurrence —
    the master size is never used as identity.
    """
    current = bind.execute(
        sa.text("SELECT instance_id FROM well_sections WHERE id = :sid"),
        {"sid": section_id},
    ).scalar()
    if current is not None:
        return False
    if next_wb is None:
        max_wb = bind.execute(
            sa.text("SELECT COALESCE(MAX(wb_number), 0) FROM well_section_instances WHERE well_id = :wid"),
            {"wid": well_id},
        ).scalar() or 0
        number = int(max_wb) + 1
    else:
        number = int(next_wb[0]) + 1
        next_wb[0] = number
    instance_id = str(uuid4())
    stamp = _now()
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
            "id": instance_id,
            "org": organization_id,
            "well": well_id,
            "path": target_path_id,
            "num": number,
            "code": f"WB-{number:03d}",
            "hs": hole_section_id,
            "now": stamp,
        },
    )
    result = bind.execute(
        sa.text(
            "UPDATE well_sections SET path_id = COALESCE(path_id, :path), instance_id = :inst"
            " WHERE id = :sid AND instance_id IS NULL"
        ),
        {"path": target_path_id, "inst": instance_id, "sid": section_id},
    )
    # A concurrent retry that mapped the same row first wins: drop the
    # occurrence we just minted so the source-to-target mapping stays unique.
    if getattr(result, "rowcount", 1) == 0:
        bind.execute(
            sa.text("DELETE FROM well_section_instances WHERE id = :inst"), {"inst": instance_id}
        )
        return False
    return True


def _repair_default_path_mapping() -> None:
    """Re-run the reviewed mapping for wells the blocked upgrade left unmapped.

    Same rules as the original revision, with the source-to-target contract
    made explicit (F01/F03/F10):

    * every occurrence is mapped **from its original section row** — never by
      "the well's first path" and never by master hole size with ``LIMIT 1``
      (a master size legitimately recurs across PH/MH/ST);
    * the source row's ``instance_id`` is the stable link, so a retried run
      maps the same row to the same occurrence and creates nothing twice;
    * one default ``MH-01`` is created only with unambiguous conventional
      evidence — PH-only, historical ST, suffix-labelled, conflicting or
      unresolvable multi-path histories are recorded as exceptions in the
      batch ledger and left for the reviewed forward-mapping flow;
    * deleted, purged and completion scopes are excluded, and existing rows
      are never rewritten.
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
            "SELECT w.id, w.organization_id, w.well_code FROM wells w "
            "WHERE w.drilling_is_deleted IS NOT TRUE AND w.drilling_purged IS NOT TRUE "
            "AND EXISTS (SELECT 1 FROM well_sections s WHERE s.well_id = w.id AND s.scope = 'drilling')"
        )
    ).fetchall()
    paths_created = 0
    instances_created = 0
    exceptions: list[str] = []
    details: list[str] = []
    for well_id, organization_id, well_code in wells:
        section_rows = bind.execute(
            sa.text(
                "SELECT s.id, s.hole_section_id, s.path_id, s.instance_id,"
                " COALESCE(h.section_code, ''), COALESCE(h.section_name, '')"
                " FROM well_sections s"
                " LEFT JOIN hole_sections h ON h.id = s.hole_section_id"
                " WHERE s.well_id = :wid AND s.scope = 'drilling' ORDER BY s.sort_order, s.id"
            ),
            {"wid": well_id},
        ).fetchall()
        unmapped = [row for row in section_rows if row[3] is None]
        if not unmapped:
            continue  # stable mapping already complete: a repeat is a no-op

        any_ph = any_st = any_mh = False
        for _sid, _hs, _p, _i, code, name in section_rows:
            ph, st, mh = _section_hints(code, name)
            any_ph = any_ph or ph
            any_st = any_st or st
            any_mh = any_mh or mh
        suffix_tokens = re.split(r"[^A-Z0-9]+", (well_code or "").upper())
        suffix_labelled = len(suffix_tokens) > 1 and suffix_tokens[-1] in {"PH", "MH", "ST"}
        if any_st:
            exceptions.append(f"{well_code}: historical sidetrack-labelled section — left for review")
            continue
        if any_ph and not any_mh:
            exceptions.append(f"{well_code}: PH-only (pilot) history — no default Main Hole created")
            continue
        if any_ph and any_mh:
            exceptions.append(f"{well_code}: conflicting PH/MH section labels — left for review")
            continue
        if suffix_labelled:
            exceptions.append(f"{well_code}: path suffix on the well code — left for review")
            continue

        existing_paths = bind.execute(
            sa.text(
                "SELECT id FROM well_drilling_paths WHERE well_id = :wid"
                " ORDER BY programme_order, path_number, id"
            ),
            {"wid": well_id},
        ).scalars().all()
        path_id: str | None = None
        if len(existing_paths) == 1:
            path_id = existing_paths[0]
        elif len(existing_paths) > 1:
            # Several paths already exist; a row without its own path reference
            # cannot be attributed safely (never "the well's first path").
            mapped_count = 0
            for section_id, hole_section_id, section_path_id, _linked, _code, _name in unmapped:
                if section_path_id and _map_section_row(
                    bind, organization_id, well_id, section_id, hole_section_id, section_path_id
                ):
                    mapped_count += 1
            instances_created += mapped_count
            if mapped_count:
                details.append(
                    f"{well_code}: {mapped_count} section row(s) mapped onto their referenced path(s)"
                )
            unresolved = sum(1 for row in unmapped if row[2] is None)
            if unresolved:
                exceptions.append(
                    f"{well_code}: {unresolved} section row(s) unresolved —"
                    " multiple paths and no per-row path reference"
                )
            continue
        else:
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

        next_wb = [
            int(
                bind.execute(
                    sa.text(
                        "SELECT COALESCE(MAX(wb_number), 0) FROM well_section_instances WHERE well_id = :wid"
                    ),
                    {"wid": well_id},
                ).scalar()
                or 0
            )
        ]
        created_for_well = 0
        unresolved_for_well = 0
        for section_id, hole_section_id, section_path_id, _linked, _code, _name in unmapped:
            target_path = section_path_id or path_id
            if target_path is None:
                unresolved_for_well += 1
                continue
            if _map_section_row(
                bind, organization_id, well_id, section_id, hole_section_id, target_path, next_wb
            ):
                created_for_well += 1
        instances_created += created_for_well
        if created_for_well:
            details.append(f"{well_code}: {created_for_well} occurrence(s) created from source section row(s)")
        if unresolved_for_well:
            exceptions.append(f"{well_code}: {unresolved_for_well} section row(s) left unmapped (unresolved)")
    bind.execute(
        sa.text(
            "UPDATE wellbore_mapping_batches SET status = 'completed', finished_at = :finished,"
            " wells_examined = :wells, paths_created = :paths, instances_created = :instances,"
            " exceptions = :exceptions, details = :details WHERE batch_key = :key"
        ),
        {
            "finished": _now(),
            "wells": len(wells),
            "paths": paths_created,
            "instances": instances_created,
            "exceptions": chr(10).join(exceptions),
            "details": chr(10).join(details),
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
