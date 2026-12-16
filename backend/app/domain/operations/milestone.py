"""Milestone origin, Actual Days and lead/lag — one computation, named everywhere.

The milestone origin is the single instant per (well, scope) that starts the
clock: spudding for a new well, side-track for a plugged-back well, completion
start for the completion scope. It is entered once on the first daily report
for that well and scope (stored on ``Well.{scope}_spud_at`` with a free-text
``{scope}_milestone_label``) and then only edited under
``ops-report:milestone-edit``. The label is display-only; the instant is what
calculates.

* **Actual Days** — ``(report end − origin) / 24``. Never typed, never read
  from the PDF's printed DFS. The PDF value is validation only.
* **Lead / lag (per report, as-of)** —

      planned_considered = Σ planned  for COMPLETE codes
                         + Σ actual   for IN_PROGRESS / OVERRUN_OPEN codes
      planned_adjusted   = planned_considered   (SP is a label, never subtracted twice)
      lead_hours         = planned_adjusted − actual_hours_cum
      lead_days          = lead_hours / 24        (+ lead, − lag)

  Only an explicitly closed code (``closed_at`` set) earns its planned hours;
  an open code contributes the hours actually logged, so it is neutral until
  closed. Slow progress (SP) is reported beside the result as a non-additive
  label on hours already inside actual time — it is never deducted a second
  time from ``planned_considered``. Uncoded / NPT / UPA / unaccounted time sits
  inside the clock elapsed but not in planned, so it reads as lag without a
  separate subtraction.

Pure and deterministic: no session, no clock, no query. Callers pass the
origin instant (naive WAT as stored, or aware UTC), the report end (aware
UTC), and the as-of ledger codes.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from decimal import Decimal

from app.core.precision import rounded
from app.core.time import WAT
from app.domain.operations import sequence

SECONDS_PER_HOUR = Decimal(3600)
HOURS_PER_DAY = Decimal(24)

BASIS_ACTUAL_DAYS = "actual days from milestone"
BASIS_LEAD_LAG = "planned (complete) + actual (in progress) − actual days (SP shown as label only)"


def origin_to_utc(origin: datetime | None) -> datetime | None:
    """Read the stored origin as an aware UTC instant.

    Origins are stored naive WAT (site wall time, no offset). A naive value is
    therefore WAT, never UTC. An aware value is converted, never relabelled.
    """
    if origin is None:
        return None
    if origin.tzinfo is None or origin.utcoffset() is None:
        return origin.replace(tzinfo=WAT).astimezone(timezone.utc)
    return origin.astimezone(timezone.utc)


def _as_utc(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is None or value.utcoffset() is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def _elapsed_seconds(origin: datetime | None, period_end: datetime | None) -> Decimal | None:
    """Exact elapsed seconds, before rounding either displayed measure."""
    start = origin_to_utc(origin)
    end = _as_utc(period_end)
    if start is None or end is None:
        return None
    delta = end - start
    if delta.days < 0:
        return None
    return (
        Decimal(delta.days * 86_400 + delta.seconds)
        + Decimal(delta.microseconds) / Decimal(1_000_000)
    )


def actual_hours(origin: datetime | None, period_end: datetime | None) -> Decimal | None:
    """Cumulative clock hours from origin to report end, at three places."""
    seconds = _elapsed_seconds(origin, period_end)
    return None if seconds is None else rounded(seconds / SECONDS_PER_HOUR)


def actual_days(origin: datetime | None, period_end: datetime | None) -> Decimal | None:
    """Actual Days: (report end − origin) ÷ 24, rounded directly to three places."""
    seconds = _elapsed_seconds(origin, period_end)
    if seconds is None:
        return None
    return rounded(seconds / (SECONDS_PER_HOUR * HOURS_PER_DAY))


def _dec(value) -> Decimal | None:
    if value is None:
        return None
    if isinstance(value, Decimal):
        return value
    return Decimal(str(value))


@dataclass(frozen=True)
class CodeLeadLag:
    item_id: str
    sequence_no: int
    description: str
    state: str
    explicitly_closed: bool
    planned_hours: Decimal | None
    actual_hours: Decimal | None
    balance_hours: Decimal | None
    considered_hours: Decimal | None
    slow_progress_hours: Decimal | None


@dataclass(frozen=True)
class LeadLagReading:
    """One per-report lead/lag answer. ``None`` means unknown, never zero."""

    actual_hours: Decimal | None = None
    actual_days: Decimal | None = None
    logged_hours: Decimal | None = None
    unaccounted_hours: Decimal | None = None
    unplanned_hours: Decimal | None = None
    planned_overrun_hours: Decimal | None = None
    legacy_realised_variance_hours: Decimal | None = None
    planned_considered: Decimal | None = None
    slow_progress_hours: Decimal | None = None
    planned_adjusted: Decimal | None = None
    lead_hours: Decimal | None = None
    lead_days: Decimal | None = None
    comparison: str = "on"
    basis: str = ""
    codes: list[CodeLeadLag] = field(default_factory=list)

    @property
    def known(self) -> bool:
        return self.lead_hours is not None

    @property
    def lead(self) -> bool:
        return self.lead_hours is not None and self.lead_hours > 0

    @property
    def lag(self) -> bool:
        return self.lead_hours is not None and self.lead_hours < 0

    def as_dict(self) -> dict:
        def _f(value):
            return None if value is None else float(value)

        return {
            "actual_hours": _f(self.actual_hours),
            "actual_days": _f(self.actual_days),
            "logged_hours": _f(self.logged_hours),
            "unaccounted_hours": _f(self.unaccounted_hours),
            "unplanned_hours": _f(self.unplanned_hours),
            "planned_overrun_hours": _f(self.planned_overrun_hours),
            "legacy_realised_variance_hours": _f(self.legacy_realised_variance_hours),
            "planned_considered_hours": _f(self.planned_considered),
            "slow_progress_hours": _f(self.slow_progress_hours),
            "planned_adjusted_hours": _f(self.planned_adjusted),
            "lead_hours": _f(self.lead_hours),
            "lead_days": _f(self.lead_days),
            "comparison": self.comparison,
            "basis": self.basis,
            "codes": [
                {
                    "item_id": c.item_id,
                    "sequence_no": c.sequence_no,
                    "description": c.description,
                    "state": c.state,
                    "explicitly_closed": c.explicitly_closed,
                    "planned_hours": _f(c.planned_hours),
                    "actual_hours": _f(c.actual_hours),
                    "balance_hours": _f(c.balance_hours),
                    "considered_hours": _f(c.considered_hours),
                    "slow_progress_hours": _f(c.slow_progress_hours),
                }
                for c in self.codes
            ],
        }


def slow_progress_total(ledger: sequence.Ledger) -> Decimal:
    """Slow-progress hours across every touched code plus unplanned, as-of.

    Unlike the sequence totals (which label SP only on closed codes), the
    lead/lag deduction needs the SP on open codes too — the worked example
    deducts SP logged on the in-progress code. Legacy ``allocation == "SP"``
    full-line hours are already folded into ``CodeRow.slow_progress_hours``
    by the ledger.
    """
    total = Decimal(0)
    for row in ledger.codes:
        if row.state == sequence.NOT_STARTED:
            continue
        if row.slow_progress_hours is not None:
            total += _dec(row.slow_progress_hours) or Decimal(0)
    if ledger.unplanned is not None and ledger.unplanned.sp_hours is not None:
        total += _dec(ledger.unplanned.sp_hours) or Decimal(0)
    return rounded(total)


def compute_lead_lag(
    ledger: sequence.Ledger,
    *,
    origin: datetime | None,
    period_end: datetime | None,
) -> LeadLagReading:
    """Lead/lag for one report end, from its as-of ledger.

    ``ledger`` must already be as-of ``period_end`` (contributions and closes
    after the end excluded by the caller). ``origin`` is the stored milestone
    instant (naive WAT or aware UTC).
    """
    hours = actual_hours(origin, period_end)
    days = actual_days(origin, period_end)
    sp_total = slow_progress_total(ledger)
    logged = _dec(ledger.totals.actual_total)
    unplanned = _dec(ledger.unplanned.actual_hours) if ledger.unplanned is not None else None
    overrun = _dec(ledger.totals.planned_overrun_hours)
    legacy_variance = _dec(ledger.totals.realised_variance)
    unaccounted = (
        rounded(max(Decimal(0), hours - (logged or Decimal(0))))
        if hours is not None
        else None
    )

    codes: list[CodeLeadLag] = []
    planned_considered = Decimal(0)
    touched = False
    for row in ledger.codes:
        planned = _dec(row.planned_hours)
        actual = _dec(row.actual_hours)
        balance = _dec(row.balance_hours)
        sp = _dec(row.slow_progress_hours)
        explicitly_closed = (
            row.state == sequence.COMPLETE
            and row.closed_at is not None
            and row.close_source != sequence.CLOSE_SYSTEM_OVERRUN
        )
        if explicitly_closed:
            considered = planned if planned is not None else (actual or Decimal(0))
        elif row.state in (sequence.IN_PROGRESS, sequence.OVERRUN_OPEN) or row.state == sequence.COMPLETE:
            # A policy/system overrun close is not the user's explicit close.
            # Until a person closes the code, its contribution is only actual.
            considered = actual or Decimal(0)
        else:  # NOT_STARTED / SKIPPED
            considered = Decimal(0)
        if row.state != sequence.NOT_STARTED:
            planned_considered += considered
        if actual is not None and actual > 0:
            touched = True
        if explicitly_closed:
            touched = True
        codes.append(
            CodeLeadLag(
                item_id=row.item_id,
                sequence_no=row.sequence_no,
                description=row.description,
                state=row.state,
                explicitly_closed=explicitly_closed,
                planned_hours=planned,
                actual_hours=actual,
                balance_hours=balance,
                considered_hours=rounded(considered),
                slow_progress_hours=sp,
            )
        )

    planned_considered_r = rounded(planned_considered)
    # Slow progress is already inside actual time (label-only, never deducted twice).
    planned_adjusted = planned_considered_r
    if hours is None:
        origin_utc = origin_to_utc(origin)
        end_utc = _as_utc(period_end)
        invalid_basis = (
            "milestone origin is after report end"
            if origin_utc is not None and end_utc is not None and origin_utc > end_utc
            else "no milestone origin (enter it on the first report)"
        )
        return LeadLagReading(
            actual_hours=None,
            actual_days=None,
            logged_hours=logged,
            unaccounted_hours=None,
            unplanned_hours=unplanned,
            planned_overrun_hours=overrun,
            legacy_realised_variance_hours=legacy_variance,
            planned_considered=planned_considered_r,
            slow_progress_hours=sp_total,
            planned_adjusted=planned_adjusted,
            lead_hours=None,
            lead_days=None,
            comparison="on",
            basis=invalid_basis,
            codes=codes,
        )
    if not touched and planned_considered_r == 0 and sp_total == 0:
        # Nothing logged yet: the clock has run but there is no programme
        # work to compare. Lead/lag is unknown, not a lag of the whole clock.
        # (Unplanned-only work still touches via the unplanned row below.)
        if ledger.unplanned is None or not ledger.unplanned.actual_hours:
            return LeadLagReading(
                actual_hours=hours,
                actual_days=days,
                logged_hours=logged,
                unaccounted_hours=unaccounted,
                unplanned_hours=unplanned,
                planned_overrun_hours=overrun,
                legacy_realised_variance_hours=legacy_variance,
                planned_considered=planned_considered_r,
                slow_progress_hours=sp_total,
                planned_adjusted=planned_adjusted,
                lead_hours=None,
                lead_days=None,
                comparison="on",
                basis="no sequence work logged yet",
                codes=codes,
            )
    lead_hours = rounded(planned_adjusted - hours)
    lead_days = sequence.to_days(lead_hours)
    comparison = "ahead" if lead_hours > 0 else ("behind" if lead_hours < 0 else "on")
    return LeadLagReading(
        actual_hours=hours,
        actual_days=days,
        logged_hours=logged,
        unaccounted_hours=unaccounted,
        unplanned_hours=unplanned,
        planned_overrun_hours=overrun,
        legacy_realised_variance_hours=legacy_variance,
        planned_considered=planned_considered_r,
        slow_progress_hours=sp_total,
        planned_adjusted=planned_adjusted,
        lead_hours=lead_hours,
        lead_days=lead_days,
        comparison=comparison,
        basis=BASIS_LEAD_LAG,
        codes=codes,
    )


__all__ = [
    "BASIS_ACTUAL_DAYS",
    "BASIS_LEAD_LAG",
    "CodeLeadLag",
    "LeadLagReading",
    "actual_days",
    "actual_hours",
    "compute_lead_lag",
    "origin_to_utc",
    "slow_progress_total",
]
