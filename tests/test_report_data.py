"""8A1 value-level acceptance for the typed report data model (Row 8)."""

from __future__ import annotations

import copy
import json
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

from useorlose.report_data import (
    HeatmapCompatibility,
    ReportRequest,
    build_report,
    heatmap_rows,
)
from useorlose.transaction_effects import transaction_is_physical_absence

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


# Issue #160: the shared round-up-hundred boundary table. The ceiling is the
# next multiple of 100 (or 0 for non-positive input); fractional overshoots
# above a multiple of 100 still round up to the next multiple.
_SHARED_ROUND_HUNDRED_BOUNDARIES = [
    (Decimal("-1"), Decimal("0")),
    (Decimal("0"), Decimal("0")),
    (Decimal("1"), Decimal("100")),
    (Decimal("99.50"), Decimal("100")),
    (Decimal("100"), Decimal("100")),
    (Decimal("100.01"), Decimal("200")),
    (Decimal("100.50"), Decimal("200")),
    (Decimal("101"), Decimal("200")),
    (Decimal("124"), Decimal("200")),
    (Decimal("240"), Decimal("300")),
    (Decimal("300"), Decimal("300")),
    (Decimal("301"), Decimal("400")),
]


@pytest.mark.parametrize("value,expected", _SHARED_ROUND_HUNDRED_BOUNDARIES)
def test_round_up_to_hundred_shared_boundaries(value, expected):
    from useorlose.report_format import round_up_to_hundred

    assert round_up_to_hundred(value) == expected


def test_sick_chart_y_max_covers_maximum_point():
    # Issue #160: an approved 23.50 h sick use on Jan 25 drops the year-end
    # balance to 100.50 h (20 + 26*4 - 23.50). The ceiling axis must be
    # (0, 200) - not the old (0, 100) - so the final point is drawn inside
    # the plot instead of being clamped to the plot top.
    import io

    from PIL import Image

    from useorlose.render import render_png, render_png_hit_regions
    from useorlose.report_data import result_payload

    files = load_fixture("calendar-2026")
    files["leave_years/2026.json"]["transactions"].append(
        {
            "id": "20260125-901",
            "date": "2026-01-25",
            "category": "sick",
            "direction": "used",
            "hours": 23.50,
            "status": "approved",
            "source": "manual",
        }
    )
    result = build_report(
        files,
        ReportRequest(family="balance", year=2026, category="sick", cutoff="2027-01-09"),
        local_date=FROZEN_DATE,
    )

    points = dict(result.points)
    assert points["2026-01-24"] == "24.00"  # first point: 20 opening + 4 accrued
    assert points["2027-01-09"] == "100.50"  # final point: 20 + 26*4 - 23.50
    maximum = max(Decimal(value) for value in points.values())
    assert maximum == Decimal("100.50")
    assert result.y_axis == (0, 200)
    assert all(Decimal("0") <= Decimal(value) <= Decimal("200") for value in points.values())

    payload = result_payload(result, profile="balance-1610")
    regions = render_png_hit_regions(payload)
    final = next(region for region in regions if region["key"] == "period_end=2027-01-09")
    # The final point's hit region is the diamond's box, centered at the last
    # x position (1580) and the 100.50 h y position on a (0, 200) axis (515).
    assert ((final["x0"] + final["x1"]) / 2, (final["y0"] + final["y1"]) / 2) == (1580, 515)

    image = Image.open(io.BytesIO(render_png(payload))).convert("RGB")
    # The blue diamond is drawn at that image position - inside the plot,
    # not clamped to the plot top (y=122) by a too-small axis.
    assert image.getpixel((1580, 515)) == (0x4F, 0x81, 0xBD)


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


def _heatmap_snapshot(transactions, *, start="2026-01-11", end="2027-01-09"):
    return {"leave_year_start": start, "leave_year_end": end, "transactions": list(transactions)}


def test_heatmap_shared_engine_default_selector_semantics():
    """The pure shared engine: the default call keeps the I13 selector -
    one row per day, the cutoff split, the maximum, effective transactions
    only, physical absence for all-used, and the category label as the
    cell text for category selections."""
    snapshot = _heatmap_snapshot(
        [
            {
                "id": "past",
                "date": "2026-01-12",
                "category": "annual",
                "direction": "used",
                "hours": 4,
                "status": "approved",
            },
            {
                "id": "future",
                "date": "2026-06-01",
                "category": "annual",
                "direction": "used",
                "hours": 6,
                "status": "planned",
            },
            {
                "id": "denied",
                "date": "2026-01-12",
                "category": "sick",
                "direction": "used",
                "hours": 9,
                "status": "denied",
            },
        ]
    )
    cutoff = date(2026, 2, 1)
    rows, maximum = heatmap_rows(snapshot, cutoff, "all-used")
    assert len(rows) == 364
    assert maximum == 6.0
    by_date = {row["date"]: row for row in rows}
    jan12 = by_date["2026-01-12"]
    assert jan12["through_today"] == 4.0
    assert jan12["future_scheduled"] == 0.0
    assert jan12["full_day_total"] == 4.0
    assert by_date["2026-06-01"]["future_scheduled"] == 6.0
    assert by_date["2026-06-01"]["full_day_total"] == 6.0
    # The denied sick row is ineffective: absent from all-used and from
    # the sick:used grid.
    assert jan12["categories"] == "annual"
    sick_rows, _sick_max = heatmap_rows(snapshot, cutoff, "sick:used")
    assert all(row["full_day_total"] == 0.0 for row in sick_rows)
    # Default category text is the category name, even on empty days.
    assert next(row for row in sick_rows if row["date"] == "2026-01-13")["categories"] == "sick"


def test_heatmap_shared_engine_desktop_compatibility_inputs():
    """The named compatibility input: the caller's eligibility predicate,
    selection projection and category text are honored by the one shared
    engine - no second implementation."""
    snapshot = _heatmap_snapshot(
        [
            {
                "id": "voided",
                "date": "2026-01-12",
                "category": "comp",
                "direction": "used",
                "hours": 5,
                "status": "voided",
            },
            {
                "id": "comp",
                "date": "2026-01-12",
                "category": "comp",
                "direction": "used",
                "hours": 2,
                "status": "approved",
            },
            {
                "id": "ppl",
                "date": "2026-01-12",
                "category": "ppl",
                "direction": "used",
                "hours": 8,
                "status": "approved",
            },
        ]
    )

    def legacy_effective(row):
        # The desktop's positive-hours/effective filter: no raise for the
        # retired "voided" status, unlike transaction_is_effective.
        return str(row.get("status", "")).lower() not in {"denied", "cancelled", "voided", "deleted"}

    def legacy_projection(category, direction, transactions):
        rows = [row for row in transactions if row.get("category") == category and row.get("direction") == direction]
        if category == "fmla" and direction == "used":
            rows.extend(
                {**row, "category": "fmla", "derived": True}
                for row in transactions
                if row.get("category") == "ppl" and transaction_is_physical_absence(row)
            )
        return rows

    compat = HeatmapCompatibility(
        effective=legacy_effective,
        projection=legacy_projection,
        category_text=lambda day_rows, category: category if day_rows else "",
    )
    # The default engine raises on the retired status; the compat input
    # replaces the predicate instead.
    with pytest.raises(ValueError):
        heatmap_rows(snapshot, date(2026, 2, 1), "comp:used")
    comp_rows, _maximum = heatmap_rows(snapshot, date(2026, 2, 1), "comp:used", compat=compat)
    assert next(row for row in comp_rows if row["date"] == "2026-01-12")["full_day_total"] == 2.0
    # The projection adds the PPL-derived FMLA tracking hours.
    fmla_rows, _fmla_max = heatmap_rows(snapshot, date(2026, 2, 1), "fmla:used", compat=compat)
    assert next(row for row in fmla_rows if row["date"] == "2026-01-12")["full_day_total"] == 8.0
    # The compat category text: the name on days with rows, empty otherwise.
    assert next(row for row in fmla_rows if row["date"] == "2026-01-13")["categories"] == ""
    assert next(row for row in fmla_rows if row["date"] == "2026-01-12")["categories"] == "fmla"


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


def test_pay_period_report_one_row_per_period_with_earned_used_balance_legacy_and_standard():
    """156 earned / 239 closing describes the legacy flat C fixture only.

    A standard-profile scratch copy of the same stored bytes reads the
    corrected final period: 160 earned / 243 closing (100 + 160 - 17). PP1
    stays 6/92, sick still closes at 124, and the stored input rows are
    untouched by the read.
    """
    files = load_fixture("calendar-2026")
    standard_files = copy.deepcopy(files)
    standard_files["config.json"]["rules"]["annual"]["standard_schedule_from_leave_year"] = 2026

    for store_files, expected_earned, expected_close in (
        (files, 156.0, 239.0),
        (standard_files, 160.0, 243.0),
    ):
        result = build_report(store_files, ReportRequest(family="pay_period", year=2026), local_date=FROZEN_DATE)

        assert result.title == "Pay Period Report — 2026"
        # Issue #105: only the leave types with a non-zero balance at some point
        # in the year are shown, plus Annual and Sick always. The fixture's other
        # seven earnable types are zero the entire year.
        assert result.categories == ("annual", "sick")
        assert len(result.periods) == 26
        first = result.periods[0]
        assert first["number"] == 1
        assert first["start_date"] == "2026-01-11"
        assert first["end_date"] == "2026-01-24"
        # T-REP-MONTH-01 figures: annual 6 earned, 14 used, 92 close; sick 24 close.
        assert first["earned"]["annual"] == 6.0
        assert first["used"]["annual"] == 14.0
        assert first["balance"]["annual"] == 92.0
        assert first["earned"]["sick"] == 4.0
        assert first["balance"]["sick"] == 24.0

        # The totals row: Earned/Used sum over the year, Bal is the ending balance.
        assert result.totals["earned"]["annual"] == expected_earned
        assert result.totals["used"]["annual"] == 17.0
        assert result.totals["balance"]["annual"] == expected_close
        assert result.totals["balance"]["sick"] == 124.0  # 20 + 104 - 0

        # Issue #128: the carry-over row's opening balances come from the store's
        # carried balances (annual 100, sick 20 in the fixture).
        assert result.carryover["annual"] == 100.0
        assert result.carryover["sick"] == 20.0

    # The stored final-period row in the standard scratch copy is still the
    # flat six: the read-side correction never mutates the input rows.
    stored_final = next(
        row
        for row in standard_files["leave_years/2026.json"]["transactions"]
        if row.get("category") == "annual" and row.get("date") == "2027-01-09"
    )
    assert stored_final["hours"] == 6.0


def test_pay_period_report_carryover_reads_the_store_opening_balances():
    # Issue #128: the carry-over row reads the store's carried balances
    # (``carryover_from_previous_year``), falling back to ``starting_balances``
    # for ledgers that predate the parallel field - not a new accounting
    # derivation.
    files = load_fixture("calendar-2026")
    ledger = files["leave_years/2026.json"]
    result = build_report(files, ReportRequest(family="pay_period", year=2026), local_date=FROZEN_DATE)
    assert result.carryover["annual"] == ledger["carryover_from_previous_year"]["annual"]
    assert result.carryover["sick"] == ledger["carryover_from_previous_year"]["sick"]

    # Drop the parallel field; the report falls back to starting_balances.
    del ledger["carryover_from_previous_year"]
    result = build_report(files, ReportRequest(family="pay_period", year=2026), local_date=FROZEN_DATE)
    assert result.carryover["annual"] == ledger["starting_balances"]["annual"]
    assert result.carryover["sick"] == ledger["starting_balances"]["sick"]


def _with_mid_year_credit_earn(files: dict) -> dict:
    copied = copy.deepcopy(files)
    copied["leave_years/2026.json"]["transactions"].append(
        {
            "id": "20260615-001",
            "date": "2026-06-15",
            "category": "credit",
            "direction": "earned",
            "hours": 8,
            "status": "approved",
            "source": "manual",
        }
    )
    return copied


def test_pay_period_report_keeps_a_category_that_earns_mid_year():
    # Issue #105: a leave type that is zero at the start but earns later is
    # non-zero at some point in the year, so its columns stay visible.
    files = _with_mid_year_credit_earn(load_fixture("calendar-2026"))
    result = build_report(files, ReportRequest(family="pay_period", year=2026), local_date=FROZEN_DATE)
    assert result.categories == ("annual", "sick", "credit")
    assert result.totals["earned"]["credit"] == 8.0
    assert result.totals["balance"]["credit"] == 8.0
    assert result.carryover["credit"] == 0.0


def test_pay_period_report_always_shows_annual_and_sick_even_when_zero():
    # Issue #105: Annual and Sick stay visible even with zero balances the
    # entire year; a type that earns mid-year (comp) joins them.
    files = load_fixture("calendar-2026")
    ledger = files["leave_years/2026.json"]
    ledger["starting_balances"]["annual"] = 0.0
    ledger["starting_balances"]["sick"] = 0.0
    ledger["annual_leave_accrual_hours"] = 0.0
    ledger["sick_leave_accrual_hours"] = 0.0
    ledger["transactions"] = [
        transaction for transaction in ledger["transactions"] if transaction["category"] not in ("annual", "sick")
    ]
    ledger["transactions"].append(
        {
            "id": "20260615-001",
            "date": "2026-06-15",
            "category": "comp",
            "direction": "earned",
            "hours": 8,
            "status": "approved",
            "source": "manual",
        }
    )
    result = build_report(files, ReportRequest(family="pay_period", year=2026), local_date=FROZEN_DATE)
    assert result.categories == ("annual", "sick", "comp")
    for period in result.periods:
        assert period["balance"]["annual"] == 0.0
        assert period["balance"]["sick"] == 0.0
    assert result.totals["balance"]["comp"] == 8.0
