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

from leave_year_support import tx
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
    assert year_end_balance == expected_end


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
        ledger=json.dumps(ledger),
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
