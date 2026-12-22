"""Pure formatting and axis helpers shared by report_data and the renderer.

Bridge-safe (stdlib only): the desktop companions keep their own copies in
``charting``; this module is the single source for the shared report pipeline.

Hour display (owner decision D4, issue #183): every surface rounds a stored
hour quantity to the nearest hundredth with ties away from zero. Sum the
unrounded terms first, then format the sum once - never add already-rounded
labels. These helpers are display-only; they never change the value passed
back into accounting or JSON output.
"""

from __future__ import annotations

from calendar import monthrange
from datetime import date as _date
from decimal import ROUND_FLOOR, ROUND_HALF_UP, Decimal
from typing import Any


def _as_decimal(value: Any) -> Decimal:
    """Normalize a display input without losing decimal precision.

    Decimal inputs are preserved exactly. Floats convert through ``str`` so
    the shortest decimal representation of the stored JSON number is
    rounded, never the binary approximation (``Decimal(float)`` is banned by
    the D4 rule because it carries the binary error into the tie decision).
    """
    if isinstance(value, Decimal):
        return value
    return Decimal(str(value))


def format_hours(value: Any) -> str:
    """Two decimal places, ties away from zero (owner decision D4, #183).

    ``1.125`` -> ``"1.13"``, ``-1.125`` -> ``"-1.13"``, ``0.004`` ->
    ``"0.00"``. A value that rounds to zero is displayed as positive zero
    (``"0.00"``); the raw signed quantity is preserved by the caller, not by
    this string. The formatted text is presentation only - it never feeds
    back into balances, JSON fields or stored files.
    """
    rounded = _as_decimal(value).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    if rounded == 0:
        rounded = abs(rounded)
    return str(rounded)


def format_hours_signed(value: Any) -> str:
    """Two decimals with an explicit +/- sign for earned/used cells.

    The sign comes from the raw value (``-1.125`` -> ``"-1.13"``), and ties
    round away from zero. When the magnitude rounds to zero the cell shows
    positive zero (``"+0.00"``), so a tiny negative entry can never display
    as ``-0.00``.
    """
    value = _as_decimal(value)
    magnitude = format_hours(abs(value))
    if magnitude == "0.00":
        return "+0.00"
    return ("-" if value < 0 else "+") + magnitude


def format_hours_compact(value: Any) -> str:
    """Hour display with insignificant trailing zeros trimmed, never tenths.

    Rounds to hundredths with ties away from zero exactly like
    ``format_hours``, then strips trailing zeros (``"2.00"`` -> ``"2"``,
    ``"1.50"`` -> ``"1.5"``). It never rounds to one decimal place: ``1.125``
    -> ``"1.13"``, not ``"1.1"``. Zero displays as positive ``"0"``.
    """
    rounded = _as_decimal(value).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    if rounded == 0:
        rounded = abs(rounded)
    text = str(rounded)
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return text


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
