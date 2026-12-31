#!/usr/bin/env python3
"""Compare and, when needed, rewrite the committed installers/BUILD.txt build pointer.

The Distribution workflow records each published desktop release in
installers/BUILD.txt (exactly two lines: source_commit=... and version=...).
This standalone helper owns that file's content and the changed/unchanged
decision so both are unit-testable without a release. The workflow calls it
and branches on its stdout:

    state="$(python scripts/lib/common/build_pointer.py --version "$PACKAGE_VERSION" \\
        --source "$SOURCE_COMMIT" --write installers/BUILD.txt)"

Stdout carries exactly "changed" or "unchanged"; nothing else is printed there.
The helper is stdlib-only and deliberately does not import installer/package.py
(that module belongs to the packaging lane).
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

# These two validation rules duplicate installer/package.py (SAFE_VERSION and
# check_release_tag's 40-character source rule) so this module can stay
# stdlib-only and file-disjoint from the packaging lane. Keep the copies in
# sync if either rule ever changes there.
SAFE_SOURCE = re.compile(r"[0-9a-f]{40}")
SAFE_VERSION = re.compile(r"[A-Za-z0-9][A-Za-z0-9._+-]*")

POINTER_FORMAT = "source_commit={source}\nversion={version}\n"


def pointer_content(source: str, version: str) -> str:
    """Return the exact pointer file contents for the given release values."""
    if not SAFE_SOURCE.fullmatch(source) or not SAFE_VERSION.fullmatch(version):
        raise ValueError(f"invalid build pointer values: source={source!r}, version={version!r}")
    return POINTER_FORMAT.format(source=source, version=version)


def pointer_status(source: str, version: str, pointer_file: Path) -> str:
    """Return "unchanged" when pointer_file already holds these values, else "changed"."""
    content = pointer_content(source, version)
    if pointer_file.exists() and pointer_file.read_bytes() == content.encode("utf-8"):
        return "unchanged"
    return "changed"


def write_pointer(source: str, version: str, pointer_file: Path) -> str:
    """Write the pointer file only when its contents differ; return the status."""
    status = pointer_status(source, version, pointer_file)
    if status == "changed":
        pointer_file.write_bytes(pointer_content(source, version).encode("utf-8"))
    return status


def main(argv: list[str] | None = None) -> int:
    """Run the build-pointer CLI; prints changed/unchanged; exit 2 on invalid input."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--version", required=True, help="published release version (kept verbatim)")
    parser.add_argument("--source", required=True, help="40-character source commit the release was built from")
    parser.add_argument("--write", type=Path, help="pointer file to compare and, only when changed, rewrite")
    args = parser.parse_args(argv)
    try:
        if args.write is None:
            # No pointer file was named: nothing on disk can match, so a
            # check-only invocation reports the pointer as changed.
            pointer_content(args.source, args.version)
            state = "changed"
        else:
            state = write_pointer(args.source, args.version, args.write)
    except ValueError as error:
        print(f"error: {error}", file=sys.stderr)
        return 2
    print(state)
    return 0


if __name__ == "__main__":
    sys.exit(main())
