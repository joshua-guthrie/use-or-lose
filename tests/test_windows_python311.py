"""Native CPython 3.11.9 on Windows refuses report exports before private staging.

``useorlose.exporting.export_file`` creates a private staging directory before it
hands a filename to a renderer. CPython 3.11 releases before 3.11.10 ignored
``mkdtemp``'s private mode on Windows, so on those builds the export must be
refused before the staging directory exists instead of quietly creating a
directory another user could watch. The dedicated CI leg pins the affected
interpreter exactly (CPython 3.11.9, x64); this file holds its native check and
is shared with the normal suite, where the refusal is not guaranteed and the
test skips rather than pass on a simulated platform.

The simulated version checks and the native Windows 3.13 positive ACL test live
in ``tests/test_export_security.py`` and are unchanged.
"""

import hashlib
import os
import sys

import pytest

from useorlose.exporting import export_file

# The dedicated compatibility leg pins this interpreter exactly. Every other
# OS/version combination is a different supported path: newer maintained
# Windows builds do get private staging (covered by the native ACL test), and
# the version-checked refusal is already exercised by the simulated tests.
_NATIVE_WINDOWS_3119 = os.name == "nt" and sys.version_info[:3] == (3, 11, 9)

CANONICAL_LEDGER = b"canonical\n"
CANONICAL_LEDGER_SHA256 = "43045e07e709b38e470076ff8235b68ca6e63400498c0aa847f6e743f230166e"
PREVIOUS_REPORT = b"old report\n"
PREVIOUS_REPORT_SHA256 = "1eb61b4513b285380c48fe89d63c387b3d0230d122e0a5c646bb7fa359b39e9f"


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


pytestmark = pytest.mark.skipif(
    not _NATIVE_WINDOWS_3119,
    reason="Native refusal behavior runs only on Windows CPython 3.11.9 (the pinned compatibility leg)",
)


def test_native_windows3119_export_refuses_before_staging(tmp_path):
    store = tmp_path / "store"
    store.mkdir()
    ledger = store / "2026.json"
    ledger.write_bytes(CANONICAL_LEDGER)
    report = tmp_path / "report.csv"
    report.write_bytes(PREVIOUS_REPORT)

    entered = False
    with pytest.raises(OSError, match="Secure exports require Python"):
        with export_file(report, store):
            entered = True
    assert not entered

    # The refusal happens before the destination is resolved, before any
    # staging directory exists, and before the renderer would run, so the
    # datastore and the previous external report must be byte-for-byte intact.
    assert ledger.read_bytes() == CANONICAL_LEDGER
    assert _sha256(ledger.read_bytes()) == CANONICAL_LEDGER_SHA256
    assert report.read_bytes() == PREVIOUS_REPORT
    assert _sha256(report.read_bytes()) == PREVIOUS_REPORT_SHA256
    assert not list(tmp_path.rglob(".useorlose-export-*"))

    # A fresh destination whose parent does not exist must stay uncreated:
    # the refusal fires before destination.parent.mkdir().
    missing = tmp_path / "not-created" / "new.csv"
    entered = False
    with pytest.raises(OSError, match="Secure exports require Python"):
        with export_file(missing, store):
            entered = True
    assert not entered
    assert not (tmp_path / "not-created").exists()
    assert not list(tmp_path.rglob(".useorlose-export-*"))
