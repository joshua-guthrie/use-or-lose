import json
from pathlib import Path
from runpy import run_path

from leave_year_support import tx
from useorlose.categories import CATEGORY_POLICIES
from useorlose.cli import set_day
from useorlose.config import init_config
from useorlose.cross_year import manual_ledger
from useorlose.storage import load_json


def _init_data_dir(data_dir: Path) -> Path:
    init_config(
        year=2026,
        leave_year_start="2026-01-11",
        annual_accrual=6.0,
        starting_balances={"annual": 120.0, "sick": 180.0},
        data_dir=data_dir,
    )
    return data_dir / "leave_years" / "2026.json"


def _json_output(capsys):
    return json.loads(capsys.readouterr().out)


def test_android_add_choices_and_edit_groups_use_day_eligibility():
    bridge = Path(__file__).resolve().parents[1] / "android/bridge/src/useorlose_editing.py"
    edit = run_path(str(bridge))["edit"]
    ledger = manual_ledger(2026, "2026-01-11", 0, {"annual": 100}, pay_periods=26)
    day = "2026-01-16"
    active = tx("effective-use", day, "annual", "used", 3, status="approved")
    ineffective = [
        tx("cancelled", day, "annual", "used", 8, status="cancelled", marker="keep"),
        tx("denied", day, "annual", "used", 4, status="denied"),
        tx("voided", day, "annual", "used", 1, void=True),
        tx("inactive-elsewhere", "2026-01-17", "annual", "used", 2, status="denied"),
    ]
    ledger["transactions"].extend([active, *ineffective])
    request = {"schema_version": 1, "year": 2026, "date": day}

    def call(operation, **overrides):
        source = (
            {"ledger": json.dumps(ledger)}
            if operation == "day_options"
            else {"files": {"leave_years/2026.json": json.dumps(ledger)}}
        )
        return json.loads(edit(json.dumps({**request, **source, "operation": operation, **overrides})))

    empty = call("day_options", date="2026-01-18")
    assert empty["ok"], empty
    options = empty["result"]["preview"]
    assert options["rows"] == []
    # Issue #90: the add-form directions come from the registry policy.
    # Carryover categories take Use and Earn; usage-tracking categories
    # record usage only (so the add form hides the direction selector), with
    # overtime as the one exception that records "worked" (issue #60).
    expected_choices = {
        category: (
            ["worked"]
            if category == "overtime"
            else ["used"]
            if policy.mode == "usage_tracking"
            else ["used", "earned"]
        )
        for category, policy in CATEGORY_POLICIES.items()
    }
    assert options["choices"] == expected_choices
    assert options["choices"]["sick"] == ["used", "earned"]
    assert options["choices"]["fmla"] == ["used"]
    assert options["choices"]["holiday"] == ["used"]
    assert options["choices"]["admin"] == ["used"]
    assert options["choices"]["overtime"] == ["worked"]
    assert options["choices"]["ppl"] == ["used", "earned"]
    populated = call("day_options")["result"]["preview"]
    assert populated["choices"] == options["choices"]
    assert [row["hours"] for row in populated["rows"] if row["editable"]] == [3]

    added = call("add_entry", category="sick", direction="used", hours=2, comment="New type")
    assert added["ok"], added
    assert added["result"]["preview"]["status"] == "planned"

    updated = call("edit_day", category="annual", direction="used", hours=2, comment=None)
    assert updated["ok"], updated
    preview = updated["result"]["preview"]
    assert preview["before_hours"] == 3
    assert preview["removed_transaction_ids"] == ["effective-use"]
    amended = json.loads(updated["result"]["files"]["leave_years/2026.json"])
    by_id = {row["id"]: row for row in amended["transactions"]}
    assert [by_id[row["id"]] for row in ineffective] == ineffective

    refused = call("edit_day", date="2026-01-17", category="annual", direction="used", hours=2, comment=None)
    assert refused["error"]["code"] == "NO_EDITABLE_GROUP"


def test_set_day_authoritatively_replaces_supplied_categories(tmp_path: Path, capsys):
    data_dir = tmp_path / "data"
    year_file = _init_data_dir(data_dir)
    capsys.readouterr()

    set_day(
        date="2026-07-08",
        authoritative=True,
        json_output=True,
        annual=-5.0,
        annual_comment="Appointment",
        credit=2.0,
        credit_comment="Stayed late",
        data_dir=data_dir,
    )
    first = _json_output(capsys)
    assert first["action"] == "set-day"
    assert len(first["created_transaction_ids"]) == 2

    set_day(
        date="2026-07-08",
        authoritative=True,
        json_output=True,
        annual=-3.0,
        credit=0.0,
        data_dir=data_dir,
    )
    second = _json_output(capsys)
    assert len(second["removed_transaction_ids"]) == 2
    assert len(second["created_transaction_ids"]) == 1
    assert second["changed"][0]["comment"] == "Appointment"

    leave_year = load_json(year_file)
    manual = [transaction for transaction in leave_year["transactions"] if transaction.get("source") == "set-day"]
    assert len(manual) == 1
    assert manual[0]["category"] == "annual"
    assert manual[0]["direction"] == "used"
    assert manual[0]["hours"] == 3.0
    assert manual[0]["description"] == "Appointment"
