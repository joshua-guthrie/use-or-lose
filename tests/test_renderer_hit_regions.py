"""Hit-region seam tests (Row 8, Q1).

Pins the ``render_png_hit_regions`` surface against the committed goldens under
``tests/goldens/renderer/hit_regions/`` and asserts the regions are in the
PNG's own coordinate space (top-left origin) with the exact row/date keys the
consumer uses to invert its display transform. The rendered bytes are covered
separately by ``test_renderer_equivalence.test_byte_goldens_match_committed_manifest``.
"""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
GOLDENS = REPO / "tests" / "goldens" / "renderer" / "hit_regions"

sys.path.insert(0, str(REPO / "src"))
sys.path.insert(0, str(REPO / "tools"))

from useorlose.render import RENDERER_VERSION, render_png, render_png_hit_regions  # noqa: E402
from useorlose.report_data import ReportRequest, build_report, result_payload  # noqa: E402


def _fixture(relative: str) -> dict:
    base = REPO / "android" / "qa" / "fixtures" / relative
    files: dict = {}
    for path in sorted(base.rglob("*")):
        if path.is_file() and path.suffix == ".json":
            files[path.relative_to(base).as_posix()] = json.loads(path.read_text(encoding="utf-8"))
    return files


def _calendar() -> dict:
    return _fixture("calendar-2026")


def _canonical(regions: list[dict]) -> str:
    return json.dumps(regions, sort_keys=True, separators=(",", ":"))


def test_hit_region_goldens_match_committed_manifest():
    import capture_renderer_hit_regions as capture

    committed = json.loads((GOLDENS / "manifest.json").read_text(encoding="utf-8"))
    regenerated = capture.build_entries()
    committed_by_id = {entry["id"]: entry for entry in committed["entries"]}
    regenerated_by_id = {entry["id"]: entry for entry in regenerated}
    assert set(committed_by_id) == set(regenerated_by_id)

    for entry_id, expected in committed_by_id.items():
        actual = regenerated_by_id[entry_id]
        assert actual["sha256"] == expected["sha256"], entry_id
        assert actual["size"] == expected["size"], entry_id
        assert actual["count"] == expected["count"], entry_id
        committed_regions = json.loads((GOLDENS / f"{entry_id}.json").read_text(encoding="utf-8"))
        assert actual["regions"] == committed_regions, entry_id


def test_balance_annual_hit_regions():
    files = _calendar()
    result = build_report(
        files,
        ReportRequest(family="balance", year=2026, category="annual", cutoff="2026-01-16"),
        local_date="2026-01-16",
    )
    payload = result_payload(result, profile="balance-1610")
    regions = render_png_hit_regions(payload)

    expected = json.loads((GOLDENS / "balance-annual.json").read_text(encoding="utf-8"))
    assert regions == expected
    assert len(regions) == 26

    # Every region is keyed to a pay-period end date and stays inside the
    # 1610x1180 canvas the PNG uses (top-left origin, y increasing downward).
    for region in regions:
        assert region["key"].startswith("period_end=")
        assert 0 <= region["x0"] <= region["x1"] < 1610
        assert 0 <= region["y0"] <= region["y1"] < 1180

    # Hit regions are the exact geometry of the rendered bytes: re-rendering the
    # PNG through the shared draw path must not change its digest.
    assert hashlib.sha256(render_png(payload)).hexdigest() == (
        "c04a01742b718b9a19e317c68bd13539ca779f71e4fda601f51262bb50b94368"
    )


def test_heatmap_year_hit_regions():
    files = _calendar()
    result = build_report(
        files,
        ReportRequest(family="heatmap", year=2026, view="year", cutoff="2026-01-16"),
        local_date="2026-01-16",
    )
    regions = render_png_hit_regions(result_payload(result, profile="analytics-1610"))

    expected = json.loads((GOLDENS / "heatmap-year.json").read_text(encoding="utf-8"))
    assert regions == expected
    assert len(regions) == 364

    keys = [region["key"] for region in regions]
    assert keys == sorted(keys)  # ascending date order
    assert "date=2026-01-13" in keys  # the acceptance-pinned Jan 13 cell
    for region in regions:
        assert region["key"].startswith("date=")
        assert 0 <= region["x0"] <= region["x1"] < 1610


def test_heatmap_month_hit_regions():
    files = _calendar()
    result = build_report(
        files,
        ReportRequest(family="heatmap", year=2026, view="month", cutoff="2026-01-16"),
        local_date="2026-01-16",
    )
    regions = render_png_hit_regions(result_payload(result, profile="analytics-1610"))

    expected = json.loads((GOLDENS / "heatmap-month.json").read_text(encoding="utf-8"))
    assert regions == expected
    for region in regions:
        assert region["key"].startswith("date=")
        assert region["x0"] <= region["x1"]
        assert region["y0"] <= region["y1"]


def test_month_graphic_returns_no_hit_regions():
    files = _calendar()
    result = build_report(
        files,
        ReportRequest(family="month", year=2026, month=1, cutoff="2026-01-16"),
        local_date="2026-01-16",
    )
    assert render_png_hit_regions(result_payload(result, profile="month-1920")) == []


def test_renderer_version_unchanged_by_hit_region_seam():
    # The hit-region seam exposes geometry the drawers already compute; it must
    # not change the renderer/atlas version contract.
    assert RENDERER_VERSION == "1"
