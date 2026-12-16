"""Single authoritative time-accounting and rounding engine for Well Operations.

Pure, deterministic, and independent of the database and the Costing module.
All durations start as exact integer minutes. Derived hours (``minutes / 60``),
days (``minutes / 1440``), and percentages are computed using exact integer or
:class:`decimal.Decimal` arithmetic with ``ROUND_HALF_UP`` matching
``app.core.precision``.

Two independent classification axes are tracked without mixing them:

* **Activity type** (``classification``): ``Planned`` | ``UPA`` | ``NPT``.
* **Allocation** (``allocation``): ``PT`` | ``UPA`` | ``NPT``.
  Legacy rows stored with ``allocation == "SP"`` are folded into ``PT`` so the
  three allocation buckets strictly partition ``logged_minutes``, while also being
  tracked in ``legacy_sp_minutes``.
* **Slow progress (SP)** is a **non-additive subset of PT**: it labels productive
  hours that progressed more slowly than expected and is never added to logged
  time or deducted a second time from schedule variance.

Display breakdowns use exact largest-remainder (Hamilton) allocation so each
row's printed buckets reconcile to the row's independently rounded total.
Deterministic tie-break order:

    1. largest exact fractional remainder
    2. largest raw minute count
    3. canonical bucket order (``Planned/PT``, ``UPA``, ``NPT`` — or input order)
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal
from typing import Any, Iterable, Sequence
from zoneinfo import ZoneInfo

from app.core.precision import DECIMAL_QUANT, rounded
from app.domain.operations.durations import resolve_period, utc

MINUTES_PER_HOUR = 60
MINUTES_PER_DAY = 1440
MAX_DAILY_HOURS = 24
MAX_PERIOD_MINUTES = 1440

CONFIRMED_STATUSES: tuple[str, ...] = ("submitted", "approved")
DRAFT_STATUSES: tuple[str, ...] = ("draft", "in_review")

ACTIVITY_BUCKETS: tuple[str, ...] = ("Planned", "UPA", "NPT")
ALLOCATION_BUCKETS: tuple[str, ...] = ("PT", "UPA", "NPT")


def report_included_statuses(include_drafts: bool) -> tuple[str, ...]:
    """Statuses included in an aggregated operations read.

    ``rejected`` reports are excluded from both confirmed and draft-inclusive
    totals and are reported separately.
    """
    return (*CONFIRMED_STATUSES, *DRAFT_STATUSES) if include_drafts else CONFIRMED_STATUSES


def _quant(places: int) -> Decimal:
    return DECIMAL_QUANT if places == 3 else Decimal(10) ** (-places)


def hours_decimal(minutes: int | Decimal) -> Decimal:
    """Convert minutes to hours at 3 decimal places using ``ROUND_HALF_UP``."""
    return rounded(Decimal(minutes) / Decimal(MINUTES_PER_HOUR))


def days_decimal(minutes: int | Decimal) -> Decimal:
    """Convert minutes to days (24 h) at 3 decimal places using ``ROUND_HALF_UP``."""
    return rounded(Decimal(minutes) / Decimal(MINUTES_PER_DAY))


def pct_decimal(part: int | Decimal, whole: int | Decimal, places: int = 2) -> Decimal:
    """Percentage ``part / whole * 100`` using ``ROUND_HALF_UP``, or ``0`` when empty."""
    whole_d = Decimal(whole)
    if whole_d <= 0:
        return Decimal(0).quantize(_quant(places))
    return (Decimal(part) * Decimal(100) / whole_d).quantize(_quant(places), rounding=ROUND_HALF_UP)


def round_num(value: Decimal | int | float | None, places: int = 3) -> float | None:
    """Round a scalar with ``ROUND_HALF_UP`` and convert at the JSON boundary."""
    if value is None:
        return None
    dec = value if isinstance(value, Decimal) else Decimal(str(value))
    return float(dec.quantize(_quant(places), rounding=ROUND_HALF_UP))


def hours_float(minutes: int | Decimal) -> float:
    return float(hours_decimal(minutes))


def days_float(minutes: int | Decimal) -> float:
    return float(days_decimal(minutes))


def pct_float(part: int | Decimal, whole: int | Decimal, places: int = 2) -> float:
    return float(pct_decimal(part, whole, places=places))


def slow_progress_minutes_from_hours(
    hours: Decimal | int | float | str | None,
    *,
    strict: bool = False,
) -> int:
    """Translate ``slow_progress_hours`` into exact integer minutes.

    Every integer minute maps to a unique 3-decimal-place hour value because
    ``1 / 60 ≈ 0.0167 > 0.001``. When ``strict=True``, a value is accepted if
    and only if it is non-negative and matches the 3-decimal-place hour form of
    its nearest whole minute (so ``0.500 h → 30 min`` and ``0.333 h → 20 min``
    pass, whereas ``0.123 h`` is rejected).
    """
    if hours is None or hours == "":
        return 0
    dec = hours if isinstance(hours, Decimal) else Decimal(str(hours))
    if dec < 0:
        raise ValueError("Slow progress cannot be negative.")
    if dec == 0:
        return 0
    exact_minutes = dec * Decimal(MINUTES_PER_HOUR)
    whole_minutes = int(exact_minutes.to_integral_value(rounding=ROUND_HALF_UP))
    if strict:
        dec_q = rounded(dec)
        if dec != dec_q or hours_decimal(whole_minutes) != dec_q:
            raise ValueError(
                f"Slow progress ({dec} h) must represent an exact whole number of minutes "
                f"(nearest: {whole_minutes} min = {hours_decimal(whole_minutes)} h)."
            )
    return whole_minutes


def resolve_slow_progress_minutes(
    *,
    minutes: int | None = None,
    hours: Decimal | int | float | str | None = None,
    strict: bool = True,
) -> tuple[int, Decimal]:
    """Validate and return ``(slow_progress_minutes, slow_progress_hours)``."""
    if minutes is not None:
        if minutes < 0:
            raise ValueError("Slow progress cannot be negative.")
        if hours is not None and hours != "":
            from_hours = slow_progress_minutes_from_hours(hours, strict=strict)
            if from_hours != minutes:
                raise ValueError(
                    f"Slow progress mismatch: {minutes} min does not match {hours} h."
                )
        return int(minutes), hours_decimal(minutes)
    resolved = slow_progress_minutes_from_hours(hours, strict=strict)
    return resolved, hours_decimal(resolved)


def block_sp_minutes(block: Any) -> int:
    """Return a block's non-additive slow-progress minutes."""
    duration = max(0, int(getattr(block, "duration_minutes", 0) or 0))
    allocation = getattr(block, "allocation", "PT") or "PT"
    if allocation == "SP":
        return duration
    stored_min = getattr(block, "slow_progress_minutes", None)
    stored_hrs = getattr(block, "slow_progress_hours", None)
    if stored_min is not None and (stored_min > 0 or not (stored_hrs or 0)):
        return max(0, int(stored_min))
    return slow_progress_minutes_from_hours(stored_hrs, strict=False)


def is_npt_activity(block: Any) -> bool:
    return (getattr(block, "classification", "") or "") == "NPT"


def is_upa_activity(block: Any) -> bool:
    return (getattr(block, "classification", "") or "") == "UPA"


def is_npt_allocation(block: Any) -> bool:
    return (getattr(block, "allocation", "") or "") == "NPT"


def is_upa_allocation(block: Any) -> bool:
    return (getattr(block, "allocation", "") or "") == "UPA"


def is_npt_either(block: Any) -> bool:
    return is_npt_activity(block) or is_npt_allocation(block)


def pairing_problem(classification: str, allocation: str) -> str:
    """Mirror ``frontend/src/components/operations/codeCriteria.ts`` on the server.

    Rejects contradictory activity-type vs. allocation pairings while keeping
    the two axes separate (e.g. ``UPA`` activity with ``NPT`` allocation or
    ``Planned`` activity with ``UPA`` allocation remains allowed where needed).
    """
    if allocation == "NPT" and classification == "Planned":
        return "NPT allocation requires an NPT Activity."
    if classification == "NPT" and allocation == "PT":
        return "An NPT Activity cannot be paired with PT allocation."
    return ""


def reconcile_largest_remainder(
    values: Sequence[tuple[str, int]],
    divisor: int,
    *,
    places: int = 3,
    target_units: int | None = None,
    canonical_order: Sequence[str] = (),
) -> dict[str, Decimal]:
    """Allocate rounded display units via exact integer Hamilton method.

    Uses ``divmod`` on exact integer numerators so repeating fractions (such as
    ``1/3`` or ``1/6``) cannot suffer floating-point or decimal-truncation drift.
    Tie-break: ``(remainder DESC, raw_minutes DESC, canonical_rank ASC)``.
    """
    if divisor <= 0:
        raise ValueError("divisor must be positive")
    scale = 10**places
    quant = Decimal(scale)
    if not values:
        return {}
    clean = [(key, max(0, int(raw))) for key, raw in values]
    total_raw = sum(raw for _, raw in clean)
    if total_raw == 0:
        zero = Decimal(0).quantize(_quant(places))
        return {key: zero for key, _ in clean}

    if target_units is None:
        # Exact ROUND_HALF_UP of (total_raw * scale) / divisor.
        q_tot, r_tot = divmod(total_raw * scale, divisor)
        target_units = q_tot + (1 if r_tot * 2 >= divisor else 0)

    rank_map = {key: idx for idx, key in enumerate(canonical_order)}
    floors: list[int] = []
    remainders: list[int] = []
    for _, raw in clean:
        q, r = divmod(raw * scale, divisor)
        floors.append(q)
        remainders.append(r)

    delta = target_units - sum(floors)
    indices = list(range(len(clean)))
    if delta > 0:
        indices.sort(
            key=lambda i: (
                -remainders[i],
                -clean[i][1],
                rank_map.get(clean[i][0], len(rank_map) + i),
            )
        )
        for i in indices[:delta]:
            floors[i] += 1
    elif delta < 0:
        indices.sort(
            key=lambda i: (
                remainders[i],
                clean[i][1],
                -rank_map.get(clean[i][0], len(rank_map) + i),
            )
        )
        remaining = -delta
        for i in indices:
            if remaining == 0:
                break
            if floors[i] > 0:
                floors[i] -= 1
                remaining -= 1

    return {clean[i][0]: (Decimal(floors[i]) / quant).quantize(_quant(places)) for i in range(len(clean))}


def reconcile_days(
    buckets: dict[str, int],
    keys: Sequence[str],
    *,
    total_minutes: int | None = None,
    target_total_days: Decimal | None = None,
) -> tuple[Decimal, dict[str, Decimal]]:
    """Return ``(total_days, reconciled_bucket_days)`` at 3 decimal places."""
    if target_total_days is not None:
        tot_days = rounded(target_total_days)
    else:
        tot = sum(int(buckets.get(k, 0)) for k in keys) if total_minutes is None else int(total_minutes)
        tot_days = days_decimal(tot)
    target_units = int((tot_days * Decimal(1000)).to_integral_value(rounding=ROUND_HALF_UP))
    reconciled = reconcile_largest_remainder(
        [(k, int(buckets.get(k, 0))) for k in keys],
        MINUTES_PER_DAY,
        places=3,
        target_units=target_units,
        canonical_order=keys,
    )
    return tot_days, reconciled


def reconcile_hours(
    buckets: dict[str, int],
    keys: Sequence[str],
    *,
    total_minutes: int | None = None,
    target_total_hours: Decimal | None = None,
) -> tuple[Decimal, dict[str, Decimal]]:
    """Return ``(total_hours, reconciled_bucket_hours)`` at 3 decimal places."""
    if target_total_hours is not None:
        tot_hours = rounded(target_total_hours)
    else:
        tot = sum(int(buckets.get(k, 0)) for k in keys) if total_minutes is None else int(total_minutes)
        tot_hours = hours_decimal(tot)
    target_units = int((tot_hours * Decimal(1000)).to_integral_value(rounding=ROUND_HALF_UP))
    reconciled = reconcile_largest_remainder(
        [(k, int(buckets.get(k, 0))) for k in keys],
        MINUTES_PER_HOUR,
        places=3,
        target_units=target_units,
        canonical_order=keys,
    )
    return tot_hours, reconciled


def reconcile_pcts(
    buckets: dict[str, int],
    keys: Sequence[str],
    *,
    places: int = 2,
) -> dict[str, Decimal]:
    """Return bucket percentages summing exactly to ``100`` (or all ``0`` when empty)."""
    tot = sum(max(0, int(buckets.get(k, 0))) for k in keys)
    if tot == 0:
        zero = Decimal(0).quantize(_quant(places))
        return {k: zero for k in keys}
    scaled = reconcile_largest_remainder(
        [(k, int(buckets.get(k, 0))) for k in keys],
        tot,
        places=places + 2,
        target_units=10 ** (places + 2),
        canonical_order=keys,
    )
    return {k: (val * Decimal(100)).quantize(_quant(places)) for k, val in scaled.items()}


def day_unit_label(well_count: int, scope_count: int = 1) -> str:
    """Explicit day-unit label so multi-well/multi-scope sums never read as calendar days."""
    if well_count > 1:
        return "well-days"
    if scope_count > 1:
        return "well-scope-days"
    return "days"


def hour_unit_label(well_count: int, scope_count: int = 1) -> str:
    if well_count > 1:
        return "well-hours"
    if scope_count > 1:
        return "well-scope-hours"
    return "hours"


@dataclass
class TimeBreakdown:
    """Exact integer-minute accumulator across both classification and allocation."""

    logged_minutes: int = 0
    # Activity type axis (sums to logged_minutes)
    planned_minutes: int = 0
    upa_minutes: int = 0
    npt_minutes: int = 0
    # Allocation axis (pt_minutes + alloc_upa_minutes + alloc_npt_minutes == logged_minutes)
    pt_minutes: int = 0
    alloc_upa_minutes: int = 0
    alloc_npt_minutes: int = 0
    # Legacy full-line SP rows (already included in pt_minutes)
    legacy_sp_minutes: int = 0
    # Non-additive subset of PT (legacy_sp_minutes + overlay slow_progress_minutes)
    sp_minutes: int = 0
    # Productivity axis
    productive_minutes: int = 0
    # Period balance (optional)
    unaccounted_minutes: int = 0

    @property
    def nonproductive_minutes(self) -> int:
        return max(0, self.logged_minutes - self.productive_minutes)

    @property
    def activity_map(self) -> dict[str, int]:
        return {
            "Planned": self.planned_minutes,
            "UPA": self.upa_minutes,
            "NPT": self.npt_minutes,
        }

    @property
    def allocation_map(self) -> dict[str, int]:
        return {
            "PT": self.pt_minutes,
            "UPA": self.alloc_upa_minutes,
            "NPT": self.alloc_npt_minutes,
        }

    def add_block(self, block: Any) -> None:
        minutes = max(0, int(getattr(block, "duration_minutes", 0) or 0))
        self.logged_minutes += minutes

        cls = getattr(block, "classification", "Planned") or "Planned"
        if cls == "NPT":
            self.npt_minutes += minutes
        elif cls == "UPA":
            self.upa_minutes += minutes
        else:
            self.planned_minutes += minutes

        alloc = getattr(block, "allocation", "PT") or "PT"
        if alloc == "NPT":
            self.alloc_npt_minutes += minutes
        elif alloc == "UPA":
            self.alloc_upa_minutes += minutes
        elif alloc == "SP":
            # Legacy full-line SP folds into PT so allocation partitions the day,
            # while remaining separately visible as legacy_sp_minutes and sp_minutes.
            self.pt_minutes += minutes
            self.legacy_sp_minutes += minutes
        else:
            self.pt_minutes += minutes

        self.sp_minutes += block_sp_minutes(block)

        if bool(getattr(block, "is_productive", True)):
            self.productive_minutes += minutes

    def merge(self, other: "TimeBreakdown") -> None:
        self.logged_minutes += other.logged_minutes
        self.planned_minutes += other.planned_minutes
        self.upa_minutes += other.upa_minutes
        self.npt_minutes += other.npt_minutes
        self.pt_minutes += other.pt_minutes
        self.alloc_upa_minutes += other.alloc_upa_minutes
        self.alloc_npt_minutes += other.alloc_npt_minutes
        self.legacy_sp_minutes += other.legacy_sp_minutes
        self.sp_minutes += other.sp_minutes
        self.productive_minutes += other.productive_minutes
        self.unaccounted_minutes += other.unaccounted_minutes

    def activity_days_reconciled(self) -> tuple[Decimal, dict[str, Decimal]]:
        return reconcile_days(self.activity_map, ACTIVITY_BUCKETS, total_minutes=self.logged_minutes)

    def allocation_days_reconciled(self) -> tuple[Decimal, dict[str, Decimal]]:
        return reconcile_days(self.allocation_map, ALLOCATION_BUCKETS, total_minutes=self.logged_minutes)

    def activity_hours_reconciled(self) -> tuple[Decimal, dict[str, Decimal]]:
        return reconcile_hours(self.activity_map, ACTIVITY_BUCKETS, total_minutes=self.logged_minutes)

    def allocation_hours_reconciled(self) -> tuple[Decimal, dict[str, Decimal]]:
        return reconcile_hours(self.allocation_map, ALLOCATION_BUCKETS, total_minutes=self.logged_minutes)

    def activity_pcts(self, *, places: int = 2) -> dict[str, Decimal]:
        return reconcile_pcts(self.activity_map, ACTIVITY_BUCKETS, places=places)

    def allocation_pcts(self, *, places: int = 2) -> dict[str, Decimal]:
        return reconcile_pcts(self.allocation_map, ALLOCATION_BUCKETS, places=places)


def summarise_blocks(blocks: Iterable[Any], *, unaccounted_minutes: int = 0) -> TimeBreakdown:
    """Build a :class:`TimeBreakdown` from an iterable of activity blocks."""
    tb = TimeBreakdown(unaccounted_minutes=max(0, int(unaccounted_minutes or 0)))
    for block in blocks:
        tb.add_block(block)
    return tb


def operating_date_for(instant_utc: datetime, day_boundary_hour: int = 0, zone_name: str = "Africa/Lagos") -> date:
    """Return the workspace operating date owning ``instant_utc``."""
    local = utc(instant_utc).astimezone(ZoneInfo(zone_name))
    if local.hour < day_boundary_hour:
        return local.date() - timedelta(days=1)
    return local.date()


def split_interval_across_boundaries(
    start_utc: datetime,
    end_utc: datetime,
    day_boundary_hour: int = 0,
    zone_name: str = "Africa/Lagos",
) -> list[tuple[date, datetime, datetime]]:
    """Split ``[start_utc, end_utc)`` at each workspace operating-day boundary.

    Returns ``[(operating_date, slice_start_utc, slice_end_utc), ...]`` covering
    the exact original span without loss or overlap.
    """
    start_u = utc(start_utc)
    end_u = utc(end_utc)
    if end_u <= start_u:
        return []
    op_date = operating_date_for(start_u, day_boundary_hour, zone_name)
    cursor = start_u
    slices: list[tuple[date, datetime, datetime]] = []
    for _ in range(366):
        if cursor >= end_u:
            break
        _, boundary_end_u = resolve_period(op_date, day_boundary_hour, zone_name)
        if boundary_end_u <= cursor:
            op_date += timedelta(days=1)
            continue
        seg_end = min(end_u, boundary_end_u)
        slices.append((op_date, cursor, seg_end))
        cursor = seg_end
        op_date += timedelta(days=1)
    else:
        raise ValueError("Interval spans more than 366 operating days and cannot be split.")
    return slices


def exact_interval_minutes(start_utc: datetime, end_utc: datetime) -> int:
    """Return exact whole minutes between two instants, using ``ROUND_HALF_UP``."""
    delta_seconds = (utc(end_utc) - utc(start_utc)).total_seconds()
    return int((Decimal(str(delta_seconds)) / Decimal(60)).to_integral_value(rounding=ROUND_HALF_UP))
