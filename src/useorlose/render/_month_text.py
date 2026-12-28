"""Shared month text helpers for the atlas PNG and calendar PDF layouts (Row 8, 8A2).

The four helpers below are the byte-identical text operations both month
layouts need: the locale month name, the generated-stamp formatting, the
two-line whitespace wrapping and the signed entry label/amount. Keeping one
copy means the month PNG and the calendar PDF can never drift apart. This
module stays package-local and free of Pillow, Qt and any new dependency,
because ``render/*.py`` is copied into Chaquopy by ``prepareBridgePython``.
"""

from __future__ import annotations

from datetime import date as _date
from decimal import Decimal

from ..report_data import format_hours_signed
from ..report_labels import short_label
from ..transaction_effects import signed_balance_effect


def _month_name(month: int) -> str:
    import calendar

    return calendar.month_name[month]


def _format_generated(generated_at: str) -> str:
    # generated_at is "YYYY-MM-DD HH:MM"; render "Month D, YYYY HH:MM".
    parts = generated_at.split(" ")
    date_part = parts[0]
    time_part = parts[1] if len(parts) > 1 else "00:00"
    try:
        d = _date.fromisoformat(date_part)
    except ValueError:
        return generated_at
    return f"{_month_name(d.month)} {d.day}, {d.year} {time_part}"


def _wrap(text: str, max_chars: int) -> list[str]:
    words = text.split()
    lines: list[str] = []
    current = ""
    for word in words:
        candidate = word if not current else f"{current} {word}"
        if len(candidate) <= max_chars:
            current = candidate
        else:
            if current:
                lines.append(current)
            current = word
    if current:
        lines.append(current)
    return lines[:2]


def _entry_parts(entry: dict) -> tuple[str, str]:
    category = str(entry.get("category", ""))
    label = short_label(category)
    signed = signed_balance_effect(entry)
    return label, format_hours_signed(Decimal(str(signed)))
