"""US Letter landscape calendar PDF (Row 8, 8A2).

Produces a byte-reproducible PDF from the typed ``CalendarResult`` using base
fonts and pinned metadata. The balance summary follows Today (``local_date``),
never a custom date (T-CAL-SHARE-01).
"""

from __future__ import annotations

from datetime import date as _date
from decimal import Decimal

from ..report_format import format_hours
from ..report_labels import short_label
from .pdf_writer import FONT_COURIER, FONT_HELVETICA, FONT_HELVETICA_BOLD, PdfCanvas, write_pdf
from .profiles import (
    BACKGROUND,
    MONTH_BORDER,
    MONTH_GRID,
    MONTH_HEADER,
    MONTH_HOLIDAY_FILL,
    MONTH_HOLIDAY_STROKE,
    MONTH_OUTSIDE,
    MONTH_PAY_PERIOD_STROKE,
    MONTH_PAYDAY_FILL,
    MONTH_PAYDAY_STROKE,
    MONTH_TODAY_FILL,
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
    generated = _format_generated(str(result.get("generated_at") or ""))
    if generated:
        canvas.text(PAGE_WIDTH - 20, 20, f"Generated: {generated}", 8, FONT_HELVETICA, anchor="rt")

    # Calendar grid (six-week).
    x0, y0, w, h = 20.0, 46.0, 450.0, 400.0
    canvas.text(x0, 28, "Calendar", 10, FONT_HELVETICA_BOLD, anchor="lt")
    header_h = 24.0
    cell_w = w / 7
    cell_h = (h - header_h) / 6
    canvas.rect_stroke(x0, y0, w, h, color=MONTH_BORDER, width=1.5)
    for col, name in enumerate(["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"]):
        x = x0 + col * cell_w
        canvas.rect_fill(x, y0, cell_w, header_h, color=MONTH_HEADER)
        canvas.text(x + cell_w / 2, y0 + header_h / 2, name, 8, FONT_HELVETICA_BOLD, anchor="mm")

    days = list(result["days"])
    cells: list[tuple[float, float, tuple, tuple]] = []
    for index, day in enumerate(days):
        row, col = divmod(index, 7)
        x = x0 + col * cell_w
        y = y0 + header_h + row * cell_h
        in_month = bool(day.get("in_display_month"))
        is_today = bool(day.get("is_today"))
        is_holiday = bool(day.get("holiday_name"))
        is_payday = bool(day.get("is_payday")) and in_month
        is_pp_end = bool(day.get("is_pay_period_end"))

        fill = BACKGROUND if in_month else MONTH_OUTSIDE
        stroke = MONTH_GRID
        if is_payday:
            fill, stroke = MONTH_PAYDAY_FILL, MONTH_PAYDAY_STROKE
        if is_holiday:
            fill, stroke = MONTH_HOLIDAY_FILL, MONTH_HOLIDAY_STROKE
        if is_today:
            fill, stroke = MONTH_TODAY_FILL, MONTH_TODAY_STROKE
        if is_pp_end and not is_holiday and not is_today:
            stroke = MONTH_PAY_PERIOD_STROKE
        cells.append((x, y, fill, stroke))

    # Pass 1: every cell fill (special cells carry their tint).
    for x, y, fill, _stroke in cells:
        canvas.rect_fill(x, y, cell_w, cell_h, color=fill)
    # Pass 2: the plain grid border for every cell.
    for x, y, _fill, _stroke in cells:
        canvas.rect_stroke(x, y, cell_w, cell_h, color=MONTH_GRID, width=1)
    # Pass 3: accent borders last, so each accent renders as a closed
    # four-sided rectangle over the grid (a single pass let later cells
    # repaint the shared right/bottom stroke halves).
    for x, y, _fill, stroke in cells:
        if stroke != MONTH_GRID:
            canvas.rect_stroke(x, y, cell_w, cell_h, color=stroke, width=1.5)

    for index, day in enumerate(days):
        row, col = divmod(index, 7)
        x = x0 + col * cell_w
        y = y0 + header_h + row * cell_h
        in_month = bool(day.get("in_display_month"))
        is_holiday = bool(day.get("holiday_name"))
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
            for line in _wrap(str(day.get("holiday_name")), 16)[:2]:
                canvas.text(x + 4, yy, line, 6, FONT_HELVETICA, anchor="lt")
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
        for header, hx, anchor in (
            ("Category", px + 8, "lt"),
            ("Earned", px + 150, "rt"),
            ("Used", px + 200, "rt"),
            ("Balance", px + 268, "rt"),
        ):
            canvas.text(hx, py, header, 7, FONT_HELVETICA_BOLD, anchor=anchor)
        py += 10
        for category, earned, used, balance in _pay_period_rows(period, max_rows=4):
            canvas.text(px + 8, py, category, 7, FONT_HELVETICA, anchor="lt")
            canvas.text(px + 150, py, earned, 7, FONT_COURIER, anchor="rt")
            canvas.text(px + 200, py, used, 7, FONT_COURIER, anchor="rt")
            canvas.text(px + 268, py, balance, 7, FONT_COURIER, anchor="rt")
            py += 9
        py += 8

    # As of Today + year-end figures.
    ay = 470.0
    canvas.text(x0, ay, "As of Today", 11, FONT_HELVETICA_BOLD, anchor="lt")
    canvas.rect_stroke(x0, ay + 10, 450.0, 130.0, color=MONTH_BORDER, width=1.5)
    ty = ay + 24
    for header, hx, anchor in (
        ("Category", x0 + 8, "lt"),
        ("Balance", x0 + 210, "rt"),
        ("End of Year Use or Lose", x0 + 440, "rt"),
    ):
        canvas.text(hx, ty, header, 7, FONT_HELVETICA_BOLD, anchor=anchor)
    ty += 11
    use_or_lose = result.get("use_or_lose") or {}
    for category, balance in result.get("today_balances", []):
        lose = use_or_lose.get("use_or_lose") if category == "Annual" else ""
        lose_text = _fmt(lose) if lose else ""
        canvas.text(x0 + 8, ty, category, 8, FONT_HELVETICA, anchor="lt")
        canvas.text(x0 + 210, ty, balance, 8, FONT_COURIER, anchor="rt")
        canvas.text(x0 + 440, ty, lose_text, 8, FONT_COURIER, anchor="rt")
        ty += 10

    # Abbreviations legend.
    ax = 490.0
    canvas.text(ax, ay, "Abbreviations", 11, FONT_HELVETICA_BOLD, anchor="lt")
    canvas.rect_stroke(ax, ay + 10, 280.0, 130.0, color=MONTH_BORDER, width=1.5)
    ty = ay + 22
    abbrev = result.get("abbreviations", [])
    rows_per_column = (len(abbrev) + 1) // 2
    for column in range(2):
        cx = ax + 8 + column * 150
        tty = ty
        for short, full in abbrev[column * rows_per_column : (column + 1) * rows_per_column]:
            canvas.text(cx, tty, f"{short}  {full}", 6, FONT_HELVETICA, anchor="lt")
            tty += 8

    legend = (
        ("Holiday", MONTH_HOLIDAY_FILL, MONTH_HOLIDAY_STROKE),
        ("Pay Day", MONTH_PAYDAY_FILL, MONTH_PAYDAY_STROKE),
        ("Pay Period End", BACKGROUND, MONTH_PAY_PERIOD_STROKE),
        ("Today", MONTH_TODAY_FILL, MONTH_TODAY_STROKE),
    )
    for index, (label, fill, stroke) in enumerate(legend):
        lx = ax + 8 + index * 70
        canvas.rect_fill(lx, ay + 104, 12, 12, color=fill)
        canvas.rect_stroke(lx, ay + 104, 12, 12, color=stroke, width=1)
        canvas.text(lx + 16, ay + 104, label, 6, FONT_HELVETICA, anchor="lt")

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
    # D4 (#183): hour text rounds to hundredths with ties away from zero.
    return format_hours(abs(number))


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


def render_calendar_pdf(
    files,
    year: int,
    month: int,
    *,
    local_date: str,
    first_weekday: int = 6,
    profile: str = "calendar-usletter",
    calendar_year: int | None = None,
) -> bytes:
    """Render one calendar month to a US Letter landscape PDF.

    ``year`` is the leave year (which ledger's balances feed the report);
    ``calendar_year`` is the displayed calendar year when it differs from the
    leave year — the trailing January of a cross-calendar-year leave year
    belongs to the *next* calendar year even though the leave year number is
    the previous one. When omitted, the displayed year falls back to ``year``.
    """
    from ..report_data import CalendarResult, ReportRequest, build_report, result_to_dict

    result = build_report(
        files,
        ReportRequest(
            family="calendar",
            year=year,
            month=month,
            calendar_year=calendar_year,
            cutoff=local_date,
            first_weekday=first_weekday,
            profile=profile,
        ),
        local_date=local_date,
    )
    assert isinstance(result, CalendarResult)
    return build_calendar_pdf(result_to_dict(result), profile, assets_version="1", renderer_version="1")
