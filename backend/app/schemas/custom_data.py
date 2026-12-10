"""Contracts for Backdated Records: datasets, columns, rows, imports, links."""

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

DataType = Literal["text", "number", "date", "datetime", "boolean", "select"]
LinkTarget = Literal["", "wells", "rigs", "blocks"]
DatasetStatus = Literal["draft", "active", "archived"]
ImportMode = Literal["append", "update", "upsert", "replace"]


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

    @field_validator("key", "label", "options", "prefix", "suffix", "help_text", mode="before")
    @classmethod
    def trim_text(cls, value: Any) -> Any:
        return _trim(value)


class ColumnOut(ColumnIn):
    id: str
    position: int


class SchemaPut(_Strict):
    columns: list[ColumnIn] = Field(min_length=1)


# --------------------------------------------------------------------------
# Datasets
# --------------------------------------------------------------------------
class DatasetCreate(_Strict):
    name: str = Field(min_length=1, max_length=160)
    description: str = Field(default="", max_length=1000)
    template: str = Field(default="", max_length=60)
    columns: list[ColumnIn] = Field(default_factory=list)

    @field_validator("name", "description", mode="before")
    @classmethod
    def trim_text(cls, value: Any) -> Any:
        return _trim(value)


class DatasetUpdate(_Strict):
    name: str | None = Field(default=None, min_length=1, max_length=160)
    description: str | None = Field(default=None, max_length=1000)
    status: DatasetStatus | None = None

    @field_validator("name", "description", mode="before")
    @classmethod
    def trim_text(cls, value: Any) -> Any:
        return _trim(value)


class ImportSummary(_Strict):
    id: str
    mode: str
    file_name: str
    status: str
    total_rows: int
    imported_rows: int
    skipped_rows: int
    created_by: str
    created_at: datetime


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
    page: int = Field(default=1, ge=1)
    page_size: int = Field(default=50, ge=1, le=1000)
    search: str = Field(default="", max_length=200)
    filters: list[FilterIn] = Field(default_factory=list)
    filter_logic: Literal["AND", "OR"] = "AND"
    sorts: list[SortIn] = Field(default_factory=list)
    include_deleted: bool = False


class RowOut(_Strict):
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


class RowsPageOut(_Strict):
    items: list[RowOut]
    total: int
    page: int
    page_size: int
    pages: int


class RowIn(_Strict):
    values: dict[str, Any] = Field(default_factory=dict)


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
    error_policy: Literal["skip", "block"] = "skip"
    date_order: Literal["dmy", "mdy", "iso"] = "dmy"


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


class ImportListOut(_Strict):
    items: list[ImportSummary]
    total: int


# --------------------------------------------------------------------------
# Starter templates
# --------------------------------------------------------------------------
class StarterTemplateOut(_Strict):
    key: str
    name: str
    description: str
    columns: list[ColumnIn]
