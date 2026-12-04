"""Add Services & Consumables Cost Reconciliation tables and capabilities.

Revision ID: a3b7d9e1f402
Revises: f8a1c6d2e940

Adds three column-wise overlay tables (zero JSON columns, Numeric(28, 3)) so
Services and non-mud Consumables (Cement Additives, Fuel, Drill Bits) can be
reconciled — either lump-sum or date-wise, across AFE-planned, unbudgeted and
unplanned sections — without mutating submitted daily cost reports.

All Mud Chemicals (both planned-section and unplanned-section) remain managed
exclusively by Mud Cost Analysis and are forbidden by check constraints here.

Also seeds ``daily-cost:reconcile`` and ``daily-cost:reconcile-finalize`` and
grants them to existing tenant Owner roles only (least privilege).
"""
from datetime import datetime, timezone
from typing import Sequence, Union
from uuid import uuid4

from alembic import op
import sqlalchemy as sa


revision: str = "a3b7d9e1f402"
down_revision: Union[str, None] = "f8a1c6d2e940"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

NEW_CAPABILITIES = {
    "daily-cost:reconcile": (
        "Create, edit, soft-delete and import draft Services & Consumables cost reconciliations"
    ),
    "daily-cost:reconcile-finalize": (
        "Finalize and reopen Services & Consumables cost reconciliations"
    ),
}

DECIMAL_PLACES = 3


def _seed_capabilities(bind) -> None:
    organizations = sa.table("organizations", sa.column("id", sa.String(36)))
    permissions = sa.table(
        "permissions",
        sa.column("id", sa.String(36)),
        sa.column("organization_id", sa.String(36)),
        sa.column("key", sa.String(100)),
        sa.column("description", sa.String(500)),
        sa.column("created_at", sa.DateTime(timezone=True)),
    )
    roles = sa.table(
        "roles",
        sa.column("id", sa.String(36)),
        sa.column("organization_id", sa.String(36)),
        sa.column("is_owner", sa.Boolean()),
    )
    role_permissions = sa.table(
        "role_permissions",
        sa.column("role_id", sa.String(36)),
        sa.column("permission_id", sa.String(36)),
    )
    for (organization_id,) in bind.execute(sa.select(organizations.c.id)):
        existing = {
            row.key: row.id
            for row in bind.execute(
                sa.select(permissions.c.key, permissions.c.id).where(
                    permissions.c.organization_id == organization_id
                )
            )
        }
        owner_role_ids = [
            row.id
            for row in bind.execute(
                sa.select(roles.c.id).where(
                    roles.c.organization_id == organization_id,
                    roles.c.is_owner.is_(True),
                )
            )
        ]
        existing_grants = {
            (row.role_id, row.permission_id)
            for row in bind.execute(
                sa.select(role_permissions.c.role_id, role_permissions.c.permission_id)
                .select_from(role_permissions.join(roles, roles.c.id == role_permissions.c.role_id))
                .where(roles.c.organization_id == organization_id)
            )
        }
        for key, description in NEW_CAPABILITIES.items():
            permission_id = existing.get(key)
            if permission_id is None:
                permission_id = str(uuid4())
                bind.execute(
                    permissions.insert().values(
                        id=permission_id,
                        organization_id=organization_id,
                        key=key,
                        description=description,
                        created_at=datetime.now(timezone.utc),
                    )
                )
                existing[key] = permission_id
            for role_id in owner_role_ids:
                if (role_id, permission_id) not in existing_grants:
                    bind.execute(
                        role_permissions.insert().values(
                            role_id=role_id,
                            permission_id=permission_id,
                        )
                    )
                    existing_grants.add((role_id, permission_id))


def _remove_capabilities(bind) -> None:
    permissions = sa.table(
        "permissions",
        sa.column("id", sa.String(36)),
        sa.column("key", sa.String(100)),
    )
    role_permissions = sa.table(
        "role_permissions",
        sa.column("permission_id", sa.String(36)),
    )
    perm_ids = [
        row.id
        for row in bind.execute(
            sa.select(permissions.c.id).where(permissions.c.key.in_(list(NEW_CAPABILITIES)))
        )
    ]
    if perm_ids:
        bind.execute(role_permissions.delete().where(role_permissions.c.permission_id.in_(perm_ids)))
        bind.execute(permissions.delete().where(permissions.c.id.in_(perm_ids)))


def upgrade() -> None:
    op.create_table(
        "cost_reconciliations",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("organization_id", sa.String(length=36), nullable=False),
        sa.Column("reconciliation_code", sa.String(length=80), nullable=False),
        sa.Column("rig_id", sa.String(length=36), nullable=False),
        sa.Column("rig_code_snapshot", sa.String(length=50), nullable=False),
        sa.Column("rig_name_snapshot", sa.String(length=200), nullable=False),
        sa.Column("well_id", sa.String(length=36), nullable=False),
        sa.Column("well_code_snapshot", sa.String(length=50), nullable=False),
        sa.Column("well_name_snapshot", sa.String(length=200), nullable=False),
        sa.Column("afe_id", sa.String(length=36), nullable=False),
        sa.Column("afe_code_snapshot", sa.String(length=50), nullable=False),
        sa.Column("afe_name_snapshot", sa.String(length=200), nullable=False),
        sa.Column("scope", sa.String(length=20), server_default="drilling", nullable=False),
        sa.Column("cost_group", sa.String(length=20), nullable=False),
        sa.Column("target_kind", sa.String(length=30), nullable=False),
        sa.Column("target_signature", sa.String(length=200), nullable=False),
        sa.Column("service_id", sa.String(length=36), nullable=True),
        sa.Column("consumable_category", sa.String(length=40), server_default="", nullable=False),
        sa.Column("item_kind", sa.String(length=30), server_default="", nullable=False),
        sa.Column("item_id", sa.String(length=36), nullable=True),
        sa.Column("is_unplanned_section", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column("unplanned_section_id", sa.String(length=36), nullable=True),
        sa.Column("hole_section_id", sa.String(length=36), nullable=True),
        sa.Column("charge_category", sa.String(length=40), server_default="", nullable=False),
        sa.Column("target_budget_key", sa.String(length=120), server_default="", nullable=False),
        sa.Column("is_afe_planned", sa.Boolean(), server_default=sa.true(), nullable=False),
        sa.Column("is_invoice_only", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column("item_code_snapshot", sa.String(length=80), server_default="", nullable=False),
        sa.Column("item_name_snapshot", sa.String(length=200), server_default="", nullable=False),
        sa.Column("service_group_snapshot", sa.String(length=80), server_default="", nullable=False),
        sa.Column("section_code_snapshot", sa.String(length=50), server_default="", nullable=False),
        sa.Column("section_name_snapshot", sa.String(length=150), server_default="", nullable=False),
        sa.Column("uom_snapshot", sa.String(length=50), server_default="", nullable=False),
        sa.Column("vendor_id", sa.String(length=36), nullable=True),
        sa.Column("vendor_code_snapshot", sa.String(length=50), server_default="", nullable=False),
        sa.Column("vendor_name_snapshot", sa.String(length=200), server_default="", nullable=False),
        sa.Column("reconciliation_mode", sa.String(length=20), nullable=False),
        sa.Column("allocation_method", sa.String(length=20), server_default="proportional", nullable=False),
        sa.Column("effective_date", sa.Date(), nullable=False),
        sa.Column("status", sa.String(length=20), server_default="draft", nullable=False),
        sa.Column("standard_currency", sa.String(length=10), nullable=False),
        sa.Column("input_currency", sa.String(length=10), nullable=False),
        sa.Column("exchange_rate", sa.Numeric(28, DECIMAL_PLACES), server_default="1", nullable=False),
        sa.Column("usd_exchange_rate", sa.Numeric(28, DECIMAL_PLACES), server_default="1", nullable=False),
        sa.Column("recorded_standard_snapshot", sa.Numeric(28, DECIMAL_PLACES), server_default="0", nullable=False),
        sa.Column("lump_sum_native_amount", sa.Numeric(28, DECIMAL_PLACES), nullable=True),
        sa.Column("lump_sum_standard_amount", sa.Numeric(28, DECIMAL_PLACES), nullable=True),
        sa.Column("reconciled_standard_total", sa.Numeric(28, DECIMAL_PLACES), server_default="0", nullable=False),
        sa.Column("adjustment_standard_snapshot", sa.Numeric(28, DECIMAL_PLACES), server_default="0", nullable=False),
        sa.Column("reconciled_usd_total", sa.Numeric(28, DECIMAL_PLACES), server_default="0", nullable=False),
        sa.Column("adjustment_usd_snapshot", sa.Numeric(28, DECIMAL_PLACES), server_default="0", nullable=False),
        sa.Column("date_line_count", sa.Integer(), server_default="0", nullable=False),
        sa.Column("invoice_stage", sa.String(length=30), server_default="actual_invoice", nullable=False),
        sa.Column("proforma_reference", sa.String(length=120), server_default="", nullable=False),
        sa.Column("proforma_amount", sa.Numeric(28, DECIMAL_PLACES), nullable=True),
        sa.Column("invoice_number", sa.String(length=120), server_default="", nullable=False),
        sa.Column("invoice_date", sa.Date(), nullable=True),
        sa.Column("linked_invoice_id", sa.String(length=36), nullable=True),
        sa.Column("linked_invoice_number_snapshot", sa.String(length=120), server_default="", nullable=False),
        sa.Column("remarks", sa.String(length=1000), nullable=False),
        sa.Column("status_remarks", sa.String(length=500), server_default="", nullable=False),
        sa.Column("revision", sa.Integer(), server_default="1", nullable=False),
        sa.Column("finalized_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("finalized_by", sa.String(length=255), server_default="", nullable=False),
        sa.Column("is_deleted", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_by", sa.String(length=255), server_default="", nullable=False),
        sa.Column("updated_by", sa.String(length=255), server_default="", nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["rig_id"], ["rigs.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["well_id"], ["wells.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["afe_id"], ["afes.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["service_id"], ["services.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["unplanned_section_id"], ["daily_cost_unplanned_sections.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["hole_section_id"], ["hole_sections.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["vendor_id"], ["vendors.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["linked_invoice_id"], ["invoice_idvs.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("organization_id", "reconciliation_code", name="uq_cost_recon_org_code"),
        sa.CheckConstraint("scope IN ('drilling', 'completion')", name="ck_cost_recon_scope"),
        sa.CheckConstraint("cost_group IN ('Services', 'Consumables')", name="ck_cost_recon_cost_group"),
        sa.CheckConstraint(
            "target_kind IN ('service', 'consumable_item', 'consumable_category')",
            name="ck_cost_recon_target_kind",
        ),
        sa.CheckConstraint(
            "consumable_category IN ('', 'Cement Additives', 'Fuel', 'Drill Bits')",
            name="ck_cost_recon_consumable_category",
        ),
        sa.CheckConstraint(
            "item_kind IN ('', 'cement_additive', 'fuel', 'drill_bit')",
            name="ck_cost_recon_item_kind",
        ),
        sa.CheckConstraint(
            "(cost_group = 'Services' AND target_kind = 'service' AND service_id IS NOT NULL "
            "AND consumable_category = '' AND item_kind = '') OR "
            "(cost_group = 'Consumables' AND target_kind IN ('consumable_item', 'consumable_category') "
            "AND service_id IS NULL AND consumable_category IN ('Cement Additives', 'Fuel', 'Drill Bits'))",
            name="ck_cost_recon_target_shape",
        ),
        sa.CheckConstraint("reconciliation_mode IN ('lump_sum', 'date_wise')", name="ck_cost_recon_mode"),
        sa.CheckConstraint("allocation_method IN ('proportional', 'planned_only')", name="ck_cost_recon_allocation"),
        sa.CheckConstraint("status IN ('draft', 'finalized')", name="ck_cost_recon_status"),
        sa.CheckConstraint(
            "invoice_stage IN ('proforma', 'actual_invoice', 'rate_adjustment', "
            "'credit_debit_note', 'lump_sum_settlement', 'other')",
            name="ck_cost_recon_invoice_stage",
        ),
        sa.CheckConstraint("exchange_rate > 0", name="ck_cost_recon_fx_positive"),
        sa.CheckConstraint("usd_exchange_rate > 0", name="ck_cost_recon_usd_fx_positive"),
        sa.CheckConstraint("recorded_standard_snapshot >= 0", name="ck_cost_recon_recorded_nonneg"),
        sa.CheckConstraint(
            "lump_sum_native_amount IS NULL OR lump_sum_native_amount >= 0",
            name="ck_cost_recon_ls_native_nonneg",
        ),
        sa.CheckConstraint(
            "lump_sum_standard_amount IS NULL OR lump_sum_standard_amount >= 0",
            name="ck_cost_recon_ls_std_nonneg",
        ),
        sa.CheckConstraint("reconciled_standard_total >= 0", name="ck_cost_recon_total_nonneg"),
        sa.CheckConstraint("reconciled_usd_total >= 0", name="ck_cost_recon_usd_total_nonneg"),
        sa.CheckConstraint(
            "proforma_amount IS NULL OR proforma_amount >= 0",
            name="ck_cost_recon_proforma_nonneg",
        ),
        sa.CheckConstraint("date_line_count >= 0", name="ck_cost_recon_date_line_count_nonneg"),
        sa.CheckConstraint("revision >= 1", name="ck_cost_recon_revision_pos"),
        sa.CheckConstraint("length(trim(remarks)) > 0", name="ck_cost_recon_remarks_required"),
    )
    op.create_index(
        "uq_cost_recon_active_target",
        "cost_reconciliations",
        ["organization_id", "afe_id", "target_signature"],
        unique=True,
        sqlite_where=sa.text("is_deleted = 0"),
        postgresql_where=sa.text("is_deleted = false"),
    )
    op.create_index("ix_cost_recon_org_id", "cost_reconciliations", ["organization_id"])
    op.create_index("ix_cost_recon_rig_id", "cost_reconciliations", ["rig_id"])
    op.create_index("ix_cost_recon_well_id", "cost_reconciliations", ["well_id"])
    op.create_index("ix_cost_recon_afe_id", "cost_reconciliations", ["afe_id"])
    op.create_index("ix_cost_recon_service_id", "cost_reconciliations", ["service_id"])
    op.create_index("ix_cost_recon_item_id", "cost_reconciliations", ["item_id"])
    op.create_index("ix_cost_recon_unplanned_sec_id", "cost_reconciliations", ["unplanned_section_id"])
    op.create_index("ix_cost_recon_hole_sec_id", "cost_reconciliations", ["hole_section_id"])
    op.create_index("ix_cost_recon_budget_key", "cost_reconciliations", ["target_budget_key"])
    op.create_index("ix_cost_recon_vendor_id", "cost_reconciliations", ["vendor_id"])
    op.create_index("ix_cost_recon_linked_inv_id", "cost_reconciliations", ["linked_invoice_id"])
    op.create_index("ix_cost_recon_org_well_del", "cost_reconciliations", ["organization_id", "well_id", "is_deleted"])
    op.create_index("ix_cost_recon_org_afe_del", "cost_reconciliations", ["organization_id", "afe_id", "is_deleted"])
    op.create_index("ix_cost_recon_org_rig_del", "cost_reconciliations", ["organization_id", "rig_id", "is_deleted"])
    op.create_index("ix_cost_recon_org_status_del", "cost_reconciliations", ["organization_id", "status", "is_deleted"])
    op.create_index(
        "ix_cost_recon_org_stage_del", "cost_reconciliations", ["organization_id", "invoice_stage", "is_deleted"]
    )
    op.create_index("ix_cost_recon_org_eff_date", "cost_reconciliations", ["organization_id", "effective_date"])

    op.create_table(
        "cost_reconciliation_date_lines",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("organization_id", sa.String(length=36), nullable=False),
        sa.Column("reconciliation_id", sa.String(length=36), nullable=False),
        sa.Column("entry_id", sa.String(length=36), nullable=True),
        sa.Column("cost_date", sa.Date(), nullable=False),
        sa.Column("source_line_id", sa.String(length=36), nullable=True),
        sa.Column("source_line_key", sa.String(length=80), server_default="", nullable=False),
        sa.Column("source_rate_item_id", sa.String(length=36), nullable=True),
        sa.Column("source_line_label_snapshot", sa.String(length=250), server_default="", nullable=False),
        sa.Column("hole_section_id", sa.String(length=36), nullable=True),
        sa.Column("phase_id", sa.String(length=36), nullable=True),
        sa.Column("activity_id", sa.String(length=36), nullable=True),
        sa.Column("classification_snapshot", sa.String(length=12), server_default="", nullable=False),
        sa.Column("charge_category_snapshot", sa.String(length=40), server_default="", nullable=False),
        sa.Column("recorded_standard_snapshot", sa.Numeric(28, DECIMAL_PLACES), server_default="0", nullable=False),
        sa.Column("input_currency", sa.String(length=10), nullable=False),
        sa.Column("exchange_rate", sa.Numeric(28, DECIMAL_PLACES), server_default="1", nullable=False),
        sa.Column("reconciled_native_amount", sa.Numeric(28, DECIMAL_PLACES), nullable=False),
        sa.Column("reconciled_standard_amount", sa.Numeric(28, DECIMAL_PLACES), nullable=False),
        sa.Column("usd_exchange_rate", sa.Numeric(28, DECIMAL_PLACES), server_default="1", nullable=False),
        sa.Column("reconciled_usd_amount", sa.Numeric(28, DECIMAL_PLACES), nullable=False),
        sa.Column("adjustment_standard_snapshot", sa.Numeric(28, DECIMAL_PLACES), server_default="0", nullable=False),
        sa.Column("invoice_stage", sa.String(length=30), server_default="", nullable=False),
        sa.Column("invoice_number", sa.String(length=120), server_default="", nullable=False),
        sa.Column("invoice_date", sa.Date(), nullable=True),
        sa.Column("remarks", sa.String(length=500), server_default="", nullable=False),
        sa.Column("sort_order", sa.Integer(), server_default="0", nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["reconciliation_id"], ["cost_reconciliations.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["entry_id"], ["daily_cost_entries.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["hole_section_id"], ["hole_sections.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["phase_id"], ["phases.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["activity_id"], ["activities.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("reconciliation_id", "cost_date", "source_line_key", name="uq_cost_recon_date_line"),
        sa.CheckConstraint("exchange_rate > 0", name="ck_cost_recon_dl_fx_pos"),
        sa.CheckConstraint("usd_exchange_rate > 0", name="ck_cost_recon_dl_usd_fx_pos"),
        sa.CheckConstraint("recorded_standard_snapshot >= 0", name="ck_cost_recon_dl_rec_nonneg"),
        sa.CheckConstraint("reconciled_native_amount >= 0", name="ck_cost_recon_dl_native_nonneg"),
        sa.CheckConstraint("reconciled_standard_amount >= 0", name="ck_cost_recon_dl_std_nonneg"),
        sa.CheckConstraint("reconciled_usd_amount >= 0", name="ck_cost_recon_dl_usd_nonneg"),
        sa.CheckConstraint(
            "invoice_stage IN ('', 'proforma', 'actual_invoice', 'rate_adjustment', "
            "'credit_debit_note', 'lump_sum_settlement', 'other')",
            name="ck_cost_recon_dl_stage",
        ),
    )
    op.create_index("ix_cost_recon_dl_org_recon", "cost_reconciliation_date_lines", ["organization_id", "reconciliation_id"])
    op.create_index("ix_cost_recon_dl_org_date", "cost_reconciliation_date_lines", ["organization_id", "cost_date"])
    op.create_index("ix_cost_recon_dl_entry", "cost_reconciliation_date_lines", ["entry_id"])

    op.create_table(
        "cost_reconciliation_events",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("organization_id", sa.String(length=36), nullable=False),
        sa.Column("reconciliation_id", sa.String(length=36), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("action", sa.String(length=30), nullable=False),
        sa.Column("reconciliation_mode", sa.String(length=20), nullable=False),
        sa.Column("previous_standard_total", sa.Numeric(28, DECIMAL_PLACES), nullable=True),
        sa.Column("new_standard_total", sa.Numeric(28, DECIMAL_PLACES), nullable=False),
        sa.Column("delta_standard", sa.Numeric(28, DECIMAL_PLACES), nullable=False),
        sa.Column("standard_currency", sa.String(length=10), nullable=False),
        sa.Column("invoice_stage", sa.String(length=30), server_default="", nullable=False),
        sa.Column("invoice_number", sa.String(length=120), server_default="", nullable=False),
        sa.Column("remarks", sa.String(length=1000), server_default="", nullable=False),
        sa.Column("actor_name", sa.String(length=255), server_default="", nullable=False),
        sa.Column("actor_email", sa.String(length=255), server_default="", nullable=False),
        sa.Column("acted_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["reconciliation_id"], ["cost_reconciliations.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.CheckConstraint(
            "action IN ('create', 'update', 'mode_switch', 'finalize', 'reopen', 'delete', 'restore', 'import')",
            name="ck_cost_recon_event_action",
        ),
        sa.CheckConstraint("reconciliation_mode IN ('lump_sum', 'date_wise')", name="ck_cost_recon_event_mode"),
        sa.CheckConstraint("revision >= 1", name="ck_cost_recon_event_rev_pos"),
    )
    op.create_index(
        "ix_cost_recon_event_recon",
        "cost_reconciliation_events",
        ["organization_id", "reconciliation_id", "acted_at"],
    )

    _seed_capabilities(op.get_bind())


def downgrade() -> None:
    _remove_capabilities(op.get_bind())
    op.drop_table("cost_reconciliation_events")
    op.drop_table("cost_reconciliation_date_lines")
    op.drop_table("cost_reconciliations")
