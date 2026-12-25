"""Balance and comparison layouts (Row 8, 8A2).

Replicate ``charting.render_balance_chart`` / ``render_comparison_chart`` with
integer coordinates and the frozen palette. The annual chart draws the red 240
use-or-lose line; the sick/credit/comp/travel/time-off charts scale their own
axis from the typed result.
"""

from __future__ import annotations

from decimal import Decimal

from ...report_format import format_hours
from ..atlas import Atlas
from ..primitives import Framebuffer, HitRegion
from ..profiles import BLUE, BORDER, GRID_MAJOR, GRID_MINOR, RED, TEXT
from . import dashed_line, solid_line, x_positions, y_to_px

PLOT_LEFT = 130
PLOT_TOP = 122
PLOT_RIGHT = 1580
PLOT_BOTTOM = 912


def _frame_and_title(fb: Framebuffer, atlas: Atlas, title: str) -> None:
    fb.frame_rect(4, 6, fb.width - 5, fb.height - 10, BORDER, 2)
    atlas.draw_text(fb, fb.width // 2, 39, title, 50, "regular", TEXT, anchor="ct")


def _plot_frame(fb: Framebuffer) -> None:
    fb.frame_rect(PLOT_LEFT, PLOT_TOP, PLOT_RIGHT, PLOT_BOTTOM, BORDER, 2)


def _y_grid(fb: Framebuffer, atlas: Atlas, y_axis: tuple[int, int], y_step: Decimal) -> None:
    y_min, y_max = y_axis
    labels = list(range(int(y_min), int(y_max) + 1, int(y_step)))
    if not labels:
        labels = [0]
    if labels[-1] != int(y_max):
        labels.append(int(y_max))
    for value in labels:
        y = y_to_px(Decimal(value), Decimal(y_min), Decimal(y_max), PLOT_TOP, PLOT_BOTTOM)
        fb.hline(PLOT_LEFT, PLOT_RIGHT, y, GRID_MAJOR)
        fb.hline(PLOT_LEFT, PLOT_RIGHT, y, GRID_MAJOR)
        label = format_hours(Decimal(value))
        _w, h = atlas.measure(label, 22, "regular")
        atlas.draw_text(fb, PLOT_LEFT - 10, y - h // 2 - 2, label, 22, "regular", TEXT, anchor="rt")


def _x_grid(fb: Framebuffer, xs: list[int]) -> None:
    for x in xs:
        fb.vline(x, PLOT_TOP, PLOT_BOTTOM, GRID_MINOR)


def _known_runs(points: list[tuple[str, Decimal | None]]) -> list[list[tuple[int, str]]]:
    """Contiguous runs of known points, as (original index, date) pairs.

    A run breaks wherever a blank (unknown) point sits, so no line segment
    ever spans an unknown period (H-8/ACCT-006 round 7).
    """
    runs: list[list[tuple[int, str]]] = []
    for index, (date_text, value) in enumerate(points):
        if value is None:
            continue
        if runs and runs[-1][-1][0] == index - 1:
            runs[-1].append((index, date_text))
        else:
            runs.append([(index, date_text)])
    return runs


def draw_balance(fb: Framebuffer, result: dict, profile, atlas: Atlas) -> tuple[HitRegion, ...]:
    _frame_and_title(fb, atlas, result["title"])
    _plot_frame(fb)

    y_axis = (int(result["y_axis"][0]), int(result["y_axis"][1]))
    y_step = Decimal(str(result["y_step"]))
    _y_grid(fb, atlas, y_axis, y_step)

    # H-8/ACCT-006: a blank point (an unknown capacity, e.g. a conflicted
    # PPL balance) is skipped in the rendered output, never converted to
    # Decimal and never plotted as zero. The date labels stay for every
    # period; the line, diamonds and hit regions cover only the known
    # points.
    def _point_value(raw: object) -> Decimal | None:
        text = str(raw).strip()
        if not text:
            return None
        return Decimal(text)

    raw_points = result["points"]
    points = [(str(p[0]), _point_value(p[1])) for p in raw_points]
    xs = x_positions(len(points), PLOT_LEFT, PLOT_RIGHT)
    _x_grid(fb, xs)

    from datetime import date as _date

    cutoff = _date.fromisoformat(result["cutoff"])
    # The known series is drawn per contiguous run: each run is its own
    # segment (split at the cutoff into solid historical / dashed future),
    # and a run never bridges an unknown period, so the line breaks where
    # the balance is unknown (H-8/ACCT-006 round 7).
    for run in _known_runs(points):
        run_points = [
            (xs[index], y_to_px(points[index][1], Decimal(y_axis[0]), Decimal(y_axis[1]), PLOT_TOP, PLOT_BOTTOM))
            for index, _date_text in run
        ]
        future_index = next(
            (j for j, (_index, date_text) in enumerate(run) if _date.fromisoformat(date_text) > cutoff),
            len(run),
        )
        historical = run_points[:future_index]
        if len(historical) >= 2:
            solid_line(fb, historical, BLUE, 5)
        if future_index < len(run_points):
            future = run_points[future_index:]
            if future_index > 0:
                future.insert(0, run_points[future_index - 1])
            dashed_line(fb, future, BLUE, 5, 18, 12)

    hit_regions = []
    for i, (_d, value) in enumerate(points):
        if value is None:
            continue
        x, y = xs[i], y_to_px(value, Decimal(y_axis[0]), Decimal(y_axis[1]), PLOT_TOP, PLOT_BOTTOM)
        fb.diamond_filled(x, y, 9, BLUE)
        hit_regions.append(HitRegion(f"period_end={points[i][0]}", (x - 9, y - 9, x + 9, y + 9)))

    if result.get("use_or_lose_threshold") is not None:
        threshold = Decimal(str(result["use_or_lose_threshold"]))
        red_y = y_to_px(threshold, Decimal(y_axis[0]), Decimal(y_axis[1]), PLOT_TOP, PLOT_BOTTOM)
        fb.fill_rect(PLOT_LEFT + 28, red_y - 2, PLOT_RIGHT - 28, red_y + 2, RED)

    # Rotated ISO-date x labels.
    for i, (period_end, _value) in enumerate(points):
        _w, h = atlas.measure(period_end, 21, "regular")
        atlas.rotated_text(fb, xs[i] - h // 2, PLOT_BOTTOM + 16, period_end, 21, "regular", TEXT)

    return tuple(hit_regions)


def draw_comparison(fb: Framebuffer, result: dict, profile, atlas: Atlas) -> tuple[HitRegion, ...]:
    _frame_and_title(fb, atlas, result["title"])
    _plot_frame(fb)

    y_axis = (int(result["y_axis"][0]), int(result["y_axis"][1]))
    y_step = Decimal(str(result["y_step"]))
    _y_grid(fb, atlas, y_axis, y_step)

    points = [(int(p[0]), Decimal(str(p[2]))) for p in result["points"]]
    xs = x_positions(len(points), PLOT_LEFT, PLOT_RIGHT)
    _x_grid(fb, xs)

    raw = [
        (xs[i], y_to_px(value, Decimal(y_axis[0]), Decimal(y_axis[1]), PLOT_TOP, PLOT_BOTTOM))
        for i, (_y, value) in enumerate(points)
    ]
    smooth = _catmull_rom(raw)
    solid_line(fb, [(int(round(x)), int(round(y))) for x, y in smooth], BLUE, 5)

    hit_regions = []
    for i, (x, y) in enumerate(raw):
        fb.diamond_filled(x, y, 9, BLUE)
        hit_regions.append(HitRegion(f"year={points[i][0]}", (x - 9, y - 9, x + 9, y + 9)))

    for i, point in enumerate(points):
        label = str(point[0])
        _w, h = atlas.measure(label, 21, "regular")
        atlas.rotated_text(fb, xs[i] - h // 2, PLOT_BOTTOM + 16, label, 21, "regular", TEXT)

    x_label = result.get("x_label", "year")
    atlas.draw_text(fb, PLOT_RIGHT - 10, PLOT_BOTTOM + 86, x_label, 22, "regular", TEXT, anchor="rt")
    return tuple(hit_regions)


def _catmull_rom(points: list[tuple[int, int]], samples: int = 18) -> list[tuple[float, float]]:
    if len(points) < 3:
        return [(float(x), float(y)) for x, y in points]
    smooth: list[tuple[float, float]] = []
    extended = [points[0], *points, points[-1]]
    for index in range(1, len(extended) - 2):
        p0, p1, p2, p3 = extended[index - 1], extended[index], extended[index + 1], extended[index + 2]
        for step in range(samples):
            t = step / samples
            t2 = t * t
            t3 = t2 * t
            coords = []
            for axis in (0, 1):
                value = 0.5 * (
                    (2 * p1[axis])
                    + (-p0[axis] + p2[axis]) * t
                    + (2 * p0[axis] - 5 * p1[axis] + 4 * p2[axis] - p3[axis]) * t2
                    + (-p0[axis] + 3 * p1[axis] - 3 * p2[axis] + p3[axis]) * t3
                )
                coords.append(value)
            smooth.append((coords[0], coords[1]))
    smooth.append((float(points[-1][0]), float(points[-1][1])))
    return smooth
