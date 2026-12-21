"""Host-side coverage of the pay-period report layout (TEST-130).

The committed ``pay_period`` renderer golden and its typed result are the
oracle: the real ``render/layouts/pay_period.py`` raster and PDF paths must
reproduce the pinned PNG bytes and the typed-result digest exactly, with no
rebaselining. ``RendererByteParityTest`` on Android already proves the bridge
produces the same bytes; this module exercises the desktop layout itself.
"""

from __future__ import annotations

import hashlib
import json
import struct
from pathlib import Path

from useorlose.render import render_pay_period_pdf, render_png
from useorlose.render.layouts.pay_period import pay_period_height
from useorlose.report_data import ReportRequest, build_report, result_to_dict

REPO = Path(__file__).resolve().parent.parent
MANIFEST = REPO / "tests" / "goldens" / "renderer" / "manifest.json"
RESULT_GOLDEN = REPO / "tests" / "goldens" / "results" / "pay-period-2026.json"
CALENDAR_FIXTURE = REPO / "android" / "qa" / "fixtures" / "calendar-2026"


def _manifest_entry() -> dict:
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    return next(entry for entry in manifest["entries"] if entry["id"] == "pay_period")


def _typed_result() -> dict:
    return json.loads(RESULT_GOLDEN.read_text(encoding="utf-8"))


def _payload(result: dict, entry: dict) -> dict:
    return {
        "family": "pay_period",
        "profile": entry["profile"],
        "renderer_version": entry["renderer_version"],
        "assets_version": entry["assets_version"],
        "result": result,
    }


def _canonical_digest(result: dict) -> str:
    return hashlib.sha256(
        json.dumps(result, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")
    ).hexdigest()


def _png_dimensions(png: bytes) -> tuple[int, int]:
    assert png[:8] == b"\x89PNG\r\n\x1a\n"
    assert png[12:16] == b"IHDR"
    width, height = struct.unpack(">II", png[16:24])
    return width, height


def _fixture_typed_result() -> dict:
    """Rebuild the pay-period result from the Calendar fixture store through
    the production report path, proving the golden describes the real store."""
    files = {
        "config.json": json.loads((CALENDAR_FIXTURE / "config.json").read_text(encoding="utf-8")),
        "leave_years/2026.json": json.loads(
            (CALENDAR_FIXTURE / "leave_years" / "2026.json").read_text(encoding="utf-8")
        ),
        "holiday_cache/federal_holidays_2026.json": json.loads(
            (CALENDAR_FIXTURE / "holiday_cache" / "federal_holidays_2026.json").read_text(encoding="utf-8")
        ),
    }
    result = build_report(files, ReportRequest(family="pay_period", year=2026), local_date="2026-01-16")
    return result_to_dict(result)


def test_pay_period_raster_matches_the_committed_golden():
    entry = _manifest_entry()
    result = _typed_result()

    png = render_png(_payload(result, entry))

    assert hashlib.sha256(png).hexdigest() == entry["sha256"]
    assert len(png) == entry["size"]
    assert _png_dimensions(png) == (2200, 758)
    assert _png_dimensions(png) == tuple(entry["dimensions"])
    # The sheet height is the production geometry for 26 periods.
    assert pay_period_height(26) == 758


def test_pay_period_typed_result_digest_is_pinned():
    entry = _manifest_entry()

    assert _canonical_digest(_typed_result()) == entry["typed_result_sha256"]


def test_calendar_fixture_builds_the_golden_typed_result_and_renders_identically():
    entry = _manifest_entry()
    built = _fixture_typed_result()

    assert built == _typed_result()
    assert _canonical_digest(built) == entry["typed_result_sha256"]
    assert hashlib.sha256(render_png(_payload(built, entry))).hexdigest() == entry["sha256"]


def test_pay_period_pdf_lists_all_26_periods_with_dates_and_labels():
    entry = _manifest_entry()
    pdf = render_pay_period_pdf(_payload(_typed_result(), entry))

    assert pdf.startswith(b"%PDF")
    # Header band and carry-over row labels.
    assert b"Pay Periods" in pdf
    assert b"Carry-over" in pdf
    assert b"Totals" in pdf
    # The covered leave-type labels from the golden categories.
    assert b"Leave types shown: Annual, Sick" in pdf
    # One "start - end" date label per period row: 26 of them, first and last
    # pinned exactly.
    assert pdf.count(b" - ") == 26
    assert b"Jan 11 - Jan 24" in pdf
    assert b"Dec 27 - Jan 9" in pdf
