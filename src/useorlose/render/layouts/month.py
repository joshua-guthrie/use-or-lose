"""Month report layout at 1920x1080 (Row 8, 8A2).

Replicates ``useorlose_month_report_graphic/report.py::render_png`` at the
frozen 1920x1080 profile with the committed atlas and integer coordinates.
"""

from __future__ import annotations

from datetime import date as _date
from decimal import Decimal

from ...report_data import format_hours_signed
from ...report_format import format_hours
from ...report_labels import full_label, short_label
from ...transaction_effects import signed_balance_effect
from ..atlas import Atlas
from ..primitives import Framebuffer, HitRegion
from ..profiles import (
    BACKGROUND,
    MONTH_BORDER,
    MONTH_GRID,
    MONTH_HEADER,
    MONTH_HOLIDAY_FILL,
    MONTH_HOLIDAY_STROKE,
    MONTH_HOLIDAY_TEXT,
    MONTH_MUTED,
    MONTH_OUTSIDE,
    MONTH_PAY_PERIOD_STROKE,
    MONTH_PAYDAY_FILL,
    MONTH_PAYDAY_STROKE,
    MONTH_SEPARATOR,
    MONTH_TEXT,
    MONTH_TODAY_FILL,
    MONTH_TODAY_STROKE,
    MONTH_WEEKEND,
)

WIDTH = 1920
HEIGHT = 1080


def _fmt(value: object, *, signed: bool = False) -> str:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return ""
    if abs(number) < 0.00001:
        return ""
    # D4 (#183): hour text rounds to hundredths with ties away from zero.
    text = format_hours(abs(number))
    if text == "0.00":
        # A magnitude that rounds to zero displays as positive zero; the
        # raw signed quantity stays in the data (D4: never "-0.00").
        return "+0.00" if signed else "0.00"
    sign = ""
    if signed:
        sign = "+" if number > 0 else "-"
    elif number < 0:
        sign = "-"
    return f"{sign}{text}"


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


def draw_month(fb: Framebuffer, result: dict, profile, atlas: Atlas) -> tuple[HitRegion, ...]:
    year = int(result["year"])
    month = int(result["month"])
    title = f"Use or Lose Month Report - {_month_name(month)} {year}"
    atlas.draw_text(fb, 28, 18, title, 32, "bold", MONTH_TEXT, anchor="lt")
    atlas.draw_text(
        fb, 1892, 24, f"Generated: {_format_generated(result['generated_at'])}", 13, "regular", MONTH_MUTED, anchor="rt"
    )
    fb.hline(28, 1892, 58, MONTH_SEPARATOR)

    # Calendar grid.
    atlas.draw_text(fb, 28, 64, "Calendar", 13, "bold", MONTH_TEXT, anchor="lt")
    x0, y0, w, h = 28, 88, 1180, 650
    header_h = 34
    cell_w = w / 7
    cell_h = (h - header_h) / 6
    fb.frame_rect(x0, y0, x0 + w, y0 + h, MONTH_BORDER, 2)
    days = list(result["days"])
    for col, name in enumerate(["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"]):
        x = x0 + col * cell_w
        fb.fill_rect(int(x), y0, int(x + cell_w), y0 + header_h, MONTH_HEADER)
        fb.frame_rect(int(x), y0, int(x + cell_w), y0 + header_h, MONTH_GRID, 1)
        atlas.draw_text(fb, int(x + cell_w / 2), y0 + 17, name, 13, "bold", MONTH_TEXT, anchor="mm")

    for index, day in enumerate(days):
        row, col = divmod(index, 7)
        x = int(x0 + col * cell_w)
        y = int(y0 + header_h + row * cell_h)
        day_date = _date.fromisoformat(str(day["date"]))
        in_month = bool(day.get("in_display_month"))
        is_today = bool(day.get("is_today"))
        is_holiday = bool(day.get("holiday_name"))
        is_payday = bool(day.get("is_payday")) and in_month
        is_pp_end = bool(day.get("is_pay_period_end"))

        fill = BACKGROUND if in_month else MONTH_OUTSIDE
        stroke = MONTH_GRID
        stroke_w = 1
        if in_month and col in {0, 6}:
            fill = MONTH_WEEKEND
        if is_payday:
            fill, stroke, stroke_w = MONTH_PAYDAY_FILL, MONTH_PAYDAY_STROKE, 3
        if is_holiday:
            fill, stroke, stroke_w = MONTH_HOLIDAY_FILL, MONTH_HOLIDAY_STROKE, 3
        if is_today:
            fill, stroke, stroke_w = MONTH_TODAY_FILL, MONTH_TODAY_STROKE, 3
        if is_pp_end and not is_holiday and not is_today:
            stroke, stroke_w = MONTH_PAY_PERIOD_STROKE, 3

        fb.fill_rect(x, y, x + int(cell_w), y + int(cell_h), fill)
        fb.frame_rect(x, y, x + int(cell_w), y + int(cell_h), stroke, stroke_w)
        atlas.draw_text(
            fb,
            int(x + cell_w - 10),
            y + 12,
            str(day_date.day),
            13,
            "bold",
            MONTH_TEXT if in_month else MONTH_BORDER,
            anchor="rt",
        )

        yy = y + 38
        if is_holiday:
            for line in _wrap(str(day.get("holiday_name")), 15):
                atlas.draw_text(fb, x + 10, yy, line, 13, "bold", MONTH_HOLIDAY_TEXT, anchor="lt")
                yy += 17
        for entry in day.get("entries", [])[:4]:
            label, amount = _entry_parts(entry)
            if not amount:
                continue
            atlas.draw_text(fb, x + 14, yy, label, 13, "bold", MONTH_TEXT, anchor="lt")
            atlas.draw_text(fb, int(x + cell_w - 14), yy, amount, 13, "bold", MONTH_TEXT, anchor="rt")
            yy += 18

    # Pay Period side panel.
    atlas.draw_text(fb, 1224, 64, "Pay Period", 13, "bold", MONTH_TEXT, anchor="lt")
    fb.frame_rect(1224, 88, 1892, 738, MONTH_BORDER, 2)
    y = 112
    for period in result.get("pay_periods", [])[:4]:
        title = f"PP {period.get('number')}   {period.get('start')} - {period.get('end')}"
        atlas.draw_text(fb, 1234, y, title, 13, "bold", MONTH_TEXT, anchor="lt")
        y += 24
        for header, hx, anchor in (
            ("Category", 1240, "lt"),
            ("Earned", 1512, "rt"),
            ("Used", 1588, "rt"),
            ("Balance", 1678, "rt"),
        ):
            atlas.draw_text(fb, hx, y, header, 13, "bold", MONTH_TEXT, anchor=anchor)
        y += 18
        for row in _pay_period_rows(period, max_rows=7):
            atlas.draw_text(fb, 1240, y, row[0], 13, "regular", MONTH_TEXT, anchor="lt")
            atlas.draw_text(fb, 1512, y, row[1], 13, "regular", MONTH_TEXT, anchor="rt")
            atlas.draw_text(fb, 1588, y, row[2], 13, "regular", MONTH_TEXT, anchor="rt")
            atlas.draw_text(fb, 1678, y, row[3], 13, "regular", MONTH_TEXT, anchor="rt")
            y += 17
        y += 14

    # As of Today + use-or-lose panel.
    atlas.draw_text(fb, 28, 764, "As of Today", 13, "bold", MONTH_TEXT, anchor="lt")
    fb.frame_rect(28, 790, 1208, 1040, MONTH_BORDER, 2)
    for header, hx, anchor in (("Category", 42, "lt"), ("Balance", 480, "rt"), ("End of Year Use or Lose", 740, "rt")):
        atlas.draw_text(fb, hx, 802, header, 13, "bold", MONTH_TEXT, anchor=anchor)
    yy = 816
    use_or_lose = result.get("use_or_lose", {})
    for category, balance in result.get("today_balances", []):
        lose = use_or_lose.get("use_or_lose") if category == "Annual" else ""
        atlas.draw_text(fb, 42, yy, category, 13, "regular", MONTH_TEXT, anchor="lt")
        atlas.draw_text(fb, 480, yy, balance, 13, "regular", MONTH_TEXT, anchor="rt")
        atlas.draw_text(fb, 740, yy, _fmt(lose) if lose else "", 13, "regular", MONTH_TEXT, anchor="rt")
        yy += 19

    # Abbreviations panel.
    atlas.draw_text(fb, 1224, 764, "Abbreviations", 13, "bold", MONTH_TEXT, anchor="lt")
    fb.frame_rect(1224, 790, 1892, 1040, MONTH_BORDER, 2)
    abbrev = result.get("abbreviations", [])
    rows_per_column = (len(abbrev) + 1) // 2
    for column in range(2):
        x = 1238 + column * 324
        atlas.draw_text(fb, x + 6, 813, "Abbr", 11, "bold", MONTH_TEXT, anchor="lt")
        atlas.draw_text(fb, x + 58, 813, "Category", 11, "bold", MONTH_TEXT, anchor="lt")
        yy = 835
        for short, full in abbrev[column * rows_per_column : (column + 1) * rows_per_column]:
            atlas.draw_text(fb, x + 6, yy, short, 11, "bold", MONTH_TEXT, anchor="lt")
            atlas.draw_text(fb, x + 58, yy, full, 11, "regular", MONTH_TEXT, anchor="lt")
            yy += 18

    # Marker legend.
    legend = (
        ("Holiday", MONTH_HOLIDAY_FILL, MONTH_HOLIDAY_STROKE),
        ("Pay Day", MONTH_PAYDAY_FILL, MONTH_PAYDAY_STROKE),
        ("Pay Period End", BACKGROUND, MONTH_PAY_PERIOD_STROKE),
        ("Today", MONTH_TODAY_FILL, MONTH_TODAY_STROKE),
    )
    for index, (label, fill, stroke) in enumerate(legend):
        x = 1240 + index * 154
        fb.fill_rect(x, 1008, x + 16, 1024, fill)
        fb.frame_rect(x, 1008, x + 16, 1024, stroke, 2)
        atlas.draw_text(fb, x + 24, 1008, label, 11, "regular", MONTH_TEXT, anchor="lt")

    return ()


def _pay_period_rows(period: dict, *, max_rows: int = 8) -> list[list[str]]:
    totals = period.get("totals", {})
    balances = period.get("ending_balances", {})
    categories = sorted({*totals.keys(), *balances.keys()})
    rows: list[list[str]] = []
    for category in categories:
        period_totals = totals.get(category, {})
        earned = _fmt(period_totals.get("earned"))
        used = _fmt(period_totals.get("used"))
        balance = _fmt(balances.get(category))
        if not any([earned, used, balance]):
            continue
        rows.append([full_label(category), earned, used, balance])
    return rows[:max_rows]
