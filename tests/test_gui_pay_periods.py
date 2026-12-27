import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QGroupBox, QLabel

from useorlose_gui.main_window import (
    _PAY_PERIOD_USED_NOTE,
    ExpirationStatusDialog,
    MainWindow,
    _pay_period_rows,
)


def _application() -> QApplication:
    return QApplication.instance() or QApplication([])


def _period(number: int, *, touches: bool = True) -> dict:
    return {
        "number": number,
        "start": "2026-06-28",
        "end": "2026-07-11",
        "pay_date": "2026-07-17",
        "touches_display_month": touches,
        "totals": {
            "annual": {"earned": 6.0, "used": 2.0, "worked": 0.0, "net": 4.0},
            "credit": {"earned": 0.0, "used": 0.0, "worked": 0.0, "net": 0.0},
        },
        "ending_balances": {"annual": 14.0, "sick": 20.0, "credit": 0.0},
    }


def test_pay_period_rows_match_month_report_layout():
    rows, headers = _pay_period_rows(_period(14))
    assert headers == ["Leave Category", "Earned", "Used", "Balance"]
    assert rows == [
        ["Annual Leave", "6", "2", "14"],
        ["Sick Leave", "", "", "20"],
    ]


def test_pay_period_rows_explain_losses_in_other_when_movements_are_present():
    period = _period(14)
    period["movements"] = {
        "annual": {
            "earned": 6.0,
            "used": 2.0,
            "expired": 0.0,
            "forfeited": 0.0,
            "paid_out": 0.0,
            "adjustment": 0.0,
            "availability_only": 0.0,
            "opening": 8.0,
            "closing": 12.0,
            "available_closing": 12.0,
        },
        "travel_comp": {
            "earned": 0.0,
            "used": 0.0,
            "expired": 0.0,
            "forfeited": 8.0,
            "paid_out": 0.0,
            "adjustment": 0.0,
            "availability_only": 0.0,
            "opening": 8.0,
            "closing": 0.0,
            "available_closing": 0.0,
        },
        "credit": {
            "earned": 0.0,
            "used": 2.0,
            "expired": 1.0,
            "forfeited": 3.0,
            "paid_out": 4.0,
            "adjustment": -1.0,
            "availability_only": 2.0,
            "opening": 1.0,
            "closing": 0.0,
            "available_closing": 0.0,
        },
    }
    rows, headers = _pay_period_rows(period)
    assert headers == ["Leave Category", "Earned", "Used", "Other", "Balance"]
    # Ordinary use: 2 taken -> Used 2, Other blank (zero movement).
    assert any(row == ["Annual Leave", "6", "2", "", "14"] for row in rows)
    # Loss-only bank: 8 forfeited -> Used 0 and Other -8; the row stays
    # visible even though its closing balance is zero (blank Balance).
    assert ["Travel Comp", "", "", "-8", ""] in rows
    # Mixed row: only the 2 taken hours stay in Used; the signed Other
    # carries the adjustment and every loss bucket: -1 -1 -3 -4 -2 = -11.
    assert ["Credit Hours", "", "2", "-11", ""] in rows


def test_pay_period_rows_hide_other_column_when_every_cell_rounds_to_zero():
    period = _period(14)
    period["movements"] = {
        "annual": {
            "earned": 6.0,
            "used": 2.0,
            "expired": 0.0,
            "forfeited": 0.0,
            "paid_out": 0.0,
            "adjustment": 0.0,
            "availability_only": 0.0,
        },
    }
    rows, headers = _pay_period_rows(period)
    # No displayed Other cell is nonzero, so the whole column is dropped and
    # the four-column layout stays.
    assert headers == ["Leave Category", "Earned", "Used", "Balance"]
    assert rows == [
        ["Annual Leave", "6", "2", "14"],
        ["Sick Leave", "", "", "20"],
    ]


def test_pay_period_rows_keep_legacy_used_fallback_without_a_breakdown():
    period = _period(14)
    rows, headers = _pay_period_rows(period)
    assert headers == ["Leave Category", "Earned", "Used", "Balance"]
    assert rows == [
        ["Annual Leave", "6", "2", "14"],
        ["Sick Leave", "", "", "20"],
    ]


def test_pay_period_rows_missing_category_has_zero_movement_when_breakdown_present():
    period = _period(14)
    # Sick has a balance but no movement entry: with a breakdown present its
    # Used must be blank, never the legacy gross-Used fallback.
    period["movements"] = {"annual": {"earned": 6.0, "used": 2.0}}
    rows, headers = _pay_period_rows(period)
    assert headers == ["Leave Category", "Earned", "Used", "Balance"]
    assert ["Sick Leave", "", "", "20"] in rows


def test_gui_renders_separate_table_for_each_visible_pay_period(monkeypatch):
    _application()
    monkeypatch.setattr(MainWindow, "refresh", lambda self: None)
    window = MainWindow()
    window.month_json = {"pay_periods": [_period(14), _period(15), _period(13, touches=False)]}

    window._render_pay_periods()

    assert len(window.pay_period_tables) == 2
    groups = window.pay_period_widget.findChildren(QGroupBox)
    assert [group.title() for group in groups] == [
        "PP 14: 2026-06-28 to 2026-07-11",
        "PP 15: 2026-06-28 to 2026-07-11",
    ]
    table = window.pay_period_tables[0]
    assert [table.horizontalHeaderItem(column).text() for column in range(4)] == [
        "Leave Category",
        "Earned",
        "Used",
        "Balance",
    ]
    assert table.horizontalHeaderItem(0).textAlignment() & Qt.AlignLeft
    assert all(table.horizontalHeaderItem(column).textAlignment() & Qt.AlignRight for column in range(1, 4))
    assert table.rowCount() == 2
    assert [table.item(0, column).text() for column in range(4)] == ["Annual Leave", "6", "2", "14"]
    assert table.item(0, 0).textAlignment() & Qt.AlignLeft
    assert all(table.item(0, column).textAlignment() & Qt.AlignRight for column in range(1, 4))
    # One visible note in the section footer whenever a table renders.
    notes = [label for label in window.pay_period_widget.findChildren(QLabel) if label.text() == _PAY_PERIOD_USED_NOTE]
    assert len(notes) == 1
    assert notes[0].wordWrap() is True


def test_expiration_status_dialog_shows_one_eligibility_date(monkeypatch):
    """The expiration dialog keeps the inclusive deadline under Last
    eligible and the disposition under Status; no First Ineligible column
    and no second cutoff date on the lot table or the PPL summary."""
    _application()
    payload = {
        "as_of": "2026-01-16",
        "earliest_expiration_date": "2026-02-06",
        "warnings": [],
        "parental": {
            "ppl_windows": [
                {
                    "source_leave_year": "2025",
                    "last_eligible_usage_date": "2026-02-06",
                    "expiration_effective_date": "2026-02-07",
                    "scheduled_used_hours": 4.0,
                    "protected_scheduled_hours": 0.0,
                    "potential_unused_loss_hours": 1.0,
                    "expired_unused_hours": 0.0,
                }
            ]
        },
        "lots": [
            {
                "category": "annual",
                "earned_date": "2025-01-04",
                "earned_hours": 6.0,
                "remaining_hours": 4.0,
                "expiration_date": "2026-02-06",
                "expiration_effective_date": "2026-02-07",
                "pay_periods_remaining": 3,
                "hours_per_pay_period_to_use": 1.33,
                "status": "forfeited",
            }
        ],
        "expired_or_forfeited_this_leave_year": 2.0,
    }
    dialog = ExpirationStatusDialog(payload, [2, 3])
    headers = [dialog.table.horizontalHeaderItem(column).text() for column in range(dialog.table.columnCount())]
    assert headers == [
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
    assert dialog.table.rowCount() == 1
    # The inclusive deadline stays under Last eligible; the disposition
    # under Status. No cell carries the first-ineligible day.
    assert dialog.table.item(0, 4).text() == "2026-02-06"
    assert dialog.table.item(0, 7).text() == "forfeited"
    visible_texts = [
        dialog.table.item(0, column).text()
        for column in range(dialog.table.columnCount())
        if dialog.table.item(0, column) is not None
    ]
    assert "2026-02-07" not in visible_texts
    # The PPL summary uses "Last eligible:" and never "first ineligible".
    summary_texts = " | ".join(label.text() for label in dialog.findChildren(QLabel) if label.text())
    assert "Last eligible: 2026-02-06" in summary_texts
    assert "first ineligible" not in summary_texts.lower()
    assert "2026-02-07" not in summary_texts
    assert "You can still use the leave on the date shown under Last eligible." in summary_texts
    dialog.deleteLater()


def test_section_headings_are_bold(monkeypatch):
    _application()
    monkeypatch.setattr(MainWindow, "refresh", lambda self: None)
    window = MainWindow()

    assert window.pay_periods_label.font().bold() is True
    assert window.as_of_today_label.font().bold() is True
