#!/usr/bin/env python3
"""Capture typed-result JSON goldens for the shared renderer (Row 8, 8A1).

Writes one sorted-key typed-result JSON per family into
``tests/goldens/results/`` with a SHA-256 record, so byte-parity checks can
prove the renderer consumed the exact typed result. No wall clock enters the
pipeline (every cutoff is the frozen local date).

Run: .venv/bin/python tools/capture_report_results.py
"""

from __future__ import annotations

import copy
import hashlib
import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
RESULTS = REPO / "tests" / "goldens" / "results"
FIXTURES = REPO / "android" / "qa" / "fixtures"
FROZEN_DATE = "2026-01-16"

sys.path.insert(0, str(REPO / "src"))

from useorlose.report_data import ReportRequest, build_report, result_to_dict  # noqa: E402


def load_fixture(relative: str) -> dict:
    base = FIXTURES / relative
    files: dict = {}
    for path in sorted(base.rglob("*")):
        if path.is_file() and path.suffix == ".json":
            files[path.relative_to(base).as_posix()] = json.loads(path.read_text(encoding="utf-8"))
    return files


def with_sick_use(files: dict) -> dict:
    copied = copy.deepcopy(files)
    copied["leave_years/2026.json"]["transactions"].append(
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


def main() -> int:
    RESULTS.mkdir(parents=True, exist_ok=True)
    calendar = load_fixture("calendar-2026")
    yoy = load_fixture("yoy-fixture/yoy-comparison")

    cases: list[tuple[str, dict]] = [
        (
            "balance-annual",
            build_report(
                calendar,
                ReportRequest(family="balance", year=2026, category="annual", cutoff=FROZEN_DATE),
                local_date=FROZEN_DATE,
            ),
        ),
        (
            "balance-sick",
            build_report(
                calendar,
                ReportRequest(family="balance", year=2026, category="sick", cutoff=FROZEN_DATE),
                local_date=FROZEN_DATE,
            ),
        ),
        (
            "comparison-annual",
            build_report(
                yoy, ReportRequest(family="comparison", category="annual", cutoff="2024-02-29"), local_date=FROZEN_DATE
            ),
        ),
        (
            "month-2026-01",
            build_report(
                calendar, ReportRequest(family="month", year=2026, month=1, cutoff=FROZEN_DATE), local_date=FROZEN_DATE
            ),
        ),
        (
            "seasonality-month",
            build_report(
                calendar,
                ReportRequest(family="seasonality", year=2026, grouping="month", cutoff=FROZEN_DATE),
                local_date=FROZEN_DATE,
            ),
        ),
        (
            "heatmap-year",
            build_report(
                calendar,
                ReportRequest(family="heatmap", year=2026, view="year", cutoff=FROZEN_DATE),
                local_date=FROZEN_DATE,
            ),
        ),
        (
            # Issue #109: the phone's only heatmap graphic after #108; its
            # hi-res golden is heatmap-monthly-hi.
            "heatmap-monthly",
            build_report(
                calendar,
                ReportRequest(family="heatmap", year=2026, view="monthly", cutoff=FROZEN_DATE),
                local_date=FROZEN_DATE,
            ),
        ),
        (
            "cumulative-annual",
            build_report(
                calendar,
                ReportRequest(family="cumulative", year=2026, categories=("annual",), cutoff=FROZEN_DATE),
                local_date=FROZEN_DATE,
            ),
        ),
        (
            "cumulative-annual-sick",
            build_report(
                with_sick_use(calendar),
                ReportRequest(family="cumulative", year=2026, categories=("annual", "sick"), cutoff=FROZEN_DATE),
                local_date=FROZEN_DATE,
            ),
        ),
        (
            "calendar-2026-01",
            build_report(
                calendar,
                ReportRequest(family="calendar", year=2026, month=1, cutoff=FROZEN_DATE),
                local_date=FROZEN_DATE,
            ),
        ),
        (
            "pay-period-2026",
            build_report(
                calendar,
                ReportRequest(family="pay_period", year=2026),
                local_date=FROZEN_DATE,
            ),
        ),
    ]

    index = {"schema_version": 1, "generator": "tools/capture_report_results.py", "entries": []}
    for name, result in cases:
        payload = result_to_dict(result)
        encoded = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
        (RESULTS / f"{name}.json").write_text(json.dumps(payload, sort_keys=True, indent=2) + "\n", encoding="utf-8")
        index["entries"].append({"id": name, "sha256": hashlib.sha256(encoded).hexdigest(), "size": len(encoded)})
    (RESULTS / "manifest.json").write_text(json.dumps(index, sort_keys=True, indent=2) + "\n", encoding="utf-8")
    print(f"Wrote {len(cases)} typed-result goldens to tests/goldens/results/")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
