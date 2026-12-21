"""Value-level baselines for cumulative usage and the sick companion.

Pins today's behavior of the shared cumulative-usage computation and the
sick-chart helper layer, captured 2026-12-07, so the Row 8 shared renderer
cannot silently change the series the charts draw.
"""

from datetime import date
from decimal import Decimal

import pytest

from useorlose.usage_comparison import cumulative_usage


def usage_snapshot():
    return {
        "leave_year": 2026,
        "leave_year_start": "2026-01-11",
        "leave_year_end": "2027-01-09",
        "pay_period_count": 26,
        "starting_balances": {"annual": 100.0, "sick": 24.0},
        "transactions": [
            {
                "id": "use-1",
                "date": "2026-01-16",
                "category": "annual",
                "direction": "used",
                "hours": 8.0,
                "description": "",
                "status": "approved",
                "source": "manual",
            },
            {
                "id": "use-2",
                "date": "2026-01-20",
                "category": "annual",
                "direction": "used",
                "hours": 4.0,
                "description": "",
                "status": "planned",
                "source": "manual",
            },
            {
                "id": "earn-1",
                "date": "2026-01-24",
                "category": "annual",
                "direction": "earned",
                "hours": 6.0,
                "description": "",
                "status": "approved",
                "source": "auto_accrual",
            },
            {
                "id": "sick-1",
                "date": "2026-01-22",
                "category": "sick",
                "direction": "used",
                "hours": 2.0,
                "description": "",
                "status": "approved",
                "source": "manual",
            },
        ],
    }


def test_cumulative_usage_runs_totals_across_every_day():
    result = cumulative_usage(usage_snapshot(), ("annual",))
    assert result.method_version == "cumulative-usage-2"
    # One point per day, year start through year end inclusive.
    assert len(result.points) == 364
    assert result.points[0] == {"date": "2026-01-11", "hours": 0.0}
    assert result.points[5] == {"date": "2026-01-16", "hours": 8.0}
    assert result.points[9] == {"date": "2026-01-20", "hours": 12.0}
    assert result.points[-1] == {"date": "2027-01-09", "hours": 12.0}
    assert result.summary == {
        "total_hours": 12.0,
        "categories": ["annual"],
        "source_year": 2026,
        "start": "2026-01-11",
        "end": "2027-01-09",
        "transaction_count": 2,
        "excluded_malformed": 0,
    }


def test_cumulative_usage_excludes_other_categories_and_earned_rows():
    result = cumulative_usage(usage_snapshot(), ("annual",))
    ids = [tx["id"] for tx in result.transactions]
    assert ids == ["use-1", "use-2"]
    # The planned row is included, but flagged as unproven leave.
    assert [w["code"] for w in result.warnings] == ["UNRESOLVED_RECORDED_STATUS"]
    assert result.warnings[0]["transaction_id"] == "use-2"


def test_cumulative_usage_rejects_bad_category_sets():
    snap = usage_snapshot()
    with pytest.raises(ValueError):
        cumulative_usage(snap, ())
    with pytest.raises(ValueError):
        cumulative_usage(snap, ("annual", "annual"))
    with pytest.raises(ValueError):
        cumulative_usage(snap, ("overtime",))


@pytest.mark.parametrize(
    "value,expected",
    [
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
    ],
)
def test_round_up_to_hundred(value, expected):
    from sick_leave_chart.chart import round_up_to_hundred
    from useorlose.report_format import round_up_to_hundred as shared_round_up_to_hundred

    assert round_up_to_hundred(value) == expected
    # Issue #160: the companion imports the shared helper - the same function
    # object - so the two names can never disagree.
    assert round_up_to_hundred is shared_round_up_to_hundred
    assert shared_round_up_to_hundred(value) == round_up_to_hundred(value)


def test_sick_helpers_share_the_common_geometry():
    from sick_leave_chart.chart import ChartDimensions, x_positions, y_to_px

    dims = ChartDimensions()
    assert x_positions(1, dims) == [(dims.plot_left + dims.plot_right) / 2]
    positions = x_positions(3, dims)
    assert positions[0] == dims.plot_left
    assert positions[-1] == dims.plot_right
    assert y_to_px(Decimal("0"), dims, Decimal("100")) == float(dims.plot_bottom)
    assert y_to_px(Decimal("100"), dims, Decimal("100")) == float(dims.plot_top)


def test_sick_leave_balance_points_reads_the_shared_snapshot(tmp_path):
    # Uses the CLI snapshot path, so exercise it against a real store dir.
    from sick_leave_chart.chart import sick_leave_balance_points
    from useorlose.cross_year import manual_ledger
    from useorlose.storage import atomic_write_json

    ledger = manual_ledger(2026, "2026-01-11", 4.0, {"sick": 24.0}, pay_periods=26)
    (tmp_path / "leave_years").mkdir(parents=True, exist_ok=True)
    atomic_write_json(tmp_path / "leave_years" / "2026.json", ledger)
    points, snapshot, maximum = sick_leave_balance_points(2026, tmp_path)
    assert snapshot["leave_year"] == 2026
    assert len(points) == 26
    assert points[0][0] == date(2026, 1, 24)
    assert maximum >= Decimal("24")
