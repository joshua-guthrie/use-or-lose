"""The pure-standard-library shared renderer (Row 8, 8A2).

``render_png`` and ``render_calendar_pdf`` produce byte-identical output for
identical (typed result + profile + renderer_version + assets_version) inputs.
No wall clock, subprocess, OS font, DPI or theme enters the generation path.
"""

from __future__ import annotations

from .atlas import Atlas
from .atlas_data import ATLAS_VERSION
from .calendar_pdf import build_calendar_pdf, render_calendar_pdf
from .layouts.analytics import (
    draw_cumulative,
    draw_heatmap_month,
    draw_heatmap_year,
    draw_lifecycle,
    draw_seasonality,
    heatmap_month_height,
    heatmap_year_height,
)
from .layouts.balance import draw_balance, draw_comparison
from .layouts.month import draw_month
from .png_writer import write_png
from .primitives import Framebuffer
from .profiles import PROFILE_BY_NAME, profile_height

RENDERER_VERSION = "1"

__all__ = [
    "ATLAS_VERSION",
    "RENDERER_VERSION",
    "PROFILE_BY_NAME",
    "Profile",
    "HitRegion",
    "render_png",
    "render_calendar_pdf",
    "build_calendar_pdf",
]

_HEIGHT_POLICY = {
    "balance": ("balance-1610", "fixed"),
    "comparison": ("balance-1610", "fixed"),
    "month": ("month-1920", "fixed"),
    "seasonality": ("analytics-1610", "bars"),
    "lifecycle": ("analytics-1610", "bars"),
    "heatmap": ("analytics-1610", "heatmap"),
    "cumulative": ("analytics-1610", "fixed"),
}

_DRAWERS = {
    "balance": draw_balance,
    "comparison": draw_comparison,
    "month": draw_month,
    "seasonality": draw_seasonality,
    "lifecycle": draw_lifecycle,
    "heatmap": draw_heatmap_year,
    "cumulative": draw_cumulative,
}


def _dimensions(family: str, profile_name: str, result: dict) -> tuple[int, int]:
    profile = PROFILE_BY_NAME[profile_name]
    if family == "heatmap":
        rows = list(result.get("rows", []))
        if result.get("view") == "month":
            return profile.width, heatmap_month_height(rows)
        return profile.width, heatmap_year_height(rows)
    if family == "seasonality" or family == "lifecycle":
        return profile.width, 700
    return profile.width, profile_height(profile)


def render_png(payload: dict) -> bytes:
    """Render one typed result to a byte-reproducible PNG.

    ``payload`` is the byte-parity envelope produced by
    ``report_data.result_payload``: ``{"family", "profile", "renderer_version",
    "assets_version", "result"}``.
    """
    family = payload["family"]
    profile_name = payload.get("profile") or _HEIGHT_POLICY[family][0]
    result = payload["result"]
    profile = PROFILE_BY_NAME[profile_name]
    width, height = _dimensions(family, profile_name, result)
    fb = Framebuffer(width, height, profile.palette)
    atlas = Atlas()
    if family == "heatmap":
        if result.get("view") == "month":
            draw_heatmap_month(fb, result, profile, atlas)
        else:
            draw_heatmap_year(fb, result, profile, atlas)
    else:
        _DRAWERS[family](fb, result, profile, atlas)
    return write_png(width, height, fb.palette, fb.index_rows)
