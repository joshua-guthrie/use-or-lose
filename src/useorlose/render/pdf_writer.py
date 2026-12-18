"""Minimal deterministic PDF writer (Row 8, 8A2).

Emits a fixed-object PDF using standard base fonts (Helvetica,
Helvetica-Bold, Courier) with a byte-reproducible xref table. The producer and
creation date are pinned inputs, never wall-clock. US Letter landscape is the
only page used by the calendar PDF.
"""

from __future__ import annotations

FONT_HELVETICA = "F1"
FONT_HELVETICA_BOLD = "F2"
FONT_COURIER = "F3"


def _escape(text: str) -> str:
    return text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def _encode_text(text: str) -> bytes:
    """The content stream's literal text bytes.

    The base fonts are declared with /WinAnsiEncoding, so text is written
    in cp1252 (WinAnsi): a curly apostrophe (U+2019) becomes the single
    0x92 byte instead of its three UTF-8 bytes, which PDF viewers would
    otherwise decode as mojibake. Characters outside WinAnsi degrade to a
    literal '?' deterministically.
    """
    return _escape(text).encode("cp1252", errors="replace")


def _num(value: float) -> str:
    if abs(value - round(value)) < 1e-9:
        return str(int(round(value)))
    return f"{value:.2f}".rstrip("0").rstrip(".")


class PdfCanvas:
    """Accumulate PDF content operators with a top-left (y-down) origin."""

    def __init__(self, page_width: float, page_height: float):
        self.page_width = page_width
        self.page_height = page_height
        self._ops: list[bytes] = []

    def _y(self, y: float) -> float:
        return self.page_height - y

    def text(
        self, x: float, y: float, text: str, size: float, font: str, *, anchor: str = "lt", color: tuple = None
    ) -> None:
        from .profiles import MONTH_TEXT

        color = color or MONTH_TEXT
        r, g, b = color
        self._ops.append(f"{r / 255:.3f} {g / 255:.3f} {b / 255:.3f} rg\n".encode())
        # Baseline position: y is the ascender top; approximate baseline = y + size*0.75.
        baseline = self._y(y + size * 0.75)
        width = size * 0.5 * len(text)  # approximate advance for centering
        if anchor == "rt":
            x = x - width
        elif anchor in ("ct", "mm"):
            x = x - width / 2
        self._ops.append(
            f"{r / 255:.3f} {g / 255:.3f} {b / 255:.3f} rg\n".encode()
            + f"BT /{font} {_num(size)} Tf {_num(x)} {_num(baseline)} Td (".encode()
            + _encode_text(text)
            + b") Tj ET\n"
        )

    def line(self, x0: float, y0: float, x1: float, y1: float, *, width: float = 1, color: tuple = None) -> None:
        from .profiles import MONTH_GRID

        color = color or MONTH_GRID
        r, g, b = color
        self._ops.append(f"{r / 255:.3f} {g / 255:.3f} {b / 255:.3f} RG {_num(width)} w\n".encode())
        self._ops.append(f"{_num(x0)} {_num(self._y(y0))} m {_num(x1)} {_num(self._y(y1))} l S\n".encode())

    def rect_fill(self, x: float, y: float, w: float, h: float, *, color: tuple) -> None:
        r, g, b = color
        self._ops.append(f"{r / 255:.3f} {g / 255:.3f} {b / 255:.3f} rg\n".encode())
        self._ops.append(f"{_num(x)} {_num(self._y(y + h))} {_num(w)} {_num(h)} re f\n".encode())

    def rect_stroke(self, x: float, y: float, w: float, h: float, *, color: tuple, width: float = 1) -> None:
        r, g, b = color
        self._ops.append(f"{r / 255:.3f} {g / 255:.3f} {b / 255:.3f} RG {_num(width)} w\n".encode())
        self._ops.append(f"{_num(x)} {_num(self._y(y + h))} {_num(w)} {_num(h)} re S\n".encode())

    def content(self) -> bytes:
        return b"".join(self._ops)


def _object(number: int, body: bytes) -> bytes:
    return f"{number} 0 obj\n".encode() + body + b"\nendobj\n"


def write_pdf(page_width: float, page_height: float, content: bytes, *, producer: str, creation_date: str) -> bytes:
    """Assemble a byte-reproducible single-page PDF around a content stream."""
    catalog = b"<< /Type /Catalog /Pages 2 0 R >>"
    pages = b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>"
    page = (
        f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {_num(page_width)} {_num(page_height)}] "
        f"/Resources << /Font << /F1 4 0 R /F2 5 0 R /F3 6 0 R >> >> /Contents 7 0 R >>"
    ).encode()
    font1 = b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>"
    font2 = b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold /Encoding /WinAnsiEncoding >>"
    font3 = b"<< /Type /Font /Subtype /Type1 /BaseFont /Courier /Encoding /WinAnsiEncoding >>"
    stream = f"<< /Length {len(content)} >>\nstream\n".encode() + content + b"\nendstream"
    info = f"<< /Producer ({_escape(producer)}) /CreationDate ({_escape(creation_date)}) >>".encode()

    objects = [catalog, pages, page, font1, font2, font3, stream, info]

    out = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for index, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += _object(index, body)

    xref_offset = len(out)
    count = len(objects) + 1
    out += f"xref\n0 {count}\n".encode()
    out += b"0000000000 65535 f \n"
    for offset in offsets[1:]:
        out += f"{offset:010d} 00000 n \n".encode()
    out += f"trailer\n<< /Size {count} /Root 1 0 R /Info 8 0 R >>\nstartxref\n{xref_offset}\n%%EOF\n".encode()
    return bytes(out)
