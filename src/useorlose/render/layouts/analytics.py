"""Analytics layouts: seasonality bars, heatmaps, cumulative (8A2)."""

from __future__ import annotations

from datetime import date as _date
from datetime import timedelta as _timedelta
from decimal import Decimal
from math import ceil
from typing import Any

from ...report_format import format_hours_compact
from ..atlas import Atlas
from ..primitives import Framebuffer, HitRegion
from ..profiles import (
    BACKGROUND,
    BLUE,
    BORDER,
    GRID_MAJOR,
    RED,
    SERIES_COLORS,
    TEXT,
    heatmap_color,
)
from . import x_positions

WIDTH = 1610

# Issue #85: the monthly-calendar heatmap uses a fixed 12 h intensity maximum
# ("everyone works 8 h days", so 12 h gives headroom), not the year's data max.
MONTHLY_SCALE_MAX = 12.0

# The monthly-calendar heatmap is a portrait 3x4 grid (like the 864x1152
# sample), so it renders at a narrower width than the year strip.
MONTHLY_WIDTH = 864


def _float(row: dict, key: str) -> float:
    try:
        return float(row.get(key) or 0)
    except (TypeError, ValueError):
        return 0.0


def _display(value: Any) -> str:
    # D4 (#183): compact hour text - hundredths with ties away from zero,
    # trailing zeros trimmed. Never rounds to tenths.
    return format_hours_compact(value)


def _bar_label(row: dict, key: str) -> str:
    """The D4 text of one bar's value.

    Decimal inputs (the Analytics net view's exact Other projection) format
    from the exact value, so a value just below an exact tie can never be
    pushed across it by the float conversion that only drives bar geometry.
    Float/int inputs format exactly as before.
    """
    raw = row.get(key)
    if isinstance(raw, Decimal):
        return _display(raw)
    return _display(_float(row, key))


def _title(fb: Framebuffer, atlas: Atlas, title: str) -> None:
    atlas.draw_text(fb, WIDTH // 2, 30, title, 24, "bold", TEXT, anchor="ct")


def _legend(fb: Framebuffer, atlas: Atlas, series: list[tuple[str, str]], left: int) -> None:
    x = left
    for index, (_key, label) in enumerate(series):
        color = SERIES_COLORS[index % len(SERIES_COLORS)]
        fb.fill_rect(x, 103, x + 22, 119, color)
        atlas.draw_text(fb, x + 29, 96, label, 10, "regular", TEXT, anchor="lt")
        x += 245


def draw_horizontal_bars(
    fb: Framebuffer,
    title: str,
    rows: list[dict],
    label_key: str,
    series: list[tuple[str, str]],
    height: int,
    atlas: Atlas,
) -> tuple[HitRegion, ...]:
    _title(fb, atlas, title)
    left, top, right, bottom = 190, 145, WIDTH - 65, height - 80
    values = [_float(row, key) for row in rows for key, _label in series]
    minimum = min([0.0, *values])
    maximum = max([0.0, *values])
    if abs(maximum - minimum) < 1e-9:
        maximum = 1.0
    padding = (maximum - minimum) * 0.08
    if minimum < 0:
        minimum -= padding
    maximum += padding

    for tick in range(6):
        x = int(round(left + (right - left) * tick / 5))
        fb.vline(x, top, bottom, GRID_MAJOR)
        tick_value = minimum + (maximum - minimum) * tick / 5
        atlas.draw_text(fb, x, bottom + 8, _display(tick_value), 10, "regular", TEXT, anchor="ct")

    zero_x = left + (0 - minimum) / (maximum - minimum) * (right - left)
    fb.vline(int(zero_x), top, bottom, BORDER)

    row_height = (bottom - top) / max(1, len(rows))
    bar_height = max(3.0, min(22.0, row_height * 0.72 / max(1, len(series))))
    hit_regions: list[HitRegion] = []
    for row_index, row in enumerate(rows):
        center_y = int(round(top + row_height * (row_index + 0.5)))
        atlas.draw_text(fb, left - 25, center_y, str(row.get(label_key, "")), 10, "regular", TEXT, anchor="rm")
        for series_index, (key, _label) in enumerate(series):
            value = _float(row, key)
            y = int(round(center_y + (series_index - (len(series) - 1) / 2) * bar_height - bar_height / 2))
            value_x = left + (value - minimum) / (maximum - minimum) * (right - left)
            bar_left = min(zero_x, value_x)
            width = max(1, int(abs(value_x - zero_x)))
            color = SERIES_COLORS[series_index % len(SERIES_COLORS)]
            fb.fill_rect(int(bar_left), y, int(bar_left) + width, y + max(1, int(bar_height - 2)), color)
            if abs(value) > 1e-9:
                # The label is the exact D4 text (Decimal inputs format from
                # the exact value); the bar position keeps the float.
                atlas.draw_text(fb, int(value_x) + 5, y - 2, _bar_label(row, key), 10, "regular", TEXT, anchor="lt")
        hit_regions.append(
            HitRegion(
                f"{label_key}={row.get(label_key, '')}",
                (left, center_y - int(row_height / 2), right, center_y + int(row_height / 2)),
            )
        )

    _legend(fb, atlas, series, left)
    fb.frame_rect(left, top, right, bottom, BORDER, 2)
    return tuple(hit_regions)


def draw_seasonality(fb: Framebuffer, result: dict, profile, atlas: Atlas) -> tuple[HitRegion, ...]:
    series = [tuple(item) for item in result["series"]]
    return draw_horizontal_bars(fb, result["title"], list(result["rows"]), result["label_key"], series, 700, atlas)


def _heatmap_title(fb: Framebuffer, atlas: Atlas, title: str) -> None:
    atlas.draw_text(fb, fb.width // 2, 30, title, 24, "bold", TEXT, anchor="ct")


_WEEKDAY_NAMES = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")


def _year_grid_layout(weeks: int) -> tuple[int, int]:
    """Cell size and the left x of the year strip's week grid.

    The day-of-week labels sit in a 15 px gutter just left of the grid; the
    grid itself is centered under the title (WIDTH // 2), so a year whose weeks
    do not fill the full band still sits flush under the heading instead of
    hugging the left margin.
    """
    band = WIDTH - 2 * 88
    cell = min(24, max(10, int(band / weeks)))
    grid_width = weeks * cell
    left = (WIDTH - grid_width) // 2
    return cell, left


def _heatmap_grid_bounds(rows: list[dict], first_weekday: int) -> tuple[_date, int]:
    """The Monday grid start and week count for the year strip.

    Weeks start on ``first_weekday`` (0=Monday .. 6=Sunday), so a leave year
    that opens on the configured first weekday has no leading partial column;
    the bounds are computed from the stored inclusive start/end dates.
    """
    parsed = sorted((_date.fromisoformat(str(row["date"])), row) for row in rows)
    first = parsed[0][0]
    last = parsed[-1][0]
    grid_start = first - _timedelta(days=(first.weekday() - first_weekday) % 7)
    weeks = ((last - grid_start).days // 7) + 1
    return grid_start, weeks


def heatmap_year_height(rows: list[dict], first_weekday: int = 6) -> int:
    if not rows:
        return 340
    _grid_start, weeks = _heatmap_grid_bounds(rows, first_weekday)
    top = 125
    cell, _left = _year_grid_layout(weeks)
    return top + 7 * cell + 30


def heatmap_month_height(rows: list[dict]) -> int:
    parsed = sorted((_date.fromisoformat(str(row["date"])), row) for row in rows)
    months = {(day.year, day.month) for day, _row in parsed}
    if not months:
        return 340
    columns = 4
    grid_rows = max(1, ceil(len(months) / columns))
    left, top, right = 60, 120, WIDTH - 60
    gap_x, gap_y = 40, 46
    slot_width = (right - left - (columns - 1) * gap_x) / columns
    cell = max(16, int((slot_width - 26) / 7))
    month_height = 34 + 22 + 6 * cell
    return top + grid_rows * month_height + max(0, grid_rows - 1) * gap_y + 50


def heatmap_monthly_height(rows: list[dict]) -> int:
    """Height of the 3x4 monthly-calendar heatmap (issue #85): title + summary
    + 3 columns x 4 rows of month panels + the 4-swatch legend."""
    parsed = sorted((_date.fromisoformat(str(row["date"])), row) for row in rows)
    months = {(day.year, day.month) for day, _row in parsed}
    if not months:
        return 340
    columns = 3
    grid_rows = max(1, ceil(len(months) / columns))
    left, top, right = 60, 150, MONTHLY_WIDTH - 60
    gap_x, gap_y = 30, 34
    slot_width = (right - left - (columns - 1) * gap_x) / columns
    cell = max(20, int((slot_width - 16) / 7))
    month_height = 32 + 20 + 6 * cell
    return top + grid_rows * month_height + max(0, grid_rows - 1) * gap_y + 70


def draw_heatmap_monthly(fb: Framebuffer, result: dict, profile, atlas: Atlas) -> tuple[HitRegion, ...]:
    """The issue #85 monthly-calendar heatmap: twelve month panels in a 3 x 4
    grid with visible day numbers, pastel fills, a summary line and a 4-swatch
    legend. Rendered below the year strip."""
    rows = list(result["rows"])
    _heatmap_title(fb, atlas, result["title"])
    maximum = float(result["maximum"]) or 1.0
    parsed = sorted((_date.fromisoformat(str(row["date"])), row) for row in rows)
    if not parsed:
        atlas.draw_text(fb, fb.width // 2, 200, "No heatmap data", 13, "regular", TEXT, anchor="ct")
        return ()

    active = sum(1 for _day, row in parsed if _float(row, "full_day_total") > 0)
    summary = f"Dated cells: {len(parsed)} ({active} with activity) \u2022 Maximum cell: {_display(maximum)} h"
    atlas.draw_text(fb, fb.width // 2, 65, summary, 13, "regular", TEXT, anchor="ct")

    months: dict[tuple[int, int], dict[_date, dict]] = {}
    for day, row in parsed:
        months.setdefault((day.year, day.month), {})[day] = row
    month_order = sorted(months)

    columns = 3
    left, top, right = 60, 150, fb.width - 60
    gap_x, gap_y = 30, 34
    slot_width = (right - left - (columns - 1) * gap_x) / columns
    cell = max(20, int((slot_width - 16) / 7))
    month_width = cell * 7
    month_title_height = 32
    weekday_height = 20
    month_height = month_title_height + weekday_height + 6 * cell

    hit_regions: list[HitRegion] = []
    for index, (year, month) in enumerate(month_order):
        column, row_index = index % columns, index // columns
        block_x = left + column * (slot_width + gap_x) + (slot_width - month_width) / 2
        block_y = top + row_index * (month_height + gap_y)
        month_start = _date(year, month, 1)
        next_month = _date(year + (month == 12), month % 12 + 1, 1)
        month_end = next_month - _timedelta(days=1)
        grid_start = month_start - _timedelta(days=month_start.weekday())

        atlas.draw_text(fb, int(block_x), int(block_y), month_start.strftime("%B %Y"), 15, "bold", TEXT, anchor="lt")
        for weekday_index, weekday in enumerate(("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")):
            atlas.draw_text(
                fb,
                int(block_x + weekday_index * cell + cell / 2),
                int(block_y + month_title_height - 2 + weekday_height / 2),
                weekday,
                9,
                "regular",
                TEXT,
                anchor="mm",
            )

        day_rows = months[(year, month)]
        for day_in_month in range(1, month_end.day + 1):
            day = _date(year, month, day_in_month)
            data = day_rows.get(day, {})
            week = (day - grid_start).days // 7
            x = int(block_x + day.weekday() * cell)
            y = int(block_y + month_title_height + weekday_height + week * cell)
            value = _float(data, "full_day_total")
            color = heatmap_color(value, MONTHLY_SCALE_MAX)
            fb.fill_rect(x, y, x + cell - 2, y + cell - 2, color)
            future = _float(data, "future_scheduled") > 0
            fb.frame_rect(x, y, x + cell - 2, y + cell - 2, RED if future else BORDER, 2 if future else 1)
            dark = value > 0 and value / MONTHLY_SCALE_MAX > 0.55
            atlas.draw_text(
                fb,
                int(x + cell / 2),
                int(y + cell / 2),
                str(day_in_month),
                9,
                "regular",
                BACKGROUND if dark else TEXT,
                anchor="mm",
            )
            hit_regions.append(HitRegion(f"date={day.isoformat()}", (x, y, x + cell - 2, y + cell - 2)))

    # 4-swatch legend (0 h ... 12 h, a fixed scale per issue #85).
    legend_y = top + ceil(len(month_order) / columns) * (month_height + gap_y)
    swatches = [0.15, 0.4, 0.65, 1.0]
    swatch_w = 22
    total_w = 4 * (swatch_w + 8)
    legend_x = fb.width // 2 - total_w // 2
    atlas.draw_text(fb, legend_x - 8, legend_y + 4, "0 h", 10, "regular", TEXT, anchor="rt")
    for i, frac in enumerate(swatches):
        x = legend_x + i * (swatch_w + 8)
        fb.fill_rect(
            x, legend_y, x + swatch_w, legend_y + 14, heatmap_color(MONTHLY_SCALE_MAX * frac, MONTHLY_SCALE_MAX)
        )
    atlas.draw_text(
        fb, legend_x + total_w + 8, legend_y + 4, f"{_display(MONTHLY_SCALE_MAX)} h", 10, "regular", TEXT, anchor="lt"
    )

    return tuple(hit_regions)


def draw_heatmap_year(fb: Framebuffer, result: dict, profile, atlas: Atlas) -> tuple[HitRegion, ...]:
    rows = list(result["rows"])
    _heatmap_title(fb, atlas, result["title"])
    maximum = float(result["maximum"]) or 1.0
    if not rows:
        atlas.draw_text(fb, WIDTH // 2, 200, "No heatmap data", 13, "regular", TEXT, anchor="ct")
        return ()
    first_weekday = int(result.get("first_weekday", 6))
    parsed = sorted((_date.fromisoformat(str(row["date"])), row) for row in rows)
    grid_start, weeks = _heatmap_grid_bounds(rows, first_weekday)
    top = 125
    cell, left = _year_grid_layout(weeks)

    # Day-of-week labels follow the configured first weekday (Sun-first by
    # default, so a Sunday-opening leave year starts flush at column 0).
    for row_index in range(7):
        weekday = _WEEKDAY_NAMES[(first_weekday + row_index) % 7]
        atlas.draw_text(fb, left - 15, top + row_index * cell + cell // 2, weekday, 9, "regular", TEXT, anchor="rm")

    # Draw the full rectangular grid: every (week, weekday) slot gets a cell,
    # with padding before the first / after the last date left blank so the
    # seven rows share one left and right edge (issue #85 image review).
    data_by_date: dict[_date, dict] = {day: row for day, row in parsed}
    hit_regions: list[HitRegion] = []
    last_month = None
    for week in range(weeks):
        for row_index in range(7):
            day = grid_start + _timedelta(days=week * 7 + row_index)
            data = data_by_date.get(day)
            x, y = left + week * cell, top + row_index * cell
            value = _float(data, "full_day_total") if data is not None else 0.0
            future = data is not None and _float(data, "future_scheduled") > 0
            fb.fill_rect(x, y, x + cell - 2, y + cell - 2, heatmap_color(value, maximum))
            fb.frame_rect(x, y, x + cell - 2, y + cell - 2, RED if future else BORDER, 2 if future else 1)
            if data is None:
                continue
            month_key = day.strftime("%Y-%m")
            if month_key != last_month and day.day <= 7:
                atlas.draw_text(fb, x, top - 26, day.strftime("%b %Y"), 9, "regular", TEXT, anchor="lt")
                last_month = month_key
            hit_regions.append(HitRegion(f"date={day.isoformat()}", (x, y, x + cell - 2, y + cell - 2)))
    return tuple(hit_regions)


def draw_heatmap_month(fb: Framebuffer, result: dict, profile, atlas: Atlas) -> tuple[HitRegion, ...]:
    rows = list(result["rows"])
    _heatmap_title(fb, atlas, result["title"])
    maximum = float(result["maximum"]) or 1.0
    parsed = sorted((_date.fromisoformat(str(row["date"])), row) for row in rows)
    if not parsed:
        atlas.draw_text(fb, WIDTH // 2, 200, "No heatmap data", 13, "regular", TEXT, anchor="ct")
        return ()
    months: dict[tuple[int, int], dict[_date, dict]] = {}
    for day, row in parsed:
        months.setdefault((day.year, day.month), {})[day] = row
    month_order = sorted(months)

    columns = 4
    left, top, right = 60, 120, WIDTH - 60
    gap_x, gap_y = 40, 46
    slot_width = (right - left - (columns - 1) * gap_x) / columns
    cell = max(16, int((slot_width - 26) / 7))
    month_width = cell * 7
    month_title_height = 34
    weekday_height = 22
    month_height = month_title_height + weekday_height + 6 * cell

    hit_regions: list[HitRegion] = []
    for index, (year, month) in enumerate(month_order):
        column, row_index = index % columns, index // columns
        block_x = left + column * (slot_width + gap_x) + (slot_width - month_width) / 2
        block_y = top + row_index * (month_height + gap_y)
        month_start = _date(year, month, 1)
        next_month = _date(year + (month == 12), month % 12 + 1, 1)
        month_end = next_month - _timedelta(days=1)
        grid_start = month_start - _timedelta(days=month_start.weekday())

        atlas.draw_text(fb, int(block_x), int(block_y), month_start.strftime("%B %Y"), 15, "bold", TEXT, anchor="lt")
        for weekday_index, weekday in enumerate(("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")):
            atlas.draw_text(
                fb,
                int(block_x + weekday_index * cell + cell / 2),
                int(block_y + month_title_height - 2 + weekday_height / 2),
                weekday,
                9,
                "regular",
                TEXT,
                anchor="mm",
            )

        day_rows = months[(year, month)]
        for day_in_month in range(1, month_end.day + 1):
            day = _date(year, month, day_in_month)
            data = day_rows.get(day, {})
            week = (day - grid_start).days // 7
            x = int(block_x + day.weekday() * cell)
            y = int(block_y + month_title_height + weekday_height + week * cell)
            value = _float(data, "full_day_total")
            color = heatmap_color(value, maximum)
            fb.fill_rect(x, y, x + cell - 2, y + cell - 2, color)
            future = _float(data, "future_scheduled") > 0
            fb.frame_rect(x, y, x + cell - 2, y + cell - 2, RED if future else BORDER, 2 if future else 1)
            dark = value > 0 and value / maximum > 0.55
            atlas.draw_text(
                fb, x + 3, y + 1, str(day_in_month), 8, "regular", BACKGROUND if dark else TEXT, anchor="lt"
            )
            if future:
                atlas.draw_text(
                    fb, x + cell - 5, y + cell - 6, "F", 8, "regular", BACKGROUND if dark else RED, anchor="rb"
                )
            hit_regions.append(HitRegion(f"date={day.isoformat()}", (x, y, x + cell - 2, y + cell - 2)))
    return tuple(hit_regions)


def draw_cumulative(fb: Framebuffer, result: dict, profile, atlas: Atlas) -> tuple[HitRegion, ...]:
    atlas.draw_text(fb, WIDTH // 2, 15, result["title"], 21, "bold", TEXT, anchor="ct")
    summary = result["summary"]
    subtitle = f"{summary['start']} through {summary['end']} | Hours"
    atlas.draw_text(fb, WIDTH // 2, 65, subtitle, 13, "regular", TEXT, anchor="ct")

    rows = list(result["points"])
    height, top = 1000, 150
    left, right, bottom = 100, WIDTH - 45, height - 60
    values = [_float(row, "hours") for row in rows]
    maximum = max([1, *values]) * 1.08

    def y(value: float) -> int:
        return int(round(bottom - value / maximum * (bottom - top)))

    for tick in range(6):
        value = maximum * tick / 5
        yy = y(value)
        fb.hline(left, right, yy, GRID_MAJOR)
        atlas.draw_text(fb, left - 5, yy, _display(value), 13, "regular", TEXT, anchor="rm")
    fb.frame_rect(left, top, right, bottom, BORDER, 2)

    xs = x_positions(len(rows), left, right)
    for index in sorted({round(i * max(0, len(rows) - 1) / 5) for i in range(6)}):
        atlas.draw_text(fb, xs[index], bottom + 10, str(rows[index]["date"]), 13, "regular", TEXT, anchor="ct")

    # Legend.
    fb.hline(100, 142, 118, BLUE)
    atlas.draw_text(fb, 152, 104, "Cumulative used hours", 13, "regular", TEXT, anchor="lt")

    hit_regions: list[HitRegion] = []
    previous = None
    for index, row in enumerate(rows):
        value = _float(row, "hours")
        current = (xs[index], y(value))
        if previous is not None:
            fb.line(previous[0], previous[1], current[0], current[1], BLUE, 4)
        previous = current
        hit_regions.append(
            HitRegion(f"date={row['date']}", (current[0] - 2, current[1] - 2, current[0] + 2, current[1] + 2))
        )
    return tuple(hit_regions)
