"""Services & Consumables Cost Reconciliation persistence models.

Cost reconciliation is a non-destructive overlay on top of immutable submitted
daily cost sheets (``daily_cost_entries`` and line tables). Daily reports are
never rewritten or reopened when commercial invoices arrive.

Mud settlements cover submitted lines grouped by section, path and fluid.

All business attributes are ordinary typed columns; no JSON payloads are stored.
Every monetary and FX rate column uses ``Numeric(28, DECIMAL_PLACES)``.
"""

from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.core.precision import DECIMAL_PLACES
from app.models.rig_well import now, uid

RECON_COST_GROUPS = ("Services", "Consumables")
RECON_TARGET_KINDS = ("service", "consumable_item", "consumable_category")
RECON_CONSUMABLE_CATEGORIES = ("Cement Additives", "Fuel", "Drill Bits")
RECON_ITEM_KINDS = ("cement_additive", "fuel", "drill_bit")
RECON_MODES = ("lump_sum", "date_wise")
RECON_ALLOCATION_METHODS = ("proportional", "planned_only")
RECON_STATUSES = ("draft", "finalized")
RECON_INVOICE_STAGES = (
    "proforma",
    "actual_invoice",
    "rate_adjustment",
    "credit_debit_note",
    "lump_sum_settlement",
    "other",
)
RECON_EVENT_ACTIONS = (
    "create",
    "update",
    "mode_switch",
    "finalize",
    "reopen",
    "delete",
    "restore",
    "import",
)
RECON_SCOPES = ("drilling", "completion")


class CostReconciliation(Base):
    """One active commercial reconciliation for a Service or non-mud Consumable on an AFE."""

    __tablename__ = "cost_reconciliations"
    __table_args__ = (
        UniqueConstraint("organization_id", "reconciliation_code", name="uq_cost_recon_org_code"),
        Index(
            "uq_cost_recon_active_target",
            "organization_id",
            "afe_id",
            "target_signature",
            unique=True,
            sqlite_where=text("is_deleted = 0"),
            postgresql_where=text("is_deleted = false"),
        ),
        CheckConstraint("scope IN ('drilling', 'completion')", name="ck_cost_recon_scope"),
        CheckConstraint("cost_group IN ('Services', 'Consumables')", name="ck_cost_recon_cost_group"),
        CheckConstraint(
            "target_kind IN ('service', 'consumable_item', 'consumable_category')",
            name="ck_cost_recon_target_kind",
        ),
        CheckConstraint(
            "consumable_category IN ('', 'Cement Additives', 'Fuel', 'Drill Bits', 'Mud Chemicals')",
            name="ck_cost_recon_consumable_category",
        ),
        CheckConstraint(
            "item_kind IN ('', 'cement_additive', 'fuel', 'drill_bit', 'mud_section')",
            name="ck_cost_recon_item_kind",
        ),
        CheckConstraint(
            "((cost_group = 'Services' AND target_kind = 'service' AND service_id IS NOT NULL "
            "AND consumable_category = '' AND item_kind = '') OR "
            "(cost_group = 'Consumables' AND target_kind IN ('consumable_item', 'consumable_category') "
            "AND service_id IS NULL AND consumable_category IN ('Cement Additives', 'Fuel', 'Drill Bits', 'Mud Chemicals')))"
            " AND (item_kind <> 'mud_section' OR consumable_category = 'Mud Chemicals')"
            " AND (consumable_category <> 'Mud Chemicals' OR (item_kind = 'mud_section' "
            "AND target_kind = 'consumable_item' AND item_id IS NOT NULL "
            "AND ((hole_section_id IS NULL) <> (unplanned_section_id IS NULL))))",
            name="ck_cost_recon_target_shape",
        ),
        CheckConstraint(
            "reconciliation_mode IN ('lump_sum', 'date_wise')",
            name="ck_cost_recon_mode",
        ),
        CheckConstraint(
            "allocation_method IN ('proportional', 'planned_only')",
            name="ck_cost_recon_allocation",
        ),
        CheckConstraint("status IN ('draft', 'finalized')", name="ck_cost_recon_status"),
        CheckConstraint(
            "invoice_stage IN ('proforma', 'actual_invoice', 'rate_adjustment', "
            "'credit_debit_note', 'lump_sum_settlement', 'other')",
            name="ck_cost_recon_invoice_stage",
        ),
        CheckConstraint("exchange_rate > 0", name="ck_cost_recon_fx_positive"),
        CheckConstraint("usd_exchange_rate > 0", name="ck_cost_recon_usd_fx_positive"),
        CheckConstraint("recorded_standard_snapshot >= 0", name="ck_cost_recon_recorded_nonneg"),
        CheckConstraint(
            "lump_sum_native_amount IS NULL OR lump_sum_native_amount >= 0",
            name="ck_cost_recon_ls_native_nonneg",
        ),
        CheckConstraint(
            "lump_sum_standard_amount IS NULL OR lump_sum_standard_amount >= 0",
            name="ck_cost_recon_ls_std_nonneg",
        ),
        CheckConstraint("reconciled_standard_total >= 0", name="ck_cost_recon_total_nonneg"),
        CheckConstraint("reconciled_usd_total >= 0", name="ck_cost_recon_usd_total_nonneg"),
        CheckConstraint(
            "proforma_amount IS NULL OR proforma_amount >= 0",
            name="ck_cost_recon_proforma_nonneg",
        ),
        CheckConstraint("date_line_count >= 0", name="ck_cost_recon_date_line_count_nonneg"),
        CheckConstraint("revision >= 1", name="ck_cost_recon_revision_pos"),
        CheckConstraint("length(trim(remarks)) > 0", name="ck_cost_recon_remarks_required"),
        Index("ix_cost_recon_org_well_del", "organization_id", "well_id", "is_deleted"),
        Index("ix_cost_recon_org_afe_del", "organization_id", "afe_id", "is_deleted"),
        Index("ix_cost_recon_org_rig_del", "organization_id", "rig_id", "is_deleted"),
        Index("ix_cost_recon_org_status_del", "organization_id", "status", "is_deleted"),
        Index("ix_cost_recon_org_stage_del", "organization_id", "invoice_stage", "is_deleted"),
        Index("ix_cost_recon_org_eff_date", "organization_id", "effective_date"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    organization_id: Mapped[str] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    reconciliation_code: Mapped[str] = mapped_column(String(80), nullable=False)

    # Scope & display snapshots
    rig_id: Mapped[str] = mapped_column(ForeignKey("rigs.id", ondelete="RESTRICT"), nullable=False, index=True)
    rig_code_snapshot: Mapped[str] = mapped_column(String(50), nullable=False)
    rig_name_snapshot: Mapped[str] = mapped_column(String(200), nullable=False)
    well_id: Mapped[str] = mapped_column(ForeignKey("wells.id", ondelete="RESTRICT"), nullable=False, index=True)
    well_code_snapshot: Mapped[str] = mapped_column(String(50), nullable=False)
    well_name_snapshot: Mapped[str] = mapped_column(String(200), nullable=False)
    afe_id: Mapped[str] = mapped_column(ForeignKey("afes.id", ondelete="RESTRICT"), nullable=False, index=True)
    afe_code_snapshot: Mapped[str] = mapped_column(String(50), nullable=False)
    afe_name_snapshot: Mapped[str] = mapped_column(String(200), nullable=False)
    scope: Mapped[str] = mapped_column(String(20), nullable=False, default="drilling", server_default="drilling")

    # Target identity (strictly typed columns, zero JSON)
    cost_group: Mapped[str] = mapped_column(String(20), nullable=False)
    target_kind: Mapped[str] = mapped_column(String(30), nullable=False)
    target_signature: Mapped[str] = mapped_column(String(200), nullable=False)
    service_id: Mapped[str | None] = mapped_column(
        ForeignKey("services.id", ondelete="RESTRICT"), nullable=True, index=True
    )
    consumable_category: Mapped[str] = mapped_column(String(40), default="", server_default="", nullable=False)
    item_kind: Mapped[str] = mapped_column(String(30), default="", server_default="", nullable=False)
    item_id: Mapped[str | None] = mapped_column(String(36), nullable=True, index=True)
    is_unplanned_section: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false", nullable=False)
    unplanned_section_id: Mapped[str | None] = mapped_column(
        ForeignKey("daily_cost_unplanned_sections.id", ondelete="RESTRICT"), nullable=True, index=True
    )
    hole_section_id: Mapped[str | None] = mapped_column(
        ForeignKey("hole_sections.id", ondelete="RESTRICT"), nullable=True, index=True
    )
    charge_category: Mapped[str] = mapped_column(String(40), default="", server_default="", nullable=False)
    target_budget_key: Mapped[str] = mapped_column(String(120), default="", server_default="", nullable=False, index=True)
    is_afe_planned: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true", nullable=False)
    is_invoice_only: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false", nullable=False)

    item_code_snapshot: Mapped[str] = mapped_column(String(80), default="", server_default="", nullable=False)
    item_name_snapshot: Mapped[str] = mapped_column(String(200), default="", server_default="", nullable=False)
    service_group_snapshot: Mapped[str] = mapped_column(String(80), default="", server_default="", nullable=False)
    section_code_snapshot: Mapped[str] = mapped_column(String(50), default="", server_default="", nullable=False)
    section_name_snapshot: Mapped[str] = mapped_column(String(150), default="", server_default="", nullable=False)
    uom_snapshot: Mapped[str] = mapped_column(String(50), default="", server_default="", nullable=False)

    vendor_id: Mapped[str | None] = mapped_column(
        ForeignKey("vendors.id", ondelete="RESTRICT"), nullable=True, index=True
    )
    vendor_code_snapshot: Mapped[str] = mapped_column(String(50), default="", server_default="", nullable=False)
    vendor_name_snapshot: Mapped[str] = mapped_column(String(200), default="", server_default="", nullable=False)

    # Mode, allocation & workflow
    reconciliation_mode: Mapped[str] = mapped_column(String(20), nullable=False)
    allocation_method: Mapped[str] = mapped_column(
        String(20), default="proportional", server_default="proportional", nullable=False
    )
    effective_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    status: Mapped[str] = mapped_column(String(20), default="draft", server_default="draft", nullable=False, index=True)

    # Currency & monetary values (Numeric(28, 3))
    standard_currency: Mapped[str] = mapped_column(String(10), nullable=False)
    input_currency: Mapped[str] = mapped_column(String(10), nullable=False)
    exchange_rate: Mapped[Decimal] = mapped_column(
        Numeric(28, DECIMAL_PLACES), default=Decimal("1"), server_default="1", nullable=False
    )
    usd_exchange_rate: Mapped[Decimal] = mapped_column(
        Numeric(28, DECIMAL_PLACES), default=Decimal("1"), server_default="1", nullable=False
    )
    recorded_standard_snapshot: Mapped[Decimal] = mapped_column(
        Numeric(28, DECIMAL_PLACES), default=Decimal("0"), server_default="0", nullable=False
    )
    lump_sum_native_amount: Mapped[Decimal | None] = mapped_column(Numeric(28, DECIMAL_PLACES), nullable=True)
    lump_sum_standard_amount: Mapped[Decimal | None] = mapped_column(Numeric(28, DECIMAL_PLACES), nullable=True)
    reconciled_standard_total: Mapped[Decimal] = mapped_column(
        Numeric(28, DECIMAL_PLACES), default=Decimal("0"), server_default="0", nullable=False
    )
    adjustment_standard_snapshot: Mapped[Decimal] = mapped_column(
        Numeric(28, DECIMAL_PLACES), default=Decimal("0"), server_default="0", nullable=False
    )
    reconciled_usd_total: Mapped[Decimal] = mapped_column(
        Numeric(28, DECIMAL_PLACES), default=Decimal("0"), server_default="0", nullable=False
    )
    adjustment_usd_snapshot: Mapped[Decimal] = mapped_column(
        Numeric(28, DECIMAL_PLACES), default=Decimal("0"), server_default="0", nullable=False
    )
    date_line_count: Mapped[int] = mapped_column(Integer, default=0, server_default="0", nullable=False)

    # Commercial / Invoice tracking (proforma -> actual invoice workflow)
    invoice_stage: Mapped[str] = mapped_column(
        String(30), default="actual_invoice", server_default="actual_invoice", nullable=False
    )
    proforma_reference: Mapped[str] = mapped_column(String(120), default="", server_default="", nullable=False)
    proforma_amount: Mapped[Decimal | None] = mapped_column(Numeric(28, DECIMAL_PLACES), nullable=True)
    invoice_number: Mapped[str] = mapped_column(String(120), default="", server_default="", nullable=False)
    invoice_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    linked_invoice_id: Mapped[str | None] = mapped_column(
        ForeignKey("invoice_idvs.id", ondelete="SET NULL"), nullable=True, index=True
    )
    linked_invoice_number_snapshot: Mapped[str] = mapped_column(String(120), default="", server_default="", nullable=False)
    remarks: Mapped[str] = mapped_column(String(1000), nullable=False)
    status_remarks: Mapped[str] = mapped_column(String(500), default="", server_default="", nullable=False)

    # Concurrency, lifecycle & audit
    revision: Mapped[int] = mapped_column(Integer, default=1, server_default="1", nullable=False)
    finalized_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # Immutable identity snapshots survive account deletion. Lifecycle actions
    # such as reopening never transfer preparation responsibility.
    created_by_user_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    prepared_by_user_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    finalized_by_user_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    finalized_by: Mapped[str] = mapped_column(String(255), default="", server_default="", nullable=False)
    is_deleted: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false", nullable=False, index=True)
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_by: Mapped[str] = mapped_column(String(255), default="", server_default="", nullable=False)
    updated_by: Mapped[str] = mapped_column(String(255), default="", server_default="", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now, onupdate=now, nullable=False)

    date_lines: Mapped[list["CostReconciliationDateLine"]] = relationship(
        back_populates="reconciliation",
        cascade="all, delete-orphan",
        order_by="CostReconciliationDateLine.cost_date, CostReconciliationDateLine.sort_order",
        lazy="selectin",
        passive_deletes=True,
    )
    events: Mapped[list["CostReconciliationEvent"]] = relationship(
        back_populates="reconciliation",
        cascade="all, delete-orphan",
        order_by="CostReconciliationEvent.acted_at.desc(), CostReconciliationEvent.revision.desc()",
        lazy="selectin",
        passive_deletes=True,
    )


class CostReconciliationDateLine(Base):
    """One reconciled date (or specific daily line on that date) under a date-wise reconciliation."""

    __tablename__ = "cost_reconciliation_date_lines"
    __table_args__ = (
        UniqueConstraint("reconciliation_id", "cost_date", "source_line_key", name="uq_cost_recon_date_line"),
        CheckConstraint("exchange_rate > 0", name="ck_cost_recon_dl_fx_pos"),
        CheckConstraint("usd_exchange_rate > 0", name="ck_cost_recon_dl_usd_fx_pos"),
        CheckConstraint("recorded_standard_snapshot >= 0", name="ck_cost_recon_dl_rec_nonneg"),
        CheckConstraint("reconciled_native_amount >= 0", name="ck_cost_recon_dl_native_nonneg"),
        CheckConstraint("reconciled_standard_amount >= 0", name="ck_cost_recon_dl_std_nonneg"),
        CheckConstraint("reconciled_usd_amount >= 0", name="ck_cost_recon_dl_usd_nonneg"),
        CheckConstraint(
            "invoice_stage IN ('', 'proforma', 'actual_invoice', 'rate_adjustment', "
            "'credit_debit_note', 'lump_sum_settlement', 'other')",
            name="ck_cost_recon_dl_stage",
        ),
        Index("ix_cost_recon_dl_org_recon", "organization_id", "reconciliation_id"),
        Index("ix_cost_recon_dl_org_date", "organization_id", "cost_date"),
        Index("ix_cost_recon_dl_entry", "entry_id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    organization_id: Mapped[str] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    reconciliation_id: Mapped[str] = mapped_column(
        ForeignKey("cost_reconciliations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    entry_id: Mapped[str | None] = mapped_column(
        ForeignKey("daily_cost_entries.id", ondelete="RESTRICT"), nullable=True
    )
    cost_date: Mapped[date] = mapped_column(Date, nullable=False)
    source_line_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    # Mirrors source_line_id or '' (plus ':rate_item_id' if rate-item scoped) so uniqueness holds in SQLite & PostgreSQL.
    source_line_key: Mapped[str] = mapped_column(String(80), default="", server_default="", nullable=False)
    source_rate_item_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    source_line_label_snapshot: Mapped[str] = mapped_column(String(250), default="", server_default="", nullable=False)

    hole_section_id: Mapped[str | None] = mapped_column(
        ForeignKey("hole_sections.id", ondelete="RESTRICT"), nullable=True
    )
    phase_id: Mapped[str | None] = mapped_column(
        ForeignKey("phases.id", ondelete="RESTRICT"), nullable=True
    )
    activity_id: Mapped[str | None] = mapped_column(
        ForeignKey("activities.id", ondelete="RESTRICT"), nullable=True
    )
    classification_snapshot: Mapped[str] = mapped_column(String(12), default="", server_default="", nullable=False)
    charge_category_snapshot: Mapped[str] = mapped_column(String(40), default="", server_default="", nullable=False)

    recorded_standard_snapshot: Mapped[Decimal] = mapped_column(
        Numeric(28, DECIMAL_PLACES), default=Decimal("0"), server_default="0", nullable=False
    )
    input_currency: Mapped[str] = mapped_column(String(10), nullable=False)
    exchange_rate: Mapped[Decimal] = mapped_column(
        Numeric(28, DECIMAL_PLACES), default=Decimal("1"), server_default="1", nullable=False
    )
    reconciled_native_amount: Mapped[Decimal] = mapped_column(Numeric(28, DECIMAL_PLACES), nullable=False)
    reconciled_standard_amount: Mapped[Decimal] = mapped_column(Numeric(28, DECIMAL_PLACES), nullable=False)
    usd_exchange_rate: Mapped[Decimal] = mapped_column(
        Numeric(28, DECIMAL_PLACES), default=Decimal("1"), server_default="1", nullable=False
    )
    reconciled_usd_amount: Mapped[Decimal] = mapped_column(Numeric(28, DECIMAL_PLACES), nullable=False)
    adjustment_standard_snapshot: Mapped[Decimal] = mapped_column(
        Numeric(28, DECIMAL_PLACES), default=Decimal("0"), server_default="0", nullable=False
    )

    invoice_stage: Mapped[str] = mapped_column(String(30), default="", server_default="", nullable=False)
    invoice_number: Mapped[str] = mapped_column(String(120), default="", server_default="", nullable=False)
    invoice_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    remarks: Mapped[str] = mapped_column(String(500), default="", server_default="", nullable=False)
    sort_order: Mapped[int] = mapped_column(Integer, default=0, server_default="0", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now, onupdate=now, nullable=False)

    reconciliation: Mapped[CostReconciliation] = relationship(back_populates="date_lines")


class CostReconciliationEvent(Base):
    """Immutable revision log for a reconciliation (proforma -> actual invoice -> credit note -> lock)."""

    __tablename__ = "cost_reconciliation_events"
    __table_args__ = (
        CheckConstraint(
            "action IN ('create', 'update', 'mode_switch', 'finalize', 'reopen', 'delete', 'restore', 'import')",
            name="ck_cost_recon_event_action",
        ),
        CheckConstraint(
            "reconciliation_mode IN ('lump_sum', 'date_wise')",
            name="ck_cost_recon_event_mode",
        ),
        CheckConstraint("revision >= 1", name="ck_cost_recon_event_rev_pos"),
        Index("ix_cost_recon_event_recon", "organization_id", "reconciliation_id", "acted_at"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    organization_id: Mapped[str] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    reconciliation_id: Mapped[str] = mapped_column(
        ForeignKey("cost_reconciliations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    revision: Mapped[int] = mapped_column(Integer, nullable=False)
    action: Mapped[str] = mapped_column(String(30), nullable=False)
    reconciliation_mode: Mapped[str] = mapped_column(String(20), nullable=False)
    previous_standard_total: Mapped[Decimal | None] = mapped_column(Numeric(28, DECIMAL_PLACES), nullable=True)
    new_standard_total: Mapped[Decimal] = mapped_column(Numeric(28, DECIMAL_PLACES), nullable=False)
    delta_standard: Mapped[Decimal] = mapped_column(Numeric(28, DECIMAL_PLACES), nullable=False)
    standard_currency: Mapped[str] = mapped_column(String(10), nullable=False)
    invoice_stage: Mapped[str] = mapped_column(String(30), default="", server_default="", nullable=False)
    invoice_number: Mapped[str] = mapped_column(String(120), default="", server_default="", nullable=False)
    remarks: Mapped[str] = mapped_column(String(1000), default="", server_default="", nullable=False)
    actor_user_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    actor_name: Mapped[str] = mapped_column(String(255), default="", server_default="", nullable=False)
    actor_email: Mapped[str] = mapped_column(String(255), default="", server_default="", nullable=False)
    acted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now, nullable=False)

    reconciliation: Mapped[CostReconciliation] = relationship(back_populates="events")


class MudSettlementSource(Base):
    """Immutable membership. A later consumption line starts another settlement."""
    __tablename__ = "mud_settlement_sources"

    reconciliation_id: Mapped[str] = mapped_column(
        ForeignKey("cost_reconciliations.id", ondelete="CASCADE"), primary_key=True
    )
    line_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    mud_type: Mapped[str] = mapped_column(String(10), nullable=False)
    path_id: Mapped[str | None] = mapped_column(String(36))
