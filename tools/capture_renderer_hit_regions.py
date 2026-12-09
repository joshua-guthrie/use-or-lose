#!/usr/bin/env python3
"""Capture the shared renderer's hit-region goldens (Row 8, Q1 seam).

Records, per interactive family, the exact image-space hit regions the shared
renderer emits from the pinned fixtures, so the Android bridge and the desktop
renderer can be proven to agree on tap geometry (not just bytes). Only
interactive families are captured; the month graphic returns no regions.

Run: python3 tools/capture_renderer_hit_regions.py
"""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
GOLDENS = REPO / "tests" / "goldens" / "renderer" / "hit_regions"
FIXTURES = REPO / "android" / "qa" / "fixtures"
FROZEN_DATE = "2026-01-16"

sys.path.insert(0, str(REPO / "src"))

from useorlose.render import ATLAS_VERSION, RENDERER_VERSION, render_png_hit_regions  # noqa: E402
from useorlose.report_data import ReportRequest, build_report, result_payload  # noqa: E402


def load_files(fixture_dir: Path) -> dict:
    files = {}
    for path in sorted(fixture_dir.rglob("*")):
        if not path.is_file() or path.suffix != ".json":
            continue
        files[path.relative_to(fixture_dir).as_posix()] = json.loads(path.read_text(encoding="utf-8"))
    return files


def _canonical(regions: list[dict]) -> str:
    return json.dumps(regions, sort_keys=True, separators=(",", ":"))


def _cases(calendar: dict):
    yield (
        "balance-annual",
        "balance",
        "balance-1610",
        {"year": 2026, "category": "annual", "local_date": FROZEN_DATE},
        build_report(
            calendar,
            ReportRequest(family="balance", year=2026, category="annual", cutoff=FROZEN_DATE),
            local_date=FROZEN_DATE,
        ),
    )
    yield (
        "heatmap-year",
        "heatmap",
        "analytics-1610",
        {"view": "year", "selection": "all-used"},
        build_report(
            calendar,
            ReportRequest(family="heatmap", year=2026, view="year", cutoff=FROZEN_DATE),
            local_date=FROZEN_DATE,
        ),
    )
    yield (
        "heatmap-month",
        "heatmap",
        "analytics-1610",
        {"view": "month", "selection": "all-used"},
        build_report(
            calendar,
            ReportRequest(family="heatmap", year=2026, view="month", cutoff=FROZEN_DATE),
            local_date=FROZEN_DATE,
        ),
    )


def build_entries() -> list[dict]:
    """Return the hit-region goldens, each entry carrying the full region list."""
    calendar = load_files(FIXTURES / "calendar-2026")
    entries = []
    for name, family, profile, request, result in _cases(calendar):
        regions = render_png_hit_regions(result_payload(result, profile=profile))
        encoded = _canonical(regions).encode("utf-8")
        entries.append(
            {
                "id": name,
                "family": family,
                "profile": profile,
                "request": request,
                "count": len(regions),
                "sha256": hashlib.sha256(encoded).hexdigest(),
                "size": len(encoded),
                "regions": regions,
            }
        )
    return entries


def main() -> int:
    GOLDENS.mkdir(parents=True, exist_ok=True)
    entries = build_entries()
    for entry in entries:
        (GOLDENS / f"{entry['id']}.json").write_text(
            json.dumps(entry.pop("regions"), sort_keys=True, indent=2) + "\n", encoding="utf-8"
        )
    manifest = {
        "schema_version": 1,
        "generator": "tools/capture_renderer_hit_regions.py",
        "renderer_version": RENDERER_VERSION,
        "assets_version": ATLAS_VERSION,
        "frozen_local_date": FROZEN_DATE,
        "entries": entries,
    }
    (GOLDENS / "manifest.json").write_text(json.dumps(manifest, sort_keys=True, indent=2) + "\n", encoding="utf-8")
    print(f"Wrote {len(entries)} hit-region goldens to tests/goldens/renderer/hit_regions/")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
