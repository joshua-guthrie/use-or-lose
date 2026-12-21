from datetime import date, timedelta

import pytest

from useorlose.payperiods import (
    generate_pay_periods,
    leave_year_period_count,
    normalize_pay_period,
    pay_period_pay_date,
)


def test_generate_26_pay_periods():
    start = date(2026, 1, 11)
    periods = generate_pay_periods(start, 26)

    assert len(periods) == 26
    assert periods[0]["pay_period_number"] == 1
    assert periods[0]["start_date"] == "2026-01-11"
    assert periods[0]["end_date"] == "2026-01-24"
    assert periods[0]["pay_date"] == "2026-01-30"
    assert periods[1]["start_date"] == "2026-01-25"
    assert periods[1]["pay_date"] == "2026-02-13"
    assert periods[-1]["end_date"] == "2027-01-09"
    assert periods[-1]["pay_date"] == "2027-01-15"


def test_accrual_posts_on_the_final_day_of_each_pay_period():
    """Issue #46: the automatic accrual posting rule is the final day of the
    pay period (no shift to a later day). Pin it for every generated period,
    independent of the schedule's weekday."""
    start = date(2026, 1, 11)
    periods = generate_pay_periods(start, 26)

    assert periods[0]["accrual_date"] == periods[0]["end_date"] == "2026-01-24"
    assert periods[-1]["accrual_date"] == periods[-1]["end_date"] == "2027-01-09"
    for period in periods:
        assert period["accrual_date"] == period["end_date"], period


def test_pay_date_is_inferred_for_older_pay_period_records():
    old_period = {
        "pay_period_number": 1,
        "start_date": "2026-01-11",
        "end_date": "2026-01-24",
        "accrual_date": "2026-01-24",
    }

    assert pay_period_pay_date(old_period) == "2026-01-30"
    assert normalize_pay_period(old_period)["pay_date"] == "2026-01-30"


def _independent_biweekly_start_count(start: date, year: int) -> int:
    """Count 14-day period starts inside the calendar year by walking the
    date sequence, independent of the formula under test."""
    count = 0
    current = start
    while current.year == year:
        count += 1
        current += timedelta(days=14)
    return count


def _expected_period_count(start: date, year: int) -> int:
    """Hand-computed expectation for the 2026-2035 sweep.

    A biweekly schedule starting Jan 1 fits 27 starts in any calendar year
    (the 27th start is Dec 31). A Jan 2 start fits 27 only in leap years,
    where the extra day shifts the chain by one; every later January start
    fits 26.
    """
    is_leap = year % 4 == 0 and (year % 100 != 0 or year % 400 == 0)
    return 27 if start.day == 1 or (start.day == 2 and is_leap) else 26


@pytest.mark.parametrize("year", range(2026, 2036))
def test_leave_year_period_count_matches_the_independent_sweep(year):
    for day in range(1, 15):
        start = date(year, 1, day)
        assert leave_year_period_count(start, year) == _independent_biweekly_start_count(start, year), (
            year,
            day,
        )
        assert leave_year_period_count(start, year) == _expected_period_count(start, year), (year, day)


def test_leave_year_period_count_leap_year_january_first_and_second():
    # 2028 and 2032 are leap years: Jan 1 and Jan 2 both start 27 periods.
    for year in (2028, 2032):
        assert leave_year_period_count(date(year, 1, 1), year) == 27
        assert leave_year_period_count(date(year, 1, 2), year) == 27
        assert leave_year_period_count(date(year, 1, 3), year) == 26


def test_prior_december_start_for_the_next_year_is_refused():
    with pytest.raises(ValueError, match="UNSUPPORTED_PAY_PERIODS"):
        leave_year_period_count(date(2025, 12, 14), 2026)


def test_too_short_late_start_is_refused():
    with pytest.raises(ValueError, match="UNSUPPORTED_PAY_PERIODS"):
        leave_year_period_count(date(2026, 6, 1), 2026)
