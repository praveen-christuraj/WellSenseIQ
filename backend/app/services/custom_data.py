"""Backdated Records: datasets, schema, rows, entity matching, export.

The module's rules live here so no endpoint re-invents them:

* a dataset's **keys and types freeze at the first import** — labels, order,
  visibility and *new* columns stay editable for ever;
* **nothing is ever written to ``wells``, ``rigs`` or ``blocks``** — a link
  column *matches* values that already exist (code first, then an unambiguous
  name; ambiguity is recorded, never guessed) and denormalises the resolved id
  onto the row, which is what the Report Builder joins through;
* every query is scoped by ``organization_id`` and every change is audited.

The JSON extraction expressions built by :func:`column_expression` are shared
with the Report Builder's catalogue, so the grid, the filters, the exports and
the reports all read a column exactly the same way.
"""

from __future__ import annotations

import csv
import io
import re
from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation
from tempfile import SpooledTemporaryFile
from typing import Any

from fastapi import HTTPException, Response
from fastapi.responses import StreamingResponse
from starlette.background import BackgroundTask
from sqlalchemy import (
    Boolean,
    Date,
    DateTime,
    Numeric,
    String,
    and_,
    case,
    cast,
    delete,
    func,
    or_,
    select,
    type_coerce,
    update,
)
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.spreadsheets import safe_csv_cell
from app.models import (
    AuditLog,
    Block,
    CustomDataset,
    CustomDatasetColumn,
    CustomDatasetImport,
    CustomDatasetLink,
    CustomDatasetRow,
    Rig,
    Well,
)
from app.models.custom_data import (
    DATA_TYPES,
    IMPORT_MODES,
    LINK_TARGETS,
    MAX_COLUMNS,
    MAX_ROWS_PER_DATASET,
    CustomDatasetCell,
    CustomDatasetFieldRevision,
    CustomDatasetGrant,
    CustomDatasetOption,
    CustomDatasetSchemaRevision,
    slugify,
)
from app.services import audit

# Column keys that collide with the physical row table are refused outright.
RESERVED_KEYS = frozenset({
    "dataset_slug", "row_id", "schema_version", "record_date", "business_key", "revision",
    "id", "row_no", "data", "dataset_id", "organization_id", "is_deleted",
    "deleted_at", "created_by", "updated_by", "created_at", "updated_at",
    "import_batch_id", "well_id", "rig_id", "block_id",
})
KEY_PATTERN = re.compile(r"^[a-z][a-z0-9_]*$")

FILTER_OPS = frozenset({
    "eq", "ne", "gt", "gte", "lt", "lte", "contains", "not_contains",
    "starts_with", "ends_with", "in", "not_in", "between", "is_blank", "is_not_blank",
})


def actor_name(user: Any) -> str:
    return (getattr(user, "full_name", "") or getattr(user, "email", "") or "").strip()


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _commit(db: Session, *, name_taken: str = "A dataset with this name already exists. Choose another name.") -> None:
    try:
        db.commit()
    except IntegrityError as error:
        db.rollback()
        raise HTTPException(status_code=409, detail=name_taken) from error


# --------------------------------------------------------------------------
# Starter templates — the shapes the backdated workbooks already have (D4)
# --------------------------------------------------------------------------
def _col(key: str, label: str, data_type: str, **kw: Any) -> dict:
    row = {
        "key": key, "label": label, "data_type": data_type,
        "required": False, "is_key": False, "options": "", "decimals": 2,
        "prefix": "", "suffix": "", "width": 0, "default_visible": True,
        "filterable": True, "sortable": True, "agg_hint": "", "link_target": "",
        "help_text": "",
    }
    row.update(kw)
    return row


STARTER_TEMPLATES: list[dict] = [
    {
        "key": "well_summary",
        "name": "Well summary (planned vs actual)",
        "description": "Planned vs actual days and costs for wells drilled historically: services, consumables and tangibles clubbed, plus NPT and UPA.",
        "columns": [
            _col("rig_name", "Rig", "text", link_target="rigs"),
            _col("block_name", "Block", "text", link_target="blocks"),
            _col("well_name", "Well", "text", required=True, is_key=True, link_target="wells"),
            _col("spud_date", "Spud date", "date"),
            _col("planned_days", "Planned days", "number"),
            _col("actual_days", "Actual days", "number"),
            _col("planned_cost_services", "Planned · services", "number", agg_hint="sum"),
            _col("planned_cost_consumables", "Planned · consumables", "number", agg_hint="sum"),
            _col("planned_cost_tangibles", "Planned · tangibles", "number", agg_hint="sum"),
            _col("actual_cost_total", "Actual cost total", "number", agg_hint="sum"),
            _col("npt_days", "NPT days", "number"),
            _col("npt_cost_usd", "NPT cost", "number", agg_hint="sum"),
            _col("upa_days", "UPA days", "number"),
            _col("upa_cost_usd", "UPA cost", "number", agg_hint="sum"),
            _col("currency", "Currency", "select", options="USD\nNGN"),
            _col("remarks", "Remarks", "text", default_visible=False),
        ],
    },
    {
        "key": "npt_upa",
        "name": "NPT & UPA history",
        "description": "Non-productive and unplanned-activity days and costs by period, with cause and responsible party.",
        "columns": [
            _col("rig_name", "Rig", "text", link_target="rigs"),
            _col("well_name", "Well", "text", required=True, link_target="wells"),
            _col("period_start", "Period start", "date", is_key=True),
            _col("period_end", "Period end", "date"),
            _col("npt_days", "NPT days", "number"),
            _col("npt_cost_usd", "NPT cost", "number", agg_hint="sum"),
            _col("upa_days", "UPA days", "number"),
            _col("upa_cost_usd", "UPA cost", "number", agg_hint="sum"),
            _col("cause", "Cause", "text"),
            _col("responsible", "Responsible party", "text"),
            _col("remarks", "Remarks", "text", default_visible=False),
        ],
    },
    {
        "key": "rig_availability",
        "name": "Rig availability history",
        "description": "Monthly rig availability: operating days, NPT days and utilisation, from the legacy maintenance log.",
        "columns": [
            _col("rig_name", "Rig", "text", required=True, is_key=True, link_target="rigs"),
            _col("block_name", "Block", "text", link_target="blocks"),
            _col("month", "Month", "date", required=True, is_key=True),
            _col("available_days", "Available days", "number"),
            _col("operating_days", "Operating days", "number"),
            _col("npt_days", "NPT days", "number"),
            _col("move_days", "Move days", "number"),
            _col("utilisation_pct", "Utilisation %", "number", suffix="%"),
            _col("remarks", "Remarks", "text", default_visible=False),
        ],
    },
]


def starter_templates() -> list[dict]:
    return STARTER_TEMPLATES


# --------------------------------------------------------------------------
# JSON extraction — shared with the Report Builder catalogue
# --------------------------------------------------------------------------
def column_expression(key: str, data_type: str, data_col, *, sqlite: bool = False):
    """A typed SQL expression reading one dataset column out of ``data``.

    Every import validates values against the declared type first, so the cast
    is total for data this module wrote. Text and select columns read straight
    from the JSON accessor; the rest cast through NULL so a blank stays blank
    instead of becoming zero.

    ``sqlite`` matters for dates: SQLite's ``CAST(... AS DATE)`` applies
    numeric affinity and turns ``'2016-03-14'`` into the integer ``2016``,
    which silently breaks every comparison. The dev/test database therefore
    keeps the ISO text and only declares the ``Date`` type (so the result
    processor and the designer still see a date); PostgreSQL casts for real.
    """
    raw = data_col[key].as_string()
    if data_type == "number":
        return cast(func.nullif(raw, ""), Numeric(28, 8))
    if data_type == "date":
        expression = func.nullif(raw, "")
        return type_coerce(expression, Date) if sqlite else cast(expression, Date)
    if data_type == "datetime":
        expression = func.nullif(raw, "")
        return type_coerce(expression, DateTime) if sqlite else cast(expression, DateTime)
    if data_type == "boolean":
        return cast(func.nullif(raw, ""), Boolean)
    return raw


# --------------------------------------------------------------------------
# Validation & coercion
# --------------------------------------------------------------------------
class _CellProblem(ValueError):
    """A validation problem carrying the exact user-facing wording."""

    def __init__(self, label: str) -> None:
        super().__init__(label)
        self.label = label


# NUMERIC(28, 8) holds 20 integer digits; anything wider is rejected visibly
# rather than silently rounded (Package D §5.2).
_MAX_NUMBER = Decimal(10) ** 20


def _parse_number(raw: Any) -> Decimal | None:
    """Exact decimal parsed from the original text — never via float."""
    if raw is None or raw == "":
        return None
    if isinstance(raw, bool):
        raise InvalidOperation
    if isinstance(raw, Decimal):
        value = raw
    elif isinstance(raw, int):
        value = Decimal(raw)
    elif isinstance(raw, float):
        value = Decimal(str(raw))
    else:
        text = str(raw).strip().replace(",", "")
        if not text:
            return None
        value = Decimal(text)
    if not value.is_finite():
        raise InvalidOperation
    if abs(value) >= _MAX_NUMBER:
        raise _CellProblem("Too large — numbers here hold at most 20 digits before the point")
    return value


_DATE_FORMATS = ("%Y-%m-%d", "%d/%m/%Y", "%m/%d/%Y", "%d-%m-%Y", "%d.%m.%Y")


def _parse_date(raw: Any, date_order: str = "dmy") -> str | None:
    """Parse a date to the canonical ``YYYY-MM-DD`` string the rows store."""
    if raw is None or raw == "":
        return None
    if isinstance(raw, datetime):
        return raw.date().isoformat()
    if isinstance(raw, date):
        return raw.isoformat()
    text = str(raw).strip()
    if not text:
        return None
    # ISO first: it is unambiguous and the format the grid edits with.
    try:
        return date.fromisoformat(text).isoformat()
    except ValueError:
        pass
    formats = _DATE_FORMATS if date_order == "dmy" else (
        ("%Y-%m-%d", "%m/%d/%Y", "%d/%m/%Y", "%m-%d-%Y", "%d.%m.%Y")
    )
    for fmt in formats:
        try:
            return datetime.strptime(text, fmt).date().isoformat()
        except ValueError:
            continue
    raise InvalidOperation


def _parse_datetime(raw: Any) -> str | None:
    if raw is None or raw == "":
        return None
    if isinstance(raw, datetime):
        return raw.strftime("%Y-%m-%d %H:%M:%S")
    if isinstance(raw, date):
        return f"{raw.isoformat()} 00:00:00"
    text = str(raw).strip()
    if not text:
        return None
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%d"):
        try:
            return datetime.strptime(text, fmt).strftime("%Y-%m-%d %H:%M:%S")
        except ValueError:
            continue
    raise InvalidOperation


_TRUE = {"true", "yes", "y", "1", "1.0"}
_FALSE = {"false", "no", "n", "0", "0.0"}


def _parse_boolean(raw: Any) -> bool | None:
    if raw is None or raw == "":
        return None
    if isinstance(raw, bool):
        return raw
    text = str(raw).strip().lower()
    if not text:
        return None
    if text in _TRUE:
        return True
    if text in _FALSE:
        return False
    raise InvalidOperation


def coerce_value(column: CustomDatasetColumn, raw: Any, *, date_order: str = "dmy") -> tuple[Any, str | None]:
    """Return ``(value, None)`` for a valid cell or ``(None, problem)``."""
    if raw is None or (isinstance(raw, str) and not raw.strip()):
        if column.required:
            return None, "Required"
        return None, None
    try:
        if column.data_type == "number":
            value = _parse_number(raw)
            if value is None:
                return (None, None) if not column.required else (None, "Required")
            # Storage is NUMERIC(28, 8): values are kept exact, and anything
            # that cannot be represented at that scale is rejected visibly
            # rather than silently rounded (Package D §5.2). The column's
            # `decimals` remains a display-precision hint only.
            try:
                quantized = value.quantize(Decimal("0.00000001"))
            except InvalidOperation:
                return None, "Too large — numbers here hold at most 20 digits before the point"
            if quantized != value:
                return None, "Too many decimal places — this column holds up to 8"
            value = quantized
            if (column.semantic or "") == "integer" and value != value.to_integral_value():
                return None, "Must be a whole number"
            if column.min_value is not None and value < column.min_value:
                return None, f"Must be at least {column.min_value}"
            if column.max_value is not None and value > column.max_value:
                return None, f"Must be at most {column.max_value}"
            return value, None
        if column.data_type == "date":
            return _parse_date(raw, date_order), None
        if column.data_type == "datetime":
            return _parse_datetime(raw), None
        if column.data_type == "boolean":
            return _parse_boolean(raw), None
        text = str(raw).strip()
        if len(text) > 2000:
            return None, "Text exceeds the 2,000 character limit"
        if column.data_type == "select":
            options = [line.strip() for line in column.options.splitlines() if line.strip()]
            if options and text not in options:
                return None, f"Must be one of: {', '.join(options)}"
        return text, None
    except _CellProblem as problem:
        return None, problem.label
    except (InvalidOperation, ValueError):
        label = {
            "number": "Not a number",
            "date": "Not a date",
            "datetime": "Not a date and time",
            "boolean": "Not a yes/no value",
        }.get(column.data_type, "Not valid")
        return None, label


def validate_values(
    columns: list[CustomDatasetColumn],
    values: dict[str, Any],
    *,
    partial: bool = False,
    date_order: str = "dmy",
) -> tuple[dict[str, Any], dict[str, str]]:
    """Validate a full (or partial) value dict. Returns ``(clean, errors)``."""
    by_key = {column.key: column for column in columns}
    clean: dict[str, Any] = {}
    errors: dict[str, str] = {}
    for key in values:
        if key not in by_key:
            errors[key] = "Not a column of this dataset"
    for column in columns:
        if column.key not in values:
            if not partial and column.required:
                errors[column.key] = "Required"
            continue
        value, problem = coerce_value(column, values.get(column.key), date_order=date_order)
        if problem:
            errors[column.key] = problem
        else:
            clean[column.key] = value
    return clean, errors


def _comparison_value(column, value, sqlite):
    """Bind dates as actual dates on PostgreSQL. SQLite legacy dates use ISO text."""
    if not sqlite and isinstance(value, str):
        if column.data_type == "date":
            return date.fromisoformat(value)
        if column.data_type == "datetime":
            return datetime.fromisoformat(value).replace(tzinfo=timezone.utc)
    return value


def _key_where(columns: list[CustomDatasetColumn], clean: dict[str, Any], *, sqlite: bool = False):
    key_columns = [column for column in columns if column.is_key]
    if not key_columns:
        return None
    clauses = []
    for column in key_columns:
        value = clean.get(column.key)
        if value in (None, ""):
            return None  # an incomplete key cannot match anything
        expr = column_expression(column.key, column.data_type, CustomDatasetRow.data, sqlite=sqlite)
        if column.data_type in {"text", "select"}:
            clauses.append(func.lower(expr) == str(value).lower())
        else:
            clauses.append(expr == _comparison_value(column, value, sqlite))
    return and_(*clauses)


# --------------------------------------------------------------------------
# Typed cell store (Package D §5.2)
#
# Writes are dual: the legacy JSON `data` dict keeps its exact previous shape
# (floats from the validated decimals) while the typed cells become the
# authoritative store. Reads prefer cells for rows flagged cells_migrated and
# fall back to JSON for anything not yet backfilled, so the rollout is safe
# in either order. Exact Decimal strings are returned to clients only where
# a float could not represent the value safely.
# --------------------------------------------------------------------------
def _json_values(clean: dict[str, Any]) -> dict[str, Any]:
    """The legacy JSON mirror of a validated value dict."""
    return {
        key: _api_number(value) if isinstance(value, Decimal) else value
        for key, value in clean.items()
    }


def _api_number(value: Decimal) -> float | str:
    """A JSON number when a float holds it exactly, else the exact string."""
    as_float = float(value)
    return as_float if Decimal(str(as_float)) == value else str(value)


def _business_key_for(values: dict[str, Any], columns: list[CustomDatasetColumn]) -> str | None:
    """Normalized length-delimited business key, or None when incomplete.

    Text/select parts are trimmed and case-folded; numbers use their
    canonical decimal form (20.0 and 20 are the same key part). The DB
    partial unique index on (organization, dataset, business_key) enforces
    uniqueness for active rows; this is the service-side twin.
    """
    key_columns = [column for column in columns if column.is_key]
    if not key_columns:
        return None
    parts: list[str] = []
    for column in key_columns:
        value = values.get(column.key)
        if value is None or (isinstance(value, str) and not value.strip()):
            return None
        if column.data_type in {"text", "select"}:
            part = str(value).strip().lower()
        elif column.data_type == "number":
            part = format(Decimal(value).normalize(), "f") if isinstance(value, Decimal) else format(Decimal(str(value)).normalize(), "f")
        elif column.data_type == "boolean":
            part = "true" if value else "false"
        else:
            part = str(value).strip()
        parts.append(f"{len(part)}:{part}")
    key = "|".join(parts)
    return key if len(key) <= 512 else None


def _record_date_for(values: dict[str, Any], columns: list[CustomDatasetColumn]) -> date | None:
    column = next((item for item in columns if item.is_record_date), None)
    if column is None:
        return None
    value = values.get(column.key)
    if value is None or value == "":
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    text = str(value).strip()
    try:
        return date.fromisoformat(text[:10])
    except ValueError:
        return None


def _cell_kwargs(column: CustomDatasetColumn, value: Any) -> dict[str, Any]:
    data_type = column.data_type
    if data_type == "number":
        return {"numeric_value": value if isinstance(value, Decimal) else Decimal(str(value))}
    if data_type == "date":
        parsed = value if isinstance(value, date) and not isinstance(value, datetime) else date.fromisoformat(str(value)[:10])
        return {"date_value": parsed}
    if data_type == "datetime":
        if isinstance(value, datetime):
            moment = value
        else:
            text = _parse_datetime(value) or ""
            moment = datetime.strptime(text, "%Y-%m-%d %H:%M:%S")
        if moment.tzinfo is None:
            moment = moment.replace(tzinfo=timezone.utc)
        return {"datetime_value": moment}
    if data_type == "boolean":
        return {"boolean_value": _parse_boolean(value)}
    if len(str(value)) > 2000:
        raise HTTPException(409, "Text exceeds the 2,000 character limit.")
    return {"text_value": str(value)}


def _write_cells(
    db: Session,
    dataset: CustomDataset,
    row: CustomDatasetRow,
    clean: dict[str, Any],
    columns: list[CustomDatasetColumn],
    *,
    flush: bool = True,
) -> None:
    """Replace a row's typed cells from validated values and stamp the header."""
    db.execute(delete(CustomDatasetCell).where(CustomDatasetCell.row_id == row.id))
    by_key = {column.key: column for column in columns}
    for key, value in clean.items():
        if value is None or value == "":
            continue
        column = by_key.get(key)
        if column is None:
            continue
        kwargs = _cell_kwargs(column, value)
        if column.data_type == "select":
            kwargs["option_id"] = db.scalar(
                select(CustomDatasetOption.id).where(
                    CustomDatasetOption.column_id == column.id,
                    CustomDatasetOption.value == str(value),
                )
            )
        db.add(CustomDatasetCell(
            organization_id=row.organization_id,
            dataset_id=dataset.id,
            row_id=row.id,
            column_id=column.id,
            column_key=key,
            **kwargs,
        ))
    row.cells_migrated = True
    row.business_key = _business_key_for(clean, columns)
    row.record_date = _record_date_for(clean, columns)
    row.schema_version = dataset.schema_version
    if flush:
        db.flush()


def _typed_row_values(
    db: Session, rows: list[CustomDatasetRow], columns: list[CustomDatasetColumn]
) -> dict[str, dict[str, Any]]:
    """Raw python values per row: typed cells if migrated, else legacy JSON."""
    if not rows:
        return {}
    col_by_id = {column.id: column for column in columns}
    out: dict[str, dict[str, Any]] = {}
    migrated: list[CustomDatasetRow] = []
    for row in rows:
        if row.cells_migrated:
            migrated.append(row)
            out[row.id] = {column.key: None for column in columns}
        else:
            out[row.id] = dict(row.data or {})
    if migrated:
        cells = list(db.scalars(
            select(CustomDatasetCell).where(
                CustomDatasetCell.row_id.in_([row.id for row in migrated])
            )
        ))
        options: dict[str, CustomDatasetOption] = {}
        if any(column.data_type == "select" for column in columns):
            options = {
                option.id: option for option in db.scalars(
                    select(CustomDatasetOption).where(
                        CustomDatasetOption.dataset_id == migrated[0].dataset_id
                    )
                )
            }
        for cell in cells:
            column = col_by_id.get(cell.column_id)
            if column is None:
                continue
            data_type = column.data_type
            if data_type == "number":
                value: Any = cell.numeric_value
            elif data_type == "date":
                value = cell.date_value
            elif data_type == "datetime":
                value = cell.datetime_value
            elif data_type == "boolean":
                value = cell.boolean_value
            elif data_type == "select" and cell.option_id and cell.option_id in options:
                option = options[cell.option_id]
                value = option.label or option.value
            else:
                value = cell.text_value
            out[cell.row_id][column.key] = value
    return out


def _values_for_rows(
    db: Session, rows: list[CustomDatasetRow], columns: list[CustomDatasetColumn]
) -> dict[str, dict[str, Any]]:
    """API-shaped values per row (exact decimal strings only where unsafe)."""
    raw = _typed_row_values(db, rows, columns)
    out: dict[str, dict[str, Any]] = {}
    for row in rows:
        values = raw.get(row.id, {})
        if not row.cells_migrated:
            out[row.id] = values
            continue
        formatted: dict[str, Any] = {}
        for column in columns:
            value = values.get(column.key)
            if isinstance(value, Decimal):
                formatted[column.key] = _api_number(value)
            elif isinstance(value, datetime):
                moment = value.astimezone(timezone.utc).replace(tzinfo=None) if value.tzinfo else value
                formatted[column.key] = moment.strftime("%Y-%m-%d %H:%M:%S")
            elif isinstance(value, date):
                formatted[column.key] = value.isoformat()
            else:
                formatted[column.key] = value
        out[row.id] = formatted
    return out


def typed_column_expression(
    *,
    key: str,
    data_type: str,
    column_id: str,
    row_id_col: Any,
    data_col: Any,
    sqlite: bool = False,
):
    """Use the migration marker so a typed null never resurrects stale JSON.

    Migrated rows read their exact typed value; rows the backfill has not
    reached yet read through the JSON cast exactly as before.
    """
    legacy = column_expression(key, data_type, data_col, sqlite=sqlite)
    value_col = {
        "number": CustomDatasetCell.numeric_value,
        "date": CustomDatasetCell.date_value,
        "datetime": CustomDatasetCell.datetime_value,
        "boolean": CustomDatasetCell.boolean_value,
    }.get(data_type, CustomDatasetCell.text_value)
    typed = (
        select(value_col)
        .where(CustomDatasetCell.row_id == row_id_col, CustomDatasetCell.column_id == column_id)
        .scalar_subquery()
    )
    if data_type == "select":
        label = (
            select(CustomDatasetOption.label)
            .join(CustomDatasetCell, CustomDatasetCell.option_id == CustomDatasetOption.id)
            .where(CustomDatasetCell.row_id == row_id_col, CustomDatasetCell.column_id == column_id)
            .scalar_subquery()
        )
        typed = func.coalesce(label, typed)
    return case((row_id_col.table.c.cells_migrated, typed), else_=legacy)


# --------------------------------------------------------------------------
# Dataset lookups & lifecycle
# --------------------------------------------------------------------------
def _is_owner(user: Any) -> bool:
    return any(getattr(role, "is_owner", False) for role in (getattr(user, "roles", None) or []))


def _permission_keys(user: Any) -> set[str]:
    return {
        permission.key
        for role in (getattr(user, "roles", None) or [])
        for permission in (getattr(role, "permissions", None) or [])
    }


def _require_schema_right(user: Any) -> None:
    """Schema management is a separately grantable right (Package D §5.3).

    Owners always hold it; everyone else needs ``custom-data:schema`` —
    granted by name before rollout, never silently to all editors.
    """
    if _is_owner(user) or "custom-data:schema" in _permission_keys(user):
        return
    raise HTTPException(
        status_code=403,
        detail="Permission denied. Changing a dataset schema needs custom-data:schema.",
    )


def _require_replace_right(user: Any) -> None:
    """Wholesale replacement is a separately grantable right (Package E §5.3)."""
    if _is_owner(user) or "custom-data:replace" in _permission_keys(user):
        return
    raise HTTPException(
        status_code=403,
        detail="Permission denied. Replacing all rows needs custom-data:replace.",
    )


def _access_level(db: Session, user: Any, dataset: CustomDataset) -> str | None:
    """Effective dataset access: None (no access), 'read' or 'write'.

    Workspace datasets keep their pre-grant behaviour for every authorized
    caller. Restricted datasets are visible to the creator, workspace owners
    and explicit grant holders only.
    """
    if dataset.access_mode != "restricted":
        return "write"
    if _is_owner(user):
        return "write"
    user_id = getattr(user, "id", None)
    if dataset.created_by_user_id and user_id and dataset.created_by_user_id == user_id:
        return "write"
    role_ids = [role.id for role in (getattr(user, "roles", None) or [])]
    grants = list(db.scalars(
        select(CustomDatasetGrant).where(
            CustomDatasetGrant.dataset_id == dataset.id,
            or_(
                CustomDatasetGrant.user_id == user_id,
                CustomDatasetGrant.role_id.in_(role_ids) if role_ids else CustomDatasetGrant.role_id.is_(None),
            ),
        )
    ))
    if any(grant.level == "write" for grant in grants):
        return "write"
    return "read" if grants else None


def _accessible_ids(db: Session, user: Any, datasets: list[CustomDataset]) -> set[str]:
    """Batch version of _access_level for listings."""
    if _is_owner(user):
        return {dataset.id for dataset in datasets}
    restricted = [d for d in datasets if d.access_mode == "restricted"]
    visible = {d.id for d in datasets if d.access_mode != "restricted"}
    if not restricted:
        return visible
    user_id = getattr(user, "id", None)
    role_ids = [role.id for role in (getattr(user, "roles", None) or [])]
    granted_ids: set[str] = set()
    rows = db.execute(
        select(CustomDatasetGrant.dataset_id).where(
            CustomDatasetGrant.dataset_id.in_([d.id for d in restricted]),
            or_(
                CustomDatasetGrant.user_id == user_id,
                CustomDatasetGrant.role_id.in_(role_ids) if role_ids else CustomDatasetGrant.role_id.is_(None),
            ),
        )
    ).scalars().all()
    granted_ids.update(rows)
    for dataset in restricted:
        if dataset.created_by_user_id and user_id and dataset.created_by_user_id == user_id:
            granted_ids.add(dataset.id)
    return visible | granted_ids


def _dataset_or_404(
    db: Session, user: Any, dataset_id: str, *, include_deleted: bool = False, level: str = "read"
) -> CustomDataset:
    # All row/schema writers acquire the same tenant-scoped lock before reading
    # the schema, row revisions or replacement state.
    if level == "write":
        dataset = db.scalar(select(CustomDataset).where(
            CustomDataset.id == dataset_id, CustomDataset.organization_id == user.organization_id,
        ).with_for_update().execution_options(populate_existing=True))
    else:
        dataset = db.get(CustomDataset, dataset_id)
    if (
        dataset is None
        or dataset.organization_id != user.organization_id
        or (dataset.is_deleted and not include_deleted)
    ):
        raise HTTPException(
            status_code=404,
            detail=f"Dataset {dataset_id} was not found in this workspace.",
        )
    # A restricted dataset the caller cannot reach is indistinguishable from
    # one that does not exist — access never leaks through error wording.
    actual = _access_level(db, user, dataset)
    if actual is None or (level == "write" and actual != "write"):
        raise HTTPException(
            status_code=404,
            detail=f"Dataset {dataset_id} was not found in this workspace.",
        )
    return dataset


def _require_editable(dataset: CustomDataset) -> None:
    if dataset.status == "archived":
        raise HTTPException(
            status_code=409,
            detail=f"{dataset.name} is archived and read-only. Set it back to active to make changes.",
        )


def _columns_of(db: Session, dataset: CustomDataset) -> list[CustomDatasetColumn]:
    return list(dataset.columns)


def _unique_slug(db: Session, organization_id: str, base: str) -> str:
    candidate = slugify(base)
    suffix = 2
    while db.scalar(
        select(func.count()).select_from(CustomDataset).where(
            CustomDataset.organization_id == organization_id,
            CustomDataset.slug == candidate,
        )
    ):
        candidate = f"{slugify(base)}-{suffix}"
        suffix += 1
    return candidate


def create_dataset(db: Session, user: Any, payload: Any, request: Any = None) -> dict:
    columns_in = list(payload.columns)
    if payload.template:
        template = next((item for item in STARTER_TEMPLATES if item["key"] == payload.template), None)
        if template is None:
            raise HTTPException(status_code=404, detail=f"Starter template {payload.template!r} was not found.")
        columns_in = [column for column in template["columns"]]
        if not payload.name:
            payload.name = template["name"]
        if not payload.description:
            payload.description = template["description"]
    if not columns_in:
        raise HTTPException(
            status_code=409,
            detail="Choose a starter template or add at least one column before creating the dataset.",
        )
    if len(columns_in) > MAX_COLUMNS:
        raise HTTPException(status_code=409, detail=f"A dataset can hold at most {MAX_COLUMNS} columns.")
    dataset = CustomDataset(
        organization_id=user.organization_id,
        name=payload.name,
        name_key=" ".join(payload.name.split()).lower(),
        slug=_unique_slug(db, user.organization_id, payload.name),
        description=payload.description or "",
        status="draft",
        # New datasets default to restricted (creator + administrators);
        # pre-existing datasets keep workspace access from the migration.
        access_mode=getattr(payload, "access_mode", None) or "restricted",
        created_by_user_id=getattr(user, "id", None),
        created_by=actor_name(user),
        updated_by=actor_name(user),
    )
    db.add(dataset)
    db.flush()
    if dataset.access_mode == "restricted" and not _is_owner(user) and getattr(user, "id", None):
        db.add(CustomDatasetGrant(
            organization_id=user.organization_id,
            dataset_id=dataset.id,
            user_id=user.id,
            level="write",
            created_by=actor_name(user),
        ))
        db.flush()
    _write_columns(db, user, dataset, columns_in, existing={})
    _record_schema_revision(db, user, dataset)
    audit.record(
        db, organization_id=user.organization_id, actor=user, action="create",
        entity_type="custom_dataset", entity_id=dataset.id, entity_label=dataset.name,
        summary=f"Created dataset {dataset.name} with {len(columns_in)} columns"
                + (f" from template {payload.template}" if payload.template else ""),
        request=request,
    )
    _commit(db)
    return dataset_out(db, user, dataset.id)


def _write_columns(
    db: Session,
    user: Any,
    dataset: CustomDataset,
    columns_in: list[dict | Any],
    existing: dict[str, CustomDatasetColumn],
) -> None:
    """Write the column set. ``existing`` maps key → live column row."""
    has_history = bool(db.scalar(select(CustomDatasetRow.id).where(
        CustomDatasetRow.dataset_id == dataset.id).limit(1)))
    seen_keys: set[str] = set()
    seen_links: dict[str, str] = {}
    for position, item in enumerate(columns_in):
        data = item if isinstance(item, dict) else item.model_dump()
        key = str(data.get("key") or "").strip()
        if not KEY_PATTERN.match(key):
            raise HTTPException(
                status_code=409,
                detail=f"Column key {key!r} must start with a lowercase letter and use only lowercase letters, numbers and underscores.",
            )
        if key in seen_keys:
            raise HTTPException(status_code=409, detail=f"Column key {key!r} is used twice.")
        if key in RESERVED_KEYS and key not in existing:
            raise HTTPException(status_code=409, detail=f"Column key {key!r} is reserved by the platform.")
        seen_keys.add(key)
        data_type = str(data.get("data_type") or "")
        if data_type not in DATA_TYPES:
            raise HTTPException(status_code=409, detail=f"Column {key}: {data_type!r} is not a supported type.")
        link_target = str(data.get("link_target") or "")
        if link_target not in LINK_TARGETS:
            raise HTTPException(status_code=409, detail=f"Column {key}: {link_target!r} is not a link target.")
        if link_target:
            if link_target in seen_links:
                raise HTTPException(
                    status_code=409,
                    detail=f"Only one column may link to {link_target} (already {seen_links[link_target]!r}).",
                )
            seen_links[link_target] = key
        if data_type == "select" and not str(data.get("options") or "").strip():
            raise HTTPException(status_code=409, detail=f"Column {key}: a select column needs its options, one per line.")
        if link_target and data_type not in {"text", "select"}:
            raise HTTPException(
                status_code=409,
                detail=f"Column {key}: only a text or select column can link to {link_target}.",
            )
        semantic = str(data.get("semantic") or "")
        if semantic not in ("", "integer", "quantity", "percentage", "money", "code"):
            raise HTTPException(status_code=409, detail=f"Column {key}: {semantic!r} is not a supported semantic.")
        min_value = data.get("min_value")
        max_value = data.get("max_value")
        if min_value is not None and max_value is not None and Decimal(str(min_value)) > Decimal(str(max_value)):
            raise HTTPException(status_code=409, detail=f"Column {key}: the minimum cannot exceed the maximum.")
        column = existing.get(key)
        if column is None:
            column = CustomDatasetColumn(
                organization_id=user.organization_id,
                dataset_id=dataset.id,
                key=key,
                label=str(data.get("label") or key),
                data_type=data_type,
                created_at=_now(),
                updated_at=_now(),
            )
            db.add(column)
        else:
            # Keys and types freeze once rows exist (§5.2).
            if has_history and column.data_type != data_type:
                raise HTTPException(
                    status_code=409,
                    detail=f"Column {key}: the type cannot change while the dataset holds rows. Add a new column instead.",
                )
            if key in _report_referenced_columns(db, dataset) and column.data_type != data_type:
                raise HTTPException(
                    status_code=409,
                    detail=f"Column {key} is used by a saved report; its type cannot change while the report exists.",
                )
            column.label = str(data.get("label") or key)
            column.data_type = data_type
            column.updated_at = _now()
        if has_history and (
            bool(data.get("is_key")) != bool(column.is_key)
            or bool(data.get("is_record_date")) != bool(column.is_record_date)
            or (bool(data.get("required")) and not column.required)
            or (key in existing and (link_target != column.link_target or
                (data.get("unit") or "") != (column.unit or "") or
                (data.get("currency") or "") != (column.currency or "")))
        ):
            raise HTTPException(409, f"Column {key}: this change requires migration of existing records.")
        column.position = position
        column.required = bool(data.get("required"))
        column.is_key = bool(data.get("is_key"))
        column.options = str(data.get("options") or "")
        column.decimals = int(data.get("decimals") if data.get("decimals") is not None else 2)
        column.prefix = str(data.get("prefix") or "")
        column.suffix = str(data.get("suffix") or "")
        column.width = int(data.get("width") or 0)
        column.default_visible = bool(data.get("default_visible", True))
        column.filterable = bool(data.get("filterable", True))
        column.sortable = bool(data.get("sortable", True))
        column.agg_hint = str(data.get("agg_hint") or "")
        column.link_target = link_target
        column.help_text = str(data.get("help_text") or "")
        column.unit = str(data.get("unit") or "")
        column.currency = str(data.get("currency") or "")
        column.semantic = semantic
        column.min_value = Decimal(str(min_value)) if min_value is not None else None
        column.max_value = Decimal(str(max_value)) if max_value is not None else None
        column.is_record_date = bool(data.get("is_record_date"))
    if sum(1 for item in columns_in if (item if isinstance(item, dict) else item.model_dump()).get("is_record_date")) > 1:
        raise HTTPException(status_code=409, detail="Only one column can be the record date.")
    # Removing a column that holds data would strand the uploaded values.
    referenced = _report_referenced_columns(db, dataset)
    referenced_removed = [key for key in existing if key not in seen_keys and key in referenced]
    if referenced_removed:
        raise HTTPException(
            status_code=409,
            detail=(
                f"Column {', '.join(sorted(referenced_removed))} is used by a saved report and cannot be "
                "removed while the report exists."
            ),
        )
    if has_history:
        removed = [key for key in existing if key not in seen_keys]
        if removed:
            raise HTTPException(
                status_code=409,
                detail=(
                    f"Column {', '.join(sorted(removed))} cannot be removed while the dataset holds rows. "
                    "Labels and order can still change; a rename is a new column plus a relabel of the old one."
                ),
            )
    for key, column in existing.items():
        if key not in seen_keys:
            db.delete(column)
    db.flush()
    db.expire(dataset, ["columns"])
    for column in list(dataset.columns):
        _sync_options(db, column)
    # Sessions run with expire_on_commit=False, so the cached relationship
    # would answer dataset_out with the pre-write column list; drop it.
    db.expire(dataset, ["columns"])
    dataset.schema_version += 1


def _sync_options(db: Session, column: CustomDatasetColumn) -> None:
    """Mirror a select column's permitted values into stable option rows.

    Removed values retire (historical cells keep resolving their label);
    re-added values come back with their original identity.
    """
    if column.data_type != "select":
        return
    labels = [line.strip() for line in (column.options or "").splitlines() if line.strip()]
    if len(labels) != len(set(labels)) or any(len(label) > 500 for label in labels):
        raise HTTPException(409, f"{column.label} needs distinct options of at most 500 characters each.")
    existing = {
        option.value: option for option in db.scalars(
            select(CustomDatasetOption).where(CustomDatasetOption.column_id == column.id)
        )
    }
    for position, label in enumerate(labels):
        option = existing.get(label)
        if option is None:
            db.add(CustomDatasetOption(
                organization_id=column.organization_id,
                dataset_id=column.dataset_id,
                column_id=column.id,
                value=label,
                label=label,
                position=position,
            ))
        else:
            option.position = position
            option.label = label
            option.is_retired = False
    for label, option in existing.items():
        if label not in labels:
            option.is_retired = True
    db.flush()


def _record_schema_revision(db: Session, user: Any, dataset: CustomDataset) -> None:
    """Snapshot the accepted schema version with typed field definitions."""
    revision = CustomDatasetSchemaRevision(
        organization_id=dataset.organization_id,
        dataset_id=dataset.id,
        version=dataset.schema_version,
        author=actor_name(user),
    )
    db.add(revision)
    db.flush()
    for column in sorted(dataset.columns, key=lambda item: item.position):
        db.add(CustomDatasetFieldRevision(
            organization_id=dataset.organization_id,
            revision_id=revision.id,
            column_id=column.id,
            key=column.key,
            label=column.label,
            data_type=column.data_type,
            required=column.required,
            is_key=column.is_key,
            is_record_date=column.is_record_date,
            position=column.position,
            semantic=column.semantic or "",
            unit=column.unit or "",
            currency=column.currency or "",
            link_target=column.link_target or "",
            agg_hint=column.agg_hint or "",
            decimals=column.decimals,
            min_value=column.min_value,
            max_value=column.max_value,
        ))
    db.flush()


def _report_referenced_columns(db: Session, dataset: CustomDataset) -> set[str]:
    """Column keys of this dataset used by saved reports (destructive-guard)."""
    from app.models.report_builder import ReportDefinition, ReportDefinitionColumn

    source = f"cd:{dataset.slug}"
    referenced: set[str] = set()
    definitions = list(db.scalars(
        select(ReportDefinition).where(
            ReportDefinition.organization_id == dataset.organization_id,
            ReportDefinition.source_table == source,
        )
    ))
    for definition in definitions:
        if definition.date_column:
            referenced.add(definition.date_column)
        if definition.matrix_value_key:
            referenced.add(definition.matrix_value_key)
        for column in db.scalars(
            select(ReportDefinitionColumn).where(ReportDefinitionColumn.definition_id == definition.id)
        ):
            referenced.add(column.key)
    return referenced


def put_schema(db: Session, user: Any, dataset_id: str, payload: Any, request: Any = None) -> dict:
    dataset = _dataset_or_404(db, user, dataset_id, level="write")
    _require_schema_right(user)
    _require_editable(dataset)
    if len(payload.columns) > MAX_COLUMNS:
        raise HTTPException(status_code=409, detail=f"A dataset can hold at most {MAX_COLUMNS} columns.")
    if payload.expected_schema_version != dataset.schema_version:
        raise HTTPException(409, "The schema changed. Reload the designer before saving.")
    if payload.metadata and payload.metadata.status is not None:
        raise HTTPException(409, "Change lifecycle separately.")
    dataset.reporting_status = "draft"
    existing = {column.key: column for column in _columns_of(db, dataset)}
    _write_columns(db, user, dataset, payload.columns, existing=existing)
    _record_schema_revision(db, user, dataset)
    if payload.metadata:
        _apply_metadata(dataset, payload.metadata)
    dataset.updated_by = actor_name(user)
    audit.record(
        db, organization_id=user.organization_id, actor=user, action="update",
        entity_type="custom_dataset", entity_id=dataset.id, entity_label=dataset.name,
        summary=f"Updated the schema of {dataset.name} ({len(payload.columns)} columns, version {dataset.schema_version})",
        request=request,
    )
    _commit(db)
    return dataset_out(db, user, dataset.id)


def _apply_metadata(dataset, payload):
    if getattr(payload, "access_mode", None) is not None and payload.access_mode != dataset.access_mode:
        dataset.access_mode = payload.access_mode
    if payload.name is not None and payload.name != dataset.name:
        dataset.name = payload.name
        dataset.name_key = " ".join(payload.name.split()).lower()
    if payload.description is not None:
        dataset.description = payload.description


def update_dataset(db: Session, user: Any, dataset_id: str, payload: Any, request: Any = None) -> dict:
    dataset = _dataset_or_404(db, user, dataset_id, level="write")
    if payload.status is not None:
        if any(v is not None for v in (payload.name, payload.description, payload.access_mode)):
            raise HTTPException(409, "Change dataset status separately from metadata.")
        if payload.status not in {"draft": {"active", "archived"}, "active": {"archived"},
                                   "archived": {"active"}}[dataset.status]:
            raise HTTPException(409, "Invalid dataset status transition. Reload the dataset.")
        dataset.status = payload.status
        if payload.status == "archived":
            dataset.reporting_status = "draft"
    else:
        _require_editable(dataset)
        if payload.access_mode is not None and payload.access_mode != dataset.access_mode:
            _require_schema_right(user)
        _apply_metadata(dataset, payload)
    dataset.updated_by = actor_name(user)
    audit.record(
        db, organization_id=user.organization_id, actor=user, action="update",
        entity_type="custom_dataset", entity_id=dataset.id, entity_label=dataset.name,
        summary=f"Updated dataset {dataset.name}"
                + (f" → {payload.status}" if payload.status else ""),
        request=request,
    )
    _commit(db, name_taken="A dataset with this name already exists.")
    return dataset_out(db, user, dataset.id)


def delete_dataset(db: Session, user: Any, dataset_id: str, request: Any = None) -> None:
    dataset = _dataset_or_404(db, user, dataset_id, level="write")
    dataset.reporting_status = "draft"
    dataset.is_deleted = True
    dataset.deleted_at = _now()
    dataset.deleted_by = actor_name(user)
    dataset.updated_by = actor_name(user)
    audit.record(
        db, organization_id=user.organization_id, actor=user, action="delete",
        entity_type="custom_dataset", entity_id=dataset.id, entity_label=dataset.name,
        summary=f"Deleted dataset {dataset.name} ({dataset.row_count} rows) — restorable from Deleted entries",
        request=request,
    )
    _commit(db)


def restore_dataset(db: Session, user: Any, dataset_id: str, request: Any = None) -> dict:
    dataset = _dataset_or_404(db, user, dataset_id, include_deleted=True, level="write")
    if not dataset.is_deleted:
        raise HTTPException(status_code=409, detail=f"{dataset.name} is not deleted.")
    clash = db.scalar(
        select(func.count()).select_from(CustomDataset).where(
            CustomDataset.organization_id == user.organization_id,
            CustomDataset.name_key == dataset.name_key,
            CustomDataset.is_deleted.is_(False),
            CustomDataset.id != dataset.id,
        )
    )
    if clash:
        raise HTTPException(
            status_code=409,
            detail=f"An active dataset already holds the name {dataset.name!r}. Rename it before restoring.",
        )
    dataset.is_deleted = False
    dataset.deleted_at = None
    dataset.deleted_by = ""
    dataset.updated_by = actor_name(user)
    audit.record(
        db, organization_id=user.organization_id, actor=user, action="restore",
        entity_type="custom_dataset", entity_id=dataset.id, entity_label=dataset.name,
        summary=f"Restored dataset {dataset.name}", request=request,
    )
    _commit(db)
    return dataset_out(db, user, dataset.id)


def purge_dataset(db: Session, user: Any, dataset_id: str, request: Any = None) -> None:
    dataset = _dataset_or_404(db, user, dataset_id, include_deleted=True, level="write")
    if _report_referenced_columns(db, dataset):
        raise HTTPException(
            status_code=409,
            detail=f"{dataset.name} is used by a saved report and cannot be permanently erased while the report exists.",
        )
    if not dataset.is_deleted:
        raise HTTPException(
            status_code=409,
            detail="Only a deleted dataset can be permanently erased. Delete it first.",
        )
    label = dataset.name
    rows = dataset.row_count
    # Children cascade on the foreign keys; the dataset row goes last.
    db.delete(dataset)
    audit.record(
        db, organization_id=user.organization_id, actor=user, action="permanent-delete",
        entity_type="custom_dataset", entity_id=dataset_id, entity_label=label,
        summary=f"Permanently erased dataset {label} ({rows} rows) and all its uploads",
        request=request,
    )
    _commit(db, name_taken="Permanent delete failed.")  # pragma: no cover - integrity edge


def list_datasets(db: Session, user: Any, *, deleted: bool = False, search: str = "", status: str = "") -> list[dict]:
    stmt = select(CustomDataset).where(
        CustomDataset.organization_id == user.organization_id,
        CustomDataset.is_deleted.is_(bool(deleted)),
    )
    if status:
        stmt = stmt.where(CustomDataset.status == status)
    if search.strip():
        pattern = f"%{search.strip().lower()}%"
        stmt = stmt.where(func.lower(CustomDataset.name).like(pattern))
    datasets = list(db.scalars(stmt.order_by(CustomDataset.updated_at.desc())))
    visible = _accessible_ids(db, user, datasets)
    datasets = [item for item in datasets if item.id in visible]
    last_imports = _last_imports(db, user.organization_id, [item.id for item in datasets])
    return [
        _summary(dataset, db, last_imports.get(dataset.id))
        for dataset in datasets
    ]


def _last_imports(db: Session, organization_id: str, dataset_ids: list[str]) -> dict[str, CustomDatasetImport]:
    if not dataset_ids:
        return {}
    imports = list(db.scalars(
        select(CustomDatasetImport)
        .where(
            CustomDatasetImport.organization_id == organization_id,
            CustomDatasetImport.dataset_id.in_(dataset_ids),
        )
        .order_by(CustomDatasetImport.created_at.desc())
    ))
    latest: dict[str, CustomDatasetImport] = {}
    for item in imports:
        latest.setdefault(item.dataset_id, item)
    return latest


def _summary(dataset: CustomDataset, db: Session, last_import: CustomDatasetImport | None) -> dict:
    return {
        "id": dataset.id,
        "name": dataset.name,
        "slug": dataset.slug,
        "description": dataset.description,
        "status": dataset.status,
        "schema_version": dataset.schema_version,
        "row_count": dataset.row_count,
        "column_count": len(dataset.columns),
        "link_targets": sorted({c.link_target for c in dataset.columns if c.link_target}),
        "created_by": dataset.created_by,
        "updated_by": dataset.updated_by,
        "created_at": dataset.created_at,
        "updated_at": dataset.updated_at,
        "last_import": _import_summary(last_import) if last_import else None,
        "access_mode": dataset.access_mode or "workspace",
        "reporting_status": dataset.reporting_status or "draft",
    }


def _import_summary(item: CustomDatasetImport) -> dict:
    return {
        "id": item.id,
        "mode": item.mode,
        "file_name": item.file_name,
        "status": item.status,
        "total_rows": item.total_rows,
        "imported_rows": item.imported_rows,
        "skipped_rows": item.skipped_rows,
        "created_by": item.created_by,
        "created_at": item.created_at,
    }


def dataset_out(db: Session, user: Any, dataset_id: str) -> dict:
    dataset = _dataset_or_404(db, user, dataset_id, include_deleted=True)
    last = _last_imports(db, user.organization_id, [dataset.id])
    return {
        **_summary(dataset, db, last.get(dataset.id)),
        "columns": [
            {
                "id": column.id,
                "position": column.position,
                "key": column.key,
                "label": column.label,
                "data_type": column.data_type,
                "required": column.required,
                "is_key": column.is_key,
                "options": column.options,
                "decimals": column.decimals,
                "prefix": column.prefix,
                "suffix": column.suffix,
                "width": column.width,
                "default_visible": column.default_visible,
                "filterable": column.filterable,
                "sortable": column.sortable,
                "agg_hint": column.agg_hint,
                "link_target": column.link_target,
                "help_text": column.help_text,
                "unit": column.unit or "",
                "currency": column.currency or "",
                "semantic": column.semantic or "",
                "min_value": column.min_value,
                "max_value": column.max_value,
                "is_record_date": bool(column.is_record_date),
            }
            for column in sorted(dataset.columns, key=lambda item: item.position)
        ],
    }


def overview(db: Session, user: Any) -> dict:
    org = user.organization_id
    live = select(CustomDataset).where(
        CustomDataset.organization_id == org, CustomDataset.is_deleted.is_(False)
    )
    datasets = list(db.scalars(live))
    visible = _accessible_ids(db, user, datasets)
    datasets = [item for item in datasets if item.id in visible]
    last = db.scalar(
        select(CustomDatasetImport)
        .where(CustomDatasetImport.organization_id == org)
        .order_by(CustomDatasetImport.created_at.desc())
        .limit(1)
    )
    linked = int(db.scalar(
        select(func.count()).select_from(CustomDatasetRow).where(
            CustomDatasetRow.organization_id == org,
            CustomDatasetRow.dataset_id.in_(visible) if visible else CustomDatasetRow.dataset_id.is_(None),
            CustomDatasetRow.is_deleted.is_(False),
            or_(
                CustomDatasetRow.well_id.is_not(None),
                CustomDatasetRow.rig_id.is_not(None),
                CustomDatasetRow.block_id.is_not(None),
            ),
        )
    ) or 0)
    return {
        "dataset_count": len(datasets),
        "draft_count": sum(1 for item in datasets if item.status == "draft"),
        "archived_count": sum(1 for item in datasets if item.status == "archived"),
        "row_count": sum(item.row_count for item in datasets),
        "linked_row_count": linked,
        "last_import_at": last.created_at if last else None,
        "last_import_file": last.file_name if last else "",
    }


def deleted_datasets(db: Session, user: Any) -> list[dict]:
    datasets = list(db.scalars(
        select(CustomDataset)
        .where(
            CustomDataset.organization_id == user.organization_id,
            CustomDataset.is_deleted.is_(True),
        )
        .order_by(CustomDataset.deleted_at.desc())
    ))
    visible = _accessible_ids(db, user, datasets)
    return [
        {
            "id": item.id,
            "name": item.name,
            "status": item.status,
            "row_count": item.row_count,
            "column_count": len(item.columns),
            "deleted_at": item.deleted_at,
            "deleted_by": item.deleted_by,
        }
        for item in datasets if item.id in visible
    ]


# --------------------------------------------------------------------------
# Row queries
# --------------------------------------------------------------------------
def _typed_expr(column: CustomDatasetColumn, *, sqlite: bool = False):
    return typed_column_expression(
        key=column.key,
        data_type=column.data_type,
        column_id=column.id,
        row_id_col=CustomDatasetRow.id,
        data_col=CustomDatasetRow.data,
        sqlite=sqlite,
    )


def _filter_clause(column: CustomDatasetColumn, op: str, value: str, value2: str, *, sqlite: bool = False):
    if op not in FILTER_OPS:
        raise HTTPException(status_code=409, detail=f"{op!r} is not a supported filter.")
    expr = _typed_expr(column, sqlite=sqlite)
    text_types = column.data_type in {"text", "select"}

    def coerce(raw: str):
        coerced, problem = coerce_value(column, raw)
        if problem:
            raise HTTPException(
                status_code=409,
                detail=f"Filter on {column.label}: {raw!r} — {problem.lower()}.",
            )
        if coerced is None:
            raise HTTPException(409, f"Filter on {column.label} needs a value.")
        return _comparison_value(column, coerced, sqlite)

    if op == "is_blank":
        return or_(expr.is_(None), expr == "") if text_types else expr.is_(None)
    if op == "is_not_blank":
        return and_(expr.is_not(None), expr != "") if text_types else expr.is_not(None)
    if op in {"contains", "not_contains", "starts_with", "ends_with"}:
        needle = str(value).lower()
        if text_types:
            target = func.lower(expr)
        else:
            target = func.lower(cast(expr, String))
        if op == "contains":
            clause = target.like(f"%{needle}%")
        elif op == "not_contains":
            clause = or_(expr.is_(None), ~target.like(f"%{needle}%"))
        elif op == "starts_with":
            clause = target.like(f"{needle}%")
        else:
            clause = target.like(f"%{needle}")
        return clause
    if op in {"in", "not_in"}:
        items = [part.strip() for part in str(value).split(",") if part.strip()]
        values = [coerce(item) for item in items]
        if text_types:
            clause = func.lower(expr).in_([str(item).lower() for item in values])
        else:
            clause = expr.in_(values)
        return clause if op == "in" else or_(expr.is_(None), ~clause)
    if column.data_type == "boolean":
        if op not in {"eq", "ne"}:
            raise HTTPException(409, "Use equals or does not equal for boolean values.")
        target = coerce(value)
        return expr == target if op == "eq" else or_(expr.is_(None), expr != target)
    if op == "between":
        low, high = coerce(value), coerce(value2)
        return and_(expr >= low, expr <= high)
    if text_types:
        text_value = str(value)
        if op == "eq":
            return func.lower(expr) == text_value.lower()
        if op == "ne":
            return or_(expr.is_(None), func.lower(expr) != text_value.lower())
        return {
            "gt": expr > text_value,
            "gte": expr >= text_value,
            "lt": expr < text_value,
            "lte": expr <= text_value,
        }[op]
    coerced = coerce(value)
    if coerced is None:
        raise HTTPException(status_code=409, detail=f"Filter on {column.label} needs a value.")
    return {
        "eq": expr == coerced,
        "ne": or_(expr.is_(None), expr != coerced),
        "gt": expr > coerced,
        "gte": expr >= coerced,
        "lt": expr < coerced,
        "lte": expr <= coerced,
    }[op]


def _search_clause(columns: list[CustomDatasetColumn], needle: str, *, sqlite: bool = False):
    lowered = needle.lower()
    parts = []
    for column in columns:
        expr = _typed_expr(column, sqlite=sqlite)
        if column.data_type in {"text", "select"}:
            parts.append(func.lower(expr).like(f"%{lowered}%"))
        else:
            parts.append(func.lower(cast(expr, String)).like(f"%{lowered}%"))
    return or_(*parts) if parts else None


def _rows_statement(db, user, dataset, columns, query):
    by_key = {column.key: column for column in columns}
    clauses = [
        CustomDatasetRow.dataset_id == dataset.id,
        CustomDatasetRow.organization_id == user.organization_id,
    ]
    if query.deleted_only:
        clauses.append(CustomDatasetRow.is_deleted.is_(True))
    elif not query.include_deleted:
        clauses.append(CustomDatasetRow.is_deleted.is_(False))
    sqlite = db.get_bind().dialect.name == "sqlite"
    filter_clauses = []
    for item in query.filters:
        column = by_key.get(item.column)
        if column is None:
            raise HTTPException(status_code=409, detail=f"This dataset has no column named {item.column!r}.")
        filter_clauses.append(_filter_clause(column, item.operator, item.value, item.value2, sqlite=sqlite))
    if filter_clauses:
        clauses.append(and_(*filter_clauses) if query.filter_logic == "AND" else or_(*filter_clauses))
    if query.search.strip():
        clauses.append(_search_clause(columns, query.search.strip(), sqlite=sqlite))
    base = select(CustomDatasetRow).where(*clauses)
    order = []
    for sort in query.sorts:
        column = by_key.get(sort.column)
        if column is None:
            raise HTTPException(status_code=409, detail=f"This dataset has no column named {sort.column!r}.")
        if not column.sortable:
            raise HTTPException(status_code=409, detail=f"{column.label} is not sortable.")
        expr = _typed_expr(column, sqlite=sqlite)
        order.append(expr.asc() if sort.direction == "asc" else expr.desc())
    order.append(CustomDatasetRow.row_no.asc())
    return base.order_by(*order)


def query_rows(db: Session, user: Any, dataset_id: str, query: Any) -> dict:
    dataset = _dataset_or_404(db, user, dataset_id)
    columns = _columns_of(db, dataset)
    base = _rows_statement(db, user, dataset, columns, query)
    total = int(db.scalar(select(func.count()).select_from(base.order_by(None).subquery())) or 0)
    rows = list(db.scalars(
        base.offset((query.page - 1) * query.page_size).limit(query.page_size)
    ))
    values_map = _values_for_rows(db, rows, columns)
    return {
        "items": [_row_out(row, values_map.get(row.id)) for row in rows],
        "total": total,
        "page": query.page,
        "page_size": query.page_size,
        "pages": max(1, -(-total // query.page_size)) if query.page_size else 1,
    }


def _row_out(row: CustomDatasetRow, values: dict[str, Any] | None = None) -> dict:
    links: dict[str, str] = {}
    if row.well_id:
        links["wells"] = row.well_id
    if row.rig_id:
        links["rigs"] = row.rig_id
    if row.block_id:
        links["blocks"] = row.block_id
    return {
        "id": row.id,
        "row_no": row.row_no,
        "values": dict(values) if values is not None else dict(row.data or {}),
        "links": links,
        "replaced": bool(row.retired_by_import),
        "import_batch_id": row.import_batch_id,
        "is_deleted": bool(row.is_deleted),
        "created_by": row.created_by,
        "updated_by": row.updated_by,
        "created_at": row.created_at,
        "updated_at": row.updated_at,
        "revision": int(row.revision or 1),
        "record_date": row.record_date,
        "source_file_row": row.source_file_row,
    }


def get_row(db: Session, user: Any, dataset_id: str, row_id: str) -> dict:
    dataset = _dataset_or_404(db, user, dataset_id)
    row = db.get(CustomDatasetRow, row_id)
    if row is None or row.dataset_id != dataset.id or row.organization_id != user.organization_id:
        raise HTTPException(status_code=404, detail=f"Row {row_id} was not found in this dataset.")
    columns = _columns_of(db, dataset)
    values = _values_for_rows(db, [row], columns).get(row.id)
    return _row_out(row, values)


def _next_row_no(db: Session, dataset: CustomDataset) -> int:
    current = db.scalar(
        select(func.max(CustomDatasetRow.row_no)).where(CustomDatasetRow.dataset_id == dataset.id)
    )
    return int(current or 0) + 1


def _assert_key_free(db: Session, dataset: CustomDataset, columns: list[CustomDatasetColumn], clean: dict, exclude_row_id: str | None = None) -> None:
    business_key = _business_key_for(clean, columns)
    if business_key is not None:
        match = CustomDatasetRow.business_key == business_key
        legacy = _key_where(columns, clean, sqlite=db.get_bind().dialect.name == "sqlite")
        if legacy is not None:
            match = or_(match, and_(CustomDatasetRow.cells_migrated.is_(False), legacy))
        stmt = select(func.count()).select_from(CustomDatasetRow).where(
            CustomDatasetRow.dataset_id == dataset.id,
            CustomDatasetRow.organization_id == dataset.organization_id,
            CustomDatasetRow.is_deleted.is_(False),
            match,
        )
        if exclude_row_id:
            stmt = stmt.where(CustomDatasetRow.id != exclude_row_id)
        if db.scalar(stmt):
            keys = [column.label for column in columns if column.is_key]
            raise HTTPException(
                status_code=409,
                detail=f"A row with this {' / '.join(keys)} already exists in {dataset.name}.",
            )
        return
    clause = _key_where(columns, clean, sqlite=db.get_bind().dialect.name == "sqlite")
    if clause is None:
        return
    stmt = select(func.count()).select_from(CustomDatasetRow).where(
        CustomDatasetRow.dataset_id == dataset.id,
        CustomDatasetRow.is_deleted.is_(False),
        clause,
    )
    if exclude_row_id:
        stmt = stmt.where(CustomDatasetRow.id != exclude_row_id)
    if db.scalar(stmt):
        keys = [column.label for column in columns if column.is_key]
        raise HTTPException(
            status_code=409,
            detail=f"A row with this {' / '.join(keys)} already exists in {dataset.name}.",
        )


def create_row(db: Session, user: Any, dataset_id: str, payload: Any, request: Any = None) -> dict:
    dataset = _dataset_or_404(db, user, dataset_id, level="write")
    _require_editable(dataset)
    columns = _columns_of(db, dataset)
    clean, errors = validate_values(columns, payload.values)
    if errors:
        raise HTTPException(status_code=409, detail=_errors_message(errors, columns))
    if dataset.row_count >= MAX_ROWS_PER_DATASET:
        raise HTTPException(status_code=409, detail=f"{dataset.name} already holds its {MAX_ROWS_PER_DATASET:,}-row limit.")
    _assert_key_free(db, dataset, columns, clean)
    row = CustomDatasetRow(
        organization_id=user.organization_id,
        dataset_id=dataset.id,
        row_no=_next_row_no(db, dataset),
        data=_json_values(clean),
        created_by=actor_name(user),
        updated_by=actor_name(user),
    )
    db.add(row)
    dataset.row_count += 1
    dataset.updated_by = actor_name(user)
    if dataset.status == "draft":
        dataset.status = "active"
    db.flush()
    _write_cells(db, dataset, row, clean, columns)
    _sync_row_links(db, user, dataset, columns, row)
    audit.record(
        db, organization_id=user.organization_id, actor=user, action="create",
        entity_type="custom_dataset_row", entity_id=row.id, entity_label=dataset.name,
        summary=f"Added a row to {dataset.name} (row {row.row_no})", request=request,
    )
    _commit(db)
    values = _values_for_rows(db, [row], columns).get(row.id)
    return _row_out(row, values)


def update_row(db: Session, user: Any, dataset_id: str, row_id: str, payload: Any, request: Any = None) -> dict:
    dataset = _dataset_or_404(db, user, dataset_id, level="write")
    _require_editable(dataset)
    row = get_row_record(db, dataset, row_id)
    columns = _columns_of(db, dataset)
    if row.is_deleted:
        raise HTTPException(409, "Restore this row before editing it.")
    # Optimistic concurrency: a stale grid edit is a 409, not a silent overwrite.
    expected = getattr(payload, "expected_revision", None)
    if expected is None or int(expected) != int(row.revision or 1):
        raise HTTPException(
            status_code=409,
            detail=f"Row {row.row_no} changed since you loaded it (revision {row.revision}). Reload and retry.",
        )
    merged = dict(_typed_row_values(db, [row], columns).get(row.id, {}))
    merged.update(payload.values)
    clean, errors = validate_values(columns, merged, partial=False)
    if errors:
        raise HTTPException(status_code=409, detail=_errors_message(errors, columns))
    unknown = [key for key in payload.values if key not in {column.key for column in columns}]
    if unknown:
        raise HTTPException(status_code=409, detail=f"Not a column of this dataset: {', '.join(unknown)}.")
    _assert_key_free(db, dataset, columns, clean, exclude_row_id=row.id)
    row.data = _json_values(clean)
    row.revision = int(row.revision or 1) + 1
    row.updated_by = actor_name(user)
    dataset.updated_by = actor_name(user)
    db.flush()
    _write_cells(db, dataset, row, clean, columns)
    _sync_row_links(db, user, dataset, columns, row)
    audit.record(
        db, organization_id=user.organization_id, actor=user, action="update",
        entity_type="custom_dataset_row", entity_id=row.id, entity_label=dataset.name,
        summary=f"Edited row {row.row_no} of {dataset.name}", request=request,
    )
    _commit(db)
    values = _values_for_rows(db, [row], columns).get(row.id)
    return _row_out(row, values)


def delete_row(db: Session, user: Any, dataset_id: str, row_id: str, expected_revision: int, request: Any = None) -> None:
    dataset = _dataset_or_404(db, user, dataset_id, level="write")
    _require_editable(dataset)
    row = get_row_record(db, dataset, row_id)
    if expected_revision != row.revision:
        raise HTTPException(409, "Row revision changed. Reload before trying again.")
    if row.is_deleted:
        return
    row.revision += 1
    row.is_deleted = True
    row.deleted_at = _now()
    row.updated_by = actor_name(user)
    dataset.row_count = max(0, dataset.row_count - 1)
    dataset.updated_by = actor_name(user)
    audit.record(
        db, organization_id=user.organization_id, actor=user, action="delete",
        entity_type="custom_dataset_row", entity_id=row.id, entity_label=dataset.name,
        summary=f"Deleted row {row.row_no} from {dataset.name}", request=request,
    )
    _commit(db)


def restore_row(db: Session, user: Any, dataset_id: str, row_id: str, expected_revision: int, request: Any = None) -> dict:
    dataset = _dataset_or_404(db, user, dataset_id, level="write")
    _require_editable(dataset)
    row = get_row_record(db, dataset, row_id)
    if expected_revision != row.revision:
        raise HTTPException(409, "Row revision changed. Reload before trying again.")
    columns = _columns_of(db, dataset)
    if not row.is_deleted:
        values = _values_for_rows(db, [row], columns).get(row.id)
        return _row_out(row, values)
    if dataset.row_count >= MAX_ROWS_PER_DATASET:
        raise HTTPException(409, "Restoring would exceed the dataset row limit.")
    if row.retired_by_import:
        raise HTTPException(409, "Use Import history to restore a replaced dataset as a whole.")
    raw_values = _typed_row_values(db, [row], columns).get(row.id, {})
    _assert_key_free(db, dataset, columns, raw_values, exclude_row_id=row.id)
    row.is_deleted = False
    row.deleted_at = None
    row.revision = int(row.revision or 1) + 1
    row.updated_by = actor_name(user)
    dataset.row_count = dataset.row_count + 1
    dataset.updated_by = actor_name(user)
    audit.record(
        db, organization_id=user.organization_id, actor=user, action="restore",
        entity_type="custom_dataset_row", entity_id=row.id, entity_label=dataset.name,
        summary=f"Restored row {row.row_no} in {dataset.name}", request=request,
    )
    _commit(db)
    values = _values_for_rows(db, [row], columns).get(row.id)
    return _row_out(row, values)


def get_row_record(db: Session, dataset: CustomDataset, row_id: str) -> CustomDatasetRow:
    row = db.get(CustomDatasetRow, row_id)
    if row is None or row.dataset_id != dataset.id or row.organization_id != dataset.organization_id:
        raise HTTPException(status_code=404, detail=f"Row {row_id} was not found in this dataset.")
    return row


def _errors_message(errors: dict[str, str], columns: list[CustomDatasetColumn]) -> str:
    labels = {column.key: column.label for column in columns}
    parts = [f"{labels.get(key, key)}: {problem}" for key, problem in list(errors.items())[:6]]
    more = len(errors) - 6
    if more > 0:
        parts.append(f"and {more} more")
    return "This row has problems — " + "; ".join(parts)


# --------------------------------------------------------------------------
# Entity index & matching (§4: match, never create)
# --------------------------------------------------------------------------
_LINK_COLUMN = {
    "wells": ("well_id", Well, "well_code", "well_name", Well.is_deleted),
    "rigs": ("rig_id", Rig, "rig_code", "rig_name", Rig.is_deleted),
    "blocks": ("block_id", Block, "block_code", "block_name", Block.is_deleted),
}


def _link_column_of(db: Session, dataset: CustomDataset, column_key: str) -> CustomDatasetColumn:
    column = next((item for item in dataset.columns if item.key == column_key), None)
    if column is None:
        raise HTTPException(status_code=404, detail=f"This dataset has no column named {column_key!r}.")
    if not column.link_target:
        raise HTTPException(
            status_code=409,
            detail=f"{column.label} is not a link column. Set its link target in the designer first.",
        )
    return column


def _resolve_target(db: Session, organization_id: str, target_type: str, value: str) -> tuple[str | None, str]:
    """(target_id, match_status) — code first, then an unambiguous name."""
    if target_type not in _LINK_COLUMN:
        return None, "unmatched"
    _, model, code_attr, name_attr, deleted_attr = _LINK_COLUMN[target_type]
    needle = str(value or "").strip().lower()
    if not needle:
        return None, "unmatched"
    code_hit = db.scalar(
        select(model.id).where(
            model.organization_id == organization_id,
            func.lower(getattr(model, code_attr)) == needle,
            deleted_attr.is_(False),
        ).limit(2)
    )
    if code_hit:
        return code_hit, "auto"
    name_hits = list(db.scalars(
        select(model.id).where(
            model.organization_id == organization_id,
            func.lower(getattr(model, name_attr)) == needle,
            deleted_attr.is_(False),
        ).limit(3)
    ))
    if len(name_hits) == 1:
        return name_hits[0], "auto"
    if len(name_hits) > 1:
        return None, "ambiguous"
    return None, "unmatched"


def _upsert_link(
    db: Session,
    user: Any,
    dataset: CustomDataset,
    column: CustomDatasetColumn,
    value: str,
    target_id: str | None,
    status: str,
) -> CustomDatasetLink:
    link = db.scalar(
        select(CustomDatasetLink).where(
            CustomDatasetLink.dataset_id == dataset.id,
            CustomDatasetLink.column_key == column.key,
            CustomDatasetLink.value == value,
        )
    )
    if link is None:
        link = CustomDatasetLink(
            organization_id=user.organization_id,
            dataset_id=dataset.id,
            column_key=column.key,
            value=value,
        )
        db.add(link)
    link.target_type = column.link_target if target_id else ""
    link.target_id = target_id
    link.match_status = status
    if target_id:
        link.matched_by = actor_name(user)
        link.matched_at = _now()
    link.updated_at = _now()
    db.flush()
    return link


def _apply_link_to_rows(db: Session, dataset: CustomDataset, column: CustomDatasetColumn, value: str, target_id: str | None) -> None:
    fk_column, *_ = _LINK_COLUMN[column.link_target]
    expr = _typed_expr(column)
    db.execute(
        update(CustomDatasetRow)
        .where(
            CustomDatasetRow.dataset_id == dataset.id,
            CustomDatasetRow.is_deleted.is_(False),
            expr == value,
            getattr(CustomDatasetRow, fk_column).is_distinct_from(target_id),
        )
        .values(**{fk_column: target_id, "revision": CustomDatasetRow.revision + 1, "updated_at": _now()})
    )


def _sync_row_links(db: Session, user: Any, dataset: CustomDataset, columns: list[CustomDatasetColumn], row: CustomDatasetRow) -> dict[str, int]:
    """Resolve only this row for manual entry or paste."""
    stats = {"matched": 0, "ambiguous": 0, "unmatched": 0}
    for column in columns:
        if not column.link_target:
            continue
        value = str((row.data or {}).get(column.key) or "").strip()
        fk_column, *_ = _LINK_COLUMN[column.link_target]
        if not value:
            setattr(row, fk_column, None)
            continue
        link = db.scalar(
            select(CustomDatasetLink).where(
                CustomDatasetLink.dataset_id == dataset.id,
                CustomDatasetLink.column_key == column.key,
                CustomDatasetLink.value == value,
            )
        )
        if link is None or link.match_status in {"auto", "unmatched", "ambiguous"}:
            target_id, status = _resolve_target(db, user.organization_id, column.link_target, value)
            link = _upsert_link(db, user, dataset, column, value, target_id, status)
        setattr(row, fk_column, link.target_id)
        stats["matched" if link.target_id else "ambiguous" if link.match_status == "ambiguous" else "unmatched"] += 1
    db.flush()
    return stats


def refresh_links_core(db: Session, user: Any, dataset: CustomDataset, columns: list[CustomDatasetColumn]) -> dict:
    """The matching pass itself — no audit, no commit, safe inside an import."""
    matched_values = ambiguous = unmatched = 0
    for column in columns:
        if not column.link_target:
            continue
        expr = _typed_expr(column)
        values = list(db.scalars(
            select(expr)
            .where(
                CustomDatasetRow.dataset_id == dataset.id,
                CustomDatasetRow.is_deleted.is_(False),
                expr.is_not(None),
                expr != "",
            ).distinct()
        ))
        for value in values:
            value = str(value)
            existing = db.scalar(
                select(CustomDatasetLink).where(
                    CustomDatasetLink.dataset_id == dataset.id,
                    CustomDatasetLink.column_key == column.key,
                    CustomDatasetLink.value == value,
                )
            )
            if existing is not None and existing.match_status == "manual":
                _apply_link_to_rows(db, dataset, column, value, existing.target_id)
                continue
            target_id, status = _resolve_target(db, user.organization_id, column.link_target, value)
            _upsert_link(db, user, dataset, column, value, target_id, status)
            _apply_link_to_rows(db, dataset, column, value, target_id)
            if status == "auto":
                matched_values += 1
            elif status == "ambiguous":
                ambiguous += 1
            else:
                unmatched += 1
    return {"matched": matched_values, "ambiguous": ambiguous, "unmatched": unmatched}


def refresh_links(db: Session, user: Any, dataset_id: str, *, column_key: str = "") -> dict:
    """Re-run matching for every value of every link column (or one column)."""
    dataset = _dataset_or_404(db, user, dataset_id, level="write")
    _require_editable(dataset)
    columns = [
        column for column in _columns_of(db, dataset)
        if column.link_target and (not column_key or column.key == column_key)
    ]
    if column_key and not columns:
        _link_column_of(db, dataset, column_key)  # raises the named error
    stats = refresh_links_core(db, user, dataset, columns)
    audit.record(
        db, organization_id=user.organization_id, actor=user, action="match",
        entity_type="custom_dataset", entity_id=dataset.id, entity_label=dataset.name,
        summary=(
            f"Ran entity matching on {dataset.name}: {stats['matched']} matched, "
            f"{stats['ambiguous']} ambiguous, {stats['unmatched']} unmatched"
        ),
    )
    _commit(db)
    return stats


def set_target(db: Session, user: Any, dataset_id: str, payload: Any, request: Any = None) -> dict:
    dataset = _dataset_or_404(db, user, dataset_id, level="write")
    _require_editable(dataset)
    column = _link_column_of(db, dataset, payload.column)
    value = payload.value.strip()
    if not value:
        raise HTTPException(status_code=409, detail="Give the value you want to link.")
    if payload.target_id:
        fk, model, _, _, deleted_attr = _LINK_COLUMN[column.link_target]
        target = db.get(model, payload.target_id)
        if target is None or target.organization_id != user.organization_id or getattr(target, "is_deleted"):
            raise HTTPException(
                status_code=404,
                detail=f"That {column.link_target[:-1] if column.link_target.endswith('s') else column.link_target} "
                       "does not exist in this workspace.",
            )
        status, target_id = "manual", payload.target_id
    else:
        status, target_id = "unmatched", None
    _upsert_link(db, user, dataset, column, value, target_id, status)
    _apply_link_to_rows(db, dataset, column, value, target_id)
    audit.record(
        db, organization_id=user.organization_id, actor=user, action="match",
        entity_type="custom_dataset", entity_id=dataset.id, entity_label=dataset.name,
        summary=(
            f"{'Linked' if target_id else 'Unlinked'} {column.label} value {value!r} "
            f"on {dataset.name} ({status})"
        ),
        request=request,
    )
    _commit(db)
    return entities(db, user, dataset.id, column.key)


def entities(db: Session, user: Any, dataset_id: str, column_key: str) -> dict:
    dataset = _dataset_or_404(db, user, dataset_id)
    column = _link_column_of(db, dataset, column_key)
    expr = _typed_expr(column)
    counted = db.execute(
        select(expr.label("v"), func.count().label("n"))
        .where(
            CustomDatasetRow.dataset_id == dataset.id,
            CustomDatasetRow.is_deleted.is_(False),
            expr.is_not(None),
            expr != "",
        )
        .group_by(expr)
    ).all()
    links = {
        link.value: link
        for link in db.scalars(
            select(CustomDatasetLink).where(
                CustomDatasetLink.dataset_id == dataset.id,
                CustomDatasetLink.column_key == column.key,
            )
        )
    }
    _, model, _, name_attr, _ = _LINK_COLUMN[column.link_target]
    target_ids = {link.target_id for link in links.values() if link.target_id}
    labels: dict[str, str] = {}
    if target_ids:
        for target in db.scalars(select(model).where(model.id.in_(target_ids))):
            labels[target.id] = getattr(target, name_attr)
    items = []
    matched = ambiguous = unmatched = 0
    for value, count in sorted(counted, key=lambda pair: str(pair[0]).lower()):
        value = str(value)
        link = links.get(value)
        status = link.match_status if link else "unmatched"
        target_id = link.target_id if link else None
        if status == "manual" and target_id:
            matched += 1
        elif status == "auto" and target_id:
            matched += 1
        elif status == "ambiguous":
            ambiguous += 1
        else:
            unmatched += 1
        items.append({
            "value": value,
            "row_count": int(count),
            "target_type": link.target_type if link else "",
            "target_id": target_id,
            "target_label": labels.get(target_id, "") if target_id else "",
            "match_status": status,
        })
    return {
        "column": column.key,
        "link_target": column.link_target,
        "entities": items,
        "matched": matched,
        "ambiguous": ambiguous,
        "unmatched": unmatched,
    }


# --------------------------------------------------------------------------
# Export
# --------------------------------------------------------------------------
def _export_dataset(db, user, dataset_id):
    # Hold a shared dataset lock only while preparing the file. All grid writers
    # take the corresponding exclusive lock before changing rows or metadata.
    db.scalar(select(CustomDataset.id).where(
        CustomDataset.organization_id == user.organization_id, CustomDataset.id == dataset_id,
    ).with_for_update(read=True))
    return _dataset_or_404(db, user, dataset_id)


def _audit_export(db, user, dataset, total, fmt, request):
    audit.record(
        db, organization_id=user.organization_id, actor=user, action="export",
        entity_type="custom_dataset", entity_id=dataset.id, entity_label=dataset.name,
        summary=f"Exported {total} rows of {dataset.name} as {fmt.upper()}",
        request=request,
    )
    _commit(db)


def printable_rows(db, user, dataset_id, query, request):
    dataset = _export_dataset(db, user, dataset_id)
    result = query_rows(db, user, dataset_id, query.model_copy(update={"page": 1, "page_size": 1000}))
    if result["total"] > 1000:
        raise HTTPException(409, "PDF supports up to 1,000 rows. Narrow the filters or use CSV or XLSX.")
    _audit_export(db, user, dataset, result["total"], "PDF source", request)
    return result["items"]


def export_rows(db: Session, user: Any, dataset_id: str, query: Any, fmt: str, request: Any = None) -> Response:
    dataset = _export_dataset(db, user, dataset_id)
    columns = _columns_of(db, dataset)
    stmt = _rows_statement(db, user, dataset, columns, query)
    safe_name = re.sub(r"[^A-Za-z0-9._-]+", "-", dataset.name)[:80] or "dataset"
    stream = SpooledTemporaryFile(max_size=4 * 1024 * 1024)
    count = 0
    try:
        if fmt == "csv":
            text = io.TextIOWrapper(stream, encoding="utf-8-sig", newline="")
            append = csv.writer(text).writerow
            media = "text/csv"
        else:
            from openpyxl import Workbook

            workbook = Workbook(write_only=True)
            append = workbook.create_sheet(title=safe_name[:31]).append
            media = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        append([safe_csv_cell(column.label) for column in columns])
        for rows in db.scalars(stmt.execution_options(yield_per=250)).partitions(250):
            values = _values_for_rows(db, rows, columns)
            for row in rows:
                append([_export_cell(values[row.id].get(col.key), col) for col in columns])
            count += len(rows)
        if fmt == "csv":
            text.detach()
        else:
            workbook.save(stream)
        stream.seek(0)
        _audit_export(db, user, dataset, count, fmt, request)
    except Exception:
        stream.close()
        raise

    def chunks():
        try:
            while chunk := stream.read(65536):
                yield chunk
        finally:
            stream.close()

    return StreamingResponse(
        chunks(), media_type=media, background=BackgroundTask(stream.close),
        headers={"Content-Disposition": f'attachment; filename="{safe_name}.{fmt}"'},
    )


def _export_cell(value: Any, column: CustomDatasetColumn) -> Any:
    if value is None:
        return ""
    if column.data_type == "boolean":
        parsed = _parse_boolean(value)
        return "" if parsed is None else ("Yes" if parsed else "No")
    if column.data_type == "number":
        # Excel preserves at most 15 significant digits. Never round to the
        # display precision or turn long identifiers into approximate floats.
        try:
            number = Decimal(str(value))
            if number.is_finite():
                if len(number.as_tuple().digits) > 15 or abs(number) >= 10**15:
                    return format(number, "f")
                return value if isinstance(value, (int, float)) else format(number, "f")
        except InvalidOperation:
            pass
    return safe_csv_cell(value)


def list_grants(db: Session, user: Any, dataset_id: str) -> dict:
    dataset = _dataset_or_404(db, user, dataset_id, level="write")
    rows = list(db.scalars(
        select(CustomDatasetGrant)
        .where(CustomDatasetGrant.dataset_id == dataset.id)
        .order_by(CustomDatasetGrant.created_at)
    ))
    return {
        "dataset_id": dataset.id,
        "access_mode": dataset.access_mode or "workspace",
        "grants": [
            {
                "id": grant.id,
                "user_id": grant.user_id,
                "role_id": grant.role_id,
                "level": grant.level,
                "created_by": grant.created_by,
            }
            for grant in rows
        ],
    }


def replace_grants(db: Session, user: Any, dataset_id: str, grants: list[Any], request: Any = None) -> dict:
    """Replace a restricted dataset's sharing list (schema right required)."""
    dataset = _dataset_or_404(db, user, dataset_id, level="write")
    _require_editable(dataset)
    _require_schema_right(user)
    from app.models import Role, User

    seen_users: set[str] = set()
    seen_roles: set[str] = set()
    cleaned: list[tuple[str | None, str | None, str]] = []
    for item in grants:
        user_id = getattr(item, "user_id", None)
        role_id = getattr(item, "role_id", None)
        if bool(user_id) == bool(role_id):
            raise HTTPException(status_code=409, detail="Each grant names exactly one user or one role.")
        if user_id:
            if user_id in seen_users:
                raise HTTPException(status_code=409, detail="That user is granted twice.")
            seen_users.add(user_id)
            exists = db.scalar(select(User.id).where(
                User.id == user_id, User.organization_id == dataset.organization_id,
            ))
            if exists is None:
                raise HTTPException(status_code=409, detail=f"User {user_id} was not found in this workspace.")
        if role_id:
            if role_id in seen_roles:
                raise HTTPException(status_code=409, detail="That role is granted twice.")
            seen_roles.add(role_id)
            exists = db.scalar(select(Role.id).where(
                Role.id == role_id, Role.organization_id == dataset.organization_id,
            ))
            if exists is None:
                raise HTTPException(status_code=409, detail=f"Role {role_id} was not found in this workspace.")
        level = getattr(item, "level", "read")
        if level not in ("read", "write"):
            raise HTTPException(status_code=409, detail="A grant level must be read or write.")
        cleaned.append((user_id, role_id, level))
    db.execute(delete(CustomDatasetGrant).where(CustomDatasetGrant.dataset_id == dataset.id))
    for user_id, role_id, level in cleaned:
        db.add(CustomDatasetGrant(
            organization_id=dataset.organization_id,
            dataset_id=dataset.id,
            user_id=user_id,
            role_id=role_id,
            level=level,
            created_by=actor_name(user),
        ))
    db.flush()
    audit.record(
        db, organization_id=user.organization_id, actor=user, action="update",
        entity_type="custom_dataset", entity_id=dataset.id, entity_label=dataset.name,
        summary=f"Replaced access grants of {dataset.name} ({len(cleaned)} grant(s))",
        request=request,
    )
    _commit(db)
    return list_grants(db, user, dataset_id)


def row_history(db: Session, user: Any, dataset_id: str, row_id: str) -> dict:
    """Provenance + audited change history for one row (Package E §5.1.4)."""
    dataset = _dataset_or_404(db, user, dataset_id)
    row = get_row_record(db, dataset, row_id)
    columns = _columns_of(db, dataset)
    values = _values_for_rows(db, [row], columns).get(row.id, {})
    entries = list(db.scalars(
        select(AuditLog)
        .where(
            AuditLog.organization_id == user.organization_id,
            AuditLog.entity_type == "custom_dataset_row",
            AuditLog.entity_id == row.id,
        )
        .order_by(AuditLog.created_at.desc())
        .limit(100)
    ))
    return {
        "row_id": row.id,
        "row_no": row.row_no,
        "revision": int(row.revision or 1),
        "record_date": row.record_date.isoformat() if row.record_date else None,
        "source_file_row": row.source_file_row,
        "import_batch_id": row.import_batch_id,
        "is_deleted": bool(row.is_deleted),
        "created_by": row.created_by,
        "updated_by": row.updated_by,
        "created_at": row.created_at,
        "updated_at": row.updated_at,
        "values": values,
        "entries": [
            {
                "id": entry.id,
                "at": entry.created_at,
                "actor": entry.actor_name or entry.actor_email,
                "action": entry.action,
                "summary": entry.summary,
            }
            for entry in entries
        ],
    }


# --------------------------------------------------------------------------
# Reporting contract: data dictionary + bounded flat extract (Package E §5.4)
#
# One projected row = one logical record, keyed by stable machine keys (never
# display labels). The extract is incremental-safe: order by (updated_at, id)
# with a (since, cursor) high-water mark, tombstones when include_deleted,
# and a hard page bound — oversized output is segmented via has_more, never
# silently truncated. No live connection or credential is involved; this is
# an authenticated tenant-scoped API over the approved projection.
# --------------------------------------------------------------------------
def set_publication(db, user, dataset_id, payload, request):
    dataset = _dataset_or_404(db, user, dataset_id, level="write")
    if dataset.status != "active" or dataset.schema_version != payload.expected_schema_version:
        raise HTTPException(409, "Publication requires the current schema of an active dataset.")
    if payload.publish and any(c.key in RESERVED_KEYS for c in dataset.columns):
        raise HTTPException(409, "A field collides with reporting metadata. Review the schema first.")
    dataset.reporting_status = "published" if payload.publish else "draft"
    if payload.publish:
        dataset.reporting_published_at = _now()
        dataset.reporting_published_schema_version = dataset.schema_version
    dataset.updated_by = actor_name(user)
    audit.record(db, organization_id=user.organization_id, actor=user, action="update",
                 entity_type="custom_dataset", entity_id=dataset.id, entity_label=dataset.name,
                 summary=f"Reporting {dataset.reporting_status} for schema {dataset.schema_version}", request=request)
    _commit(db)
    return dataset_out(db, user, dataset_id)


def reporting_dictionary(db: Session, user: Any, dataset_id: str) -> dict:
    dataset = _dataset_or_404(db, user, dataset_id)
    columns = _columns_of(db, dataset)
    return {
        "dataset_id": dataset.id,
        "dataset_slug": dataset.slug,
        "dataset_name": dataset.name,
        "schema_version": dataset.schema_version,
        "reporting_status": dataset.reporting_status or "draft",
        "published_schema_version": dataset.reporting_published_schema_version,
        "fields": [
            {
                "key": column.key,
                "label": column.label,
                "data_type": column.data_type,
                "semantic": column.semantic or "",
                "unit": column.unit or "",
                "currency": column.currency or "",
                "required": bool(column.required),
                "nullable": not bool(column.required),
                "is_key": bool(column.is_key),
                "is_record_date": bool(column.is_record_date),
                "link_target": column.link_target or "",
                "agg_hint": column.agg_hint or "",
                "decimals": column.decimals,
                "position": column.position,
            }
            for column in columns
        ],
        "system_fields": [
            "dataset_id", "dataset_slug", "row_id", "row_no", "schema_version",
            "business_key", "record_date", "well_id", "rig_id", "block_id",
            "revision", "created_at", "updated_at", "is_deleted",
        ],
    }


def _parse_since(value: str) -> datetime:
    text = value.strip().replace("Z", "+00:00")
    try:
        moment = datetime.fromisoformat(text)
    except ValueError:
        raise HTTPException(status_code=409, detail=f"since={value!r} is not an ISO timestamp.") from None
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return moment.astimezone(timezone.utc)


def _utc_stamp(value):
    if not value:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc).isoformat()


def reporting_extract(
    db: Session,
    user: Any,
    dataset_id: str,
    *,
    since: str = "",
    through: str = "",
    cursor: str = "",
    limit: int = 1000,
    include_deleted: bool = False,
) -> dict:
    """Bounded flat extract for BI tools; see module notes above."""
    dataset = _export_dataset(db, user, dataset_id)
    if (dataset.status != "active" or dataset.reporting_status != "published"
            or dataset.reporting_published_schema_version != dataset.schema_version):
        raise HTTPException(409, "Publish the current schema of this active dataset before extracting.")
    if cursor and not since.strip():
        raise HTTPException(409, "A cursor requires the matching since timestamp.")
    columns = _columns_of(db, dataset)
    page_size = max(1, min(int(limit or 1000), 5000))
    stmt = select(CustomDatasetRow).where(
        CustomDatasetRow.organization_id == user.organization_id,
        CustomDatasetRow.dataset_id == dataset.id,
    )
    if not include_deleted:
        stmt = stmt.where(CustomDatasetRow.is_deleted.is_(False))
    since_moment = _parse_since(since) if since.strip() else None
    upper = _parse_since(through) if through else _now()
    if upper > _now() or (since_moment and since_moment > upper):
        raise HTTPException(409, "The reporting time window is invalid.")
    stmt = stmt.where(CustomDatasetRow.updated_at <= upper)
    if since_moment is not None:
        stmt = stmt.where(or_(
            CustomDatasetRow.updated_at > since_moment,
            and_(CustomDatasetRow.updated_at == since_moment, CustomDatasetRow.id > cursor),
        ))
    rows = list(db.scalars(
        stmt.order_by(CustomDatasetRow.updated_at, CustomDatasetRow.id).limit(page_size + 1)
    ))
    has_more = len(rows) > page_size
    rows = rows[:page_size]
    values_map = _values_for_rows(db, rows, columns)
    flat_rows: list[dict[str, Any]] = []
    for row in rows:
        flat: dict[str, Any] = {
            "dataset_id": dataset.id,
            "dataset_slug": dataset.slug,
            "row_id": row.id,
            "row_no": row.row_no,
            "schema_version": row.schema_version or dataset.schema_version,
            "business_key": row.business_key,
            "record_date": row.record_date.isoformat() if row.record_date else None,
            "well_id": row.well_id,
            "rig_id": row.rig_id,
            "block_id": row.block_id,
            "revision": int(row.revision or 1),
            "created_at": _utc_stamp(row.created_at),
            "updated_at": _utc_stamp(row.updated_at),
            "is_deleted": bool(row.is_deleted),
        }
        values = values_map.get(row.id, {})
        for column in columns:
            flat[column.key] = values.get(column.key)
        flat_rows.append(flat)
    last = rows[-1] if rows else None
    return {
        "dataset_id": dataset.id,
        "dataset_slug": dataset.slug,
        "schema_version": dataset.schema_version,
        "rows": flat_rows,
        "returned": len(flat_rows),
        "has_more": has_more,
        "next_since": _utc_stamp(last.updated_at) if last else (since or None),
        "through": _utc_stamp(upper),
        "next_cursor": last.id if last else cursor,
    }
