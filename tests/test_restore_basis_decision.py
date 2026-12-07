"""Restore basis-decision flow for issue #20 (T-DATA-RESTORE-01 decisions)."""

from copy import deepcopy

import pytest

from useorlose.cross_year import manual_ledger
from useorlose.importing import plan_import

YEAR = "leave_years/2026.json"


def _ledger(opening=20, rate=6, start="2026-01-11", periods=26, year=2026):
    ledger = manual_ledger(year, start, 0, {"annual": opening}, pay_periods=periods)
    ledger["annual_leave_accrual_hours"] = rate
    ledger["sick_leave_accrual_hours"] = 4
    return ledger


def _add_tx(ledger, txid, date="2026-03-02", hours=4.0):
    ledger.setdefault("transactions", []).append(
        {
            "id": txid,
            "date": date,
            "category": "annual",
            "direction": "used",
            "hours": hours,
            "description": "",
            "status": "approved",
            "source": "manual",
        }
    )
    return ledger


def _plan(current_ledger, incoming_ledger, **kwargs):
    return plan_import(
        {YEAR: deepcopy(current_ledger)},
        {"schema_version": 1, "leave_years": {"2026": deepcopy(incoming_ledger)}},
        "merge",
        current_identity="current",
        archive_identity="backup",
        **kwargs,
    )


def _basis_pair():
    """Stored year: opening 20, rate 6, one use row. Backup: opening 24, rate 6,
    same dates/pay periods, the same use row plus a new one and its own
    auto_accrual rows."""
    current = _add_tx(_ledger(opening=20), "use-1")
    incoming = _add_tx(_ledger(opening=24), "use-1")
    incoming = _add_tx(incoming, "use-2", date="2026-04-06", hours=8.0)
    incoming.setdefault("transactions", []).append(
        {
            "id": "auto-1",
            "date": "2026-01-24",
            "category": "annual",
            "direction": "earned",
            "hours": 6.0,
            "description": "",
            "status": "approved",
            "source": "auto_accrual",
        }
    )
    return current, incoming


def test_legacy_path_without_decisions_still_blocks():
    current, incoming = _basis_pair()
    plan = _plan(current, incoming)
    assert plan.summary()["status"] == "blocked"
    assert plan.conflicts[0]["code"] == "INCOMPATIBLE_LEDGER_BASIS"
    assert not plan.writes


def test_decision_is_requested_when_no_resolution_given():
    current, incoming = _basis_pair()
    plan = _plan(current, incoming, basis_decisions=True)
    summary = plan.summary()
    assert summary["status"] == "needs_decision"
    decision = plan.decisions[0]
    assert decision["code"] == "INCOMPATIBLE_LEDGER_BASIS"
    assert decision["leave_year"] == 2026
    assert decision["options"] == ["replace", "merge_as_new_data", "skip"]
    assert not plan.writes


def test_replace_writes_the_backup_year_verbatim():
    current, incoming = _basis_pair()
    plan = _plan(current, incoming, basis_decisions=True, basis_resolutions={2026: "replace"})
    summary = plan.summary()
    assert summary["status"] == "ready"
    assert plan.writes[YEAR] == incoming
    change = next(change for change in plan.changes if change["file"] == YEAR)
    assert change["action"] == "replace"


def test_merge_as_new_data_keeps_the_stored_basis():
    current, incoming = _basis_pair()
    plan = _plan(current, incoming, basis_decisions=True, basis_resolutions={2026: "merge_as_new_data"})
    summary = plan.summary()
    assert summary["status"] == "ready"
    merged = plan.writes[YEAR]
    # Stored basis wins: opening stays 20 and the stored rate stays.
    assert merged["starting_balances"]["annual"] == 20
    assert merged["annual_leave_accrual_hours"] == 6
    ids = {tx["id"] for tx in merged["transactions"]}
    assert "use-1" in ids and "use-2" in ids
    # The backup's derived accrual row is not imported.
    assert "auto-1" not in ids


def test_skip_leaves_the_year_and_applies_the_rest():
    current, incoming = _basis_pair()
    current_2027 = _ledger(opening=30, start="2027-01-10", year=2027)
    incoming_2027 = _add_tx(_ledger(opening=30, start="2027-01-10", year=2027), "use-2027", date="2027-02-08")
    plan = plan_import(
        {
            YEAR: deepcopy(current),
            "leave_years/2027.json": deepcopy(current_2027),
        },
        {
            "schema_version": 1,
            "leave_years": {"2026": deepcopy(incoming), "2027": deepcopy(incoming_2027)},
        },
        "merge",
        current_identity="current",
        archive_identity="backup",
        basis_decisions=True,
        basis_resolutions={2026: "skip"},
    )
    summary = plan.summary()
    assert summary["status"] == "ready"
    assert YEAR not in plan.writes
    assert "leave_years/2027.json" in plan.writes
    change = next(change for change in plan.changes if change["file"] == YEAR)
    assert change["action"] == "skip"


@pytest.mark.parametrize(
    "start,periods",
    [("2026-01-04", 26), ("2026-01-11", 27)],
)
def test_merge_not_offered_when_dates_or_schedule_differ(start, periods):
    current = _add_tx(_ledger(opening=20, start="2026-01-11", periods=26), "use-1")
    incoming = _add_tx(_ledger(opening=20, start=start, periods=periods), "use-2")
    plan = _plan(current, incoming, basis_decisions=True)
    assert plan.decisions[0]["options"] == ["replace", "skip"]
    blocked = _plan(current, incoming, basis_decisions=True, basis_resolutions={2026: "merge_as_new_data"})
    assert blocked.summary()["status"] == "blocked"
    assert blocked.conflicts[0]["code"] == "INCOMPATIBLE_LEDGER_BASIS"
    replaced = _plan(current, incoming, basis_decisions=True, basis_resolutions={2026: "replace"})
    assert replaced.summary()["status"] == "ready"


def test_unknown_resolution_blocks():
    current, incoming = _basis_pair()
    plan = _plan(current, incoming, basis_decisions=True, basis_resolutions={2026: "bogus"})
    assert plan.summary()["status"] == "blocked"
    assert plan.conflicts[0]["code"] == "INVALID_BASIS_RESOLUTION"
