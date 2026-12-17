"""Exact money helpers. Floats never touch an amount."""

from __future__ import annotations

from collections.abc import Iterable
from decimal import ROUND_HALF_UP, Decimal

CENT = Decimal("0.01")
ZERO = Decimal("0.00")


def money(value: Decimal | int | str) -> Decimal:
    """Normalise a value to two decimal places using banker-safe half-up rounding."""
    return Decimal(value).quantize(CENT, rounding=ROUND_HALF_UP)


def total(values: Iterable[Decimal]) -> Decimal:
    return money(sum(values, ZERO))


def pct(part: Decimal | int, whole: Decimal | int) -> float:
    """Percentage rounded to one decimal; 0 when the denominator is 0."""
    if not whole:
        return 0.0
    return round(float(Decimal(part) / Decimal(whole) * 100), 1)
