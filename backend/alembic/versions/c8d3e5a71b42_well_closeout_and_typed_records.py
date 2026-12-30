"""Well lifecycle history/closeout RBAC and typed Backdated Records cells.

Additive only: existing datasets, rows, JSON values, IDs, links, imports and
report references are preserved. New typed cells are backfilled from the
legacy JSON store in bounded batches; the legacy column stays as a read
fallback during rollout. Existing completed scopes stay locked immediately
and gain a labelled ``legacy_baseline`` history row plus an observed closeout
(no actor or sign-off is invented). New permissions are seeded and granted to
owner roles only — no silent grants to editors.

Downgrade removes the new tables/columns/permissions and leaves every legacy
row and value untouched. Typed cells written after upgrade cannot round-trip
into the legacy JSON shapes beyond float precision, so the documented
rollback prefers keeping this schema (see the implementation report).
"""
import json
from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation
from uuid import uuid4

import sqlalchemy as sa
from alembic import op

revision = "c8d3e5a71b42"
down_revision = "b53a78f42e1d"
branch_labels = depends_on = None

RIG_WELL_PERMISSIONS = {
    "rig-well:start": "Start a well scope (mark Active)",
    "rig-well:final-review": "Send a well scope to Final review",
    "rig-well:complete": "Mark a well scope Completed (financial sign-off)",
    "rig-well:reactivate": "Return a well scope from Final review to Active",
    "rig-well:reopen": "Reopen a Completed well scope to Final review",
}
CUSTOM_DATA_PERMISSIONS = {
    "custom-data:schema": "Manage Backdated Records dataset schema",
    "custom-data:replace": "Replace all rows of a Backdated Records dataset",
    "custom-data:publish-reporting": "Publish a Backdated Records reporting contract",
}
BATCH = 500


def _provision(db):
    now = datetime.now(timezone.utc)
    for org in db.execute(sa.text("SELECT id FROM organizations")).scalars().all():
        for key, description in {**RIG_WELL_PERMISSIONS, **CUSTOM_DATA_PERMISSIONS}.items():
            pid = db.scalar(
                sa.text("SELECT id FROM permissions WHERE organization_id=:org AND key=:key"),
                {"org": org, "key": key},
            )
            if not pid:
                pid = str(uuid4())
                db.execute(
                    sa.text(
                        "INSERT INTO permissions (id, organization_id, key, description, created_at)"
                        " VALUES (:pid, :org, :key, :description, :now)"
                    ),
                    dict(pid=pid, org=org, key=key, description=description, now=now),
                )
            db.execute(
                sa.text("""
                    INSERT INTO role_permissions (role_id, permission_id)
                    SELECT r.id, :pid FROM roles r WHERE r.organization_id=:org AND r.is_owner
                    AND NOT EXISTS (SELECT 1 FROM role_permissions rp
                                    WHERE rp.role_id=r.id AND rp.permission_id=:pid)
                """),
                {"org": org, "pid": pid},
            )


def _cell_values(column_type, raw):
    """Return the typed-cell kwargs for one legacy JSON value (migration-local)."""
    if raw is None:
        return None
    try:
        if column_type == "number":
            if isinstance(raw, bool):
                return None
            value = raw if isinstance(raw, Decimal) else Decimal(str(raw).strip().replace(",", ""))
            return {"numeric_value": value.quantize(Decimal("0.00000001"))}
        if column_type == "date":
            parsed = raw if isinstance(raw, date) else date.fromisoformat(str(raw)[:10])
            return {"date_value": parsed}
        if column_type == "datetime":
            if isinstance(raw, datetime):
                parsed = raw
            else:
                parsed = datetime.fromisoformat(str(raw).strip().replace(" ", "T"))
            if parsed.tzinfo is None:
                parsed = parsed.replace(tzinfo=timezone.utc)
            return {"datetime_value": parsed}
        if column_type == "boolean":
            return {"boolean_value": bool(raw)}
    except (InvalidOperation, ValueError, TypeError):
        return None
    text_value = str(raw)
    if len(text_value) > 2000:
        text_value = text_value[:2000]
    return {"text_value": text_value}


def _business_key(columns, data):
    parts = []
    for column in columns:
        if not column["is_key"]:
            continue
        value = data.get(column["key"])
        if value in (None, ""):
            return None
        kind = column["data_type"]
        if kind in ("text", "select"):
            rendered = " ".join(str(value).split()).lower()
        elif kind == "number":
            rendered = format(Decimal(str(value)).normalize(), "f") if not isinstance(value, bool) else str(value)
        else:
            rendered = str(value)
        parts.append(f"{len(rendered)}:{rendered}")
    key = "|".join(parts)
    return key if parts and len(key) <= 512 else None


CELLS = sa.table(
    "custom_dataset_cells",
    sa.column("id"), sa.column("organization_id"), sa.column("dataset_id"),
    sa.column("row_id"), sa.column("column_id"), sa.column("column_key"),
    sa.column("text_value", sa.String(2000)), sa.column("numeric_value", sa.Numeric(28, 8)),
    sa.column("date_value", sa.Date()), sa.column("datetime_value", sa.DateTime(timezone=True)),
    sa.column("boolean_value", sa.Boolean()), sa.column("option_id"),
)
ROWS_T = sa.table(
    "custom_dataset_rows",
    sa.column("id"), sa.column("cells_migrated", sa.Boolean()),
    sa.column("business_key"), sa.column("record_date", sa.Date()), sa.column("schema_version"),
)


def _backfill_cells(db):
    columns_by_dataset = {}
    for row in db.execute(sa.text(
        "SELECT id, dataset_id, organization_id, key, data_type, is_key FROM custom_dataset_columns ORDER BY dataset_id, position"
    )).mappings():
        columns_by_dataset.setdefault(row["dataset_id"], []).append(dict(row))

    offset = 0
    while True:
        rows = list(db.execute(sa.text(
            "SELECT id, organization_id, dataset_id, data, is_deleted, schema_version"
            " FROM custom_dataset_rows ORDER BY id LIMIT :limit OFFSET :offset"
        ), {"limit": BATCH, "offset": offset}).mappings())
        if not rows:
            break
        offset += len(rows)
        for row in rows:
            data = row["data"] or {}
            if isinstance(data, str):
                try:
                    data = json.loads(data)
                except ValueError:
                    data = {}
            if not isinstance(data, dict):
                data = {}
            columns = columns_by_dataset.get(row["dataset_id"], [])
            by_key = {column["key"]: column for column in columns}
            record_date = None
            record_column = next((c for c in columns if c.get("is_record_date")), None)
            for key, value in data.items():
                column = by_key.get(key)
                if column is None or value in (None, ""):
                    continue
                # An intentional empty string on a text column is a real value.
                if value == "" and column["data_type"] not in ("text", "select"):
                    continue
                typed = _cell_values(column["data_type"], value)
                if typed is None:
                    continue
                db.execute(CELLS.insert().values(
                    id=str(uuid4()), organization_id=row["organization_id"], dataset_id=row["dataset_id"],
                    row_id=row["id"], column_id=column["id"], column_key=key,
                    text_value=typed.get("text_value"), numeric_value=typed.get("numeric_value"),
                    date_value=typed.get("date_value"), datetime_value=typed.get("datetime_value"),
                    boolean_value=typed.get("boolean_value"), option_id=None,
                ))
                if record_column is not None and column["id"] == record_column["id"]:
                    dv = typed.get("date_value")
                    if dv is not None:
                        record_date = dv
                    elif typed.get("datetime_value") is not None:
                        record_date = typed["datetime_value"].date()
            # Select options were backfilled into their own table; link cells.
            for key, value in data.items():
                column = by_key.get(key)
                if column is None or column["data_type"] != "select" or value in (None, ""):
                    continue
                option_id = db.scalar(sa.text(
                    "SELECT id FROM custom_dataset_options WHERE column_id=:c AND value=:v"
                ), {"c": column["id"], "v": str(value)})
                if option_id:
                    db.execute(sa.text(
                        "UPDATE custom_dataset_cells SET option_id=:oid WHERE row_id=:r AND column_id=:c"
                    ), {"oid": option_id, "r": row["id"], "c": column["id"]})
            key = _business_key(columns, data)
            db.execute(ROWS_T.update().where(ROWS_T.c.id == row["id"]).values(
                cells_migrated=True, business_key=key, record_date=record_date,
                schema_version=row["schema_version"] or 1,
            ))


def _backfill_options(db):
    for column in db.execute(sa.text(
        "SELECT id, organization_id, dataset_id, options FROM custom_dataset_columns"
    )).mappings():
        values = [line.strip() for line in str(column["options"] or "").splitlines() if line.strip()]
        for position, value in enumerate(values):
            db.execute(sa.text("""
                INSERT INTO custom_dataset_options
                    (id, organization_id, dataset_id, column_id, value, label, position, is_retired, created_at, updated_at)
                VALUES (:id, :org, :dataset, :column, :value, :value, :pos, false, :now, :now)
            """), {"id": str(uuid4()), "org": column["organization_id"], "dataset": column["dataset_id"],
                   "column": column["id"], "value": value[:500], "pos": position,
                   "now": datetime.now(timezone.utc)})


def _backfill_lifecycle(db):
    now = datetime.now(timezone.utc)
    wells = list(db.execute(sa.text("""
        SELECT id, organization_id, well_code, status, config_status,
               completion_status, completion_config_status FROM wells
    """)).mappings())
    for well in wells:
        for scope, status_col, plan_col in (
            ("drilling", "status", "config_status"),
            ("completion", "completion_status", "completion_config_status"),
        ):
            status, plan = well[status_col], well[plan_col]
            if status in ("final_review", "completed"):
                db.execute(sa.text("""
                    INSERT INTO well_lifecycle_transitions
                        (id, organization_id, well_id, scope, sequence, action, direction, event_kind,
                         status_before, status_after, plan_before, plan_after, actor_user_id, actor_name,
                         reason, request_id, closeout_revision, created_at)
                    VALUES (:id, :org, :well, :scope, 1, 'observed', 'baseline', 'legacy_baseline',
                            '', :after, '', :plan, NULL, '', :reason, '', NULL, :now)
                """), {"id": str(uuid4()), "org": well["organization_id"], "well": well["id"], "scope": scope,
                       "after": status, "plan": plan,
                       "reason": "Observed baseline migrated from pre-history records; actor and time unknown.",
                       "now": now})
            if status == "completed":
                totals = list(db.execute(sa.text("""
                    SELECT e.standard_currency AS currency,
                           SUM(e.total_cost) AS total, SUM(e.services_total) AS services,
                           SUM(e.consumables_total) AS consumables, SUM(e.tangibles_total) AS tangibles,
                           SUM(e.other_expenses_total) AS other, COUNT(*) AS sheets,
                           MAX(e.updated_at) AS max_updated
                    FROM daily_cost_entries e JOIN afes a ON a.id = e.afe_id
                    WHERE e.organization_id=:org AND e.well_id=:well AND a.configuration_scope=:scope
                      AND e.is_deleted = false AND e.status = 'submitted'
                    GROUP BY e.standard_currency
                """), {"org": well["organization_id"], "well": well["id"], "scope": scope}).mappings())
                baselines = db.execute(sa.text("""
                    SELECT SUM(b.total_amount) AS afe_total, SUM(b.tangibles_total) AS tangible_planned
                    FROM daily_cost_baselines b JOIN afes a ON a.id = b.afe_id
                    WHERE b.organization_id=:org AND b.well_id=:well AND a.configuration_scope=:scope
                """), {"org": well["organization_id"], "well": well["id"], "scope": scope}).mappings().first()
                currencies = totals or [{"currency": "", "total": None, "services": None,
                                         "consumables": None, "tangibles": None, "other": None,
                                         "sheets": 0, "max_updated": None}]
                for currency_row in currencies:
                    booked = currency_row["tangibles"]
                    planned = baselines["tangible_planned"] if baselines else None
                    db.execute(sa.text("""
                        INSERT INTO well_closeouts
                            (id, organization_id, well_id, scope, revision, currency, afe_total, actual_total,
                             services_total, consumables_total, tangibles_total, other_expenses_total,
                             tangible_planned, tangible_booked, tangible_remaining, tangible_acknowledged,
                             submitted_sheet_count, source_max_entry_updated_at, source_revision_ref,
                             effective_afe_basis, evidence_status, approver_user_id, approver_name,
                             transition_id, created_at)
                        VALUES (:id, :org, :well, :scope, 1, :currency, :afe, :total, :services, :consumables,
                                :tangibles, :other, :tplanned, :tbooked, :tremaining, false, :sheets,
                                :max_updated, 'legacy-observed', 'locked AFE baseline total',
                                'legacy_observed', NULL, '', NULL, :now)
                    """), {
                        "id": str(uuid4()), "org": well["organization_id"], "well": well["id"], "scope": scope,
                        "currency": currency_row["currency"] or "", "afe": baselines["afe_total"] if baselines else None,
                        "total": currency_row["total"], "services": currency_row["services"],
                        "consumables": currency_row["consumables"], "tangibles": currency_row["tangibles"],
                        "other": currency_row["other"], "tplanned": planned, "tbooked": booked,
                        "tremaining": (planned - booked) if (planned is not None and booked is not None) else None,
                        "sheets": int(currency_row["sheets"] or 0), "max_updated": currency_row["max_updated"],
                        "now": now,
                    })


def upgrade():
    bind = op.get_bind()
    # --- wells: lifecycle revision -----------------------------------------
    op.add_column("wells", sa.Column("lifecycle_revision", sa.Integer(), server_default="1", nullable=False))

    # --- lifecycle history + closeouts --------------------------------------
    op.create_table(
        "well_lifecycle_transitions",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("organization_id", sa.String(36), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("well_id", sa.String(36), sa.ForeignKey("wells.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("scope", sa.String(20), nullable=False),
        sa.Column("sequence", sa.Integer(), nullable=False),
        sa.Column("action", sa.String(30), nullable=False),
        sa.Column("direction", sa.String(10), nullable=False),
        sa.Column("event_kind", sa.String(20), server_default="transition", nullable=False),
        sa.Column("status_before", sa.String(20), server_default="", nullable=False),
        sa.Column("status_after", sa.String(20), nullable=False),
        sa.Column("plan_before", sa.String(20), server_default="", nullable=False),
        sa.Column("plan_after", sa.String(20), nullable=False),
        sa.Column("actor_user_id", sa.String(36), nullable=True),
        sa.Column("actor_name", sa.String(200), server_default="", nullable=False),
        sa.Column("reason", sa.String(500), server_default="", nullable=False),
        sa.Column("request_id", sa.String(80), server_default="", nullable=False),
        sa.Column("closeout_revision", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("organization_id", "well_id", "scope", "sequence", name="uq_well_lifecycle_transitions_sequence"),
        sa.CheckConstraint("scope IN ('drilling', 'completion')", name="ck_well_lifecycle_transitions_scope"),
        sa.CheckConstraint("direction IN ('forward', 'rollback', 'baseline')", name="ck_well_lifecycle_transitions_direction"),
    )
    op.create_index("ix_well_lifecycle_transitions_well_time", "well_lifecycle_transitions",
                    ["organization_id", "well_id", "scope", "created_at"])

    op.create_table(
        "well_closeouts",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("organization_id", sa.String(36), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("well_id", sa.String(36), sa.ForeignKey("wells.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("scope", sa.String(20), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("currency", sa.String(10), server_default="", nullable=False),
        sa.Column("afe_total", sa.Numeric(28, 3), nullable=True),
        sa.Column("actual_total", sa.Numeric(28, 3), nullable=True),
        sa.Column("services_total", sa.Numeric(28, 3), nullable=True),
        sa.Column("consumables_total", sa.Numeric(28, 3), nullable=True),
        sa.Column("tangibles_total", sa.Numeric(28, 3), nullable=True),
        sa.Column("other_expenses_total", sa.Numeric(28, 3), nullable=True),
        sa.Column("tangible_planned", sa.Numeric(28, 3), nullable=True),
        sa.Column("tangible_booked", sa.Numeric(28, 3), nullable=True),
        sa.Column("tangible_remaining", sa.Numeric(28, 3), nullable=True),
        sa.Column("tangible_acknowledged", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column("submitted_sheet_count", sa.Integer(), server_default="0", nullable=False),
        sa.Column("source_max_entry_updated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("source_revision_ref", sa.String(200), server_default="", nullable=False),
        sa.Column("effective_afe_basis", sa.String(200), server_default="", nullable=False),
        sa.Column("evidence_status", sa.String(20), server_default="recorded", nullable=False),
        sa.Column("approver_user_id", sa.String(36), nullable=True),
        sa.Column("approver_name", sa.String(200), server_default="", nullable=False),
        sa.Column("transition_id", sa.String(36), sa.ForeignKey("well_lifecycle_transitions.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("organization_id", "well_id", "scope", "revision", "currency", name="uq_well_closeouts_revision"),
        sa.CheckConstraint("scope IN ('drilling', 'completion')", name="ck_well_closeouts_scope"),
    )
    op.create_index("ix_well_closeouts_well", "well_closeouts", ["organization_id", "well_id", "scope"])

    # --- custom datasets: access + reporting contract ------------------------
    op.add_column("custom_datasets", sa.Column("access_mode", sa.String(20), server_default="workspace", nullable=False))
    op.add_column("custom_datasets", sa.Column("created_by_user_id", sa.String(36), nullable=True))
    op.add_column("custom_datasets", sa.Column("reporting_status", sa.String(20), server_default="draft", nullable=False))
    op.add_column("custom_datasets", sa.Column("reporting_published_schema_version", sa.Integer(), nullable=True))
    op.add_column("custom_datasets", sa.Column("reporting_published_at", sa.DateTime(timezone=True), nullable=True))

    # --- custom columns: typed semantics -------------------------------------
    with op.batch_alter_table("custom_dataset_columns") as batch:
        batch.add_column(sa.Column("unit", sa.String(40), server_default="", nullable=False))
        batch.add_column(sa.Column("currency", sa.String(10), server_default="", nullable=False))
        batch.add_column(sa.Column("semantic", sa.String(20), server_default="", nullable=False))
        batch.add_column(sa.Column("min_value", sa.Numeric(28, 8), nullable=True))
        batch.add_column(sa.Column("max_value", sa.Numeric(28, 8), nullable=True))
        batch.add_column(sa.Column("is_record_date", sa.Boolean(), server_default=sa.false(), nullable=False))
        batch.create_check_constraint(
            "ck_custom_dataset_columns_semantic",
            "semantic IN ('', 'integer', 'quantity', 'percentage', 'money', 'code')",
        )

    # --- custom rows: revision + typed-store state ---------------------------
    op.add_column("custom_dataset_rows", sa.Column("cells_migrated", sa.Boolean(), server_default=sa.false(), nullable=False))
    op.add_column("custom_dataset_rows", sa.Column("revision", sa.Integer(), server_default="1", nullable=False))
    op.add_column("custom_dataset_rows", sa.Column("schema_version", sa.Integer(), server_default="1", nullable=False))
    op.add_column("custom_dataset_rows", sa.Column("source_file_row", sa.Integer(), nullable=True))
    op.add_column("custom_dataset_rows", sa.Column("record_date", sa.Date(), nullable=True))
    op.add_column("custom_dataset_rows", sa.Column("business_key", sa.String(512), nullable=True))
    op.create_index("ix_custom_dataset_rows_record_date", "custom_dataset_rows",
                    ["organization_id", "dataset_id", "record_date"])

    # --- imports: counts + idempotency ---------------------------------------
    for name in ("inserted_rows", "updated_rows", "unchanged_rows", "conflict_rows", "deleted_rows", "unmatched_rows"):
        op.add_column("custom_dataset_imports", sa.Column(name, sa.Integer(), server_default="0", nullable=False))
    op.add_column("custom_dataset_imports", sa.Column("idempotency_key", sa.String(120), nullable=True))
    op.add_column("custom_dataset_imports", sa.Column("payload_fingerprint", sa.String(64), server_default="", nullable=False))
    op.add_column("custom_dataset_imports", sa.Column("preview_expires_at", sa.DateTime(timezone=True), nullable=True))
    op.create_index(
        "uq_custom_dataset_imports_idempotency", "custom_dataset_imports",
        ["organization_id", "idempotency_key"], unique=True,
        postgresql_where=sa.text("idempotency_key IS NOT NULL"),
        sqlite_where=sa.text("idempotency_key IS NOT NULL"),
    )

    # --- options / cells / grants / schema revisions -------------------------
    op.create_table(
        "custom_dataset_options",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("organization_id", sa.String(36), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("dataset_id", sa.String(36), sa.ForeignKey("custom_datasets.id", ondelete="CASCADE"), nullable=False),
        sa.Column("column_id", sa.String(36), sa.ForeignKey("custom_dataset_columns.id", ondelete="CASCADE"), nullable=False),
        sa.Column("value", sa.String(500), nullable=False),
        sa.Column("label", sa.String(500), server_default="", nullable=False),
        sa.Column("position", sa.Integer(), server_default="0", nullable=False),
        sa.Column("is_retired", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("column_id", "value", name="uq_custom_dataset_options_value"),
    )
    op.create_index("ix_custom_dataset_options_column", "custom_dataset_options",
                    ["dataset_id", "column_id", "position"])

    op.create_table(
        "custom_dataset_cells",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("organization_id", sa.String(36), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("dataset_id", sa.String(36), sa.ForeignKey("custom_datasets.id", ondelete="CASCADE"), nullable=False),
        sa.Column("row_id", sa.String(36), sa.ForeignKey("custom_dataset_rows.id", ondelete="CASCADE"), nullable=False),
        sa.Column("column_id", sa.String(36), sa.ForeignKey("custom_dataset_columns.id", ondelete="CASCADE"), nullable=False),
        sa.Column("column_key", sa.String(60), nullable=False),
        sa.Column("text_value", sa.String(2000), nullable=True),
        sa.Column("numeric_value", sa.Numeric(28, 8), nullable=True),
        sa.Column("date_value", sa.Date(), nullable=True),
        sa.Column("datetime_value", sa.DateTime(timezone=True), nullable=True),
        sa.Column("boolean_value", sa.Boolean(), nullable=True),
        sa.Column("option_id", sa.String(36), sa.ForeignKey("custom_dataset_options.id", ondelete="SET NULL"), nullable=True),
        sa.UniqueConstraint("row_id", "column_id", name="uq_custom_dataset_cells_row_column"),
        sa.CheckConstraint(
            "(CASE WHEN text_value IS NOT NULL THEN 1 ELSE 0 END"
            " + CASE WHEN numeric_value IS NOT NULL THEN 1 ELSE 0 END"
            " + CASE WHEN date_value IS NOT NULL THEN 1 ELSE 0 END"
            " + CASE WHEN datetime_value IS NOT NULL THEN 1 ELSE 0 END"
            " + CASE WHEN boolean_value IS NOT NULL THEN 1 ELSE 0 END) = 1",
            name="ck_custom_dataset_cells_one_value",
        ),
    )
    op.create_index("ix_custom_dataset_cells_column_row", "custom_dataset_cells",
                    ["organization_id", "dataset_id", "column_id", "row_id"])
    op.create_index("ix_custom_dataset_cells_numeric", "custom_dataset_cells",
                    ["organization_id", "dataset_id", "column_id", "numeric_value", "row_id"])
    op.create_index("ix_custom_dataset_cells_date", "custom_dataset_cells",
                    ["organization_id", "dataset_id", "column_id", "date_value", "row_id"])
    op.create_index("ix_custom_dataset_cells_text", "custom_dataset_cells",
                    ["organization_id", "dataset_id", "column_id", "text_value", "row_id"])
    op.create_index("ix_custom_dataset_cells_bool", "custom_dataset_cells",
                    ["organization_id", "dataset_id", "column_id", "boolean_value", "row_id"])

    op.create_table(
        "custom_dataset_grants",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("organization_id", sa.String(36), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("dataset_id", sa.String(36), sa.ForeignKey("custom_datasets.id", ondelete="CASCADE"), nullable=False),
        sa.Column("user_id", sa.String(36), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=True),
        sa.Column("role_id", sa.String(36), sa.ForeignKey("roles.id", ondelete="CASCADE"), nullable=True),
        sa.Column("level", sa.String(10), server_default="read", nullable=False),
        sa.Column("created_by", sa.String(120), server_default="", nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("organization_id", "dataset_id", "user_id", name="uq_custom_dataset_grants_user"),
        sa.UniqueConstraint("organization_id", "dataset_id", "role_id", name="uq_custom_dataset_grants_role"),
        sa.CheckConstraint("level IN ('read', 'write')", name="ck_custom_dataset_grants_level"),
    )
    op.create_index("ix_custom_dataset_grants_dataset", "custom_dataset_grants", ["dataset_id"])

    op.create_table(
        "custom_dataset_schema_revisions",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("organization_id", sa.String(36), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("dataset_id", sa.String(36), sa.ForeignKey("custom_datasets.id", ondelete="CASCADE"), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("author", sa.String(200), server_default="", nullable=False),
        sa.Column("reason", sa.String(500), server_default="", nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("dataset_id", "version", name="uq_custom_dataset_schema_revisions_version"),
    )
    op.create_index("ix_custom_dataset_schema_revisions_dataset", "custom_dataset_schema_revisions",
                    ["dataset_id", "version"])

    op.create_table(
        "custom_dataset_field_revisions",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("organization_id", sa.String(36), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("revision_id", sa.String(36), sa.ForeignKey("custom_dataset_schema_revisions.id", ondelete="CASCADE"), nullable=False),
        sa.Column("column_id", sa.String(36), sa.ForeignKey("custom_dataset_columns.id", ondelete="CASCADE"), nullable=False),
        sa.Column("key", sa.String(60), nullable=False),
        sa.Column("label", sa.String(120), nullable=False),
        sa.Column("data_type", sa.String(10), nullable=False),
        sa.Column("required", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column("is_key", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column("is_record_date", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column("position", sa.Integer(), server_default="0", nullable=False),
        sa.Column("semantic", sa.String(20), server_default="", nullable=False),
        sa.Column("unit", sa.String(40), server_default="", nullable=False),
        sa.Column("currency", sa.String(10), server_default="", nullable=False),
        sa.Column("link_target", sa.String(10), server_default="", nullable=False),
        sa.Column("agg_hint", sa.String(10), server_default="", nullable=False),
        sa.Column("decimals", sa.Integer(), server_default="2", nullable=False),
        sa.Column("min_value", sa.Numeric(28, 8), nullable=True),
        sa.Column("max_value", sa.Numeric(28, 8), nullable=True),
        sa.UniqueConstraint("revision_id", "column_id", name="uq_custom_dataset_field_revisions_column"),
    )
    op.create_index("ix_custom_dataset_field_revisions_revision", "custom_dataset_field_revisions",
                    ["revision_id", "position"])

    # Business-key uniqueness for active rows (created after backfill values exist).
    _backfill_options(bind)
    _backfill_cells(bind)
    # Legacy duplicate keys are flagged, never merged: rows sharing a key keep
    # a NULL business_key (the profile tool reports them) and the service-level
    # key check still refuses new duplicates.
    bind.execute(sa.text("""
        UPDATE custom_dataset_rows SET business_key = NULL
        WHERE business_key IS NOT NULL AND is_deleted = false AND id IN (
            SELECT id FROM (
                SELECT id, COUNT(*) OVER (
                    PARTITION BY organization_id, dataset_id, business_key) AS n
                FROM custom_dataset_rows
                WHERE business_key IS NOT NULL AND is_deleted = false
            ) WHERE n > 1
        )
    """))
    op.create_index(
        "uq_custom_dataset_rows_business_key", "custom_dataset_rows",
        ["organization_id", "dataset_id", "business_key"], unique=True,
        postgresql_where=sa.text("business_key IS NOT NULL AND is_deleted = false"),
        sqlite_where=sa.text("business_key IS NOT NULL AND is_deleted = 0"),
    )

    _backfill_lifecycle(bind)
    _provision(bind)


def downgrade():
    bind = op.get_bind()
    for key in {**RIG_WELL_PERMISSIONS, **CUSTOM_DATA_PERMISSIONS}:
        pid_list = bind.execute(
            sa.text("SELECT id FROM permissions WHERE key=:key"), {"key": key}
        ).scalars().all()
        for pid in pid_list:
            bind.execute(sa.text("DELETE FROM role_permissions WHERE permission_id=:pid"), {"pid": pid})
            bind.execute(sa.text("DELETE FROM permissions WHERE id=:pid"), {"pid": pid})

    op.drop_index("uq_custom_dataset_rows_business_key", table_name="custom_dataset_rows")
    op.drop_table("custom_dataset_field_revisions")
    op.drop_table("custom_dataset_schema_revisions")
    op.drop_table("custom_dataset_grants")
    for index in ("ix_custom_dataset_cells_bool", "ix_custom_dataset_cells_text",
                  "ix_custom_dataset_cells_date", "ix_custom_dataset_cells_numeric",
                  "ix_custom_dataset_cells_column_row"):
        op.drop_index(index, table_name="custom_dataset_cells")
    op.drop_table("custom_dataset_cells")
    op.drop_table("custom_dataset_options")
    op.drop_index("uq_custom_dataset_imports_idempotency", table_name="custom_dataset_imports")
    op.drop_column("custom_dataset_imports", "preview_expires_at")
    op.drop_column("custom_dataset_imports", "payload_fingerprint")
    op.drop_column("custom_dataset_imports", "idempotency_key")
    for name in ("unmatched_rows", "deleted_rows", "conflict_rows", "unchanged_rows", "updated_rows", "inserted_rows"):
        op.drop_column("custom_dataset_imports", name)
    op.drop_index("ix_custom_dataset_rows_record_date", table_name="custom_dataset_rows")
    op.drop_column("custom_dataset_rows", "business_key")
    op.drop_column("custom_dataset_rows", "record_date")
    op.drop_column("custom_dataset_rows", "source_file_row")
    op.drop_column("custom_dataset_rows", "schema_version")
    op.drop_column("custom_dataset_rows", "revision")
    op.drop_column("custom_dataset_rows", "cells_migrated")
    with op.batch_alter_table("custom_dataset_columns") as batch:
        batch.drop_constraint("ck_custom_dataset_columns_semantic", type_="check")
        batch.drop_column("is_record_date")
        batch.drop_column("max_value")
        batch.drop_column("min_value")
        batch.drop_column("semantic")
        batch.drop_column("currency")
        batch.drop_column("unit")
    op.drop_column("custom_datasets", "reporting_published_at")
    op.drop_column("custom_datasets", "reporting_published_schema_version")
    op.drop_column("custom_datasets", "reporting_status")
    op.drop_column("custom_datasets", "created_by_user_id")
    op.drop_column("custom_datasets", "access_mode")
    op.drop_table("well_closeouts")
    op.drop_table("well_lifecycle_transitions")
    op.drop_column("wells", "lifecycle_revision")
