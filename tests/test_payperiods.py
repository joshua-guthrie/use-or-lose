from datetime import date

from useorlose.payperiods import generate_pay_periods, normalize_pay_period, pay_period_pay_date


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
