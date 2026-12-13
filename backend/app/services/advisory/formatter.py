"""Wording: deterministic by default, model-optional, always grounded.

Two entry points:

* :func:`deterministic_text` — the verified wording, always available.
* :func:`explain` — optionally asks the local model to restate it, then checks
  the result against the figures the verified wording is allowed to quote.

The grounding check is the reason this module exists. A paraphrase that says
"about four times the usual" when the evidence says three times is worse than
no paraphrase at all, so a model answer containing any number not already
present in the source is discarded in favour of the deterministic wording. The
caller is told which path was taken rather than being shown a silent
substitution.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from app.services.advisory.evidence import (
    allowed_numerals,
    introduced_comparisons,
    introduced_numerals,
)
from app.services.advisory.models import Candidate
from app.services.advisory.prompt import EXPLAIN_SYSTEM_PROMPT, PROMPT_VERSION, explain_prompt


@dataclass(frozen=True)
class Explanation:
    """One rendering of an advisory, and how it was produced."""

    text: str
    source: Literal["deterministic", "model"]
    model: str = ""
    duration_ms: int | None = None
    grounded: bool = True
    note: str = ""


def deterministic_text(candidate: Candidate) -> tuple[str, str]:
    """Return ``(summary, detail)`` unchanged.

    Kept as a function rather than a direct attribute read so the contract is
    explicit: the deterministic path is the reference implementation, and the
    model path is judged against it.
    """
    return candidate.summary, candidate.detail


def _evidence_block(candidate: Candidate) -> str:
    lines = []
    for index, item in enumerate(candidate.evidence, start=1):
        label = item.label or item.value
        lines.append(f"{index}. [{item.kind}] {label}")
        if item.value and item.value != label:
            lines.append(f"   reference: {item.value}")
        if item.route:
            lines.append(f"   page: {item.route}")
    return "\n".join(lines) if lines else "(none)"


def explain(candidate: Candidate, *, settings=None) -> Explanation:
    """Return the best available wording for one candidate.

    Order of preference: a grounded model paraphrase, then the deterministic
    wording. The deterministic wording is never replaced by a paraphrase that
    adds a figure; in that case the deterministic text is returned with
    ``grounded=False`` and a note explaining why.
    """
    from app.core.config import get_settings
    from app.services import ollama
    from app.services.ai.providers import provider_enabled, provider_max_tokens

    cfg = settings or get_settings()
    summary, detail = deterministic_text(candidate)

    if not provider_enabled(cfg):
        return Explanation(text=detail, source="deterministic", grounded=True)

    allowed = allowed_numerals(
        summary,
        detail,
        *(item.value for item in candidate.evidence),
        *(item.label for item in candidate.evidence),
    )
    prompt = explain_prompt(
        f"Subject: {candidate.subject_type}" + (f" · {candidate.subject_label}" if candidate.subject_label else ""),
        summary,
        detail,
        _evidence_block(candidate),
    )
    try:
        reply = ollama.chat(
            system_prompt=EXPLAIN_SYSTEM_PROMPT,
            user_prompt=prompt,
            max_tokens=min(provider_max_tokens(cfg), 260),
            temperature=0.0,
            settings=cfg,
            think=False,
        )
    except ollama.OllamaCommunicationError:
        # A failed generation is not a failed advisory: the verified wording is
        # still correct and still useful, so no exception escapes.
        return Explanation(
            text=detail,
            source="deterministic",
            model="",
            grounded=False,
            note="The configured AI provider did not answer; the verified wording is shown.",
        )

    stray = introduced_numerals(reply.content, allowed)
    drifted = introduced_comparisons(reply.content, allowed)
    if stray or drifted:
        return Explanation(
            text=detail,
            source="deterministic",
            model=reply.model,
            duration_ms=reply.duration_ms,
            grounded=False,
            note=(
                "The configured AI provider restated the finding with a figure that is not "
                "in the evidence, so the verified wording is shown instead."
            ),
        )
    return Explanation(
        text=reply.content.strip(),
        source="model",
        model=reply.model,
        duration_ms=reply.duration_ms,
        grounded=True,
    )
