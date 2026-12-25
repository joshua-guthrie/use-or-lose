"""Pay-period report layout (issue #83): a landscape Excel-style sheet.

One row per pay period for the whole selected year, with Earned / Used / Bal
per earnable leave type, a navy three-row header band, column shading and a
totals row. Landscape-only by design; the portrait Reports hub requests the
landscape orientation for this screen.
"""

from __future__ import annotations

from ...report_format import format_hours_compact
from ...report_labels import full_label
from ..atlas import Atlas
from ..primitives import Framebuffer, HitRegion
from ..profiles import (
    PAY_PERIOD_CREAM,
    PAY_PERIOD_GRID,
    PAY_PERIOD_GROUP_SEPARATOR,
    PAY_PERIOD_NAVY,
    PAY_PERIOD_PALE_BLUE,
    PAY_PERIOD_TEXT,
    PAY_PERIOD_TEXT_ON_NAVY,
)

WIDTH = 2200
MARGIN = 20
NUM_COL = 44
DATES_COL = 132
HEADER_HEIGHT = 120
ROW_HEIGHT = 22
CARRYOVER_HEIGHT = ROW_HEIGHT
TOTALS_HEIGHT = 24
FONT = 10
HEADER_FONT = 11
TITLE_FONT = 13

# Issue #128: the label of the opening-balance row drawn above period 1.
CARRYOVER_LABEL = "Carry-over"


# The exact note both export formats render below the Totals gridline.
FOOTER_TEXT = (
    "Used includes leave you took and any hours that expired, were forfeited, "
    "or were paid out. Expired, forfeited, and paid-out hours do not count toward FMLA."
)


def pay_period_height(period_count: int) -> int:
    """The sheet height: header band + the carry-over row + one row per period
    + the totals row + one reserved row for the visible footer."""
    return HEADER_HEIGHT + CARRYOVER_HEIGHT + period_count * ROW_HEIGHT + TOTALS_HEIGHT + ROW_HEIGHT + MARGIN


def _display(value: float) -> str:
    # D4 (#183): compact hour text - hundredths with ties away from zero,
    # trailing zeros trimmed. Never rounds to tenths.
    return format_hours_compact(value)


# H-8/ACCT-006 owner-directed display amendment (2026-12-24): the exported
# sheet shows Earned | Used | Adj | Unavail | Bal. "Used" aggregates leave
# taken plus the hours that expired, were forfeited or were paid out - on
# this surface only; the typed movement stream keeps the categories
# separate. Adj stays signed and Unavail stays separate; neither is part of
# Used. Bal is the supplied balance, never recalculated from the printed
# cells. The labels are measured against the atlas (FONT bold) so even a
# nine-bank sheet keeps a visible gap between headers.
_SUBCOLUMN_LABELS = ("Earned", "Used", "Adj", "Unavail", "Bal")
_SUBCOLUMN_COUNT = len(_SUBCOLUMN_LABELS)
_BALANCE_SUBCOLUMN = _SUBCOLUMN_LABELS.index("Bal")


def _subcolumn_values(period: dict, category: str) -> tuple[float | None, ...]:
    """The five displayed values of one category cell group.

    "Used" aggregates leave taken plus expired, forfeited and paid-out
    hours (raw hours summed before display rounding) - the display-only
    aggregation the owner directed; the typed movement stream keeps the
    categories separate. Adj keeps its sign and Unavail its positive
    magnitude; neither is part of Used. An unknown (null) balance stays
    None and renders as a blank cell, never zero.
    """
    used = (
        float(period.get("used", {}).get(category, 0.0))
        + float(period.get("expired", {}).get(category, 0.0))
        + float(period.get("forfeited", {}).get(category, 0.0))
        + float(period.get("paid_out", {}).get(category, 0.0))
    )
    return (
        float(period.get("earned", {}).get(category, 0.0)),
        used,
        float(period.get("adjustment", {}).get(category, 0.0)),
        float(period.get("availability_only", {}).get(category, 0.0)),
        period.get("balance", {}).get(category, 0.0),
    )


def _subcolumn_width(group_count: int) -> float:
    grid_left = MARGIN + NUM_COL + DATES_COL
    grid_right = WIDTH - MARGIN
    return max((grid_right - grid_left) / (group_count * _SUBCOLUMN_COUNT), MIN_SUBCOLUMN_WIDTH)


# H-8/ACCT-006: the widest measured sub-column header (FONT bold) plus
# padding. Below this cell width the headers would collide, so the sheet
# grows for many-bank reports instead of shrinking the cells.
MIN_SUBCOLUMN_WIDTH = 54.0


def sheet_width(group_count: int) -> int:
    """The logical sheet width: the standard 2200 px canvas whenever it
    fits the measured headers, growing for many-bank sheets so the
    sub-column labels never overlap (the maximum is the nine-bank report)."""
    return int(MARGIN + NUM_COL + DATES_COL + group_count * _SUBCOLUMN_COUNT * _subcolumn_width(group_count) + MARGIN)


def _group_left(index: int, subcolumn_width: float) -> float:
    grid_left = MARGIN + NUM_COL + DATES_COL
    return grid_left + index * _SUBCOLUMN_COUNT * subcolumn_width


def _covered_types_line(result: dict) -> str:
    """Issue #105: the header line stating the leave types the report covers,
    derived from the filtered categories so the PNG, the PDF and every
    consumer read the same list."""
    categories = list(result.get("categories", []))
    return "Leave types shown: " + ", ".join(full_label(category) for category in categories)


def draw_pay_period(fb: Framebuffer, result: dict, profile, atlas: Atlas) -> tuple[HitRegion, ...]:
    categories = list(result["categories"])
    periods = list(result["periods"])
    totals = result["totals"]
    subcolumn_width = _subcolumn_width(len(categories))
    width = sheet_width(len(categories))
    bottom = HEADER_HEIGHT + CARRYOVER_HEIGHT + len(periods) * ROW_HEIGHT + TOTALS_HEIGHT

    # --- Header band -----------------------------------------------------
    fb.fill_rect(0, 0, width - 1, HEADER_HEIGHT - 1, PAY_PERIOD_NAVY)
    # Row 1: "Pay Periods" over the #/Dates columns; group names centered.
    atlas.draw_text(
        fb,
        MARGIN + (NUM_COL + DATES_COL) // 2,
        14,
        "Pay Periods",
        TITLE_FONT,
        "bold",
        PAY_PERIOD_TEXT_ON_NAVY,
        anchor="ct",
    )
    for index, category in enumerate(categories):
        group_center = _group_left(index, subcolumn_width) + _SUBCOLUMN_COUNT * subcolumn_width / 2
        atlas.draw_text(
            fb, int(group_center), 14, full_label(category), HEADER_FONT, "bold", PAY_PERIOD_TEXT_ON_NAVY, anchor="ct"
        )
    # Row 2 (issue #105): which leave types the report covers.
    atlas.draw_text(
        fb,
        width // 2,
        42,
        _covered_types_line(result),
        FONT,
        "regular",
        PAY_PERIOD_TEXT_ON_NAVY,
        anchor="ct",
    )
    # Row 3: the leave-year label repeated, left-aligned at each group start.
    year_label = f"{result['year']} Leave Balance"
    for index in range(len(categories)):
        group_left = _group_left(index, subcolumn_width)
        atlas.draw_text(fb, int(group_left), 70, year_label, FONT, "regular", PAY_PERIOD_TEXT_ON_NAVY, anchor="lt")
    # Row 4: one label per movement sub-column, centered under each group.
    # FONT (not HEADER_FONT) keeps the labels from overlapping on wide
    # many-bank sheets (the labels were measured against the atlas).
    for index in range(len(categories)):
        group_left = _group_left(index, subcolumn_width)
        for sub in range(_SUBCOLUMN_COUNT):
            center = int(group_left + sub * subcolumn_width + subcolumn_width / 2)
            atlas.draw_text(fb, center, 96, _SUBCOLUMN_LABELS[sub], FONT, "bold", PAY_PERIOD_TEXT_ON_NAVY, anchor="ct")

    # --- Data rows --------------------------------------------------------
    def shade_cell(x0: float, x1: float, y0: float, y1: float, sub: int) -> None:
        color = PAY_PERIOD_PALE_BLUE if sub == _BALANCE_SUBCOLUMN else PAY_PERIOD_CREAM
        fb.fill_rect(int(x0) + 1, int(y0) + 1, int(x1) - 1, int(y1) - 1, color)

    # --- Carry-over row (issue #128) --------------------------------------
    # The opening balances the year starts with, drawn as the first data row
    # above period 1: each category's Bal cell shows its opening balance and
    # the movement cells stay blank.
    cy0 = HEADER_HEIGHT
    cy1 = cy0 + CARRYOVER_HEIGHT
    carryover_center_y = int(cy0 + CARRYOVER_HEIGHT / 2)
    atlas.draw_text(
        fb,
        MARGIN + (NUM_COL + DATES_COL) // 2,
        carryover_center_y,
        CARRYOVER_LABEL,
        FONT,
        "regular",
        PAY_PERIOD_TEXT,
        anchor="cm",
    )
    carryover = result["carryover"]
    for group_index, category in enumerate(categories):
        group_left = _group_left(group_index, subcolumn_width)
        opening = float(carryover.get(category, 0.0))
        for sub in range(_SUBCOLUMN_COUNT):
            x0 = group_left + sub * subcolumn_width
            x1 = x0 + subcolumn_width
            shade_cell(x0, x1, cy0, cy1, sub)
            text = "" if sub != _BALANCE_SUBCOLUMN else _display(opening)
            center_x = int(x0 + subcolumn_width / 2)
            atlas.draw_text(fb, center_x, carryover_center_y, text, FONT, "regular", PAY_PERIOD_TEXT, anchor="cm")

    for row_index, period in enumerate(periods):
        y0 = HEADER_HEIGHT + CARRYOVER_HEIGHT + row_index * ROW_HEIGHT
        y1 = y0 + ROW_HEIGHT
        center_y = int(y0 + ROW_HEIGHT / 2)
        # # column.
        number = period.get("number")
        atlas.draw_text(
            fb,
            MARGIN + NUM_COL // 2,
            center_y,
            str(number if number is not None else row_index + 1),
            FONT,
            "regular",
            PAY_PERIOD_TEXT,
            anchor="cm",
        )
        # Dates column.
        dates = _dates_label(period)
        atlas.draw_text(
            fb, MARGIN + NUM_COL + DATES_COL // 2, center_y, dates, FONT, "regular", PAY_PERIOD_TEXT, anchor="cm"
        )
        # Per leave type: Earned / Used / Adj / Unavail / Bal.
        for group_index, category in enumerate(categories):
            group_left = _group_left(group_index, subcolumn_width)
            values = _subcolumn_values(period, category)
            for sub in range(_SUBCOLUMN_COUNT):
                x0 = group_left + sub * subcolumn_width
                x1 = x0 + subcolumn_width
                shade_cell(x0, x1, y0, y1, sub)
                value = values[sub]
                if value is None:
                    text = ""  # unknown stays unknown, never zero
                elif sub == _BALANCE_SUBCOLUMN:
                    text = _display(value)
                else:
                    text = "" if abs(value) < 1e-9 else _display(value)
                center_x = int(x0 + subcolumn_width / 2)
                atlas.draw_text(fb, center_x, center_y, text, FONT, "regular", PAY_PERIOD_TEXT, anchor="cm")

    # --- Totals row -------------------------------------------------------
    ty0 = HEADER_HEIGHT + CARRYOVER_HEIGHT + len(periods) * ROW_HEIGHT
    ty1 = ty0 + TOTALS_HEIGHT
    center_y = int(ty0 + TOTALS_HEIGHT / 2)
    fb.hline(MARGIN, width - MARGIN, ty0, PAY_PERIOD_GRID)
    atlas.draw_text(
        fb, MARGIN + (NUM_COL + DATES_COL) // 2, center_y, "Totals", HEADER_FONT, "bold", PAY_PERIOD_TEXT, anchor="cm"
    )
    for group_index, category in enumerate(categories):
        group_left = _group_left(group_index, subcolumn_width)
        values = _subcolumn_values(totals, category)
        for sub in range(_SUBCOLUMN_COUNT):
            x0 = group_left + sub * subcolumn_width
            x1 = x0 + subcolumn_width
            shade_cell(x0, x1, ty0, ty1, sub)
            value = values[sub]
            if value is None:
                text = ""  # unknown stays unknown, never zero
            elif sub == _BALANCE_SUBCOLUMN:
                text = _display(value)
            else:
                text = "" if abs(value) < 1e-9 else _display(value)
            center_x = int(x0 + subcolumn_width / 2)
            atlas.draw_text(fb, center_x, center_y, text, FONT, "bold", PAY_PERIOD_TEXT, anchor="cm")

    # --- Gridlines --------------------------------------------------------
    # # and Dates column separators.
    fb.vline(MARGIN + NUM_COL, HEADER_HEIGHT, bottom, PAY_PERIOD_GRID)
    fb.vline(MARGIN + NUM_COL + DATES_COL, HEADER_HEIGHT, bottom, PAY_PERIOD_GRID)
    for group_index in range(len(categories)):
        group_left = _group_left(group_index, subcolumn_width)
        for sub in range(1, _SUBCOLUMN_COUNT):
            fb.vline(int(group_left + sub * subcolumn_width), HEADER_HEIGHT, bottom, PAY_PERIOD_GRID)
    # Issue #128: a darker vertical border between each leave-type group.
    for group_index in range(1, len(categories)):
        fb.vline(int(_group_left(group_index, subcolumn_width)), HEADER_HEIGHT, bottom, PAY_PERIOD_GROUP_SEPARATOR)
    # Horizontal gridlines: the header boundary, the carry-over row boundary,
    # each period boundary, the totals row boundary and the bottom edge.
    fb.hline(MARGIN, width - MARGIN, HEADER_HEIGHT, PAY_PERIOD_GRID)
    for row_index in range(len(periods) + 1):
        y = HEADER_HEIGHT + CARRYOVER_HEIGHT + row_index * ROW_HEIGHT
        fb.hline(MARGIN, width - MARGIN, y, PAY_PERIOD_GRID)
    fb.hline(MARGIN, width - MARGIN, bottom, PAY_PERIOD_GRID)

    # The visible footer below the Totals gridline (one reserved row).
    _w, h = atlas.measure(FOOTER_TEXT, FONT, "regular")
    atlas.draw_text(
        fb, MARGIN, bottom + (ROW_HEIGHT + h) // 2 - 2, FOOTER_TEXT, FONT, "regular", PAY_PERIOD_TEXT, anchor="lt"
    )

    return ()


def _dates_label(period: dict) -> str:
    start = _short_date(period.get("start_date") or "")
    end = _short_date(period.get("end_date") or "")
    return f"{start} - {end}"


def _short_date(iso: str) -> str:
    import calendar

    if not iso:
        return ""
    try:
        year, month, day = (int(part) for part in iso.split("-"))
    except ValueError:
        return iso
    return f"{calendar.month_abbr[month]} {day}"


def build_pay_period_pdf(result: dict) -> bytes:
    """A vector PDF of the pay-period sheet (US-custom landscape page)."""
    from ..pdf_writer import FONT_HELVETICA, FONT_HELVETICA_BOLD, PdfCanvas, write_pdf
    from ..profiles import PAY_PERIOD_CREAM, PAY_PERIOD_PALE_BLUE

    categories = list(result["categories"])
    periods = list(result["periods"])
    totals = result["totals"]
    subcolumn_width = _subcolumn_width(len(categories))
    width = sheet_width(len(categories))
    bottom = HEADER_HEIGHT + CARRYOVER_HEIGHT + len(periods) * ROW_HEIGHT + TOTALS_HEIGHT
    page_height = bottom + ROW_HEIGHT + MARGIN
    canvas = PdfCanvas(width, page_height)

    # Navy header band.
    canvas.rect_fill(0, 0, width, HEADER_HEIGHT, color=PAY_PERIOD_NAVY)
    canvas.text(
        MARGIN + (NUM_COL + DATES_COL) / 2,
        14,
        "Pay Periods",
        TITLE_FONT,
        FONT_HELVETICA_BOLD,
        anchor="ct",
        color=PAY_PERIOD_TEXT_ON_NAVY,
    )
    for index, category in enumerate(categories):
        center = _group_left(index, subcolumn_width) + _SUBCOLUMN_COUNT * subcolumn_width / 2
        canvas.text(
            center,
            14,
            full_label(category),
            HEADER_FONT,
            FONT_HELVETICA_BOLD,
            anchor="ct",
            color=PAY_PERIOD_TEXT_ON_NAVY,
        )
    # Row 2 (issue #105): which leave types the report covers.
    canvas.text(
        width / 2,
        42,
        _covered_types_line(result),
        FONT,
        FONT_HELVETICA,
        anchor="ct",
        color=PAY_PERIOD_TEXT_ON_NAVY,
    )
    year_label = f"{result['year']} Leave Balance"
    for index in range(len(categories)):
        canvas.text(
            _group_left(index, subcolumn_width),
            70,
            year_label,
            FONT,
            FONT_HELVETICA,
            anchor="lt",
            color=PAY_PERIOD_TEXT_ON_NAVY,
        )
    for index in range(len(categories)):
        left = _group_left(index, subcolumn_width)
        for sub in range(_SUBCOLUMN_COUNT):
            canvas.text(
                left + sub * subcolumn_width + subcolumn_width / 2,
                96,
                _SUBCOLUMN_LABELS[sub],
                FONT,
                FONT_HELVETICA_BOLD,
                anchor="ct",
                color=PAY_PERIOD_TEXT_ON_NAVY,
            )

    def cell_fill(x0, x1, y0, y1, sub):
        canvas.rect_fill(
            x0, y0, x1 - x0, y1 - y0, color=PAY_PERIOD_PALE_BLUE if sub == _BALANCE_SUBCOLUMN else PAY_PERIOD_CREAM
        )

    # Issue #128: the opening-balance (carry-over) row above period 1.
    cy0 = HEADER_HEIGHT
    cy1 = cy0 + CARRYOVER_HEIGHT
    canvas.text(
        MARGIN + (NUM_COL + DATES_COL) / 2,
        cy0 + CARRYOVER_HEIGHT / 2,
        CARRYOVER_LABEL,
        FONT,
        FONT_HELVETICA,
        anchor="ct",
    )
    carryover = result["carryover"]
    for group_index, category in enumerate(categories):
        left = _group_left(group_index, subcolumn_width)
        opening = float(carryover.get(category, 0.0))
        for sub in range(_SUBCOLUMN_COUNT):
            x0 = left + sub * subcolumn_width
            x1 = x0 + subcolumn_width
            cell_fill(x0, x1, cy0, cy1, sub)
            text = "" if sub != _BALANCE_SUBCOLUMN else _display(opening)
            canvas.text(x0 + subcolumn_width / 2, cy0 + CARRYOVER_HEIGHT / 2, text, FONT, FONT_HELVETICA, anchor="ct")

    for row_index, period in enumerate(periods):
        y0 = HEADER_HEIGHT + CARRYOVER_HEIGHT + row_index * ROW_HEIGHT
        y1 = y0 + ROW_HEIGHT
        canvas.text(
            MARGIN + NUM_COL / 2,
            y0 + ROW_HEIGHT / 2,
            str(period.get("number") or row_index + 1),
            FONT,
            FONT_HELVETICA,
            anchor="ct",
        )
        canvas.text(
            MARGIN + NUM_COL + DATES_COL / 2,
            y0 + ROW_HEIGHT / 2,
            _dates_label(period),
            FONT,
            FONT_HELVETICA,
            anchor="ct",
        )
        for group_index, category in enumerate(categories):
            left = _group_left(group_index, subcolumn_width)
            values = _subcolumn_values(period, category)
            for sub in range(_SUBCOLUMN_COUNT):
                x0 = left + sub * subcolumn_width
                x1 = x0 + subcolumn_width
                cell_fill(x0, x1, y0, y1, sub)
                value = values[sub]
                if value is None:
                    text = ""  # unknown stays unknown, never zero
                elif sub == _BALANCE_SUBCOLUMN:
                    text = _display(value)
                else:
                    text = "" if abs(value) < 1e-9 else _display(value)
                canvas.text(x0 + subcolumn_width / 2, y0 + ROW_HEIGHT / 2, text, FONT, FONT_HELVETICA, anchor="ct")

    ty0 = HEADER_HEIGHT + CARRYOVER_HEIGHT + len(periods) * ROW_HEIGHT
    canvas.text(
        MARGIN + (NUM_COL + DATES_COL) / 2,
        ty0 + TOTALS_HEIGHT / 2,
        "Totals",
        HEADER_FONT,
        FONT_HELVETICA_BOLD,
        anchor="ct",
    )
    for group_index, category in enumerate(categories):
        left = _group_left(group_index, subcolumn_width)
        values = _subcolumn_values(totals, category)
        for sub in range(_SUBCOLUMN_COUNT):
            x0 = left + sub * subcolumn_width
            x1 = x0 + subcolumn_width
            cell_fill(x0, x1, ty0, ty0 + TOTALS_HEIGHT, sub)
            value = values[sub]
            if value is None:
                text = ""  # unknown stays unknown, never zero
            elif sub == _BALANCE_SUBCOLUMN:
                text = _display(value)
            else:
                text = "" if abs(value) < 1e-9 else _display(value)
            canvas.text(x0 + subcolumn_width / 2, ty0 + TOTALS_HEIGHT / 2, text, FONT, FONT_HELVETICA_BOLD, anchor="ct")

    # Gridlines.
    canvas.line(MARGIN, HEADER_HEIGHT, width - MARGIN, HEADER_HEIGHT, color=PAY_PERIOD_GRID)
    for row_index in range(len(periods) + 1):
        y = HEADER_HEIGHT + CARRYOVER_HEIGHT + row_index * ROW_HEIGHT
        canvas.line(MARGIN, y, width - MARGIN, y, color=PAY_PERIOD_GRID)
    canvas.line(MARGIN, bottom, width - MARGIN, bottom, color=PAY_PERIOD_GRID)
    # The visible footer below the Totals gridline (one reserved row).
    canvas.text(MARGIN, bottom + ROW_HEIGHT / 2 + 3, FOOTER_TEXT, FONT, FONT_HELVETICA, anchor="lt")
    for x in [MARGIN + NUM_COL, MARGIN + NUM_COL + DATES_COL]:
        canvas.line(x, HEADER_HEIGHT, x, bottom, color=PAY_PERIOD_GRID)
    for group_index in range(len(categories)):
        left = _group_left(group_index, subcolumn_width)
        for sub in range(1, _SUBCOLUMN_COUNT):
            canvas.line(
                left + sub * subcolumn_width, HEADER_HEIGHT, left + sub * subcolumn_width, bottom, color=PAY_PERIOD_GRID
            )
    # Issue #128: a darker vertical border between each leave-type group.
    for group_index in range(1, len(categories)):
        x = _group_left(group_index, subcolumn_width)
        canvas.line(x, HEADER_HEIGHT, x, bottom, color=PAY_PERIOD_GROUP_SEPARATOR)

    return write_pdf(width, page_height, canvas.content(), producer="use-or-lose", creation_date="")
