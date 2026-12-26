#!/usr/bin/env python3
"""Build the pinned Calendar 2026 Android fixtures and golden outputs.

Two calendar modes exist: the default reproduces the fixture store from the
archived CLI oracle, and ``--only calendar --goldens-from <C root>`` captures
only the Calendar 2026 golden outputs from an existing pinned fixture tree
(ACCT-005): the manifest-listed input hashes are verified, the canonical
files are copied to scratch, the frozen CLI oracle runs from the archived
candidate source, and only ``android/qa/golden/calendar-2026/*`` land in the
empty output root. The pinned input provenance is never rewritten.
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
import shutil
import subprocess
import sys
import tarfile
import tempfile
from dataclasses import dataclass
from datetime import date as DateClass
from importlib import import_module
from importlib.metadata import version
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
QA = Path("android/qa")
FIXTURE_ID = "calendar-2026"
FIXTURE_DIR = QA / "fixtures" / FIXTURE_ID
GOLDEN_DIR = QA / "golden" / FIXTURE_ID
STORAGE_DIR = QA / "fixtures" / "storage"
EDITABLE_FIXTURE_ID = "editable-day-2026"
EDITABLE_FIXTURE_DIR = QA / "fixtures" / "editable-fixture" / EDITABLE_FIXTURE_ID
HISTORY_FIXTURE_ID = "history-2027"
HISTORY_FIXTURE_DIR = QA / "fixtures" / "history-fixture" / HISTORY_FIXTURE_ID
CARRYOVER_FIXTURE_ID = "carryover-2026"
CARRYOVER_FIXTURE_DIR = QA / "fixtures" / "carryover-fixture" / CARRYOVER_FIXTURE_ID
MARKER_FIXTURE_ID = "calendar-markers"
MARKER_FIXTURE_DIR = QA / "fixtures" / "marker-fixture" / MARKER_FIXTURE_ID
LIFECYCLE_FIXTURE_ID = "comp-lifecycle"
LIFECYCLE_FIXTURE_DIR = QA / "fixtures" / "lifecycle-fixture" / LIFECYCLE_FIXTURE_ID
LIFECYCLE_FROZEN_DATE = "2026-07-15"
ANALYTICS_HISTORY_ID = "analytics-history"
ANALYTICS_HISTORY_DIR = QA / "fixtures" / "analytics-history-fixture" / ANALYTICS_HISTORY_ID
DENSE_MONTH_ID = "dense-month"
DENSE_MONTH_DIR = QA / "fixtures" / "dense-month-fixture" / DENSE_MONTH_ID


def analytics_history_dir(months: int) -> Path:
    return QA / "fixtures" / "analytics-history-fixture" / f"analytics-history-{months}"


YOY_ID = "yoy-comparison"
YOY_DIR = QA / "fixtures" / "yoy-fixture" / YOY_ID
FROZEN_DATE = "2026-01-16"
TIMEZONE = "America/New_York"
NORMALIZED_TIMESTAMP = "2026-01-16T00:00:00"
STORED_FILES = (
    "config.json",
    "leave_years/2026.json",
    "holiday_cache/federal_holidays_2026.json",
)
EXPECTED_BALANCES = {
    "2026-01-13": {"annual": 92.0, "sick": 20.0},
    "2026-01-16": {"annual": 90.0, "sick": 20.0},
    "2026-01-22": {"annual": 86.0, "sick": 20.0},
    "2026-01-24": {"annual": 92.0, "sick": 24.0},
    "2026-01-25": {"annual": 89.0, "sick": 24.0},
    "2027-01-04": {"annual": 233.0, "sick": 120.0},
}
BALANCE_CASES = {
    "2026-01-13": "T-CAL-BAL-02",
    "2026-01-16": "T-CAL-BAL-01",
    "2026-01-22": "T-CAL-BAL-04",
    "2026-01-24": "T-CAL-BAL-03",
    "2026-01-25": "T-CAL-BAL-04",
    "2027-01-04": "T-CAL-BAL-07",
}


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def git(*args: str) -> bytes:
    return subprocess.run(
        ["git", *args],
        cwd=ROOT,
        check=True,
        capture_output=True,
    ).stdout


@dataclass(frozen=True)
class Oracle:
    source: Path
    package: str
    revision: str
    archive_sha256: str

    @classmethod
    def extract(cls, reference: str, directory: Path) -> Oracle:
        revision = git("rev-parse", "--verify", "--end-of-options", f"{reference}^{{commit}}").decode().strip()
        archive = git("archive", "--format=tar", revision, "src")
        with tarfile.open(fileobj=io.BytesIO(archive)) as contents:
            contents.extractall(directory, filter="data")
        source = directory / "src"
        package = "useorlose" if (source / "useorlose").is_dir() else "fedleave"
        if not (source / package / "__init__.py").is_file():
            raise ValueError(f"No desktop Python package at {revision}")
        return cls(source, package, revision, hashlib.sha256(archive).hexdigest())

    def provenance(self) -> dict:
        pointer = (ROOT / "installers/BUILD.txt").read_text(encoding="utf-8").splitlines()
        release = dict(line.split("=", 1) for line in pointer if "=" in line)
        return {
            "generated_by": "android/qa/fixtures/build_calendar_fixture.py",
            "generator_source_revision": git("rev-parse", "HEAD").decode().strip(),
            "generator_sha256": sha256(Path(__file__)),
            "desktop_reference": {
                "source_revision": self.revision,
                "source_import": f"src/{self.package}/__init__.py",
                "source_archive_sha256": self.archive_sha256,
                "published_release": release,
            },
            "generator_environment": {"python": sys.version.split()[0], "holidays": version("holidays")},
        }


def write_json(path: Path, value: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2, sort_keys=True) + "\n", encoding="utf-8", newline="\n")


def run_cli(oracle: Oracle, *args: str, data_dir: Path) -> None:
    subprocess.run(
        [sys.executable, "-m", oracle.package, *args, "--data-dir", str(data_dir)],
        cwd=oracle.source,
        env={**os.environ, "PYTHONPATH": str(oracle.source)},
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
        text=True,
    )


def build_temp_store(oracle: Oracle, data_dir: Path) -> None:
    run_cli(
        oracle,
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
        data_dir=data_dir,
    )
    entries = (
        ("2026-01-13", "annual", "used", "8", "approved"),
        ("2026-01-16", "annual", "used", "2", "approved"),
        ("2026-01-22", "annual", "used", "4", "planned"),
        ("2026-01-25", "annual", "used", "3", "planned"),
    )
    for day, category, direction, hours, status in entries:
        run_cli(
            oracle,
            "add",
            "--year",
            "2026",
            "--date",
            day,
            "--category",
            category,
            "--used",
            hours,
            "--status",
            status,
            data_dir=data_dir,
        )


def build_carryover_store(oracle: Oracle, data_dir: Path) -> None:
    """The YEAR-CARRY-01 source: annual 280 h with zero accrual, sick 496 h
    accruing 4 h per period (closing 600 h), credit 30 h, and no usage."""
    run_cli(
        oracle,
        "init",
        "--year",
        "2026",
        "--leave-year-start",
        "2026-01-11",
        "--pay-periods",
        "26",
        "--annual-accrual",
        "0",
        "--annual-start",
        "280",
        "--sick-start",
        "496",
        "--credit-start",
        "30",
        data_dir=data_dir,
    )


def build_editable_store(oracle: Oracle, data_dir: Path) -> None:
    """The Editable day fixture for T-CAL-DAY-01: the calendar store plus a
    second Jan 16 annual-use row and 1 h of sick use (annual 89 h, sick 19 h)."""
    run_cli(
        oracle,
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
        data_dir=data_dir,
    )
    entries = (
        ("2026-01-13", "annual", "used", "8", "approved"),
        ("2026-01-16", "annual", "used", "2", "approved"),
        ("2026-01-16", "annual", "used", "1", "approved"),
        ("2026-01-16", "sick", "used", "1", "approved"),
        ("2026-01-22", "annual", "used", "4", "planned"),
        ("2026-01-25", "annual", "used", "3", "planned"),
    )
    for day, category, direction, hours, status in entries:
        run_cli(
            oracle,
            "add",
            "--year",
            "2026",
            "--date",
            day,
            "--category",
            category,
            "--used",
            hours,
            "--status",
            status,
            data_dir=data_dir,
        )


def build_history_store(oracle: Oracle, data_dir: Path) -> None:
    """The T-CAL-HISTORY-01 fixture: a 2026 year carried into 2027 with
    genuine rows on the adjacent boundary dates (Jan 9 in 2026, Jan 10 in 2027)."""
    run_cli(
        oracle,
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
        data_dir=data_dir,
    )
    run_cli(oracle, "init", "--from-year", "2026", "--year", "2027", data_dir=data_dir)
    run_cli(
        oracle,
        "add",
        "--year",
        "2026",
        "--date",
        "2027-01-09",
        "--category",
        "annual",
        "--used",
        "2",
        "--status",
        "approved",
        data_dir=data_dir,
    )
    run_cli(
        oracle,
        "add",
        "--year",
        "2027",
        "--date",
        "2027-01-10",
        "--category",
        "sick",
        "--used",
        "4",
        "--status",
        "approved",
        data_dir=data_dir,
    )


# Monthly annual-used hours for T-REP-HISTORY-01 (Jan..Nov); three fixture
# variants take the first 1, 6, or 11 months (totals 10, 52, 94 h).
ANALYTICS_HISTORY_MONTHS = [10, 8, 0, 16, 6, 12, 4, 10, 8, 14, 6]


def build_analytics_history_store(oracle: Oracle, data_dir: Path, months: int) -> None:
    """The T-REP-HISTORY-01 fixture: approved annual use in the first
    ``months`` months of 2026 (8 h on the 13th, remainder on the 20th),
    on the standard 26-period schedule. Zero months get no rows."""
    run_cli(
        oracle,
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
        data_dir=data_dir,
    )
    for index in range(months):
        hours = ANALYTICS_HISTORY_MONTHS[index]
        if hours == 0:
            continue
        month = index + 1
        first, remainder = min(hours, 8), max(hours - 8, 0)
        run_cli(
            oracle,
            "add",
            "--year",
            "2026",
            "--date",
            f"2026-{month:02d}-13",
            "--category",
            "annual",
            "--used",
            str(first),
            "--status",
            "approved",
            data_dir=data_dir,
        )
        if remainder:
            run_cli(
                oracle,
                "add",
                "--year",
                "2026",
                "--date",
                f"2026-{month:02d}-20",
                "--category",
                "annual",
                "--used",
                str(remainder),
                "--status",
                "approved",
                data_dir=data_dir,
            )


def build_dense_month_store(oracle: Oracle, data_dir: Path) -> None:
    """The dense-month fixture: January 2026 with one entry per weekday
    (alternating annual/sick use, 0.25 h increments) plus two long
    comments, to stress overflow in the month graphic."""
    run_cli(
        oracle,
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
        data_dir=data_dir,
    )
    from datetime import date, timedelta

    day = date(2026, 1, 1)
    index = 0
    long_comment = (
        "Team standup, project review, and a long narrative comment that "
        "must wrap inside the report panel without clipping or overprinting."
    )
    while day <= date(2026, 1, 31):
        if day.weekday() < 5:  # weekdays only
            category = "annual" if index % 2 == 0 else "sick"
            hours = ("0.25", "0.50", "0.75", "1.00")[index % 4]
            comment = long_comment if index in (5, 19) else f"entry-{index}"
            run_cli(
                oracle,
                "add",
                "--year",
                "2026",
                "--date",
                day.isoformat(),
                "--category",
                category,
                "--used",
                hours,
                "--status",
                "approved",
                "--description",
                comment,
                data_dir=data_dir,
            )
            index += 1
        day += timedelta(days=1)


def build_yoy_store(oracle: Oracle, data_dir: Path) -> None:
    """The T-REP-YOY-01 fixture: 2024 annual opening 20 h and 2025 opening
    30 h, zero accrual, 1 h use on 2024-02-29 and 2 h on 2025-02-28."""
    run_cli(
        oracle,
        "init",
        "--year",
        "2024",
        "--leave-year-start",
        "2024-01-14",
        "--pay-periods",
        "26",
        "--annual-accrual",
        "0",
        "--annual-start",
        "20",
        data_dir=data_dir,
    )
    run_cli(
        oracle,
        "init",
        "--year",
        "2025",
        "--leave-year-start",
        "2025-01-12",
        "--pay-periods",
        "26",
        "--annual-accrual",
        "0",
        "--annual-start",
        "30",
        data_dir=data_dir,
    )
    for year, day, hours in (("2024", "2024-02-29", "1"), ("2025", "2025-02-28", "2")):
        run_cli(
            oracle,
            "add",
            "--year",
            year,
            "--date",
            day,
            "--category",
            "annual",
            "--used",
            hours,
            "--status",
            "approved",
            data_dir=data_dir,
        )


def build_lifecycle_store(oracle: Oracle, data_dir: Path) -> None:
    """The comp-lifecycle fixture (planner ruling, Row 8).

    The comp lot analyzer reads a stored ``expiration_date`` on the earned lot
    and ``earned_transaction_id`` links on the disposal rows. The CLI ``add``
    command cannot express either (comp expiration is derived in memory and
    FIFO links are never persisted), so the four comp rows are written
    directly into the ledger after ``init``. The frozen date is 2026-07-15 so
    the 2026-06-30 comp lot has matured, matching
    ``test_comp_lifecycle_reconciles_and_uses_matured_lots_only``.
    """
    run_cli(
        oracle,
        "init",
        "--year",
        "2026",
        "--leave-year-start",
        "2026-01-01",
        "--pay-periods",
        "26",
        "--annual-accrual",
        "0",
        "--annual-start",
        "0",
        "--sick-start",
        "0",
        "--comp-start",
        "2",
        data_dir=data_dir,
    )
    ledger_path = data_dir / "leave_years" / "2026.json"
    ledger = json.loads(ledger_path.read_text(encoding="utf-8"))
    ledger["transactions"].extend(
        [
            {
                "id": "comp-earned",
                "date": "2026-01-01",
                "category": "comp",
                "direction": "earned",
                "hours": 10,
                "status": "reconciled",
                "source": "manual",
                "expiration_date": "2026-06-30",
            },
            {
                "id": "comp-use-before",
                "date": "2026-03-02",
                "category": "comp",
                "direction": "used",
                "hours": 4,
                "status": "reconciled",
                "source": "manual",
                "earned_transaction_id": "comp-earned",
            },
            {
                "id": "comp-pay",
                "date": "2026-06-30",
                "category": "comp",
                "direction": "paid_out",
                "hours": 4,
                "status": "planned",
                "source": "manual",
                "earned_transaction_id": "comp-earned",
            },
            {
                "id": "comp-use-after",
                "date": "2026-07-01",
                "category": "comp",
                "direction": "used",
                "hours": 2,
                "status": "planned",
                "source": "manual",
                "earned_transaction_id": "comp-earned",
            },
        ]
    )
    write_json(ledger_path, ledger)


def normalize_store(data_dir: Path, names: tuple[str, ...]) -> None:
    for name in names:
        path = data_dir / name
        value = json.loads(path.read_text(encoding="utf-8"))
        if name.startswith("leave_years/"):
            for transaction in value["transactions"]:
                if transaction.get("source") == "manual":
                    transaction["created_at"] = NORMALIZED_TIMESTAMP
                    transaction["updated_at"] = NORMALIZED_TIMESTAMP
        if name == "holiday_cache/federal_holidays_2026.json":
            value["generated_at"] = NORMALIZED_TIMESTAMP
        write_json(path, value)


def copy_store(source: Path, destination: Path, names: tuple[str, ...] = STORED_FILES) -> None:
    for name in names:
        target = destination / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source / name, target)


def tree_hashes(base: Path) -> dict[str, str]:
    return {path.relative_to(base).as_posix(): sha256(path) for path in sorted(base.rglob("*")) if path.is_file()}


def tree_digest(files: dict[str, str]) -> str:
    payload = "".join(f"{name}\0{digest}\n" for name, digest in sorted(files.items()))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


class FrozenDate(DateClass):
    @classmethod
    def today(cls) -> "FrozenDate":
        return cls.fromisoformat(FROZEN_DATE)


def invoke_json(application, runner, *args: str, data_dir: Path) -> dict:
    result = runner.invoke(application, [*args, "--json", "--data-dir", str(data_dir)])
    if result.exit_code != 0:
        raise RuntimeError(f"command failed ({result.exit_code}): {args}\n{result.output}")
    return json.loads(result.stdout)


def assert_expected(case_id: str, actual: object, expected: object) -> None:
    if actual != expected:
        raise AssertionError(f"{case_id}: expected {expected!r}, observed {actual!r}")


def write_goldens(oracle: Oracle, data_dir: Path, golden_dir: Path) -> list[dict]:
    import typer.testing

    sys.path.insert(0, str(oracle.source))
    balances = import_module(f"{oracle.package}.commands.balances")
    app_module = import_module(f"{oracle.package}.cli_app")
    read_api = import_module(f"{oracle.package}.read_api")
    if not Path(app_module.__file__).resolve().is_relative_to(oracle.source):
        raise RuntimeError("The parity command loaded outside the archived oracle source.")
    if not Path(read_api.__file__).resolve().is_relative_to(oracle.source):
        raise RuntimeError("The shared read API loaded outside the archived oracle source.")
    app = app_module.app

    balances._date = FrozenDate
    runner = typer.testing.CliRunner()
    cases = []

    for day, case_id in BALANCE_CASES.items():
        payload = invoke_json(app, runner, "balance", "--year", "2026", "--as-of", day, data_dir=data_dir)
        for category, expected in EXPECTED_BALANCES[day].items():
            assert_expected(f"{case_id} {category}", payload["balances"][category], expected)
        relative = f"balance-{day}.json"
        write_json(golden_dir / relative, payload)
        cases.append(
            {
                "case_id": case_id,
                "operation": "dated_balance",
                "request": {"as_of": day, "local_date": FROZEN_DATE},
                "expected_file": f"android/qa/golden/{FIXTURE_ID}/{relative}",
                "expected": {
                    "year": 2026,
                    "as_of": day,
                    "balances": EXPECTED_BALANCES[day],
                },
                "stored_state": "unchanged",
            }
        )

    period = invoke_json(app, runner, "pay-period", "--year", "2026", "--date", "2026-01-24", data_dir=data_dir)
    assert_expected("period earned annual", period["activity"]["earned"]["annual"], 6.0)
    assert_expected("period used annual", period["activity"]["used"]["annual"], 14.0)
    assert_expected("period ending annual", period["ending_balances"]["annual"], 92.0)
    assert_expected("period ending sick", period["ending_balances"]["sick"], 24.0)
    write_json(golden_dir / "pay-period-2026-01-24.json", period)
    cases.append(
        {
            "case_id": "T-CAL-BAL-03",
            "operation": "pay_period",
            "request": {"date": "2026-01-24", "local_date": FROZEN_DATE},
            "expected_file": f"android/qa/golden/{FIXTURE_ID}/pay-period-2026-01-24.json",
            "expected": {
                "period": {"start_date": "2026-01-11", "end_date": "2026-01-24", "pay_date": "2026-01-30"},
                "activity": {"earned": {"annual": 6.0, "sick": 4.0}, "used": {"annual": 14.0, "sick": 0.0}},
                "ending_balances": {"annual": 92.0, "sick": 24.0},
            },
            "stored_state": "unchanged",
        }
    )

    activity = invoke_json(app, runner, "activity", "--year", "2026", "--date", "2026-01-16", data_dir=data_dir)
    assert_expected("day used annual", activity["activity"]["used"]["annual"], 2.0)
    write_json(golden_dir / "activity-2026-01-16.json", activity)
    cases.append(
        {
            "case_id": "T-CAL-NAV-01",
            "operation": "day_activity",
            "request": {"date": "2026-01-16", "local_date": FROZEN_DATE},
            "expected_file": f"android/qa/golden/{FIXTURE_ID}/activity-2026-01-16.json",
            "expected": {
                "has_activity": True,
                "activity": {"used": {"annual": 2.0}},
                "physical_absence_hours": 2.0,
            },
            "stored_state": "unchanged",
        }
    )

    month = invoke_json(app, runner, "month", "--year", "2026", "--month", "1", data_dir=data_dir)
    assert_expected("month today", month["today"], FROZEN_DATE)
    assert_expected("month today annual", month["balance_as_of_today"]["balances"]["annual"], 90.0)
    assert_expected("month today sick", month["balance_as_of_today"]["balances"]["sick"], 20.0)
    assert_expected("month today marker", [day["date"] for day in month["days"] if day["is_today"]], [FROZEN_DATE])
    # ACCT-005: the accrual-only alias keeps its pinned due/forecast hours...
    assert_expected("month accrual-only annual", month["projected_balance"]["balances"]["annual"], 246.0)
    assert_expected("month accrual-only sick", month["projected_balance"]["balances"]["sick"], 124.0)
    assert_expected("month accrual-only risk", month["projected_balance"]["use_or_lose"]["use_or_lose"], 6.0)
    # ...and the new scheduled year-end key carries the scheduled scenario:
    # 100 + 156 - 8 - 2 - 4 - 3 = 239 through the inclusive close.
    scheduled = month["scheduled_year_end"]
    assert_expected("month scheduled scenario", scheduled["scenario"], "scheduled_year_end")
    assert_expected("month scheduled close", scheduled["project_to"], "2027-01-09")
    assert_expected("month scheduled annual", scheduled["balances"]["annual"], 239.0)
    assert_expected("month scheduled sick", scheduled["balances"]["sick"], 124.0)
    assert_expected("month scheduled carry", scheduled["use_or_lose"]["annual_carryover"], 239.0)
    assert_expected("month scheduled risk", scheduled["use_or_lose"]["use_or_lose"], 0.0)
    write_json(golden_dir / "month-2026-01.json", month)
    cases.append(
        {
            "case_id": "T-CAL-NAV-01",
            "operation": "month_view",
            "request": {"year": 2026, "month": 1, "local_date": FROZEN_DATE},
            "expected_file": f"android/qa/golden/{FIXTURE_ID}/month-2026-01.json",
            "expected": {
                "today": FROZEN_DATE,
                "balance_as_of_today": {"annual": 90.0, "sick": 20.0},
                "is_today": [FROZEN_DATE],
            },
            "stored_state": "unchanged",
        }
    )

    # CORE-001: the Summary headline is leave taken through today. The
    # archived shared read API answers the same fixed reports request the
    # phone bridge sends; the raw labeled rows below are the pinned oracle.
    summary_files = {
        name: json.loads((data_dir / name).read_text(encoding="utf-8"))
        for name in (
            "config.json",
            "leave_years/2026.json",
            "holiday_cache/federal_holidays_2026.json",
        )
    }
    summary = read_api.reports(summary_files, {"year": 2026}, local_date=FROZEN_DATE)
    # Legacy-only capture is scoped to HISTORICAL oracles: only a revision
    # whose read API predates CORE-001 (no summary_rows function) may omit
    # the Summary output. A candidate that defines summary_rows but returns
    # a response without the key fails the capture outright — a missing
    # Summary must never pass silently.
    if not hasattr(read_api, "summary_rows"):
        return cases
    if "summary_rows" not in summary:
        raise AssertionError(
            "CORE-001: the candidate read API defines summary_rows but the reports response omits it."
        )
    summary_rows = summary["summary_rows"]
    assert_expected(
        "summary row keys",
        [row["key"] for row in summary_rows],
        [
            "taken_through_today",
            "future_scheduled",
            "full_leave_year",
            "comp_used",
            "travel_comp_used",
            "religious_comp_used",
            "credit_used",
            "credit_earned",
            "overtime_worked",
        ],
    )
    # C has 8 h used Jan 13 and 2 h used Jan 16 (both approved) through the
    # frozen date, and 4 + 3 planned on Jan 22/25: taken 10, scheduled 7,
    # full year 17; comp, credit and overtime are zero.
    assert_expected("summary hours", [row["hours"] for row in summary_rows], [10.0, 7.0, 17.0, 0, 0, 0, 0, 0, 0])
    assert_expected(
        "summary basis dates",
        [(row["start_date"], row["end_date"]) for row in summary_rows[:3]],
        [
            ("2026-01-11", "2026-01-16"),
            ("2026-01-17", "2027-01-09"),
            ("2026-01-11", "2027-01-09"),
        ],
    )
    write_json(golden_dir / "summary-2026-01-16.json", summary)
    cases.append(
        {
            "case_id": "T-REP-SUM-01",
            "operation": "reports",
            "request": {"year": 2026, "local_date": FROZEN_DATE},
            "expected_file": f"android/qa/golden/{FIXTURE_ID}/summary-2026-01-16.json",
            "expected": {
                "year": 2026,
                "summary_rows": [{"key": row["key"], "hours": row["hours"]} for row in summary_rows],
            },
            "stored_state": "unchanged",
        }
    )
    return cases


def mutate_utf8(store: Path) -> None:
    (store / "leave_years" / "2026.json").write_bytes(b'{"schema_version": 1, "leave_year": 2026, "x": "\xff"}\n')


def mutate_future_schema(store: Path) -> None:
    path = store / "leave_years" / "2026.json"
    value = json.loads(path.read_text(encoding="utf-8"))
    value["schema_version"] = 2
    write_json(path, value)


def mutate_invalid_values(store: Path) -> None:
    path = store / "leave_years" / "2026.json"
    value = json.loads(path.read_text(encoding="utf-8"))
    for transaction in value["transactions"]:
        if transaction.get("source") == "manual":
            transaction["hours"] = "four"
            break
    write_json(path, value)


def mutate_duplicate_ids(store: Path) -> None:
    path = store / "leave_years" / "2026.json"
    value = json.loads(path.read_text(encoding="utf-8"))
    manual = next(tx for tx in value["transactions"] if tx.get("source") == "manual")
    value["transactions"].append(dict(manual))
    write_json(path, value)


def mutate_missing_ledger(store: Path) -> None:
    (store / "leave_years" / "2026.json").unlink()


def mutate_malformed_json(store: Path) -> None:
    path = store / "leave_years" / "2026.json"
    path.write_bytes(path.read_bytes()[:120])


def build_marker_fixture(oracle: Oracle, source: Path, output: Path, provenance: dict) -> str:
    """Build the developer-only marker overlap fixture.

    Same store as calendar-2026, but every stored ``pay_date`` equals its
    period end (display offset 0) and a 2027 holiday cache adds one synthetic
    January 9, 2027 entry, so January 9 carries all four events: holiday,
    payday, pay-period end 26, and the leave-year end. Returns the tree digest.
    """
    marker_dir = output / MARKER_FIXTURE_DIR
    copy_store(source, marker_dir)

    ledger_path = marker_dir / "leave_years/2026.json"
    ledger = json.loads(ledger_path.read_text(encoding="utf-8"))
    for period in ledger["pay_periods"]:
        period["pay_date"] = period["end_date"]
    write_json(ledger_path, ledger)

    with tempfile.TemporaryDirectory(prefix="use-or-lose-marker-holidays-") as directory:
        holiday_temp = Path(directory)
        run_cli(oracle, "holidays", "--action", "generate", "--year", "2027", data_dir=holiday_temp)
        cache_path = holiday_temp / "holiday_cache" / "federal_holidays_2027.json"
        cache = json.loads(cache_path.read_text(encoding="utf-8"))
        synthetic = dict(cache["holidays"][0])
        synthetic.update(
            {
                "actual_date": "2027-01-09",
                "observed_date": "2027-01-09",
                "display_date": "2027-01-09",
                "name": "Overlap Test Day",
                "short_name": "Overlap",
                "code": "overlap-test",
                "manual_override": True,
                "source": "fixture",
            }
        )
        cache["holidays"].append(synthetic)
        cache["holidays"].sort(key=lambda row: str(row.get("display_date") or row.get("observed_date") or ""))
        cache["generated_at"] = NORMALIZED_TIMESTAMP
        write_json(marker_dir / "holiday_cache/federal_holidays_2027.json", cache)

    files = tree_hashes(marker_dir)
    write_json(
        output / QA / "fixtures" / f"{MARKER_FIXTURE_ID}.manifest.json",
        {
            "schema_version": 1,
            "fixture_id": MARKER_FIXTURE_ID,
            "description": (
                "Developer-only marker overlap fixture for T-CAL-MARK-01. The "
                "calendar-2026 store with every stored pay_date equal to its "
                "period end (display offset 0) and a 2027 holiday cache with "
                "one synthetic January 9, 2027 entry, so January 9 carries all "
                "four events: holiday, payday, pay-period end 26, leave-year end."
            ),
            **provenance,
            "base_fixture": FIXTURE_ID,
            "frozen_local_date": FROZEN_DATE,
            "timezone": TIMEZONE,
            "store": {
                "path": f"android/qa/fixtures/marker-fixture/{MARKER_FIXTURE_ID}",
                "files": files,
                "tree_digest": tree_digest(files),
                "notes": [
                    "Zero display payday offset is baked into the stored pay_date fields.",
                    "The synthetic holiday never leaves developer fixtures; production "
                    "holiday data comes from offline generation or restored backups.",
                ],
            },
            "cases": [
                {
                    "case_id": "T-CAL-MARK-01",
                    "expectation": (
                        "January 9, 2027 shows holiday, payday, pay-period end 26 and "
                        "leave-year end together; January 2026 still shows Jan 1/19 "
                        "holidays, Jan 24 period end and Jan 30 payday."
                    ),
                }
            ],
        },
    )
    return tree_digest(files)


def build_storage_fixtures(source: Path, output: Path, provenance: dict) -> None:
    variants = {
        "invalid-utf8": mutate_utf8,
        "future-schema": mutate_future_schema,
        "invalid-values": mutate_invalid_values,
        "duplicate-ids": mutate_duplicate_ids,
        "missing-ledger": mutate_missing_ledger,
        "malformed-json": mutate_malformed_json,
    }
    cases = []
    for name, mutate in variants.items():
        destination = output / STORAGE_DIR / name
        shutil.copytree(source, destination)
        mutate(destination)
        cases.append(
            {
                "case_id": f"STORE-INVALID-{name.upper().replace('-', '_')}",
                "path": f"android/qa/fixtures/storage/{name}",
                "defect": name,
                "expected_stage": "decode" if name == "invalid-utf8" else "validation",
                "expected": "Reject without replacing the active generation; the prior complete store remains readable.",
                "stored_state": "unchanged",
            }
        )
    write_json(
        output / STORAGE_DIR / "manifest.json",
        {
            "schema_version": 1,
            "fixture_id": "storage-invalid",
            "base_fixture": FIXTURE_ID,
            **provenance,
            "frozen_local_date": FROZEN_DATE,
            "timezone": TIMEZONE,
            "cases": cases,
            "notes": [
                "Each variant is a complete copy of the Calendar 2026 store with one defect.",
                "I04 must reject decode, schema, shape, value, uniqueness and completeness defects before publication.",
                "Cross-year and archive semantic validation remains with the restore milestones.",
            ],
        },
    )


def write_fixture_manifest(
    output: Path,
    fixture_dir: Path,
    description: str,
    provenance: dict,
    cases: list[dict] | None = None,
    frozen_local_date: str = FROZEN_DATE,
) -> str:
    fixture = output / fixture_dir
    files = tree_hashes(fixture)
    digest = tree_digest(files)
    manifest = {
        "schema_version": 1,
        "fixture_id": fixture.name,
        "description": description,
        **provenance,
        "frozen_local_date": frozen_local_date,
        "timezone": TIMEZONE,
        "store": {
            "path": fixture_dir.as_posix(),
            "files": files,
            "tree_digest": digest,
            "notes": [
                "Manual transaction and holiday-cache timestamps are normalized to the frozen local date.",
                "Automatic accrual rows keep their date-derived audit timestamps.",
                "Local lock files and backup directories are excluded.",
            ],
        },
    }
    if cases is not None:
        manifest["cases"] = cases
    write_json(fixture.with_name(f"{fixture.name}.manifest.json"), manifest)
    return digest


def write_goldens_from(source_root: Path, oracle_revision: str, output: Path) -> None:
    """The ACCT-005 golden generator: reproduce only the Calendar 2026
    golden outputs from an existing pinned fixture tree.

    The manifest-listed input hashes are verified first (every relative
    name against its SHA-256, then the sorted tree digest); the canonical
    files are copied to scratch; the frozen CLI oracle runs from the
    archived candidate source; and only the named golden outputs land in
    the empty output root. The pinned input provenance is never rewritten
    and the generated fixture trees never travel back into the repository.
    """
    manifest_path = source_root.parent / f"{source_root.name}.manifest.json"
    if not manifest_path.is_file():
        raise ValueError(f"No manifest for the fixture root: {manifest_path}")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    listed = manifest.get("store", {}).get("files")
    if not isinstance(listed, dict):
        raise ValueError("The manifest has no store.files hash map.")
    for name in sorted(listed):
        path = source_root / name
        if not path.is_file():
            raise ValueError(f"Manifest file missing from the fixture root: {name}")
        if sha256(path) != listed[name]:
            raise ValueError(f"Manifest hash mismatch for {name}")
    recomputed = {name: sha256(source_root / name) for name in sorted(listed)}
    if tree_digest(recomputed) != manifest.get("store", {}).get("tree_digest"):
        raise ValueError("The fixture tree digest does not match the manifest.")

    with tempfile.TemporaryDirectory(prefix="use-or-lose-goldens-work-") as directory:
        work = Path(directory).resolve()
        oracle = Oracle.extract(oracle_revision, work / "oracle")
        store = work / "store"
        # Canonical files only: the manifest excludes lock files and any
        # unrelated fixtures, and the hash check above pinned each one.
        copy_store(source_root, store, tuple(sorted(listed)))
        write_goldens(oracle, store, output / GOLDEN_DIR)
    print(f"goldens: {output / GOLDEN_DIR}")
    for path in sorted((output / GOLDEN_DIR).glob("*.json")):
        print(f"  {path.relative_to(output).as_posix()}: {sha256(path)}")


def main() -> None:
    fixtures = {
        "calendar": (
            build_temp_store,
            FIXTURE_DIR,
            "Pinned synthetic Calendar balance fixture for Android bridge, core and store milestones.",
        ),
        "analytics-history-1": (
            lambda oracle, d: build_analytics_history_store(oracle, d, 1),
            analytics_history_dir(1),
            "T-REP-HISTORY-01 analytics history, 1 month (10 h total).",
        ),
        "analytics-history-6": (
            lambda oracle, d: build_analytics_history_store(oracle, d, 6),
            analytics_history_dir(6),
            "T-REP-HISTORY-01 analytics history, 6 months (52 h total).",
        ),
        "analytics-history-11": (
            lambda oracle, d: build_analytics_history_store(oracle, d, 11),
            analytics_history_dir(11),
            "T-REP-HISTORY-01 analytics history, 11 months (94 h total).",
        ),
        "yoy": (
            build_yoy_store,
            YOY_DIR,
            "T-REP-YOY-01 year-over-year fixture: 2024 opening 20 h, 2025 opening 30 h.",
        ),
        "dense-month": (
            build_dense_month_store,
            DENSE_MONTH_DIR,
            "Dense-month fixture: one entry per January 2026 weekday with long comments.",
        ),
        "lifecycle": (
            build_lifecycle_store,
            LIFECYCLE_FIXTURE_DIR,
            "Comp-lifecycle fixture: a matured comp lot with linked use/payout (seven views).",
        ),
        "carryover": (
            build_carryover_store,
            CARRYOVER_FIXTURE_DIR,
            "Pinned synthetic Carryover source fixture for the YEAR-CARRY-01 acceptance case.",
        ),
        "editable": (
            build_editable_store,
            EDITABLE_FIXTURE_DIR,
            "Pinned synthetic Editable day fixture for the T-CAL-DAY-01 acceptance case.",
        ),
        "history": (
            build_history_store,
            HISTORY_FIXTURE_DIR,
            "Pinned synthetic history fixture for the T-CAL-HISTORY-01 acceptance case.",
        ),
    }
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--output-dir", type=Path, help="Empty output directory. Defaults to a new temporary directory."
    )
    parser.add_argument("--oracle-revision", default="HEAD", help="Git revision of the desktop CLI source to archive.")
    parser.add_argument("--only", choices=fixtures, help="Reproduce just one fixture family.")
    parser.add_argument(
        "--goldens-from",
        type=Path,
        help="With --only calendar: capture only the Calendar 2026 goldens from this existing "
        "fixture root. The manifest-listed input hashes are verified, the canonical files are "
        "copied to scratch, the frozen CLI oracle runs from the archived candidate source, and "
        "only android/qa/golden/calendar-2026/* land in the empty output root.",
    )
    args = parser.parse_args()
    output = args.output_dir or Path(tempfile.mkdtemp(prefix="use-or-lose-fixtures-"))
    output = output.resolve()
    if output.exists() and (not output.is_dir() or any(output.iterdir())):
        parser.error("--output-dir must be a new or empty directory")

    if args.goldens_from is not None:
        if args.only != "calendar":
            parser.error("--goldens-from requires --only calendar")
        print(f"output: {output}")
        write_goldens_from(args.goldens_from.resolve(), args.oracle_revision, output)
        return

    print(f"output: {output}")
    with tempfile.TemporaryDirectory(prefix="use-or-lose-fixture-work-") as directory:
        work = Path(directory).resolve()
        oracle = Oracle.extract(args.oracle_revision, work / "oracle")
        provenance = oracle.provenance()
        for target in [args.only] if args.only else fixtures:
            build, fixture_dir, description = fixtures[target]
            store = work / target
            build(oracle, store)
            names = (
                (*STORED_FILES, "leave_years/2027.json")
                if target == "history"
                else (
                    (
                        "config.json",
                        "leave_years/2024.json",
                        "leave_years/2025.json",
                    )
                    if target == "yoy"
                    else (("config.json", "leave_years/2026.json") if target == "lifecycle" else STORED_FILES)
                )
            )
            normalize_store(store, names)
            copy_store(store, output / fixture_dir, names)
            cases = write_goldens(oracle, store, output / GOLDEN_DIR) if target == "calendar" else None
            digest = write_fixture_manifest(
                output,
                fixture_dir,
                description,
                provenance,
                cases,
                frozen_local_date=LIFECYCLE_FROZEN_DATE if target == "lifecycle" else FROZEN_DATE,
            )
            print(f"{fixture_dir.name}: {digest}")
            if target == "calendar":
                build_storage_fixtures(output / fixture_dir, output, provenance)
                marker_digest = build_marker_fixture(oracle, output / fixture_dir, output, provenance)
                print(f"{MARKER_FIXTURE_ID}: {marker_digest}")


if __name__ == "__main__":
    main()
