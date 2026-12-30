"""Typed API contracts for Rig & Well Management."""

from datetime import datetime
from decimal import Decimal
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.core.precision import Decimal3, Decimal3Days


def _trim_required(value: Any) -> Any:
    return value.strip() if isinstance(value, str) else value


def _trim_optional(value: Any) -> Any:
    return value.strip() if isinstance(value, str) else value


def _normalise_code(value: Any) -> Any:
    return value.strip().upper() if isinstance(value, str) else value


class RigCreate(BaseModel):
    rig_code: str = Field(min_length=1, max_length=50)
    rig_name: str = Field(min_length=1, max_length=200)
    remarks: str = Field(default="", max_length=1000)

    model_config = ConfigDict(extra="forbid")

    @field_validator("rig_code", mode="before")
    @classmethod
    def normalise_code(cls, value: Any) -> Any:
        return _normalise_code(value)

    @field_validator("rig_name", mode="before")
    @classmethod
    def trim_name(cls, value: Any) -> Any:
        return _trim_required(value)

    @field_validator("remarks", mode="before")
    @classmethod
    def trim_remarks(cls, value: Any) -> Any:
        return _trim_optional(value)


class RigUpdate(BaseModel):
    rig_code: str | None = Field(default=None, min_length=1, max_length=50)
    rig_name: str | None = Field(default=None, min_length=1, max_length=200)
    remarks: str | None = Field(default=None, max_length=1000)

    model_config = ConfigDict(extra="forbid")

    @field_validator("rig_code", mode="before")
    @classmethod
    def normalise_code(cls, value: Any) -> Any:
        return _normalise_code(value)

    @field_validator("rig_name", mode="before")
    @classmethod
    def trim_name(cls, value: Any) -> Any:
        return _trim_required(value)

    @field_validator("remarks", mode="before")
    @classmethod
    def trim_remarks(cls, value: Any) -> Any:
        return _trim_optional(value)


class RigOut(BaseModel):
    id: str
    rig_code: str
    rig_name: str
    remarks: str
    well_count: int = 0
    is_deleted: bool
    deleted_at: datetime | None = None
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class RigDropdownOut(BaseModel):
    id: str
    rig_code: str
    rig_name: str
    display_name: str
    well_count: int = 0


class BlockCreate(BaseModel):
    block_code: str = Field(min_length=1, max_length=50)
    block_name: str = Field(min_length=1, max_length=200)
    description: str = Field(default="", max_length=1000)

    model_config = ConfigDict(extra="forbid")

    @field_validator("block_code", mode="before")
    @classmethod
    def normalise_code(cls, value: Any) -> Any:
        return _normalise_code(value)

    @field_validator("block_name", mode="before")
    @classmethod
    def trim_name(cls, value: Any) -> Any:
        return _trim_required(value)

    @field_validator("description", mode="before")
    @classmethod
    def trim_description(cls, value: Any) -> Any:
        return _trim_optional(value)


class BlockUpdate(BaseModel):
    block_code: str | None = Field(default=None, min_length=1, max_length=50)
    block_name: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=1000)

    model_config = ConfigDict(extra="forbid")

    @field_validator("block_code", mode="before")
    @classmethod
    def normalise_code(cls, value: Any) -> Any:
        return _normalise_code(value)

    @field_validator("block_name", mode="before")
    @classmethod
    def trim_name(cls, value: Any) -> Any:
        return _trim_required(value)

    @field_validator("description", mode="before")
    @classmethod
    def trim_description(cls, value: Any) -> Any:
        return _trim_optional(value)


class BlockOut(BaseModel):
    id: str
    block_code: str
    block_name: str
    description: str
    well_count: int = 0
    is_deleted: bool
    deleted_at: datetime | None = None
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class BlockDropdownOut(BaseModel):
    id: str
    block_code: str
    block_name: str
    description: str = ""
    display_name: str
    well_count: int = 0


class WellCreate(BaseModel):
    rig_id: str = Field(min_length=1, max_length=36)
    block_id: str = Field(min_length=1, max_length=36)
    well_code: str = Field(min_length=1, max_length=50)
    well_name: str = Field(min_length=1, max_length=200)
    well_location: str = Field(min_length=1, max_length=300)
    objective: str = Field(min_length=1, max_length=500)
    remarks: str = Field(default="", max_length=1000)
    scopes: list[Literal["drilling", "completion"]] = Field(
        default_factory=lambda: ["drilling", "completion"], min_length=1, max_length=2
    )
    # Casing (Drilling) and completion (Completion) policies, optional at creation.
    # A scope needs its policy before it can become Active (see casing_policies).
    drilling_casing_policy_id: str | None = Field(default=None, min_length=1, max_length=36)
    completion_casing_policy_id: str | None = Field(default=None, min_length=1, max_length=36)
    # Tracking status applied to every scope created here. A well is `upcoming`
    # unless the register is told the operations have already started (importing a
    # well that is currently drilling). A scope can never be created `completed`.
    status: Literal["upcoming", "active"] = "upcoming"

    model_config = ConfigDict(extra="forbid")

    @field_validator("well_code", mode="before")
    @classmethod
    def normalise_code(cls, value: Any) -> Any:
        return _normalise_code(value)

    @field_validator("rig_id", "block_id", "well_name", "well_location", "objective", mode="before")
    @classmethod
    def trim_required(cls, value: Any) -> Any:
        return _trim_required(value)

    @field_validator("remarks", mode="before")
    @classmethod
    def trim_remarks(cls, value: Any) -> Any:
        return _trim_optional(value)

    @field_validator("scopes", mode="after")
    @classmethod
    def unique_scopes(cls, value: list[Literal["drilling", "completion"]]) -> list[Literal["drilling", "completion"]]:
        ordered: list[Literal["drilling", "completion"]] = []
        for item in value:
            if item not in ordered:
                ordered.append(item)
        return ordered


class WellUpdate(BaseModel):
    # Explicit null clears a policy, which is refused once that scope has started (D2).
    drilling_casing_policy_id: str | None = Field(default=None, min_length=1, max_length=36)
    completion_casing_policy_id: str | None = Field(default=None, min_length=1, max_length=36)
    rig_id: str | None = Field(default=None, min_length=1, max_length=36)
    block_id: str | None = Field(default=None, min_length=1, max_length=36)
    well_code: str | None = Field(default=None, min_length=1, max_length=50)
    well_name: str | None = Field(default=None, min_length=1, max_length=200)
    well_location: str | None = Field(default=None, min_length=1, max_length=300)
    objective: str | None = Field(default=None, min_length=1, max_length=500)
    remarks: str | None = Field(default=None, max_length=1000)

    model_config = ConfigDict(extra="forbid")

    @field_validator("well_code", mode="before")
    @classmethod
    def normalise_code(cls, value: Any) -> Any:
        return _normalise_code(value)

    @field_validator("rig_id", "block_id", "well_name", "well_location", "objective", mode="before")
    @classmethod
    def trim_required(cls, value: Any) -> Any:
        return _trim_required(value)

    @field_validator("remarks", mode="before")
    @classmethod
    def trim_remarks(cls, value: Any) -> Any:
        return _trim_optional(value)


# The two ladders of a configuration scope. ``app.services.well_lifecycle`` owns
# the rules; these aliases only keep every payload on the same vocabulary.
WellStatus = Literal["upcoming", "active", "final_review", "completed"]
PlanStatus = Literal["draft", "configured", "completed"]


class WellTransitionOption(BaseModel):
    """One status move the register may offer for a scope right now."""

    action: str
    label: str
    description: str
    ladder: Literal["well", "plan"]
    direction: Literal["forward", "rollback"]
    to_status: WellStatus
    to_plan: PlanStatus
    permission: str
    base_permission: str = ""
    # Whether the viewer holds ``permission``. A register hides a move the viewer
    # may never make, and shows a permitted-but-blocked one disabled with ``reason``.
    permitted: bool = True
    # False when a precondition is missing or the viewer lacks the permission;
    # ``reason`` then says what to do, so the menu can show it instead of failing.
    allowed: bool
    reason: str = ""


class WellOut(BaseModel):
    completion_status: WellStatus = "upcoming"
    completion_config_status: PlanStatus = "draft"
    completion_section_count: int = 0
    id: str
    rig_id: str
    rig_code: str
    rig_name: str
    rig_display: str
    well_code: str
    well_name: str
    well_location: str
    block_id: str
    block_code: str
    block_name: str
    block: str
    objective: str
    remarks: str
    status: WellStatus
    config_status: PlanStatus
    # Roll-up of the live scopes: what the registers and dashboards segregate on.
    tracking_status: WellStatus = "upcoming"
    upcoming_scope_count: int = 0
    active_scope_count: int = 0
    final_review_scope_count: int = 0
    completed_scope_count: int = 0
    # The status moves each live scope can make now, decided by the server so the
    # register never offers a move the API would refuse.
    drilling_transitions: list[WellTransitionOption] = Field(default_factory=list)
    completion_transitions: list[WellTransitionOption] = Field(default_factory=list)
    depth_unit: Literal["m", "ft"]
    completion_depth_unit: Literal["m", "ft"]
    standard_depth_unit: Literal["m"] = "m"
    total_depth: Decimal | None = None
    total_depth_m: Decimal | None = None
    total_days: Decimal = Decimal("0")
    completion_total_depth: Decimal | None = None
    completion_total_depth_m: Decimal | None = None
    completion_total_days: Decimal = Decimal("0")
    section_count: int = 0
    sub_activity_count: int = 0
    drilling_sub_activity_count: int = 0
    completion_sub_activity_count: int = 0
    drilling_is_deleted: bool = False
    drilling_deleted_at: datetime | None = None
    drilling_purged: bool = False
    completion_is_deleted: bool = False
    completion_deleted_at: datetime | None = None
    completion_purged: bool = False
    # Casing (Drilling) and completion (Completion) policy per scope. ``*_policy_missing``
    # is True for a live scope with no policy: the register cautions and offers bulk assignment.
    drilling_casing_policy_id: str | None = None
    drilling_casing_policy_code: str | None = None
    drilling_casing_policy_name: str | None = None
    drilling_policy_missing: bool = False
    completion_casing_policy_id: str | None = None
    completion_casing_policy_code: str | None = None
    completion_casing_policy_name: str | None = None
    completion_policy_missing: bool = False
    is_deleted: bool
    deleted_at: datetime | None = None
    created_at: datetime
    updated_at: datetime
    # Latest approved drilling-scope plan adjustment, when one exists. Null
    # means no approved adjustment, so callers use total_days above.
    adjusted_total_days: Decimal | None = None
    has_plan_adjustment: bool = False
    plan_revision: int | None = None
    # Optimistic-concurrency revision for transitions (send it back as
    # ``expected_revision``); bumped by every accepted status move.
    lifecycle_revision: int = 1
    # Last transition actor per scope ('' when unknown/legacy baseline).
    drilling_last_actor: str = ""
    completion_last_actor: str = ""

    model_config = ConfigDict(from_attributes=True)


class WellLifecycleHistoryOut(BaseModel):
    """One append-only transition record (audit trail of the ladders)."""

    id: str
    well_id: str
    scope: str
    sequence: int
    action: str
    direction: str
    event_kind: str
    status_before: str
    status_after: str
    plan_before: str
    plan_after: str
    actor_user_id: str | None = None
    actor_name: str = ""
    reason: str = ""
    request_id: str = ""
    closeout_revision: int | None = None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class WellLifecycleHistoryPage(BaseModel):
    items: list[WellLifecycleHistoryOut]
    total: int
    page: int
    page_size: int
    pages: int


class CloseoutSourceOut(BaseModel):
    afe_id: str
    afe_code: str
    path_id: str | None
    kind: str
    source_id: str
    revision_ref: str
    amount: Decimal
    tangibles: Decimal

    model_config = ConfigDict(from_attributes=True)


class WellCloseoutOut(BaseModel):
    """One immutable closeout revision total set for a scope/currency."""

    id: str
    scope: str
    revision: int
    currency: str = ""
    afe_total: Decimal | None = None
    actual_total: Decimal | None = None
    services_total: Decimal | None = None
    consumables_total: Decimal | None = None
    tangibles_total: Decimal | None = None
    other_expenses_total: Decimal | None = None
    tangible_planned: Decimal | None = None
    tangible_booked: Decimal | None = None
    tangible_remaining: Decimal | None = None
    tangible_acknowledged: bool = False
    submitted_sheet_count: int = 0
    source_max_entry_updated_at: datetime | None = None
    source_revision_ref: str = ""
    sources: list[CloseoutSourceOut] = Field(default_factory=list)
    effective_afe_basis: str = ""
    evidence_status: str = "recorded"
    approver_name: str = ""
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class ScopeActivateIn(BaseModel):
    """Optional body for enabling a scope: the policy it is tracked against."""

    casing_policy_id: str | None = Field(default=None, min_length=1, max_length=36)

    model_config = ConfigDict(extra="forbid")


class CasingPolicyAssignIn(BaseModel):
    """Bulk assignment of one policy to a set of wells, for one scope (D4)."""

    scope: Literal["drilling", "completion"]
    policy_id: str = Field(min_length=1, max_length=36)
    well_ids: list[str] = Field(min_length=1, max_length=500)

    model_config = ConfigDict(extra="forbid")


class CasingPolicyAssignOut(BaseModel):
    updated_count: int
    skipped_count: int
    skipped_reason: str = ""


class ConfigurationPhaseIn(BaseModel):
    phase_id: str = Field(min_length=1, max_length=36)
    days: Decimal3Days = Field(ge=Decimal("0"))
    remarks: str = Field(default="", max_length=1000)

    model_config = ConfigDict(extra="forbid")

    @field_validator("remarks", mode="before")
    @classmethod
    def trim_remarks(cls, value: Any) -> Any:
        return _trim_optional(value)


class ConfigurationSectionIn(BaseModel):
    hole_section_id: str = Field(min_length=1, max_length=36)
    from_depth: Decimal3 = Field(ge=Decimal("0"))
    to_depth: Decimal3 = Field(ge=Decimal("0"))
    remarks: str = Field(default="", max_length=1000)
    phases: list[ConfigurationPhaseIn] = Field(min_length=1, max_length=50)
    # Durable occurrence identity (Revision 2 §3): an unchanged row keeps its
    # wellbore instance through the save cycle; a blank value reserves the
    # next identity. Never inferred from depth, label, order or size.
    instance_id: str | None = Field(default=None, max_length=36)
    path_id: str | None = Field(default=None, max_length=36)
    # First-configuration only: which freshly created path (PH / MH) this row
    # belongs to, when PH and MH are planned together and no path IDs exist
    # yet. Later saves round-trip path_id instead.
    path_role: Literal["PH", "MH"] | None = None
    # Explicit new-hole / enlargement / shared decision (section 4.2).
    drilling_kind: Literal["new_hole", "enlargement", "shared"] = "new_hole"

    model_config = ConfigDict(extra="forbid")

    @field_validator("remarks", mode="before")
    @classmethod
    def trim_remarks(cls, value: Any) -> Any:
        return _trim_optional(value)


class WellConfigurationIn(BaseModel):
    scope: Literal["drilling", "completion"] = "drilling"
    depth_unit: Literal["m", "ft"] = "m"
    sections: list[ConfigurationSectionIn] = Field(min_length=1, max_length=50)
    # Conventional default (MH-01) when omitted — legacy clients keep their
    # exact behaviour. PH-only never creates an MH placeholder.
    path_selection: Literal["mh", "ph", "ph_mh"] | None = None

    model_config = ConfigDict(extra="forbid")


class ConfigurationPhaseOut(BaseModel):
    id: str
    phase_id: str
    phase_code: str
    phase_name: str
    days: Decimal
    remarks: str


class ConfigurationSectionOut(BaseModel):
    id: str
    hole_section_id: str
    section_code: str
    section_name: str
    from_depth: Decimal
    to_depth: Decimal
    from_depth_m: Decimal | None = None
    to_depth_m: Decimal | None = None
    remarks: str
    total_days: Decimal
    phases: list[ConfigurationPhaseOut]
    # Durable identity of this planned occurrence (multi-path wells).
    path_id: str | None = None
    instance_id: str | None = None
    wb_code: str | None = None
    path_code: str | None = None
    drilling_kind: Literal["new_hole", "enlargement", "shared"] = "new_hole"


class DrillingPathOut(BaseModel):
    """One drilling path of a physical well (PH / MH / ST)."""

    id: str
    well_id: str
    path_type: Literal["PH", "MH", "ST"]
    path_number: int
    path_code: str
    programme_order: int
    origin: Literal["original", "added_by_revision", "unplanned_field_decision", "unresolved_legacy"]
    parent_path_id: str | None = None
    decision_at: datetime | None = None
    decision_reason: str = ""
    status: str
    revision: int
    planned_td_m: str | None = None
    planned_td_input: str | None = None
    planned_td_unit: str = "m"
    actual_td_m: str | None = None
    plan_adjustment_id: str | None = None
    remarks: str = ""
    section_instance_count: int = 0


class WellConfigurationOut(BaseModel):
    scope: Literal["drilling", "completion"] = "drilling"
    well_id: str
    well_code: str
    well_name: str
    rig_code: str
    rig_name: str
    status: WellStatus
    config_status: PlanStatus
    depth_unit: Literal["m", "ft"]
    standard_depth_unit: Literal["m"] = "m"
    total_depth: Decimal | None = None
    total_depth_m: Decimal | None = None
    total_days: Decimal
    sections: list[ConfigurationSectionOut]
    transitions: list[WellTransitionOption] = Field(default_factory=list)
    lifecycle_revision: int = 1


class TangibleReview(BaseModel):
    planned: Decimal | None
    booked: Decimal
    currency: str


class FundingReview(TangibleReview):
    afe_id: str
    afe_code: str
    actual: Decimal
    budget: Decimal
    remaining: Decimal


class CurrencyReview(TangibleReview):
    actual: Decimal
    budget: Decimal
    remaining: Decimal | None
    acknowledgement_required: bool
    evidence: str
    allocations: list[FundingReview]


class WellCompletionPreview(BaseModel):
    currency: str
    booked: Decimal | None
    planned: Decimal | None
    currencies: list[CurrencyReview]
    remaining: Decimal | None
    acknowledgement_required: bool
    lifecycle_revision: int
    blockers: list[str]
    approver: str


class WellTransitionIn(BaseModel):
    reviewed_tangibles: TangibleReview | None = None
    reviewed_evidence: dict[str, str] | None = None
    scope: Literal["drilling", "completion"] = "drilling"
    # Forward: `configure` (plan), `start`, `final_review`, `complete` (well).
    # Rollback, always one step: `draft` (plan), `defer`, `reactivate`, `reopen`.
    # See app.services.well_lifecycle for the full table.
    action: Literal[
        "configure", "draft", "start", "defer", "final_review", "reactivate", "complete", "reopen"
    ]
    remarks: str = Field(min_length=3, max_length=500)
    # Optimistic concurrency: the revision the client loaded. Mismatch -> 409.
    expected_revision: int | None = Field(default=None, ge=1)
    # Required when the tangible plan/booked difference is not zero at Complete.
    acknowledge_tangible_difference: bool = False

    model_config = ConfigDict(extra="forbid")

    @field_validator("remarks", mode="before")
    @classmethod
    def trim_remarks(cls, value: Any) -> Any:
        return _trim_required(value)


class WellSubActivityCreate(BaseModel):
    well_id: str = Field(min_length=1, max_length=36)
    scope: Literal["drilling", "completion"] = "drilling"
    sub_activity_code: str = Field(min_length=1, max_length=50)
    sub_activity_name: str = Field(min_length=1, max_length=150)
    activity_id: str = Field(min_length=1, max_length=36)
    responsible_party: str = Field(default="Not Applicable", max_length=200)
    # Master Data vendor behind the responsible party. When it is set the vendor's
    # own name is stored as `responsible_party`, so the text column, its reports
    # and its search keep working while the row stays traceable to the vendor.
    vendor_id: str = Field(default="", max_length=36)
    description: str = Field(min_length=1, max_length=4000)

    model_config = ConfigDict(extra="forbid")

    @field_validator("sub_activity_code", mode="before")
    @classmethod
    def normalise_code(cls, value: Any) -> Any:
        return _normalise_code(value)

    @field_validator("vendor_id", mode="before")
    @classmethod
    def trim_vendor(cls, value: Any) -> Any:
        return _trim_optional(value) or ""

    @field_validator("responsible_party", mode="before")
    @classmethod
    def trim_responsible_party(cls, value: Any) -> Any:
        if value is None:
            return "Not Applicable"
        val = str(value).strip()
        return val if val else "Not Applicable"

    @field_validator(
        "well_id", "sub_activity_name", "activity_id", "description", mode="before"
    )
    @classmethod
    def trim_required(cls, value: Any) -> Any:
        return _trim_required(value)


class WellSubActivityUpdate(BaseModel):
    sub_activity_code: str | None = Field(default=None, min_length=1, max_length=50)
    sub_activity_name: str | None = Field(default=None, min_length=1, max_length=150)
    activity_id: str | None = Field(default=None, min_length=1, max_length=36)
    responsible_party: str | None = Field(default=None, max_length=200)
    # An empty string unlinks the vendor and keeps whatever name is typed, which
    # is how a manual (non-vendor) responsible party is recorded.
    vendor_id: str | None = Field(default=None, max_length=36)
    description: str | None = Field(default=None, min_length=1, max_length=4000)

    model_config = ConfigDict(extra="forbid")

    @field_validator("sub_activity_code", mode="before")
    @classmethod
    def normalise_code(cls, value: Any) -> Any:
        return _normalise_code(value)

    @field_validator("vendor_id", mode="before")
    @classmethod
    def trim_vendor(cls, value: Any) -> Any:
        if value is None:
            return None
        return str(value).strip()

    @field_validator("responsible_party", mode="before")
    @classmethod
    def trim_responsible_party(cls, value: Any) -> Any:
        if value is None:
            return None
        val = str(value).strip()
        return val if val else "Not Applicable"

    @field_validator(
        "sub_activity_name", "activity_id", "description", mode="before"
    )
    @classmethod
    def trim_required(cls, value: Any) -> Any:
        return _trim_required(value)


class WellSubActivityOut(BaseModel):
    id: str
    well_id: str
    scope: Literal["drilling", "completion"] = "drilling"
    sub_activity_code: str
    sub_activity_name: str
    activity_id: str
    responsible_party: str
    # Vendor link, when the responsible party came from Master Data. The code and
    # name are snapshotted on the row, so a renamed or removed vendor still reads.
    vendor_id: str = ""
    vendor_code: str = ""
    vendor_name: str = ""
    vendor_status: str = ""
    vendor_is_deleted: bool = False
    responsible_party_source: Literal["vendor", "manual", "import"] = "manual"
    description: str
    is_deleted: bool
    deleted_at: datetime | None = None
    created_at: datetime
    updated_at: datetime
    well_code: str
    well_name: str
    rig_id: str
    rig_code: str
    rig_name: str
    activity_code: str
    activity_name: str
    activity_display: str

    model_config = ConfigDict(from_attributes=True)


class RigWellImportRequest(BaseModel):
    rows: list[dict[str, Any]] = Field(min_length=1, max_length=5000)

    model_config = ConfigDict(extra="forbid")


class RigWellImportResponse(BaseModel):
    imported_count: int
    error_count: int
    errors: list[str]
    success: bool


class RigWellIDs(BaseModel):
    ids: list[str] = Field(min_length=1, max_length=5000)

    model_config = ConfigDict(extra="forbid")


class WellScopeSelectionItem(BaseModel):
    id: str = Field(min_length=1, max_length=36)
    scope: Literal["drilling", "completion"]

    model_config = ConfigDict(extra="forbid")


class WellBulkDeleteRequest(BaseModel):
    ids: list[str] = Field(default_factory=list, max_length=5000)
    items: list[WellScopeSelectionItem] = Field(default_factory=list, max_length=5000)

    model_config = ConfigDict(extra="forbid")

    @model_validator(mode="after")
    def require_selection(self) -> "WellBulkDeleteRequest":
        if not self.ids and not self.items:
            raise ValueError("Select at least one well or well scope to move to Deleted Entries")
        if self.ids and self.items:
            raise ValueError("Specify either ids or scoped items, not both")
        return self


class DeletedSelectionItem(BaseModel):
    entity_type: Literal["block", "rig", "well", "well_sub_activity"]
    id: str = Field(min_length=1, max_length=36)
    scope: Literal["drilling", "completion"] | None = None


class DeletedSelection(BaseModel):
    records: list[DeletedSelectionItem] = Field(min_length=1, max_length=5000)

    model_config = ConfigDict(extra="forbid")


class RigWellBulkActionResponse(BaseModel):
    affected_count: int


class RigWellExportAudit(BaseModel):
    module: Literal["blocks", "rigs", "wells", "well-sub-activities", "deleted"]
    format: Literal["csv", "xlsx", "pdf"]
    record_count: int = Field(ge=0, le=1_000_000)
    include_deleted: bool = False

    model_config = ConfigDict(extra="forbid")


class RigWellMasterDataOption(BaseModel):
    id: str
    code: str
    name: str
    #: Activities carry the type they stand for; other options leave it empty.
    activity_type: str = ""


class RigWellVendorOption(BaseModel):
    """A vendor the responsible-party picker may offer.

    Only active, non-deleted vendors are listed: a sub activity must be trackable
    to a vendor the workspace still trades with, and a row that outlived its
    vendor keeps its own snapshot instead of pointing at a dead record.
    """

    id: str
    code: str
    name: str
    vendor_type: str = ""
    category: str = ""
    display_name: str


class RigWellConfigurationOptions(BaseModel):
    hole_sections: list[RigWellMasterDataOption]
    phases: list[RigWellMasterDataOption]


class RigWellActivityCount(BaseModel):
    key: str
    label: str
    count: int


class RigWellBlockCount(BaseModel):
    block_id: str
    block_code: str
    block_name: str
    well_count: int = 0


class RigWellRecentActivity(BaseModel):
    id: str
    action: str
    entity_type: str
    entity_label: str
    summary: str
    created_at: datetime


class RigWellOverview(BaseModel):
    active_blocks: int = 0
    deleted_blocks: int = 0
    block_counts: list[RigWellBlockCount] = Field(default_factory=list)
    active_rigs: int
    deleted_rigs: int
    # Wells created and still under planning — the budget-plotting bucket.
    upcoming_wells: int = 0
    active_wells: int
    deleted_wells: int
    active_sub_activities: int
    deleted_sub_activities: int
    # Plan ladder of the wells that are still open (upcoming or active): a well is
    # counted once, as configured when any open scope is, otherwise as draft.
    configured_wells: int
    draft_wells: int
    # Well ladder. upcoming + active + final review + completed = every live well.
    final_review_wells: int = 0
    completed_wells: int
    activity_counts: list[RigWellActivityCount]
    recent_activity: list[RigWellRecentActivity]


class DeletedRigWellRecord(BaseModel):
    id: str
    entity_type: Literal["block", "rig", "well", "well_sub_activity"]
    scope: Literal["drilling", "completion"] | None = None
    code: str
    name: str
    parent_label: str = ""
    deleted_at: datetime
    created_at: datetime
