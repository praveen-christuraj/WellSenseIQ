"""Backdated Records: user-defined tables for historical well data.

A **dataset** is a named custom table: the workspace defines its columns
(typed, column-wise — never a JSON blob) and uploads rows from the backdated
workbooks the costing modules never captured. Row *values* are the one place a
JSON document legitimately lives, because only the user knows its shape; every
value is validated against the declared type before it is written.

History is deliberately isolated: nothing in this module writes to ``wells``,
``rigs`` or ``blocks``. A link column may *match* a row to a master record that
already exists (preferring the unique code, refusing to guess an ambiguous
name), and the resolved id is denormalised onto the row so the Report Builder
can join through the existing one-hop foreign-key machinery. Unmatched rows
simply stay text and still report.

Every table is scoped by ``organization_id``, carries the standard audit
columns, and follows the platform's two-step soft-delete lifecycle at the
dataset level.
"""

from datetime import date, datetime
from decimal import Decimal
from uuid import uuid4

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models.entities import now

DATASET_STATUSES = ("draft", "active", "archived")
DATA_TYPES = ("text", "number", "date", "datetime", "boolean", "select")
LINK_TARGETS = ("", "wells", "rigs", "blocks")
IMPORT_MODES = ("append", "update", "upsert", "replace")
IMPORT_STATUSES = ("committed", "failed", "rolled_back")
MATCH_STATUSES = ("auto", "manual", "ambiguous", "unmatched")
AGG_HINTS = ("", "none", "sum", "avg", "min", "max", "count")

# JSON is JSONB on PostgreSQL (typed operators, GIN-friendly later) and plain
# JSON on SQLite for the local smoke path.
JSON_VALUE = JSON().with_variant(JSONB(), "postgresql")

# Caps that keep one dataset's envelope small enough for a JSON row store.
MAX_COLUMNS = 60
MAX_ROWS_PER_DATASET = 250_000
MAX_ROWS_PER_IMPORT = 50_000
MAX_ERROR_SNAPSHOT = 500


def uid() -> str:
    return str(uuid4())


def name_key(value: str) -> str:
    """Normalise a dataset name so one workspace can only hold each once."""
    return " ".join(str(value or "").split()).lower()


def slugify(value: str) -> str:
    """A url/report-safe key: lowercase, ascii-ish, hyphenated, never empty."""
    cleaned = "".join(
        char.lower() if char.isalnum() else "-"
        for char in str(value or "")
    )
    while "--" in cleaned:
        cleaned = cleaned.replace("--", "-")
    return cleaned.strip("-")[:80] or "dataset"


class CustomDataset(Base):
    """One named custom table."""

    __tablename__ = "custom_datasets"
    __table_args__ = (
        UniqueConstraint("organization_id", "name_key", name="uq_custom_datasets_org_name"),
        UniqueConstraint("organization_id", "slug", name="uq_custom_datasets_org_slug"),
        CheckConstraint("status IN ('draft', 'active', 'archived')", name="ck_custom_datasets_status"),
        Index("ix_custom_datasets_org_status", "organization_id", "status", "is_deleted"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    organization_id: Mapped[str] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    name_key: Mapped[str] = mapped_column(String(160), nullable=False)
    # Immutable once rows exist: report definitions reference `cd:<slug>`.
    slug: Mapped[str] = mapped_column(String(80), nullable=False)
    description: Mapped[str] = mapped_column(String(1000), default="", server_default="", nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="draft", server_default="draft", nullable=False)
    # Bumped on every schema change; each import records the version it wrote.
    schema_version: Mapped[int] = mapped_column(Integer, default=1, server_default="1", nullable=False)
    row_count: Mapped[int] = mapped_column(Integer, default=0, server_default="0", nullable=False)
    # Access scope: 'workspace' preserves the pre-grant behaviour for datasets
    # that already exist; new datasets default (in the service) to 'restricted'
    # (creator + administrators) until explicitly shared through grants.
    access_mode: Mapped[str] = mapped_column(
        String(20), default="workspace", server_default="workspace", nullable=False
    )
    created_by_user_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    # Reporting contract publication state (Power BI readiness foundation).
    reporting_status: Mapped[str] = mapped_column(
        String(20), default="draft", server_default="draft", nullable=False
    )
    reporting_published_schema_version: Mapped[int | None] = mapped_column(Integer, nullable=True)
    reporting_published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    is_deleted: Mapped[bool] = mapped_column(Boolean, default=False, server_default="0", nullable=False)
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_by: Mapped[str] = mapped_column(String(120), default="", server_default="", nullable=False)
    updated_by: Mapped[str] = mapped_column(String(120), default="", server_default="", nullable=False)
    deleted_by: Mapped[str] = mapped_column(String(120), default="", server_default="", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=now, onupdate=now, nullable=False
    )

    columns: Mapped[list["CustomDatasetColumn"]] = relationship(
        back_populates="dataset",
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="CustomDatasetColumn.position",
        lazy="selectin",
    )
    imports: Mapped[list["CustomDatasetImport"]] = relationship(
        back_populates="dataset", cascade="all, delete-orphan", passive_deletes=True, lazy="noload"
    )

    @property
    def has_rows(self) -> bool:
        return self.row_count > 0


class CustomDatasetColumn(Base):
    """One typed column of a dataset — the schema, stored column-wise."""

    __tablename__ = "custom_dataset_columns"
    __table_args__ = (
        UniqueConstraint("dataset_id", "key", name="uq_custom_dataset_columns_key"),
        CheckConstraint(
            "data_type IN ('text', 'number', 'date', 'datetime', 'boolean', 'select')",
            name="ck_custom_dataset_columns_type",
        ),
        CheckConstraint(
            "link_target IN ('', 'wells', 'rigs', 'blocks')",
            name="ck_custom_dataset_columns_link",
        ),
        CheckConstraint(
            "semantic IN ('', 'integer', 'quantity', 'percentage', 'money', 'code')",
            name="ck_custom_dataset_columns_semantic",
        ),
        Index("ix_custom_dataset_columns_dataset", "dataset_id", "position"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    organization_id: Mapped[str] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    dataset_id: Mapped[str] = mapped_column(
        ForeignKey("custom_datasets.id", ondelete="CASCADE"), nullable=False, index=True
    )
    position: Mapped[int] = mapped_column(Integer, default=0, server_default="0", nullable=False)
    # The key is the JSON field name and the report column name: immutable after
    # the first import so uploaded data can never be reinterpreted.
    key: Mapped[str] = mapped_column(String(60), nullable=False)
    label: Mapped[str] = mapped_column(String(120), nullable=False)
    data_type: Mapped[str] = mapped_column(String(10), nullable=False)
    required: Mapped[bool] = mapped_column(Boolean, default=False, server_default="0", nullable=False)
    # Key column(s) identify a row for update-by-key / upsert re-imports.
    is_key: Mapped[bool] = mapped_column(Boolean, default=False, server_default="0", nullable=False)
    options: Mapped[str] = mapped_column(Text, default="", server_default="", nullable=False)
    decimals: Mapped[int] = mapped_column(Integer, default=2, server_default="2", nullable=False)
    prefix: Mapped[str] = mapped_column(String(10), default="", server_default="", nullable=False)
    suffix: Mapped[str] = mapped_column(String(10), default="", server_default="", nullable=False)
    width: Mapped[int] = mapped_column(Integer, default=0, server_default="0", nullable=False)
    default_visible: Mapped[bool] = mapped_column(Boolean, default=True, server_default="1", nullable=False)
    filterable: Mapped[bool] = mapped_column(Boolean, default=True, server_default="1", nullable=False)
    sortable: Mapped[bool] = mapped_column(Boolean, default=True, server_default="1", nullable=False)
    agg_hint: Mapped[str] = mapped_column(String(10), default="", server_default="", nullable=False)
    # Typed-cell semantics (Package D): constrained numeric kinds share the
    # NUMERIC store; unit/currency are declared, never converted implicitly.
    unit: Mapped[str] = mapped_column(String(40), default="", server_default="", nullable=False)
    currency: Mapped[str] = mapped_column(String(10), default="", server_default="", nullable=False)
    semantic: Mapped[str] = mapped_column(
        String(20), default="", server_default="", nullable=False
    )
    min_value: Mapped[Decimal | None] = mapped_column(Numeric(28, 8), nullable=True)
    max_value: Mapped[Decimal | None] = mapped_column(Numeric(28, 8), nullable=True)
    # At most one column per dataset designates the business record date; the
    # value is copied to the row header for range filtering and Power BI.
    is_record_date: Mapped[bool] = mapped_column(Boolean, default=False, server_default="0", nullable=False)
    # Declares a text column as a link to live master data (§4 of the plan):
    # values are matched, never created, and the resolved id lands on the row.
    link_target: Mapped[str] = mapped_column(String(10), default="", server_default="", nullable=False)
    help_text: Mapped[str] = mapped_column(String(200), default="", server_default="", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=now, onupdate=now, nullable=False
    )

    dataset: Mapped["CustomDataset"] = relationship(back_populates="columns")


class CustomDatasetImport(Base):
    """One committed upload: file, mapping, counts — the provenance trail."""

    __tablename__ = "custom_dataset_imports"
    __table_args__ = (
        CheckConstraint(
            "status IN ('committed', 'failed', 'rolled_back')",
            name="ck_custom_dataset_imports_status",
        ),
        CheckConstraint(
            "mode IN ('append', 'update', 'upsert', 'replace')",
            name="ck_custom_dataset_imports_mode",
        ),
        Index("ix_custom_dataset_imports_dataset", "dataset_id", "created_at"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    organization_id: Mapped[str] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    dataset_id: Mapped[str] = mapped_column(
        ForeignKey("custom_datasets.id", ondelete="CASCADE"), nullable=False, index=True
    )
    mode: Mapped[str] = mapped_column(String(10), nullable=False)
    file_name: Mapped[str] = mapped_column(String(255), default="", server_default="", nullable=False)
    file_size: Mapped[int] = mapped_column(Integer, default=0, server_default="0", nullable=False)
    file_sha256: Mapped[str] = mapped_column(String(64), default="", server_default="", nullable=False)
    status: Mapped[str] = mapped_column(String(12), default="committed", server_default="committed", nullable=False)
    total_rows: Mapped[int] = mapped_column(Integer, default=0, server_default="0", nullable=False)
    imported_rows: Mapped[int] = mapped_column(Integer, default=0, server_default="0", nullable=False)
    skipped_rows: Mapped[int] = mapped_column(Integer, default=0, server_default="0", nullable=False)
    schema_version: Mapped[int] = mapped_column(Integer, default=1, server_default="1", nullable=False)
    inserted_rows: Mapped[int] = mapped_column(Integer, default=0, server_default="0", nullable=False)
    updated_rows: Mapped[int] = mapped_column(Integer, default=0, server_default="0", nullable=False)
    unchanged_rows: Mapped[int] = mapped_column(Integer, default=0, server_default="0", nullable=False)
    conflict_rows: Mapped[int] = mapped_column(Integer, default=0, server_default="0", nullable=False)
    deleted_rows: Mapped[int] = mapped_column(Integer, default=0, server_default="0", nullable=False)
    unmatched_rows: Mapped[int] = mapped_column(Integer, default=0, server_default="0", nullable=False)
    # Idempotent commit: one token per actor+tenant+dataset+payload fingerprint.
    idempotency_key: Mapped[str | None] = mapped_column(String(120), nullable=True)
    payload_fingerprint: Mapped[str] = mapped_column(String(64), default="", server_default="", nullable=False)
    recovery_state: Mapped[str | None] = mapped_column(String(64), nullable=True)
    preview_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # Serialised audit snapshots — the one place a JSON blob is legitimate,
    # with precedent in report_definition_versions: never queried as data.
    mapping: Mapped[dict | list | None] = mapped_column(JSON_VALUE, nullable=True)
    error_snapshot: Mapped[dict | list | None] = mapped_column(JSON_VALUE, nullable=True)
    created_by: Mapped[str] = mapped_column(String(120), default="", server_default="", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now, nullable=False)
    committed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    dataset: Mapped["CustomDataset"] = relationship(back_populates="imports")


class CustomDatasetRow(Base):
    """One uploaded (or manually entered) record."""

    __tablename__ = "custom_dataset_rows"
    __table_args__ = (
        Index("ix_custom_dataset_rows_dataset", "dataset_id", "row_no"),
        Index("ix_custom_dataset_rows_org_dataset", "organization_id", "dataset_id"),
        Index("ix_custom_dataset_rows_well", "well_id"),
        Index("ix_custom_dataset_rows_rig", "rig_id"),
        Index("ix_custom_dataset_rows_block", "block_id"),
        Index("ix_custom_dataset_rows_record_date", "organization_id", "dataset_id", "record_date"),
        Index(
            "uq_custom_dataset_rows_business_key",
            "organization_id", "dataset_id", "business_key",
            unique=True,
            postgresql_where=text("business_key IS NOT NULL AND is_deleted = false"),
            sqlite_where=text("business_key IS NOT NULL AND is_deleted = 0"),
        ),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    organization_id: Mapped[str] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    dataset_id: Mapped[str] = mapped_column(
        ForeignKey("custom_datasets.id", ondelete="CASCADE"), nullable=False, index=True
    )
    row_no: Mapped[int] = mapped_column(Integer, nullable=False)
    # {column_key: value} — every value validated against its declared type.
    data: Mapped[dict] = mapped_column(JSON_VALUE, nullable=False)
    # Denormalised matches from the entity index; these FKs are what the Report
    # Builder joins through. Nothing here ever creates a well.
    well_id: Mapped[str | None] = mapped_column(
        ForeignKey("wells.id", ondelete="RESTRICT"), nullable=True
    )
    rig_id: Mapped[str | None] = mapped_column(
        ForeignKey("rigs.id", ondelete="RESTRICT"), nullable=True
    )
    block_id: Mapped[str | None] = mapped_column(
        ForeignKey("blocks.id", ondelete="RESTRICT"), nullable=True
    )
    import_batch_id: Mapped[str | None] = mapped_column(
        ForeignKey("custom_dataset_imports.id", ondelete="SET NULL"), nullable=True
    )
    # Typed-store migration state (Package D): once cells_migrated is set the
    # typed cells are authoritative and `data` is a legacy read fallback only.
    retired_by_import: Mapped[str | None] = mapped_column(String(36), nullable=True)
    cells_migrated: Mapped[bool] = mapped_column(Boolean, default=False, server_default="0", nullable=False)
    revision: Mapped[int] = mapped_column(Integer, default=1, server_default="1", nullable=False)
    schema_version: Mapped[int] = mapped_column(Integer, default=1, server_default="1", nullable=False)
    source_file_row: Mapped[int | None] = mapped_column(Integer, nullable=True)
    record_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    # Normalized, length-delimited business key (active rows only, DB-enforced).
    business_key: Mapped[str | None] = mapped_column(String(512), nullable=True)
    is_deleted: Mapped[bool] = mapped_column(Boolean, default=False, server_default="0", nullable=False)
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_by: Mapped[str] = mapped_column(String(120), default="", server_default="", nullable=False)
    updated_by: Mapped[str] = mapped_column(String(120), default="", server_default="", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=now, onupdate=now, nullable=False
    )


class CustomDatasetLink(Base):
    """The entity index: one row per distinct link value and its resolution.

    Matching happens per *value*, not per row — re-imports reuse the stored
    decision, a manual override flips every row that shares the value, and an
    ambiguous name is recorded as ambiguous instead of being guessed.
    """

    __tablename__ = "custom_dataset_links"
    __table_args__ = (
        UniqueConstraint("dataset_id", "column_key", "value", name="uq_custom_dataset_links_value"),
        CheckConstraint(
            "match_status IN ('auto', 'manual', 'ambiguous', 'unmatched')",
            name="ck_custom_dataset_links_status",
        ),
        CheckConstraint(
            "target_type IN ('', 'wells', 'rigs', 'blocks')",
            name="ck_custom_dataset_links_target",
        ),
        Index("ix_custom_dataset_links_dataset", "dataset_id", "column_key"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    organization_id: Mapped[str] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    dataset_id: Mapped[str] = mapped_column(
        ForeignKey("custom_datasets.id", ondelete="CASCADE"), nullable=False, index=True
    )
    column_key: Mapped[str] = mapped_column(String(60), nullable=False)
    # The text exactly as uploaded (trimmed); the join value, never normalised
    # away — matching is case-insensitive, storage is faithful.
    value: Mapped[str] = mapped_column(String(500), nullable=False)
    target_type: Mapped[str] = mapped_column(String(10), default="", server_default="", nullable=False)
    target_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    match_status: Mapped[str] = mapped_column(
        String(12), default="unmatched", server_default="unmatched", nullable=False
    )
    matched_by: Mapped[str] = mapped_column(String(120), default="", server_default="", nullable=False)
    matched_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=now, onupdate=now, nullable=False
    )


class CustomDatasetOption(Base):
    """One permitted value of a select column, with a stable identity.

    The legacy free-text ``options`` column remains as a mirror during the
    rollout window; cells reference this row so a label rename never rewrites
    historical values and a retired option stays readable on old rows.
    """

    __tablename__ = "custom_dataset_options"
    __table_args__ = (
        UniqueConstraint("column_id", "value", name="uq_custom_dataset_options_value"),
        Index("ix_custom_dataset_options_column", "dataset_id", "column_id", "position"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    organization_id: Mapped[str] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    dataset_id: Mapped[str] = mapped_column(
        ForeignKey("custom_datasets.id", ondelete="CASCADE"), nullable=False, index=True
    )
    column_id: Mapped[str] = mapped_column(
        ForeignKey("custom_dataset_columns.id", ondelete="CASCADE"), nullable=False, index=True
    )
    value: Mapped[str] = mapped_column(String(500), nullable=False)
    label: Mapped[str] = mapped_column(String(500), default="", server_default="", nullable=False)
    position: Mapped[int] = mapped_column(Integer, default=0, server_default="0", nullable=False)
    is_retired: Mapped[bool] = mapped_column(Boolean, default=False, server_default="0", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=now, onupdate=now, nullable=False
    )


class CustomDatasetCell(Base):
    """One present typed value of one row/column (Package D typed store).

    Exactly one storage slot is populated, matching the column's declared
    storage kind; a missing optional value has no cell row at all, while
    ``false``, ``0`` and an intentional empty string each keep their slot.
    Numbers are exact ``NUMERIC(28, 8)`` decimals parsed from the original
    text — never floats.
    """

    __tablename__ = "custom_dataset_cells"
    __table_args__ = (
        UniqueConstraint("row_id", "column_id", name="uq_custom_dataset_cells_row_column"),
        CheckConstraint(
            "(CASE WHEN text_value IS NOT NULL THEN 1 ELSE 0 END"
            " + CASE WHEN numeric_value IS NOT NULL THEN 1 ELSE 0 END"
            " + CASE WHEN date_value IS NOT NULL THEN 1 ELSE 0 END"
            " + CASE WHEN datetime_value IS NOT NULL THEN 1 ELSE 0 END"
            " + CASE WHEN boolean_value IS NOT NULL THEN 1 ELSE 0 END) = 1",
            name="ck_custom_dataset_cells_one_value",
        ),
        Index("ix_custom_dataset_cells_column_row", "organization_id", "dataset_id", "column_id", "row_id"),
        Index("ix_custom_dataset_cells_numeric", "organization_id", "dataset_id", "column_id", "numeric_value", "row_id"),
        Index("ix_custom_dataset_cells_date", "organization_id", "dataset_id", "column_id", "date_value", "row_id"),
        Index("ix_custom_dataset_cells_text", "organization_id", "dataset_id", "column_id", "text_value", "row_id"),
        Index("ix_custom_dataset_cells_bool", "organization_id", "dataset_id", "column_id", "boolean_value", "row_id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    organization_id: Mapped[str] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    dataset_id: Mapped[str] = mapped_column(
        ForeignKey("custom_datasets.id", ondelete="CASCADE"), nullable=False, index=True
    )
    row_id: Mapped[str] = mapped_column(
        ForeignKey("custom_dataset_rows.id", ondelete="CASCADE"), nullable=False, index=True
    )
    column_id: Mapped[str] = mapped_column(
        ForeignKey("custom_dataset_columns.id", ondelete="CASCADE"), nullable=False, index=True
    )
    column_key: Mapped[str] = mapped_column(String(60), nullable=False)
    text_value: Mapped[str | None] = mapped_column(String(2000), nullable=True)
    numeric_value: Mapped[Decimal | None] = mapped_column(Numeric(28, 8), nullable=True)
    date_value: Mapped[date | None] = mapped_column(Date, nullable=True)
    datetime_value: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    boolean_value: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    option_id: Mapped[str | None] = mapped_column(
        ForeignKey("custom_dataset_options.id", ondelete="SET NULL"), nullable=True
    )

    row: Mapped["CustomDatasetRow"] = relationship(lazy="noload")
    column: Mapped["CustomDatasetColumn"] = relationship(lazy="noload")
    option: Mapped["CustomDatasetOption | None"] = relationship(lazy="noload")


class CustomDatasetGrant(Base):
    """Dataset-level sharing for restricted datasets (user or role grant)."""

    __tablename__ = "custom_dataset_grants"
    __table_args__ = (
        UniqueConstraint("organization_id", "dataset_id", "user_id", name="uq_custom_dataset_grants_user"),
        UniqueConstraint("organization_id", "dataset_id", "role_id", name="uq_custom_dataset_grants_role"),
        CheckConstraint(
            "level IN ('read', 'write')", name="ck_custom_dataset_grants_level"
        ),
        Index("ix_custom_dataset_grants_dataset", "dataset_id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    organization_id: Mapped[str] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    dataset_id: Mapped[str] = mapped_column(
        ForeignKey("custom_datasets.id", ondelete="CASCADE"), nullable=False, index=True
    )
    user_id: Mapped[str | None] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=True, index=True
    )
    role_id: Mapped[str | None] = mapped_column(
        ForeignKey("roles.id", ondelete="CASCADE"), nullable=True, index=True
    )
    level: Mapped[str] = mapped_column(String(10), default="read", server_default="read", nullable=False)
    created_by: Mapped[str] = mapped_column(String(120), default="", server_default="", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now, nullable=False)


class CustomDatasetSchemaRevision(Base):
    """One immutable accepted schema version of a dataset."""

    __tablename__ = "custom_dataset_schema_revisions"
    __table_args__ = (
        UniqueConstraint("dataset_id", "version", name="uq_custom_dataset_schema_revisions_version"),
        Index("ix_custom_dataset_schema_revisions_dataset", "dataset_id", "version"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    organization_id: Mapped[str] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    dataset_id: Mapped[str] = mapped_column(
        ForeignKey("custom_datasets.id", ondelete="CASCADE"), nullable=False, index=True
    )
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    author: Mapped[str] = mapped_column(String(200), default="", server_default="", nullable=False)
    reason: Mapped[str] = mapped_column(String(500), default="", server_default="", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now, nullable=False)


class CustomDatasetFieldRevision(Base):
    """The typed field definition of one column inside one schema revision."""

    __tablename__ = "custom_dataset_field_revisions"
    __table_args__ = (
        UniqueConstraint("revision_id", "column_id", name="uq_custom_dataset_field_revisions_column"),
        Index("ix_custom_dataset_field_revisions_revision", "revision_id", "position"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    organization_id: Mapped[str] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    revision_id: Mapped[str] = mapped_column(
        ForeignKey("custom_dataset_schema_revisions.id", ondelete="CASCADE"), nullable=False, index=True
    )
    column_id: Mapped[str] = mapped_column(
        ForeignKey("custom_dataset_columns.id", ondelete="CASCADE"), nullable=False, index=True
    )
    key: Mapped[str] = mapped_column(String(60), nullable=False)
    label: Mapped[str] = mapped_column(String(120), nullable=False)
    data_type: Mapped[str] = mapped_column(String(10), nullable=False)
    required: Mapped[bool] = mapped_column(Boolean, default=False, server_default="0", nullable=False)
    is_key: Mapped[bool] = mapped_column(Boolean, default=False, server_default="0", nullable=False)
    is_record_date: Mapped[bool] = mapped_column(Boolean, default=False, server_default="0", nullable=False)
    position: Mapped[int] = mapped_column(Integer, default=0, server_default="0", nullable=False)
    semantic: Mapped[str] = mapped_column(String(20), default="", server_default="", nullable=False)
    unit: Mapped[str] = mapped_column(String(40), default="", server_default="", nullable=False)
    currency: Mapped[str] = mapped_column(String(10), default="", server_default="", nullable=False)
    link_target: Mapped[str] = mapped_column(String(10), default="", server_default="", nullable=False)
    agg_hint: Mapped[str] = mapped_column(String(10), default="", server_default="", nullable=False)
    decimals: Mapped[int] = mapped_column(Integer, default=2, server_default="2", nullable=False)
    min_value: Mapped[Decimal | None] = mapped_column(Numeric(28, 8), nullable=True)
    max_value: Mapped[Decimal | None] = mapped_column(Numeric(28, 8), nullable=True)
