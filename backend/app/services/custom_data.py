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
from typing import Any

from fastapi import HTTPException, Response
from sqlalchemy import (
    Boolean,
    Date,
    DateTime,
    Numeric,
    String,
    and_,
    cast,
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
    slugify,
)
from app.services import audit

# Column keys that collide with the physical row table are refused outright.
RESERVED_KEYS = frozenset({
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
def _parse_number(raw: Any) -> float | None:
    if raw is None or raw == "":
        return None
    if isinstance(raw, bool):
        raise InvalidOperation
    if isinstance(raw, (int, float)):
        return float(raw)
    text = str(raw).strip().replace(",", "")
    if not text:
        return None
    value = Decimal(text)
    return float(value)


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
        return date.fromisoformat(text[:10]).isoformat()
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
            return round(value, column.decimals), None
        if column.data_type == "date":
            return _parse_date(raw, date_order), None
        if column.data_type == "datetime":
            return _parse_datetime(raw), None
        if column.data_type == "boolean":
            return _parse_boolean(raw), None
        text = str(raw).strip()
        if column.data_type == "select":
            options = [line.strip() for line in column.options.splitlines() if line.strip()]
            if options and text not in options:
                return None, f"Must be one of: {', '.join(options)}"
        return text, None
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
            clauses.append(expr == value)
    return and_(*clauses)


# --------------------------------------------------------------------------
# Dataset lookups & lifecycle
# --------------------------------------------------------------------------
def _dataset_or_404(db: Session, user: Any, dataset_id: str, *, include_deleted: bool = False) -> CustomDataset:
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
        created_by=actor_name(user),
        updated_by=actor_name(user),
    )
    db.add(dataset)
    db.flush()
    _write_columns(db, user, dataset, columns_in, existing={})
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
        if key in RESERVED_KEYS:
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
            if dataset.row_count > 0 and column.data_type != data_type:
                raise HTTPException(
                    status_code=409,
                    detail=f"Column {key}: the type cannot change while the dataset holds rows. Add a new column instead.",
                )
            column.label = str(data.get("label") or key)
            column.data_type = data_type
            column.updated_at = _now()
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
    # Removing a column that holds data would strand the uploaded values.
    if dataset.row_count > 0:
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
    # Sessions run with expire_on_commit=False, so the cached relationship
    # would answer dataset_out with the pre-write column list; drop it.
    db.expire(dataset, ["columns"])
    dataset.schema_version += 1


def put_schema(db: Session, user: Any, dataset_id: str, payload: Any, request: Any = None) -> dict:
    dataset = _dataset_or_404(db, user, dataset_id)
    _require_editable(dataset)
    if len(payload.columns) > MAX_COLUMNS:
        raise HTTPException(status_code=409, detail=f"A dataset can hold at most {MAX_COLUMNS} columns.")
    existing = {column.key: column for column in _columns_of(db, dataset)}
    _write_columns(db, user, dataset, payload.columns, existing=existing)
    dataset.updated_by = actor_name(user)
    audit.record(
        db, organization_id=user.organization_id, actor=user, action="update",
        entity_type="custom_dataset", entity_id=dataset.id, entity_label=dataset.name,
        summary=f"Updated the schema of {dataset.name} ({len(payload.columns)} columns, version {dataset.schema_version})",
        request=request,
    )
    _commit(db)
    return dataset_out(db, user, dataset.id)


def update_dataset(db: Session, user: Any, dataset_id: str, payload: Any, request: Any = None) -> dict:
    dataset = _dataset_or_404(db, user, dataset_id)
    if payload.status is None:
        _require_editable(dataset)
    if payload.name is not None and payload.name != dataset.name:
        dataset.name = payload.name
        dataset.name_key = " ".join(payload.name.split()).lower()
    if payload.description is not None:
        dataset.description = payload.description
    if payload.status is not None and payload.status != dataset.status:
        dataset.status = payload.status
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
    dataset = _dataset_or_404(db, user, dataset_id)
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
    dataset = _dataset_or_404(db, user, dataset_id, include_deleted=True)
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
    dataset = _dataset_or_404(db, user, dataset_id, include_deleted=True)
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
    last = db.scalar(
        select(CustomDatasetImport)
        .where(CustomDatasetImport.organization_id == org)
        .order_by(CustomDatasetImport.created_at.desc())
        .limit(1)
    )
    linked = int(db.scalar(
        select(func.count()).select_from(CustomDatasetRow).where(
            CustomDatasetRow.organization_id == org,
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
        for item in datasets
    ]


# --------------------------------------------------------------------------
# Row queries
# --------------------------------------------------------------------------
def _typed_expr(column: CustomDatasetColumn, *, sqlite: bool = False):
    return column_expression(column.key, column.data_type, CustomDatasetRow.data, sqlite=sqlite)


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
        return coerced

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


def query_rows(db: Session, user: Any, dataset_id: str, query: Any) -> dict:
    dataset = _dataset_or_404(db, user, dataset_id)
    columns = _columns_of(db, dataset)
    by_key = {column.key: column for column in columns}
    clauses = [
        CustomDatasetRow.dataset_id == dataset.id,
        CustomDatasetRow.organization_id == user.organization_id,
    ]
    if not query.include_deleted:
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
    total = int(db.scalar(select(func.count()).select_from(base.subquery())) or 0)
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
    rows = list(db.scalars(
        base.order_by(*order).offset((query.page - 1) * query.page_size).limit(query.page_size)
    ))
    return {
        "items": [_row_out(row) for row in rows],
        "total": total,
        "page": query.page,
        "page_size": query.page_size,
        "pages": max(1, -(-total // query.page_size)) if query.page_size else 1,
    }


def _row_out(row: CustomDatasetRow) -> dict:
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
        "values": dict(row.data or {}),
        "links": links,
        "import_batch_id": row.import_batch_id,
        "is_deleted": bool(row.is_deleted),
        "created_by": row.created_by,
        "updated_by": row.updated_by,
        "created_at": row.created_at,
        "updated_at": row.updated_at,
    }


def get_row(db: Session, user: Any, dataset_id: str, row_id: str) -> dict:
    dataset = _dataset_or_404(db, user, dataset_id)
    row = db.get(CustomDatasetRow, row_id)
    if row is None or row.dataset_id != dataset.id or row.organization_id != user.organization_id:
        raise HTTPException(status_code=404, detail=f"Row {row_id} was not found in this dataset.")
    return _row_out(row)


def _next_row_no(db: Session, dataset: CustomDataset) -> int:
    current = db.scalar(
        select(func.max(CustomDatasetRow.row_no)).where(CustomDatasetRow.dataset_id == dataset.id)
    )
    return int(current or 0) + 1


def _assert_key_free(db: Session, dataset: CustomDataset, columns: list[CustomDatasetColumn], clean: dict, exclude_row_id: str | None = None) -> None:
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
    dataset = _dataset_or_404(db, user, dataset_id)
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
        data=clean,
        created_by=actor_name(user),
        updated_by=actor_name(user),
    )
    db.add(row)
    dataset.row_count += 1
    dataset.updated_by = actor_name(user)
    if dataset.status == "draft":
        dataset.status = "active"
    db.flush()
    _sync_row_links(db, user, dataset, columns, row)
    audit.record(
        db, organization_id=user.organization_id, actor=user, action="create",
        entity_type="custom_dataset_row", entity_id=row.id, entity_label=dataset.name,
        summary=f"Added a row to {dataset.name} (row {row.row_no})", request=request,
    )
    _commit(db)
    return _row_out(row)


def update_row(db: Session, user: Any, dataset_id: str, row_id: str, payload: Any, request: Any = None) -> dict:
    dataset = _dataset_or_404(db, user, dataset_id)
    _require_editable(dataset)
    row = get_row_record(db, dataset, row_id)
    columns = _columns_of(db, dataset)
    merged = dict(row.data or {})
    merged.update(payload.values)
    clean, errors = validate_values(columns, merged, partial=False)
    if errors:
        raise HTTPException(status_code=409, detail=_errors_message(errors, columns))
    unknown = [key for key in payload.values if key not in {column.key for column in columns}]
    if unknown:
        raise HTTPException(status_code=409, detail=f"Not a column of this dataset: {', '.join(unknown)}.")
    _assert_key_free(db, dataset, columns, clean, exclude_row_id=row.id)
    row.data = clean
    row.updated_by = actor_name(user)
    dataset.updated_by = actor_name(user)
    _sync_row_links(db, user, dataset, columns, row)
    audit.record(
        db, organization_id=user.organization_id, actor=user, action="update",
        entity_type="custom_dataset_row", entity_id=row.id, entity_label=dataset.name,
        summary=f"Edited row {row.row_no} of {dataset.name}", request=request,
    )
    _commit(db)
    return _row_out(row)


def delete_row(db: Session, user: Any, dataset_id: str, row_id: str, request: Any = None) -> None:
    dataset = _dataset_or_404(db, user, dataset_id)
    _require_editable(dataset)
    row = get_row_record(db, dataset, row_id)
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


def restore_row(db: Session, user: Any, dataset_id: str, row_id: str, request: Any = None) -> dict:
    dataset = _dataset_or_404(db, user, dataset_id)
    _require_editable(dataset)
    row = get_row_record(db, dataset, row_id)
    if not row.is_deleted:
        return _row_out(row)
    columns = _columns_of(db, dataset)
    _assert_key_free(db, dataset, columns, dict(row.data or {}), exclude_row_id=row.id)
    row.is_deleted = False
    row.deleted_at = None
    row.updated_by = actor_name(user)
    dataset.row_count = dataset.row_count + 1
    dataset.updated_by = actor_name(user)
    audit.record(
        db, organization_id=user.organization_id, actor=user, action="restore",
        entity_type="custom_dataset_row", entity_id=row.id, entity_label=dataset.name,
        summary=f"Restored row {row.row_no} in {dataset.name}", request=request,
    )
    _commit(db)
    return _row_out(row)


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
        )
        .values(**{fk_column: target_id})
    )


def _sync_row_links(db: Session, user: Any, dataset: CustomDataset, columns: list[CustomDatasetColumn], row: CustomDatasetRow) -> None:
    """Resolve the link values of one row (manual add/edit path)."""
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
    db.flush()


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
    dataset = _dataset_or_404(db, user, dataset_id)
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
    dataset = _dataset_or_404(db, user, dataset_id)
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
def export_rows(db: Session, user: Any, dataset_id: str, query: Any, fmt: str, request: Any = None) -> Response:
    if fmt not in {"csv", "xlsx"}:
        raise HTTPException(status_code=409, detail="Export format must be csv or xlsx.")
    dataset = _dataset_or_404(db, user, dataset_id)
    columns = _columns_of(db, dataset)
    items = fetch_all_rows(db, user, dataset_id, query)
    labels = [safe_csv_cell(column.label) for column in columns]
    safe_name = re.sub(r"[^A-Za-z0-9._-]+", "-", dataset.name)[:80] or "dataset"
    if fmt == "csv":
        buffer = io.StringIO()
        buffer.write("\ufeff")
        writer = csv.writer(buffer, lineterminator="\r\n")
        writer.writerow(labels)
        for item in items:
            writer.writerow([
                _export_cell(item["values"].get(column.key), column) for column in columns
            ])
        content = buffer.getvalue().encode("utf-8")
        media = "text/csv; charset=utf-8"
        filename = f"{safe_name}.csv"
    else:
        from openpyxl import Workbook

        workbook = Workbook(write_only=True)
        sheet = workbook.create_sheet(title=safe_name[:31])
        sheet.append(labels)
        for item in items:
            sheet.append([
                _export_cell(item["values"].get(column.key), column) for column in columns
            ])
        stream = io.BytesIO()
        workbook.save(stream)
        content = stream.getvalue()
        media = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        filename = f"{safe_name}.xlsx"
    audit.record(
        db, organization_id=user.organization_id, actor=user, action="export",
        entity_type="custom_dataset", entity_id=dataset.id, entity_label=dataset.name,
        summary=f"Exported {len(items)} rows of {dataset.name} as {fmt.upper()}",
        request=request,
    )
    _commit(db)
    return Response(
        content=content,
        media_type=media,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


def _export_cell(value: Any, column: CustomDatasetColumn) -> Any:
    if value is None:
        return ""
    if column.data_type == "boolean":
        return "Yes" if value else "No"
    if column.data_type == "number" and isinstance(value, (int, float)):
        return round(float(value), column.decimals)
    return safe_csv_cell(value)


def fetch_all_rows(db: Session, user: Any, dataset_id: str, query: Any) -> list[dict]:
    """Every matching row, paged internally — used by the XLSX/CSV writers."""
    result: list[dict] = []
    page = 1
    while True:
        page_query = type(query)(
            page=page,
            page_size=1000,
            search=query.search,
            filters=query.filters,
            filter_logic=query.filter_logic,
            sorts=query.sorts,
            include_deleted=query.include_deleted,
        )
        chunk = query_rows(db, user, dataset_id, page_query)
        result.extend(chunk["items"])
        if page >= chunk["pages"]:
            return result
        page += 1
