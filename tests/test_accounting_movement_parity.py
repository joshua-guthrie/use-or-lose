"""H-8 / ACCT-006: one replay explains report balances and movements.

The movement breakdown must conserve every balance-tracked bank
(``closing = opening + earned + adjustment - used - expired - forfeited
- paid_out``, with the availability-only loss subtracted only from the
available closing), dated days must show losses with zero physical absence,
generated and recorded rows must never double-count the same event, sparse
stores must read the same numbers as seeded ones, and whole-year totals must
reconcile to every boundary of the same replay.

E08 and E14 are the section's named oracles; their literal hours are pinned
here. C is the legacy calendar fixture (day use 2, PP1 use 14, earns annual
6/sick 4, closing annual 92/sick 24).
"""

from __future__ import annotations

import copy
import json
from datetime import date, timedelta
from hashlib import sha256
from pathlib import Path
from runpy import run_path

import pytest

from leave_year_support import save, tx
from leave_year_support import store as disk_store
from useorlose.config import Config
from useorlose.ledger import (
    MOVEMENT_KINDS,
    TRANSACTION_CATEGORIES,
    _movements_for_range,
    calculate_balances,
    calculate_pay_period_activity,
    resolve_accounting_activity,
)
from useorlose.read_api import ReadApiError, dated_balance, day_activity, expirations, month_view, pay_period
from useorlose.report_data import ReportRequest, build_report, result_to_dict

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / "android" / "qa" / "fixtures" / "calendar-2026"
FROZEN_DATE = "2026-01-16"

START = "2026-01-11"
YEAR_END = "2027-01-09"
EPSILON = 1e-9


# ---------------------------------------------------------------------------
# Store helpers
# ---------------------------------------------------------------------------


def _files(
    transactions, *, rules: dict | None = None, balances: dict | None = None, config_defaults: dict | None = None
):
    """An in-memory files dict for the read facade (E-cases are synthetic)."""
    from leave_year_support import source

    base = source(2026, start=START, count=26, transactions=transactions, balances=balances or {})
    config = Config().model_dump()
    if rules:
        for category, values in rules.items():
            config["rules"].setdefault(category, {}).update(values)
    if config_defaults:
        config["defaults"].update(config_defaults)
    return {"config.json": config, "leave_years/2026.json": base}


def _scratch_store(tmp_path, transactions, *, rules=None, balances=None, counts: int = 26, start: str = START):
    """A real on-disk store for CLI execution and byte-identity checks."""
    base, config = disk_store(tmp_path, year=2026, start=start, count=counts, balances=balances)
    config = Config().model_dump()
    if rules:
        for category, values in rules.items():
            config["rules"].setdefault(category, {}).update(values)
    base["transactions"] = transactions
    save(tmp_path, 2026, base)
    (tmp_path / "config.json").write_text(json.dumps(config))
    return tmp_path


def _e08_transactions(deadline: str = "2026-02-06") -> list[dict]:
    return [
        tx(
            "t1",
            "2026-01-20",
            "travel_comp",
            "earned",
            8.0,
            expiration_date=deadline,
            original_earned_date="2026-01-20",
        )
    ]


def _e08_files(extra: list[dict] | None = None) -> dict:
    transactions = _e08_transactions()
    if extra:
        transactions = [*transactions, *extra]
    return _files(transactions)


def _e08_scratch(tmp_path, extra: list[dict] | None = None) -> Path:
    transactions = _e08_transactions()
    if extra:
        transactions = [*transactions, *extra]
    return _scratch_store(tmp_path, transactions)


def _tree_hashes(base: Path) -> dict[str, str]:
    return {
        str(path.relative_to(base)): sha256(path.read_bytes()).hexdigest()
        for path in sorted(base.rglob("*"))
        if path.is_file() and path.name != ".useorlose.lock"
    }


def _probe(files: dict, request: dict, *, local_date: str) -> dict:
    probe = run_path(str(ROOT / "android" / "bridge" / "src" / "useorlose_probe.py"))
    wire_files = {name: json.dumps(value) for name, value in files.items()}
    payload = probe["call"](
        json.dumps({"schema_version": 1, "local_date": local_date, "files": wire_files, "request": request})
    )
    return json.loads(payload)


def _assert_hours(actual: float | None, expected: float) -> None:
    assert actual is not None
    assert abs(actual - expected) < EPSILON, f"{actual} != {expected}"


def _buckets(entry: dict) -> dict:
    return {name: float(entry.get(name, 0.0)) for name in MOVEMENT_KINDS}


def _assert_conserved(entry: dict) -> None:
    buckets = _buckets(entry)
    closing = float(entry["closing"])
    available_closing = float(entry["available_closing"])
    opening = float(entry["opening"])
    available_opening = float(entry.get("available_opening", opening))
    expected = (
        opening
        + buckets["earned"]
        + buckets["adjustment"]
        - buckets["used"]
        - buckets["expired"]
        - buckets["forfeited"]
        - buckets["paid_out"]
    )
    assert abs(closing - expected) < EPSILON, f"conservation broke: {entry}"
    # available = available_opening + in-range ledger change + in-range
    # availability events; the bucket is the net availability loss.
    assert abs(available_closing - (available_opening + closing - opening - buckets["availability_only"])) < EPSILON, (
        f"availability broke: {entry}"
    )


# ---------------------------------------------------------------------------
# E08: an eight-hour travel-comp forfeiture appears once and explains the end
# ---------------------------------------------------------------------------


class TestE08TravelForfeiture:
    def test_deadline_day_is_available_and_next_day_is_zero(self) -> None:
        files = _e08_files()
        before = dated_balance(files, {"as_of": "2026-02-06"}, local_date=FROZEN_DATE)
        after = dated_balance(files, {"as_of": "2026-02-07"}, local_date=FROZEN_DATE)
        _assert_hours(before["balances"]["travel_comp"], 8.0)
        _assert_hours(after["balances"]["travel_comp"], 0.0)

    def test_day_movement_is_minus_eight_with_zero_physical_absence(self) -> None:
        files = _e08_files()
        result = day_activity(files, {"date": "2026-02-07"}, local_date=FROZEN_DATE)
        assert result["has_activity"] is True
        assert result["physical_absence_hours"] == 0.0
        entry = result["activity"]["movements"]["travel_comp"]
        assert entry["forfeited"] == 8.0
        assert entry["opening"] == 8.0
        assert entry["closing"] == 0.0
        _assert_conserved(entry)
        (row,) = entry["rows"]
        assert row["kind"] == "forfeited"
        assert row["hours"] == -8.0
        assert row["origin"] == "expiration-engine"
        assert row["date"] == "2026-02-07"

    def test_second_period_opens_eight_forfeits_eight_closes_zero(self) -> None:
        files = _e08_files()
        result = pay_period(files, {"date": "2026-02-07"}, local_date=FROZEN_DATE)
        assert result["pay_period"]["pay_period_number"] == 2
        _assert_hours(result["opening_balances"]["travel_comp"], 8.0)
        entry = result["activity"]["movements"]["travel_comp"]
        assert entry["earned"] == 0.0
        assert entry["used"] == 0.0
        assert entry["forfeited"] == 8.0
        assert entry["closing"] == 0.0
        assert entry["available_closing"] == 0.0
        _assert_conserved(entry)
        _assert_hours(result["ending_balances"]["travel_comp"], 0.0)

    def test_expirations_show_first_ineligible_day_status_and_original_lot(self) -> None:
        files = _e08_files()
        result = expirations(files, {"year": 2026}, local_date="2026-02-07")
        (row,) = result["rows"]
        assert row["id"] == "t1"
        assert row["category"] == "travel_comp"
        assert row["expiration_date"] == "2026-02-06"
        assert row["last_eligible_usage_date"] == "2026-02-06"
        assert row["first_ineligible_day"] == "2026-02-07"
        assert row["status"] == "forfeited"
        assert row["action"] == "forfeit"
        assert row["original_lot_id"] == "t1"
        _assert_hours(result["totals"]["expired_or_forfeited_this_leave_year"], 8.0)

    def test_seeded_full_disposal_counts_once(self) -> None:
        files = _e08_files([tx("t2", "2026-02-07", "travel_comp", "forfeited", 8.0, earned_transaction_id="t1")])
        result = pay_period(files, {"date": "2026-02-07"}, local_date=FROZEN_DATE)
        entry = result["activity"]["movements"]["travel_comp"]
        assert entry["forfeited"] == 8.0, "stored 8 + generated 8 must not become 16"
        assert entry["closing"] == 0.0
        _assert_conserved(entry)
        # A full recorded same-day forfeiture leaves nothing to generate:
        # the EXACT rows are the single recorded -8, no generated row and no
        # release.
        assert [(row["origin"], row["hours"]) for row in entry["rows"]] == [("recorded", -8.0)]

    def test_stored_partial_three_plus_residual_five_counts_once(self) -> None:
        files = _e08_files([tx("t2", "2026-02-07", "travel_comp", "forfeited", 3.0, earned_transaction_id="t1")])
        result = pay_period(files, {"date": "2026-02-07"}, local_date=FROZEN_DATE)
        entry = result["activity"]["movements"]["travel_comp"]
        assert entry["forfeited"] == 8.0, "stored 3 + residual 5 must total 8, not 11"
        assert entry["closing"] == 0.0
        _assert_conserved(entry)
        # The recorded 3 counts before the residual: the EXACT rows are the
        # recorded -3 and the generated -5 (no -8 + +3 release pair).
        assert sorted((row["origin"], row["hours"]) for row in entry["rows"]) == [
            ("expiration-engine", -5.0),
            ("recorded", -3.0),
        ]

    def test_cli_and_bridge_agree_with_the_read_facade(self, tmp_path) -> None:
        base = _e08_scratch(tmp_path)
        before = _tree_hashes(base)
        from typer.testing import CliRunner

        from useorlose.cli import app

        runner = CliRunner()
        cli_result = runner.invoke(
            app, ["pay-period", "--year", "2026", "--date", "2026-02-07", "--json", "--data-dir", str(base)]
        )
        assert cli_result.exit_code == 0, cli_result.output
        cli_payload = json.loads(cli_result.stdout)
        files = _e08_files()
        facade_payload = pay_period(files, {"date": "2026-02-07"}, local_date=FROZEN_DATE)
        bridge_payload = _probe(files, {"operation": "pay_period", "date": "2026-02-07"}, local_date=FROZEN_DATE)
        assert bridge_payload["ok"] is True
        cli_activity = cli_payload["activity"]
        assert cli_activity["movements"]["travel_comp"]["forfeited"] == 8.0
        assert cli_payload["opening_balances"]["travel_comp"] == 8.0
        assert cli_payload["ending_balances"]["travel_comp"] == 0.0
        assert bridge_payload["result"] == facade_payload
        assert _tree_hashes(base) == before, "the CLI read must leave the store byte-identical"


# ---------------------------------------------------------------------------
# E14: sparse reads equal seeded reads; losses are not absences
# ---------------------------------------------------------------------------


class TestE14SparseEquality:
    def _sparse(self, *, seeded: bool) -> dict:
        """A 26-period annual year, mid-year rate 6 -> 8 (close 182)."""
        base, _config = disk_store(Path("/tmp/unused"), year=2026, start=START, count=26, balances={})
        base["annual_leave_accrual_hours"] = 6.0
        base["accrual_rate_changes"] = [
            {"category": "annual", "effective_date": "2026-07-12", "hours_per_pay_period": 8.0}
        ]
        base["transactions"] = []
        config = Config().model_dump()
        config["defaults"]["annual_leave_accrual_hours"] = 6.0
        if seeded:
            from useorlose.ledger import ensure_automatic_accruals

            ensure_automatic_accruals(base, YEAR_END, config=config)
        return {"config.json": config, "leave_years/2026.json": base}

    def test_sparse_close_is_182_and_chart_last_point_is_182_00(self) -> None:
        files = self._sparse(seeded=False)
        balance = dated_balance(files, {"as_of": YEAR_END}, local_date=YEAR_END)
        _assert_hours(balance["balances"]["annual"], 182.0)
        chart = build_report(
            files, ReportRequest(family="balance", category="annual", cutoff=YEAR_END), local_date=YEAR_END
        )
        assert len(chart.points) == 26
        assert chart.points[-1] == (YEAR_END, "182.00")

    def test_seeded_and_sparse_read_the_same_balance_and_movements(self) -> None:
        sparse = self._sparse(seeded=False)
        seeded = self._sparse(seeded=True)
        for files in (sparse, seeded):
            balance = dated_balance(files, {"as_of": YEAR_END}, local_date=YEAR_END)
            _assert_hours(balance["balances"]["annual"], 182.0)
            period = pay_period(files, {"date": YEAR_END}, local_date=YEAR_END)
            entry = period["activity"]["movements"]["annual"]
            _assert_hours(entry["closing"], 182.0)
            _assert_hours(entry["available_closing"], 182.0)
            _assert_conserved(entry)
        sparse_period = pay_period(sparse, {"date": YEAR_END}, local_date=YEAR_END)
        seeded_period = pay_period(seeded, {"date": YEAR_END}, local_date=YEAR_END)
        # The accounting values agree; only the read's accrual bookkeeping
        # count differs (the sparse read synthesizes its 26 rows).
        assert sparse_period["activity"]["movements"] == seeded_period["activity"]["movements"]
        assert sparse_period["opening_balances"] == seeded_period["opening_balances"]
        assert sparse_period["ending_balances"] == seeded_period["ending_balances"]
        assert (
            dated_balance(sparse, {"as_of": YEAR_END}, local_date=YEAR_END)["balances"]
            == dated_balance(seeded, {"as_of": YEAR_END}, local_date=YEAR_END)["balances"]
        )
        sparse_chart = build_report(
            sparse, ReportRequest(family="balance", category="annual", cutoff=YEAR_END), local_date=YEAR_END
        )
        seeded_chart = build_report(
            seeded, ReportRequest(family="balance", category="annual", cutoff=YEAR_END), local_date=YEAR_END
        )
        assert sparse_chart.points == seeded_chart.points

    def test_overtime_comp_payout_leaves_sixteen_with_zero_used(self) -> None:
        files = _files(
            [tx("c1", "2026-01-20", "comp", "earned", 24.0), tx("c2", "2026-02-10", "comp", "paid_out", 8.0)]
        )
        period = pay_period(files, {"date": "2026-02-10"}, local_date="2026-02-10")
        entry = period["activity"]["movements"]["comp"]
        assert entry["paid_out"] == 8.0
        assert entry["used"] == 0.0
        _assert_hours(entry["opening"], 24.0)
        _assert_hours(entry["closing"], 16.0)
        _assert_conserved(entry)
        _assert_hours(period["ending_balances"]["comp"], 16.0)

    def test_warn_only_bank_keeps_ledger_eight_available_zero(self) -> None:
        files = _files(
            [
                tx(
                    "w1",
                    "2026-01-20",
                    "comp",
                    "earned",
                    8.0,
                    expiration_date="2026-01-30",
                    original_earned_date="2026-01-20",
                )
            ],
            rules={"comp": {"expires": True, "expiration_pay_periods_after_earned": 26, "expiration_action": "warn"}},
        )
        period = pay_period(files, {"date": "2026-02-07"}, local_date="2026-02-07")
        entry = period["activity"]["movements"]["comp"]
        _assert_hours(entry["closing"], 8.0)
        _assert_hours(entry["available_closing"], 0.0)
        _assert_hours(entry["availability_only"], 8.0)
        assert entry["expired"] == 0.0 and entry["forfeited"] == 0.0 and entry["paid_out"] == 0.0
        _assert_conserved(entry)
        _assert_hours(period["ending_balances"]["comp"], 0.0)


class TestE06PplWindow:
    """PPL E06: the 464-hour expiry drops from availability only; genuine PPL
    use generates eight FMLA hours once, never sixteen."""

    def _files(self) -> dict:
        from test_parental_details_parity import e06_files

        return e06_files()

    def test_expiry_drops_availability_without_fmla_or_physical_absence(self) -> None:
        files = self._files()
        result = day_activity(files, {"date": "2027-09-01"}, local_date="2027-09-01")
        assert result["physical_absence_hours"] == 0.0
        assert "fmla" not in result["activity"]["movements"]
        windows = result["activity"]["movements"]["ppl"]["windows"]
        assert len(windows) == 1
        _assert_hours(windows[0]["expired"], 464.0)
        _assert_hours(windows[0]["available_hours"], 0.0)
        assert windows[0]["last_eligible_usage_date"] == "2027-08-31"
        balance = dated_balance(files, {"as_of": "2027-09-01"}, local_date="2027-09-01")
        _assert_hours(balance["balances"]["ppl"], 0.0)
        _assert_hours(balance["balances"]["fmla"], 0.0)

    def test_genuine_ppl_use_generates_eight_fmla_once(self) -> None:
        files = self._files()
        result = day_activity(files, {"date": "2027-01-11"}, local_date="2027-01-11")
        fmla = result["activity"]["movements"].get("fmla")
        assert fmla is not None
        assert fmla["tracking"] is True
        assert fmla["used"] == 8.0, "overlapping eligibility must not double the FMLA contribution"
        assert len(fmla["rows"]) == 1
        row = fmla["rows"][0]
        assert row["origin"] == "ppl-derived"
        assert row["derived"] is True
        assert row["physical_absence"] is True
        _assert_hours(result["physical_absence_hours"], 8.0)


# ---------------------------------------------------------------------------
# Conservation, seams, scheduled splits and the typed report
# ---------------------------------------------------------------------------


def _mixed_year_transactions() -> list[dict]:
    """A 27-period year with earned, used, expiry, payout, adjustment and a
    warn-only lot, so every movement bucket has a counted event."""
    return [
        tx("a1", "2026-01-25", "annual", "used", 4.0),
        tx("a2", "2026-03-15", "annual", "adjusted", 1.5),
        tx("a3", "2026-04-15", "annual", "forced_decrease", 2.0),
        tx("c1", "2026-01-20", "comp", "earned", 24.0),
        tx("c2", "2026-04-07", "comp", "paid_out", 8.0),
        tx(
            "t1",
            "2026-01-20",
            "travel_comp",
            "earned",
            8.0,
            expiration_date="2026-03-14",
            original_earned_date="2026-01-20",
        ),
        tx(
            "w1",
            "2026-01-20",
            "time_off_award",
            "earned",
            8.0,
            expiration_date="2026-05-30",
            original_earned_date="2026-01-20",
        ),
        tx("s1", "2026-06-13", "sick", "used", 2.0),
    ]


class TestConservationAndSeams:
    def test_every_boundary_of_the_27_period_year_conserves(self) -> None:
        """One 27-period year: every period entry and every day entry (with
        the seam day counted) satisfies the bucket identities, period
        openings chain to closings, and day rows chain day by day."""
        files = _files(
            _mixed_year_transactions(),
            rules={"comp": {"expires": False}, "time_off_award": {"expires": True, "expiration_action": "warn"}},
        )
        # Give the year 27 periods.
        year = files["leave_years/2026.json"]
        from useorlose.payperiods import generate_pay_periods

        year["pay_period_count"] = 27
        year["pay_periods"] = generate_pay_periods(date(2026, 1, 11), 27)
        year["leave_year_end"] = "2027-01-23"

        stream = resolve_accounting_activity(
            year, horizon=date(2027, 1, 23), config=files["config.json"], today=date(2027, 1, 23)
        )
        previous_closing: dict[str, float] = {}
        for period in year["pay_periods"]:
            breakdown = _movements_for_range(stream, period["start_date"], period["end_date"])
            for category, entry in breakdown["movements"].items():
                if category == "ppl" or entry.get("tracking"):
                    continue
                _assert_conserved(entry)
                opening = float(entry["opening"])
                if category in previous_closing:
                    assert abs(opening - previous_closing[category]) < EPSILON, (
                        f"{category} chain broke at {period['end_date']}"
                    )
                previous_closing[category] = float(entry["closing"])

        # Day rows across the whole year (including the counted seam): the
        # day's closing is the next day's opening.
        period = pay_period(files, {"date": "2026-04-14", "daily": True}, local_date="2027-01-23")
        days = period["daily_activity"]
        assert days is not None
        chain: dict[str, float] = {}
        for day in days:
            for category, entry in day["movements"].items():
                if category == "ppl" or entry.get("tracking"):
                    continue
                _assert_conserved(entry)
                if category in chain:
                    assert abs(float(entry["opening"]) - chain[category]) < EPSILON, f"day chain broke at {day['date']}"
                chain[category] = float(entry["closing"])

    def test_typed_report_totals_reconcile_to_every_point(self) -> None:
        files = _files(
            _mixed_year_transactions(),
            rules={"comp": {"expires": False}, "time_off_award": {"expires": True, "expiration_action": "warn"}},
        )
        result = build_report(files, ReportRequest(family="pay_period", cutoff=YEAR_END), local_date=YEAR_END)
        payload = result_to_dict(result)
        periods = payload["periods"]
        totals = payload["totals"]
        assert len(periods) == 26
        for bucket in ("earned", "used", "expired", "forfeited", "paid_out", "adjustment", "availability_only"):
            summed = sum(float(period[bucket].get(category, 0.0)) for period in periods for category in totals[bucket])
            expected = sum(float(totals[bucket].get(category, 0.0)) for category in totals[bucket])
            assert abs(summed - expected) < EPSILON, bucket
        assert totals["balance"] == periods[-1]["balance"]
        # The travel forfeiture (deadline 2026-03-14, first ineligible
        # 2026-03-15) is recorded exactly once across the report.
        travel_periods = [period for period in periods if period["start_date"] <= "2026-03-15" <= period["end_date"]]
        assert len(travel_periods) == 1
        assert travel_periods[0]["forfeited"]["travel_comp"] == 8.0
        summed_travel = sum(period["forfeited"]["travel_comp"] for period in periods)
        assert summed_travel == 8.0

    def test_scheduled_and_forecast_bases_are_declared_not_settled(self) -> None:
        files = _files(
            [
                tx("u1", "2026-12-30", "annual", "used", 8.0, status="approved"),
            ]
        )
        # Due accruals synthesize on the replay so a forecast row exists.
        files["leave_years/2026.json"]["annual_leave_accrual_hours"] = 6.0
        local_date = "2026-12-20"
        stream = resolve_accounting_activity(
            files["leave_years/2026.json"],
            horizon=date(2027, 1, 9),
            config=files["config.json"],
            today=date.fromisoformat(local_date),
        )
        scheduled = [event for event in stream["events"] if event["date"] == "2026-12-30"]
        assert len(scheduled) == 1
        assert scheduled[0]["scheduled"] is True
        assert scheduled[0]["basis"] == "scheduled"
        # A generated accrual dated after the injected today carries forecast.
        accrual_after_today = [
            event for event in stream["events"] if event["origin"] == "accrual" and event["scheduled"]
        ]
        assert accrual_after_today
        assert all(event["basis"] == "forecast" for event in accrual_after_today)
        # Historical rows carry no basis and are settled.
        historical = [event for event in stream["events"] if event["date"] <= local_date]
        assert historical and all(event["basis"] is None for event in historical)

    def test_credit_cap_reduction_appears_once_and_the_final_boundary_conveys(self) -> None:
        """D2: 30 credit hours earned in PP1 with a 24-hour cap reduce once at
        the PP2 opening; the final leave-year boundary conveys by carryover
        and never adds a second in-year reduction."""
        files = _files([tx("cr1", "2026-01-23", "credit", "earned", 30.0)])
        stream = resolve_accounting_activity(
            files["leave_years/2026.json"],
            horizon=date.fromisoformat(YEAR_END),
            config=files["config.json"],
            today=date.fromisoformat(YEAR_END),
        )
        reductions = [event for event in stream["events"] if event["origin"] == "credit-cap"]
        assert len(reductions) == 1
        assert reductions[0]["date"] == "2026-01-25"
        assert reductions[0]["hours"] == -6.0
        assert reductions[0]["kind"] == "forfeited"
        # The PP2 movement entry shows the single six-hour reduction.
        period = pay_period(files, {"date": "2026-01-31"}, local_date=YEAR_END)
        entry = period["activity"]["movements"]["credit"]
        assert entry["forfeited"] == 6.0
        _assert_hours(entry["closing"], 24.0)
        _assert_conserved(entry)
        # The whole-year report sums exactly one reduction.
        result = build_report(files, ReportRequest(family="pay_period", cutoff=YEAR_END), local_date=YEAR_END)
        payload = result_to_dict(result)
        summed = sum(period["forfeited"]["credit"] for period in payload["periods"])
        assert summed == 6.0

    def test_missing_source_year_is_typed(self) -> None:
        files = _files([])
        year = files["leave_years/2026.json"]
        year["initialization"] = {"mode": "carryover", "method": "carryover", "source_leave_year": 2025}
        with pytest.raises(ReadApiError) as info:
            day_activity(files, {"date": "2026-01-12"}, local_date=FROZEN_DATE)
        assert info.value.code == "MISSING_SOURCE_YEAR"
        with pytest.raises(ReadApiError) as info:
            pay_period(files, {"date": "2026-01-12"}, local_date=FROZEN_DATE)
        assert info.value.code == "MISSING_SOURCE_YEAR"

    def test_e13_sick_axis_fits_the_existing_round_hundred(self) -> None:
        files = _files(
            [tx("s1", "2026-01-20", "sick", "earned", 100.10)],
        )
        chart = build_report(
            files, ReportRequest(family="balance", category="sick", cutoff="2026-01-24"), local_date="2026-01-24"
        )
        assert chart.y_axis == (0, 200)


# ---------------------------------------------------------------------------
# Immutability: reads leave the store byte-identical, twice
# ---------------------------------------------------------------------------


class TestReadImmutability:
    def test_every_report_read_is_byte_identical_twice(self, tmp_path) -> None:
        base = _scratch_store(
            tmp_path,
            _mixed_year_transactions(),
            rules={"comp": {"expires": False}, "time_off_award": {"expires": True, "expiration_action": "warn"}},
        )
        before = _tree_hashes(base)
        from typer.testing import CliRunner

        from useorlose.cli import app

        runner = CliRunner()
        commands = [
            ["balance", "--year", "2026", "--as-of", "2026-04-14", "--json"],
            ["pay-period", "--year", "2026", "--date", "2026-04-14", "--daily", "--json"],
            ["pay-periods", "--year", "2026", "--json"],
            ["activity", "--year", "2026", "--date", "2026-04-14", "--json"],
            ["month", "--year", "2026", "--month", "4", "--json"],
            ["expirations", "--year", "2026", "--as-of", "2026-04-14", "--json"],
        ]
        outputs = []
        for command in commands:
            result = runner.invoke(app, [*command, "--data-dir", str(base)])
            assert result.exit_code == 0, (command, result.output)
            outputs.append(result.stdout)
            assert _tree_hashes(base) == before, f"{command} wrote to the store"
        # A second identical pass produces identical bytes.
        for command, first in zip(commands, outputs):
            result = runner.invoke(app, [*command, "--data-dir", str(base)])
            assert result.exit_code == 0
            assert result.stdout == first, f"{command} is not replay-stable"
            assert _tree_hashes(base) == before


# ---------------------------------------------------------------------------
# The C fixture keeps its ordinary hours; the breakdown explains them
# ---------------------------------------------------------------------------


class TestCalendarFixtureBreakdown:
    def test_period_one_breakdown_matches_the_pinned_hours(self) -> None:
        files = {
            "config.json": json.loads((FIXTURE / "config.json").read_text(encoding="utf-8")),
            "leave_years/2026.json": json.loads((FIXTURE / "leave_years/2026.json").read_text(encoding="utf-8")),
        }
        result = pay_period(files, {"date": "2026-01-24"}, local_date=FROZEN_DATE)
        annual = result["activity"]["movements"]["annual"]
        sick = result["activity"]["movements"]["sick"]
        assert annual["earned"] == 6.0
        assert annual["used"] == 14.0
        _assert_hours(annual["opening"], 100.0)
        _assert_hours(annual["closing"], 92.0)
        assert sick["earned"] == 4.0
        _assert_hours(sick["opening"], 20.0)
        _assert_hours(sick["closing"], 24.0)
        _assert_conserved(annual)
        _assert_conserved(sick)

    def test_day_breakdown_matches_the_pinned_day_use(self) -> None:
        files = {
            "config.json": json.loads((FIXTURE / "config.json").read_text(encoding="utf-8")),
            "leave_years/2026.json": json.loads((FIXTURE / "leave_years/2026.json").read_text(encoding="utf-8")),
        }
        result = day_activity(files, {"date": "2026-01-16"}, local_date=FROZEN_DATE)
        annual = result["activity"]["movements"]["annual"]
        assert annual["used"] == 2.0
        _assert_conserved(annual)
        assert result["physical_absence_hours"] == 2.0

    def test_month_rows_carry_the_breakdown(self) -> None:
        files = {
            "config.json": json.loads((FIXTURE / "config.json").read_text(encoding="utf-8")),
            "leave_years/2026.json": json.loads((FIXTURE / "leave_years/2026.json").read_text(encoding="utf-8")),
        }
        result = month_view(files, {"year": 2026, "month": 1}, local_date=FROZEN_DATE)
        (first,) = [period for period in result["pay_periods"] if period["number"] == 1]
        movements = first["movements"]
        assert movements["annual"]["earned"] == 6.0
        assert movements["annual"]["used"] == 14.0
        _assert_conserved(movements["annual"])
        assert "rows" not in movements["annual"], "month rows carry aggregates only"


# ---------------------------------------------------------------------------
# Planner R3 repair gates (A01-A05)
# ---------------------------------------------------------------------------


class TestOneReplayIsTheOnlyClosingCalculation:
    def test_typed_report_and_chart_call_no_balance_calculator(self, monkeypatch) -> None:
        """A01: the 27-period typed report and the chart must close every
        boundary from the one replay — zero calculate_balances calls and one
        expiration synchronization in production."""
        from useorlose import report_data as report_data_module
        from useorlose.expirations import synchronize_expirations

        balance_calls = 0
        sync_calls = 0

        def counting_balances(*args, **kwargs):
            nonlocal balance_calls
            balance_calls += 1
            return calculate_balances(*args, **kwargs)

        def counting_sync(*args, **kwargs):
            nonlocal sync_calls
            sync_calls += 1
            return synchronize_expirations(*args, **kwargs)

        monkeypatch.setattr(report_data_module, "calculate_balances", counting_balances)
        monkeypatch.setattr("useorlose.expirations.synchronize_expirations", counting_sync)

        files = _files(
            _mixed_year_transactions(),
            rules={"comp": {"expires": False}, "time_off_award": {"expires": True, "expiration_action": "warn"}},
        )
        year = files["leave_years/2026.json"]
        from useorlose.payperiods import generate_pay_periods

        year["pay_period_count"] = 27
        year["pay_periods"] = generate_pay_periods(date(2026, 1, 11), 27)
        year["leave_year_end"] = "2027-01-23"

        result = build_report(
            files, ReportRequest(family="pay_period", year=2026, cutoff="2027-01-23"), local_date="2027-01-23"
        )
        assert len(result.periods) == 27
        assert balance_calls == 0, f"the typed report called calculate_balances {balance_calls} times"
        assert sync_calls == 1, f"the typed report synchronized expirations {sync_calls} times"

        balance_calls = 0
        sync_calls = 0
        chart = build_report(
            files, ReportRequest(family="balance", category="annual", cutoff="2027-01-23"), local_date="2027-01-23"
        )
        assert len(chart.points) == 27
        assert balance_calls == 0, f"the chart called calculate_balances {balance_calls} times"
        assert sync_calls == 1, f"the chart synchronized expirations {sync_calls} times"

    def test_all_378_day_boundaries_chain_from_one_replay(self) -> None:
        """A01: every one of the 27 x 14 day boundaries — including quiet
        days and rolled-opening intervals — opens where the previous day
        closed, per bank, from the same replay."""
        files = _files(
            _mixed_year_transactions(),
            rules={"comp": {"expires": False}, "time_off_award": {"expires": True, "expiration_action": "warn"}},
        )
        year = files["leave_years/2026.json"]
        from useorlose.payperiods import generate_pay_periods

        year["pay_period_count"] = 27
        year["pay_periods"] = generate_pay_periods(date(2026, 1, 11), 27)
        year["leave_year_end"] = "2027-01-23"
        # A rolled-in credit opening: a carried lot row that must enter the
        # opening once and never count as earned.
        year["transactions"].append(
            dict(tx("carried-credit", "2026-01-11", "credit", "earned", 4.0, carryover_generated=True))
        )
        # Resolve once so the canonical calculator and the replay share the
        # same policy context (the plain dict's snapshot_rules predate the
        # rules patch).
        from useorlose.cross_year import resolve_snapshot_from

        snapshot = resolve_snapshot_from(
            lambda requested: files[f"leave_years/{requested}.json"], 2026, files["config.json"]
        )
        snapshot["pay_period_count"] = 27
        snapshot["pay_periods"] = year["pay_periods"]
        snapshot["leave_year_end"] = "2027-01-23"
        snapshot["transactions"] = year["transactions"]

        stream = resolve_accounting_activity(
            snapshot, horizon=date(2027, 1, 23), config=files["config.json"], today=date(2027, 1, 23)
        )
        assert stream["opening"]["credit"] == 4.0

        previous_ledger: dict[str, float] = {}
        previous_available: dict[str, float] = {}
        day = date(2026, 1, 11)
        counted = 0
        while day <= date(2027, 1, 23):
            day_text = day.isoformat()
            slice_result = _movements_for_range(stream, day_text, day_text, include_rows=False)
            opening = slice_result["opening_balances"]
            available_opening = slice_result["available_opening_balances"]
            ledger_closing = slice_result["ledger_closing_balances"]
            available_closing = slice_result["closing_balances"]
            for category in TRANSACTION_CATEGORIES:
                if category == "fmla":
                    continue
                if category in previous_ledger:
                    assert abs(opening.get(category, 0.0) - previous_ledger[category]) < EPSILON, (
                        f"{category} ledger chain broke at {day_text}"
                    )
                    assert abs(available_opening.get(category, 0.0) - previous_available[category]) < EPSILON, (
                        f"{category} available chain broke at {day_text}"
                    )
                previous_ledger[category] = ledger_closing.get(category, 0.0)
                previous_available[category] = available_closing.get(category, 0.0)
            day += timedelta(days=1)
            counted += 1
        assert counted == 378
        # The canonical calculator agrees with the replay at every period end.
        for period in snapshot["pay_periods"]:
            slice_result = _movements_for_range(stream, period["start_date"], period["end_date"], include_rows=False)
            oracle = calculate_balances(snapshot, until_date=period["end_date"])
            for category in TRANSACTION_CATEGORIES:
                if category in {"ppl", "fmla"}:
                    continue
                assert (
                    abs(slice_result["closing_balances"].get(category, 0.0) - float(oracle.get(category, 0.0)))
                    < EPSILON
                ), f"{category} replay/oracle mismatch at {period['end_date']}"


class TestHorizonInvariance:
    """A02: a later disposition or horizon must never rewrite an earlier
    availability loss; the loss is dated from the deadline state per lot and
    released hour for hour when the same lot is disposed of later."""

    def _store(self) -> dict:
        return _files(
            [
                tx(
                    "w1",
                    "2026-02-03",
                    "comp",
                    "earned",
                    8.0,
                    expiration_date="2026-02-05",
                    original_earned_date="2026-02-03",
                ),
                tx("p1", "2026-02-10", "comp", "paid_out", 4.0, earned_transaction_id="w1"),
            ],
            rules={"comp": {"expires": True, "expiration_pay_periods_after_earned": 26, "expiration_action": "warn"}},
        )

    def test_the_deadline_loss_is_identical_in_short_and_full_horizons(self) -> None:
        files = self._store()
        short = resolve_accounting_activity(
            files["leave_years/2026.json"],
            horizon=date(2026, 2, 7),
            config=files["config.json"],
            today=date(2026, 2, 7),
        )
        full = resolve_accounting_activity(
            files["leave_years/2026.json"],
            horizon=date(2027, 1, 9),
            config=files["config.json"],
            today=date(2027, 1, 9),
        )
        for stream in (short, full):
            day = _movements_for_range(stream, "2026-02-06", "2026-02-06", include_rows=False)
            entry = day["movements"]["comp"]
            assert entry["availability_only"] == 8.0, f"the Feb 6 loss changed with the horizon: {entry}"
            assert entry["closing"] == 8.0
            assert entry["available_closing"] == 0.0
            _assert_conserved(entry)

    def test_the_later_payout_releases_only_the_disposed_hours(self) -> None:
        files = self._store()
        stream = resolve_accounting_activity(
            files["leave_years/2026.json"],
            horizon=date(2027, 1, 9),
            config=files["config.json"],
            today=date(2027, 1, 9),
        )
        # Feb 6: full 8-hour loss, ledger 8, available 0.
        loss_day = _movements_for_range(stream, "2026-02-06", "2026-02-06", include_rows=False)
        assert loss_day["movements"]["comp"]["availability_only"] == 8.0
        # Feb 10: the 4-hour payout drops the ledger and releases 4 hours of
        # the availability deduction; available stays 0 (never negative).
        payout_day = _movements_for_range(stream, "2026-02-10", "2026-02-10", include_rows=False)
        entry = payout_day["movements"]["comp"]
        assert entry["paid_out"] == 4.0
        assert entry["availability_only"] == -4.0, "the payout must release exactly its own hours"
        assert entry["closing"] == 4.0
        assert entry["available_closing"] == 0.0
        _assert_conserved(entry)
        # The canonical calculator agrees at every boundary of the window.
        for day_text in ("2026-02-05", "2026-02-06", "2026-02-09", "2026-02-10", "2026-02-11"):
            slice_result = _movements_for_range(stream, day_text, day_text, include_rows=False)
            oracle = calculate_balances(files["leave_years/2026.json"], until_date=day_text)
            assert abs(slice_result["closing_balances"]["comp"] - float(oracle["comp"])) < EPSILON, day_text


class TestE06QuietDay:
    def test_a_quiet_day_inside_a_ppl_window_reports_no_activity(self) -> None:
        """A02: E06's quiet 2026-03-10 (inside the grant window, no use) must
        not report activity, and its windows slice at the day's boundary."""
        from test_parental_details_parity import e06_files

        files = e06_files()
        result = day_activity(files, {"date": "2027-03-10"}, local_date="2027-03-10")
        assert result["has_activity"] is False
        assert result["physical_absence_hours"] == 0.0
        # The windows are sliced at the boundary: 464 remaining (16 used by
        # then), available, never the horizon state.
        windows = result["activity"]["movements"]["ppl"]["windows"]
        assert windows
        _assert_hours(windows[0]["remaining_hours"], 464.0)
        _assert_hours(windows[0]["available_hours"], 464.0)


class TestCompatibilityViews:
    def test_stored_forfeiture_day_legacy_and_modern_totals_differ(self) -> None:
        """A03: a stored E08 forfeiture keeps the legacy gross rollup
        (used=8) while the movement breakdown shows used=0/forfeited=8 with
        an exposed signed net of -8."""
        files = _e08_files([tx("t2", "2026-02-07", "travel_comp", "forfeited", 8.0, earned_transaction_id="t1")])
        result = day_activity(files, {"date": "2026-02-07"}, local_date=FROZEN_DATE)
        assert result["activity"]["used"]["travel_comp"] == 8.0  # legacy compat view
        entry = result["activity"]["movements"]["travel_comp"]
        assert entry["used"] == 0.0
        assert entry["forfeited"] == 8.0
        assert entry["net"] == -8.0

    def test_cli_renders_modern_totals_from_the_breakdown(self, tmp_path) -> None:
        from typer.testing import CliRunner

        from useorlose.cli import app

        base = _e08_scratch(
            tmp_path, [tx("t2", "2026-02-07", "travel_comp", "forfeited", 8.0, earned_transaction_id="t1")]
        )
        result = CliRunner().invoke(
            app, ["activity", "--year", "2026", "--date", "2026-02-07", "--data-dir", str(base)]
        )
        assert result.exit_code == 0, result.output
        assert "used=0" in result.output
        assert "forfeited=8" in result.output
        assert "used=8" not in result.output

    def test_report_keeps_the_legacy_export_columns(self) -> None:
        """A05: the typed report's earned/used columns keep the old gross
        rollup meaning (the export contract), while the buckets carry the
        true breakdown."""
        files = _e08_files([tx("t2", "2026-02-07", "travel_comp", "forfeited", 8.0, earned_transaction_id="t1")])
        report = build_report(
            files, ReportRequest(family="pay_period", year=2026, cutoff="2026-02-07"), local_date="2026-02-07"
        )
        pp1 = next(p for p in report.periods if p["end_date"] == "2026-01-24")
        pp2 = next(p for p in report.periods if p["end_date"] == "2026-02-07")
        assert pp1["earned"]["travel_comp"] == 8.0  # legacy rollup (export semantics)
        assert pp2["used"]["travel_comp"] == 8.0  # legacy rollup counts the forfeiture as used
        assert pp2["forfeited"]["travel_comp"] == 8.0  # true breakdown

    def test_opening_disposed_bank_stays_visible(self) -> None:
        """A05: a bank that opens nonzero and is forfeited before its first
        close must not disappear from the typed report."""
        files = _files([])
        year = files["leave_years/2026.json"]
        year["carryover_from_previous_year"] = {"travel_comp": 8.0}
        year["starting_balances"] = {}
        year["transactions"] = [
            tx("c1", "2026-01-11", "travel_comp", "earned", 8.0, carryover_generated=True),
            tx("t2", "2026-01-20", "travel_comp", "forfeited", 8.0, earned_transaction_id="c1"),
        ]
        report = build_report(
            files, ReportRequest(family="pay_period", year=2026, cutoff="2026-01-24"), local_date="2026-01-24"
        )
        assert "travel_comp" in report.categories
        assert "travel_comp" in report.totals["balance"]


class TestExpirationProvenance:
    def test_recorded_forfeiture_status_is_forfeited_not_used(self) -> None:
        """A04: a fully recorded E08 forfeiture reports status=forfeited
        (the actual disposition), never used, with the configured action."""
        files = _e08_files([tx("t2", "2026-02-07", "travel_comp", "forfeited", 8.0, earned_transaction_id="t1")])
        result = expirations(files, {"year": 2026}, local_date="2026-02-07")
        (row,) = result["rows"]
        assert row["status"] == "forfeited"
        assert row["action"] == "forfeit"
        assert row["original_lot_id"] == "t1"

    def test_omitted_as_of_uses_the_injected_local_day_not_the_wall_clock(self) -> None:
        """A04: the bridge's omitted as-of must equal an explicit as-of of
        the injected local day."""
        files = _e08_files()
        omitted = expirations(files, {"year": 2026}, local_date="2026-02-07")
        explicit = expirations(files, {"year": 2026, "as_of": "2026-02-07"}, local_date="2026-02-07")
        assert omitted == explicit

    def test_generated_disposal_carries_the_original_lot_identity(self) -> None:
        """A04: the generated forfeiture row and its movement event retain
        the original lot id through the provenance chain."""
        files = _e08_files()
        stream = resolve_accounting_activity(
            files["leave_years/2026.json"],
            horizon=date(2026, 2, 7),
            config=files["config.json"],
            today=date(2026, 2, 7),
        )
        forfeiture = [event for event in stream["events"] if event["kind"] == "forfeited"]
        assert len(forfeiture) == 1
        assert forfeiture[0]["origin"] == "expiration-engine"
        assert forfeiture[0]["lot_id"] == "t1"
        assert forfeiture[0]["original_lot_id"] == "t1"


class TestStandardProfileSparse:
    def test_standard_profile_sparse_reads_the_ten_hour_final_period_once(self) -> None:
        """Port-in from candidate B: D1 + E14 together — a sparse
        standard-profile Calendar copy reads 160 earned / 243 closing like
        the seeded store, with exactly one final ten-hour movement."""
        base = {
            "config.json": json.loads((FIXTURE / "config.json").read_text(encoding="utf-8")),
            "leave_years/2026.json": json.loads((FIXTURE / "leave_years/2026.json").read_text(encoding="utf-8")),
        }
        base["config.json"]["rules"]["annual"]["standard_schedule_from_leave_year"] = 2026
        sparse = copy.deepcopy(base)
        sparse["leave_years/2026.json"]["transactions"] = [
            row for row in sparse["leave_years/2026.json"]["transactions"] if row.get("source") != "auto_accrual"
        ]
        for files in (base, sparse):
            report = build_report(files, ReportRequest(family="pay_period", year=2026), local_date=FROZEN_DATE)
            assert report.totals["earned"]["annual"] == 160.0
            assert report.totals["balance"]["annual"] == 243.0
            period = pay_period(files, {"year": 2026, "date": "2027-01-09"}, local_date=FROZEN_DATE)
            entry = period["activity"]["movements"]["annual"]
            assert entry["earned"] == 10.0
            assert entry["closing"] == 243.0
            rows = period["activity"]["movements"]["annual"]["rows"]
            ten_rows = [row for row in rows if row["kind"] == "earned" and row["hours"] == 10.0]
            assert len(ten_rows) == 1


# ---------------------------------------------------------------------------
# Round-3 planner gates (A01-A04 recheck, A06, A07)
# ---------------------------------------------------------------------------


def _linked_e06_files() -> dict:
    from test_parental_details_parity import e06_files

    return e06_files()


def _fmla_two_period_store() -> dict:
    """8 h explicit FMLA in PP1 and 8 h in PP2 of the same 12-month window."""
    from useorlose.config import Config

    year = {
        "leave_year": 2026,
        "leave_year_start": "2026-01-11",
        "leave_year_end": "2027-01-09",
        "pay_period_count": 26,
        "pay_periods": __import__("useorlose.payperiods", fromlist=["generate_pay_periods"]).generate_pay_periods(
            date(2026, 1, 11), 26
        ),
        "annual_leave_accrual_hours": 0.0,
        "sick_leave_accrual_hours": 0.0,
        "starting_balances": {},
        "transactions": [
            tx("f1", "2026-01-15", "fmla", "used", 8, scheduled_weekly_hours=40),
            tx("f2", "2026-01-30", "fmla", "used", 8, scheduled_weekly_hours=40),
        ],
        "initialization": {"mode": "manual", "method": "manual", "source_leave_year": None},
    }
    config = Config().model_dump()
    config["rules"]["fmla"]["history_complete_from"] = "2026-01-11"
    return {"config.json": config, "leave_years/2026.json": year}


class TestRound3ReplayCounts:
    def test_typed_report_chart_and_period_are_constant_replays(self, monkeypatch) -> None:
        """A01: on LINKED parental history the per-read counts are constants
        (the resolver's two validations, one replay evaluation and its
        parental internals) — never a per-period recomputation, and zero
        balance-calculator calls."""
        from useorlose import expirations as expirations_module
        from useorlose import parental as parental_module
        from useorlose import report_data as report_data_module

        files = _linked_e06_files()
        syncs = [0]
        parental_evals = [0]
        balance_calls = [0]
        original_sync = expirations_module.synchronize_expirations
        original_parental = parental_module.parental_report

        def counting_sync(*args, **kwargs):
            syncs[0] += 1
            return original_sync(*args, **kwargs)

        def counting_parental(*args, **kwargs):
            parental_evals[0] += 1
            return original_parental(*args, **kwargs)

        def counting_balances(*args, **kwargs):
            balance_calls[0] += 1
            return calculate_balances(*args, **kwargs)

        monkeypatch.setattr(expirations_module, "synchronize_expirations", counting_sync)
        monkeypatch.setattr(parental_module, "parental_report", counting_parental)
        monkeypatch.setattr(report_data_module, "calculate_balances", counting_balances)

        result = build_report(
            files, ReportRequest(family="pay_period", year=2027, cutoff="2027-09-01"), local_date="2027-09-01"
        )
        assert len(result.periods) == 26
        # 2 resolver validations x (1 + 2) + one replay x (1 + 1 + 2) = 10.
        assert syncs[0] == 10, f"syncs {syncs[0]} != 10"
        assert parental_evals[0] == 3, f"parental evals {parental_evals[0]} != 3"
        assert balance_calls[0] == 0

        syncs[0] = parental_evals[0] = balance_calls[0] = 0
        chart = build_report(
            files, ReportRequest(family="balance", category="annual", cutoff="2027-09-01"), local_date="2027-09-01"
        )
        assert len(chart.points) == 26
        assert syncs[0] == 10 and parental_evals[0] == 3 and balance_calls[0] == 0

        syncs[0] = parental_evals[0] = balance_calls[0] = 0
        period = pay_period(files, {"date": "2027-01-24", "daily": True}, local_date="2027-09-01")
        assert len(period["daily_activity"]) == 14
        # 2 validations + one replay + the two result parental payloads.
        assert syncs[0] == 16, f"syncs {syncs[0]} != 16"
        assert parental_evals[0] == 5, f"parental evals {parental_evals[0]} != 5"
        assert balance_calls[0] == 0

    def test_the_report_legacy_rollup_never_recomputes_parental(self, monkeypatch) -> None:
        """A01 source fix: the report's per-period compatibility rollup must
        not evaluate the parental report at all."""
        from useorlose import parental as parental_module

        files = _linked_e06_files()
        snapshot = files["leave_years/2027.json"]
        evals = [0]

        def counting_parental(*args, **kwargs):
            evals[0] += 1
            return parental_module.parental_report(*args, **kwargs)

        monkeypatch.setattr(parental_module, "parental_report", counting_parental)
        calculate_pay_period_activity(snapshot, "2027-01-24", canonical_fmla=False)
        assert evals[0] == 0

    def test_fmla_boundary_slices_at_the_requested_boundary(self) -> None:
        """A01: the month view and the selected period both close PP1 at -8
        (never the horizon's -16) and PP2 at -16."""
        files = _fmla_two_period_store()
        month = month_view(files, {"year": 2026, "month": 1}, local_date="2026-02-01")
        pp1 = next(p for p in month["pay_periods"] if p["number"] == 1)
        pp2 = next(p for p in month["pay_periods"] if p["number"] == 2)
        assert pp1["ending_balances"]["fmla"] == -8.0
        assert pp2["ending_balances"]["fmla"] == -16.0
        selected = pay_period(files, {"date": "2026-01-24"}, local_date="2026-02-01")
        assert selected["ending_balances"]["fmla"] == -8.0
        # The modern PP1 breakdown carries the tracked use with a signed net.
        entry = selected["activity"]["movements"].get("fmla")
        assert entry is not None and entry["used"] == 8.0
        assert entry["net"] == -8.0
        assert entry["tracking"] is True


class TestRound3BoundarySlicing:
    def test_ppl_boundary_matches_the_parental_payload(self) -> None:
        """A02: a 480 h grant with an 8 h use after PP1 closes PP1 at 480 in
        the month view, the selected period and the parental payload — never
        488."""
        from test_parental_details_parity import WEEK, e06_config

        year = {
            "leave_year": 2026,
            "leave_year_start": "2026-01-11",
            "leave_year_end": "2027-01-09",
            "pay_period_count": 26,
            "pay_periods": __import__("useorlose.payperiods", fromlist=["generate_pay_periods"]).generate_pay_periods(
                date(2026, 1, 11), 26
            ),
            "annual_leave_accrual_hours": 0.0,
            "sick_leave_accrual_hours": 0.0,
            "starting_balances": {},
            "transactions": [
                tx("grant", "2026-01-20", "ppl", "earned", 480, scheduled_weekly_hours=WEEK),
                tx("use", "2026-01-30", "ppl", "used", 8, scheduled_weekly_hours=WEEK),
            ],
            "initialization": {"mode": "manual", "method": "manual", "source_leave_year": None},
        }
        files = {"config.json": e06_config(), "leave_years/2026.json": year}
        selected = pay_period(files, {"date": "2026-01-24"}, local_date="2026-01-16")
        assert selected["ending_balances"]["ppl"] == 480.0
        assert selected["parental"]["ppl_available_hours"] == 480.0
        month = month_view(files, {"year": 2026, "month": 1}, local_date="2026-01-16")
        assert next(p for p in month["pay_periods"] if p["number"] == 1)["ending_balances"]["ppl"] == 480.0

    def test_e06_typed_report_shows_the_window_level_expiration(self) -> None:
        """A02: the E06 typed year report explains the 464 -> 0 drop with the
        window-level expiration at the period where it happens."""
        files = _linked_e06_files()
        report = build_report(
            files, ReportRequest(family="pay_period", year=2027, cutoff="2027-09-01"), local_date="2027-09-01"
        )
        expiring = [
            period
            for period in report.periods
            if period["ppl_windows"] and any(window["expired"] for window in period["ppl_windows"])
        ]
        assert len(expiring) == 1
        window = next(window for window in expiring[0]["ppl_windows"] if window["expired"])
        assert window["expired"] == 464.0
        assert window["available_hours"] == 0.0
        assert window["last_eligible_usage_date"] == "2027-08-31"
        assert expiring[0]["balance"]["ppl"] == 0.0
        assert sum(1 for period in report.periods if period["balance"]["ppl"] == 464.0) == 16

    def test_forfeiture_is_horizon_invariant_with_a_later_payout(self) -> None:
        """A02: with the Feb fixture set to forfeit, Feb 6 shows the full
        8 h forfeiture in BOTH the short and the full replay; the later
        payout releases exactly its own four hours."""
        from useorlose.config import Config

        year = {
            "leave_year": 2026,
            "leave_year_start": "2026-01-11",
            "leave_year_end": "2027-01-09",
            "pay_period_count": 26,
            "pay_periods": __import__("useorlose.payperiods", fromlist=["generate_pay_periods"]).generate_pay_periods(
                date(2026, 1, 11), 26
            ),
            "annual_leave_accrual_hours": 0.0,
            "sick_leave_accrual_hours": 0.0,
            "starting_balances": {},
            "transactions": [
                tx(
                    "w1",
                    "2026-02-03",
                    "comp",
                    "earned",
                    8.0,
                    expiration_date="2026-02-05",
                    original_earned_date="2026-02-03",
                ),
                tx("p1", "2026-02-10", "comp", "paid_out", 4.0, earned_transaction_id="w1"),
            ],
            "initialization": {"mode": "manual", "method": "manual", "source_leave_year": None},
        }
        config = Config().model_dump()
        config["rules"]["comp"].update(
            {"expires": True, "expiration_pay_periods_after_earned": 26, "expiration_action": "forfeit"}
        )
        short = resolve_accounting_activity(year, horizon=date(2026, 2, 7), config=config, today=date(2026, 2, 7))
        full = resolve_accounting_activity(year, horizon=date(2027, 1, 9), config=config, today=date(2027, 1, 9))
        for stream in (short, full):
            day = _movements_for_range(stream, "2026-02-06", "2026-02-06", include_rows=False)
            entry = day["movements"]["comp"]
            assert entry["forfeited"] == 8.0, entry
            assert entry["closing"] == 0.0
            _assert_conserved(entry)
        payout_day = _movements_for_range(full, "2026-02-10", "2026-02-10", include_rows=False)["movements"]["comp"]
        assert payout_day["paid_out"] == 4.0
        assert payout_day["forfeited"] == -4.0, "the payout releases exactly its own forfeiture hours"
        assert payout_day["closing"] == 0.0
        assert payout_day["available_closing"] == 0.0
        _assert_conserved(payout_day)


class TestRound3ModernPresentation:
    def test_present_breakdown_forbids_the_gross_fallback(self, tmp_path) -> None:
        """A03: a category missing from a PRESENT breakdown renders as a
        verified zero, never the legacy gross rollup."""
        from typer.testing import CliRunner

        from useorlose.cli import app

        year = {
            "leave_year": 2026,
            "leave_year_start": "2026-01-11",
            "leave_year_end": "2027-01-09",
            "pay_period_count": 26,
            "pay_periods": __import__("useorlose.payperiods", fromlist=["generate_pay_periods"]).generate_pay_periods(
                date(2026, 1, 11), 26
            ),
            "annual_leave_accrual_hours": 0.0,
            "sick_leave_accrual_hours": 0.0,
            "starting_balances": {},
            "transactions": [tx("o1", "2026-01-15", "overtime", "worked", 8.0)],
            "initialization": {"mode": "manual", "method": "manual", "source_leave_year": None},
        }
        base = _scratch_store(tmp_path, year["transactions"])
        result = CliRunner().invoke(
            app, ["activity", "--year", "2026", "--date", "2026-01-15", "--data-dir", str(base)]
        )
        assert result.exit_code == 0, result.output
        # ``worked`` is tracking: the modern breakdown shows verified zeros,
        # never the gross earned=8 rollup.
        assert "earned=0" in result.output
        assert "earned=8" not in result.output

    def test_tracking_use_reports_a_signed_modern_net(self) -> None:
        files = _fmla_two_period_store()
        day = day_activity(files, {"date": "2026-01-15"}, local_date="2026-02-01")
        entry = day["activity"]["movements"]["fmla"]
        assert entry["used"] == 8.0
        assert entry["net"] == -8.0


class TestRound3PartialExpiration:
    def test_partial_use_keeps_the_residual_in_the_upcoming_totals(self) -> None:
        """A04: an 8 h lot with 3 h used before its deadline reports the
        disposition status yet keeps the 5 h residual in the upcoming totals
        (earliest expiration and per-period buckets stay populated)."""
        from useorlose.config import Config

        year = {
            "leave_year": 2026,
            "leave_year_start": "2026-01-11",
            "leave_year_end": "2027-01-09",
            "pay_period_count": 26,
            "pay_periods": __import__("useorlose.payperiods", fromlist=["generate_pay_periods"]).generate_pay_periods(
                date(2026, 1, 11), 26
            ),
            "annual_leave_accrual_hours": 0.0,
            "sick_leave_accrual_hours": 0.0,
            "starting_balances": {},
            "transactions": [
                tx(
                    "c1",
                    "2026-01-20",
                    "comp",
                    "earned",
                    8.0,
                    expiration_date="2026-03-14",
                    original_earned_date="2026-01-20",
                ),
                tx("u1", "2026-02-01", "comp", "used", 3.0, earned_transaction_id="c1"),
            ],
            "initialization": {"mode": "manual", "method": "manual", "source_leave_year": None},
        }
        config = Config().model_dump()
        config["rules"]["comp"].update(
            {"expires": True, "expiration_pay_periods_after_earned": 26, "expiration_action": "warn"}
        )
        files = {"config.json": config, "leave_years/2026.json": year}
        result = expirations(files, {"year": 2026, "as_of": "2026-02-07"}, local_date="2026-02-07")
        (row,) = result["rows"]
        assert row["remaining_hours"] == 5.0
        assert row["status"] == "used"  # the actual disposition
        assert row["action"] == "warn"
        totals = result["totals"]
        assert totals["earliest_expiration_date"] == "2026-03-14"
        assert totals["hours_expiring_within_pay_periods"]["12"] == 5.0


class TestRound3PersistedProvenance:
    def test_synchronize_never_persists_new_provenance_fields(self, tmp_path) -> None:
        """A06: the generated rows keep their pre-existing key set — report
        provenance is read-side only."""
        from useorlose.expirations import synchronize_expirations

        base = _e08_scratch(tmp_path)
        from useorlose.config import Config
        from useorlose.storage import load_json

        ledger = load_json(base / "leave_years" / "2026.json")
        config = Config().model_dump()
        synchronize_expirations(ledger, config, as_of=date(2026, 2, 7))
        for row in ledger["transactions"]:
            if row.get("source") == "expiration-engine":
                assert "origin_transaction_id" not in row
                assert "origin_leave_year" not in row

    def test_extension_write_keeps_the_persisted_key_set(self, tmp_path) -> None:
        """A06: the CLI extension writes the ledger without new provenance
        keys on generated rows."""
        from typer.testing import CliRunner

        from useorlose.cli import app
        from useorlose.storage import load_json

        base = _e08_scratch(tmp_path)
        result = CliRunner().invoke(
            app,
            [
                "expiration-extend",
                "--id",
                "t1",
                "--new-date",
                "2026-04-06",
                "--reason",
                "Synthetic: round-3 provenance check",
                "--data-dir",
                str(base),
            ],
        )
        assert result.exit_code == 0, result.output
        ledger = load_json(base / "leave_years" / "2026.json")
        for row in ledger["transactions"]:
            if row.get("source") == "expiration-engine":
                assert "origin_transaction_id" not in row
                assert "origin_leave_year" not in row


class TestRound3RawInputPurity:
    def test_host_bridge_replays_the_raw_store_bytes_twice(self, tmp_path) -> None:
        """A07: the raw host bridge runs TWICE on the actual raw store file
        text and the RAW replies are byte-identical, without touching the
        tree."""
        base = _e08_scratch(tmp_path)
        wire = {
            "config.json": (base / "config.json").read_text(encoding="utf-8"),
            "leave_years/2026.json": (base / "leave_years" / "2026.json").read_text(encoding="utf-8"),
        }
        before = _tree_hashes(base)
        request = {"operation": "pay_period", "date": "2026-02-07"}
        first_raw = _probe_raw_reply(wire, request, local_date="2026-02-07")
        first = json.loads(first_raw)
        assert first["ok"] is True
        assert first["result"]["activity"]["movements"]["travel_comp"]["forfeited"] == 8.0
        second_raw = _probe_raw_reply(wire, request, local_date="2026-02-07")
        # Byte identity, not just decoded equality.
        assert second_raw == first_raw
        assert json.loads(second_raw) == first
        assert _tree_hashes(base) == before


def _probe_raw_reply(wire_files: dict, request: dict, *, local_date: str) -> str:
    """The RAW bridge reply bytes for one read operation."""
    probe = run_path(str(ROOT / "android" / "bridge" / "src" / "useorlose_probe.py"))
    return probe["call"](
        json.dumps({"schema_version": 1, "local_date": local_date, "files": wire_files, "request": request})
    )
