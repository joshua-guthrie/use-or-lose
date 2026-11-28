from __future__ import annotations

import re
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
README = ROOT / "README.md"


EXPECTED_SCREENSHOTS = {
    "examples/useorlose-calendar-main-screen.png",
    "examples/useorlose-calendar-edit-leave.png",
    "examples/useorlose-calendar-preferences.png",
    "examples/useorlose-calendar-force-balance.png",
    "examples/useorlose-calendar-expiring-leave.png",
    "examples/useorlose-calendar-transactions.png",
    "examples/useorlose-analytics-main.png",
    "examples/useorlose-analytics-seasonality.png",
    "examples/useorlose-analytics-calendar-heatmap.png",
    "examples/useorlose-analytics-overtime-comp-credit.png",
    "examples/useorlose-analytics-supporting-transactions.png",
    "examples/annual-leave-chart-sample.png",
    "examples/sick-leave-chart-sample.png",
    "examples/credit-hours-chart-sample.png",
    "examples/comp-time-chart-sample.png",
    "examples/travel-comp-chart-sample.png",
    "examples/time-off-award-chart-sample.png",
    "examples/annual-leave-yearly-comparison-sample.png",
    "examples/sick-leave-yearly-comparison-sample.png",
    "examples/credit-hours-yearly-comparison-sample.png",
    "examples/comp-time-yearly-comparison-sample.png",
    "examples/travel-comp-yearly-comparison-sample.png",
    "examples/time-off-award-yearly-comparison-sample.png",
    "examples/overtime-yearly-comparison-sample.png",
    "examples/month-report-sample.png",
}


def test_readme_links_the_wiki_which_documents_the_companions() -> None:
    text = README.read_text(encoding="utf-8")
    # The detailed companion/app screenshots moved to the wiki's companion
    # charts page; the README keeps the logo and the wiki links.
    assert "assets/useorlose-logo.png" in text
    assert "github.com/joshua-guthrie/use-or-lose/wiki" in text
    for relative_path in EXPECTED_SCREENSHOTS:
        assert (ROOT / relative_path).is_file(), f"Missing screenshot: {relative_path}"


def test_readme_screenshots_are_high_resolution_png_files() -> None:
    for relative_path in EXPECTED_SCREENSHOTS:
        with Image.open(ROOT / relative_path) as image:
            assert image.format == "PNG"
            assert image.width >= 1200, f"{relative_path} is only {image.width}px wide"
            assert image.height >= 700, f"{relative_path} is only {image.height}px high"


def test_readme_identifies_the_cli_as_main_and_lists_the_companions() -> None:
    text = README.read_text(encoding="utf-8")

    assert "**The CLI** (`use-or-lose`)" in text
    assert "**Calendar** (`UseOrLoseCalendar`)" in text
    assert "**Analytics** (`UseOrLoseAnalytics`)" in text
    assert "The CLI, both GUIs and the Android app all run the same accounting engine" in text
