"""Database Browser: a read-only, tenant-scoped view of every table in the database.

Design rules (enforced here, not in the UI):

* Tables are **reflected from the live database**, so the browser always matches the
  real structure, including tables that migrations added later.
* Every table must be **scoped to the caller's workspace**. A table with an
  ``organization_id`` column is filtered on it; a child table is filtered through its
  foreign-key chain (for example ``user_roles`` → ``users.organization_id``). A table
  that cannot be tied to a workspace is not shown at all, so another tenant's rows can
  never leak through this module.
* Credential, session and lockout columns are **never** returned, sorted, filtered or
  exported (see ``HIDDEN_COLUMN_PATTERN``); the session table is hidden entirely.
* Identifiers come only from the reflected schema. Request input is matched against
  those names; it is never interpolated into SQL. Nothing here writes to the database.
"""
import csv
import io
import math
import re
import tempfile
import warnings
from dataclasses import dataclass
from datetime import date, datetime, time
from decimal import Decimal
from typing import Callable
from uuid import UUID

from sqlalchemy import BINARY, VARBINARY, Boolean, Date, DateTime, Float, Integer, LargeBinary, MetaData, Numeric, Table, Time, false, func, select
from sqlalchemy.engine import Engine
from sqlalchemy.sql.elements import ColumnElement
from sqlalchemy.orm import Session

from app.core.spreadsheets import safe_csv_cell

# Tables that are internal plumbing or hold session secrets: never listed.
# Personal finding read states are accessible only through the caller-scoped API,
# not through workspace-wide database browsing or report-builder catalogues.
HIDDEN_TABLES = frozenset({
    "alembic_version", "refresh_sessions", "cost_intelligence_read_states",
    "password_history", "password_reset_attempts", "password_reset_requests", "report_definition_versions",
    "workflow_task_events", "report_definition_columns", "report_definition_conditions",
    "report_definition_filters", "report_definition_runtime_filters", "report_definition_groupings",
    "report_definition_sorts", "report_definition_grants", "record_template_lines",
    # Typed Backdated Records internals and lifecycle audit plumbing are only
    # reachable through their permission-controlled APIs, never the browser.
    "custom_dataset_cells", "custom_dataset_grants", "custom_dataset_schema_revisions",
    "custom_dataset_field_revisions", "well_lifecycle_transitions", "well_closeouts", "well_closeout_sources",
})
# Columns that hold credentials, token material or lockout state: never shown.
HIDDEN_COLUMN_PATTERN = re.compile(r"password|secret|token|hash", re.IGNORECASE)
HIDDEN_COLUMNS = frozenset({"failed_logins", "locked_until", "token_version", "admin_locked_at", "file_path", "design_snapshot", "idempotency_key"})
# The grid preview is capped so a very large table cannot exhaust memory in the browser.
PREVIEW_ROW_LIMIT = 5000
# Full CSV downloads are streamed to a temporary file; this cap protects the API host.
EXPORT_ROW_LIMIT = 250_000
EXPORT_FORMATS = ("csv", "xlsx", "pdf")
TABLE_ACCESS_POLICY = {
    "Daily Cost Management": "daily-cost:read", "AFE Management": "afe:read",
    "Rig & Well Management": "rig-well:read", "Master Data Management": "master-data:read",
    "Invoice Processing": "invoice-processing:read", "Well Operations": "ops-report:read",
    "Other Managements": "audit:read", "User Management": "users:read",
    "Assistant": "assistant:read", "Notifications": "notifications:read",
    "Workflow": "tasks:read", "Report Builder": "custom-reports:read",
    "Backup & Recovery": "backup:read", "Templates": "template:read",
    "Backdated Records": "custom-data:read",
}
MAX_SCOPE_DEPTH = 4

# Module grouping used by the catalogue. Matched by table-name prefix, first match wins.
MODULE_GROUPS: tuple[tuple[str, str], ...] = (
    ("assistant_conversations", "Assistant"),
    ("user_notifications", "Notifications"),
    ("workflow_tasks", "Workflow"),
    ("report_definition", "Report Builder"),
    ("record_template", "Templates"),
    # Backdated Records: the five custom_dataset* tables are one module.
    ("custom_dataset", "Backdated Records"),
    ("backup", "Backup & Recovery"),
    ("cost_reconcil", "Daily Cost Management"),
    ("cost_intelligence", "Daily Cost Management"),
    ("daily_cost", "Daily Cost Management"),
    ("afe", "AFE Management"),
    ("rigs", "Rig & Well Management"),
    ("rig", "Rig & Well Management"),
    ("wells", "Rig & Well Management"),
    ("well", "Rig & Well Management"),
    ("audit", "Other Managements"),
    ("users", "User Management"),
    ("user_", "User Management"),
    ("roles", "User Management"),
    ("role_", "User Management"),
    ("permissions", "User Management"),
    ("organizations", "User Management"),
    ("vendors", "Master Data Management"),
    ("purchase_orders", "Master Data Management"),
    ("po_so_", "Master Data Management"),
    ("order_documents", "Master Data Management"),
    ("services", "Master Data Management"),
    ("uom", "Master Data Management"),
    ("currencies", "Master Data Management"),
    ("phases", "Master Data Management"),
    ("hole_sections", "Master Data Management"),
    ("activities", "Master Data Management"),
    ("tangible", "Master Data Management"),
    ("consumable", "Master Data Management"),
    ("catalogue", "Master Data Management"),
    ("cement_", "Master Data Management"),
    ("drill_", "Master Data Management"),
    ("fuel_", "Master Data Management"),
    ("mud_", "Master Data Management"),
    ("invoice_", "Invoice Processing"),
    ("ops_", "Well Operations"),
    ("assistant_", "Assistant"),
    ("notification", "Notifications"),
    ("workflow_", "Workflow"),
    ("report_", "Report Builder"),
    ("backup_", "Backup & Recovery"),
    ("record_template", "Templates"),
)


class DatabaseBrowserError(Exception):
    """Carries an HTTP-style status so the router can answer with a readable message."""

    def __init__(self, status_code: int, detail: str):
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail


@dataclass(frozen=True)
class BrowsableTable:
    table: Table
    scope: Callable[[str], ColumnElement]
    scope_label: str
    group: str

    @property
    def name(self) -> str:
        return self.table.name

    @property
    def visible_columns(self) -> list:
        return [column for column in self.table.columns if not is_hidden_column(column.name) and not is_binary_column(column)]

    @property
    def primary_key(self) -> list[str]:
        return [column.name for column in self.table.primary_key.columns if not is_hidden_column(column.name)]


def is_hidden_column(name: str) -> bool:
    return name in HIDDEN_COLUMNS or bool(HIDDEN_COLUMN_PATTERN.search(name))


def is_binary_column(column) -> bool:
    """Never project attachment bytes into generic preview/export workers."""
    return isinstance(column.type, (LargeBinary, BINARY, VARBINARY)) or column.type.__class__.__name__.lower() in {"bytea", "blob"}


def module_group(table_name: str) -> str:
    for prefix, group in MODULE_GROUPS:
        if table_name == prefix or table_name.startswith(prefix):
            return group
    return "Other"


def column_kind(column) -> str:
    """Coarse type family the UI uses for alignment, sorting and filter operators."""
    kind = column.type
    if isinstance(kind, Boolean):
        return "boolean"
    if isinstance(kind, (Integer, Numeric, Float)):
        return "number"
    if isinstance(kind, (DateTime, Date, Time)):
        return "date"
    return "text"


def _scope_for(table: Table, seen: frozenset[str] = frozenset()) -> tuple[Callable[[str], ColumnElement], str] | None:
    """Find how to restrict ``table`` to one workspace, or None when it cannot be tied to one."""
    if table.name == "organizations":
        return (lambda org: table.c.id == org), "organizations.id"
    if "organization_id" in table.c:
        return (lambda org: table.c.organization_id == org), "organization_id"
    if table.name in seen or len(seen) >= MAX_SCOPE_DEPTH:
        return None
    column_order = {column.name: index for index, column in enumerate(table.columns)}
    single_column_constraints = [constraint for constraint in table.foreign_key_constraints if len(constraint.columns) == 1]
    for constraint in sorted(
        single_column_constraints,
        key=lambda item: (
            column_order.get(next(iter(item.columns)).name, len(column_order)),
            next(iter(item.columns)).name,
            item.name or "",
        ),
    ):
        parent = list(constraint.columns)[0]
        reference = list(constraint.elements)[0].column
        resolved = _scope_for(reference.table, seen | {table.name})
        if resolved is None:
            continue
        inner, _ = resolved
        return (
            lambda org, p=parent, r=reference, build=inner: p.in_(select(r).where(build(org)))
        ), f"{parent.name} → {reference.table.name}"
    return None


def reflect(engine: Engine) -> MetaData:
    """Reflect the whole database. Not cached, so a migration is visible immediately."""
    metadata = MetaData()
    with warnings.catch_warnings():
        # Expression indexes (for example lower(name)) cannot be reflected; they are not browsable anyway.
        warnings.filterwarnings("ignore", message="Skipped unsupported reflection of expression-based index")
        metadata.reflect(bind=engine)
    return metadata


def _personal_scope(table: Table, user_id: str | None, capabilities: set[str] | frozenset[str]):
    """Narrow known personal tables; unknown ownership models are never exposed."""
    personal = {
        "assistant_conversations", "user_notifications", "record_templates", "workflow_tasks", "report_definitions"
    }
    template_child = any(
        any(element.column.table.name == "record_templates" for element in constraint.elements)
        for constraint in table.foreign_key_constraints
    )
    if not user_id:
        return false() if table.name in personal or template_child else None
    if table.name == "assistant_conversations" and "user_id" in table.c:
        return table.c.user_id == user_id
    if table.name == "report_definitions":
        grants = table.metadata.tables.get("report_definition_grants")
        user_roles = table.metadata.tables.get("user_roles")
        if grants is None or user_roles is None or "created_by_user_id" not in table.c:
            return None
        role_ids = select(user_roles.c.role_id).where(user_roles.c.user_id == user_id)
        grant_ids = select(grants.c.definition_id).where(
            ((grants.c.grant_type == "user") & (grants.c.user_id == user_id))
            | ((grants.c.grant_type == "role") & grants.c.role_id.in_(role_ids))
        )
        allowed = (table.c.created_by_user_id == user_id) | table.c.id.in_(grant_ids)
        if "visibility" in table.c and ("report-builder:read" in capabilities or "custom-reports:read" in capabilities or "*" in capabilities):
            allowed = allowed | (table.c.visibility == "internal")
        return allowed
    if table.name == "user_notifications" and "recipient_user_id" in table.c:
        return table.c.recipient_user_id == user_id
    if table.name == "record_templates" and "user_id" in table.c:
        own = table.c.user_id == user_id
        return own | table.c.is_shared.is_(True) if "is_shared" in table.c else own
    for constraint in table.foreign_key_constraints:
        if len(constraint.columns) == 1:
            local = list(constraint.columns)[0]
            remote = list(constraint.elements)[0].column
            parent = remote.table
            if parent.name == "record_templates" and "user_id" in parent.c:
                allowed = parent.c.user_id == user_id
                if "is_shared" in parent.c:
                    allowed = allowed | parent.c.is_shared.is_(True)
                return local.in_(select(remote).where(allowed))
    if table.name == "workflow_tasks":
        if "tasks:manage" in capabilities or "*" in capabilities:
            return None
        conditions = []
        if "assignee_user_id" in table.c:
            conditions.append(table.c.assignee_user_id == user_id)
        if "created_by_user_id" in table.c:
            created_by = table.c.created_by_user_id == user_id
            if "task_type" in table.c:
                created_by = created_by & (table.c.task_type != "password_reset")
            conditions.append(created_by)
        if "required_permission" in table.c and capabilities:
            conditions.append(table.c.required_permission.in_(tuple(capabilities)))
        if conditions:
            from sqlalchemy import or_
            return or_(*conditions)
    return None


def browsable_tables(engine: Engine, *, capabilities: set[str] | frozenset[str] = frozenset(), user_id: str | None = None, internal: bool = False) -> dict[str, BrowsableTable]:
    """Tables explicitly permitted by the fail-closed table policy."""
    metadata = reflect(engine)
    result: dict[str, BrowsableTable] = {}
    for name, table in metadata.tables.items():
        if name in HIDDEN_TABLES and not internal:
            continue
        group = module_group(name)
        required = TABLE_ACCESS_POLICY.get(group)
        permitted = required in capabilities if required else False
        if group == "Report Builder":
            permitted = bool({"report-builder:read", "custom-reports:read", "*"} & set(capabilities))
        if not internal and not permitted:
            continue
        resolved = _scope_for(table)
        if resolved is None:
            continue
        scope, label = resolved
        personal_scope = _personal_scope(table, user_id, capabilities)
        if personal_scope is not None:
            base_scope = scope
            scope = lambda org, b=base_scope, p=personal_scope: b(org) & p
        result[name] = BrowsableTable(table=table, scope=scope, scope_label=label, group=group)
    return result


def get_browsable(engine: Engine, table_name: str, *, capabilities: set[str] | frozenset[str] = frozenset(), user_id: str | None = None) -> BrowsableTable:
    tables = browsable_tables(engine, capabilities=capabilities, user_id=user_id)
    if table_name not in tables:
        raise DatabaseBrowserError(404, "Table not found or not available in this workspace")
    return tables[table_name]


def jsonable(value):
    """Convert a database value into a plain JSON value without losing precision."""
    if value is None or isinstance(value, (bool, int, str)):
        return value
    if isinstance(value, float):
        return value if math.isfinite(value) else None
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, (datetime, date, time)):
        return value.isoformat()
    if isinstance(value, UUID):
        return str(value)
    if isinstance(value, (bytes, bytearray, memoryview)):
        return f"<binary {len(bytes(value))} bytes>"
    return str(value)


def _order_by(bt: BrowsableTable):
    """Newest first when the table has a timestamp, then primary key for a stable order."""
    columns = []
    if "created_at" in bt.table.c and not is_hidden_column("created_at"):
        columns.append(bt.table.c.created_at.desc())
    columns.extend(bt.table.c[name].asc() for name in bt.primary_key)
    return columns


def count_rows(db: Session, bt: BrowsableTable, organization_id: str) -> int:
    return int(db.scalar(select(func.count()).select_from(bt.table).where(bt.scope(organization_id))) or 0)


def preview_rows(db: Session, bt: BrowsableTable, organization_id: str, limit: int) -> tuple[list[dict], int]:
    """Visible columns of the newest rows in this workspace, capped at ``limit``."""
    limit = max(1, min(limit, PREVIEW_ROW_LIMIT))
    columns = bt.visible_columns
    total = count_rows(db, bt, organization_id)
    statement = (
        select(*columns)
        .where(bt.scope(organization_id))
        .order_by(*_order_by(bt))
        .limit(limit)
    )
    names = [column.name for column in columns]
    rows = [{name: jsonable(value) for name, value in zip(names, record)} for record in db.execute(statement).all()]
    return rows, total


def _csv_cell(value) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        text = "true" if value else "false"
    elif isinstance(value, (int, float, Decimal)):
        # A typed number keeps its exact text: prefixing "-12" with an apostrophe
        # would turn arithmetic data into text and break reconciliation. A numeric
        # cell is never a formula, so no neutralisation is needed here.
        return str(value)
    elif isinstance(value, (datetime, date, time)):
        text = value.isoformat()
    elif isinstance(value, (bytes, bytearray, memoryview)):
        text = jsonable(value)
    else:
        text = str(value)
    # Keep spreadsheet applications from evaluating database text as a formula.
    # One shared helper, so a new leading character cannot be forgotten here and
    # remembered somewhere else (the previous local list missed "-" and spaces).
    return safe_csv_cell(text)


def export_csv(db: Session, bt: BrowsableTable, organization_id: str) -> tuple[tempfile.SpooledTemporaryFile, int]:
    """Stream every workspace row of one table into a UTF-8 CSV (with BOM for Excel and Power BI)."""
    total = count_rows(db, bt, organization_id)
    if total > EXPORT_ROW_LIMIT:
        raise DatabaseBrowserError(422, f"{bt.name} has {total:,} rows, above the {EXPORT_ROW_LIMIT:,}-row download limit. Narrow the table with a database query.")
    columns = bt.visible_columns
    statement = select(*columns).where(bt.scope(organization_id)).order_by(*_order_by(bt))
    buffer = tempfile.SpooledTemporaryFile(max_size=8 * 1024 * 1024)
    text = io.TextIOWrapper(buffer, encoding="utf-8-sig", newline="")
    writer = csv.writer(text)
    writer.writerow([column.name for column in columns])
    result = db.execute(statement, execution_options={"yield_per": 1000})
    for record in result:
        writer.writerow([_csv_cell(value) for value in record])
    text.flush()
    text.detach()
    buffer.seek(0)
    return buffer, total
