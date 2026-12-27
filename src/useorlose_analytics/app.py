"""Build the analytics GUI and load normalized data from the Use or Lose CLI."""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import time
import webbrowser
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

from PySide6.QtCore import QObject, Qt, QThread, QTimer, Signal, Slot
from PySide6.QtGui import QAction, QFontDatabase, QPixmap
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QDialog,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSplitter,
    QTableWidget,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from useorlose.config import get_default_data_dir
from useorlose.default_store import select_store
from useorlose.executable_search import validate_backend
from useorlose.exporting import export_file
from useorlose.project_info import HELP_EPILOG
from useorlose.report_data import heatmap_rows
from useorlose.report_format import format_hours_compact

from .analytics import analyze_leave_year, desktop_heatmap_compatibility
from .charts import (
    AnalyticsChartWindow,
    ResponsivePixmapLabel,
    pixmap_from_png,
    render_heatmap_bytes,
    render_horizontal_bar_chart_bytes,
    render_monthly_heatmap_bytes,
    table_widget,
)
from .comparison_view import ComparisonWidget
from .planning_window import PlanningWindow
from .seasonality import seasonality_options, seasonality_series

SUMMARY_COLUMNS = [
    ("metric", "Metric"),
    ("value", "Value"),
    ("units", "Units"),
    ("period_or_date", "Period or Date"),
    ("basis", "Basis"),
]
TIME_COLUMNS = [
    ("through_today", "Through Today"),
    ("future_scheduled", "Future Scheduled"),
    ("full_leave_year", "Full Leave Year"),
]
MONTH_COLUMNS = [("month", "Month"), *TIME_COLUMNS]
WEEKDAY_COLUMNS = [("weekday", "Weekday"), *TIME_COLUMNS]
PAY_PERIOD_COLUMNS = [
    ("pay_period", "Pay Period"),
    ("start_date", "Start Date"),
    ("end_date", "End Date"),
    *TIME_COLUMNS,
]
HEATMAP_COLUMNS = [
    ("date", "Date"),
    ("weekday", "Weekday"),
    ("through_today", "Through Today"),
    ("future_scheduled", "Future Scheduled"),
    ("full_day_total", "Full-Day Total"),
    ("categories", "Leave Categories"),
]
NET_COLUMNS = [
    ("month", "Month"),
    ("earned_or_added", "Earned or Added"),
    ("used", "Used"),
    ("other", "Other"),
    ("net_change", "Net Change"),
]
WARNING_COLUMNS = [
    ("severity", "Severity"),
    ("area", "Area"),
    ("date_or_lot", "Date or Lot"),
    ("message", "Message"),
]
TRANSACTION_COLUMNS = [
    ("date", "Date"),
    ("category", "Leave Category"),
    ("direction", "Direction"),
    ("hours", "Hours"),
    ("status", "Status"),
    ("timing", "Timing"),
    ("description", "Description"),
    ("source", "Source"),
    ("transaction_id", "Transaction ID"),
    ("earned_transaction_id", "Earned Transaction ID"),
]


SEASONALITY_VIEWS: dict[str, tuple[str, list[tuple[str, str]], str, list[tuple[str, str]]]] = {
    "Leave Used by Month": (
        "months",
        MONTH_COLUMNS,
        "month",
        [
            ("through_today", "Through Today"),
            ("future_scheduled", "Future Scheduled"),
        ],
    ),
    "Leave Used by Day of Week": (
        "weekdays",
        WEEKDAY_COLUMNS,
        "weekday",
        [
            ("through_today", "Through Today"),
            ("future_scheduled", "Future Scheduled"),
        ],
    ),
    "Leave Used by Pay Period": (
        "pay_periods",
        PAY_PERIOD_COLUMNS,
        "pay_period",
        [
            ("through_today", "Through Today"),
            ("future_scheduled", "Future Scheduled"),
        ],
    ),
    "Overtime Worked by Month": (
        "overtime_months",
        MONTH_COLUMNS,
        "month",
        [
            ("through_today", "Through Today"),
            ("future_scheduled", "Future Scheduled"),
        ],
    ),
    "Net Leave Accumulation by Month": (
        "net_accumulation",
        NET_COLUMNS,
        "month",
        [
            ("earned_or_added", "Earned or Added"),
            ("used", "Used"),
            ("other", "Other"),
            ("net_change", "Net Change"),
        ],
    ),
}

SEASONALITY_GROUPINGS = {
    "Leave Used by Month": "month",
    "Leave Used by Day of Week": "weekday",
    "Leave Used by Pay Period": "pay_period",
}


def _payload_value(data: dict[str, Any], path: str) -> Any:
    value: Any = data
    for part in path.split("."):
        value = value[part]
    return value


def _exact_hours(value: Any) -> Decimal:
    """The decimal reading of one stored hour quantity (the D4 rule:
    Decimals preserved exactly, floats read through ``str`` so the shortest
    decimal representation decides display ties - never ``Decimal(float)``)."""
    if isinstance(value, Decimal):
        return value
    return Decimal(str(value))


def _net_view_projection(
    rows: list[dict[str, Any]],
    columns: list[tuple[str, str]],
    series: list[tuple[str, str]],
) -> tuple[list[dict[str, Any]], list[tuple[str, str]], list[tuple[str, str]]]:
    """Issue #214: the Net view's signed Other projection.

    Each row's Other is ``-(expired + forfeited + paid_out)`` computed in
    exact decimal arithmetic from the existing ``net_accumulation`` inputs,
    so an exact D4 tie can never drift through binary float error before
    formatting (an adjustment already counted in Earned or Added is never
    counted again, and no availability-only movement is invented in this
    ledger-only view); the existing ``net_change`` is preserved untouched.
    The projected row stores the exact Decimal: the table's displayed text
    and the chart's value labels derive from that exact D4 result, while
    the table's numeric sort role and the chart's bar geometry use the
    nearest float (``float(Decimal)``). The visibility decision is taken on
    the same exact Decimal, so visibility and text can never disagree. One
    shared decision across the visible months removes the Other column and
    its chart series when every displayed Other cell would round to zero,
    so the embedded chart, the table and the Open Chart window all show
    the same columns.
    """
    projected_rows: list[dict[str, Any]] = []
    other_values: list[Decimal] = []
    for row in rows:
        other = -(
            _exact_hours(row.get("expired") or 0.0)
            + _exact_hours(row.get("forfeited") or 0.0)
            + _exact_hours(row.get("paid_out") or 0.0)
        )
        other_values.append(other)
        projected_rows.append({**row, "other": other})
    if any(abs(value) >= Decimal("0.005") for value in other_values):
        return projected_rows, columns, series
    return (
        projected_rows,
        [item for item in columns if item[0] != "other"],
        [item for item in series if item[0] != "other"],
    )


def load_analytics_data(backend: Path, data_dir: str | None, year: int) -> dict[str, Any]:
    """Load one leave year through the CLI boundary and derive analytics."""
    try:
        backend = validate_backend(backend)
    except ValueError as exc:
        raise RuntimeError(str(exc)) from exc
    command = [str(backend), "list", "--year", str(year), "--json"]
    if data_dir:
        command.extend(["--data-dir", data_dir])
    try:
        result = subprocess.run(command, capture_output=True, text=True, check=False, timeout=30)
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError("The selected backend did not respond within 30 seconds.") from exc
    if result.returncode:
        raise RuntimeError((result.stderr or result.stdout or "useorlose command failed").strip())
    try:
        payload = json.loads(result.stdout)
    except json.JSONDecodeError as exc:
        raise RuntimeError("The useorlose backend returned invalid JSON.") from exc
    if not isinstance(payload, dict):
        raise RuntimeError("The useorlose backend returned an unsupported JSON payload.")
    return analyze_leave_year(payload)


class AnalyticsLoader(QObject):
    """Run backend loading on a Qt worker thread and report through signals.

    Qt signals transfer the result back to the GUI thread, where widgets may be
    updated safely; the worker never manipulates interface objects directly.
    """

    finished = Signal(dict)
    failed = Signal(str)

    def __init__(self, backend: Path, data_dir: str | None, year: int) -> None:
        super().__init__()
        self.backend = backend
        self.data_dir = data_dir
        self.year = year

    @Slot()
    def run(self) -> None:
        try:
            self.finished.emit(load_analytics_data(self.backend, self.data_dir, self.year))
        except (OSError, RuntimeError, ValueError, KeyError) as exc:
            self.failed.emit(str(exc))


class TransactionDialog(QDialog):
    """Display the source transactions supporting a selected analytic value."""

    def __init__(self, rows: list[dict[str, Any]], parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Supporting Transactions")
        self.resize(1100, 560)
        layout = QVBoxLayout(self)
        heading = QLabel(
            f"{len(rows)} transaction(s); total {_format_number(sum(float(row.get('hours') or 0) for row in rows))} hours"
        )
        layout.addWidget(heading)
        layout.addWidget(table_widget(rows, TRANSACTION_COLUMNS), 1)
        close_button = QPushButton("Close")
        close_button.clicked.connect(self.accept)
        layout.addWidget(close_button, 0, Qt.AlignRight)


def _format_number(value: Any) -> str:
    if value is None:
        return "N/A"
    if isinstance(value, (int, float)):
        # D4 (#183): hour text rounds to hundredths, ties away from zero,
        # with insignificant trailing zeros trimmed (never tenths).
        return format_hours_compact(value)
    return str(value)


class AnalyticsWindow(QMainWindow):
    """Coordinate analytics loading, navigation and chart windows."""

    def __init__(
        self,
        backend: Path,
        data_dir: str | None,
        year: int,
        font_size: int = 10,
        pdf_folder: str = "",
        auto_load: bool = True,
        initial_view: str = "analytics",
    ) -> None:
        super().__init__()
        self.backend = backend
        self.data_dir = data_dir
        self.year = year
        self.pdf_folder = pdf_folder
        self.data: dict[str, Any] | None = None
        self._load_thread: QThread | None = None
        self._loader: AnalyticsLoader | None = None
        # CORE-001: the Summary headline belongs to the selected year. A
        # monotonically bumped generation token decides which load result
        # may publish; a response for a superseded selection never does.
        self._load_generation = 0
        self._loader_generation = 0
        self._loader_year: int | None = None
        self._pending_year: int | None = None
        self._summary_load_deferred = False
        self._chart_windows: list[AnalyticsChartWindow] = []
        self._defaulted_splitters: set[int] = set()
        self._seasonality_result: dict | None = None
        self._seasonality_rows: list[dict] = []
        self._seasonality_columns = MONTH_COLUMNS
        self._seasonality_title = ""
        self._seasonality_png_bytes: bytes | None = None
        self._heatmap_png_bytes: bytes | None = None
        # The one retained shared heatmap result: keyed by the loaded
        # snapshot, its cutoff and the selected filter. The embedded chart,
        # table, Open Chart, export and drilldown all reuse it. The cache
        # is invalidated whenever the data is replaced or cleared (_loaded
        # and _clear_for_year_change), so a snapshot id reused by the
        # allocator can never serve the previous year's grid (I217-IR-01).
        self._heatmap_cache_key: tuple[int, str, str] | None = None
        self._heatmap_rows: list[dict[str, Any]] = []
        self._default_notice_text = "No data loaded yet."
        self._closing = False

        self.setWindowTitle("Use or Lose Analytics")
        self.resize(1320, 860)
        font = self.font()
        font.setPointSize(font_size)
        self.setFont(font)
        self._build_ui()
        if initial_view == "comparison":
            self.pages.setCurrentWidget(self.comparer)
        elif auto_load:
            self.refresh_data()

    def _build_ui(self) -> None:
        root = QWidget()
        layout = QVBoxLayout(root)

        controls = QHBoxLayout()
        controls.addWidget(QLabel("Leave Year"))
        self.year_combo = QComboBox()
        self.year_combo.addItem(str(self.year), self.year)
        self.year_combo.currentIndexChanged.connect(self._year_changed)
        controls.addWidget(self.year_combo)
        self.refresh_button = QPushButton("Refresh")
        self.refresh_button.setToolTip("Read current records again from the selected backend and datastore.")
        self.refresh_button.clicked.connect(self.refresh_data)
        controls.addWidget(self.refresh_button)
        self.open_chart_button = QPushButton("Open Chart")
        self.open_chart_button.setToolTip(
            "Open the active chart and its supporting data, with options to save or print the graphic."
        )
        self.open_chart_button.clicked.connect(self.open_chart)
        controls.addWidget(self.open_chart_button)
        controls.addStretch(1)
        self.close_button = QPushButton("Close")
        self.close_button.clicked.connect(self.close)
        controls.addWidget(self.close_button)
        layout.addLayout(controls)

        self.notice_label = QLabel("No data loaded yet.")
        self.notice_label.setWordWrap(True)
        layout.addWidget(self.notice_label)

        self.progress = QProgressBar()
        self.progress.setRange(0, 0)
        self.progress.hide()
        layout.addWidget(self.progress)

        self.pages = QTabWidget()
        self.summary_page = QWidget()
        self.seasonality_page = QWidget()
        self.heatmap_page = QWidget()
        self.pages.addTab(self.summary_page, "Summary")
        self.pages.addTab(self.seasonality_page, "Seasonality")
        self.pages.addTab(self.heatmap_page, "Calendar Heatmap")
        layout.addWidget(self.pages, 1)
        self.setCentralWidget(root)

        self.comparer = ComparisonWidget(self.backend, self.data_dir, self.year, self.pdf_folder, parent=self)
        self.pages.addTab(self.comparer, "Cumulative Usage")
        self.comparer.source_loaded.connect(self._analytics_source_loaded)
        self._build_summary_page()
        self._build_seasonality_page()
        self._build_heatmap_page()
        self.pages.currentChanged.connect(self._page_changed)

        file_menu = self.menuBar().addMenu("File")
        for label, callback in (
            ("Refresh", self.refresh_data),
            ("Open Chart", self.open_chart),
        ):
            action = QAction(label, self)
            action.triggered.connect(callback)
            file_menu.addAction(action)
        self.help_action = QAction("Help...", self)
        self.help_action.setShortcut("F1")
        self.help_action.setToolTip("Open the online user manual in your browser.")
        self.help_action.triggered.connect(self.show_help)
        file_menu.addAction(self.help_action)
        file_menu.addSeparator()
        close_action = QAction("Close", self)
        close_action.triggered.connect(self.close)
        file_menu.addAction(close_action)

    def show_help(self):
        """Open the online user manual in the default browser (issue #3)."""
        from useorlose.project_info import OFFICIAL_USER_MANUAL_URL

        if not webbrowser.open(OFFICIAL_USER_MANUAL_URL):
            QMessageBox.warning(
                self,
                "User Manual",
                "Your browser could not be opened. The user manual is available at:\n" + OFFICIAL_USER_MANUAL_URL,
            )

    def _build_summary_page(self) -> None:
        layout = QVBoxLayout(self.summary_page)
        self.summary_splitter = QSplitter(Qt.Vertical)
        self.summary_table = table_widget([], SUMMARY_COLUMNS)
        self.warning_table = table_widget([], WARNING_COLUMNS)
        self.summary_splitter.addWidget(self.summary_table)
        warning_container = QWidget()
        warning_layout = QVBoxLayout(warning_container)
        warning_layout.setContentsMargins(0, 0, 0, 0)
        warning_layout.addWidget(QLabel("Data-Quality Warnings"))
        warning_layout.addWidget(self.warning_table)
        self.summary_splitter.addWidget(warning_container)
        self.summary_splitter.setSizes([600, 180])
        layout.addWidget(self.summary_splitter)

    def _build_seasonality_page(self) -> None:
        layout = QVBoxLayout(self.seasonality_page)
        row = QHBoxLayout()
        row.addWidget(QLabel("Analysis"))
        self.seasonality_selector = QComboBox()
        self.seasonality_selector.addItems(SEASONALITY_VIEWS)
        self.seasonality_selector.currentTextChanged.connect(self._render_seasonality)
        row.addWidget(self.seasonality_selector)
        self.seasonality_selector.setToolTip(
            "The first three analyses choose the time grouping; Leave Category chooses usage or new credits."
        )
        row.addWidget(QLabel("Leave Category"))
        self.leave_type_selector = QComboBox()
        self.leave_type_selector.setToolTip(
            "Filter Seasonality only. Earned means genuine new credit, excluding carryover and balance adjustments."
        )
        self.leave_type_selector.currentIndexChanged.connect(self._render_seasonality)
        row.addWidget(self.leave_type_selector)
        row.addStretch(1)
        layout.addLayout(row)
        self.seasonality_description = QLabel()
        self.seasonality_description.setWordWrap(True)
        layout.addWidget(self.seasonality_description)
        self.seasonality_splitter = QSplitter(Qt.Vertical)
        self.seasonality_chart_scroll = QScrollArea()
        self.seasonality_chart_scroll.setWidgetResizable(True)
        self.seasonality_chart_image = ResponsivePixmapLabel()
        self.seasonality_chart_scroll.setWidget(self.seasonality_chart_image)
        self.seasonality_splitter.addWidget(self.seasonality_chart_scroll)
        self.seasonality_table = table_widget([], MONTH_COLUMNS)
        self.seasonality_splitter.addWidget(self.seasonality_table)
        self.seasonality_splitter.setStretchFactor(0, 2)
        self.seasonality_splitter.setStretchFactor(1, 1)
        self.seasonality_splitter.setSizes([600, 300])
        layout.addWidget(self.seasonality_splitter, 1)

    def _build_heatmap_page(self) -> None:
        layout = QVBoxLayout(self.heatmap_page)
        selector_row = QHBoxLayout()
        selector_row.addWidget(QLabel("Heatmap"))
        self.heatmap_selector = QComboBox()
        self.heatmap_selector.currentIndexChanged.connect(self._render_heatmap)
        selector_row.addWidget(self.heatmap_selector)
        selector_row.addSpacing(18)
        selector_row.addWidget(QLabel("View"))
        self.heatmap_view_selector = QComboBox()
        self.heatmap_view_selector.addItem("Year at a Glance", "year")
        self.heatmap_view_selector.addItem("Monthly Calendars", "month")
        self.heatmap_view_selector.setToolTip(
            "Show the leave year as one continuous heatmap or as separate monthly calendars."
        )
        self.heatmap_view_selector.currentIndexChanged.connect(self._render_heatmap_result)
        selector_row.addWidget(self.heatmap_view_selector)
        selector_row.addStretch(1)
        layout.addLayout(selector_row)
        self.heatmap_description = QLabel()
        self.heatmap_description.setWordWrap(True)
        layout.addWidget(self.heatmap_description)
        self.heatmap_splitter = QSplitter(Qt.Vertical)
        self.heatmap_chart_scroll = QScrollArea()
        self.heatmap_chart_scroll.setWidgetResizable(True)
        self.heatmap_image = ResponsivePixmapLabel("No heatmap loaded")
        self.heatmap_chart_scroll.setWidget(self.heatmap_image)
        self.heatmap_splitter.addWidget(self.heatmap_chart_scroll)
        self.heatmap_table = table_widget([], HEATMAP_COLUMNS)
        self.heatmap_table.cellDoubleClicked.connect(self._heatmap_drilldown)
        self.heatmap_splitter.addWidget(self.heatmap_table)
        self.heatmap_splitter.setStretchFactor(0, 2)
        self.heatmap_splitter.setStretchFactor(1, 1)
        self.heatmap_splitter.setSizes([600, 300])
        layout.addWidget(self.heatmap_splitter)

    def _schedule_default_chart_ratio(self, splitter: QSplitter) -> None:
        if id(splitter) in self._defaulted_splitters:
            return

        def apply_ratio() -> None:
            if not splitter.isVisible():
                return
            total = sum(splitter.sizes())
            if total < 3:
                return
            splitter.setSizes([total * 2 // 3, total - (total * 2 // 3)])
            self._defaulted_splitters.add(id(splitter))

        QTimer.singleShot(0, apply_ratio)

    def _replace_table(
        self,
        old_table: QTableWidget,
        rows: list[dict[str, Any]],
        columns: list[tuple[str, str]],
    ) -> QTableWidget:
        new_table = table_widget(rows, columns)
        parent = old_table.parentWidget()
        if isinstance(parent, QSplitter):
            index = parent.indexOf(old_table)
            old_table.setParent(None)
            parent.insertWidget(index, new_table)
        elif parent and parent.layout():
            parent_layout = parent.layout()
            parent_layout.replaceWidget(old_table, new_table)
            old_table.hide()
            old_table.setParent(None)
        old_table.deleteLater()
        return new_table

    @Slot()
    def refresh_data(self) -> None:
        if self.pages.currentWidget() is self.comparer:
            self.comparer.set_source(self.backend, self.data_dir, self.year)
            self.comparer.load_source()
            return
        self._start_load(self.year)

    def _start_load(self, year: int) -> None:
        """Begin loading the selected year, superseding any older request.

        CORE-001: the headline must never show another year's numbers
        while the selected year's result is pending, and a late response
        for a superseded selection must never republish. A duplicate
        Refresh for the in-flight, still-current selection is a true
        no-op: it keeps the current result AND the in-flight request
        valid (no generation bump). A different selection (or a same-year
        load already invalidated by a clear) supersedes the running load
        and queues the newest selection to load once the thread exits.
        Nothing starts while the window is closing.
        """
        if self._closing:
            return
        if self._load_thread is not None and self._load_thread.isRunning():
            if self._loader_year == year and self._loader_generation == self._load_generation:
                self._pending_year = None
                return
            self._load_generation += 1
            self._pending_year = year
            return
        self._load_generation += 1
        self._pending_year = None
        self._launch_load(year)

    def _launch_load(self, year: int) -> None:
        self._loader_year = year
        self._loader_generation = self._load_generation
        self.refresh_button.setEnabled(False)
        self.progress.show()
        self.notice_label.setText("Loading normalized leave-year data from useorlose…")
        self._load_thread = QThread(self)
        self._loader = AnalyticsLoader(self.backend, self.data_dir, year)
        self._loader.moveToThread(self._load_thread)
        # Explicit connection types: the worker runs in the new thread and
        # its result is delivered back on the GUI thread, so the window can
        # never touch widgets from a foreign thread (a mis-resolved auto
        # connection crashes under a plain-Python loader implementation).
        self._load_thread.started.connect(self._loader.run, Qt.ConnectionType.DirectConnection)
        self._loader.finished.connect(self._loaded, Qt.ConnectionType.QueuedConnection)
        self._loader.failed.connect(self._load_failed, Qt.ConnectionType.QueuedConnection)
        self._loader.finished.connect(self._load_thread.quit, Qt.ConnectionType.QueuedConnection)
        self._loader.failed.connect(self._load_thread.quit, Qt.ConnectionType.QueuedConnection)
        # Keep the thread reference until its loop has actually exited so
        # closeEvent can always wait for a still-running worker instead of
        # destroying one; the pending selection (if any) loads only then.
        self._load_thread.finished.connect(self._thread_finished, Qt.ConnectionType.QueuedConnection)
        self._load_thread.finished.connect(self._loader.deleteLater)
        self._load_thread.finished.connect(self._load_thread.deleteLater)
        self._load_thread.start()

    @Slot()
    def _thread_finished(self) -> None:
        """The tracked worker's loop has exited; only that worker may
        advance the window's load state, and nothing continues once the
        window is closing."""
        if self._load_thread is not None and self.sender() is not self._load_thread:
            # A newer worker already replaced this one: leave its state
            # alone (defensive; a thread's finished signal fires once).
            return
        self._load_thread = None
        if not self._closing:
            self._continue_pending_load()

    def _teardown_load(self) -> None:
        """Reset the result bookkeeping; the thread reference survives until
        `_thread_finished` so a closing window can wait for the worker."""
        self.progress.hide()
        self.refresh_button.setEnabled(True)
        self._loader = None
        self._loader_year = None

    def _continue_pending_load(self) -> None:
        """After a stale response is dropped, load the newest selection."""
        pending = self._pending_year
        self._pending_year = None
        if pending is not None and not self._closing:
            self._start_load(pending)

    @Slot(dict)
    def _loaded(self, data: dict[str, Any]) -> None:
        if self._closing:
            return
        stale = self._loader_generation != self._load_generation
        matching = isinstance(data, dict) and data.get("year") == self.year
        self._teardown_load()
        if stale or not matching:
            # A superseded or wrong-year response must never republish the
            # headline; the newest selection loads once the worker's loop
            # exits (_thread_finished -> _continue_pending_load).
            return
        self.data = data
        # I217-IR-01: the new payload replaces the snapshot. Drop the
        # retained heatmap result so a snapshot id reused by the allocator
        # can never serve the previous year's grid.
        self._heatmap_cache_key = None
        self._render_all()

    @Slot(str)
    def _load_failed(self, message: str) -> None:
        if self._closing:
            return
        stale = self._loader_generation != self._load_generation
        self._teardown_load()
        if stale:
            # The failure belongs to a superseded selection: show nothing
            # for it; the newest selection loads via _thread_finished.
            return
        self.notice_label.setText("Data could not be loaded. The tables below are not current.")
        QMessageBox.critical(
            self,
            "Use or Lose Analytics",
            f"Could not load analytics data for leave year {self.year}.\n\n{message}",
        )

    def set_data(self, data: dict[str, Any]) -> None:
        """Load normalized data directly; used by tests and embedded callers."""
        self._loaded(data)

    def _render_all(self) -> None:
        if not self.data:
            return
        available = [int(year) for year in self.data.get("available_leave_years", []) if year is not None]
        self.year_combo.blockSignals(True)
        self.year_combo.clear()
        for year in sorted(set(available or [self.year])):
            self.year_combo.addItem(str(year), year)
        index = self.year_combo.findData(self.year)
        self.year_combo.setCurrentIndex(max(0, index))
        self.year_combo.blockSignals(False)

        source = self.data["source"]
        if source["transactions_received"] == 0:
            self.notice_label.setText(
                "No transactions were returned for this leave year. Verify the selected leave year and the calendar's data settings."
            )
        elif source["absence_transactions"] == 0:
            self.notice_label.setText(
                "Transactions were loaded, but none qualify as used or scheduled absence. Seasonality and heatmap totals are therefore zero."
            )
        else:
            self.notice_label.setText(
                "Values are hours. Through Today includes dates on or before today; Future Scheduled includes later active transactions."
            )

        self.summary_table = self._replace_table(self.summary_table, self.data["summary"], SUMMARY_COLUMNS)
        self.warning_table = self._replace_table(self.warning_table, self.data["warnings"], WARNING_COLUMNS)
        self._default_notice_text = self.notice_label.text()
        current = self.leave_type_selector.currentData()
        self.leave_type_selector.blockSignals(True)
        self.leave_type_selector.clear()
        context = self.data["seasonality_context"]
        for option in seasonality_options(context["snapshot"]):
            self.leave_type_selector.addItem(option["label"], option["key"])
        self.leave_type_selector.setCurrentIndex(max(0, self.leave_type_selector.findData(current)))
        self.leave_type_selector.blockSignals(False)
        self._render_seasonality()
        self._render_heatmap()
        self._page_changed()

    def _render_seasonality(self) -> None:
        if not self.data:
            return
        name = self.seasonality_selector.currentText()
        path, columns, label_key, series = SEASONALITY_VIEWS[name]
        rows = list(_payload_value(self.data, path))
        if name == "Net Leave Accumulation by Month":
            # I214: the net view's rows gain the signed Other value; the
            # column and chart series are dropped together when every
            # displayed Other cell rounds to zero.
            rows, columns, series = _net_view_projection(rows, columns, series)
        title = f"{name} — {self.data['year']}"
        grouping = SEASONALITY_GROUPINGS.get(name)
        self.leave_type_selector.setEnabled(grouping is not None)
        self._seasonality_result = None
        descriptions = {
            "Leave Used by Month": "Actual and scheduled absence grouped by calendar month within the selected leave year.",
            "Leave Used by Day of Week": "Actual and scheduled absence grouped Monday through Sunday; weekends remain visible.",
            "Leave Used by Pay Period": "Actual and scheduled absence assigned to the pay period containing each transaction date.",
            "Overtime Worked by Month": "Paid overtime worked; comp earned instead of paid overtime is excluded.",
            "Net Leave Accumulation by Month": (
                "Balance-increasing hours minus used hours and other reductions. Other covers the expired, "
                "forfeited, and paid-out hours in the report's inputs. Starting balances are excluded."
            ),
        }
        self.seasonality_description.setText(descriptions[name])
        if grouping:
            context = self.data["seasonality_context"]
            key = self.leave_type_selector.currentData() or "all-used"
            option = next(row for row in seasonality_options(context["snapshot"]) if row["key"] == key)
            self._seasonality_result = seasonality_series(
                context["snapshot"],
                grouping=grouping,
                category=option["category"],
                activity=option["activity"],
                cutoff=date.fromisoformat(context["cutoff"]),
            )
            result = self._seasonality_result
            rows, columns, label_key, series, title = (
                result[field] for field in ("rows", "columns", "label_key", "series", "title")
            )
            self.seasonality_description.setText(result["description"])
        self._seasonality_rows, self._seasonality_columns, self._seasonality_title = rows, columns, title
        new_table = table_widget(rows, columns)
        new_table.cellDoubleClicked.connect(self._seasonality_drilldown)
        table_index = self.seasonality_splitter.indexOf(self.seasonality_table)
        self.seasonality_table.setParent(None)
        self.seasonality_splitter.insertWidget(table_index, new_table)
        self.seasonality_table.deleteLater()
        self.seasonality_table = new_table
        chart = render_horizontal_bar_chart_bytes(title, rows, label_key, series)
        self.seasonality_chart_image.set_source_pixmap(pixmap_from_png(chart))
        self._seasonality_png_bytes = chart
        self.seasonality_chart_scroll.show()
        self.seasonality_splitter.setSizes([600, 300])
        self._schedule_default_chart_ratio(self.seasonality_splitter)
        self._page_changed()

    def _heatmap_rows_for(self, selected_key: str) -> list[dict[str, Any]]:
        """The one retained shared heatmap result for the current selection.

        Exactly one shared-engine call per (loaded snapshot, cutoff,
        selection): the grid is cached and reused by the embedded chart,
        the table, Open Chart, export and drilldown, so none of those ever
        recompute a full grid. The cache is invalidated on every data
        clear or publish, so it never spans two loaded snapshots.
        """
        context = self.data["seasonality_context"]
        cache_key = (id(context["snapshot"]), context["cutoff"], selected_key)
        if self._heatmap_cache_key != cache_key:
            rows, _maximum = heatmap_rows(
                context["snapshot"],
                date.fromisoformat(context["cutoff"]),
                selected_key,
                compat=desktop_heatmap_compatibility(),
            )
            self._heatmap_cache_key = cache_key
            self._heatmap_rows = list(rows)
        return self._heatmap_rows

    def _render_heatmap(self) -> None:
        if not self.data:
            return
        current_key = self.heatmap_selector.currentData()
        self.heatmap_selector.blockSignals(True)
        self.heatmap_selector.clear()
        for option in self.data["heatmap_options"]:
            self.heatmap_selector.addItem(option["label"], option["key"])
        selected_index = self.heatmap_selector.findData(current_key)
        self.heatmap_selector.setCurrentIndex(max(0, selected_index))
        self.heatmap_selector.blockSignals(False)
        self._render_heatmap_result()

    def _render_heatmap_result(self, *_args) -> None:
        if not self.data:
            return
        selected_key = str(self.heatmap_selector.currentData() or "all-used")
        if selected_key not in [option["key"] for option in self.data["heatmap_options"]]:
            # The loaded year lacks the previously selected option: use
            # all-used so no stale grid or drilldown survives the load.
            selected_key = "all-used"
        rows = self._heatmap_rows_for(selected_key)
        title = self.heatmap_selector.currentText()
        option = next(item for item in self.data["heatmap_options"] if item["key"] == selected_key)
        activity = "used" if option["direction"] == "used" else "earned"
        monthly = str(self.heatmap_view_selector.currentData() or "year") == "month"
        if monthly:
            self.heatmap_description.setText(
                f"Each day cell represents hours {activity} on that date in separate monthly calendars; "
                "darker cells contain more hours."
            )
            data = render_monthly_heatmap_bytes(f"{title} Heatmap — {self.data['year']}", rows)
        else:
            self.heatmap_description.setText(
                f"Each cell represents hours {activity} on that date. Darker cells contain more hours."
            )
            data = render_heatmap_bytes(f"{title} Heatmap — {self.data['year']}", rows)
        self.heatmap_image.set_source_pixmap(pixmap_from_png(data))
        self._heatmap_png_bytes = data
        self._schedule_default_chart_ratio(self.heatmap_splitter)
        table_rows = self._nonzero_heatmap_rows(rows)
        new_table = table_widget(table_rows, HEATMAP_COLUMNS)
        new_table.cellDoubleClicked.connect(self._heatmap_drilldown)
        parent = self.heatmap_table.parentWidget()
        if isinstance(parent, QSplitter):
            index = parent.indexOf(self.heatmap_table)
            self.heatmap_table.setParent(None)
            parent.insertWidget(index, new_table)
        elif parent and parent.layout():
            parent.layout().replaceWidget(self.heatmap_table, new_table)
        self.heatmap_table.deleteLater()
        self.heatmap_table = new_table

    def _year_changed(self) -> None:
        selected = self.year_combo.currentData()
        if selected is None or int(selected) == self.year:
            return
        self.year = int(selected)
        self.comparer.set_source(self.backend, self.data_dir, self.year)
        # CORE-001: clear the prior year's headline the moment the
        # selection changes, whatever page is showing.
        self._clear_for_year_change()
        if self.pages.currentWidget() is self.comparer:
            # The comparer page drives its own content: reload it now (its
            # pre-existing behavior) and defer the analytics read for the
            # new year until the user returns to the Analytics pages, so a
            # blank or stale Summary can never survive the switch.
            self._summary_load_deferred = True
            self.comparer.load_source()
            return
        self._summary_load_deferred = False
        self._start_load(self.year)

    def _clear_for_year_change(self) -> None:
        """Drop the prior year's data so its headline cannot show under the
        newly selected year while the matching result is still pending, and
        invalidate any in-flight load so its late response can never
        republish the old year's numbers."""
        self._load_generation += 1
        # The pending queue belongs to the superseded selection: a later
        # switch must not resume it (a cross-tab change with no new load
        # would otherwise launch the abandoned year's request).
        self._pending_year = None
        self.data = None
        # I217-IR-01: the retained heatmap result belongs to the cleared
        # year. Invalidate it now so no stale grid or drilldown can survive
        # until the new year's load publishes - even if the allocator later
        # reuses the old snapshot's id for the replacement snapshot.
        self._heatmap_cache_key = None
        self._default_notice_text = "No data loaded yet."
        self.notice_label.setText(self._default_notice_text)
        self.summary_table = self._replace_table(self.summary_table, [], SUMMARY_COLUMNS)
        self.warning_table = self._replace_table(self.warning_table, [], WARNING_COLUMNS)

    @Slot(object)
    def _analytics_source_loaded(self, snapshot) -> None:
        available = snapshot.get("planning_available_years", [self.year])
        self.year_combo.blockSignals(True)
        self.year_combo.clear()
        for year in sorted(set(available)):
            self.year_combo.addItem(str(year), year)
        self.year_combo.setCurrentIndex(max(0, self.year_combo.findData(self.year)))
        self.year_combo.blockSignals(False)

    def _page_changed(self, _index: int = -1) -> None:
        if self.pages.currentWidget() is self.comparer:
            self.open_chart_button.setEnabled(True)
            self.notice_label.setText(
                "Cumulative Usage: effective used hours for the selected leave categories across the whole leave year. Leave records are never modified."
            )
            self.comparer.set_source(self.backend, self.data_dir, self.year)
            self.comparer.activate()
            return
        # Returning to the Analytics pages: a year switch made on the
        # comparer page deferred the analytics read — start it now so the
        # Summary loads fresh for the selected year instead of staying
        # blank or stale.
        if self._summary_load_deferred:
            self._summary_load_deferred = False
            self._start_load(self.year)
        page = self.pages.currentIndex()
        self.open_chart_button.setEnabled(page != 0)
        if page == 2:
            self._schedule_default_chart_ratio(self.heatmap_splitter)
        self.notice_label.setText(
            "Seasonality shows recorded hours through the cutoff and future dated entries; unresolved statuses do not confirm attendance."
            if page == 1 and self._seasonality_result
            else self._default_notice_text
        )

    def open_chart(self) -> None:
        if self.pages.currentWidget() is self.comparer:
            self.comparer.open_chart()
            return
        if not self.data:
            return
        page = self.pages.currentIndex()
        if page == 1:
            rows, columns, title = self._seasonality_rows, self._seasonality_columns, self._seasonality_title
        elif page == 2:
            selected_key = str(self.heatmap_selector.currentData() or "all-used")
            rows = self._heatmap_rows_for(selected_key)
            columns = HEATMAP_COLUMNS
            monthly = str(self.heatmap_view_selector.currentData() or "year") == "month"
            layout = "Monthly Calendars" if monthly else "Heatmap"
            title = f"{self.heatmap_selector.currentText()} {layout} — {self.data['year']}"
            pixmap = self.heatmap_image.source_pixmap()
            rows = self._nonzero_heatmap_rows(rows)
            suffix = "monthly-heatmap" if monthly else "heatmap"
            self._show_chart(
                title, pixmap, rows, columns, f"{selected_key}-{suffix}", png_bytes=self._heatmap_png_bytes
            )
            return
        else:
            return
        pixmap = self.seasonality_chart_image.source_pixmap()
        png_bytes = self._seasonality_png_bytes
        self._show_chart(title, pixmap, rows, columns, title.lower().replace(" ", "-"), png_bytes=png_bytes)

    def _show_chart(
        self,
        title: str,
        pixmap: QPixmap,
        rows: list[dict[str, Any]],
        columns: list[tuple[str, str]],
        slug: str,
        *,
        png_bytes: bytes | None = None,
    ) -> None:
        clean_slug = re.sub(r"[^a-z0-9]+", "-", slug.lower()).strip("-")
        base_name = f"use-or-lose-{clean_slug}-{self.data['year'] if self.data else self.year}"
        data_dir = get_default_data_dir(Path(self.data_dir).expanduser() if self.data_dir else None)
        window = AnalyticsChartWindow(
            title,
            pixmap,
            rows,
            columns,
            self.pdf_folder,
            base_name,
            export_target=lambda path: export_file(path, data_dir),
            png_bytes=png_bytes,
        )
        self._chart_windows.append(window)
        window.destroyed.connect(lambda: self._chart_windows.remove(window) if window in self._chart_windows else None)
        window.show()

    def _seasonality_drilldown(self, row_index: int, _column: int) -> None:
        if not self.data:
            return
        if self._seasonality_result is not None:
            index = self._source_row_index(self.seasonality_table, row_index)
            if 0 <= index < len(self._seasonality_result["bucket_transactions"]):
                TransactionDialog(self._seasonality_result["bucket_transactions"][index], self).exec()
            return
        name = self.seasonality_selector.currentText()
        path, _columns, _label, _series = SEASONALITY_VIEWS[name]
        rows = list(_payload_value(self.data, path))
        row_index = self._source_row_index(self.seasonality_table, row_index)
        if not 0 <= row_index < len(rows):
            return
        selected = rows[row_index]
        transactions = self.data["transactions"]
        if name in {"Leave Used by Month", "Overtime Worked by Month", "Net Leave Accumulation by Month"}:
            key = selected.get("month_key", "")
            transactions = [row for row in transactions if str(row["date"]).startswith(str(key))]
        elif name == "Leave Used by Day of Week":
            transactions = [
                row for row in transactions if datetime.fromisoformat(row["date"]).strftime("%A") == selected["weekday"]
            ]
        elif name == "Leave Used by Pay Period":
            transactions = [
                row for row in transactions if selected["start_date"] <= row["date"] <= selected["end_date"]
            ]
        TransactionDialog(transactions, self).exec()

    def _heatmap_drilldown(self, row_index: int, _column: int) -> None:
        if not self.data:
            return
        selected_key = str(self.heatmap_selector.currentData() or "all-used")
        table_rows = self._nonzero_heatmap_rows(self._heatmap_rows_for(selected_key))
        row_index = self._source_row_index(self.heatmap_table, row_index)
        if not 0 <= row_index < len(table_rows):
            return
        selected_date = table_rows[row_index]["date"]
        option = next(
            (item for item in self.data["heatmap_options"] if item["key"] == selected_key),
            {"category": "all", "direction": "used"},
        )
        rows = [
            row
            for row in self.data["transactions"]
            if row["date"] == selected_date
            and row["direction"] == option["direction"]
            and (option["category"] == "all" or row["category"] == option["category"])
        ]
        TransactionDialog(rows, self).exec()

    @staticmethod
    def _nonzero_heatmap_rows(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
        return [row for row in rows if abs(float(row.get("full_day_total") or 0)) > 1e-9]

    @staticmethod
    def _source_row_index(table: QTableWidget, displayed_row: int) -> int:
        item = table.item(displayed_row, 0)
        source_index = item.data(Qt.UserRole + 1) if item else None
        return int(source_index) if isinstance(source_index, int) else displayed_row

    def closeEvent(self, event) -> None:
        self._closing = True
        # A pending replacement is moot once the window is closing: never
        # start a worker after close.
        self._pending_year = None
        self._summary_load_deferred = False
        self.comparer.shutdown()
        if self._load_thread and self._load_thread.isRunning():
            # Hide promptly, retain the worker's owner, then close after its
            # bounded backend read completes. No running QThread is destroyed.
            self.hide()
            event.ignore()
            self._load_thread.requestInterruption()
            self._load_thread.quit()
            self._load_thread.finished.connect(self._finish_close)
            return
        super().closeEvent(event)

    @Slot()
    def _finish_close(self) -> None:
        self._load_thread = None
        self._loader = None
        self.close()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Read-only Use or Lose seasonality analytics.",
        epilog=HELP_EPILOG,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--backend", help="Path to the useorlose executable")
    parser.add_argument("--data-dir")
    parser.add_argument("--year", type=int)
    parser.add_argument("--font-size", type=int, default=10)
    parser.add_argument("--pdf-folder", default="")
    parser.add_argument(
        "--view",
        choices=["analytics", "planning", "comparison"],
        default="analytics",
        help="Initial view; planning opens the standalone What-if Planner window.",
    )
    parser.add_argument("--smoke-test", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    backend = Path(args.backend) if args.backend else Path("useorlose")
    year = args.year or datetime.now().year
    app = QApplication.instance() or QApplication(sys.argv)
    if args.smoke_test and sys.platform.startswith("win"):
        # Offscreen Qt uses FreeType on Windows, so register real system fonts
        # for installed-bundle rendering rather than accepting box glyphs.
        for filename in ("arial.ttf", "arialbd.ttf"):
            assert (
                QFontDatabase.addApplicationFont(str(Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts" / filename))
                >= 0
            )
    try:
        selected = select_store(Path(args.data_dir).expanduser() if args.data_dir else None, smoke=args.smoke_test)
    except OSError as exc:
        QMessageBox.critical(None, "Use or Lose Data Directory", str(exc))
        return 1
    data_dir = str(selected.path)
    if args.view == "planning":
        if args.smoke_test:
            return _smoke_planning(app, backend, data_dir, year, args.font_size)
        window = PlanningWindow("what-if", backend, data_dir, year, args.font_size)
        window.show()
        return app.exec()
    window = AnalyticsWindow(
        backend,
        data_dir,
        year,
        args.font_size,
        args.pdf_folder,
        auto_load=not args.smoke_test,
        initial_view=args.view if not args.smoke_test else "analytics",
    )
    if args.smoke_test:
        return _smoke_analytics(app, window, backend, data_dir, year, args.font_size)
    window.show()
    return app.exec()


def _await(app, predicate, message):
    deadline = time.monotonic() + 120
    while not predicate():
        app.processEvents()
        if time.monotonic() >= deadline:
            raise RuntimeError(message)
        QThread.msleep(5)


def _smoke_analytics(app, window, backend, data_dir, year, font_size):
    # Installed-bundle QA: use the real sibling CLI and render the existing
    # Seasonality page without writing any ledger or creating another app.
    window.set_data(load_analytics_data(backend, data_dir, year))
    window.pages.setCurrentIndex(1)
    assert len(window.seasonality_page.findChildren(QComboBox)) == 2
    assert window.leave_type_selector.currentData() == "all-used"
    for key in ("comp:earned", "comp:used"):
        index = window.leave_type_selector.findData(key)
        assert index >= 0
        window.leave_type_selector.setCurrentIndex(index)
        for name in SEASONALITY_GROUPINGS:
            window.seasonality_selector.setCurrentText(name)
            assert window._seasonality_result["selection"]["key"] == key
            assert not window.seasonality_chart_image.source_pixmap().isNull()
    window.pages.setCurrentIndex(2)
    year_height = window.heatmap_image.source_pixmap().height()
    assert year_height > 0
    window.heatmap_view_selector.setCurrentIndex(window.heatmap_view_selector.findData("month"))
    assert not window.heatmap_image.source_pixmap().isNull()
    assert window.heatmap_image.source_pixmap().height() > year_height
    window.heatmap_view_selector.setCurrentIndex(window.heatmap_view_selector.findData("year"))
    # Check that the packaged runtime can stage and publish a real graphic.
    with TemporaryDirectory() as directory:
        report = Path(directory) / "heatmap.png"
        with export_file(report, data_dir) as staged:
            assert window.heatmap_image.source_pixmap().save(str(staged), "PNG")
        assert not QPixmap(str(report)).isNull()
    assert window.heatmap_image.source_pixmap().height() == year_height
    window.pages.setCurrentWidget(window.comparer)
    _await(app, lambda: window.comparer.result is not None, window.comparer.status_label.text())
    assert not window.comparer.chart_image.source_pixmap().isNull()
    assert window.comparer.result.parameters.categories == ("annual",)
    assert window.comparer.result.points
    window.show()
    app.processEvents()
    window.close()
    _smoke_planning(app, backend, data_dir, year, font_size)
    return 0


def _smoke_planning(app, backend, data_dir, year, font_size):
    window = PlanningWindow("what-if", backend, data_dir, year, font_size)
    _await(
        app,
        lambda: window.widget.session is not None and window.widget.session.result is not None,
        window.widget.status_label.text(),
    )
    assert not window.widget.chart_image.source_pixmap().isNull()
    definition = window.widget.session.definition
    if definition.cutoff < definition.horizon:
        window.widget.add_tentative()
        window.widget.recalculate()
        _await(app, lambda: window.widget.session.result is not None, window.widget.status_label.text())
        assert any(event.timing == "Tentative" for event in window.widget.session.result.events)
        window.widget.reset_scenario()
        window.widget.recalculate()
        _await(app, lambda: window.widget.session.result is not None, window.widget.status_label.text())
        assert all(row.baseline == row.scenario for row in window.widget.session.result.categories)
    window.show()
    app.processEvents()
    window.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
