"""Casing & completion policy comparison (Phase D, plan §4)."""

from datetime import date
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict

from app.schemas.afe import DecimalResponseModel


class CurrencyAmountOut(DecimalResponseModel):
    currency: str
    amount: Decimal


class CasingPolicyComparisonWellOut(DecimalResponseModel):
    """One well in one configuration scope, with the policy it carries for that scope."""

    well_id: str
    well_code: str
    well_name: str
    rig_id: str
    rig_name: str
    block_name: str
    well_status: str
    policy_id: str | None
    policy_code: str
    policy_name: str
    planned_days: Decimal
    configured_planned_days: Decimal
    # Shown only when an approved plan adjustment changes the configured days.
    adjusted_planned_days: Decimal | None
    # Null means no spud instant and no cost dates for the scope yet.
    actual_days: Decimal | None
    days_variance: Decimal | None
    planned_amounts: list[CurrencyAmountOut] | None = None
    actual_amounts: list[CurrencyAmountOut] | None = None
    raw_actual_amounts: list[CurrencyAmountOut] | None = None
    reconciled_amounts: list[CurrencyAmountOut] | None = None
    reconciliation_adjustment_amounts: list[CurrencyAmountOut] | None = None
    # Of which: LIH (already inside actual_amounts) and unplanned-section cost (Phase C).
    lih_amounts: list[CurrencyAmountOut] | None = None
    unplanned_amounts: list[CurrencyAmountOut] | None = None
    variance_amounts: list[CurrencyAmountOut] | None = None
    utilisation_pct: Decimal | None
    cost_pending: bool
    first_cost_date: date | None
    last_cost_date: date | None


class CasingPolicySummaryOut(DecimalResponseModel):
    """One policy's totals for the scope. ``policy_id`` null is the Not assigned row."""

    policy_id: str | None
    policy_code: str
    policy_name: str
    well_count: int
    rig_count: int
    planned_days: Decimal
    actual_days: Decimal | None
    days_variance: Decimal | None
    average_actual_days: Decimal | None
    planned_amounts: list[CurrencyAmountOut] | None = None
    actual_amounts: list[CurrencyAmountOut] | None = None
    raw_actual_amounts: list[CurrencyAmountOut] | None = None
    reconciled_amounts: list[CurrencyAmountOut] | None = None
    reconciliation_adjustment_amounts: list[CurrencyAmountOut] | None = None
    # Of which: LIH (already inside actual_amounts) and unplanned-section cost (Phase C).
    lih_amounts: list[CurrencyAmountOut] | None = None
    unplanned_amounts: list[CurrencyAmountOut] | None = None
    variance_amounts: list[CurrencyAmountOut] | None = None
    utilisation_pct: Decimal | None
    cost_pending: bool


class CasingPolicyComparisonOut(BaseModel):
    scope: Literal["drilling", "completion"]
    date_from: date | None
    date_to: date | None
    include_draft: bool
    policies: list[CasingPolicySummaryOut]
    wells: list[CasingPolicyComparisonWellOut]


class CasingPolicyComparisonExportAudit(BaseModel):
    model_config = ConfigDict(extra="forbid")

    scope: Literal["drilling", "completion"]
    format: Literal["csv", "xlsx", "pdf"]
    record_count: int
    include_draft: bool = True
