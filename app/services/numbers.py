"""Decimal helpers shared by the analytics and time-tracking services."""

from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal


def to_decimal(value) -> Decimal:
    if value is None:
        return Decimal("0")
    if isinstance(value, Decimal):
        return value
    return Decimal(str(value))


def round_half_up(value, places: int = 2) -> Decimal:
    quantum = Decimal(1).scaleb(-places)
    return to_decimal(value).quantize(quantum, rounding=ROUND_HALF_UP)


def round_float(value, places: int = 2) -> float:
    return float(round_half_up(value, places))
