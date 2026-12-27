"""Build the calendar window, editing dialogs, menus, and backend workflows."""

from __future__ import annotations

import calendar
import html
import subprocess
import tempfile
import webbrowser
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

from PySide6.QtCore import QDate, QEvent, Qt, QTimer, QUrl
from PySide6.QtGui import QAction, QFont, QFontMetrics, QPainter, QPixmap, QResizeEvent, QTextDocument
from PySide6.QtPdf import QPdfDocument
from PySide6.QtPrintSupport import QPrinter, QPrintPreviewDialog
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDateEdit,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QFrame,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSpinBox,
    QStyle,
    QTableWidget,
    QTableWidgetItem,
    QTextBrowser,
    QToolBar,
    QVBoxLayout,
    QWidget,
)

from useorlose.config import get_default_data_dir
from useorlose.default_store import RESELECT_FOLDER, Selection, select_store
from useorlose.exporting import export_file, print_file_to_os
from useorlose.importing import MERGE_CONFLICT_CODES
from useorlose.payperiods import calculate_pay_date
from useorlose.project_info import OFFICIAL_PROJECT_URL, OFFICIAL_USER_MANUAL_URL
from useorlose.read_api import ReadApiError
from useorlose.render import calendar_pdf_file_name, render_calendar_pdf, render_png
from useorlose.report_data import ReportRequest, build_report, result_payload
from useorlose.report_format import format_hours, format_hours_compact
from useorlose.snapshot_reader import read_desktop_snapshot
from useorlose.transaction_effects import DECREASE_DIRECTIONS

from .backend import BackendError, BackendMissingError, BackendOptions, UseOrLoseBackend, find_analytics
from .chart_windows import LeaveChartDialog
from .resources import asset_file, help_base_url, help_file, window_icon
from .settings import GuiSettings, load_settings, save_settings, settings_path

CATEGORY_LABELS = {
    "annual": ("A", "Annual Leave"),
    "sick": ("S", "Sick Leave"),
    "overtime": ("OT", "Overtime"),
    "comp": ("Comp", "Comp Time"),
    "credit": ("Cr", "Credit Hours"),
    "travel_comp": ("TC", "Travel Comp"),
    "admin": ("Admin", "Admin Leave"),
    "lwop": ("LWOP", "LWOP"),
    "military": ("Mil", "Military Leave"),
    "court": ("Court", "Court Leave"),
    "religious_comp": ("RC", "Religious Comp"),
    "time_off_award": ("TOA", "Time-Off Award"),
    "excused": ("Exc", "Excused Leave"),
    "holiday": ("H", "Holiday"),
    "flex": ("Flex", "Flex"),
    "other": ("Other", "Other"),
    "restored_annual": ("RA", "Restored Annual"),
    "ppl": ("PPL", "Paid Parental Leave (PPL)"),
    "fmla": ("FMLA", "Family and Medical Leave Act (FMLA)"),
}

EDITABLE_CATEGORIES = list(CATEGORY_LABELS)

LEAVE_CHARTS = [
    ("Annual Leave Balance", "AnnualLeaveChartForTheYear"),
    ("Sick Leave Balance", "SickLeaveChartForTheYear"),
    ("Credit Hours Balance", "CreditHoursChartForTheYear"),
    ("Comp Time Balance", "CompTimeChartForTheYear"),
    ("Travel Comp Balance", "TravelCompChartForTheYear"),
    ("Time Off Award Balance", "TimeOffAwardChartForTheYear"),
]

YEARLY_COMPARISON_CHARTS = [
    ("Annual Leave", "AnnualLeaveYearlyComparison", "annual"),
    ("Sick Leave", "SickLeaveYearlyComparison", "sick"),
    ("Credit Hours", "CreditHoursYearlyComparison", "credit"),
    ("Comp Time", "CompTimeYearlyComparison", "comp"),
    ("Travel Comp", "TravelCompYearlyComparison", "travel_comp"),
    ("Time Off Award", "TimeOffAwardYearlyComparison", "time_off_award"),
    ("Overtime Worked", "OvertimeYearlyComparison", "overtime"),
]

CHART_APP_CATEGORIES = {
    "AnnualLeaveChartForTheYear": "annual",
    "SickLeaveChartForTheYear": "sick",
    "CreditHoursChartForTheYear": "credit",
    "CompTimeChartForTheYear": "comp",
    "TravelCompChartForTheYear": "travel_comp",
    "TimeOffAwardChartForTheYear": "time_off_award",
}


def _print_file_to_os(path: Path) -> None:
    """Hand a generated file to the operating system's print queue.

    No Qt rasterization: the OS spooler prints the exact bytes we generated.
    """
    print_file_to_os(path)


@dataclass
class DayValue:
    """A category and signed hour value prepared for calendar display."""

    category: str
    value: float


def _nonzero(value: Any) -> bool:
    try:
        return abs(float(value)) > 0.000001
    except (TypeError, ValueError):
        return False


TABLE_TEXT_ALIGNMENT = Qt.AlignLeft | Qt.AlignVCenter
TABLE_NUMBER_ALIGNMENT = Qt.AlignRight | Qt.AlignVCenter


def _set_table_header_alignments(table: QTableWidget, alignments: list[int]) -> None:
    for column, alignment in enumerate(alignments):
        header_item = table.horizontalHeaderItem(column)
        if header_item is not None:
            header_item.setTextAlignment(alignment)


def _table_item(value: str, alignment: int) -> QTableWidgetItem:
    item = QTableWidgetItem(value)
    item.setFlags(item.flags() & ~Qt.ItemIsEditable)
    item.setTextAlignment(alignment)
    return item


def _table_column_text_need(table: QTableWidget, column: int) -> int:
    """Minimum section width for one column: header and body text plus style padding.

    Measured from the real resolved fonts, so a section sized to at least this
    value never elides or clips the longest header or cell in the column.
    """
    style = table.style()
    header_margin = 2 * style.pixelMetric(QStyle.PM_HeaderMargin, None, table.horizontalHeader())
    frame_margin = 2 * (style.pixelMetric(QStyle.PM_FocusFrameHMargin, None, table) + 1)
    header_item = table.horizontalHeaderItem(column)
    need = 0
    if header_item is not None and header_item.text():
        header_font = header_item.data(Qt.FontRole)
        font = header_font if isinstance(header_font, QFont) else table.horizontalHeader().font()
        need = QFontMetrics(font).horizontalAdvance(header_item.text()) + header_margin
    for row in range(table.rowCount()):
        item = table.item(row, column)
        if item is None or not item.text():
            continue
        item_font = item.data(Qt.FontRole)
        font = item_font if isinstance(item_font, QFont) else table.font()
        advance = QFontMetrics(font).horizontalAdvance(item.text()) + frame_margin
        need = max(need, advance)
    return need


def _fmt(value: Any, *, signed: bool = False) -> str:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return ""
    if not _nonzero(number):
        return ""
    # D4 (#183): hour text rounds to hundredths with ties away from zero.
    text = format_hours_compact(abs(number))
    if signed:
        return ("+" if number > 0 else "-") + text
    return text


def _entry_value(entry: dict[str, Any]) -> DayValue | None:
    category = str(entry.get("category", ""))
    if category not in CATEGORY_LABELS:
        return None
    hours = float(entry.get("hours", 0.0))
    if not _nonzero(hours):
        return None
    direction = str(entry.get("direction", ""))
    # The engine's shared direction set is the single sign authority: a
    # paid_out payroll payout decreases the balance and must display as
    # negative, never as newly earned hours (ACCT-012).
    value = -hours if direction in DECREASE_DIRECTIONS else hours
    return DayValue(category, value)


def _day_values_by_category(day: dict[str, Any]) -> dict[str, float]:
    values: dict[str, float] = {}
    for entry in day.get("entries", []):
        value = _entry_value(entry)
        if value is None:
            continue
        if (
            value.category == "ppl"
            and entry.get("direction") == "earned"
            and any(row.get("category") == "ppl" and row.get("direction") == "used" for row in day.get("entries", []))
        ):
            continue
        values[value.category] = values.get(value.category, 0.0) + value.value
    return values


def _day_comments_by_category(day: dict[str, Any]) -> dict[str, str]:
    comments: dict[str, str] = {}
    for entry in day.get("entries", []):
        value = _entry_value(entry)
        if value is None:
            continue
        description = str(entry.get("description", "")).strip()
        if description and value.category not in comments:
            comments[value.category] = description
    return comments


def _payout_movement_text(entry: dict[str, Any]) -> str:
    """One read-only line for a payroll payout: its amount and description."""
    hours = float(entry.get("hours", 0.0))
    text = f"-{_fmt(hours)} h"
    description = str(entry.get("description", "")).strip()
    if description:
        text += f" — {description}"
    return text


def _format_value_summary(value: Any) -> str:
    if not _nonzero(value):
        return "0"
    try:
        number = float(value)
    except (TypeError, ValueError):
        return "0"
    # D4 (#183): compact hour text rounds to hundredths, ties away from
    # zero. A saved entry that still rounds to zero keeps its raw magnitude
    # (e.g. "0.004 used") so the review dialog never claims a zero entry.
    text = format_hours_compact(abs(number))
    if text == "0":
        text = f"{abs(number):g}"
    direction = "earned" if number > 0 else "used"
    return f"{text} {direction}"


def _review_save_value_text(value: Any) -> str:
    return f"     {_format_value_summary(value)}"


def _category_display_text(category: str) -> str:
    return CATEGORY_LABELS.get(category, (category, category))[1]


def _month_toolbar_font(widget: QWidget) -> QFont:
    font = QFont(widget.font())
    point_size = font.pointSizeF()
    if point_size <= 0:
        point_size = 10.0
    font.setPointSizeF(max(point_size * 1.8, point_size + 6.0, 16.0))
    font.setBold(True)
    return font


def _section_heading(text: str) -> QLabel:
    label = QLabel(text)
    font = QFont(label.font())
    font.setBold(True)
    label.setFont(font)
    return label


def _balance_date_label(selected: date, today: date | None = None) -> str:
    reference = today or date.today()
    if selected == reference:
        return "Today"
    return f"{selected.month}/{selected.day}/{selected.year}"


class DayCell(QPushButton):
    """Render one clickable calendar day with leave and schedule markers."""

    def __init__(self, day: dict[str, Any], settings: GuiSettings) -> None:
        super().__init__()
        self.day = day
        self.setMinimumSize(112, 92)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.setCursor(Qt.PointingHandCursor)
        self._display_text = self._text_for_day(settings)
        lines = self._display_text.splitlines()

        layout = QVBoxLayout(self)
        layout.setContentsMargins(6, 4, 6, 6)
        layout.setSpacing(2)
        self.day_label = QLabel(lines[0])
        self.day_label.setObjectName("dayNumber")
        self.day_label.setAlignment(Qt.AlignRight | Qt.AlignTop)
        self.day_label.setAttribute(Qt.WA_TransparentForMouseEvents)
        layout.addWidget(self.day_label)

        self.details_label = QLabel("\n".join(lines[1:]))
        self.details_label.setObjectName("dayDetails")
        self.details_label.setAlignment(Qt.AlignLeft | Qt.AlignTop)
        self.details_label.setWordWrap(True)
        self.details_label.setAttribute(Qt.WA_TransparentForMouseEvents)
        layout.addWidget(self.details_label, 1)
        self.setStyleSheet(self._style_for_day(settings))

    def display_text(self) -> str:
        return self._display_text

    def _text_for_day(self, settings: GuiSettings) -> str:
        parts = [str(int(str(self.day["date"])[-2:]))]
        holiday_name = self.day.get("holiday_name")
        if settings.show_holidays and holiday_name:
            parts.append(str(holiday_name))
        for entry in self.day.get("entries", []):
            if not settings.show_auto_accruals and entry.get("source") == "auto_accrual":
                continue
            value = _entry_value(entry)
            if value is None:
                continue
            short, _ = CATEGORY_LABELS[value.category]
            parts.append(f"{short:<5} {_fmt(value.value, signed=True):>5}")
        if settings.show_paydays and self.day.get("is_payday"):
            parts.append("Pay day")
        if settings.show_pay_period_end and self.day.get("is_pay_period_end"):
            parts.append("PP end")
        return "\n".join(parts)

    def _style_for_day(self, settings: GuiSettings) -> str:
        background = "#ffffff"
        border = "#cbd5e1"
        if not self.day.get("in_display_month"):
            background = "#f8fafc"
        if settings.show_holidays and self.day.get("holiday_name"):
            background = "#fff7ed"
            border = "#f97316"
        if settings.show_paydays and self.day.get("is_payday"):
            background = "#eff6ff"
            border = "#2563eb"
        if settings.show_pay_period_end and self.day.get("is_pay_period_end"):
            border = "#16a34a"
        if self.day.get("is_today"):
            background = "#fefce8"
            border = "#ca8a04"
        return (
            "QPushButton {"
            f"background: {background}; border: 1px solid {border}; color: #1f2937;"
            "font-family: monospace;"
            "}"
            "QLabel { color: #1f2937; background: transparent; border: none; }"
            "QPushButton:hover { border-width: 2px; }"
        )


class DayEditDialog(QDialog):
    """Collect authoritative signed leave values and comments for one day."""

    _PARENTAL_HELP_CATEGORIES = frozenset({"ppl", "fmla"})

    def __init__(self, day: dict[str, Any], parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(f"Edit {day['date']}")
        self.day = day
        self.inputs: dict[str, QDoubleSpinBox] = {}
        self.directions: dict[str, QComboBox] = {}
        self.comment_inputs: dict[str, QLineEdit] = {}
        self._edited_rounded_zeros: set[str] = set()
        values = _day_values_by_category(day)
        comments = _day_comments_by_category(day)
        # Payroll payouts are reconciled dispositions, not ordinary Earn/Use
        # input. Each one becomes a read-only movement line, and its category
        # is locked on this date: no editable row and no Add choice, so a
        # routine category-wide save can never replace a stored payout
        # (owner decision A, issue #164). Other categories stay editable.
        payout_entries = [
            entry
            for entry in day.get("entries", [])
            if str(entry.get("direction", "")) == "paid_out"
            and str(entry.get("category", "")) in CATEGORY_LABELS
            and _nonzero(entry.get("hours", 0.0))
        ]
        payout_categories = {str(entry.get("category", "")) for entry in payout_entries}

        layout = QVBoxLayout(self)
        layout.addWidget(QLabel("Choose Use or Earn for each leave category, then enter positive hours."))
        self._parental_help = QLabel(
            "PPL earned date is treated as the start of the 12-month use window. Enter the actual qualifying date. PPL use consumes FMLA automatically. Manual FMLA is additional non-PPL tracking only; it adds no absence hours. A new Earn suggestion of 480 h is an editable standard full-time example."
            '<br>Official guidance: <a href="https://www.opm.gov/policy-data-oversight/pay-leave/leave-administration/fact-sheets/paid-parental-leave/">OPM Paid Parental Leave fact sheet</a> and '
            '<a href="https://www.opm.gov/policy-data-oversight/pay-leave/leave-administration/fact-sheets/family-and-medical-leave/">OPM Family and Medical Leave Act fact sheet</a>.'
        )
        self._parental_help.setObjectName("parentalHelp")
        self._parental_help.setTextFormat(Qt.RichText)
        self._parental_help.setTextInteractionFlags(Qt.LinksAccessibleByMouse | Qt.LinksAccessibleByKeyboard)
        self._parental_help.setOpenExternalLinks(True)
        self._parental_help.setWordWrap(True)
        self._parental_help.setVisible(
            any(entry.get("category") in self._PARENTAL_HELP_CATEGORIES for entry in day.get("entries", []))
        )
        layout.addWidget(self._parental_help)
        form = QFormLayout()
        for entry in payout_entries:
            payout_label = QLabel(_payout_movement_text(entry))
            payout_label.setObjectName("payoutMovement")
            payout_label.setWordWrap(True)
            form.addRow(CATEGORY_LABELS[str(entry.get("category", ""))][1], payout_label)
        for category, (_, label) in CATEGORY_LABELS.items():
            if category in payout_categories:
                continue
            current = values.get(category, 0.0)
            if not _nonzero(current):
                continue
            form.addRow(label, self._input_row(category, current, comments.get(category, "")))
        # Compare against the actual displayed fields, not the raw totals:
        # displaying a historical value at spin-box precision is not an edit.
        self._initial_values = self.values()
        self._initial_comments = self.comments()
        self.add_category = QComboBox()
        for category, (_, label) in CATEGORY_LABELS.items():
            if category not in self.inputs and category not in payout_categories:
                self.add_category.addItem(label, category)
        add_button = QPushButton("Add Leave Category")
        add_button.clicked.connect(self._add_selected_category)
        add_row = QHBoxLayout()
        add_row.addWidget(self.add_category)
        add_row.addWidget(add_button)
        layout.addLayout(form)
        self.form = form
        layout.addLayout(add_row)
        buttons = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def _spinner(self, value: float = 0.0) -> QDoubleSpinBox:
        spinner = QDoubleSpinBox()
        spinner.setRange(0.0, 24.0)
        spinner.setSingleStep(0.25)
        spinner.setDecimals(2)
        spinner.setValue(abs(value))
        return spinner

    def _input_row(self, category: str, value: float = 0.0, comment: str = "") -> QWidget:
        direction = QComboBox()
        direction.addItem("Use", "use")
        if category != "fmla":
            direction.addItem("Earn", "earn")
        if value > 0:
            direction.setCurrentIndex(direction.findData("earn"))
        spinner = self._spinner(value)
        if category == "ppl":
            spinner.setMaximum(10000)
            spinner.setValue(abs(value))
            if value == 0:

                def suggest_grant(_index):
                    if direction.currentData() == "earn" and spinner.value() == 0:
                        spinner.setValue(480)

                direction.currentIndexChanged.connect(suggest_grant)
        elif abs(value) > spinner.maximum():
            spinner.setMaximum(abs(value))
            spinner.setValue(abs(value))
        self.directions[category] = direction
        self.inputs[category] = spinner

        comment_input = QLineEdit()
        comment_input.setPlaceholderText("Comment")
        comment_input.setText(comment)
        self.comment_inputs[category] = comment_input

        row = QWidget()
        row_layout = QVBoxLayout(row)
        row_layout.setContentsMargins(0, 0, 0, 0)
        top_row = QHBoxLayout()
        top_row.setContentsMargins(0, 0, 0, 0)
        top_row.addWidget(direction)
        top_row.addWidget(spinner, 1)
        if value != 0.0 and spinner.value() == 0.0:
            # Only a real hours edit (or Clear) makes zero a removal here.
            spinner.valueChanged.connect(lambda _hours: self._edited_rounded_zeros.add(category))

            def clear_saved_hours() -> None:
                self._edited_rounded_zeros.add(category)
                spinner.setValue(0)

            clear_button = QPushButton("Clear saved hours")
            clear_button.setAutoDefault(False)
            clear_button.setToolTip(f"Remove the saved {abs(value):g} hours, which display as zero.")
            clear_button.clicked.connect(clear_saved_hours)
            top_row.addWidget(clear_button)
        row_layout.addLayout(top_row)
        row_layout.addWidget(comment_input)
        return row

    def _add_selected_category(self) -> None:
        category = self.add_category.currentData()
        if not category or category in self.inputs:
            return
        self.form.addRow(CATEGORY_LABELS[category][1], self._input_row(category))
        if category in self._PARENTAL_HELP_CATEGORIES:
            self._parental_help.show()
        index = self.add_category.currentIndex()
        self.add_category.removeItem(index)

    def values(self) -> dict[str, float]:
        return {
            category: (-widget.value() if self.directions[category].currentData() == "use" else widget.value())
            for category, widget in self.inputs.items()
        }

    def comments(self) -> dict[str, str]:
        return {category: widget.text().strip() for category, widget in self.comment_inputs.items()}

    def changes(self) -> tuple[dict[str, float], dict[str, str]]:
        """Collect only changed groups; zero on an existing row means remove it."""
        comments = self.comments()
        changed = {
            category: value
            for category, value in self.values().items()
            if value != self._initial_values.get(category, 0.0)
            or (value == 0.0 and category in self._edited_rounded_zeros)
            or (value != 0.0 and comments[category] != self._initial_comments.get(category, ""))
        }
        return changed, {category: comments[category] for category in changed}


class _PayPeriodTable(QTableWidget):
    """Pay-period table that refits its columns whenever its viewport resizes."""

    def __init__(self, rows: int, columns: int, refit_callback, parent: QWidget | None = None) -> None:
        super().__init__(rows, columns, parent)
        self._refit_callback = refit_callback

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        if self._refit_callback is not None:
            self._refit_callback(self)

    def changeEvent(self, event) -> None:
        super().changeEvent(event)
        if event.type() == QEvent.FontChange and self._refit_callback is not None:
            self._refit_callback(self)


class _BalanceTable(QTableWidget):
    """Calendar balance table that refits its columns on resize and font changes."""

    def __init__(self, rows: int, columns: int, refit_callback, parent: QWidget | None = None) -> None:
        super().__init__(rows, columns, parent)
        self._refit_callback = refit_callback

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        if self._refit_callback is not None:
            self._refit_callback(self)

    def changeEvent(self, event) -> None:
        super().changeEvent(event)
        if event.type() == QEvent.FontChange and self._refit_callback is not None:
            self._refit_callback(self)


class SaveDayPreviewDialog(QDialog):
    """Require review of existing and replacement values before saving a day."""

    _COLUMN_WEIGHT_SUM = 5

    def __init__(
        self,
        day: dict[str, Any],
        existing_values: dict[str, float],
        new_values: dict[str, float],
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(f"Review Save for {day['date']}")
        self.resize(640, 420)
        self.setModal(True)
        self._existing_values = dict(existing_values)
        self._new_values = dict(new_values)

        layout = QVBoxLayout(self)
        layout.addWidget(
            QLabel(
                "This will replace the current values for each listed leave category. "
                "Review the current and new values before saving."
            )
        )
        layout.addWidget(QLabel(f"Date: {day['date']}"))
        self.table = QTableWidget(0, 3)
        self.table.setHorizontalHeaderLabels(["Leave Category", "Existing", "New"])
        self.table.verticalHeader().setVisible(False)
        _set_table_header_alignments(self.table, [TABLE_TEXT_ALIGNMENT, TABLE_NUMBER_ALIGNMENT, TABLE_NUMBER_ALIGNMENT])
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Fixed)
        self.table.horizontalHeader().setStretchLastSection(False)
        self.table.setSelectionMode(QTableWidget.NoSelection)
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        layout.addWidget(self.table)

        self._populate_table()
        QTimer.singleShot(0, self._apply_column_widths)
        # Re-fit when the table's font changes after construction (a parent
        # or test can apply a larger font): FontChange events go to the
        # table itself, not the dialog, so watch them through a filter.
        self.table.installEventFilter(self)

        buttons = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        buttons.button(QDialogButtonBox.Save).setText("Save Changes")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self._apply_column_widths()

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self._apply_column_widths()

    def eventFilter(self, obj, event) -> bool:
        if obj is self.table and event.type() == QEvent.FontChange:
            self._apply_column_widths()
        return super().eventFilter(obj, event)

    def _apply_column_widths(self) -> None:
        total_width = self.table.viewport().width()
        if total_width <= 0:
            return
        needs = [self._column_need(column) for column in range(3)]
        total_need = sum(needs)
        if total_need > total_width:
            # Keep every column's minima and let the table scroll horizontally
            # rather than silently eliding a label or an amount.
            for column, need in enumerate(needs):
                self.table.setColumnWidth(column, need)
            return
        # With room to spare, keep the original 1:2:2 visual balance: the
        # category column takes its need plus one fifth of the spare space,
        # the two numeric columns split the rest without going below their
        # own minima.
        leave_type_width = needs[0] + (total_width - total_need) // self._COLUMN_WEIGHT_SUM
        remaining = total_width - leave_type_width - needs[1] - needs[2]
        value_width = needs[1] + remaining // 2
        new_width = total_width - leave_type_width - value_width
        self.table.setColumnWidth(0, leave_type_width)
        self.table.setColumnWidth(1, value_width)
        self.table.setColumnWidth(2, new_width)

    def _column_need(self, column: int) -> int:
        return _table_column_text_need(self.table, column)

    def _populate_table(self) -> None:
        categories = sorted({*self._existing_values, *self._new_values})
        rows = [
            category
            for category in categories
            if _nonzero(self._existing_values.get(category, 0.0)) or _nonzero(self._new_values.get(category, 0.0))
        ]
        self.table.setRowCount(len(rows))
        for row, category in enumerate(rows):
            values = [
                (_category_display_text(category), TABLE_TEXT_ALIGNMENT),
                (_review_save_value_text(self._existing_values.get(category, 0.0)), TABLE_NUMBER_ALIGNMENT),
                (_review_save_value_text(self._new_values.get(category, 0.0)), TABLE_NUMBER_ALIGNMENT),
            ]
            for column, (value, alignment) in enumerate(values):
                self.table.setItem(row, column, _table_item(value, alignment))


class AbbreviationsDialog(QDialog):
    """Display the read-only mapping of calendar abbreviations to leave types."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Leave Abbreviations")
        self.resize(520, 520)
        layout = QVBoxLayout(self)
        self.table = QTableWidget(len(CATEGORY_LABELS), 2)
        self.table.setHorizontalHeaderLabels(["Abbreviation", "Leave Category"])
        self.table.verticalHeader().setVisible(False)
        _set_table_header_alignments(self.table, [TABLE_TEXT_ALIGNMENT, TABLE_TEXT_ALIGNMENT])
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Fixed)
        self.table.horizontalHeader().setStretchLastSection(False)
        self.table.setSelectionMode(QTableWidget.NoSelection)
        for row, (short, label) in enumerate(CATEGORY_LABELS.values()):
            self.table.setItem(row, 0, _table_item(short, TABLE_TEXT_ALIGNMENT))
            self.table.setItem(row, 1, _table_item(label, TABLE_TEXT_ALIGNMENT))
        layout.addWidget(self.table)
        buttons = QDialogButtonBox(QDialogButtonBox.Close)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        QTimer.singleShot(0, self._apply_column_widths)
        self.table.installEventFilter(self)

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self._apply_column_widths()

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self._apply_column_widths()

    def eventFilter(self, obj, event) -> bool:
        if obj is self.table and event.type() == QEvent.FontChange:
            self._apply_column_widths()
        return super().eventFilter(obj, event)

    def _apply_column_widths(self) -> None:
        viewport = self.table.viewport().width()
        if viewport <= 0:
            return
        code_need = _table_column_text_need(self.table, 0)
        label_need = _table_column_text_need(self.table, 1)
        code_width = max(code_need, viewport // 4)
        # The full name column takes the remaining width but never falls
        # below what its longest label needs (I136: Windows fonts made the
        # old Stretch column 334 px against a 426 px need).
        label_width = max(label_need, viewport - code_width)
        self.table.setColumnWidth(0, code_width)
        self.table.setColumnWidth(1, label_width)


class DiagnosticDialog(QDialog):
    """Display an error report that can be selected and copied verbatim."""

    def __init__(self, title: str, report: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(title)
        self.resize(760, 520)
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel("The import could not be completed. Copy this report when filing an issue:"))
        self.report = QPlainTextEdit(report)
        self.report.setReadOnly(True)
        self.report.setLineWrapMode(QPlainTextEdit.NoWrap)
        layout.addWidget(self.report, 1)
        buttons = QDialogButtonBox(QDialogButtonBox.Close)
        copy_button = buttons.addButton("Copy Report", QDialogButtonBox.ActionRole)
        copy_button.clicked.connect(self._copy_report)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def _copy_report(self) -> None:
        self.report.selectAll()
        self.report.copy()


class PreferencesDialog(QDialog):
    """Edit backend paths, calendar display choices, and reminder preferences."""

    def __init__(self, settings: GuiSettings, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Preferences")
        self.settings = settings
        layout = QVBoxLayout(self)
        form = QFormLayout()
        self.useorlose_path = QLineEdit(settings.useorlose_path)
        self.data_dir = QLineEdit(settings.data_dir)
        self.first_day = QComboBox()
        self.first_day.addItems(["Sunday", "Monday"])
        self.first_day.setCurrentText(settings.first_day_of_week)
        self.payday_offset = QSpinBox()
        self.payday_offset.setRange(0, 13)
        self.payday_offset.setValue(settings.payday_offset_days)
        self.show_auto = QCheckBox()
        self.show_auto.setChecked(settings.show_auto_accruals)
        self.show_holidays = QCheckBox()
        self.show_holidays.setChecked(settings.show_holidays)
        self.show_paydays = QCheckBox()
        self.show_paydays.setChecked(settings.show_paydays)
        self.show_pp_end = QCheckBox()
        self.show_pp_end.setChecked(settings.show_pay_period_end)
        self.font_size = QSpinBox()
        self.font_size.setRange(8, 18)
        self.font_size.setValue(settings.font_size)
        self.orientation = QComboBox()
        self.orientation.addItems(["Landscape", "Portrait"])
        self.orientation.setCurrentText(settings.print_orientation)
        self.pdf_folder = QLineEdit(settings.pdf_export_folder)
        self.automatic_update_checks = QCheckBox("Check for updates automatically")
        self.automatic_update_checks.setChecked(settings.automatic_update_checks)
        self.automatic_update_checks.setToolTip(
            "Check for a newer Use or Lose build at most once per day. "
            "When disabled, Help > Check for Updates remains available."
        )
        self.expiration_reminders = QLineEdit(
            ", ".join(str(value) for value in settings.expiration_reminder_pay_periods)
        )
        form.addRow("Backend executable path", self.useorlose_path)
        form.addRow("Data directory", self.data_dir)
        form.addRow("First day of week", self.first_day)
        form.addRow("Pay day offset from pay-period end", self.payday_offset)
        form.addRow("Show automatic accruals", self.show_auto)
        form.addRow("Enable holiday highlighting", self.show_holidays)
        form.addRow("Enable pay-day highlighting", self.show_paydays)
        form.addRow("Enable pay-period-end highlighting", self.show_pp_end)
        form.addRow("Calendar font size", self.font_size)
        form.addRow("Print orientation", self.orientation)
        form.addRow("PDF export folder", self.pdf_folder)
        form.addRow("Software updates", self.automatic_update_checks)
        form.addRow("Expiration reminders (pay periods)", self.expiration_reminders)
        layout.addLayout(form)
        layout.addWidget(QLabel(f"Settings file: {settings_path()}"))
        buttons = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def apply(self) -> GuiSettings:
        self.settings.useorlose_path = self.useorlose_path.text().strip()
        self.settings.data_dir = self.data_dir.text().strip()
        self.settings.first_day_of_week = self.first_day.currentText()
        self.settings.payday_offset_days = self.payday_offset.value()
        self.settings.show_auto_accruals = self.show_auto.isChecked()
        self.settings.show_holidays = self.show_holidays.isChecked()
        self.settings.show_paydays = self.show_paydays.isChecked()
        self.settings.show_pay_period_end = self.show_pp_end.isChecked()
        self.settings.font_size = self.font_size.value()
        self.settings.print_orientation = self.orientation.currentText()
        self.settings.pdf_export_folder = self.pdf_folder.text().strip()
        self.settings.automatic_update_checks = self.automatic_update_checks.isChecked()
        reminders = []
        for value in self.expiration_reminders.text().split(","):
            try:
                number = int(value.strip())
            except ValueError:
                continue
            if number >= 0 and number not in reminders:
                reminders.append(number)
        self.settings.expiration_reminder_pay_periods = sorted(reminders) or [1, 3, 6, 12]
        return self.settings


MANUAL_YEAR_WARNING = (
    "Manual Starting Balances creates an independent year with No Previous Leave Year. "
    "Previous-year balances, earned dates, earning/lot history, and expiration information "
    "will not be imported. Expiring starting balances have unknown provenance until dated "
    "earning records are supplied."
)


class StartYearDialog(QDialog):
    """Choose a creation mode and review a preview produced by the selected CLI."""

    def __init__(
        self,
        parent: QWidget | None = None,
        backend: UseOrLoseBackend | None = None,
        *,
        proposed_year: int | None = None,
        predecessor: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(parent)
        self.backend = backend or getattr(parent, "backend", None)
        self.preview_payload: dict | None = None
        self._generation = 0
        self._closed = False
        self._executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="year-preview")
        self._pending = None
        self.suggested_predecessor = (
            predecessor["leave_year"] if predecessor and predecessor.get("carryover_eligible") else None
        )
        self.setWindowTitle("Start New Leave Year")
        today = date.today()
        layout = QVBoxLayout(self)
        form = QFormLayout()
        self.mode = QComboBox()
        self.mode.addItem("Manual Starting Balances", "manual")
        self.mode.addItem("Carry Over From Previous Leave Year", "carryover")
        self.previous = QComboBox()
        self.previous.addItem("No Previous Leave Year", None)
        self.year = QSpinBox()
        self.year.setRange(1900, 9998)
        self.year.setValue(proposed_year or today.year)
        self.year.setEnabled(proposed_year is None)
        self.start = QLineEdit(
            (date.fromisoformat(predecessor["end_date"]) + timedelta(days=1)).isoformat()
            if predecessor
            else f"{self.year.value()}-01-01"
        )
        self.periods = QComboBox()
        self.periods.addItem("Derive from leave-year schedule", None)
        self.periods.addItem("26 pay periods (agency schedule)", 26)
        self.periods.addItem("27 pay periods (agency schedule)", 27)
        self.annual_accrual = self._hours(6.0)
        self.annual = self._hours()
        self.sick = self._hours()
        self.credit = self._hours()
        self.comp = self._hours()
        self.travel = self._hours()
        self.restored = self._hours()
        self.award = self._hours()
        self.religious = self._hours()
        for label, widget in (
            ("Creation method", self.mode),
            ("Previous leave year", self.previous),
            ("Leave year", self.year),
            ("Leave year start date", self.start),
            ("Pay periods", self.periods),
            ("Annual accrual rate", self.annual_accrual),
            ("Starting annual leave", self.annual),
            ("Starting sick leave", self.sick),
            ("Starting credit hours", self.credit),
            ("Starting comp time", self.comp),
            ("Starting travel comp", self.travel),
            ("Starting restored annual", self.restored),
            ("Starting time-off award", self.award),
            ("Starting religious comp", self.religious),
        ):
            form.addRow(label, widget)
        layout.addLayout(form)
        self.explanation = QLabel(MANUAL_YEAR_WARNING)
        self.explanation.setWordWrap(True)
        layout.addWidget(self.explanation)
        self.preview_text = QPlainTextEdit()
        self.preview_text.setReadOnly(True)
        layout.addWidget(self.preview_text)
        self.preview_button = QPushButton("Preview with selected CLI")
        self.preview_button.clicked.connect(self.preview_creation)
        layout.addWidget(self.preview_button)
        self.buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        self.buttons.button(QDialogButtonBox.Ok).setText("Review and Create")
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        layout.addWidget(self.buttons)
        self.timer = QTimer(self)
        self.timer.setInterval(50)
        self.timer.timeout.connect(self._poll)
        self.mode.currentIndexChanged.connect(self._mode_changed)
        self.previous.currentIndexChanged.connect(self._invalidate)
        self.year.valueChanged.connect(self._year_changed)
        self.start.textChanged.connect(self._invalidate)
        self.periods.currentIndexChanged.connect(self._invalidate)
        self._manual_inputs = [
            self.annual_accrual,
            self.annual,
            self.sick,
            self.credit,
            self.comp,
            self.travel,
            self.restored,
            self.award,
            self.religious,
        ]
        for widget in self._manual_inputs:
            widget.valueChanged.connect(self._invalidate)
        if self.suggested_predecessor is not None:
            self.mode.setCurrentIndex(1)
        else:
            self._mode_changed()

    def _hours(self, value: float = 0.0) -> QDoubleSpinBox:
        spinner = QDoubleSpinBox()
        spinner.setRange(0.0, 1000000.0)
        spinner.setSingleStep(0.25)
        spinner.setDecimals(2)
        spinner.setValue(value)
        return spinner

    def _invalidate(self, *_args) -> None:
        self._generation += 1
        self.preview_payload = None
        self.buttons.button(QDialogButtonBox.Ok).setEnabled(self.mode.currentData() == "manual")

    def _year_changed(self, *_args) -> None:
        self._invalidate()
        if self.mode.currentData() == "carryover" and self.backend:
            self._submit("years", self.backend.leave_years)

    def _mode_changed(self, *_args) -> None:
        self._invalidate()
        manual = self.mode.currentData() == "manual"
        for widget in [*self._manual_inputs, self.start]:
            widget.setEnabled(manual)
        self.previous.setEnabled(not manual)
        self.explanation.setText(
            MANUAL_YEAR_WARNING
            if manual
            else "Select the adjacent predecessor. The CLI calculates opening balances, caps, "
            "original lots and deadlines. Preview before creating."
        )
        self.preview_text.clear()
        if manual:
            self.previous.clear()
            self.previous.addItem("No Previous Leave Year", None)
        elif self.backend:
            self._submit("years", self.backend.leave_years)

    def _submit(self, kind, operation) -> None:
        if self._closed:
            return
        self._pending = (kind, self._generation, self._executor.submit(operation))
        self.preview_button.setEnabled(False)
        self.preview_text.setPlainText("Loading from selected CLI…")
        self.timer.start()

    def _poll(self) -> None:
        if not self._pending or not self._pending[2].done():
            return
        kind, generation, future = self._pending
        self._pending = None
        self.timer.stop()
        self.preview_button.setEnabled(True)
        if generation != self._generation or self._closed:
            return
        try:
            payload = future.result()
        except Exception as exc:
            self.preview_text.setPlainText(f"Preview failed: {exc}")
            self.preview_payload = None
            return
        if kind == "years":
            self.previous.clear()
            self.previous.addItem("Select a previous leave year…", None)
            for record in payload.get("years", []):
                year = record["leave_year"]
                eligible = record.get("carryover_eligible", record.get("valid")) and year == self.year.value() - 1
                self.previous.addItem(
                    f"{year}: {record.get('start_date')} – {record.get('end_date')}"
                    + ("" if eligible else " (not an eligible predecessor)"),
                    year,
                )
                if not eligible:
                    self.previous.model().item(self.previous.count() - 1).setEnabled(False)
            if self.suggested_predecessor is not None:
                index = self.previous.findData(self.suggested_predecessor)
                if index > 0 and self.previous.model().item(index).isEnabled():
                    self.previous.setCurrentIndex(index)
            self.preview_text.setPlainText("Select the previous year and request a preview.")
        else:
            self.preview_payload = payload
            lines = [
                f"{payload['leave_year_start']} through {payload['leave_year_end']} "
                f"({payload['pay_period_count']} pay periods)"
            ]
            lines.extend(
                f"{category}: {format_hours(hours)} hours" for category, hours in payload["opening_balances"].items()
            )
            lines.extend(
                f"Reduction: {row['category']} {format_hours(row['hours'])} hours ({row['reason']})"
                for row in payload.get("adjustments", [])
            )
            lines.extend(
                f"Lot from {row.get('origin_leave_year')}: "
                f"{format_hours(row['hours'])} hours, earned {row.get('original_earned_date')}, "
                f"last eligible {row.get('expiration_date') or 'nonexpiring'}"
                for row in payload.get("lots", [])
            )
            lines.extend(f"{warning['code']}: {warning.get('message', '')}" for warning in payload.get("warnings", []))
            self.preview_text.setPlainText("\n".join(lines))
            self.buttons.button(QDialogButtonBox.Ok).setEnabled(True)

    def creation_options(self) -> dict:
        options = {"year": self.year.value(), "pay_periods": self.periods.currentData()}
        if self.mode.currentData() == "carryover":
            options["from_year"] = self.previous.currentData()
        else:
            options.update(
                {
                    "leave_year_start": self.start.text().strip(),
                    "annual_accrual": self.annual_accrual.value(),
                    "annual_start": self.annual.value(),
                    "sick_start": self.sick.value(),
                    "credit_start": self.credit.value(),
                    "comp_start": self.comp.value(),
                    "travel_comp_start": self.travel.value(),
                    "restored_annual_start": self.restored.value(),
                    "time_off_award_start": self.award.value(),
                    "religious_comp_start": self.religious.value(),
                }
            )
        return options

    def preview_creation(self) -> None:
        if not self.backend:
            return
        options = self.creation_options()
        if self.mode.currentData() == "carryover" and options.get("from_year") is None:
            self.preview_text.setPlainText("Select an eligible previous leave year first.")
            return
        self._submit("preview", lambda: self.backend.preview_year(**options))

    def done(self, result: int) -> None:
        self._closed = True
        self.timer.stop()
        self._executor.shutdown(wait=False, cancel_futures=True)
        super().done(result)


class CarryoverReconciliationDialog(QDialog):
    """Review a full-chain CLI reconciliation without blocking Qt."""

    def __init__(self, backend: UseOrLoseBackend, year: int, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Reconcile Carryover")
        self.resize(700, 500)
        self.preview_payload = None
        layout = QVBoxLayout(self)
        layout.addWidget(
            QLabel("Review all dependent years. Apply updates only generated openings/lots and backs up revised files.")
        )
        self.text = QPlainTextEdit("Loading preview from selected CLI…")
        self.text.setReadOnly(True)
        layout.addWidget(self.text)
        self.buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        self.buttons.button(QDialogButtonBox.Ok).setText("Apply Reviewed Reconciliation")
        self.buttons.button(QDialogButtonBox.Ok).setEnabled(False)
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        layout.addWidget(self.buttons)
        self._executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="carryover-reconcile-preview")
        self._future = self._executor.submit(lambda: backend.reconcile_carryover(year, preview=True))
        self.timer = QTimer(self)
        self.timer.setInterval(50)
        self.timer.timeout.connect(self._poll)
        self.timer.start()

    def _poll(self) -> None:
        if not self._future.done():
            return
        self.timer.stop()
        try:
            payload = self._future.result()
        except Exception as exc:
            self.text.setPlainText(f"Preview failed: {exc}")
            return
        lines = []
        for row in payload.get("years", []):
            lines.append(f"Leave year {row['leave_year']}: " + ("changes required" if row["changed"] else "unchanged"))
            for category in sorted(set(row["old_openings"]) | set(row["new_openings"])):
                lines.append(
                    f"  {category}: {format_hours(row['old_openings'].get(category, 0))} → {format_hours(row['new_openings'].get(category, 0))}"
                )
            for lot in row.get("new_lots", []):
                lines.append(
                    f"  Lot {lot.get('origin_key')}: {format_hours(lot['hours'])} hours, last eligible {lot.get('expiration_date') or 'nonexpiring'}"
                )
            for lot_id in row.get("removed_lot_ids", []):
                lines.append(f"  Removed generated lot: {lot_id}")
        lines.extend(f"{warning['code']}: {warning.get('message', '')}" for warning in payload.get("warnings", []))
        self.text.setPlainText("\n".join(lines) or "No changes required.")
        self.preview_payload = payload
        self.buttons.button(QDialogButtonBox.Ok).setEnabled(True)

    def done(self, result: int) -> None:
        self.timer.stop()
        self._executor.shutdown(wait=False, cancel_futures=True)
        super().done(result)


class SelectMonthDialog(QDialog):
    """Select a calendar year and month for display."""

    def __init__(self, year: int, month: int, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Select Month")
        self.setModal(True)

        layout = QVBoxLayout(self)
        form = QFormLayout()

        self.year_input = QSpinBox()
        self.year_input.setRange(1900, 9999)
        self.year_input.setValue(year)
        form.addRow("Year", self.year_input)

        self.month_input = QComboBox()
        for month_number in range(1, 13):
            self.month_input.addItem(calendar.month_name[month_number], month_number)
        self.month_input.setCurrentIndex(max(0, month - 1))
        form.addRow("Month", self.month_input)

        layout.addLayout(form)

        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def selected_year_month(self) -> tuple[int, int]:
        return self.year_input.value(), int(self.month_input.currentData())


class SelectDateDialog(QDialog):
    """Select one date for a date-sensitive calendar action."""

    def __init__(self, title: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setModal(True)

        layout = QVBoxLayout(self)
        form = QFormLayout()

        self.date_input = QDateEdit()
        self.date_input.setCalendarPopup(True)
        self.date_input.setDisplayFormat("yyyy-MM-dd")
        self.date_input.setDate(QDate.currentDate())
        form.addRow("Date", self.date_input)

        layout.addLayout(form)

        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def selected_date(self) -> date:
        selected = self.date_input.date()
        return date(selected.year(), selected.month(), selected.day())


class ChangeAccrualDialog(QDialog):
    """Collect an effective date and a new annual accrual rate."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Change Annual Accrual")
        self.setModal(True)

        layout = QVBoxLayout(self)
        description = QLabel(
            "Change the annual leave accrual rate starting on the selected date. "
            "Use or Lose will update future automatic annual leave accrual transactions for that leave year."
        )
        description.setWordWrap(True)
        layout.addWidget(description)

        form = QFormLayout()

        self.effective_date_input = QDateEdit()
        self.effective_date_input.setCalendarPopup(True)
        self.effective_date_input.setDisplayFormat("yyyy-MM-dd")
        self.effective_date_input.setDate(QDate.currentDate())
        form.addRow("Effective date", self.effective_date_input)

        self.hours_input = QComboBox()
        for hours in (4, 6, 8):
            self.hours_input.addItem(f"{hours} hours per pay period", hours)
        self.hours_input.setCurrentIndex(1)
        form.addRow("Annual accrual rate", self.hours_input)

        layout.addLayout(form)

        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def selected_effective_date(self) -> str:
        return self.effective_date_input.date().toString("yyyy-MM-dd")

    def selected_hours(self) -> float:
        return float(self.hours_input.currentData())


class ForceBalanceDialog(QDialog):
    """Collect an exact category balance and its required audit comment."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Force Leave Balance")
        self.setModal(True)
        layout = QVBoxLayout(self)
        description = QLabel(
            "Set the exact balance for one leave category on a date. Use or Lose records the difference "
            "as an auditable adjustment that affects that date and all later dates."
        )
        description.setWordWrap(True)
        layout.addWidget(description)
        form = QFormLayout()
        self.date_input = QDateEdit(QDate.currentDate())
        self.date_input.setCalendarPopup(True)
        self.date_input.setDisplayFormat("yyyy-MM-dd")
        self.category_input = QComboBox()
        for category, (_short, label) in CATEGORY_LABELS.items():
            if category not in {"overtime", "ppl", "fmla"}:
                self.category_input.addItem(label, category)
        self.hours_input = QDoubleSpinBox()
        self.hours_input.setRange(0.0, 10000.0)
        self.hours_input.setDecimals(2)
        self.hours_input.setSingleStep(0.25)
        self.comment_input = QLineEdit()
        self.comment_input.setPlaceholderText("Why this balance is being corrected")
        form.addRow("Effective date", self.date_input)
        form.addRow("Leave Category", self.category_input)
        form.addRow("Forced balance", self.hours_input)
        form.addRow("Comment", self.comment_input)
        layout.addLayout(form)
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.button(QDialogButtonBox.Ok).setText("Apply Adjustment")
        buttons.accepted.connect(self._accept_if_valid)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def _accept_if_valid(self) -> None:
        if not self.comment_input.text().strip():
            QMessageBox.warning(self, "Comment Required", "Enter a comment explaining the forced balance.")
            return
        self.accept()

    def values(self) -> dict[str, Any]:
        return {
            "date": self.date_input.date().toString("yyyy-MM-dd"),
            "category": str(self.category_input.currentData()),
            "hours": self.hours_input.value(),
            "comment": self.comment_input.text().strip(),
        }


class ExpirationStatusDialog(QDialog):
    """Display active earned lots, deadlines, and use-rate guidance."""

    def __init__(self, payload: dict[str, Any], reminders: list[int], parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Expiring Leave Status")
        self.resize(1050, 600)
        layout = QVBoxLayout(self)
        earliest = payload.get("earliest_expiration_date") or "None"
        layout.addWidget(QLabel(f"As of {payload.get('as_of', '')}    Earliest expiration: {earliest}"))
        for warning in payload.get("warnings", []):
            label = QLabel(f"{warning['code']}: {warning.get('message', '')}")
            label.setWordWrap(True)
            layout.addWidget(label)
        layout.addWidget(QLabel("You can still use the leave on the date shown under Last eligible."))
        for window in (payload.get("parental") or {}).get("ppl_windows", []):
            label = QLabel(
                f"PPL source {window.get('source_leave_year') or '?'}: Last eligible: {window['last_eligible_usage_date']}. Scheduled {format_hours(window['scheduled_used_hours'])} h; protected {format_hours(window['protected_scheduled_hours'])} h; potential unused loss {format_hours(window['potential_unused_loss_hours'])} h; expired unused {format_hours(window['expired_unused_hours'])} h."
            )
            label.setWordWrap(True)
            layout.addWidget(label)
        lots = [row for row in payload.get("lots", []) if float(row.get("remaining_hours", 0.0)) > 0]
        summary = []
        for threshold in reminders:
            hours = sum(
                float(row.get("remaining_hours", 0.0))
                for row in lots
                if int(row.get("pay_periods_remaining", 0)) <= threshold
            )
            summary.append(f"within {threshold} PP: {format_hours(hours)} h")
        layout.addWidget(QLabel("    ".join(summary)))
        layout.addWidget(
            QLabel(
                f"Expired/forfeited this leave year: "
                f"{format_hours(float(payload.get('expired_or_forfeited_this_leave_year', 0.0)))} hours"
            )
        )
        self.table = QTableWidget(len(lots), 9)
        self.table.setHorizontalHeaderLabels(
            [
                "Leave Category",
                "Earned",
                "Original Hours",
                "Remaining",
                "Last eligible",
                "PP Left",
                "Use / PP",
                "Status",
                "Lot ID",
            ]
        )
        self.table.verticalHeader().setVisible(False)
        alignments = (
            [TABLE_TEXT_ALIGNMENT, TABLE_TEXT_ALIGNMENT]
            + [TABLE_NUMBER_ALIGNMENT] * 2
            + [TABLE_TEXT_ALIGNMENT]
            + [TABLE_NUMBER_ALIGNMENT] * 2
            + [TABLE_TEXT_ALIGNMENT, TABLE_TEXT_ALIGNMENT]
        )
        _set_table_header_alignments(self.table, alignments)
        for row_number, row in enumerate(lots):
            values = [
                _category_display_text(str(row.get("category", ""))),
                str(row.get("earned_date", "")),
                format_hours(float(row.get("earned_hours", 0.0))),
                format_hours(float(row.get("remaining_hours", 0.0))),
                str(row.get("expiration_date", "")),
                # H-8/ACCT-006 owner-directed display amendment (2026-12-24):
                # one eligibility date on the surface - the inclusive deadline
                # stays under Last eligible and the disposition under Status.
                str(row.get("pay_periods_remaining", "")),
                format_hours(float(row.get("hours_per_pay_period_to_use", 0.0))),
                str(row.get("status", "")),
            ]
            for column, value in enumerate(values):
                self.table.setItem(row_number, column, _table_item(value, alignments[column]))
        for column in range(8):
            self.table.horizontalHeader().setSectionResizeMode(column, QHeaderView.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(8, QHeaderView.Stretch)
        self.table.setAlternatingRowColors(True)
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        layout.addWidget(self.table, 1)
        buttons = QDialogButtonBox(QDialogButtonBox.Close)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)


class ChangeLeaveYearDialog(QDialog):
    """Choose one valid stored leave year for the calendar."""

    def __init__(self, years: list[int], current_year: int, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Change Leave Year")
        self.setModal(True)

        layout = QVBoxLayout(self)
        form = QFormLayout()

        self.year_input = QComboBox()
        for year in years:
            self.year_input.addItem(str(year), year)
        if years:
            index = self.year_input.findData(current_year)
            self.year_input.setCurrentIndex(index if index >= 0 else 0)
        form.addRow("Leave year", self.year_input)

        layout.addLayout(form)

        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def selected_year(self) -> int:
        return int(self.year_input.currentData())


class TransactionDateRangeDialog(QDialog):
    """Collect inclusive dates for the transaction viewer."""

    def __init__(self, start: date, end: date, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("View Leave Transactions")
        self.setModal(True)

        layout = QVBoxLayout(self)
        form = QFormLayout()

        self.start_date_input = QDateEdit()
        self.start_date_input.setCalendarPopup(True)
        self.start_date_input.setDisplayFormat("yyyy-MM-dd")
        self.start_date_input.setDate(QDate(start.year, start.month, start.day))
        form.addRow("Start Date", self.start_date_input)

        self.end_date_input = QDateEdit()
        self.end_date_input.setCalendarPopup(True)
        self.end_date_input.setDisplayFormat("yyyy-MM-dd")
        self.end_date_input.setDate(QDate(end.year, end.month, end.day))
        form.addRow("End Date", self.end_date_input)

        layout.addLayout(form)

        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def selected_dates(self) -> tuple[date, date]:
        start = date.fromisoformat(self.start_date_input.date().toString("yyyy-MM-dd"))
        end = date.fromisoformat(self.end_date_input.date().toString("yyyy-MM-dd"))
        return start, end


class LeaveTransactionsDialog(QDialog):
    """Display a sortable, read-only transaction table for a date range."""

    def __init__(
        self, start: date, end: date, transactions: list[dict[str, Any]], parent: QWidget | None = None
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Leave Transactions")
        self.resize(1100, 560)

        layout = QVBoxLayout(self)
        layout.addWidget(QLabel(f"Transactions from {start.isoformat()} to {end.isoformat()}"))

        self.table = QTableWidget(len(transactions), 8)
        self.table.setHorizontalHeaderLabels(
            ["Date", "Leave Category", "Direction", "Hours", "Status", "Source", "Description"]
        )
        self.table.verticalHeader().setVisible(False)
        _set_table_header_alignments(
            self.table,
            [
                TABLE_TEXT_ALIGNMENT,
                TABLE_TEXT_ALIGNMENT,
                TABLE_TEXT_ALIGNMENT,
                TABLE_NUMBER_ALIGNMENT,
                TABLE_TEXT_ALIGNMENT,
                TABLE_TEXT_ALIGNMENT,
                TABLE_TEXT_ALIGNMENT,
            ],
        )
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(4, QHeaderView.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(5, QHeaderView.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(6, QHeaderView.Fixed)
        self.table.horizontalHeader().setSectionResizeMode(7, QHeaderView.ResizeToContents)
        self.table.setSelectionBehavior(QTableWidget.SelectRows)
        self.table.setSelectionMode(QTableWidget.SingleSelection)
        self.table.setAlternatingRowColors(True)
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        self._populate_rows(transactions)
        self.table.setSortingEnabled(True)
        layout.addWidget(self.table)

        buttons = QDialogButtonBox(QDialogButtonBox.Close)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        QTimer.singleShot(0, self._apply_column_widths)
        self.table.installEventFilter(self)

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self._apply_column_widths()

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self._apply_column_widths()

    def eventFilter(self, obj, event) -> bool:
        if obj is self.table and event.type() == QEvent.FontChange:
            self._apply_column_widths()
        return super().eventFilter(obj, event)

    def _apply_column_widths(self) -> None:
        viewport = self.table.viewport().width()
        if viewport <= 0:
            return
        # The Description column absorbs the spare width but keeps at least
        # its own header/body need (I136: on Windows the wide content
        # columns left the old Stretch description at 79 px, narrower than
        # its header).
        others_total = sum(self.table.columnWidth(column) for column in range(8) if column != 6)
        description_need = _table_column_text_need(self.table, 6)
        if others_total + description_need <= viewport:
            self.table.setColumnWidth(6, viewport - others_total)
        else:
            self.table.setColumnWidth(6, description_need)

    def _populate_rows(self, transactions: list[dict[str, Any]]) -> None:
        for row, transaction in enumerate(transactions):
            category = str(transaction.get("category", "")).strip()
            label = CATEGORY_LABELS.get(category, (category, category))[1]
            self._set_row(
                row,
                [
                    str(transaction.get("date", "")),
                    label,
                    str(transaction.get("direction", "")).replace("_", " ").title(),
                    _fmt(transaction.get("hours")),
                    str(transaction.get("status", "")).replace("_", " "),
                    str(transaction.get("source", "")).replace("_", " "),
                    str(transaction.get("description", "")),
                ],
            )

    def _set_row(self, row: int, values: list[str]) -> None:
        alignments = [
            TABLE_TEXT_ALIGNMENT,
            TABLE_TEXT_ALIGNMENT,
            TABLE_TEXT_ALIGNMENT,
            TABLE_NUMBER_ALIGNMENT,
            TABLE_TEXT_ALIGNMENT,
            TABLE_TEXT_ALIGNMENT,
            TABLE_TEXT_ALIGNMENT,
            TABLE_TEXT_ALIGNMENT,
        ]
        for column, value in enumerate(values):
            self.table.setItem(row, column, _table_item(value, alignments[column]))


def _leave_year_metadata(source: UseOrLoseBackend | dict[str, Any]) -> dict[str, Any]:
    return source if isinstance(source, dict) else source.leave_years()


def _available_leave_years(source: UseOrLoseBackend | dict[str, Any]) -> list[int]:
    return sorted(
        int(record["leave_year"]) for record in _leave_year_metadata(source)["years"] if record.get("valid") is True
    )


def _visible_categories(source: UseOrLoseBackend | dict[str, Any]) -> set[str]:
    return set(_leave_year_metadata(source)["visible_categories"])


def _valid_year_ranges(metadata: dict[str, Any]) -> list[tuple[date, date, dict[str, Any]]]:
    return [
        (date.fromisoformat(row["start_date"]), date.fromisoformat(row["end_date"]), row)
        for row in metadata["years"]
        if row["valid"]
    ]


def _year_for_date(target: date, metadata: dict[str, Any]) -> int | None:
    matches = [row["leave_year"] for start, end, row in _valid_year_ranges(metadata) if start <= target <= end]
    if len(matches) > 1:
        raise BackendError(f"More than one leave year contains {target.isoformat()}. Check the stored schedules.")
    return next(iter(matches), None)


class MainWindow(QMainWindow):
    """Coordinate the calendar UI, CLI backend, companions, and user settings.

    Qt owns child widgets through their parent relationships; this window keeps
    explicit references only for independent chart windows and subprocesses
    whose lifetimes must extend beyond the callback that created them.
    """

    def __init__(self, settings: GuiSettings | None = None, selected_store: Selection | None = None) -> None:
        super().__init__()
        self.settings = settings if settings is not None else load_settings()
        self._selected_store = selected_store
        self.backend = self._backend()
        self.setWindowIcon(window_icon())
        self.today = date.today()
        self.year = self.today.year
        self.month = self.today.month
        self.balance_as_of = self.today
        self.month_json: dict[str, Any] | None = None
        self.use_or_lose_json: dict[str, Any] | None = None
        self.balance_snapshot: dict[str, Any] | None = None
        self.display_ledger_year: int | None = None
        self.yearly_comparison_menu: Any | None = None
        self.leave_chart_actions: dict[str, QAction] = {}
        self.yearly_comparison_actions: dict[str, QAction] = {}
        self._leave_chart_windows: list[LeaveChartDialog] = []
        self._analytics_processes: list[subprocess.Popen[Any]] = []
        self.setWindowTitle("Use or Lose Calendar")
        self.resize(1320, 860)
        self._build_ui()

    def start_initial_load(self) -> None:
        """Load an existing leave year or guide a first-time user through setup."""
        try:
            metadata = self.backend.leave_years()
        except BackendMissingError:
            QMessageBox.critical(
                self,
                "Backend Missing",
                "The useorlose backend executable could not be found. Open Preferences to set the path.",
            )
            self.preferences()
            return
        except BackendError as exc:
            if "RECOVERY_REQUIRED" in str(exc) and "import-data --recover" in str(exc):
                self._offer_import_recovery()
                return
            QMessageBox.warning(self, "Backend Error", str(exc))
            return
        if not self._ensure_leave_year(self.today, metadata):
            earlier = [(end, row) for _, end, row in _valid_year_ranges(metadata) if end < self.today]
            if earlier:
                end, _ = max(earlier, key=lambda pair: pair[0])
                self.year, self.month = end.year, end.month
            elif not metadata["years"]:
                return
        self.refresh()

    def start_background_checks(self) -> None:
        """Start low-frequency network and expiration reminders after the window is shown."""
        self._update_timer = QTimer(self)
        self._update_timer.setInterval(6 * 60 * 60 * 1000)
        self._update_timer.timeout.connect(self.check_for_updates_periodically)
        self._update_timer.start()
        QTimer.singleShot(1500, self.check_for_updates_periodically)
        QTimer.singleShot(2000, self.check_expiration_reminders)

    def _backend(self) -> UseOrLoseBackend:
        configured_data_dir = Path(self.settings.data_dir).expanduser() if self.settings.data_dir else None
        return UseOrLoseBackend(
            BackendOptions(
                useorlose_path=self.settings.useorlose_path or None,
                data_dir=str(
                    self._selected_store.path if self._selected_store else get_default_data_dir(configured_data_dir)
                ),
                selected_store=self._selected_store,
            )
        )

    def _build_ui(self) -> None:
        self._build_menus()
        toolbar = QToolBar("Month")
        toolbar.setMovable(False)
        toolbar.setFloatable(False)
        self.addToolBar(toolbar)
        self.month_toolbar_widget = QWidget()
        self.month_toolbar_widget.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        self.month_toolbar_layout = QHBoxLayout(self.month_toolbar_widget)
        self.month_toolbar_layout.setContentsMargins(8, 4, 8, 4)
        self.month_toolbar_layout.setSpacing(12)

        self.previous_button = QPushButton("< Previous")
        self.previous_button.clicked.connect(self.previous_month)
        self.previous_button.setMinimumHeight(42)
        self.previous_button.setMinimumWidth(140)
        self.previous_button.setFont(_month_toolbar_font(self.previous_button))
        self.month_toolbar_layout.addWidget(self.previous_button)
        self.month_toolbar_layout.addStretch(1)

        self.month_toolbar_center = QWidget()
        self.month_toolbar_center.setSizePolicy(QSizePolicy.Minimum, QSizePolicy.Preferred)
        center_layout = QHBoxLayout(self.month_toolbar_center)
        center_layout.setContentsMargins(0, 0, 0, 0)
        center_layout.setSpacing(10)
        self.title_label = QLabel()
        self.title_label.setAlignment(Qt.AlignCenter)
        self.title_label.setFont(_month_toolbar_font(self.title_label))
        self.title_label.setMinimumWidth(180)
        self.today_button = QPushButton("Today")
        self.today_button.clicked.connect(self.go_today)
        self.today_button.setMinimumHeight(42)
        self.today_button.setMinimumWidth(92)
        self.today_button.setFont(_month_toolbar_font(self.today_button))
        center_layout.addWidget(self.title_label)
        center_layout.addWidget(self.today_button)
        self.month_toolbar_layout.addWidget(self.month_toolbar_center)
        self.month_toolbar_layout.addStretch(1)

        self.next_button = QPushButton("Next >")
        self.next_button.clicked.connect(self.next_month)
        self.next_button.setMinimumHeight(42)
        self.next_button.setMinimumWidth(120)
        self.next_button.setFont(_month_toolbar_font(self.next_button))
        self.month_toolbar_layout.addWidget(self.next_button)

        toolbar.addWidget(self.month_toolbar_widget)

        root = QWidget()
        self.setCentralWidget(root)
        root_layout = QVBoxLayout(root)
        self.carryover_banner = QFrame()
        self.carryover_banner.setObjectName("carryover_banner")
        self.carryover_banner.setFrameShape(QFrame.StyledPanel)
        banner_layout = QVBoxLayout(self.carryover_banner)
        self.carryover_banner_label = QLabel()
        self.carryover_banner_label.setWordWrap(True)
        banner_layout.addWidget(self.carryover_banner_label)
        banner_buttons = QHBoxLayout()
        self.carryover_review_button = QPushButton("Review the change")
        self.carryover_review_button.clicked.connect(self._review_carryover_change)
        self.carryover_keep_button = QPushButton("Keep as-is")
        self.carryover_keep_button.clicked.connect(self._acknowledge_carryover)
        banner_buttons.addWidget(self.carryover_review_button)
        banner_buttons.addWidget(self.carryover_keep_button)
        banner_buttons.addStretch(1)
        banner_layout.addLayout(banner_buttons)
        root_layout.addWidget(self.carryover_banner)
        self.carryover_banner.hide()
        self._carryover_status_rows: list[dict[str, Any]] = []
        top = QHBoxLayout()
        self.calendar_widget = QWidget()
        self.calendar_layout = QGridLayout(self.calendar_widget)
        self.calendar_layout.setSpacing(4)
        top.addWidget(self.calendar_widget, 3)
        side = QVBoxLayout()
        self.pay_periods_label = _section_heading("Pay Periods")
        side.addWidget(self.pay_periods_label)
        self.pay_period_scroll = QScrollArea()
        self.pay_period_scroll.setWidgetResizable(True)
        self.pay_period_widget = QWidget()
        self.pay_period_layout = QVBoxLayout(self.pay_period_widget)
        self.pay_period_layout.setContentsMargins(0, 0, 0, 0)
        self.pay_period_layout.setSpacing(8)
        self.pay_period_scroll.setWidget(self.pay_period_widget)
        self.pay_period_tables: list[QTableWidget] = []
        side.addWidget(self.pay_period_scroll)
        top.addLayout(side, 1)
        root_layout.addLayout(top, 4)
        self.balance_button = QPushButton()
        balance_font = QFont(self.balance_button.font())
        balance_font.setBold(True)
        self.balance_button.setFont(balance_font)
        self.balance_button.setCursor(Qt.PointingHandCursor)
        self.balance_button.setMinimumHeight(36)
        self.balance_button.clicked.connect(self.select_balance_date)
        self._update_balance_button_text()
        self.as_of_today_label = self.balance_button
        root_layout.addWidget(self.balance_button)
        self.balance_table = _BalanceTable(0, 3, self._refit_balance_table)
        self.balance_table.setHorizontalHeaderLabels(["Leave Category", "Balance", "Use or Lose"])
        _set_table_header_alignments(
            self.balance_table, [TABLE_TEXT_ALIGNMENT, TABLE_NUMBER_ALIGNMENT, TABLE_NUMBER_ALIGNMENT]
        )
        self.balance_table.horizontalHeader().setSectionResizeMode(QHeaderView.Fixed)
        self.balance_table.horizontalHeader().setStretchLastSection(False)
        root_layout.addWidget(self.balance_table, 1)

    def _build_menus(self) -> None:
        file_menu = self.menuBar().addMenu("File")
        self._action(file_menu, "New Leave Year...", self.new_leave_year)
        self._action(file_menu, "Change Leave Year...", self.change_leave_year)
        self._action(file_menu, "Refresh", self.refresh)
        self._action(file_menu, "Print Preview...", self.print_preview)
        self._action(file_menu, "Print Month...", self.print_month)
        self._action(file_menu, "Save Month as PDF...", self.save_pdf)
        self._action(file_menu, "Preferences...", self.preferences)
        self._action(file_menu, "Exit", self.close)
        view_menu = self.menuBar().addMenu("View")
        self._action(view_menu, "Previous Month", self.previous_month)
        self._action(view_menu, "Next Month", self.next_month)
        self._action(view_menu, "Select Month...", self.select_month)
        self._action(view_menu, "Today", self.go_today)
        analysis_menu = self.menuBar().addMenu("Analysis")
        self._action(analysis_menu, "View Leave Transactions...", self.view_leave_transactions)
        self._action(analysis_menu, "Analytics...", self.open_analytics)
        planning_menu = analysis_menu.addMenu("Planning")
        self._action(planning_menu, "What-if Planner...", self.open_planning)
        leave_charts_menu = analysis_menu.addMenu("Leave Charts")
        for label, app_name in LEAVE_CHARTS:
            self.leave_chart_actions[CHART_APP_CATEGORIES[app_name]] = self._action(
                leave_charts_menu,
                label,
                lambda _checked=False, app_name=app_name, label=label: self.open_leave_chart(app_name, label),
            )
        self.yearly_comparison_menu = analysis_menu.addMenu("Yearly Leave Comparison")
        for label, app_name, category in YEARLY_COMPARISON_CHARTS:
            self.yearly_comparison_actions[category] = self._action(
                self.yearly_comparison_menu,
                f"{label} Comparison",
                lambda _checked=False, app_name=app_name, label=label, category=category: (
                    self.open_yearly_leave_comparison(app_name, label, category)
                ),
            )
        self.yearly_comparison_menu.setEnabled(False)
        self._toggle(
            view_menu, "Show Automatic Accruals in Day Cells", self.settings.show_auto_accruals, "show_auto_accruals"
        )
        self._toggle(view_menu, "Show Holidays", self.settings.show_holidays, "show_holidays")
        self._toggle(view_menu, "Show Pay-Day Highlight", self.settings.show_paydays, "show_paydays")
        self._toggle(
            view_menu, "Show Pay-Period End Highlight", self.settings.show_pay_period_end, "show_pay_period_end"
        )
        tools_menu = self.menuBar().addMenu("Tools")
        self._action(tools_menu, "Change Accrual...", self.change_accrual)
        self._action(tools_menu, "Force Leave Balance...", self.force_leave_balance)
        self._action(tools_menu, "Expiring Leave Status...", self.show_expirations)
        self._action(tools_menu, "Reconcile Carryover...", self.reconcile_carryover)
        self._action(tools_menu, "Validate Data", self.validate_data)
        self._action(tools_menu, "Export Use or Lose Data...", self.export_data)
        self._action(tools_menu, "Import Use or Lose Data...", self.import_data)
        import_external_menu = tools_menu.addMenu("Import From External App")
        self._action(import_external_menu, "FRC-E WMS HTTP Leave Report", self.import_wms_http_leave_report)
        help_menu = self.menuBar().addMenu("Help")
        self._action(help_menu, "User Manual (online)", self.open_user_manual)
        self._action(help_menu, "Leave Abbreviations", self.show_abbreviations)
        self._action(help_menu, "Official Project Website", self.open_project_website)
        self._action(help_menu, "Check for Updates...", self.check_for_updates)
        self._action(help_menu, "About Use or Lose Calendar", self.about_gui)

    def _action(self, menu: Any, text: str, callback: Any) -> QAction:
        action = QAction(text, self)
        action.triggered.connect(callback)
        menu.addAction(action)
        return action

    def _toggle(self, menu: Any, text: str, checked: bool, setting_name: str) -> QAction:
        action = QAction(text, self)
        action.setCheckable(True)
        action.setChecked(checked)
        action.triggered.connect(lambda value: self._set_toggle(setting_name, value))
        menu.addAction(action)
        return action

    def _set_toggle(self, name: str, value: bool) -> None:
        setattr(self.settings, name, bool(value))
        save_settings(self.settings)
        self.render_month()

    def _apply_month_display_settings(self) -> None:
        if not self.month_json:
            return
        _apply_payday_offset(self.month_json, self.settings.payday_offset_days)

    def _update_balance_button_text(self) -> None:
        if not hasattr(self, "balance_button"):
            return
        self.balance_button.setText(f"Leave Balances as of {_balance_date_label(self.balance_as_of)}")

    def _refresh_balance_snapshot(self, metadata: dict[str, Any]) -> None:
        self.balance_snapshot = None
        self._update_balance_button_text()
        try:
            year = _year_for_date(self.balance_as_of, metadata)
            if year is not None:
                snapshot = (self.month_json or {}).get("balance_as_of_today")
                if (
                    year == self.display_ledger_year
                    and isinstance(snapshot, dict)
                    and snapshot.get("as_of") == self.balance_as_of.isoformat()
                ):
                    self.balance_snapshot = snapshot
                else:
                    self.balance_snapshot = self.backend.balance(year, as_of=self.balance_as_of.isoformat())
                if year != self.display_ledger_year:
                    try:
                        forecast = self.backend.use_or_lose(year)
                    except BackendError:
                        forecast = {}
                    self.balance_snapshot = {**self.balance_snapshot, "balance_year_forecast": forecast}
        except BackendError:
            self.balance_snapshot = None

    def select_balance_date(self) -> None:
        dialog = SelectDateDialog("Leave Balances as Of", self)
        if dialog.exec() != QDialog.Accepted:
            return
        selected = dialog.selected_date()
        if self._ensure_leave_year(selected) is None:
            return
        self.balance_as_of = selected
        self.refresh()

    def preferences(self) -> None:
        previous_dir = self.settings.data_dir
        dialog = PreferencesDialog(self.settings, self)
        if dialog.exec() == QDialog.Accepted:
            updated = dialog.apply()
            if updated.data_dir != previous_dir:
                explicit = Path(updated.data_dir).expanduser() if updated.data_dir else None
                try:
                    selected = select_store(explicit)
                except OSError as exc:
                    # Restore the working selection in memory and persist nothing.
                    updated.data_dir = previous_dir
                    QMessageBox.critical(None, "Use or Lose Data Directory", str(exc))
                    return
                self._selected_store = selected
            self.settings = updated
            save_settings(self.settings)
            self.backend = self._backend()
            # Apply display-only preferences immediately, even if the backend
            # reload subsequently fails or takes time.
            self.render_month()
            self.refresh()

    def _refresh_yearly_comparison_menu(self, metadata: dict[str, Any] | None = None) -> None:
        if self.yearly_comparison_menu is None:
            return
        self.yearly_comparison_menu.setEnabled(len(_available_leave_years(metadata or self.backend)) > 1)

    def _refresh_chart_visibility(self, metadata: dict[str, Any] | None = None) -> None:
        visible = _visible_categories(metadata or self.backend)
        for category, action in self.leave_chart_actions.items():
            action.setVisible(category in visible)
        for category, action in self.yearly_comparison_actions.items():
            action.setVisible(category in visible)

    def refresh(self) -> None:
        try:
            self.backend = self._backend()
            metadata = self.backend.leave_years()
            self.month_json, self.display_ledger_year = self._load_display_month(metadata)
            self.use_or_lose_json = (
                self.backend.use_or_lose(self.display_ledger_year) if self.display_ledger_year is not None else None
            )
            self._refresh_balance_snapshot(metadata)
            self._refresh_yearly_comparison_menu(metadata)
            self._refresh_chart_visibility(metadata)
        except BackendMissingError:
            QMessageBox.critical(
                self,
                "Backend Missing",
                "The useorlose backend executable could not be found. Open Preferences to set the path.",
            )
            self.preferences()
            return
        except BackendError as exc:
            QMessageBox.warning(self, "Backend Error", str(exc))
            return
        self.render_month()
        self._check_carryover_staleness()

    def _check_carryover_staleness(self) -> None:
        """Surface a warning when a linked year's source changed (spec 02.02)."""
        year = self.display_ledger_year
        if year is None or not self.backend:
            self.carryover_banner.hide()
            return
        try:
            payload = self.backend.carryover_status(year)
        except BackendError:
            self.carryover_banner.hide()
            return
        rows = [row for row in payload.get("rows", []) if row.get("year") == year]
        stale = [row for row in rows if row.get("state") == "stale"]
        if not stale:
            self.carryover_banner.hide()
            return
        self._carryover_status_rows = stale
        row = stale[0]
        openings = ", ".join(
            f"{category} {hours} h"
            for category, hours in (row.get("recomputed_opening_balances") or {}).items()
            if hours
        )
        self.carryover_banner_label.setText(
            f"{row.get('source_year')} changed after {year} was created. "
            f"Recomputed starting balances: {openings}. "
            "Update the starting balance to match, or keep the year as-is."
        )
        self.carryover_banner.show()

    def _review_carryover_change(self) -> None:
        """Show the read-only recomputed numbers for the stale year(s)."""
        rows = self._carryover_status_rows
        if not rows:
            return
        lines = []
        for row in rows:
            lines.append(f"{row.get('source_year')} changed after {row.get('year')} was created:")
            for category, hours in (row.get("recomputed_opening_balances") or {}).items():
                lines.append(f"  {category} recomputed starting balance: {hours} h")
            for reduction in row.get("reductions") or []:
                lines.append(
                    f"  reduction: {reduction.get('category')} {reduction.get('hours')} h ({reduction.get('reason')})"
                )
        lines.append("")
        lines.append("Applying the change opens the carryover reconciliation review.")
        QMessageBox.information(self, "Carryover review", "\n".join(lines))

    def _acknowledge_carryover(self) -> None:
        """Record a reviewed decline so the warning stays silent until a new change."""
        year = self.display_ledger_year
        if year is None or not self.backend:
            return
        try:
            self.backend.acknowledge_carryover(year)
        except BackendError as exc:
            QMessageBox.warning(self, "Backend Error", str(exc))
            return
        self.carryover_banner.hide()
        self._carryover_status_rows = []

    def _load_display_month(self, metadata: dict[str, Any]) -> tuple[dict[str, Any], int | None]:
        dates = list(calendar.Calendar(calendar.SUNDAY).itermonthdates(self.year, self.month))
        active = sorted(
            (start, end, row["leave_year"])
            for start, end, row in _valid_year_ranges(metadata)
            if start <= dates[-1] and end >= dates[0]
        )
        if not active:
            return {
                "year": self.year,
                "month": self.month,
                "days": [
                    {
                        "date": day.isoformat(),
                        "in_display_month": day.month == self.month,
                        "is_today": day == self.today,
                        "entries": [],
                    }
                    for day in dates
                ],
                "pay_periods": [],
            }, None

        if any(end >= next_start for (_, end, _), (next_start, _, _) in zip(active, active[1:])):
            raise BackendError("Overlapping leave years affect this month. Check the stored schedules.")
        focus = (
            self.today
            if (self.year, self.month) == (self.today.year, self.today.month)
            else date(self.year, self.month, 15)
        )
        primary = _year_for_date(focus, metadata) or active[-1][2]
        payloads = {year: self.backend.load_month(year, self.month, calendar_year=self.year) for _, _, year in active}
        result = payloads[primary]
        if len(payloads) > 1:
            days_by_year = {year: {row["date"]: row for row in view["days"]} for year, view in payloads.items()}
            for cell in result["days"]:
                day = date.fromisoformat(cell["date"])
                owner = next((year for start, end, year in active if start <= day <= end), None)
                if owner is not None and owner != primary:
                    cell.update(days_by_year[owner][cell["date"]])
            result["pay_periods"] = sorted(
                [period for view in payloads.values() for period in view["pay_periods"]],
                key=lambda period: period["start"],
            )
        return result, primary

    def render_month(self) -> None:
        if not self.month_json:
            return
        self._apply_month_display_settings()
        self.title_label.setText(f"{calendar.month_name[self.month]} {self.year}")
        self._render_calendar()
        self._render_pay_periods()
        self._render_balances()

    def _render_calendar(self) -> None:
        while self.calendar_layout.count():
            item = self.calendar_layout.takeAt(0)
            widget = item.widget()
            if widget:
                widget.deleteLater()
        headers = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"]
        if self.settings.first_day_of_week == "Monday":
            headers = headers[1:] + headers[:1]
        for index, header in enumerate(headers):
            label = QLabel(header)
            label.setAlignment(Qt.AlignCenter)
            label.setStyleSheet("font-weight: 600; padding: 4px;")
            self.calendar_layout.addWidget(label, 0, index)
        days = list(self.month_json.get("days", []))
        if self.settings.first_day_of_week == "Monday":
            days = _monday_first(days)
        for index, day in enumerate(days):
            row = index // 7 + 1
            col = index % 7
            cell = DayCell(day, self.settings)
            cell.setFont(QFont("monospace", self.settings.font_size))
            cell.clicked.connect(lambda _, selected=day: self.edit_day(selected))
            self.calendar_layout.addWidget(cell, row, col)

    def _render_pay_periods(self) -> None:
        periods = [period for period in self.month_json.get("pay_periods", []) if period.get("touches_display_month")]
        while self.pay_period_layout.count():
            item = self.pay_period_layout.takeAt(0)
            widget = item.widget()
            if widget:
                widget.deleteLater()
        self.pay_period_tables = []
        if not periods:
            self.pay_period_layout.addWidget(QLabel("No pay periods touch this month."))
            self.pay_period_layout.addStretch(1)
            return
        for period in periods:
            title = f"PP {period.get('number') or ''}: {period.get('start') or ''} to {period.get('end') or ''}"
            group = QGroupBox(title)
            group_layout = QVBoxLayout(group)
            pay_date = QLabel(f"Pay date: {period.get('pay_date') or 'Not available'}")
            pay_date.setStyleSheet("color: #475569;")
            group_layout.addWidget(pay_date)

            rows, headers = _pay_period_rows(period)
            table = _PayPeriodTable(len(rows), len(headers), self._refit_pay_period_table)
            table.setHorizontalHeaderLabels(headers)
            table.verticalHeader().setVisible(False)
            _set_table_header_alignments(
                table,
                [TABLE_TEXT_ALIGNMENT] + [TABLE_NUMBER_ALIGNMENT] * (len(headers) - 1),
            )
            table.horizontalHeader().setStretchLastSection(False)
            table.horizontalHeader().setSectionResizeMode(QHeaderView.Fixed)
            table.setSelectionMode(QTableWidget.NoSelection)
            table.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
            for row, values in enumerate(rows):
                self._set_row(
                    table,
                    row,
                    values,
                    [TABLE_TEXT_ALIGNMENT] + [TABLE_NUMBER_ALIGNMENT] * (len(headers) - 1),
                )
            table.resizeRowsToContents()
            group_layout.addWidget(table)
            self.pay_period_layout.addWidget(group)
            self.pay_period_tables.append(table)
            QTimer.singleShot(0, lambda table=table: self._refit_pay_period_table(table))
        note = QLabel(_PAY_PERIOD_USED_NOTE)
        note.setWordWrap(True)
        note.setStyleSheet("color: #475569;")
        self.pay_period_layout.addWidget(note)
        self.pay_period_layout.addStretch(1)

    def _refit_pay_period_table(self, table: QTableWidget) -> None:
        """Size one pay-period table to its measured minima, then fix its height.

        The category column keeps its content/header need; compact numeric
        columns keep theirs. When the sidebar is wide enough the category
        column absorbs the spare space (the old stretch look); when it is not,
        the minima stay and the table scrolls horizontally instead of eliding.
        """
        viewport = table.viewport().width()
        if viewport <= 0:
            return
        category_need = _table_column_text_need(table, 0)
        numeric_widths = [_table_column_text_need(table, column) for column in range(1, table.columnCount())]
        total = category_need + sum(numeric_widths)
        if total <= viewport:
            table.setColumnWidth(0, viewport - sum(numeric_widths))
        else:
            table.setColumnWidth(0, category_need)
        for column, width in enumerate(numeric_widths, start=1):
            table.setColumnWidth(column, width)
        self._refit_pay_period_height(table, viewport)

    def _refit_pay_period_height(self, table: QTableWidget, viewport: int) -> None:
        sections_total = sum(table.columnWidth(column) for column in range(table.columnCount()))
        scrollbar_height = table.horizontalScrollBar().sizeHint().height() if sections_total > viewport else 0
        content_height = table.horizontalHeader().height() + sum(
            table.rowHeight(row) for row in range(table.rowCount())
        )
        table.setFixedHeight(content_height + scrollbar_height + 4)

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        for table in getattr(self, "pay_period_tables", []):
            self._refit_pay_period_table(table)

    def _render_balances(self) -> None:
        snapshot = self.balance_snapshot or {}
        warnings = snapshot.get("warnings", [])
        message = "; ".join(f"{row['code']}: {row.get('message', '')}" for row in warnings)
        if not snapshot:
            message = f"Balances unavailable for {_balance_date_label(self.balance_as_of)}."
        parental = snapshot.get("parental")
        if parental:
            fmla = parental["fmla"]
            period = fmla.get("period")
            message += (
                ("; " if message else "")
                + f"PPL available {_fmt(parental['ppl_available_hours'])} h; usable with FMLA {_fmt(parental['ppl_usable_hours']) or 'N/A'} h. FMLA used {_fmt(fmla['used_hours'])} h, remaining {_fmt(fmla['remaining_hours']) or 'N/A'} h"
            )
            if period:
                message += f" ({period['start_date']} through {period['last_eligible_usage_date']})"
                if period.get("provisional"):
                    message += " [Provisional: scheduled or unresolved usage]"
            for row in parental.get("warnings", []):
                message += "; " + row["message"]
            for window in parental.get("ppl_windows", []):
                message += f"; PPL {window['earned_date']}: last use {window['last_eligible_usage_date']}, unavailable {window['expiration_effective_date']}; scheduled {_fmt(window['scheduled_used_hours'])} h, expired unused {_fmt(window['expired_unused_hours'])} h"
        self.statusBar().showMessage(message)
        self.balance_button.setToolTip(message)
        balance = snapshot.get("balances") or {}
        forecast = snapshot.get("balance_year_forecast", self.use_or_lose_json) or {}
        use_or_lose = forecast.get("use_or_lose")
        if not isinstance(use_or_lose, dict):
            use_or_lose = {}
        if not use_or_lose and "balance_year_forecast" not in snapshot:
            use_or_lose = ((self.month_json or {}).get("projected_balance") or {}).get("use_or_lose") or {}
        self.balance_table.setRowCount(0)
        for category, value in sorted(balance.items()):
            if not _nonzero(value):
                continue
            row = self.balance_table.rowCount()
            self.balance_table.insertRow(row)
            lose = use_or_lose.get("use_or_lose") if category == "annual" else None
            self._set_row(
                self.balance_table,
                row,
                [CATEGORY_LABELS.get(category, ("", category))[1], _fmt(value), _fmt(lose)],
                [TABLE_TEXT_ALIGNMENT, TABLE_NUMBER_ALIGNMENT, TABLE_NUMBER_ALIGNMENT],
            )
        QTimer.singleShot(0, lambda: self._refit_balance_table(self.balance_table))

    def _refit_balance_table(self, table: QTableWidget) -> None:
        """Size the balance columns to their measured minima, then share spare.

        Every column keeps at least its header/body need (I136: on Windows
        the old equal Stretch sections left the FMLA category 96 px short);
        spare width splits with the category column taking one third.
        """
        viewport = table.viewport().width()
        if viewport <= 0:
            return
        needs = [_table_column_text_need(table, column) for column in range(table.columnCount())]
        total = sum(needs)
        if total > viewport:
            for column, need in enumerate(needs):
                table.setColumnWidth(column, need)
            return
        spare = viewport - total
        first = needs[0] + spare // 3
        second = needs[1] + (spare - spare // 3) // 2
        table.setColumnWidth(0, first)
        table.setColumnWidth(1, second)
        table.setColumnWidth(2, viewport - first - second)

    def _set_row(self, table: QTableWidget, row: int, values: list[str], alignments: list[int] | None = None) -> None:
        for column, value in enumerate(values):
            alignment = alignments[column] if alignments and column < len(alignments) else TABLE_TEXT_ALIGNMENT
            table.setItem(row, column, _table_item(value, alignment))

    def edit_day(self, day: dict[str, Any]) -> None:
        selected = date.fromisoformat(str(day["date"]))
        if self._ensure_leave_year(selected) is None:
            return
        dialog = DayEditDialog(day, self)
        if dialog.exec() != QDialog.Accepted:
            return
        # Freeze the form delta for both preview and replay. Comparing against
        # a later CLI read could turn an untouched field into an overwrite.
        values, comments = dialog.changes()
        if not values:
            return
        try:
            preview_payload = self.backend.preview_set_day(str(day["date"]), values, comments=comments)
        except BackendError as exc:
            QMessageBox.warning(self, "Save Failed", str(exc))
            return
        existing = {str(category): float(hours) for category, hours in preview_payload.get("before_values", {}).items()}
        new = {
            str(item["category"]): float(item["value"])
            for item in preview_payload.get("changed", [])
            if "value" in item
        }
        preview = SaveDayPreviewDialog(day, existing, new, self)
        if preview.exec() != QDialog.Accepted:
            return
        # Every reviewed save replays with the returned review identity, so a
        # concurrent edit can never be silently overwritten (CR-H02).
        review_id = preview_payload.get("review_id")
        write_timestamp = preview_payload.get("write_timestamp")
        if not review_id or not write_timestamp:
            QMessageBox.warning(
                self,
                "Save Failed",
                "The backend did not return a review for this change. Review the change again before saving.",
            )
            return
        questions = preview_payload.get("questions") or []
        acknowledge = False
        if questions:
            if (
                QMessageBox.question(
                    self,
                    "Check FMLA Tracking",
                    questions[0].get("message")
                    or "PPL automatically consumes FMLA. Confirm these manual FMLA hours represent "
                    "additional non-PPL usage on this date.",
                    QMessageBox.Yes | QMessageBox.No,
                    QMessageBox.No,
                )
                != QMessageBox.Yes
            ):
                return
            acknowledge = True
        try:
            self.backend.set_day(
                str(day["date"]),
                values,
                comments=comments,
                acknowledge_fmla_overlap=acknowledge,
                expected_review_id=review_id,
                write_timestamp=write_timestamp,
            )
        except BackendError as exc:
            if "STALE_REVIEW" in str(exc):
                QMessageBox.warning(self, "Save Failed", "The reviewed change is no longer current. Review it again.")
            else:
                QMessageBox.warning(self, "Save Failed", str(exc))
            return
        self.refresh()

    def previous_month(self) -> None:
        self.month -= 1
        if self.month < 1:
            self.month = 12
            self.year -= 1
        self.refresh()

    def next_month(self) -> None:
        self.month += 1
        if self.month > 12:
            self.month = 1
            self.year += 1
        self.refresh()

    def go_today(self) -> None:
        self.today = date.today()
        if self._ensure_leave_year(self.today) is None:
            return
        self.balance_as_of = self.today
        self.year = self.today.year
        self.month = self.today.month
        self.refresh()

    def select_month(self) -> None:
        dialog = SelectMonthDialog(self.year, self.month, self)
        if dialog.exec() != QDialog.Accepted:
            return
        self.year, self.month = dialog.selected_year_month()
        self.refresh()

    def _ensure_leave_year(self, selected: date, metadata: dict[str, Any] | None = None) -> int | None:
        """Resolve inclusive ledger dates, with confirmed setup for a current or future gap."""
        try:
            metadata = self.backend.leave_years() if metadata is None else metadata
            while (owner := _year_for_date(selected, metadata)) is None:
                if selected < date.today():
                    QMessageBox.warning(
                        self, "Leave Year Unavailable", f"No leave year contains {selected.isoformat()}."
                    )
                    return None
                earlier = [(end, row) for _, end, row in _valid_year_ranges(metadata) if end < selected]
                predecessor = max(earlier, key=lambda pair: pair[0])[1] if earlier else None
                proposed_year = predecessor["leave_year"] + 1 if predecessor else selected.year
                if not 1900 <= proposed_year <= 9998 or any(
                    row["leave_year"] == proposed_year for row in metadata["years"]
                ):
                    raise BackendError(
                        f"No leave year contains {selected.isoformat()}, and the proposed leave year "
                        f"{proposed_year} cannot be created. Check the existing files and schedules."
                    )
                if (
                    QMessageBox.question(
                        self,
                        "Create a Leave Year",
                        f"No leave year contains {selected.isoformat()}. Set up leave year {proposed_year}?",
                        QMessageBox.Yes | QMessageBox.No,
                        QMessageBox.Yes,
                    )
                    != QMessageBox.Yes
                ):
                    return None
                if not self._create_leave_year(target=selected, proposed_year=proposed_year, predecessor=predecessor):
                    return None
                metadata = self.backend.leave_years()
                if not any(row["leave_year"] == proposed_year and row["valid"] for row in metadata["years"]):
                    raise BackendError(f"The new leave year {proposed_year} could not be verified.")
            return owner
        except (BackendError, ValueError) as exc:
            QMessageBox.warning(self, "Leave Year Unavailable", str(exc))
            return None

    def _create_leave_year(
        self,
        *,
        target: date | None = None,
        proposed_year: int | None = None,
        predecessor: dict[str, Any] | None = None,
    ) -> dict[str, Any] | None:
        dialog = StartYearDialog(self, backend=self.backend, proposed_year=proposed_year, predecessor=predecessor)
        if dialog.exec() != QDialog.Accepted:
            return None
        manual = dialog.mode.currentData() == "manual"
        options = dialog.creation_options()
        preview = dialog.preview_payload
        try:
            if target is not None:
                preview = preview or self.backend.preview_year(**options)
                start = date.fromisoformat(preview["leave_year_start"])
                end = date.fromisoformat(preview["leave_year_end"])
                if start > target or (end < target and target.year <= options["year"]):
                    raise BackendError(f"The proposed schedule does not reach {target.isoformat()}.")
                if predecessor and start != date.fromisoformat(predecessor["end_date"]) + timedelta(days=1):
                    raise BackendError("Start the new leave year the day after the preceding ledger ends.")
                if any(
                    start <= existing_end and existing_start <= end
                    for existing_start, existing_end, _ in _valid_year_ranges(self.backend.leave_years())
                ):
                    raise BackendError("The proposed schedule overlaps an existing leave year.")
            confirmation = (
                MANUAL_YEAR_WARNING if manual else "Carry Over From Previous Leave Year using the reviewed CLI preview."
            )
            if preview:
                confirmation += f"\n\n{preview['leave_year_start']} through {preview['leave_year_end']}."
                options["expected_fingerprint"] = preview["preview_fingerprint"]
            confirmation += f"\n\nCreate Leave Year {dialog.year.value()}?"
            if QMessageBox.question(self, "Create Leave Year", confirmation) != QMessageBox.Yes:
                return None
            if manual:
                self.backend.init_year(**options)
            else:
                if not preview:
                    raise BackendError("Preview the selected predecessor before creating the year.")
                self.backend.create_carryover_year(**options)
        except (BackendError, KeyError, ValueError) as exc:
            QMessageBox.warning(self, "Create Failed", str(exc))
            return None
        return options

    def new_leave_year(self) -> None:
        options = self._create_leave_year()
        if options is None:
            return
        start = (
            date.fromisoformat(options["leave_year_start"])
            if "leave_year_start" in options
            else date(options["year"], 1, 1)
        )
        self.balance_as_of = date.today()
        self.year, self.month = start.year, start.month
        self.refresh()

    def reconcile_carryover(self) -> None:
        year = self.display_ledger_year or self.year
        dialog = CarryoverReconciliationDialog(self.backend, year, self)
        if dialog.exec() != QDialog.Accepted or not dialog.preview_payload:
            return
        try:
            self.backend.reconcile_carryover(
                year, preview=False, expected_fingerprint=dialog.preview_payload["preview_fingerprint"]
            )
        except BackendError as exc:
            QMessageBox.warning(self, "Reconciliation Failed", str(exc))
            return
        self.refresh()

    def validate_data(self) -> None:
        try:
            payload = self.backend.validate()
        except BackendError as exc:
            QMessageBox.warning(self, "Validation Failed", str(exc))
            return
        QMessageBox.information(
            self, "Validate Data", "Data is valid." if payload.get("ok") else "Validation found issues."
        )

    def export_data(self) -> None:
        from useorlose.exporting import external_export_destination

        path, _ = QFileDialog.getSaveFileName(
            self, "Save Backup Outside the Data Folder", "useorlose_backup.json", "JSON files (*.json)"
        )
        if not path:
            return
        try:
            external_export_destination(path, self.backend.data_directory())
            self.backend.run_text(["export-data", "--output", path], readonly=True)
        except (BackendError, ValueError, OSError) as exc:
            QMessageBox.warning(self, "Export Failed", str(exc))
            return
        QMessageBox.information(self, "Export Use or Lose Data", "Export complete.")

    def _select_import_mode(self) -> str | None:
        prompt = QMessageBox(self)
        prompt.setWindowTitle("Import Use or Lose Data")
        prompt.setIcon(QMessageBox.Question)
        prompt.setText("How should the selected backup be imported?")
        prompt.setInformativeText(
            "Merge adds missing transactions to compatible leave years and stops for accounting conflicts.\n\n"
            "Replace restores the selected backup over matching files. Current files are backed "
            "up first."
        )
        merge_button = prompt.addButton("Merge", QMessageBox.AcceptRole)
        replace_button = prompt.addButton("Replace", QMessageBox.DestructiveRole)
        prompt.addButton(QMessageBox.Cancel)
        prompt.exec()
        selected_button = prompt.clickedButton()
        if selected_button is merge_button:
            return "--merge"
        if selected_button is replace_button:
            return "--overwrite"
        return None

    def _offer_import_recovery(self) -> None:
        result = QMessageBox.question(
            self,
            "Recover Interrupted Import",
            "A backup import was interrupted. Restore the complete datastore from before the import?",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if result == QMessageBox.Yes:
            try:
                self.backend.recover_import()
            except BackendError as exc:
                QMessageBox.warning(self, "Recovery Failed", str(exc))
                return
            self.start_initial_load()

    def _review_import(self, preview: dict[str, Any], mode: str) -> str | None:
        dialog = QMessageBox(self)
        dialog.setWindowTitle("Review Backup Import")
        dialog.setTextFormat(Qt.PlainText)
        if preview["status"] == "blocked":
            conflicts = preview["conflicts"]
            details = []
            for conflict in conflicts:
                current = conflict.get("current", {}).get("balance")
                incoming = conflict.get("incoming", {}).get("balance")
                if current is not None and incoming is not None:
                    category = _category_display_text(conflict["category"])
                    details.append(
                        f"{category} on {conflict['date']} is {current:g} h in your current data "
                        f"and {incoming:g} h in the backup."
                    )
                else:
                    details.append(conflict["message"])
            dialog.setIcon(QMessageBox.Warning)
            dialog.setText("The import was blocked. Your data was not changed.\n\n" + "\n".join(details[:8]))
            keep = dialog.addButton("Keep current data", QMessageBox.RejectRole)
            dialog.setDefaultButton(keep)
            replace = (
                dialog.addButton("Review Replace", QMessageBox.ActionRole)
                if mode == "--merge" and all(row["code"] in MERGE_CONFLICT_CODES for row in conflicts)
                else None
            )
            dialog.exec()
            return "--overwrite" if replace is not None and dialog.clickedButton() is replace else None

        actions = {"add": "Add", "replace": "Replace", "merge": "Merge", "keep": "Keep", "unchanged": "Already current"}
        lines = []
        for change in preview["changes"]:
            line = f"{actions[change['action']]} {change['file']}"
            if "added_records" in change:
                line += f" (+{change['added_records']} / −{change['removed_records']} records)"
            lines.append(line)
        lines.extend(f"Keep current transaction {row['leave_year']}:{row['id']}" for row in preview["warnings"])
        dialog.setText("Replace included files?" if mode == "--overwrite" else "Merge the reviewed changes?")
        if mode == "--overwrite":
            dialog.setInformativeText("Matching current files will be backed up first. Other files are kept.")
        dialog.setDetailedText("\n".join(lines))
        if lines:
            details = "\n".join(lines[:8]) + ("\nOpen Details for the complete list." if len(lines) > 8 else "")
            dialog.setInformativeText((dialog.informativeText() + "\n\n" + details).strip())
        dialog.setStandardButtons(QMessageBox.Ok | QMessageBox.Cancel)
        dialog.setDefaultButton(QMessageBox.Cancel)
        return mode if dialog.exec() == QMessageBox.Ok else None

    def import_data(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Import Use or Lose Data", "", "JSON files (*.json)")
        if not path:
            return
        import_option = self._select_import_mode()
        if import_option is None:
            return

        try:
            while import_option:
                preview = self.backend.preview_import(path, import_option)
                if any(
                    row["code"] == "RECOVERY_REQUIRED" and "import-data --recover" in row["message"]
                    for row in preview["conflicts"]
                ):
                    self._offer_import_recovery()
                    return
                confirmed = self._review_import(preview, import_option)
                if confirmed and confirmed == import_option and preview["status"] == "ready":
                    self.backend.apply_import(path, import_option, preview["preview_fingerprint"])
                    self.refresh()
                    return
                import_option = confirmed
        except (BackendError, KeyError, TypeError) as exc:
            QMessageBox.warning(self, "Import Failed", str(exc))
            return

    def import_wms_http_leave_report(self) -> None:
        if (
            QMessageBox.warning(
                self,
                "Experimental WMS Import",
                "This importer is experimental. Please report problems as GitHub issues. If the report "
                "does not contain information you consider private, attaching the original HTML file "
                "will make the issue much easier to diagnose.",
                QMessageBox.Ok | QMessageBox.Cancel,
                QMessageBox.Ok,
            )
            != QMessageBox.Ok
        ):
            return
        path, _ = QFileDialog.getOpenFileName(
            self,
            "Import FRC-E WMS HTTP Leave Report",
            "",
            "HTML files (*.html *.htm)",
        )
        if not path:
            return
        if (
            QMessageBox.question(
                self,
                "Import FRC-E WMS HTTP Leave Report",
                "This will overwrite matching leave transactions from the selected WMS report. Continue?",
            )
            != QMessageBox.Yes
        ):
            return
        try:
            self.backend.run_text(["import-wms-http", "--input", path])
        except BackendError as exc:
            DiagnosticDialog("WMS Import Failed", str(exc), self).exec()
            return
        self.refresh()

    def change_accrual(self) -> None:
        dialog = ChangeAccrualDialog(self)
        if dialog.exec() != QDialog.Accepted:
            return
        effective_date = dialog.selected_effective_date()
        if self._ensure_leave_year(date.fromisoformat(effective_date)) is None:
            return
        try:
            self.backend.accrual_change(
                as_of=effective_date,
                hours=dialog.selected_hours(),
                category="annual",
            )
        except BackendError as exc:
            QMessageBox.warning(self, "Change Accrual", str(exc))
            return
        self.refresh()

    def force_leave_balance(self) -> None:
        dialog = ForceBalanceDialog(self)
        if dialog.exec() != QDialog.Accepted:
            return
        values = dialog.values()
        if self._ensure_leave_year(date.fromisoformat(values["date"])) is None:
            return
        try:
            result = self.backend.force_balance(**values)
        except BackendError as exc:
            QMessageBox.warning(self, "Force Leave Balance", str(exc))
            return
        QMessageBox.information(
            self,
            "Force Leave Balance",
            f"{_category_display_text(str(result.get('category', '')))} was set to "
            f"{format_hours(float(result.get('forced_balance', 0.0)))} hours as of {result.get('date', '')}.",
        )
        self.refresh()

    def _update_check_is_due(self, now: datetime | None = None) -> bool:
        now = now or datetime.now(timezone.utc)
        try:
            previous = datetime.fromisoformat(self.settings.last_update_check_utc)
            if previous.tzinfo is None:
                previous = previous.replace(tzinfo=timezone.utc)
        except (TypeError, ValueError):
            return True
        return now - previous >= timedelta(hours=24)

    def check_for_updates_periodically(self) -> None:
        if self.settings.automatic_update_checks and self._update_check_is_due():
            self._perform_update_check(interactive=False)

    def check_for_updates(self) -> None:
        self._perform_update_check(interactive=True)

    def _perform_update_check(self, *, interactive: bool) -> None:
        self.settings.last_update_check_utc = datetime.now(timezone.utc).isoformat()
        save_settings(self.settings)
        try:
            result = self.backend.check_for_updates()
        except BackendError as exc:
            if interactive:
                QMessageBox.warning(self, "Check for Updates", str(exc))
            return
        if result.get("status") != "ok":
            if interactive:
                QMessageBox.information(
                    self, "Check for Updates", str(result.get("message", "Update check unavailable."))
                )
            return
        latest = str(result.get("latest_version") or "")
        latest_build = str(result.get("latest_build") or "")
        current_build = str(result.get("current_build") or "")
        notification_id = latest_build or latest
        if result.get("update_available"):
            if not interactive and notification_id == self.settings.last_update_notified_version:
                return
            latest_label = latest
            if latest_build and latest_build[:8] not in latest_label:
                latest_label = f"{latest_label} ({latest_build[:8]})"
            installed_label = str(result.get("current_version", ""))
            if current_build and current_build[:8] not in installed_label:
                installed_label = f"{installed_label} ({current_build[:8]})"
            QMessageBox.information(
                self,
                "Use or Lose Update Available",
                f"Use or Lose {latest_label} is available (installed: {installed_label}).\n\n"
                f"Download: {result.get('release_url', '')}\n\n{result.get('instructions', '')}",
            )
            self.settings.last_update_notified_version = notification_id
            save_settings(self.settings)
        elif interactive:
            QMessageBox.information(self, "Check for Updates", "This installation is up to date.")

    def _expiration_payload(self) -> dict[str, Any] | None:
        if not hasattr(self.backend, "expirations"):
            return None
        try:
            return self.backend.expirations(self.year)
        except BackendError:
            return None

    def show_expirations(self) -> None:
        payload = self._expiration_payload()
        if payload is None:
            QMessageBox.warning(self, "Expiring Leave Status", "Expiration status could not be loaded.")
            return
        ExpirationStatusDialog(payload, self.settings.expiration_reminder_pay_periods, self).exec()

    def check_expiration_reminders(self) -> None:
        today_text = date.today().isoformat()
        if self.settings.last_expiration_reminder_date == today_text:
            return
        payload = self._expiration_payload()
        if payload is None:
            return
        limits = self.settings.expiration_reminder_pay_periods
        if not limits:
            return
        urgent = [
            row
            for row in payload.get("lots", [])
            if float(row.get("remaining_hours", 0.0)) > 0 and int(row.get("pay_periods_remaining", 0)) <= max(limits)
        ]
        if not urgent:
            return
        total = sum(float(row.get("remaining_hours", 0.0)) for row in urgent)
        QMessageBox.warning(
            self,
            "Expiring Leave Reminder",
            f"{format_hours(total)} hours are due to expire within {max(limits)} pay periods. "
            "Open Tools > Expiring Leave Status for lot details.",
        )
        self.settings.last_expiration_reminder_date = today_text
        save_settings(self.settings)

    def _snapshot_files(self) -> dict[str, Any]:
        """One locked, checked copy of the canonical store files for drawing.

        The GUI passes its original ``Selection`` (never reselected from
        disk); a default selection without a valid session refuses with the
        reselect guidance. With no ``Selection`` the configured data
        directory is read as an explicit path (direct GUI construction).
        """
        selected = self._selected_store
        if selected is not None:
            if selected.default and selected.session is None:
                raise BackendError(selected.write_error or RESELECT_FOLDER)
            return read_desktop_snapshot(selected.path, selection=selected)
        backend = getattr(self, "backend", None)
        data_dir = backend.data_directory() if backend else get_default_data_dir()
        return read_desktop_snapshot(data_dir)

    def _render_balance_png(self, category: str) -> bytes:
        files = self._snapshot_files()
        year = self.display_ledger_year if self.display_ledger_year is not None else self.year
        request = ReportRequest(family="balance", year=year, cutoff=self.today.isoformat(), category=category)
        result = build_report(files, request, local_date=self.today.isoformat())
        return render_png(result_payload(result, profile="balance-1610"))

    def _render_comparison_png(self, category: str, as_of: str) -> bytes:
        files = self._snapshot_files()
        request = ReportRequest(family="comparison", cutoff=as_of, category=category)
        result = build_report(files, request, local_date=self.today.isoformat())
        return render_png(result_payload(result, profile="balance-1610"))

    def open_leave_chart(self, app_name: str, label: str) -> None:
        category = CHART_APP_CATEGORIES.get(app_name)
        if category is None:
            QMessageBox.warning(self, f"{label} Chart", f"Unsupported chart: {app_name}.")
            return
        try:
            data = self._render_balance_png(category)
        except (ReadApiError, OSError, ValueError, BackendError) as exc:
            QMessageBox.warning(self, f"{label} Chart", str(exc))
            return
        pixmap = QPixmap()
        if not pixmap.loadFromData(data):
            QMessageBox.warning(self, f"{label} Chart", "Chart image could not be loaded.")
            return
        dialog = LeaveChartDialog(label, pixmap, self, png_bytes=data)
        self._leave_chart_windows.append(dialog)

        def _cleanup() -> None:
            if dialog in self._leave_chart_windows:
                self._leave_chart_windows.remove(dialog)

        dialog.finished.connect(lambda _: _cleanup())
        dialog.show()

    def open_analytics(self) -> None:
        self._launch_analytics()

    def open_planning(self) -> None:
        self._launch_analytics(view="planning")

    def _launch_analytics(self, *, view: str | None = None) -> None:
        try:
            analytics = find_analytics()
            backend = self.backend.executable_path()
        except BackendError as exc:
            QMessageBox.warning(self, "Use or Lose Analytics", str(exc))
            return
        command = [
            str(analytics),
            "--backend",
            str(backend),
            "--year",
            str(self.year),
            "--font-size",
            str(self.settings.font_size),
        ]
        command.extend(["--data-dir", str(self.backend.data_directory())])
        if view != "planning" and self.settings.pdf_export_folder:
            command.extend(["--pdf-folder", self.settings.pdf_export_folder])
        if view is not None:
            command.extend(["--view", view])
        try:
            process = subprocess.Popen(command)
        except OSError as exc:
            QMessageBox.warning(self, "Use or Lose Analytics", str(exc))
            return
        self._analytics_processes.append(process)

    def open_yearly_leave_comparison(self, app_name: str, label: str, category: str) -> None:
        dialog = SelectDateDialog(f"{label} Comparison", self)
        if dialog.exec() != QDialog.Accepted:
            return
        try:
            data = self._render_comparison_png(category, dialog.selected_date().isoformat())
        except (ReadApiError, OSError, ValueError, BackendError) as exc:
            QMessageBox.warning(self, f"{label} Comparison", str(exc))
            return
        pixmap = QPixmap()
        if not pixmap.loadFromData(data):
            QMessageBox.warning(self, f"{label} Comparison", "Chart image could not be loaded.")
            return
        chart_dialog = LeaveChartDialog(f"{label} Comparison", pixmap, self, png_bytes=data)
        self._leave_chart_windows.append(chart_dialog)

        def _cleanup() -> None:
            if chart_dialog in self._leave_chart_windows:
                self._leave_chart_windows.remove(chart_dialog)

        chart_dialog.finished.connect(lambda _: _cleanup())
        chart_dialog.show()

    def _calendar_pdf_bytes(self) -> bytes:
        """Render the displayed month to the shared US Letter calendar PDF."""
        files = self._snapshot_files()
        first_weekday = 0 if self.settings.first_day_of_week == "Monday" else 6
        year = self.display_ledger_year if self.display_ledger_year is not None else self.year
        return render_calendar_pdf(
            files,
            year,
            self.month,
            local_date=self.today.isoformat(),
            first_weekday=first_weekday,
            calendar_year=self.year,
        )

    def print_preview(self) -> None:
        try:
            data = self._calendar_pdf_bytes()
        except (ReadApiError, OSError, ValueError, BackendError) as exc:
            QMessageBox.warning(self, "Print Preview", str(exc))
            return
        with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as handle:
            handle.write(data)
            path = Path(handle.name)
        document = QPdfDocument(self)
        try:
            if document.load(str(path)) != QPdfDocument.Error.None_:
                QMessageBox.warning(self, "Print Preview", "The month report could not be previewed.")
                return
        finally:
            path.unlink(missing_ok=True)

        preview = QPrintPreviewDialog(self)

        def _paint(printer: QPrinter) -> None:
            image = document.render(0, document.pagePointSize(0).toSize() * 2)
            painter = QPainter(printer)
            try:
                target = printer.pageLayout().paintRectPixels(printer.resolution())
                scaled = image.scaled(target.size(), Qt.KeepAspectRatio, Qt.SmoothTransformation)
                painter.drawImage(
                    target.x() + max(0, (target.width() - scaled.width()) // 2),
                    target.y() + max(0, (target.height() - scaled.height()) // 2),
                    scaled,
                )
            finally:
                painter.end()

        preview.paintRequested.connect(_paint)
        preview.exec()

    def print_month(self) -> None:
        try:
            data = self._calendar_pdf_bytes()
        except (ReadApiError, OSError, ValueError, BackendError) as exc:
            QMessageBox.warning(self, "Print Month", str(exc))
            return
        with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as handle:
            handle.write(data)
            path = Path(handle.name)
        try:
            _print_file_to_os(path)
        except OSError as exc:
            QMessageBox.warning(self, "Print Month", f"Could not send the month report to the printer: {exc}")
        finally:
            path.unlink(missing_ok=True)

    def save_pdf(self) -> None:
        folder = self.settings.pdf_export_folder or str(Path.home())
        default = str(Path(folder) / calendar_pdf_file_name(self.today.isoformat()))
        path, _ = QFileDialog.getSaveFileName(self, "Save Month as PDF", default, "PDF files (*.pdf)")
        if not path:
            return
        try:
            data = self._calendar_pdf_bytes()
            selected = getattr(self, "_selected_store", None)
            if selected is not None:
                data_dir = selected.path
            else:
                backend = getattr(self, "backend", None)
                data_dir = backend.data_directory() if backend else None
            with export_file(path, data_dir) as destination:
                destination.write_bytes(data)
        except (ReadApiError, OSError, ValueError, BackendError) as exc:
            QMessageBox.warning(self, "Save Month", str(exc))

    def open_user_manual(self) -> None:
        """Open the online user manual in the default browser (issue #3).

        The bundled offline help is removed; when the browser cannot be
        launched, show the manual URL so the user can reach it manually.
        """
        if not webbrowser.open(OFFICIAL_USER_MANUAL_URL):
            QMessageBox.warning(
                self,
                "User Manual",
                "Your browser could not be opened. The user manual is available at:\n" + OFFICIAL_USER_MANUAL_URL,
            )

    def open_project_website(self) -> None:
        webbrowser.open(OFFICIAL_PROJECT_URL)

    def about_gui(self) -> None:
        self._show_html_file("about-useorlose-calendar.html", "About Use or Lose Calendar")

    def _show_html_file(self, filename: str, title: str) -> None:
        path = help_file(filename)
        dialog = QDialog(self)
        dialog.setWindowTitle(title)
        dialog.resize(760, 620)
        layout = QVBoxLayout(dialog)
        browser = QTextBrowser()
        browser.setOpenExternalLinks(True)
        if path.exists():
            if filename == "about-useorlose-calendar.html":
                browser.document().addResource(
                    QTextDocument.ImageResource,
                    QUrl("qrc:/about-useorlose-calendar-logo"),
                    QPixmap(str(asset_file("useorlose-logo.png"))),
                )
            browser.document().setBaseUrl(help_base_url(filename))
            browser.setHtml(path.read_text(encoding="utf-8"))
        else:
            browser.setHtml(f"<h1>{html.escape(title)}</h1><p>Help file was not found.</p>")
        layout.addWidget(browser)
        dialog.exec()

    def change_leave_year(self) -> None:
        years = _available_leave_years(self.backend)
        if not years:
            QMessageBox.warning(self, "Change Leave Year", "No leave year files were found.")
            return

        dialog = ChangeLeaveYearDialog(years, self.year, self)
        if dialog.exec() != QDialog.Accepted:
            return
        self.balance_as_of = date.today()
        self.year = dialog.selected_year()
        self.refresh()

    def show_abbreviations(self) -> None:
        AbbreviationsDialog(self).exec()

    def view_leave_transactions(self) -> None:
        today = date.today()
        start_default = date(self.year, self.month, 1)
        end_default = date(self.year, self.month, calendar.monthrange(self.year, self.month)[1])
        if end_default > today:
            end_default = today

        dialog = TransactionDateRangeDialog(start_default, end_default, self)
        if dialog.exec() != QDialog.Accepted:
            return

        start_date, end_date = dialog.selected_dates()
        if end_date < start_date:
            QMessageBox.warning(self, "View Leave Transactions", "The end date must be on or after the start date.")
            return

        try:
            transactions = self._transactions_in_range(start_date, end_date)
        except BackendError as exc:
            QMessageBox.warning(self, "View Leave Transactions", str(exc))
            return

        if not transactions:
            QMessageBox.information(
                self, "View Leave Transactions", "No leave transactions were found for that date range."
            )
            return

        LeaveTransactionsDialog(start_date, end_date, transactions, self).exec()

    def _transactions_in_range(self, start_date: date, end_date: date) -> list[dict[str, Any]]:
        years = _available_leave_years(self.backend)
        if not years:
            years = [self.year]

        rows: list[dict[str, Any]] = []
        for year in years:
            for transaction in self.backend.list_transactions(year):
                try:
                    transaction_date = date.fromisoformat(str(transaction.get("date", "")))
                except ValueError:
                    continue
                if transaction_date < start_date or transaction_date > end_date:
                    continue
                if not _nonzero(transaction.get("hours")):
                    continue
                rows.append(transaction)

        rows.sort(key=lambda transaction: (str(transaction.get("date", "")), str(transaction.get("id", ""))))
        return rows

    def about_backend(self) -> None:
        try:
            version = self.backend.version()
            executable = self.backend.executable_path()
        except BackendError as exc:
            QMessageBox.warning(self, "About useorlose Backend", f"Backend information could not be read.\n\n{exc}")
            return
        QMessageBox.information(self, "About useorlose Backend", f"{version}\n\nExecutable: {executable}")


def _monday_first(days: list[dict[str, Any]]) -> list[dict[str, Any]]:
    rows = [days[index : index + 7] for index in range(0, len(days), 7)]
    reordered: list[dict[str, Any]] = []
    for row in rows:
        if len(row) == 7:
            reordered.extend(row[1:] + row[:1])
        else:
            reordered.extend(row)
    return reordered


# The exact note the desktop month-view tables render once in the section
# footer (issue #214; owner-directed, 2026-12-26).
_PAY_PERIOD_USED_NOTE = (
    "Used shows leave you took or tracked. Other shows adjustments and hours "
    "that expired, were forfeited, were paid out, or became unavailable. "
    "Those losses do not count toward FMLA."
)


def _exact_hours(value: Any) -> Decimal:
    """The decimal reading of one stored hour quantity.

    Decimal inputs are preserved exactly; floats are read through ``str``
    so the shortest decimal representation decides display ties (the same
    rule the D4 formatter applies). Never ``Decimal(float)``: that would
    carry the binary approximation into the tie decision.
    """
    if isinstance(value, Decimal):
        return value
    return Decimal(str(value))


def _fmt_signed(value: Any) -> str:
    """Signed hour text for the Other column: D4 rounding from the exact
    unrounded value with the sign kept (reductions negative, increases
    positive); zero blank and never a negative zero."""
    try:
        number = _exact_hours(value)
    except (TypeError, ValueError, InvalidOperation):
        return ""
    if abs(number) < Decimal("0.000000001"):
        return ""
    return format_hours_compact(number)


def _pay_period_rows(period: dict[str, Any]) -> tuple[list[list[str]], list[str]]:
    """The month popup table rows for one period.

    With a movement breakdown the columns are Leave Category | Earned |
    Used | Other | Balance: Used counts only taken/tracked hours (including
    existing FMLA tracking rows) and Other is the signed adjustment minus
    the hours that expired, were forfeited, were paid out or became
    unavailable - the raw buckets subtracted in exact decimal arithmetic
    before display rounding, so an exact D4 tie can never drift; a category
    missing from the breakdown has zero movement (never the legacy
    gross-Used fallback). A breakdown is "supplied" whenever the
    ``movements`` key exists, even when its map is empty - only a response
    without the key keeps the legacy totals[category].used fallback, with
    no Other inferred. When every displayed Other cell would round to zero
    the whole Other column is dropped. A loss-only bank stays visible even
    when its closing balance is zero.
    """
    totals = period.get("totals") or {}
    balances = period.get("ending_balances") or {}
    movements = period.get("movements")
    has_breakdown = movements is not None
    movement_entries = movements or {}
    categories = sorted({*totals, *balances, *movement_entries})
    rows: list[list[str]] = []
    other_values: list[Decimal] = []
    for category in categories:
        entry = movement_entries.get(category) or {}
        category_totals = totals.get(category) or {}
        earned = _fmt(category_totals.get("earned"))
        if has_breakdown:
            used = _fmt(float(entry.get("used") or 0.0) if entry else 0.0)
            other_raw = (
                _exact_hours(entry.get("adjustment") or 0.0)
                - _exact_hours(entry.get("expired") or 0.0)
                - _exact_hours(entry.get("forfeited") or 0.0)
                - _exact_hours(entry.get("paid_out") or 0.0)
                - _exact_hours(entry.get("availability_only") or 0.0)
                if entry
                else Decimal(0)
            )
            other = _fmt_signed(other_raw)
        else:
            used = _fmt(category_totals.get("used"))
            other_raw = Decimal(0)
            other = ""
        other_values.append(other_raw)
        balance = _fmt(balances.get(category))
        # A row stays visible when it displays earned/used/balance text, or
        # when its Other cell would display a nonzero value (a sub-cent
        # Other that rounds to zero never keeps an otherwise-empty row).
        if not any((earned, used, balance)) and not (has_breakdown and abs(other_raw) >= Decimal("0.005")):
            continue
        label = CATEGORY_LABELS.get(category, (category, category))[1]
        rows.append([label, earned, used, other, balance])
    # One shared decision across the table's rows: the Other column renders
    # only when some displayed Other cell would not round to zero (D4).
    show_other = any(abs(value) >= Decimal("0.005") for value in other_values)
    if show_other:
        headers = ["Leave Category", "Earned", "Used", "Other", "Balance"]
    else:
        headers = ["Leave Category", "Earned", "Used", "Balance"]
        rows = [[label, earned, used, balance] for label, earned, used, _other, balance in rows]
    return rows, headers


def _apply_payday_offset(month_json: dict[str, Any], payday_offset_days: int) -> dict[str, Any]:
    pay_dates: set[str] = set()
    for period in month_json.get("pay_periods", []):
        end_value = period.get("end_date") or period.get("end")
        if not end_value:
            continue
        try:
            end_date = date.fromisoformat(str(end_value))
        except ValueError:
            continue
        pay_date = calculate_pay_date(end_date, payday_offset_days).isoformat()
        period["pay_date"] = pay_date
        pay_dates.add(pay_date)

    month_json["pay_dates"] = sorted(pay_dates)
    for day in month_json.get("days", []):
        day["is_payday"] = str(day.get("date")) in pay_dates
    return month_json
