import ast
import os
from datetime import date
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

from qt_column_sanity import (
    assert_table_columns_sane,
    assert_table_requires_long_probe,
    column_needs,
)
from test_gui_pay_periods import _period
from useorlose_analytics.charts import table_widget
from useorlose_gui.main_window import (
    AbbreviationsDialog,
    ExpirationStatusDialog,
    LeaveTransactionsDialog,
    MainWindow,
    SaveDayPreviewDialog,
)

FMLA_LABEL = "Family and Medical Leave Act (FMLA)"


def _application() -> QApplication:
    return QApplication.instance() or QApplication([])


def _shown(qtbot, widget, width=None, height=None):
    qtbot.addWidget(widget)
    if width is not None and height is not None:
        widget.resize(width, height)
    widget.show()
    qtbot.waitUntil(lambda: widget.isVisible())
    return widget


# ---------------------------------------------------------------- D01


def _d01_dialog():
    return SaveDayPreviewDialog(
        {"date": "2026-07-08"},
        {"fmla": -8.0, "restored_annual": 8.0},
        {"fmla": -4.0, "restored_annual": 1234.567},
    )


def test_d01_save_day_preview_default_width_columns_fit(qtbot):
    _application()
    dialog = _shown(qtbot, _d01_dialog())
    table = dialog.table
    qtbot.waitUntil(lambda: table.viewport().width() > 0 and table.columnWidth(0) > 0)
    assert_table_requires_long_probe(table, FMLA_LABEL)
    assert_table_columns_sane(
        table,
        case_id="D01-default",
        scroll="fit",
        max_share={0: (0.60, 16)},
        stretch_columns=(0, 1, 2),
    )


def test_d01_save_day_preview_compact_width_keeps_section_minima(qtbot):
    _application()
    dialog = _shown(qtbot, _d01_dialog(), width=520, height=420)
    table = dialog.table
    qtbot.waitUntil(lambda: table.viewport().width() > 0 and table.columnWidth(0) > 0)
    assert_table_columns_sane(
        table, case_id="D01-compact", scroll="allow", max_share={0: (0.60, 16)}, stretch_columns=(0, 1, 2)
    )


def test_d01_negative_control_narrow_column_names_header_and_exemplar(qtbot):
    _application()
    dialog = _shown(qtbot, _d01_dialog())
    table = dialog.table
    qtbot.waitUntil(lambda: table.columnWidth(0) > 0)
    needs = column_needs(table, 0)
    table.setColumnWidth(0, max(1, needs.body // 2))
    with pytest.raises(AssertionError) as excinfo:
        assert_table_columns_sane(table, case_id="D01-negative", scroll="allow")
    message = str(excinfo.value)
    assert "D01-negative" in message
    assert "Leave Category" in message
    assert FMLA_LABEL in message
    assert "section too narrow" in message
    dialog._apply_column_widths()  # restore real geometry before teardown


# ---------------------------------------------------------------- D02


def test_d02_abbreviations_columns_fit_with_code_share_cap(qtbot):
    _application()
    dialog = _shown(qtbot, AbbreviationsDialog())
    table = dialog.table
    qtbot.waitUntil(lambda: table.viewport().width() > 0 and table.columnWidth(0) > 0)
    assert_table_requires_long_probe(table, FMLA_LABEL)
    assert_table_columns_sane(
        table,
        case_id="D02",
        scroll="allow",
        max_share={0: (0.35, 16)},
        stretch_columns=(1,),
    )


# ---------------------------------------------------------------- D03


def _expiration_payload():
    return {
        "as_of": "2026-07-08",
        "earliest_expiration_date": "2026-08-01",
        "warnings": [],
        "parental": {},
        "expired_or_forfeited_this_leave_year": 0.0,
        "lots": [
            {
                "category": "fmla",
                "earned_date": "2025-11-01",
                "earned_hours": 480.0,
                "remaining_hours": 210.0,
                "expiration_date": "2026-10-31",
                "pay_periods_remaining": 8,
                "hours_per_pay_period_to_use": 26.25,
            },
            {
                "category": "annual",
                "earned_date": "2026-01-10",
                "earned_hours": 104.0,
                "remaining_hours": 41.5,
                "expiration_date": "2027-01-09",
                "pay_periods_remaining": 26,
                "hours_per_pay_period_to_use": 1.6,
            },
        ],
    }


def test_d03_expiration_status_columns_fit(qtbot):
    _application()
    dialog = _shown(qtbot, ExpirationStatusDialog(_expiration_payload(), [1, 13]))
    table = dialog.table
    qtbot.waitUntil(lambda: table.viewport().width() > 0 and table.columnWidth(0) > 0)
    assert_table_requires_long_probe(table, FMLA_LABEL)
    assert_table_columns_sane(table, case_id="D03", scroll="allow", stretch_columns=(7,))


# ---------------------------------------------------------------- D04


def _transactions():
    return [
        {
            "date": "2026-02-03",
            "category": "fmla",
            "direction": "used",
            "hours": 4.5,
            "status": "approved",
            "source": "manual",
            "description": "Medical appointment for a family member",
        },
        {
            "date": "2026-05-12",
            "category": "restored_annual",
            "direction": "used",
            "hours": 8.0,
            "status": "planned",
            "source": "import",
            "description": "Day reserved for the end-of-year appointment",
        },
    ]


def test_d04_leave_transactions_columns_fit_with_sorting(qtbot):
    _application()
    dialog = _shown(qtbot, LeaveTransactionsDialog(date(2026, 1, 1), date(2026, 12, 31), _transactions()))
    table = dialog.table
    qtbot.waitUntil(lambda: table.viewport().width() > 0 and table.columnWidth(0) > 0)
    assert_table_requires_long_probe(table, FMLA_LABEL)
    table.sortItems(6, Qt.DescendingOrder)
    qtbot.wait(10)
    assert_table_columns_sane(
        table,
        case_id="D04",
        scroll="allow",
        multiline_columns=(6,),
        stretch_columns=(6,),
    )


# ---------------------------------------------------------------- D05 / D06


def _calendar_window(qtbot):
    _application()
    window = MainWindow()
    qtbot.addWidget(window)
    return window


def _balances_window(qtbot):
    window = _calendar_window(qtbot)
    window.balance_snapshot = {
        "balances": {"annual": 12.5, "fmla": 4.0},
        "balance_year_forecast": {"use_or_lose": {"use_or_lose": 100.25}},
        "warnings": [],
    }
    window.month_json = {"pay_periods": [], "projected_balance": {"use_or_lose": {"use_or_lose": 8.0}}}
    window._render_balances()
    return window


@pytest.mark.parametrize("width", [1320, 1024])
def test_d05_calendar_balances_columns_fit(qtbot, monkeypatch, width):
    monkeypatch.setattr(MainWindow, "refresh", lambda self: None)
    window = _balances_window(qtbot)
    window.resize(width, 860)
    window.show()
    table = window.balance_table
    qtbot.waitUntil(lambda: table.viewport().width() > 0)
    assert_table_requires_long_probe(table, FMLA_LABEL)
    assert_table_columns_sane(table, case_id=f"D05-{width}", scroll="fit", stretch_columns=(0, 1, 2))


def _periods_window(qtbot):
    window = _calendar_window(qtbot)
    first = _period(14)
    first["totals"]["fmla"] = {"earned": 0.0, "used": 4.0, "worked": 0.0, "net": -4.0}
    first["ending_balances"]["restored_annual"] = 1234.567
    second = _period(15)
    window.month_json = {"pay_periods": [first, second]}
    window._render_pay_periods()
    return window


@pytest.mark.parametrize("width", [1320, 1024])
def test_d06_pay_period_sidebar_columns_fit_and_scroll_reaches_last(qtbot, monkeypatch, width):
    monkeypatch.setattr(MainWindow, "refresh", lambda self: None)
    window = _periods_window(qtbot)
    window.resize(width, 860)
    window.show()
    qtbot.waitUntil(lambda: all(table.viewport().width() > 0 for table in window.pay_period_tables))
    for index, table in enumerate(window.pay_period_tables, 1):
        if index == 1:
            assert_table_requires_long_probe(table, FMLA_LABEL)
        sections_total = sum(table.columnWidth(c) for c in range(table.columnCount()))
        viewport = table.viewport().width()
        assert_table_columns_sane(table, case_id=f"D06-{width}-table{index}", scroll="allow", stretch_columns=(0,))
        if sections_total > viewport:
            # A visible horizontal scrollbar must not cover the last row.
            content_height = table.horizontalHeader().height() + sum(
                table.rowHeight(row) for row in range(table.rowCount())
            )
            assert table.height() >= content_height + table.horizontalScrollBar().sizeHint().height() - 1
            # The last column must be reachable: scrolling to the last section
            # exposes exactly the overflow. (Offscreen Qt never finalizes the
            # scrollbar range, so set the header offset directly and restore.)
            header = table.horizontalHeader()
            previous = header.offset()
            header.setOffset(sections_total - viewport)
            assert header.offset() >= sections_total - viewport - 1
            header.setOffset(previous)


# ---------------------------------------------------------------- larger application font profile


def test_d01_save_day_preview_larger_application_font_still_fits(qtbot):
    _application()
    dialog = _shown(qtbot, _d01_dialog())
    table = dialog.table
    qtbot.waitUntil(lambda: table.viewport().width() > 0 and table.columnWidth(0) > 0)
    font = table.font()
    font.setPointSizeF(font.pointSizeF() + 2.0)
    # The header font first: the table's own font change (applied last)
    # triggers the production refit, which must then measure both fonts.
    table.horizontalHeader().setFont(font)
    table.setFont(font)
    qtbot.waitUntil(lambda: table.columnWidth(0) > 0)
    assert_table_columns_sane(
        table, case_id="D01-font+2", scroll="allow", max_share={0: (0.60, 16)}, stretch_columns=(0, 1, 2)
    )


def test_d06_pay_period_sidebar_larger_application_font_still_fits(qtbot, monkeypatch):
    monkeypatch.setattr(MainWindow, "refresh", lambda self: None)
    window = _periods_window(qtbot)
    window.resize(1320, 860)
    window.show()
    qtbot.waitUntil(lambda: all(table.viewport().width() > 0 for table in window.pay_period_tables))
    for table in window.pay_period_tables:
        font = table.font()
        font.setPointSizeF(font.pointSizeF() + 2.0)
        table.horizontalHeader().setFont(font)
        table.setFont(font)
        qtbot.waitUntil(lambda table=table: table.columnWidth(0) > 0)
        assert_table_columns_sane(table, case_id="D06-font+2", scroll="allow", stretch_columns=(0,))


# ---------------------------------------------------------------- negative control: overwide content-sized column


def test_negative_control_overwide_content_sized_column_fails():
    _application()
    table = table_widget(
        [{"month": "Jan 2026", "earned": 2.0}],
        [("month", "Month"), ("earned", "Earned")],
    )
    table.setColumnWidth(0, 900)
    with pytest.raises(AssertionError) as excinfo:
        assert_table_columns_sane(table, case_id="D-overwide", scroll="allow")
    message = str(excinfo.value)
    assert "D-overwide" in message
    assert "exceeds content-sized cap" in message
    table.resizeColumnsToContents()  # restore real geometry before teardown


# ---------------------------------------------------------------- inventory tripwire


_SRC = Path(__file__).resolve().parents[1] / "src"

_EXPECTED_QTABLE_SITES = {
    ("useorlose_gui/main_window.py", "SaveDayPreviewDialog.__init__"): "D01",
    ("useorlose_gui/main_window.py", "AbbreviationsDialog.__init__"): "D02",
    ("useorlose_gui/main_window.py", "ExpirationStatusDialog.__init__"): "D03",
    ("useorlose_gui/main_window.py", "LeaveTransactionsDialog.__init__"): "D04",
    ("useorlose_gui/main_window.py", "MainWindow._build_ui"): "D05",
    ("useorlose_gui/main_window.py", "MainWindow._render_pay_periods"): "D06",
    ("useorlose_analytics/planning_view.py", "PlannerWidget._build_ui"): "D15",
    ("useorlose_analytics/charts.py", "table_widget"): "shared sizing helper definition; covered via call sites",
}

_EXPECTED_TABLE_WIDGET_SITES = {
    ("useorlose_analytics/planning_view.py", "PlannerWidget._build_ui"): "D16",
    ("useorlose_analytics/planning_view.py", "PlannerWidget._render_result"): "D16,D17",
    ("useorlose_analytics/charts.py", "ChartPreviewWindow.__init__"): "D12,D13,D18",
    ("useorlose_analytics/app.py", "TransactionDialog.__init__"): "D11",
    ("useorlose_analytics/app.py", "AnalyticsWindow._build_summary_page"): "D07,D08",
    ("useorlose_analytics/app.py", "AnalyticsWindow._build_seasonality_page"): "D09",
    ("useorlose_analytics/app.py", "AnalyticsWindow._build_heatmap_page"): "D10",
    ("useorlose_analytics/app.py", "AnalyticsWindow._replace_table"): "D09",
    ("useorlose_analytics/app.py", "AnalyticsWindow._render_seasonality"): "D09",
    ("useorlose_analytics/app.py", "AnalyticsWindow._render_heatmap_result"): "D10",
}


def _call_sites(callee_name: str) -> set[tuple[str, str]]:
    sites: set[tuple[str, str]] = set()
    for path in sorted(_SRC.rglob("*.py")):
        relative = str(path.relative_to(_SRC)).replace(os.sep, "/")
        if not relative.startswith(("useorlose_gui/", "useorlose_analytics/")):
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"))

        def visit_block(block: list[ast.stmt], scope: str) -> None:
            for node in block:
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                    visit_block(node.body, f"{scope}.{node.name}" if scope else node.name)
                    continue
                for child in ast.walk(node):
                    if (
                        isinstance(child, ast.Call)
                        and isinstance(child.func, ast.Name)
                        and child.func.id == callee_name
                    ):
                        sites.add((relative, scope or "<module>"))

        visit_block(tree.body, "")
    return sites


def test_inventory_qtablewidget_constructor_sites_match_brief():
    discovered = (
        _call_sites("QTableWidget")
        | _call_sites("_PayPeriodTable")
        | _call_sites("_AnalyticsTable")
        | _call_sites("_BalanceTable")
    )
    expected = set(_EXPECTED_QTABLE_SITES)
    assert discovered == expected, (
        f"QTableWidget constructor sites drifted from the I136 inventory:\n"
        f"  discovered-only: {sorted(discovered - expected)}\n"
        f"  expected-missing: {sorted(expected - discovered)}"
    )


def test_inventory_table_widget_call_sites_match_brief():
    discovered = _call_sites("table_widget")
    expected = set(_EXPECTED_TABLE_WIDGET_SITES)
    assert discovered == expected, (
        f"table_widget call sites drifted from the I136 inventory:\n"
        f"  discovered-only: {sorted(discovered - expected)}\n"
        f"  expected-missing: {sorted(expected - discovered)}"
    )
