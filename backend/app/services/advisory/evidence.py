"""Number extraction and the grounding gate.

The single safety property of this feature: a model may reword an advisory but
may not introduce a figure. These helpers extract every numeric literal from
the verified wording and from the evidence behind it, then reject any model
output containing a number outside that set.

The comparison is exact on the decimal value, so ``1,240`` and ``1240`` are the
same number, and ``13.417`` is not confused with ``13.4``. Values that are
merely restated in a different but equivalent form (for example ``3.281`` feet
against a metre figure) are avoided by supplying only the figures the wording
already quotes; the formatter does not attempt unit conversion.
"""

from __future__ import annotations

import re
from decimal import Decimal, InvalidOperation

# A numeric literal: optional leading digits, an optional decimal part. The
# negative look-behind keeps digits that are part of a word or a code fragment
# (for example "AFE-12" -> "12" is still a number, but "WELL01" -> "01" is not
# treated as a separate claim about the world).
_NUMBER_RE = re.compile(r"(?<![\w.])\d[\d,]*(?:\.\d+)?")
# Spelled-out small numbers, used only when they form a comparison ("three
# times the usual"). General prose uses "one" and "the" freely, so these words
# are never treated as claims on their own.
_WORD_NUMBERS = {
    "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6,
    "seven": 7, "eight": 8, "nine": 9, "ten": 10,
}
_WORD_NUMBER_RE = re.compile(r"\b(one|two|three|four|five|six|seven|eight|nine|ten)\b", re.IGNORECASE)
# "three times the usual", "twice the usual" — the comparison form where a
# drift from the evidence would actually mislead.
_COMPARISON_RE = re.compile(
    r"\b(one|two|three|four|five|six|seven|eight|nine|ten|twice|thrice)\s+times\b",
    re.IGNORECASE,
)


def numerals(text: str) -> set[Decimal]:
    """Every distinct numeric literal in ``text`` as a ``Decimal``."""
    found: set[Decimal] = set()
    for raw in _NUMBER_RE.findall(text or ""):
        cleaned = raw.replace(",", "")
        try:
            value = Decimal(cleaned)
        except InvalidOperation:
            continue
        if value.is_finite():
            found.add(value)
    return found


def word_numerals(text: str) -> set[Decimal]:
    """Spelled-out small numbers in ``text`` (used to widen the allowed set)."""
    found: set[Decimal] = set()
    for match in _WORD_NUMBER_RE.findall(text or ""):
        found.add(Decimal(str(_WORD_NUMBERS[match.lower()])))
    return found


def allowed_numerals(*texts: str) -> set[Decimal]:
    """Union of the numerals quoted across several verified strings."""
    found: set[Decimal] = set()
    for text in texts:
        found |= numerals(text)
        found |= word_numerals(text)
    return found


def introduced_numerals(text: str, allowed: set[Decimal]) -> list[Decimal]:
    """Numerals in ``text`` that are not part of ``allowed``, sorted for display."""
    return sorted((value for value in numerals(text) if value not in allowed), key=lambda value: (value,))


def introduced_comparisons(text: str, allowed: set[Decimal]) -> list[Decimal]:
    """Comparison multipliers in ``text`` that are not supported by ``allowed``.

    A paraphrase that says "four times the usual" when the evidence says three
    is the failure this catches. Only the ``times`` construction is inspected,
    so ordinary uses of "one" and "the" cannot cause a false rejection.
    """
    found: set[Decimal] = set()
    for match in _COMPARISON_RE.findall(text or ""):
        value = Decimal(str(_WORD_NUMBERS.get(match.lower(), 2 if match.lower() == "twice" else 3)))
        if value not in allowed:
            found.add(value)
    return sorted(found, key=lambda value: (value,))


def format_number(value: Decimal) -> str:
    """Canonical rendering used in the rejection note."""
    return format(value.normalize(), "f")
