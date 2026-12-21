"""Lock every transaction direction and status to one fail-closed effect rule."""

from __future__ import annotations

import re

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from useorlose.ledger import (
    TRANSACTION_DIRECTIONS,
    Transaction,
    calculate_balances,
    calculate_daily_activity,
    calculate_pay_period_activity,
)
from useorlose.transaction_effects import (
    DECREASE_DIRECTIONS,
    INCREASE_DIRECTIONS,
    signed_balance_effect,
)


def _transaction(
    direction: str,
    *,
    status: str = "approved",
    hours: float = 2.0,
) -> dict[str, object]:
    return {
        "id": f"tx-{direction}-{status}",
        "date": "2026-01-12",
        "category": "annual",
        "direction": direction,
        "hours": hours,
        "status": status,
        "source": "test",
    }


def _leave_year(transactions: list[dict[str, object]]) -> dict[str, object]:
    return {
        "starting_balances": {"annual": 10.0},
        "transactions": transactions,
        "pay_periods": [
            {
                "pay_period": 1,
                "start_date": "2026-01-11",
                "end_date": "2026-01-24",
            }
        ],
    }


def test_every_supported_direction_has_one_effect_definition() -> None:
    assert set(TRANSACTION_DIRECTIONS) == INCREASE_DIRECTIONS | DECREASE_DIRECTIONS


@pytest.mark.parametrize("direction", sorted(INCREASE_DIRECTIONS))
def test_every_increase_direction_has_an_explicit_positive_effect(direction: str) -> None:
    assert signed_balance_effect(_transaction(direction)) == 2.0


@pytest.mark.parametrize("direction", sorted(DECREASE_DIRECTIONS))
def test_every_decrease_direction_has_an_explicit_negative_effect(direction: str) -> None:
    assert signed_balance_effect(_transaction(direction)) == -2.0


@pytest.mark.parametrize("status", ["denied", "cancelled"])
def test_ineffective_statuses_are_excluded_from_all_activity(status: str) -> None:
    leave_year = _leave_year(
        [
            _transaction("earned", status=status),
            _transaction("used", status=status),
            _transaction("worked", status=status),
        ]
    )

    assert calculate_balances(leave_year)["annual"] == 10.0
    assert calculate_daily_activity(leave_year, "2026-01-12") == {
        "earned": {},
        "used": {},
        "net": {},
    }
    activity = calculate_pay_period_activity(leave_year, "2026-01-12")
    assert activity["earned"] == {}
    assert activity["used"] == {}
    assert activity["worked"] == {}
    assert activity["net"] == {}


def test_void_transaction_is_excluded_even_with_an_effective_status() -> None:
    transaction = _transaction("earned")
    transaction["void"] = True

    assert signed_balance_effect(transaction) == 0.0
    assert calculate_balances(_leave_year([transaction]))["annual"] == 10.0


def test_unknown_direction_fails_closed_instead_of_increasing_balance() -> None:
    transaction = _transaction("future_direction")
    message = "Unsupported transaction direction: 'future_direction'"

    with pytest.raises(ValueError, match=rf"^{re.escape(message)}$"):
        signed_balance_effect(transaction)
    with pytest.raises(ValueError, match=rf"^{re.escape(message)}$"):
        calculate_balances(_leave_year([transaction]))


def test_unknown_status_fails_closed_instead_of_affecting_balance() -> None:
    transaction = _transaction("earned", status="future_status")
    message = "Unsupported transaction status: 'future_status'"

    with pytest.raises(ValueError, match=rf"^{re.escape(message)}$"):
        calculate_balances(_leave_year([transaction]))


def test_negative_raw_hours_fail_closed() -> None:
    transaction = _transaction("used", hours=-2.0)
    message = "Invalid transaction hours: value must not be negative"

    with pytest.raises(ValueError, match=rf"^{re.escape(message)}$"):
        calculate_balances(_leave_year([transaction]))


@pytest.mark.parametrize("hours", [float("nan"), float("inf"), float("-inf")])
def test_transaction_model_rejects_nonfinite_hours(hours: float) -> None:
    with pytest.raises(ValueError, match="finite number"):
        Transaction(
            id="20260112-001",
            date="2026-01-12",
            category="annual",
            direction="earned",
            hours=hours,
        )


def test_missing_status_acts_as_planned_and_is_effective() -> None:
    transaction = _transaction("earned")
    del transaction["status"]

    assert signed_balance_effect(transaction) == 2.0
    assert calculate_balances(_leave_year([transaction]))["annual"] == 12.0


@pytest.mark.parametrize("status", ["", "   "])
def test_blank_status_falls_back_to_planned_and_is_effective(status: str) -> None:
    transaction = _transaction("earned", status=status)

    assert signed_balance_effect(transaction) == 2.0
    assert calculate_balances(_leave_year([transaction]))["annual"] == 12.0


@pytest.mark.parametrize("direction", ["earned", "used"])
def test_missing_hours_yields_zero_with_a_valid_direction(direction: str) -> None:
    transaction = _transaction(direction)
    del transaction["hours"]

    assert signed_balance_effect(transaction) == 0.0
    assert calculate_balances(_leave_year([transaction]))["annual"] == 10.0


@pytest.mark.parametrize("direction", sorted(TRANSACTION_DIRECTIONS))
def test_zero_hours_accepted_for_every_supported_direction(direction: str) -> None:
    transaction = _transaction(direction, hours=0.0)

    assert signed_balance_effect(transaction) == 0.0
    assert calculate_balances(_leave_year([transaction]))["annual"] == 10.0


@pytest.mark.parametrize(
    ("hours", "message"),
    [
        ("8h", "Invalid transaction hours: '8h'"),
        (None, "Invalid transaction hours: None"),
    ],
)
def test_unconvertible_hours_fail_closed_with_a_conversion_error(hours: object, message: str) -> None:
    transaction = _transaction("earned", hours=hours)

    with pytest.raises(ValueError, match=rf"^{re.escape(message)}$"):
        signed_balance_effect(transaction)


@pytest.mark.parametrize("hours", [float("inf"), float("-inf"), float("nan")])
def test_nonfinite_hours_fail_closed_in_signed_balance_effect(hours: float) -> None:
    transaction = _transaction("earned", hours=hours)
    message = "Invalid transaction hours: value must be finite"

    with pytest.raises(ValueError, match=rf"^{re.escape(message)}$"):
        signed_balance_effect(transaction)


# The oracle below is deliberately independent of the production sign and
# status tables: its literals are written out, so a shared mistake in
# INCREASE_DIRECTIONS/DECREASE_DIRECTIONS/INEFFECTIVE_STATUSES cannot also
# slip into the expected values here.
_ORACLE_DIRECTION_SIGNS = {
    "earned": 1,
    "worked": 1,
    "adjusted": 1,
    "used": -1,
    "paid_out": -1,
    "forfeited": -1,
}
_ORACLE_INACTIVE_STATUSES = frozenset({"denied", "cancelled"})
_ORACLE_ACTIVE_STATUSES = ("planned", "requested", "approved")
_ORACLE_CATEGORIES = ("annual", "sick")
_ORACLE_DATE = "2026-01-12"
_ORACLE_STARTING_BALANCES = {"annual": 10.0, "sick": 10.0}


@st.composite
def transactions_matching_a_literal_oracle(draw):
    """Build a bounded ledger whose effects a hand-written oracle can predict."""
    transactions = draw(
        st.lists(
            st.fixed_dictionaries(
                {
                    "id": st.integers(min_value=1, max_value=10**6).map(lambda n: f"20260112-{n:06d}"),
                    "date": st.just(_ORACLE_DATE),
                    "category": st.sampled_from(_ORACLE_CATEGORIES),
                    "direction": st.sampled_from(sorted(_ORACLE_DIRECTION_SIGNS)),
                    # Quarter hours as integers, so every hour value is an exact
                    # multiple of 0.25 and floating-point sums stay exact.
                    "hours": st.integers(min_value=0, max_value=96).map(lambda quarter_hours: quarter_hours / 4),
                    "status": st.sampled_from(tuple(sorted(_ORACLE_INACTIVE_STATUSES)) + _ORACLE_ACTIVE_STATUSES),
                    "source": st.just("hypothesis"),
                },
            ),
            min_size=1,
            max_size=6,
        )
    )
    return {
        "starting_balances": dict(_ORACLE_STARTING_BALANCES),
        "transactions": transactions,
    }


def _oracle_signed_effect(transaction: dict[str, object]) -> float:
    if transaction["status"] in _ORACLE_INACTIVE_STATUSES:
        return 0.0
    return _ORACLE_DIRECTION_SIGNS[transaction["direction"]] * transaction["hours"]


@settings(derandomize=True, max_examples=50, deadline=None)
@given(leave_year=transactions_matching_a_literal_oracle())
def test_generated_ledgers_match_an_independent_sign_and_status_oracle(
    leave_year: dict[str, object],
) -> None:
    transactions = leave_year["transactions"]

    oracle_totals = dict(_ORACLE_STARTING_BALANCES)
    oracle_effects = {category: 0.0 for category in _ORACLE_CATEGORIES}
    for transaction in transactions:
        effect = _oracle_signed_effect(transaction)
        oracle_effects[transaction["category"]] += effect
        oracle_totals[transaction["category"]] += effect

    calculated = calculate_balances(leave_year)
    for category in _ORACLE_CATEGORIES:
        assert calculated[category] == oracle_totals[category]

    # The individual effects are summed directly, not only through
    # calculate_balances, because that function also reuses the production
    # transaction_is_effective filter and would hide a mirrored mistake.
    direct_sum = {category: 0.0 for category in _ORACLE_CATEGORIES}
    for transaction in transactions:
        direct_sum[transaction["category"]] += signed_balance_effect(transaction)
    for category in _ORACLE_CATEGORIES:
        assert direct_sum[category] == oracle_effects[category]
