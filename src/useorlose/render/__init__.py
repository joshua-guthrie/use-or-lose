"""The pure-standard-library shared renderer (Row 8, 8A2).

``render_png`` and ``render_calendar_pdf`` produce byte-identical output for
identical (typed result + profile + renderer_version + assets_version) inputs.
No wall clock, subprocess, OS font, DPI or theme enters the generation path.
"""

from __future__ import annotations

from .atlas import Atlas
from .atlas_data import ATLAS_VERSION
from .calendar import calendar_pdf_file_name, render_calendar, render_calendar_png
from .calendar_pdf import build_calendar_pdf, render_calendar_pdf
from .layouts.analytics import (
    MONTHLY_WIDTH,
    draw_cumulative,
    draw_heatmap_month,
    draw_heatmap_monthly,
    draw_heatmap_year,
    draw_seasonality,
    heatmap_month_height,
    heatmap_monthly_height,
    heatmap_year_height,
)
from .layouts.balance import draw_balance, draw_comparison
from .layouts.month import draw_month
from .layouts.pay_period import draw_pay_period, pay_period_height
from .png_writer import write_png
from .primitives import Framebuffer, HitRegion
from .profiles import PROFILE_BY_NAME, profile_height

RENDERER_VERSION = "1"

__all__ = [
    "ATLAS_VERSION",
    "RENDERER_VERSION",
    "PROFILE_BY_NAME",
    "Profile",
    "HitRegion",
    "render_png",
    "render_png_hit_regions",
    "render_png_with_hit_regions",
    "render_calendar",
    "render_calendar_png",
    "render_calendar_pdf",
    "build_calendar_pdf",
    "calendar_pdf_file_name",
    "render_pay_period_pdf",
]

_HEIGHT_POLICY = {
    "balance": ("balance-1610", "fixed"),
    "comparison": ("balance-1610", "fixed"),
    "month": ("month-1920", "fixed"),
    "seasonality": ("analytics-1610", "bars"),
    "heatmap": ("analytics-1610", "heatmap"),
    "cumulative": ("analytics-1610", "fixed"),
    "pay_period": ("pay-period-2200", "fixed"),
}

_DRAWERS = {
    "balance": draw_balance,
    "comparison": draw_comparison,
    "month": draw_month,
    "seasonality": draw_seasonality,
    "heatmap": draw_heatmap_year,
    "cumulative": draw_cumulative,
    "pay_period": draw_pay_period,
}


def _dimensions(family: str, profile_name: str, result: dict) -> tuple[int, int]:
    profile = PROFILE_BY_NAME[profile_name]
    if family == "heatmap":
        rows = list(result.get("rows", []))
        if result.get("view") == "month":
            return profile.width, heatmap_month_height(rows)
        if result.get("view") == "monthly":
            return MONTHLY_WIDTH, heatmap_monthly_height(rows)
        return profile.width, heatmap_year_height(rows, int(result.get("first_weekday", 6)))
    if family == "seasonality":
        return profile.width, 700
    if family == "pay_period":
        # H-8/ACCT-006 + I214: the sheet width follows the number of leave
        # types and the Other-column visibility (logical base-canvas units;
        # the profile scale multiplies it), so the measured sub-column
        # headers never overlap on many-bank sheets while the standard
        # two-bank canvas stays exactly 2200 px.
        from .layouts.pay_period import sheet_width as _pay_period_sheet_width

        return _pay_period_sheet_width(result), pay_period_height(len(result.get("periods", [])))
    return profile.width, profile_height(profile)


def _draw(payload: dict) -> tuple[Framebuffer, tuple[HitRegion, ...]]:
    """Draw one typed result and return the framebuffer + its hit regions.

    Shared by ``render_png``, ``render_png_hit_regions`` and
    ``render_png_with_hit_regions`` so the hit regions are always the exact
    geometry of the rendered bytes (same draw, same coordinate space), never
    a separate computation.

    Issue #114: when the profile's scale is > 1 the draw is a true
    re-render at a k-times-larger canvas - every primitive span, stroke
    width and glyph size is scaled while drawing (the atlas carries the
    larger glyph sizes), and the hit-region rects are scaled to match, so
    the zoom artifacts have genuinely more detail than the standard chart.
    scale=1 profiles (all existing goldens) take the byte-identical path.
    """
    family = payload["family"]
    profile_name = payload.get("profile") or _HEIGHT_POLICY[family][0]
    result = payload["result"]
    profile = PROFILE_BY_NAME[profile_name]
    width, height = _dimensions(family, profile_name, result)
    fb = Framebuffer(width, height, profile.palette, scale=profile.scale)
    atlas = Atlas(scale=profile.scale)
    if family == "heatmap":
        if result.get("view") == "month":
            regions = draw_heatmap_month(fb, result, profile, atlas)
        elif result.get("view") == "monthly":
            regions = draw_heatmap_monthly(fb, result, profile, atlas)
        else:
            regions = draw_heatmap_year(fb, result, profile, atlas)
    else:
        regions = _DRAWERS[family](fb, result, profile, atlas)
    if profile.scale > 1:
        regions = _scale_regions(regions, profile.scale)
    return fb, regions


def _scale_regions(regions: tuple[HitRegion, ...], scale: int) -> tuple[HitRegion, ...]:
    """Scale hit-region rects onto the k-times-larger canvas.

    The drawers return inclusive base-canvas rects, and the scaled
    primitives expand an inclusive base span ``[x0..x1]`` to the canvas
    pixels ``[x0*k .. (x1+1)*k - 1]``; the region rects follow the same
    expansion so they stay the exact geometry of the rendered bytes.
    """
    return tuple(
        HitRegion(
            region.key,
            (
                region.rect[0] * scale,
                region.rect[1] * scale,
                (region.rect[2] + 1) * scale - 1,
                (region.rect[3] + 1) * scale - 1,
            ),
        )
        for region in regions
    )


def _png_bytes(fb: Framebuffer) -> bytes:
    """Encode one framebuffer to the canonical PNG (shared by the PNG entry
    points so every one of them emits the same bytes for the same draw)."""
    return write_png(fb.canvas_width, fb.canvas_height, fb.palette, fb.index_rows)


def _project_regions(regions: tuple[HitRegion, ...]) -> list[dict]:
    """Project hit regions into the ordered ``{"key", "x0", "y0", "x1", "y1"}``
    dicts (shared by the region entry points). The rectangles stay the scaled
    inclusive pixel rectangles the drawers returned; a non-interactive family
    projects to the legitimate empty list."""
    return [
        {
            "key": region.key,
            "x0": region.rect[0],
            "y0": region.rect[1],
            "x1": region.rect[2],
            "y1": region.rect[3],
        }
        for region in regions
    ]


def render_png(payload: dict) -> bytes:
    """Render one typed result to a byte-reproducible PNG.

    ``payload`` is the byte-parity envelope produced by
    ``report_data.result_payload``: ``{"family", "profile", "renderer_version",
    "assets_version", "result"}``.
    """
    fb, _regions = _draw(payload)
    return _png_bytes(fb)


def render_pay_period_pdf(payload: dict) -> bytes:
    """Render the pay-period report to a vector PDF (issue #83).

    ``payload`` is the ``report_data.result_payload`` envelope; the family must
    be ``pay_period``.
    """
    from .layouts.pay_period import build_pay_period_pdf

    return build_pay_period_pdf(payload["result"])


def render_png_hit_regions(payload: dict) -> list[dict]:
    """Render one typed result and return its image-space hit regions.

    Returns a list of ``{"key", "x0", "y0", "x1", "y1"}`` objects, one per
    interactive element, in the PNG's own coordinate space (top-left origin,
    y increasing downward — the same space the ``render_png`` bytes use), so
    the consumer inverts only its display transform and never recomputes hit
    geometry or report values.

    Keys are the row/date/point identities from the typed result
    (``date=2026-01-13``, ``period_end=2026-01-24``, ``year=2024``, ...).
    Non-interactive families (``month``) return an empty list. The rendered
    bytes are unaffected; this exposes the regions the drawers already return
    and ``render_png`` previously discarded.
    """
    _fb, regions = _draw(payload)
    return _project_regions(regions)


def render_png_with_hit_regions(payload: dict) -> tuple[bytes, list[dict]]:
    """Render one typed result once and return its PNG bytes and hit regions.

    The combined seam of ``render_png`` and ``render_png_hit_regions``: one
    ``_draw`` call, so the PNG bytes and the regions always describe the
    same render (same framebuffer, same coordinate space) and a consumer can
    never mix regions from one draw with bytes from another. The PNG is
    encoded with exactly the ``write_png`` arguments ``render_png`` uses, and
    the regions are the same ordered ``{"key", "x0", "y0", "x1", "y1"}``
    dicts ``render_png_hit_regions`` returns — scaled inclusive pixel
    rectangles for scale>1 profiles and the legitimate empty list for
    non-interactive families included.
    """
    fb, regions = _draw(payload)
    return _png_bytes(fb), _project_regions(regions)
