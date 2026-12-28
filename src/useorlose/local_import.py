"""Bounded readers for local import files selected by desktop commands."""

from __future__ import annotations

from pathlib import Path

from .network import read_bounded


def read_local_import(path: Path, limit: int) -> bytes:
    """Read at most ``limit`` actual bytes from a local import file.

    Opens binary and unbuffered so the read never trusts a reported file
    size, and reuses the network byte loop to bound actual bytes including
    short reads. Exactly ``limit`` bytes succeed; more raises ``ValueError``
    with the file wording translated from the network loop. ``OSError``
    remains an I/O error. The handle is closed on every outcome. No decoding
    or parsing happens here.
    """
    with path.open("rb", buffering=0) as stream:
        try:
            return read_bounded(stream, limit)
        except ValueError:
            raise ValueError(f"The selected file exceeds the {limit}-byte limit.") from None
