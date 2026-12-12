"""Turn deterministic findings into candidates.

The only source of advice in Phase 1 is an entry-check finding. Converting one
here — rather than in the formatter or the API — keeps the boundary explicit:
the candidate carries the finding's own title, message, basis and fingerprint,
so nothing about the claim is invented or paraphrased at this stage.
"""

from __future__ import annotations

from app.schemas.entry_check import DailyCostEntryCheck
from app.services.advisory.models import Candidate, Evidence


def candidate_from_check(
    check: DailyCostEntryCheck,
    *,
    subject_type: str = "daily_sheet",
    subject_id: str = "",
    subject_label: str = "",
    audience_permission: str = "daily-cost:read",
    action_path: str = "/daily-cost",
) -> Candidate:
    """One entry-check finding as one candidate.

    Warnings become cautions; notices become suggestions. The distinction is
    the same one the daily sheet already draws: a warning changes how a reader
    should judge the value, a notice merely explains it.
    """
    kind = "caution" if check.severity == "warning" else "suggestion"
    detail = check.message
    if check.basis:
        detail = f"{detail}\n\nCompared with: {check.basis}"
    evidence = [
        Evidence(
            "entry_check",
            f"{check.code}|{check.fingerprint}",
            check.title,
            action_path,
        )
    ]
    if check.suggested_display:
        evidence.append(Evidence(
            "derived",
            f"suggested:{check.suggested_display}",
            f"Suggested value: {check.suggested_display}",
            action_path,
        ))
    if check.usual_display:
        evidence.append(Evidence(
            "derived",
            f"usual:{check.usual_display}",
            f"Usual: {check.usual_display}",
            action_path,
        ))
    return Candidate(
        kind=kind,
        severity=check.severity,
        subject_type=subject_type,
        subject_id=subject_id,
        subject_label=subject_label,
        rule_code=check.code,
        fingerprint=check.fingerprint,
        summary=check.title,
        detail=detail,
        evidence=tuple(evidence),
        audience_permission=audience_permission,
        action_path=action_path,
    )
