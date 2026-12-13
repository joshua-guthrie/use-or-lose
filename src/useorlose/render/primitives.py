"""Indexed framebuffer and integer drawing primitives (Row 8, 8A2).

Every primitive takes integer coordinates and writes palette indices into a
``bytearray``. No antialiasing; text is blitted from the committed glyph atlas.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class HitRegion:
    key: str
    rect: tuple[int, int, int, int]  # x0, y0, x1, y1


class Framebuffer:
    """One-index-per-pixel canvas backed by a bytearray.

    Issue #114: the canvas can carry a draw scale. Layout code always works
    in base-canvas coordinates (the 1x layout constants and ``width`` /
    ``height``), and the framebuffer maps those coordinates onto a
    k-times-larger canvas: every primitive span is expanded so an inclusive
    base rectangle ``[x0..x1]`` covers the canvas pixels
    ``[x0*k .. (x1+1)*k - 1]``, and stroke widths are multiplied by k.
    scale=1 keeps the exact byte-identical legacy paths.
    """

    def __init__(self, width: int, height: int, palette: tuple[tuple[int, int, int], ...], scale: int = 1):
        self.width = width
        self.height = height
        self.scale = scale
        self.canvas_width = width * scale
        self.canvas_height = height * scale
        self.palette = palette
        self.index_rows = bytearray(self.canvas_width * self.canvas_height)
        self.hit_regions: list[HitRegion] = []
        self._color_index = {rgb: index for index, rgb in enumerate(palette)}

    def color_index(self, rgb: tuple[int, int, int]) -> int:
        try:
            return self._color_index[rgb]
        except KeyError:
            index = len(self.palette)
            self.palette = (*self.palette, rgb)
            self._color_index[rgb] = index
            return index

    def set_pixel(self, x: int, y: int, rgb: tuple[int, int, int]) -> None:
        if self.scale == 1:
            if 0 <= x < self.width and 0 <= y < self.height:
                self.index_rows[y * self.width + x] = self.color_index(rgb)
            return
        if 0 <= x < self.width and 0 <= y < self.height:
            self.fill_rect(x, y, x, y, rgb)

    def get_pixel(self, x: int, y: int) -> int:
        if 0 <= x < self.width and 0 <= y < self.height:
            return self.index_rows[(y * self.scale) * self.canvas_width + x * self.scale]
        return 0

    def _span(self, a: int, b: int) -> tuple[int, int]:
        """The canvas column/row span for an inclusive base span [a..b]."""
        low = max(0, min(a, b)) * self.scale
        high = (max(a, b) + 1) * self.scale - 1
        return low, high

    def fill_rect(self, x0: int, y0: int, x1: int, y1: int, rgb: tuple[int, int, int]) -> None:
        if self.scale == 1:
            x0, x1 = sorted((x0, x1))
            y0, y1 = sorted((y0, y1))
            x0 = max(0, x0)
            y0 = max(0, y0)
            x1 = min(self.width - 1, x1)
            y1 = min(self.height - 1, y1)
            if x0 > x1 or y0 > y1:
                return
            index = self.color_index(rgb)
            for y in range(y0, y1 + 1):
                row = y * self.width
                self.index_rows[row + x0 : row + x1 + 1] = bytes([index]) * (x1 - x0 + 1)
            return
        cx0, cx1 = self._span(x0, x1)
        cy0, cy1 = self._span(y0, y1)
        if cx0 >= self.canvas_width or cy0 >= self.canvas_height or cx1 < 0 or cy1 < 0:
            return
        cx0 = max(0, cx0)
        cy0 = max(0, cy0)
        cx1 = min(self.canvas_width - 1, cx1)
        cy1 = min(self.canvas_height - 1, cy1)
        if cx0 > cx1 or cy0 > cy1:
            return
        index = self.color_index(rgb)
        for y in range(cy0, cy1 + 1):
            row = y * self.canvas_width
            self.index_rows[row + cx0 : row + cx1 + 1] = bytes([index]) * (cx1 - cx0 + 1)

    def frame_rect(self, x0: int, y0: int, x1: int, y1: int, rgb: tuple[int, int, int], width: int = 1) -> None:
        x0, x1 = sorted((x0, x1))
        y0, y1 = sorted((y0, y1))
        for offset in range(width):
            self.hline(x0, x1, y0 + offset, rgb)
            self.hline(x0, x1, y1 - offset, rgb)
            self.vline(x0 + offset, y0, y1, rgb)
            self.vline(x1 - offset, y0, y1, rgb)

    def hline(self, x0: int, x1: int, y: int, rgb: tuple[int, int, int]) -> None:
        if not (0 <= y < self.height):
            return
        if self.scale == 1:
            x0, x1 = sorted((x0, x1))
            x0 = max(0, x0)
            x1 = min(self.width - 1, x1)
            if x0 > x1:
                return
            index = self.color_index(rgb)
            row = y * self.width
            self.index_rows[row + x0 : row + x1 + 1] = bytes([index]) * (x1 - x0 + 1)
            return
        cx0, cx1 = self._span(x0, x1)
        cy0, cy1 = self._span(y, y)
        if cx0 >= self.canvas_width or cx1 < 0:
            return
        cx0 = max(0, cx0)
        cx1 = min(self.canvas_width - 1, cx1)
        if cx0 > cx1:
            return
        index = self.color_index(rgb)
        for cy in range(cy0, cy1 + 1):
            row = cy * self.canvas_width
            self.index_rows[row + cx0 : row + cx1 + 1] = bytes([index]) * (cx1 - cx0 + 1)

    def vline(self, x: int, y0: int, y1: int, rgb: tuple[int, int, int]) -> None:
        if not (0 <= x < self.width):
            return
        if self.scale == 1:
            y0, y1 = sorted((y0, y1))
            y0 = max(0, y0)
            y1 = min(self.height - 1, y1)
            index = self.color_index(rgb)
            for y in range(y0, y1 + 1):
                self.index_rows[y * self.width + x] = index
            return
        cx0, cx1 = self._span(x, x)
        cy0, cy1 = self._span(y0, y1)
        if cy0 >= self.canvas_height or cy1 < 0:
            return
        cy0 = max(0, cy0)
        cy1 = min(self.canvas_height - 1, cy1)
        index = self.color_index(rgb)
        for cy in range(cy0, cy1 + 1):
            row = cy * self.canvas_width
            self.index_rows[row + cx0 : row + cx1 + 1] = bytes([index]) * (cx1 - cx0 + 1)

    def line(self, x0: int, y0: int, x1: int, y1: int, rgb: tuple[int, int, int], width: int = 1) -> None:
        dx = abs(x1 - x0)
        dy = -abs(y1 - y0)
        sx = 1 if x0 < x1 else -1
        sy = 1 if y0 < y1 else -1
        err = dx + dy
        while True:
            if width <= 1:
                self.set_pixel(x0, y0, rgb)
            else:
                radius = width // 2
                self.fill_rect(x0 - radius, y0 - radius, x0 + radius, y0 + radius, rgb)
            if x0 == x1 and y0 == y1:
                break
            e2 = 2 * err
            if e2 >= dy:
                err += dy
                x0 += sx
            if e2 <= dx:
                err += dx
                y0 += sy

    def diamond(self, x: int, y: int, radius: int, rgb: tuple[int, int, int]) -> None:
        self.line(x, y - radius, x + radius, y, rgb)
        self.line(x + radius, y, x, y + radius, rgb)
        self.line(x, y + radius, x - radius, y, rgb)
        self.line(x - radius, y, x, y - radius, rgb)

    def diamond_filled(self, x: int, y: int, radius: int, rgb: tuple[int, int, int]) -> None:
        """Fill a diamond with horizontal spans (deterministic integer math)."""
        for dy in range(-radius, radius + 1):
            half = radius - abs(dy)
            self.hline(x - half, x + half, y + dy, rgb)

    def blit(self, x: int, y: int, bitmap: tuple[tuple[int, ...], ...], rgb: tuple[int, int, int]) -> None:
        """Blit a monochrome bitmap (rows of 0/1) with a solid color.

        The bitmap pixels stay 1 px; the position scales with the canvas.
        """
        index = self.color_index(rgb)
        for row_index, row in enumerate(bitmap):
            py = y + row_index
            if not (0 <= py < self.height):
                continue
            for col_index, bit in enumerate(row):
                if bit:
                    px = x + col_index
                    if 0 <= px < self.width:
                        if self.scale == 1:
                            self.index_rows[py * self.width + px] = index
                        else:
                            self.fill_rect(px, py, px, py, rgb)
