"""Add the Backdated Records tables and capabilities.

Five tables define the module — ``custom_datasets``, ``custom_dataset_columns``
(schema, column-wise), ``custom_dataset_rows`` (JSON values plus the optional
matched well/rig/block ids the Report Builder joins through),
``custom_dataset_links`` (the entity index) and ``custom_dataset_imports``
(upload provenance). Every table carries ``organization_id`` so the Database
Browser's tenancy rules and the report catalogue scope them for free.

No existing table changes. Existing workspaces receive the eight
``custom-data`` permission records; only owner roles are granted them — an
administrator assigns the capability to other roles the same way as any other
module. New workspaces get them from ``provisioning.CAPABILITIES``.

Revision ID: e5f7a9c3d1b4
Revises: bb8d2a741f06
Create Date: 2026-12-10
"""

from datetime import datetime, timezone
from typing import Sequence, Union
from uuid import uuid4

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "e5f7a9c3d1b4"  # pragma: allowlist secret - Revision ID.
down_revision: Union[str, None] = "bb8d2a741f06"  # pragma: allowlist secret - Parent revision ID.
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

JSON_VALUE = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")

PERMISSIONS = sa.table(
    "permissions",
    sa.column("id", sa.String(36)),
    sa.column("organization_id", sa.String(36)),
    sa.column("key", sa.String(100)),
    sa.column("description", sa.String(500)),
    sa.column("created_at", sa.DateTime(timezone=True)),
)
ROLES = sa.table(
    "roles",
    sa.column("id", sa.String(36)),
    sa.column("organization_id", sa.String(36)),
    sa.column("is_owner", sa.Boolean()),
)
ROLE_PERMISSIONS = sa.table(
    "role_permissions",
    sa.column("role_id", sa.String(36)),
    sa.column("permission_id", sa.String(36)),
)
ORGANIZATIONS = sa.table("organizations", sa.column("id", sa.String(36)))

NEW_PERMISSIONS = {
    "custom-data:read": "Open Backdated Records: datasets, grids and rows",
    "custom-data:create": "Create datasets and define their columns",
    "custom-data:update": "Edit dataset schema, metadata and row values",
    "custom-data:delete": "Delete datasets and rows (two-step, restorable)",
    "custom-data:import": "Upload files into a dataset",
    "custom-data:export": "Export dataset rows as CSV, XLSX or PDF",
    "custom-data:restore": "Restore deleted datasets from Deleted entries",
    "custom-data:permanent-delete": "Permanently erase deleted datasets",
}


def upgrade() -> None:
    bind = op.get_bind()

    op.create_table(
        "custom_datasets",
        sa.Column("id", sa.String(36), nullable=False),
        sa.Column("organization_id", sa.String(36), nullable=False),
        sa.Column("name", sa.String(160), nullable=False),
        sa.Column("name_key", sa.String(160), nullable=False),
        sa.Column("slug", sa.String(80), nullable=False),
        sa.Column("description", sa.String(1000), server_default="", nullable=False),
        sa.Column("status", sa.String(20), server_default="draft", nullable=False),
        sa.Column("schema_version", sa.Integer(), server_default="1", nullable=False),
        sa.Column("row_count", sa.Integer(), server_default="0", nullable=False),
        sa.Column("is_deleted", sa.Boolean(), server_default="0", nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_by", sa.String(120), server_default="", nullable=False),
        sa.Column("updated_by", sa.String(120), server_default="", nullable=False),
        sa.Column("deleted_by", sa.String(120), server_default="", nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("organization_id", "name_key", name="uq_custom_datasets_org_name"),
        sa.UniqueConstraint("organization_id", "slug", name="uq_custom_datasets_org_slug"),
        sa.CheckConstraint("status IN ('draft', 'active', 'archived')", name="ck_custom_datasets_status"),
    )
    op.create_index("ix_custom_datasets_organization_id", "custom_datasets", ["organization_id"])
    op.create_index("ix_custom_datasets_org_status", "custom_datasets", ["organization_id", "status", "is_deleted"])

    op.create_table(
        "custom_dataset_columns",
        sa.Column("id", sa.String(36), nullable=False),
        sa.Column("organization_id", sa.String(36), nullable=False),
        sa.Column("dataset_id", sa.String(36), nullable=False),
        sa.Column("position", sa.Integer(), server_default="0", nullable=False),
        sa.Column("key", sa.String(60), nullable=False),
        sa.Column("label", sa.String(120), nullable=False),
        sa.Column("data_type", sa.String(10), nullable=False),
        sa.Column("required", sa.Boolean(), server_default="0", nullable=False),
        sa.Column("is_key", sa.Boolean(), server_default="0", nullable=False),
        sa.Column("options", sa.Text(), server_default="", nullable=False),
        sa.Column("decimals", sa.Integer(), server_default="2", nullable=False),
        sa.Column("prefix", sa.String(10), server_default="", nullable=False),
        sa.Column("suffix", sa.String(10), server_default="", nullable=False),
        sa.Column("width", sa.Integer(), server_default="0", nullable=False),
        sa.Column("default_visible", sa.Boolean(), server_default="1", nullable=False),
        sa.Column("filterable", sa.Boolean(), server_default="1", nullable=False),
        sa.Column("sortable", sa.Boolean(), server_default="1", nullable=False),
        sa.Column("agg_hint", sa.String(10), server_default="", nullable=False),
        sa.Column("link_target", sa.String(10), server_default="", nullable=False),
        sa.Column("help_text", sa.String(200), server_default="", nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["dataset_id"], ["custom_datasets.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("dataset_id", "key", name="uq_custom_dataset_columns_key"),
        sa.CheckConstraint(
            "data_type IN ('text', 'number', 'date', 'datetime', 'boolean', 'select')",
            name="ck_custom_dataset_columns_type",
        ),
        sa.CheckConstraint(
            "link_target IN ('', 'wells', 'rigs', 'blocks')",
            name="ck_custom_dataset_columns_link",
        ),
    )
    op.create_index("ix_custom_dataset_columns_organization_id", "custom_dataset_columns", ["organization_id"])
    op.create_index("ix_custom_dataset_columns_dataset_id", "custom_dataset_columns", ["dataset_id"])
    op.create_index("ix_custom_dataset_columns_dataset", "custom_dataset_columns", ["dataset_id", "position"])

    op.create_table(
        "custom_dataset_imports",
        sa.Column("id", sa.String(36), nullable=False),
        sa.Column("organization_id", sa.String(36), nullable=False),
        sa.Column("dataset_id", sa.String(36), nullable=False),
        sa.Column("mode", sa.String(10), nullable=False),
        sa.Column("file_name", sa.String(255), server_default="", nullable=False),
        sa.Column("file_size", sa.Integer(), server_default="0", nullable=False),
        sa.Column("file_sha256", sa.String(64), server_default="", nullable=False),
        sa.Column("status", sa.String(12), server_default="committed", nullable=False),
        sa.Column("total_rows", sa.Integer(), server_default="0", nullable=False),
        sa.Column("imported_rows", sa.Integer(), server_default="0", nullable=False),
        sa.Column("skipped_rows", sa.Integer(), server_default="0", nullable=False),
        sa.Column("schema_version", sa.Integer(), server_default="1", nullable=False),
        sa.Column("mapping", JSON_VALUE, nullable=True),
        sa.Column("error_snapshot", JSON_VALUE, nullable=True),
        sa.Column("created_by", sa.String(120), server_default="", nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("committed_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["dataset_id"], ["custom_datasets.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.CheckConstraint(
            "status IN ('committed', 'failed', 'rolled_back')",
            name="ck_custom_dataset_imports_status",
        ),
        sa.CheckConstraint(
            "mode IN ('append', 'update', 'upsert', 'replace')",
            name="ck_custom_dataset_imports_mode",
        ),
    )
    op.create_index("ix_custom_dataset_imports_organization_id", "custom_dataset_imports", ["organization_id"])
    op.create_index("ix_custom_dataset_imports_dataset_id", "custom_dataset_imports", ["dataset_id"])
    op.create_index("ix_custom_dataset_imports_dataset", "custom_dataset_imports", ["dataset_id", "created_at"])

    op.create_table(
        "custom_dataset_rows",
        sa.Column("id", sa.String(36), nullable=False),
        sa.Column("organization_id", sa.String(36), nullable=False),
        sa.Column("dataset_id", sa.String(36), nullable=False),
        sa.Column("row_no", sa.Integer(), nullable=False),
        sa.Column("data", JSON_VALUE, nullable=False),
        sa.Column("well_id", sa.String(36), nullable=True),
        sa.Column("rig_id", sa.String(36), nullable=True),
        sa.Column("block_id", sa.String(36), nullable=True),
        sa.Column("import_batch_id", sa.String(36), nullable=True),
        sa.Column("is_deleted", sa.Boolean(), server_default="0", nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_by", sa.String(120), server_default="", nullable=False),
        sa.Column("updated_by", sa.String(120), server_default="", nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["dataset_id"], ["custom_datasets.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["well_id"], ["wells.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["rig_id"], ["rigs.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["block_id"], ["blocks.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["import_batch_id"], ["custom_dataset_imports.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_custom_dataset_rows_organization_id", "custom_dataset_rows", ["organization_id"])
    op.create_index("ix_custom_dataset_rows_dataset_id", "custom_dataset_rows", ["dataset_id"])
    op.create_index("ix_custom_dataset_rows_dataset", "custom_dataset_rows", ["dataset_id", "row_no"])
    op.create_index("ix_custom_dataset_rows_org_dataset", "custom_dataset_rows", ["organization_id", "dataset_id"])
    op.create_index("ix_custom_dataset_rows_well", "custom_dataset_rows", ["well_id"])
    op.create_index("ix_custom_dataset_rows_rig", "custom_dataset_rows", ["rig_id"])
    op.create_index("ix_custom_dataset_rows_block", "custom_dataset_rows", ["block_id"])

    op.create_table(
        "custom_dataset_links",
        sa.Column("id", sa.String(36), nullable=False),
        sa.Column("organization_id", sa.String(36), nullable=False),
        sa.Column("dataset_id", sa.String(36), nullable=False),
        sa.Column("column_key", sa.String(60), nullable=False),
        sa.Column("value", sa.String(500), nullable=False),
        sa.Column("target_type", sa.String(10), server_default="", nullable=False),
        sa.Column("target_id", sa.String(36), nullable=True),
        sa.Column("match_status", sa.String(12), server_default="unmatched", nullable=False),
        sa.Column("matched_by", sa.String(120), server_default="", nullable=False),
        sa.Column("matched_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["dataset_id"], ["custom_datasets.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("dataset_id", "column_key", "value", name="uq_custom_dataset_links_value"),
        sa.CheckConstraint(
            "match_status IN ('auto', 'manual', 'ambiguous', 'unmatched')",
            name="ck_custom_dataset_links_status",
        ),
        sa.CheckConstraint(
            "target_type IN ('', 'wells', 'rigs', 'blocks')",
            name="ck_custom_dataset_links_target",
        ),
    )
    op.create_index("ix_custom_dataset_links_organization_id", "custom_dataset_links", ["organization_id"])
    op.create_index("ix_custom_dataset_links_dataset_id", "custom_dataset_links", ["dataset_id"])
    op.create_index("ix_custom_dataset_links_dataset", "custom_dataset_links", ["dataset_id", "column_key"])

    # Existing workspaces: create the permission records; grant them only to
    # the owner role. Every other role is an administrator's deliberate choice.
    for organization_id in bind.execute(sa.select(ORGANIZATIONS.c.id)).scalars().all():
        existing = set(bind.execute(
            sa.select(PERMISSIONS.c.key).where(PERMISSIONS.c.organization_id == organization_id)
        ).scalars().all())
        rows = [
            {
                "id": str(uuid4()), "organization_id": organization_id, "key": key,
                "description": description, "created_at": datetime.now(timezone.utc),
            }
            for key, description in NEW_PERMISSIONS.items() if key not in existing
        ]
        if rows:
            bind.execute(PERMISSIONS.insert(), rows)
        created = {row["key"]: row["id"] for row in rows}
        if created:
            owners = bind.execute(
                sa.select(ROLES.c.id).where(ROLES.c.organization_id == organization_id, ROLES.c.is_owner.is_(True))
            ).scalars().all()
            if owners:
                already = set(bind.execute(
                    sa.select(ROLE_PERMISSIONS.c.permission_id).where(ROLE_PERMISSIONS.c.role_id.in_(owners))
                ).scalars().all())
                links = [
                    {"role_id": role_id, "permission_id": permission_id}
                    for role_id in owners for permission_id in created.values() if permission_id not in already
                ]
                # An empty executemany would compile to INSERT ... DEFAULT VALUES
                # and trip the NOT NULL on role_id — a workspace with no roles
                # yet simply gets its permission records and no grants.
                if links:
                    bind.execute(ROLE_PERMISSIONS.insert(), links)


def downgrade() -> None:
    bind = op.get_bind()
    ids = bind.execute(
        sa.select(PERMISSIONS.c.id).where(PERMISSIONS.c.key.in_(tuple(NEW_PERMISSIONS)))
    ).scalars().all()
    if ids:
        bind.execute(ROLE_PERMISSIONS.delete().where(ROLE_PERMISSIONS.c.permission_id.in_(ids)))
        bind.execute(PERMISSIONS.delete().where(PERMISSIONS.c.id.in_(ids)))
    op.drop_table("custom_dataset_links")
    op.drop_table("custom_dataset_rows")
    op.drop_table("custom_dataset_imports")
    op.drop_table("custom_dataset_columns")
    op.drop_table("custom_datasets")
