"""US Letter landscape calendar PDF (Row 8, 8A2).

Produces a byte-reproducible PDF from the typed ``CalendarResult`` using base
fonts and pinned metadata. The balance summary follows Today (``local_date``),
never a custom date (T-CAL-SHARE-01).
"""

from __future__ import annotations

from datetime import date as _date
from decimal import Decimal

from ..report_labels import short_label
from .pdf_writer import FONT_COURIER, FONT_HELVETICA, FONT_HELVETICA_BOLD, PdfCanvas, write_pdf
from .profiles import (
    BACKGROUND,
    MONTH_BORDER,
    MONTH_GRID,
    MONTH_HEADER,
    MONTH_HOLIDAY_STROKE,
    MONTH_PAY_PERIOD_STROKE,
    MONTH_PAYDAY_STROKE,
    MONTH_TODAY_STROKE,
)

PAGE_WIDTH = 792.0
PAGE_HEIGHT = 612.0


def _month_name(month: int) -> str:
    import calendar

    return calendar.month_name[month]


def _entry_parts(entry: dict) -> tuple[str, str]:
    from ..report_data import format_hours_signed
    from ..transaction_effects import signed_balance_effect

    category = str(entry.get("category", ""))
    signed = signed_balance_effect(entry)
    return short_label(category), format_hours_signed(Decimal(str(signed)))


def build_calendar_pdf(result: dict, profile, assets_version: str, renderer_version: str) -> bytes:
    canvas = PdfCanvas(PAGE_WIDTH, PAGE_HEIGHT)
    year = int(result["year"])
    month = int(result["month"])
    title = f"Use or Lose Month Report - {_month_name(month)} {year}"
    canvas.text(PAGE_WIDTH / 2, 20, title, 14, FONT_HELVETICA_BOLD, anchor="ct")

    # Calendar grid (six-week).
    x0, y0, w, h = 20.0, 46.0, 450.0, 400.0
    header_h = 24.0
    cell_w = w / 7
    cell_h = (h - header_h) / 6
    canvas.rect_stroke(x0, y0, w, h, color=MONTH_BORDER, width=1.5)
    for col, name in enumerate(["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"]):
        x = x0 + col * cell_w
        canvas.rect_fill(x, y0, cell_w, header_h, color=MONTH_HEADER)
        canvas.text(x + cell_w / 2, y0 + header_h / 2, name, 8, FONT_HELVETICA_BOLD, anchor="mm")

    days = list(result["days"])
    for index, day in enumerate(days):
        row, col = divmod(index, 7)
        x = x0 + col * cell_w
        y = y0 + header_h + row * cell_h
        in_month = bool(day.get("in_display_month"))
        is_today = bool(day.get("is_today"))
        is_holiday = bool(day.get("holiday_name"))
        is_payday = bool(day.get("is_payday")) and in_month
        is_pp_end = bool(day.get("is_pay_period_end"))

        fill = BACKGROUND if in_month else MONTH_HEADER
        stroke = MONTH_GRID
        if is_payday:
            stroke = MONTH_PAYDAY_STROKE
        if is_holiday:
            stroke = MONTH_HOLIDAY_STROKE
        if is_today:
            stroke = MONTH_TODAY_STROKE
        if is_pp_end and not is_holiday and not is_today:
            stroke = MONTH_PAY_PERIOD_STROKE
        canvas.rect_fill(x, y, cell_w, cell_h, color=fill)
        canvas.rect_stroke(x, y, cell_w, cell_h, color=stroke, width=1 if stroke == MONTH_GRID else 1.5)
        canvas.text(
            x + cell_w - 4,
            y + 3,
            str(_date.fromisoformat(str(day["date"])).day),
            7,
            FONT_HELVETICA_BOLD if in_month else FONT_HELVETICA,
            anchor="rt",
        )

        yy = y + 14
        if is_holiday:
            canvas.text(x + 4, yy, str(day.get("holiday_name"))[:12], 6, FONT_HELVETICA, anchor="lt")
            yy += 8
        for entry in day.get("entries", [])[:3]:
            label, amount = _entry_parts(entry)
            if not amount:
                continue
            canvas.text(x + 4, yy, f"{label} {amount}", 6, FONT_COURIER, anchor="lt")
            yy += 8

    # Pay period panel.
    px = 490.0
    canvas.text(px, 46, "Pay Period", 11, FONT_HELVETICA_BOLD, anchor="lt")
    canvas.rect_stroke(px, 58, 280.0, 388.0, color=MONTH_BORDER, width=1.5)
    py = 72.0
    for period in result.get("pay_periods", [])[:4]:
        title = f"PP {period.get('number')}  {period.get('start')} - {period.get('end')}"
        canvas.text(px + 8, py, title, 8, FONT_HELVETICA_BOLD, anchor="lt")
        py += 12
        for category, earned, used, balance in _pay_period_rows(period, max_rows=4):
            canvas.text(px + 8, py, f"{category[:10]} {earned} {used} {balance}", 7, FONT_COURIER, anchor="lt")
            py += 9
        py += 8

    # As of Today + year-end figures.
    ay = 470.0
    canvas.text(x0, ay, "As of Today", 11, FONT_HELVETICA_BOLD, anchor="lt")
    canvas.rect_stroke(x0, ay + 10, 450.0, 110.0, color=MONTH_BORDER, width=1.5)
    ty = ay + 24
    for category, balance in result.get("today_balances", [])[:8]:
        canvas.text(x0 + 8, ty, category, 8, FONT_HELVETICA, anchor="lt")
        canvas.text(x0 + 220, ty, balance, 8, FONT_COURIER, anchor="rt")
        ty += 11
    canvas.text(x0 + 230, ay + 24, "End of Year", 8, FONT_HELVETICA_BOLD, anchor="lt")
    ty = ay + 24
    for category, balance in result.get("projected", [])[:8]:
        canvas.text(x0 + 340, ty, balance, 8, FONT_COURIER, anchor="rt")
        ty += 11

    # Abbreviations legend.
    ax = 490.0
    canvas.text(ax, ay, "Abbreviations", 11, FONT_HELVETICA_BOLD, anchor="lt")
    canvas.rect_stroke(ax, ay + 10, 280.0, 110.0, color=MONTH_BORDER, width=1.5)
    ty = ay + 22
    for column in range(2):
        cx = ax + 8 + column * 145
        tty = ty
        abbrev = result.get("abbreviations", [])
        rows_per_column = (len(abbrev) + 1) // 2
        for short, full in abbrev[column * rows_per_column : (column + 1) * rows_per_column][:9]:
            canvas.text(cx, tty, f"{short} {full}", 6, FONT_HELVETICA, anchor="lt")
            tty += 8

    content = canvas.content()
    return write_pdf(
        PAGE_WIDTH,
        PAGE_HEIGHT,
        content,
        producer=renderer_version,
        creation_date=f"D:{_date(2000, 1, 1).strftime('%Y%m%d%H%M%S')}Z",
    )


def _pay_period_rows(period: dict, *, max_rows: int = 8) -> list[tuple[str, str, str, str]]:
    from ..report_labels import full_label

    totals = period.get("totals", {})
    balances = period.get("ending_balances", {})
    categories = sorted({*totals.keys(), *balances.keys()})
    rows: list[tuple[str, str, str, str]] = []
    for category in categories:
        period_totals = totals.get(category, {})
        earned = _fmt(period_totals.get("earned"))
        used = _fmt(period_totals.get("used"))
        balance = _fmt(balances.get(category))
        if not any([earned, used, balance]):
            continue
        rows.append((full_label(category), earned, used, balance))
    return rows[:max_rows]


def _fmt(value: object) -> str:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return ""
    if abs(number) < 0.00001:
        return ""
    return f"{abs(number):.2f}"


def render_calendar_pdf(
    files,
    year: int,
    month: int,
    *,
    local_date: str,
    first_weekday: int = 6,
    profile: str = "calendar-usletter",
) -> bytes:
    """Render one calendar month to a US Letter landscape PDF."""
    from ..report_data import CalendarResult, ReportRequest, build_report, result_to_dict

    result = build_report(
        files,
        ReportRequest(
            family="calendar",
            year=year,
            month=month,
            cutoff=local_date,
            first_weekday=first_weekday,
            profile=profile,
        ),
        local_date=local_date,
    )
    assert isinstance(result, CalendarResult)
    return build_calendar_pdf(result_to_dict(result), profile, assets_version="1", renderer_version="1")
