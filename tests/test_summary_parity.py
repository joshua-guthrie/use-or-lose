"""H-2 / CORE-001: the Summary headline is leave taken through today.

One raw labeled calculation (`useorlose.read_api.summary_rows`) feeds the
phone bridge (`reports.summary_rows`), the desktop Analytics summary table
and the pinned golden. The date alone separates taken from scheduled:
every effective used entry dated through today is taken, every effective
used entry after today is scheduled, regardless of status. Denied,
cancelled and void entries count zero on either side; comp, travel comp,
religious comp and credit stay in their own labeled rows; standalone FMLA
is tracking only and PPL physical use counts once.

Mixed-case oracle (today 2026-03-15): taken raw 22.254, scheduled 5,
full-year raw 27.254; comp used 2, credit used 1, credit earned 2,
overtime worked 4. On 2026-03-14 the same store reads taken 12 and
scheduled 15.254. Every store here is synthetic and written under
``tmp_path``; reads must leave the files byte-identical.
"""

from __future__ import annotations

import json
from copy import deepcopy
from datetime import date
from pathlib import Path
from runpy import run_path

from typer.testing import CliRunner

from useorlose.cli import app
from useorlose.read_api import reports, summary_rows
from useorlose_analytics.analytics import analyze_leave_year

ROOT = Path(__file__).resolve().parent.parent
PROBE_PATH = ROOT / "android" / "bridge" / "src" / "useorlose_probe.py"
FIXTURE = ROOT / "android" / "qa" / "fixtures" / "calendar-2026"
GOLDEN = ROOT / "android" / "qa" / "golden" / "calendar-2026"

ROW_KEYS = [
    "taken_through_today",
    "future_scheduled",
    "full_leave_year",
    "comp_used",
    "travel_comp_used",
    "religious_comp_used",
    "credit_used",
    "credit_earned",
    "overtime_worked",
]


def tx(id: str, day: str, category: str, direction: str, hours: float, status: str = "approved", **extra):
    row = {
        "id": id,
        "date": day,
        "category": category,
        "direction": direction,
        "hours": hours,
        "status": status,
        "source": "manual",
    }
    row.update(extra)
    return row


def _mixed_ledger() -> dict:
    return {
        "schema_version": 1,
        "leave_year": 2026,
        "leave_year_start": "2026-01-11",
        "leave_year_end": "2027-01-09",
        "pay_period_count": 26,
        "pay_periods": [],
        "starting_balances": {},
        "transactions": [
            # The comp-only control: approved 2 h comp use on Mar 10.
            tx("comp", "2026-03-10", "comp", "used", 2),
            tx("a5", "2026-03-13", "annual", "used", 5, "planned"),
            tx("a4", "2026-03-14", "annual", "used", 4, "reconciled"),
            tx("a3", "2026-03-14", "annual", "used", 3, "approved"),
            tx("sick", "2026-03-15", "sick", "used", 1.125, "certified"),
            tx("ppl", "2026-03-15", "ppl", "used", 8, "reconciled"),
            tx("fmla", "2026-03-15", "fmla", "used", 8, "approved"),
            tx("sub", "2026-03-15", "annual", "used", 1.125, "submitted"),
            tx("wk", "2026-03-15", "annual", "used", 0.004, "worked"),
            tx("cu", "2026-03-15", "credit", "used", 1, "approved"),
            tx("ce", "2026-03-15", "credit", "earned", 2, "reconciled"),
            tx("ot", "2026-03-15", "overtime", "worked", 4, "reconciled"),
            tx("exp", "2026-03-15", "annual", "expired", 8, "approved"),
            tx("f3", "2026-03-16", "annual", "used", 3, "planned"),
            tx("f2", "2026-03-16", "sick", "used", 2, "approved"),
            # Denied, cancelled and void use controls on both sides of today.
            tx("den-before", "2026-03-14", "annual", "used", 10, "denied"),
            tx("cn-before", "2026-03-13", "sick", "used", 6, "cancelled"),
            tx("den-after", "2026-03-16", "annual", "used", 10, "denied"),
            tx("void-after", "2026-03-16", "sick", "used", 7, "approved", void=True),
        ],
    }


def _files(ledger: dict) -> dict:
    return {
        "config.json": {
            "schema_version": 1,
            "defaults": {"annual_leave_accrual_hours": 0, "sick_leave_accrual_hours": 0},
            "rules": {},
            "holidays": {"enabled": False},
        },
        "leave_years/2026.json": ledger,
    }


def _store(tmp_path: Path, files: dict) -> None:
    for name, value in files.items():
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(value, indent=2), encoding="utf-8")


def _tree(tmp_path: Path) -> dict:
    return {path.relative_to(tmp_path).as_posix(): path.read_bytes() for path in sorted(tmp_path.rglob("*.json"))}


def _cli(*args: str) -> dict:
    result = CliRunner().invoke(app, [*args, "--json"])
    assert result.exit_code == 0, result.output
    return json.loads(result.output)


def _bridge(files: dict, request: dict, local_date: str) -> dict:
    probe = run_path(str(PROBE_PATH))
    return json.loads(
        probe["call"](
            json.dumps(
                {
                    "schema_version": 1,
                    "local_date": local_date,
                    "files": {name: json.dumps(value) for name, value in files.items()},
                    "request": request,
                }
            )
        )
    )


def _by_key(rows: list[dict]) -> dict:
    return {row["key"]: row for row in rows}


def _assert_mixed_mar15(rows: dict, *, local_date: str) -> None:
    assert list(rows) == ROW_KEYS
    taken = rows["taken_through_today"]
    scheduled = rows["future_scheduled"]
    full = rows["full_leave_year"]
    assert abs(taken["hours"] - 22.254) < 1e-9
    assert taken["label"] == "Leave taken through today"
    assert (taken["start_date"], taken["end_date"]) == ("2026-01-11", local_date)
    assert abs(scheduled["hours"] - 5.0) < 1e-9
    assert scheduled["label"] == "Scheduled after today"
    assert (scheduled["start_date"], scheduled["end_date"]) == ("2026-03-16", "2027-01-09")
    assert abs(full["hours"] - 27.254) < 1e-9
    assert full["label"] == "Full leave year (includes scheduled leave)"
    assert (full["start_date"], full["end_date"]) == ("2026-01-11", "2027-01-09")
    # The separate rows: comp, credit and overtime stay out of the headline.
    assert rows["comp_used"]["hours"] == 2.0
    assert rows["travel_comp_used"]["hours"] == 0.0
    assert rows["religious_comp_used"]["hours"] == 0.0
    assert rows["credit_used"]["hours"] == 1.0
    assert rows["credit_earned"]["hours"] == 2.0
    assert rows["overtime_worked"]["hours"] == 4.0
    assert all(rows[key]["basis"] for key in ROW_KEYS)
    # No approval or confirmation wording anywhere in the Summary.
    assert all(
        "approved" not in rows[key]["label"].lower() and "confirmed" not in rows[key]["basis"].lower()
        for key in ROW_KEYS
    )


# ---- The amended mixed-case oracle -----------------------------------------


def test_comp_only_reproduction() -> None:
    ledger = {
        "schema_version": 1,
        "leave_year": 2026,
        "leave_year_start": "2026-01-11",
        "leave_year_end": "2027-01-09",
        "pay_periods": [],
        "starting_balances": {},
        "transactions": [tx("comp", "2026-03-10", "comp", "used", 2, "approved")],
    }
    rows = _by_key(summary_rows(ledger, local_date="2026-03-15"))
    assert rows["taken_through_today"]["hours"] == 0.0
    assert rows["future_scheduled"]["hours"] == 0.0
    assert rows["full_leave_year"]["hours"] == 0.0
    assert rows["comp_used"]["hours"] == 2.0


def test_mixed_case_oracle_mar15() -> None:
    ledger = _mixed_ledger()
    before = deepcopy(ledger)
    rows = _by_key(summary_rows(ledger, local_date="2026-03-15"))
    _assert_mixed_mar15(rows, local_date="2026-03-15")
    assert ledger == before


def test_mixed_case_mar14_split() -> None:
    rows = _by_key(summary_rows(_mixed_ledger(), local_date="2026-03-14"))
    assert abs(rows["taken_through_today"]["hours"] - 12.0) < 1e-9
    assert abs(rows["future_scheduled"]["hours"] - 15.254) < 1e-9
    assert abs(rows["full_leave_year"]["hours"] - 27.254) < 1e-9
    assert (rows["taken_through_today"]["end_date"]) == "2026-03-14"
    assert (rows["future_scheduled"]["start_date"]) == "2026-03-15"


def test_missing_status_and_requested_status_change_nothing() -> None:
    ledger = _mixed_ledger()
    ledger["transactions"] = [
        {key: value for key, value in row.items() if key != "status"}
        if row["id"] == "a5"
        else {**row, "status": "requested"}
        if row["id"] == "f3"
        else row
        for row in ledger["transactions"]
    ]
    before = deepcopy(ledger)
    rows = _by_key(summary_rows(ledger, local_date="2026-03-15"))
    _assert_mixed_mar15(rows, local_date="2026-03-15")
    # The absent status field stays absent after reads: no conversion,
    # backfill or rewrite on read.
    assert ledger == before
    a5 = next(row for row in ledger["transactions"] if row["id"] == "a5")
    assert "status" not in a5


def test_denied_cancelled_and_void_count_zero_on_both_sides() -> None:
    # A store with only ineligible entries reads zero everywhere.
    ledger = {
        "schema_version": 1,
        "leave_year": 2026,
        "leave_year_start": "2026-01-11",
        "leave_year_end": "2027-01-09",
        "pay_periods": [],
        "starting_balances": {},
        "transactions": [
            tx("d1", "2026-03-10", "annual", "used", 8, "denied"),
            tx("d2", "2026-03-20", "annual", "used", 8, "cancelled"),
            tx("d3", "2026-03-12", "sick", "used", 4, "approved", void=True),
        ],
    }
    rows = _by_key(summary_rows(ledger, local_date="2026-03-15"))
    assert all(rows[key]["hours"] == 0.0 for key in ("taken_through_today", "future_scheduled", "full_leave_year"))


# ---- The E10 control --------------------------------------------------------


def test_e10_past_planned_ppl_counts_once_and_fmla_is_tracking_only() -> None:
    ledger = {
        "schema_version": 1,
        "leave_year": 2026,
        "leave_year_start": "2026-01-11",
        "leave_year_end": "2027-01-09",
        "pay_periods": [],
        "starting_balances": {},
        "transactions": [
            tx("ppl-grant", "2026-09-01", "ppl", "earned", 480, "reconciled"),
            tx("ppl-use", "2026-10-05", "ppl", "used", 8, "planned"),
            tx("fmla-1", "2026-10-05", "fmla", "used", 8, "approved"),
        ],
    }
    rows = _by_key(summary_rows(ledger, local_date="2026-10-10"))
    assert rows["taken_through_today"]["hours"] == 8.0
    assert rows["future_scheduled"]["hours"] == 0.0
    assert rows["full_leave_year"]["hours"] == 8.0


# ---- Year-boundary cases ----------------------------------------------------


def test_future_selected_year_has_zero_taken() -> None:
    ledger = {
        "schema_version": 1,
        "leave_year": 2027,
        "leave_year_start": "2027-01-10",
        "leave_year_end": "2028-01-08",
        "pay_periods": [],
        "starting_balances": {},
        "transactions": [tx("f1", "2027-02-01", "annual", "used", 8, "approved")],
    }
    rows = _by_key(summary_rows(ledger, local_date="2027-01-01"))
    taken = rows["taken_through_today"]
    scheduled = rows["future_scheduled"]
    assert taken["hours"] == 0.0
    assert taken["start_date"] is None and taken["end_date"] is None
    assert scheduled["hours"] == 8.0
    assert (scheduled["start_date"], scheduled["end_date"]) == ("2027-01-10", "2028-01-08")
    assert rows["full_leave_year"]["hours"] == 8.0


def test_closed_year_clips_taken_at_leave_year_end() -> None:
    ledger = {
        "schema_version": 1,
        "leave_year": 2026,
        "leave_year_start": "2026-01-11",
        "leave_year_end": "2027-01-09",
        "pay_periods": [],
        "starting_balances": {},
        "transactions": [tx("u1", "2026-06-01", "annual", "used", 8, "approved")],
    }
    rows = _by_key(summary_rows(ledger, local_date="2027-02-01"))
    assert rows["taken_through_today"]["hours"] == 8.0
    assert (rows["taken_through_today"]["start_date"], rows["taken_through_today"]["end_date"]) == (
        "2026-01-11",
        "2027-01-09",
    )
    assert rows["future_scheduled"]["hours"] == 0.0
    assert rows["future_scheduled"]["start_date"] is None
    assert rows["future_scheduled"]["end_date"] is None
    assert rows["full_leave_year"]["hours"] == 8.0


def test_trailing_january_day_in_the_selected_leave_year() -> None:
    ledger = {
        "schema_version": 1,
        "leave_year": 2026,
        "leave_year_start": "2026-01-11",
        "leave_year_end": "2027-01-09",
        "pay_periods": [],
        "starting_balances": {},
        "transactions": [
            tx("u1", "2026-06-01", "annual", "used", 8, "approved"),
            tx("last", "2027-01-09", "annual", "used", 2, "approved"),
        ],
    }
    on_last_day = _by_key(summary_rows(ledger, local_date="2027-01-09"))
    assert on_last_day["taken_through_today"]["hours"] == 10.0
    assert on_last_day["future_scheduled"]["hours"] == 0.0
    day_before = _by_key(summary_rows(ledger, local_date="2027-01-08"))
    assert day_before["taken_through_today"]["hours"] == 8.0
    assert day_before["future_scheduled"]["hours"] == 2.0
    assert (day_before["future_scheduled"]["start_date"], day_before["future_scheduled"]["end_date"]) == (
        "2027-01-09",
        "2027-01-09",
    )


def test_generated_openings_and_disposals_never_count() -> None:
    ledger = {
        "schema_version": 1,
        "leave_year": 2026,
        "leave_year_start": "2026-01-11",
        "leave_year_end": "2027-01-09",
        "pay_periods": [],
        "starting_balances": {"annual": 100.0},
        "transactions": [
            {
                "id": "opening-2026-annual",
                "date": "2026-01-11",
                "category": "annual",
                "direction": "starting_balance",
                "hours": 100.0,
                "status": "reconciled",
                "source": "carryover",
                "carryover_generated": True,
            },
            tx("gen-used", "2026-02-01", "annual", "used", 50, "reconciled", carryover_generated=True),
            tx("roll", "2026-02-02", "annual", "used", 7, "reconciled", source="expiration-rollover"),
            tx("real", "2026-02-03", "annual", "used", 3, "approved"),
        ],
    }
    rows = _by_key(summary_rows(ledger, local_date="2026-03-01"))
    assert rows["taken_through_today"]["hours"] == 3.0
    assert rows["full_leave_year"]["hours"] == 3.0


# ---- The golden and cross-surface parity ------------------------------------


def test_reports_summary_rows_match_the_pinned_golden() -> None:
    files = {
        "config.json": json.loads((FIXTURE / "config.json").read_text(encoding="utf-8")),
        "leave_years/2026.json": json.loads((FIXTURE / "leave_years" / "2026.json").read_text(encoding="utf-8")),
        "holiday_cache/federal_holidays_2026.json": json.loads(
            (FIXTURE / "holiday_cache" / "federal_holidays_2026.json").read_text(encoding="utf-8")
        ),
    }
    before = deepcopy(files)
    result = reports(files, {"year": 2026}, local_date="2026-01-16")
    golden = json.loads((GOLDEN / "summary-2026-01-16.json").read_text(encoding="utf-8"))
    assert result == golden
    assert files == before


def test_legacy_totals_categories_months_and_days_stay_untouched() -> None:
    files = _files(_mixed_ledger())
    result = reports(files, {"year": 2026}, local_date="2026-03-15")
    assert result["year"] == 2026
    assert result["start"] == "2026-01-11" and result["end"] == "2027-01-09"
    # Legacy totals keep their old semantics for other consumers: the
    # physical-absence sum over the legacy category list, comp used and
    # credit earned+used — the new labeled rows live beside, not instead.
    # The legacy whitelist still excludes "planned" rows, exactly as before.
    assert abs(result["totals"]["physical_absence_hours"] - 19.254) < 1e-9
    assert result["totals"]["comp_hours"] == 2.0
    assert result["totals"]["credit_hours"] == 3.0
    assert result["totals"]["overtime_hours"] == 4.0
    assert result["categories"]["annual"]["used"] == 8.129
    assert result["categories"]["sick"]["used"] == 3.125
    assert result["days"]["2026-03-14"]["used"] == 7.0
    assert abs(result["days"]["2026-03-15"]["used"] - 19.254) < 1e-9


def test_desktop_analytics_and_bridge_agree_on_the_same_store(tmp_path: Path) -> None:
    files = _files(_mixed_ledger())
    _store(tmp_path, files)
    before = _tree(tmp_path)

    # The desktop path: the real CLI list payload through analyze_leave_year.
    payload = _cli("list", "--year", "2026", "--data-dir", str(tmp_path))
    desktop = analyze_leave_year(payload, date(2026, 3, 15))
    desktop_rows = [
        row
        for row in desktop["summary"]
        if row["metric"]
        in {
            "Leave taken through today",
            "Scheduled after today",
            "Full leave year (includes scheduled leave)",
            "Comp used",
            "Travel comp used",
            "Religious comp used",
            "Credit used",
            "Credit earned",
            "Overtime worked",
        }
    ]

    # The phone path: the same bridge adapter Android ships.
    envelope = _bridge(files, {"operation": "reports", "year": 2026}, "2026-03-15")
    assert envelope["ok"] is True, envelope
    bridge_rows = envelope["result"]["summary_rows"]

    assert [row["key"] for row in bridge_rows] == ROW_KEYS
    for bridge_row in bridge_rows:
        desktop_row = next(row for row in desktop_rows if row["metric"] == bridge_row["label"])
        assert desktop_row["value"] == bridge_row["hours"]
        assert desktop_row["units"] == "hours"
        assert desktop_row["basis"] == bridge_row["basis"]
    _assert_mixed_mar15(_by_key(bridge_rows), local_date="2026-03-15")

    # Repeated reads never change the store.
    assert _tree(tmp_path) == before


def test_real_cli_store_reads_match_the_direct_read_api(tmp_path: Path) -> None:
    # A real CLI-built store: the calendar-fixture seed (taken 10,
    # scheduled 7, full year 17 on the frozen date).
    init = CliRunner().invoke(
        app,
        [
            "init",
            "--year",
            "2026",
            "--leave-year-start",
            "2026-01-11",
            "--pay-periods",
            "26",
            "--annual-accrual",
            "6",
            "--annual-start",
            "100",
            "--sick-start",
            "20",
            "--data-dir",
            str(tmp_path),
            "--json",
        ],
    )
    assert init.exit_code == 0, init.output
    for day, hours, status in (
        ("2026-01-13", "8", "approved"),
        ("2026-01-16", "2", "approved"),
        ("2026-01-22", "4", "planned"),
        ("2026-01-25", "3", "planned"),
    ):
        add = CliRunner().invoke(
            app,
            [
                "add",
                "--year",
                "2026",
                "--date",
                day,
                "--category",
                "annual",
                "--used",
                hours,
                "--status",
                status,
                "--data-dir",
                str(tmp_path),
                "--json",
            ],
        )
        assert add.exit_code == 0, add.output
    before = _tree(tmp_path)

    from useorlose.cli_helpers import load_read_snapshot

    ledger = load_read_snapshot(2026, tmp_path)
    direct = _by_key(summary_rows(ledger, local_date="2026-01-16"))
    envelope = _bridge(
        {name: json.loads(path.read_text(encoding="utf-8")) for name, path in _read_store(tmp_path)},
        {"operation": "reports", "year": 2026},
        "2026-01-16",
    )
    bridge = _by_key(envelope["result"]["summary_rows"])
    for key in ROW_KEYS:
        assert (
            direct[key]["hours"]
            == bridge[key]["hours"]
            == (
                10.0
                if key == "taken_through_today"
                else (7.0 if key == "future_scheduled" else (17.0 if key == "full_leave_year" else 0.0))
            )
        )

    assert _tree(tmp_path) == before


def _read_store(tmp_path: Path) -> list[tuple[str, Path]]:
    names = (
        "config.json",
        "leave_years/2026.json",
        "holiday_cache/federal_holidays_2026.json",
    )
    return [(name, tmp_path / name) for name in names]


def test_reports_uses_the_injected_local_date_not_the_wall_clock() -> None:
    ledger = _mixed_ledger()
    result = reports(_files(ledger), {"year": 2026}, local_date="2026-03-15")
    assert result["summary_rows"][0]["hours"] == 22.254
    result = reports(_files(ledger), {"year": 2026}, local_date="2026-03-14")
    assert result["summary_rows"][0]["hours"] == 12.0
