"""H-7 / ACCT-005: one scheduled year-end forecast shared by phone and CLI.

The scheduled year-end scenario resolves one private year snapshot with one
named leave-year-end horizon and one injected local day. It counts every
effective scheduled ordinary transaction through the inclusive close (denied,
cancelled and void rows never count) and applies the accrual, expiration and
cap rules for that horizon. The accrual-only projection stays available under
``balance --project`` / ``--project-to`` without ``--use-or-lose``: accruals
and expiry/PPL windows progress to the resolved horizon while future ordinary
use (including PPL/FMLA use) stays frozen at the as-of cutoff.

E02: 2026 opening 100, 26 x 8 accrual, 24 used Mar 4, 8 planned Dec 30, as-of
Dec 20. Both CLI forms, the bridge (phone) and the month payload show 276
ending / 240 carried / 36 at risk; cancelling the future 8 gives 284 / 240 /
44, and the named accrual-only projection holds the plan at 284 / 240 / 44.
E11: ``balance --year 2027 --as-of 2027-01-10 --project --json`` with the
default horizon Jan 8 2028 and the E06 PPL grant closed Sep 1 2027: main 0,
detail available/usable 0 (never 472/0).

Every store here is synthetic and written under ``tmp_path``; reads must leave
the files byte-identical.
"""

from __future__ import annotations

import json
from copy import deepcopy
from datetime import date
from pathlib import Path
from runpy import run_path

import pytest
from typer.testing import CliRunner

from useorlose.cli import app
from useorlose.config import Config
from useorlose.payperiods import generate_pay_periods
from useorlose.read_api import ReadApiError, dated_balance, month_view, read, scheduled_year_end

ROOT = Path(__file__).resolve().parent.parent
PROBE_PATH = ROOT / "android" / "bridge" / "src" / "useorlose_probe.py"

E02_START = "2026-01-11"
E02_END = "2027-01-09"
E02_AS_OF = "2026-12-20"


def _e02_config() -> dict:
    config = Config().model_dump()
    config["defaults"]["annual_leave_accrual_hours"] = 8.0
    config["defaults"]["sick_leave_accrual_hours"] = 0.0
    return config


def _e02_ledger(with_plan: bool = True) -> dict:
    transactions = [
        {
            "id": "20260304-001",
            "date": "2026-03-04",
            "category": "annual",
            "direction": "used",
            "hours": 24.0,
            "status": "approved",
            "source": "manual",
        }
    ]
    if with_plan:
        transactions.append(
            {
                "id": "20261230-001",
                "date": "2026-12-30",
                "category": "annual",
                "direction": "used",
                "hours": 8.0,
                "status": "planned",
                "source": "manual",
            }
        )
    ledger = {
        "schema_version": 1,
        "leave_year": 2026,
        "leave_year_start": E02_START,
        "leave_year_end": E02_END,
        "pay_period_count": 26,
        "pay_periods": generate_pay_periods(date(2026, 1, 11), 26),
        "annual_leave_accrual_hours": 8.0,
        "sick_leave_accrual_hours": 0.0,
        "starting_balances": {"annual": 100.0},
        "transactions": transactions,
        "initialization": {"mode": "manual", "method": "manual", "source_leave_year": None},
    }
    # Real stores seed their automatic accruals on init; mirror that so the
    # month payload's accrual-only alias sees the same posted rows as the CLI.
    from useorlose.ledger import ensure_automatic_accruals

    ensure_automatic_accruals(ledger, E02_AS_OF)
    return ledger


def _e02_files(with_plan: bool = True) -> dict:
    return {"config.json": _e02_config(), "leave_years/2026.json": _e02_ledger(with_plan)}


def _store(tmp_path: Path, files: dict) -> dict:
    for name, value in files.items():
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(value, indent=2), encoding="utf-8")
    return files


def _tree(tmp_path: Path) -> dict:
    return {
        path.relative_to(tmp_path).as_posix(): path.read_text(encoding="utf-8")
        for path in sorted(tmp_path.rglob("*.json"))
    }


def _cli(*args: str) -> dict:
    result = CliRunner().invoke(app, [*args, "--json"])
    assert result.exit_code == 0, result.output
    return json.loads(result.output)


def _bridge(files: dict, request: dict, local_date: str) -> dict:
    probe = run_path(str(PROBE_PATH))
    return json.loads(
        probe["call"](json.dumps({"schema_version": 1, "local_date": local_date, "files": files, "request": request}))
    )


def _assert_e02(result: dict, annual: float, carry: float, risk: float) -> None:
    assert result["scenario"] == "scheduled_year_end"
    assert result["project_to"] == E02_END
    assert result["balances"]["annual"] == annual
    assert result["use_or_lose"]["carryover_limit"] == 240.0
    assert result["use_or_lose"]["annual_carryover"] == carry
    assert result["use_or_lose"]["use_or_lose"] == risk


# ---- E02: the scheduled scenario on every surface --------------------------


def test_e02_scheduled_year_end_read_api(tmp_path: Path) -> None:
    files = _e02_files()
    before = deepcopy(files)
    result = scheduled_year_end(files, {"year": 2026, "as_of": E02_AS_OF}, local_date=E02_AS_OF)
    _assert_e02(result, 276.0, 240.0, 36.0)
    assert result["use_or_lose"]["loss_state"] == "projected_risk"
    assert files == before


def test_e02_both_cli_forms_agree(tmp_path: Path) -> None:
    _store(tmp_path, _e02_files())
    before = _tree(tmp_path)

    balance_form = _cli("balance", "--year", "2026", "--as-of", E02_AS_OF, "--use-or-lose", "--data-dir", str(tmp_path))
    use_or_lose_form = _cli("use-or-lose", "--year", "2026", "--data-dir", str(tmp_path))

    assert balance_form["scenario"] == "scheduled_year_end"
    assert balance_form["as_of"] == E02_AS_OF
    assert balance_form["project_to"] == E02_END
    assert balance_form["balances"]["annual"] == 276.0
    assert balance_form["use_or_lose"]["annual_carryover"] == 240.0
    assert balance_form["use_or_lose"]["use_or_lose"] == 36.0

    # The dedicated command reads as of the close itself: same scenario, and
    # its as-of is the inclusive close, still projected (not yet recorded).
    assert use_or_lose_form["scenario"] == "scheduled_year_end"
    assert use_or_lose_form["as_of"] == E02_END
    assert use_or_lose_form["balances"]["annual"] == 276.0
    assert use_or_lose_form["use_or_lose"]["annual_carryover"] == 240.0
    assert use_or_lose_form["use_or_lose"]["use_or_lose"] == 36.0
    assert use_or_lose_form["use_or_lose"]["loss_state"] == "projected_risk"
    assert _tree(tmp_path) == before


def test_e02_cli_text_labels_the_scheduled_forecast(tmp_path: Path) -> None:
    _store(tmp_path, _e02_files())
    before = _tree(tmp_path)
    result = CliRunner().invoke(
        app, ["balance", "--year", "2026", "--as-of", E02_AS_OF, "--use-or-lose", "--data-dir", str(tmp_path)]
    )
    assert result.exit_code == 0, result.output
    assert f"Scheduled year-end forecast for 2026 through the leave-year close {E02_END}:" in result.output
    assert "annual: 276.00" in result.output
    assert "Carryover limit: 240.00" in result.output
    assert "Projected annual carryover: 240.00" in result.output
    assert "Projected use-or-lose: 36.00" in result.output
    assert _tree(tmp_path) == before


def test_e02_bridge_and_month_payload_match_the_cli(tmp_path: Path) -> None:
    files = _e02_files()
    before = deepcopy(files)
    envelope = _bridge(
        {name: json.dumps(value) for name, value in files.items()},
        {"operation": "scheduled_year_end", "year": 2026, "as_of": E02_AS_OF},
        E02_AS_OF,
    )
    assert envelope["ok"] is True, envelope
    _assert_e02(envelope["result"], 276.0, 240.0, 36.0)

    month = month_view(files, {"year": 2026, "month": 1}, local_date=E02_AS_OF)
    assert month["scheduled_year_end"]["scenario"] == "scheduled_year_end"
    assert month["scheduled_year_end"]["project_to"] == E02_END
    assert month["scheduled_year_end"]["balances"]["annual"] == 276.0
    assert month["scheduled_year_end"]["use_or_lose"]["annual_carryover"] == 240.0
    assert month["scheduled_year_end"]["use_or_lose"]["use_or_lose"] == 36.0
    # The accrual-only alias inside the month payload keeps holding the plan.
    assert month["projected_balance"]["balances"]["annual"] == 284.0
    assert month["projected_balance"]["use_or_lose"]["use_or_lose"] == 44.0
    assert files == before


def test_e02_read_dispatch_serves_scheduled_year_end(tmp_path: Path) -> None:
    files = _e02_files()
    envelope = read(files, {"operation": "scheduled_year_end", "year": 2026, "as_of": E02_AS_OF}, local_date=E02_AS_OF)
    assert envelope["schema_version"] == 1 and envelope["ok"] is True
    _assert_e02(envelope["result"], 276.0, 240.0, 36.0)


def test_e02_cancelling_the_future_plan_updates_the_risk(tmp_path: Path) -> None:
    files = _e02_files(with_plan=False)
    before = deepcopy(files)
    result = scheduled_year_end(files, {"year": 2026, "as_of": E02_AS_OF}, local_date=E02_AS_OF)
    _assert_e02(result, 284.0, 240.0, 44.0)
    assert files == before

    _store(tmp_path, _e02_files(with_plan=False))
    tree_before = _tree(tmp_path)
    payload = _cli("balance", "--year", "2026", "--as-of", E02_AS_OF, "--use-or-lose", "--data-dir", str(tmp_path))
    assert payload["balances"]["annual"] == 284.0
    assert payload["use_or_lose"]["annual_carryover"] == 240.0
    assert payload["use_or_lose"]["use_or_lose"] == 44.0
    assert _tree(tmp_path) == tree_before


def test_e02_denied_cancelled_and_void_rows_never_count(tmp_path: Path) -> None:
    files = _e02_files()
    files["leave_years/2026.json"]["transactions"].extend(
        [
            {
                "id": "20261231-001",
                "date": "2026-12-31",
                "category": "annual",
                "direction": "used",
                "hours": 16.0,
                "status": "denied",
                "source": "manual",
            },
            {
                "id": "20270102-001",
                "date": "2027-01-02",
                "category": "annual",
                "direction": "used",
                "hours": 16.0,
                "status": "cancelled",
                "source": "manual",
            },
            {
                "id": "20270103-001",
                "date": "2027-01-03",
                "category": "annual",
                "direction": "used",
                "hours": 16.0,
                "status": "planned",
                "source": "manual",
                "void": True,
            },
        ]
    )
    before = deepcopy(files)
    result = scheduled_year_end(files, {"year": 2026, "as_of": E02_AS_OF}, local_date=E02_AS_OF)
    _assert_e02(result, 276.0, 240.0, 36.0)
    assert files == before


def test_e02_on_the_closing_day_and_the_following_day(tmp_path: Path) -> None:
    files = _e02_files()
    before = deepcopy(files)
    closing = scheduled_year_end(files, {"year": 2026, "as_of": E02_END}, local_date=E02_END)
    following = scheduled_year_end(files, {"year": 2026, "as_of": "2027-01-10"}, local_date="2027-01-10")
    # The hours are identical; the closing day is still a projected risk and
    # the following calendar day is a recorded loss.
    assert closing["balances"]["annual"] == following["balances"]["annual"] == 276.0
    assert closing["use_or_lose"]["use_or_lose"] == following["use_or_lose"]["use_or_lose"] == 36.0
    assert closing["use_or_lose"]["loss_state"] == "projected_risk"
    assert following["use_or_lose"]["loss_state"] == "recorded_loss"
    assert files == before

    _store(tmp_path, _e02_files())
    tree_before = _tree(tmp_path)
    text = CliRunner().invoke(
        app,
        ["balance", "--year", "2026", "--as-of", "2027-01-10", "--use-or-lose", "--data-dir", str(tmp_path)],
    )
    assert text.exit_code == 0, text.output
    assert "Recorded year-end loss: 36.00" in text.output
    assert _tree(tmp_path) == tree_before


# ---- the accrual-only alias stays available and labeled --------------------


def test_e02_accrual_only_projection_holds_the_plan(tmp_path: Path) -> None:
    files = _e02_files()
    before = deepcopy(files)
    named = dated_balance(files, {"year": 2026, "as_of": E02_AS_OF, "project": True}, local_date=E02_AS_OF)
    assert named["scenario"] == "accrual_only"
    assert named["project_to"] == E02_END
    assert named["balances"]["annual"] == 284.0
    assert named["use_or_lose"] is None
    assert files == before

    _store(tmp_path, _e02_files())
    tree_before = _tree(tmp_path)
    payload = _cli("balance", "--year", "2026", "--as-of", E02_AS_OF, "--project", "--data-dir", str(tmp_path))
    assert payload["scenario"] == "accrual_only"
    assert payload["balances"]["annual"] == 284.0
    assert payload["use_or_lose"] is None
    assert _tree(tmp_path) == tree_before


def test_unprojected_dated_balance_shape_is_unchanged(tmp_path: Path) -> None:
    files = _e02_files()
    before = deepcopy(files)
    result = dated_balance(files, {"year": 2026, "as_of": E02_AS_OF}, local_date=E02_AS_OF)
    assert "scenario" not in result
    assert result["projected"] is False
    assert result["project_to"] is None
    assert result["use_or_lose"] is None
    assert files == before


def test_use_or_lose_with_a_non_year_end_target_is_a_typed_error(tmp_path: Path) -> None:
    files = _e02_files()
    before = deepcopy(files)
    with pytest.raises(ReadApiError) as info:
        dated_balance(
            files,
            {"year": 2026, "as_of": E02_AS_OF, "use_or_lose": True, "project_to": "2026-06-30"},
            local_date=E02_AS_OF,
        )
    assert info.value.code == "YEAR_END_HORIZON_MISMATCH"
    assert info.value.field == "project_to"
    message = str(info.value)
    # The message names the two separate commands so the boundary is usable:
    # 'balance --project' / 'balance --project-to' (accrual-only) versus the
    # year-end 'use-or-lose' command / '--use-or-lose' flag. The quoted
    # accrual-only form is asserted literally so a combined command name can
    # never sneak back in (planner R3 finding).
    assert "use-or-lose" in message
    assert "--use-or-lose" in message
    assert "'balance --project' or 'balance --project-to'" in message
    assert files == before

    _store(tmp_path, _e02_files())
    tree_before = _tree(tmp_path)
    result = CliRunner().invoke(
        app,
        [
            "balance",
            "--year",
            "2026",
            "--as-of",
            E02_AS_OF,
            "--use-or-lose",
            "--project-to",
            "2026-06-30",
            "--data-dir",
            str(tmp_path),
            "--json",
        ],
    )
    assert result.exit_code == 8
    assert "YEAR_END_HORIZON_MISMATCH" in result.output
    assert _tree(tmp_path) == tree_before


def test_use_or_lose_with_the_real_year_end_target_agrees(tmp_path: Path) -> None:
    files = _e02_files()
    explicit = dated_balance(
        files,
        {"year": 2026, "as_of": E02_AS_OF, "use_or_lose": True, "project_to": E02_END},
        local_date=E02_AS_OF,
    )
    implicit = dated_balance(files, {"year": 2026, "as_of": E02_AS_OF, "use_or_lose": True}, local_date=E02_AS_OF)
    assert explicit["scenario"] == implicit["scenario"] == "scheduled_year_end"
    assert explicit["balances"] == implicit["balances"]
    assert explicit["use_or_lose"] == implicit["use_or_lose"]


# ---- the carryover preview is a parity oracle, not a second forecast --------


def test_e02_carryover_preview_agrees_with_the_forecast(tmp_path: Path) -> None:
    files = _e02_files()
    before = deepcopy(files)
    _store(tmp_path, files)
    tree_before = _tree(tmp_path)
    preview = _cli("rollover", "--from-year", "2026", "--to-year", "2027", "--preview", "--data-dir", str(tmp_path))
    assert preview["opening_balances"]["annual"] == 240.0
    scheduled = scheduled_year_end(files, {"year": 2026, "as_of": E02_AS_OF}, local_date=E02_AS_OF)
    assert scheduled["balances"]["annual"] == 276.0
    assert scheduled["use_or_lose"]["annual_carryover"] == preview["opening_balances"]["annual"] == 240.0
    assert scheduled["use_or_lose"]["use_or_lose"] == 36.0
    assert files == before
    assert _tree(tmp_path) == tree_before


# ---- E11: the default projected horizon closes the PPL grant ----------------


def _e11_files() -> dict:
    """E06 lineage: 40 h tour, 480 h PPL grant Sep 1 2026, 8 used Oct 5, 8
    used Jan 11 in the linked 2027. The 2027 year runs Jan 10 2027 through
    Jan 8 2028; the grant's last eligible day is Aug 31 2027."""
    from test_parental_details_parity import e06_files

    return e06_files()


def test_e11_projected_balance_uses_the_year_end_horizon(tmp_path: Path) -> None:
    files = _e11_files()
    before = deepcopy(files)
    _store(tmp_path, files)
    tree_before = _tree(tmp_path)

    payload = _cli("balance", "--year", "2027", "--as-of", "2027-01-10", "--project", "--data-dir", str(tmp_path))
    assert payload["scenario"] == "accrual_only"
    # The default horizon is the real leave-year end (Jan 8 2028), so the
    # expired PPL grant contributes zero: never the stale 472/0 pair.
    assert payload["project_to"] == "2028-01-08"
    assert payload["balances"]["ppl"] == 0.0
    assert payload["parental"]["ppl_available_hours"] == 0.0
    assert payload["parental"]["ppl_usable_hours"] == 0.0
    assert payload["parental"]["as_of"] == "2028-01-08"

    explicit = _cli(
        "balance",
        "--year",
        "2027",
        "--as-of",
        "2027-01-10",
        "--project-to",
        "2028-01-08",
        "--data-dir",
        str(tmp_path),
    )
    assert explicit["balances"]["ppl"] == payload["balances"]["ppl"] == 0.0
    assert explicit["parental"]["ppl_available_hours"] == payload["parental"]["ppl_available_hours"] == 0.0

    envelope = _bridge(
        {name: json.dumps(value) for name, value in files.items()},
        {"operation": "dated_balance", "year": 2027, "as_of": "2027-01-10", "project": True},
        "2027-01-10",
    )
    assert envelope["ok"] is True, envelope
    assert envelope["result"]["balances"]["ppl"] == 0.0
    assert envelope["result"]["parental"]["ppl_available_hours"] == 0.0
    assert envelope["result"]["parental"]["ppl_usable_hours"] == 0.0

    assert files == before
    assert _tree(tmp_path) == tree_before


# ---- before-expiry: the alias holds future PPL use, the scenario charges ----


def test_before_expiry_projection_freezes_future_ppl_use_in_the_alias_only(tmp_path: Path) -> None:
    from test_parental_details_parity import e06_config, e06_year_2026, tx

    WEEK = 40.0
    config = e06_config()
    source = e06_year_2026()
    source["transactions"].append(
        tx("ppl-planned", "2026-12-20", "ppl", "used", 8, scheduled_weekly_hours=WEEK, status="planned")
    )
    files = {"config.json": config, "leave_years/2026.json": source}
    before = deepcopy(files)

    alias = dated_balance(files, {"year": 2026, "as_of": "2026-12-01", "project": True}, local_date="2026-12-01")
    scheduled = scheduled_year_end(files, {"year": 2026, "as_of": "2026-12-01"}, local_date="2026-12-01")

    # Accrual-only holds the future ordinary use: 480 - 8 (Oct 5) = 472.
    assert alias["scenario"] == "accrual_only"
    assert alias["balances"]["ppl"] == 472.0
    assert alias["parental"]["ppl_windows"][0]["remaining_hours"] == 472.0
    # The scheduled scenario charges it: 480 - 8 - 8 = 464.
    assert scheduled["scenario"] == "scheduled_year_end"
    assert scheduled["balances"]["ppl"] == 464.0
    assert scheduled["parental"]["ppl_windows"][0]["remaining_hours"] == 464.0
    assert files == before


# ---- D1/D2/D6 outcomes propagate once, never twice --------------------------


def test_scheduled_scenario_applies_the_standard_final_ten_once(tmp_path: Path) -> None:
    """D1: a covered standard year's final period credits 10 h exactly once
    in the scheduled scenario (no bonus from reading twice)."""
    config = Config().model_dump()
    config["rules"]["annual"]["standard_schedule_from_leave_year"] = 2026
    ledger = {
        "schema_version": 1,
        "leave_year": 2026,
        "leave_year_start": E02_START,
        "leave_year_end": E02_END,
        "pay_period_count": 26,
        "pay_periods": generate_pay_periods(date(2026, 1, 11), 26),
        "annual_leave_accrual_hours": 6.0,
        "sick_leave_accrual_hours": 4.0,
        "starting_balances": {"annual": 100.0, "sick": 20.0},
        "transactions": [
            {
                "id": "20260113-001",
                "date": "2026-01-13",
                "category": "annual",
                "direction": "used",
                "hours": 8.0,
                "status": "approved",
                "source": "manual",
            },
            {
                "id": "20260116-001",
                "date": "2026-01-16",
                "category": "annual",
                "direction": "used",
                "hours": 2.0,
                "status": "approved",
                "source": "manual",
            },
            {
                "id": "20260122-001",
                "date": "2026-01-22",
                "category": "annual",
                "direction": "used",
                "hours": 4.0,
                "status": "planned",
                "source": "manual",
            },
            {
                "id": "20260125-001",
                "date": "2026-01-25",
                "category": "annual",
                "direction": "used",
                "hours": 3.0,
                "status": "planned",
                "source": "manual",
            },
        ],
        "initialization": {"mode": "manual", "method": "manual", "source_leave_year": None},
    }
    files = {"config.json": config, "leave_years/2026.json": ledger}
    before = deepcopy(files)
    first = scheduled_year_end(files, {"year": 2026, "as_of": "2026-01-16"}, local_date="2026-01-16")
    second = scheduled_year_end(files, {"year": 2026, "as_of": "2026-01-16"}, local_date="2026-01-16")
    # 100 + (25 x 6 + 10) - 17 = 243: the final-period ten applies exactly once.
    assert first["balances"]["annual"] == second["balances"]["annual"] == 243.0
    assert first["use_or_lose"]["annual_carryover"] == 240.0
    assert first["use_or_lose"]["use_or_lose"] == 3.0
    assert files == before


def test_scheduled_scenario_applies_d2_and_d6_once(tmp_path: Path) -> None:
    """D2 (credit carry cap) and D6 (restored-leave deadlines) propagate into
    the scheduled scenario without double application: the credit reduction
    and the expired restored lot each count exactly once, and repeated reads
    never re-apply them."""
    config = Config().model_dump()
    ledger = {
        "schema_version": 1,
        "leave_year": 2026,
        "leave_year_start": E02_START,
        "leave_year_end": E02_END,
        "pay_period_count": 26,
        "pay_periods": generate_pay_periods(date(2026, 1, 11), 26),
        "annual_leave_accrual_hours": 0.0,
        "sick_leave_accrual_hours": 0.0,
        "starting_balances": {"annual": 100.0},
        "transactions": [
            {
                "id": "20260123-001",
                "date": "2026-01-23",
                "category": "credit",
                "direction": "earned",
                "hours": 30.0,
                "status": "reconciled",
                "source": "manual",
            },
            {
                "id": "restored",
                "date": "2026-01-12",
                "category": "restored_annual",
                "direction": "restored",
                "hours": 24.0,
                "status": "reconciled",
                "source": "manual",
                "expiration_date": "2026-06-30",
            },
        ],
        "initialization": {"mode": "manual", "method": "manual", "source_leave_year": None},
    }
    files = {"config.json": config, "leave_years/2026.json": ledger}
    before = deepcopy(files)
    results = [scheduled_year_end(files, {"year": 2026, "as_of": E02_AS_OF}, local_date=E02_AS_OF) for _ in range(3)]
    first = results[0]
    assert all(result == first for result in results[1:])
    # D2: 30 earned before the first boundary carries at most 24 through the
    # horizon; the replay reduction lands once, never again on later reads.
    assert first["balances"]["credit"] == 24.0
    # D6: the restored lot expired 2026-06-30, well before the close; its 24 h
    # are removed exactly once, never -48.
    assert first["balances"]["restored_annual"] == 0.0
    assert files == before


# ---- purity across the surfaces ---------------------------------------------


def test_all_year_end_reads_leave_the_store_byte_identical(tmp_path: Path) -> None:
    files = _e02_files()
    _store(tmp_path, files)
    tree_before = _tree(tmp_path)
    for _ in range(2):
        _cli("balance", "--year", "2026", "--as-of", E02_AS_OF, "--use-or-lose", "--data-dir", str(tmp_path))
        _cli("use-or-lose", "--year", "2026", "--data-dir", str(tmp_path))
        _cli("balance", "--year", "2026", "--as-of", E02_AS_OF, "--project", "--data-dir", str(tmp_path))
        _bridge(
            {name: json.dumps(value) for name, value in files.items()},
            {"operation": "scheduled_year_end", "year": 2026, "as_of": E02_AS_OF},
            E02_AS_OF,
        )
    assert _tree(tmp_path) == tree_before
