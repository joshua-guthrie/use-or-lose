"""I277: the Android six-tier final-period credit, without a stored profile.

The bridge opt-in is operation-local (a ContextVar reset in ``finally``):
Android creation seeds the ten-hour final period for every six-hour tier,
Android reads resolve the corrected close, and the plain CLI/desktop paths
stay exactly flat. Stored history is never rewritten and the raw backup
payload passes through untouched.
"""

import json
from datetime import date
from pathlib import Path
from runpy import run_path
from tempfile import TemporaryDirectory

from android_bridge_support import bridge_call
from leave_year_support import tx

ROOT = Path(__file__).resolve().parents[1]
BACKUP_DIGEST = "c035db0c4c8493b474152e6cd13f91f125ae6b0b76caed47a9e09b42d8728d05"

ZERO_BALANCES = {
    "annual": 0.0,
    "sick": 0.0,
    "comp": 0.0,
    "credit": 0.0,
    "travel_comp": 0.0,
    "time_off_award": 0.0,
    "religious_comp": 0.0,
    "restored_annual": 0.0,
}


def _probe_call():
    return run_path(str(ROOT / "android/bridge/src/useorlose_probe.py"))["call"]


def _bridge_manual(year, start, pay_periods, annual, sick=4.0, balances=None):
    response = bridge_call(
        "creation",
        "manual_create",
        year=year,
        leave_year_start=start,
        pay_periods=pay_periods,
        annual_accrual=annual,
        sick_accrual=sick,
        balances=balances if balances is not None else ZERO_BALANCES,
        timezone="America/New_York",
    )
    assert response["ok"], response
    return response["result"]


def _annual(ledger):
    return [
        row
        for row in ledger.get("transactions", [])
        if row.get("category") == "annual" and row.get("source") == "auto_accrual"
    ]


def _probe_read(files, operation, **request):
    reply = json.loads(
        _probe_call()(
            json.dumps(
                {
                    "schema_version": 1,
                    "local_date": request.pop("local_date", "2026-01-16"),
                    "files": files,
                    "request": {"operation": operation, **request},
                }
            )
        )
    )
    assert reply["ok"], reply
    return reply["result"]


def _raw_files(ledger, config=None):
    files = {
        "config.json": json.dumps(config if config is not None else {"schema_version": 1}),
        "leave_years/2026.json": json.dumps(ledger),
    }
    return files


# --- A3: real final-period credits -------------------------------------------


def test_2026_six_tier_credits_160_with_one_ten_on_the_final_posting_date():
    result = _bridge_manual(2026, "2026-01-11", 26, 6.0)
    ledger = json.loads(result["files"]["leave_years/2026.json"])
    annual = _annual(ledger)
    assert len(annual) == 26
    assert sum(row["hours"] for row in annual) == 160.0
    assert [row["hours"] for row in annual].count(6.0) == 25
    final = annual[-1]
    assert final["hours"] == 10.0
    assert final["date"] == "2027-01-09"
    # Zero opening, use and adjustments: the total is exactly the credits.
    assert ledger["starting_balances"] == ZERO_BALANCES
    # The independent bridge year-end read agrees with the created rows.
    read = _probe_read(
        {
            "config.json": result["files"]["config.json"],
            "leave_years/2026.json": json.dumps(ledger),
        },
        "dated_balance",
        year=2026,
        as_of="2027-01-09",
        local_date="2026-01-16",
    )
    assert read["balances"]["annual"] == 160.0


def test_2023_27_period_year_credits_166():
    result = _bridge_manual(2023, "2023-01-01", 27, 6.0)
    ledger = json.loads(result["files"]["leave_years/2023.json"])
    annual = _annual(ledger)
    assert len(annual) == 27
    assert sum(row["hours"] for row in annual) == 166.0
    assert annual[-1]["hours"] == 10.0
    assert annual[-1]["date"] == "2024-01-13"
    read = _probe_read(
        {
            "config.json": result["files"]["config.json"],
            "leave_years/2023.json": json.dumps(ledger),
        },
        "dated_balance",
        year=2023,
        as_of="2024-01-13",
        local_date="2026-01-16",
    )
    assert read["balances"]["annual"] == 166.0


def test_exact_custom_six_point_zero_credits_the_final_period():
    # 6.0 through the real setup flow (the exact Custom value, not a preset
    # request twice): same final-period credit.
    result = _bridge_manual(2026, "2026-01-11", 26, 6.0)
    ledger = json.loads(result["files"]["leave_years/2026.json"])
    assert _annual(ledger)[-1]["hours"] == 10.0
    assert sum(row["hours"] for row in _annual(ledger)) == 160.0


def test_other_tiers_and_sick_never_bonus():
    for annual in (4.0, 8.0):
        result = _bridge_manual(2026, "2026-01-11", 26, annual)
        ledger = json.loads(result["files"]["leave_years/2026.json"])
        rows = _annual(ledger)
        assert sum(row["hours"] for row in rows) == 26 * annual
        assert rows[-1]["hours"] == annual
    sick = [
        row
        for row in json.loads(_bridge_manual(2026, "2026-01-11", 26, 6.0)["files"]["leave_years/2026.json"])[
            "transactions"
        ]
        if row.get("category") == "sick" and row.get("source") == "auto_accrual"
    ]
    assert sum(row["hours"] for row in sick) == 104.0


def test_midyear_change_into_six_gets_the_bonus():
    created = _bridge_manual(2026, "2026-01-11", 26, 4.0)
    files = {
        "config.json": created["files"]["config.json"],
        "leave_years/2026.json": created["files"]["leave_years/2026.json"],
    }
    changed = bridge_call(
        "maintenance",
        "accrual_change",
        year=2026,
        category="annual",
        effective_date="2026-07-12",
        hours=6.0,
        reason="anniversary",
        files=files,
    )
    assert changed["ok"], changed
    ledger = json.loads(changed["result"]["files"]["leave_years/2026.json"])
    annual = _annual(ledger)
    # 13 periods at 4, 12 at 6, and the 10-hour final period.
    assert sum(row["hours"] for row in annual) == 13 * 4 + 12 * 6 + 10
    assert annual[-1]["hours"] == 10.0


def test_midyear_change_out_of_six_loses_the_bonus():
    created = _bridge_manual(2026, "2026-01-11", 26, 6.0)
    files = {
        "config.json": created["files"]["config.json"],
        "leave_years/2026.json": created["files"]["leave_years/2026.json"],
    }
    changed = bridge_call(
        "maintenance",
        "accrual_change",
        year=2026,
        category="annual",
        effective_date="2026-07-12",
        hours=8.0,
        reason="15-year service accrual",
        files=files,
    )
    assert changed["ok"], changed
    ledger = json.loads(changed["result"]["files"]["leave_years/2026.json"])
    annual = _annual(ledger)
    assert sum(row["hours"] for row in annual) == 13 * 6 + 13 * 8
    assert annual[-1]["hours"] == 8.0


def test_effective_date_boundary_on_and_after_the_final_posting_date():
    # A change effective ON the final posting date (inclusive) re-rates the
    # final period to six and credits ten.
    created = _bridge_manual(2026, "2026-01-11", 26, 4.0)
    files = {
        "config.json": created["files"]["config.json"],
        "leave_years/2026.json": created["files"]["leave_years/2026.json"],
    }
    on = bridge_call(
        "maintenance",
        "accrual_change",
        year=2026,
        category="annual",
        effective_date="2027-01-09",
        hours=6.0,
        reason="boundary probe",
        files=files,
    )
    assert on["ok"], on
    ledger = json.loads(on["result"]["files"]["leave_years/2026.json"])
    annual = _annual(ledger)
    assert annual[-1]["hours"] == 10.0
    assert annual[-1]["date"] == "2027-01-09"

    # A change effective one day AFTER the final posting date leaves the
    # final period at its old rate (no bonus) and posts nothing outside.
    after = bridge_call(
        "maintenance",
        "accrual_change",
        year=2026,
        category="annual",
        effective_date="2027-01-10",
        hours=6.0,
        reason="after-close probe",
        files=files,
    )
    assert after["ok"], after
    ledger = json.loads(after["result"]["files"]["leave_years/2026.json"])
    annual = _annual(ledger)
    assert sum(row["hours"] for row in annual) == 26 * 4.0
    assert annual[-1]["hours"] == 4.0
    assert all(row["date"] <= "2027-01-09" for row in annual)


def test_a_non_full_final_period_never_gets_ten():
    # 25 recorded periods while the year claims 26: the recorded last period
    # is not the year's full final period, so no ten-hour credit anywhere.
    from useorlose.cross_year import manual_ledger

    ledger = manual_ledger(2026, "2026-01-11", 6.0, {}, pay_periods=26)
    ledger["pay_period_count"] = 27
    ledger["pay_periods"] = ledger["pay_periods"][:-1]
    last_end = ledger["pay_periods"][-1]["end_date"]
    ledger["transactions"] = [
        row
        for row in ledger["transactions"]
        if not (row.get("source") == "auto_accrual" and row.get("date") > last_end)
    ]
    result = _probe_read(
        _raw_files(ledger),
        "dated_balance",
        year=2026,
        as_of="2027-01-09",
        local_date="2026-01-16",
    )
    assert result["balances"]["annual"] == 25 * 6.0


def test_read_correction_refuses_a_stated_count_that_does_not_match_the_recorded_schedule():
    # 26 recorded periods (complete schedule, unchanged year-end date) while
    # the year claims 27: the recorded last period is not a complete final
    # period, so the read must NOT correct the stored six (I277-REV-01).
    from useorlose.cross_year import manual_ledger

    ledger = manual_ledger(2026, "2026-01-11", 6.0, {}, pay_periods=26)
    ledger["pay_period_count"] = 27
    result = _probe_read(
        _raw_files(ledger),
        "dated_balance",
        year=2026,
        as_of="2027-01-09",
        local_date="2026-01-16",
    )
    assert result["balances"]["annual"] == 156.0


def test_read_correction_refuses_two_generated_sixes_in_the_final_period():
    # A duplicated generated six makes the candidate ambiguous: the read must
    # leave both rows stored and never correct either (I277-REV-01).
    from useorlose.cross_year import manual_ledger

    ledger = manual_ledger(2026, "2026-01-11", 6.0, {}, pay_periods=26)
    duplicate = dict(
        next(
            row
            for row in ledger["transactions"]
            if row.get("source") == "auto_accrual"
            and row.get("category") == "annual"
            and row.get("date") == "2027-01-09"
        )
    )
    duplicate["id"] = "20270109-999"
    ledger["transactions"].append(duplicate)
    result = _probe_read(
        _raw_files(ledger),
        "dated_balance",
        year=2026,
        as_of="2027-01-09",
        local_date="2026-01-16",
    )
    assert result["balances"]["annual"] == 162.0  # 156 + the extra stored six, no ten


def test_read_correction_refuses_when_a_ten_is_already_recorded():
    # A recorded ten in the final period must never be credited again: the
    # stored six stays six and the read adds nothing (I277-REV-01).
    from useorlose.cross_year import manual_ledger

    ledger = manual_ledger(2026, "2026-01-11", 6.0, {}, pay_periods=26)
    for row in ledger["transactions"]:
        if row.get("source") == "auto_accrual" and row.get("category") == "annual" and row.get("date") == "2027-01-09":
            row["hours"] = 10.0
    result = _probe_read(
        _raw_files(ledger),
        "dated_balance",
        year=2026,
        as_of="2027-01-09",
        local_date="2026-01-16",
    )
    assert result["balances"]["annual"] == 160.0


def test_read_correction_requires_the_effective_rate_to_be_exactly_six():
    # A stored six whose posting date's effective rate is eight must not be
    # corrected: the row does not represent a six-tier accrual (I277-REV-01).
    from useorlose.cross_year import manual_ledger

    ledger = manual_ledger(2026, "2026-01-11", 6.0, {}, pay_periods=26)
    ledger["accrual_rate_changes"] = [
        {"category": "annual", "effective_date": "2026-12-27", "hours_per_pay_period": 8.0, "reason": "synthetic"}
    ]
    result = _probe_read(
        _raw_files(ledger),
        "dated_balance",
        year=2026,
        as_of="2027-01-09",
        local_date="2026-01-16",
    )
    assert result["balances"]["annual"] == 156.0

    # The inclusive posting-date boundary: a change effective ON the posting
    # date re-rates that date to eight (no correction), while a change one
    # day AFTER it leaves the effective rate six (correction applies).
    on = json.loads(json.dumps(ledger))
    on["accrual_rate_changes"] = [
        {"category": "annual", "effective_date": "2027-01-09", "hours_per_pay_period": 8.0, "reason": "synthetic"}
    ]
    result = _probe_read(
        _raw_files(on),
        "dated_balance",
        year=2026,
        as_of="2027-01-09",
        local_date="2026-01-16",
    )
    assert result["balances"]["annual"] == 156.0
    after = json.loads(json.dumps(ledger))
    after["accrual_rate_changes"] = [
        {"category": "annual", "effective_date": "2027-01-10", "hours_per_pay_period": 8.0, "reason": "synthetic"}
    ]
    result = _probe_read(
        _raw_files(after),
        "dated_balance",
        year=2026,
        as_of="2027-01-09",
        local_date="2026-01-16",
    )
    assert result["balances"]["annual"] == 160.0


def test_read_correction_still_applies_to_the_pinned_fixture():
    files = _backup_files()
    result = _probe_read(
        files,
        "scheduled_year_end",
        year=2026,
        date="2026-01-16",
        local_date="2026-01-16",
    )
    assert result["balances"]["annual"] == 243.0
    assert result["balances"]["sick"] == 124.0


# --- A4: existing data -------------------------------------------------------


def _backup_files():
    """The pinned version-1 base backup, rebuilt from the committed Calendar
    fixture through the same shared export recipe the base used. Portable:
    no host-side /tmp file, works on a clean checkout (including Windows)."""
    from hashlib import sha256

    from useorlose.read_api import export_backup

    root = ROOT / "android/qa/fixtures/calendar-2026"
    fixture_files = {
        str(path.relative_to(root).as_posix()): json.loads(path.read_text(encoding="utf-8"))
        for path in sorted(root.rglob("*.json"))
    }
    archive = export_backup(
        fixture_files,
        {"source_label": "android", "exported_at": "2026-01-16T00:00:00"},
        local_date="2026-01-16",
    )
    text = json.dumps(archive, sort_keys=True, separators=(",", ":"), ensure_ascii=True) + "\n"
    assert sha256(text.encode("utf-8")).hexdigest() == BACKUP_DIGEST, (
        "the rebuilt base backup does not match the pinned digest"
    )
    return {
        "config.json": json.dumps(archive["config"]),
        "leave_years/2026.json": json.dumps(archive["leave_years"]["2026"]),
        "holiday_cache/federal_holidays_2026.json": json.dumps(archive["holiday_cache"]["federal_holidays_2026"]),
    }


def test_old_backup_reads_the_corrected_close_and_keeps_its_bytes():
    files = _backup_files()
    before = {name: text for name, text in files.items()}
    result = _probe_read(
        files,
        "scheduled_year_end",
        year=2026,
        date="2026-01-16",
        local_date="2026-01-16",
    )
    # 243 annual / 124 sick at the scheduled close, carried 240, 3 at risk.
    assert result["balances"]["annual"] == 243.0
    assert result["balances"]["sick"] == 124.0
    assert result["use_or_lose"]["annual_carryover"] == 240.0
    assert result["use_or_lose"]["use_or_lose"] == 3.0
    # The raw payload is untouched: reads never rewrite the stored bytes.
    assert files == before


def test_recorded_adjustment_survives_and_an_existing_ten_is_not_credited_again():
    files = _backup_files()
    ledger = json.loads(files["leave_years/2026.json"])

    # A synthetic recorded +4 adjustment inside the final period.
    adjustment = tx("plus-four", "2027-01-05", "annual", "adjusted", 4.0, status="reconciled")
    ledger["transactions"].append(adjustment)
    files = {**files, "leave_years/2026.json": json.dumps(ledger)}
    result = _probe_read(
        files,
        "dated_balance",
        year=2026,
        as_of="2027-01-09",
        local_date="2026-01-16",
    )
    # 239 flat + 4 correction + 4 adjustment = 247; the adjustment row itself
    # is intact (id, date, hours unchanged) in the stored payload.
    assert result["balances"]["annual"] == 247.0
    stored = json.loads(files["leave_years/2026.json"])
    row = next(row for row in stored["transactions"] if row.get("id") == "plus-four")
    assert row["date"] == "2027-01-05" and row["hours"] == 4.0

    # An already-ten final row is not credited a second time.
    ten = json.loads(files["leave_years/2026.json"])
    for row in ten["transactions"]:
        if row.get("category") == "annual" and row.get("source") == "auto_accrual" and row.get("date") == "2027-01-09":
            row["hours"] = 10.0
    result = _probe_read(
        {**files, "leave_years/2026.json": json.dumps(ten)},
        "dated_balance",
        year=2026,
        as_of="2027-01-09",
        local_date="2026-01-16",
    )
    assert result["balances"]["annual"] == 239.0 + 4.0 + 4.0


def test_no_synthetic_profile_is_written_by_any_read():
    files = _backup_files()
    _probe_read(
        files,
        "dated_balance",
        year=2026,
        as_of="2027-01-09",
        local_date="2026-01-16",
    )
    config = json.loads(files["config.json"])
    assert "standard_schedule_from_leave_year" not in config.get("rules", {}).get("annual", {})


def test_android_and_desktop_reads_stay_separated_in_one_interpreter():
    """The Android probe sees 243 at the scheduled close; the desktop read of
    the same files (no scope) stays at the flat 239 — and a later desktop
    read after an Android exception proves no scope leakage."""
    from typer.testing import CliRunner

    from useorlose.cli import app

    files = _backup_files()
    android = _probe_read(
        files,
        "scheduled_year_end",
        year=2026,
        date="2026-01-16",
        local_date="2026-01-16",
    )
    assert android["balances"]["annual"] == 243.0

    # Desktop CLI: same raw files in a scratch data dir, unchanged policy.
    import tempfile
    from pathlib import Path as _Path

    with tempfile.TemporaryDirectory() as tmp:
        base = _Path(tmp)
        for name, text in files.items():
            path = base / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")
        result = CliRunner().invoke(
            app,
            ["use-or-lose", "--year", "2026", "--json", "--data-dir", str(base)],
        )
        assert result.exit_code == 0, result.output
        assert json.loads(result.output)["balances"]["annual"] == 239.0

    # An Android call that raises must reset the scope: the desktop helper
    # below still reports the flat amount.
    bad = json.loads(
        _probe_call()(
            json.dumps(
                {
                    "schema_version": 1,
                    "local_date": "2026-01-16",
                    "files": {},
                    "request": {"operation": "dated_balance", "year": 99999, "as_of": "2026-01-16"},
                }
            )
        )
    )
    assert bad["ok"] is False

    from useorlose.ledger import android_final_period_credit, period_accrual_hours
    from useorlose.payperiods import generate_pay_periods

    assert android_final_period_credit() is False
    periods = generate_pay_periods(date(2026, 1, 11), 26)
    ledger = {
        "leave_year": 2026,
        "leave_year_end": periods[-1]["end_date"],
        "pay_period_count": 26,
        "pay_periods": periods,
        "annual_leave_accrual_hours": 6.0,
        "sick_leave_accrual_hours": 4.0,
        "transactions": [],
    }
    assert period_accrual_hours(ledger, "annual", periods[-1]) == 6.0


def test_scoped_override_is_operation_local():
    from useorlose.ledger import (
        android_final_period_credit,
        android_final_period_credit_scope,
        period_accrual_hours,
    )
    from useorlose.payperiods import generate_pay_periods

    periods = generate_pay_periods(date(2026, 1, 11), 26)
    ledger = {
        "leave_year": 2026,
        "leave_year_end": periods[-1]["end_date"],
        "pay_period_count": 26,
        "pay_periods": periods,
        "annual_leave_accrual_hours": 6.0,
        "sick_leave_accrual_hours": 4.0,
        "transactions": [],
    }
    with android_final_period_credit_scope():
        assert android_final_period_credit() is True
        assert period_accrual_hours(ledger, "annual", periods[-1]) == 10.0
        try:
            raise RuntimeError("probe")
        except RuntimeError:
            pass
        # The reset-in-finally keeps the scope through a handled exception.
        assert android_final_period_credit() is True
    assert android_final_period_credit() is False
    assert period_accrual_hours(ledger, "annual", periods[-1]) == 6.0


def test_six_rate_carryover_seeds_ten_and_leaves_the_predecessor_untouched():
    # A bridge-created six-rate 2026 source, then the 2027 carryover: the
    # successor inherits the six tier, so the Android boundary seeds its
    # final period at ten, the predecessor bytes stay untouched, and the
    # newly created successor is not falsely stale.
    source = _bridge_manual(2026, "2026-01-11", 26, 6.0)
    files = {
        "config.json": source["files"]["config.json"],
        "leave_years/2026.json": source["files"]["leave_years/2026.json"],
    }
    before = json.loads(files["leave_years/2026.json"])
    carryover = bridge_call("creation", "carryover_create", year=2027, source_year=2026, files=files)
    assert carryover["ok"], carryover
    target = json.loads(carryover["result"]["files"]["leave_years/2027.json"])
    assert _annual(target)[-1]["hours"] == 10.0
    assert carryover["result"]["preview"]["annual_accrual"] == 6.0
    assert carryover["result"]["preview"]["sick_accrual"] == 4.0
    assert json.loads(files["leave_years/2026.json"]) == before

    status = bridge_call(
        "maintenance",
        "carryover_status",
        year=2027,
        files={**files, "leave_years/2027.json": carryover["result"]["files"]["leave_years/2027.json"]},
    )
    assert status["ok"], status
    row = status["result"]["preview"]["rows"][0]
    assert row["state"] not in ("stale", "broken")


def test_carryover_from_the_pinned_archive_opens_current_and_never_reports_stale():
    # I277-REV-02 direction (a): create 2027 from the pinned flat-six 2026
    # archive. The successor opens with the corrected 240 annual opening and
    # reports CURRENT (not stale), and the untouched predecessor bytes stay
    # byte-identical.
    files = _backup_files()
    before = {name: text for name, text in files.items()}
    carryover = bridge_call("creation", "carryover_create", year=2027, source_year=2026, files=files)
    assert carryover["ok"], carryover
    target = json.loads(carryover["result"]["files"]["leave_years/2027.json"])
    assert target["starting_balances"]["annual"] == 240.0
    assert files == before
    linked = {**files, "leave_years/2027.json": carryover["result"]["files"]["leave_years/2027.json"]}
    status = bridge_call("maintenance", "carryover_status", year=2027, files=linked)
    assert status["ok"], status
    preview = status["result"]["preview"]
    assert preview["rows"][0]["state"] not in ("stale", "broken")
    assert preview["stale"] == [] and preview["broken"] == []


def test_old_desktop_linked_history_reads_through_android_without_a_false_stale_prompt():
    # I277-REV-02 direction (b): build the linked 2027 with the base/unscoped
    # desktop rule (raw opening 239, raw source fingerprint), then open it
    # through the Android bridge without editing anything. The stored opening
    # stays 239 in memory, no STALE_CARRYOVER warning is emitted, and the
    # successor's own six-tier final period still corrects by four.
    from pathlib import Path as _Path

    from typer.testing import CliRunner

    from useorlose.cli import app

    files = _backup_files()
    with TemporaryDirectory() as tmp:
        base = _Path(tmp)
        for name, text in files.items():
            path = base / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")
        result = CliRunner().invoke(
            app, ["init", "--year", "2027", "--from-year", "2026", "--json", "--data-dir", str(base)]
        )
        assert result.exit_code == 0, result.output
        old_target = (base / "leave_years/2027.json").read_text(encoding="utf-8")
    old_target_ledger = json.loads(old_target)
    assert old_target_ledger["starting_balances"]["annual"] == 239.0

    linked = {**files, "leave_years/2027.json": old_target}
    status = bridge_call("maintenance", "carryover_status", year=2027, files=linked)
    assert status["ok"], status
    assert status["result"]["preview"]["rows"][0]["state"] not in ("stale", "broken")

    read = _probe_read(
        linked,
        "dated_balance",
        year=2027,
        as_of=old_target_ledger["leave_year_end"],
        local_date="2026-01-16",
    )
    warnings = read.get("warnings") or []
    assert not any(warning.get("code") == "STALE_CARRYOVER" for warning in warnings)
    # Stored rows plus the successor's own final-period credit, nothing more.
    stored = 239.0 + sum(
        float(row.get("hours", 0.0))
        for row in old_target_ledger["transactions"]
        if row.get("source") == "auto_accrual" and row.get("category") == "annual"
    )
    assert read["balances"]["annual"] == stored + 4.0


def test_repeating_force_balance_never_undoes_the_requested_balance():
    # I277-REV-03: the calculation basis must exclude the same replaced rows
    # as the output. Forcing 250 twice keeps 250 (a repeat must not delete
    # the prior adjustment and fall back to the corrected close), and a
    # changed target moves by exactly the difference.
    files = _backup_files()
    first = bridge_call(
        "maintenance",
        "force_balance",
        year=2026,
        date="2027-01-09",
        category="annual",
        hours=250.0,
        comment="corrected target",
        files=files,
    )
    assert first["ok"], first
    assert first["result"]["preview"]["previous_balance"] == 243.0
    assert first["result"]["preview"]["adjustment"] == 7.0
    files = {**files, **first["result"]["files"]}

    again = bridge_call(
        "maintenance",
        "force_balance",
        year=2026,
        date="2027-01-09",
        category="annual",
        hours=250.0,
        comment="corrected target",
        files=files,
    )
    assert again["ok"], again
    # The basis excludes the row being replaced, so the repeat recomputes
    # from the corrected close (243) and writes a replacement +7 row — the
    # balance can never silently drop back to 243.
    assert again["result"]["preview"]["previous_balance"] == 243.0
    assert again["result"]["preview"]["adjustment"] == 7.0
    files = {**files, **again["result"]["files"]}
    stored = json.loads(files["leave_years/2026.json"])
    forced = [
        row
        for row in stored["transactions"]
        if row.get("source") == "forced-balance" and row.get("date") == "2027-01-09"
    ]
    assert len(forced) == 1 and forced[0]["hours"] == 7.0
    read = _probe_read(
        files,
        "dated_balance",
        year=2026,
        as_of="2027-01-09",
        local_date="2026-01-16",
    )
    assert read["balances"]["annual"] == 250.0

    changed = bridge_call(
        "maintenance",
        "force_balance",
        year=2026,
        date="2027-01-09",
        category="annual",
        hours=260.0,
        comment="changed target",
        files=files,
    )
    assert changed["ok"], changed
    # The changed target replaces the prior row: the basis is again the
    # corrected close, and the new row is the full difference.
    assert changed["result"]["preview"]["previous_balance"] == 243.0
    assert changed["result"]["preview"]["adjustment"] == 17.0
    files = {**files, **changed["result"]["files"]}
    read = _probe_read(
        files,
        "dated_balance",
        year=2026,
        as_of="2027-01-09",
        local_date="2026-01-16",
    )
    assert read["balances"]["annual"] == 260.0
    # The original six-hour final accrual remains stored as six: the
    # corrected basis never serializes the read copy.
    final = next(
        row
        for row in json.loads(files["leave_years/2026.json"])["transactions"]
        if row.get("category") == "annual" and row.get("source") == "auto_accrual" and row.get("date") == "2027-01-09"
    )
    assert final["hours"] == 6.0


def test_force_balance_uses_the_corrected_basis_without_serializing_the_copy():
    files = _backup_files()
    created = bridge_call(
        "maintenance",
        "force_balance",
        year=2026,
        date="2027-01-09",
        category="annual",
        hours=243.0,
        comment="corrected target",
        files=files,
    )
    assert created["ok"], created
    # The corrected close (243) was the basis: forcing the same 243 target
    # posts no adjustment row and returns no rewritten file at all.
    assert created["result"]["files"] == {}
    assert created["result"]["preview"]["previous_balance"] == 243.0
    # The serialized ledger carries no ten-hour rewrite of the stored six.
    ledger = json.loads(files["leave_years/2026.json"])
    final = next(
        row
        for row in ledger["transactions"]
        if row.get("category") == "annual" and row.get("source") == "auto_accrual" and row.get("date") == "2027-01-09"
    )
    assert final["hours"] == 6.0
