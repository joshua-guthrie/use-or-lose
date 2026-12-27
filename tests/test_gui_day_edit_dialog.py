import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QLabel, QPushButton

from useorlose_gui.main_window import DayEditDialog, MainWindow, SaveDayPreviewDialog


def _application() -> QApplication:
    return QApplication.instance() or QApplication([])


@pytest.mark.parametrize(("category", "direction"), [("ppl", "earned"), ("ppl", "used"), ("fmla", "used")])
def test_parental_help_links_visible_for_existing_ppl_or_fmla(category, direction):
    _application()
    dialog = DayEditDialog(
        {"date": "2026-07-08", "entries": [{"category": category, "direction": direction, "hours": 8}]}
    )
    dialog.show()

    help_label = dialog.findChild(QLabel, "parentalHelp")
    assert help_label.isVisible()
    assert (
        'href="https://www.opm.gov/policy-data-oversight/pay-leave/leave-administration/fact-sheets/paid-parental-leave/"'
        in help_label.text()
    )
    assert (
        'href="https://www.opm.gov/policy-data-oversight/pay-leave/leave-administration/fact-sheets/family-and-medical-leave/"'
        in help_label.text()
    )
    assert help_label.openExternalLinks()
    assert help_label.textInteractionFlags() & Qt.LinksAccessibleByMouse
    assert help_label.textInteractionFlags() & Qt.LinksAccessibleByKeyboard
    dialog.close()


@pytest.mark.parametrize("category", ["ppl", "fmla"])
def test_parental_help_hidden_on_plain_day_until_ppl_or_fmla_is_added(category):
    _application()
    dialog = DayEditDialog(
        {
            "date": "2026-07-08",
            "entries": [
                {"category": "annual", "direction": "used", "hours": 4},
                {"category": "sick", "direction": "used", "hours": 4},
            ],
        }
    )
    dialog.show()
    help_label = dialog.findChild(QLabel, "parentalHelp")
    assert not help_label.isVisible()

    add_button = next(button for button in dialog.findChildren(QPushButton) if button.text() == "Add Leave Category")
    dialog.add_category.setCurrentIndex(dialog.add_category.findData("other"))
    add_button.click()
    assert not help_label.isVisible()

    dialog.add_category.setCurrentIndex(dialog.add_category.findData(category))
    assert not help_label.isVisible()
    add_button.click()
    assert help_label.isVisible()
    dialog.close()


def test_existing_values_use_explicit_direction_and_positive_hours():
    _application()
    dialog = DayEditDialog(
        {
            "date": "2026-07-08",
            "entries": [
                {"category": "annual", "hours": 4, "direction": "used", "description": "Appointment"},
                {"category": "credit", "hours": 2, "direction": "earned", "description": "Stayed late"},
            ],
        }
    )

    assert dialog.inputs["annual"].minimum() == 0
    assert dialog.inputs["annual"].value() == 4
    assert dialog.directions["annual"].currentData() == "use"
    assert dialog.comment_inputs["annual"].text() == "Appointment"
    assert dialog.inputs["credit"].value() == 2
    assert dialog.directions["credit"].currentData() == "earn"
    assert dialog.comment_inputs["credit"].text() == "Stayed late"
    assert dialog.values() == {"annual": -4.0, "credit": 2.0}


def test_new_leave_type_defaults_to_use_and_never_accepts_negative_hours():
    _application()
    dialog = DayEditDialog({"date": "2026-07-08", "entries": []})
    # The day editor announces its add control with the Leave Category copy.
    assert any("Add Leave Category" == button.text() for button in dialog.findChildren(QPushButton))
    annual_index = dialog.add_category.findData("annual")
    dialog.add_category.setCurrentIndex(annual_index)

    dialog._add_selected_category()

    assert dialog.directions["annual"].currentData() == "use"
    assert dialog.inputs["annual"].minimum() == 0
    assert dialog.comment_inputs["annual"].text() == ""
    dialog.inputs["annual"].setValue(-3)
    assert dialog.inputs["annual"].value() == 0
    dialog.inputs["annual"].setValue(3)
    assert dialog.values()["annual"] == -3.0

    dialog.directions["annual"].setCurrentIndex(dialog.directions["annual"].findData("earn"))
    assert dialog.values()["annual"] == 3.0


def test_day_edit_dialog_returns_comments_for_existing_and_new_rows():
    _application()
    dialog = DayEditDialog(
        {
            "date": "2026-07-08",
            "entries": [{"category": "annual", "hours": 4, "direction": "used", "description": "Appointment"}],
        }
    )
    credit_index = dialog.add_category.findData("credit")
    dialog.add_category.setCurrentIndex(credit_index)
    dialog._add_selected_category()

    dialog.comment_inputs["annual"].setText("Updated appointment")
    dialog.comment_inputs["credit"].setText("Late night")

    assert dialog.comments() == {"annual": "Updated appointment", "credit": "Late night"}


def test_day_edit_delta_uses_displayed_baseline_and_includes_deletion_or_comment_change():
    _application()
    dialog = DayEditDialog(
        {
            "date": "2026-07-08",
            "entries": [
                {"category": "ppl", "hours": 0.375, "direction": "used"},
                {"category": "annual", "hours": 4, "direction": "used", "description": "Appointment"},
                {"category": "sick", "hours": 2, "direction": "used", "description": "Original comment"},
            ],
        }
    )
    dialog.add_category.setCurrentIndex(dialog.add_category.findData("credit"))
    dialog._add_selected_category()
    dialog.comment_inputs["credit"].setText("Ignored on a new zero-hour row")
    assert dialog.changes() == ({}, {})

    dialog.inputs["annual"].setValue(0)
    dialog.comment_inputs["sick"].clear()
    assert dialog.changes() == ({"annual": 0, "sick": -2}, {"annual": "Appointment", "sick": ""})


def test_clear_saved_hours_removes_tiny_value_without_a_spinner_change():
    _application()
    day = {"date": "2026-07-08", "entries": [{"category": "annual", "hours": 0.004, "direction": "used"}]}
    dialog = DayEditDialog(day)
    assert dialog.inputs["annual"].value() == 0
    assert dialog.changes() == ({}, {})

    clear = next(button for button in dialog.findChildren(QPushButton) if button.text() == "Clear saved hours")
    clear.click()
    changed, _ = dialog.changes()
    assert changed == {"annual": 0}
    preview = SaveDayPreviewDialog(day, {"annual": -0.004}, changed)
    assert preview.table.item(0, 1).text().strip() == "0.004 used"
    assert preview.table.item(0, 2).text().strip() == "0"


def test_save_day_preview_dialog_lists_existing_and_new_values_without_signs():
    _application()
    dialog = SaveDayPreviewDialog(
        {"date": "2026-07-08"},
        {"annual": -4.0, "credit": 2.0},
        {"annual": 5.0, "credit": 0.0, "sick": -1.5},
    )

    assert dialog.windowTitle() == "Review Save for 2026-07-08"
    assert dialog.table.rowCount() == 3
    assert dialog.table.horizontalHeaderItem(0).textAlignment() & Qt.AlignLeft
    assert all(dialog.table.horizontalHeaderItem(column).textAlignment() & Qt.AlignRight for column in range(1, 3))
    assert [
        dialog.table.item(0, 0).text(),
        dialog.table.item(0, 1).text().strip(),
        dialog.table.item(0, 2).text().strip(),
    ] == ["Annual Leave", "4 used", "5 earned"]
    assert dialog.table.item(0, 0).textAlignment() & Qt.AlignLeft
    assert all(dialog.table.item(0, column).textAlignment() & Qt.AlignRight for column in range(1, 3))
    assert [
        dialog.table.item(1, 0).text(),
        dialog.table.item(1, 1).text().strip(),
        dialog.table.item(1, 2).text().strip(),
    ] == ["Credit Hours", "2 earned", "0"]
    assert [
        dialog.table.item(2, 0).text(),
        dialog.table.item(2, 1).text().strip(),
        dialog.table.item(2, 2).text().strip(),
    ] == ["Sick Leave", "0", "1.5 used"]


def test_edit_day_requires_preview_confirmation(monkeypatch):
    _application()

    class FakeBackend:
        def __init__(self) -> None:
            self.calls: list[tuple[str, dict[str, float], dict[str, str] | None]] = []

        def preview_set_day(self, day: str, values: dict[str, float], comments: dict[str, str] | None = None):
            return {
                "before_values": {"annual": -2.0},
                "changed": [{"category": "annual", "value": -3.0}],
                "review_id": "review-1",
                "write_timestamp": "2026-01-16T12:00:00",
                "questions": [],
            }

        def set_day(self, day: str, values: dict[str, float], comments: dict[str, str] | None = None, **kwargs) -> None:
            self.calls.append((day, values, comments, kwargs))

    fake_backend = FakeBackend()
    monkeypatch.setattr(MainWindow, "refresh", lambda self: None)
    monkeypatch.setattr(MainWindow, "_ensure_leave_year", lambda self, selected: 2026)
    monkeypatch.setattr(MainWindow, "_backend", lambda self: fake_backend)
    window = MainWindow()

    class FakeEditDialog:
        def __init__(self, day, parent=None):
            self._values = {"annual": -3.0}
            self._comments = {"annual": "Doctor visit"}

        def exec(self):
            return 1

        def changes(self):
            return self._values, self._comments

    class FakePreviewDialog:
        def __init__(self, day, existing_values, new_values, parent=None):
            self.day = day
            self.existing_values = existing_values
            self.new_values = new_values

        def exec(self):
            return 0

    monkeypatch.setattr("useorlose_gui.main_window.DayEditDialog", FakeEditDialog)
    monkeypatch.setattr("useorlose_gui.main_window.SaveDayPreviewDialog", FakePreviewDialog)

    window.edit_day({"date": "2026-07-08", "entries": [{"category": "annual", "direction": "used", "hours": 2.0}]})

    assert fake_backend.calls == []

    class AcceptedPreviewDialog(FakePreviewDialog):
        def exec(self):
            return 1

    monkeypatch.setattr("useorlose_gui.main_window.SaveDayPreviewDialog", AcceptedPreviewDialog)

    window.edit_day({"date": "2026-07-08", "entries": [{"category": "annual", "direction": "used", "hours": 2.0}]})

    assert fake_backend.calls == [
        (
            "2026-07-08",
            {"annual": -3.0},
            {"annual": "Doctor visit"},
            {
                "acknowledge_fmla_overlap": False,
                "expected_review_id": "review-1",
                "write_timestamp": "2026-01-16T12:00:00",
            },
        )
    ]
