"""Issue #183 (owner decision D4): one half-up hour-display rule.

Every surface rounds a displayed hour quantity to the nearest hundredth with
ties away from zero: 1.125 -> 1.13, -1.125 -> -1.13, 0.004 -> 0.00. Sums are
formed from the unrounded terms and rounded once, so
1.125 + 1.125 + 0.004 = 2.254 displays as 2.25 while the rows display 1.13,
1.13 and 0.00. Raw JSON values keep their exact bytes; only display-only
strings change. No expected value here is computed with the formatter it
exercises - every oracle string is a hand-written literal.
"""

from __future__ import annotations

import json
import os
from decimal import Decimal
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from typer.testing import CliRunner

from leave_year_support import store
from useorlose.report_format import format_hours, format_hours_compact, format_hours_signed

# --- Pure formatter oracles (literal expectations, E09) --------------------


def test_format_hours_ties_round_away_from_zero():
    assert format_hours(1.125) == "1.13"
    assert format_hours(-1.125) == "-1.13"
    assert format_hours(1.005) == "1.01"
    assert format_hours(-1.005) == "-1.01"
    assert format_hours(Decimal("2.675")) == "2.68"
    assert format_hours(0.004) == "0.00"
    assert format_hours(0.005) == "0.01"


def test_format_hours_never_displays_a_negative_zero():
    assert format_hours(-0.004) == "0.00"
    assert format_hours(Decimal("-0.004")) == "0.00"
    assert format_hours(0.0) == "0.00"


def test_format_hours_keeps_decimal_inputs_exact():
    # Decimal(str(value)) must preserve Decimal inputs, never route them
    # through a binary float.
    assert format_hours(Decimal("1.125")) == "1.13"
    assert format_hours(Decimal("0.004")) == "0.00"
    assert format_hours(Decimal("2.254")) == "2.25"


def test_format_hours_signed_uses_the_raw_sign_and_positive_zero():
    assert format_hours_signed(1.125) == "+1.13"
    assert format_hours_signed(-1.125) == "-1.13"
    assert format_hours_signed(-2.254) == "-2.25"
    assert format_hours_signed(2.254) == "+2.25"
    assert format_hours_signed(-0.004) == "+0.00"
    assert format_hours_signed(0.0) == "+0.00"


def test_format_hours_compact_trims_zeros_but_never_rounds_to_tenths():
    assert format_hours_compact(2.0) == "2"
    assert format_hours_compact(1.5) == "1.5"
    assert format_hours_compact(188.10) == "188.1"
    assert format_hours_compact(1.25) == "1.25"  # never "1.3"
    assert format_hours_compact(1.125) == "1.13"
    assert format_hours_compact(0.004) == "0"
    assert format_hours_compact(-0.004) == "0"


def test_sum_unrounded_terms_then_round_once():
    # E09: the rows each display their own rounded value (1.13, 1.13, 0.00
    # -> a naive 2.26), but the total is the Decimal sum of the original
    # values rounded once: 2.254 -> 2.25.
    terms = [Decimal("1.125"), Decimal("1.125"), Decimal("0.004")]
    assert [format_hours(term) for term in terms] == ["1.13", "1.13", "0.00"]
    total = sum(terms, Decimal("0"))
    assert format_hours(total) == "2.25"
    assert format_hours(-total) == "-2.25"
    # The displayed rows do NOT add to the displayed total - that is the
    # documented D4 property (the total is more accurate, not the rows).
    assert format_hours(1.13 + 1.13 + 0.00) == "2.26"


# --- Shared month line and calendar PDF (display-only strings) -------------


def _month_result_with_tie_entry() -> dict:
    from useorlose.render.calendar_pdf import build_calendar_pdf

    days = []
    for index in range(42):
        days.append(
            {
                "date": f"2026-01-{(index % 28) + 1:02d}",
                "in_display_month": True,
                "is_today": False,
                "holiday_name": "",
                "is_payday": False,
                "is_pay_period_end": False,
                "entries": [{"category": "annual", "direction": "used", "hours": 1.125, "status": "reconciled"}]
                if index == 15
                else [],
            }
        )
    result = {
        "year": 2026,
        "month": 1,
        "generated_at": "2026-01-16T12:00:00",
        "days": days,
        "pay_periods": [],
        "use_or_lose": {},
        "today_balances": [],
        "abbreviations": [],
    }
    pdf = build_calendar_pdf(result, profile={}, assets_version="test", renderer_version="test")
    return result, pdf


def test_calendar_pdf_entry_line_uses_the_half_up_rule():
    _result, pdf = _month_result_with_tie_entry()
    # The day cell line is "A -1.13" (a used row of 1.125 hours), encoded
    # in WinAnsi bytes like every other PDF text.
    assert b"A -1.13" in pdf


def test_month_report_graphic_svg_uses_the_half_up_rule():
    from datetime import date, datetime

    from useorlose_month_report_graphic.report import ReportData, render_svg

    data = ReportData(
        month_json={
            "year": 2026,
            "month": 7,
            "days": [
                {
                    "date": "2026-07-01",
                    "in_display_month": True,
                    "holiday_name": None,
                    "entries": [
                        {
                            "id": "20260701-001",
                            "category": "annual",
                            "direction": "used",
                            "hours": 1.125,
                            "status": "reconciled",
                            "source": "manual",
                            "description": "",
                        }
                    ],
                    "display_lines": ["A -1.13"],
                }
            ],
            "pay_periods": [],
        },
        balance_json={"balances": {"annual": 1.125, "sick": 2.675}},
        projected_json={
            "project_to": "2027-01-09",
            "balances": {"annual": 1.125, "sick": 2.675},
            "use_or_lose": {"carryover_limit": 240.0, "annual_carryover": 0.0, "use_or_lose": 0.0},
        },
        pay_periods_json=None,
        today=date(2026, 7, 1),
        generated_at=datetime(2026, 7, 1, 12, 30),
    )
    svg = render_svg(data, 1920)
    assert ">1.13<" in svg
    assert ">2.68<" in svg
    assert ">1.12<" not in svg


# --- Real CLI balance: display text and raw JSON bytes ---------------------


def _tie_store(base: Path) -> dict:
    """A minimal scratch store with the E09 tie transactions."""
    transactions = [
        {
            "id": "20260128-tie-a",
            "date": "2026-01-28",
            "category": "time_off_award",
            "direction": "earned",
            "hours": 1.125,
            "status": "reconciled",
            "source": "manual",
        },
        {
            "id": "20260128-tie-b",
            "date": "2026-01-28",
            "category": "time_off_award",
            "direction": "earned",
            "hours": 1.125,
            "status": "reconciled",
            "source": "manual",
        },
        {
            "id": "20260128-tie-c",
            "date": "2026-01-28",
            "category": "time_off_award",
            "direction": "earned",
            "hours": 0.004,
            "status": "reconciled",
            "source": "manual",
        },
        {
            "id": "20260129-tie-d",
            "date": "2026-01-29",
            "category": "time_off_award",
            "direction": "used",
            "hours": 1.125,
            "status": "reconciled",
            "source": "manual",
        },
    ]
    ledger, _config = store(base, transactions=transactions)
    return ledger


def _cli(argv: list[str]) -> tuple[int, str]:
    from useorlose.cli import app

    result = CliRunner().invoke(app, argv)
    return result.exit_code, result.stdout


def test_cli_balance_displays_the_half_up_total_and_keeps_raw_json_exact(tmp_path: Path):
    base = tmp_path / "data"
    _tie_store(base)
    common = ["balance", "--year", "2026", "--as-of", "2026-01-28", "--data-dir", str(base)]

    exit_code, stdout = _cli(common)
    assert exit_code == 0, stdout
    # The E09 total: rows would display 1.13 + 1.13 + 0.00 = 2.26, but the
    # command sums the unrounded terms first and rounds once to 2.25.
    assert "time_off_award: 2.25" in stdout
    assert "time_off_award: 2.26" not in stdout

    exit_code, stdout = _cli([*common, "--json"])
    assert exit_code == 0, stdout
    payload = json.loads(stdout)
    raw = payload["balances"]["time_off_award"]
    # Raw JSON precision survives: the stored sum is 2.254, byte-exact in
    # the response text, and never rewritten to a rounded display value.
    assert abs(raw - 2.254) < 1e-9
    assert '"time_off_award": 2.254' in stdout


def test_cli_activity_and_month_lines_follow_the_same_rule(tmp_path: Path):
    base = tmp_path / "data"
    _tie_store(base)

    exit_code, stdout = _cli(["activity", "--year", "2026", "--date", "2026-01-29", "--data-dir", str(base)])
    assert exit_code == 0, stdout
    assert "used=1.13" in stdout

    exit_code, stdout = _cli(["month", "--year", "2026", "--month", "1", "--json", "--data-dir", str(base)])
    assert exit_code == 0, stdout
    # The month command's JSON carries the shared day-tile lines.
    payload = json.loads(stdout)
    lines_by_date = {day["date"]: day["display_lines"] for day in payload["days"] if day["display_lines"]}
    assert lines_by_date["2026-01-28"] == ["TOA +1.13", "TOA +1.13", "TOA +0.00"]
    assert lines_by_date["2026-01-29"] == ["TOA -1.13"]
    # The raw day entries keep their exact JSON values.
    day = next(day for day in payload["days"] if day["date"] == "2026-01-28")
    assert [entry["hours"] for entry in day["entries"]] == [1.125, 1.125, 0.004]


def test_cli_reads_never_rewrite_the_store(tmp_path: Path):
    from leave_year_support import tree

    base = tmp_path / "data"
    _tie_store(base)
    before = tree(base)
    common = ["balance", "--year", "2026", "--as-of", "2026-01-28", "--data-dir", str(base)]
    assert _cli(common)[0] == 0
    assert _cli([*common, "--json"])[0] == 0
    assert _cli(["month", "--year", "2026", "--month", "1", "--json", "--data-dir", str(base)])[0] == 0
    assert tree(base) == before


# --- Qt balance table and Analytics table -----------------------------------


def test_gui_balance_table_uses_the_half_up_rule(monkeypatch):
    from PySide6.QtWidgets import QApplication

    from useorlose_gui.main_window import MainWindow

    QApplication.instance() or QApplication([])
    monkeypatch.setattr(MainWindow, "refresh", lambda self: None)
    window = MainWindow()
    window.month_json = {
        "balance_as_of_today": {"balances": {"annual": 1.125, "sick": 1.005}},
        "projected_balance": {"use_or_lose": {"use_or_lose": 2.675}},
    }
    window.balance_snapshot = window.month_json["balance_as_of_today"]
    window._render_balances()

    values = {}
    for row in range(window.balance_table.rowCount()):
        category = window.balance_table.item(row, 0).text()
        values[category] = (
            window.balance_table.item(row, 1).text(),
            window.balance_table.item(row, 2).text(),
        )
    # The annual row carries both the half-up balance and the half-up
    # use-or-lose figure; the sick row has no use-or-lose cell.
    assert values["Annual Leave"] == ("1.13", "2.68")
    assert values["Sick Leave"] == ("1.01", "")


def test_analytics_tables_use_the_half_up_rule():
    from useorlose_analytics.app import _format_number
    from useorlose_analytics.charts import _display, table_widget

    assert _format_number(1.125) == "1.13"
    assert _format_number(2.0) == "2"
    assert _display(1.125) == "1.13"
    assert _display(1.25) == "1.25"

    table = table_widget(
        [
            {"metric": "tie", "value": 1.125},
            {"metric": "whole", "value": 2.0},
        ],
        [("metric", "Metric"), ("value", "Value")],
    )
    assert table.item(0, 1).text() == "1.13"
    assert table.item(1, 1).text() == "2"


# --- Shared renderer hour text (month layout) ------------------------------


def test_shared_month_layout_formats_hours_half_up():
    from useorlose.render.layouts.month import _fmt

    assert _fmt(1.125) == "1.13"
    assert _fmt(-1.125) == "-1.13"
    assert _fmt(1.125, signed=True) == "+1.13"
    assert _fmt(-1.125, signed=True) == "-1.13"
    assert _fmt(2.675) == "2.68"
    # Sub-hundredth magnitudes still display at hundredths (the renderer's
    # blank-cell threshold is a separate, stricter cutoff).
    assert _fmt(0.004) == "0.00"
    # D4: a magnitude that rounds to zero never displays with a minus sign.
    assert _fmt(-0.004) == "0.00"
    assert _fmt(-0.004, signed=True) == "+0.00"


def test_month_report_graphic_never_displays_a_negative_zero():
    from useorlose_month_report_graphic.report import _fmt

    assert _fmt(1.125) == "1.13"
    assert _fmt(-1.125) == "-1.13"
    assert _fmt(-0.004) == "0.00"
    assert _fmt(-0.004, signed=True) == "+0.00"
    assert _fmt(0.004) == "0.00"


def test_gui_compact_fmt_never_displays_a_negative_zero():
    from useorlose_gui.main_window import _fmt

    # Unsigned _fmt shows the magnitude (callers add their own sign, e.g.
    # the payout line prepends "-"); the signed form carries the raw sign.
    assert _fmt(1.125) == "1.13"
    assert _fmt(-1.125) == "1.13"
    assert _fmt(-1.125, signed=True) == "-1.13"
    assert _fmt(-0.004) == "0"
    assert _fmt(-0.004, signed=True) == "+0"


def test_shared_renderer_display_helpers_follow_the_rule():
    from useorlose.render.calendar_pdf import _fmt as calendar_fmt
    from useorlose.render.layouts.analytics import _display as analytics_display
    from useorlose.render.layouts.pay_period import _display as pay_period_display

    assert analytics_display(1.125) == "1.13"
    assert analytics_display(2.0) == "2"
    assert pay_period_display(1.125) == "1.13"
    assert pay_period_display(2.0) == "2"
    assert calendar_fmt(1.125) == "1.13"
    assert calendar_fmt(2.675) == "2.68"
    # D4: no negative displayed zero from the PDF cell formatter either.
    assert calendar_fmt(-0.004) == "0.00"
