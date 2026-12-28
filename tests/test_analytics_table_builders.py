"""Focused tests for the analytics table builders extracted for I222.

Each helper test calls the private builder directly, so a wiring mistake
in ``analyze_leave_year`` cannot mask a broken table. The final snapshot
test runs the complete assembler on one pinned payload and checks the
canonical SHA-256 of its canonical JSON form.
"""

from __future__ import annotations

import hashlib
import json
from datetime import date

from useorlose_analytics.analytics import (
    _build_heatmap_options,
    _build_lifecycle_details,
    _build_lifecycle_summary,
    _build_month_tables,
    _build_monthly_work_tables,
    _build_net_accumulation,
    _build_overtime_months,
    _build_pay_periods,
    _build_summary,
    _build_weekdays,
    _month_starts,
    _monthly_transactions,
    analyze_leave_year,
)

YEAR_START = date(2026, 1, 1)
YEAR_END = date(2026, 12, 31)
ALL_MONTHS = _month_starts(YEAR_START, YEAR_END)


def tx(id, category, direction, hours, day="2026-06-01", **extra):
    return {
        "id": id,
        "date": day,
        "category": category,
        "direction": direction,
        "hours": hours,
        "status": "approved",
        "source": "manual",
        **extra,
    }


def build_payload(rows=(), start="2026-01-01", end="2026-12-31"):
    return {
        "year": 2026,
        "leave_year_start": start,
        "leave_year_end": end,
        "transactions": list(rows),
    }


def test_month_tables_bucket_in_order_with_empty_months_and_cutoff_split():
    rows = [
        tx("jan", "annual", "used", 8, day="2026-01-03"),
        tx("mar", "annual", "used", 4, day="2026-03-02"),
        tx("mar-sick", "sick", "used", 2, day="2026-03-20"),
        tx("future", "annual", "used", 6, day="2026-06-02"),
    ]
    months, month_categories = _build_month_tables(ALL_MONTHS, rows, YEAR_START, date(2026, 6, 1))
    assert [row["month"] for row in months] == [
        "Jan 2026",
        "Feb 2026",
        "Mar 2026",
        "Apr 2026",
        "May 2026",
        "Jun 2026",
        "Jul 2026",
        "Aug 2026",
        "Sep 2026",
        "Oct 2026",
        "Nov 2026",
        "Dec 2026",
    ]
    january = months[0]
    assert (january["through_today"], january["future_scheduled"], january["full_leave_year"]) == (8, 0, 8)
    assert (months[1]["through_today"], months[1]["future_scheduled"], months[1]["full_leave_year"]) == (0, 0, 0)
    june = months[5]
    assert (june["through_today"], june["future_scheduled"], june["full_leave_year"]) == (0, 6, 6)
    assert [(row["month"], row["category"], row["full_leave_year"]) for row in month_categories] == [
        ("Jan 2026", "annual", 8),
        ("Mar 2026", "annual", 4),
        ("Mar 2026", "sick", 2),
        ("Jun 2026", "annual", 6),
    ]


def test_weekdays_keep_calendar_order_and_cutoff_split():
    rows = [
        tx("sat", "annual", "used", 2, day="2026-05-30"),  # a Saturday
        tx("sat-future", "annual", "used", 3, day="2026-07-04"),  # a Saturday, future
    ]
    weekdays = _build_weekdays(rows, YEAR_START, date(2026, 6, 1))
    assert [row["weekday"] for row in weekdays] == [
        "Monday",
        "Tuesday",
        "Wednesday",
        "Thursday",
        "Friday",
        "Saturday",
        "Sunday",
    ]
    saturday = weekdays[5]
    assert (saturday["through_today"], saturday["future_scheduled"], saturday["full_leave_year"]) == (2, 3, 5)


def test_pay_periods_use_supplied_bounds_and_index_fallback():
    payload = build_payload(
        [
            tx("p1", "annual", "used", 8, day="2026-01-10"),
            tx("p2", "annual", "used", 4, day="2026-01-20"),
        ]
    )
    payload["pay_periods"] = [
        {"pay_period_number": 1, "start_date": "2026-01-01", "end_date": "2026-01-14"},
        {"start": "2026-01-15", "end": "2026-01-28"},  # legacy keys; number falls back to the index
    ]
    periods = _build_pay_periods(payload, payload["transactions"], date(2026, 6, 1))
    assert [(row["pay_period"], row["start_date"], row["end_date"], row["full_leave_year"]) for row in periods] == [
        (1, "2026-01-01", "2026-01-14", 8),
        (2, "2026-01-15", "2026-01-28", 4),
    ]


def test_heatmap_options_include_derived_fmla_only_when_present():
    rows = [
        tx("ppl", "ppl", "used", 8, day="2026-01-13"),
        tx("fmla", "fmla", "used", 1, day="2026-01-13"),
        tx("comp", "comp", "earned", 5, day="2026-01-13"),
    ]
    # Physical absence here is the PPL row only (fmla:used is tracking, comp:earned is a credit).
    absence = [row for row in rows if row["category"] == "ppl"]
    derived_fmla = [
        {**row, "category": "fmla", "derived": True, "source_transaction_id": row.get("id")}
        for row in rows
        if row.get("category") == "ppl"
    ]
    visible = ["comp", "fmla", "ppl", "sick"]  # sick has no rows, so no sick option appears
    plain = _build_heatmap_options(visible, [*rows], absence)
    tracked = _build_heatmap_options(visible, [*rows, *derived_fmla], absence)
    assert [row["key"] for row in plain] == ["all-used", "comp:earned", "fmla:used", "ppl:used"]
    assert next(row for row in plain if row["key"] == "all-used")["total_hours"] == 8
    assert next(row for row in plain if row["key"] == "fmla:used")["total_hours"] == 1
    fmla_tracked = next(row for row in tracked if row["key"] == "fmla:used")
    assert fmla_tracked["total_hours"] == 9  # the one explicit row plus the eight PPL-derived hours
    assert fmla_tracked["label"].endswith(" (tracking only)")
    assert next(row for row in tracked if row["key"] == "ppl:used")["total_hours"] == 8


def test_monthly_transactions_preserve_row_identity_and_order_per_month():
    rows = [
        tx("jan-a", "annual", "used", 8, day="2026-01-03"),
        tx("jan-b", "annual", "used", 4, day="2026-01-20"),
        tx("mar", "annual", "used", 2, day="2026-03-02"),
    ]
    monthly = _monthly_transactions(ALL_MONTHS, rows, YEAR_START)
    assert sorted(monthly) == [f"2026-{month:02d}" for month in range(1, 13)]
    assert [row["id"] for row in monthly["2026-01"]] == ["jan-a", "jan-b"]
    assert monthly["2026-01"][0] is rows[0] and monthly["2026-01"][1] is rows[1]
    assert [row["id"] for row in monthly["2026-03"]] == ["mar"]
    assert monthly["2026-02"] == [] and monthly["2026-12"] == []


def test_net_accumulation_counts_losses_and_excludes_fmla():
    rows = [
        tx("earn", "annual", "earned", 6, day="2026-02-02", status="reconciled"),
        tx("use", "annual", "used", 4, day="2026-02-03"),
        tx("paid", "comp", "paid_out", 1, day="2026-02-04"),
        tx("forfeit", "comp", "forfeited", 1, day="2026-02-05"),
        tx("expire", "comp", "expired", 2, day="2026-02-06"),
        tx("fmla-use", "fmla", "used", 8, day="2026-02-07"),
    ]
    net, categories = _build_net_accumulation(
        ALL_MONTHS, _monthly_transactions(ALL_MONTHS, rows, YEAR_START), ["annual", "comp", "fmla"], date(2026, 6, 1)
    )
    february = next(row for row in net if row["month"] == "Feb 2026")
    assert (february["earned_or_added"], february["used"], february["paid_out"]) == (6, 4, 1)
    assert (february["forfeited"], february["expired"]) == (1, 2)
    assert february["net_change"] == 6 - 4 - 1 - 1 - 2  # a loss for the month
    assert [row["category"] for row in categories if row["month"] == "Feb 2026"] == ["annual", "comp"]


def test_monthly_work_tables_keep_month_order_and_direction_sums():
    rows = [
        tx("overtime", "overtime", "worked", 3, day="2026-05-01", status="reconciled"),
        tx("comp-earned", "comp", "earned", 10, day="2026-05-02", status="reconciled"),
        tx("comp-used", "comp", "used", 4, day="2026-05-03"),
        tx("comp-paid", "comp", "paid_out", 2, day="2026-05-04"),
        tx("credit-earned", "credit", "earned", 4, day="2026-05-05", status="reconciled"),
        tx("credit-worked", "credit", "worked", 2, day="2026-05-06", status="reconciled"),
        tx("credit-used", "credit", "used", 1, day="2026-05-07"),
    ]
    overtime_vs_comp, comp_monthly, credit_monthly = _build_monthly_work_tables(
        ALL_MONTHS, _monthly_transactions(ALL_MONTHS, rows, YEAR_START)
    )
    assert overtime_vs_comp[4] == {
        "month": "May 2026",
        "overtime_worked": 3,
        "comp_earned": 10,
        "credit_earned": 6,
        "combined_additional_work": 19,
    }
    assert comp_monthly[4] == {
        "month": "May 2026",
        "earned": 10,
        "used": 4,
        "paid_out": 2,
        "forfeited": 0,
        "expired": 0,
    }
    assert credit_monthly[4] == {
        "month": "May 2026",
        "earned": 4,
        "worked": 2,
        "used": 1,
        "forfeited": 0,
        "expired": 0,
    }


def test_overtime_months_split_overtime_hours_at_the_cutoff():
    rows = [
        tx("overtime", "overtime", "worked", 3, day="2026-05-01", status="reconciled"),
        tx("overtime-future", "overtime", "worked", 2, day="2026-07-02", status="reconciled"),
    ]
    overtime_months = _build_overtime_months(
        ALL_MONTHS, _monthly_transactions(ALL_MONTHS, rows, YEAR_START), date(2026, 6, 1)
    )
    assert overtime_months[4]["full_leave_year"] == 3
    assert overtime_months[6]["future_scheduled"] == 2


def test_lifecycle_facts_wire_into_the_summary_rows():
    rows = [
        tx("comp-earned", "comp", "earned", 10, day="2026-01-05", status="reconciled", expiration_date="2026-06-30"),
        tx("comp-used", "comp", "used", 4, day="2026-03-02", earned_transaction_id="comp-earned"),
        tx("credit-worked", "credit", "worked", 2, day="2026-02-03", status="reconciled"),
        tx("overtime", "overtime", "worked", 3, day="2026-02-04", status="reconciled"),
    ]
    payload = build_payload(rows)
    payload["starting_balances"] = {"comp": 2}
    today = date(2026, 7, 15)
    summary_rows, summary_facts = _build_lifecycle_summary(rows, payload, today)
    lots, allocations, matured_summary, warnings, detail_facts = _build_lifecycle_details(
        rows, today, YEAR_START, summary_facts["starting_comp"]
    )
    summary = _build_summary(
        payload,
        today,
        _build_month_tables(ALL_MONTHS, [rows[1]], YEAR_START, today)[0],
        [],
        summary_facts,
        detail_facts,
    )
    metrics = {row["metric"]: row for row in summary}
    assert metrics["Overtime Worked"]["value"] == 3
    assert metrics["Comp Earned Instead of Paid Overtime"]["value"] == 10
    assert metrics["Current Outstanding Comp"]["value"] == 2 + 10 - 4
    assert metrics["Average Days Between Earning and Using Comp"]["value"] == 56  # Jan 5 to Mar 2, 2026
    assert metrics["Percentage Consumed Before Expiration"]["value"] == 40.0
    assert metrics["Credit Hours Earned or Worked"]["value"] == 2
    assert metrics["Current Outstanding Credit Hours"]["value"] == 2
    assert len(lots) == 1 and matured_summary[0]["used_before_expiration"] == 4
    assert [(row["severity"], row["area"]) for row in warnings] == [("Error", "Credit hours")]
    assert summary_rows[0]["metric"] == "Overtime Worked"
    assert summary_rows[0]["units"] == "hours"


def test_lifecycle_details_warning_order_is_preserved():
    rows = [tx("credit-worked", "credit", "worked", 2, day="2026-02-03", status="reconciled")]
    lots, allocations, matured_summary, warnings, detail_facts = _build_lifecycle_details(
        rows, date(2026, 6, 1), YEAR_START, 2.0
    )
    assert lots == [] and allocations == []
    assert matured_summary == [
        {
            "matured_lots": 0,
            "earned_hours": 0.0,
            "used_before_expiration": 0,
            "paid_out": 0.0,
            "forfeited": 0.0,
            "expired": 0.0,
            "percentage_consumed": None,
        }
    ]
    assert [(row["severity"], row["area"]) for row in warnings] == [
        ("Error", "Credit hours"),
        ("Information", "Comp opening balance"),
    ]
    assert detail_facts["average_days"] is None
    assert detail_facts["oldest_lot"] is None
    assert detail_facts["consumed_percentage"] is None


def test_complete_result_snapshot_matches_pinned_hash():
    payload = build_payload(
        [
            tx("annual-earned", "annual", "earned", 6, day="2026-01-30", status="reconciled"),
            tx("annual-used", "annual", "used", 8, day="2026-01-13"),
            tx("annual-future", "annual", "used", 4, day="2026-07-20", status="planned"),
            tx("sick-used", "sick", "used", 2, day="2026-03-02"),
            tx("denied", "annual", "used", 9, day="2026-01-14", status="denied"),
            tx(
                "comp-earned",
                "comp",
                "earned",
                10,
                day="2026-01-05",
                status="reconciled",
                expiration_date="2026-06-30",
            ),
            tx("comp-used", "comp", "used", 4, day="2026-03-02", earned_transaction_id="comp-earned"),
            tx(
                "comp-paid",
                "comp",
                "paid_out",
                4,
                day="2026-06-30",
                status="planned",
                earned_transaction_id="comp-earned",
            ),
            tx(
                "comp-used-after",
                "comp",
                "used",
                2,
                day="2026-07-01",
                status="planned",
                earned_transaction_id="comp-earned",
            ),
            tx("comp-forfeited", "comp", "forfeited", 1, day="2026-05-10"),
            tx("comp-expired", "comp", "expired", 1, day="2026-05-11"),
            tx("credit-earned", "credit", "earned", 4, day="2026-02-02", status="reconciled"),
            tx("credit-worked", "credit", "worked", 2, day="2026-02-03", status="reconciled"),
            tx("credit-used", "credit", "used", 1, day="2026-02-04"),
            tx("overtime", "overtime", "worked", 3, day="2026-05-01", status="reconciled"),
            tx("ppl", "ppl", "used", 8, day="2026-04-06"),
            tx("fmla", "fmla", "used", 1, day="2026-04-07"),
        ]
    )
    payload["pay_periods"] = [
        {"pay_period_number": 1, "start_date": "2026-01-01", "end_date": "2026-01-14"},
        {"pay_period_number": 2, "start_date": "2026-01-15", "end_date": "2026-01-28"},
    ]
    payload["starting_balances"] = {"comp": 2, "credit": 3}
    result = analyze_leave_year(payload, today=date(2026, 7, 15))
    body = json.dumps(result, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False)
    assert hashlib.sha256(body.encode("ascii")).hexdigest() == (
        "16f9e5080e4c5c9ecd15c2b32df184e6211e97058321900e09eaa1c1dc80c4f8"
    )
