from __future__ import annotations

import json
from datetime import date, timedelta
from pathlib import Path

from hypothesis import given, settings
from hypothesis import strategies as st

from useorlose.commands.expirations import expiration_extend
from useorlose.config import Config
from useorlose.expirations import (
    add_calendar_years,
    expiration_report,
    synchronize_expirations,
)
from useorlose.storage import write_json


def _transaction(
    id: str, day: str, category: str, direction: str, hours: float, expiration_date: str | None = None
) -> dict:
    return {
        "id": id,
        "date": day,
        "category": category,
        "direction": direction,
        "hours": hours,
        "description": "test",
        "status": "reconciled",
        "source": "manual",
        "created_at": f"{day}T00:00:00",
        "updated_at": f"{day}T00:00:00",
        "expiration_date": expiration_date,
        "expiration_pay_period": None,
        "earned_transaction_id": None,
    }


def _year(transactions: list[dict]) -> dict:
    return {
        "leave_year": 2026,
        "leave_year_start": "2026-01-11",
        "leave_year_end": "2027-01-09",
        "transactions": transactions,
    }


def test_expiration_engine_assigns_dates_and_fifo_links_usage() -> None:
    first = _transaction("20260120-001", "2026-01-20", "comp", "earned", 4)
    second = _transaction("20260220-001", "2026-02-20", "comp", "earned", 5)
    usage = _transaction("20260301-001", "2026-03-01", "comp", "used", 6)
    leave_year = _year([first, second, usage])

    state = synchronize_expirations(leave_year, Config().model_dump(), as_of=date(2026, 3, 2))

    assert state["changed"] is True
    assert first["expiration_date"] == "2027-01-19"
    linked_uses = [tx for tx in leave_year["transactions"] if tx["direction"] == "used"]
    assert [(tx["hours"], tx["earned_transaction_id"]) for tx in linked_uses] == [
        (4.0, first["id"]),
        (2.0, second["id"]),
    ]
    assert state["remaining"][first["id"]] == 0
    assert state["remaining"][second["id"]] == 3


def test_expiration_report_posts_configured_travel_comp_forfeiture() -> None:
    lot = _transaction("20260120-001", "2026-01-20", "travel_comp", "earned", 8)
    lot["expiration_date"] = "2026-12-01"
    leave_year = _year([lot])

    # A disposition belongs to the ledger containing its effective date.
    report = expiration_report(leave_year, Config().model_dump(), as_of=date(2026, 12, 2))

    forfeitures = [tx for tx in leave_year["transactions"] if tx["direction"] == "forfeited"]
    assert len(forfeitures) == 1
    assert forfeitures[0]["hours"] == 8
    assert forfeitures[0]["earned_transaction_id"] == lot["id"]
    assert report["expired_or_forfeited_this_leave_year"] == 8


def test_non_expiring_time_off_award_is_not_listed() -> None:
    lot = _transaction("20260120-001", "2026-01-20", "time_off_award", "earned", 8)
    leave_year = _year([lot])

    report = expiration_report(leave_year, Config().model_dump(), as_of=date(2026, 2, 1))

    assert report["lots"] == []
    assert "time_off_award" not in report["enabled_categories"]


def test_expiration_extension_records_new_date_and_reason(tmp_path: Path) -> None:
    data_dir = tmp_path / "data"
    year_dir = data_dir / "leave_years"
    year_dir.mkdir(parents=True)
    lot = _transaction("20260120-001", "2026-01-20", "travel_comp", "earned", 8)
    payload = _year([lot])
    payload["pay_periods"] = []
    write_json(year_dir / "2026.json", payload, backup=False)
    write_json(data_dir / "config.json", Config().model_dump(), backup=False)

    expiration_extend(
        id=lot["id"],
        new_date="2027-06-01",
        reason="Approved deployment extension",
        json_output=False,
        data_dir=data_dir,
    )

    saved = json.loads((year_dir / "2026.json").read_text(encoding="utf-8"))
    saved_lot = saved["transactions"][0]
    assert saved_lot["expiration_date"] == "2027-06-01"
    assert saved_lot["expiration_extension_reason"] == "Approved deployment extension"


# --- TEST-123: bounded quarter-hour lot/use allocation invariants -----------


_QUARTER_HOURS = st.integers(min_value=0, max_value=64).map(lambda quarters: quarters / 4)
_TWO_COMP_DEADLINES = ("2026-08-01", "2026-12-01")
_USE_DATES = st.dates(date(2026, 2, 1), date(2026, 8, 31)).map(lambda day: day.isoformat())


@given(
    st.lists(st.tuples(st.sampled_from(_TWO_COMP_DEADLINES), _QUARTER_HOURS), min_size=1, max_size=4),
    st.lists(st.tuples(_USE_DATES, _QUARTER_HOURS), min_size=1, max_size=5),
)
@settings(max_examples=150, deadline=None)
def test_fifo_allocations_never_exceed_grants_and_never_postdate_deadlines(lots, uses) -> None:
    transactions = [
        _transaction(f"lot{index}", "2026-01-20", "comp", "earned", hours, expiration_date=deadline)
        for index, (deadline, hours) in enumerate(lots)
    ]
    transactions += [_transaction(f"use{index}", day, "comp", "used", hours) for index, (day, hours) in enumerate(uses)]
    leave_year = _year(transactions)

    state = synchronize_expirations(leave_year, Config().model_dump(), as_of=date(2026, 9, 1))

    grants = {f"lot{index}": hours for index, (deadline, hours) in enumerate(lots)}
    deadlines = {f"lot{index}": deadline for index, (deadline, hours) in enumerate(lots)}
    allocated: dict[str, float] = {}
    for row in state["allocations"]:
        allocated[row["lot_id"]] = allocated.get(row["lot_id"], 0.0) + row["hours"]
        # A lot can never be charged by a use dated after its (inclusive) deadline.
        assert row["date"] <= deadlines[row["lot_id"]]
    for lot_id, grant in grants.items():
        assert allocated.get(lot_id, 0.0) <= grant + 1e-9, (lot_id, allocated.get(lot_id, 0.0), grant)
        assert state["remaining"][lot_id] >= -1e-9


def test_use_on_the_deadline_day_still_allocates_from_the_lot() -> None:
    lot = _transaction("20260120-001", "2026-01-20", "comp", "earned", 4)
    lot["expiration_date"] = "2026-08-01"
    use = _transaction("20260801-001", "2026-08-01", "comp", "used", 3)
    leave_year = _year([lot, use])

    state = synchronize_expirations(leave_year, Config().model_dump(), as_of=date(2026, 9, 1))

    assert [(row["lot_id"], row["hours"]) for row in state["allocations"]] == [("20260120-001", 3.0)]
    assert state["remaining"]["20260120-001"] == 1.0
    assert not state["warnings"]


def test_use_after_the_deadline_never_draws_from_the_expired_lot() -> None:
    lot = _transaction("20260120-001", "2026-01-20", "comp", "earned", 4)
    lot["expiration_date"] = "2026-08-01"
    before = _transaction("20260715-001", "2026-07-15", "comp", "used", 1)
    after = _transaction("20260802-001", "2026-08-02", "comp", "used", 1)
    leave_year = _year([lot, before, after])

    state = synchronize_expirations(leave_year, Config().model_dump(), as_of=date(2026, 9, 1))

    # The pre-deadline use allocated; the post-deadline use drew nothing from
    # the expired lot and is reported as missing provenance.
    assert [(row["lot_id"], row["hours"], row["date"]) for row in state["allocations"]] == [
        ("20260120-001", 1.0, "2026-07-15")
    ]
    assert state["remaining"]["20260120-001"] == 3.0
    missing = [warning for warning in state["warnings"] if warning["code"] == "MISSING_LOT_PROVENANCE"]
    assert len(missing) == 1
    assert missing[0]["transaction_id"] == "20260802-001"
    assert missing[0]["hours"] == 1.0


# --- TEST-131: expiration_report reminder buckets ---------------------------


def test_expiration_report_buckets_cumulative_period_windows() -> None:
    as_of = date(2026, 6, 1)
    lots = [
        _transaction("20260120-001", "2026-01-20", "comp", "earned", 1),
        _transaction("20260120-002", "2026-01-20", "restored_annual", "earned", 2),
        _transaction("20260120-003", "2026-01-20", "comp", "earned", 4),
        _transaction("20260120-004", "2026-01-20", "restored_annual", "earned", 8),
    ]
    # Explicit stored deadlines 14/42/84/168 days ahead of the fixed as-of.
    for lot, days in zip(lots, (14, 42, 84, 168)):
        lot["expiration_date"] = (as_of + timedelta(days=days)).isoformat()
    leave_year = _year(lots)

    report = expiration_report(leave_year, Config().model_dump(), as_of=as_of)

    assert report["as_of"] == "2026-06-01"
    remaining_by_id = {row["transaction_id"]: row["remaining_hours"] for row in report["lots"]}
    assert remaining_by_id == {
        "20260120-001": 1.0,
        "20260120-002": 2.0,
        "20260120-003": 4.0,
        "20260120-004": 8.0,
    }
    # 14/42/84/168 days = 1/3/6/12 pay periods; buckets are cumulative.
    assert report["hours_expiring_within_pay_periods"] == {"1": 1.0, "3": 3.0, "6": 7.0, "12": 15.0}
    # Every lot is active: none has reached its deadline yet.
    assert report["earliest_expiration_date"] == "2026-06-15"


# --- TEST-111 / D6: restored-leave deadlines from the restoration date ------


def test_D6_add_calendar_years_leap_day_convention() -> None:
    assert add_calendar_years(date(2024, 2, 29), 2) == date(2026, 2, 28)
    assert add_calendar_years(date(2024, 2, 29), 4) == date(2028, 2, 29)
    assert add_calendar_years(date(2024, 3, 1), 2) == date(2026, 3, 1)
    assert add_calendar_years(date(2027, 1, 8), 2) == date(2029, 1, 8)


def test_D6_E04_restoration_anniversary_lands_in_the_containing_leave_year() -> None:
    # 24 h restored Jan 8, 2027 in LY2026 (Jan 11, 2026 - Jan 9, 2027).
    lot = _transaction("restored", "2027-01-08", "restored_annual", "restored", 24)
    leave_year = _year([lot])
    schedule = {
        2027: (date(2027, 1, 10), date(2028, 1, 8)),
        2028: (date(2028, 1, 9), date(2029, 1, 6)),
        2029: (date(2029, 1, 7), date(2030, 1, 5)),
    }

    state = synchronize_expirations(leave_year, Config().model_dump(), as_of=date(2027, 1, 9), schedule=schedule)

    # Anniversary Jan 8, 2029 falls after the Jan 6, 2029 close of LY2028, so
    # the containing year is LY2029 (Jan 7, 2029 - Jan 5, 2030): the last
    # usable day is Jan 5, 2030 and the first ineligible day Jan 6, 2030.
    assert lot["expiration_date"] == "2030-01-05"
    assert state["remaining"]["restored"] == 24
    derived = [w for w in state["warnings"] if w["code"] == "DERIVED_EXPIRATION_DEADLINE"]
    assert len(derived) == 1 and derived[0]["transaction_id"] == "restored"


def test_D6_leap_day_restoration_uses_february_28_convention() -> None:
    lot = _transaction("restored", "2024-02-29", "restored_annual", "restored", 8)
    leave_year = {
        "leave_year": 2024,
        "leave_year_start": "2024-01-14",
        "leave_year_end": "2025-01-11",
        "transactions": [lot],
    }

    synchronize_expirations(leave_year, Config().model_dump(), as_of=date(2024, 3, 1))

    # Feb 29, 2024 + 2 calendar years = Feb 28, 2026 (non-leap): the leave
    # year containing it is LY2026, whose last day is Jan 9, 2027.
    assert lot["expiration_date"] == "2027-01-09"


def test_D6_restoration_on_the_last_day_of_a_27_period_year() -> None:
    # LY2023 starts Jan 1 and holds 27 periods, ending Jan 13, 2024.
    lot = _transaction("restored", "2024-01-13", "restored_annual", "restored", 16)
    leave_year = {
        "leave_year": 2023,
        "leave_year_start": "2023-01-01",
        "leave_year_end": "2024-01-13",
        "pay_period_count": 27,
        "transactions": [lot],
    }

    synchronize_expirations(leave_year, Config().model_dump(), as_of=date(2024, 1, 13))

    # Anniversary Jan 13, 2026 is inside LY2026: deadline Jan 9, 2027.
    assert lot["expiration_date"] == "2027-01-09"


def test_D6_verified_shifted_schedule_wins_over_the_biweekly_continuation() -> None:
    lot = _transaction("restored", "2027-01-08", "restored_annual", "restored", 24)
    leave_year = _year([lot])
    # A stored LY2029 that shifts off the continuation: Jan 8 start, 26
    # periods, ending Jan 6, 2030. The anniversary Jan 8, 2029 falls in it.
    schedule = {2029: (date(2029, 1, 8), date(2030, 1, 6))}

    synchronize_expirations(leave_year, Config().model_dump(), as_of=date(2026, 12, 23), schedule=schedule)

    assert lot["expiration_date"] == "2030-01-06"


def test_D6_verified_year_boundary_beats_an_inferred_walk() -> None:
    lot = _transaction("restored", "2027-01-08", "restored_annual", "restored", 24)
    leave_year = _year([lot])
    schedule = {
        2027: (date(2027, 1, 10), date(2028, 1, 8)),
        2028: (date(2028, 1, 9), date(2029, 1, 6)),
        2029: (date(2029, 1, 7), date(2030, 1, 5)),
    }

    state = synchronize_expirations(leave_year, Config().model_dump(), as_of=date(2026, 12, 23), schedule=schedule)

    assert lot["expiration_date"] == "2030-01-05"
    # A verified stored boundary was used, so the deadline is not marked
    # inferred; it is still flagged as derived rather than HR-confirmed.
    assert not [w for w in state["warnings"] if w["code"] == "INFERRED_EXPIRATION_DEADLINE"]
    assert any(w["code"] == "DERIVED_EXPIRATION_DEADLINE" for w in state["warnings"])


def test_D6_walk_continuation_is_marked_inferred() -> None:
    lot = _transaction("restored", "2027-01-08", "restored_annual", "restored", 24)
    leave_year = _year([lot])

    state = synchronize_expirations(leave_year, Config().model_dump(), as_of=date(2026, 12, 23))

    assert lot["expiration_date"] == "2030-01-05"
    assert any(w["code"] == "INFERRED_EXPIRATION_DEADLINE" for w in state["warnings"])
    assert not [w for w in state["warnings"] if w["code"] == "DERIVED_EXPIRATION_DEADLINE"]


def test_D6_no_anchor_leaves_the_deadline_unavailable_with_a_warning() -> None:
    lot = _transaction("restored", "2027-01-08", "restored_annual", "restored", 24)
    leave_year = {"leave_year": 2026, "transactions": [lot]}

    state = synchronize_expirations(leave_year, Config().model_dump(), as_of=date(2026, 12, 23))

    assert lot.get("expiration_date") is None
    assert state["lots"] == []
    assert any(w["code"] == "EXPIRATION_ANCHOR_UNKNOWN" for w in state["warnings"])


def test_D6_carried_legacy_lot_without_restoration_date_is_unavailable() -> None:
    lot = _transaction("carried", "2027-01-10", "restored_annual", "restored", 24)
    lot["source"] = "expiration-rollover"
    leave_year = _year([lot])

    state = synchronize_expirations(leave_year, Config().model_dump(), as_of=date(2027, 1, 11))

    assert state["lots"] == []
    assert any(w["code"] == "EXPIRATION_ANCHOR_UNKNOWN" for w in state["warnings"])


def test_D6_carried_lot_uses_original_restoration_provenance() -> None:
    # A carried copy dated at the successor opening must not anchor the
    # computation: the recorded restoration date is the provenance.
    lot = _transaction("carried", "2027-01-10", "restored_annual", "restored", 24)
    lot["source"] = "expiration-rollover"
    lot["carryover_generated"] = True
    lot["original_earned_date"] = "2027-01-08"
    leave_year = _year([lot])

    synchronize_expirations(leave_year, Config().model_dump(), as_of=date(2027, 1, 11))

    assert lot["expiration_date"] == "2030-01-05"


def test_D6_explicit_hr_deadline_is_preserved_under_reads() -> None:
    lot = _transaction("restored", "2027-01-08", "restored_annual", "restored", 24)
    lot["expiration_date"] = "2029-01-06"  # HR-confirmed exigency deadline
    leave_year = _year([lot])

    state = synchronize_expirations(leave_year, Config().model_dump(), as_of=date(2026, 12, 23))

    assert lot["expiration_date"] == "2029-01-06"
    assert lot["original_expiration_date"] == "2029-01-06"
    assert not [w for w in state["warnings"] if w["code"] == "DERIVED_EXPIRATION_DEADLINE"]


def test_D6_legacy_custom_knob_keeps_leave_year_offset_semantics() -> None:
    lot = _transaction("restored", "2027-01-08", "restored_annual", "restored", 24)
    leave_year = _year([lot])
    config = Config().model_dump()
    config["rules"]["restored_annual"]["expiration_leave_years_after_restored"] = 1

    synchronize_expirations(leave_year, config, as_of=date(2026, 12, 23))

    # One leave-year offset after LY2026 ends on the last day of LY2027:
    # the knob's unit is leave years, never reinterpreted as calendar years.
    assert lot["expiration_date"] == "2028-01-08"
