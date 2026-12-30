"""The single state machine behind a well scope's status and its plan status.

Every configuration scope of a well (Drilling, Completion) carries two linear
ladders:

    Well status   upcoming -> active -> final_review -> completed
    Plan status   draft -> configured -> completed

They are coupled at exactly one point: a scope that left operations (final
review or completed) carries a *completed* plan, and a scope that is upcoming or
active never does. The table below is therefore the whole lifecycle::

    stage  well status    plan status   what it means
    1      upcoming       draft         on the programme, plan being written
    2      upcoming       configured    plan signed off, budgetable (AFE)
    3      active         configured    operations running, daily costs booked
           active         draft         plan reopened for a correction
    4      final_review   completed     operations ended, costs closed for review
    5      completed      completed     signed off

Each step forward has exactly one step back, and a step back always lands on the
previous status — never two steps, never a different branch:

    forward                         rollback
    configure     draft->configured draft        configured->draft
    start         upcoming->active  defer        active->upcoming
    final_review  active->final rev reactivate   final review->active
    complete      final rev->compl. reopen       completed->final review

Forward moves need ``rig-well:update``. Rollbacks need ``rig-well:rollback``, so
the authority to undo a sign-off can be granted separately from day-to-day
editing. Both always need a reason, and both are written to the audit trail with
the status before and after.

Nothing outside this module decides whether a move is legal. The API asks
``available_transitions`` what to offer and ``apply_transition`` to perform it,
and the modules that start a scope as a side effect (the first daily cost sheet,
a recorded spud) call ``auto_start``.
"""

from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any, Callable
from uuid import uuid4

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.services import casing_policies
from app.models import Afe, CostReconciliation, DailyCostEntry, Well
from app.models.daily_cost import DailyCostBaseline
from app.models.rig_well import WellCloseout, WellLifecycleTransition
from app.models.rig_well import (
    WELL_CLOSED_STATUSES,
    WELL_OPEN_STATUSES,
    WELL_PLAN_STATUSES,
    WELL_TRACKING_STATUSES,
)

UPDATE_PERMISSION = "rig-well:update"
ROLLBACK_PERMISSION = "rig-well:rollback"

# Dedicated transition capabilities (Package B). A well-status move needs its
# dedicated capability *in addition to* the existing update/rollback authority,
# so a daily-cost editor alone can never start, sign off or reopen a scope.
START_PERMISSION = "rig-well:start"
FINAL_REVIEW_PERMISSION = "rig-well:final-review"
COMPLETE_PERMISSION = "rig-well:complete"
REACTIVATE_PERMISSION = "rig-well:reactivate"
REOPEN_PERMISSION = "rig-well:reopen"

ACTION_PERMISSIONS: dict[str, str] = {
    "start": START_PERMISSION,
    "final_review": FINAL_REVIEW_PERMISSION,
    "complete": COMPLETE_PERMISSION,
    "reactivate": REACTIVATE_PERMISSION,
    "reopen": REOPEN_PERMISSION,
}

STATUS_LABELS: dict[str, str] = {
    "upcoming": "Upcoming",
    "active": "Active",
    "final_review": "Final review",
    "completed": "Completed",
}
PLAN_LABELS: dict[str, str] = {
    "draft": "Draft",
    "configured": "Configured",
    "completed": "Completed",
}


def status_label(status: str) -> str:
    return STATUS_LABELS.get(status, status.replace("_", " ").title())


def plan_label(status: str) -> str:
    return PLAN_LABELS.get(status, status.replace("_", " ").title())


@dataclass(frozen=True)
class Transition:
    """One legal move of one ladder."""

    action: str
    #: What the button says. ``{scope}`` is replaced with Drilling / Completion.
    label: str
    #: What the confirmation dialog explains before the move is made.
    description: str
    ladder: str  # "well" | "plan"
    direction: str  # "forward" | "rollback"
    from_statuses: tuple[str, ...]
    from_plans: tuple[str, ...]
    to_status: str | None = None
    to_plan: str | None = None
    #: The saved section / phase plan must exist before this move.
    needs_sections: bool = False

    @property
    def permission(self) -> str:
        return ROLLBACK_PERMISSION if self.direction == "rollback" else UPDATE_PERMISSION


TRANSITIONS: tuple[Transition, ...] = (
    Transition(
        action="configure",
        label="Mark {scope} plan configured",
        description=(
            "The saved plan becomes the signed-off baseline that AFEs, SOW adjustments and daily "
            "costs are built on. It is read-only until it is reopened as Draft."
        ),
        ladder="plan", direction="forward",
        from_statuses=WELL_OPEN_STATUSES, from_plans=("draft",),
        to_plan="configured", needs_sections=True,
    ),
    Transition(
        action="draft",
        label="Reopen {scope} plan as Draft",
        description=(
            "Rolls the plan back from Configured to Draft so it can be edited. New AFEs, SOW "
            "adjustments and daily cost sheets wait until the plan is configured again."
        ),
        ladder="plan", direction="rollback",
        from_statuses=WELL_OPEN_STATUSES, from_plans=("configured",),
        to_plan="draft",
    ),
    Transition(
        action="start",
        label="Start {scope} scope (mark Active)",
        description=(
            "Operations have begun, so the scope leaves Upcoming and becomes Active. Budget and "
            "MIS reports start counting it against the programme."
        ),
        ladder="well", direction="forward",
        from_statuses=("upcoming",), from_plans=("configured",),
        to_status="active", needs_sections=True,
    ),
    Transition(
        action="defer",
        label="Move {scope} back to Upcoming",
        description=(
            "Rolls the scope back from Active to Upcoming — for a start that was recorded too "
            "early. Refused while the scope has daily cost sheets or a spud date & time, because "
            "those prove it ran."
        ),
        ladder="well", direction="rollback",
        from_statuses=("active",), from_plans=("draft", "configured"),
        to_status="upcoming",
    ),
    Transition(
        action="final_review",
        label="Send {scope} to Final review",
        description=(
            "Operations have ended. The scope moves to Final review and its plan is closed as "
            "Completed: no new daily cost sheets, AFEs or plan adjustments are accepted while the "
            "costs are reviewed."
        ),
        ladder="well", direction="forward",
        from_statuses=("active",), from_plans=("configured",),
        to_status="final_review", to_plan="completed", needs_sections=True,
    ),
    Transition(
        action="reactivate",
        label="Return {scope} to Active",
        description=(
            "Rolls the scope back from Final review to Active and reopens its plan as Configured, "
            "so daily costs and adjustments can be recorded again."
        ),
        ladder="well", direction="rollback",
        from_statuses=("final_review",), from_plans=WELL_PLAN_STATUSES,
        to_status="active", to_plan="configured",
    ),
    Transition(
        action="complete",
        label="Mark {scope} Completed",
        description=(
            "The final review is finished and the scope is signed off as Completed. Its plan and "
            "costs stay read-only; a completed scope can be rolled back to Final review."
        ),
        ladder="well", direction="forward",
        from_statuses=("final_review",), from_plans=WELL_PLAN_STATUSES,
        to_status="completed", to_plan="completed",
    ),
    Transition(
        action="reopen",
        label="Return {scope} to Final review",
        description=(
            "Rolls the scope back from Completed to Final review. The plan stays closed; return "
            "the scope to Active from there if operations or costs must be reopened."
        ),
        ladder="well", direction="rollback",
        from_statuses=("completed",), from_plans=WELL_PLAN_STATUSES,
        to_status="final_review", to_plan="completed",
    ),
)
TRANSITIONS_BY_ACTION: dict[str, Transition] = {item.action: item for item in TRANSITIONS}
ACTIONS: tuple[str, ...] = tuple(TRANSITIONS_BY_ACTION)


def _scope_name(scope: str) -> str:
    return "Completion" if scope == "completion" else "Drilling"


def _spud_at(well: Well, scope: str) -> Any:
    # The milestone columns are named per scope (``drilling_spud_at`` /
    # ``completion_spud_at``), unlike the status columns ``scope_value`` reads.
    return getattr(well, f"{scope}_spud_at", None)


def consistent_plan(status: str, plan: str) -> str:
    """The plan status a scope must carry at ``status``.

    Used wherever a row is written without walking the ladder (imports, repairs
    and the migration), so the coupling rule holds for every row in the table.
    """
    if status in WELL_CLOSED_STATUSES:
        return "completed"
    return "configured" if plan == "completed" else plan


def _state_reason(transition: Transition, well: Well, scope: str) -> str:
    """Why this move is not possible from the scope's current state ('' when it is)."""
    name = _scope_name(scope).lower()
    status = well.scope_value(scope, "status")
    plan = well.scope_value(scope, "config_status")
    if status not in transition.from_statuses:
        expected = " or ".join(status_label(item) for item in transition.from_statuses)
        return (
            f"The {name} scope of {well.well_code} is {status_label(status)}; "
            f"this move is only possible while it is {expected}."
        )
    # The saved plan is the more basic requirement, so it is named first: a scope
    # with nothing saved is told to save a plan, not to sign off an empty one.
    if transition.needs_sections and not well.sections_for_scope(scope):
        return f"Save the {name} section and phase plan of {well.well_code} first."
    if plan not in transition.from_plans:
        if transition.ladder == "plan":
            return (
                f"The {name} plan of {well.well_code} is already {plan_label(plan)}."
                if plan == transition.to_plan
                else f"The {name} plan of {well.well_code} is {plan_label(plan)}; "
                     f"this move needs a {' or '.join(plan_label(item) for item in transition.from_plans)} plan."
            )
        return f"Mark the {name} plan of {well.well_code} as Configured first."
    # Every scope needs its own casing / completion policy before it runs (D3).
    if transition.to_status == "active":
        return policy_blocker(well, scope)
    return ""


def _live_sheets(db: Session, well: Well, scope: str, *, status: str | None = None) -> int:
    """Daily cost sheets of this scope that are not in Deleted Entries."""
    statement = (
        select(func.count(DailyCostEntry.id))
        .join(Afe, DailyCostEntry.afe_id == Afe.id)
        .where(
            DailyCostEntry.organization_id == well.organization_id,
            DailyCostEntry.well_id == well.id,
            DailyCostEntry.is_deleted.is_(False),
            Afe.organization_id == well.organization_id,
            Afe.configuration_scope == scope,
        )
    )
    if status:
        statement = statement.where(DailyCostEntry.status == status)
    return int(db.scalar(statement) or 0)


def _live_reconciliations(db: Session, well: Well, scope: str, *, status: str | None = None) -> int:
    """Services & Consumables cost reconciliations of this scope not in Deleted Entries."""
    statement = select(func.count(CostReconciliation.id)).where(
        CostReconciliation.organization_id == well.organization_id,
        CostReconciliation.well_id == well.id,
        CostReconciliation.scope == scope,
        CostReconciliation.is_deleted.is_(False),
    )
    if status:
        statement = statement.where(CostReconciliation.status == status)
    return int(db.scalar(statement) or 0)


def _defer_blockers(db: Session, well: Well, scope: str) -> list[str]:
    """Evidence that the scope really ran, which makes 'never started' untrue.

    An AFE is not such evidence: a configured upcoming scope is budgeted before
    it starts, so its AFEs simply stay with it.
    """
    blockers: list[str] = []
    sheets = _live_sheets(db, well, scope)
    if sheets:
        blockers.append(f"{sheets} daily cost sheet{'s' if sheets != 1 else ''}")
    reconciliations = _live_reconciliations(db, well, scope)
    if reconciliations:
        blockers.append(f"{reconciliations} cost reconciliation{'s' if reconciliations != 1 else ''}")
    if _spud_at(well, scope) is not None:
        blockers.append("a recorded spud date & time")
    return blockers


def required_permissions(action: str, direction: str, can: Callable[[str], bool]) -> bool:
    """True when the caller holds both the base authority and the dedicated one."""
    base = ROLLBACK_PERMISSION if direction == "rollback" else UPDATE_PERMISSION
    if not can(base):
        return False
    dedicated = ACTION_PERMISSIONS.get(action)
    return can(dedicated) if dedicated else True


def missing_permission(action: str, direction: str, can: Callable[[str], bool]) -> str:
    """The first required capability the caller lacks (for the refusal text)."""
    base = ROLLBACK_PERMISSION if direction == "rollback" else UPDATE_PERMISSION
    if not can(base):
        return base
    return ACTION_PERMISSIONS.get(action, base)


def available_transitions(
    well: Well, scope: str, can: Callable[[str], bool] | None = None
) -> list[dict[str, Any]]:
    """Every move that starts at the scope's current status, with why it may be disabled.

    Only state is read here (no queries), so a register of many wells stays one
    query. A move that also has a data precondition (``defer``) is offered and
    then explained by ``apply_transition`` if the data refuses it.
    """
    if well.scope_is_deleted(scope):
        return []
    status = well.scope_value(scope, "status")
    plan = well.scope_value(scope, "config_status")
    name = _scope_name(scope)
    offered: list[dict[str, Any]] = []
    for transition in TRANSITIONS:
        if status not in transition.from_statuses:
            continue
        # A plan move is offered only from the plan status it leaves; a well move
        # is offered whenever the well status matches, with the reason attached.
        if transition.ladder == "plan" and plan not in transition.from_plans:
            continue
        reason = _state_reason(transition, well, scope)
        permitted = True if can is None else required_permissions(transition.action, transition.direction, can)
        if not reason and not permitted:
            missing = missing_permission(transition.action, transition.direction, can) if can is not None else transition.permission
            reason = f"This move needs the {missing} permission."
        offered.append({
            "action": transition.action,
            "label": transition.label.format(scope=name),
            "description": transition.description,
            "ladder": transition.ladder,
            "direction": transition.direction,
            "to_status": transition.to_status or status,
            "to_plan": transition.to_plan or plan,
            "permission": ACTION_PERMISSIONS.get(transition.action, transition.permission),
            "base_permission": transition.permission,
            "permitted": permitted,
            "allowed": not reason and permitted,
            "reason": reason,
        })
    return offered


@dataclass(frozen=True)
class AppliedTransition:
    transition: Transition
    status_before: str
    status_after: str
    plan_before: str
    plan_after: str
    history_id: str = ""
    closeout_revision: int | None = None
    lifecycle_revision: int = 0

    def summary(self, well: Well, scope: str, remarks: str) -> str:
        """The audit sentence: what moved, from where to where, and why."""
        name = _scope_name(scope)
        verb = "Rolled back" if self.transition.direction == "rollback" else "Moved"
        parts: list[str] = []
        if self.status_before != self.status_after:
            parts.append(
                f"well status {status_label(self.status_before)} → {status_label(self.status_after)}"
            )
        if self.plan_before != self.plan_after:
            parts.append(f"plan status {plan_label(self.plan_before)} → {plan_label(self.plan_after)}")
        change = "; ".join(parts) or "no status change"
        reason = f" Reason: {remarks.strip()}" if remarks.strip() else ""
        return f"{verb} well {well.well_code} {name} scope: {change}.{reason}"


def complete_blockers(db: Session, well: Well, scope: str) -> list[dict[str, Any]]:
    """Unfinished cost work that blocks Completed, with counts (Package B §3.2.6)."""
    blockers: list[dict[str, Any]] = []
    drafts = _live_sheets(db, well, scope, status="draft")
    if drafts:
        blockers.append({
            "code": "draft_sheets", "count": drafts,
            "message": f"{drafts} daily cost sheet{'s' if drafts != 1 else ''} still in Draft "
                       "(submit or delete them)",
        })
    draft_recons = _live_reconciliations(db, well, scope, status="draft")
    if draft_recons:
        blockers.append({
            "code": "draft_reconciliations", "count": draft_recons,
            "message": f"{draft_recons} cost reconciliation{'s' if draft_recons != 1 else ''} still in Draft "
                       "(finalize or delete them)",
        })
    return blockers


def _scope_entries(db: Session, well: Well, scope: str):
    return db.scalars(
        select(DailyCostEntry)
        .join(Afe, DailyCostEntry.afe_id == Afe.id)
        .where(
            DailyCostEntry.organization_id == well.organization_id,
            DailyCostEntry.well_id == well.id,
            DailyCostEntry.is_deleted.is_(False),
            Afe.organization_id == well.organization_id,
            Afe.configuration_scope == scope,
        )
    ).unique().all()


def tangible_closeout(db: Session, well: Well, scope: str) -> dict[str, Any]:
    """Planned vs booked tangibles of one scope for the sign-off check.

    Planned is the locked baseline tangible total of the scope's AFEs; booked
    is the submitted sheets' tangible total. A difference (including zero
    booked against a positive plan) needs explicit acknowledgement — balances
    are never auto-booked and actuals need not equal budget.
    """
    baseline_ids = {
        row.baseline_id
        for row in _scope_entries(db, well, scope)
    }
    planned: Decimal | None = None
    if baseline_ids:
        planned = Decimal(
            str(db.scalar(
                select(func.coalesce(func.sum(DailyCostBaseline.tangibles_total), 0))
                .where(DailyCostBaseline.id.in_(baseline_ids))
            ) or 0)
        )
    booked = Decimal("0")
    for row in _scope_entries(db, well, scope):
        if row.status == "submitted":
            booked += Decimal(row.tangibles_total or 0)
    remaining = (planned - booked) if planned is not None else None
    required = bool(planned is not None and remaining != 0)
    return {
        "planned": planned, "booked": booked, "remaining": remaining,
        "acknowledgement_required": required,
    }


def _next_closeout_revision(db: Session, well: Well, scope: str) -> int:
    current = db.scalar(
        select(func.max(WellCloseout.revision)).where(
            WellCloseout.organization_id == well.organization_id,
            WellCloseout.well_id == well.id,
            WellCloseout.scope == scope,
        )
    )
    return int(current or 0) + 1


def _write_closeout(
    db: Session, well: Well, scope: str, *, revision: int, history_id: str,
    tangible: dict[str, Any], acknowledged: bool,
    actor_user_id: str | None, actor_name: str,
) -> None:
    """Snapshot submitted totals per currency as an immutable closeout revision."""
    entries = [row for row in _scope_entries(db, well, scope) if row.status == "submitted"]
    by_currency: dict[str, list] = {}
    for row in entries:
        by_currency.setdefault(row.standard_currency or "", []).append(row)
    if not by_currency:
        by_currency[""] = []
    baseline_ids = {row.baseline_id for row in entries}
    afe_total: Decimal | None = None
    if baseline_ids:
        afe_total = Decimal(str(db.scalar(
            select(func.coalesce(func.sum(DailyCostBaseline.total_amount), 0))
            .where(DailyCostBaseline.id.in_(baseline_ids))
        ) or 0))
    for currency, rows in sorted(by_currency.items()):
        def total(field: str) -> Decimal:
            return sum((Decimal(getattr(row, field) or 0) for row in rows), Decimal("0"))

        db.add(WellCloseout(
            id=str(uuid4()), organization_id=well.organization_id, well_id=well.id,
            scope=scope, revision=revision, currency=currency,
            afe_total=afe_total if currency == sorted(by_currency)[0] else None,
            actual_total=total("total_cost"),
            services_total=total("services_total"),
            consumables_total=total("consumables_total"),
            tangibles_total=total("tangibles_total"),
            other_expenses_total=total("other_expenses_total"),
            tangible_planned=tangible.get("planned"),
            tangible_booked=tangible.get("booked"),
            tangible_remaining=tangible.get("remaining"),
            tangible_acknowledged=bool(acknowledged),
            submitted_sheet_count=len(rows),
            source_max_entry_updated_at=max((row.updated_at for row in rows), default=None),
            source_revision_ref=f"submitted-sheets:{len(rows)}",
            effective_afe_basis="locked AFE baseline total (SOW revisions not re-priced)",
            evidence_status="recorded",
            approver_user_id=actor_user_id, approver_name=actor_name,
            transition_id=history_id,
            created_at=datetime.now(timezone.utc),
        ))


def _write_history(
    db: Session, well: Well, scope: str, transition: Transition, *,
    status_before: str, status_after: str, plan_before: str, plan_after: str,
    actor_user_id: str | None, actor_name: str, remarks: str, request_id: str,
    closeout_revision: int | None,
) -> str:
    sequence = int(db.scalar(
        select(func.max(WellLifecycleTransition.sequence)).where(
            WellLifecycleTransition.organization_id == well.organization_id,
            WellLifecycleTransition.well_id == well.id,
            WellLifecycleTransition.scope == scope,
        )
    ) or 0) + 1
    history_id = str(uuid4())
    db.add(WellLifecycleTransition(
        id=history_id, organization_id=well.organization_id, well_id=well.id, scope=scope,
        sequence=sequence, action=transition.action, direction=transition.direction,
        event_kind="transition",
        status_before=status_before, status_after=status_after,
        plan_before=plan_before, plan_after=plan_after,
        actor_user_id=actor_user_id, actor_name=actor_name,
        reason=(remarks or "").strip()[:500], request_id=request_id,
        closeout_revision=closeout_revision, created_at=datetime.now(timezone.utc),
    ))
    # Flush now: the closeout written right after carries this id as its FK
    # and unit-of-work ordering does not know the dependency without a
    # relationship. Still one transaction — a later failure rolls both back.
    db.flush()
    return history_id


# ---------------------------------------------------------------------------
# Operation policy (Package B §3.1): one answer for every cost writer.
# ---------------------------------------------------------------------------
OPERATION_ACTIONS = (
    "create_day", "edit_existing", "submit_existing", "reopen_sheet",
    "structural_change", "reconcile", "amend_progress",
)


def operation_policy(well: Well, scope: str, action: str) -> dict[str, Any]:
    """Whether ``action`` may proceed on this scope, with a stable reason code.

    Every action also requires the caller's ordinary permission, workspace
    access and document-level checks; this policy only answers the lifecycle
    question. ``planning_blocker`` remains the wording for plan readiness.
    """
    status = well.scope_value(scope, "status")
    plan = well.scope_value(scope, "config_status")
    name = _scope_name(scope)
    base = {
        "action": action, "scope": scope, "status": status, "plan": plan,
        "allowed": True, "reason_code": "", "reason": "",
    }
    if action not in OPERATION_ACTIONS:
        return {**base, "allowed": False, "reason_code": "unknown_action",
                "reason": f"Unknown cost operation '{action}'."}
    if well.scope_is_deleted(scope):
        return {**base, "allowed": False, "reason_code": "scope_deleted",
                "reason": f"The {name} scope of {well.well_code} is deleted. Restore or add it "
                          "in Rig & Well Management first."}
    if status == "completed":
        return {**base, "allowed": False, "reason_code": "completed_scope",
                "reason": f"The {name} scope of {well.well_code} is Completed and its financial "
                          "records are frozen. Reopen it to Final review in Rig & Well Management "
                          "before changing costs."}
    if status == "upcoming":
        if action == "create_day":
            return {**base, "allowed": False, "reason_code": "upcoming_scope",
                    "reason": f"The {name} scope of {well.well_code} is Upcoming, so no new daily "
                              "cost sheet can be created. Start the scope (mark Active) in Rig & "
                              "Well Management when operations begin."}
        if action in ("edit_existing", "submit_existing", "reopen_sheet", "structural_change", "reconcile"):
            return {**base, "allowed": False, "reason_code": "upcoming_scope",
                    "reason": f"The {name} scope of {well.well_code} is Upcoming; its cost records "
                              "are read-only until the scope is Started."}
        if action == "amend_progress":
            return {**base, "allowed": False, "reason_code": "upcoming_scope",
                    "reason": f"Start the {name} scope of {well.well_code} before recording its "
                              "spud / progress milestones."}
    if status == "active":
        if action == "create_day" and plan != "configured":
            return {**base, "allowed": False, "reason_code": "plan_not_configured",
                    "reason": f"The {name} plan of {well.well_code} is {plan_label(plan)}. Mark it "
                              "as Configured before creating a daily cost sheet."}
        return base
    # final_review: corrections to existing sheets only.
    if action == "create_day":
        return {**base, "allowed": False, "reason_code": "final_review",
                "reason": f"The {name} scope of {well.well_code} is under Final review, so no new "
                          "daily cost sheet can be created. Return it to Active to create another "
                          "cost sheet."}
    if action == "structural_change":
        return {**base, "allowed": False, "reason_code": "final_review_structural",
                "reason": f"The {name} scope of {well.well_code} is under Final review; structural "
                          "changes (redating, cloning, deleting, restoring or new sections) need "
                          "the scope returned to Active first. Corrections to existing sheets and "
                          "lines remain allowed."}
    if action == "amend_progress":
        return {**base, "allowed": False, "reason_code": "final_review",
                "reason": f"The {name} scope of {well.well_code} is under Final review; its spud / "
                          "progress instants are locked. Return it to Active to amend them."}
    return base


def forecast_policy(well: Well, scope: str) -> dict[str, Any]:
    """The single forecast-state decision for one scope (Package C §4.1.1).

    Every surface (well cost summary, Cost Intelligence, assistant, exports)
    asks here whether a scope may carry a projection instead of re-deriving
    it from roll-up statuses. Completed scopes are final actuals only — no
    projection, runway or remaining-allowance figure may be derived from
    them, however early they finished.
    """
    status = well.scope_value(scope, "status")
    name = _scope_name(scope)
    state = {
        "completed": "final",
        "final_review": "under_review",
        "upcoming": "budget_only",
        "active": "projected",
    }.get(status, "insufficient_data")
    reasons = {
        "final": f"The {name} scope of {well.well_code} is Completed: its final cost is the "
                 "recorded actual. No forecast is shown for a completed scope.",
        "under_review": f"Actual to date · under review — the {name} scope of {well.well_code} "
                        "is in Final review, so no new projection is made.",
        "budget_only": f"The {name} scope of {well.well_code} is Upcoming: only the authorized "
                       "budget is shown until operations start.",
        "projected": "",
        "insufficient_data": f"The {name} scope of {well.well_code} has no usable cost record yet.",
    }
    return {
        "scope": scope, "status": status, "state": state,
        "allows_forecast": state == "projected",
        "reason": reasons[state],
    }


def apply_transition(
    db: Session,
    well: Well,
    scope: str,
    action: str,
    can: Callable[[str], bool],
    *,
    remarks: str = "",
    actor_user_id: str | None = None,
    actor_name: str = "",
    request_id: str = "",
    expected_revision: int | None = None,
    acknowledge_tangible_difference: bool = False,
) -> AppliedTransition:
    """Validate and perform one move. The caller audits and commits.

    The caller must already hold the well row lock (see ``paths.lock_well``) so
    eligibility is read from the locked, refreshed row. History and any
    closeout revision are written in this transaction; nothing is committed
    here, so a later failure rolls the whole move back.
    """
    transition = TRANSITIONS_BY_ACTION.get(action)
    if transition is None:
        raise HTTPException(
            status_code=422,
            detail=f"Unknown status move '{action}'. Use one of: {', '.join(ACTIONS)}.",
        )
    if not required_permissions(action, transition.direction, can):
        # Naming the capability turns a dead end into a request the user can make
        # of their administrator, exactly like ``require`` does for a whole route.
        raise HTTPException(
            status_code=403,
            detail=f"Permission denied. This action needs {missing_permission(action, transition.direction, can)}.",
        )
    if expected_revision is not None and expected_revision != int(well.lifecycle_revision or 1):
        raise HTTPException(
            status_code=409,
            detail=(
                f"The {scope} scope of {well.well_code} has changed since you loaded it "
                f"(lifecycle revision {well.lifecycle_revision}, you sent {expected_revision}). "
                "Reload the well and try again."
            ),
        )
    name = _scope_name(scope).lower()
    if well.scope_is_deleted(scope):
        raise HTTPException(
            status_code=409,
            detail=(
                f"Restore or add the {_scope_name(scope)} scope on well {well.well_code} "
                "before changing its status"
            ),
        )
    reason = _state_reason(transition, well, scope)
    if reason:
        raise HTTPException(status_code=409, detail=reason)
    if transition.action == "defer":
        blockers = _defer_blockers(db, well, scope)
        if blockers:
            raise HTTPException(
                status_code=409,
                detail=(
                    f"The {name} scope of {well.well_code} cannot return to Upcoming while it has "
                    + " and ".join(blockers)
                    + ". Move those records to Deleted Entries (or clear the spud date) first."
                ),
            )
    tangible: dict[str, Any] | None = None
    if transition.action == "complete":
        # Completed means the cost is final. Anything unfinished that affects
        # the scope's cost blocks sign-off, with counts the operator can act on.
        blockers = complete_blockers(db, well, scope)
        if blockers:
            detail = "; ".join(item["message"] for item in blockers)
            raise HTTPException(
                status_code=409,
                detail=f"The {name} scope of {well.well_code} cannot be Completed yet: {detail}.",
            )
        tangible = tangible_closeout(db, well, scope)
        if tangible["acknowledgement_required"] and not acknowledge_tangible_difference:
            raise HTTPException(
                status_code=409,
                detail=(
                    f"Tangible closeout for the {name} scope of {well.well_code}: planned "
                    f"{tangible['planned']}, booked {tangible['booked']}, remaining "
                    f"{tangible['remaining']}. Confirm you have reviewed this difference "
                    "(acknowledge_tangible_difference) to complete the scope."
                ),
            )
    status_before = well.scope_value(scope, "status")
    plan_before = well.scope_value(scope, "config_status")
    status_after = transition.to_status or status_before
    plan_after = consistent_plan(status_after, transition.to_plan or plan_before)
    well.set_scope_value(scope, "status", status_after)
    well.set_scope_value(scope, "config_status", plan_after)
    well.lifecycle_revision = int(well.lifecycle_revision or 1) + 1
    closeout_revision: int | None = None
    if transition.action == "complete":
        closeout_revision = _next_closeout_revision(db, well, scope)
    history_id = _write_history(
        db, well, scope, transition,
        status_before=status_before, status_after=status_after,
        plan_before=plan_before, plan_after=plan_after,
        actor_user_id=actor_user_id, actor_name=actor_name,
        remarks=remarks, request_id=request_id, closeout_revision=closeout_revision,
    )
    if transition.action == "complete" and closeout_revision is not None:
        _write_closeout(
            db, well, scope, revision=closeout_revision, history_id=history_id,
            tangible=tangible or tangible_closeout(db, well, scope),
            acknowledged=acknowledge_tangible_difference,
            actor_user_id=actor_user_id, actor_name=actor_name,
        )
    return AppliedTransition(
        transition, status_before, status_after, plan_before, plan_after,
        history_id=history_id, closeout_revision=closeout_revision,
        lifecycle_revision=int(well.lifecycle_revision or 1),
    )


def policy_blocker(well: Well, scope: str) -> str:
    """Why the scope cannot become Active yet ('' when its casing / completion policy is set)."""
    if casing_policies.is_set(well, scope):
        return ""
    return casing_policies.missing_message(well.well_code, scope)


def auto_start(well: Well, scope: str) -> bool:
    """Promote an upcoming scope to active because operations demonstrably began.

    The first daily cost sheet and a recorded spud both prove the scope is
    running, so the register follows without the operator pressing Start. A scope
    that is already active — or already closed — is left exactly as it is.
    A scope with no policy is not started: the save is refused with the reason (D3).
    """
    if well.scope_value(scope, "status") != "upcoming":
        return False
    blocker = policy_blocker(well, scope)
    if blocker:
        raise HTTPException(status_code=409, detail=blocker)
    well.set_scope_value(scope, "status", "active")
    return True


def reset_scope(well: Well, scope: str) -> None:
    """Return a purged or re-added scope to the first rung of both ladders."""
    well.set_scope_value(scope, "status", WELL_TRACKING_STATUSES[0])
    well.set_scope_value(scope, "config_status", WELL_PLAN_STATUSES[0])


def accepts_planning(well: Well, scope: str) -> bool:
    """True while the scope still takes AFEs, SOW adjustments and daily costs."""
    return (
        not well.scope_is_deleted(scope)
        and well.scope_value(scope, "status") in WELL_OPEN_STATUSES
        and well.scope_value(scope, "config_status") == "configured"
        and bool(well.sections_for_scope(scope))
    )


def planning_blocker(well: Well, scope: str, purpose: str) -> str:
    """Why the scope cannot take new planning or costing work ('' when it can).

    ``purpose`` finishes the sentence, e.g. ``"creating an AFE"``. One wording is
    shared by AFEs, SOW adjustments and daily costs so the same state reads the
    same in every module.
    """
    name = _scope_name(scope).lower()
    status = well.scope_value(scope, "status")
    plan = well.scope_value(scope, "config_status")
    if well.scope_is_deleted(scope):
        return (
            f"The {name} scope on well {well.well_code} is deleted. "
            f"Restore or add it in Rig & Well Management before {purpose}."
        )
    if status in WELL_CLOSED_STATUSES:
        step = (
            "Return it to Active in Rig & Well Management"
            if status == "final_review"
            else "Return it to Final review and then to Active in Rig & Well Management"
        )
        return (
            f"The {name} scope of {well.well_code} is in {status_label(status)} and its plan is closed. "
            f"{step} before {purpose}."
        )
    if not well.sections_for_scope(scope):
        return (
            f"Configure the {name} sections and phases of {well.well_code} in "
            f"Rig & Well Management before {purpose}."
        )
    if plan != "configured":
        return (
            f"The {name} plan of {well.well_code} is {plan_label(plan)}. "
            f"Mark it as Configured in Rig & Well Management before {purpose}."
        )
    return ""


def reconciliation_blocker(well: Well, scope: str, purpose: str) -> str:
    """Why a well scope cannot accept Services & Consumables cost reconciliations.

    Unlike new daily sheets, reconciliations are intentionally allowed in both
    ``Active`` and ``Final review`` (so commercial invoices can be finalized
    after operations close and before the scope is signed off). ``Upcoming``
    and ``Completed`` scopes are blocked.
    """
    name = _scope_name(scope).lower()
    status = well.scope_value(scope, "status")
    if well.scope_is_deleted(scope):
        return (
            f"The {name} scope on well {well.well_code} is deleted. "
            f"Restore or add it in Rig & Well Management before {purpose}."
        )
    if status == "upcoming":
        return (
            f"The {name} scope of {well.well_code} is still Upcoming. "
            f"Start the scope and record daily cost sheets before {purpose}."
        )
    if status == "completed":
        return (
            f"The {name} scope of {well.well_code} is Completed and read-only. "
            f"Return it to Final review in Rig & Well Management before {purpose}."
        )
    return ""

