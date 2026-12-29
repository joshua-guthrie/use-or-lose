"""Bridge contract tests for the I09 history writes (useorlose_editing).

Covers the correction direction policy and eligibility, the mixed-metadata
protected section, and the reviewed post-delete balance preview computed on
the candidate store through the shared read facade. The shared-core
out-of-year date validation rides with the separately reviewed R3 change.
"""

import json
import math
from pathlib import Path
from runpy import run_path

import pytest

from android_bridge_support import (
    DAY,
    LEDGER,
    assert_cli_bytes,
    cli,
    file_hashes,
    freeze_write_clock,
    old_sorted_text,
    put_files,
    tree_digest,
)
from leave_year_support import tx
from useorlose.config_models import Config
from useorlose.cross_year import manual_ledger
from useorlose.read_api import dated_balance


def _edit():
    bridge = Path(__file__).resolve().parents[1] / "android/bridge/src/useorlose_editing.py"
    return run_path(str(bridge))["edit"]


def _call(edit, operation, **overrides):
    request = {"schema_version": 1, "year": 2026, "operation": operation, **overrides}
    return json.loads(edit(json.dumps(request)))


def _ledger_with(*rows):
    ledger = manual_ledger(2026, "2026-01-11", 6.0, {"annual": 100}, pay_periods=26)
    ledger["transactions"].extend(rows)
    return ledger


def test_correct_options_follow_the_category_policy():
    edit = _edit()
    annual = _ledger_with(tx("annual-row", "2026-01-16", "annual", "used", 1))
    result = _call(edit, "correct_options", ledger=json.dumps(annual), transaction_id="annual-row")
    assert result["ok"], result
    assert result["result"]["preview"]["directions"] == ["used", "earned", "worked", "adjusted"]

    ppl = _ledger_with(tx("ppl-row", "2026-01-16", "ppl", "used", 1))
    result = _call(edit, "correct_options", ledger=json.dumps(ppl), transaction_id="ppl-row")
    assert result["ok"], result
    assert result["result"]["preview"]["directions"] == ["used", "earned"]

    fmla = _ledger_with(tx("fmla-row", "2026-01-16", "fmla", "used", 1))
    result = _call(edit, "correct_options", ledger=json.dumps(fmla), transaction_id="fmla-row")
    assert result["ok"], result
    assert result["result"]["preview"]["directions"] == ["used"]

    legacy = _ledger_with(tx("legacy-row", "2026-01-16", "annual", "paid_out", 2, status="approved"))
    result = _call(edit, "correct_options", ledger=json.dumps(legacy), transaction_id="legacy-row")
    assert result["ok"], result
    # The existing supported direction is shown so it can stay unchanged.
    assert result["result"]["preview"]["directions"] == ["used", "earned", "worked", "adjusted", "paid_out"]


def test_correct_entry_validates_a_changed_direction():
    edit = _edit()
    ledger = _ledger_with(tx("annual-row", "2026-01-16", "annual", "used", 1))
    result = _call(
        edit,
        "correct_entry",
        ledger=json.dumps(ledger),
        transaction_id="annual-row",
        hours=2,
        reason="Payroll review",
        direction="earned",
    )
    assert result["ok"], result
    corrected = next(
        row
        for row in json.loads(result["result"]["files"]["leave_years/2026.json"])["transactions"]
        if row["id"] == "annual-row"
    )
    assert corrected["direction"] == "earned"
    assert corrected["description"] == "Payroll review"

    unchanged = _call(
        edit,
        "correct_entry",
        ledger=json.dumps(ledger),
        transaction_id="annual-row",
        hours=2,
        reason="Payroll review",
        direction="used",
    )
    assert unchanged["ok"], unchanged

    fmla = _ledger_with(tx("fmla-row", "2026-01-16", "fmla", "used", 1))
    refused = _call(
        edit,
        "correct_entry",
        ledger=json.dumps(fmla),
        transaction_id="fmla-row",
        hours=2,
        reason="Payroll review",
        direction="earned",
    )
    assert refused["error"]["code"] == "INVALID_DIRECTION", refused


def test_correct_entry_rejects_dates_outside_the_stored_leave_year():
    """The shared-core bounds check surfaces as a date-field bridge error."""
    edit = _edit()
    ledger = _ledger_with(tx("annual-row", "2026-01-16", "annual", "used", 1))
    outside = _call(
        edit,
        "correct_entry",
        ledger=json.dumps(ledger),
        transaction_id="annual-row",
        hours=2,
        reason="Payroll review",
        date="2026-01-10",
    )
    assert outside["error"]["code"] == "DATE_OUTSIDE_LEAVE_YEAR", outside
    assert outside["error"]["field"] == "date", outside
    assert outside["error"]["message"].startswith("DATE_OUTSIDE_LEAVE_YEAR: "), outside

    boundary = _call(
        edit,
        "correct_entry",
        ledger=json.dumps(ledger),
        transaction_id="annual-row",
        hours=2,
        reason="Payroll review",
        date=ledger["leave_year_end"],
    )
    assert boundary["ok"], boundary

    unchanged_date = _call(
        edit,
        "correct_entry",
        ledger=json.dumps(ledger),
        transaction_id="annual-row",
        hours=2,
        reason="Payroll review",
    )
    assert unchanged_date["ok"], unchanged_date


def test_correct_and_delete_refuse_generated_and_inactive_targets():
    edit = _edit()
    generated = tx("generated", "2026-01-16", "annual", "used", 1, source="carryover", carryover_generated=True)
    ledger = _ledger_with(generated, tx("void-row", "2026-01-16", "annual", "used", 1, void=True))
    files = {
        "config.json": json.dumps({"schema_version": 1, "defaults": {}}),
        "leave_years/2026.json": json.dumps(ledger),
    }
    for operation in ("correct_entry", "delete_entry"):
        result = _call(
            edit,
            operation,
            ledger=json.dumps(ledger),
            transaction_id="generated",
            hours=2,
            reason="Payroll review",
            files=files,
        )
        assert result["error"]["code"] == "ENTRY_NOT_EDITABLE", result
        assert "generated" not in result["error"]["message"], result
    result = _call(
        edit,
        "correct_entry",
        ledger=json.dumps(ledger),
        transaction_id="void-row",
        hours=2,
        reason="Payroll review",
    )
    assert result["error"]["code"] == "ENTRY_NOT_EDITABLE", result
    missing = _call(
        edit,
        "delete_entry",
        ledger=json.dumps(ledger),
        transaction_id="absent",
        files=files,
    )
    assert missing["error"]["code"] == "TRANSACTION_NOT_FOUND", missing
    assert "absent" not in missing["error"]["message"], missing


def test_delete_preview_computes_both_balances_and_returns_only_the_target_ledger():
    edit = _edit()
    ledger = _ledger_with(tx("del-target", "2026-01-16", "annual", "used", 2, status="approved"))
    files = {
        "config.json": json.dumps({"schema_version": 1, "defaults": {"time_increment_hours": 0.25}}),
        "leave_years/2026.json": json.dumps(ledger),
    }
    result = _call(
        edit,
        "delete_entry",
        ledger=json.dumps(ledger),
        transaction_id="del-target",
        files=files,
    )
    assert result["ok"], result
    preview = result["result"]["preview"]
    assert preview["category"] == "annual"
    assert preview["entry_date"] == "2026-01-16"
    assert preview["leave_year_end"] == ledger["leave_year_end"]

    entry_balance = preview["entry_date_balance"]
    year_end_balance = preview["year_end_balance"]
    assert isinstance(entry_balance, float) and math.isfinite(entry_balance)
    assert isinstance(year_end_balance, float) and math.isfinite(year_end_balance)

    # Only the edited ledger is a candidate file.
    assert set(result["result"]["files"]) == {"leave_years/2026.json"}
    deleted = json.loads(result["result"]["files"]["leave_years/2026.json"])
    # The serialized candidate is the original minus the target row: no
    # synthesized accruals from the read leak into the write.
    assert [row for row in deleted["transactions"] if row["id"] != "del-target"] == [
        row for row in ledger["transactions"] if row["id"] != "del-target"
    ]
    assert all(row["id"] != "del-target" for row in deleted["transactions"])

    # Both cutoffs match the shared read facade on the post-delete store.
    candidate = {name: json.loads(text) for name, text in files.items()}
    candidate["leave_years/2026.json"] = deleted
    expected_entry = dated_balance(candidate, {"year": 2026, "as_of": "2026-01-16"}, local_date="2026-01-16")[
        "balances"
    ]["annual"]
    expected_end = dated_balance(candidate, {"year": 2026, "as_of": ledger["leave_year_end"]}, local_date="2026-01-16")[
        "balances"
    ]["annual"]
    assert entry_balance == expected_entry
    # I277: the entry-date amount matches the unscoped desktop oracle exactly,
    # while the year-end preview deliberately carries the Android boundary's
    # six-tier final-period credit (+4 h): the difference IS the pinned
    # separation between the two calculation scopes.
    assert expected_end == 256.0
    assert year_end_balance == 260.0


def test_mixed_review_lists_editable_rows_and_separates_protected_activity():
    edit = _edit()
    ledger = _ledger_with(
        tx("first", "2026-01-16", "annual", "used", 1, description="Appointment"),
        tx("second", "2026-01-16", "annual", "used", 1),
        tx("void-row", "2026-01-16", "annual", "used", 3, void=True),
        tx("accrual", "2026-01-16", "annual", "earned", 6, source="auto_accrual"),
    )
    result = _call(
        edit,
        "edit_day",
        files={LEDGER: json.dumps(ledger)},
        date="2026-01-16",
        category="annual",
        direction="used",
        hours=2,
        comment=None,
    )
    assert result["ok"], result
    preview = result["result"]["preview"]
    assert preview["kind"] == "mixed_metadata"
    assert [row["id"] for row in preview["rows"]] == ["first", "second"]
    assert [row["id"] for row in preview["protected_rows"]] == ["void-row", "accrual"]
    # The mixed review carries no publishable files.
    assert result["result"]["files"] == {}


@pytest.mark.parametrize(
    ("operation", "arguments", "fields", "row_id", "balance"),
    [
        (
            "edit_day",
            ("set-day", "--authoritative", "--date", DAY, "--annual", "-2.25", "--annual-comment", "Café 😀"),
            {"date": DAY, "category": "annual", "direction": "used", "hours": 2.25, "comment": "Café 😀"},
            "20260116-002",
            97.75,
        ),
        (
            "add_entry",
            (
                "add",
                "--year",
                "2026",
                "--date",
                DAY,
                "--category",
                "annual",
                "--used",
                "2.25",
                "--description",
                "Café 😀",
            ),
            {"date": DAY, "category": "annual", "direction": "used", "hours": 2.25, "comment": "Café 😀"},
            "20260116-002",
            96.75,
        ),
        (
            "correct_entry",
            ("correct", "--id", "20260116-001", "--hours", "2.25", "--reason", "Café 😀"),
            {"transaction_id": "20260116-001", "hours": 2.25, "reason": "Café 😀"},
            "20260116-001",
            97.75,
        ),
        (
            "delete_entry",
            ("void", "--id", "20260116-001"),
            {"transaction_id": "20260116-001"},
            None,
            100.0,
        ),
    ],
)
def test_history_new_writes_match_cli_bytes_from_old_sorted_crlf(
    tmp_path, monkeypatch, operation, arguments, fields, row_id, balance
):
    freeze_write_clock(monkeypatch)
    edit = _edit()
    ledger = _ledger_with(tx("20260116-001", DAY, "annual", "used", 1, description="Original"))
    ledger["additive"] = {"text": "Café 😀", "hours": 2.25}
    files = {
        LEDGER: old_sorted_text(ledger),
        "config.json": old_sorted_text(Config().model_dump()),
        "holiday_cache/federal_holidays_2026.json": old_sorted_text({"holidays": []}),
        "leave_years/2027.json": old_sorted_text(manual_ledger(2027, "2027-01-10", 6.0, {})),
    }
    put_files(tmp_path, files)
    before = file_hashes(tmp_path, files)

    # Open on desktop and inspect/reject on the bridge with the old bytes in place.
    assert json.loads(cli(tmp_path, "snapshot", "--year", "2026", "--json").output)["leave_year"] == 2026
    options = _call(edit, "day_options", ledger=files[LEDGER], date=DAY)
    assert options["ok"] and options["result"]["files"] == {}
    rejected = _call(edit, "delete_entry", ledger=files[LEDGER], transaction_id="missing", files=files)
    assert rejected["error"]["code"] == "TRANSACTION_NOT_FOUND" and "result" not in rejected
    assert file_hashes(tmp_path, files) == before

    day_edit = operation in {"add_entry", "edit_day"}
    if day_edit:
        from useorlose.transaction_model import datetime as frozen_datetime

        monkeypatch.setitem(edit.__globals__, "datetime", frozen_datetime)
    source = {} if day_edit else {"ledger": files[LEDGER]}
    preview = _call(edit, operation, files=files, **source, **fields)
    # Cancel the review by discarding it; no bytes or generation can change.
    assert preview["ok"], preview
    assert file_hashes(tmp_path, files) == before

    replay_clock = ("--write-timestamp", preview["result"]["preview"]["write_timestamp"]) if day_edit else ()
    cli(tmp_path, *arguments, *replay_clock, "--json")
    edited = assert_cli_bytes(preview, tmp_path, LEDGER)[LEDGER]
    assert edited["additive"] == {"text": "Café 😀", "hours": 2.25}
    rows = [row for row in edited["transactions"] if row["date"] == DAY]
    if row_id is None:
        assert rows == []
        assert preview["result"]["preview"]["entry_date_balance"] == balance
    else:
        row = rows[-1]
        assert row["id"] == row_id
        assert row["hours"] == 2.25
        assert row["description"] == "Café 😀"
        assert row["updated_at"] == f"{DAY}T12:00:00"
    after = file_hashes(tmp_path, files)
    assert {name for name in before if before[name] != after[name]} == {LEDGER}
    assert tree_digest(before) != tree_digest(after)
    (backup,) = (tmp_path / "backups").iterdir()
    assert backup.read_bytes() == files[LEDGER].encode("utf-8")
    parsed = {name: json.loads(text) for name, text in files.items()}
    parsed[LEDGER] = edited
    assert dated_balance(parsed, {"year": 2026, "as_of": DAY}, local_date=DAY)["balances"]["annual"] == balance


def test_no_editable_group_uses_leave_category_and_direction_copy():
    edit = _edit()
    ledger = _ledger_with()
    result = _call(
        edit,
        "edit_day",
        date="2026-01-16",
        category="annual",
        direction="used",
        hours=3,
        comment=None,
        files={LEDGER: json.dumps(ledger)},
    )
    assert not result["ok"]
    assert result["error"]["code"] == "NO_EDITABLE_GROUP"
    assert result["error"]["field"] == "category"
    assert result["error"]["message"] == (
        "NO_EDITABLE_GROUP: There are no editable entries for this leave category and direction."
    )
    assert "result" not in result
