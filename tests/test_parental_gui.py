"""Calendar labels, usage-only FMLA input and same-day grant/use editing."""

import json

import pytest
from PySide6.QtWidgets import QDialog, QMessageBox

from android_bridge_support import ROOT, cli, put_files
from useorlose_gui.backend import BackendOptions, UseOrLoseBackend
from useorlose_gui.main_window import (
    CATEGORY_LABELS,
    DayEditDialog,
    ExpirationStatusDialog,
    ForceBalanceDialog,
    MainWindow,
    _day_values_by_category,
)

FIXTURE = ROOT / "android/qa/fixtures/calendar-2026"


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


def _fixture_files():
    return {
        "config.json": (FIXTURE / "config.json").read_text(encoding="utf-8"),
        "leave_years/2026.json": (FIXTURE / "leave_years/2026.json").read_text(encoding="utf-8"),
    }


def test_full_names_and_usage_only_controls(qtbot):
    assert CATEGORY_LABELS["ppl"] == ("PPL", "Paid Parental Leave (PPL)")
    assert CATEGORY_LABELS["fmla"] == ("FMLA", "Family and Medical Leave Act (FMLA)")
    dialog = DayEditDialog({"date": "2026-10-01", "entries": []})
    qtbot.addWidget(dialog)
    for category in ("ppl", "fmla"):
        index = dialog.add_category.findData(category)
        assert index >= 0
        assert dialog.add_category.itemText(index) == CATEGORY_LABELS[category][1]
        dialog.add_category.setCurrentIndex(index)
        dialog._add_selected_category()
    assert dialog.directions["fmla"].count() == 1
    assert dialog.directions["fmla"].currentData() == "use"
    assert dialog.inputs["ppl"].maximum() >= 480
    dialog.directions["ppl"].setCurrentIndex(1)
    assert dialog.inputs["ppl"].value() == 480
    dialog.inputs["ppl"].setValue(360)
    dialog.directions["ppl"].setCurrentIndex(0)
    dialog.directions["ppl"].setCurrentIndex(1)
    assert dialog.inputs["ppl"].value() == 360
    dialog.inputs["fmla"].setValue(8)
    assert dialog.values()["ppl"] == 360
    assert dialog.values()["fmla"] == -8


def test_same_date_grant_and_usage_edits_show_usage_not_net_entitlement(qtbot):
    day = {
        "date": "2026-10-01",
        "entries": [
            {"category": "ppl", "direction": "earned", "hours": 480},
            {"category": "ppl", "direction": "used", "hours": 8},
        ],
    }
    assert _day_values_by_category(day)["ppl"] == -8
    dialog = DayEditDialog(day)
    qtbot.addWidget(dialog)
    assert dialog.inputs["ppl"].value() == 8
    assert dialog.directions["ppl"].currentData() == "use"


def test_existing_earned_amount_is_preserved_and_force_shortcut_excludes_trackers(qtbot):
    dialog = DayEditDialog(
        {"date": "2026-10-01", "entries": [{"category": "ppl", "direction": "earned", "hours": 360}]}
    )
    qtbot.addWidget(dialog)
    assert dialog.inputs["ppl"].value() == 360
    forced = ForceBalanceDialog()
    qtbot.addWidget(forced)
    assert forced.category_input.findData("ppl") == -1
    assert forced.category_input.findData("fmla") == -1


def test_expiration_dialog_shows_source_window_schedule_and_loss(qtbot):
    from PySide6.QtWidgets import QLabel

    payload = {
        "as_of": "2026-10-01",
        "lots": [],
        "parental": {
            "ppl_windows": [
                {
                    "transaction_id": "grant",
                    "source_leave_year": 2026,
                    "last_eligible_usage_date": "2027-08-31",
                    "expiration_effective_date": "2027-09-01",
                    "scheduled_used_hours": 80,
                    "protected_scheduled_hours": 80,
                    "potential_unused_loss_hours": 280,
                    "expired_unused_hours": 0,
                }
            ]
        },
    }
    dialog = ExpirationStatusDialog(payload, [1, 3])
    qtbot.addWidget(dialog)
    text = " ".join(label.text() for label in dialog.findChildren(QLabel))
    for expected in ("2026: last use", "2027-08-31", "2027-09-01", "Scheduled 80.00", "loss 280.00"):
        assert expected in text


class _FakeEditDialog(QDialog):
    def __init__(self, day, parent=None):
        super().__init__(parent)
        self._values = {"fmla": -4.0}
        self._comments: dict[str, str] = {}

    def exec(self):
        return QDialog.Accepted

    def values(self):
        return self._values

    def comments(self):
        return self._comments


class _RecordingPreviewDialog(QDialog):
    instances = []

    def __init__(self, day, existing_values, new_values, parent=None):
        super().__init__(parent)
        self.existing_values = dict(existing_values)
        self.new_values = dict(new_values)
        _RecordingPreviewDialog.instances.append(self)

    def exec(self):
        return QDialog.Accepted


def _parental_window(monkeypatch, qtbot, tmp_path, *, seed_use=True):
    put_files(tmp_path, _fixture_files())
    cli(tmp_path, "add", "--year", "2026", "--date", "2026-06-01", "--category", "ppl", "--earned", "480")
    if seed_use:
        cli(tmp_path, "add", "--year", "2026", "--date", "2026-07-01", "--category", "ppl", "--used", "8")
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


def test_calendar_backend_parental_review_and_reopen(qtbot, monkeypatch, tmp_path):
    _RecordingPreviewDialog.instances.clear()
    _, window, questions, warnings = _parental_window(monkeypatch, qtbot, tmp_path)
    monkeypatch.setattr("useorlose_gui.main_window.DayEditDialog", _FakeEditDialog)
    monkeypatch.setattr("useorlose_gui.main_window.SaveDayPreviewDialog", _RecordingPreviewDialog)

    window.edit_day({"date": "2026-07-01", "entries": []})

    # The shared check asked its question, the preview dialog showed the
    # backend's actual plan, and no failure warning appeared.
    assert len(questions) == 1
    assert not warnings
    instance = _RecordingPreviewDialog.instances[-1]
    assert instance.existing_values == {"fmla": 0.0}
    assert instance.new_values == {"fmla": -4.0}

    # Reopening the saved ledger shows the acknowledged FMLA row.
    ledger = json.loads((tmp_path / "leave_years/2026.json").read_text(encoding="utf-8"))
    fmla_rows = [row for row in ledger["transactions"] if row.get("category") == "fmla"]
    assert len(fmla_rows) == 1
    assert fmla_rows[0].get("fmla_overlap_acknowledged") is True
    assert fmla_rows[0].get("hours") == 4


def test_calendar_backend_refuses_stale_parental_review(qtbot, monkeypatch, tmp_path):
    _, window, questions, warnings = _parental_window(monkeypatch, qtbot, tmp_path)

    class StaleBetweenPreviewAndApply(_RecordingPreviewDialog):
        def exec(self):
            # The store changes after the backend preview but before apply.
            cli(tmp_path, "add", "--year", "2026", "--date", "2026-07-02", "--category", "sick", "--used", "2")
            return QDialog.Accepted

    monkeypatch.setattr("useorlose_gui.main_window.DayEditDialog", _FakeEditDialog)
    monkeypatch.setattr("useorlose_gui.main_window.SaveDayPreviewDialog", StaleBetweenPreviewAndApply)

    window.edit_day({"date": "2026-07-01", "entries": []})

    assert len(questions) == 1
    assert len(warnings) == 1
    assert "no longer current" in str(warnings[0])
    # The stale replay published nothing: no FMLA row exists.
    ledger = json.loads((tmp_path / "leave_years/2026.json").read_text(encoding="utf-8"))
    assert not any(row.get("category") == "fmla" for row in ledger["transactions"])


class _OrdinaryEditDialog(_FakeEditDialog):
    def __init__(self, day, parent=None):
        super().__init__(day, parent)
        self._values = {"annual": -3.0}


def test_calendar_backend_refuses_stale_ordinary_review(qtbot, monkeypatch, tmp_path):
    """CR-H02: an ordinary (question-free) day save replays its review ID, so
    an intervening edit survives and the reviewed save is refused."""
    import hashlib

    _, window, questions, warnings = _parental_window(monkeypatch, qtbot, tmp_path)
    after_preview_hashes = []

    class StaleBetweenPreviewAndApply(_RecordingPreviewDialog):
        def exec(self):
            cli(tmp_path, "add", "--year", "2026", "--date", "2026-01-16", "--category", "annual", "--used", "5")
            after_preview_hashes.append(
                {
                    str(path.relative_to(tmp_path)): hashlib.sha256(path.read_bytes()).hexdigest()
                    for path in sorted(tmp_path.rglob("*"))
                    if path.is_file()
                }
            )
            return QDialog.Accepted

    monkeypatch.setattr("useorlose_gui.main_window.DayEditDialog", _OrdinaryEditDialog)
    monkeypatch.setattr("useorlose_gui.main_window.SaveDayPreviewDialog", StaleBetweenPreviewAndApply)

    window.edit_day({"date": "2026-01-16", "entries": []})

    assert questions == []
    assert len(warnings) == 1
    assert "no longer current" in str(warnings[0])
    ledger = json.loads((tmp_path / "leave_years/2026.json").read_text(encoding="utf-8"))
    assert not any(row.get("hours") == 3 and row.get("source") == "set-day" for row in ledger["transactions"])
    annual_used = [
        row
        for row in ledger["transactions"]
        if row.get("date") == "2026-01-16" and row.get("category") == "annual" and row.get("direction") == "used"
    ]
    assert sum(row["hours"] for row in annual_used) >= 5
    final_hashes = {
        str(path.relative_to(tmp_path)): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in sorted(tmp_path.rglob("*"))
        if path.is_file()
    }
    assert final_hashes == after_preview_hashes[0]
