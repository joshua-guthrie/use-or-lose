#!/usr/bin/env python3
"""Capture the shared renderer's byte goldens (Row 8, 8A2).

Renders every family/profile from the pinned fixtures with the frozen local
date and records, per entry, the typed-result SHA-256 and the rendered
artifact SHA-256/size/dimensions, so "identical bytes from equally-wrong data"
cannot pass. Run: .venv/bin/python tools/capture_renderer_goldens.py
"""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
GOLDENS = REPO / "tests" / "goldens" / "renderer"
FIXTURES = REPO / "android" / "qa" / "fixtures"
FROZEN_DATE = "2026-01-16"

sys.path.insert(0, str(REPO / "src"))

from useorlose.render import ATLAS_VERSION, RENDERER_VERSION, render_calendar_pdf, render_pay_period_pdf, render_png  # noqa: E402
from useorlose.report_data import ReportRequest, build_report, result_payload, result_sha256  # noqa: E402


def load_files(fixture_dir: Path) -> dict:
    files = {}
    for path in sorted(fixture_dir.rglob("*")):
        if not path.is_file() or path.suffix != ".json":
            continue
        files[path.relative_to(fixture_dir).as_posix()] = json.loads(path.read_text(encoding="utf-8"))
    return files


def _record(manifest: dict, entry: dict, data: bytes, dimensions: list[int]) -> None:
    digest = hashlib.sha256(data).hexdigest()
    entry.update({"sha256": digest, "size": len(data), "dimensions": dimensions})
    manifest["entries"].append(entry)


def _entry(family: str, profile: str, request: dict, result) -> dict:
    return {
        "id": _entry_id(family, profile, request),
        "family": family,
        "profile": profile,
        "request": request,
        "renderer_version": RENDERER_VERSION,
        "assets_version": ATLAS_VERSION,
        "typed_result_sha256": result_sha256(result),
    }


def _record_hi(manifest: dict, family: str, profile: str, hi_profile: str, request: dict, result) -> None:
    """Issue #114: record the same typed result re-rendered at a hi-res
    profile (a true render at a larger canvas scale, not a pixel blow-up).
    The id is the standard entry's id plus a "-hi" suffix."""
    data = render_png(result_payload(result, profile=hi_profile))
    entry = _entry(family, hi_profile, request, result)
    entry["id"] = f"{_entry_id(family, hi_profile, request)}-hi"
    _record(manifest, entry, data, _dimensions(family, data))


def _entry_id(family: str, profile: str, request: dict) -> str:
    parts = [family]
    if request.get("category"):
        parts.append(str(request["category"]))
    if request.get("view"):
        parts.append(str(request["view"]))
    if request.get("grouping"):
        parts.append(str(request["grouping"]))
    if request.get("categories"):
        parts.append("-".join(request["categories"]))
    if request.get("month"):
        parts.append(f"{request.get('year')}-{request.get('month'):02d}")
    return "-".join(parts)


def _dimensions(family: str, data: bytes) -> list[int]:
    if family == "calendar":
        return [612, 792]
    import io

    from PIL import Image

    image = Image.open(io.BytesIO(data))
    return [image.width, image.height]


def _pdf_page_dimensions(pdf: bytes) -> list[int]:
    """The actual MediaBox of a generated PDF page, parsed from the bytes."""
    import re

    match = re.search(rb"/MediaBox \[0 0 ([\d.]+) ([\d.]+)\]", pdf)
    if not match:
        raise RuntimeError("No MediaBox in generated PDF")
    return [int(float(match.group(1))), int(float(match.group(2)))]


def capture(manifest: dict) -> None:
    calendar = load_files(FIXTURES / "calendar-2026")

    # Balance family (six categories).
    for category in ("annual", "sick", "credit", "comp", "travel_comp", "time_off_award"):
        result = build_report(
            calendar,
            ReportRequest(family="balance", year=2026, category=category, cutoff=FROZEN_DATE),
            local_date=FROZEN_DATE,
        )
        data = render_png(result_payload(result, profile="balance-1610"))
        entry = _entry(
            "balance", "balance-1610", {"year": 2026, "category": category, "local_date": FROZEN_DATE}, result
        )
        _record(manifest, entry, data, _dimensions("balance", data))

    # Issue #114: hi-res balance (4x true render) for the zoom/share artifact.
    annual_balance = build_report(
        calendar,
        ReportRequest(family="balance", year=2026, category="annual", cutoff=FROZEN_DATE),
        local_date=FROZEN_DATE,
    )
    _record_hi(
        manifest,
        "balance",
        "balance-1610",
        "balance-6440",
        {"year": 2026, "category": "annual", "local_date": FROZEN_DATE},
        annual_balance,
    )

    # Comparison family (seven categories, YoY fixture). The selected leap-day
    # clamps to Feb 28 in non-leap years (19 h in 2024, 28 h in 2025).
    yoy = load_files(FIXTURES / "yoy-fixture" / "yoy-comparison")
    for category in ("annual", "sick", "credit", "comp", "travel_comp", "time_off_award", "overtime"):
        result = build_report(
            yoy, ReportRequest(family="comparison", category=category, cutoff="2024-02-29"), local_date=FROZEN_DATE
        )
        data = render_png(result_payload(result, profile="balance-1610"))
        entry = _entry("comparison", "balance-1610", {"category": category, "as_of": "2024-02-29"}, result)
        _record(manifest, entry, data, _dimensions("comparison", data))

    # Seasonality (month/weekday/pay-period).
    for grouping in ("month", "weekday", "pay_period"):
        result = build_report(
            calendar,
            ReportRequest(family="seasonality", year=2026, grouping=grouping, cutoff=FROZEN_DATE),
            local_date=FROZEN_DATE,
        )
        data = render_png(result_payload(result, profile="analytics-1610"))
        entry = _entry("seasonality", "analytics-1610", {"grouping": grouping, "selection": "all-used"}, result)
        _record(manifest, entry, data, _dimensions("seasonality", data))

    # Issue #114: hi-res seasonality (month grouping) at 4x.
    seasonality_month = build_report(
        calendar,
        ReportRequest(family="seasonality", year=2026, grouping="month", cutoff=FROZEN_DATE),
        local_date=FROZEN_DATE,
    )
    _record_hi(
        manifest,
        "seasonality",
        "analytics-1610",
        "analytics-6440",
        {"grouping": "month", "selection": "all-used"},
        seasonality_month,
    )

    # Heatmaps.
    for view in ("year", "month", "monthly"):
        result = build_report(
            calendar, ReportRequest(family="heatmap", year=2026, view=view, cutoff=FROZEN_DATE), local_date=FROZEN_DATE
        )
        data = render_png(result_payload(result, profile="analytics-1610"))
        entry = _entry("heatmap", "analytics-1610", {"view": view, "selection": "all-used"}, result)
        _record(manifest, entry, data, _dimensions("heatmap", data))

    # Issue #114: hi-res monthly grid at 4x (the phone's only heatmap graphic).
    heatmap_monthly = build_report(
        calendar, ReportRequest(family="heatmap", year=2026, view="monthly", cutoff=FROZEN_DATE), local_date=FROZEN_DATE
    )
    _record_hi(
        manifest,
        "heatmap",
        "analytics-1610",
        "heatmap-monthly-3456",
        {"view": "monthly", "selection": "all-used"},
        heatmap_monthly,
    )

    # Cumulative (annual, and annual+sick with a synthetic 2 h sick use).
    for categories in (("annual",), ("annual", "sick")):
        files = calendar
        if "sick" in categories:
            files = _with_sick_use(calendar)
        result = build_report(
            files,
            ReportRequest(family="cumulative", year=2026, categories=categories, cutoff=FROZEN_DATE),
            local_date=FROZEN_DATE,
        )
        data = render_png(result_payload(result, profile="analytics-1610"))
        entry = _entry("cumulative", "analytics-1610", {"categories": list(categories)}, result)
        _record(manifest, entry, data, _dimensions("cumulative", data))

    # Issue #114: hi-res cumulative (annual) at 4x.
    cumulative_annual = build_report(
        calendar,
        ReportRequest(family="cumulative", year=2026, categories=("annual",), cutoff=FROZEN_DATE),
        local_date=FROZEN_DATE,
    )
    _record_hi(
        manifest,
        "cumulative",
        "analytics-1610",
        "analytics-6440",
        {"categories": ["annual"]},
        cumulative_annual,
    )

    # Month graphic.
    result = build_report(
        calendar, ReportRequest(family="month", year=2026, month=1, cutoff=FROZEN_DATE), local_date=FROZEN_DATE
    )
    data = render_png(result_payload(result, profile="month-1920"))
    entry = _entry("month", "month-1920", {"year": 2026, "month": 1, "local_date": FROZEN_DATE}, result)
    _record(manifest, entry, data, _dimensions("month", data))

    # Issue #114: hi-res month graphic at 2x (true render; Share-only - the
    # month report has no zoom).
    _record_hi(
        manifest,
        "month",
        "month-1920",
        "month-3840",
        {"year": 2026, "month": 1, "local_date": FROZEN_DATE},
        result,
    )

    # Pay-period report (issue #83).
    result = build_report(calendar, ReportRequest(family="pay_period", year=2026), local_date=FROZEN_DATE)
    data = render_png(result_payload(result, profile="pay-period-2200"))
    entry = _entry("pay_period", "pay-period-2200", {"year": 2026, "local_date": FROZEN_DATE}, result)
    _record(manifest, entry, data, _dimensions("pay_period", data))

    # Issue #114: hi-res pay-period sheet at 4x.
    _record_hi(
        manifest,
        "pay_period",
        "pay-period-2200",
        "pay-period-8800",
        {"year": 2026, "local_date": FROZEN_DATE},
        result,
    )

    # ACCT-006 owner-directed display amendment (2026-12-24): the exported
    # pay-period PDF is now a first-class artifact. Pin its bytes, size and
    # actual page dimensions next to the PNG goldens (same typed result,
    # pay-period-2200 input profile).
    pdf = render_pay_period_pdf(result_payload(result, profile="pay-period-2200"))
    entry = _entry("pay_period", "pay-period-2200", {"year": 2026, "local_date": FROZEN_DATE}, result)
    entry["id"] = "pay_period-pdf"
    _record(manifest, entry, pdf, _pdf_page_dimensions(pdf))

    # Calendar PDF.
    pdf = render_calendar_pdf(calendar, 2026, 1, local_date=FROZEN_DATE)
    entry = {
        "id": "calendar-pdf",
        "family": "calendar",
        "profile": "calendar-usletter",
        "request": {"year": 2026, "month": 1, "local_date": FROZEN_DATE},
        "renderer_version": RENDERER_VERSION,
        "assets_version": ATLAS_VERSION,
        "typed_result_sha256": "",
    }
    _record(manifest, entry, pdf, [612, 792])


def _with_sick_use(files: dict) -> dict:
    """A copy of the calendar store with one 2 h sick use on 2026-01-15."""
    import copy

    copied = copy.deepcopy(files)
    ledger = copied["leave_years/2026.json"]
    ledger["transactions"].append(
        {
            "id": "20260115-001",
            "date": "2026-01-15",
            "category": "sick",
            "direction": "used",
            "hours": 2,
            "status": "approved",
            "source": "manual",
        }
    )
    return copied


def build_manifest() -> dict:
    manifest = {
        "schema_version": 1,
        "generator": "tools/capture_renderer_goldens.py",
        "renderer_version": RENDERER_VERSION,
        "assets_version": ATLAS_VERSION,
        "frozen_local_date": FROZEN_DATE,
        "entries": [],
    }
    capture(manifest)
    return manifest


def main() -> int:
    manifest = build_manifest()
    GOLDENS.mkdir(parents=True, exist_ok=True)
    (GOLDENS / "manifest.json").write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(f"Wrote {len(manifest['entries'])} entries to tests/goldens/renderer/manifest.json")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
