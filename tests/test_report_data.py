"""8A1 value-level acceptance for the typed report data model (Row 8)."""

from __future__ import annotations

import copy
import json
from decimal import Decimal
from pathlib import Path

from useorlose.report_data import ReportRequest, build_report

FIXTURES = Path(__file__).resolve().parents[1] / "android" / "qa" / "fixtures"
FROZEN_DATE = "2026-01-16"


def load_fixture(relative: str) -> dict:
    base = FIXTURES / relative
    files: dict = {}
    for path in sorted(base.rglob("*")):
        if path.is_file() and path.suffix == ".json":
            files[path.relative_to(base).as_posix()] = json.loads(path.read_text(encoding="utf-8"))
    return files


def with_sick_use(files: dict) -> dict:
    copied = copy.deepcopy(files)
    copied["leave_years/2026.json"]["transactions"].append(
        {
            "id": "20260115-001",
            "date": "2026-01-15",
            "category": "sick",
            "direction": "used",
            "hours": 2,
            "status": "approved",
            "source": "manual",
        }
    )
    return copied


def test_balance_annual_axis_policy_and_points():
    files = load_fixture("calendar-2026")
    result = build_report(
        files, ReportRequest(family="balance", year=2026, category="annual", cutoff=FROZEN_DATE), local_date=FROZEN_DATE
    )
    assert result.y_axis == (0, 350)
    assert result.y_step == Decimal("50")
    assert result.use_or_lose_threshold == Decimal("240")
    points = dict(result.points)
    assert points["2026-01-24"] == "92.00"  # T-REP-CHART-01
    assert result.cutoff == FROZEN_DATE
    assert result.contributors  # the series depends on effective transactions


def test_balance_sick_rounds_up_to_hundred():
    files = load_fixture("calendar-2026")
    result = build_report(
        files, ReportRequest(family="balance", year=2026, category="sick", cutoff=FROZEN_DATE), local_date=FROZEN_DATE
    )
    # sick closes at 124 h (20 + 26*4); round-up-hundred -> 200.
    assert result.y_axis == (0, 200)
    assert result.y_step == Decimal("50")
    assert result.use_or_lose_threshold is None
    assert dict(result.points)["2026-01-24"] == "24.00"


def test_comparison_year_over_year_clamps_leap_day():
    files = load_fixture("yoy-fixture/yoy-comparison")
    result = build_report(
        files, ReportRequest(family="comparison", category="annual", cutoff="2024-02-29"), local_date=FROZEN_DATE
    )
    points = {year: hours for year, _date, hours in result.points}
    assert points[2024] == "19.00"  # T-REP-YOY-01
    assert points[2025] == "28.00"


def test_month_report_period_and_today_balances():
    files = load_fixture("calendar-2026")
    result = build_report(
        files, ReportRequest(family="month", year=2026, month=1, cutoff=FROZEN_DATE), local_date=FROZEN_DATE
    )
    assert len(result.days) == 42
    balances = dict(result.today_balances)
    assert balances["Annual"] == "90.00"  # T-REP-MONTH-01
    assert balances["Sick"] == "20.00"
    period = result.pay_periods[0]
    assert period["totals"]["annual"]["earned"] == 6.0
    assert period["totals"]["annual"]["used"] == 14.0
    assert period["ending_balances"]["annual"] == 92.0
    assert period["ending_balances"]["sick"] == 24.0
    assert result.generated_at == f"{FROZEN_DATE} 00:00"


def test_seasonality_january_17_hours_four_entries():
    files = load_fixture("calendar-2026")
    result = build_report(
        files,
        ReportRequest(family="seasonality", year=2026, grouping="month", cutoff=FROZEN_DATE),
        local_date=FROZEN_DATE,
    )
    january = result.rows[0]
    assert january["through_today"] == 10.0
    assert january["future_scheduled"] == 7.0
    assert january["full_leave_year"] == 17.0  # T-REP-SEA-01
    assert len(result.transactions) == 4


def test_heatmap_year_has_one_row_per_day():
    files = load_fixture("calendar-2026")
    result = build_report(
        files, ReportRequest(family="heatmap", year=2026, view="year", cutoff=FROZEN_DATE), local_date=FROZEN_DATE
    )
    assert len(result.rows) == 364
    assert result.maximum == 8.0
    assert result.rows[0]["date"] == files["leave_years/2026.json"]["leave_year_start"]


def test_cumulative_annual_and_annual_plus_sick():
    files = load_fixture("calendar-2026")
    annual = build_report(
        files,
        ReportRequest(family="cumulative", year=2026, categories=("annual",), cutoff=FROZEN_DATE),
        local_date=FROZEN_DATE,
    )
    assert annual.summary["total_hours"] == 17.0  # T-REP-CUM-01

    combined = build_report(
        with_sick_use(files),
        ReportRequest(family="cumulative", year=2026, categories=("annual", "sick"), cutoff=FROZEN_DATE),
        local_date=FROZEN_DATE,
    )
    assert combined.summary["total_hours"] == 19.0


def test_lifecycle_matured_lot_math():
    files = load_fixture("lifecycle-fixture/comp-lifecycle")
    result = build_report(
        files, ReportRequest(family="lifecycle", year=2026, cutoff="2026-07-15"), local_date="2026-07-15"
    )
    metrics = {row["metric"]: row for row in result.summary}
    # 6 overtime/comp rows + 2 comp-net + 5 credit + 2 credit-net = 15.
    assert len(result.summary) == 15
    assert metrics["Outstanding Comp"]["full_leave_year"] == 2
    assert result.lots[0]["projected_remaining"] == 0
    matured = result.matured_summary[0]
    assert matured["used_before_expiration"] == 4
    assert matured["percentage_consumed"] == 40
