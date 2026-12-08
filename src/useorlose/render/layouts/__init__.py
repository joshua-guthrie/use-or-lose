"""Shared layout helpers for the renderer layouts (Row 8, 8A2)."""

from __future__ import annotations

from decimal import Decimal

from ..primitives import Framebuffer


def y_to_px(value: Decimal, y_min: Decimal, y_max: Decimal, top: int, bottom: int) -> int:
    clamped = max(y_min, min(y_max, value))
    ratio = (clamped - y_min) / (y_max - y_min)
    return int(round(bottom - ratio * (bottom - top)))


def x_positions(count: int, left: int, right: int) -> list[int]:
    if count <= 1:
        return [(left + right) // 2]
    return [int(round(left + (right - left) * index / (count - 1))) for index in range(count)]


def dashed_line(
    fb: Framebuffer,
    points: list[tuple[int, int]],
    color: tuple[int, int, int],
    width: int = 1,
    dash: int = 18,
    gap: int = 12,
) -> None:
    drawing = True
    remaining = dash
    for (x0, y0), (x1, y1) in zip(points, points[1:]):
        dx = x1 - x0
        dy = y1 - y0
        length = (dx * dx + dy * dy) ** 0.5
        if length < 1e-9:
            continue
        position = 0.0
        while position < length - 1e-9:
            step = min(remaining, length - position)
            next_position = position + step
            if drawing:
                fx0 = int(round(x0 + dx * position / length))
                fy0 = int(round(y0 + dy * position / length))
                fx1 = int(round(x0 + dx * next_position / length))
                fy1 = int(round(y0 + dy * next_position / length))
                fb.line(fx0, fy0, fx1, fy1, color, width)
            position = next_position
            remaining -= step
            if remaining <= 1e-9:
                drawing = not drawing
                remaining = dash if drawing else gap


def solid_line(fb: Framebuffer, points: list[tuple[int, int]], color: tuple[int, int, int], width: int = 1) -> None:
    for (x0, y0), (x1, y1) in zip(points, points[1:]):
        fb.line(x0, y0, x1, y1, color, width)
