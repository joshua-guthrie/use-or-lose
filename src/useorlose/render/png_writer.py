"""Canonical PNG writer (Row 8, 8A2).

Emits an indexed-color (type 3) PNG whose IDAT is a zlib stream of manually
framed stored DEFLATE blocks. Only ``struct``, ``zlib.crc32`` and
``zlib.adler32`` are used, so the output is byte-identical across platforms,
Python versions and zlib builds (no compression dictionary dependence).
"""

from __future__ import annotations

import struct
import zlib

_SIGNATURE = b"\x89PNG\r\n\x1a\n"


def _chunk(chunk_type: bytes, data: bytes) -> bytes:
    checksum = zlib.crc32(chunk_type + data) & 0xFFFFFFFF
    return struct.pack(">I", len(data)) + chunk_type + data + struct.pack(">I", checksum)


def _stored_deflate(raw: bytes) -> bytes:
    out = bytearray()
    total = len(raw)
    offset = 0
    while offset < total:
        block = raw[offset : offset + 65535]
        offset += len(block)
        final = offset >= total
        out.append(0x01 if final else 0x00)
        out += struct.pack("<H", len(block))
        out += struct.pack("<H", (~len(block)) & 0xFFFF)
        out += block
    return bytes(out)


def _zlib_stream(raw: bytes) -> bytes:
    return b"\x78\x01" + _stored_deflate(raw) + struct.pack(">I", zlib.adler32(raw) & 0xFFFFFFFF)


def write_png(
    width: int, height: int, palette: tuple[tuple[int, int, int], ...], index_rows: bytes | bytearray
) -> bytes:
    """Write one indexed PNG from palette and per-pixel indices (row-major)."""
    ihdr = struct.pack(">IIBBBBB", width, height, 8, 3, 0, 0, 0)
    plte = b"".join(bytes(color) for color in palette)
    raw = bytearray()
    for y in range(height):
        raw.append(0)  # filter type 0 (None)
        raw += index_rows[y * width : (y + 1) * width]
    idat = _zlib_stream(bytes(raw))
    return _SIGNATURE + _chunk(b"IHDR", ihdr) + _chunk(b"PLTE", plte) + _chunk(b"IDAT", idat) + _chunk(b"IEND", b"")
