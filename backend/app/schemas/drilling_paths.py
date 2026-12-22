"""Typed request/response schemas for drilling paths and engineering meterage."""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


def _trim(value: object) -> str:
    return str(value or "").strip()


class PathCreateIn(BaseModel):
    """Create a PH or MH path. A sidetrack is impossible through this route."""

    path_type: Literal["PH", "MH"]
    origin: Literal["original", "added_by_revision"] = "original"
    plan_adjustment_id: str | None = Field(default=None, max_length=36)
    planned_td: Decimal | None = Field(default=None, ge=0)
    planned_td_unit: Literal["m", "ft"] = "m"
    remarks: str = Field(default="", max_length=1000)
    programme_order: int | None = Field(default=None, ge=1, le=9999)

    model_config = ConfigDict(extra="forbid")

    @field_validator("remarks", mode="before")
    @classmethod
    def trim_remarks(cls, value: object) -> str:
        return _trim(value)


class SidetrackCreateIn(BaseModel):
    """An actual field decision that opens a sidetrack on a drilled parent."""

    decision_at: datetime
    reason: str = Field(min_length=3, max_length=1000)
    evidence: str = Field(min_length=1, max_length=1000)
    kickoff_md: Decimal = Field(ge=0)
    kickoff_unit: Literal["m", "ft"] = "m"
    kickoff_tvd: Decimal | None = Field(default=None, ge=0)
    depth_reference: str = Field(default="MD", max_length=20)
    incident_depth: Decimal | None = Field(default=None, ge=0)
    incident_description: str = Field(default="", max_length=1000)
    survey_tie_in_ref: str = Field(default="", max_length=200)
    parent_section_instance_id: str | None = Field(default=None, max_length=36)
    proposed_td: Decimal | None = Field(default=None, ge=0)
    proposed_td_unit: Literal["m", "ft"] = "m"
    programme_order: int | None = Field(default=None, ge=1, le=9999)
    remarks: str = Field(default="", max_length=1000)

    model_config = ConfigDict(extra="forbid")

    @field_validator("reason", "evidence", mode="before")
    @classmethod
    def trim_required(cls, value: object) -> str:
        return _trim(value)

    @field_validator("remarks", "incident_description", "survey_tie_in_ref", mode="before")
    @classmethod
    def trim_optional(cls, value: object) -> str:
        return _trim(value)


class PathTransitionIn(BaseModel):
    status: Literal["active", "suspended", "completed", "abandoned", "cancelled"]
    reason: str = Field(default="", max_length=1000)
    effective_at: datetime | None = None
    expected_revision: int | None = Field(default=None, ge=1)

    model_config = ConfigDict(extra="forbid")

    @field_validator("reason", mode="before")
    @classmethod
    def trim_reason(cls, value: object) -> str:
        return _trim(value)


class IntervalCreateIn(BaseModel):
    """One physical advance on a path (recorded, pending verification)."""

    path_id: str = Field(min_length=1, max_length=36)
    section_instance_id: str | None = Field(default=None, max_length=36)
    from_md: Decimal = Field(ge=0)
    to_md: Decimal = Field(ge=0)
    input_unit: Literal["m", "ft"] = "m"
    # Mixed-unit entry: each endpoint may declare its own unit. Omitted means
    # "same as input_unit" (F06).
    from_unit: Literal["m", "ft"] | None = None
    to_unit: Literal["m", "ft"] | None = None
    datum: str = Field(default="DR", max_length=50)
    work_kind: Literal["new_hole", "reaming", "enlargement", "trip", "repeat_pass", "other"] = "new_hole"
    effective_from: datetime | None = None
    effective_to: datetime | None = None
    wat_report_date: date | None = None
    evidence: str = Field(default="", max_length=1000)
    source: str = Field(default="manual", max_length=50)

    model_config = ConfigDict(extra="forbid")

    @field_validator("evidence", mode="before")
    @classmethod
    def trim_evidence(cls, value: object) -> str:
        return _trim(value)


class IntervalVerifyIn(BaseModel):
    state: Literal["verified", "rejected"]
    reason: str = Field(min_length=3, max_length=1000)

    model_config = ConfigDict(extra="forbid")

    @field_validator("reason", mode="before")
    @classmethod
    def trim_reason(cls, value: object) -> str:
        return _trim(value)


class IntervalCorrectIn(BaseModel):
    """A proposed correction: an untouched bound keeps its raw value and unit."""

    from_md: Decimal | None = Field(default=None, ge=0)
    to_md: Decimal | None = Field(default=None, ge=0)
    input_unit: Literal["m", "ft"] | None = None
    from_unit: Literal["m", "ft"] | None = None
    to_unit: Literal["m", "ft"] | None = None
    evidence: str = Field(default="", max_length=1000)
    reason: str = Field(min_length=3, max_length=1000)

    model_config = ConfigDict(extra="forbid")

    @field_validator("reason", "evidence", mode="before")
    @classmethod
    def trim_text(cls, value: object) -> str:
        return _trim(value)


class IntervalWithdrawIn(BaseModel):
    reason: str = Field(min_length=3, max_length=1000)

    model_config = ConfigDict(extra="forbid")

    @field_validator("reason", mode="before")
    @classmethod
    def trim_reason(cls, value: object) -> str:
        return _trim(value)


class RolloutSettingIn(BaseModel):
    enhanced_writes: bool
    enhanced_reporting: bool | None = None
    expected_updated_at: datetime | None = None

    model_config = ConfigDict(extra="forbid")


class RolloutSettingOut(BaseModel):
    organization_id: str
    enhanced_writes: bool
    enhanced_reporting: bool
    can_manage_rollout: bool = False
    updated_by: str = ""
    updated_at: datetime | None = None
