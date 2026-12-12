"""Typed candidates: the in-memory shape advice takes before it is stored."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Literal

AdviceKind = Literal["caution", "suggestion", "guidance", "autofill"]
Severity = Literal["info", "success", "warning", "error"]


@dataclass(frozen=True)
class Evidence:
    """One typed reference behind a claim.

    ``kind`` says where the value came from (a rule finding, a computed fact,
    a knowledge passage, a persisted record, or a derived figure). ``value``
    is the machine-readable identifier; ``label`` is the human-readable line
    the formatter may show. ``route`` is the page that proves it.
    """

    kind: str
    value: str
    label: str = ""
    route: str = ""


@dataclass(frozen=True)
class Candidate:
    """One advisory before persistence.

    ``summary`` and ``detail`` are authoritative and deterministic. Any model
    wording is kept separately and must pass the numeral check in
    :mod:`app.services.advisory.evidence` before it is shown.
    """

    kind: AdviceKind
    severity: Severity
    subject_type: str
    subject_id: str = ""
    subject_label: str = ""
    rule_code: str = ""
    fingerprint: str = ""
    summary: str = ""
    detail: str = ""
    evidence: tuple[Evidence, ...] = ()
    audience_permission: str = ""
    action_path: str = ""

    @property
    def dedupe_key(self) -> str:
        """Identity of the finding for suppression purposes.

        Subject + kind + fingerprint: a changed value produces a new
        fingerprint, so a dismissal never suppresses a different finding.
        """
        return f"{self.subject_type}:{self.subject_id}:{self.kind}:{self.fingerprint}"[:240]

    @property
    def numbers(self) -> tuple[Decimal, ...]:
        """Every figure the deterministic wording is allowed to contain."""
        return ()
