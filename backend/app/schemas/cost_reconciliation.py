"""Typed Pydantic v2 API contracts for Services & Consumables Cost Reconciliation."""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.core.precision import Decimal3
from app.domain.cost_reconciliation import is_mud_chemical_target

MAX_AMOUNT = Decimal("1000000000000")
MAX_FX_RATE = Decimal("10000000")
MAX_DATE_LINES = 1500
MAX_IMPORT_ROWS = 2000

CostGroupLit = Literal["Services", "Consumables"]
TargetKindLit = Literal["service", "consumable_item", "consumable_category"]
ConsumableCategoryLit = Literal["Cement Additives", "Fuel", "Drill Bits"]
ItemKindLit = Literal["cement_additive", "fuel", "drill_bit"]
ReconciliationModeLit = Literal["lump_sum", "date_wise"]
AllocationMethodLit = Literal["proportional", "planned_only"]
StatusLit = Literal["draft", "finalized"]
InvoiceStageLit = Literal[
    "proforma",
    "actual_invoice",
    "rate_adjustment",
    "credit_debit_note",
    "lump_sum_settlement",
    "other",
]
ScopeLit = Literal["drilling", "completion"]


def _trim(value: Any) -> Any:
    return value.strip() if isinstance(value, str) else value


def _blank_to_none(value: Any) -> Any:
    if value is None:
        return None
    if isinstance(value, str) and not value.strip():
        return None
    return value


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


# ── Inputs ──────────────────────────────────────────────────────────────────


class CostReconciliationDateLineIn(_Strict):
    cost_date: date
    source_line_id: str | None = Field(default=None, max_length=36)
    source_rate_item_id: str | None = Field(default=None, max_length=36)
    input_currency: str | None = Field(default=None, max_length=10)
    exchange_rate: Decimal3 | None = Field(default=None, gt=0, le=MAX_FX_RATE)
    usd_exchange_rate: Decimal3 | None = Field(default=None, gt=0, le=MAX_FX_RATE)
    reconciled_native_amount: Decimal3 = Field(ge=0, le=MAX_AMOUNT)
    invoice_stage: Literal[
        "",
        "proforma",
        "actual_invoice",
        "rate_adjustment",
        "credit_debit_note",
        "lump_sum_settlement",
        "other",
    ] = ""
    invoice_number: str = Field(default="", max_length=120)
    invoice_date: date | None = None
    remarks: str = Field(default="", max_length=500)

    _clean_str = field_validator("invoice_number", "remarks", mode="before")(_trim)
    _clean_opt = field_validator("source_line_id", "source_rate_item_id", "input_currency", mode="before")(
        _blank_to_none
    )


class CostReconciliationBaseIn(_Strict):
    reconciliation_mode: ReconciliationModeLit
    allocation_method: AllocationMethodLit = "proportional"
    effective_date: date | None = None
    input_currency: str = Field(min_length=1, max_length=10)
    exchange_rate: Decimal3 | None = Field(default=None, gt=0, le=MAX_FX_RATE)
    usd_exchange_rate: Decimal3 | None = Field(default=None, gt=0, le=MAX_FX_RATE)
    lump_sum_native_amount: Decimal3 | None = Field(default=None, ge=0, le=MAX_AMOUNT)
    date_lines: list[CostReconciliationDateLineIn] = Field(default_factory=list, max_length=MAX_DATE_LINES)
    invoice_stage: InvoiceStageLit = "actual_invoice"
    proforma_reference: str = Field(default="", max_length=120)
    proforma_amount: Decimal3 | None = Field(default=None, ge=0, le=MAX_AMOUNT)
    invoice_number: str = Field(default="", max_length=120)
    invoice_date: date | None = None
    linked_invoice_id: str | None = Field(default=None, max_length=36)
    vendor_id: str | None = Field(default=None, max_length=36)
    remarks: str = Field(min_length=1, max_length=1000)

    _clean_str = field_validator(
        "input_currency", "proforma_reference", "invoice_number", "remarks", mode="before"
    )(_trim)
    _clean_opt = field_validator("linked_invoice_id", "vendor_id", mode="before")(_blank_to_none)

    @field_validator("input_currency")
    @classmethod
    def _upper_currency(cls, value: str) -> str:
        return value.strip().upper()

    @field_validator("remarks")
    @classmethod
    def _non_empty_remarks(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Remarks / justification is required.")
        return value.strip()

    @model_validator(mode="after")
    def _check_mode_payload(self) -> "CostReconciliationBaseIn":
        if self.reconciliation_mode == "lump_sum":
            if self.lump_sum_native_amount is None:
                raise ValueError("Lump-sum reconciled amount is required when mode is 'lump_sum'.")
        else:
            if not self.date_lines:
                raise ValueError("At least one date line is required when mode is 'date_wise'.")
        return self


class MudInvoiceShare(_Strict):
    item_id: str = Field(min_length=1, max_length=36)
    amount: Decimal3 = Field(ge=0, le=MAX_AMOUNT)
    expected_technical: Decimal3


class CostReconciliationCreate(CostReconciliationBaseIn):
    unplanned_mud_type: Literal["WBM", "OBM", "SOBM", "OTHERS", "BRINE"] | None = None
    additional_mud_sections: list[MudInvoiceShare] = Field(default_factory=list, max_length=100)
    mud_invoice_total: Decimal3 | None = Field(default=None, ge=0, le=MAX_AMOUNT)
    expected_technical: Decimal3 | None = None
    well_id: str = Field(min_length=1, max_length=36)
    afe_id: str = Field(min_length=1, max_length=36)
    cost_group: CostGroupLit
    target_kind: TargetKindLit
    service_id: str | None = Field(default=None, max_length=36)
    consumable_category: str = Field(default="", max_length=40)
    item_kind: str = Field(default="", max_length=30)
    item_id: str | None = Field(default=None, max_length=36)
    unplanned_section_id: str | None = Field(default=None, max_length=36)
    hole_section_id: str | None = Field(default=None, max_length=36)
    charge_category: str = Field(default="", max_length=40)
    target_budget_key: str = Field(default="", max_length=120)
    finalize: bool = False

    _clean_target = field_validator(
        "well_id", "afe_id", "consumable_category", "item_kind", "charge_category", "target_budget_key",
        mode="before",
    )(_trim)
    _clean_target_opt = field_validator(
        "service_id", "item_id", "unplanned_section_id", "hole_section_id", mode="before"
    )(_blank_to_none)

    @model_validator(mode="after")
    def _validate_target(self) -> "CostReconciliationCreate":
        if self.unplanned_mud_type and (self.item_kind != "mud_section" or not self.unplanned_section_id):
            raise ValueError("Choose a fluid only for an unplanned mud section.")
        if self.additional_mud_sections or self.mud_invoice_total is not None:
            shares = self.additional_mud_sections
            if (self.item_kind != "mud_section" or self.reconciliation_mode != "lump_sum"
                    or not shares or not self.invoice_number or self.lump_sum_native_amount is None
                    or len({self.item_id, *(part.item_id for part in shares)}) != len(shares) + 1
                    or self.mud_invoice_total != self.lump_sum_native_amount + sum(part.amount for part in shares)):
                raise ValueError("Provide one invoice number and unique mud section amounts totaling the invoice.")
        if is_mud_chemical_target(self.consumable_category, self.item_kind) or self.item_kind == "mud_section":
            if not (self.cost_group == "Consumables" and self.consumable_category == "Mud Chemicals"
                    and self.target_kind == "consumable_item" and self.item_kind == "mud_section"
                    and self.item_id and bool(self.hole_section_id) != bool(self.unplanned_section_id)
                    and not self.charge_category and not self.service_id):
                raise ValueError("Select one submitted mud section and fluid from Cost Reconciliation.")
            return self
        if self.cost_group == "Services":
            if self.target_kind != "service" or not self.service_id:
                raise ValueError("Services reconciliation requires target_kind='service' and a valid service_id.")
            if self.consumable_category or self.item_kind or self.item_id:
                raise ValueError("Consumable fields must be blank for a Services reconciliation.")
        else:
            if self.target_kind not in ("consumable_item", "consumable_category"):
                raise ValueError("Consumables reconciliation requires target_kind 'consumable_item' or 'consumable_category'.")
            if self.service_id:
                raise ValueError("service_id must be blank for a Consumables reconciliation.")
            if self.consumable_category not in ("Cement Additives", "Fuel", "Drill Bits"):
                raise ValueError(
                    "Only 'Cement Additives', 'Fuel', and 'Drill Bits' may be reconciled here. "
                    "For mud use a submitted section target."
                )
            if self.target_kind == "consumable_item" and not self.item_id:
                raise ValueError("item_id is required when target_kind='consumable_item'.")
            if self.target_kind == "consumable_category" and self.item_id:
                raise ValueError("item_id must be omitted when target_kind='consumable_category'.")
        if self.unplanned_section_id and self.hole_section_id:
            raise ValueError("Specify either unplanned_section_id or hole_section_id, not both.")
        return self


class CostReconciliationUpdate(CostReconciliationBaseIn):
    expected_revision: int = Field(ge=1)
    confirm_mode_switch: bool = False
    finalize: bool = False


class CostReconciliationPreviewIn(CostReconciliationCreate):
    exclude_reconciliation_id: str | None = Field(default=None, max_length=36)
    include_draft: bool = True
    remarks: str = Field(default="Preview", max_length=1000)

    @field_validator("remarks")
    @classmethod
    def _preview_remarks(cls, value: str) -> str:
        return (value or "Preview").strip() or "Preview"


class CostReconciliationReopenIn(_Strict):
    remarks: str = Field(min_length=1, max_length=500)
    expected_revision: int | None = Field(default=None, ge=1)

    @field_validator("remarks", mode="before")
    @classmethod
    def _clean(cls, value: Any) -> Any:
        return value.strip() if isinstance(value, str) else value

    @field_validator("remarks")
    @classmethod
    def _req(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Reason is required to reopen a finalized reconciliation.")
        return value.strip()


class CostReconciliationFinalizeIn(_Strict):
    remarks: str = Field(default="", max_length=500)
    expected_revision: int | None = Field(default=None, ge=1)

    _clean = field_validator("remarks", mode="before")(_trim)


class CostReconciliationIDs(_Strict):
    ids: list[str] = Field(min_length=1, max_length=500)
    remarks: str = Field(default="", max_length=500)


class CostReconciliationExportAudit(_Strict):
    format: Literal["csv", "xlsx", "pdf", "print"]
    view: str = Field(default="workspace", max_length=80)
    row_count: int = Field(ge=0)
    well_id: str | None = Field(default=None, max_length=36)
    afe_id: str | None = Field(default=None, max_length=36)
    summary: str = Field(default="", max_length=400)


class CostReconciliationImportRow(_Strict):
    well_code: str = Field(min_length=1, max_length=80)
    afe_code: str = Field(min_length=1, max_length=80)
    cost_group: str = Field(min_length=1, max_length=30)
    target_kind: str = Field(default="", max_length=30)
    item_code: str = Field(default="", max_length=80)
    consumable_category: str = Field(default="", max_length=60)
    unplanned_section_code: str = Field(default="", max_length=80)
    hole_section_code: str = Field(default="", max_length=80)
    charge_category: str = Field(default="", max_length=40)
    reconciliation_mode: str = Field(default="lump_sum", max_length=20)
    allocation_method: str = Field(default="proportional", max_length=20)
    effective_date: date | None = None
    cost_date: date | None = None
    input_currency: str = Field(default="", max_length=10)
    exchange_rate: Decimal3 | None = Field(default=None, gt=0, le=MAX_FX_RATE)
    usd_exchange_rate: Decimal3 | None = Field(default=None, gt=0, le=MAX_FX_RATE)
    reconciled_amount: Decimal3 = Field(ge=0, le=MAX_AMOUNT)
    invoice_stage: str = Field(default="actual_invoice", max_length=30)
    proforma_reference: str = Field(default="", max_length=120)
    proforma_amount: Decimal3 | None = Field(default=None, ge=0, le=MAX_AMOUNT)
    invoice_number: str = Field(default="", max_length=120)
    invoice_date: date | None = None
    remarks: str = Field(min_length=1, max_length=1000)

    _clean = field_validator(
        "well_code", "afe_code", "cost_group", "target_kind", "item_code", "consumable_category",
        "unplanned_section_code", "hole_section_code", "charge_category", "reconciliation_mode",
        "allocation_method", "input_currency", "invoice_stage", "proforma_reference",
        "invoice_number", "remarks", mode="before",
    )(_trim)


class CostReconciliationImportRequest(_Strict):
    rows: list[CostReconciliationImportRow] = Field(min_length=1, max_length=MAX_IMPORT_ROWS)
    finalize: bool = False


# ── Outputs ─────────────────────────────────────────────────────────────────


class ReconReferenceRig(BaseModel):
    id: str
    rig_code: str
    rig_name: str


class ReconReferenceWell(BaseModel):
    id: str
    rig_id: str | None = None
    well_code: str
    well_name: str
    drilling_status: str = "upcoming"
    completion_status: str = "upcoming"
    drilling_progress_completed_at: datetime | None = None
    completion_progress_completed_at: datetime | None = None
    default_currency: str = "USD"
    has_daily_entries: bool = False
    reconciliation_count: int = 0


class ReconReferenceAfe(BaseModel):
    id: str
    well_id: str
    rig_id: str | None = None
    afe_code: str
    afe_name: str
    configuration_scope: str = "drilling"
    status: str = ""
    standard_currency: str = "USD"
    latest_usd_exchange_rate: Decimal3 = Decimal("1.000")
    baseline_exchange_rates: dict[str, Decimal3] = Field(default_factory=dict)
    entry_count: int = 0
    latest_cost_date: date | None = None


class ReconReferenceCurrency(BaseModel):
    code: str
    name: str
    symbol: str = ""
    is_default: bool = False


class ReconReferenceService(BaseModel):
    id: str
    service_code: str
    service_name: str
    service_group: str = ""


class ReconReferenceConsumable(BaseModel):
    id: str
    item_kind: str
    category: str
    item_code: str
    item_name: str
    uom: str = ""


class ReconReferenceVendor(BaseModel):
    id: str
    vendor_code: str
    vendor_name: str


class ReconReferenceOption(BaseModel):
    value: str
    label: str
    description: str = ""


class CostReconciliationReference(BaseModel):
    default_currency: str = "USD"
    rigs: list[ReconReferenceRig] = Field(default_factory=list)
    wells: list[ReconReferenceWell] = Field(default_factory=list)
    afes: list[ReconReferenceAfe] = Field(default_factory=list)
    currencies: list[ReconReferenceCurrency] = Field(default_factory=list)
    services: list[ReconReferenceService] = Field(default_factory=list)
    consumables: list[ReconReferenceConsumable] = Field(default_factory=list)
    vendors: list[ReconReferenceVendor] = Field(default_factory=list)
    invoice_stages: list[ReconReferenceOption] = Field(default_factory=list)
    allocation_methods: list[ReconReferenceOption] = Field(default_factory=list)
    consumable_categories: list[str] = Field(default_factory=list)
    can_link_invoices: bool = False
    deleted_count: int = 0


class ReconInvoiceOption(BaseModel):
    id: str
    invoice_number: str
    invoice_date: date
    vendor_id: str
    vendor_code: str
    vendor_name: str
    currency_code: str
    service_description: str
    invoice_subtotal: Decimal3
    verified_subtotal: Decimal3
    workflow_status: str = ""


class CostReconciliationDateLineOut(BaseModel):
    id: str
    reconciliation_id: str
    entry_id: str | None = None
    cost_date: date
    source_line_id: str | None = None
    source_rate_item_id: str | None = None
    source_line_key: str = ""
    source_line_label: str = ""
    hole_section_id: str | None = None
    phase_id: str | None = None
    activity_id: str | None = None
    classification: str = ""
    charge_category: str = ""
    recorded_standard_snapshot: Decimal3
    live_recorded_standard: Decimal3 = Decimal("0.000")
    recorded_changed: bool = False
    recorded_drift: Decimal3 = Decimal("0.000")
    input_currency: str
    exchange_rate: Decimal3
    reconciled_native_amount: Decimal3
    reconciled_standard_amount: Decimal3
    usd_exchange_rate: Decimal3
    reconciled_usd_amount: Decimal3
    adjustment_standard: Decimal3
    invoice_stage: str = ""
    invoice_number: str = ""
    invoice_date: date | None = None
    remarks: str = ""
    sort_order: int = 0


class CostReconciliationEventOut(BaseModel):
    id: str
    revision: int
    action: str
    reconciliation_mode: str
    previous_standard_total: Decimal3 | None = None
    new_standard_total: Decimal3
    delta_standard: Decimal3
    standard_currency: str
    invoice_stage: str = ""
    invoice_number: str = ""
    remarks: str = ""
    actor_name: str = ""
    actor_email: str = ""
    acted_at: datetime


class CostReconciliationOut(BaseModel):
    id: str
    reconciliation_code: str
    rig_id: str
    rig_code: str
    rig_name: str
    well_id: str
    well_code: str
    well_name: str
    afe_id: str
    afe_code: str
    afe_name: str
    scope: str
    cost_group: str
    target_kind: str
    target_signature: str
    service_id: str | None = None
    consumable_category: str = ""
    item_kind: str = ""
    item_id: str | None = None
    is_unplanned_section: bool = False
    unplanned_section_id: str | None = None
    hole_section_id: str | None = None
    charge_category: str = ""
    target_budget_key: str = ""
    is_afe_planned: bool = True
    is_invoice_only: bool = False
    item_code: str
    item_name: str
    service_group: str = ""
    section_code: str = ""
    section_name: str = ""
    section_label: str = ""
    uom: str = ""
    vendor_id: str | None = None
    vendor_code: str = ""
    vendor_name: str = ""
    reconciliation_mode: str
    allocation_method: str
    effective_date: date
    status: str
    standard_currency: str
    input_currency: str
    exchange_rate: Decimal3
    usd_exchange_rate: Decimal3
    recorded_standard_snapshot: Decimal3
    live_recorded_standard: Decimal3 = Decimal("0.000")
    recorded_changed: bool = False
    recorded_drift: Decimal3 = Decimal("0.000")
    lump_sum_native_amount: Decimal3 | None = None
    lump_sum_standard_amount: Decimal3 | None = None
    reconciled_standard_total: Decimal3
    adjustment_standard: Decimal3
    reconciled_usd_total: Decimal3
    adjustment_usd: Decimal3
    date_line_count: int = 0
    invoice_stage: str
    proforma_reference: str = ""
    proforma_amount: Decimal3 | None = None
    invoice_number: str = ""
    invoice_date: date | None = None
    linked_invoice_id: str | None = None
    linked_invoice_number: str = ""
    remarks: str
    status_remarks: str = ""
    revision: int
    finalized_at: datetime | None = None
    finalized_by: str = ""
    review_blocker: str = ""
    is_deleted: bool = False
    deleted_at: datetime | None = None
    created_by: str = ""
    updated_by: str = ""
    created_at: datetime
    updated_at: datetime
    date_lines: list[CostReconciliationDateLineOut] = Field(default_factory=list)
    events: list[CostReconciliationEventOut] = Field(default_factory=list)


class CostReconciliationLedgerRow(BaseModel):
    id: str
    reconciliation_id: str
    reconciliation_code: str
    status: str
    well_id: str
    well_code: str
    well_name: str
    afe_id: str
    afe_code: str
    scope: str
    cost_group: str
    item_code: str
    item_name: str
    consumable_category: str = ""
    section_label: str = ""
    is_unplanned_section: bool = False
    cost_date: date
    source_line_label: str = ""
    classification: str = ""
    charge_category: str = ""
    standard_currency: str
    recorded_standard: Decimal3
    reconciled_standard: Decimal3
    adjustment_standard: Decimal3
    input_currency: str
    exchange_rate: Decimal3
    reconciled_native: Decimal3
    invoice_stage: str = ""
    invoice_number: str = ""
    invoice_date: date | None = None
    remarks: str = ""


class WorkspaceSectionOption(BaseModel):
    id: str
    code: str
    name: str
    is_unplanned: bool = False


class WorkspaceItemOut(BaseModel):
    raw_mud_amount: Decimal3 | None = None
    target_signature: str
    afe_id: str
    afe_code: str
    scope: str
    cost_group: str
    target_kind: str
    service_id: str | None = None
    consumable_category: str = ""
    item_kind: str = ""
    item_id: str | None = None
    is_unplanned_section: bool = False
    unplanned_section_id: str | None = None
    hole_section_id: str | None = None
    charge_category: str = ""
    target_budget_key: str = ""
    is_afe_planned: bool = True
    is_invoice_only: bool = False
    mud_managed: bool = False
    item_code: str
    item_name: str
    service_group: str = ""
    section_code: str = ""
    section_name: str = ""
    section_label: str = ""
    uom: str = ""
    vendor_id: str | None = None
    vendor_code: str = ""
    vendor_name: str = ""
    standard_currency: str
    planned_amount: Decimal3 = Decimal("0.000")
    recorded_amount: Decimal3 = Decimal("0.000")
    recorded_usd: Decimal3 = Decimal("0.000")
    recorded_days_count: int = 0
    first_cost_date: date | None = None
    last_cost_date: date | None = None
    effective_amount: Decimal3 = Decimal("0.000")
    adjustment_amount: Decimal3 = Decimal("0.000")
    variance_vs_afe: Decimal3 = Decimal("0.000")
    reconciliation: CostReconciliationOut | None = None
    blocked_by_code: str = ""
    blocked_by_reason: str = ""


class WorkspaceKpisOut(BaseModel):
    standard_currency: str = "USD"
    mixed_currencies: bool = False
    effective_afe_total: Decimal3 = Decimal("0.000")
    recorded_services: Decimal3 = Decimal("0.000")
    recorded_consumables_non_mud: Decimal3 = Decimal("0.000")
    recorded_mud_total: Decimal3 = Decimal("0.000")
    recorded_tangibles: Decimal3 = Decimal("0.000")
    recorded_other_expenses: Decimal3 = Decimal("0.000")
    recorded_total: Decimal3 = Decimal("0.000")
    mud_reconciliation_adjustment: Decimal3 = Decimal("0.000")
    has_mud_reconciliation: bool = False
    service_reconciliation_adjustment: Decimal3 = Decimal("0.000")
    consumable_reconciliation_adjustment: Decimal3 = Decimal("0.000")
    cost_reconciliation_adjustment: Decimal3 = Decimal("0.000")
    total_reconciliation_adjustment: Decimal3 = Decimal("0.000")
    final_reconciled_total: Decimal3 = Decimal("0.000")
    afe_balance_reconciled: Decimal3 = Decimal("0.000")
    total_items: int = 0
    reconciled_items: int = 0
    draft_items: int = 0
    finalized_items: int = 0
    proforma_pending_items: int = 0
    drift_items: int = 0


class CostReconciliationWorkspaceOut(BaseModel):
    well_id: str
    well_code: str
    well_name: str
    rig_id: str | None = None
    rig_code: str = ""
    rig_name: str = ""
    afe_id: str | None = None
    afe_code: str = ""
    afe_name: str = ""
    scope: str = "drilling"
    scope_status: str = "active"
    is_frozen: bool = False
    blocker_message: str = ""
    progress_completed_at: datetime | None = None
    standard_currency: str = "USD"
    latest_usd_exchange_rate: Decimal3 = Decimal("1.000")
    baseline_exchange_rates: dict[str, Decimal3] = Field(default_factory=dict)
    include_draft: bool = True
    afes: list[ReconReferenceAfe] = Field(default_factory=list)
    sections: list[WorkspaceSectionOption] = Field(default_factory=list)
    kpis: WorkspaceKpisOut
    items: list[WorkspaceItemOut] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


class ItemRecordedLineOut(BaseModel):
    line_id: str
    rate_item_id: str = ""
    source_line_key: str
    activity_label: str = ""
    sub_activity_label: str = ""
    section_label: str = ""
    phase_label: str = ""
    classification: str = "Planned"
    charge_category: str = ""
    charging_basis: str = ""
    quantity: Decimal3 = Decimal("0.000")
    quantity_unit: str = ""
    unit_rate: Decimal3 = Decimal("0.000")
    native_currency: str = "USD"
    native_amount: Decimal3 = Decimal("0.000")
    standard_amount: Decimal3 = Decimal("0.000")
    usd_amount: Decimal3 = Decimal("0.000")
    vendor_name: str = ""
    remarks: str = ""
    existing_date_line: CostReconciliationDateLineOut | None = None


class ItemDateGroupOut(BaseModel):
    entry_id: str | None = None
    daily_cost_code: str = ""
    cost_date: date
    entry_status: str = "submitted"
    section_summary: str = ""
    recorded_day_total: Decimal3 = Decimal("0.000")
    recorded_day_usd: Decimal3 = Decimal("0.000")
    effective_day_total: Decimal3 = Decimal("0.000")
    adjustment_day_total: Decimal3 = Decimal("0.000")
    is_overridden: bool = False
    override_kind: Literal["none", "date_total", "line_level"] = "none"
    existing_date_line: CostReconciliationDateLineOut | None = None
    lines: list[ItemRecordedLineOut] = Field(default_factory=list)


class CostReconciliationItemDatesOut(BaseModel):
    well_id: str
    afe_id: str
    standard_currency: str
    latest_usd_exchange_rate: Decimal3 = Decimal("1.000")
    target_signature: str
    recorded_total: Decimal3 = Decimal("0.000")
    recorded_usd: Decimal3 = Decimal("0.000")
    effective_total: Decimal3 = Decimal("0.000")
    adjustment_total: Decimal3 = Decimal("0.000")
    existing_reconciliation_id: str | None = None
    existing_mode: str | None = None
    dates: list[ItemDateGroupOut] = Field(default_factory=list)


class AllocationPreviewRow(BaseModel):
    cost_date: date
    section_label: str = ""
    phase_label: str = ""
    activity_label: str = ""
    classification: str = "Planned"
    vendor_name: str = ""
    budget_key: str = ""
    delta_standard: Decimal3
    delta_usd: Decimal3


class CostReconciliationPreviewOut(BaseModel):
    valid: bool = True
    conflict_error: str = ""
    standard_currency: str
    exchange_rate: Decimal3
    usd_exchange_rate: Decimal3
    effective_date: date
    recorded_standard_total: Decimal3
    recorded_usd_total: Decimal3
    reconciled_standard_total: Decimal3
    reconciled_usd_total: Decimal3
    adjustment_standard: Decimal3
    adjustment_usd: Decimal3
    is_invoice_only: bool = False
    allocations: list[AllocationPreviewRow] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


class CostReconciliationBulkResult(BaseModel):
    processed: int
    ids: list[str] = Field(default_factory=list)


class CostReconciliationImportError(BaseModel):
    row: int
    field: str = ""
    message: str


class CostReconciliationImportResponse(BaseModel):
    imported: int = 0
    created_records: int = 0
    updated_records: int = 0
    date_lines_imported: int = 0
    errors: list[CostReconciliationImportError] = Field(default_factory=list)


class CostReconciliationOverviewWellOut(BaseModel):
    well_id: str
    scope: str = ""
    currency: str
    services_adjustment: Decimal3 = Decimal("0.000")
    consumables_adjustment: Decimal3 = Decimal("0.000")
    total_adjustment: Decimal3 = Decimal("0.000")
    unplanned_section_adjustment: Decimal3 = Decimal("0.000")
    total_adjustment_usd: Decimal3 = Decimal("0.000")
    reconciled_items_count: int = 0
    draft_items_count: int = 0
    finalized_items_count: int = 0
    proforma_pending_count: int = 0
    has_reconciliation: bool = False


class CostReconciliationOverviewOut(BaseModel):
    wells: list[CostReconciliationOverviewWellOut] = Field(default_factory=list)
