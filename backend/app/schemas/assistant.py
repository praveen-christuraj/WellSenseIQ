"""Wire shapes for the in-application guide."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

from app.schemas.ai import AiConnectionStatus, AiErrorCode

MemoryCategory = Literal["workflow", "calculation", "data-entry", "navigation", "faq", "policy"]
Confidence = Literal["high", "medium", "low"]


class AssistantFact(BaseModel):
    """One checkable figure or finding, shown as a labelled row."""

    label: str
    value: str
    hint: str = ""
    route: str = ""
    permission: str = ""
    source_module: str = ""
    source_id: str = ""
    source_key: str = ""
    unit: str = ""
    currency: str = ""
    kind: str = "recorded"
    as_of: datetime | None = None


class AssistantSource(BaseModel):
    """Where the answer comes from, as a page or approved reference."""

    label: str
    route: str
    module: str = ""
    record_id: str = ""
    record_key: str = ""
    kind: str = "workspace"


class AssistantToolTrace(BaseModel):
    """Privacy-minimized timing/result metadata for a server-executed read tool."""

    tool: str
    module: str
    status: str = "ok"
    duration_ms: int = 0
    row_count: int = 0


class AssistantAskContext(BaseModel):
    """A UI hint resolved and re-authorized by the server; never a permission grant."""

    module: Literal["invoice", "operations_report", "well"]
    record_id: str = Field(min_length=1, max_length=80)


class AssistantTable(BaseModel):
    """Compact structured table of live workspace records returned by a lookup."""

    title: str
    columns: list[str]
    rows: list[list[str]]
    numeric: list[int] = Field(default_factory=list)
    footer: str = ""
    note: str = ""


class AssistantAnswer(BaseModel):
    """One answer: a sentence or two, the facts behind it, and where to go next."""

    answer: str
    verified_answer: str = ""  # deterministic lead when AI adds commentary on live facts
    intent: str
    confidence: Confidence
    category: MemoryCategory = "faq"
    memory_key: str = ""
    facts: list[AssistantFact] = Field(default_factory=list)
    tables: list[AssistantTable] = Field(default_factory=list)
    steps: list[str] = Field(default_factory=list)
    sources: list[AssistantSource] = Field(default_factory=list)
    filters: list[str] = Field(default_factory=list)
    as_of: datetime | None = None
    limits: list[str] = Field(default_factory=list)
    tool_traces: list[AssistantToolTrace] = Field(default_factory=list)
    follow_ups: list[str] = Field(default_factory=list)
    ai_used: bool = False
    ai_provider: str = ""
    ai_model: str = ""
    ai_duration_ms: int | None = None
    ai_error: str = ""
    ai_error_code: AiErrorCode = ""


class AssistantAskIn(BaseModel):
    """One question, optionally carrying a page hint, scoped record, and AI switch."""

    question: str = Field(min_length=1, max_length=500)
    route: str = Field(default="", max_length=200)
    use_ai: bool = False
    context: AssistantAskContext | None = None


class AssistantMemoryOut(BaseModel):
    id: str
    memory_key: str
    title: str
    category: MemoryCategory
    keywords: str
    body: str
    steps: list[str]
    route: str
    permission: str
    is_system: bool
    is_active: bool
    sort_order: int
    created_by_name: str
    updated_at: datetime


class AssistantMemoryIn(BaseModel):
    """A workspace memory entry: the assistant's constant, local knowledge."""

    title: str = Field(min_length=3, max_length=180)
    category: MemoryCategory = "faq"
    memory_key: str = Field(default="", max_length=80)
    keywords: str = Field(default="", max_length=400)
    body: str = Field(min_length=10, max_length=4000)
    steps: list[str] = Field(default_factory=list)
    route: str = Field(default="", max_length=200)
    permission: str = Field(default="", max_length=80)
    is_active: bool = True
    sort_order: int = 200


class AssistantMemoryUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=3, max_length=180)
    category: MemoryCategory | None = None
    keywords: str | None = Field(default=None, max_length=400)
    body: str | None = Field(default=None, min_length=10, max_length=4000)
    steps: list[str] | None = None
    route: str | None = Field(default=None, max_length=200)
    permission: str | None = Field(default=None, max_length=80)
    is_active: bool | None = None
    sort_order: int | None = None


class AssistantConversationOut(BaseModel):
    question: str
    intent: str
    memory_key: str
    route: str
    created_at: datetime


class AssistantOverview(BaseModel):
    enabled: bool
    can_manage: bool
    memory_entries: int
    workspace_entries: int
    outstanding_checks: int
    checks: list[AssistantFact] = Field(default_factory=list)
    quick_prompts: list[str] = Field(default_factory=list)
    recent_questions: list[str] = Field(default_factory=list)
    ai: AiConnectionStatus = Field(default_factory=AiConnectionStatus)
