"""Create the Qt application and start the Use or Lose calendar window."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from PySide6.QtWidgets import QApplication, QMessageBox

from useorlose.default_store import select_store

from .main_window import MainWindow
from .resources import window_icon
from .settings import GuiSettings, load_settings


def main(argv: list[str] | None = None) -> int:
    """Initialize Qt ownership, show the main window, and enter the event loop."""
    arguments = argv if argv is not None else sys.argv[1:]
    smoke = "--smoke-test" in arguments
    options = None
    if smoke:
        parser = argparse.ArgumentParser()
        parser.add_argument("--smoke-test", action="store_true")
        parser.add_argument("--backend", required=True)
        parser.add_argument("--data-dir", required=True)
        options = parser.parse_args(arguments)
    app = QApplication.instance() or QApplication(argv or sys.argv)
    app.setApplicationName("Use or Lose Calendar")
    app.setOrganizationName("useorlose")
    app.setWindowIcon(window_icon())
    settings = (
        GuiSettings(useorlose_path=options.backend, data_dir=options.data_dir, expiration_reminder_pay_periods=[])
        if options
        else load_settings()
    )
    selected = select_store(Path(settings.data_dir).expanduser() if settings.data_dir else None, smoke=smoke)
    if selected.warning:
        if not selected.safe:
            QMessageBox.critical(None, "Use or Lose Data Directory", selected.warning)
            return 1
        QMessageBox.warning(None, "Use or Lose Data Directory", selected.warning)
    window = MainWindow(settings=settings, selected_store=selected)
    if smoke:
        # Fail before any error dialog can block unattended packaged tests.
        window.backend.load_month(window.year, window.month)
        window.refresh()
        if not window.month_json or not window.month_json.get("days"):
            raise RuntimeError("Calendar failed to load its selected CLI snapshot")
        window.show()
        app.processEvents()
        if window.grab().isNull():
            raise RuntimeError("Calendar failed to render")
        window.close()
        return 0
    window.show()
    window.start_initial_load()
    window.start_background_checks()
    return app.exec()
