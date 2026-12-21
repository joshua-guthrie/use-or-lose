"""Pure formatting and axis helpers shared by report_data and the renderer.

Bridge-safe (stdlib only): the desktop companions keep their own copies in
``charting``; this module is the single source for the shared report pipeline.
"""

from __future__ import annotations

from calendar import monthrange
from datetime import date as _date
from decimal import ROUND_FLOOR, Decimal


def format_hours(value: Decimal) -> str:
    """Two decimal places on every surface (owner directive, issue #26)."""
    return str(value.quantize(Decimal("0.01")))


def format_hours_signed(value: Decimal) -> str:
    """Two decimals with an explicit +/- sign for earned/used cells."""
    if value < 0:
        return "-" + format_hours(-value)
    return "+" + format_hours(value)


def _ceiling_to_multiple(value: Decimal, step: Decimal) -> Decimal:
    quotient = value / step
    whole = quotient.to_integral_value(rounding=ROUND_FLOOR)
    return (whole if quotient == whole else whole + 1) * step


def round_up_to_nearest_ten(value: Decimal) -> Decimal:
    if value <= 0:
        return Decimal("0")
    return _ceiling_to_multiple(value, Decimal("10"))


def round_up_to_nearest_fifty(value: Decimal) -> Decimal:
    if value <= 0:
        return Decimal("0")
    return _ceiling_to_multiple(value, Decimal("50"))


def round_up_to_hundred(value: Decimal) -> Decimal:
    if value <= 0:
        return Decimal("0")
    return _ceiling_to_multiple(value, Decimal("100"))


def y_tick_step(y_max: Decimal) -> Decimal:
    target = max(y_max / Decimal("5"), Decimal("10"))
    return max(Decimal("10"), round_up_to_nearest_ten(target))


def comparison_y_tick_step(y_max: Decimal) -> Decimal:
    target = max(y_max / Decimal("5"), Decimal("10"))
    return max(Decimal("10"), round_up_to_nearest_ten(target))


def comparison_date_for_year(as_of: _date, year: int) -> _date:
    """Map a selected comparison date onto a specific leave year."""
    last_day = monthrange(year, as_of.month)[1]
    return _date(year, as_of.month, min(as_of.day, last_day))
