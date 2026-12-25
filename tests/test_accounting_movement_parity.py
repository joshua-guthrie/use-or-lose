"""H-8 / ACCT-006: one replay explains report balances and movements.

The movement breakdown must conserve every balance-tracked bank
(``closing = opening + earned + adjustment - used - expired - forfeited
- paid_out``, with the availability-only loss subtracted only from the
available closing), dated days must show losses with zero physical absence,
generated and recorded rows must never double-count the same event, sparse
stores must read the same numbers as seeded ones, and the whole-year totals
must reconcile to every boundary of the same replay.
"""

from __future__ import annotations

import copy
import json
from datetime import date, timedelta
from pathlib import Path

import pytest

from leave_year_support import tx
from useorlose.ledger import (
    MOVEMENT_KINDS,
    calculate_balances,
    credit_boundary_movements,
    resolve_accounting_activity,
)
from useorlose.payperiods import generate_pay_periods
from useorlose.read_api import ReadApiError, dated_balance, day_activity, expirations, pay_period
from useorlose.report_data import ReportRequest, build_report, result_to_dict

FIXTURE = Path(__file__).resolve().parent.parent / "android" / "qa" / "fixtures" / "calendar-2026"
FROZEN_DATE = "2026-01-16"

START = "2026-01-11"
END = "2027-01-09"


def _fixture_files() -> dict:
    return {
        p.relative_to(FIXTURE).as_posix(): json.loads(p.read_text(encoding="utf-8"))
        for p in sorted(FIXTURE.rglob("*.json"))
        if p.suffix == ".json"
    }


def _config() -> dict:
    from useorlose.config import Config

    return Config().model_dump()


def _year(
    *,
    count: int = 26,
    start: str = START,
    transactions: list[dict] | None = None,
    starting_balances: dict | None = None,
    carryover: dict | None = None,
    accrual_rate_changes: list[dict] | None = None,
    annual_rate: float = 0.0,
    sick_rate: float = 0.0,
) -> dict:
    end = (date.fromisoformat(start) + timedelta(days=count * 14 - 1)).isoformat()
    ledger = {
        "schema_version": 1,
        "leave_year": int(start[:4]),
        "leave_year_start": start,
        "leave_year_end": end,
        "pay_period_count": count,
        "pay_periods": generate_pay_periods(date.fromisoformat(start), count),
        "annual_leave_accrual_hours": annual_rate,
        "sick_leave_accrual_hours": sick_rate,
        "starting_balances": {} if starting_balances is None else starting_balances,
        "transactions": [] if transactions is None else transactions,
        "initialization": {"mode": "manual", "method": "manual", "source_leave_year": None},
    }
    if carryover is not None:
        ledger["carryover_from_previous_year"] = carryover
    if accrual_rate_changes is not None:
        ledger["accrual_rate_changes"] = accrual_rate_changes
    return ledger


def _files(ledger: dict, config: dict | None = None) -> dict:
    return {
        "config.json": config or _config(),
        "leave_years/2026.json": ledger,
    }


def _lot(day: str, category: str, hours: float, deadline: str, id_prefix: str) -> dict:
    return {
        "id": f"{day.replace('-', '')}-{id_prefix}",
        "date": day,
        "category": category,
        "direction": "earned",
        "hours": hours,
        "status": "approved",
        "source": "manual",
        "description": "lot",
        "expiration_date": deadline,
        "earned_transaction_id": None,
        "expiration_extended_at": None,
        "expiration_extension_reason": None,
        "expiration_pay_period": None,
        "created_at": f"{day}T00:00:00",
        "updated_at": f"{day}T00:00:00",
    }


def _movements(result: dict, category: str) -> dict:
    entry = result["activity"]["movements"].get(category, {})
    return {key: value for key, value in entry.items() if key != "rows"}


def _conserved(entry: dict) -> float:
    """The bucket identity: opening + earned + adjustment - the losses."""
    return (
        entry.get("opening", 0.0)
        + entry.get("earned", 0.0)
        + entry.get("adjustment", 0.0)
        - entry.get("used", 0.0)
        - entry.get("expired", 0.0)
        - entry.get("forfeited", 0.0)
        - entry.get("paid_out", 0.0)
    )


def _assert_unchanged(files: dict, before: dict) -> None:
    assert files == before


# ---- E08: eight travel hours forfeit once, explaining the closing balance -


@pytest.fixture()
def e08_files() -> dict:
    ledger = _year(transactions=[_lot("2026-01-20", "travel_comp", 8.0, "2026-02-06", "001")])
    return _files(ledger)


def test_e08_balances_and_dated_day(e08_files):
    files = e08_files
    before = copy.deepcopy(files)
    assert (
        dated_balance(files, {"year": 2026, "as_of": "2026-02-06"}, local_date="2026-02-06")["balances"]["travel_comp"]
        == 8.0
    )
    assert (
        dated_balance(files, {"year": 2026, "as_of": "2026-02-07"}, local_date="2026-02-07")["balances"]["travel_comp"]
        == 0.0
    )

    result = day_activity(files, {"year": 2026, "date": "2026-02-07"}, local_date="2026-02-07")
    assert result["has_activity"] is True
    assert result["physical_absence_hours"] == 0.0
    entry = result["activity"]["movements"]["travel_comp"]
    assert entry["forfeited"] == 8.0
    assert entry["used"] == 0.0
    assert entry["opening"] == 8.0
    assert entry["closing"] == 0.0
    assert entry["available_closing"] == 0.0
    assert _conserved(entry) == entry["closing"]
    rows = entry["rows"]
    assert len(rows) == 1
    assert rows[0]["kind"] == "forfeited"
    assert rows[0]["hours"] == -8.0
    assert rows[0]["origin"] == "expiration-engine"
    _assert_unchanged(files, before)


def test_e08_period_opens_8_forfeits_8_closes_0(e08_files):
    files = e08_files
    before = copy.deepcopy(files)
    result = pay_period(files, {"year": 2026, "date": "2026-02-07"}, local_date="2026-02-07")
    entry = _movements(result, "travel_comp")
    assert entry == {
        "earned": 0.0,
        "used": 0.0,
        "expired": 0.0,
        "forfeited": 8.0,
        "paid_out": 0.0,
        "adjustment": 0.0,
        "availability_only": 0.0,
        "opening": 8.0,
        "closing": 0.0,
        "available_closing": 0.0,
        "net": -8.0,
    }
    assert result["opening_balances"]["travel_comp"] == 8.0
    assert result["ending_balances"]["travel_comp"] == 0.0
    # The legacy rollup keeps its own shape; the loss is never "used".
    assert result["activity"]["used"].get("travel_comp", 0.0) == 0.0
    _assert_unchanged(files, before)


def test_e08_expiration_row_shows_status_and_first_ineligible_day(e08_files):
    files = e08_files
    before = copy.deepcopy(files)
    result = expirations(files, {"year": 2026, "as_of": "2026-02-07"}, local_date="2026-02-07")
    row = result["rows"][0]
    assert row["status"] == "forfeited"
    assert row["action"] == "forfeit"
    assert row["first_ineligible_day"] == "2026-02-07"
    assert row["expiration_date"] == "2026-02-06"
    assert row["remaining_hours"] == 0.0
    assert row["available_hours"] == 0.0
    assert row["original_lot_id"] == "20260120-001"
    assert row["origin_leave_year"] == 2026
    assert result["totals"]["expired_or_forfeited_this_leave_year"] == 8.0
    _assert_unchanged(files, before)


def test_e08_stored_disposals_never_double_count(e08_files):
    # A stored FULL disposal (8 h): the generated row must not also appear.
    files = copy.deepcopy(e08_files)
    files["leave_years/2026.json"]["transactions"].append(
        tx("stored-full", "2026-02-07", "travel_comp", "forfeited", 8, earned_transaction_id="20260120-001")
    )
    result = pay_period(files, {"year": 2026, "date": "2026-02-07"}, local_date="2026-02-07")
    entry = _movements(result, "travel_comp")
    assert entry["forfeited"] == 8.0  # never 16
    kinds = [row["kind"] for row in result["activity"]["movements"]["travel_comp"]["rows"]]
    assert kinds == ["forfeited"]
    # The recorded disposition is never labeled as leave taken.
    assert result["activity"]["used"].get("travel_comp", 0.0) == 0.0
    day = day_activity(files, {"year": 2026, "date": "2026-02-07"}, local_date="2026-02-07")
    assert day["activity"]["used"].get("travel_comp", 0.0) == 0.0
    assert day["activity"]["movements"]["travel_comp"]["forfeited"] == 8.0

    # A stored PARTIAL disposal (3 h): the engine generates only the residual
    # 5 h, so the total stays 8 (never 11).
    files = copy.deepcopy(e08_files)
    files["leave_years/2026.json"]["transactions"].append(
        tx("stored-partial", "2026-02-07", "travel_comp", "forfeited", 3, earned_transaction_id="20260120-001")
    )
    result = pay_period(files, {"year": 2026, "date": "2026-02-07"}, local_date="2026-02-07")
    entry = _movements(result, "travel_comp")
    assert entry["forfeited"] == 8.0
    assert result["activity"]["used"].get("travel_comp", 0.0) == 0.0
    rows = result["activity"]["movements"]["travel_comp"]["rows"]
    assert sorted(row["origin"] for row in rows) == ["expiration-engine", "recorded"]
    assert sum(abs(row["hours"]) for row in rows) == 8.0


def test_e08_forecast_basis_on_the_frozen_day(e08_files):
    files = e08_files
    # With the frozen device day, the disposal lies in the future: it carries
    # the declared forecast assumption, never settled payroll.
    result = day_activity(files, {"year": 2026, "date": "2026-02-07"}, local_date=FROZEN_DATE)
    row = result["activity"]["movements"]["travel_comp"]["rows"][0]
    assert row["scheduled"] is True
    assert row["basis"] == "forecast"


# ---- Warn-only: ledger keeps 8, available drops to 0, nothing invented -------


@pytest.fixture()
def warn_files() -> dict:
    ledger = _year(transactions=[_lot("2026-01-20", "comp", 8.0, "2026-02-06", "001")])
    config = _config()
    config["rules"]["comp"]["expiration_action"] = "warn"
    return _files(ledger, config)


def test_warn_only_ledger_8_available_0_without_invented_loss(warn_files):
    files = warn_files
    before = copy.deepcopy(files)
    result = day_activity(files, {"year": 2026, "date": "2026-02-07"}, local_date="2026-02-07")
    entry = result["activity"]["movements"]["comp"]
    assert entry["forfeited"] == 0.0
    assert entry["expired"] == 0.0
    assert entry["paid_out"] == 0.0
    assert entry["availability_only"] == 8.0
    assert entry["opening"] == 8.0
    assert entry["closing"] == 8.0  # the ledger bank still holds the hours
    assert entry["available_closing"] == 0.0  # availability is gone
    assert _conserved(entry) == entry["closing"]
    assert entry["available_closing"] == entry["closing"] - entry["availability_only"]
    # The displayed balance agrees with the availability-reduced close.
    assert (
        dated_balance(files, {"year": 2026, "as_of": "2026-02-07"}, local_date="2026-02-07")["balances"]["comp"] == 0.0
    )
    _assert_unchanged(files, before)


def test_warn_only_balance_stays_8_before_the_deadline(warn_files):
    files = warn_files
    result = dated_balance(files, {"year": 2026, "as_of": "2026-02-06"}, local_date="2026-02-06")
    assert result["balances"]["comp"] == 8.0


def test_linked_forced_decrease_matches_the_canonical_balance():
    """R4 1: a linked forced decrease on the expired warn lot counts as a
    lot disposal - the report must show the canonical 6, never 2."""
    ledger = _year(
        annual_rate=0.0,
        sick_rate=0.0,
        transactions=[
            _lot("2026-03-10", "comp", 8.0, "2026-03-27", "002"),
            _lot("2026-04-15", "comp", 6.0, "2027-03-27", "003"),
            tx("comp-force", "2026-04-20", "comp", "forced_decrease", 4, earned_transaction_id="20260310-002"),
        ],
    )
    config = _config()
    config["rules"]["comp"]["expiration_action"] = "warn"
    files = {"config.json": config, "leave_years/2026.json": ledger}
    before = copy.deepcopy(files)

    from useorlose.ledger import calculate_balances, ensure_automatic_accruals

    prepared = copy.deepcopy(ledger)
    prepared["snapshot_rules"] = config
    ensure_automatic_accruals(prepared, "2027-01-09")
    assert calculate_balances(prepared, until_date="2027-01-09")["comp"] == pytest.approx(6.0)

    report = build_report(files, ReportRequest(family="pay_period", year=2026), local_date=FROZEN_DATE)
    assert report.totals["balance"]["comp"] == pytest.approx(6.0)
    assert report.totals["availability_only"]["comp"] == pytest.approx(8.0)
    day = day_activity(files, {"year": 2026, "date": "2026-04-20"}, local_date="2026-04-20")
    assert day["activity"]["movements"]["comp"]["available_closing"] == pytest.approx(6.0)
    _assert_unchanged(files, before)


def test_ppl_windows_render_only_within_grant_bounds_and_overlap_never_double_counts():
    """R4 2: PPL never appears before its grant date, and overlapping
    windows provide the minimum remaining allowance (472), never a sum
    (944)."""
    ledger = _year(
        annual_rate=0.0,
        sick_rate=0.0,
        transactions=[
            tx("g1", "2026-09-01", "ppl", "earned", 480, scheduled_weekly_hours=40.0),
            tx("g2", "2026-10-01", "ppl", "earned", 480, scheduled_weekly_hours=40.0),
            tx("u1", "2026-10-05", "ppl", "used", 8, scheduled_weekly_hours=40.0),
        ],
    )
    files = _files(ledger)
    before = copy.deepcopy(files)

    report = build_report(files, ReportRequest(family="pay_period", year=2026), local_date=FROZEN_DATE)
    # Before the September 1 grant the bank is empty, not 480.
    august = next(p for p in report.periods if p["start_date"] <= "2026-08-01" <= p["end_date"])
    assert august["balance"]["ppl"] == 0.0
    assert august["earned"]["ppl"] == 0.0
    assert august["used"]["ppl"] == 0.0
    # Overlapping windows: 472 available, never 944.
    assert report.totals["balance"]["ppl"] == pytest.approx(472.0)
    assert report.totals["earned"]["ppl"] == pytest.approx(960.0)
    assert report.totals["used"]["ppl"] == pytest.approx(8.0)

    period = pay_period(files, {"year": 2026, "date": "2026-10-05"}, local_date="2026-10-05")
    assert period["ending_balances"]["ppl"] == pytest.approx(472.0)
    windows = period["activity"]["movements"]["ppl"]["windows"]
    assert len(windows) == 2  # both grants, each within its own bounds
    assert all(w["earned_date"] >= "2026-09-01" for w in windows)
    _assert_unchanged(files, before)


def test_unknown_ppl_balance_is_unknown_not_zero():
    """R4 3: an unknown PPL capacity renders as null, never 0."""
    from test_parental_details_parity import e06_files

    files = e06_files()
    source = files["leave_years/2026.json"]
    source["transactions"] = [
        row for row in source["transactions"] if row["category"] != "ppl" or row["direction"] == "earned"
    ]
    for row in source["transactions"]:
        if row["id"] == "ppl-grant":
            row["void"] = True
    before = copy.deepcopy(files)
    period = pay_period(files, {"year": 2027, "date": "2027-01-11"}, local_date="2027-01-11")
    assert period["parental"]["ppl_available_hours"] is None
    assert period["ending_balances"]["ppl"] is None
    report = build_report(files, ReportRequest(family="pay_period", year=2027), local_date="2027-01-11")
    assert "ppl" in report.categories  # unknown is visible, not zero-dropped
    assert report.totals["balance"]["ppl"] is None
    assert all(period_row["balance"]["ppl"] is None for period_row in report.periods)
    # R5 1a: the chart renders BLANK points for the unknown PPL balance,
    # never zero.
    chart = build_report(
        files, ReportRequest(family="balance", year=2027, category="ppl", cutoff="2027-01-11"), local_date="2027-01-11"
    )
    assert chart.points
    assert all(formatted == "" for _, formatted in chart.points)
    # R6: the shared PNG renderer must skip blank points instead of crashing
    # on Decimal("") - the unknown bank's points are absent from the output.
    from useorlose.render import render_png, render_png_hit_regions
    from useorlose.report_data import result_payload

    png = render_png(result_payload(chart, profile="balance-1610"))
    assert png.startswith(b"\x89PNG")
    assert render_png_hit_regions(result_payload(chart, profile="balance-1610")) == []
    _assert_unchanged(files, before)


def test_partial_payout_expiry_totals_show_the_full_disposition_split():
    """R4 4: a 4 h payout on a warn-only lot must not hide the remaining 4 h
    availability residue from the expiry totals."""
    ledger = _year(
        annual_rate=0.0,
        sick_rate=0.0,
        transactions=[
            _lot("2026-03-10", "comp", 8.0, "2026-03-27", "002"),
            tx("comp-payout", "2026-04-10", "comp", "paid_out", 4, earned_transaction_id="20260310-002"),
        ],
    )
    config = _config()
    config["rules"]["comp"]["expiration_action"] = "warn"
    files = {"config.json": config, "leave_years/2026.json": ledger}
    before = copy.deepcopy(files)
    result = expirations(files, {"year": 2026, "as_of": "2026-04-11"}, local_date="2026-04-11")
    row = result["rows"][0]
    assert row["status"] == "paid_out"
    assert row["remaining_hours"] == pytest.approx(4.0)
    assert row["available_hours"] == 0.0
    totals = result["totals"]
    assert totals["paid_out_this_leave_year"] == pytest.approx(4.0)
    assert totals["unavailable_residue_hours"] == pytest.approx(4.0)
    _assert_unchanged(files, before)

    # R5 2: BEFORE the deadline the same partial payout must not shrink the
    # upcoming-expiry totals - the full picture stays 8 (4 paid + 4 still
    # available).
    ledger_pre = _year(
        annual_rate=0.0,
        sick_rate=0.0,
        transactions=[
            _lot("2026-03-10", "comp", 8.0, "2026-03-27", "002"),
            tx("comp-payout", "2026-03-20", "comp", "paid_out", 4, earned_transaction_id="20260310-002"),
        ],
    )
    files_pre = {"config.json": config, "leave_years/2026.json": ledger_pre}
    before_pre = copy.deepcopy(files_pre)
    pre = expirations(files_pre, {"year": 2026, "as_of": "2026-03-25"}, local_date="2026-03-25")
    row_pre = pre["rows"][0]
    assert row_pre["status"] == "active"
    assert row_pre["remaining_hours"] == pytest.approx(4.0)
    assert row_pre["paid_out_hours"] == pytest.approx(4.0)
    assert pre["totals"]["hours_expiring_within_pay_periods"]["1"] == pytest.approx(8.0)
    assert pre["totals"]["hours_expiring_within_pay_periods"]["12"] == pytest.approx(8.0)
    assert pre["totals"]["paid_out_this_leave_year"] == pytest.approx(4.0)
    assert pre["totals"]["unavailable_residue_hours"] == pytest.approx(0.0)
    _assert_unchanged(files_pre, before_pre)


def test_opening_only_loss_bank_stays_visible():
    """R4 7: a bank whose only in-year movement is the forfeiture of its
    carried opening hours stays in the export."""
    ledger = _year(
        annual_rate=0.0,
        sick_rate=0.0,
        carryover={"travel_comp": 8.0},
        transactions=[
            tx("carried", "2026-01-11", "travel_comp", "earned", 8, carryover_generated=True),
            tx("lost", "2026-01-14", "travel_comp", "forfeited", 8, earned_transaction_id="carried"),
        ],
    )
    files = _files(ledger)
    before = copy.deepcopy(files)
    report = build_report(files, ReportRequest(family="pay_period", year=2026), local_date=FROZEN_DATE)
    assert "travel_comp" in report.categories
    assert report.carryover["travel_comp"] == 8.0
    assert report.totals["earned"]["travel_comp"] == 0.0  # the opening is never earned
    assert report.totals["forfeited"]["travel_comp"] == 8.0
    assert report.totals["balance"]["travel_comp"] == 0.0
    _assert_unchanged(files, before)


def test_fresh_lot_plus_post_deadline_payout_matches_the_canonical_balance():
    """R3: a fresh 6 h comp lot added beside an expired warn lot whose hours
    a later payout consumed - the report must show the canonical balance
    (6), never a double-subtracted 2."""
    ledger = _year(
        annual_rate=0.0,
        sick_rate=0.0,
        transactions=[
            _lot("2026-03-10", "comp", 8.0, "2026-03-27", "002"),
            _lot("2026-04-15", "comp", 6.0, "2027-03-27", "003"),
            tx("comp-payout", "2026-04-20", "comp", "paid_out", 4, earned_transaction_id="20260310-002"),
        ],
    )
    config = _config()
    config["rules"]["comp"]["expiration_action"] = "warn"
    files = {"config.json": config, "leave_years/2026.json": ledger}
    before = copy.deepcopy(files)

    from useorlose.ledger import calculate_balances, ensure_automatic_accruals

    prepared = copy.deepcopy(ledger)
    prepared["snapshot_rules"] = config
    ensure_automatic_accruals(prepared, "2027-01-09")
    assert calculate_balances(prepared, until_date="2027-01-09")["comp"] == pytest.approx(6.0)

    report = build_report(files, ReportRequest(family="pay_period", year=2026), local_date=FROZEN_DATE)
    assert report.totals["balance"]["comp"] == pytest.approx(6.0)
    # The loss itself persists at its deadline-time amount.
    assert report.totals["availability_only"]["comp"] == pytest.approx(8.0)
    assert report.totals["paid_out"]["comp"] == pytest.approx(4.0)

    # The dated day of the payout: ledger drops to 10, availability stays 6.
    day = day_activity(files, {"year": 2026, "date": "2026-04-20"}, local_date="2026-04-20")
    entry = day["activity"]["movements"]["comp"]
    assert entry["opening"] == pytest.approx(14.0)
    assert entry["closing"] == pytest.approx(10.0)
    assert entry["available_closing"] == pytest.approx(6.0)
    _assert_unchanged(files, before)


def test_stored_forfeiture_status_is_forfeited_not_used():
    """R3 4a: the expiration list shows the recorded disposition's own
    category - a stored forfeiture is never labeled used."""
    ledger = _year(transactions=[_lot("2026-01-20", "travel_comp", 8.0, "2026-02-06", "001")])
    ledger["transactions"].append(
        tx("stored-full", "2026-02-07", "travel_comp", "forfeited", 8, earned_transaction_id="20260120-001")
    )
    files = _files(ledger)
    before = copy.deepcopy(files)
    result = expirations(files, {"year": 2026, "as_of": "2026-02-07"}, local_date="2026-02-07")
    row = result["rows"][0]
    assert row["status"] == "forfeited"
    assert row["action"] == "forfeit"
    assert row["remaining_hours"] == 0.0
    _assert_unchanged(files, before)


def test_one_replay_sync_budget_for_the_e06_report():
    """R3 1: the E06 year report runs exactly ONE expiration synchronization
    inside resolve_accounting_activity plus the ONE parental report the route
    requires; ancestry resolution synchronizes ZERO times."""
    import useorlose.expirations as expirations_module
    from test_parental_details_parity import e06_files

    files = e06_files()  # fixture construction runs before the count starts
    before = copy.deepcopy(files)

    counts: dict[str, int] = {"ancestry": 0, "stream": 0, "parental": 0}
    original = expirations_module.synchronize_expirations

    def counting(*args, **kwargs):
        import traceback

        frames = [frame.name for frame in traceback.extract_stack()]
        if any(name == "resolve_accounting_activity" for name in frames):
            counts["stream"] += 1
        elif any(name == "resolve_snapshot_from" for name in frames):
            counts["ancestry"] += 1
        elif any(name in {"parental_report", "ppl_windows"} for name in frames):
            counts["parental"] += 1
        return original(*args, **kwargs)

    expirations_module.synchronize_expirations = counting
    try:
        report = build_report(files, ReportRequest(family="pay_period", year=2027), local_date="2027-01-10")
    finally:
        expirations_module.synchronize_expirations = original
    assert counts["stream"] == 1, counts
    assert counts["ancestry"] == 0, counts
    # One parental report: its own three internal invocations.
    assert counts["parental"] == 3, counts
    assert len(report.periods) == 26
    _assert_unchanged(files, before)


def test_bank_whose_only_event_is_a_first_period_forfeiture_stays_visible():
    """R3 5b: a leave type whose only movement is a first-period forfeiture
    must not disappear from the exported report."""
    ledger = _year(
        annual_rate=0.0,
        sick_rate=0.0,
        transactions=[_lot("2026-01-11", "travel_comp", 8.0, "2026-01-13", "001")],
    )
    files = _files(ledger)
    before = copy.deepcopy(files)
    report = build_report(files, ReportRequest(family="pay_period", year=2026), local_date=FROZEN_DATE)
    assert "travel_comp" in report.categories
    assert report.totals["forfeited"]["travel_comp"] == 8.0
    assert report.totals["balance"]["travel_comp"] == 0.0
    _assert_unchanged(files, before)


def test_balance_chart_line_breaks_at_unknown_periods():
    """R7: a MIXED chart series (known points around unknown periods) draws
    each known run as its own segment - the line breaks at the unknown
    stretch, and the unknown periods contribute no diamond or hit region."""
    from decimal import Decimal as _Decimal

    from useorlose.render import render_png, render_png_hit_regions
    from useorlose.render.layouts.balance import _known_runs
    from useorlose.report_data import result_payload, result_to_dict

    # White-box: contiguous known runs break at blank points.
    mixed = [("2026-01-24", "92.00"), ("2026-02-07", "98.00"), ("2026-02-21", ""), ("2026-03-07", "104.00")]
    runs = _known_runs([(date_text, _Decimal(value) if value else None) for date_text, value in mixed])
    assert runs == [[(0, "2026-01-24"), (1, "2026-02-07")], [(3, "2026-03-07")]]

    # Render path: blank out a six-period stretch in the middle of the C
    # annual chart and assert the segments/regions on both sides with none
    # inside the gap.
    files = _fixture_files()
    chart = build_report(
        files, ReportRequest(family="balance", year=2026, category="annual", cutoff=FROZEN_DATE), local_date=FROZEN_DATE
    )
    payload = result_to_dict(chart)
    points = list(payload["points"])
    gap_start, gap_end = 10, 15  # periods 11..16 unknown
    for index in range(gap_start, gap_end + 1):
        points[index] = (points[index][0], "")
    payload["points"] = points

    png = render_png({**result_payload(chart, profile="balance-1610"), "result": payload})
    assert png.startswith(b"\x89PNG")
    regions = render_png_hit_regions({**result_payload(chart, profile="balance-1610"), "result": payload})
    region_dates = {region["key"].removeprefix("period_end=") for region in regions}
    known_dates = {date_text for date_text, value in points if value != ""}
    assert region_dates == known_dates  # every known period, no unknown period
    assert len(regions) == len(points) - (gap_end - gap_start + 1)
    # Both sides of the gap render: the period before it and after it.
    assert points[gap_start - 1][0] in region_dates
    assert points[gap_end + 1][0] in region_dates
    assert not any(
        region["key"].removeprefix("period_end=") in {points[i][0] for i in range(gap_start, gap_end + 1)}
        for region in regions
    )


def test_quiet_day_with_ppl_windows_is_not_active():
    """R3: a day with no events stays inactive even when PPL windows exist."""
    from test_parental_details_parity import e06_files

    files = e06_files()
    before = copy.deepcopy(files)
    result = day_activity(files, {"year": 2027, "date": "2027-03-01"}, local_date="2027-03-01")
    assert result["has_activity"] is False
    assert result["activity"]["movements"] == {}
    _assert_unchanged(files, before)


# ---- Overtime comp payout: 24 + 8 paid out -> 16 with used = 0 ---------------


def test_overtime_comp_payout_is_not_use():
    ledger = _year(
        transactions=[
            tx("comp-earn", "2026-03-10", "comp", "earned", 24),
            tx("comp-payout", "2026-04-05", "comp", "paid_out", 8),
        ]
    )
    files = _files(ledger)
    before = copy.deepcopy(files)
    result = pay_period(files, {"year": 2026, "date": "2026-04-05"}, local_date="2026-04-05")
    entry = _movements(result, "comp")
    assert entry["paid_out"] == 8.0
    assert entry["used"] == 0.0
    assert entry["closing"] == 16.0
    assert entry["available_closing"] == 16.0
    assert result["ending_balances"]["comp"] == 16.0
    assert _conserved(entry) == entry["closing"]
    _assert_unchanged(files, before)


# ---- Credit cap (D2): the derived reduction appears once per boundary ------


def test_credit_cap_movement_explains_the_boundary_drop():
    ledger = _year(
        transactions=[tx("credit-earn", "2026-01-23", "credit", "earned", 30)],
    )
    files = _files(ledger)
    before = copy.deepcopy(files)
    assert (
        dated_balance(files, {"year": 2026, "as_of": "2026-01-24"}, local_date="2026-01-24")["balances"]["credit"]
        == 30.0
    )
    result = day_activity(files, {"year": 2026, "date": "2026-01-25"}, local_date="2026-01-25")
    entry = result["activity"]["movements"]["credit"]
    assert entry["forfeited"] == 6.0
    assert entry["used"] == 0.0
    assert entry["opening"] == 30.0
    assert entry["closing"] == 24.0
    assert entry["available_closing"] == 24.0
    assert _conserved(entry) == entry["closing"]
    row = entry["rows"][0]
    assert row["kind"] == "forfeited"
    assert row["origin"] == "credit-cap"
    assert row["boundary"] if "boundary" in row else True  # deterministic origin carried on the event
    # The reduction does not repeat at the next boundary.
    movements, status = credit_boundary_movements(files["leave_years/2026.json"], config=files["config.json"])
    reductions = [m for m in movements if m["reduction"] > 0]
    assert len(reductions) == 1
    assert reductions[0]["reduction"] == 6.0
    # The final leave-year boundary conveys its excess via the carryover:
    # its in-year reduction is zero (single entry, never a second loss).
    assert movements[-1]["conveyed_by_carryover"] is True
    assert movements[-1]["reduction"] == 0.0
    _assert_unchanged(files, before)


# ---- E14: the sparse annual year reads 182 everywhere -----------------------


def _e14_sparse_files() -> dict:
    """The E01 anniversary year with NO stored automatic accrual rows: the
    6 h tier runs through the July 12 rate change, then 8 h (13x6 + 13x8)."""
    ledger = _year(
        annual_rate=6.0,
        sick_rate=0.0,
        accrual_rate_changes=[{"category": "annual", "effective_date": "2026-07-12", "hours_per_pay_period": 8.0}],
    )
    config = _config()
    config["defaults"]["sick_leave_accrual_hours"] = 0
    return _files(ledger, config)


def test_sparse_annual_reads_182_on_chart_report_and_balance():
    sparse = _e14_sparse_files()
    # Seeded control: the same ledger with the automatic rows materialized.
    seeded = copy.deepcopy(sparse)
    from useorlose.ledger import ensure_automatic_accruals

    assert ensure_automatic_accruals(seeded["leave_years/2026.json"], END) > 0

    for files in (sparse, seeded):
        before = copy.deepcopy(files)
        chart = build_report(
            files,
            ReportRequest(family="balance", year=2026, category="annual", cutoff=FROZEN_DATE),
            local_date=FROZEN_DATE,
        )
        points = dict(chart.points)
        assert points["2027-01-09"] == "182.00"
        report = build_report(files, ReportRequest(family="pay_period", year=2026), local_date=FROZEN_DATE)
        assert report.totals["earned"]["annual"] == 182.0
        assert report.totals["balance"]["annual"] == 182.0
        assert report.totals["balance"]["sick"] == 0.0
        period = pay_period(files, {"year": 2026, "date": END}, local_date=FROZEN_DATE)
        entry = _movements(period, "annual")
        assert entry["opening"] == 174.0  # 182 - 8 for the final period
        assert entry["earned"] == 8.0
        assert entry["closing"] == 182.0
        assert entry["available_closing"] == 182.0
        assert period["ending_balances"]["annual"] == 182.0
        _assert_unchanged(files, before)

    # Seeded and sparse produce the identical typed report result.
    seeded_result = result_to_dict(
        build_report(seeded, ReportRequest(family="pay_period", year=2026), local_date=FROZEN_DATE)
    )
    sparse_result = result_to_dict(
        build_report(sparse, ReportRequest(family="pay_period", year=2026), local_date=FROZEN_DATE)
    )
    assert sparse_result == seeded_result


def test_seeded_and_sparse_c_fixture_agree():
    """The pinned Calendar fixture reads the same when its stored automatic
    accrual rows are removed: due accruals come from the replay, never from a
    raw pass over the (now sparse) ledger."""
    seeded = _fixture_files()
    sparse = copy.deepcopy(seeded)
    sparse["leave_years/2026.json"]["transactions"] = [
        row for row in sparse["leave_years/2026.json"]["transactions"] if row.get("source") != "auto_accrual"
    ]
    for files in (seeded, sparse):
        report = build_report(files, ReportRequest(family="pay_period", year=2026), local_date=FROZEN_DATE)
        assert report.totals["earned"]["annual"] == 156.0
        assert report.totals["balance"]["annual"] == 239.0
        assert report.totals["balance"]["sick"] == 124.0
        chart = build_report(
            files,
            ReportRequest(family="balance", year=2026, category="annual", cutoff=FROZEN_DATE),
            local_date=FROZEN_DATE,
        )
        assert dict(chart.points)["2027-01-09"] == "239.00"


def test_standard_profile_sparse_reads_the_ten_hour_final_period_once():
    """D1 + E14 together: a sparse standard-profile copy reads 160 earned /
    243 closing, exactly like the seeded store - the ten-hour credit appears
    once in the movement stream."""
    base = _fixture_files()
    base["config.json"]["rules"]["annual"]["standard_schedule_from_leave_year"] = 2026
    sparse = copy.deepcopy(base)
    sparse["leave_years/2026.json"]["transactions"] = [
        row for row in sparse["leave_years/2026.json"]["transactions"] if row.get("source") != "auto_accrual"
    ]
    for files in (base, sparse):
        report = build_report(files, ReportRequest(family="pay_period", year=2026), local_date=FROZEN_DATE)
        assert report.totals["earned"]["annual"] == 160.0
        assert report.totals["balance"]["annual"] == 243.0
        period = pay_period(files, {"year": 2026, "date": END}, local_date=FROZEN_DATE)
        entry = _movements(period, "annual")
        assert entry["earned"] == 10.0
        assert entry["closing"] == 243.0
        rows = period["activity"]["movements"]["annual"]["rows"]
        ten_rows = [row for row in rows if row["kind"] == "earned" and row["hours"] == 10.0]
        assert len(ten_rows) == 1  # no bonus from reading twice


# ---- The conservation identity holds on every boundary of a 27-period year --


def _seamed_year() -> dict:
    """A 27-period year with a counted seam: one accrual per period, one
    travel forfeiture, one warn-only comp with a payout dated AFTER its
    deadline, one credit-cap reduction and assorted annual uses."""
    count = 27
    transactions = [
        _lot("2026-01-20", "travel_comp", 8.0, "2026-02-06", "001"),
        _lot("2026-03-10", "comp", 8.0, "2026-03-27", "002"),
        tx("credit-earn", "2026-01-23", "credit", "earned", 30),
        # The payout lands after the comp deadline: the availability-only
        # loss dated on the first ineligible day must persist unchanged.
        tx("comp-payout", "2026-04-10", "comp", "paid_out", 4, earned_transaction_id="20260310-002"),
        tx("annual-adj", "2026-06-10", "annual", "adjusted", 4),
        tx("annual-use-1", "2026-07-01", "annual", "used", 6),
        tx("annual-use-2", "2026-10-05", "annual", "used", 10),
        tx("annual-force", "2026-11-03", "annual", "forced_decrease", 2),
    ]
    config = _config()
    config["rules"]["comp"]["expiration_action"] = "warn"
    return {
        "ledger": _year(
            count=count,
            annual_rate=6.0,
            sick_rate=4.0,
            starting_balances={"annual": 40.0},
            transactions=transactions,
        ),
        "config": config,
    }


def test_conservation_identity_reconciles_every_boundary_of_a_27_period_year():
    seamed = _seamed_year()
    files = _files(seamed["ledger"], seamed["config"])
    before = copy.deepcopy(files)

    from useorlose.ledger import ensure_automatic_accruals

    # The real 27-period year: PP1 starts Jan 11 2026 and PP27 runs
    # Jan 10 through Jan 23, 2027 (Jan 9 is the END of PP26).
    year_end = (date.fromisoformat(START) + timedelta(days=27 * 14 - 1)).isoformat()
    assert year_end == "2027-01-23"
    prepared = copy.deepcopy(files["leave_years/2026.json"])
    prepared["snapshot_rules"] = seamed["config"]
    ensure_automatic_accruals(prepared, year_end)

    # ONE replay for the whole 27-period horizon: every assertion below
    # slices this same stream.
    activity = resolve_accounting_activity(
        prepared,
        horizon=date.fromisoformat(year_end),
        config=files["config.json"],
        today=date.fromisoformat(FROZEN_DATE),
    )
    assert activity["status"] == "ok"

    # A counted seam: the forfeiture, the availability loss, the cap
    # reduction and the payout each appear exactly once in the stream, and
    # the availability loss keeps its full deadline-time amount even though
    # a later payout row follows it.
    forfeitures = [e for e in activity["events"] if e["kind"] == "forfeited"]
    availability = [e for e in activity["events"] if e["kind"] == "availability_only"]
    payouts = [e for e in activity["events"] if e["kind"] == "paid_out"]
    assert len(forfeitures) == 2  # travel + credit-cap
    assert len(availability) == 1
    assert availability[0]["hours"] == -8.0  # the later payout never erases it
    assert len(payouts) == 1

    # Every day of the whole year - including every day row of the 27th
    # period - conserves its banks and agrees with the displayed balance.
    start_date = date.fromisoformat(START)
    end_date = date.fromisoformat(year_end)
    checked_days: list[tuple[str, str]] = []

    def availability_reduction(day: str, category: str) -> float:
        """The stream's own per-boundary availability reduction (the same
        model the walk uses): each expired warn lot contributes its
        remaining hours at the boundary, so a later payout lowers the
        ledger without re-adding the lost hours."""
        total = 0.0
        for lot in activity["availability_lots"]:
            if lot["category"] != category or lot["first_ineligible"] > day:
                continue
            disposed = sum(
                event["hours"]
                for event in activity["events"]
                if event.get("lot_id") == lot["lot_id"]
                and event.get("direction") in {"used", "expired", "forfeited", "paid_out", "forced_decrease"}
                and event["date"] <= day
            )
            total += max(0.0, lot["hours"] + disposed)
        return total

    current = start_date
    while current <= end_date:
        result = day_activity(
            files,
            {"year": 2026, "date": current.isoformat()},
            local_date=current.isoformat(),
        )
        balances = calculate_balances(
            prepared,
            until_date=current.isoformat(),
        )
        for category, entry in result["activity"]["movements"].items():
            if entry.get("tracking") or "windows" in entry:
                continue
            assert _conserved(entry) == pytest.approx(entry["closing"]), (current, category)
            # The availability reduction subtracts only from the available
            # closing, per expired lot, exactly like calculate_balances.
            assert entry["available_closing"] == pytest.approx(
                entry["closing"] - availability_reduction(current.isoformat(), category)
            ), (current, category)
            assert entry["net"] == pytest.approx(entry["closing"] - entry["opening"]), (current, category)
            # The availability-reduced close is the displayed balance.
            assert entry["available_closing"] == pytest.approx(balances.get(category, 0.0)), (current, category)
            checked_days.append((current.isoformat(), category))
        current += timedelta(days=1)
    assert checked_days
    # The first movement day opens the walk; the last one is the final
    # period's closing day, so the seam runs through every period including
    # the 27th.
    assert checked_days[0][0] == "2026-01-20"  # the travel lot's earning day
    assert checked_days[-1][0] == year_end  # the PP27 closing day
    pp27_days = {day for day, _ in checked_days if "2027-01-10" <= day <= "2027-01-23"}
    assert pp27_days  # the REAL PP27 day rows are covered
    assert len({day for day, _ in checked_days}) >= 27  # at least one day per period

    # R4 6: the FULL 378-date ordinary-bank parity against the one stream:
    # for every day of the 27-period year and every ordinary (non-parental)
    # bank, the walk's availability-reduced close equals calculate_balances.
    from useorlose.categories import CATEGORY_POLICIES
    from useorlose.ledger import _movements_for_range as _slice

    ordinary_banks = [
        category
        for category, policy in CATEGORY_POLICIES.items()
        if policy.mode in {"balance_carryover", "lot_carryover"} and category != "ppl"
    ]
    parity_dates = 0
    current = date.fromisoformat(START)
    while current <= date.fromisoformat(year_end):
        day_text = current.isoformat()
        slice_result = _slice(activity, day_text, day_text, include_rows=False)
        balances = calculate_balances(prepared, until_date=day_text)
        for category in ordinary_banks:
            assert slice_result["closing_balances"][category] == pytest.approx(balances.get(category, 0.0)), (
                day_text,
                category,
            )
            parity_dates += 1
        current += timedelta(days=1)
    assert parity_dates == 378 * len(ordinary_banks)  # 27 periods x 14 days

    # The 27-period report with day rows: one replay feeds the period row
    # and every day row, through the final period.
    result = pay_period(files, {"year": 2026, "date": year_end, "daily": True}, local_date=FROZEN_DATE)
    # The final period's own row carries its final-period accrual.
    assert result["activity"]["movements"]["annual"]["earned"] == 6.0
    daily_rows = result["daily_activity"]
    assert daily_rows is not None and len(daily_rows) == 14  # every day row of PP27
    assert daily_rows[0]["date"] == "2027-01-10" and daily_rows[-1]["date"] == "2027-01-23"
    for row in daily_rows:
        for category, entry in row["movements"].items():
            if entry.get("tracking") or "windows" in entry:
                continue
            assert _conserved(entry) == pytest.approx(entry["closing"]), (row["date"], category)
            assert entry["available_closing"] == pytest.approx(
                entry["closing"] - availability_reduction(row["date"], category)
            ), (row["date"], category)

    # The whole-year totals reconcile to the final point for every bank.
    report = build_report(files, ReportRequest(family="pay_period", year=2026), local_date=FROZEN_DATE)
    totals = report.totals
    carryover = report.carryover
    assert len(report.periods) == 27
    assert report.periods[-1]["start_date"] == "2027-01-10"
    assert report.periods[-1]["end_date"] == "2027-01-23"
    for category in report.categories:
        ledger_total = (
            carryover[category]
            + totals["earned"][category]
            + totals["adjustment"][category]
            - totals["used"][category]
            - totals["expired"][category]
            - totals["forfeited"][category]
            - totals["paid_out"][category]
        )
        # The balance column is the availability-reduced close: the ledger
        # total minus the per-lot reduction at the final boundary.
        assert totals["balance"][category] == pytest.approx(
            ledger_total - availability_reduction(year_end, category)
        ), category
    # The full-horizon availability loss persists in the report totals even
    # though the later payout consumed part of the lot.
    assert totals["availability_only"]["comp"] == pytest.approx(8.0)
    assert totals["paid_out"]["comp"] == pytest.approx(4.0)
    assert totals["balance"]["comp"] == pytest.approx(0.0)

    _assert_unchanged(files, before)


# ---- Historical vs scheduled splits and declared assumptions -----------------


def test_historical_and_scheduled_splits_carry_their_basis():
    ledger = _year(
        annual_rate=6.0,
        transactions=[
            tx("annual-use-past", "2026-01-15", "annual", "used", 4),
            tx("annual-use-planned", "2026-12-30", "annual", "used", 8, status="planned"),
        ],
    )
    files = _files(ledger)
    before = copy.deepcopy(files)

    past = day_activity(files, {"year": 2026, "date": "2026-01-15"}, local_date="2026-01-16")
    assert past["activity"]["movements"]["annual"]["rows"][0]["basis"] is None
    assert past["activity"]["movements"]["annual"]["rows"][0]["scheduled"] is False

    planned = day_activity(files, {"year": 2026, "date": "2026-12-30"}, local_date=FROZEN_DATE)
    row = planned["activity"]["movements"]["annual"]["rows"][0]
    assert row["basis"] == "scheduled"
    assert row["scheduled"] is True
    assert row["status"] == "planned"

    # The generated accrual dated after today is a forecast assumption.
    period = pay_period(files, {"year": 2026, "date": "2027-01-09"}, local_date=FROZEN_DATE)
    accrual_rows = [row for row in period["activity"]["movements"]["annual"]["rows"] if row["origin"] == "accrual"]
    assert accrual_rows and all(row["basis"] == "forecast" for row in accrual_rows)
    _assert_unchanged(files, before)


# ---- FMLA is never derived from the legacy rollup ---------------------------


def test_fmla_movements_come_only_from_effective_used_rows():
    from test_parental_details_parity import e06_config, e06_year_2026

    ledger = e06_year_2026()
    files = {"config.json": e06_config(), "leave_years/2026.json": ledger}
    before = copy.deepcopy(files)

    # A genuine PPL use day: the legacy rollup still folds PPL into FMLA
    # (documented compatibility view), but the movement breakdown must not.
    result = day_activity(files, {"year": 2026, "date": "2026-10-05"}, local_date="2026-10-05")
    assert result["activity"]["used"]["fmla"] == pytest.approx(8.0)  # legacy shape
    assert "fmla" not in result["activity"]["movements"]

    # An explicit FMLA row is tracking: present with used hours, never a bank.
    ledger["transactions"].append(tx("fmla-explicit", "2026-10-06", "fmla", "used", 8))
    before = copy.deepcopy(files)
    result = day_activity(files, {"year": 2026, "date": "2026-10-06"}, local_date="2026-10-06")
    fmla = result["activity"]["movements"]["fmla"]
    assert fmla["tracking"] is True
    assert fmla["used"] == pytest.approx(8.0)
    _assert_unchanged(files, before)


def test_ppl_windows_are_reported_separately_not_summed():
    from test_parental_details_parity import e06_config, e06_year_2026

    ledger = e06_year_2026()
    files = {"config.json": e06_config(), "leave_years/2026.json": ledger}
    before = copy.deepcopy(files)
    result = pay_period(files, {"year": 2026, "date": "2026-09-01"}, local_date="2026-09-01")
    ppl = result["activity"]["movements"].get("ppl", {})
    assert ppl.get("tracking") is False
    windows = ppl.get("windows", [])
    assert len(windows) == 1
    window = windows[0]
    assert window["earned"] == pytest.approx(480.0)
    assert window["source_leave_year"] == 2026
    assert window["transaction_id"] == "ppl-grant"
    _assert_unchanged(files, before)


def test_ppl_expiry_drops_availability_without_new_fmla():
    """E06: the 464 unused hours drop from availability on the first
    ineligible day with zero new FMLA and zero physical absence."""
    from test_parental_details_parity import e06_files

    files = e06_files()
    before = copy.deepcopy(files)
    result = day_activity(files, {"year": 2027, "date": "2027-09-01"}, local_date="2027-09-01")
    windows = result["activity"]["movements"].get("ppl", {}).get("windows", [])
    window = next(w for w in windows if w["source_leave_year"] == 2026)
    assert window["expired"] == pytest.approx(464.0)
    assert "fmla" not in result["activity"]["movements"]
    assert result["physical_absence_hours"] == 0.0
    _assert_unchanged(files, before)


# ---- Incomplete source and the fixed sick axis (E13) ------------------------


def test_missing_source_year_is_typed():
    ledger = _year(annual_rate=6.0)
    ledger["initialization"] = {"mode": "carryover", "method": "carryover", "source_leave_year": 2025}
    files = _files(ledger)
    with pytest.raises(ReadApiError) as exc_info:
        pay_period(files, {"year": 2026, "date": "2026-01-11"}, local_date=FROZEN_DATE)
    assert exc_info.value.code == "MISSING_SOURCE_YEAR"


def test_sick_100_10_still_fits_the_two_hundred_axis():
    """Stage 1 invariant: a 100.10 h sick close still rounds the axis up to
    200 (E13 is ACCT-010's; this issue must not move the axis policy)."""
    ledger = _year(sick_rate=0.0, starting_balances={"sick": 100.10})
    files = _files(ledger)
    chart = build_report(
        files, ReportRequest(family="balance", year=2026, category="sick", cutoff=FROZEN_DATE), local_date=FROZEN_DATE
    )
    assert chart.y_axis == (0, 200)


# ---- The movement schema shape stays stable ---------------------------------


def test_movement_buckets_are_always_present_for_an_active_bank():
    files = _fixture_files()
    result = pay_period(files, {"year": 2026, "date": "2026-01-24"}, local_date=FROZEN_DATE)
    annual = result["activity"]["movements"]["annual"]
    for kind in MOVEMENT_KINDS:
        assert kind in annual
    assert {"opening", "closing", "available_closing"} <= set(annual)
    # A verified no-movement day is an explicitly present empty breakdown,
    # never an absent key and never a guessed zero.
    quiet = day_activity(files, {"year": 2026, "date": "2026-01-14"}, local_date=FROZEN_DATE)
    assert quiet["activity"]["movements"] == {}
