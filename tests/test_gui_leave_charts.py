import hashlib
import json
import os
import sys
from datetime import date
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import Qt
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import QApplication, QFileDialog, QMessageBox

from useorlose_gui.chart_windows import LeaveChartDialog
from useorlose_gui.main_window import MainWindow
from useorlose_gui.settings import GuiSettings

REPO = Path(__file__).resolve().parents[1]
CALENDAR_FIXTURE = REPO / "android" / "qa" / "fixtures" / "calendar-2026"
GOLDEN_MANIFEST = REPO / "tests" / "goldens" / "renderer" / "manifest.json"


def _golden_sha256(entry_id: str) -> str:
    manifest = json.loads(GOLDEN_MANIFEST.read_text(encoding="utf-8"))
    return next(entry["sha256"] for entry in manifest["entries"] if entry["id"] == entry_id)


def _window_with_fixture(monkeypatch) -> MainWindow:
    _application()
    monkeypatch.setattr(MainWindow, "refresh", lambda self: None)
    monkeypatch.setattr(
        "useorlose_gui.main_window.load_settings",
        lambda: GuiSettings(data_dir=str(CALENDAR_FIXTURE)),
    )
    window = MainWindow()
    window.year = 2026
    window.month = 1
    window.today = date(2026, 1, 16)
    return window


def _application() -> QApplication:
    return QApplication.instance() or QApplication([])


def test_analysis_menu_includes_leave_charts_submenu(monkeypatch):
    _application()
    monkeypatch.setattr(MainWindow, "refresh", lambda self: None)
    window = MainWindow()

    view_action = next(action for action in window.menuBar().actions() if action.text() == "Analysis")
    leave_charts_action = next(
        action for action in view_action.menu().actions() if action.menu() and action.text() == "Leave Charts"
    )
    labels = [action.text() for action in leave_charts_action.menu().actions()]

    assert labels == [
        "Annual Leave Balance",
        "Sick Leave Balance",
        "Credit Hours Balance",
        "Comp Time Balance",
        "Travel Comp Balance",
        "Time Off Award Balance",
    ]


def test_analysis_menu_includes_yearly_leave_comparison_submenu(monkeypatch):
    _application()
    monkeypatch.setattr(MainWindow, "refresh", lambda self: None)
    window = MainWindow()

    view_action = next(action for action in window.menuBar().actions() if action.text() == "Analysis")
    yearly_comparison_action = next(
        action
        for action in view_action.menu().actions()
        if action.menu() and action.text() == "Yearly Leave Comparison"
    )
    labels = [action.text() for action in yearly_comparison_action.menu().actions()]

    assert labels == [
        "Annual Leave Comparison",
        "Sick Leave Comparison",
        "Credit Hours Comparison",
        "Comp Time Comparison",
        "Travel Comp Comparison",
        "Time Off Award Comparison",
        "Overtime Worked Comparison",
    ]


def test_yearly_leave_comparison_submenu_is_disabled_with_one_leave_year(monkeypatch, tmp_path):
    _application()
    leave_years = tmp_path / "leave_years"
    leave_years.mkdir()
    (leave_years / "2026.json").write_text("{}", encoding="utf-8")
    monkeypatch.setattr("useorlose_gui.main_window.load_settings", lambda: GuiSettings(data_dir=str(tmp_path)))
    monkeypatch.setattr(MainWindow, "refresh", lambda self: None)

    window = MainWindow()

    view_action = next(action for action in window.menuBar().actions() if action.text() == "Analysis")
    yearly_comparison_action = next(
        action
        for action in view_action.menu().actions()
        if action.menu() and action.text() == "Yearly Leave Comparison"
    )

    assert yearly_comparison_action.menu().isEnabled() is False


def test_leave_chart_dialog_save_png_writes_shared_renderer_bytes(monkeypatch, tmp_path):
    _application()
    pixmap = QPixmap(320, 180)
    pixmap.fill(Qt.white)
    png_bytes = b"\x89PNG\r\n\x1a\n" + b"shared-renderer-bytes"
    dialog = LeaveChartDialog("Credit Hours Balance", pixmap, png_bytes=png_bytes)

    output = tmp_path / "chart.png"
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *args, **kwargs: (str(output), "PNG files (*.png)"))

    dialog.save_png()

    assert output.read_bytes() == png_bytes


def test_leave_chart_dialog_save_png_without_bytes_warns_and_writes_nothing(monkeypatch, tmp_path):
    _application()
    pixmap = QPixmap(320, 180)
    pixmap.fill(Qt.white)
    dialog = LeaveChartDialog("Credit Hours Balance", pixmap)

    output = tmp_path / "chart.png"
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *args, **kwargs: (str(output), "PNG files (*.png)"))
    warned = []
    monkeypatch.setattr(QMessageBox, "warning", lambda *args: warned.append(True))

    dialog.save_png()

    assert warned
    assert not output.exists()


def test_render_balance_png_matches_shared_renderer_golden(monkeypatch):
    window = _window_with_fixture(monkeypatch)
    data = window._render_balance_png("annual")
    assert data.startswith(b"\x89PNG\r\n\x1a\n")
    assert hashlib.sha256(data).hexdigest() == _golden_sha256("balance-annual")


def test_leave_chart_dialog_print_hands_shared_png_to_os(monkeypatch):
    import useorlose_gui.chart_windows as module

    _application()
    pixmap = QPixmap(320, 180)
    pixmap.fill(Qt.white)
    png_bytes = b"\x89PNG\r\n\x1a\n" + b"shared-renderer-bytes"
    dialog = LeaveChartDialog("Credit Hours Balance", pixmap, png_bytes=png_bytes)

    handed = []
    monkeypatch.setattr(module, "print_file_to_os", lambda path: handed.append(Path(path).read_bytes()))

    dialog.print_chart()

    assert handed == [png_bytes]


def test_leave_chart_dialog_rescales_to_fit_resize():
    app = _application()
    pixmap = QPixmap(1600, 800)
    pixmap.fill(Qt.white)
    dialog = LeaveChartDialog("Credit Hours Balance", pixmap)

    dialog.resize(400, 300)
    dialog.show()
    app.processEvents()
    first_size = dialog.image_label.pixmap().size()
    first_viewport = dialog.scroll_area.viewport().size()

    dialog.resize(240, 520)
    app.processEvents()
    second_size = dialog.image_label.pixmap().size()
    second_viewport = dialog.scroll_area.viewport().size()

    assert first_size.width() <= first_viewport.width()
    assert first_size.height() <= first_viewport.height()
    assert second_size.width() <= second_viewport.width()
    assert second_size.height() <= second_viewport.height()
    if not sys.platform.startswith("win"):
        assert first_size != second_size
