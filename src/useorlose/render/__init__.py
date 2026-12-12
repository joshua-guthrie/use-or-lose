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
        return profile.width, pay_period_height(len(result.get("periods", [])))
    return profile.width, profile_height(profile)


def _draw(payload: dict) -> tuple[Framebuffer, tuple[HitRegion, ...]]:
    """Draw one typed result and return the framebuffer + its hit regions.

    Shared by ``render_png`` and ``render_png_hit_regions`` so the hit regions
    are always the exact geometry of the rendered bytes (same draw, same
    coordinate space), never a separate computation.

    Issue #109: when the profile's scale is > 1 the finished frame (and the
    hit-region rects) are scaled by that integer factor inside the renderer,
    so the zoom/share hi-res artifacts are renderer bytes, never an
    Android-side upscale. scale=1 profiles (all existing goldens) take the
    byte-identical path.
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
            regions = draw_heatmap_month(fb, result, profile, atlas)
        elif result.get("view") == "monthly":
            regions = draw_heatmap_monthly(fb, result, profile, atlas)
        else:
            regions = draw_heatmap_year(fb, result, profile, atlas)
    else:
        regions = _DRAWERS[family](fb, result, profile, atlas)
    if profile.scale > 1:
        fb, regions = _upscale(fb, regions, profile.scale)
    return fb, regions


def _upscale(fb: Framebuffer, regions: tuple[HitRegion, ...], scale: int) -> tuple[Framebuffer, tuple[HitRegion, ...]]:
    """Scale the finished indexed frame by an integer factor with a
    deterministic box filter: each scale x scale source block is averaged in
    RGB space and quantized back to the nearest palette color. The output
    bytes depend only on the input frame, the palette and the scale, so
    identical inputs stay byte-identical.
    """
    w, h = fb.width, fb.height
    palette = fb.palette
    # Quantized RGB -> nearest palette index lookup (5 bits per channel),
    # built once so per-block quantization is a table hit.
    table = bytearray(32 * 32 * 32)
    for r in range(32):
        for g in range(32):
            for b in range(32):
                rgb = (r * 8 + 4, g * 8 + 4, b * 8 + 4)
                best = 0
                best_d = None
                for index, color in enumerate(palette):
                    d = (rgb[0] - color[0]) ** 2 + (rgb[1] - color[1]) ** 2 + (rgb[2] - color[2]) ** 2
                    if best_d is None or d < best_d:
                        best_d = d
                        best = index
                table[(r * 32 + g) * 32 + b] = best
    out_w, out_h = w * scale, h * scale
    rows = bytearray(out_w * out_h)
    span = scale * scale
    for by in range(h):
        y0 = by * scale
        for bx in range(w):
            # Average the scale x scale source block (edge blocks clamp).
            sr = sg = sb = 0
            for dy in range(scale):
                sy = min(by + dy, h - 1) * w
                for dx in range(scale):
                    rgb = palette[fb.index_rows[sy + min(bx + dx, w - 1)]]
                    sr += rgb[0]
                    sg += rgb[1]
                    sb += rgb[2]
            idx = table[((sr // span // 8 * 32) + sg // span // 8) * 32 + sb // span // 8]
            fill = bytes([idx]) * scale
            for dy in range(scale):
                start = (y0 + dy) * out_w + bx * scale
                rows[start : start + scale] = fill
    scaled = Framebuffer(out_w, out_h, palette)
    scaled.index_rows = rows
    scaled_regions = tuple(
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
    return scaled, scaled_regions


def render_png(payload: dict) -> bytes:
    """Render one typed result to a byte-reproducible PNG.

    ``payload`` is the byte-parity envelope produced by
    ``report_data.result_payload``: ``{"family", "profile", "renderer_version",
    "assets_version", "result"}``.
    """
    fb, _regions = _draw(payload)
    return write_png(fb.width, fb.height, fb.palette, fb.index_rows)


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
