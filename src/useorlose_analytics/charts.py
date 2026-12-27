"""Create sortable analytics tables and shared-renderer chart graphics."""

from __future__ import annotations

import tempfile
from decimal import Decimal
from pathlib import Path
from typing import Any

from PySide6.QtCore import QEvent, QPointF, Qt
from PySide6.QtGui import QAction, QColor, QFont, QFontMetrics, QPainter, QPen, QPixmap, QResizeEvent
from PySide6.QtWidgets import (
    QFileDialog,
    QHeaderView,
    QLabel,
    QMainWindow,
    QMessageBox,
    QScrollArea,
    QSizePolicy,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
)

from useorlose.chart_style import BACKGROUND, BLUE, BORDER, GRID_MAJOR, RED, TEXT
from useorlose.exporting import export_file, print_file_to_os
from useorlose.render.analytics import render_cumulative_png, render_heatmap_png, render_horizontal_bars_png
from useorlose.report_format import format_hours_compact

SERIES_COLORS = [BLUE, "#82A9D1", RED, "#D99694", "#8064A2", "#4BACC6"]
WIDTH = 1610
HEIGHT = 1000
HORIZONTAL_HEIGHT = 700
AXIS_FONT_SIZE = 10
NUMERIC_KEYS = {
    "value",
    "hours",
    "through_today",
    "future_scheduled",
    "full_leave_year",
    "full_day_total",
    "earned_or_added",
    "decreased",
    "used",
    "worked",
    "earned",
    "paid_out",
    "forfeited",
    "expired",
    "other",
    "net_change",
    "leave_hours",
    "percentage",
    "original",
    "remaining_today",
    "projected_remaining",
    "age",
    "matured_lots",
    "earned_hours",
    "used_before_expiration",
    "percentage_consumed",
    "overtime_worked",
    "comp_earned",
    "credit_earned",
    "combined_additional_work",
    "pay_period",
}


class SortableTableItem(QTableWidgetItem):
    """Sort numeric table cells by their stored value instead of display text."""

    def __lt__(self, other: QTableWidgetItem) -> bool:
        own_value = self.data(Qt.UserRole)
        other_value = other.data(Qt.UserRole)
        if isinstance(own_value, (int, float)) and isinstance(other_value, (int, float)):
            return float(own_value) < float(other_value)
        # Calling Qt's virtual operator from this Python override can dispatch
        # back into __lt__ recursively when sorting text cells (native crash).
        return self.text() < other.text()


class ResponsivePixmapLabel(QLabel):
    """Display one source pixmap fitted to the label without losing export quality."""

    def __init__(self, text: str = "") -> None:
        super().__init__(text)
        self._source_pixmap = QPixmap()
        self.setAlignment(Qt.AlignCenter)
        self.setMinimumSize(1, 1)
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Ignored)

    def set_source_pixmap(self, pixmap: QPixmap) -> None:
        self._source_pixmap = QPixmap(pixmap)
        self._fit_pixmap()

    def source_pixmap(self) -> QPixmap:
        return QPixmap(self._source_pixmap)

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self._fit_pixmap()

    def _fit_pixmap(self) -> None:
        if self._source_pixmap.isNull():
            return
        target = self.contentsRect().size()
        if target.width() < 2 or target.height() < 2:
            return
        super().setPixmap(self._source_pixmap.scaled(target, Qt.KeepAspectRatio, Qt.SmoothTransformation))


def _display(value: Any) -> str:
    if value is None:
        return "N/A"
    if isinstance(value, (int, float, Decimal)):
        # D4 (#183): hour text rounds to hundredths, ties away from zero,
        # with insignificant trailing zeros trimmed (never tenths). Decimal
        # inputs (the net view's exact Other projection) are formatted from
        # the exact value, never through a float round-trip.
        return format_hours_compact(value)
    return str(value)


def pixmap_from_png(data: bytes) -> QPixmap:
    """Load shared-renderer PNG bytes into a QPixmap for display."""
    pixmap = QPixmap()
    pixmap.loadFromData(data)
    return pixmap


def _preferred_width(key: str, columns: list[tuple[str, str]], column_index: int) -> int:
    if key == "month":
        return 180
    if columns and columns[0][0] == "month" and column_index in {1, 2}:
        return 180
    if key in NUMERIC_KEYS:
        return 125
    if key in {"metric", "description", "message", "basis"}:
        return 280
    if key in {"date", "start_date", "end_date", "earned_date", "expiration", "period_or_date"}:
        return 145
    if key in {"category", "direction", "status", "timing", "source"}:
        return 145
    return 115


class _AnalyticsTable(QTableWidget):
    """Data table that re-fits column widths when its realized font changes.

    table_widget sizes columns at construction time, but the owning window can
    apply a larger font later and this widget inherits it. Re-measuring at
    first show and on every font change keeps each column wide enough for the
    text it actually renders, without shrinking columns below their role-based
    preferred widths.
    """

    def __init__(self, rows: list[dict[str, Any]], columns: list[tuple[str, str]]) -> None:
        super().__init__(len(rows), len(columns))
        self._fit_columns = columns
        self._shown_once = False

    def _refit(self) -> None:
        self.resizeColumnsToContents()
        font_metrics = QFontMetrics(self.horizontalHeader().font())
        for column_index, (key, label) in enumerate(self._fit_columns):
            current = self.columnWidth(column_index)
            preferred = _preferred_width(key, self._fit_columns, column_index)
            header_width = font_metrics.horizontalAdvance(label) + 64
            self.setColumnWidth(column_index, max(current, preferred, header_width))

    def showEvent(self, event) -> None:
        super().showEvent(event)
        if not self._shown_once:
            self._shown_once = True
            self._refit()

    def changeEvent(self, event) -> None:
        super().changeEvent(event)
        if event.type() == QEvent.FontChange:
            self._refit()


def table_widget(rows: list[dict[str, Any]], columns: list[tuple[str, str]]) -> QTableWidget:
    """Build a read-only, sortable table from row dictionaries and column keys."""
    table = _AnalyticsTable(rows, columns)
    table.setMinimumHeight(1)
    table.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Ignored)
    table.setHorizontalHeaderLabels([label for _key, label in columns])
    for column_index, (key, _label) in enumerate(columns):
        header = table.horizontalHeaderItem(column_index)
        if header is not None:
            header.setTextAlignment(
                Qt.AlignRight | Qt.AlignVCenter if key in NUMERIC_KEYS else Qt.AlignLeft | Qt.AlignVCenter
            )
    table.setSortingEnabled(False)
    for row_index, row in enumerate(rows):
        for column_index, (key, _label) in enumerate(columns):
            value = row.get(key)
            item = SortableTableItem(
                f"{value:.8g}"
                if key in {"rate", "average_hours_per_period"} and isinstance(value, float)
                else _display(value)
            )
            if key == "average_hours_per_period" and value is not None:
                item.setToolTip(f"Unrounded required hours / usable pay periods: {value!r}.")
            if isinstance(value, (int, float, Decimal)) and not isinstance(value, bool):
                # The displayed text comes from _display (D4 from the exact
                # Decimal for the net view's Other); the sort role stays the
                # nearest float so numeric sorting never compares text.
                item.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
                item.setData(Qt.UserRole, float(value))
            else:
                item.setTextAlignment(
                    Qt.AlignRight | Qt.AlignVCenter if key in NUMERIC_KEYS else Qt.AlignLeft | Qt.AlignVCenter
                )
            item.setFlags(item.flags() & ~Qt.ItemIsEditable)
            item.setData(Qt.UserRole + 1, row_index)
            table.setItem(row_index, column_index, item)
    table.resizeColumnsToContents()
    table.horizontalHeader().setSectionResizeMode(QHeaderView.Interactive)
    table._refit()
    table.horizontalHeader().sectionClicked.connect(lambda section, current=table: _enable_sorting(current, section))
    table.setAlternatingRowColors(True)
    return table


def _enable_sorting(table: QTableWidget, section: int) -> None:
    if table.isSortingEnabled():
        return
    table.setSortingEnabled(True)
    table.sortItems(section, Qt.AscendingOrder)


def render_bar_chart(
    title: str,
    rows: list[dict[str, Any]],
    label_key: str,
    series: list[tuple[str, str]],
) -> QPixmap:
    """Render grouped vertical bars into an export-quality Qt pixmap."""
    pixmap = QPixmap(WIDTH, HEIGHT)
    pixmap.fill(QColor(BACKGROUND))
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.Antialiasing)
    try:
        painter.setPen(QColor(TEXT))
        title_font = QFont(painter.font())
        title_font.setPointSize(24)
        title_font.setBold(True)
        painter.setFont(title_font)
        painter.drawText(60, 35, WIDTH - 120, 55, Qt.AlignCenter, title)

        axis_font = QFont(painter.font())
        axis_font.setPointSize(AXIS_FONT_SIZE)
        axis_font.setBold(False)
        painter.setFont(axis_font)

        left, top, right, bottom = 110, 150, WIDTH - 55, HEIGHT - 145
        values = [float(row.get(key) or 0) for row in rows for key, _label in series]
        minimum = min([0.0, *values])
        maximum = max([0.0, *values])
        if abs(maximum - minimum) < 1e-9:
            maximum = 1.0
        padding = (maximum - minimum) * 0.1
        minimum -= padding if minimum < 0 else 0
        maximum += padding

        painter.setPen(QPen(QColor(GRID_MAJOR), 1))
        for tick in range(6):
            y = top + (bottom - top) * tick / 5
            painter.drawLine(left, int(y), right, int(y))
            value = maximum - (maximum - minimum) * tick / 5
            painter.setPen(QColor(TEXT))
            painter.drawText(10, int(y) - 10, 90, 20, Qt.AlignRight | Qt.AlignVCenter, _display(value))
            painter.setPen(QPen(QColor(GRID_MAJOR), 1))

        zero_y = bottom - (0 - minimum) / (maximum - minimum) * (bottom - top)
        painter.setPen(QPen(QColor(BORDER), 2))
        painter.drawLine(left, int(zero_y), right, int(zero_y))
        painter.drawRect(left, top, right - left, bottom - top)

        count = max(1, len(rows))
        group_width = (right - left) / count
        bar_width = max(3.0, min(48.0, group_width * 0.72 / max(1, len(series))))
        for row_index, row in enumerate(rows):
            center = left + group_width * (row_index + 0.5)
            for series_index, (key, _label) in enumerate(series):
                value = float(row.get(key) or 0)
                value_y = bottom - (value - minimum) / (maximum - minimum) * (bottom - top)
                x = center + (series_index - (len(series) - 1) / 2) * bar_width - bar_width / 2
                y = min(zero_y, value_y)
                height = max(1.0, abs(zero_y - value_y))
                painter.fillRect(
                    int(x),
                    int(y),
                    max(1, int(bar_width - 2)),
                    int(height),
                    QColor(SERIES_COLORS[series_index % len(SERIES_COLORS)]),
                )
            label = str(row.get(label_key, ""))
            painter.save()
            painter.translate(int(center), bottom + 12)
            painter.rotate(-45 if count > 8 else 0)
            painter.setPen(QColor(TEXT))
            painter.drawText(-65, 0, 130, 55, Qt.AlignHCenter | Qt.AlignTop, label)
            painter.restore()

        legend_x = left
        for series_index, (_key, label) in enumerate(series):
            painter.fillRect(legend_x, 105, 22, 16, QColor(SERIES_COLORS[series_index % len(SERIES_COLORS)]))
            painter.setPen(QColor(TEXT))
            painter.drawText(legend_x + 29, 98, 210, 30, Qt.AlignLeft | Qt.AlignVCenter, label)
            legend_x += 245
    finally:
        painter.end()
    return pixmap


def render_horizontal_bar_chart_bytes(
    title: str,
    rows: list[dict[str, Any]],
    label_key: str,
    series: list[tuple[str, str]],
    *,
    height: int = HORIZONTAL_HEIGHT,
) -> bytes:
    """Render grouped horizontal bars into shared-renderer PNG bytes."""
    return render_horizontal_bars_png(title, rows, label_key, series, height=height)


def render_horizontal_bar_chart(
    title: str,
    rows: list[dict[str, Any]],
    label_key: str,
    series: list[tuple[str, str]],
    *,
    height: int = HORIZONTAL_HEIGHT,
) -> QPixmap:
    """Render grouped horizontal bars into a full-quality chart image."""
    return pixmap_from_png(render_horizontal_bar_chart_bytes(title, rows, label_key, series, height=height))


def render_heatmap_bytes(title: str, rows: list[dict[str, Any]]) -> bytes:
    """Render daily leave totals as shared-renderer year-heatmap bytes."""
    return render_heatmap_png(title, rows, view="year")


def render_heatmap(title: str, rows: list[dict[str, Any]]) -> QPixmap:
    """Render daily leave totals as a week-column calendar heatmap."""
    return pixmap_from_png(render_heatmap_bytes(title, rows))


def render_monthly_heatmap_bytes(title: str, rows: list[dict[str, Any]]) -> bytes:
    """Render the leave year as shared-renderer monthly-calendar heatmap bytes."""
    return render_heatmap_png(title, rows, view="month")


def render_monthly_heatmap(title: str, rows: list[dict[str, Any]]) -> QPixmap:
    """Render the leave year as separate monthly calendar heatmaps."""
    return pixmap_from_png(render_monthly_heatmap_bytes(title, rows))


def render_planning_chart(
    title: str,
    rows: list[dict],
    events: list[dict],
    reserve: float | None,
    cutoff: str,
    horizon: str,
    *,
    series=None,
    caption=None,
    value_basis="Daily closing balances",
    origin_label="Cutoff (closing)",
) -> QPixmap:
    """Render only supplied daily closing values; no accounting is recalculated."""
    series = series or (
        ("baseline", "Scheduled baseline", BLUE, Qt.DashLine, 135),
        ("scenario", "What-if scenario", RED, Qt.SolidLine, 500),
    )
    height = 520
    pixmap = QPixmap(WIDTH, height)
    pixmap.fill(QColor(BACKGROUND))
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.Antialiasing)
    try:
        font = QFont(painter.font())
        font.setPointSize(22)
        font.setBold(True)
        painter.setFont(font)
        painter.setPen(QColor(TEXT))
        painter.drawText(
            45, 25, WIDTH - 90, 55, Qt.AlignCenter, QFontMetrics(font).elidedText(title, Qt.ElideRight, WIDTH - 100)
        )
        font.setPointSize(14)
        font.setBold(False)
        painter.setFont(font)
        painter.drawText(
            45,
            85,
            WIDTH - 90,
            30,
            Qt.AlignCenter,
            f"Cutoff {cutoff} | Horizon {horizon} | Hours | {value_basis}",
        )
        left, top, right, bottom = 135, 185, WIDTH - 65, height - 130
        values = [float(row[key]) for row in rows for key, *_ in series if row.get(key) is not None]
        if reserve is not None:
            values.append(reserve)
        low, high = min([0.0, *values]), max([0.0, *values])
        span = max(1.0, high - low)
        low -= span * 0.08
        high += span * 0.08

        def x(index):
            return left + (right - left) * index / max(1, len(rows) - 1)

        def y(value):
            return bottom - (float(value) - low) / (high - low) * (bottom - top)

        for tick in range(6):
            value = high - (high - low) * tick / 5
            yy = y(value)
            painter.setPen(QPen(QColor(GRID_MAJOR), 1))
            painter.drawLine(QPointF(left, yy), QPointF(right, yy))
            painter.setPen(QColor(TEXT))
            painter.drawText(10, round(yy) - 12, 110, 24, Qt.AlignRight | Qt.AlignVCenter, _display(value))
        painter.setPen(QPen(QColor(BORDER), 2))
        painter.drawRect(left, top, right - left, bottom - top)
        for index in sorted({round(index * max(0, len(rows) - 1) / 5) for index in range(6)}):
            if rows:
                painter.drawText(round(x(index)) - 85, bottom + 16, 170, 30, Qt.AlignCenter, rows[index]["date"])
        if reserve is not None:
            painter.setPen(QPen(QColor(TEXT), 2, Qt.DashDotLine))
            painter.drawLine(QPointF(left, y(reserve)), QPointF(right, y(reserve)))
            painter.drawText(left + 8, round(y(reserve)) - 26, 320, 24, Qt.AlignLeft, f"Reserve: {_display(reserve)} h")
        painter.setPen(QPen(QColor(TEXT), 2, Qt.DotLine))
        painter.drawLine(left + 1, top, left + 1, bottom)
        painter.drawText(left + 8, bottom - 28, 220, 24, Qt.AlignLeft, origin_label)
        for key, label, color, style, legend_x in series:
            painter.setPen(QPen(QColor(color), 3, style))
            painter.drawLine(legend_x, 145, legend_x + 50, 145)
            painter.drawText(legend_x + 65, 132, 290, 30, Qt.AlignLeft | Qt.AlignVCenter, label)
            previous = None
            for index, row in enumerate(rows):
                if row.get(key) is None:
                    previous = None
                    continue
                point = QPointF(x(index), y(row[key]))
                if previous is not None:
                    painter.drawLine(previous, point)
                if len(rows) == 1:
                    painter.drawEllipse(point, 4, 4)
                previous = point
        points = {row["date"]: (index, row) for index, row in enumerate(rows)}
        markers = set()
        for event in events:
            if event.get("direction") != "used" or event.get("date") not in points:
                continue
            tentative = event.get("timing") == "Tentative"
            if not tentative and not (event.get("branch") == "baseline" and event.get("timing") == "Scheduled"):
                continue
            index, row = points[event["date"]]
            key = "scenario" if tentative else "baseline"
            if row.get(key) is None or (event["date"], key) in markers:
                continue
            markers.add((event["date"], key))
            painter.setPen(QPen(QColor(RED if tentative else BLUE), 2))
            painter.setBrush(QColor(BACKGROUND))
            xx, yy = x(index), y(row[key])
            if tentative:
                painter.drawRect(round(xx) - 5, round(yy) - 5, 10, 10)
            else:
                painter.drawEllipse(QPointF(xx, yy), 6, 6)
        painter.setPen(QColor(TEXT))
        painter.drawText(
            80,
            height - 70,
            WIDTH - 160,
            55,
            Qt.AlignCenter | Qt.TextWordWrap,
            caption or "Circles: scheduled absence. Squares: tentative absence. Same-day rows share a closing balance.",
        )
        if not any(row.get(key) is not None for row in rows for key, *_ in series):
            painter.drawText(
                left + 40,
                top + 80,
                right - left - 80,
                100,
                Qt.AlignCenter | Qt.TextWordWrap,
                "N/A: exact balances are unavailable. Review the warnings and source context.",
            )
    finally:
        painter.end()
    return pixmap


def render_cumulative_usage_bytes(result) -> bytes:
    """Render the exact cumulative used-hours curve as shared-renderer bytes."""
    title = "Cumulative Usage — " + ", ".join(result.parameters.categories)
    return render_cumulative_png(title, result.summary, result.points)


def render_cumulative_usage(result) -> QPixmap:
    """Draw the exact cumulative used-hours curve for one leave year."""
    return pixmap_from_png(render_cumulative_usage_bytes(result))


class ChartPreviewWindow(QMainWindow):
    """Show one analytic as both a graphic and its supporting data table."""

    def __init__(
        self,
        title: str,
        pixmap: QPixmap,
        rows: list[dict[str, Any]],
        columns: list[tuple[str, str]],
    ) -> None:
        super().__init__()
        self.setAttribute(Qt.WA_DeleteOnClose, True)
        self.setWindowTitle(title)
        self.resize(1200, 860)
        tabs = QTabWidget()
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        self.image_label = ResponsivePixmapLabel()
        self.image_label.set_source_pixmap(pixmap)
        scroll.setWidget(self.image_label)
        self.scroll_area = scroll
        tabs.addTab(scroll, "Graphic")
        tabs.addTab(table_widget(rows, columns), "Data Table")
        self.setCentralWidget(tabs)


class AnalyticsChartWindow(ChartPreviewWindow):
    """Show supporting data and provide graphic export and printing."""

    def __init__(
        self,
        title: str,
        pixmap: QPixmap,
        rows: list[dict[str, Any]],
        columns: list[tuple[str, str]],
        default_folder: str = "",
        base_name: str = "useorlose-analytics",
        export_target=None,
        *,
        png_bytes: bytes | None = None,
    ) -> None:
        super().__init__(title, pixmap, rows, columns)
        self._pixmap = pixmap
        self._png_bytes = png_bytes
        self._default_folder = Path(default_folder).expanduser() if default_folder else Path()
        self._base_name = base_name
        self._export_target = export_target

        file_menu = self.menuBar().addMenu("File")
        for label, callback in (
            ("Save Graphic as PNG...", self.save_png),
            ("Print...", self.print_chart),
        ):
            action = QAction(label, self)
            action.triggered.connect(callback)
            file_menu.addAction(action)
        file_menu.addSeparator()
        close_action = QAction("Close", self)
        close_action.triggered.connect(self.close)
        file_menu.addAction(close_action)

    def _default_path(self, suffix: str) -> str:
        filename = f"{self._base_name}.{suffix}"
        return str(self._default_folder / filename) if str(self._default_folder) not in {"", "."} else filename

    def save_png(self) -> None:
        path, _filter = QFileDialog.getSaveFileName(
            self, "Save Graphic as PNG", self._default_path("png"), "PNG files (*.png)"
        )
        if not path:
            return
        data = self._png_bytes
        if data is None:
            QMessageBox.warning(self, "Save Graphic", "This chart has no shared renderer output to save.")
            return
        try:
            with self._export_target(path) if self._export_target else export_file(path) as destination:
                destination.write_bytes(data)
        except (OSError, ValueError) as exc:
            QMessageBox.warning(self, "Save Graphic", str(exc))

    def print_chart(self) -> None:
        data = self._png_bytes
        if data is None:
            QMessageBox.warning(self, "Print Graphic", "This chart has no shared renderer output to print.")
            return
        with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as handle:
            handle.write(data)
            path = Path(handle.name)
        try:
            print_file_to_os(path)
        except OSError as exc:
            QMessageBox.warning(self, "Print Graphic", f"Could not send the chart to the printer: {exc}")
        finally:
            path.unlink(missing_ok=True)
