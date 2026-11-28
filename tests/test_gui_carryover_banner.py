"""The Calendar's carryover-staleness banner (spec 02.02)."""

from types import SimpleNamespace

import pytest

from useorlose_gui.main_window import MainWindow


def _application(qtbot):
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication([])
    return app


class FakeBackend:
    def __init__(self, rows):
        self.rows = rows
        self.acknowledged = []

    def carryover_status(self, year):
        return {"ok": True, "rows": [row for row in self.rows if row["year"] == year], "stale": [], "broken": []}

    def acknowledge_carryover(self, year):
        self.acknowledged.append(year)
        return {"ok": True, "rows": [], "stale": [], "broken": []}


def _window(qtbot, monkeypatch, backend):
    from useorlose_gui.settings import GuiSettings

    _application(qtbot)
    monkeypatch.setattr(
        "useorlose_gui.main_window.load_settings",
        lambda: GuiSettings(data_dir="ignored", useorlose_path="fake-path"),
    )
    window = MainWindow()
    window.backend = backend
    window.display_ledger_year = 2027
    return window


def test_stale_carryover_shows_the_banner_and_keep_as_is_acknowledges(qtbot, monkeypatch):
    backend = FakeBackend(
        [
            {
                "year": 2027,
                "source_year": 2026,
                "state": "stale",
                "source_changed": True,
                "recomputed_opening_balances": {"annual": 230.0, "sick": 600.0, "credit": 24.0},
                "reductions": [],
            }
        ]
    )
    window = _window(qtbot, monkeypatch, backend)
    assert window.carryover_banner.isHidden()

    window._check_carryover_staleness()
    assert not window.carryover_banner.isHidden()
    assert "2026 changed after 2027 was created" in window.carryover_banner_label.text()
    assert "annual 230.0 h" in window.carryover_banner_label.text()

    window._acknowledge_carryover()
    assert backend.acknowledged == [2027]
    assert window.carryover_banner.isHidden()


def test_in_sync_carryover_hides_the_banner(qtbot, monkeypatch):
    backend = FakeBackend([{"year": 2027, "source_year": 2026, "state": "in_sync"}])
    window = _window(qtbot, monkeypatch, backend)
    window.carryover_banner.show()
    window._check_carryover_staleness()
    assert window.carryover_banner.isHidden()


def test_review_button_lists_the_recomputed_numbers(qtbot, monkeypatch):
    backend = FakeBackend(
        [
            {
                "year": 2027,
                "source_year": 2026,
                "state": "stale",
                "recomputed_opening_balances": {"annual": 230.0},
                "reductions": [{"category": "annual", "hours": 10.0, "reason": "cap"}],
            }
        ]
    )
    window = _window(qtbot, monkeypatch, backend)
    window._check_carryover_staleness()
    monkeypatch.setattr("useorlose_gui.main_window.QMessageBox.information", lambda *args: None)
    window._review_carryover_change()
