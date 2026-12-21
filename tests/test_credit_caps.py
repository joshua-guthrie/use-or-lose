"""Pin the existing planning-only credit rollover cap simulation (TEST-112/113).

These tests record today's opt-in projection behavior from
``useorlose.credit_caps``; they do not implement or require the real-balance
enforcement that belongs to the accounting brief (D2). The simulation runs on
private copies, never on a store.
"""

import re
from copy import deepcopy

import pytest

from useorlose.credit_caps import credit_cap_limitation, simulate_credit_caps

JAN_24_2026 = "2026-01-24"


def _credit_work() -> dict:
    """A planning work dict with 30 approved credit hours and a 24 h cap."""
    return {
        "snapshot_rules": {
            "rules": {
                "credit": {
                    "enabled": True,
                    "forfeit_excess_at_pay_period_rollover": True,
                    "same_day_use_allowed": True,
                    "same_pay_period_use_allowed": True,
                    "max_carryover_hours": 24,
                    "usable_when": "next_day",
                }
            }
        },
        "transactions": [
            {
                "id": "20260105-001",
                "date": "2026-01-05",
                "category": "credit",
                "direction": "earned",
                "hours": 30,
                "status": "reconciled",
                "source": "manual",
            }
        ],
        "pay_periods": [
            {"pay_period_number": 1, "start_date": "2026-01-11", "end_date": JAN_24_2026},
            {"pay_period_number": 2, "start_date": "2026-01-25", "end_date": "2026-02-07"},
        ],
    }


def test_simulate_credit_caps_reports_loss_six_on_the_day_after_the_boundary():
    work = _credit_work()
    rows = simulate_credit_caps(work, cutoff="2026-01-11", horizon="2026-02-28")

    first = rows[0]
    assert first == {
        "period_id": "1",
        "deadline": JAN_24_2026,
        "effective_date": "2026-01-25",
        "pre_cap_balance": 30.0,
        "cap": 24.0,
        "prospective_loss": 6.0,
        "known_disposal": 0,
    }
    generated = [tx for tx in work["transactions"] if tx.get("source") == "credit-cap-engine"]
    assert len(generated) == 1
    assert generated[0]["date"] == "2026-01-25"
    assert generated[0]["direction"] == "forfeited"
    assert generated[0]["hours"] == 6.0


def test_repeated_replay_leaves_one_generated_row_and_original_dict_unchanged():
    blueprint = _credit_work()
    work = deepcopy(blueprint)

    first_rows = simulate_credit_caps(work, cutoff="2026-01-11", horizon="2026-02-28")
    second_rows = simulate_credit_caps(work, cutoff="2026-01-11", horizon="2026-02-28")

    generated = [tx for tx in work["transactions"] if tx.get("source") == "credit-cap-engine"]
    assert len(generated) == 1
    # The replay filters the engine's own row first and recomputes from the
    # same input, so the reported rows are identical and no second row exists.
    assert second_rows == first_rows
    # The untouched blueprint is byte-for-byte unchanged...
    assert blueprint == _credit_work()
    # ...and the simulation only appended to transactions: the supplied rules,
    # pay periods, and manual rows are unchanged in the working copy.
    assert work["snapshot_rules"] == _credit_work()["snapshot_rules"]
    assert work["pay_periods"] == _credit_work()["pay_periods"]
    manual = [tx for tx in work["transactions"] if tx.get("source") != "credit-cap-engine"]
    assert manual == _credit_work()["transactions"]


def test_valid_credit_rules_have_no_limitation():
    assert credit_cap_limitation(_credit_work()["snapshot_rules"]) is None


@pytest.mark.parametrize(
    ("rules", "message"),
    [
        ("24", "Credit rules must be an object."),
        ({"expires": True}, "Credit expiry/custom carryover is not supported by the pay-period cap simulation."),
        (
            {"carryover_mode": "custom"},
            "Credit expiry/custom carryover is not supported by the pay-period cap simulation.",
        ),
        ({"enabled": "yes"}, "Credit enabled must be true or false."),
        (
            {"forfeit_excess_at_pay_period_rollover": "yes"},
            "Credit forfeit_excess_at_pay_period_rollover must be true or false.",
        ),
        ({"same_day_use_allowed": "yes"}, "Credit same_day_use_allowed must be true or false."),
        (
            {"same_pay_period_use_allowed": "yes"},
            "Credit same_pay_period_use_allowed must be true or false.",
        ),
        ({"max_carryover_hours": True}, "Credit rollover cap must be finite nonnegative hours."),
        ({"max_carryover_hours": float("inf")}, "Credit rollover cap must be finite nonnegative hours."),
        ({"max_carryover_hours": float("nan")}, "Credit rollover cap must be finite nonnegative hours."),
        ({"max_carryover_hours": -1}, "Credit rollover cap must be finite nonnegative hours."),
        ({"usable_when": "instantly"}, "Unsupported credit usable_when policy."),
    ],
    ids=[
        "non-object-rules",
        "expiry",
        "nonstandard-carryover",
        "enabled-non-bool",
        "forfeit-flag-non-bool",
        "same-day-flag-non-bool",
        "same-period-flag-non-bool",
        "cap-bool",
        "cap-infinite",
        "cap-nan",
        "cap-negative",
        "usable-when-unknown",
    ],
)
def test_credit_cap_limitation_rejects_with_literal_message(rules, message):
    config = {"rules": {"credit": rules}}
    assert credit_cap_limitation(config) == message
    with pytest.raises(ValueError, match=re.escape(message)):
        simulate_credit_caps(
            {"snapshot_rules": config, "transactions": [], "pay_periods": []},
            cutoff="2026-01-11",
            horizon="2026-02-28",
        )
