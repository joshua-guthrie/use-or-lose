"""Analytics-chart entry points for the desktop analytics companion.

The desktop Analytics window computes its own view-model data
(``useorlose_analytics.analytics.analyze_leave_year`` and the planning /
cumulative models) rather than the typed results ``report_data.build_report``
produces for the phone and CLI surfaces. These helpers render that desktop
view-model data through the *same* shared-renderer drawers and ``write_png`` so
the Analytics Save PNG writes byte-reproducible shared-renderer bytes instead
of a Qt ``QPixmap.save`` re-encode.

Output is pure standard library (indexed framebuffer + committed glyph atlas),
so two calls with equal inputs return identical bytes. The chart types covered
here are the ones with an existing shared drawer:

- horizontal grouped bars  -> ``layouts.analytics.draw_horizontal_bars``
- calendar heatmap (year/month) -> ``draw_heatmap_year`` / ``draw_heatmap_month``
- cumulative usage curve -> ``draw_cumulative``

The What-if planner line chart and the vertical grouped-bar chart have no
shared drawer and are intentionally not covered here (see the desktop
Analytics consolidation passdown).
"""

from __future__ import annotations

from .atlas import Atlas
from .layouts.analytics import (
    draw_cumulative,
    draw_heatmap_month,
    draw_heatmap_year,
    draw_horizontal_bars,
    heatmap_month_height,
    heatmap_year_height,
)
from .png_writer import write_png
from .primitives import Framebuffer
from .profiles import PROFILE_BY_NAME, profile_height

__all__ = [
    "render_horizontal_bars_png",
    "render_heatmap_png",
    "render_cumulative_png",
]


def _maximum(rows: list[dict]) -> float:
    """The heatmap ramp's denominator, matching the analytics view-model."""
    try:
        return max(float(row.get("full_day_total") or 0) for row in rows) or 1.0
    except (TypeError, ValueError):
        return 1.0


def render_horizontal_bars_png(
    title: str,
    rows: list[dict],
    label_key: str,
    series: list[tuple[str, str]],
    *,
    height: int = 700,
) -> bytes:
    """Render one grouped horizontal-bar chart (seasonality / monthly lifecycle)."""
    profile = PROFILE_BY_NAME["analytics-1610"]
    fb = Framebuffer(profile.width, height, profile.palette)
    atlas = Atlas()
    draw_horizontal_bars(
        fb,
        title,
        list(rows),
        label_key,
        [tuple(item) for item in series],
        height,
        atlas,
    )
    return write_png(fb.width, fb.height, fb.palette, fb.index_rows)


def render_heatmap_png(
    title: str,
    rows: list[dict],
    *,
    view: str = "year",
    maximum: float | None = None,
) -> bytes:
    """Render one calendar heatmap ("year" at a glance or "month" calendars)."""
    profile = PROFILE_BY_NAME["analytics-1610"]
    rows = list(rows)
    result = {"title": title, "rows": rows, "view": view, "maximum": maximum if maximum is not None else _maximum(rows)}
    height = heatmap_month_height(rows) if view == "month" else heatmap_year_height(rows)
    fb = Framebuffer(profile.width, height, profile.palette)
    atlas = Atlas()
    if view == "month":
        draw_heatmap_month(fb, result, profile, atlas)
    else:
        draw_heatmap_year(fb, result, profile, atlas)
    return write_png(fb.width, fb.height, fb.palette, fb.index_rows)


def render_cumulative_png(title: str, summary: dict, points: list[dict]) -> bytes:
    """Render one cumulative used-hours curve for a leave year."""
    profile = PROFILE_BY_NAME["analytics-1610"]
    result = {"title": title, "summary": dict(summary), "points": list(points)}
    fb = Framebuffer(profile.width, profile_height(profile), profile.palette)
    atlas = Atlas()
    draw_cumulative(fb, result, profile, atlas)
    return write_png(fb.width, fb.height, fb.palette, fb.index_rows)
