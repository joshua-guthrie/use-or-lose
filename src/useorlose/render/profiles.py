"""Fixed renderer profiles (Row 8, 8A2).

Each profile pins the output format, canvas width, and the exact indexed
palette. The shared renderer only ever renders at these named profiles; screen
size, DPI and theme never enter the generation path.
"""

from __future__ import annotations

from dataclasses import dataclass


def _hex(value: str) -> tuple[int, int, int]:
    value = value.lstrip("#")
    return (int(value[0:2], 16), int(value[2:4], 16), int(value[4:6], 16))


# Balance/comparison palette (matches chart_style).
BACKGROUND = _hex("#FFFFFF")
TEXT = _hex("#000000")
BORDER = _hex("#808080")
GRID_MAJOR = _hex("#8F8F8F")
GRID_MINOR = _hex("#A9A9A9")
BLUE = _hex("#4F81BD")
RED = _hex("#C0504D")

SERIES_COLORS = (BLUE, _hex("#82A9D1"), RED, _hex("#D99694"), _hex("#8064A2"), _hex("#4BACC6"))

# Month report palette (matches useorlose_month_report_graphic/report.py).
MONTH_TEXT = _hex("#1f2937")
MONTH_MUTED = _hex("#64748b")
MONTH_BORDER = _hex("#94a3b8")
MONTH_GRID = _hex("#cbd5e1")
MONTH_HEADER = _hex("#f1f5f9")
MONTH_OUTSIDE = _hex("#f8fafc")
MONTH_WEEKEND = _hex("#fafafa")
MONTH_HOLIDAY_FILL = _hex("#fff7ed")
MONTH_HOLIDAY_STROKE = _hex("#f97316")
MONTH_PAYDAY_FILL = _hex("#eff6ff")
MONTH_PAYDAY_STROKE = _hex("#2563eb")
MONTH_PAY_PERIOD_STROKE = _hex("#16a34a")
MONTH_TODAY_FILL = _hex("#fefce8")
MONTH_TODAY_STROKE = _hex("#ca8a04")
MONTH_HOLIDAY_TEXT = _hex("#9a3412")
MONTH_SEPARATOR = _hex("#e5e7eb")

# Pay-period report palette (issue #83): navy header, cream Earned/Used,
# pale-blue Bal, cool-gray grid.
PAY_PERIOD_BACKGROUND = _hex("#FFFFFF")
PAY_PERIOD_TEXT = _hex("#0B1B33")
PAY_PERIOD_TEXT_ON_NAVY = _hex("#FFFFFF")
PAY_PERIOD_NAVY = _hex("#0B1B33")
PAY_PERIOD_CREAM = _hex("#FFFBE6")
PAY_PERIOD_PALE_BLUE = _hex("#E8EEF5")
PAY_PERIOD_GRID = _hex("#D0D7E2")
# Issue #128: the darker vertical border drawn between leave-type column
# groups (subtle against the 1px cool-gray grid, clearly darker).
PAY_PERIOD_GROUP_SEPARATOR = _hex("#64748B")


def _heatmap_ramp() -> tuple[tuple[int, int, int], ...]:
    """Discrete BLUE-over-white alpha ramp for the heatmap cells (16 steps)."""
    ramp: list[tuple[int, int, int]] = []
    for step in range(16):
        alpha = step / 15
        blend = tuple(int(round(255 - (255 - BLUE[i]) * alpha)) for i in range(3))
        if blend not in ramp:
            ramp.append(blend)
    return tuple(ramp)


_HEATMAP_RAMP = _heatmap_ramp()


def heatmap_color(value: float, maximum: float) -> tuple[int, int, int]:
    """Map a cell value to a discrete ramp entry (matching the Qt alpha ramp)."""
    if value <= 0 or maximum <= 0:
        return BACKGROUND
    alpha = 0.2 + 0.8 * min(1.0, value / maximum)
    step = int(round(alpha * 15))
    step = max(0, min(15, step))
    return _HEATMAP_RAMP[step]


def _palette(*colors: tuple[int, int, int]) -> tuple[tuple[int, int, int], ...]:
    seen: list[tuple[int, int, int]] = []
    for color in colors:
        if color not in seen:
            seen.append(color)
    return tuple(seen)


BALANCE_PALETTE = _palette(BACKGROUND, TEXT, BORDER, GRID_MAJOR, GRID_MINOR, BLUE, RED)
ANALYTICS_PALETTE = _palette(BACKGROUND, TEXT, BORDER, GRID_MAJOR, GRID_MINOR, *SERIES_COLORS, *_heatmap_ramp())
PAY_PERIOD_PALETTE = _palette(
    PAY_PERIOD_BACKGROUND,
    PAY_PERIOD_TEXT,
    PAY_PERIOD_TEXT_ON_NAVY,
    PAY_PERIOD_NAVY,
    PAY_PERIOD_CREAM,
    PAY_PERIOD_PALE_BLUE,
    PAY_PERIOD_GRID,
    PAY_PERIOD_GROUP_SEPARATOR,
)
MONTH_PALETTE = _palette(
    BACKGROUND,
    MONTH_TEXT,
    MONTH_MUTED,
    MONTH_BORDER,
    MONTH_GRID,
    MONTH_HEADER,
    MONTH_OUTSIDE,
    MONTH_WEEKEND,
    MONTH_HOLIDAY_FILL,
    MONTH_HOLIDAY_STROKE,
    MONTH_PAYDAY_FILL,
    MONTH_PAYDAY_STROKE,
    MONTH_PAY_PERIOD_STROKE,
    MONTH_TODAY_FILL,
    MONTH_TODAY_STROKE,
    MONTH_HOLIDAY_TEXT,
    MONTH_SEPARATOR,
)


@dataclass(frozen=True)
class Profile:
    name: str
    format: str
    width: int
    height_policy: str
    palette: tuple[tuple[int, int, int], ...]
    page: str | None
    # Issue #114: integer CANVAS draw scale. A scale > 1 re-renders the chart
    # natively at a k-times-larger canvas: every primitive coordinate,
    # stroke width and glyph size is scaled during the draw, so the output
    # has genuinely more detail (the text is drawn from the corresponding
    # larger atlas glyphs, never pixel-replicated). scale=1 profiles take
    # the byte-identical path every existing golden uses.
    scale: int = 1


PROFILES = {
    "balance-1610": Profile("balance-1610", "PNG", 1610, "fixed", BALANCE_PALETTE, None),
    "analytics-1610": Profile("analytics-1610", "PNG", 1610, "bars", ANALYTICS_PALETTE, None),
    "month-1920": Profile("month-1920", "PNG", 1920, "fixed", MONTH_PALETTE, None),
    "pay-period-2200": Profile("pay-period-2200", "PNG", 2200, "fixed", PAY_PERIOD_PALETTE, None),
    "calendar-usletter": Profile("calendar-usletter", "PDF", 792, "fixed", (), "US Letter landscape"),
    # Issue #114 hi-res profiles: a true re-render at 4x canvas for the
    # zoomable chart families (the full-screen viewer and the pay-period
    # inline pinch) and 2x for the month graphic (Share only - the month
    # report has no zoom). The names encode the output width; the width
    # field stays the standard canvas width and the scale field multiplies
    # the whole draw.
    "balance-6440": Profile("balance-6440", "PNG", 1610, "fixed", BALANCE_PALETTE, None, 4),
    "analytics-6440": Profile("analytics-6440", "PNG", 1610, "bars", ANALYTICS_PALETTE, None, 4),
    "month-3840": Profile("month-3840", "PNG", 1920, "fixed", MONTH_PALETTE, None, 2),
    "pay-period-8800": Profile("pay-period-8800", "PNG", 2200, "fixed", PAY_PERIOD_PALETTE, None, 4),
    "heatmap-monthly-3456": Profile("heatmap-monthly-3456", "PNG", 864, "heatmap", ANALYTICS_PALETTE, None, 4),
}

PROFILE_BY_NAME = PROFILES

BALANCE_HEIGHT = 1180
ANALYTICS_HEIGHT = 1000
MONTH_HEIGHT = 1080


def profile_height(profile: Profile) -> int:
    if profile.name in ("balance-1610", "balance-6440"):
        return BALANCE_HEIGHT
    if profile.name in ("month-1920", "month-3840"):
        return MONTH_HEIGHT
    return ANALYTICS_HEIGHT
