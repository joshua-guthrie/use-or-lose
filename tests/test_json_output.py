import json
from datetime import date
from pathlib import Path

import pytest

import useorlose.cli_helpers as cli_helpers_module
import useorlose.commands.balances as balances_module
from useorlose.cli import (
    add,
    balance,
    correct,
    daily_activity,
    list_transactions,
    pay_period_summary,
    pay_periods_summary,
    rollover,
    use_or_lose,
    validate,
    void,
    years,
)
from useorlose.config import init_config
from useorlose.ledger import add_transaction_to_leave_year, create_transaction
from useorlose.storage import write_json


def _init_data_dir(data_dir: Path) -> Path:
    init_config(
        year=2026,
        leave_year_start="2026-01-11",
        annual_accrual=6.0,
        starting_balances={
            "annual": 10.0,
            "sick": 20.0,
            "comp": 0.0,
            "credit": 0.0,
            "travel_comp": 0.0,
            "time_off_award": 0.0,
            "religious_comp": 0.0,
            "restored_annual": 0.0,
        },
        data_dir=data_dir,
    )
    return data_dir / "leave_years" / "2026.json"


def _json_output(capsys):
    return json.loads(capsys.readouterr().out)


def test_years_json_reports_backend_owned_metadata(tmp_path: Path, capsys):
    data_dir = tmp_path / "data"
    _init_data_dir(data_dir)
    invalid_path = data_dir / "leave_years" / "2027.json"
    invalid_path.write_text("not json", encoding="utf-8")
    year_path = data_dir / "leave_years" / "2026.json"
    leave_year = json.loads(year_path.read_text(encoding="utf-8"))
    leave_year["transactions"].append(
        {
            "id": "20260310-001",
            "date": "2026-03-10",
            "category": "overtime",
            "direction": "worked",
            "hours": 2.0,
            "status": "worked",
        }
    )
    write_json(year_path, leave_year, backup=False)
    capsys.readouterr()

    years(json_output=True, data_dir=data_dir)

    payload = _json_output(capsys)
    assert payload["years"] == [
        {
            "leave_year": 2026,
            "start_date": "2026-01-11",
            "end_date": "2027-01-09",
            "valid": True,
            "carryover_eligible": True,
        },
        {
            "leave_year": 2027,
            "start_date": None,
            "end_date": None,
            "valid": False,
        },
    ]
    assert "annual" in payload["visible_categories"]
    assert "overtime" in payload["visible_categories"]
    assert payload["warnings"] and payload["warnings"][0].startswith("2027.json:")


def test_add_balance_and_activity_emit_json(tmp_path: Path, capsys):
    data_dir = tmp_path / "data"
    _init_data_dir(data_dir)
    capsys.readouterr()

    add(
        year=2026,
        date="2026-03-10",
        category="annual",
        earned=None,
        used=4.0,
        worked=None,
        adjusted=None,
        description="Medical appointment",
        json_output=True,
        data_dir=data_dir,
    )
    added = _json_output(capsys)
    assert added["action"] == "added"
    assert added["transaction_id"] == "20260310-001"
    assert added["replaced_transaction_ids"] == []

    balance(year=2026, as_of="2026-03-10", json_output=True, data_dir=data_dir)
    balances = _json_output(capsys)
    assert balances["year"] == 2026
    assert balances["balances"]["annual"] == 30.0
    assert balances["automatic_accruals_posted"] == 0

    daily_activity(year=2026, date="2026-03-10", json_output=True, data_dir=data_dir)
    activity = _json_output(capsys)
    assert activity["has_activity"] is True
    assert activity["activity"]["used"]["annual"] == 4.0


def test_loading_legacy_data_removes_voided_transactions(tmp_path: Path, capsys):
    data_dir = tmp_path / "data"
    year_file = _init_data_dir(data_dir)
    leave_year = json.loads(year_file.read_text(encoding="utf-8"))
    active = create_transaction(
        date="2026-03-10",
        category="annual",
        direction="used",
        hours=4.0,
        existing_ids=[],
    )
    voided = create_transaction(
        date="2026-03-10",
        category="annual",
        direction="used",
        hours=8.0,
        existing_ids=[active.id],
    )
    add_transaction_to_leave_year(leave_year, active)
    add_transaction_to_leave_year(leave_year, voided)
    leave_year["transactions"][-1]["void"] = True
    leave_year["transactions"][-1]["void_reason"] = "Superseded"
    leave_year["transactions"][0]["void"] = False
    leave_year["transactions"][0]["correction_reason"] = None
    leave_year["transactions"][0]["reconcile_history"] = [{"old": {"hours": 1.0}}]
    write_json(year_file, leave_year)
    capsys.readouterr()

    list_transactions(year=2026, json_output=True, data_dir=data_dir)
    listed = _json_output(capsys)
    listed_ids = {transaction["id"] for transaction in listed["transactions"]}
    assert active.id in listed_ids
    assert voided.id not in listed_ids
    assert listed["available_leave_years"] == [2026]
    assert "annual" in listed["visible_categories"]
    assert listed["category_definitions"]["annual"]["label"] == "Annual"
    stored = json.loads(year_file.read_text(encoding="utf-8"))
    # Reads normalize private copies and preserve the exact legacy ledger.
    assert {transaction["id"] for transaction in stored["transactions"]} == listed_ids | {voided.id}
    assert stored == leave_year
    assert all("void" not in transaction for transaction in listed["transactions"])
    assert all("correction_reason" not in transaction for transaction in listed["transactions"])
    assert all("reconcile_history" not in transaction for transaction in listed["transactions"])

    balance(year=2026, as_of="2026-03-10", json_output=True, data_dir=data_dir)
    balances = _json_output(capsys)
    assert balances["balances"]["annual"] == 30.0

    daily_activity(year=2026, date="2026-03-10", json_output=True, data_dir=data_dir)
    activity = _json_output(capsys)
    assert activity["activity"]["used"]["annual"] == 4.0


def test_balance_without_year_defaults_to_today_and_infers_leave_year(tmp_path: Path, capsys, monkeypatch):
    """TEST-129: pin the CLI balances clock at Feb 29, 2028 (a leap day).

    The balance command reads ``today`` through ``commands.balances._date`` and
    resolves the ``today`` keyword through ``cli_helpers.date``; both are
    monkeypatched here so the read and the leave-year inference are frozen
    together. No production clock hook exists or is added.
    """
    data_dir = tmp_path / "data"

    class FrozenDate(date):
        @classmethod
        def today(cls):
            return cls(2028, 2, 29)

    monkeypatch.setattr(balances_module, "_date", FrozenDate)
    monkeypatch.setattr(cli_helpers_module, "date", FrozenDate)

    init_config(
        year=2028,
        leave_year_start="2028-01-01",
        annual_accrual=0.0,
        starting_balances={
            "annual": 10.0,
            "sick": 20.0,
            "comp": 0.0,
            "credit": 0.0,
            "travel_comp": 0.0,
            "time_off_award": 0.0,
            "religious_comp": 0.0,
            "restored_annual": 0.0,
        },
        data_dir=data_dir,
    )
    # The covering leave year contains the frozen leap day (Jan 1, 2028 through
    # Jan 12, 2029). init seeds the automatic accruals at creation: a zero
    # annual rate keeps annual at its 10 h opening, and the four stored sick
    # accruals through Feb 29 are part of the pinned ledger, not a surprise.
    year_path = data_dir / "leave_years" / "2028.json"
    before = year_path.read_bytes()
    capsys.readouterr()

    balance(json_output=True, data_dir=data_dir)
    balances = _json_output(capsys)

    assert balances["year"] == 2028
    assert balances["as_of"] == "2028-02-29"
    assert balances["balances"]["annual"] == 10.0
    assert balances["balances"]["sick"] == 36.0  # 20 opening + 4 stored 4 h accruals
    assert balances["automatic_accruals_posted"] == 0
    assert balances["automatic_accruals_posted_through"] == "2028-02-29"
    # A plain balance read never rewrites the datastore.
    assert year_path.read_bytes() == before


def test_balance_as_of_leave_year_end_keyword(tmp_path: Path, capsys):
    data_dir = tmp_path / "data"
    _init_data_dir(data_dir)
    capsys.readouterr()

    balance(year=2026, as_of="leave-year-end", json_output=True, data_dir=data_dir)
    balances = _json_output(capsys)

    assert balances["year"] == 2026
    assert balances["as_of"] == "2027-01-09"
    assert balances["balances"]["annual"] == 166.0
    assert balances["balances"]["sick"] == 124.0


def test_balance_as_of_future_date_infers_year_and_includes_future_accruals(tmp_path: Path, capsys):
    data_dir = tmp_path / "data"
    _init_data_dir(data_dir)
    capsys.readouterr()

    balance(as_of="2026-04-03", json_output=True, data_dir=data_dir)
    balances = _json_output(capsys)

    assert balances["year"] == 2026
    assert balances["as_of"] == "2026-04-03"
    assert balances["balances"]["annual"] == 40.0
    assert balances["balances"]["sick"] == 40.0


def test_use_or_lose_json_output(tmp_path: Path, capsys):
    data_dir = tmp_path / "data"
    _init_data_dir(data_dir)
    capsys.readouterr()

    use_or_lose(year=2026, json_output=True, data_dir=data_dir)
    payload = _json_output(capsys)

    assert payload["year"] == 2026
    assert payload["as_of"] == "2027-01-09"
    assert payload["projected"] is True
    assert payload["project_to"] == "2027-01-09"
    assert payload["balances"]["annual"] == 166.0
    assert payload["use_or_lose"]["carryover_limit"] == 240.0
    assert payload["use_or_lose"]["annual_carryover"] == 166.0
    assert payload["use_or_lose"]["use_or_lose"] == 0.0


def test_correct_and_void_emit_json(tmp_path: Path, capsys):
    data_dir = tmp_path / "data"
    year_file = _init_data_dir(data_dir)
    leave_year = json.loads(year_file.read_text(encoding="utf-8"))
    transaction = create_transaction(
        date="2026-03-10",
        category="annual",
        direction="used",
        hours=4.0,
        existing_ids=[],
    )
    add_transaction_to_leave_year(leave_year, transaction)
    write_json(year_file, leave_year)
    capsys.readouterr()

    correct(id=transaction.id, hours=3.0, reason="Actual use", json_output=True, data_dir=data_dir)
    corrected = _json_output(capsys)
    assert corrected["action"] == "corrected"
    assert corrected["transaction_id"] == transaction.id
    assert corrected["transaction"]["hours"] == 3.0

    void(id=transaction.id, reason="Entered in error", json_output=True, data_dir=data_dir)
    voided = _json_output(capsys)
    assert voided["action"] == "deleted"
    assert voided["deleted_transaction_ids"] == [transaction.id]


def test_pay_period_commands_emit_json(tmp_path: Path, capsys):
    data_dir = tmp_path / "data"
    _init_data_dir(data_dir)
    capsys.readouterr()

    pay_period_summary(year=2026, date="2026-01-20", daily=True, json_output=True, data_dir=data_dir)
    period = _json_output(capsys)
    assert period["pay_period"]["pay_period_number"] == 1
    assert period["automatic_accruals_posted"] == 0
    assert period["daily_activity"] is not None

    pay_periods_summary(year=2026, json_output=True, data_dir=data_dir)
    periods = _json_output(capsys)
    assert periods["year"] == 2026
    assert len(periods["pay_periods"]) == 26
    assert periods["automatic_accruals_posted"] == 0


def test_validate_and_rollover_emit_json(tmp_path: Path, capsys):
    data_dir = tmp_path / "data"
    _init_data_dir(data_dir)
    capsys.readouterr()

    validate(json_output=True, data_dir=data_dir)
    validation = _json_output(capsys)
    assert validation["ok"] is True
    assert validation["results"][0]["ok"] is True

    rollover(from_year=2026, to_year=2027, preview=True, json_output=True, data_dir=data_dir)
    preview = _json_output(capsys)
    assert preview["action"] == "preview"
    assert preview["from_year"] == 2026
    assert preview["to_year"] == 2027


def test_validate_json_reports_issues_without_prompting(tmp_path: Path, capsys):
    data_dir = tmp_path / "data"
    year_file = _init_data_dir(data_dir)
    leave_year = json.loads(year_file.read_text(encoding="utf-8"))
    leave_year["transactions"].append(
        {
            "id": "bad-001",
            "date": "2026-3-10",
            "category": "annual",
            "direction": "used",
            "hours": 1.0,
        }
    )
    year_file.write_text(json.dumps(leave_year), encoding="utf-8")
    capsys.readouterr()

    with pytest.raises(SystemExit) as excinfo:
        validate(json_output=True, data_dir=data_dir)

    assert excinfo.value.code == 2
    validation = _json_output(capsys)
    assert validation["ok"] is False
    assert validation["results"][0]["issues"]
