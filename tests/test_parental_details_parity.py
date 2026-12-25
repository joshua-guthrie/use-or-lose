"""H-5 / ACCT-003: the parental detail route resolves the same linked
snapshot and runs the same parental report as the dated balance route.

The E06 oracle: 40 h tour, source reviewed from 2026-01-11, 19 x 8 = 152
explicit FMLA hours Feb 2-27 excluding Feb 16, a 480 h PPL grant Sep 1,
8 h used Oct 5, 8 h used Jan 11 in the linked 2027. For as-of Oct 5 /
Jan 11 / Feb 2 / Sep 1 the (PPL bank, FMLA remaining, usable) triple is
(472, 320, 320), (464, 312, 312), (464, 480, 464), (0, 480, 0).

The files are synthetic and built in memory; reads must never mutate them.
"""

from __future__ import annotations

from copy import deepcopy
from datetime import date, timedelta

import pytest

from leave_year_support import tx
from useorlose.cross_year import derive_carryover, source_fingerprint
from useorlose.payperiods import generate_pay_periods
from useorlose.read_api import ReadApiError, dated_balance, parental

WEEK = 40.0

E06_ORACLE = [
    ("2026-10-05", 2026, (472.0, 320.0, 320.0)),
    ("2027-01-11", 2027, (464.0, 312.0, 312.0)),
    ("2027-02-02", 2027, (464.0, 480.0, 464.0)),
    ("2027-09-01", 2027, (0.0, 480.0, 0.0)),
]


def e06_config() -> dict:
    return {
        "schema_version": 1,
        "defaults": {
            "annual_leave_accrual_hours": 0,
            "sick_leave_accrual_hours": 0,
            "normal_workdays": ["mon", "tue", "wed", "thu", "fri"],
        },
        "rules": {"fmla": {"history_complete_from": "2026-01-11", "weekly_hours": WEEK}},
        "holidays": {"enabled": False},
    }


def _explicit_fmla_152() -> list[dict]:
    """19 weekdays of 8 h explicit FMLA, Feb 2-27 2026, excluding Feb 16."""
    rows = []
    day = date(2026, 2, 2)
    stop = date(2026, 2, 27)
    index = 0
    while day <= stop:
        if day.weekday() < 5 and day.isoformat() != "2026-02-16":
            rows.append(tx(f"fmla-{index:02d}", day.isoformat(), "fmla", "used", 8, scheduled_weekly_hours=WEEK))
        index += 1
        day += timedelta(days=1)
    assert len(rows) == 19
    return rows


def e06_year_2026() -> dict:
    return {
        "schema_version": 1,
        "leave_year": 2026,
        "leave_year_start": "2026-01-11",
        "leave_year_end": "2027-01-09",
        "pay_period_count": 26,
        "pay_periods": generate_pay_periods(date(2026, 1, 11), 26),
        "annual_leave_accrual_hours": 0,
        "sick_leave_accrual_hours": 0,
        "starting_balances": {},
        "transactions": [
            *_explicit_fmla_152(),
            tx("ppl-grant", "2026-09-01", "ppl", "earned", 480, scheduled_weekly_hours=WEEK),
            tx("ppl-use-oct", "2026-10-05", "ppl", "used", 8, scheduled_weekly_hours=WEEK),
        ],
        "initialization": {"mode": "manual", "method": "manual", "source_leave_year": None},
    }


def e06_year_2027(source: dict, config: dict) -> dict:
    target, _ = derive_carryover(source, 2027, config, pay_periods=26)
    target["transactions"].append(tx("ppl-use-jan", "2027-01-11", "ppl", "used", 8, scheduled_weekly_hours=WEEK))
    target["initialization"]["source_fingerprint"] = source_fingerprint(source, config)
    return target


def e06_files() -> dict:
    config = e06_config()
    source = e06_year_2026()
    target = e06_year_2027(source, config)
    return {
        "config.json": config,
        "leave_years/2026.json": source,
        "leave_years/2027.json": target,
    }


def assert_hours(actual: float | None, expected: float) -> None:
    """Week-based floats are compared numerically, within 1e-9 h."""
    assert actual is not None
    assert abs(actual - expected) < 1e-9, f"{actual} != {expected}"


# ---- E06 oracle and parity ------------------------------------------------


@pytest.mark.parametrize(("as_of", "year", "expected"), E06_ORACLE)
def test_e06_detail_matches_oracle(as_of: str, year: int, expected: tuple[float, float, float]) -> None:
    files = e06_files()
    result = parental(files, {"year": year, "as_of": as_of}, local_date=as_of)
    bank, fmla_remaining, usable = expected
    assert_hours(result["ppl_available_hours"], bank)
    assert_hours(result["fmla"]["remaining_hours"], fmla_remaining)
    assert_hours(result["ppl_usable_hours"], usable)


@pytest.mark.parametrize(("as_of", "year", "expected"), E06_ORACLE)
def test_e06_detail_and_balance_agree(as_of: str, year: int, expected: tuple[float, float, float]) -> None:
    files = e06_files()
    detail = parental(files, {"year": year, "as_of": as_of}, local_date=as_of)
    balance = dated_balance(files, {"year": year, "as_of": as_of}, local_date=as_of)
    payload = balance["parental"]
    assert payload is not None
    bank, fmla_remaining, usable = expected
    assert_hours(detail["ppl_available_hours"], bank)
    assert detail["ppl_available_hours"] == payload["ppl_available_hours"]
    assert detail["fmla"]["remaining_hours"] == payload["fmla"]["remaining_hours"]
    assert detail["ppl_usable_hours"] == payload["ppl_usable_hours"]
    assert_hours(payload["ppl_available_hours"], bank)
    assert_hours(payload["fmla"]["remaining_hours"], fmla_remaining)
    assert_hours(payload["ppl_usable_hours"], usable)
    assert detail["as_of"] == payload["as_of"]


def test_e06_detail_resolves_the_year_from_as_of_like_balance() -> None:
    """Without an explicit year the detail picks the year containing as_of,
    exactly like dated_balance, so the two routes can never drift apart."""
    files = e06_files()
    for as_of in ("2026-10-05", "2027-01-11", "2027-02-02", "2027-09-01"):
        detail = parental(files, {"as_of": as_of}, local_date=as_of)
        balance = dated_balance(files, {"as_of": as_of}, local_date=as_of)
        assert detail["year"] == balance["year"]
        assert detail["ppl_available_hours"] == balance["parental"]["ppl_available_hours"]


def test_e06_window_carries_the_original_grant_identity() -> None:
    files = e06_files()
    result = parental(files, {"year": 2027, "as_of": "2027-09-01"}, local_date="2027-09-01")
    assert len(result["windows"]) == 1
    window = result["windows"][0]
    assert window["source_leave_year"] == 2026
    assert window["source_transaction_id"] == "ppl-grant"
    assert window["earned_date"] == "2026-09-01"
    # The original grant's last eligible day and first ineligible day.
    assert window["last_eligible_usage_date"] == "2027-08-31"
    assert window["expiration_effective_date"] == "2027-09-01"
    # 464 h expired unused on the first ineligible day.
    assert window["remaining_hours"] == 464.0
    assert window["available_hours"] == 0.0
    assert window["expired_unused_hours"] == 464.0


def test_e06_fmla_period_and_derived_hours() -> None:
    files = e06_files()
    january = parental(files, {"year": 2027, "as_of": "2027-01-11"}, local_date="2027-01-11")
    fmla = january["fmla"]
    # The old FMLA period opened Feb 2, 2026 and stays eligible through
    # Feb 1, 2027 inclusive; PPL-derived use inside it is 8 + 8 = 16.
    assert fmla["derived_hours"] == 16.0
    assert fmla["physical_absence_hours"] == 16.0
    assert fmla["history_status"] == "complete"
    assert fmla["schedule_status"] == "recorded"
    assert fmla["history_complete_from"] == "2026-01-11"
    assert fmla["coverage"] == "complete"
    confirmed = fmla["confirmed_period"]
    assert confirmed["start_date"] == "2026-02-02"
    assert confirmed["last_eligible_usage_date"] == "2027-02-01"

    # On Feb 2 the old period has closed: 480 h remaining is capacity
    # conditional on eligible invocation, not a new confirmed period.
    february = parental(files, {"year": 2027, "as_of": "2027-02-02"}, local_date="2027-02-02")
    assert february["fmla"]["remaining_hours"] == 480.0
    assert february["fmla"]["derived_hours"] == 0.0
    assert february["fmla"]["confirmed_period"] is None


def test_e06_same_year_case_has_eight_derived_hours() -> None:
    files = e06_files()
    result = parental(files, {"year": 2026, "as_of": "2026-10-05"}, local_date="2026-10-05")
    assert result["fmla"]["derived_hours"] == 8.0
    assert result["fmla"]["physical_absence_hours"] == 8.0
    # Physical absence counts PPL only: the 152 explicit FMLA hours are
    # tracking, never absence.
    assert_hours(result["fmla"]["remaining_hours"], 320.0)


# ---- typed failures and unavailable ---------------------------------------


def test_missing_source_year_is_typed_unavailable_on_both_routes() -> None:
    files = e06_files()
    del files["leave_years/2026.json"]
    with pytest.raises(ReadApiError) as info:
        parental(files, {"year": 2027, "as_of": "2027-01-11"}, local_date="2027-01-11")
    assert info.value.code == "MISSING_SOURCE_YEAR"
    assert "2026" in str(info.value)
    with pytest.raises(ReadApiError) as balance_error:
        dated_balance(files, {"year": 2027, "as_of": "2027-01-11"}, local_date="2027-01-11")
    assert balance_error.value.code == "MISSING_SOURCE_YEAR"


def test_missing_source_year_is_typed_even_without_an_explicit_year() -> None:
    files = e06_files()
    del files["leave_years/2026.json"]
    with pytest.raises(ReadApiError) as info:
        parental(files, {"as_of": "2027-01-11"}, local_date="2027-01-11")
    assert info.value.code == "MISSING_SOURCE_YEAR"


def test_missing_selected_year_keeps_leave_year_not_found() -> None:
    files = e06_files()
    with pytest.raises(ReadApiError) as info:
        parental(files, {"year": 2025, "as_of": "2025-06-01"}, local_date="2026-06-01")
    assert info.value.code == "LEAVE_YEAR_NOT_FOUND"


def test_malformed_source_file_is_not_missing_source() -> None:
    files = e06_files()
    files["leave_years/2026.json"] = "not-an-object"
    with pytest.raises(ReadApiError) as info:
        parental(files, {"year": 2027, "as_of": "2027-01-11"}, local_date="2027-01-11")
    assert info.value.code == "INVALID_SNAPSHOT"


def test_invalid_as_of_stays_typed() -> None:
    files = e06_files()
    with pytest.raises(ReadApiError) as info:
        parental(files, {"year": 2027, "as_of": "not-a-date"}, local_date="2027-01-11")
    assert info.value.code == "INVALID_DATE"


def test_unavailable_after_a_previous_success() -> None:
    """The same files minus the source year must fail after a success, so a
    stale previous result can never linger on the detail screen."""
    files = e06_files()
    first = parental(files, {"year": 2027, "as_of": "2027-01-11"}, local_date="2027-01-11")
    assert first["ppl_available_hours"] == 464.0
    del files["leave_years/2026.json"]
    with pytest.raises(ReadApiError) as info:
        parental(files, {"year": 2027, "as_of": "2027-01-11"}, local_date="2027-01-11")
    assert info.value.code == "MISSING_SOURCE_YEAR"


def test_store_without_parental_events_is_all_unknown() -> None:
    config = e06_config()
    source = e06_year_2026()
    source["transactions"] = []
    files = {"config.json": config, "leave_years/2026.json": source}
    detail = parental(files, {"year": 2026, "as_of": "2026-10-05"}, local_date="2026-10-05")
    assert detail["ppl_available_hours"] is None
    assert detail["ppl_usable_hours"] is None
    assert detail["windows"] == []
    assert detail["fmla"]["remaining_hours"] is None
    assert detail["fmla"]["derived_hours"] is None
    assert detail["fmla"]["physical_absence_hours"] is None
    assert detail["fmla"]["confirmed_period"] is None
    assert detail["fmla"]["contributions"] == []
    assert dated_balance(files, {"year": 2026, "as_of": "2026-10-05"}, local_date="2026-10-05")["parental"] is None


def test_genuine_zero_bank_remains_zero() -> None:
    """An exhausted grant is a real zero, not an unavailable value."""
    config = e06_config()
    source = e06_year_2026()
    source["transactions"] = [
        tx("ppl-grant", "2026-09-01", "ppl", "earned", 8, scheduled_weekly_hours=WEEK),
        tx("ppl-use", "2026-09-02", "ppl", "used", 8, scheduled_weekly_hours=WEEK),
    ]
    files = {"config.json": config, "leave_years/2026.json": source}
    detail = parental(files, {"year": 2026, "as_of": "2026-09-03"}, local_date="2026-09-03")
    assert detail["ppl_available_hours"] == 0.0
    assert detail["ppl_usable_hours"] == 0.0
    assert_hours(detail["fmla"]["remaining_hours"], 472.0)


# ---- corrected and void sources -------------------------------------------


def test_corrected_source_warning_surfaces_and_routes_agree() -> None:
    files = e06_files()
    files["leave_years/2026.json"]["transactions"][-2]["hours"] = 400.0  # Correct the grant.
    detail = parental(files, {"year": 2027, "as_of": "2027-01-11"}, local_date="2027-01-11")
    balance = dated_balance(files, {"year": 2027, "as_of": "2027-01-11"}, local_date="2027-01-11")
    codes = {warning.get("code") for warning in detail["warnings"]}
    assert "STALE_CARRYOVER" in codes
    assert detail["ppl_available_hours"] == balance["parental"]["ppl_available_hours"]
    assert detail["ppl_usable_hours"] == balance["parental"]["ppl_usable_hours"]


def test_voided_source_grant_routes_agree() -> None:
    """With a use in the source year, voiding the grant makes the lineage
    unresolvable: both routes refuse with the same typed error instead of
    fabricating eligibility."""
    files = e06_files()
    for row in files["leave_years/2026.json"]["transactions"]:
        if row["id"] == "ppl-grant":
            row["void"] = True
    with pytest.raises(ReadApiError) as detail_error:
        parental(files, {"year": 2027, "as_of": "2027-01-11"}, local_date="2027-01-11")
    with pytest.raises(ReadApiError) as balance_error:
        dated_balance(files, {"year": 2027, "as_of": "2027-01-11"}, local_date="2027-01-11")
    assert detail_error.value.code == balance_error.value.code == "CONFLICTING_CARRYOVER"


def test_voided_grant_with_successor_only_use_is_unknown_not_full() -> None:
    """The canonical void shape (no source-year use): the orphaned successor
    use surfaces as unknown on both routes, never a full grant."""
    files = e06_files()
    source = files["leave_years/2026.json"]
    source["transactions"] = [
        row for row in source["transactions"] if row["category"] != "ppl" or row["direction"] == "earned"
    ]
    for row in source["transactions"]:
        if row["id"] == "ppl-grant":
            row["void"] = True
    detail = parental(files, {"year": 2027, "as_of": "2027-01-11"}, local_date="2027-01-11")
    balance = dated_balance(files, {"year": 2027, "as_of": "2027-01-11"}, local_date="2027-01-11")
    assert detail["ppl_available_hours"] == balance["parental"]["ppl_available_hours"] is None
    assert detail["ppl_usable_hours"] == balance["parental"]["ppl_usable_hours"] is None
    codes = {warning.get("code") for warning in detail["warnings"]}
    # H-8/ACCT-006: read-side ancestry validation no longer synchronizes,
    # so the conflict surfaces under the engine's own code (via the route's
    # parental report) instead of the resolution-time wrapper.
    assert "CONFLICTING_CARRYOVER" in codes


# ---- E10 controls ----------------------------------------------------------


def _e10_planned_files() -> dict:
    config = e06_config()
    source = e06_year_2026()
    source["transactions"] = [
        tx("ppl-grant", "2026-09-01", "ppl", "earned", 480, scheduled_weekly_hours=WEEK),
        tx("ppl-planned-past", "2026-12-10", "ppl", "used", 8, scheduled_weekly_hours=WEEK, status="planned"),
    ]
    return {"config.json": config, "leave_years/2026.json": source}


def test_e10_past_planned_use_has_no_confirmed_origin() -> None:
    files = _e10_planned_files()
    detail = parental(files, {"year": 2026, "as_of": "2026-12-19"}, local_date="2026-12-19")
    fmla = detail["fmla"]
    # Confirmed use is zero: no confirmed contribution, no confirmed period.
    assert fmla["confirmed_period"] is None
    assert fmla["confirmed_balance"] is not None and fmla["confirmed_balance"] == 0.0
    planned = next(row for row in fmla["contributions"] if row["transaction_id"] == "ppl-planned-past")
    assert planned["confirmed"] is False
    assert planned["physical_absence"] is True
    # The planned day is still a planning assumption against the balance.
    assert fmla["balance"] == -8.0
    assert any(warning.get("code") == "PROVISIONAL_FMLA_USAGE" for warning in detail["warnings"])


def test_e10_future_approved_use_confirms_only_on_its_device_day() -> None:
    """A future row with a final status becomes a confirmed origin only once
    the injected device day reaches it (two adjacent device days)."""
    config = e06_config()
    source = e06_year_2026()
    source["transactions"] = [
        tx("ppl-grant", "2026-09-01", "ppl", "earned", 480, scheduled_weekly_hours=WEEK),
        tx("ppl-future", "2026-12-20", "ppl", "used", 8, scheduled_weekly_hours=WEEK, status="reconciled"),
    ]
    files = {"config.json": config, "leave_years/2026.json": source}

    def confirmed_row(result: dict, transaction_id: str) -> dict:
        return next(row for row in result["fmla"]["contributions"] if row["transaction_id"] == transaction_id)

    before = parental(files, {"year": 2026, "as_of": "2026-12-21"}, local_date="2026-12-19")
    after = parental(files, {"year": 2026, "as_of": "2026-12-21"}, local_date="2026-12-20")
    assert confirmed_row(before, "ppl-future")["confirmed"] is False
    assert before["fmla"]["confirmed_period"] is None
    assert [row["transaction_id"] for row in before["fmla"]["scheduled_contributions"]] == ["ppl-future"]
    assert confirmed_row(after, "ppl-future")["confirmed"] is True
    assert after["fmla"]["confirmed_period"]["start_date"] == "2026-12-20"
    assert after["fmla"]["scheduled_contributions"] == []


# ---- purity -----------------------------------------------------------------


def test_reads_never_mutate_the_files() -> None:
    files = e06_files()
    before = deepcopy(files)
    for _ in range(2):  # Run twice: repeated reads must stay identical.
        for as_of, year, _ in E06_ORACLE:
            parental(files, {"year": year, "as_of": as_of}, local_date=as_of)
            dated_balance(files, {"year": year, "as_of": as_of}, local_date=as_of)
    assert files == before
