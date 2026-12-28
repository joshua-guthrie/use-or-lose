"""Bridge parity for the I219 shared setup and time-entry defaults.

The Kotlin mirrors of the pay-period grid and the saved-config default
parsing are gone; the creation and editing bridge modules now resolve them
through the shared core. These tests pin the exact wire contract: the
standard-grid goldens, the successor suggestion, the per-field fallbacks,
and the network-free property of the offline ``setup_defaults`` mode.
"""

import json
from datetime import date
from pathlib import Path
from runpy import run_path

import pytest

from leave_year_support import tx
from useorlose.cross_year import manual_ledger
from useorlose.payperiods import generate_pay_periods

STANDARD_GOLDENS = {
    2023: ("2023-01-01", 27, "2024-01-13"),
    2026: ("2026-01-11", 26, "2027-01-09"),
    2027: ("2027-01-10", 26, "2028-01-08"),
    2028: ("2028-01-09", 26, "2029-01-06"),
    2033: ("2033-01-02", 26, "2033-12-31"),
}


def _creation():
    bridge = Path(__file__).resolve().parents[1] / "android/bridge/src/useorlose_creation.py"
    return run_path(str(bridge))["opm_leave_year_start"]


def _edit():
    bridge = Path(__file__).resolve().parents[1] / "android/bridge/src/useorlose_editing.py"
    return run_path(str(bridge))["edit"]


def _call_opm(opm, **overrides):
    return json.loads(opm(json.dumps(overrides)))


def _setup_defaults(opm, year, successor_start=None, config=None):
    request = {"mode": "setup_defaults", "year": year}
    if successor_start is not None:
        request["successor_start"] = successor_start
    if config is not None:
        request["config"] = config
    return _call_opm(opm, **request)


def _ledger_with(*rows):
    ledger = manual_ledger(2026, "2026-01-11", 6.0, {"annual": 100}, pay_periods=26)
    ledger["transactions"].extend(rows)
    return ledger


def _day_options(edit, ledger, date_value, config=None):
    request = {
        "schema_version": 1,
        "year": 2026,
        "operation": "day_options",
        "date": date_value,
        "ledger": json.dumps(ledger),
    }
    if config is not None:
        request["config"] = config
    return json.loads(edit(json.dumps(request)))


def _fetch_fails(opm, monkeypatch):
    """Wire the fetch stub to fail loudly: offline defaults never call it."""

    def unexpected(*args, **kwargs):
        raise AssertionError("setup_defaults must be network-free")

    monkeypatch.setitem(opm.__globals__, "fetch_leave_year_start", unexpected)
    return opm


@pytest.mark.parametrize("year", sorted(STANDARD_GOLDENS))
def test_setup_defaults_matches_the_standard_grid_goldens(monkeypatch, year):
    opm = _fetch_fails(_creation(), monkeypatch)
    result = _setup_defaults(opm, year)
    start, count, last_end = STANDARD_GOLDENS[year]
    assert result["ok"], result
    assert set(result["result"]) == {
        "leave_year_start",
        "pay_period_count",
        "annual_accrual",
        "sick_accrual",
    }
    assert result["result"]["leave_year_start"] == start
    assert result["result"]["pay_period_count"] == count
    # The untouched fallback accruals: annual 6 h, sick 4 h.
    assert result["result"]["annual_accrual"] == 6.0
    assert result["result"]["sick_accrual"] == 4.0
    # The returned tuple feeds the shared builders (never a claim that the
    # CLI auto-picks the first date on its own).
    periods = generate_pay_periods(date.fromisoformat(start), count)
    assert periods[-1]["end_date"] == last_end
    ledger = manual_ledger(year, start, 6.0, {}, pay_periods=count)
    assert ledger["leave_year_start"] == start
    assert ledger["leave_year_end"] == last_end
    assert ledger["pay_period_count"] == count


def test_successor_start_wins_over_the_grid_without_snapping(monkeypatch):
    opm = _fetch_fails(_creation(), monkeypatch)
    # A stored year ending Jan 2, 2027 proposes Jan 3 / 26, not Jan 10.
    result = _setup_defaults(opm, 2027, successor_start="2027-01-03")
    assert result["ok"], result
    assert result["result"]["leave_year_start"] == "2027-01-03"
    assert result["result"]["pay_period_count"] == 26
    # The standard successor is used as-is too.
    result = _setup_defaults(opm, 2027, successor_start="2027-01-10")
    assert result["result"]["leave_year_start"] == "2027-01-10"
    assert result["result"]["pay_period_count"] == 26
    # A custom successor keeps its editable pre-preview count; the preview
    # validates the schedule, this suggestion never snaps it.
    result = _setup_defaults(opm, 2027, successor_start="2027-01-20")
    assert result["result"]["leave_year_start"] == "2027-01-20"
    assert result["result"]["pay_period_count"] == 25


def test_setup_defaults_projects_the_saved_config_without_reserializing(monkeypatch):
    opm = _fetch_fails(_creation(), monkeypatch)

    # Absent config: the untouched fallbacks.
    result = _setup_defaults(opm, 2026)
    assert result["result"]["annual_accrual"] == 6.0
    assert result["result"]["sick_accrual"] == 4.0
    # The mode returns no files and never reserializes the config.
    assert "files" not in result["result"]

    # Partial and invalid settings fall back individually.
    partial = {"schema_version": 1, "defaults": {"sick_leave_accrual_hours": 3.5}}
    result = _setup_defaults(opm, 2026, config=json.dumps(partial))
    assert result["result"]["annual_accrual"] == 6.0
    assert result["result"]["sick_accrual"] == 3.5

    invalid = {
        "schema_version": 1,
        "defaults": {
            "annual_leave_accrual_hours": "garbage",
            "sick_leave_accrual_hours": None,
        },
    }
    result = _setup_defaults(opm, 2026, config=json.dumps(invalid))
    assert result["result"]["annual_accrual"] == 6.0
    assert result["result"]["sick_accrual"] == 4.0

    # An explicit zero accrual is a valid override and is kept.
    zero = {"schema_version": 1, "defaults": {"annual_leave_accrual_hours": 0}}
    result = _setup_defaults(opm, 2026, config=json.dumps(zero))
    assert result["result"]["annual_accrual"] == 0.0

    # The custom 1.25 / 3.5 / 0.5 scratch profile (numeric strings too).
    custom = {
        "schema_version": 1,
        "defaults": {
            "annual_leave_accrual_hours": "1.25",
            "sick_leave_accrual_hours": 3.5,
            "time_increment_hours": "0.5",
        },
    }
    result = _setup_defaults(opm, 2026, config=json.dumps(custom))
    assert result["result"]["annual_accrual"] == 1.25
    assert result["result"]["sick_accrual"] == 3.5


@pytest.mark.parametrize(
    "defaults",
    [
        {},
        {"time_increment_hours": "abc"},
        {"time_increment_hours": 0},
        {"time_increment_hours": -1},
        {"time_increment_hours": None},
        {"time_increment_hours": True},
        {"time_increment_hours": float("inf")},
        {"time_increment_hours": [0.5]},
    ],
)
def test_day_options_increment_falls_back_to_a_quarter_hour(defaults):
    edit = _edit()
    ledger = _ledger_with(tx("manual-row", "2026-01-16", "annual", "used", 1))
    config = json.dumps({"schema_version": 1, "defaults": defaults})
    result = _day_options(edit, ledger, "2026-01-16", config=config)
    assert result["ok"], result
    assert result["result"]["files"] == {}
    assert result["result"]["preview"]["time_increment_hours"] == 0.25


def test_day_options_uses_the_saved_custom_increment_and_keeps_choices_and_rows():
    edit = _edit()
    ledger = _ledger_with(tx("manual-row", "2026-01-16", "annual", "used", 1))
    baseline = _day_options(edit, ledger, "2026-01-16")
    assert baseline["result"]["preview"]["time_increment_hours"] == 0.25

    custom = {"schema_version": 1, "defaults": {"time_increment_hours": 0.5}}
    result = _day_options(edit, ledger, "2026-01-16", config=json.dumps(custom))
    assert result["ok"], result
    assert result["result"]["preview"]["time_increment_hours"] == 0.5
    # The choices and rows are unchanged by the increment resolution.
    assert result["result"]["preview"]["choices"] == baseline["result"]["preview"]["choices"]
    assert result["result"]["preview"]["rows"] == baseline["result"]["preview"]["rows"]
    # No files and no write side effects; the config text rides in untouched.
    assert result["result"]["files"] == {}


def test_day_options_rejects_an_unusable_config_with_a_structured_error():
    edit = _edit()
    ledger = _ledger_with()
    not_json = _day_options(edit, ledger, "2026-01-16", config="{ not json")
    assert not_json["error"]["code"] == "INVALID_REQUEST", not_json
    assert not_json["error"]["field"] == "request", not_json
    array = _day_options(edit, ledger, "2026-01-16", config=json.dumps([1, 2]))
    assert array["error"]["code"] == "INVALID_REQUEST", array
    non_string = _day_options(edit, ledger, "2026-01-16", config=json.dumps(7))
    assert non_string["error"]["code"] == "INVALID_REQUEST", non_string


def test_published_schedule_returns_the_live_date_and_its_count(monkeypatch):
    opm = _creation()
    monkeypatch.setitem(opm.__globals__, "fetch_leave_year_start", lambda year: date(2026, 1, 11))
    result = _call_opm(opm, mode="published_schedule", year=2026)
    assert result["ok"], result
    assert result["result"] == {"leave_year_start": "2026-01-11", "pay_period_count": 26}

    monkeypatch.setitem(opm.__globals__, "fetch_leave_year_start", lambda year: None)
    result = _call_opm(opm, mode="published_schedule", year=2026)
    assert result["result"] == {"leave_year_start": None, "pay_period_count": None}


def test_legacy_lookup_shape_is_unchanged(monkeypatch):
    opm = _creation()
    monkeypatch.setitem(opm.__globals__, "fetch_leave_year_start", lambda year: date(2026, 1, 11))
    result = _call_opm(opm, year=2026)
    assert result["ok"], result
    assert result["result"] == {"leave_year_start": "2026-01-11"}

    monkeypatch.setitem(opm.__globals__, "fetch_leave_year_start", lambda year: None)
    result = _call_opm(opm, year=2026)
    assert result["result"] == {"leave_year_start": None}


@pytest.mark.parametrize(
    ("request_payload", "code", "field"),
    [
        (
            {"mode": "setup_defaults", "year": 2026, "successor_start": "not-a-date"},
            "INVALID_REQUEST",
            "successor_start",
        ),
        ({"mode": "setup_defaults", "year": 2026, "successor_start": 7}, "INVALID_REQUEST", "successor_start"),
        ({"mode": "setup_defaults", "year": 2026, "config": 7}, "INVALID_REQUEST", "config"),
        ({"mode": "setup_defaults", "year": 2026, "config": "{ not json"}, "INVALID_REQUEST", "config"),
        ({"mode": "setup_defaults", "year": 2026, "config": "[1]"}, "INVALID_REQUEST", "config"),
        ({"mode": "setup_defaults", "year": True}, "INVALID_REQUEST", "year"),
        ({"mode": "setup_defaults", "year": 1999}, "INVALID_REQUEST", "year"),
        ({"mode": "setup_defaults"}, "INVALID_REQUEST", "year"),
        ({"mode": "other", "year": 2026}, "INVALID_REQUEST", "mode"),
        ({"mode": 3, "year": 2026}, "INVALID_REQUEST", "mode"),
    ],
)
def test_invalid_new_mode_inputs_return_structured_errors(request_payload, code, field):
    opm = _creation()
    result = _call_opm(opm, **request_payload)
    assert result["ok"] is False
    assert result["error"]["code"] == code, result
    assert result["error"]["field"] == field, result


@pytest.mark.parametrize("mode", ["setup_defaults", "published_schedule"])
@pytest.mark.parametrize(
    "year",
    [9999, 10000, 10**350, float("inf"), float("-inf"), float("nan"), 2026.5, True, "2026", None],
)
def test_explicit_modes_reject_unusable_years_before_the_date_arithmetic(mode, year):
    """I219-REV-02: no explicit-mode year may escape as an exception or be
    silently truncated — unusable values are structured INVALID_REQUEST
    errors before any date arithmetic runs."""
    opm = _creation()
    result = _call_opm(opm, mode=mode, year=year)
    assert result["ok"] is False, result
    assert result["error"]["code"] == "INVALID_REQUEST", result
    assert result["error"]["field"] == "year", result


def test_explicit_modes_accept_the_full_arithmetic_year_range(monkeypatch):
    opm = _fetch_fails(_creation(), monkeypatch)
    low = _setup_defaults(opm, 2000)
    assert low["ok"], low
    assert low["result"]["leave_year_start"] == "2000-01-02"
    assert low["result"]["pay_period_count"] in {26, 27}
    high = _setup_defaults(opm, 9998)
    assert high["ok"], high
    assert high["result"]["pay_period_count"] in {26, 27}


def test_usable_number_falls_back_for_an_enormous_saved_integer(monkeypatch):
    """I219-REV-02: a saved 10**350 accrual falls back for that field only."""
    opm = _fetch_fails(_creation(), monkeypatch)
    config = {
        "schema_version": 1,
        "defaults": {
            "annual_leave_accrual_hours": 10**350,
            "sick_leave_accrual_hours": 3.5,
        },
    }
    result = _setup_defaults(opm, 2026, config=json.dumps(config))
    assert result["ok"], result
    assert result["result"]["annual_accrual"] == 6.0
    assert result["result"]["sick_accrual"] == 3.5


def test_day_options_increment_huge_integer_falls_back():
    """I219-REV-02: an enormous saved increment falls back to 0.25 h."""
    edit = _edit()
    ledger = _ledger_with(tx("manual-row", "2026-01-16", "annual", "used", 1))
    config = {"schema_version": 1, "defaults": {"time_increment_hours": 10**350}}
    result = _day_options(edit, ledger, "2026-01-16", config=json.dumps(config))
    assert result["ok"], result
    assert result["result"]["preview"]["time_increment_hours"] == 0.25
