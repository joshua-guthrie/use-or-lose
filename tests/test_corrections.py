"""Verify corrections preserve transaction identity and lot metadata."""

import json
from copy import deepcopy
from pathlib import Path

import pytest
from typer.testing import CliRunner

from useorlose.cli import app, correct
from useorlose.config import init_config
from useorlose.cross_year import AccountingError
from useorlose.editing import correct_entry
from useorlose.ledger import add_transaction_to_leave_year, create_transaction
from useorlose.storage import write_json


def test_correct_updates_transaction_in_place(tmp_path: Path):
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    init_config(
        year=2026,
        leave_year_start="2026-01-11",
        annual_accrual=6.0,
        starting_balances={
            "annual": 120.0,
            "sick": 180.0,
            "comp": 0.0,
            "credit": 0.0,
            "travel_comp": 0.0,
            "time_off_award": 0.0,
            "religious_comp": 0.0,
            "restored_annual": 0.0,
        },
        data_dir=data_dir,
    )

    year_file = data_dir / "leave_years" / "2026.json"
    leave_year = json.loads(year_file.read_text())
    t = create_transaction(date="2026-03-10", category="annual", direction="used", hours=4.0, existing_ids=[])
    t.expiration_date = "2026-12-31"
    t.earned_transaction_id = "20260101-001"
    add_transaction_to_leave_year(leave_year, t)
    write_json(year_file, leave_year)

    correct(id=t.id, hours=3.0, reason="Only used 3 hours", data_dir=data_dir)

    ly2 = json.loads(year_file.read_text())
    matches = [x for x in ly2["transactions"] if x["id"] == t.id]
    assert len(matches) == 1
    assert abs(matches[0]["hours"] - 3.0) < 1e-6
    assert matches[0]["description"] == "Only used 3 hours"
    assert matches[0]["expiration_date"] == "2026-12-31"
    assert matches[0]["earned_transaction_id"] == "20260101-001"
    assert "void" not in matches[0]
    assert "replaces_transaction_id" not in matches[0]


_OUTSIDE_MESSAGE = (
    "The corrected date must be within this entry's leave year. "
    "To use a different leave year, add the entry there and review this entry separately."
)


@pytest.fixture
def ledger_with_entry():
    ledger = {"leave_year": 2026, "leave_year_start": "2026-01-11", "leave_year_end": "2027-01-09"}
    tx = create_transaction(date="2026-03-10", category="annual", direction="used", hours=4.0, existing_ids=[])
    add_transaction_to_leave_year(ledger, tx)
    return ledger, tx.id


@pytest.mark.parametrize("date", ["2026-01-11", "2027-01-09"])
def test_correct_accepts_inclusive_leave_year_bounds(ledger_with_entry, date):
    ledger, transaction_id = ledger_with_entry
    correct_entry(ledger, transaction_id=transaction_id, hours=3.0, reason="Wrong date", date=date)

    assert ledger["transactions"][0]["id"] == transaction_id
    assert ledger["transactions"][0]["date"] == date


@pytest.mark.parametrize("date", ["2026-01-10", "2027-01-10"])
def test_correct_rejects_dates_just_outside_leave_year(ledger_with_entry, date):
    ledger, transaction_id = ledger_with_entry
    before = deepcopy(ledger)
    with pytest.raises(AccountingError) as error:
        correct_entry(ledger, transaction_id=transaction_id, hours=3.0, reason="Wrong date", date=date)

    assert error.value.code == "DATE_OUTSIDE_LEAVE_YEAR"
    assert getattr(error.value, "field", None) == "date"
    assert str(error.value) == f"DATE_OUTSIDE_LEAVE_YEAR: {_OUTSIDE_MESSAGE}"
    assert ledger == before


@pytest.mark.parametrize(
    ("bound", "value"),
    [
        ("leave_year_end", None),
        ("leave_year_end", "2027-02-30"),
        ("leave_year_end", 20270109),
        ("leave_year_end", "2026-01-10"),
        ("leave_year_start", "20260111"),
        ("leave_year_end", "2027-W01-6"),
        ("leave_year_start", "2026-1-11"),
        ("leave_year_end", "2027-01-09T00:00:00+00:00"),
    ],
    ids=["missing", "malformed", "wrong-type", "inverted", "compact", "week-date", "unpadded", "offset"],
)
def test_correct_rejects_date_when_stored_bounds_unavailable(ledger_with_entry, bound, value):
    ledger, transaction_id = ledger_with_entry
    if value is None:
        del ledger[bound]
    else:
        ledger[bound] = value
    before = deepcopy(ledger)
    with pytest.raises(AccountingError) as error:
        correct_entry(ledger, transaction_id=transaction_id, hours=3.0, reason="Wrong date", date="2026-03-11")

    assert error.value.code == "LEAVE_YEAR_BOUNDS_UNAVAILABLE"
    assert getattr(error.value, "field", None) == "date"
    assert str(error.value) == (
        "LEAVE_YEAR_BOUNDS_UNAVAILABLE: The stored leave-year dates are unavailable. The entry date was not changed."
    )
    assert ledger == before


def test_correct_without_date_still_works_when_stored_bounds_missing(ledger_with_entry):
    ledger, transaction_id = ledger_with_entry
    del ledger["leave_year_start"]
    del ledger["leave_year_end"]
    correct_entry(ledger, transaction_id=transaction_id, hours=3.0, reason="Wrong hours", date=None)

    assert ledger["transactions"][0]["id"] == transaction_id
    assert ledger["transactions"][0]["date"] == "2026-03-10"
    assert ledger["transactions"][0]["hours"] == 3.0


@pytest.mark.parametrize("mode", [("--preview",), ()], ids=["preview", "apply"])
def test_correct_cli_rejects_date_in_another_leave_year(tmp_path: Path, ledger_with_entry, mode):
    ledger, transaction_id = ledger_with_entry
    data_dir = tmp_path / "data"
    year_file = data_dir / "leave_years" / "2026.json"
    next_year_file = data_dir / "leave_years" / "2027.json"
    year_file.parent.mkdir(parents=True)
    write_json(year_file, ledger)
    write_json(
        next_year_file,
        {"leave_year": 2027, "leave_year_start": "2027-01-10", "leave_year_end": "2028-01-08", "transactions": []},
    )
    before = year_file.read_bytes(), next_year_file.read_bytes()

    result = CliRunner().invoke(
        app,
        [
            "correct",
            "--id",
            transaction_id,
            "--hours",
            "3.0",
            "--reason",
            "Wrong date",
            "--date",
            "2027-01-10",
            "--data-dir",
            str(data_dir),
            *mode,
        ],
    )

    assert result.exit_code == 2, result.output
    assert " ".join(result.output.split()) == f"ERROR: DATE_OUTSIDE_LEAVE_YEAR: {_OUTSIDE_MESSAGE}"
    assert (year_file.read_bytes(), next_year_file.read_bytes()) == before


@pytest.mark.parametrize("mode", [(), ("--preview",)], ids=["apply", "preview"])
def test_correct_cli_distinguishes_blank_and_omitted_date(tmp_path, ledger_with_entry, mode):
    ledger, transaction_id = ledger_with_entry
    year_file = tmp_path / "leave_years" / "2026.json"
    year_file.parent.mkdir()
    # Only date changes require canonical bounds. Do not rely on the original
    # transaction's date to repair a stored bound.
    ledger["leave_year_start"] = "20260111"
    write_json(year_file, ledger)
    before = year_file.read_bytes()
    args = ["correct", "--id", transaction_id, "--hours", "3", "--reason", "Wrong hours", "--data-dir", str(tmp_path)]
    runner = CliRunner()

    for date in ("", " \t ", "not-a-date"):
        result = runner.invoke(app, [*args, *mode, "--date", date])
        assert result.exit_code == 2, result.output
        assert " ".join(result.output.split()) == " ".join(
            f"ERROR: Invalid date: {date}. Use YYYY-MM-DD, for example 2026-01-11, or today.".split()
        )
        assert year_file.read_bytes() == before

    rejected = runner.invoke(app, [*args, *mode, "--date", "2026-03-11"])
    assert rejected.exit_code == 2 and "LEAVE_YEAR_BOUNDS_UNAVAILABLE" in rejected.output
    assert year_file.read_bytes() == before

    unchanged_date = runner.invoke(app, [*args, *mode, "--json"])
    assert unchanged_date.exit_code == 0, unchanged_date.output
    payload = json.loads(unchanged_date.stdout)
    row = payload["replacement" if mode else "transaction"]
    assert (row["date"], row["hours"]) == ("2026-03-10", 3)
    assert (year_file.read_bytes() == before) == bool(mode)
