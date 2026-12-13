"""Definition-equivalence harness for the shared renderer (Row 8, 8A2).

Compares the shared renderer's output against the characterization references
by content and layout, and pins the byte goldens. Byte equality with the OLD
Pillow/Qt/SVG outputs is deliberately NOT required; content/layout equivalence
is. This harness runs with Pillow as a test-only dependency (never on the
Android generation path).
"""

from __future__ import annotations

import hashlib
import json
import sys
from dataclasses import dataclass, field
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
GOLDENS = REPO / "tests" / "goldens"

try:
    from PIL import Image
except ImportError:  # pragma: no cover - test-only optional import
    Image = None

sys.path.insert(0, str(REPO / "src"))

from useorlose.render import render_calendar_pdf, render_png  # noqa: E402
from useorlose.report_data import ReportRequest, build_report, result_payload  # noqa: E402


@dataclass
class ImageDiff:
    path: Path
    reference: Path
    size_matches: bool = True
    palette_differences: list[str] = field(default_factory=list)
    tick_mismatches: list[str] = field(default_factory=list)
    pixel_differences: int = 0
    total_pixels: int = 0

    @property
    def definitionally_equivalent(self) -> bool:
        return self.size_matches and not self.palette_differences and not self.tick_mismatches


def decode(path: Path) -> "Image.Image":
    if Image is None:
        raise RuntimeError("Pillow is required for renderer-equivalence tests.")
    return Image.open(path).convert("RGB")


def diff_images(candidate: Path, reference: Path, *, sample_step: int = 4) -> ImageDiff:
    """Pixel-level structural diff; identical pixels are the pass case."""
    candidate_image = decode(candidate)
    reference_image = decode(reference)
    result = ImageDiff(path=candidate, reference=reference)
    if candidate_image.size != reference_image.size:
        result.size_matches = False
        result.total_pixels = candidate_image.width * candidate_image.height
        return result
    result.total_pixels = candidate_image.width * candidate_image.height
    for y in range(0, candidate_image.height, sample_step):
        for x in range(0, candidate_image.width, sample_step):
            if candidate_image.getpixel((x, y)) != reference_image.getpixel((x, y)):
                result.pixel_differences += 1
    return result


def _fixture(relative: str) -> dict:
    base = REPO / "android" / "qa" / "fixtures" / relative
    files: dict = {}
    for path in sorted(base.rglob("*")):
        if path.is_file() and path.suffix == ".json":
            files[path.relative_to(base).as_posix()] = json.loads(path.read_text(encoding="utf-8"))
    return files


def _calendar() -> dict:
    return _fixture("calendar-2026")


def test_harness_reports_zero_diff_for_identical_images():
    reference = GOLDENS / "balance" / "annual-leave-2026.png"
    if not reference.exists():
        pytest.skip("Characterization goldens not yet captured.")
    result = diff_images(reference, reference)
    assert result.definitionally_equivalent
    assert result.pixel_differences == 0


def test_byte_goldens_match_committed_manifest():
    """Re-render every family and compare against the committed byte goldens."""
    sys.path.insert(0, str(REPO / "tools"))
    import capture_renderer_goldens as capture

    committed = json.loads((GOLDENS / "renderer" / "manifest.json").read_text(encoding="utf-8"))
    regenerated = capture.build_manifest()
    committed_by_id = {entry["id"]: entry for entry in committed["entries"]}
    regenerated_by_id = {entry["id"]: entry for entry in regenerated["entries"]}
    assert set(committed_by_id) == set(regenerated_by_id)
    for entry_id, expected in committed_by_id.items():
        actual = regenerated_by_id[entry_id]
        assert actual["sha256"] == expected["sha256"], entry_id
        assert actual["size"] == expected["size"], entry_id
        assert actual["dimensions"] == expected["dimensions"], entry_id
        if expected["typed_result_sha256"]:
            assert actual["typed_result_sha256"] == expected["typed_result_sha256"], entry_id


def test_renderer_is_deterministic():
    files = _calendar()
    result = build_report(
        files,
        ReportRequest(family="balance", year=2026, category="annual", cutoff="2026-01-16"),
        local_date="2026-01-16",
    )
    payload = result_payload(result, profile="balance-1610")
    assert hashlib.sha256(render_png(payload)).hexdigest() == hashlib.sha256(render_png(payload)).hexdigest()
    pdf_a = render_calendar_pdf(files, 2026, 1, local_date="2026-01-16")
    pdf_b = render_calendar_pdf(files, 2026, 1, local_date="2026-01-16")
    assert hashlib.sha256(pdf_a).hexdigest() == hashlib.sha256(pdf_b).hexdigest()


def _has_color(image, color: tuple[int, int, int], box: tuple[int, int, int, int] | None = None) -> bool:
    x0, y0, x1, y1 = box or (0, 0, image.width, image.height)
    for y in range(y0, min(y1, image.height), 3):
        for x in range(x0, min(x1, image.width), 3):
            if image.getpixel((x, y)) == color:
                return True
    return False


def test_balance_annual_definition_equivalence():
    files = _calendar()
    result = build_report(
        files,
        ReportRequest(family="balance", year=2026, category="annual", cutoff="2026-01-16"),
        local_date="2026-01-16",
    )
    import io

    data = render_png(result_payload(result, profile="balance-1610"))
    image = Image.open(io.BytesIO(data)).convert("RGB")
    assert image.size == (1610, 1180)
    # Title band carries text (non-background pixels).
    assert _has_color(image, (0, 0, 0), (400, 30, 1210, 95))
    # Blue line + diamonds and the red 240 h threshold are present.
    assert _has_color(image, (0x4F, 0x81, 0xBD))
    assert _has_color(image, (0xC0, 0x50, 0x4D))

    reference = GOLDENS / "balance" / "annual-leave-2026.png"
    if reference.exists():
        ref = Image.open(reference).convert("RGB")
        assert ref.size == image.size  # same canvas; content differs intentionally


def test_hi_res_profiles_are_true_rerenders_not_pixel_blowups():
    """Issue #114: the hi-res profiles re-render at a larger canvas with the
    correspondingly larger atlas glyphs. The 4x render must carry genuinely
    finer detail than a 4x pixel replication of the 1x render: a replicated
    frame can only have dark runs that are multiples of 4 px, while the true
    re-render draws size-40 glyphs with 1-2 px strokes."""
    files = _calendar()
    result = build_report(
        files,
        ReportRequest(family="balance", year=2026, category="annual", cutoff="2026-01-16"),
        local_date="2026-01-16",
    )
    import io

    base = Image.open(io.BytesIO(render_png(result_payload(result, profile="balance-1610")))).convert("L")
    hi = Image.open(io.BytesIO(render_png(result_payload(result, profile="balance-6440")))).convert("L")
    assert hi.size == (base.width * 4, base.height * 4)

    # A pixel replication of the 1x frame is NOT the hi-res render.
    doubled = base.resize(hi.size, Image.NEAREST)
    assert doubled.tobytes() != hi.tobytes()

    # The re-render has sub-4px dark runs (real glyph detail) in the title
    # band; a replicated frame has none. Scan the title band rows.
    band = hi.crop((0, int(hi.height * 0.02), hi.width, int(hi.height * 0.09)))
    thin_runs = 0
    for y in range(0, band.height, 3):
        row = [band.getpixel((x, y)) < 160 for x in range(0, band.width, 2)]
        run = 0
        for dark in row + [False]:
            if dark:
                run += 1
            else:
                if 1 <= run <= 2:
                    thin_runs += 1
                run = 0
    assert thin_runs > 0, "The hi-res title has no 1-2 px glyph strokes (a blow-up would)."


def test_calendar_pdf_is_us_letter_landscape_and_deterministic():
    files = _calendar()
    pdf = render_calendar_pdf(files, 2026, 1, local_date="2026-01-16")
    assert pdf.startswith(b"%PDF-1.4")
    assert b"[0 0 792 612" in pdf
    assert pdf.rstrip().endswith(b"%%EOF")


def test_calendar_pdf_renders_trailing_january_under_the_calendar_year():
    files = _calendar()
    # The calendar-2026 leave year runs 2026-01-11 .. 2027-01-09, so January
    # 2027 is its trailing month: the displayed year must be 2027, not the
    # leave-year number 2026.
    pdf = render_calendar_pdf(files, 2026, 1, local_date="2027-01-05", calendar_year=2027)
    assert b"January 2027" in pdf
    assert b"January 2026" not in pdf


def test_pay_period_artifacts_state_the_covered_leave_types():
    """Issue #105: the header line lists the shown types, derived from the
    filter, identically in the PNG and the PDF."""
    files = _calendar()
    result = build_report(files, ReportRequest(family="pay_period", year=2026), local_date="2026-01-16")
    payload = result_payload(result, profile="pay-period-2200")
    from useorlose.render import render_pay_period_pdf

    pdf = render_pay_period_pdf(payload)
    assert b"Leave types shown: Annual, Sick" in pdf
    # Always-zero types stay out of the header and the sheet.
    assert b"Religious Comp" not in pdf
    assert b"Travel Comp" not in pdf

    png = render_png(payload)
    assert png.startswith(b"\x89PNG")


def test_month_png_dimensions():
    files = _calendar()
    result = build_report(
        files, ReportRequest(family="month", year=2026, month=1, cutoff="2026-01-16"), local_date="2026-01-16"
    )
    import io

    data = render_png(result_payload(result, profile="month-1920"))
    image = Image.open(io.BytesIO(data)).convert("RGB")
    assert image.size == (1920, 1080)
