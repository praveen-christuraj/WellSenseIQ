"""Wire shapes for durable advice and page guidance."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

AdviceKind = Literal["caution", "suggestion", "guidance", "autofill"]
AdviceSeverity = Literal["info", "success", "warning", "error"]
ExplanationSource = Literal["deterministic", "model"]


class AdviceEvidenceOut(BaseModel):
    """One typed reference behind an advisory."""

    kind: str
    value: str
    label: str = ""
    route: str = ""


class AdviceOut(BaseModel):
    """One advisory as the guide shows it.

    ``detail`` is always the verified wording. ``model_text`` is present only
    when a grounded paraphrase was produced; the UI labels it as AI
    interpretation rather than presenting it as the record.
    """

    id: str
    subject_type: str
    subject_id: str
    subject_label: str
    advice_type: AdviceKind
    severity: AdviceSeverity
    rule_code: str
    fingerprint: str
    summary: str
    detail: str
    model_text: str = ""
    has_model_text: bool = False
    evidence: list[AdviceEvidenceOut] = Field(default_factory=list)
    action_path: str = ""
    audience_permission: str = ""
    model_name: str = ""
    prompt_version: str = ""
    created_at: datetime
    dismissed_at: datetime | None = None
    dismissed: bool = False


class AdvicePage(BaseModel):
    items: list[AdviceOut]
    total: int
    page: int = 1
    page_size: int = 20


class AdviceRefreshIn(BaseModel):
    """Optional targeting for a refresh pass.

    With no ``entry_ids`` the service samples the most recently used sheets,
    bounded by configuration; passing ids narrows the pass to sheets the caller
    is actually looking at.
    """

    entry_ids: list[str] = Field(default_factory=list, max_length=50)
    notify: bool = True


class AdviceRefreshOut(BaseModel):
    recorded: int
    notifications: int
    skipped: int
    advice: list[AdviceOut] = Field(default_factory=list)


class AdviceExplainOut(BaseModel):
    advice_id: str
    text: str
    source: ExplanationSource
    model: str = ""
    duration_ms: int | None = None
    grounded: bool = True
    note: str = ""


class PageGuidanceAction(BaseModel):
    label: str
    route: str
    permission: str = ""

    model_config = ConfigDict(from_attributes=True)


class PageGuidanceOut(BaseModel):
    page: str
    known: bool
    title: str
    summary: str
    capabilities: list[str] = Field(default_factory=list)
    actions: list[PageGuidanceAction] = Field(default_factory=list)
