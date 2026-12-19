"""Standardized engineering unit helpers for WellSenseIQ.

Conversion contract (Revision 2, section 4.6)
--------------------------------------------
The international foot is exactly ``0.3048`` metres.  **New** engineering
calculations convert with that exact factor using decimal arithmetic::

    metres = feet * 0.3048

An entered metre value is already canonical; the reverse conversion for input
convenience is ``metres / 0.3048`` directly — never a rounded inverse and never
a round trip.  This supersedes the legacy ``feet / 3.281`` approximation for
new results.

Three tiers, used deliberately:

* ``feet_to_meters_exact`` / ``meters_to_feet_exact`` — full-precision
  conversion for engineering maths, aggregation and validation.  No display
  rounding happens before a result boundary.
* ``depth_to_meters`` — converts exactly, then rounds once at the result
  boundary to the repository's three-place presentation/stored precision
  (existing output compatibility).
* ``legacy_depth_to_meters`` — reproduces historical as-issued values under
  the old ``feet / 3.281`` convention (section 9.4).  Never use it for a new
  calculation; stored metre snapshots are never re-converted on read.

Conversion version labels travel with converted values so a report can state
which contract produced a figure.
"""

from __future__ import annotations

from decimal import Decimal, ROUND_HALF_UP

from app.core.precision import DECIMAL_QUANT

# Exact international foot (Revision 2 contract for new calculations).
FEET_TO_METERS = Decimal("0.3048")
METERS_TO_FEET = Decimal(1) / FEET_TO_METERS  # 3.280839895013123…
CONVERSION_VERSION = "intl-ft-0.3048"

# Kept for call sites that still import the historical name; the value is the
# exact factor now (new calculations only).
FEET_PER_METER = FEET_TO_METERS

# Legacy approximation kept only to reproduce values issued under the old
# convention (section 9.4: never rewrite an issued result).
LEGACY_FEET_PER_METER = Decimal("3.281")
LEGACY_CONVERSION_VERSION = "legacy-ft-3.281"

DEPTH_QUANT = DECIMAL_QUANT
# Storage precision for new engineering values: accepted input scale plus four
# fractional places (section 4.6.2), before any display rounding.
DEPTH_STORE_QUANT = Decimal("0.00000001")
VALID_DEPTH_UNITS = ("m", "ft")


def normalize_depth_unit(unit: str | None) -> str:
    """Normalize any human depth unit string to ``'m'`` or ``'ft'``."""
    cleaned = (unit or "m").strip().lower()
    if cleaned in ("ft", "feet", "foot", "'"):
        return "ft"
    if cleaned in ("m", "meter", "meters", "metre", "metres", ""):
        return "m"
    raise ValueError(f"Unsupported depth unit '{unit}'. Use 'm' or 'ft'.")


def _decimal(value: Decimal | int | float | str) -> Decimal:
    return Decimal(str(value)) if isinstance(value, float) else Decimal(value)


def feet_to_meters_exact(value: Decimal | int | float | str | None) -> Decimal | None:
    """Exact conversion ``feet * 0.3048`` with no display rounding.

    A metre value passed with unit ``m`` is already canonical — callers use
    ``depth_to_meters`` for unit-aware conversion; this helper always treats
    its input as feet.
    """
    if value is None:
        return None
    return _decimal(value) * FEET_TO_METERS


def meters_to_feet_exact(value: Decimal | int | float | str | None) -> Decimal | None:
    """Exact reverse conversion ``metres / 0.3048`` (input convenience only)."""
    if value is None:
        return None
    return _decimal(value) / FEET_TO_METERS


def depth_to_meters(
    value: Decimal | int | float | str | None,
    unit: str | None = "m",
    *,
    quant: Decimal | None = DEPTH_QUANT,
) -> Decimal | None:
    """Convert a depth measurement to standardized metres.

    Uses the exact international foot (``feet * 0.3048``), then rounds once at
    the result boundary (three places by default — the repository's stored and
    presented precision).  A metre value is unchanged.  Pass
    ``quant=DEPTH_STORE_QUANT`` where full precision must survive (new
    engineering interval storage) or ``quant=None`` to keep the exact product.
    """
    if value is None:
        return None
    normalized_unit = normalize_depth_unit(unit)
    numeric = _decimal(value)
    if normalized_unit == "ft":
        numeric = numeric * FEET_TO_METERS
    if quant is None:
        return numeric
    return numeric.quantize(quant, rounding=ROUND_HALF_UP)


def meters_to_feet(
    value: Decimal | int | float | str | None,
    *,
    quant: Decimal = DEPTH_QUANT,
) -> Decimal | None:
    """Reverse conversion for optional input convenience (``m / 0.3048``)."""
    if value is None:
        return None
    numeric = _decimal(value) / FEET_TO_METERS
    return numeric.quantize(quant, rounding=ROUND_HALF_UP)


def legacy_depth_to_meters(
    value: Decimal | int | float | str | None,
    unit: str | None = "m",
    *,
    quant: Decimal = DEPTH_QUANT,
) -> Decimal | None:
    """Reproduce a historical as-issued value using ``feet / 3.281``.

    Used only where a legacy statement must reproduce exactly (section 9.4).
    Never call this for a new engineering calculation.
    """
    if value is None:
        return None
    normalized_unit = normalize_depth_unit(unit)
    numeric = _decimal(value)
    if normalized_unit == "ft":
        numeric = numeric / LEGACY_FEET_PER_METER
    return numeric.quantize(quant, rounding=ROUND_HALF_UP)


def display_meters(value: Decimal | None) -> str:
    """Three-place half-up presentation of a stored metre value."""
    if value is None:
        return "—"
    return str(Decimal(value).quantize(Decimal("0.001"), rounding=ROUND_HALF_UP))
