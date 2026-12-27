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


def _manifest_entry(entry_id: str = "pay_period") -> dict:
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    return next(entry for entry in manifest["entries"] if entry["id"] == entry_id)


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
    # ACCT-006 display amendment: one extra row for the visible footer.
    assert _png_dimensions(png) == (2200, 780)
    assert _png_dimensions(png) == tuple(entry["dimensions"])
    # The sheet height is the production geometry for 26 periods.
    assert pay_period_height(26) == 780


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
    # I214: the fixture has no adjustments or availability-only losses, so
    # the Other column is hidden and each leave-type group has exactly the
    # three sub-columns Earned | Used | Bal - and none of the retired
    # Adj/Unavail or loss columns (each canvas.text call is its own literal
    # run, so "(Heading)" pins the header exactly; the all-lowercase footer
    # text can never produce the capitalized runs).
    for heading in (b"(Earned)", b"(Used)", b"(Bal)"):
        assert heading in pdf
    assert b"(Other)" not in pdf
    assert b"(Adj)" not in pdf
    assert b"(Unavail)" not in pdf
    assert b"(Expired)" not in pdf
    assert b"(Forfeit)" not in pdf
    assert b"(Paid out)" not in pdf
    # The verbatim footer, once, below the Totals gridline.
    assert (
        b"Used includes leave you took and any hours that expired, were forfeited, "
        b"or were paid out. Expired, forfeited, and paid-out hours do not count toward FMLA. "
        b"Other shows adjustments and changes in availability."
    ) in pdf
    # One "start - end" date label per period row: 26 of them, first and last
    # pinned exactly.
    assert pdf.count(b" - ") == 26
    assert b"Jan 11 - Jan 24" in pdf
    assert b"Dec 27 - Jan 9" in pdf


def test_pay_period_pdf_bytes_match_the_committed_golden():
    """The exported PDF is byte-pinned: SHA-256, size and actual page
    dimensions all match the committed manifest entry."""
    entry = _manifest_entry("pay_period-pdf")
    pdf = render_pay_period_pdf(_payload(_typed_result(), entry))

    assert hashlib.sha256(pdf).hexdigest() == entry["sha256"]
    assert len(pdf) == entry["size"]
    # The recorded page dimensions are the real page geometry.
    import re

    match = re.search(rb"/MediaBox \[0 0 ([\d.]+) ([\d.]+)\]", pdf)
    assert match is not None
    assert [int(float(match.group(1))), int(float(match.group(2)))] == entry["dimensions"]


def test_pdf_used_cell_aggregates_all_four_loss_terms():
    """A period row and the Totals row sum taken + expired + forfeited +
    paid out into the single Used cell (raw hours before display rounding)."""
    result = _typed_result()
    period = result["periods"][0]
    # Annual: 14 taken + 1.5 expired + 3.25 forfeited + 4.125 paid out.
    period["expired"]["annual"] = 1.5
    period["forfeited"]["annual"] = 3.25
    period["paid_out"]["annual"] = 4.125
    totals = result["totals"]
    # Annual totals: 17 taken + the same four-term additions.
    totals["expired"]["annual"] = 1.5
    totals["forfeited"]["annual"] = 3.25
    totals["paid_out"]["annual"] = 4.125
    pdf = render_pay_period_pdf(_payload(result, _manifest_entry()))

    # 14 + 1.5 + 3.25 + 4.125 = 22.875 -> "22.88" on the period row;
    # 17 + 1.5 + 3.25 + 4.125 = 25.875 -> "25.88" on Totals.
    assert b"22.88" in pdf
    assert b"25.88" in pdf


def test_subcolumn_values_keep_used_aggregated_other_signed_and_unknown_balance_blank():
    from useorlose.render.layouts.pay_period import _subcolumn_values

    movement = {
        "earned": {"annual": 6.0},
        "used": {"annual": 2.0},
        "expired": {"annual": 1.0},
        "forfeited": {"annual": 3.0},
        "paid_out": {"annual": 4.0},
        "adjustment": {"annual": -1.5},
        "availability_only": {"annual": 2.5},
        "balance": {"annual": 10.0},
    }
    # Earned | Used (2+1+3+4) | Other (signed adjustment - availability) | Bal.
    assert _subcolumn_values(movement, "annual", ("Earned", "Used", "Other", "Bal")) == (6.0, 10.0, -4.0, 10.0)
    # An unknown balance stays None and renders blank, never zero.
    movement["balance"]["annual"] = None
    values = _subcolumn_values(movement, "annual", ("Earned", "Used", "Other", "Bal"))
    assert values[3] is None
    assert values[:3] == (6.0, 10.0, -4.0)
    # The same shared adapter feeds the Totals row.
    assert _subcolumn_values(movement, "annual", ("Earned", "Used", "Other", "Bal"))[1] == 10.0
    # Without the Other column in the layout the adapter drops it entirely.
    assert _subcolumn_values(movement, "annual", ("Earned", "Used", "Bal")) == (6.0, 10.0, None)
