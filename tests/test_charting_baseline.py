"""Value-level regression baselines for the shared chart definitions.

These pin the pure computation layer of the chart code (rounding, tick
selection, date mapping, balance-point extraction, pixel transforms) so
the shared renderer refactor for Row 8 cannot silently change what the
charts mean. Pixel rendering itself gets golden-image baselines
separately; this suite needs no fonts or image libraries.

Updated 2026-12-07 for the owner's issue #26 decisions: two decimal
places everywhere, and round-up that actually rounds up (exact multiples
stay).
"""

from datetime import date
from decimal import Decimal

import pytest


def _charting():
    """Import the shared chart definitions lazily so this suite never
    pre-caches modules that other tests stub during collection."""
    import useorlose.charting as charting

    return charting


def snapshot():
    """A minimal resolved snapshot: two 14-day periods from 2026-01-11."""
    return {
        "leave_year": 2026,
        "leave_year_start": "2026-01-11",
        "leave_year_end": "2027-01-09",
        "pay_period_count": 26,
        "starting_balances": {"annual": 100.0, "sick": 24.0},
        "pay_periods": [
            {
                "pay_period_number": 1,
                "start_date": "2026-01-11",
                "end_date": "2026-01-24",
                "pay_date": "2026-01-30",
                "accrual_date": "2026-01-24",
            },
            {
                "pay_period_number": 2,
                "start_date": "2026-01-25",
                "end_date": "2026-02-07",
                "pay_date": "2026-02-13",
                "accrual_date": "2026-02-07",
            },
        ],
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
            }
        ],
    }


@pytest.mark.parametrize(
    "value,expected",
    [
        (Decimal("0"), Decimal("0")),
        (Decimal("-5"), Decimal("0")),
        (Decimal("1"), Decimal("10")),
        (Decimal("10"), Decimal("10")),
        (Decimal("11"), Decimal("20")),
        (Decimal("100"), Decimal("100")),
        # True round-up: 100.5 goes up to 110 (issue #26).
        (Decimal("100.5"), Decimal("110")),
    ],
)
def test_round_up_to_nearest_ten(value, expected):
    assert _charting().round_up_to_nearest_ten(value) == expected


@pytest.mark.parametrize(
    "value,expected",
    [
        (Decimal("0"), Decimal("0")),
        (Decimal("1"), Decimal("50")),
        (Decimal("50"), Decimal("50")),
        (Decimal("51"), Decimal("100")),
        # 240 is not a multiple of 50, so true round-up reaches 250.
        (Decimal("240"), Decimal("250")),
        (Decimal("240.25"), Decimal("250")),
    ],
)
def test_round_up_to_nearest_fifty(value, expected):
    assert _charting().round_up_to_nearest_fifty(value) == expected


@pytest.mark.parametrize(
    "y_max,expected",
    [
        (Decimal("0"), Decimal("10")),
        (Decimal("45"), Decimal("10")),
        (Decimal("51"), Decimal("20")),
        (Decimal("240"), Decimal("50")),
        (Decimal("241"), Decimal("50")),
        (Decimal("1000"), Decimal("200")),
    ],
)
def test_y_tick_step(y_max, expected):
    assert _charting().y_tick_step(y_max) == expected
    assert _charting().comparison_y_tick_step(y_max) == expected


def test_comparison_date_maps_onto_the_leave_year():
    # Feb 29 exists in 2024 but not 2026; the mapping clamps to the
    # month's last day within the requested year.
    assert _charting().comparison_date_for_year(date(2024, 2, 29), 2026) == date(2026, 2, 28)
    assert _charting().comparison_date_for_year(date(2024, 2, 29), 2024) == date(2024, 2, 29)
    assert _charting().comparison_date_for_year(date(2023, 12, 31), 2026) == date(2026, 12, 31)


def test_decimal_and_format_hours():
    assert _charting().decimal_hours(8) == Decimal("8")
    assert _charting().decimal_hours("2.25") == Decimal("2.25")
    assert _charting().decimal_hours(2.5) == Decimal("2.5")
    # Two decimal places everywhere (issue #26); the "h" suffix is added by callers.
    assert _charting().format_hours(Decimal("100")) == "100.00"
    assert _charting().format_hours(Decimal("2.25")) == "2.25"
    assert _charting().format_hours(Decimal("2.5")) == "2.50"


def test_pay_period_end_date_reads_either_key():
    assert _charting().pay_period_end_date({"end_date": "2026-01-24"}) == date(2026, 1, 24)
    assert _charting().pay_period_end_date({"end": "2026-02-07"}) == date(2026, 2, 7)


def test_snapshot_balance_points_use_canonical_accounting():
    # With no accrual rows in the snapshot, the balances stay at the
    # opening minus uses: 100 - 8 = 92 annual, 24 sick.
    assert _charting().snapshot_balance_points(snapshot(), "annual") == [
        (date(2026, 1, 24), Decimal("92")),
        (date(2026, 2, 7), Decimal("92")),
    ]
    assert _charting().snapshot_balance_points(snapshot(), "sick") == [
        (date(2026, 1, 24), Decimal("24")),
        (date(2026, 2, 7), Decimal("24")),
    ]


def test_snapshot_balance_points_synthesize_missing_periods():
    data = snapshot()
    del data["pay_periods"]
    points = _charting().snapshot_balance_points(data, "annual")
    assert len(points) == 26
    assert points[0][0] == date(2026, 1, 24)
    assert points[-1][0] == date(2027, 1, 9)


def test_chart_dimensions_scale_from_the_base_width():
    dims = _charting().ChartDimensions(width_pixels=1610, y_max=Decimal("250"))
    assert dims.width == 1610
    assert dims.height == 1180
    assert (dims.plot_left, dims.plot_top, dims.plot_right, dims.plot_bottom) == (78, 122, 1580, 912)
    assert dims.y_min == Decimal("0")
    assert dims.y_max == Decimal("250")
    assert dims.scale == 1.0


def test_pixel_transforms_are_stable():
    dims = _charting().ChartDimensions(width_pixels=1610, y_max=Decimal("250"))
    assert _charting().y_to_px(Decimal("0"), dims) == 912.0
    assert _charting().y_to_px(Decimal("250"), dims) == 122.0
    assert _charting().y_to_px(Decimal("999"), dims) == 122.0  # clamps to y_max
    assert _charting().x_positions(1, dims) == [829.0]
    assert _charting().x_positions(3, dims) == [78.0, 829.0, 1580.0]


def test_spec_construction_defaults_are_stable():
    spec = _charting().LeaveChartSpec(
        app_name="AnnualLeaveChartForTheYear", title="Annual Leave", category="annual", product="annual"
    )
    assert spec.point_field == "balance_hours"
    assert spec.category == "annual"
    assert spec.title == "Annual Leave"
