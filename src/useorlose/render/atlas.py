"""Committed glyph atlas loader (Row 8, 8A2).

Loads the versioned ``atlas_data`` bitmaps and provides text measuring,
blitting and 90-degree rotation. Any codepoint outside the frozen set falls
back to the ``.notdef`` hollow box; no font file is ever opened at runtime.
"""

from __future__ import annotations

from .atlas_data import ATLAS_VERSION, GLYPHS, METRICS
from .primitives import Framebuffer

__all__ = ["ATLAS_VERSION", "Atlas", "measure", "draw_text", "rotate90"]


class Atlas:
    """Stateless glyph accessor over the committed atlas data.

    Issue #114: an atlas may carry a canvas draw scale. Text positions and
    advances are then worked out in base-canvas units, and the glyphs are
    looked up at ``size * scale`` so the drawn letters are genuinely larger
    bitmaps (the atlas carries the larger sizes), not pixel-replicated
    copies. ``measure`` deliberately stays in base units: the layouts
    position text with 1x layout constants, and the scaled draw maps those
    coordinates onto the larger canvas.
    """

    def __init__(self, scale: int = 1):
        self.scale = scale

    def glyph(self, size: int, weight: str, codepoint: int) -> tuple[int, int, int, int, int, bytes]:
        return GLYPHS.get((size, weight, codepoint), _notdef(size, weight, codepoint))

    def metrics(self, size: int, weight: str) -> tuple[int, int]:
        return METRICS.get((size, weight), METRICS.get((size, "regular"), (size, 0)))

    def measure(self, text: str, size: int, weight: str = "regular") -> tuple[int, int]:
        width = 0
        for char in text:
            advance, _w, _h, _l, _t, _b = self.glyph(size, weight, ord(char))
            width += advance
        ascent, descent = self.metrics(size, weight)
        return width, ascent + descent

    def draw_text(
        self,
        fb: Framebuffer,
        x: int,
        y: int,
        text: str,
        size: int,
        weight: str,
        color: tuple[int, int, int],
        anchor: str = "lt",
    ) -> None:
        width, height = self.measure(text, size, weight)
        x, y = _anchor_origin(x, y, width, height, anchor)
        x *= self.scale
        y *= self.scale
        cursor = x
        for char in text:
            advance, w, h, left, top, packed = self.glyph(size * self.scale, weight, ord(char))
            if w > 0 and h > 0:
                _blit(fb, cursor + left, y + top, w, h, packed, color)
            cursor += advance

    def rotated_text(
        self,
        fb: Framebuffer,
        x: int,
        y: int,
        text: str,
        size: int,
        weight: str,
        color: tuple[int, int, int],
    ) -> None:
        """Draw text rotated 90 degrees counterclockwise, top-left at (x, y)."""
        width, height, packed = self.text_bitmap(text, size, weight)
        rotated = _rotate_ccw(width, height, packed)
        _blit(fb, x * self.scale, y * self.scale, height, width, rotated, color)

    def text_bitmap(self, text: str, size: int, weight: str = "regular") -> tuple[int, int, bytes]:
        drawn = size * self.scale
        ascent, descent = self.metrics(drawn, weight)
        width = 0
        for char in text:
            advance, _w, _h, _l, _t, _b = self.glyph(drawn, weight, ord(char))
            width += advance
        height = ascent + descent
        grid = bytearray(width * height)
        cursor = 0
        for char in text:
            advance, w, h, left, top, packed = self.glyph(drawn, weight, ord(char))
            if w > 0 and h > 0:
                bytes_per_row = (w + 7) // 8
                for row_index in range(h):
                    py = top + row_index
                    if py < 0 or py >= height:
                        continue
                    for byte_index in range(bytes_per_row):
                        value = packed[row_index * bytes_per_row + byte_index]
                        for bit in range(8):
                            column = byte_index * 8 + bit
                            if column >= w:
                                break
                            if value & (1 << (7 - bit)):
                                px = cursor + left + column
                                if 0 <= px < width:
                                    grid[py * width + px] = 1
            cursor += advance
        rows: list[int] = []
        for row_index in range(height):
            row = 0
            for col in range(width):
                if grid[row_index * width + col]:
                    row |= 1 << (width - 1 - col)
            rows.append(row)
        return width, height, _pack_rows(rows, width)


def _notdef(size: int, weight: str, codepoint: int) -> tuple[int, int, int, int, int, bytes]:
    """Deterministic hollow-box fallback for unmapped codepoints."""
    ascent, descent = METRICS.get((size, weight), (size, 0))
    box = max(3, size // 3)
    width = box
    height = box
    rows = []
    for row_index in range(height):
        row = 0
        for col in range(width):
            if row_index in (0, height - 1) or col in (0, width - 1):
                row |= 1 << (width - 1 - col)
        rows.append(row)
    packed = _pack_rows(rows, width)
    return (box, width, height, 0, 0, packed)


def _pack_rows(rows: list[int], width: int) -> bytes:
    out = bytearray()
    bytes_per_row = (width + 7) // 8
    for row in rows:
        for byte_index in range(bytes_per_row):
            value = 0
            for bit in range(8):
                column = byte_index * 8 + bit
                if column < width and (row >> (width - 1 - column)) & 1:
                    value |= 1 << (7 - bit)
            out.append(value)
    return bytes(out)


def _blit(fb: Framebuffer, x: int, y: int, w: int, h: int, packed: bytes, color: tuple[int, int, int]) -> None:
    index = fb.color_index(color)
    bytes_per_row = (w + 7) // 8
    for row_index in range(h):
        py = y + row_index
        if not (0 <= py < fb.canvas_height):
            continue
        for byte_index in range(bytes_per_row):
            value = packed[row_index * bytes_per_row + byte_index]
            for bit in range(8):
                column = byte_index * 8 + bit
                if column >= w:
                    break
                if value & (1 << (7 - bit)):
                    px = x + column
                    if 0 <= px < fb.canvas_width:
                        fb.index_rows[py * fb.canvas_width + px] = index


def _rotate_bitmap(w: int, h: int, packed: bytes) -> bytes:
    """Rotate a packed MSB-first bitmap 90 degrees clockwise."""
    bytes_per_row = (w + 7) // 8
    new_w, new_h = h, w
    rows = []
    for new_row in range(new_h):
        row_value = 0
        for new_col in range(new_w):
            old_row = new_col
            old_col = w - 1 - new_row
            value = packed[old_row * bytes_per_row + old_col // 8] & (1 << (7 - (old_col % 8)))
            if value:
                row_value |= 1 << (new_w - 1 - new_col)
        rows.append(row_value)
    return _pack_rows(rows, new_w)


def _rotate_ccw(w: int, h: int, packed: bytes) -> bytes:
    """Rotate a packed MSB-first bitmap 90 degrees counterclockwise."""
    bytes_per_row = (w + 7) // 8
    new_w, new_h = h, w
    rows = []
    for new_row in range(new_h):
        row_value = 0
        for new_col in range(new_w):
            old_row = new_w - 1 - new_col
            old_col = new_row
            value = packed[old_row * bytes_per_row + old_col // 8] & (1 << (7 - (old_col % 8)))
            if value:
                row_value |= 1 << (new_w - 1 - new_col)
        rows.append(row_value)
    return _pack_rows(rows, new_w)


def _anchor_origin(x: int, y: int, width: int, height: int, anchor: str) -> tuple[int, int]:
    anchor = (anchor or "lt")[:2]
    horizontal = anchor[0] if len(anchor) >= 1 else "l"
    vertical = anchor[1] if len(anchor) >= 2 else "t"
    if horizontal == "c":
        x -= width // 2
    elif horizontal == "r":
        x -= width
    if vertical == "m":
        y -= height // 2
    elif vertical in ("b", "s"):
        y -= height
    return x, y


def measure(text: str, size: int, weight: str = "regular") -> tuple[int, int]:
    return Atlas().measure(text, size, weight)


def draw_text(
    fb: Framebuffer,
    x: int,
    y: int,
    text: str,
    size: int,
    weight: str,
    color: tuple[int, int, int],
    anchor: str = "lt",
) -> None:
    Atlas().draw_text(fb, x, y, text, size, weight, color, anchor)


def rotate90(bitmap: bytes, w: int, h: int) -> bytes:
    return _rotate_bitmap(w, h, bitmap)
