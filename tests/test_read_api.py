"""Golden and contract tests for the versioned read facade."""

from __future__ import annotations

import json
from copy import deepcopy
from pathlib import Path

import pytest

from useorlose.read_api import (
    ReadApiError,
    dated_balance,
    day_activity,
    expirations,
    month_view,
    pay_period,
    read,
    reports,
)

ROOT = Path(__file__).resolve().parent.parent
FIXTURE = ROOT / "android" / "qa" / "fixtures" / "calendar-2026"
GOLDEN = ROOT / "android" / "qa" / "golden" / "calendar-2026"
LOCAL_DATE = "2026-01-16"


def _load(relative: str) -> dict:
    return json.loads((FIXTURE / relative).read_text(encoding="utf-8"))


def _golden(name: str) -> dict:
    return json.loads((GOLDEN / name).read_text(encoding="utf-8"))


@pytest.fixture()
def files() -> dict[str, dict]:
    return {
        "config.json": _load("config.json"),
        "leave_years/2026.json": _load("leave_years/2026.json"),
        "holiday_cache/federal_holidays_2026.json": _load("holiday_cache/federal_holidays_2026.json"),
    }


def _assert_unchanged(files: dict[str, dict]) -> None:
    expected = {
        "config.json": _load("config.json"),
        "leave_years/2026.json": _load("leave_years/2026.json"),
        "holiday_cache/federal_holidays_2026.json": _load("holiday_cache/federal_holidays_2026.json"),
    }
    assert files == expected


@pytest.mark.parametrize(
    ("as_of", "golden_name"),
    [
        ("2026-01-13", "balance-2026-01-13.json"),
        ("2026-01-16", "balance-2026-01-16.json"),
        ("2026-01-22", "balance-2026-01-22.json"),
        ("2026-01-24", "balance-2026-01-24.json"),
        ("2026-01-25", "balance-2026-01-25.json"),
        ("2027-01-04", "balance-2027-01-04.json"),
    ],
)
def test_dated_balance_matches_golden(files, as_of, golden_name) -> None:
    before = deepcopy(files)
    result = dated_balance(files, {"as_of": as_of}, local_date=LOCAL_DATE)
    assert result == _golden(golden_name)
    _assert_unchanged(files)
    assert before == files


def test_pay_period_matches_golden(files) -> None:
    result = pay_period(files, {"date": "2026-01-24"}, local_date=LOCAL_DATE)
    assert result == _golden("pay-period-2026-01-24.json")
    _assert_unchanged(files)


def test_pay_period_includes_daily_rows_on_request(files) -> None:
    result = pay_period(files, {"date": "2026-01-24", "daily": True}, local_date=LOCAL_DATE)
    rows = result["daily_activity"]
    assert rows is not None
    assert len(rows) == 14
    january_16 = next(row for row in rows if row["date"] == "2026-01-16")
    assert january_16["used"]["annual"] == 2.0
    _assert_unchanged(files)


def test_day_activity_matches_golden(files) -> None:
    result = day_activity(files, {"date": "2026-01-16"}, local_date=LOCAL_DATE)
    assert result == _golden("activity-2026-01-16.json")
    _assert_unchanged(files)


def test_month_view_matches_golden(files) -> None:
    result = month_view(files, {"year": 2026, "month": 1}, local_date=LOCAL_DATE)
    assert result == _golden("month-2026-01.json")
    _assert_unchanged(files)


def test_read_dispatch_returns_versioned_envelope(files) -> None:
    envelope = read(files, {"operation": "dated_balance", "as_of": "2026-01-16"}, local_date=LOCAL_DATE)
    assert envelope["schema_version"] == 1
    assert envelope["ok"] is True
    assert envelope["result"] == _golden("balance-2026-01-16.json")


def test_read_unknown_operation(files) -> None:
    with pytest.raises(ReadApiError) as info:
        read(files, {"operation": "forecast"}, local_date=LOCAL_DATE)
    assert info.value.code == "UNKNOWN_OPERATION"
    assert info.value.field == "operation"


def test_missing_config_is_a_typed_error(files) -> None:
    broken = {key: value for key, value in files.items() if key != "config.json"}
    with pytest.raises(ReadApiError) as info:
        dated_balance(broken, {"as_of": "2026-01-16"}, local_date=LOCAL_DATE)
    assert info.value.code == "MISSING_CONFIG"
    assert info.value.field == "config.json"


def test_uncovered_date_is_a_typed_error(files) -> None:
    with pytest.raises(ReadApiError) as info:
        dated_balance(files, {"as_of": "2025-06-01"}, local_date=LOCAL_DATE)
    assert info.value.code == "LEAVE_YEAR_NOT_FOUND"


def test_invalid_date_and_month_are_typed_errors(files) -> None:
    with pytest.raises(ReadApiError) as info:
        dated_balance(files, {"as_of": "not-a-date"}, local_date=LOCAL_DATE)
    assert info.value.code == "INVALID_DATE"

    with pytest.raises(ReadApiError) as info:
        month_view(files, {"year": 2026, "month": 13}, local_date=LOCAL_DATE)
    assert info.value.code == "INVALID_MONTH"


def test_malformed_snapshot_is_a_typed_error() -> None:
    with pytest.raises(ReadApiError) as info:
        dated_balance(
            {"config.json": {}, "leave_years/2026.json": "not-an-object"},
            {"as_of": "2026-01-16"},
            local_date=LOCAL_DATE,
        )
    assert info.value.code == "INVALID_SNAPSHOT"


def test_reads_are_pure_across_repeated_calls(files) -> None:
    first = dated_balance(files, {"as_of": "2026-01-16"}, local_date=LOCAL_DATE)
    second = dated_balance(files, {"as_of": "2026-01-16"}, local_date=LOCAL_DATE)
    assert first == second == _golden("balance-2026-01-16.json")
    _assert_unchanged(files)


def test_month_report_matches_reference_figures(files: dict[str, dict]) -> None:
    """T-REP-MONTH-01: the January fixture's period 1 and Today figures."""
    result = read(
        files,
        {"operation": "month_report", "year": 2026, "month": 1},
        local_date=LOCAL_DATE,
    )["result"]
    assert result["year"] == 2026 and result["month"] == 1
    assert len(result["periods"]) == 2
    period1 = result["periods"][0]
    assert period1["number"] == 1
    assert period1["start"] == "2026-01-11"
    assert period1["end"] == "2026-01-24"
    assert period1["payday"] == "2026-01-30"
    assert period1["earned"]["annual"] == 6.0
    assert period1["used"]["annual"] == 14.0
    assert period1["close"]["annual"] == 92.0
    assert period1["close"]["sick"] == 24.0
    assert result["periods"][1]["number"] == 2
    assert result["today"]["annual"] == 90.0
    assert result["today"]["sick"] == 20.0
    _assert_unchanged(files)


def test_month_report_computes_the_payday_when_the_store_does_not_store_one(files: dict[str, dict]) -> None:
    """Issue #154: stores whose pay periods carry no pay_date still get a
    real payday on the month report (end date plus the default offset)."""
    stripped = deepcopy(files)
    for period in stripped["leave_years/2026.json"]["pay_periods"]:
        period.pop("pay_date", None)
    result = read(
        stripped,
        {"operation": "month_report", "year": 2026, "month": 1},
        local_date=LOCAL_DATE,
    )["result"]
    assert result["periods"][0]["payday"] == "2026-01-30"
    assert result["periods"][1]["payday"] == "2026-02-13"


def test_month_report_rejects_a_bad_month(files: dict[str, dict]) -> None:
    with pytest.raises(ReadApiError):
        read(files, {"operation": "month_report", "year": 2026, "month": 13}, local_date=LOCAL_DATE)


def test_year_over_year_clamps_the_day_and_matches(files: dict[str, dict]) -> None:
    """T-REP-YOY-01: 19 h on Feb 29 2024 and 28 h on Feb 28 2025."""
    yoy_files = dict(files)
    for year, opening, used in [(2024, 20.0, "2024-02-29"), (2025, 30.0, "2025-02-28")]:
        yoy_files[f"leave_years/{year}.json"] = {
            "leave_year_start": f"{year}-01-01",
            "leave_year_end": f"{year}-12-31",
            "starting_balances": {"annual": opening},
            "pay_periods": [],
            "transactions": [
                {
                    "id": f"tx-{year}",
                    "date": used,
                    "category": "annual",
                    "direction": "used",
                    "hours": 1.0 if year == 2024 else 2.0,
                    "status": "approved",
                }
            ],
        }
    result = read(
        yoy_files,
        {"operation": "year_over_year", "month": 2, "day": 29, "category": "annual"},
        local_date="2026-01-16",
    )["result"]
    rows = {row["year"]: row for row in result["rows"]}
    assert rows[2024]["date"] == "2024-02-29" and rows[2024]["hours"] == 19.0
    assert rows[2025]["date"] == "2025-02-28" and rows[2025]["hours"] == 28.0
    _assert_unchanged(files)


def _overtime_ledger() -> dict:
    """A minimal 2026 ledger exercising every Summary-report total (issue #60)."""
    return {
        "leave_year_start": "2026-01-11",
        "leave_year_end": "2027-01-09",
        "transactions": [
            {
                "id": "t1",
                "date": "2026-02-05",
                "category": "overtime",
                "direction": "worked",
                "hours": 3.0,
                "status": "approved",
            },
            {
                "id": "t2",
                "date": "2026-02-06",
                "category": "overtime",
                "direction": "worked",
                "hours": 4.0,
                "status": "worked",
            },
            {
                "id": "t3",
                "date": "2026-02-10",
                "category": "comp",
                "direction": "earned",
                "hours": 3.0,
                "status": "approved",
            },
            {
                "id": "t4",
                "date": "2026-02-11",
                "category": "comp",
                "direction": "used",
                "hours": 2.0,
                "status": "approved",
            },
            {
                "id": "t5",
                "date": "2026-02-12",
                "category": "credit",
                "direction": "earned",
                "hours": 1.0,
                "status": "approved",
            },
            {
                "id": "t6",
                "date": "2026-02-13",
                "category": "credit",
                "direction": "used",
                "hours": 0.5,
                "status": "approved",
            },
            {
                "id": "t7",
                "date": "2026-02-14",
                "category": "annual",
                "direction": "used",
                "hours": 8.0,
                "status": "approved",
            },
        ],
    }


def test_reports_totals_count_worked_overtime() -> None:
    """Issue #60: overtime is recorded as ``worked``, so the Summary total
    must sum that direction, not ``used`` (which overtime never uses)."""
    files = {"leave_years/2026.json": _overtime_ledger()}
    result = reports(files, {"year": 2026}, local_date="2026-01-16")
    totals = result["totals"]
    assert totals["overtime_hours"] == 7.0  # 3.0 worked + 4.0 worked
    assert totals["comp_hours"] == 2.0  # comp used
    assert totals["credit_hours"] == 1.5  # credit earned + used
    assert totals["physical_absence_hours"] == 8.0  # annual used
    # The per-category bucket keeps the raw worked hours intact as well.
    assert result["categories"]["overtime"]["worked"] == 7.0


def test_reports_overtime_total_is_zero_without_worked_overtime() -> None:
    """A ledger with no worked overtime reports a zero overtime total."""
    ledger = _overtime_ledger()
    ledger["transactions"] = [row for row in ledger["transactions"] if row["category"] != "overtime"]
    result = reports({"leave_years/2026.json": ledger}, {"year": 2026}, local_date="2026-01-16")
    assert result["totals"]["overtime_hours"] == 0.0


def test_expirations_read_returns_the_lots(files) -> None:
    """Issue #80 follow-up: ``read_api.expirations`` must read the key the
    report actually returns. ``expiration_report`` returns its data under
    ``lots``; the facade used to read ``rows`` and therefore always returned
    an empty list. A PPL grant yields one expiring lot and the facade must
    surface it (the Android Expirations screen consumes this list)."""
    ledger = files["leave_years/2026.json"]
    ledger["transactions"] = [
        *ledger.get("transactions", []),
        {
            "id": "20260111-900",
            "date": "2026-01-11",
            "category": "ppl",
            "direction": "earned",
            "hours": 480.0,
            "description": "",
            "status": "approved",
            "source": "manual",
            "scheduled_weekly_hours": 40.0,
        },
    ]
    result = expirations(files, {"year": 2026, "as_of": "2027-01-01"}, local_date="2026-01-16")
    lots = result["rows"]
    assert [lot["category"] for lot in lots] == ["ppl"], lots
    ppl = lots[0]
    assert ppl["remaining_hours"] == 480.0
    assert ppl["expiration_date"] == "2027-01-10"
    # Explicit as_of keeps this deterministic: 9 days / 14 = 1 period.
    assert ppl["pay_periods_remaining"] == 1
    assert ppl["allow_extension"] is False


def test_D6_restored_deadline_flows_through_read_api_with_verified_schedule() -> None:
    """TEST-111: the phone read path computes the same corrected deadline and
    prefers verified stored year boundaries from the same file map."""
    from useorlose.config import Config

    config = Config().model_dump()
    year_2026 = {
        "leave_year": 2026,
        "leave_year_start": "2026-01-11",
        "leave_year_end": "2027-01-09",
        "pay_period_count": 26,
        "transactions": [
            {
                "id": "restored",
                "date": "2027-01-08",
                "category": "restored_annual",
                "direction": "restored",
                "hours": 24,
                "status": "reconciled",
                "source": "manual",
            }
        ],
    }
    year_2029 = {
        "leave_year": 2029,
        "leave_year_start": "2029-01-07",
        "leave_year_end": "2030-01-05",
        "pay_period_count": 26,
        "transactions": [],
    }
    store_files = {
        "config.json": config,
        "leave_years/2026.json": year_2026,
        "leave_years/2029.json": year_2029,
    }
    before = deepcopy(store_files)

    result = expirations(store_files, {"year": 2026, "as_of": "2027-01-09"}, local_date="2027-01-09")

    assert result["rows"][0]["expiration_date"] == "2030-01-05"
    assert result["rows"][0]["remaining_hours"] == 24
    assert store_files == before
