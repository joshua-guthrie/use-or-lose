#!/usr/bin/env python3
"""Capture characterization baselines of today's desktop report generators.

Pre-migration (Row 8): records how the *current* Pillow/Qt/SVG generators
render the pinned fixtures, so the shared renderer must reproduce the same
content and layout. These are characterization references, not byte
goldens; the shared renderer's byte goldens come after 8A2.

Run: QT_QPA_PLATFORM=offscreen .venv/bin/python tools/capture_report_baselines.py
The manifest schema is fixed by the planner; do not change it here.
"""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
from datetime import date
from decimal import Decimal
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
GOLDENS = REPO / "tests" / "goldens"
FIXTURE = REPO / "android" / "qa" / "fixtures" / "calendar-2026"
EXPECTED_TREE_DIGEST = "03e9e1757f73015b356b900703a13a88390e854f274c7bce78bd2f9f00c7aea9"
FROZEN_LOCAL_DATE = "2026-01-16"
TIMEZONE = "America/New_York"


def env_checks() -> None:
    assert os.environ.get("TZ", TIMEZONE) == TIMEZONE, "Set TZ=America/New_York"
    assert os.environ.get("QT_QPA_PLATFORM") == "offscreen", "Set QT_QPA_PLATFORM=offscreen"
    assert os.environ.get("PYTHONHASHSEED") == "0", "Set PYTHONHASHSEED=0"


def tree_digest(root: Path) -> str:
    """The store tree digest (StoreDigest.tree): sorted `name\0sha256\n` lines."""
    lines = []
    for path in sorted(root.rglob("*")):
        if not path.is_file():
            continue
        rel = path.relative_to(root).as_posix()
        file_hash = hashlib.sha256(path.read_bytes()).hexdigest()
        lines.append(f"{rel}\u0000{file_hash}\n")
    return hashlib.sha256("".join(lines).encode("utf-8")).hexdigest()


def _manifest_skeleton() -> dict:
    return {
        "schema_version": 1,
        "generator": "tools/capture_report_baselines.py",
        "generator_sha256": "",
        "generator_source_revision": subprocess.run(
            ["git", "rev-parse", "HEAD"], cwd=REPO, check=True, capture_output=True, text=True
        ).stdout.strip(),
        "generator_environment": {
            "python": sys.version.split()[0],
            "platform": sys.platform,
            "QT_QPA_PLATFORM": "offscreen",
            "tz": TIMEZONE,
            "locale": "C",
        },
        "frozen_local_date": FROZEN_LOCAL_DATE,
        "timezone": TIMEZONE,
        "fixture": {
            "fixture_id": "calendar-2026",
            "tree_digest": EXPECTED_TREE_DIGEST,
            "manifest": "android/qa/fixtures/calendar-2026.manifest.json",
        },
        "profiles": {
            "balance-1610": {"format": "PNG", "width": 1610, "height": 1180},
            "analytics-1610": {"format": "PNG", "width": 1610, "height": 1000},
            "month-1920": {"format": "PNG|SVG", "width": 1920, "height": 1080},
            "calendar-usletter": {"format": "PDF", "page": "US Letter landscape"},
        },
        "entries": [],
    }


def record(manifest: dict, entry: dict, path: Path) -> None:
    data = path.read_bytes()
    digest = hashlib.sha256(data).hexdigest()
    entry.update({"path": str(path.relative_to(GOLDENS)), "sha256": digest, "size": len(data)})
    manifest["entries"].append(entry)


def capture_balance_family(manifest: dict) -> None:
    """Families 1: the six balance charts from the fixture store via the
    shared Pillow definitions, plus the yearly comparisons (family 2)."""
    sys.path.insert(0, str(REPO / "src"))
    from useorlose.charting import (
        ChartDimensions,
        LeaveChartSpec,
        category_balance_points,
        render_balance_chart,
        render_comparison_chart,
        round_up_to_nearest_ten,
        y_tick_step,
    )

    out_dir = GOLDENS / "balance"
    out_dir.mkdir(parents=True, exist_ok=True)

    categories = ["annual", "sick", "credit", "comp", "travel_comp", "time_off_award"]
    for category in categories:
        points, snapshot, maximum = category_balance_points(category, 2026, FIXTURE)
        # The companions floor the axis at 10, rounding the max up to tens.
        y_max = max(Decimal("10"), round_up_to_nearest_ten(maximum))
        dims = ChartDimensions(y_max=y_max)
        output = out_dir / f"{category}-leave-2026.png"
        spec = LeaveChartSpec(
            app_name="capture",
            title=f"{category} leave",
            category=category,
            product="annual",
        )
        render_balance_chart(
            spec.title,
            points,
            output,
            dims,
            y_tick_step(y_max),
        )
        record(
            manifest,
            {
                "id": f"balance-{category}-2026",
                "role": "characterization-reference",
                "family": "balance",
                "category": category,
                "generator": "charting.render_balance_chart",
                "generator_version": "pillow:charting.py@pre-migration",
                "profile": "balance-1610",
                "request": {"year": 2026, "local_date": FROZEN_LOCAL_DATE},
            },
            output,
        )

    # Yearly comparison captures (T-REP-YOY-01 synthetic): 2024 opening 20 h,
    # 2025 opening 30 h, no accruals, one use each on Feb 29/28.
    comparison_dir = out_dir
    for category in ("annual", "sick", "credit", "comp", "travel_comp", "time_off_award", "overtime"):
        points = [
            {"year": 2024, "value": Decimal("20")},
            {"year": 2025, "value": Decimal("30")},
        ]
        dims = ChartDimensions(y_max=Decimal("30"))
        output = comparison_dir / f"{category}-yearly-comparison-2026-02-29.png"
        render_comparison_chart(
            f"{category} yearly comparison",
            points,
            output,
            dims,
            y_tick_step(Decimal("30")),
            "year",
        )
        record(
            manifest,
            {
                "id": f"comparison-{category}-2026-02-29",
                "role": "characterization-reference",
                "family": "comparison",
                "category": category,
                "generator": "charting.render_comparison_chart",
                "generator_version": "pillow:charting.py@pre-migration",
                "profile": "balance-1610",
                "request": {"as_of": "2026-02-29"},
            },
            output,
        )


def capture_month_family(manifest: dict) -> None:
    """Family 3: the month report graphic as PNG and SVG.

    Drives the pinned month golden JSON (built with the frozen clock) so
    no wall-clock value enters the render; the embedded generation stamp is
    normalized exactly as the fixture builder does.
    """
    import datetime as datetime_module

    from useorlose_month_report_graphic import report as month_report

    golden_month = REPO / "android" / "qa" / "golden" / "calendar-2026" / "month-2026-01.json"
    month_json = json.loads(golden_month.read_text(encoding="utf-8"))
    balance_json = month_json.get("balance_as_of_today")
    projected_json = month_json.get("projected_balance")
    data = month_report.ReportData(
        month_json=month_json,
        balance_json=balance_json,
        projected_json=projected_json,
        pay_periods_json=None,
        today=date(2026, 1, 16),
        generated_at=datetime_module.datetime(2026, 1, 16, 0, 0),
    )
    out_dir = GOLDENS / "month"
    out_dir.mkdir(parents=True, exist_ok=True)
    for kind, ext in (("png", "png"), ("svg", "svg")):
        output = out_dir / f"month-2026-01.{ext}"
        if kind == "png":
            month_report.render_png(data, output, 1920)
        else:
            output.write_text(month_report.render_svg(data, 1920), encoding="utf-8")
        record(
            manifest,
            {
                "id": f"month-2026-01-{kind}",
                "role": "characterization-reference",
                "family": "month",
                "generator": "useorlose_month_report_graphic",
                "generator_version": "pillow:report.py@pre-migration",
                "profile": "month-1920",
                "request": {"year": 2026, "month": 1, "local_date": FROZEN_LOCAL_DATE},
            },
            output,
        )


def _frozen_analytics():
    """Frozen analytics payload: the in-process CLI with Today = 2026-01-16."""
    import importlib

    from typer.testing import CliRunner

    balances = importlib.import_module("useorlose.commands.balances")

    class FrozenDate:
        @classmethod
        def today(cls):
            return date(2026, 1, 16)

    balances._date = FrozenDate
    from useorlose.cli import app

    result = CliRunner().invoke(app, ["list", "--year", "2026", "--json", "--data-dir", str(FIXTURE)])
    if result.exit_code != 0:
        raise SystemExit(f"CLI list failed: {result.output}")
    payload = json.loads(result.output)
    from useorlose_analytics.analytics import analyze_leave_year

    return payload, analyze_leave_year(payload, today=date(2026, 1, 16))


def _save_pixmap(pixmap, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if not pixmap.save(str(path), "PNG"):
        raise SystemExit(f"pixmap save failed: {path}")


def capture_analytics_families(manifest: dict) -> None:
    """Families 4-7: the Qt analytics views, rendered offscreen from the
    frozen fixture data. These are characterization references of today's
    QPainter renderer."""
    from PySide6.QtWidgets import QApplication

    from useorlose.usage_comparison import cumulative_usage
    from useorlose_analytics import charts as analytics_charts
    from useorlose_analytics.seasonality import seasonality_series

    QApplication.instance() or QApplication([])
    payload, data = _frozen_analytics()
    out_dir = GOLDENS / "analytics"
    out_dir.mkdir(parents=True, exist_ok=True)

    # Seasonality: month grouping, all leave used.
    series = seasonality_series(
        data["seasonality_context"]["snapshot"],
        grouping="month",
        category=None,
        activity="used",
        cutoff=date(2026, 1, 16),
    )
    seasonality_png = out_dir / "seasonality-all-used-2026.png"
    _save_pixmap(
        analytics_charts.render_horizontal_bar_chart(
            series["title"], series["rows"], series["label_key"], series["series"]
        ),
        seasonality_png,
    )
    record(
        manifest,
        {
            "id": "analytics-seasonality",
            "role": "characterization-reference",
            "family": "analytics",
            "generator": "useorlose_analytics.charts.render_horizontal_bar_chart",
            "generator_version": "qt:charts.py@pre-migration",
            "profile": "analytics-1610",
            "request": {"grouping": "month", "selection": "all-used", "local_date": FROZEN_LOCAL_DATE},
        },
        seasonality_png,
    )

    # Heatmaps: year and monthly views of all leave used.
    heat_rows = data["heatmap_series"]["all-used"]
    for view, renderer in (
        ("year", analytics_charts.render_heatmap),
        ("month", analytics_charts.render_monthly_heatmap),
    ):
        heatmap_png = out_dir / f"heatmap-{view}-2026.png"
        _save_pixmap(renderer("All Leave Used Heatmap — 2026", heat_rows), heatmap_png)
        record(
            manifest,
            {
                "id": f"analytics-heatmap-{view}",
                "role": "characterization-reference",
                "family": "analytics",
                "generator": f"useorlose_analytics.charts.{renderer.__name__}",
                "generator_version": "qt:charts.py@pre-migration",
                "profile": "analytics-1610",
                "request": {"selection": "all-used", "view": view, "local_date": FROZEN_LOCAL_DATE},
            },
            heatmap_png,
        )

    # Lifecycle summary rendered as grouped horizontal bars.
    lifecycle_png = out_dir / "lifecycle-summary-2026.png"
    _save_pixmap(
        analytics_charts.render_horizontal_bar_chart(
            "Overtime, comp and credit",
            data["lifecycle"]["summary"],
            "metric",
            [
                ("through_today", "Through Today"),
                ("future_scheduled", "Future Scheduled"),
                ("full_leave_year", "Leave Year"),
            ],
        ),
        lifecycle_png,
    )
    record(
        manifest,
        {
            "id": "analytics-lifecycle",
            "role": "characterization-reference",
            "family": "analytics",
            "generator": "useorlose_analytics.charts.render_horizontal_bar_chart",
            "generator_version": "qt:charts.py@pre-migration",
            "profile": "analytics-1610",
            "request": {"view": "summary", "local_date": FROZEN_LOCAL_DATE},
        },
        lifecycle_png,
    )

    # Cumulative usage: annual alone, from the frozen ledger payload.
    cumulative_png = out_dir / "cumulative-annual-2026.png"
    _save_pixmap(analytics_charts.render_cumulative_usage(cumulative_usage(payload, ("annual",))), cumulative_png)
    record(
        manifest,
        {
            "id": "analytics-cumulative",
            "role": "characterization-reference",
            "family": "analytics",
            "generator": "useorlose_analytics.charts.render_cumulative_usage",
            "generator_version": "qt:charts.py@pre-migration",
            "profile": "analytics-1610",
            "request": {"categories": ["annual"], "local_date": FROZEN_LOCAL_DATE},
        },
        cumulative_png,
    )


def capture_calendar_pdf(manifest: dict) -> None:
    """Family 8: the Calendar SVG->PDF path, rendered offscreen at US
    Letter landscape from the pinned month golden."""
    from PySide6.QtCore import QMarginsF
    from PySide6.QtGui import QPageLayout, QPageSize
    from PySide6.QtPrintSupport import QPrinter
    from PySide6.QtWidgets import QApplication

    from useorlose_gui.main_window import MainWindow

    QApplication.instance() or QApplication([])
    golden_month = REPO / "android" / "qa" / "golden" / "calendar-2026" / "month-2026-01.json"
    out_dir = GOLDENS / "calendar"
    out_dir.mkdir(parents=True, exist_ok=True)
    output = out_dir / "calendar-2026-01.pdf"

    window = MainWindow()
    window.month_json = json.loads(golden_month.read_text(encoding="utf-8"))
    window.today = date(2026, 1, 16)
    printer = QPrinter(QPrinter.HighResolution)
    printer.setOutputFormat(QPrinter.PdfFormat)
    printer.setOutputFileName(str(output))
    layout = QPageLayout(
        QPageSize(QPageSize.Letter), QPageLayout.Landscape, QMarginsF(0, 0, 0, 0), QPageLayout.Millimeter
    )
    printer.setPageLayout(layout)
    window._print_document(printer)
    record(
        manifest,
        {
            "id": "calendar-pdf",
            "role": "characterization-reference",
            "family": "calendar",
            "generator": "useorlose_gui.main_window._print_document",
            "generator_version": "qt:QPrinter+QSvgRenderer@pre-migration",
            "profile": "calendar-usletter",
            "request": {"year": 2026, "month": 1, "local_date": FROZEN_LOCAL_DATE},
            "dimensions": [612, 792],
        },
        output,
    )


def main() -> int:
    env_checks()
    sys.path.insert(0, str(REPO / "src"))
    digest = tree_digest(FIXTURE)
    if digest != EXPECTED_TREE_DIGEST:
        raise SystemExit(
            f"Fixture tree digest mismatch: {digest} != {EXPECTED_TREE_DIGEST}. "
            "Regenerate fixtures via android/qa/fixtures/build_calendar_fixture.py."
        )
    GOLDENS.mkdir(parents=True, exist_ok=True)
    manifest = _manifest_skeleton()
    manifest["generator_sha256"] = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
    capture_balance_family(manifest)
    capture_month_family(manifest)
    capture_analytics_families(manifest)
    capture_calendar_pdf(manifest)
    (GOLDENS / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print(f"Wrote {len(manifest['entries'])} entries to tests/goldens/manifest.json")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
