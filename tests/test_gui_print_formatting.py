import hashlib
import json
import os
from datetime import date
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication, QFileDialog, QMessageBox

from useorlose_gui.main_window import MainWindow

REPO = Path(__file__).resolve().parents[1]
CALENDAR_FIXTURE = REPO / "android" / "qa" / "fixtures" / "calendar-2026"
GOLDEN_MANIFEST = REPO / "tests" / "goldens" / "renderer" / "manifest.json"


def _application() -> QApplication:
    return QApplication.instance() or QApplication([])


def _golden_sha256(entry_id: str) -> str:
    manifest = json.loads(GOLDEN_MANIFEST.read_text(encoding="utf-8"))
    return next(entry["sha256"] for entry in manifest["entries"] if entry["id"] == entry_id)


def _window_with_fixture(monkeypatch) -> MainWindow:
    """A MainWindow whose backend data directory is the calendar-2026 fixture."""
    _application()
    monkeypatch.setattr(MainWindow, "refresh", lambda self: None)
    from useorlose_gui.settings import GuiSettings

    monkeypatch.setattr(
        "useorlose_gui.main_window.load_settings",
        lambda: GuiSettings(data_dir=str(CALENDAR_FIXTURE)),
    )
    window = MainWindow()
    window.year = 2026
    window.month = 1
    window.today = date(2026, 1, 16)
    return window


def test_calendar_pdf_bytes_are_the_shared_renderer_output(monkeypatch):
    window = _window_with_fixture(monkeypatch)
    data = window._calendar_pdf_bytes()
    assert data.startswith(b"%PDF-1.4")
    assert hashlib.sha256(data).hexdigest() == _golden_sha256("calendar-pdf")
    assert data.rstrip().endswith(b"%%EOF")


def test_calendar_pdf_bytes_use_the_display_calendar_year(monkeypatch):
    window = _window_with_fixture(monkeypatch)
    # The calendar-2026 leave year runs into January 2027; viewing January 2027
    # must render the calendar-year month, not the leave year's January 2026.
    window.year = 2027
    window.month = 1
    window.display_ledger_year = 2026
    window.today = date(2027, 1, 5)
    data = window._calendar_pdf_bytes()
    assert b"January 2027" in data
    assert b"January 2026" not in data


def test_save_pdf_default_name_is_the_dated_standard(monkeypatch, tmp_path):
    """Issue #16: the Save dialog suggests the dated share-name standard."""
    window = _window_with_fixture(monkeypatch)
    captured: dict[str, str] = {}

    def fake_dialog(_parent, _title, default, _filter):
        captured["default"] = default
        return str(tmp_path / "month.pdf"), "PDF files (*.pdf)"

    monkeypatch.setattr(QFileDialog, "getSaveFileName", fake_dialog)
    monkeypatch.setattr(QMessageBox, "warning", lambda _parent, _title, message: pytest.fail(message))

    window.save_pdf()

    assert Path(captured["default"]).name == "[2026-01-16] Use or Lose Monthly Leave Calendar.pdf"


def test_save_pdf_writes_shared_renderer_bytes(monkeypatch, tmp_path):
    window = _window_with_fixture(monkeypatch)
    output = tmp_path / "month.pdf"
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *args, **kwargs: (str(output), "PDF files (*.pdf)"))
    monkeypatch.setattr(QMessageBox, "warning", lambda _parent, _title, message: pytest.fail(message))

    window.save_pdf()

    assert output.exists()
    assert hashlib.sha256(output.read_bytes()).hexdigest() == _golden_sha256("calendar-pdf")


def test_print_month_hands_the_generated_file_to_the_os(monkeypatch):
    import useorlose_gui.main_window as module

    window = _window_with_fixture(monkeypatch)
    captured: dict[str, bytes] = {}

    def fake_print(path):
        captured["bytes"] = Path(path).read_bytes()

    monkeypatch.setattr(module, "_print_file_to_os", fake_print)
    monkeypatch.setattr(QMessageBox, "warning", lambda _parent, _title, message: pytest.fail(message))

    window.print_month()

    assert captured["bytes"].startswith(b"%PDF-1.4")
    assert hashlib.sha256(captured["bytes"]).hexdigest() == _golden_sha256("calendar-pdf")


def test_print_month_does_not_write_when_render_fails(monkeypatch):
    import useorlose_gui.main_window as module

    window = _window_with_fixture(monkeypatch)

    def broken():
        raise OSError("synthetic renderer failure")

    monkeypatch.setattr(window, "_calendar_pdf_bytes", broken)
    printed = []
    monkeypatch.setattr(module, "_print_file_to_os", lambda path: printed.append(path))
    warnings = []
    monkeypatch.setattr(QMessageBox, "warning", lambda _parent, _title, message: warnings.append(message))

    window.print_month()

    assert printed == []
    assert warnings and "synthetic renderer failure" in warnings[0]
