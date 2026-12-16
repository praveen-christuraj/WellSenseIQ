"""One schedule position, computed once, named everywhere.

WellSenseIQ answers two different schedule questions and the product must never
print them as the same number:

* **Schedule position** — *where is the well against the programme today?*
  Planned cumulative days at the confirmed checkpoint, minus the days actually
  elapsed. Positive = **lead**, negative = lag. This module owns that figure.
* **Sequence outcome** — *did the work we finished take the hours allowed?*
  Planned hours − confirmed hours per sequence code, ÷ 24. It belongs to
  ``sequence.build_ledger`` and is printed beside the position, never blended
  into it.

The position is deliberately one readable computation:

    position = effective planned cum days at the checkpoint − elapsed days

with three inputs that each have one honest source:

* the **curve** — ``sequence.effective_cum_days``, so an activity that was
  skipped stops counting and a saving reaches the schedule exactly once without
  rewriting the saved baseline;
* the **checkpoint** — the activity the well has actually finished, found in a
  stated order of fallbacks (:func:`checkpoint`);
* the **elapsed days** — actual days from the milestone origin, otherwise
  programme start, otherwise the first submitted period (:func:`elapsed_from`).

The sign convention is delegated to ``metrics.lag_days`` so this module cannot
drift from the rest of the product. Nothing here touches the database, the
request, or the clock: callers pass what they have, and the reading says what
basis it used in words a reader can check.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal

from app.core.precision import rounded
from app.domain.operations import sequence
from app.domain.operations.durations import utc
from app.domain.operations.metrics import lag_days

SECONDS_PER_DAY = Decimal(86400)

# The basis strings are user-facing prose: they are printed on the summary page,
# in the PDFs and beside the KPI, so they say what was measured, not how.
BASIS_ACTUAL_DAYS = "actual days from milestone"
BASIS_PROGRAMME_START = "programme start"
BASIS_FIRST_REPORT = "first submitted period"

CHECKPOINT_CONFIRMED = "the report's confirmed programme checkpoint"
CHECKPOINT_LEDGER = "the deepest closed sequence code"
CHECKPOINT_NONE = "no confirmed checkpoint"


def elapsed_from(
    *,
    planned_start_at: datetime | None,
    scope: str | None = None,
    first_period_start: datetime | None = None,
    as_of: datetime | None = None,
    origin_at: datetime | None = None,
) -> tuple[Decimal | None, str]:
    """Days elapsed in the well, and the basis that produced them.

    The order is deliberate and is the whole of the "actual days" figure:

    1. **actual days from milestone** — the milestone origin instant
       (``Well.{scope}_spud_at``) to the report end. This is the only
       computed basis; DFS is never typed.
    2. **programme start** — when the saved baseline carries a planned start, that
       is the datum every planned cumulative day is measured from;
    3. **first submitted period** — the last resort, and it is *labelled as a
       relative datum*: it cannot establish a position on its own, so callers that
       need a programme-anchored position must not silently use it.

    Printed DFS is validation-only and is never an elapsed-time basis.

    Returns ``(None, "")`` when no basis exists: an unknown position is unknown,
    never zero.
    """
    if origin_at is not None and as_of is not None:
        from app.domain.operations.milestone import actual_days as _actual_days, origin_to_utc

        days = _actual_days(origin_at, as_of)
        if days is not None:
            return days, BASIS_ACTUAL_DAYS
        # An authoritative milestone after this report end is a data finding,
        # not permission to silently fall back to programme start / first report.
        if origin_to_utc(origin_at) > utc(as_of):
            return None, BASIS_ACTUAL_DAYS
    if planned_start_at is not None and as_of is not None:
        seconds = Decimal(str((utc(as_of) - utc(planned_start_at)).total_seconds()))
        if seconds >= 0:
            return rounded(seconds / SECONDS_PER_DAY), BASIS_PROGRAMME_START
    if first_period_start is not None and as_of is not None:
        seconds = Decimal(str((utc(as_of) - utc(first_period_start)).total_seconds()))
        if seconds >= 0:
            return rounded(seconds / SECONDS_PER_DAY), BASIS_FIRST_REPORT
    return None, ""


def checkpoint(
    rows: list[sequence.PlanRow],
    *,
    confirmed_item_id: str | None = None,
    ledger: sequence.Ledger | None = None,
    as_of: datetime | None = None,
    confirmed_report_id: str | None = None,
) -> tuple[str | None, str]:
    """The programme activity the well has finished, and how it was found.

    1. the **report's own checkpoint** (``completed_plan_item_id``) — the engineer
       said so, so nothing is inferred;
    2. otherwise the **deepest closed sequence code**: among the ledger's codes
       whose state is ``complete`` (or closed with a recorded actual), the one
       furthest along the saved sequence;
    3. otherwise **none**: the reading is then unknown and says why, because a
       depth-based guess would be a different question from "what did we finish".

    A confirmed checkpoint need not carry a depth; the position is measured on
    the planned-day curve, not on depth.
    """
    by_item = {row.item_id: row for row in rows}
    confirmed = by_item.get(confirmed_item_id) if confirmed_item_id else None
    if ledger is not None:
        finished = {
            code.item_id
            for code in ledger.codes
            if code.item_id in by_item
            and not by_item[code.item_id].skipped
            and code.closed_at is not None
            and (
                as_of is None or utc(code.closed_at) <= utc(as_of)
                # An automatic overrun closes *when the report is submitted*,
                # later than its period end. Count it on its own report, never on
                # earlier historical days or a different report's day.
                or (confirmed_report_id is not None
                    and code.close_source == sequence.CLOSE_SYSTEM_OVERRUN
                    and (
                        getattr(code, "closed_by_report_id", None) == confirmed_report_id
                        or f"(report {confirmed_report_id})" in (code.close_note or "")
                    ))
            )
        }
        ordered = sorted(
            (code for code in ledger.codes if code.item_id in finished),
            key=lambda code: (code.sequence_no, code.item_id),
        )
        if ordered and (confirmed is None or ordered[-1].sequence_no > confirmed.sequence_no):
            return ordered[-1].item_id, CHECKPOINT_LEDGER
    if confirmed is not None:
        return confirmed.item_id, CHECKPOINT_CONFIRMED
    return None, CHECKPOINT_NONE


@dataclass(frozen=True)
class ScheduleReading:
    """One answer to "where is the well against the programme".

    ``days`` is the position in days: **positive is a lead**, negative is a lag,
    ``None`` is unknown. ``basis`` and ``checkpoint_basis`` name the two choices
    that produced it, so every surface can print the same sentence. ``planned_days``
    and ``elapsed_days`` are kept so a reader can re-do the subtraction.
    """

    days: Decimal | None
    basis: str = ""
    checkpoint_item_id: str | None = None
    checkpoint_basis: str = ""
    planned_days: Decimal | None = None
    elapsed_days: Decimal | None = None

    @property
    def known(self) -> bool:
        return self.days is not None

    @property
    def lead(self) -> bool:
        return self.days is not None and self.days > 0

    @property
    def lag(self) -> bool:
        return self.days is not None and self.days < 0

    @property
    def sentence(self) -> str:
        """The one-line, plain-language reading used on pages and in PDFs."""
        if self.days is None:
            reason = self.basis or "no basis for a position yet"
            return f"Schedule position unknown: {reason}."
        days = self.days
        if days == 0:
            claim = "on programme"
        elif days > 0:
            claim = f"{_plain(days)} day{'' if days == 1 else 's'} ahead of the programme"
        else:
            claim = f"{_plain(-days)} day{'' if -days == 1 else 's'} behind the programme"
        where = f" ({self.basis})" if self.basis else ""
        return f"Schedule position: {claim}{where}."

    @property
    def short(self) -> str:
        """Compact form for a KPI caption: ``+2.4 d lead`` / ``1.1 d lag``."""
        if self.days is None:
            return ""
        days = self.days
        if days == 0:
            return "on programme"
        return f"{_plain(abs(days))} d {'lead' if days > 0 else 'lag'}"

    @property
    def label(self) -> str:
        if self.days is None:
            return "Schedule position"
        if self.days == 0:
            return "On programme"
        return f"{_plain(abs(self.days))} d {'ahead' if self.days > 0 else 'behind'}"

    def as_dict(self) -> dict:
        """The API shape: additive keys onto existing payloads."""
        return {
            "schedule_position_days": _float(self.days),
            "schedule_position_basis": self.basis,
            "schedule_position_source": self.checkpoint_basis,
            "schedule_position_planned_days": _float(self.planned_days),
            "schedule_position_elapsed_days": _float(self.elapsed_days),
            "schedule_position_label": self.label,
            "schedule_position_sentence": self.sentence,
        }


def _plain(value: Decimal) -> str:
    """A decimal readers recognise: 2.5 stays 2.5, 2.0 becomes 2."""
    normalised = value.normalize()
    text = format(normalised, "f")
    return text.rstrip("0").rstrip(".") if "." in text else text


def _float(value: Decimal | None) -> float | None:
    return None if value is None else float(value)


def position(
    rows: list[sequence.PlanRow],
    *,
    checkpoint_item_id: str | None,
    elapsed_days: Decimal | None,
    checkpoint_basis: str = "",
    elapsed_basis: str = "",
    confirmed_item_id: str | None = None,
    ledger: sequence.Ledger | None = None,
    planned_at_depth: Decimal | None = None,
    as_of: datetime | None = None,
    confirmed_report_id: str | None = None,
) -> ScheduleReading:
    """Build the reading from the programme rows and what the caller knows.

    ``checkpoint_item_id`` may be ``None``: the checkpoint is then resolved from
    the ledger's closed codes (:func:`checkpoint`), and if that finds nothing the
    reading is unknown and says so. The curve is always the effective one, so a
    skipped activity never leaves planned days on the programme.
    """
    basis_parts: list[str] = []
    resolved, chosen_by = checkpoint(
        rows, confirmed_item_id=confirmed_item_id or checkpoint_item_id,
        ledger=ledger, as_of=as_of, confirmed_report_id=confirmed_report_id,
    )
    if checkpoint_basis and resolved == (confirmed_item_id or checkpoint_item_id):
        chosen_by = checkpoint_basis
    if resolved is None and planned_at_depth is not None:
        chosen_by = "planned days interpolated at measured depth"
    if resolved is None and planned_at_depth is None:
        reason = "no confirmed programme checkpoint"
        if elapsed_basis:
            reason = f"{reason}; elapsed measured from {elapsed_basis}"
        return ScheduleReading(
            days=None,
            basis=reason,
            checkpoint_basis=chosen_by or CHECKPOINT_NONE,
            elapsed_days=elapsed_days,
        )
    if elapsed_days is None:
        return ScheduleReading(
            days=None,
            basis="no elapsed-days basis (set a programme start or report drilling days)",
            checkpoint_item_id=resolved,
            checkpoint_basis=chosen_by,
            elapsed_days=None,
        )
    planned = planned_at_depth if resolved is None else sequence.effective_cum_days(rows).get(resolved)
    if planned is None:
        return ScheduleReading(
            days=None,
            basis="the checkpoint carries no planned days on the programme",
            checkpoint_item_id=resolved,
            checkpoint_basis=chosen_by,
            elapsed_days=elapsed_days,
        )
    days = lag_days(Decimal(str(elapsed_days)), Decimal(str(planned)))
    if elapsed_basis:
        basis_parts.append(f"elapsed from {elapsed_basis}")
    if chosen_by:
        basis_parts.append(chosen_by)
    return ScheduleReading(
        days=days,
        basis=" · ".join(basis_parts),
        checkpoint_item_id=resolved,
        checkpoint_basis=chosen_by,
        planned_days=planned,
        elapsed_days=elapsed_days,
    )


__all__ = [
    "BASIS_ACTUAL_DAYS",
    "BASIS_FIRST_REPORT",
    "BASIS_PROGRAMME_START",
    "CHECKPOINT_CONFIRMED",
    "CHECKPOINT_LEDGER",
    "CHECKPOINT_NONE",
    "ScheduleReading",
    "checkpoint",
    "elapsed_from",
    "position",
]
