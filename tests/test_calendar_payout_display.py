"""Paid-out rows display as decreases and stay untouched by day edits (issue #164).

The desktop day editor previously used a local decrease list that missed
``paid_out``, so an 8 h payroll payout showed as +8 earned hours on the day
tile and in the editor. The editor now reuses the engine's shared sign map
(``useorlose.transaction_effects.DECREASE_DIRECTIONS``), shows each payout as
a separate read-only movement with its amount and description, and locks the
payout's category on that date (owner decision A): no editable row and no Add
choice, so a routine category-wide save can never replace a stored payout.
"""

import json
import os
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtWidgets import QApplication, QDialog, QLabel, QMessageBox

from android_bridge_support import ROOT, put_files
from leave_year_support import tree
from useorlose.cli_helpers import load_read_snapshot
from useorlose.read_api import dated_balance
from useorlose.transaction_effects import DECREASE_DIRECTIONS
from useorlose_gui.backend import BackendOptions, UseOrLoseBackend
from useorlose_gui.main_window import DayCell, DayEditDialog, MainWindow, _entry_value
from useorlose_gui.settings import GuiSettings

FIXTURE = ROOT / "android/qa/fixtures/calendar-2026"

# Planner-approved scratch rows (transient copies only; the fixture itself is
# never modified): 24 h comp earned Jan 12, then a reconciled 8 h comp payout
# Jan 16 linked to that credit. Raw payout hours stay positive on disk; the
# engine's sign map turns them into a decrease for display and math.
COMP_EARNED = {
    "id": "20260112-901",
    "date": "2026-01-12",
    "category": "comp",
    "direction": "earned",
    "hours": 24,
    "status": "approved",
    "source": "manual",
    "description": "",
    "earned_transaction_id": None,
    "expiration_date": None,
    "expiration_extended_at": None,
    "expiration_extension_reason": None,
    "expiration_pay_period": None,
    "created_at": "2026-01-16T00:00:00",
    "updated_at": "2026-01-16T00:00:00",
}
COMP_PAYOUT = {
    "id": "20260116-901",
    "date": "2026-01-16",
    "category": "comp",
    "direction": "paid_out",
    "hours": 8,
    "status": "reconciled",
    "source": "manual",
    "description": "Payroll payout",
    "earned_transaction_id": "20260112-901",
    "expiration_date": None,
    "expiration_extended_at": None,
    "expiration_extension_reason": None,
    "expiration_pay_period": None,
    "created_at": "2026-01-16T00:00:00",
    "updated_at": "2026-01-16T00:00:00",
}


def _application() -> QApplication:
    return QApplication.instance() or QApplication([])


def _fixture_files():
    return {
        "config.json": (FIXTURE / "config.json").read_text(encoding="utf-8"),
        "leave_years/2026.json": (FIXTURE / "leave_years/2026.json").read_text(encoding="utf-8"),
        "holiday_cache/federal_holidays_2026.json": (FIXTURE / "holiday_cache/federal_holidays_2026.json").read_text(
            encoding="utf-8"
        ),
    }


def _scratch_fixture(tmp_path):
    """Transient scratch copy of the Calendar fixture plus the payout rows."""
    put_files(tmp_path, _fixture_files())
    year_path = tmp_path / "leave_years/2026.json"
    year = json.loads(year_path.read_text(encoding="utf-8"))
    year["transactions"].extend([dict(COMP_EARNED), dict(COMP_PAYOUT)])
    year_path.write_text(json.dumps(year, indent=2), encoding="utf-8")
    return tmp_path


def _backend_cli():
    """The real use-or-lose CLI: the runner's installed script first (CI),
    the repository venv as the local fallback."""
    from pathlib import Path
    from shutil import which

    found = which("use-or-lose")
    if found:
        return Path(found)
    candidate = ROOT / ".venv/bin/use-or-lose"
    return candidate if candidate.is_file() else None


class _RecordingPreviewDialog(QDialog):
    instances = []

    def __init__(self, day, existing_values, new_values, parent=None):
        super().__init__(parent)
        self.existing_values = dict(existing_values)
        self.new_values = dict(new_values)
        _RecordingPreviewDialog.instances.append(self)

    def exec(self):
        return QDialog.Accepted


def _calendar_window(monkeypatch, qtbot, tmp_path):
    cli_executable = _backend_cli()
    if cli_executable is None:
        pytest.skip("use-or-lose backend executable unavailable on this runner")
    backend = UseOrLoseBackend(BackendOptions(useorlose_path=str(cli_executable), data_dir=str(tmp_path)))
    monkeypatch.setattr(MainWindow, "_backend", lambda self: backend)
    monkeypatch.setattr(MainWindow, "refresh", lambda self: None)
    monkeypatch.setattr(MainWindow, "_ensure_leave_year", lambda self, selected: 2026)
    window = MainWindow()
    qtbot.addWidget(window)
    questions = []
    warnings = []
    monkeypatch.setattr(
        QMessageBox,
        "question",
        staticmethod(lambda *args, **kwargs: (questions.append(args), QMessageBox.Yes)[1]),
    )
    monkeypatch.setattr(
        QMessageBox,
        "warning",
        staticmethod(lambda *args, **kwargs: (warnings.append(args), QMessageBox.Ok)[1]),
    )
    return backend, window, questions, warnings


def _january_16(backend):
    month = backend.run_json(["month", "--year", "2026", "--month", "1", "--json"], readonly=True)
    return next(day for day in month["days"] if day["date"] == "2026-01-16")


@pytest.mark.parametrize("direction", sorted(DECREASE_DIRECTIONS))
def test_every_decrease_direction_displays_as_negative(direction):
    value = _entry_value({"category": "comp", "hours": 8, "direction": direction})
    assert value is not None
    assert value.category == "comp"
    assert value.value == -8.0


def test_earned_control_stays_positive():
    value = _entry_value({"category": "comp", "hours": 8, "direction": "earned"})
    assert value is not None
    assert value.value == 8.0


def test_day_tile_shows_payout_as_a_decrease():
    _application()
    day = {
        "date": "2026-01-16",
        "in_display_month": True,
        "entries": [
            {
                "id": "20260116-901",
                "category": "comp",
                "hours": 8,
                "direction": "paid_out",
                "description": "Payroll payout",
            }
        ],
    }
    cell = DayCell(day, GuiSettings())
    assert cell.details_label.text() == "Comp     -8"


def test_mixed_day_tile_shows_earned_and_payout_separately():
    # Purely visual: an ordinary comp entry added to the transient payload
    # only. Both movements keep their own line and their own sign.
    _application()
    day = {
        "date": "2026-01-16",
        "in_display_month": True,
        "entries": [
            {"id": "20260116-902", "category": "comp", "hours": 8, "direction": "earned"},
            {"id": "20260116-901", "category": "comp", "hours": 8, "direction": "paid_out"},
        ],
    }
    cell = DayCell(day, GuiSettings())
    assert cell.details_label.text() == "Comp     +8\nComp     -8"


def test_dialog_shows_payout_as_read_only_and_locks_its_category():
    _application()
    day = {
        "date": "2026-01-16",
        "entries": [
            {"category": "annual", "hours": 2, "direction": "used", "description": ""},
            {
                "category": "comp",
                "hours": 8,
                "direction": "paid_out",
                "description": "Payroll payout",
            },
        ],
    }
    dialog = DayEditDialog(day)
    # The payout category has no editable row and no Add choice (owner
    # decision A), while every other category stays editable.
    assert "comp" not in dialog.inputs
    assert dialog.add_category.findData("comp") == -1
    assert dialog.add_category.findData("sick") >= 0
    assert dialog.inputs["annual"].value() == 2
    assert dialog.directions["annual"].currentData() == "use"
    payouts = [label for label in dialog.findChildren(QLabel) if label.objectName() == "payoutMovement"]
    assert [label.text() for label in payouts] == ["-8 h — Payroll payout"]
    # An untouched dialog reports no changes, so a no-op save writes nothing.
    assert dialog.changes() == ({}, {})
    # Editing another category is unaffected.
    dialog.inputs["annual"].setValue(3)
    assert dialog.changes() == ({"annual": -3.0}, {"annual": ""})


def test_scratch_fixture_balance_treats_payout_as_a_decrease(tmp_path):
    _scratch_fixture(tmp_path)
    snapshot = load_read_snapshot(2026, tmp_path)
    balances = dated_balance({}, {"year": 2026, "as_of": "2026-01-16"}, local_date="2026-01-16", snapshot=snapshot)[
        "balances"
    ]
    assert balances["comp"] == 16.0
    raw = next(
        row
        for row in json.loads((tmp_path / "leave_years/2026.json").read_text(encoding="utf-8"))["transactions"]
        if row["id"] == "20260116-901"
    )
    assert raw["hours"] == 8


def test_noop_edit_day_never_previews_or_applies(qtbot, monkeypatch, tmp_path):
    _scratch_fixture(tmp_path)
    backend, window, questions, warnings = _calendar_window(monkeypatch, qtbot, tmp_path)
    day = _january_16(backend)
    before = tree(tmp_path)

    def leave_untouched(dialog):
        assert "comp" not in dialog.inputs
        assert dialog.add_category.findData("comp") == -1
        payouts = [label for label in dialog.findChildren(QLabel) if label.objectName() == "payoutMovement"]
        assert [label.text() for label in payouts] == ["-8 h — Payroll payout"]
        return QDialog.Accepted

    monkeypatch.setattr(DayEditDialog, "exec", leave_untouched)
    with (
        patch.object(backend, "preview_set_day", wraps=backend.preview_set_day) as preview_call,
        patch.object(backend, "set_day", wraps=backend.set_day) as apply_call,
    ):
        window.edit_day(day)

    assert not questions and not warnings, warnings
    preview_call.assert_not_called()
    apply_call.assert_not_called()
    assert tree(tmp_path) == before


def test_edit_another_category_leaves_payout_row_untouched(qtbot, monkeypatch, tmp_path):
    _RecordingPreviewDialog.instances.clear()
    _scratch_fixture(tmp_path)
    backend, window, questions, warnings = _calendar_window(monkeypatch, qtbot, tmp_path)
    day = _january_16(backend)
    year_path = tmp_path / "leave_years/2026.json"
    payout_before = next(
        row for row in json.loads(year_path.read_text(encoding="utf-8"))["transactions"] if row["id"] == "20260116-901"
    )

    def edit_annual(dialog):
        assert "comp" not in dialog.inputs
        assert dialog.add_category.findData("comp") == -1
        assert dialog.inputs["annual"].value() == 2
        dialog.inputs["annual"].setValue(3)
        return QDialog.Accepted

    monkeypatch.setattr(DayEditDialog, "exec", edit_annual)
    monkeypatch.setattr("useorlose_gui.main_window.SaveDayPreviewDialog", _RecordingPreviewDialog)
    with (
        patch.object(backend, "preview_set_day", wraps=backend.preview_set_day) as preview_call,
        patch.object(backend, "set_day", wraps=backend.set_day) as apply_call,
    ):
        window.edit_day(day)

    assert not questions and not warnings, warnings
    preview_call.assert_called_once_with("2026-01-16", {"annual": -3.0}, comments={"annual": ""})
    apply_call.assert_called_once()
    assert apply_call.call_args.args[:2] == ("2026-01-16", {"annual": -3.0})
    (preview,) = _RecordingPreviewDialog.instances
    assert preview.new_values == {"annual": -3.0}

    rows = json.loads(year_path.read_text(encoding="utf-8"))["transactions"]
    payout_after = next(row for row in rows if row["id"] == "20260116-901")
    assert payout_after == payout_before
    annual_after = [row["hours"] for row in rows if row["date"] == "2026-01-16" and row["category"] == "annual"]
    assert annual_after == [3.0]
