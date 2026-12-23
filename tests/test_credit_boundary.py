"""Real-balance credit carry cap (D2 / ACCT-004): boundary, branch, CLI, bridge.

The staged E07 cases and the linked-handoff oracles live here. Every store is
synthetic and written under ``tmp_path``; the pinned calendar/carryover
fixtures are never touched. Reads and previews must leave the store files
byte-identical.
"""

from __future__ import annotations

import hashlib
import json
import sys
from datetime import date
from pathlib import Path

import pytest
from typer.testing import CliRunner

from useorlose.cli import app
from useorlose.config import Config
from useorlose.cross_year import derive_carryover, resolve_snapshot
from useorlose.ledger import calculate_balances, credit_boundary_movements, credit_cap_warnings
from useorlose.payperiods import generate_pay_periods
from useorlose.read_api import dated_balance, month_view, pay_period

START = "2026-01-11"
END = "2027-01-09"


def _tx(day, hours, direction="earned", status="reconciled", source="manual", ident=None):
    ident = ident or f"{day.replace('-', '')}-001"
    return {
        "id": ident,
        "date": day,
        "category": "credit",
        "direction": direction,
        "hours": hours,
        "status": status,
        "source": source,
    }


def _config(cap=None, rules=None):
    config = Config().model_dump()
    credit = config["rules"].setdefault("credit", {})
    if cap is not None:
        credit["max_carryover_hours"] = cap
    if rules:
        for category, values in rules.items():
            config["rules"].setdefault(category, {}).update(values)
    return config


def _ledger(*transactions, cap=None, opening=None, periods=True, rules=None, year=2026):
    config = _config(cap=cap, rules=rules)
    ledger = {
        "schema_version": 1,
        "leave_year": year,
        "leave_year_start": START if year == 2026 else "2027-01-10",
        "leave_year_end": END if year == 2026 else "2028-01-08",
        "pay_period_count": 26,
        "pay_periods": (
            generate_pay_periods(date(2026, 1, 11) if year == 2026 else date(2027, 1, 10), 26) if periods else []
        ),
        "starting_balances": {"credit": opening} if opening is not None else {},
        "transactions": list(transactions),
        "initialization": {"mode": "manual", "method": "manual", "source_leave_year": None},
    }
    return ledger, config


def _files(ledger, config):
    return {
        "config.json": json.dumps(config),
        "leave_years/2026.json": json.dumps(ledger),
    }


def _balance(ledger, config, as_of):
    return calculate_balances(ledger, until_date=as_of, credit_config=config)["credit"]


def _tree(base: Path) -> dict[str, str]:
    return {
        str(path.relative_to(base)): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in sorted(base.rglob("*"))
        if path.is_file()
    }


def _store(base: Path, ledger, config):
    (base / "leave_years").mkdir(parents=True, exist_ok=True)
    (base / "config.json").write_text(json.dumps(config), encoding="utf-8")
    (base / "leave_years" / "2026.json").write_text(json.dumps(ledger), encoding="utf-8")


# ---------------------------------------------------------------------------
# E07: the boundary replay on the real balance
# ---------------------------------------------------------------------------


class TestE07Boundary:
    def test_balance_stays_uncapped_through_the_last_day(self):
        ledger, config = _ledger(_tx("2026-01-23", 30))
        assert _balance(ledger, config, "2026-01-24") == 30.0

    def test_balance_is_capped_from_the_next_opening_once(self):
        ledger, config = _ledger(_tx("2026-01-23", 30))
        assert _balance(ledger, config, "2026-01-25") == 24.0
        # Continuing to the next boundary takes no more.
        assert _balance(ledger, config, "2026-02-08") == 24.0
        assert _balance(ledger, config, "2026-12-31") == 24.0

    def test_at_risk_and_reduction_warnings_have_distinct_shapes(self):
        ledger, config = _ledger(_tx("2026-01-23", 30))
        before = credit_cap_warnings(ledger, horizon="2026-01-24", config=config)
        assert len(before) == 1 and before[0]["code"] == "CREDIT_CAP_AT_RISK"
        assert before[0]["boundary"] == "2026-01-24"
        assert before[0]["effective_date"] == "2026-01-25"
        assert before[0]["at_risk_hours"] == 6.0
        assert before[0]["cap"] == 24.0
        after = credit_cap_warnings(ledger, horizon="2026-01-25", config=config)
        assert len(after) == 1 and after[0]["code"] == "CREDIT_CAP_REDUCED"
        assert after[0]["boundary"] == "2026-01-24"
        assert after[0]["effective_date"] == "2026-01-25"
        assert after[0]["reduced_hours"] == 6.0
        # The labels differ: "at risk" before the boundary, "did not carry" after.
        assert "at risk" in before[0]["message"]
        assert "did not carry" in after[0]["message"]
        # Once the boundary passed, no at-risk warning for it remains.
        assert all(row["code"] != "CREDIT_CAP_AT_RISK" for row in after)

    def test_use_before_the_cutoff_reduces_the_loss(self):
        ledger, config = _ledger(_tx("2026-01-23", 30), _tx("2026-01-24", 4, "used"))
        assert _balance(ledger, config, "2026-01-25") == 24.0
        after = credit_cap_warnings(ledger, horizon="2026-01-25", config=config)
        assert after[0]["code"] == "CREDIT_CAP_REDUCED" and after[0]["reduced_hours"] == 2.0

    def test_new_period_use_applies_after_the_reduction(self):
        # Use on the opening day is new-period activity: the cap reduction is
        # computed first, so six hours are still lost and then four are used.
        ledger, config = _ledger(_tx("2026-01-23", 30), _tx("2026-01-25", 4, "used"))
        assert _balance(ledger, config, "2026-01-25") == 20.0
        after = credit_cap_warnings(ledger, horizon="2026-01-25", config=config)
        assert after[0]["reduced_hours"] == 6.0

    @pytest.mark.parametrize("cap,expected,loss", [(20, 20.0, 10.0), (10, 10.0, 20.0)], ids=["cap-20", "part-time-10"])
    def test_lower_caps(self, cap, expected, loss):
        ledger, config = _ledger(_tx("2026-01-23", 30), cap=cap)
        assert _balance(ledger, config, "2026-01-25") == expected
        after = credit_cap_warnings(ledger, horizon="2026-01-25", config=config)
        assert after[0]["reduced_hours"] == loss

    def test_genuine_full_boundary_forfeiture_means_no_synthetic_loss(self):
        ledger, config = _ledger(_tx("2026-01-23", 30), _tx("2026-01-25", 6, "forfeited"))
        movements, _ = credit_boundary_movements(ledger, config=config)
        assert movements[0]["known_disposal"] == 6.0
        assert movements[0]["reduction"] == 0.0
        assert _balance(ledger, config, "2026-01-25") == 24.0
        assert credit_cap_warnings(ledger, horizon="2026-01-25", config=config) == []

    def test_partial_genuine_forfeiture_reduces_the_synthetic_remainder(self):
        ledger, config = _ledger(_tx("2026-01-23", 30), _tx("2026-01-25", 2, "forfeited"))
        movements, _ = credit_boundary_movements(ledger, config=config)
        assert movements[0]["known_disposal"] == 2.0
        assert movements[0]["reduction"] == 4.0
        assert _balance(ledger, config, "2026-01-25") == 24.0
        after = credit_cap_warnings(ledger, horizon="2026-01-25", config=config)
        assert after[0]["reduced_hours"] == 4.0

    def test_planned_boundary_row_is_not_a_recorded_disposal(self):
        ledger, config = _ledger(_tx("2026-01-23", 30), _tx("2026-01-25", 6, "forfeited", status="planned"))
        movements, _ = credit_boundary_movements(ledger, config=config)
        assert movements[0]["known_disposal"] == 0.0
        # The planned row still reduces the raw balance as new-period activity.
        assert _balance(ledger, config, "2026-01-25") == 18.0

    def test_paid_out_boundary_row_is_an_unrelated_payment(self):
        ledger, config = _ledger(_tx("2026-01-23", 30), _tx("2026-01-25", 6, "paid_out"))
        movements, _ = credit_boundary_movements(ledger, config=config)
        assert movements[0]["known_disposal"] == 0.0
        assert movements[0]["reduction"] == 6.0

    def test_future_earn_cannot_fund_an_earlier_day(self):
        ledger, config = _ledger(_tx("2026-01-23", 30), _tx("2026-02-05", 6))
        assert _balance(ledger, config, "2026-01-25") == 24.0
        assert _balance(ledger, config, "2026-02-05") == 30.0
        assert _balance(ledger, config, "2026-02-08") == 24.0

    def test_annual_and_sick_are_unaffected(self):
        ledger, config = _ledger(_tx("2026-01-23", 30), opening=None)
        ledger["starting_balances"] = {"annual": 100.0, "sick": 40.0}
        ledger["transactions"].extend(
            [
                {
                    "id": "a",
                    "date": "2026-01-15",
                    "category": "annual",
                    "direction": "used",
                    "hours": 8.0,
                    "status": "approved",
                    "source": "manual",
                },
                {
                    "id": "s",
                    "date": "2026-01-16",
                    "category": "sick",
                    "direction": "used",
                    "hours": 4.0,
                    "status": "approved",
                    "source": "manual",
                },
            ]
        )
        balances = calculate_balances(ledger, until_date="2026-01-25", credit_config=config)
        assert balances["annual"] == 92.0
        assert balances["sick"] == 36.0
        assert balances["credit"] == 24.0

    def test_historical_force_balance_on_the_boundary_is_authoritative(self):
        ledger, config = _ledger(
            _tx("2026-01-23", 30),
            _tx("2026-01-25", 12, "forced_decrease", source="forced-balance", ident="20260125-900"),
        )
        movements, _ = credit_boundary_movements(ledger, config=config)
        assert movements[0]["force_balanced"] is True
        assert movements[0]["reduction"] == 0.0
        assert _balance(ledger, config, "2026-01-25") == 18.0
        # Later boundaries do not add another loss on top of the restart.
        assert _balance(ledger, config, "2026-02-08") == 18.0
        assert not any(
            row["code"] == "CREDIT_CAP_REDUCED"
            for row in credit_cap_warnings(ledger, horizon="2026-02-08", config=config)
        )

    def test_force_balance_with_same_day_disposal_warns_to_reconcile(self):
        ledger, config = _ledger(
            _tx("2026-01-23", 30),
            _tx("2026-01-25", 6, "forfeited"),
            _tx("2026-01-25", 6, "forced_decrease", source="forced-balance", ident="20260125-901"),
        )
        movements, _ = credit_boundary_movements(ledger, config=config)
        assert movements[0]["force_conflict"] is True
        warnings = credit_cap_warnings(ledger, horizon="2026-01-25", config=config)
        assert any(row["code"] == "CREDIT_CAP_RECONCILE" for row in warnings)

    def test_empty_periods_leave_the_balance_uncapped_with_a_schedule_warning(self):
        ledger, config = _ledger(_tx("2026-01-23", 30), periods=False)
        assert _balance(ledger, config, "2026-01-25") == 30.0
        warnings = credit_cap_warnings(ledger, horizon="2026-01-25", config=config)
        assert any(row["code"] == "CREDIT_CAP_NO_SCHEDULE" for row in warnings)

    def test_no_credit_activity_means_no_warnings_even_without_a_schedule(self):
        ledger, config = _ledger(periods=False)
        assert credit_boundary_movements(ledger, config=config) == ([], None)
        assert credit_cap_warnings(ledger, horizon="2026-01-25", config=config) == []

    def test_missing_cap_uses_the_24_hour_default(self):
        config = _config()
        config["rules"]["credit"].pop("max_carryover_hours")
        ledger = _ledger(_tx("2026-01-23", 30))[0]
        assert _balance(ledger, config, "2026-01-25") == 24.0

    def test_zero_cap_is_valid_and_leaves_nothing(self):
        ledger, config = _ledger(_tx("2026-01-23", 30), cap=0)
        assert _balance(ledger, config, "2026-01-25") == 0.0

    def test_invalid_saved_cap_warns_and_stays_uncapped(self):
        config = _config()
        config["rules"]["credit"]["max_carryover_hours"] = float("nan")
        ledger = _ledger(_tx("2026-01-23", 30))[0]
        assert _balance(ledger, config, "2026-01-25") == 30.0
        warnings = credit_cap_warnings(ledger, horizon="2026-01-25", config=config)
        assert any(row["code"] == "CREDIT_CAP_INVALID" for row in warnings)

    def test_credit_disabled_by_policy_skips_the_cap(self):
        config = _config()
        config["rules"]["credit"]["enabled"] = False
        ledger = _ledger(_tx("2026-01-23", 30))[0]
        assert _balance(ledger, config, "2026-01-25") == 30.0
        assert credit_cap_warnings(ledger, horizon="2026-01-25", config=config) == []

    def test_usable_when_policy_does_not_change_the_boundary(self):
        # Date-only replay: usable_when never reinterprets payroll eligibility.
        config = _config()
        config["rules"]["credit"]["usable_when"] = "same_day"
        ledger = _ledger(_tx("2026-01-23", 30))[0]
        assert _balance(ledger, config, "2026-01-25") == 24.0


# ---------------------------------------------------------------------------
# The final leave-year boundary is conveyed by the carryover, exactly once
# ---------------------------------------------------------------------------


class TestYearEndHandoff:
    def test_close_30_opens_linked_24_once(self, tmp_path):
        # 30 earned in the final period: no in-year boundary passes after it,
        # so the close reads 30 and the year-end carryover reduces once to 24.
        ledger, config = _ledger(_tx("2027-01-08", 30))
        assert _balance(ledger, config, "2027-01-09") == 30.0
        assert not any(
            row["code"] in {"CREDIT_CAP_AT_RISK", "CREDIT_CAP_REDUCED"}
            for row in credit_cap_warnings(ledger, horizon="2027-01-09", config=config)
        )
        target, summary = derive_carryover(ledger, 2027, config)
        assert summary["opening_balances"]["credit"] == 24.0
        credit_adjustments = [row for row in summary["adjustments"] if row["category"] == "credit"]
        assert sum(row["hours"] for row in credit_adjustments) == 6.0
        # The linked opening counts once and is not reduced again in-year.
        assert calculate_balances(target, until_date="2027-01-10", credit_config=config)["credit"] == 24.0

    def test_stale_link_recomputes_16_not_old_22(self, tmp_path):
        # Source: 30 earned Jan 23, capped to 24 at the first boundary, then
        # 8 used in the next period: the close is 16, not the legacy 22.
        source, config = _ledger(_tx("2026-01-23", 30), _tx("2026-02-10", 8, "used", ident="20260210-001"))
        first_target, first_summary = derive_carryover(source, 2027, config)
        assert first_summary["opening_balances"]["credit"] == 16.0
        assert first_summary["opening_balances"]["credit"] != 22.0
        # Store the successor as generated before the source got its use row,
        # then add the use row and resolve: the stored 24-opening is replaced
        # by the recomputed 16 only for the generator-owned opening.
        old_target, _ = derive_carryover(_ledger(_tx("2026-01-23", 30))[0], 2027, config)
        _store(tmp_path, source, config)
        (tmp_path / "leave_years" / "2027.json").write_text(json.dumps(old_target), encoding="utf-8")
        before = _tree(tmp_path)
        resolved = resolve_snapshot(tmp_path, 2027)
        assert any(row["code"] == "STALE_CARRYOVER" for row in resolved.warnings)
        assert calculate_balances(resolved, until_date="2027-01-10")["credit"] == 16.0
        assert _tree(tmp_path) == before

    def test_linked_successor_with_unchanged_source_keeps_its_opening(self, tmp_path):
        source, config = _ledger(_tx("2026-01-23", 30))
        target, _ = derive_carryover(source, 2027, config)
        _store(tmp_path, source, config)
        (tmp_path / "leave_years" / "2027.json").write_text(json.dumps(target), encoding="utf-8")
        resolved = resolve_snapshot(tmp_path, 2027)
        assert not any(row["code"] == "STALE_CARRYOVER" for row in resolved.warnings)
        assert calculate_balances(resolved, until_date="2027-01-10")["credit"] == 24.0

    def test_TEST_116_annual_cap_exact_and_fractional(self):
        # 240 closes with zero excess; 240.5 closes with exactly 0.5 excess.
        # Carry math keeps the stored precision: no rounding anywhere.
        ledger, config = _ledger()
        ledger["starting_balances"] = {"annual": 240.5}
        _, summary = derive_carryover(ledger, 2027, config)
        assert summary["opening_balances"]["annual"] == 240.0
        annual = [row for row in summary["adjustments"] if row["category"] == "annual"]
        assert sum(row["hours"] for row in annual) == 0.5
        ledger["starting_balances"] = {"annual": 240.0}
        _, summary = derive_carryover(ledger, 2027, config)
        assert summary["opening_balances"]["annual"] == 240.0
        annual = [row for row in summary["adjustments"] if row["category"] == "annual"]
        assert sum(row["hours"] for row in annual) == 0.0

    def test_TEST_124_credit_245_closes_24_with_exact_half_hour_excess(self):
        # 24.5 earned in the final period: 24 opens, exactly 0.5 excess, and
        # the fractional loss is never rounded away or doubled.
        ledger, config = _ledger(_tx("2027-01-08", 24.5))
        assert _balance(ledger, config, "2027-01-09") == 24.5
        _, summary = derive_carryover(ledger, 2027, config)
        assert summary["opening_balances"]["credit"] == 24.0
        credit = [row for row in summary["adjustments"] if row["category"] == "credit"]
        assert sum(row["hours"] for row in credit) == 0.5


# ---------------------------------------------------------------------------
# Planner and real views agree on the same replay
# ---------------------------------------------------------------------------


class TestPlannerAgreement:
    def test_simulation_rows_match_the_real_replay(self):
        from useorlose.credit_caps import simulate_credit_caps

        work = {
            "snapshot_rules": _config(),
            "transactions": [_tx("2026-01-23", 30)],
            "pay_periods": generate_pay_periods(date(2026, 1, 11), 26),
        }
        rows = simulate_credit_caps(work, cutoff="2026-01-11", horizon="2026-02-28")
        ledger, config = _ledger(_tx("2026-01-23", 30))
        movements, _ = credit_boundary_movements(ledger, config=config)
        assert rows[0]["pre_cap_balance"] == movements[0]["pre_cap_balance"] == 30.0
        assert rows[0]["prospective_loss"] == movements[0]["reduction"] == 6.0
        # The simulation never appends a second reduction into the copy.
        assert [row for row in work["transactions"] if row.get("source") == "credit-cap-engine"] == []


# ---------------------------------------------------------------------------
# Read facade: dated_balance, pay_period, month_view warnings
# ---------------------------------------------------------------------------


class TestReadFacadeWarnings:
    def _store_files(self):
        ledger, config = _ledger(_tx("2026-01-23", 30))
        files = {
            "config.json": config,
            "leave_years/2026.json": ledger,
        }
        return files

    def test_dated_balance_carries_structured_warnings(self):
        files = self._store_files()
        before = json.dumps(files, sort_keys=True)
        result = dated_balance(files, {"year": 2026, "as_of": "2026-01-25"}, local_date="2026-01-16")
        assert result["balances"]["credit"] == 24.0
        codes = [row["code"] for row in result["warnings"]]
        assert "CREDIT_CAP_REDUCED" in codes
        assert "CREDIT_CAP_AT_RISK" not in codes
        assert json.dumps(files, sort_keys=True) == before
        before_day = dated_balance(files, {"year": 2026, "as_of": "2026-01-24"}, local_date="2026-01-16")
        assert before_day["balances"]["credit"] == 30.0
        assert [row["code"] for row in before_day["warnings"]] == ["CREDIT_CAP_AT_RISK"]

    def test_pay_period_carries_warnings_for_the_period_end(self):
        files = self._store_files()
        result = pay_period(files, {"year": 2026, "date": "2026-01-24"}, local_date="2026-01-16")
        assert result["ending_balances"]["credit"] == 30.0
        assert any(row["code"] == "CREDIT_CAP_AT_RISK" for row in result["warnings"])

    def test_month_view_carries_warnings_through_today(self):
        files = self._store_files()
        result = month_view(files, {"year": 2026, "month": 2}, local_date="2026-02-05")
        assert result["balance_as_of_today"]["balances"]["credit"] == 24.0
        assert any(row["code"] == "CREDIT_CAP_REDUCED" for row in result["warnings"])
        assert any(row["code"] == "CREDIT_CAP_REDUCED" for row in result["balance_as_of_today"]["warnings"])


# ---------------------------------------------------------------------------
# CLI, bridge and desktop-surface delivery
# ---------------------------------------------------------------------------


class TestDeliverySurfaces:
    def _fixture(self, tmp_path):
        ledger, config = _ledger(_tx("2026-01-23", 30))
        _store(tmp_path, ledger, config)
        return _tree(tmp_path)

    def test_cli_json_and_text_show_the_warning_once(self, tmp_path):
        before = self._fixture(tmp_path)
        result = CliRunner().invoke(
            app, ["balance", "--year", "2026", "--as-of", "2026-01-25", "--json", "--data-dir", str(tmp_path)]
        )
        assert result.exit_code == 0, result.output
        payload = json.loads(result.output)
        assert payload["balances"]["credit"] == 24.0
        reduced = [row for row in payload["warnings"] if row["code"] == "CREDIT_CAP_REDUCED"]
        assert len(reduced) == 1 and reduced[0]["reduced_hours"] == 6.0
        text = CliRunner().invoke(
            app, ["balance", "--year", "2026", "--as-of", "2026-01-25", "--data-dir", str(tmp_path)]
        )
        assert text.exit_code == 0
        assert "CREDIT_CAP_REDUCED" in text.output
        assert text.output.count("CREDIT_CAP_REDUCED") == 1
        assert _tree(tmp_path) == before

    def test_bridge_dated_balance_matches_the_cli(self, tmp_path):
        from pathlib import Path as P
        from runpy import run_path

        before = self._fixture(tmp_path)
        probe = run_path(str(P(__file__).resolve().parent.parent / "android" / "bridge" / "src" / "useorlose_probe.py"))
        files = {
            path.relative_to(tmp_path).as_posix(): path.read_text(encoding="utf-8") for path in tmp_path.rglob("*.json")
        }
        bridge = json.loads(
            probe["call"](
                json.dumps(
                    {
                        "schema_version": 1,
                        "local_date": "2026-01-25",
                        "files": files,
                        "request": {"operation": "dated_balance", "year": 2026, "as_of": "2026-01-25"},
                    }
                )
            )
        )
        assert bridge["ok"], bridge
        result = bridge["result"]
        assert result["balances"]["credit"] == 24.0
        reduced = [row for row in result["warnings"] if row["code"] == "CREDIT_CAP_REDUCED"]
        assert len(reduced) == 1 and reduced[0]["reduced_hours"] == 6.0
        assert _tree(tmp_path) == before

    @pytest.mark.skipif(
        sys.platform == "win32",
        reason=(
            "Hangs the Windows CI runner at this exact test (qtbot/Qt offscreen interaction): "
            "two deterministic hangs at the same collection position, 2026-12-23, "
            "Windows Server 2025 image. The unchanged QPainter charting tests on the same "
            "runner complete fine, so the skip is scoped to this test's GUI machinery. "
            "Qt warning rendering stays covered on ubuntu-latest (offscreen, real backend) "
            "and by the connected Android CreditCarryBoundaryTest. Re-enable when a real "
            "Windows run can verify."
        ),
    )
    def test_desktop_balance_snapshot_shows_the_warning(self, tmp_path, qtbot, monkeypatch):
        import json as jsonlib
        import subprocess
        from pathlib import Path as P
        from shutil import which

        from useorlose_gui.backend import BackendOptions, UseOrLoseBackend
        from useorlose_gui.main_window import MainWindow

        before = self._fixture(tmp_path)

        def cli_has_credit_warnings(executable: str) -> bool:
            """A bounded probe: does this CLI build carry the new warning?"""
            result = subprocess.run(
                [
                    executable,
                    "balance",
                    "--year",
                    "2026",
                    "--as-of",
                    "2026-01-25",
                    "--json",
                    "--data-dir",
                    str(tmp_path),
                ],
                capture_output=True,
                encoding="utf-8",
                errors="replace",
                timeout=30,
                check=False,
            )
            if result.returncode != 0:
                return False
            try:
                payload = jsonlib.loads(result.stdout)
            except jsonlib.JSONDecodeError:
                return False
            return any(row.get("code") == "CREDIT_CAP_REDUCED" for row in payload.get("warnings", []))

        # Prefer the installed console script (on CI it is the freshly
        # installed candidate). A local runner's installed binary can predate
        # the candidate; probe it and fall back to a POSIX launcher of this
        # worktree's source. Windows without a fresh installed script skips.
        cli_executable = which("use-or-lose")
        if cli_executable is None or not cli_has_credit_warnings(cli_executable):
            if sys.platform == "win32":
                pytest.skip("use-or-lose backend executable unavailable on this runner")
            src = P(__file__).resolve().parent.parent / "src"
            # The shim lives outside the store so the byte tree stays clean.
            shim = tmp_path.with_name(tmp_path.name + "-shim")
            shim.write_text(f'#!/bin/sh\nexec {sys.executable} -m useorlose "$@"\n', encoding="utf-8")
            shim.chmod(0o755)
            monkeypatch.setenv("PYTHONPATH", str(src))
            cli_executable = str(shim)
        backend = UseOrLoseBackend(BackendOptions(useorlose_path=str(cli_executable), data_dir=str(tmp_path)))
        monkeypatch.setattr(MainWindow, "_backend", lambda self: backend)
        window = MainWindow()
        qtbot.addWidget(window)
        window.start_initial_load()
        qtbot.waitUntil(lambda: window.balance_snapshot is not None, timeout=30000)
        codes = [row.get("code") for row in window.balance_snapshot.get("warnings", [])]
        assert "CREDIT_CAP_REDUCED" in codes
        assert window.balance_snapshot["balances"]["credit"] == 24.0
        assert _tree(tmp_path) == before

    def test_settings_preview_returns_config_only_and_preserves_yearly_bytes(self, tmp_path):
        from android_bridge_support import bridge_call

        before = self._fixture(tmp_path)
        files = {
            path.relative_to(tmp_path).as_posix(): path.read_text(encoding="utf-8") for path in tmp_path.rglob("*.json")
        }
        preview = bridge_call(
            "maintenance",
            files=files,
            operation="settings_preview",
            today="2026-01-25",
            changes={"rules.credit.max_carryover_hours": {"op": "set", "value": 20}},
        )
        assert preview["ok"], preview
        assert set(preview["result"]["files"]) == {"config.json"}
        assert _tree(tmp_path) == before
        review = {row["field"]: row for row in preview["result"]["preview"]["review"]}
        assert review["rules.credit.max_carryover_hours"]["after"]["value"] == 20
        # A preview that declines to change anything writes no files.
        no_op = bridge_call(
            "maintenance",
            files=files,
            operation="settings_preview",
            today="2026-01-25",
            changes={"rules.credit.max_carryover_hours": {"op": "set", "value": 24}},
        )
        assert no_op["ok"] and no_op["result"]["files"] == {}
        assert _tree(tmp_path) == before

    def test_credit_cap_settings_refuse_bad_values(self, tmp_path):
        from android_bridge_support import bridge_call

        before = self._fixture(tmp_path)
        files = {
            path.relative_to(tmp_path).as_posix(): path.read_text(encoding="utf-8") for path in tmp_path.rglob("*.json")
        }
        for bad in (True, None, float("nan"), "300", -1):
            refused = bridge_call(
                "maintenance",
                files=files,
                operation="settings_preview",
                today="2026-01-25",
                changes={"rules.credit.max_carryover_hours": {"op": "set", "value": bad}},
            )
            assert not refused["ok"], bad
            assert refused["error"]["code"] == "SETTINGS_INVALID_HOURS", bad
        no_cap = bridge_call(
            "maintenance",
            files=files,
            operation="settings_preview",
            today="2026-01-25",
            changes={"rules.credit.max_carryover_hours": {"op": "no_cap"}},
        )
        assert not no_cap["ok"] and no_cap["error"]["code"] == "SETTINGS_INVALID_ACTION"
        assert _tree(tmp_path) == before
