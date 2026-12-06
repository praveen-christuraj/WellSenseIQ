"""Casing (Drilling) and completion (Completion) policy rules.

Shared by Master Data, the Rig & Well lifecycle and the policy report, so the
same well reads the same everywhere. A well scope takes one policy of its own
scope; it is required before that scope can become Active (D3).
"""

from __future__ import annotations

from typing import Any

from fastapi import HTTPException
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.models import CasingCompletionPolicy, Well

SCOPE_NAME = {"drilling": "Drilling", "completion": "Completion"}
POLICY_FIELD = {"drilling": "drilling_casing_policy_id", "completion": "completion_casing_policy_id"}
POLICY_WORD = {"drilling": "casing policy", "completion": "completion policy"}


def is_set(well: Well, scope: str) -> bool:
    return getattr(well, POLICY_FIELD[scope]) is not None


def missing_message(well_code: str, scope: str) -> str:
    """The 409/422 text when a scope needs its policy first; it names the field and the place to set it."""
    return (
        f"Set the {POLICY_WORD[scope]} of {well_code} first: open Rig & Well Management, Edit well, "
        f"and choose the {SCOPE_NAME[scope]} policy. It is required before the {SCOPE_NAME[scope].lower()} "
        "scope can become Active."
    )


def ref(policy: CasingCompletionPolicy | None) -> dict[str, Any] | None:
    if policy is None:
        return None
    return {"id": policy.id, "code": policy.policy_code, "name": policy.policy_name}


def validate_for_scope(db: Session, organization_id: str, policy_id: str, scope: str) -> CasingCompletionPolicy:
    """The policy must exist in this workspace, be live and belong to the scope it is assigned to."""
    policy = db.scalar(select(CasingCompletionPolicy).where(
        CasingCompletionPolicy.id == policy_id, CasingCompletionPolicy.organization_id == organization_id,
    ))
    if policy is None:
        raise HTTPException(status_code=422, detail=f"Select a {POLICY_WORD[scope]} from Master Data, Casing & Completion Policies")  # nosec B608  # Validation text, not SQL.
    if policy.is_deleted:
        raise HTTPException(status_code=422, detail=f"{policy.policy_code} is in Deleted Entries; choose an active {POLICY_WORD[scope]}")
    if policy.policy_scope != SCOPE_NAME[scope]:
        raise HTTPException(
            status_code=422,
            detail=f"{policy.policy_code} is a {policy.policy_scope} policy; the {SCOPE_NAME[scope].lower()} scope needs a {SCOPE_NAME[scope]} policy",
        )
    return policy


def live_well_count(db: Session, policy: CasingCompletionPolicy) -> int:
    """Live (not deleted) wells that reference this policy in either scope."""
    return int(db.scalar(select(func.count(Well.id)).where(
        Well.is_deleted.is_(False),
        or_(Well.drilling_casing_policy_id == policy.id, Well.completion_casing_policy_id == policy.id),
    )) or 0)
