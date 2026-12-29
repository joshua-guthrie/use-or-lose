"""ACCT-001 (D1): the standard-schedule profile and its 10 h final-period credit.

Covers the brief's oracles — E01/E03/E05, the Jul 8 anniversary, the midyear
4→6 tier change, the 85 h carryover close, seeded/sparse/ambiguous reads, the
reviewed activation flow (preview/confirm/cancel), and the byte-level
guarantee that reads, previews and declines never rewrite stored files.
"""

from __future__ import annotations

import hashlib
import json
from copy import deepcopy
from datetime import date
from pathlib import Path

from typer.testing import CliRunner

from useorlose.accounting_settings import _STANDARD_SCHEDULE, plan_accounting_settings
from useorlose.cli import app
from useorlose.config import init_config
from useorlose.cross_year import derive_carryover, resolve_snapshot
from useorlose.ledger import (
    calculate_balances,
    ensure_automatic_accruals,
    period_accrual_hours,
    review_standard_final_period,
    standard_schedule_from,
)
from useorlose.storage import load_json, write_json

runner = CliRunner()

ZERO_BALANCES = {
    "annual": 0.0,
    "sick": 0.0,
    "comp": 0.0,
    "credit": 0.0,
    "travel_comp": 0.0,
    "time_off_award": 0.0,
    "religious_comp": 0.0,
    "restored_annual": 0.0,
}


def _tree(base: Path) -> dict[str, str]:
    return {
        path.relative_to(base).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in sorted(base.rglob("*"))
        if path.is_file()
    }


def _canonical_tree(base: Path) -> dict[str, str]:
    """Canonical store files only: lock and backup artifacts are excluded."""
    return {
        path.relative_to(base).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in sorted(base.rglob("*"))
        if path.is_file() and not path.relative_to(base).as_posix().startswith(("backups/", ".useorlose"))
    }


def _standard_store(
    base: Path,
    year: int = 2026,
    start: str = "2026-01-11",
    annual: float = 6.0,
    balances: dict | None = None,
    sick: float = 4.0,
) -> dict:
    init_config(
        year,
        start,
        annual,
        balances if balances is not None else ZERO_BALANCES,
        data_dir=base,
        standard_schedule=True,
    )
    return load_json(base / "leave_years" / f"{year}.json")


def _legacy_store(
    base: Path, year: int = 2026, start: str = "2026-01-11", annual: float = 6.0, balances: dict | None = None
) -> dict:
    init_config(
        year,
        start,
        annual,
        balances if balances is not None else ZERO_BALANCES,
        data_dir=base,
    )
    return load_json(base / "leave_years" / f"{year}.json")


def _annual_rows(ledger: dict) -> list[dict]:
    return [
        row
        for row in ledger.get("transactions", [])
        if row.get("category") == "annual" and row.get("source") == "auto_accrual"
    ]


def _cli(base: Path, *args: str, ok: bool = True):
    result = runner.invoke(app, [*args, "--data-dir", str(base)])
    assert (result.exit_code == 0) == ok, result.output
    return result.output


# --- E01: steady standard year -------------------------------------------------


def test_e01_standard_26_period_year_credits_160(tmp_path: Path):
    base = tmp_path / "data"
    ledger = _standard_store(base)

    annual = _annual_rows(ledger)
    assert len(annual) == 26
    assert sum(row["hours"] for row in annual) == 160.0
    assert annual[-1]["hours"] == 10.0
    assert annual[-1]["date"] == "2027-01-09"
    sick = [row for row in ledger["transactions"] if row.get("category") == "sick"]
    assert sum(row["hours"] for row in sick) == 104.0

    # 150 before the final posting, 160 upon it.
    assert calculate_balances(ledger, until_date="2027-01-08")["annual"] == 150.0
    assert calculate_balances(ledger, until_date="2027-01-09")["annual"] == 160.0


def test_e01_legacy_store_stays_flat_until_activated(tmp_path: Path):
    base = tmp_path / "data"
    ledger = _legacy_store(base)
    annual = _annual_rows(ledger)
    assert sum(row["hours"] for row in annual) == 156.0
    assert annual[-1]["hours"] == 6.0
    config = load_json(base / "config.json")
    assert standard_schedule_from(config) is None


# --- E05: 27-period year ------------------------------------------------------


def test_e05_january_first_2023_has_166_annual_and_six_base_for_successor(tmp_path: Path):
    base = tmp_path / "data"
    ledger = _standard_store(base, year=2023, start="2023-01-01")
    assert ledger["pay_period_count"] == 27
    annual = _annual_rows(ledger)
    assert len(annual) == 27
    assert sum(row["hours"] for row in annual) == 166.0  # 26 x 6 + 10
    sick = [row for row in ledger["transactions"] if row.get("category") == "sick"]
    assert sum(row["hours"] for row in sick) == 108.0

    config = load_json(base / "config.json")
    target, summary = derive_carryover(ledger, 2024, config)
    # The next recurring credit is six, not ten; the successor's own final
    # period still credits ten because 2024 is covered.
    assert target["annual_leave_accrual_hours"] == 6.0
    assert summary["carry_forward"] == 166.0
    successor_annual = [
        row for row in target["transactions"] if row.get("category") == "annual" and row.get("source") == "auto_accrual"
    ]
    assert successor_annual[-1]["hours"] == 10.0


# --- E03: custom 4/4 stays flat -------------------------------------------------


def test_e03_custom_four_hour_tier_never_bonuses(tmp_path: Path):
    base = tmp_path / "data"
    ledger = _standard_store(base, year=2024, start="2024-01-14", annual=4.0, sick=4.0)
    # PP4 = Feb 25 - Mar 9, 2024; accruals post on period ends.
    assert calculate_balances(ledger, until_date="2024-03-08")["annual"] == 12.0
    assert calculate_balances(ledger, until_date="2024-03-08")["sick"] == 12.0
    assert calculate_balances(ledger, until_date="2024-03-09")["annual"] == 16.0
    assert calculate_balances(ledger, until_date="2024-03-09")["sick"] == 16.0
    annual = _annual_rows(ledger)
    assert annual[-1]["hours"] == 4.0  # no bonus for a custom tier
    assert sum(row["hours"] for row in annual) == 26 * 4.0


# --- Anniversary: 6 -> 8 at Jul 12 ----------------------------------------------


def test_jul_8_anniversary_rate_change_closes_at_182(tmp_path: Path):
    base = tmp_path / "data"
    _standard_store(base)
    _cli(
        base,
        "accrual-change",
        "--year",
        "2026",
        "--as-of",
        "2026-07-12",
        "--category",
        "annual",
        "--hours",
        "8",
        "--reason",
        "15-year service accrual",
    )
    updated = load_json(base / "leave_years" / "2026.json")
    annual = _annual_rows(updated)
    # PP1-13 at 6, PP14-26 at 8; no final bonus for an 8 h tier.
    assert sum(row["hours"] for row in annual) == 13 * 6 + 13 * 8
    assert calculate_balances(updated, until_date="2026-07-10")["annual"] == 72.0
    assert calculate_balances(updated, until_date="2026-07-11")["annual"] == 78.0
    assert calculate_balances(updated, until_date="2027-01-09")["annual"] == 182.0


def test_midyear_4_to_6_tier_closes_at_134(tmp_path: Path):
    base = tmp_path / "data"
    _standard_store(base, annual=4.0)
    _cli(
        base,
        "accrual-change",
        "--year",
        "2026",
        "--as-of",
        "2026-07-12",
        "--category",
        "annual",
        "--hours",
        "6",
        "--reason",
        "3-year service anniversary",
    )
    updated = load_json(base / "leave_years" / "2026.json")
    annual = _annual_rows(updated)
    # 13 periods at 4, 12 at 6, and 10 in the final period.
    assert sum(row["hours"] for row in annual) == 13 * 4 + 12 * 6 + 10
    assert calculate_balances(updated, until_date="2027-01-09")["annual"] == 134.0


def test_statutory_entry_must_start_a_pay_period_on_covered_year(tmp_path: Path):
    base = tmp_path / "data"
    _standard_store(base)
    _cli(
        base,
        "accrual-change",
        "--year",
        "2026",
        "--as-of",
        "2026-07-13",
        "--category",
        "annual",
        "--hours",
        "8",
        "--reason",
        "mid-period attempt",
        ok=False,
    )
    assert (
        "first day of a pay period"
        in runner.invoke(
            app,
            [
                "accrual-change",
                "--year",
                "2026",
                "--as-of",
                "2026-07-13",
                "--category",
                "annual",
                "--hours",
                "8",
                "--reason",
                "x",
                "--data-dir",
                str(base),
            ],
        ).output
    )

    # The same entry is fine on a legacy (custom) year with no profile.
    legacy = tmp_path / "legacy"
    _legacy_store(legacy)
    _cli(
        legacy,
        "accrual-change",
        "--year",
        "2026",
        "--as-of",
        "2026-07-13",
        "--category",
        "annual",
        "--hours",
        "8",
        "--reason",
        "custom keeps its date",
    )


# --- Activation of an existing store --------------------------------------------


def test_activation_preview_and_apply_rewrite_only_config(tmp_path: Path):
    base = tmp_path / "data"
    _legacy_store(base)
    before = _tree(base)

    preview = _cli(base, "accrual-profile", "--from-year", "2026", "--preview", "--json", "--as-of", "2026-06-15")
    payload = json.loads(preview)
    assert payload["action"] == "preview"
    assert payload["status"] == "active"
    assert payload["final_period"]["status"] == "correctable"
    assert payload["writes"] == ["config.json"]
    assert _canonical_tree(base) == before  # preview writes nothing

    _cli(
        base,
        "accrual-profile",
        "--from-year",
        "2026",
        "--expected-fingerprint",
        payload["preview_fingerprint"],
        "--json",
        "--as-of",
        "2026-06-15",
    )

    config = load_json(base / "config.json")
    assert config["rules"]["annual"]["standard_schedule_from_leave_year"] == 2026
    after = _canonical_tree(base)
    # The confirmed settings edit touches config only: the yearly file and the
    # holiday cache keep their exact bytes (the lock and backup are writer
    # artifacts, not store data).
    assert {k: v for k, v in after.items() if k != "config.json"} == {
        k: v for k, v in before.items() if k != "config.json"
    }
    assert after["leave_years/2026.json"] == before["leave_years/2026.json"]

    # The read-side now shows the corrected final period, twice, without
    # double-counting (no bonus from reading twice).
    snapshot = resolve_snapshot(base, 2026)
    annual = _annual_rows(snapshot)
    assert annual[-1]["hours"] == 10.0
    assert calculate_balances(snapshot, until_date="2027-01-09")["annual"] == 160.0
    again = resolve_snapshot(base, 2026)
    assert calculate_balances(again, until_date="2027-01-09")["annual"] == 160.0


def test_activation_declines_write_nothing_on_stale_fingerprint(tmp_path: Path):
    base = tmp_path / "data"
    ledger = _legacy_store(base)
    preview = json.loads(
        _cli(base, "accrual-profile", "--from-year", "2026", "--preview", "--json", "--as-of", "2026-06-15")
    )

    # Another edit between preview and apply makes the reviewed inputs stale.
    ledger["transactions"].append(
        {
            "id": "20260620-001",
            "date": "2026-06-20",
            "category": "annual",
            "direction": "used",
            "hours": 4.0,
            "status": "approved",
            "source": "manual",
        }
    )
    write_json(base / "leave_years" / "2026.json", ledger)
    edited = _canonical_tree(base)

    _cli(
        base,
        "accrual-profile",
        "--from-year",
        "2026",
        "--expected-fingerprint",
        preview["preview_fingerprint"],
        "--json",
        "--as-of",
        "2026-06-15",
        ok=False,
    )
    assert _canonical_tree(base) == edited  # the declined apply wrote nothing
    assert standard_schedule_from(load_json(base / "config.json")) is None


def test_activation_requires_review_first(tmp_path: Path):
    base = tmp_path / "data"
    _legacy_store(base)
    _cli(base, "accrual-profile", "--from-year", "2026", "--json", "--as-of", "2026-06-15", ok=False)
    output = runner.invoke(
        app, ["accrual-profile", "--from-year", "2026", "--json", "--data-dir", str(base), "--as-of", "2026-06-15"]
    ).output
    assert "INVALID_OPTIONS" in output
    _cli(base, "accrual-profile", "--preview", "--json", "--as-of", "2026-06-15", ok=False)


def test_activation_refuses_closed_years(tmp_path: Path):
    base = tmp_path / "data"
    _legacy_store(base, year=2025, start="2025-01-05")
    _legacy_store(base, year=2026, start="2026-01-11")
    output = _cli(
        base, "accrual-profile", "--from-year", "2025", "--preview", "--json", "--as-of", "2026-06-15", ok=False
    )
    assert "STANDARD_SCHEDULE_CLOSED" in output


def test_pending_activation_and_cancel_pending(tmp_path: Path):
    base = tmp_path / "data"
    _legacy_store(base)

    preview = json.loads(
        _cli(base, "accrual-profile", "--from-year", "2027", "--preview", "--json", "--as-of", "2026-06-15")
    )
    assert preview["status"] == "pending"
    _cli(
        base,
        "accrual-profile",
        "--from-year",
        "2027",
        "--expected-fingerprint",
        preview["preview_fingerprint"],
        "--json",
        "--as-of",
        "2026-06-15",
    )
    config = load_json(base / "config.json")
    assert config["rules"]["annual"]["standard_schedule_from_leave_year"] == 2027

    # The still-open 2026 is not covered; its stored flat six reads unchanged.
    snapshot = resolve_snapshot(base, 2026)
    assert _annual_rows(snapshot)[-1]["hours"] == 6.0
    assert calculate_balances(snapshot, until_date="2027-01-09")["annual"] == 156.0

    cancel = json.loads(
        _cli(base, "accrual-profile", "--cancel-pending", "--preview", "--json", "--as-of", "2026-06-15")
    )
    assert cancel["status"] == "cancelled"
    _cli(
        base,
        "accrual-profile",
        "--cancel-pending",
        "--expected-fingerprint",
        cancel["preview_fingerprint"],
        "--json",
        "--as-of",
        "2026-06-15",
    )
    assert standard_schedule_from(load_json(base / "config.json")) is None

    # Nothing left to cancel, and an effective setting cannot be cancelled.
    _cli(base, "accrual-profile", "--cancel-pending", "--preview", "--json", "--as-of", "2026-06-15", ok=False)
    _cli(base, "accrual-profile", "--from-year", "2026", "--preview", "--json", "--as-of", "2026-06-15")
    active = json.loads(
        _cli(base, "accrual-profile", "--from-year", "2026", "--preview", "--json", "--as-of", "2026-06-15")
    )
    _cli(
        base,
        "accrual-profile",
        "--from-year",
        "2026",
        "--expected-fingerprint",
        active["preview_fingerprint"],
        "--json",
        "--as-of",
        "2026-06-15",
    )
    _cli(base, "accrual-profile", "--cancel-pending", "--preview", "--json", "--as-of", "2026-06-15", ok=False)


# --- Final-period review --------------------------------------------------------


def _final_period_rows(ledger: dict, start: str, end: str) -> list[dict]:
    return [row for row in ledger["transactions"] if start <= row["date"] <= end and row["category"] == "annual"]


def test_preexisting_posting_on_explicit_in_period_date_reads_one_credit(tmp_path: Path):
    base = tmp_path / "data"
    ledger = _legacy_store(base)
    # Move the final accrual to an explicit in-period date (a grandfathered
    # posting the app must not reallocate).
    for row in _annual_rows(ledger):
        if row["date"] == "2027-01-09":
            row["date"] = "2027-01-05"
            break
    write_json(base / "leave_years" / "2026.json", ledger)

    preview = json.loads(
        _cli(base, "accrual-profile", "--from-year", "2026", "--preview", "--json", "--as-of", "2026-06-15")
    )
    assert preview["final_period"]["status"] == "correctable"
    _cli(
        base,
        "accrual-profile",
        "--from-year",
        "2026",
        "--expected-fingerprint",
        preview["preview_fingerprint"],
        "--json",
        "--as-of",
        "2026-06-15",
    )
    snapshot = resolve_snapshot(base, 2026)
    final = [row for row in snapshot["transactions"] if row.get("date") == "2027-01-05" and row["category"] == "annual"]
    assert len(final) == 1
    assert final[0]["hours"] == 10.0  # one credit on that date, not two rows
    assert not any(row["date"] == "2027-01-09" and row["category"] == "annual" for row in snapshot["transactions"])


def test_explicit_ten_is_preserved(tmp_path: Path):
    base = tmp_path / "data"
    ledger = _legacy_store(base)
    # A corrected row: the user already recorded ten in the final period.
    for row in _annual_rows(ledger):
        if row["date"] == "2027-01-09":
            row["hours"] = 10.0
            break
    write_json(base / "leave_years" / "2026.json", ledger)

    preview = json.loads(
        _cli(base, "accrual-profile", "--from-year", "2026", "--preview", "--json", "--as-of", "2026-06-15")
    )
    assert preview["final_period"]["status"] == "already_ten"
    snapshot = resolve_snapshot(base, 2026)
    assert _annual_rows(snapshot)[-1]["hours"] == 10.0
    assert calculate_balances(snapshot, until_date="2027-01-09")["annual"] == 160.0


def test_manual_plus_four_refuses_activation(tmp_path: Path):
    base = tmp_path / "data"
    ledger = _legacy_store(base)
    ledger["transactions"].append(
        {
            "id": "20270108-001",
            "date": "2027-01-08",
            "category": "annual",
            "direction": "earned",
            "hours": 4.0,
            "status": "approved",
            "source": "manual",
            "description": "final period makeup",
        }
    )
    write_json(base / "leave_years" / "2026.json", ledger)

    output = _cli(
        base, "accrual-profile", "--from-year", "2026", "--preview", "--json", "--as-of", "2026-06-15", ok=False
    )
    assert "STANDARD_FINAL_AMBIGUOUS" in output
    assert standard_schedule_from(load_json(base / "config.json")) is None

    # The plan refuses through the shared settings surface too.
    config = load_json(base / "config.json")
    plan = plan_accounting_settings(
        config,
        {_STANDARD_SCHEDULE: {"op": "set", "value": 2026}},
        today=date(2026, 6, 15),
        ledgers={2026: load_json(base / "leave_years" / "2026.json")},
    )
    assert plan.errors[0].code == "STANDARD_FINAL_AMBIGUOUS"
    # Offering next year works: no review needed for a pending year.
    plan_next = plan_accounting_settings(
        config,
        {_STANDARD_SCHEDULE: {"op": "set", "value": 2027}},
        today=date(2026, 6, 15),
        ledgers={2026: load_json(base / "leave_years" / "2026.json")},
    )
    assert plan_next.errors == []
    assert plan_next.updated_config["rules"]["annual"]["standard_schedule_from_leave_year"] == 2027


def test_sparse_final_period_seeds_ten(tmp_path: Path):
    base = tmp_path / "data"
    ledger = _legacy_store(base)
    ledger["transactions"] = [
        row
        for row in ledger["transactions"]
        if not (row.get("date") == "2027-01-09" and row.get("category") == "annual")
    ]
    write_json(base / "leave_years" / "2026.json", ledger)

    preview = json.loads(
        _cli(base, "accrual-profile", "--from-year", "2026", "--preview", "--json", "--as-of", "2026-06-15")
    )
    assert preview["final_period"]["status"] == "sparse"
    _cli(
        base,
        "accrual-profile",
        "--from-year",
        "2026",
        "--expected-fingerprint",
        preview["preview_fingerprint"],
        "--json",
        "--as-of",
        "2026-06-15",
    )

    # The projection synthesizes the missing final row at ten hours.
    snapshot = resolve_snapshot(base, 2026)
    projected = calculate_balances(
        snapshot, until_date="2026-06-15", include_projected=True, project_until="2027-01-09"
    )
    assert projected["annual"] == 160.0

    # A snapshot payload read seeds the row in its copy at ten, without
    # touching the stored file.
    from useorlose.cli_helpers import read_snapshot_payload

    stored_before = (base / "leave_years" / "2026.json").read_bytes()
    payload = read_snapshot_payload(2026, base)
    seeded = [
        row for row in payload["transactions"] if row.get("date") == "2027-01-09" and row.get("category") == "annual"
    ]
    assert seeded and seeded[0]["hours"] == 10.0
    assert (base / "leave_years" / "2026.json").read_bytes() == stored_before


# --- Carryover uses the corrected close -----------------------------------------


def test_85_hour_opening_closes_at_245_and_carries_240_with_five_loss(tmp_path: Path):
    base = tmp_path / "data"
    _legacy_store(base, balances={**ZERO_BALANCES, "annual": 85.0})
    preview = json.loads(
        _cli(base, "accrual-profile", "--from-year", "2026", "--preview", "--json", "--as-of", "2026-06-15")
    )
    _cli(
        base,
        "accrual-profile",
        "--from-year",
        "2026",
        "--expected-fingerprint",
        preview["preview_fingerprint"],
        "--json",
        "--as-of",
        "2026-06-15",
    )
    snapshot = resolve_snapshot(base, 2026)
    assert calculate_balances(snapshot, until_date="2027-01-09")["annual"] == 245.0

    config = load_json(base / "config.json")
    target, summary = derive_carryover(snapshot, 2027, config)
    assert summary["carry_forward"] == 240.0
    assert summary["forfeiture"] == 5.0
    assert target["annual_leave_accrual_hours"] == 6.0

    # Reading the successor twice through the snapshot never double-applies.
    snap_a = resolve_snapshot(base, 2026)
    snap_b = resolve_snapshot(base, 2026)
    assert calculate_balances(snap_a, until_date="2027-01-09") == calculate_balances(snap_b, until_date="2027-01-09")


def test_rollover_of_activated_source_uses_corrected_close(tmp_path: Path):
    base = tmp_path / "data"
    _legacy_store(base, balances={**ZERO_BALANCES, "annual": 85.0})
    preview = json.loads(
        _cli(base, "accrual-profile", "--from-year", "2026", "--preview", "--json", "--as-of", "2026-06-15")
    )
    _cli(
        base,
        "accrual-profile",
        "--from-year",
        "2026",
        "--expected-fingerprint",
        preview["preview_fingerprint"],
        "--json",
        "--as-of",
        "2026-06-15",
    )

    result = json.loads(_cli(base, "rollover", "--from-year", "2026", "--to-year", "2027", "--preview", "--json"))
    assert result["opening_balances"]["annual"] == 240.0
    reductions = {row["category"]: row["hours"] for row in result["adjustments"]}
    assert reductions["annual"] == 5.0

    before = _tree(base)
    _cli(
        base,
        "rollover",
        "--from-year",
        "2026",
        "--to-year",
        "2027",
        "--expected-fingerprint",
        result["preview_fingerprint"],
        "--json",
    )
    successor = load_json(base / "leave_years" / "2027.json")
    assert successor["annual_leave_accrual_hours"] == 6.0
    successor_annual = _annual_rows(successor)
    assert successor_annual[-1]["hours"] == 10.0  # new rows in new years post ten
    # The activated source file itself is untouched by the rollover.
    assert _tree(base)["leave_years/2026.json"] == before["leave_years/2026.json"]


# --- Custom and closed legacy reads/bytes ---------------------------------------


def test_custom_tier_and_closed_legacy_bytes_are_untouched(tmp_path: Path):
    base = tmp_path / "data"
    custom = _standard_store(base, annual=4.0)
    custom_annual = _annual_rows(custom)
    assert custom_annual[-1]["hours"] == 4.0
    custom_before = (base / "leave_years" / "2026.json").read_bytes()
    resolve_snapshot(base, 2026)
    assert (base / "leave_years" / "2026.json").read_bytes() == custom_before

    # A closed (2025) legacy year stays flat while 2026 is the covered open year.
    base2 = tmp_path / "legacy"
    _legacy_store(base2, year=2025, start="2025-01-05")
    _legacy_store(base2, year=2026, start="2026-01-11")
    preview = json.loads(
        _cli(base2, "accrual-profile", "--from-year", "2026", "--preview", "--json", "--as-of", "2026-06-15")
    )
    _cli(
        base2,
        "accrual-profile",
        "--from-year",
        "2026",
        "--expected-fingerprint",
        preview["preview_fingerprint"],
        "--json",
        "--as-of",
        "2026-06-15",
    )
    before_2025 = (base2 / "leave_years" / "2025.json").read_bytes()
    closed = resolve_snapshot(base2, 2025)
    assert _annual_rows(closed)[-1]["hours"] == 6.0
    assert calculate_balances(closed, until_date="2026-01-10")["annual"] == 156.0
    assert (base2 / "leave_years" / "2025.json").read_bytes() == before_2025


# --- Settings-plan surface ------------------------------------------------------


def test_settings_plan_validates_value_and_activation(tmp_path: Path):
    base = tmp_path / "data"
    _legacy_store(base)
    config = load_json(base / "config.json")
    ledgers = {2026: load_json(base / "leave_years" / "2026.json")}
    today = date(2026, 6, 15)

    for bad in (0, -1, 2026.5, True, "2026"):
        refused = plan_accounting_settings(
            deepcopy(config), {_STANDARD_SCHEDULE: {"op": "set", "value": bad}}, today=today, ledgers=ledgers
        )
        assert refused.errors[0].code == "SETTINGS_INVALID_YEAR", bad

    ok = plan_accounting_settings(
        deepcopy(config), {_STANDARD_SCHEDULE: {"op": "set", "value": 2026}}, today=today, ledgers=ledgers
    )
    assert ok.errors == []
    assert ok.updated_config["rules"]["annual"]["standard_schedule_from_leave_year"] == 2026

    # No stored year covers the injected day: refuse rather than guess.
    empty = plan_accounting_settings(
        deepcopy(config), {_STANDARD_SCHEDULE: {"op": "set", "value": 2026}}, today=today, ledgers={}
    )
    assert empty.errors[0].code == "STANDARD_SCHEDULE_NO_OPEN_YEAR"

    # Once active, the covered start cannot move or be cleared.
    active_config = deepcopy(ok.updated_config)
    moved = plan_accounting_settings(
        deepcopy(active_config), {_STANDARD_SCHEDULE: {"op": "set", "value": 2027}}, today=today, ledgers=ledgers
    )
    assert moved.errors[0].code == "STANDARD_SCHEDULE_CLOSED"
    cleared = plan_accounting_settings(
        deepcopy(active_config), {_STANDARD_SCHEDULE: {"op": "use_default"}}, today=today, ledgers=ledgers
    )
    assert cleared.errors[0].code == "STANDARD_SCHEDULE_CLOSED"

    # A pending start may be cleared (undo a not-yet-effective setting).
    pending = plan_accounting_settings(
        deepcopy(config), {_STANDARD_SCHEDULE: {"op": "set", "value": 2027}}, today=today, ledgers=ledgers
    )
    assert pending.errors == []
    cancelled = plan_accounting_settings(
        deepcopy(pending.updated_config), {_STANDARD_SCHEDULE: {"op": "use_default"}}, today=today, ledgers=ledgers
    )
    assert cancelled.errors == []
    assert "standard_schedule_from_leave_year" not in cancelled.updated_config["rules"]["annual"]


# --- Fresh setup flags -----------------------------------------------------------


def test_init_standard_and_custom_schedule_flags(tmp_path: Path):
    base = tmp_path / "data"
    _cli(
        base,
        "init",
        "--year",
        "2026",
        "--leave-year-start",
        "2026-01-11",
        "--annual-accrual",
        "6",
        "--standard-schedule",
    )
    config = load_json(base / "config.json")
    assert config["rules"]["annual"]["standard_schedule_from_leave_year"] == 2026
    assert _annual_rows(load_json(base / "leave_years" / "2026.json"))[-1]["hours"] == 10.0

    custom = tmp_path / "custom"
    _cli(
        custom,
        "init",
        "--year",
        "2026",
        "--leave-year-start",
        "2026-01-11",
        "--annual-accrual",
        "6",
        "--custom-schedule",
    )
    custom_config = load_json(custom / "config.json")
    assert "standard_schedule_from_leave_year" not in custom_config["rules"]["annual"]
    assert _annual_rows(load_json(custom / "leave_years" / "2026.json"))[-1]["hours"] == 6.0

    both = runner.invoke(
        app,
        [
            "init",
            "--year",
            "2026",
            "--leave-year-start",
            "2026-01-11",
            "--standard-schedule",
            "--custom-schedule",
            "--data-dir",
            str(tmp_path / "both"),
        ],
    )
    assert both.exit_code != 0

    # Existing stores activate through the reviewed command, not through init.
    _cli(
        base,
        "init",
        "--year",
        "2027",
        "--leave-year-start",
        "2027-01-10",
        "--annual-accrual",
        "6",
        "--standard-schedule",
        ok=False,
    )


# --- Pure helpers ----------------------------------------------------------------


def test_period_accrual_hours_separates_rate_from_credit():
    from useorlose.payperiods import generate_pay_periods

    periods = generate_pay_periods(date(2026, 1, 11), 26)
    ledger = {
        "leave_year": 2026,
        "leave_year_end": periods[-1]["end_date"],
        "pay_period_count": 26,
        "pay_periods": periods,
        "annual_leave_accrual_hours": 6.0,
        "sick_leave_accrual_hours": 4.0,
        "transactions": [],
    }
    config = {"rules": {"annual": {"standard_schedule_from_leave_year": 2026}}}
    assert period_accrual_hours(ledger, "annual", periods[0], config=config) == 6.0
    assert period_accrual_hours(ledger, "annual", periods[-1], config=config) == 10.0
    assert period_accrual_hours(ledger, "sick", periods[-1], config=config) == 4.0
    assert period_accrual_hours(ledger, "annual", periods[-1], config={}) == 6.0

    # A custom six with no profile is not the standard tier.
    custom = {"rules": {"annual": {"carryover_limit_hours": 240}}}
    assert period_accrual_hours(ledger, "annual", periods[-1], config=custom) == 6.0

    # An uncovered year keeps the flat six even when a later year is covered.
    earlier = {**ledger, "leave_year": 2025}
    assert period_accrual_hours(earlier, "annual", periods[-1], config=config) == 6.0


def test_review_standard_final_period_statuses(tmp_path: Path):
    base = tmp_path / "data"
    ledger = _legacy_store(base)

    active = {"rules": {"annual": {"standard_schedule_from_leave_year": 2026}}}
    assert review_standard_final_period(ledger, active)["status"] == "correctable"

    sparse = deepcopy(ledger)
    sparse["transactions"] = [
        row
        for row in sparse["transactions"]
        if not (row.get("date") == "2027-01-09" and row.get("category") == "annual")
    ]
    assert review_standard_final_period(sparse, active)["status"] == "sparse"

    ten = deepcopy(ledger)
    for row in ten["transactions"]:
        if row.get("date") == "2027-01-09" and row.get("category") == "annual":
            row["hours"] = 10.0
    assert review_standard_final_period(ten, active)["status"] == "already_ten"

    ambiguous = deepcopy(ledger)
    ambiguous["transactions"].append(
        {
            "id": "20270108-001",
            "date": "2027-01-08",
            "category": "annual",
            "direction": "earned",
            "hours": 4.0,
            "status": "approved",
            "source": "manual",
        }
    )
    assert review_standard_final_period(ambiguous, active)["status"] == "ambiguous"

    # No profile: no review rows are ever inspected.
    assert review_standard_final_period(ledger, {})["status"] == "sparse"


def test_ensure_automatic_accruals_honors_profile_for_new_rows(tmp_path: Path):
    base = tmp_path / "data"
    ledger = _legacy_store(base)
    # Drop the final period's annual row and re-seed with the profile active:
    # the new row posts ten using the existing row fields.
    ledger["transactions"] = [
        row
        for row in ledger["transactions"]
        if not (row.get("date") == "2027-01-09" and row.get("category") == "annual")
    ]
    config = {"rules": {"annual": {"standard_schedule_from_leave_year": 2026}}}
    added = ensure_automatic_accruals(ledger, "2027-01-09", config=config)
    assert added == 1
    rows = [row for row in _annual_rows(ledger) if row["date"] == "2027-01-09"]
    assert rows[0]["hours"] == 10.0
    assert rows[0]["source"] == "auto_accrual"
    assert rows[0]["status"] == "reconciled"


# --- Android bridge parity ------------------------------------------------------


def test_android_creation_bridge_applies_the_final_period_credit_directly():
    """I277: the Android boundary credits the six-tier final period without a
    stored activation year. The fresh config carries no profile key and the
    preview carries no standard_schedule flag, for both the manual flow and
    the Today flow."""
    from android_bridge_support import bridge_call

    standard = bridge_call(
        "creation",
        "manual_create",
        year=2026,
        leave_year_start="2026-01-11",
        pay_periods=None,
        annual_accrual=6.0,
        sick_accrual=4.0,
        balances={"annual": 0.0},
        timezone="America/New_York",
    )
    assert standard["ok"], standard
    config = json.loads(standard["result"]["files"]["config.json"])
    assert "standard_schedule_from_leave_year" not in config["rules"]["annual"]
    assert "standard_schedule" not in standard["result"]["preview"]
    ledger = json.loads(standard["result"]["files"]["leave_years/2026.json"])
    annual = [row for row in ledger["transactions"] if row["category"] == "annual" and row["source"] == "auto_accrual"]
    assert annual[-1]["hours"] == 10.0

    # A Custom 6.0 through the same real flow: still the six-hour tier, still
    # the ten-hour final period — there is no flat-six escape hatch.
    custom = bridge_call(
        "creation",
        "manual_create",
        year=2026,
        leave_year_start="2026-01-11",
        pay_periods=None,
        annual_accrual=6.0,
        sick_accrual=4.0,
        balances={"annual": 0.0},
        timezone="America/New_York",
    )
    assert custom["ok"], custom
    custom_config = json.loads(custom["result"]["files"]["config.json"])
    assert "standard_schedule_from_leave_year" not in custom_config["rules"]["annual"]
    assert "standard_schedule" not in custom["result"]["preview"]
    custom_ledger = json.loads(custom["result"]["files"]["leave_years/2026.json"])
    custom_annual = [
        row for row in custom_ledger["transactions"] if row["category"] == "annual" and row["source"] == "auto_accrual"
    ]
    assert custom_annual[-1]["hours"] == 10.0

    today = bridge_call(
        "creation",
        "today_create",
        year=2026,
        leave_year_start="2026-01-11",
        pay_periods=None,
        annual_accrual=6.0,
        sick_accrual=4.0,
        today="2026-06-15",
        balances={"annual": 100.0},
        timezone="America/New_York",
    )
    assert today["ok"], today
    today_config = json.loads(today["result"]["files"]["config.json"])
    assert "standard_schedule_from_leave_year" not in today_config["rules"]["annual"]
    today_ledger = json.loads(today["result"]["files"]["leave_years/2026.json"])
    today_annual = [
        row for row in today_ledger["transactions"] if row["category"] == "annual" and row["source"] == "auto_accrual"
    ]
    assert today_annual[-1]["hours"] == 10.0


def test_android_creation_keeps_an_existing_stores_config_untouched():
    from android_bridge_support import bridge_call

    # An existing store (whatever profile key it carries) keeps its config
    # byte-untouched; the created six-tier year still seeds ten.
    existing_config = {
        "schema_version": 1,
        "rules": {"annual": {"standard_schedule_from_leave_year": 2025}},
        "defaults": {"sick_leave_accrual_hours": 4.0, "time_increment_hours": 0.25},
    }
    created = bridge_call(
        "creation",
        "manual_create",
        year=2026,
        leave_year_start="2026-01-11",
        pay_periods=None,
        annual_accrual=6.0,
        sick_accrual=4.0,
        balances={"annual": 0.0},
        timezone="America/New_York",
        config=json.dumps(existing_config),
    )
    assert created["ok"], created
    # No config file is returned: the existing store's config is untouched.
    assert "config.json" not in created["result"]["files"]
    assert "standard_schedule" not in created["result"]["preview"]
    ledger = json.loads(created["result"]["files"]["leave_years/2026.json"])
    annual = [row for row in ledger["transactions"] if row["category"] == "annual" and row["source"] == "auto_accrual"]
    assert annual[-1]["hours"] == 10.0


def test_android_accrual_change_keeps_the_standard_final_credit(tmp_path: Path):
    from android_bridge_support import bridge_call

    base = tmp_path / "data"
    _standard_store(base)
    files = {
        "config.json": (base / "config.json").read_text(encoding="utf-8"),
        "leave_years/2026.json": (base / "leave_years" / "2026.json").read_text(encoding="utf-8"),
    }
    result = bridge_call(
        "maintenance",
        "accrual_change",
        year=2026,
        category="annual",
        effective_date="2026-07-12",
        hours=6.0,
        reason="Reviewed re-rate",
        files=files,
    )
    assert result["ok"], result
    ledger = json.loads(result["result"]["files"]["leave_years/2026.json"])
    annual = [row for row in ledger["transactions"] if row["category"] == "annual" and row["source"] == "auto_accrual"]
    assert annual[-1]["hours"] == 10.0  # the profile survives the phone re-rate


def test_android_probe_read_delivers_the_corrected_final_amount(tmp_path: Path):
    """The Android read probe resolves the same corrected snapshot the
    desktop read paths use, without editing useorlose_probe.py (the #178
    reservation)."""
    from pathlib import Path as _Path
    from runpy import run_path

    base = tmp_path / "data"
    _legacy_store(base)
    preview = json.loads(
        _cli(base, "accrual-profile", "--from-year", "2026", "--preview", "--json", "--as-of", "2026-06-15")
    )
    _cli(
        base,
        "accrual-profile",
        "--from-year",
        "2026",
        "--expected-fingerprint",
        preview["preview_fingerprint"],
        "--json",
        "--as-of",
        "2026-06-15",
    )

    probe = run_path(str(_Path(__file__).resolve().parents[1] / "android" / "bridge" / "src" / "useorlose_probe.py"))[
        "call"
    ]
    files = {
        name: path.read_text(encoding="utf-8")
        for name, path in (
            ("config.json", base / "config.json"),
            ("leave_years/2026.json", base / "leave_years" / "2026.json"),
        )
    }
    reply = json.loads(
        probe(
            json.dumps(
                {
                    "schema_version": 1,
                    "local_date": "2026-06-15",
                    "files": files,
                    "request": {"operation": "dated_balance", "as_of": "2027-01-09", "year": 2026},
                }
            )
        )
    )
    assert reply["ok"], reply
    assert reply["result"]["balances"]["annual"] == 160.0


def test_activation_without_year_files_is_refused(tmp_path: Path):
    base = tmp_path / "data"
    base.mkdir(parents=True)
    (base / "config.json").write_text(json.dumps({"schema_version": 1}))
    output = _cli(
        base, "accrual-profile", "--from-year", "2026", "--preview", "--json", "--as-of", "2026-06-15", ok=False
    )
    assert "STANDARD_SCHEDULE_NO_OPEN_YEAR" in output
