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

import json
from datetime import date
from hashlib import sha256
from pathlib import Path
from runpy import run_path

import pytest

from leave_year_support import save, tx
from leave_year_support import store as disk_store
from useorlose.config import Config
from useorlose.ledger import MOVEMENT_KINDS, _movements_for_range, resolve_accounting_activity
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
    expected = (
        float(entry["opening"])
        + buckets["earned"]
        + buckets["adjustment"]
        - buckets["used"]
        - buckets["expired"]
        - buckets["forfeited"]
        - buckets["paid_out"]
    )
    assert abs(closing - expected) < EPSILON, f"conservation broke: {entry}"
    assert abs(available_closing - (closing - buckets["availability_only"])) < EPSILON, f"availability broke: {entry}"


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

    def test_stored_partial_three_plus_residual_five_counts_once(self) -> None:
        files = _e08_files([tx("t2", "2026-02-07", "travel_comp", "forfeited", 3.0, earned_transaction_id="t1")])
        result = pay_period(files, {"date": "2026-02-07"}, local_date=FROZEN_DATE)
        entry = result["activity"]["movements"]["travel_comp"]
        assert entry["forfeited"] == 8.0, "stored 3 + residual 5 must total 8, not 11"
        assert entry["closing"] == 0.0
        _assert_conserved(entry)
        origins = {row["origin"] for row in entry["rows"]}
        assert origins == {"recorded", "expiration-engine"}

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
