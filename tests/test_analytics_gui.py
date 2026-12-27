import os
import threading
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import Qt
from PySide6.QtGui import QFontMetrics
from PySide6.QtWidgets import QApplication, QFileDialog, QPushButton, QTableWidget

from qt_column_sanity import assert_table_columns_sane, assert_table_requires_long_probe
from test_analytics import seasonal_payload, seasonal_tx
from useorlose.report_data import heatmap_rows
from useorlose.report_format import format_hours_compact
from useorlose_analytics import app as analytics_app
from useorlose_analytics.analytics import analyze_leave_year, desktop_heatmap_compatibility
from useorlose_analytics.app import NET_COLUMNS, SEASONALITY_VIEWS, AnalyticsWindow, TransactionDialog
from useorlose_analytics.charts import (
    render_bar_chart,
    render_heatmap,
    render_horizontal_bar_chart,
    render_horizontal_bar_chart_bytes,
    render_monthly_heatmap,
    table_widget,
)


def _application() -> QApplication:
    return QApplication.instance() or QApplication([])


def _data():
    return analyze_leave_year(
        {
            "year": 2026,
            "leave_year_start": "2026-01-01",
            "leave_year_end": "2026-12-31",
            "starting_balances": {"annual": 100},
            "carryover_from_previous_year": {},
            "available_leave_years": [2025, 2026],
            "pay_periods": [{"pay_period_number": 1, "start_date": "2026-01-01", "end_date": "2026-01-14"}],
            "transactions": [
                {
                    "id": "1",
                    "date": "2026-02-03",
                    "category": "annual",
                    "direction": "used",
                    "hours": 8,
                    "status": "approved",
                    "description": "Leave",
                    "source": "manual",
                },
                {
                    "id": "2",
                    "date": "2026-10-03",
                    "category": "sick",
                    "direction": "used",
                    "hours": 4,
                    "status": "planned",
                    "description": "Appointment",
                    "source": "manual",
                },
            ],
        },
        date(2026, 6, 1),
    )


def test_main_window_has_required_pages_controls_without_backend_diagnostics():
    _application()
    window = AnalyticsWindow(
        Path("/opt/useorlose/useorlose"),
        "/data/useorlose",
        2026,
        auto_load=False,
    )
    window.set_data(_data())

    assert [window.pages.tabText(index) for index in range(window.pages.count())] == [
        "Summary",
        "Seasonality",
        "Calendar Heatmap",
        "Cumulative Usage",
    ]
    # CORE-001: the nine shared labeled rows replace the old combined
    # headline row (15 - 1 + 9), and every specific metric stays.
    assert window.summary_table.rowCount() == 23
    assert window.refresh_button.text() == "Refresh"
    assert window.open_chart_button.text() == "Open Chart"
    assert all("CSV" not in button.text() for button in window.findChildren(QPushButton))
    file_action = window.menuBar().actions()[0]
    file_menu = file_action.menu()
    assert [action.text() for action in file_menu.actions() if not action.isSeparator()] == [
        "Refresh",
        "Open Chart",
        "Help...",
        "Close",
    ]
    assert not hasattr(window, "source_label")
    assert "/data/useorlose" not in window.notice_label.text()
    assert "/opt/useorlose" not in window.notice_label.text()
    assert [window.year_combo.itemData(index) for index in range(window.year_combo.count())] == [2025, 2026]


def test_summary_headline_rows_use_the_shared_labels_and_d4_hours():
    _application()
    window = AnalyticsWindow(Path("use-or-lose"), "/data", 2026, auto_load=False)
    window.set_data(_data())

    table = window.summary_table
    assert table.item(0, 0).text() == "Leave taken through today"
    assert table.item(0, 1).text() == "8"
    assert table.item(0, 2).text() == "hours"
    assert table.item(0, 3).text() == "2026-01-01 to 2026-06-01"
    assert table.item(0, 4).text() == "Leave-year start through today, clipped at leave-year end"

    assert table.item(1, 0).text() == "Scheduled after today"
    assert table.item(1, 1).text() == "4"
    assert table.item(2, 0).text() == "Full leave year (includes scheduled leave)"
    assert table.item(2, 1).text() == "12"
    assert table.item(3, 0).text() == "Comp used"
    assert table.item(8, 0).text() == "Overtime worked"
    assert table.item(9, 0).text() == "Highest Leave-Use Month"
    assert table.item(10, 0).text() == "Highest Leave-Use Pay Period"


def _year_data(year: int, taken_hours: float, available: list[int] | None = None) -> dict:
    """A year-distinct analytics payload with one past approved use row."""
    return analyze_leave_year(
        {
            "year": year,
            "leave_year_start": f"{year}-01-01",
            "leave_year_end": f"{year}-12-31",
            "starting_balances": {"annual": 100},
            "carryover_from_previous_year": {},
            "available_leave_years": available if available is not None else [year],
            "pay_periods": [{"pay_period_number": 1, "start_date": f"{year}-01-01", "end_date": f"{year}-01-14"}],
            "transactions": [
                {
                    "id": "1",
                    "date": f"{year}-02-03",
                    "category": "annual",
                    "direction": "used",
                    "hours": taken_hours,
                    "status": "approved",
                    "description": "Leave",
                    "source": "manual",
                }
            ],
        },
        date(year, 6, 1),
    )


class ControlledLoader(analytics_app.AnalyticsLoader):
    """A loader whose worker waits on a gate before emitting its payload.

    The window launches one loader per load request; the class-level lists
    feed them in launch order and record the requested year, so tests can
    hold responses pending and release them in a chosen order.
    """

    gates: list[threading.Event] = []
    payloads: list[dict] = []
    launched_years: list[int] = []

    def run(self) -> None:
        self.__class__.launched_years.append(self.year)
        gate = self.__class__.gates.pop(0)
        payload = self.__class__.payloads.pop(0)
        gate.wait(timeout=30)
        self.finished.emit(payload)


def _controlled_window(qtbot, monkeypatch, year: int = 2026) -> AnalyticsWindow:
    monkeypatch.setattr(analytics_app, "AnalyticsLoader", ControlledLoader)
    ControlledLoader.gates.clear()
    ControlledLoader.payloads.clear()
    ControlledLoader.launched_years.clear()
    window = AnalyticsWindow(Path("use-or-lose"), "/data", year, auto_load=False)
    qtbot.addWidget(window)
    return window


def test_year_change_clears_the_headline_and_loads_the_new_year(qtbot, monkeypatch):
    _application()
    window = _controlled_window(qtbot, monkeypatch)
    window.set_data(_data())
    assert window.summary_table.rowCount() == 23
    assert window.summary_table.item(0, 1).text() == "8"

    gate = threading.Event()
    ControlledLoader.gates.append(gate)
    ControlledLoader.payloads.append(_year_data(2025, 30, available=[2025, 2026]))

    window.year_combo.setCurrentIndex(window.year_combo.findData(2025))

    # The prior headline is cleared the moment the selection changes, while
    # the 2025 result is still pending on the gate.
    assert window.summary_table.rowCount() == 0
    assert window.notice_label.text() == "Loading normalized leave-year data from useorlose…"
    qtbot.waitUntil(lambda: ControlledLoader.launched_years == [2025])

    gate.set()
    qtbot.waitUntil(lambda: window.summary_table.rowCount() == 23)
    assert window.summary_table.item(0, 1).text() == "30"
    assert window.year_combo.currentData() == 2025


def test_late_response_for_a_superseded_year_never_repopulates_the_headline(qtbot, monkeypatch):
    _application()
    window = _controlled_window(qtbot, monkeypatch)
    window.set_data(_data())
    assert window.summary_table.item(0, 1).text() == "8"

    first_gate = threading.Event()
    second_gate = threading.Event()
    ControlledLoader.gates.extend([first_gate, second_gate])
    ControlledLoader.payloads.extend(
        [_year_data(2025, 30, available=[2025, 2026]), _year_data(2026, 12, available=[2025, 2026])]
    )

    # Select 2025: its load starts and stays pending on the first gate.
    window.year_combo.setCurrentIndex(window.year_combo.findData(2025))
    qtbot.waitUntil(lambda: ControlledLoader.launched_years == [2025])
    assert window.summary_table.rowCount() == 0

    # Supersede with 2026 while the 2025 load is still in flight.
    window.year_combo.setCurrentIndex(window.year_combo.findData(2026))
    assert window.summary_table.rowCount() == 0

    # The late 2025 response arrives: it must never repopulate, and the
    # latest selection (2026) loads right after it is dropped.
    first_gate.set()
    qtbot.waitUntil(lambda: ControlledLoader.launched_years == [2025, 2026])
    assert window.summary_table.rowCount() == 0

    second_gate.set()
    qtbot.waitUntil(lambda: window.summary_table.rowCount() == 23)
    assert window.summary_table.item(0, 1).text() == "12"
    assert window.year_combo.currentData() == 2026


def test_comparer_year_change_reloads_the_comparer_and_loads_the_summary_on_return(qtbot, monkeypatch):
    _application()
    calls: list[str] = []
    monkeypatch.setattr(analytics_app.ComparisonWidget, "activate", lambda self: calls.append("activate"))
    monkeypatch.setattr(analytics_app.ComparisonWidget, "load_source", lambda self: calls.append("load_source"))
    monkeypatch.setattr(analytics_app, "AnalyticsLoader", ControlledLoader)
    ControlledLoader.gates.clear()
    ControlledLoader.payloads.clear()
    ControlledLoader.launched_years.clear()

    window = AnalyticsWindow(Path("use-or-lose"), "/data", 2026, auto_load=False, initial_view="comparison")
    qtbot.addWidget(window)
    calls.clear()  # the construction-time comparer activation is not ours

    gate = threading.Event()
    ControlledLoader.gates.append(gate)
    ControlledLoader.payloads.append(_year_data(2025, 30, available=[2025, 2026]))

    # Changing the year on the Cumulative Usage page reloads the comparer
    # (its pre-existing behavior) and runs no analytics load yet.
    window.year_combo.addItem("2025", 2025)
    window.year_combo.setCurrentIndex(window.year_combo.findData(2025))
    assert calls == ["load_source"]
    assert ControlledLoader.launched_years == []
    assert window.summary_table.rowCount() == 0

    # Returning to the Summary page starts the deferred analytics read for
    # the newly selected year instead of leaving the Summary blank.
    window.pages.setCurrentIndex(0)
    qtbot.waitUntil(lambda: ControlledLoader.launched_years == [2025])

    gate.set()
    qtbot.waitUntil(lambda: window.summary_table.rowCount() == 23)
    assert window.summary_table.item(0, 1).text() == "30"
    assert window.year_combo.currentData() == 2025


def test_duplicate_refresh_keeps_the_inflight_result_valid(qtbot, monkeypatch):
    _application()
    window = _controlled_window(qtbot, monkeypatch)
    window.set_data(_data())
    assert window.summary_table.item(0, 1).text() == "8"

    gate = threading.Event()
    ControlledLoader.gates.append(gate)
    ControlledLoader.payloads.append(_year_data(2026, 99, available=[2025, 2026]))

    window.refresh_data()
    qtbot.waitUntil(lambda: ControlledLoader.launched_years == [2026])

    # A second Refresh for the same in-flight selection is a true no-op: it
    # must keep the in-flight request valid instead of discarding it.
    window.refresh_data()

    gate.set()
    # The current result stays (23 rows) until the fresh result replaces
    # it, so wait for the value itself to change.
    qtbot.waitUntil(lambda: window.summary_table.item(0, 1).text() == "99")
    assert window.summary_table.item(0, 1).text() == "99"
    assert ControlledLoader.launched_years == [2026]


def test_close_with_a_pending_selection_never_starts_a_new_worker(qtbot, monkeypatch):
    _application()
    window = _controlled_window(qtbot, monkeypatch)
    window.set_data(_data())
    assert window.summary_table.item(0, 1).text() == "8"

    gate = threading.Event()
    ControlledLoader.gates.append(gate)
    ControlledLoader.payloads.append(_year_data(2026, 99, available=[2025, 2026]))

    window.refresh_data()
    qtbot.waitUntil(lambda: ControlledLoader.launched_years == [2026])

    # A new selection arrives while the 2026 load is held: it becomes the
    # pending replacement.
    window.year_combo.setCurrentIndex(window.year_combo.findData(2025))
    assert ControlledLoader.launched_years == [2026]

    # Closing invalidates the pending request: releasing the old worker
    # must never start a load for 2025 after the close.
    window.close()
    gate.set()
    qtbot.waitUntil(lambda: window._load_thread is None)
    qtbot.wait(200)
    assert ControlledLoader.launched_years == [2026]
    assert window.summary_table.rowCount() == 0


def test_seasonality_views_are_explained_and_populated():
    _application()
    window = AnalyticsWindow(Path("use-or-lose"), "/data", 2026, auto_load=False)
    window.set_data(_data())
    window.pages.setCurrentIndex(1)

    assert window.seasonality_table.rowCount() == 12
    assert "absence grouped by calendar month" in window.seasonality_description.text()
    assert window.seasonality_table.columnWidth(0) >= 180
    assert window.seasonality_table.columnWidth(1) >= 180
    assert window.seasonality_table.columnWidth(2) >= 180
    assert not window.seasonality_chart_image.pixmap().isNull()
    window.seasonality_selector.setCurrentText("Leave Used by Day of Week")
    assert window.seasonality_table.rowCount() == 7
    assert not window.seasonality_chart_image.source_pixmap().isNull()
    assert window.open_chart_button.isEnabled()
    assert "Final-Quarter Leave Concentration" not in [
        window.seasonality_selector.itemText(index) for index in range(window.seasonality_selector.count())
    ]


def test_chart_renderers_create_full_size_graphics():
    _application()
    data = _data()
    bars = render_bar_chart(
        "Leave Used by Month",
        data["months"],
        "month",
        [("through_today", "Through Today"), ("future_scheduled", "Future Scheduled")],
    )
    heat_rows, _maximum = heatmap_rows(
        data["seasonality_context"]["snapshot"],
        date.fromisoformat(data["seasonality_context"]["cutoff"]),
        "all-used",
        compat=desktop_heatmap_compatibility(),
    )
    heatmap = render_heatmap("Calendar Heatmap", heat_rows)
    monthly = render_monthly_heatmap("Calendar Heatmap", heat_rows)
    horizontal = render_horizontal_bar_chart(
        "Net Leave by Month",
        [{"month": "Jan 2026", "net": -4}, {"month": "Feb 2026", "net": 8}],
        "month",
        [("net", "Net")],
    )

    assert bars.width() == 1610
    assert bars.height() == 1000
    assert heatmap.width() == 1610
    assert heatmap.height() < 450
    assert monthly.width() == 1610
    assert monthly.height() > heatmap.height()
    assert not monthly.isNull()
    assert horizontal.width() == 1610
    assert horizontal.height() == 700


def test_monthly_heatmap_handles_partial_leave_year_and_empty_data():
    _application()
    start, end = date(2026, 1, 15), date(2026, 3, 10)
    rows = [
        {
            "date": (start + timedelta(days=index)).isoformat(),
            "full_day_total": float(index % 5),
            "future_scheduled": 0.0,
        }
        for index in range((end - start).days + 1)
    ]
    partial = render_monthly_heatmap("Partial Leave Year", rows)
    empty = render_monthly_heatmap("Empty", [])

    assert partial.width() == 1610
    assert not partial.isNull()
    assert partial.height() < 1300
    assert empty.width() == 1610
    assert not empty.isNull()


def test_table_headers_match_data_alignment_and_have_role_based_widths():
    _application()
    table = table_widget(
        [{"month": "Jan 2026", "earned": 2.0, "used": 1.0, "description": "Entry"}],
        [("month", "Month"), ("earned", "Earned"), ("used", "Used"), ("description", "Description")],
    )

    assert table.horizontalHeaderItem(0).textAlignment() & Qt.AlignLeft
    assert table.item(0, 0).textAlignment() & Qt.AlignLeft
    for column in (1, 2):
        assert table.horizontalHeaderItem(column).textAlignment() & Qt.AlignRight
        assert table.item(0, column).textAlignment() & Qt.AlignRight
    assert table.columnWidth(0) >= 180
    assert table.columnWidth(1) >= 180
    assert table.columnWidth(2) >= 180

    long_headers = table_widget(
        [{"month": "Jan 2026", "credit_earned": 2, "combined_additional_work": 3}],
        [
            ("month", "Month"),
            ("credit_earned", "Credit Earned or Worked"),
            ("combined_additional_work", "Combined Additional Work"),
        ],
    )
    metrics = QFontMetrics(long_headers.horizontalHeader().font())
    for column in (1, 2):
        label = long_headers.horizontalHeaderItem(column).text()
        assert long_headers.columnWidth(column) >= metrics.horizontalAdvance(label) + 64


def test_net_view_other_column_appears_only_when_a_loss_is_displayed(qtbot):
    """I214: the Analytics net view replaces the three loss columns with one
    signed Other column (-expired - forfeited - paid_out). The column, the
    chart series and the Open Chart table share one visibility decision:
    present while any displayed Other cell is nonzero, gone once every cell
    rounds to zero. Net Change is never recomputed."""
    window = AnalyticsWindow(Path("use-or-lose"), "/data", 2026, auto_load=False)
    qtbot.addWidget(window)
    data = _data()
    data["net_accumulation"] = [
        {
            "month": "Jan 2026",
            "month_key": "2026-01",
            "earned_or_added": 6.0,
            "used": 2.0,
            "paid_out": 0.0,
            "forfeited": 0.0,
            "expired": 8.0,
            "net_change": -4.0,
        },
        {
            "month": "Feb 2026",
            "month_key": "2026-02",
            "earned_or_added": 6.0,
            "used": 0.0,
            "paid_out": 0.0,
            "forfeited": 0.0,
            "expired": 0.0,
            "net_change": 6.0,
        },
    ]
    window.set_data(data)
    window.pages.setCurrentIndex(1)
    window.seasonality_selector.setCurrentText("Net Leave Accumulation by Month")

    headers = [
        window.seasonality_table.horizontalHeaderItem(c).text() for c in range(window.seasonality_table.columnCount())
    ]
    assert headers == ["Month", "Earned or Added", "Used", "Other", "Net Change"]
    assert "Other covers the expired" in window.seasonality_description.text()
    # The Other cell is the signed loss; Net Change is untouched.
    jan_row = next(row for row in window._seasonality_rows if row["month_key"] == "2026-01")
    assert jan_row["other"] == Decimal("-8")
    assert jan_row["net_change"] == -4.0
    # The embedded chart renders the projected rows with the Other series.
    from useorlose_analytics.charts import render_horizontal_bar_chart_bytes

    projected, columns, series = analytics_app._net_view_projection(
        list(data["net_accumulation"]), NET_COLUMNS, SEASONALITY_VIEWS["Net Leave Accumulation by Month"][3]
    )
    expected_chart = render_horizontal_bar_chart_bytes(
        f"Net Leave Accumulation by Month — {window.data['year']}", projected, "month", series
    )
    assert window._seasonality_png_bytes == expected_chart
    assert [key for key, _label in series] == ["earned_or_added", "used", "other", "net_change"]
    # Open Chart shows the same columns and rows.
    window.open_chart()
    chart = window._chart_windows[-1]
    chart_table = chart.centralWidget().widget(1)
    chart_headers = [chart_table.horizontalHeaderItem(c).text() for c in range(chart_table.columnCount())]
    assert chart_headers == headers
    assert chart_table.rowCount() == len(window._seasonality_rows)

    # Reload with only the zero-loss month: Other leaves the table and the
    # chart together (the column, not just the label).
    data["net_accumulation"] = [data["net_accumulation"][1]]
    window.set_data(data)
    window.pages.setCurrentIndex(1)
    window.seasonality_selector.setCurrentText("Net Leave Accumulation by Month")
    headers = [
        window.seasonality_table.horizontalHeaderItem(c).text() for c in range(window.seasonality_table.columnCount())
    ]
    assert headers == ["Month", "Earned or Added", "Used", "Net Change"]
    assert all(row["other"] == 0.0 for row in window._seasonality_rows)
    expected_chart = render_horizontal_bar_chart_bytes(
        f"Net Leave Accumulation by Month — {window.data['year']}",
        window._seasonality_rows,
        "month",
        [("earned_or_added", "Earned or Added"), ("used", "Used"), ("net_change", "Net Change")],
    )
    assert window._seasonality_png_bytes == expected_chart
    window.open_chart()
    chart = window._chart_windows[-1]
    chart_table = chart.centralWidget().widget(1)
    chart_headers = [chart_table.horizontalHeaderItem(c).text() for c in range(chart_table.columnCount())]
    assert chart_headers == headers


def test_net_view_other_cells_display_the_exact_d4_result(qtbot):
    """I214-IR-01 round 3: the Qt table's displayed text must come from the
    exact Decimal D4 result, never from a float round-trip, while the sort
    role and chart geometry keep the float.

    - Jan: 0.003 + 0.022 is the exact tie 0.025 -> displays -0.03.
    - Feb: 0.024 + 0.0009999999999999998 is just below the tie -> -0.02.
    - Mar: 0.004 + 0.0009999999999999998 rounds to zero -> displays 0 (not
      -0.01) while Jan/Feb keep the column visible.
    """
    window = AnalyticsWindow(Path("use-or-lose"), "/data", 2026, auto_load=False)
    qtbot.addWidget(window)
    data = _data()
    payout = Decimal("0.0009999999999999998")
    data["net_accumulation"] = [
        {
            "month": "Jan 2026",
            "month_key": "2026-01",
            "earned_or_added": 6.0,
            "used": 0.0,
            "paid_out": 0.022,
            "forfeited": 0.0,
            "expired": 0.003,
            "net_change": 5.975,
        },
        {
            "month": "Feb 2026",
            "month_key": "2026-02",
            "earned_or_added": 6.0,
            "used": 0.0,
            "paid_out": payout,
            "forfeited": 0.0,
            "expired": 0.024,
            "net_change": 5.975,
        },
        {
            "month": "Mar 2026",
            "month_key": "2026-03",
            "earned_or_added": 6.0,
            "used": 0.0,
            "paid_out": payout,
            "forfeited": 0.0,
            "expired": 0.004,
            "net_change": 5.995,
        },
    ]
    window.set_data(data)
    window.pages.setCurrentIndex(1)
    window.seasonality_selector.setCurrentText("Net Leave Accumulation by Month")

    other_column = next(
        c
        for c in range(window.seasonality_table.columnCount())
        if window.seasonality_table.horizontalHeaderItem(c).text() == "Other"
    )

    def cell_texts(table):
        return {
            table.item(row, 0).text(): table.item(row, other_column).text()
            for row in range(table.rowCount())
            if table.item(row, 0) is not None
        }

    texts = cell_texts(window.seasonality_table)
    assert texts == {"Jan 2026": "-0.03", "Feb 2026": "-0.02", "Mar 2026": "0"}
    # The exact projected values stay Decimal; the sort role stays float.
    by_key = {row["month_key"]: row["other"] for row in window._seasonality_rows}
    assert by_key["2026-01"] == Decimal("-0.025")
    assert by_key["2026-02"] == Decimal("-0.0249999999999999998")
    assert by_key["2026-03"] == Decimal("-0.0049999999999999998")
    for row in range(window.seasonality_table.rowCount()):
        item = window.seasonality_table.item(row, other_column)
        assert isinstance(item.data(Qt.UserRole), float)  # numeric sort role
        assert item.text() == format_hours_compact(by_key[window._seasonality_rows[row]["month_key"]])
    # The chart bytes come from the same exact rows (labels included).
    projected, columns, series = analytics_app._net_view_projection(
        list(data["net_accumulation"]), NET_COLUMNS, SEASONALITY_VIEWS["Net Leave Accumulation by Month"][3]
    )
    assert window._seasonality_png_bytes == render_horizontal_bar_chart_bytes(
        f"Net Leave Accumulation by Month — {window.data['year']}", projected, "month", series
    )
    # Open Chart shares the same table path and shows the same texts.
    window.open_chart()
    chart = window._chart_windows[-1]
    chart_table = chart.centralWidget().widget(1)
    assert cell_texts(chart_table) == texts


def test_net_view_sub_cent_other_alone_hides_the_column(qtbot):
    """A sub-cent-only Other (exact -0.0049999999999999998) rounds to zero
    everywhere, so the column and its chart series leave together - no cell
    can display -0.01."""
    window = AnalyticsWindow(Path("use-or-lose"), "/data", 2026, auto_load=False)
    qtbot.addWidget(window)
    data = _data()
    data["net_accumulation"] = [
        {
            "month": "Mar 2026",
            "month_key": "2026-03",
            "earned_or_added": 6.0,
            "used": 0.0,
            "paid_out": Decimal("0.0009999999999999998"),
            "forfeited": 0.0,
            "expired": 0.004,
            "net_change": 5.995,
        }
    ]
    window.set_data(data)
    window.pages.setCurrentIndex(1)
    window.seasonality_selector.setCurrentText("Net Leave Accumulation by Month")
    headers = [
        window.seasonality_table.horizontalHeaderItem(c).text() for c in range(window.seasonality_table.columnCount())
    ]
    assert headers == ["Month", "Earned or Added", "Used", "Net Change"]


def test_dynamic_heatmaps_are_populated():
    _application()
    window = AnalyticsWindow(Path("use-or-lose"), "/data", 2026, auto_load=False)
    window.set_data(_data())

    assert [window.heatmap_selector.itemText(index) for index in range(window.heatmap_selector.count())] == [
        "All Leave Used",
        "Annual — Used",
        "Sick — Used",
    ]
    assert [window.heatmap_view_selector.itemData(index) for index in range(window.heatmap_view_selector.count())] == [
        "year",
        "month",
    ]
    assert window.heatmap_view_selector.currentData() == "year"
    year_height = window.heatmap_image.source_pixmap().height()
    window.heatmap_view_selector.setCurrentIndex(window.heatmap_view_selector.findData("month"))
    assert window.heatmap_view_selector.currentData() == "month"
    assert window.heatmap_selector.currentData() == "all-used"
    assert not window.heatmap_image.source_pixmap().isNull()
    assert window.heatmap_image.source_pixmap().height() > year_height
    assert "monthly calendars" in window.heatmap_description.text().lower()
    window.heatmap_view_selector.setCurrentIndex(window.heatmap_view_selector.findData("year"))
    assert window.heatmap_image.source_pixmap().height() == year_height
    window.pages.setCurrentIndex(2)
    assert window.heatmap_table.rowCount() == 2
    assert "future scheduled" not in window.heatmap_description.text().lower()


def test_heatmap_one_shared_result_at_a_time(qtbot, monkeypatch):
    """I217 call counts: no full grids while preparing options, one for the
    selected result, and none on view switches, Open Chart or a table
    double-click - the one retained result is reused for all of them."""
    import useorlose_analytics.app as module

    calls: list[str] = []
    real = module.heatmap_rows

    def counting(snapshot, cutoff, key, *, compat=None):
        calls.append(key)
        return real(snapshot, cutoff, key, compat=compat)

    captured = []

    class Capture:
        def __init__(self, rows, parent):
            captured[:] = rows

        def exec(self):
            pass

    monkeypatch.setattr(module, "heatmap_rows", counting)
    monkeypatch.setattr(module, "TransactionDialog", Capture)
    window = _seasonality_window(qtbot)
    # set_data prepared the options and computed exactly the selected
    # result (all-used): one shared-engine call.
    assert calls == ["all-used"]
    window.pages.setCurrentIndex(2)
    # View switches reuse the cached grid.
    window.heatmap_view_selector.setCurrentIndex(window.heatmap_view_selector.findData("month"))
    window.heatmap_view_selector.setCurrentIndex(window.heatmap_view_selector.findData("year"))
    assert calls == ["all-used"]
    # One call for the new selection.
    window.heatmap_selector.setCurrentIndex(window.heatmap_selector.findData("comp:used"))
    assert calls == ["all-used", "comp:used"]
    # Open Chart and the table double-click add no grid calls.
    window.open_chart()
    assert calls == ["all-used", "comp:used"]
    window._heatmap_drilldown(0, 0)
    assert calls == ["all-used", "comp:used"]
    assert captured  # the drilldown dialog still opened with detail rows


def test_heatmap_drilldown_dialogs_keep_original_ids(qtbot, monkeypatch):
    """I217 literal case through the window: PPL 8, comp-used 2, explicit
    FMLA used 1 and denied annual 9 on 2026-01-13. The all-used chart
    totals 10, comp-used 2, FMLA tracking 9 (1 explicit + 8 derived); the
    denied row is excluded everywhere. The all-used dialog keeps the
    explicit FMLA detail id although the chart excludes its hour, and the
    FMLA dialog shows only the one explicit row - the derived tracking
    hours never get new ids."""
    import useorlose_analytics.app as module

    payload = {
        "year": 2026,
        "leave_year_start": "2026-01-01",
        "leave_year_end": "2026-12-31",
        "starting_balances": {},
        "carryover_from_previous_year": {},
        "pay_periods": [{"pay_period_number": 1, "start_date": "2026-01-01", "end_date": "2026-01-14"}],
        "transactions": [
            {
                "id": "ppl-8",
                "date": "2026-01-13",
                "category": "ppl",
                "direction": "used",
                "hours": 8,
                "status": "approved",
                "source": "manual",
            },
            {
                "id": "comp-2",
                "date": "2026-01-13",
                "category": "comp",
                "direction": "used",
                "hours": 2,
                "status": "approved",
                "source": "manual",
            },
            {
                "id": "fmla-1",
                "date": "2026-01-13",
                "category": "fmla",
                "direction": "used",
                "hours": 1,
                "status": "approved",
                "source": "manual",
            },
            {
                "id": "denied-9",
                "date": "2026-01-13",
                "category": "annual",
                "direction": "used",
                "hours": 9,
                "status": "denied",
                "source": "manual",
            },
        ],
    }
    data = analyze_leave_year(payload, date(2026, 1, 14))
    window = AnalyticsWindow(Path("use-or-lose"), "/data", 2026, auto_load=False)
    qtbot.addWidget(window)
    window.set_data(data)
    window.pages.setCurrentIndex(2)

    def day_total(key):
        rows = window._heatmap_rows_for(key)
        return next(row["full_day_total"] for row in rows if row["date"] == "2026-01-13")

    assert day_total("all-used") == 10
    assert day_total("comp:used") == 2
    assert day_total("fmla:used") == 9
    assert day_total("annual:used") == 0

    captured = []

    class Capture:
        def __init__(self, rows, parent):
            captured[:] = rows

        def exec(self):
            pass

    monkeypatch.setattr(module, "TransactionDialog", Capture)
    window.heatmap_selector.setCurrentIndex(window.heatmap_selector.findData("all-used"))
    window._heatmap_drilldown(0, 0)
    assert [row["transaction_id"] for row in captured] == ["ppl-8", "comp-2", "fmla-1"]
    window.heatmap_selector.setCurrentIndex(window.heatmap_selector.findData("fmla:used"))
    window._heatmap_drilldown(0, 0)
    assert [row["transaction_id"] for row in captured] == ["fmla-1"]


def test_heatmap_year_without_the_old_option_falls_back_to_all_used(qtbot):
    """I217: when the loaded year lacks the previously selected option the
    view falls back to all-used - the picker, the grid and the drilldown
    all agree, and no stale grid from the earlier year survives."""
    window = _seasonality_window(qtbot)
    window.heatmap_selector.setCurrentIndex(window.heatmap_selector.findData("comp:used"))
    assert window.heatmap_selector.currentData() == "comp:used"
    assert (
        next(row for row in window._heatmap_rows_for("comp:used") if row["date"] == "2026-06-01")["full_day_total"] == 4
    )

    annual_only = analyze_leave_year(
        {
            "year": 2025,
            "leave_year_start": "2025-01-01",
            "leave_year_end": "2025-12-31",
            "starting_balances": {},
            "carryover_from_previous_year": {},
            "available_leave_years": [2025],
            "pay_periods": [{"pay_period_number": 1, "start_date": "2025-01-01", "end_date": "2025-01-14"}],
            "transactions": [
                {
                    "id": "2025-annual",
                    "date": "2025-03-01",
                    "category": "annual",
                    "direction": "used",
                    "hours": 5,
                    "status": "approved",
                    "source": "manual",
                }
            ],
        },
        date(2025, 6, 1),
    )
    window.year = 2025
    window.set_data(annual_only)
    # The old comp:used option is gone: the picker and the retained grid
    # both read all-used for the new year.
    assert window.heatmap_selector.currentData() == "all-used"
    assert "comp:used" not in [window.heatmap_selector.itemData(i) for i in range(window.heatmap_selector.count())]
    rows = window._heatmap_rows_for("all-used")
    assert next(row for row in rows if row["date"] == "2025-03-01")["full_day_total"] == 5
    # No stale comp:used grid from the 2026 load remains in the cache.
    assert all(row["date"].startswith("2025") for row in window._heatmap_rows)


def test_heatmap_cache_is_invalidated_when_the_snapshot_is_replaced(qtbot, monkeypatch):
    """I217-IR-01 regression: the retained heatmap result must never
    survive a data clear or a new load. A year switch keeps the same
    cutoff string and a valid filter, and Python may even reuse the freed
    snapshot's address for the replacement, so the cache is invalidated on
    the clear/load path and the new year's numbers render (2025 -> 3,
    never the stale 2026 -> 8)."""
    window = _controlled_window(qtbot, monkeypatch)
    window.set_data(_data())  # 2026: annual 8 h used on 2026-02-03
    window.pages.setCurrentIndex(2)
    rows = window._heatmap_rows_for("all-used")
    assert next(row for row in rows if row["date"] == "2026-02-03")["full_day_total"] == 8
    assert window._heatmap_cache_key is not None

    # A real year switch: the clear drops the data and the retained result
    # together, then the new year's load publishes with the SAME cutoff
    # and filter (both payloads analyzed with today = 2026-06-01).
    gate = threading.Event()
    ControlledLoader.gates.append(gate)
    ControlledLoader.payloads.append(
        analyze_leave_year(
            {
                "year": 2025,
                "leave_year_start": "2025-01-01",
                "leave_year_end": "2025-12-31",
                "starting_balances": {"annual": 100},
                "carryover_from_previous_year": {},
                "available_leave_years": [2025, 2026],
                "pay_periods": [{"pay_period_number": 1, "start_date": "2025-01-01", "end_date": "2025-01-14"}],
                "transactions": [
                    {
                        "id": "2025-use",
                        "date": "2025-02-03",
                        "category": "annual",
                        "direction": "used",
                        "hours": 3,
                        "status": "approved",
                        "description": "Leave",
                        "source": "manual",
                    }
                ],
            },
            date(2026, 6, 1),
        )
    )
    window.year_combo.setCurrentIndex(window.year_combo.findData(2025))
    # The clear invalidated the retained grid before the load could
    # publish a replacement snapshot (possibly at the old address).
    assert window._heatmap_cache_key is None
    gate.set()
    qtbot.waitUntil(lambda: window.data is not None and window.data["year"] == 2025)

    rows = window._heatmap_rows_for("all-used")
    assert next(row for row in rows if row["date"] == "2025-02-03")["full_day_total"] == 3
    assert all(row["date"].startswith("2025") for row in rows)
    assert sum(row["full_day_total"] for row in rows) == 3  # never the stale 2026 8 h


def test_open_chart_creates_popup_with_graphic_and_data_table():
    _application()
    window = AnalyticsWindow(Path("use-or-lose"), "/data", 2026, auto_load=False)
    window.set_data(_data())
    window.pages.setCurrentIndex(1)

    window.open_chart()

    assert len(window._chart_windows) == 1
    chart = window._chart_windows[0]
    assert "Leave Used by Month" in chart.windowTitle()
    assert chart.centralWidget().count() == 2
    assert chart._pixmap.toImage() == window.seasonality_chart_image.source_pixmap().toImage()


def test_d07_d08_summary_and_warning_columns_fit(qtbot):
    _application()
    payload = {
        "year": 2026,
        "leave_year_start": "2026-01-01",
        "leave_year_end": "2026-12-31",
        "starting_balances": {"annual": 100},
        "carryover_from_previous_year": {},
        "available_leave_years": [2025, 2026],
        "pay_periods": [{"pay_period_number": 1, "start_date": "2026-01-01", "end_date": "2026-01-14"}],
        "transactions": [
            {
                "id": "comp-use",
                "date": "2026-02-03",
                "category": "comp",
                "direction": "used",
                "hours": 4,
                "status": "reconciled",
                "source": "manual",
                "earned_transaction_id": "missing-lot",
            }
        ],
    }
    window = AnalyticsWindow(Path("use-or-lose"), "/data", 2026, auto_load=False)
    qtbot.addWidget(window)
    window.set_data(analyze_leave_year(payload, date(2026, 6, 1)))
    window.show()
    qtbot.waitUntil(lambda: window.summary_table.viewport().width() > 0)
    assert window.summary_table.rowCount() > 0
    assert_table_columns_sane(window.summary_table, case_id="D07", scroll="allow")
    assert window.warning_table.rowCount() == 1
    assert_table_requires_long_probe(window.warning_table, "Referenced earned comp lot was not found.")
    assert_table_columns_sane(window.warning_table, case_id="D08", scroll="allow")


def test_d09_seasonality_columns_fit_all_five_schemas(qtbot):
    window = _seasonality_window(qtbot)
    window.show()
    for name in list(SEASONALITY_VIEWS):
        window.seasonality_selector.setCurrentText(name)
        table = window.seasonality_table
        qtbot.waitUntil(lambda: table.viewport().width() > 0 and table.rowCount() > 0)
        assert_table_columns_sane(table, case_id=f"D09-{name}", scroll="allow")


def test_d10_heatmap_columns_fit_both_views(qtbot):
    _application()
    window = AnalyticsWindow(Path("use-or-lose"), "/data", 2026, auto_load=False)
    qtbot.addWidget(window)
    window.set_data(_data())
    window.show()
    window.pages.setCurrentIndex(2)
    qtbot.waitUntil(lambda: window.heatmap_table.viewport().width() > 0 and window.heatmap_table.rowCount() > 0)
    assert_table_columns_sane(window.heatmap_table, case_id="D10-year", scroll="allow")
    window.heatmap_view_selector.setCurrentIndex(window.heatmap_view_selector.findData("month"))
    qtbot.waitUntil(lambda: window.heatmap_table.viewport().width() > 0 and window.heatmap_table.rowCount() > 0)
    assert_table_columns_sane(window.heatmap_table, case_id="D10-month", scroll="allow")


def test_d11_transaction_dialog_columns_fit(qtbot):
    _application()
    dialog = TransactionDialog(
        [
            {
                "date": "2026-02-03",
                "category": "comp",
                "direction": "used",
                "hours": 4.5,
                "status": "reconciled",
                "timing": "past",
                "description": "Medical appointment for a family member",
                "source": "manual",
                "transaction_id": "comp-use",
                "earned_transaction_id": "comp-earn-2025",
            }
        ]
    )
    qtbot.addWidget(dialog)
    dialog.show()
    table = dialog.findChild(QTableWidget)
    qtbot.waitUntil(lambda: table.viewport().width() > 0 and table.rowCount() == 1)
    assert_table_requires_long_probe(table, "Medical appointment for a family member")
    assert_table_columns_sane(table, case_id="D11", scroll="allow")


def test_d12_seasonality_pay_period_popup_data_table_columns_fit(qtbot):
    window = _seasonality_window(qtbot)
    window.show()
    window.seasonality_selector.setCurrentText("Leave Used by Pay Period")
    window.open_chart()
    chart = window._chart_windows[-1]
    table = chart.centralWidget().widget(1)
    qtbot.waitUntil(lambda: table.viewport().width() > 0 and table.rowCount() > 0)
    assert_table_columns_sane(table, case_id="D12", scroll="allow")


def test_d13_heatmap_popup_data_table_columns_fit(qtbot):
    _application()
    window = AnalyticsWindow(Path("use-or-lose"), "/data", 2026, auto_load=False)
    qtbot.addWidget(window)
    window.set_data(_data())
    window.show()
    window.pages.setCurrentIndex(2)
    qtbot.waitUntil(lambda: window.heatmap_table.rowCount() > 0)
    window.open_chart()
    chart = window._chart_windows[-1]
    table = chart.centralWidget().widget(1)
    qtbot.waitUntil(lambda: table.viewport().width() > 0 and table.rowCount() > 0)
    assert_table_columns_sane(table, case_id="D13", scroll="allow")


def test_embedded_and_opened_charts_fit_their_available_space():
    app = _application()
    window = AnalyticsWindow(Path("use-or-lose"), "/data", 2026, auto_load=False)
    window.set_data(_data())
    window.pages.setCurrentIndex(1)
    window.resize(900, 700)
    window.show()
    app.processEvents()

    embedded = window.seasonality_chart_image.pixmap().size()
    assert embedded.width() <= window.seasonality_chart_image.width()
    assert embedded.height() <= window.seasonality_chart_image.height()
    sizes = window.seasonality_splitter.sizes()
    assert sizes[0] > sizes[1]

    window.open_chart()
    chart = window._chart_windows[0]
    chart.resize(500, 400)
    app.processEvents()
    first = chart.image_label.pixmap().size()
    chart.resize(900, 500)
    app.processEvents()
    second = chart.image_label.pixmap().size()

    assert first.width() <= chart.scroll_area.viewport().width()
    assert first.height() <= chart.scroll_area.viewport().height()
    assert second.width() <= chart.scroll_area.viewport().width()
    assert second.height() <= chart.scroll_area.viewport().height()
    assert second != first


def _seasonality_window(qtbot):
    data = analyze_leave_year(
        seasonal_payload(
            [
                seasonal_tx("comp-new", direction="earned", hours=10),
                seasonal_tx("comp-future", direction="earned", hours=2, day="2026-07-01"),
                seasonal_tx("comp-use", hours=4),
                seasonal_tx("annual-use", "annual", hours=8),
                seasonal_tx("carry", direction="earned", hours=100, source="expiration-rollover"),
            ]
        ),
        date(2026, 6, 1),
    )
    window = AnalyticsWindow(Path("use-or-lose"), "/exact selected data", 2026, auto_load=False)
    qtbot.addWidget(window)
    window.set_data(data)
    window.pages.setCurrentIndex(1)
    return window


def test_seasonality_exactly_two_selectors_preserve_analysis_and_option_state(qtbot, monkeypatch):
    from PySide6.QtWidgets import QComboBox

    import useorlose_analytics.app as module

    window = _seasonality_window(qtbot)
    # The frozen Leave Category copy on the selector label and tooltip.
    assert window.seasonality_selector.toolTip() == (
        "The first three analyses choose the time grouping; Leave Category chooses usage or new credits."
    )
    assert any(
        label.text() == "Leave Category"
        for label in window.seasonality_page.findChildren(__import__("PySide6.QtWidgets", fromlist=["QLabel"]).QLabel)
    )
    assert len(window.seasonality_page.findChildren(QComboBox)) == 2
    assert window.seasonality_selector.currentText() == "Leave Used by Month"
    assert window.leave_type_selector.currentData() == "all-used"
    names = [window.seasonality_selector.itemText(index) for index in range(5)]
    assert names == [
        "Leave Used by Month",
        "Leave Used by Day of Week",
        "Leave Used by Pay Period",
        "Overtime Worked by Month",
        "Net Leave Accumulation by Month",
    ]
    monkeypatch.setattr(
        module.subprocess, "run", lambda *a, **k: (_ for _ in ()).throw(AssertionError("Dropdown must not call CLI"))
    )
    window.leave_type_selector.setCurrentIndex(window.leave_type_selector.findData("comp:earned"))
    for name in names[:3]:
        window.seasonality_selector.setCurrentText(name)
        assert window.leave_type_selector.isEnabled()
        assert window.leave_type_selector.currentData() == "comp:earned"
        assert window._seasonality_result["total_hours"] == 12
    for name, key in ((names[3], "overtime_months"), (names[4], "net_accumulation")):
        window.seasonality_selector.setCurrentText(name)
        assert not window.leave_type_selector.isEnabled()
        if key == "net_accumulation":
            # I214: the net view projects each row with the signed Other
            # value before display; the underlying data rows are untouched.
            projected, _columns, _series = module._net_view_projection(
                list(window.data[key]), NET_COLUMNS, SEASONALITY_VIEWS[names[4]][3]
            )
            assert window._seasonality_rows == projected
        else:
            assert window._seasonality_rows == window.data[key]
        assert window._seasonality_result is None
    window.seasonality_selector.setCurrentText(names[0])
    assert window.leave_type_selector.currentData() == "comp:earned"
    assert window._seasonality_title == "Comp Time Earned by Month — 2026"
    assert window.seasonality_table.horizontalHeaderItem(2).text() == "Future Dated"


def test_seasonality_refresh_and_backend_registry_fallback(qtbot):
    from copy import deepcopy

    window = _seasonality_window(qtbot)
    window.leave_type_selector.setCurrentIndex(window.leave_type_selector.findData("ppl:earned"))
    assert "No matching transactions" in window.seasonality_description.text()
    data = deepcopy(window.data)
    window.set_data(data)
    assert window.leave_type_selector.currentData() == "ppl:earned"
    data["seasonality_context"]["snapshot"]["category_definitions"].pop("ppl")
    window.set_data(data)
    assert window.leave_type_selector.currentData() == "all-used"
    keys = [window.leave_type_selector.itemData(index) for index in range(window.leave_type_selector.count())]
    assert "ppl:earned" not in keys
    assert not {"annual:earned", "sick:earned", "fmla:earned"} & set(keys)


def test_seasonality_zero_data_earned_view_and_other_pages_remain_unchanged(qtbot):
    from copy import deepcopy

    window = _seasonality_window(qtbot)
    baseline = deepcopy(window.data)
    window.heatmap_selector.setCurrentIndex(window.heatmap_selector.findData("comp:used"))
    for key in ("comp:earned", "travel_comp:earned", "annual:used", "ppl:earned"):
        window.leave_type_selector.setCurrentIndex(window.leave_type_selector.findData(key))
        assert not window.seasonality_chart_image.source_pixmap().isNull()
    assert "No matching transactions" in window.seasonality_description.text()
    assert window.pages.count() == 4
    assert window.heatmap_selector.currentData() == "comp:used"
    for key in (
        "summary",
        "months",
        "weekdays",
        "pay_periods",
        "heatmap_options",
        "lifecycle",
        "overtime_months",
        "net_accumulation",
    ):
        assert window.data[key] == baseline[key]


def test_seasonality_sorted_drilldown_uses_only_contributing_credits(qtbot, monkeypatch):
    import useorlose_analytics.app as module

    window = _seasonality_window(qtbot)
    captured = []

    class Capture:
        def __init__(self, rows, parent):
            captured[:] = rows

        def exec(self):
            pass

    monkeypatch.setattr(module, "TransactionDialog", Capture)
    window.leave_type_selector.setCurrentIndex(window.leave_type_selector.findData("comp:earned"))
    for name in ("Leave Used by Month", "Leave Used by Day of Week", "Leave Used by Pay Period"):
        window.seasonality_selector.setCurrentText(name)
        table = window.seasonality_table
        table.sortItems(table.columnCount() - 1, Qt.DescendingOrder)
        window._seasonality_drilldown(0, 0)
        assert [row["transaction_id"] for row in captured] == ["comp-new"]
        assert sum(row["hours"] for row in captured) == 10


def test_seasonality_popup_and_image_use_exact_selection(qtbot, tmp_path):
    window = _seasonality_window(qtbot)
    window.leave_type_selector.setCurrentIndex(window.leave_type_selector.findData("comp:earned"))
    window.open_chart()
    chart = window._chart_windows[-1]
    assert chart.windowTitle() == "Comp Time Earned by Month — 2026"
    assert chart.centralWidget().widget(1).rowCount() == len(window._seasonality_rows)
    assert "comp-time-earned-by-month" in chart._base_name
    assert chart._pixmap.toImage() == window.seasonality_chart_image.source_pixmap().toImage()
    png = tmp_path / "selected.png"
    assert chart._pixmap.save(str(png))
    assert png.stat().st_size > 1000


def test_seasonality_popup_save_png_writes_shared_renderer_bytes(qtbot, tmp_path, monkeypatch):
    window = _seasonality_window(qtbot)
    window.open_chart()
    chart = window._chart_windows[-1]
    assert chart._png_bytes is not None
    output = tmp_path / "selected.png"
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *args, **kwargs: (str(output), "PNG files (*.png)"))
    chart.save_png()
    assert output.read_bytes() == chart._png_bytes
    assert output.read_bytes().startswith(b"\x89PNG\r\n\x1a\n")


def test_seasonality_loaded_from_readonly_exact_datastore_never_writes(qtbot, tmp_path, monkeypatch):
    import sysconfig

    import useorlose_analytics.app as module
    from leave_year_support import store, tree

    base = tmp_path / "selected datastore with spaces"
    store(base, transactions=[seasonal_tx("new", direction="earned", hours=10), seasonal_tx("used", hours=4)])
    backend = Path(sysconfig.get_path("scripts")) / ("use-or-lose.exe" if os.name == "nt" else "use-or-lose")
    real_run = module.subprocess.run
    calls = []

    def run(command, **kwargs):
        calls.append(command)
        return real_run(command, **kwargs)

    monkeypatch.setattr(module.subprocess, "run", run)
    real_analyze = analyze_leave_year
    monkeypatch.setattr(module, "analyze_leave_year", lambda value: real_analyze(value, date(2026, 6, 1)))
    year_file = base / "leave_years/2026.json"
    before = tree(base)
    year_file.chmod(0o444)
    year_file.parent.chmod(0o555)
    try:
        data = module.load_analytics_data(backend, str(base), 2026)
        window = AnalyticsWindow(backend, str(base), 2026, auto_load=False)
        qtbot.addWidget(window)
        window.set_data(data)
        window.pages.setCurrentIndex(1)
        for name in list(module.SEASONALITY_GROUPINGS):
            window.seasonality_selector.setCurrentText(name)
            for key in ("all-used", "comp:earned", "comp:used", "travel_comp:earned"):
                window.leave_type_selector.setCurrentIndex(window.leave_type_selector.findData(key))
        assert calls == [[str(backend), "list", "--year", "2026", "--json", "--data-dir", str(base)]]
        assert tree(base) == before
    finally:
        year_file.parent.chmod(0o755)
        year_file.chmod(0o644)


def test_year_switch_from_the_cumulative_usage_tab_clears_the_summary_headline(qtbot, monkeypatch):
    """I184-P02: a year change made while the Cumulative Usage (comparer)
    tab is current must still clear the Summary headline; the comparer
    drives its own source, so no analytics load is started for it."""
    _application()
    window = _controlled_window(qtbot, monkeypatch)
    window.set_data(_data())
    assert window.summary_table.item(0, 1).text() == "8"

    # Pretend the Cumulative Usage (comparer) tab is current without really
    # switching pages, so the comparer's own planning thread never starts
    # (its snapshot load would outlive this test's window).
    monkeypatch.setattr(window.pages, "currentWidget", lambda: window.comparer)

    window.year_combo.setCurrentIndex(window.year_combo.findData(2025))

    assert window.summary_table.rowCount() == 0
    assert window.year_combo.currentData() == 2025
    # The comparer path starts no analytics loader for the new year.
    assert ControlledLoader.launched_years == []


def test_round_trip_through_another_year_while_a_refresh_is_held_open(qtbot, monkeypatch):
    """I184-P02: with a 2026 refresh held open, selecting 2026 -> 2025 ->
    2026 must end with the fresh 2026 headline, not the abandoned 2025
    selection and not a blank Summary."""
    _application()
    window = _controlled_window(qtbot, monkeypatch)
    window.set_data(_data())
    assert window.summary_table.item(0, 1).text() == "8"

    first_gate = threading.Event()
    second_gate = threading.Event()
    ControlledLoader.gates.extend([first_gate, second_gate])
    ControlledLoader.payloads.extend(
        [_year_data(2026, 5, available=[2025, 2026]), _year_data(2026, 12, available=[2025, 2026])]
    )

    # Hold a 2026 refresh open.
    window.refresh_data()
    qtbot.waitUntil(lambda: ControlledLoader.launched_years == [2026])

    # Round-trip through 2025 while the refresh is still in flight.
    window.year_combo.setCurrentIndex(window.year_combo.findData(2025))
    window.year_combo.setCurrentIndex(window.year_combo.findData(2026))
    assert window.summary_table.rowCount() == 0

    # The superseded refresh's response is dropped; the newest selection
    # (2026) is then loaded fresh.
    first_gate.set()
    qtbot.waitUntil(lambda: ControlledLoader.launched_years == [2026, 2026])
    assert window.summary_table.rowCount() == 0

    second_gate.set()
    qtbot.waitUntil(lambda: window.summary_table.rowCount() == 23)
    assert window.summary_table.item(0, 1).text() == "12"
    assert window.year_combo.currentData() == 2026


def test_cross_tab_round_trip_never_launches_the_abandoned_year(qtbot, monkeypatch):
    """I184-P02 cross-tab: a 2026 refresh is held open; 2025 is selected on
    Summary (queued as pending), then the user switches to the Cumulative
    Usage tab and selects 2026. Releasing the refresh must NOT launch the
    abandoned 2025 load, and the Summary must stay cleared."""
    _application()
    window = _controlled_window(qtbot, monkeypatch)
    window.set_data(_data())
    assert window.summary_table.item(0, 1).text() == "8"

    gate = threading.Event()
    ControlledLoader.gates.append(gate)
    ControlledLoader.payloads.append(_year_data(2026, 5, available=[2025, 2026]))

    # Hold a 2026 refresh open.
    window.refresh_data()
    qtbot.waitUntil(lambda: ControlledLoader.launched_years == [2026])

    # 2025 on Summary queues it as the pending year (the refresh is busy).
    window.year_combo.setCurrentIndex(window.year_combo.findData(2025))
    assert window.summary_table.rowCount() == 0

    # Cross to the Cumulative Usage tab and select 2026: this supersedes the
    # pending 2025 request; no analytics load starts for either year. The
    # comparer's own source/planning machinery is disabled so its worker
    # cannot outlive the test window.
    monkeypatch.setattr(window.comparer, "set_source", lambda *args, **kwargs: None)
    monkeypatch.setattr(window.pages, "currentWidget", lambda: window.comparer)
    window.year_combo.setCurrentIndex(window.year_combo.findData(2026))
    assert ControlledLoader.launched_years == [2026]

    # The stale refresh response drops, and nothing else launches: the
    # abandoned 2025 request must never resume.
    gate.set()
    qtbot.wait(200)
    assert ControlledLoader.launched_years == [2026]
    assert window.summary_table.rowCount() == 0
