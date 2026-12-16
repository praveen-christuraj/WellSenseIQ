"""Period and duration helpers — pure, testable."""

import itertools
from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

COMPLETENESS_TOLERANCE_MINUTES = 2
MAX_DAILY_HOURS = 24
MAX_PERIOD_MINUTES = 1440

#: The clock a printed daily report uses to close its day. 23:59 is one minute
#: short of midnight, and a log that reads ``00:00–23:59`` therefore sums to 1,439
#: minutes (23.983 h) instead of the 24 h the report itself claims. It is a
#: printing convention, never a missing minute.
PRINTED_CLOSE_HOUR = 23
PRINTED_CLOSE_MINUTE = 59

#: The span a printed ``00:00 → 23:59`` close actually stores: one minute short.
PRINTED_CLOSE_SHORT_MINUTES = PRINTED_CLOSE_HOUR * 60 + PRINTED_CLOSE_MINUTE

#: Stamped on a block whose printed close was read as the day boundary, so a
#: reader (and the next save) can tell a normalised clock from a typed one.
CLOCK_NORMALISED_23_59 = "23:59 read as 24:00"


def resolve_period(
    report_date: date, day_boundary_hour: int = 0, zone: str = "Africa/Lagos"
) -> tuple[datetime, datetime]:
    start = datetime.combine(report_date, time(day_boundary_hour), ZoneInfo(zone))
    return start.astimezone(UTC), (start + timedelta(days=1)).astimezone(UTC)


def _wall(clock: datetime) -> datetime:
    """The wall-clock reading of an instant, with no zone attached.

    A report prints clocks, never instants. Callers pass workspace-local clocks
    (the extraction adapters build them from the printed time; the save guard
    converts stored UTC instants into the workspace zone first), so every
    comparison below is a calendar-and-clock comparison, never an instant
    comparison across zones.
    """
    return clock.replace(tzinfo=None) if clock.tzinfo is not None else clock


def closes_printed_day(total_minutes: int, period_minutes: int = 1440) -> bool:
    """True when a day's log is the whole day **bar the one printed minute**.

    ``00:00–23:59`` sums to 1,439 minutes for a 1,440-minute day. That exact
    one-minute shortfall is the signature of the printing convention, so it is
    what licenses reading the close as the boundary. A log that is short by any
    other amount (a genuinely missing block) is left alone and reported as
    unaccounted time, and nothing is ever added to a log that is already whole.
    """
    return total_minutes == period_minutes - 1


def printed_close_as_boundary(
    started_at: datetime, ended_at: datetime, *, period_end: datetime | None = None
) -> bool:
    """True when ``started_at → ended_at`` ends on a printed 23:59 close.

    The block-level shape only: the end clock is exactly **23:59:00**, the start
    is strictly earlier and on the same calendar day, and — when the report's
    period is known — the normalised end lands exactly on that period's close.
    Lengthening a block is never decided here: the caller first proves the *day*
    is the printed one minute short (:func:`closes_printed_day`), so a genuine
    ``19:30 → 23:59`` block in a complete day is never touched. The legitimate
    next-day spill (``23:59 → 06:00``) has 23:59 as its *start* and fails the
    first test.
    """
    start, end = _wall(started_at), _wall(ended_at)
    if (end.hour, end.minute, end.second) != (PRINTED_CLOSE_HOUR, PRINTED_CLOSE_MINUTE, 0):
        return False
    if end <= start or end.date() != start.date():
        return False
    if period_end is not None and end + timedelta(minutes=1) != _wall(period_end):
        return False
    return True


def normalise_end_clock(
    started_at: datetime, ended_at: datetime, *, period_end: datetime | None = None
) -> tuple[datetime, bool]:
    """Read a printed 23:59 close as the next-day 00:00 boundary.

    Returns ``(ended_at, changed)``. The caller only reaches here once it has
    proved the day is the printed one minute short, so the day becomes exactly
    24.000 h — the DDR closes at its own midnight, not a minute before it. A
    ``23:59 → 23:59`` identical-clock row is not a close at all (no duration);
    the adapter turns that printed last minute into a one-minute block on its
    own, and a ``23:59 → 06:00`` spill is a legitimate next-day block. The
    returned instant keeps the input's zone: only the clock moves, by the one
    printed minute that was standing in for midnight.
    """
    if not printed_close_as_boundary(started_at, ended_at, period_end=period_end):
        return ended_at, False
    return ended_at + timedelta(minutes=1), True


def utc(value: datetime) -> datetime:
    # SQLite returns stored UTC instants without their offset.
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


def duration_minutes(started_at: datetime, ended_at: datetime) -> int:
    """Minutes between two UTC instants, rounded."""
    delta = ended_at - started_at
    return round(delta.total_seconds() / 60)


def completeness_check(
    sum_minutes: int, period_minutes: int, tolerance: int = COMPLETENESS_TOLERANCE_MINUTES
) -> tuple[bool, int]:
    """Return ``(is_complete, balance_minutes)``.

    Over-logging above ``period_minutes`` (or above ``MAX_PERIOD_MINUTES``) is
    **never** absorbed by tolerance: ``completeness_tolerance_minutes`` only
    permits a small shortfall beneath ``period_minutes``.
    """
    if sum_minutes > period_minutes or sum_minutes > MAX_PERIOD_MINUTES:
        return False, period_minutes - sum_minutes  # negative = over-logged
    diff = period_minutes - sum_minutes
    if diff <= tolerance:
        return True, 0
    return False, diff


def has_overlap(blocks: list[tuple[datetime, datetime]]) -> tuple[bool, int | None, int | None]:
    """Check for overlaps in sorted blocks. Return (has_overlap, idx_a, idx_b)."""
    sorted_blocks = sorted(enumerate(blocks), key=lambda x: x[1][0])
    for (idx_a, (s_a, e_a)), (idx_b, (s_b, e_b)) in itertools.pairwise(sorted_blocks):
        if s_b < e_a:
            return True, idx_a, idx_b
    return False, None, None
