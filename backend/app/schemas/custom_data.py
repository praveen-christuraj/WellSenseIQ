"""Contracts for Backdated Records: datasets, columns, rows, imports, links."""

from datetime import date, datetime
from decimal import Decimal
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

DataType = Literal["text", "number", "date", "datetime", "boolean", "select"]
LinkTarget = Literal["", "wells", "rigs", "blocks"]
DatasetStatus = Literal["draft", "active", "archived"]
ImportMode = Literal["append", "update", "upsert", "replace"]
AccessMode = Literal["workspace", "restricted"]
ColumnSemantic = Literal["", "integer", "quantity", "percentage", "money", "code"]


def _trim(value: Any) -> Any:
    return value.strip() if isinstance(value, str) else value


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


# --------------------------------------------------------------------------
# Columns & schema
# --------------------------------------------------------------------------
class ColumnIn(_Strict):
    key: str = Field(min_length=1, max_length=60)
    label: str = Field(min_length=1, max_length=120)
    data_type: DataType
    required: bool = False
    is_key: bool = False
    options: str = Field(default="", max_length=4000)
    decimals: int = Field(default=2, ge=0, le=8)
    prefix: str = Field(default="", max_length=10)
    suffix: str = Field(default="", max_length=10)
    width: int = Field(default=0, ge=0, le=1000)
    default_visible: bool = True
    filterable: bool = True
    sortable: bool = True
    agg_hint: Literal["", "none", "sum", "avg", "min", "max", "count"] = ""
    link_target: LinkTarget = ""
    help_text: str = Field(default="", max_length=200)
    # Typed-store semantics (Package D/E): declared unit/currency are carried
    # through untouched; bounds and the record-date designation are enforced
    # by the service on every write path.
    unit: str = Field(default="", max_length=40)
    currency: str = Field(default="", max_length=10)
    semantic: ColumnSemantic = ""
    min_value: Decimal | None = None
    max_value: Decimal | None = None
    is_record_date: bool = False

    @field_validator("key", "label", "options", "prefix", "suffix", "help_text", mode="before")
    @classmethod
    def trim_text(cls, value: Any) -> Any:
        return _trim(value)


class ColumnOut(ColumnIn):
    id: str
    position: int


# --------------------------------------------------------------------------
# Datasets
# --------------------------------------------------------------------------
class DatasetCreate(_Strict):
    name: str = Field(min_length=1, max_length=160)
    description: str = Field(default="", max_length=1000)
    template: str = Field(default="", max_length=60)
    columns: list[ColumnIn] = Field(default_factory=list)
    # None -> the service default: restricted to the creator and workspace
    # administrators until shared through dataset grants (Package D §5.3).
    access_mode: AccessMode | None = None

    @field_validator("name", "description", mode="before")
    @classmethod
    def trim_text(cls, value: Any) -> Any:
        return _trim(value)


class DatasetUpdate(_Strict):
    name: str | None = Field(default=None, min_length=1, max_length=160)
    description: str | None = Field(default=None, max_length=1000)
    status: DatasetStatus | None = None
    access_mode: AccessMode | None = None

    @field_validator("name", "description", mode="before")
    @classmethod
    def trim_text(cls, value: Any) -> Any:
        return _trim(value)


class SchemaPut(_Strict):
    expected_schema_version: int = Field(ge=1)
    metadata: DatasetUpdate | None = None
    columns: list[ColumnIn] = Field(min_length=1)


class PasteIn(_Strict):
    rows: list[dict[str, str]] = Field(min_length=1, max_length=500)
    expected_schema_version: int = Field(ge=1)
    token: str = Field(min_length=12, max_length=90, pattern=r"^[a-zA-Z0-9_-]+$")


class PublicationIn(_Strict):
    publish: bool
    expected_schema_version: int = Field(ge=1)


class ImportSummary(_Strict):
    recoverable: bool = False
    id: str
    mode: str
    file_name: str
    status: str
    total_rows: int
    imported_rows: int
    skipped_rows: int
    created_by: str
    created_at: datetime
    # Package E: typed per-mode counts and the retained mapping, so a loader
    # can re-apply the exact mapping a previous version of the file used.
    schema_version: int = 1
    inserted_rows: int = 0
    updated_rows: int = 0
    unchanged_rows: int = 0
    conflict_rows: int = 0
    deleted_rows: int = 0
    unmatched_rows: int = 0
    mapping: dict[str, str] | None = None


class DatasetSummaryOut(_Strict):
    id: str
    name: str
    slug: str
    description: str
    status: DatasetStatus
    schema_version: int
    row_count: int
    column_count: int
    link_targets: list[str]
    created_by: str
    updated_by: str
    created_at: datetime
    updated_at: datetime
    last_import: ImportSummary | None = None
    access_mode: AccessMode = "workspace"
    reporting_status: str = "draft"


class DatasetOut(DatasetSummaryOut):
    columns: list[ColumnOut]


class DeletedDatasetOut(_Strict):
    id: str
    name: str
    status: DatasetStatus
    row_count: int
    column_count: int
    deleted_at: datetime | None
    deleted_by: str


class OverviewOut(_Strict):
    dataset_count: int
    draft_count: int
    archived_count: int
    row_count: int
    linked_row_count: int
    last_import_at: datetime | None
    last_import_file: str


# --------------------------------------------------------------------------
# Rows
# --------------------------------------------------------------------------
class FilterIn(_Strict):
    column: str = Field(min_length=1, max_length=60)
    operator: Literal[
        "eq", "ne", "gt", "gte", "lt", "lte", "contains", "not_contains",
        "starts_with", "ends_with", "in", "not_in", "between", "is_blank", "is_not_blank",
    ]
    value: str = Field(default="", max_length=500)
    value2: str = Field(default="", max_length=500)


class SortIn(_Strict):
    column: str = Field(min_length=1, max_length=60)
    direction: Literal["asc", "desc"] = "asc"


class RowsQuery(_Strict):
    deleted_only: bool = False
    page: int = Field(default=1, ge=1)
    page_size: int = Field(default=50, ge=1, le=1000)
    search: str = Field(default="", max_length=200)
    filters: list[FilterIn] = Field(default_factory=list)
    filter_logic: Literal["AND", "OR"] = "AND"
    sorts: list[SortIn] = Field(default_factory=list)
    include_deleted: bool = False


class RowOut(_Strict):
    replaced: bool = False
    id: str
    row_no: int
    values: dict[str, Any]
    links: dict[str, str] = Field(default_factory=dict)
    import_batch_id: str | None = None
    is_deleted: bool = False
    created_by: str
    updated_by: str
    created_at: datetime
    updated_at: datetime
    revision: int = 1
    record_date: date | None = None
    source_file_row: int | None = None


class RowsPageOut(_Strict):
    items: list[RowOut]
    total: int
    page: int
    page_size: int
    pages: int


class RowIn(_Strict):
    values: dict[str, Any] = Field(default_factory=dict)
    # Optimistic concurrency for grid edits (Package D): stale saves get 409.
    expected_revision: int | None = Field(default=None, ge=1)


# --------------------------------------------------------------------------
# Entities (the link index)
# --------------------------------------------------------------------------
class EntityOut(_Strict):
    value: str
    row_count: int
    target_type: str
    target_id: str | None
    target_label: str
    match_status: str


class EntitiesOut(_Strict):
    column: str
    link_target: str
    entities: list[EntityOut]
    matched: int
    ambiguous: int
    unmatched: int


class MatchRunIn(_Strict):
    column: str = Field(min_length=1, max_length=60)


class SetTargetIn(_Strict):
    column: str = Field(min_length=1, max_length=60)
    value: str = Field(min_length=1, max_length=500)
    target_id: str | None = None  # None clears the match back to unmatched


# --------------------------------------------------------------------------
# Imports
# --------------------------------------------------------------------------
class CommitIn(_Strict):
    mapping: dict[str, str] = Field(default_factory=dict)  # file header -> column key ("" = ignore)
    mode: ImportMode = "append"
    error_policy: Literal["skip", "block"] = "block"
    date_order: Literal["dmy", "mdy", "iso"] = "dmy"
    # Package E import guards: a client-generated single-use token makes
    # retries replay the original result; the preview's schema version makes
    # stale previews fail; replace needs the replace right plus an explicit
    # confirmation of the live-row deletion count.
    idempotency_key: str = Field(default="", max_length=120)
    expected_schema_version: int | None = Field(default=None, ge=1)
    confirm_replace: bool = False
    expected_deletions: int | None = Field(default=None, ge=0)


class PreviewOut(_Strict):
    file_name: str
    file_size: int
    file_sha256: str
    headers: list[str]
    mapping: dict[str, str]
    total_rows: int
    valid_rows: int
    error_rows: int
    duplicate_rows: int
    errors: list[dict[str, Any]]
    sample: list[dict[str, Any]]
    date_order: str
    same_file_warning: str = ""
    # Package E: commit echoes these back so a schema change (or a replace
    # count that moved) since preview is rejected instead of silently applied.
    schema_version: int = 1
    live_rows: int = 0
    replacement_token: str = ""


class CommitOut(_Strict):
    import_id: str
    mode: str
    status: str
    total_rows: int
    imported_rows: int
    skipped_rows: int
    errors: list[dict[str, Any]]
    duplicates: int
    links_matched: int
    same_file_warning: str
    inserted_rows: int = 0
    updated_rows: int = 0
    unchanged_rows: int = 0
    conflict_rows: int = 0
    deleted_rows: int = 0
    replayed: bool = False


class ImportListOut(_Strict):
    items: list[ImportSummary]
    total: int


# --------------------------------------------------------------------------
# Row history & reporting contract (Package E)
# --------------------------------------------------------------------------
class RowHistoryEntry(_Strict):
    id: str
    at: datetime
    actor: str
    action: str
    summary: str


class RowHistoryOut(_Strict):
    row_id: str
    row_no: int
    revision: int
    record_date: date | None = None
    source_file_row: int | None = None
    import_batch_id: str | None = None
    is_deleted: bool = False
    created_by: str
    updated_by: str
    created_at: datetime
    updated_at: datetime
    values: dict[str, Any] = Field(default_factory=dict)
    entries: list[RowHistoryEntry] = Field(default_factory=list)


class ReportingFieldOut(_Strict):
    key: str
    label: str
    data_type: str
    semantic: str = ""
    unit: str = ""
    currency: str = ""
    required: bool = False
    nullable: bool = True
    is_key: bool = False
    is_record_date: bool = False
    link_target: str = ""
    agg_hint: str = ""
    decimals: int = 2
    position: int = 0


class ReportingDictionaryOut(_Strict):
    dataset_id: str
    dataset_slug: str
    dataset_name: str
    schema_version: int
    reporting_status: str = "draft"
    published_schema_version: int | None = None
    fields: list[ReportingFieldOut] = Field(default_factory=list)
    system_fields: list[str] = Field(default_factory=list)


class ReportingExtractOut(_Strict):
    through: str
    dataset_id: str
    dataset_slug: str
    schema_version: int
    rows: list[dict[str, Any]] = Field(default_factory=list)
    returned: int
    has_more: bool = False
    next_since: str | None = None
    next_cursor: str = ""


# --------------------------------------------------------------------------
# Dataset grants (restricted datasets)
# --------------------------------------------------------------------------
class GrantIn(_Strict):
    user_id: str | None = Field(default=None, max_length=36)
    role_id: str | None = Field(default=None, max_length=36)
    level: Literal["read", "write"] = "read"


class GrantsPut(_Strict):
    grants: list[GrantIn] = Field(default_factory=list, max_length=500)


class GrantOut(_Strict):
    id: str
    user_id: str | None = None
    role_id: str | None = None
    level: str
    created_by: str = ""


class GrantsOut(_Strict):
    dataset_id: str
    access_mode: AccessMode = "workspace"
    grants: list[GrantOut] = Field(default_factory=list)


# --------------------------------------------------------------------------
# Starter templates
# --------------------------------------------------------------------------
class StarterTemplateOut(_Strict):
    key: str
    name: str
    description: str
    columns: list[ColumnIn]
