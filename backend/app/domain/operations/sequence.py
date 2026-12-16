"""Sequence ledger: what a sequence code has earned, spent and still owes.

Lead and lag are hours, never opinions, and they are never read off a narrative.
Every line of a baseline programme carries a sequence code; a daily-report line
joins that code explicitly. The hours of every line sharing a code are summed and
compared with the programme's planned hours for it:

    variance (hours) = planned − actual        positive = lead, negative = lag
    variance (days)  = variance (hours) / 24

That is only half the question, and on its own it produces a number an engineer
cannot defend. This module adds the two facts the arithmetic needs to be honest:

* **A code has a state.** A plan of 100 h with 12 h logged has not finished
  88 hours early — it is 12 % through and owes 88 hours (``in_progress``). Only a
  *closed* code earns a lead or a lag. A code nobody has touched is
  ``not_started``, not "on plan". A code logged past its plan without a close is
  ``overrun_open``: over plan, still open.
* **Hours with no code are work, not noise.** They are *Unplanned Activity*: they
  raise actual hours while planned hours stay put, so they can only produce lag.
  They are a row in the ledger, never a footnote that says "excluded".

A skipped programmed activity releases its planned hours. They are reported once as
saved (``planned_saved`` / ``planned_released``) and are **not** netted into the
realised variance by default; the saving reaches the schedule once, honestly, by
moving every later activity's *effective* cumulative position earlier. The saved
programme curve is never rewritten, so a submitted month keeps reading as it was
signed. A skip carries a **disposition** — the plan was not needed, the work happened
under another sequence, or the time is still charged as unplanned — because "skipped"
on its own has three different effects on the arithmetic (§3.4 of the rework plan).

A code is a **budget that carries forward**
------------------------------------------

    balance_before  = planned − Σ logged (confirmed, every day, every line on the code)
    left_after_line = balance_before − hours(this line)

The remainder is never implicitly transferred to "the next" sequence: it stays on its
own code until that code is closed or skipped. ``CodeRow.balance_hours`` prints it
signed, and ``CodeRow.overrun_hours`` prints how far a code has gone past its plan.

Three measures, never mixed
---------------------------

``realised_variance``  — did the work we *finished* take the hours allowed?
                         Valid only over closed codes; says nothing about the open
                         ones, and prints the share of the plan it covers.
``plan_coverage``      — actual ÷ planned over the whole plan. This is burn, not a
                         verdict: it counts work not yet started. It is shown
                         because engineers use it, named so nobody reads it as a lead.
``schedule_position``  — where the well is against the curve today. A different
                         question from both, and never added to either.

Lag has provenance, and no hour is counted twice
------------------------------------------------

Every logged hour belongs to exactly one line, one allocation and one sequence (or
none). Slow progress (``SP``) is a *property of hours already in the sum*, so it is a
label on the lag — never a second subtraction. The decomposition the totals print is:

    realised = lead − planned overrun − unplanned(NPT + UPA + other)

with ``slow_progress_hours`` naming the part of the overrun and of the unplanned
hours the engineer flagged as slow progress. An activity that took 12 h of 10 h is a
2 h lag whether or not it is flagged SP; the flag changes the *reason*, not the size.

Layering
--------
Pure and deterministic: no session, no clock, no query, no randomness. The service
layer gathers rows and contributions; this module decides the arithmetic. Same split
as ``entry_statistics``/``entry_rules`` → ``entry_checks``.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from decimal import ROUND_HALF_UP, Decimal

#: One shift. The request states the conversion explicitly: hours ÷ 24, once, here.
HOURS_PER_DAY = Decimal(24)

#: Stored values are read at three places (``core.precision``); round at the boundary.
QUANTUM = Decimal("0.001")

# States a code can be in. Derived, never typed by a user.
NOT_STARTED = "not_started"
IN_PROGRESS = "in_progress"
OVERRUN_OPEN = "overrun_open"
COMPLETE = "complete"
SKIPPED = "skipped"

STATES = (NOT_STARTED, IN_PROGRESS, OVERRUN_OPEN, COMPLETE, SKIPPED)

#: ``allocation`` values that are not productive work against the programme.
NPT_ALLOCATIONS = ("NPT",)
#: The allocation an engineer sets on a line to say "this took longer than it should
#: have, and the reason is the work itself". A label on hours already counted.
SLOW_PROGRESS_ALLOCATION = "SP"

# --- skip dispositions (§3.4) -------------------------------------------------------
#: Nothing was done and nothing replaces it. The planned hours leave the plan and are
#: reported once as released. Requires **no** coded line.
SKIP_NOT_NEEDED = "not_needed"
#: The work happened, but under a different programme row. The released plan leaves the
#: scope and the chosen lines are re-coded to the receiving sequence.
SKIP_COMPLETED_ELSEWHERE = "completed_elsewhere"
#: The sequence will not be done, but the shift time was spent and must stay on record.
#: The chosen lines become unplanned (they can only lag, NPT/UPA only if allocated so).
SKIP_CHARGE_TIME = "charge_time"
SKIP_DISPOSITIONS = (SKIP_NOT_NEEDED, SKIP_COMPLETED_ELSEWHERE, SKIP_CHARGE_TIME)

# --- where a code's close came from --------------------------------------------------
#: An engineer closed it on the programme screen.
CLOSE_CONFIRMED = "confirmed"
#: The workspace policy closed it when the report that accepted the overrunning lines
#: was submitted. The human act is the submission; the close records which one.
CLOSE_SYSTEM_OVERRUN = "system-overrun"

# --- outcome basis -------------------------------------------------------------------
#: Finished activity variances only; skipped plans and unplanned hours are excluded.
BASIS_FINISHED = "finished_codes"
#: Finished variances plus the released (skipped) planned hours.
BASIS_PLUS_RELEASED = "plus_released"
#: Finished variances, with NPT hours shown but not subtracted.
BASIS_NPT_EXCLUDED = "npt_excluded"
#: Finished variances only, because this workspace does not subtract uncoded hours.
BASIS_UNCODED_EXCLUDED = "uncoded_excluded"


def rounded(value: Decimal) -> Decimal:
    return value.quantize(QUANTUM, rounding=ROUND_HALF_UP)


def to_days(hours: Decimal | None) -> Decimal | None:
    """Convert a variance in hours to days. None stays None: unknown is not zero."""
    if hours is None:
        return None
    return rounded(Decimal(hours) / HOURS_PER_DAY)


def _dec(value) -> Decimal | None:
    """Read a stored number as Decimal without importing binary residue."""
    if value is None:
        return None
    if isinstance(value, Decimal):
        return value
    return Decimal(str(value))


@dataclass(frozen=True)
class Policy:
    """How this workspace reads the awkward cases. Every default is the ask."""

    #: ``lag`` — unassigned hours add to actual and produce lag (the request).
    #: ``exclude`` — the historical behaviour, kept so a workspace can opt out.
    uncoded: str = "lag"
    #: ``include`` — NPT hours inside the unplanned lag. ``exclude`` — shown, not subtracted.
    npt: str = "include"
    #: ``separate`` — skipped hours reported beside the variance (default).
    #: ``net`` — skipped hours added to the realised variance as a lead.
    skipped_credit: str = "separate"
    #: ``actual >= planned × (1 + pct/100)`` suggests closing the code.
    auto_close_tolerance_pct: Decimal = Decimal(0)
    #: Apply an auto-close without a reviewer. Off by default: 100 h finished in 90
    #: and 100 h burned without finishing the hole are not the same event.
    auto_close: bool = False
    #: Close a code that has run **over** its plan when the report carrying the
    #: overrunning lines is submitted. The bare dataclass defaults to ``False``
    #: for pure unit callers; workspace settings (``OpsSettings`` /
    #: ``sequence_policy.policy_for``) default to ``True``. The close records which
    #: report accepted the overrun (``closed_by_report_id``, ``close_source = "system-overrun"``).
    auto_confirm_overrun: bool = False
    #: Whether the SP / NPT / UPA provenance split is printed beside the outcome.
    lag_provenance: str = "shown"

    def normalised(self) -> "Policy":
        return Policy(
            uncoded=self.uncoded if self.uncoded in ("lag", "exclude") else "lag",
            npt=self.npt if self.npt in ("include", "exclude") else "include",
            skipped_credit=self.skipped_credit if self.skipped_credit in ("separate", "net") else "separate",
            auto_close_tolerance_pct=_dec(self.auto_close_tolerance_pct) or Decimal(0),
            auto_close=bool(self.auto_close),
            auto_confirm_overrun=bool(self.auto_confirm_overrun),
            lag_provenance=self.lag_provenance if self.lag_provenance in ("shown", "hidden") else "shown",
        )


@dataclass(frozen=True)
class PlanRow:
    """One line of the baseline programme, as the ledger needs it."""

    item_id: str
    sequence_no: int
    description: str = ""
    planned_hours: Decimal | None = None
    target_depth_m: Decimal | None = None
    #: The cumulative days the saved programme prints for this line (never rewritten).
    saved_cum_days: Decimal | None = None
    hole_section_id: str | None = None
    phase_id: str | None = None
    skipped: bool = False
    skip_reason: str = ""
    skipped_by: str = ""
    skipped_at: datetime | None = None
    closed_at: datetime | None = None
    auto_close_suppressed: bool = False
    closed_by: str = ""
    close_source: str = ""
    close_note: str = ""
    #: Report whose submission auto-closed this code (``system-overrun``), if any.
    closed_by_report_id: str | None = None
    #: The actual the engineer confirmed at close, when they disagreed with the sum.
    closed_actual_hours: Decimal | None = None
    #: How a skip was meant: ``not_needed`` / ``completed_elsewhere`` / ``charge_time``.
    #: Empty on every row that is not skipped.
    skip_disposition: str = ""
    #: Option B's receiving sequence — for audit and for re-display. Never guessed.
    skip_relief_item_id: str | None = None
    #: A per-skip decision, recorded in the audit log: count this skipped row's
    #: released hours as lead in the realised outcome. Never a policy side effect —
    #: it exists only because an engineer chose it for this row, this once.
    skip_credit: bool = False


@dataclass(frozen=True)
class Contribution:
    """Hours that belong to a code — one block, or one slice of a split block."""

    block_id: str
    report_id: str
    item_id: str | None
    hours: Decimal
    #: Submitted or approved. A draft is provisional and does not vote.
    confirmed: bool = True
    allocation: str = "PT"
    slow_progress_hours: Decimal = Decimal(0)
    report_date: str = ""
    #: True for a line on the report whose budget is being previewed. Those hours are
    #: in the confirmed sum and are also returned as ``CodeRow.held_hours``, so a page
    #: can show "9.000 h logged, of which 2.000 h on this report" without re-adding.
    on_report: bool = False


@dataclass
class CodeRow:
    """One sequence code's position. A field is None when the fact is unknown."""

    item_id: str
    sequence_no: int
    description: str
    state: str
    planned_hours: Decimal | None
    actual_hours: Decimal | None
    progress_pct: Decimal | None
    remaining_hours: Decimal | None
    variance_hours: Decimal | None
    variance_days: Decimal | None
    comparison: str
    #: True when the code looks finished but no engineer has closed it.
    close_suggested: bool
    closed_at: datetime | None
    close_source: str
    close_note: str
    closed_by_report_id: str | None
    saved_planned_hours: Decimal | None
    skip_reason: str
    skipped_by: str
    skipped_at: datetime | None
    effective_cum_days: Decimal | None
    cum_shift_days: Decimal | None
    saved_cum_days: Decimal | None
    target_depth_m: Decimal | None
    line_count: int
    report_count: int
    #: Hours logged by drafts only; shown beside the confirmed figure, never in it.
    provisional_actual_hours: Decimal | None
    line_ids: list[str] = field(default_factory=list)
    report_ids: list[str] = field(default_factory=list)
    # --- the budget that carries forward (§3.2) ------------------------------
    #: ``planned − logged``, signed: positive = hours left, negative = over plan.
    #: The remainder stays on this code; it is never moved to the next one.
    balance_hours: Decimal | None = None
    #: ``max(0, logged − planned)`` — how far past its plan the code has gone.
    overrun_hours: Decimal | None = None
    #: Hours in the sum whose allocation is SP: the lag's *reason*, not a second lag.
    slow_progress_hours: Decimal | None = None
    #: Confirmed hours among the sum that sit on the report being previewed.
    held_hours: Decimal | None = None
    #: True when the policy — not a person — closed this code, and where it says so.
    auto_confirmed: bool = False
    #: The disposition chosen when the row was skipped (see ``SKIP_*``).
    skip_disposition: str = ""
    #: The sequence that received the work under disposition B, when one is recorded.
    skip_relief_item_id: str | None = None
    #: The engineer chose to count this skipped row's hours as lead (per-skip credit,
    #: audited). Only meaningful on a skipped row; never set by a policy.
    skip_credit: bool = False


@dataclass
class UnplannedRow:
    """Hours logged against no sequence code — the lag nobody planned for."""

    code: str
    actual_hours: Decimal | None
    upa_hours: Decimal | None
    npt_hours: Decimal | None
    other_hours: Decimal | None
    variance_hours: Decimal | None
    variance_days: Decimal | None
    comparison: str
    line_count: int
    provisional_hours: Decimal | None
    #: Hours whose code names a row that is not in this programme.
    unmatched_hours: Decimal | None = None
    #: Of the unplanned hours, those flagged SP. Part of ``actual_hours``, never extra.
    sp_hours: Decimal | None = None


@dataclass
class Totals:
    planned_in_scope: Decimal | None
    planned_saved: Decimal | None
    actual_coded: Decimal | None
    actual_unplanned: Decimal | None
    actual_total: Decimal | None
    realised_variance: Decimal | None
    realised_variance_days: Decimal | None
    comparison: str
    closed_coverage_pct: Decimal | None
    plan_coverage_pct: Decimal | None
    plan_coverage_days: Decimal | None
    planned_in_scope_days: Decimal | None
    provisional_actual_hours: Decimal | None
    closed_code_count: int
    open_code_count: int
    not_started_count: int
    skipped_count: int
    missing_planned_hours: int
    #: Hours a code carries that are not attributable (orphan codes, remainders).
    unattributed_hours: Decimal | None
    # --- provenance and rules (§3.3, §3.5) -----------------------------------
    #: SP hours inside the closed codes' overrun and the unplanned row. A label on
    #: the lag the other fields already carry — never added to it.
    slow_progress_hours: Decimal | None = None
    #: Planned hours that left the plan because their activity was skipped.
    planned_released: Decimal | None = None
    #: ``planned overrun + unplanned`` — the lag side of the decomposition.
    total_lag_hours: Decimal | None = None
    #: The rule the printed ``realised_variance`` was produced under, so a number
    #: always states its own basis.
    outcome_basis: str = BASIS_FINISHED
    #: Codes the workspace policy closed on submission (``close_source`` says so).
    auto_confirmed_count: int = 0
    #: How far the *finished* codes ran past their plans, summed. One bucket of the
    #: lag decomposition; named here so the console can print it once (B3).
    planned_overrun_hours: Decimal | None = None
    #: Skipped rows whose released hours the engineer asked to count as lead (A +
    #: credit). Only counted when the workspace policy is ``separate``; under
    #: ``net`` every skipped row is already credited, so this names the decision.
    credited_hours: Decimal | None = None


@dataclass
class Finding:
    kind: str
    message: str
    item_id: str | None = None
    block_id: str | None = None
    severity: str = "note"


@dataclass
class Ledger:
    codes: list[CodeRow]
    unplanned: UnplannedRow
    totals: Totals
    findings: list[Finding]
    policy: Policy
    confirmed_only: bool
    # NPT/UPA allocation labels on programme-coded lines are useful context in
    # Command Centre but are not an extra lag subtraction (the code's actual is
    # already included in sequence outcome / overrun).
    coded_npt_hours: Decimal | None = None
    coded_upa_hours: Decimal | None = None

    def effective_cum_days(self) -> dict[str, Decimal | None]:
        return {row.item_id: row.effective_cum_days for row in self.codes}


def _sum(values) -> Decimal | None:
    total = Decimal(0)
    seen = False
    for value in values:
        if value is None:
            continue
        total += value
        seen = True
    return rounded(total) if seen else None


def _state(
    row: PlanRow,
    actual: Decimal | None,
    policy: Policy,
    *,
    confirmed_actual: Decimal | None = None,
) -> tuple[str, bool, Decimal | None, Decimal | None]:
    """Return ``(state, close_suggested, progress_pct, remaining)``.

    The single most important line in the module: work that has started and not
    finished is **not** a lead. It has progress and it owes hours.

    ``confirmed_actual`` is the actual made of submitted/approved hours only. It is
    what the **overrun auto-confirm** rule reads: a draft may show a code over plan on
    the screen, but only a confirmed overrun — an overrun an engineer has submitted —
    can be closed by the workspace policy. A draft never closes anything.
    """
    if row.skipped:
        return SKIPPED, False, None, None
    planned = row.planned_hours
    if row.closed_at is not None or row.close_source:
        progress = None
        if planned is not None and planned > 0 and actual is not None:
            progress = rounded(min(Decimal(100), actual / planned * 100))
        return COMPLETE, False, progress, Decimal(0)
    if actual is None or actual <= 0:
        return NOT_STARTED, False, None, planned
    if planned is None:
        # Hours exist against a row with no planned figure: open, nothing to compare.
        return IN_PROGRESS, False, None, None
    if planned <= 0:
        return OVERRUN_OPEN, True, None, Decimal(0)
    progress = rounded(min(Decimal(100), actual / planned * 100))
    remaining = rounded(max(Decimal(0), planned - actual))
    tolerance = planned * (Decimal(1) + (policy.auto_close_tolerance_pct / 100))
    if actual > planned:
        if not row.auto_close_suppressed and policy.auto_close and actual >= tolerance:
            return COMPLETE, False, progress, Decimal(0)
        # The overrun is confirmed when every hour in it has been submitted. That is
        # the human act the policy needs: the report that accepted these lines was
        # signed, so the code reading "over plan, still open" is closed on it rather
        # than left open for ever (and the month left without a verdict).
        confirmed_overrun = (
            confirmed_actual is not None
            and confirmed_actual > planned
            and confirmed_actual >= actual
        )
        if not row.auto_close_suppressed and policy.auto_confirm_overrun and confirmed_overrun:
            return COMPLETE, False, progress, Decimal(0)
        return OVERRUN_OPEN, True, progress, Decimal(0)
    if actual == planned:
        # Fully logged, nothing left, but nobody has said the job is finished.
        return IN_PROGRESS, True, progress, Decimal(0)
    return IN_PROGRESS, False, progress, remaining


def effective_cum_days(rows: list[PlanRow]) -> dict[str, Decimal | None]:
    """Cumulative planned days with skipped rows contributing nothing.

    The saved programme curve keeps its own numbers; this is the curve the plan is
    actually being run on once activities are skipped.
    """
    out: dict[str, Decimal | None] = {}
    hours = Decimal(0)
    for row in sorted(rows, key=lambda r: (r.sequence_no, r.item_id)):
        if not row.skipped and row.planned_hours is not None:
            hours += row.planned_hours
        out[row.item_id] = rounded(hours / HOURS_PER_DAY)
    return out


def _finding(kind: str, message: str, *, item_id=None, block_id=None, severity="note") -> Finding:
    return Finding(kind=kind, message=message, item_id=item_id, block_id=block_id, severity=severity)


def build_ledger(
    rows: list[PlanRow],
    contributions: list[Contribution],
    policy: Policy | None = None,
    *,
    confirmed_only: bool = True,
) -> Ledger:
    """The whole arithmetic for one baseline programme.

    ``confirmed_only`` excludes draft/in-review hours from every figure it prints;
    those hours are still returned per code (``provisional_actual_hours``) so a
    reader can see what is waiting to be submitted. A draft must never change a
    submitted month.
    """
    policy = (policy or Policy()).normalised()
    # The same contribution stream feeds code attribution and the independent
    # provenance cross-cut below; materialize once so generators are not exhausted.
    contributions = list(contributions)
    by_item = {row.item_id: row for row in rows}
    ordered = sorted(rows, key=lambda r: (r.sequence_no, r.item_id))

    confirmed: dict[str, list[Contribution]] = {}
    provisional: dict[str, list[Contribution]] = {}
    unplanned_confirmed: list[Contribution] = []
    unplanned_provisional: list[Contribution] = []
    unmatched_confirmed: list[Contribution] = []

    for contribution in contributions:
        hours = _dec(contribution.hours) or Decimal(0)
        if hours == 0:
            continue
        piece = Contribution(
            block_id=contribution.block_id,
            report_id=contribution.report_id,
            item_id=contribution.item_id,
            hours=hours,
            confirmed=contribution.confirmed,
            allocation=contribution.allocation or "PT",
            slow_progress_hours=contribution.slow_progress_hours,
            report_date=contribution.report_date,
            on_report=bool(contribution.on_report),
        )
        bucket = confirmed if contribution.confirmed else provisional
        if contribution.item_id and contribution.item_id in by_item:
            bucket.setdefault(contribution.item_id, []).append(piece)
        elif contribution.item_id:
            # A code that is not a line of this programme is not attributable here.
            if contribution.confirmed:
                unmatched_confirmed.append(piece)
            else:
                bucket.setdefault("__unmatched__", []).append(piece)
        else:
            (unplanned_confirmed if contribution.confirmed else unplanned_provisional).append(piece)

    effective = effective_cum_days(ordered)
    findings: list[Finding] = []
    codes: list[CodeRow] = []

    for row in ordered:
        group = confirmed.get(row.item_id, [])
        draft = provisional.get(row.item_id, [])
        # ``confirmed_only`` is a *reporting* choice, not an arithmetic one: when a
        # reviewer asks for the inclusive ledger on a draft, the drafts are what has
        # actually been recorded so far, so they are the actual. The confirmed-only
        # ledger keeps them out, and returns them separately as what is waiting to
        # be submitted.
        if confirmed_only:
            actual = _sum(c.hours for c in group)
        else:
            actual = _sum([*(c.hours for c in group), *(c.hours for c in draft)])
        provisional_actual = _sum(c.hours for c in draft)
        # Hours typed at the close are used only for an activity that has no lines
        # of its own. Where lines exist, they *are* the record: a correction, or a
        # late submission, must move the verdict, and a frozen typed figure would
        # silently disagree with the reports it was drawn from.
        if row.closed_actual_hours is not None and actual is None:
            actual = rounded(_dec(row.closed_actual_hours) or Decimal(0))
        # What the auto-confirm rule may read: submitted/approved hours only, never the
        # drafts on the screen. When this ledger *is* the inclusive one, the confirmed
        # figure still has to be computed separately, or a draft would close a code.
        confirmed_actual = _sum(c.hours for c in group)
        if row.closed_actual_hours is not None and confirmed_actual is None:
            confirmed_actual = rounded(_dec(row.closed_actual_hours) or Decimal(0))
        state, close_suggested, progress, remaining = _state(
            row, actual, policy, confirmed_actual=confirmed_actual
        )
        planned = _dec(row.planned_hours)

        # Slow progress is a property of hours that are already in `actual`: a label on
        # the lag, never a second subtraction.
        slow_progress = _sum(
            c.hours if (c.allocation or "PT") == SLOW_PROGRESS_ALLOCATION else c.slow_progress_hours
            for c in (group if confirmed_only else [*group, *draft])
        )
        overrun = None
        if planned is not None and actual is not None and actual > planned:
            overrun = rounded(actual - planned)
        # The budget that carries forward. A code nobody has logged against has its
        # whole plan left — not an unknown: "—" in the assignment picker would read as
        # "no budget", which is the opposite of the truth. Balance is None only when the
        # programme itself does not say how long the activity is planned to take.
        balance = None
        if planned is not None:
            balance = rounded(planned - (actual or Decimal(0)))
        # Hours among the confirmed sum that sit on the report being previewed: what
        # that report already holds for this code, distinct from this line's own share.
        held = _sum(c.hours for c in group if c.on_report)

        variance = None
        variance_days = None
        comparison = "on"
        if state == COMPLETE:
            if planned is not None and actual is not None:
                variance = rounded(planned - actual)
                variance_days = to_days(variance)
                comparison = "ahead" if variance > 0 else ("behind" if variance < 0 else "on")
            elif actual is None and planned is not None:
                # Closed with nothing logged: the whole plan is a lead, and that is
                # a claim worth making explicit rather than hiding behind "on".
                variance = rounded(planned)
                variance_days = to_days(variance)
                comparison = "ahead"
        elif state == SKIPPED and actual:
            # Disposition C says the time stays on record — but its lines must have
            # been moved to the unplanned bucket when the skip was recorded. Hours
            # still coded to a skipped activity are therefore a finding in every
            # disposition, and the sentence names the one that was chosen.
            disposition = row.skip_disposition or ""
            findings.append(
                _finding(
                    "hours_on_skipped_activity",
                    f"Sequence {row.sequence_no} is skipped"
                    + (f" ({disposition.replace('_', ' ')})" if disposition else "")
                    + f" but has {rounded(actual)} h coded to it. "
                    "Move those hours to the activity that did the work, or correct the log.",
                    item_id=row.item_id,
                    severity="warning",
                )
            )
        if close_suggested and state != COMPLETE:
            findings.append(
                _finding(
                    "close_suggested",
                    f"Sequence {row.sequence_no} has logged its planned hours ({planned}) but is not closed. "
                    "Close it to record the outcome, or correct the actual hours.",
                    item_id=row.item_id,
                )
            )

        # The lines whose hours the actual is made of — drafts included when the
        # inclusive ledger is asked for, because those are the lines being closed.
        voters = group if confirmed_only else [*group, *draft]
        line_ids = list(dict.fromkeys(c.block_id for c in voters))
        report_ids = list(dict.fromkeys(c.report_id for c in voters))
        saved_cum = _dec(row.saved_cum_days)
        eff = effective.get(row.item_id)
        shift = None
        if saved_cum is not None and eff is not None:
            shift = rounded(saved_cum - eff)

        codes.append(
            CodeRow(
                item_id=row.item_id,
                sequence_no=row.sequence_no,
                description=(row.description or "")[:500],
                state=state,
                planned_hours=planned,
                actual_hours=actual,
                progress_pct=progress,
                remaining_hours=remaining,
                variance_hours=variance,
                variance_days=variance_days,
                comparison=comparison,
                close_suggested=bool(close_suggested),
                closed_at=row.closed_at,
                close_source=row.close_source,
                close_note=row.close_note,
                closed_by_report_id=row.closed_by_report_id,
                saved_planned_hours=planned if state == SKIPPED else None,
                skip_reason=row.skip_reason,
                skipped_by=row.skipped_by,
                skipped_at=row.skipped_at,
                effective_cum_days=eff,
                cum_shift_days=shift,
                saved_cum_days=saved_cum,
                target_depth_m=_dec(row.target_depth_m),
                line_count=len(line_ids),
                report_count=len(report_ids),
                provisional_actual_hours=provisional_actual,
                line_ids=line_ids,
                report_ids=report_ids,
                balance_hours=balance,
                overrun_hours=overrun,
                slow_progress_hours=slow_progress,
                held_hours=held,
                # "Closed by the policy" is a stored fact (``close_source``), and it is
                # reported as such so nobody reads a system close as a person's claim.
                auto_confirmed=row.close_source == CLOSE_SYSTEM_OVERRUN,
                skip_disposition=row.skip_disposition or "",
                skip_relief_item_id=row.skip_relief_item_id,
                skip_credit=bool(row.skip_credit),
            )
        )

    # ------------------------------------------------------------------ unplanned
    def _allocation_hours(items, *allocations) -> Decimal | None:
        picked = [c.hours for c in items if (c.allocation or "PT") in allocations]
        return _sum(picked)

    npt_hours = _allocation_hours(unplanned_confirmed, *NPT_ALLOCATIONS)
    upa_hours = _allocation_hours(unplanned_confirmed, "UPA")
    other_hours = _sum(
        c.hours for c in unplanned_confirmed if (c.allocation or "PT") not in (*NPT_ALLOCATIONS, "UPA")
    )
    unmatched_hours = _sum(c.hours for c in unmatched_confirmed)
    unplanned_actual = _sum(c.hours for c in unplanned_confirmed)
    unplanned_provisional_hours = _sum(c.hours for c in unplanned_provisional)
    # An unplanned SP hour is still lag — the flag names the reason, it does not move
    # the hour into a bucket of its own.
    unplanned_sp = _allocation_hours(unplanned_confirmed, SLOW_PROGRESS_ALLOCATION)

    subtractable = unplanned_actual
    if policy.uncoded == "exclude":
        subtractable = None
    elif policy.npt == "exclude" and unplanned_actual is not None:
        subtractable = rounded(unplanned_actual - (npt_hours or Decimal(0)))

    unplanned_variance = None
    unplanned_days = None
    if unplanned_actual is not None and unplanned_actual > 0:
        unplanned_variance = rounded(-unplanned_actual)
        unplanned_days = to_days(unplanned_variance)

    unplanned = UnplannedRow(
        code="—",
        actual_hours=unplanned_actual,
        upa_hours=upa_hours,
        npt_hours=npt_hours,
        other_hours=other_hours,
        variance_hours=unplanned_variance,
        variance_days=unplanned_days,
        comparison="behind" if (unplanned_variance is not None and unplanned_variance < 0) else "on",
        line_count=len({c.block_id for c in unplanned_confirmed}),
        provisional_hours=unplanned_provisional_hours,
        unmatched_hours=unmatched_hours,
        sp_hours=unplanned_sp,
    )
    if unmatched_hours:
        findings.append(
            _finding(
                "code_not_in_programme",
                f"{unmatched_hours} h are coded to a sequence that is not a line of this programme "
                "and cannot be attributed. Re-code them, or activate the programme they belong to.",
                severity="warning",
            )
        )
    if unplanned_actual:
        findings.append(
            _finding(
                "unplanned_activity",
                f"{unplanned_actual} h are logged against no sequence code. They add to actual hours while "
                f"planned hours stay put, so they read as lag"
                + (" and are included in the sequence outcome." if policy.uncoded == "lag"
                   else " and are shown but not subtracted, by this workspace's policy."),
                severity="warning" if policy.uncoded == "lag" else "note",
            )
        )

    # -------------------------------------------------------------------- totals
    planned_in_scope = _sum(row.planned_hours for row in ordered if not row.skipped)
    planned_saved = _sum(row.planned_hours for row in ordered if row.skipped)
    actual_coded = _sum(c.hours for group in confirmed.values() for c in group)
    closed_planned = _sum(
        _dec(row.planned_hours) for row in ordered if not row.skipped and _is_closed(row, confirmed.get(row.item_id, []), policy)
    )
    # Slow progress (SP) is a non-additive label on hours that are already inside
    # actual time: it is reported in totals/provenance and never deducted a second
    # time from realised variance (matching the per-code rule above).
    slow_progress_total = _sum(
        [
            *(row.slow_progress_hours for row in codes if row.state in (COMPLETE, IN_PROGRESS, OVERRUN_OPEN)),
            unplanned_sp if subtractable is not None else None,
        ]
    )

    finished = _sum(row.variance_hours for row in codes if row.state == COMPLETE)
    realised = None
    if finished is not None or subtractable is not None:
        realised = rounded((finished or Decimal(0)) - (subtractable or Decimal(0)))
    if realised is not None and policy.skipped_credit == "net" and planned_saved is not None:
        realised = rounded(realised + planned_saved)
    if realised is None and policy.skipped_credit == "net" and planned_saved is not None:
        realised = rounded(planned_saved)
    # The per-skip credit decision ("add that skipped time to take account in lead"):
    # hours an engineer explicitly chose to count, row by row. Under a ``net`` policy
    # every skipped row is already credited, so this changes nothing; under the
    # default ``separate`` policy only the chosen rows rise into the outcome, and
    # only by their own released hours. Recorded in the audit log, never a policy
    # side effect.
    credited = _sum(row.planned_hours for row in ordered if row.skipped and row.skip_credit)
    if credited and policy.skipped_credit != "net":
        realised = rounded((realised if realised is not None else Decimal(0)) + credited)
    realised_days = to_days(realised)
    comparison = "on"
    if realised is not None:
        comparison = "ahead" if realised > 0 else ("behind" if realised < 0 else "on")

    actual_total = None
    coded = actual_coded or Decimal(0)
    unplanned_total = unplanned_actual or Decimal(0)
    if actual_coded is not None or unplanned_actual is not None:
        actual_total = rounded(coded + unplanned_total)
    # Draft hours are shown beside the confirmed figure, never added to it: a draft
    # must not move a submitted month, but the engineer still needs to see what is
    # waiting behind it.
    provisional_total = _sum(
        [*(c.hours for group in provisional.values() for c in group), unplanned_provisional_hours]
    )

    # ------------------------------------------------- the outcome and its basis
    # Which rule produced the printed figure. A reader comparing two months, or two
    # workspaces, can then see *why* a number is what it is rather than guessing.
    if policy.uncoded == "exclude":
        outcome_basis = BASIS_UNCODED_EXCLUDED
    elif policy.npt == "exclude" and npt_hours:
        outcome_basis = BASIS_NPT_EXCLUDED
    elif (policy.skipped_credit == "net" and planned_saved) or credited:
        outcome_basis = BASIS_PLUS_RELEASED
    else:
        outcome_basis = BASIS_FINISHED

    planned_overrun = _sum(row.overrun_hours for row in codes if row.state == COMPLETE)
    # The lag side is exactly what the outcome subtracted: every uncoded hour by
    # default, none of them when the workspace does not subtract uncoded work, and the
    # NPT hours left out when the workspace excludes them from the verdict.
    total_lag = _sum([planned_overrun, subtractable])

    closed_coverage = None
    if planned_in_scope and planned_in_scope > 0 and closed_planned is not None:
        closed_coverage = rounded(min(Decimal(100), closed_planned / planned_in_scope * 100))
    plan_coverage = None
    if planned_in_scope and planned_in_scope > 0 and actual_total is not None:
        plan_coverage = rounded(actual_total / planned_in_scope * 100)

    open_states = (IN_PROGRESS, OVERRUN_OPEN)
    missing_planned = sum(1 for row in ordered if not row.skipped and row.planned_hours is None)
    if missing_planned:
        findings.append(
            _finding(
                "missing_planned_hours",
                f"{missing_planned} programme activit{'y has' if missing_planned == 1 else 'ies have'} no planned "
                "hours. They are counted in the plan as zero and cannot produce a variance.",
                severity="warning",
            )
        )
    if any(row.state == NOT_STARTED for row in codes):
        findings.append(
            _finding(
                "not_started",
                f"{sum(1 for row in codes if row.state == NOT_STARTED)} programme activit"
                f"{'y is' if sum(1 for row in codes if row.state == NOT_STARTED) == 1 else 'ies are'} not started. "
                "Their planned hours stay in the plan and are excluded from the sequence outcome.",
            )
        )

    totals = Totals(
        planned_in_scope=planned_in_scope,
        planned_saved=planned_saved,
        actual_coded=actual_coded,
        actual_unplanned=unplanned_actual,
        actual_total=actual_total,
        realised_variance=realised,
        realised_variance_days=realised_days,
        comparison=comparison,
        closed_coverage_pct=closed_coverage,
        plan_coverage_pct=plan_coverage,
        plan_coverage_days=to_days(actual_total) if actual_total is not None else None,
        planned_in_scope_days=to_days(planned_in_scope) if planned_in_scope is not None else None,
        provisional_actual_hours=provisional_total,
        closed_code_count=sum(1 for row in codes if row.state == COMPLETE),
        open_code_count=sum(1 for row in codes if row.state in open_states),
        not_started_count=sum(1 for row in codes if row.state == NOT_STARTED),
        skipped_count=sum(1 for row in codes if row.state == SKIPPED),
        missing_planned_hours=missing_planned,
        unattributed_hours=unmatched_hours,
        slow_progress_hours=slow_progress_total,
        planned_released=planned_saved,
        total_lag_hours=total_lag,
        outcome_basis=outcome_basis,
        auto_confirmed_count=sum(1 for row in codes if row.auto_confirmed),
        planned_overrun_hours=planned_overrun,
        credited_hours=credited,
    )
    provenance_contributions = [
        contribution for contribution in contributions
        if contribution.confirmed or not confirmed_only
    ]
    coded_npt_hours = _sum(
        contribution.hours for contribution in provenance_contributions
        if contribution.item_id is not None and (contribution.allocation or "PT") in NPT_ALLOCATIONS
    )
    coded_upa_hours = _sum(
        contribution.hours for contribution in provenance_contributions
        if contribution.item_id is not None and (contribution.allocation or "PT") == "UPA"
    )
    return Ledger(
        codes=codes,
        unplanned=unplanned,
        totals=totals,
        findings=findings,
        policy=policy,
        confirmed_only=confirmed_only,
        coded_npt_hours=coded_npt_hours,
        coded_upa_hours=coded_upa_hours,
    )


def _is_closed(row: PlanRow, group: list[Contribution], policy: Policy) -> bool:
    actual = _sum(c.hours for c in group)
    if row.closed_actual_hours is not None:
        actual = rounded(_dec(row.closed_actual_hours) or Decimal(0))
    state, _, _, _ = _state(row, actual, policy)
    return state == COMPLETE


def schedule_position(
    rows: list[PlanRow], checkpoint_item_id: str | None, elapsed_days: Decimal | None
) -> Decimal | None:
    """Days ahead (+) or behind (−) the programme, on the effective curve.

    ``elapsed_days`` is the caller's business: programme start, reported DFS or the
    first submitted period — ``analytics.time_depth`` already owns that basis. This
    function only chooses the planned position, and it uses the curve with skipped
    activities removed so a saving reaches the schedule once, without rewriting the
    saved baseline.
    """
    if checkpoint_item_id is None or elapsed_days is None:
        return None
    effective = effective_cum_days(rows)
    planned = effective.get(checkpoint_item_id)
    if planned is None:
        return None
    return rounded(planned - Decimal(elapsed_days))
