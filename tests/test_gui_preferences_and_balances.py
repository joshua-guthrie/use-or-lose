import os
from datetime import date
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QDate
from PySide6.QtWidgets import QApplication, QDialog

from useorlose_gui.main_window import MainWindow, PreferencesDialog, SelectDateDialog, _apply_payday_offset
from useorlose_gui.settings import GuiSettings, load_settings, save_settings


def _application() -> QApplication:
    return QApplication.instance() or QApplication([])


def test_gui_settings_round_trip_preserves_payday_offset(monkeypatch, tmp_path: Path):
    settings_file = tmp_path / "settings.json"
    monkeypatch.setattr("useorlose_gui.settings.settings_path", lambda: settings_file)

    save_settings(GuiSettings(payday_offset_days=4))

    loaded = load_settings()

    assert loaded.payday_offset_days == 4


def test_preferences_dialog_applies_payday_offset(monkeypatch, tmp_path: Path):
    _application()
    monkeypatch.setattr("useorlose_gui.main_window.settings_path", lambda: tmp_path / "settings.json")
    settings = GuiSettings(payday_offset_days=6)

    dialog = PreferencesDialog(settings)
    dialog.payday_offset.setValue(5)

    updated = dialog.apply()

    assert updated.payday_offset_days == 5


def test_preferences_immediately_renders_changed_payday_offset(monkeypatch):
    _application()
    monkeypatch.setattr(MainWindow, "refresh", lambda self: None)
    monkeypatch.setattr("useorlose_gui.main_window.save_settings", lambda settings: None)
    window = MainWindow()
    window.month_json = {
        "days": [
            {"date": "2026-07-11", "is_payday": False, "entries": []},
            {"date": "2026-07-17", "is_payday": True, "entries": []},
        ],
        "pay_periods": [{"end_date": "2026-07-11", "pay_date": "2026-07-17"}],
    }
    rendered: list[int] = []
    original_render = window.render_month

    def capture_render():
        rendered.append(window.settings.payday_offset_days)
        original_render()

    window.render_month = capture_render

    class FakePreferencesDialog:
        def __init__(self, settings, parent=None):
            self.settings = settings

        def exec(self):
            return QDialog.Accepted

        def apply(self):
            self.settings.payday_offset_days = 0
            return self.settings

    monkeypatch.setattr("useorlose_gui.main_window.PreferencesDialog", FakePreferencesDialog)

    window.preferences()

    assert rendered == [0]
    assert window.month_json["pay_periods"][0]["pay_date"] == "2026-07-11"


def test_apply_payday_offset_updates_pay_dates_and_day_flags():
    month_json = {
        "days": [
            {"date": "2026-07-11", "is_payday": False},
            {"date": "2026-07-17", "is_payday": True},
        ],
        "pay_periods": [
            {"end_date": "2026-07-11", "pay_date": "2026-07-17"},
            {"end_date": "2026-07-25", "pay_date": "2026-07-31"},
        ],
    }

    _apply_payday_offset(month_json, 0)

    assert month_json["pay_periods"][0]["pay_date"] == "2026-07-11"
    assert month_json["pay_periods"][1]["pay_date"] == "2026-07-25"
    assert month_json["pay_dates"] == ["2026-07-11", "2026-07-25"]
    assert month_json["days"][0]["is_payday"] is True
    assert month_json["days"][1]["is_payday"] is False


def test_balance_button_updates_to_selected_as_of_date(monkeypatch):
    _application()

    class FakeBackend:
        def __init__(self) -> None:
            self.calls: list[tuple[int, str]] = []

        def balance(self, year: int, *, as_of: str):
            self.calls.append((year, as_of))
            return {"year": year, "as_of": as_of, "balances": {"annual": 48.0, "sick": 12.0}}

        def leave_years(self):
            return {
                "years": [{"leave_year": 2026, "valid": True, "start_date": "2026-01-11", "end_date": "2027-01-09"}]
            }

    fake_backend = FakeBackend()
    monkeypatch.setattr(MainWindow, "refresh", lambda self: None)
    monkeypatch.setattr(MainWindow, "_backend", lambda self: fake_backend)
    window = MainWindow()
    window.display_ledger_year = 2026
    window.refresh = lambda: (window._refresh_balance_snapshot(fake_backend.leave_years()), window._render_balances())
    window.month_json = {"projected_balance": {"use_or_lose": {"annual": 24.0}}}
    window.use_or_lose_json = {"use_or_lose": {"annual": 24.0}}

    class FakeSelectDateDialog:
        def __init__(self, title, parent=None):
            self.title = title

        def exec(self):
            return QDialog.Accepted

        def selected_date(self):
            return date(2026, 5, 8)

    monkeypatch.setattr("useorlose_gui.main_window.SelectDateDialog", FakeSelectDateDialog)

    window.select_balance_date()

    assert fake_backend.calls == [(2026, "2026-05-08")]
    assert window.balance_button.text() == "Leave Balances as of 5/8/2026"
    assert window.balance_snapshot["balances"]["annual"] == 48.0
    assert window.balance_table.item(0, 0).text() == "Annual Leave"
    assert window.balance_table.item(0, 1).text() == "48"


def test_select_date_dialog_returns_a_date_for_balance_refresh():
    _application()
    dialog = SelectDateDialog("Leave Balances as Of")
    dialog.date_input.setDate(QDate(2026, 5, 8))

    selected = dialog.selected_date()

    assert selected == date(2026, 5, 8)
    assert isinstance(selected, date)


def test_preferences_change_of_data_folder_shows_no_legacy_warning(monkeypatch, tmp_path):
    """A valid folder change applies silently; no adoption/selection dialog."""
    from PySide6.QtWidgets import QDialog, QMessageBox

    from useorlose_gui.main_window import MainWindow

    messages = []

    class FakeDialog:
        def __init__(self, settings, parent=None):
            self.settings = settings

        def exec(self):
            return QDialog.Accepted

        def apply(self):
            self.settings.data_dir = str(tmp_path / "new folder")
            return self.settings

    selected = tmp_path / "new folder"
    monkeypatch.setattr("useorlose_gui.main_window.PreferencesDialog", FakeDialog)
    monkeypatch.setattr(
        "useorlose_gui.main_window.select_store",
        lambda explicit: _Selection(explicit if explicit is not None else selected),
    )
    monkeypatch.setattr(QMessageBox, "warning", staticmethod(lambda *a, **k: messages.append(a)))
    monkeypatch.setattr(QMessageBox, "critical", staticmethod(lambda *a, **k: messages.append(a)))
    window = MainWindow(settings=None)
    monkeypatch.setattr(window, "backend", _Backend())
    window.preferences()
    assert messages == []
    assert window.settings.data_dir == str(selected)


def test_preferences_keeps_the_working_selection_when_the_new_folder_is_unsafe(monkeypatch, tmp_path):
    """An unsafe new folder shows the folder error and changes nothing."""
    from PySide6.QtWidgets import QDialog, QMessageBox

    from useorlose_gui.main_window import MainWindow

    messages = []

    class FakeDialog:
        def __init__(self, settings, parent=None):
            self.settings = settings

        def exec(self):
            return QDialog.Accepted

        def apply(self):
            self.settings.data_dir = str(tmp_path / "unsafe")
            return self.settings

    monkeypatch.setattr("useorlose_gui.main_window.PreferencesDialog", FakeDialog)

    def fail(explicit):
        raise OSError("Unsafe or unreadable default directory")

    monkeypatch.setattr("useorlose_gui.main_window.select_store", fail)
    monkeypatch.setattr(QMessageBox, "critical", staticmethod(lambda *a, **k: messages.append(a)))
    window = MainWindow()
    monkeypatch.setattr(window, "backend", _Backend())
    original_backend = window.backend
    window.preferences()
    assert len(messages) == 1
    assert window.backend is original_backend
    assert window.settings.data_dir != str(tmp_path / "unsafe")


class _Selection:
    def __init__(self, path):
        self.path = path
        self.default = False
        self.session = None
        self.write_error = None


class _Backend:
    pass
