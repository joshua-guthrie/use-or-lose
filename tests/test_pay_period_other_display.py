"""I214 layout regression: the signed Other column (2026-12-26).

The pay-period export sheet, the desktop Calendar month sidebar tables and
the Analytics net view each gain a display-only signed Other column that is
hidden entirely when every displayed Other cell would round to zero (D4).
These tests pin the projection formulas, the shared PNG/PDF geometry and
visibility decisions, and the fixture cases (E08 forfeiture, E06 PPL expiry)
from the movement parity suite. No accounting semantics change: inputs,
ledgers and balances are never touched.
"""

from __future__ import annotations

import copy
import hashlib
import io
import json
import os
import sys
from decimal import Decimal
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "src"))

from PIL import Image  # noqa: E402  (test-only dependency)

from useorlose.render import render_pay_period_pdf, render_png  # noqa: E402
from useorlose.render.layouts.pay_period import (  # noqa: E402
    _other_value,
    _subcolumn_labels,
    _subcolumn_values,
    sheet_width,
)
from useorlose.report_data import ReportRequest, build_report, result_to_dict  # noqa: E402
from useorlose.report_format import format_hours_compact  # noqa: E402
from useorlose_gui.main_window import _pay_period_rows  # noqa: E402

PAY_PERIOD_TEXT_RGB = (0x0B, 0x1B, 0x33)


def _payload(result: dict, profile: str = "pay-period-2200") -> dict:
    return {
        "family": "pay_period",
        "profile": profile,
        "renderer_version": "1",
        "assets_version": "1",
        "result": result,
    }


def _bucket(category: str, value: float) -> dict:
    return {category: value}


def _period(
    number: int,
    category: str = "annual",
    *,
    earned: float = 0.0,
    used: float = 0.0,
    expired: float = 0.0,
    forfeited: float = 0.0,
    paid_out: float = 0.0,
    adjustment: float = 0.0,
    availability_only: float = 0.0,
    balance: float = 0.0,
) -> dict:
    return {
        "number": number,
        "start_date": "2026-01-11",
        "end_date": "2026-01-24",
        "pay_date": "",
        "earned": _bucket(category, earned),
        "used": _bucket(category, used),
        "expired": _bucket(category, expired),
        "forfeited": _bucket(category, forfeited),
        "paid_out": _bucket(category, paid_out),
        "adjustment": _bucket(category, adjustment),
        "availability_only": _bucket(category, availability_only),
        "balance": _bucket(category, balance),
    }


def _result(
    periods: list[dict],
    *,
    category: str = "annual",
    categories: list[str] | None = None,
    carryover: dict | None = None,
) -> dict:
    """A synthetic typed pay-period result; the Totals row sums the raw
    period buckets (the production report does the same, never summing
    rounded text)."""
    names = categories or [category]
    keys = ("earned", "used", "expired", "forfeited", "paid_out", "adjustment", "availability_only")
    totals = {
        key: {name: sum(float(period[key].get(name, 0.0)) for period in periods) for name in names} for key in keys
    }
    totals["balance"] = {name: periods[-1]["balance"].get(name, 0.0) for name in names}
    return {
        "categories": names,
        "carryover": carryover if carryover is not None else {name: 0.0 for name in names},
        "periods": periods,
        "title": "Pay Period Report",
        "totals": totals,
        "year": 2026,
    }


def _period_containing(result: dict, date_text: str) -> dict:
    return next(period for period in result["periods"] if period["start_date"] <= date_text <= period["end_date"])


def _files_digest(files: dict) -> str:
    return hashlib.sha256(
        json.dumps(files, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")
    ).hexdigest()


def _sidebar_period_row(activity: dict) -> dict:
    """The month-sidebar period shape the desktop reads from the month view:
    totals + ending balances (FMLA is owned by the parental report, never a
    bank figure here) + the movement breakdown."""
    payload = activity["activity"]
    categories = sorted(
        {*payload["earned"], *payload["used"], *payload["worked"], *payload["net"], *payload["movements"]}
    )
    totals = {
        category: {
            "earned": payload["earned"].get(category, 0.0),
            "used": payload["used"].get(category, 0.0),
            "worked": payload["worked"].get(category, 0.0),
            "net": payload["net"].get(category, 0.0),
        }
        for category in categories
    }
    endings = {category: value for category, value in activity["ending_balances"].items() if category != "fmla"}
    return {"totals": totals, "ending_balances": endings, "movements": payload["movements"]}


# ---- The export sheet (shared PNG/PDF projection) ---------------------------


def test_clean_sheet_hides_other_and_keeps_three_columns():
    """A sheet with only earned/used has nothing for Other to show: the
    column is dropped (space and label) and the three-column layout keeps
    the standard 2200 px canvas."""
    result = _result([_period(1, earned=6.0, used=2.0, balance=14.0)])
    assert _subcolumn_labels(result) == ("Earned", "Used", "Bal")
    assert sheet_width(result) == 2200
    pdf = render_pay_period_pdf(_payload(result))
    assert b"(Other)" not in pdf
    assert b"(Adj)" not in pdf
    assert b"(Unavail)" not in pdf
    for heading in (b"(Earned)", b"(Used)", b"(Bal)"):
        assert heading in pdf
    png = render_png(_payload(result))
    assert png[:8] == b"\x89PNG\r\n\x1a\n"


def test_warn_only_availability_is_a_negative_other():
    """An availability-only loss shows as a signed negative Other
    (``adjustment - availability_only``) even though the ledger balance
    itself never dropped."""
    result = _result([_period(1, availability_only=8.0, balance=0.0)])
    assert _subcolumn_labels(result) == ("Earned", "Used", "Other", "Bal")
    labels = _subcolumn_labels(result)
    period = result["periods"][0]
    assert _subcolumn_values(period, "annual", labels)[2] == -8.0
    assert _other_value(period, "annual") == -8.0
    assert format_hours_compact(_other_value(period, "annual")) == "-8"
    pdf = render_pay_period_pdf(_payload(result))
    assert b"(Other)" in pdf


def test_combined_adjustment_and_availability_round_from_unrounded_inputs():
    """+2.125 adjustment and 8 unavailable: the cell computes the raw
    difference (-5.875) before D4, displaying -5.88."""
    result = _result([_period(1, adjustment=2.125, availability_only=8.0, balance=0.0)])
    value = _other_value(result["periods"][0], "annual")
    assert value == Decimal("-5.875")
    assert format_hours_compact(value) == "-5.88"
    assert _subcolumn_labels(result) == ("Earned", "Used", "Other", "Bal")


def test_exact_tie_adjustment_minus_availability_stays_visible_and_displays_0_01():
    """I214-IR-01: 1.005 - 1.0 is an exact D4 tie. Float subtraction would
    give 0.004999999999999893 and hide the column; exact decimal arithmetic
    keeps 0.005, which displays 0.01 (ties away from zero)."""
    result = _result([_period(1, adjustment=1.005, availability_only=1.0, balance=0.0)])
    value = _other_value(result["periods"][0], "annual")
    assert value == Decimal("0.005")
    assert format_hours_compact(value) == "0.01"
    assert _subcolumn_labels(result) == ("Earned", "Used", "Other", "Bal")


def test_analytics_tie_negated_loss_displays_0_03_not_0_02():
    """I214-IR-01 (analytics): expired 0.003 + paid_out 0.022 sums to the
    exact tie 0.025. Float addition would give 0.024999999999999998 and
    display -0.02; the exact projection displays -0.03."""
    from useorlose_analytics.app import NET_COLUMNS, SEASONALITY_VIEWS, _net_view_projection

    series = SEASONALITY_VIEWS["Net Leave Accumulation by Month"][3]
    rows = [
        {
            "month": "Jan 2026",
            "month_key": "2026-01",
            "earned_or_added": 6.0,
            "used": 0.0,
            "paid_out": 0.022,
            "forfeited": 0.0,
            "expired": 0.003,
            "net_change": 5.975,
        }
    ]
    projected, columns, chart_series = _net_view_projection(rows, NET_COLUMNS, series)
    assert columns == NET_COLUMNS  # the -0.03 cell keeps the column visible
    assert [key for key, _label in chart_series] == ["earned_or_added", "used", "other", "net_change"]
    assert projected[0]["other"] == Decimal("-0.025")  # the exact value, not a float
    assert format_hours_compact(projected[0]["other"]) == "-0.03"
    assert projected[0]["net_change"] == 5.975  # existing net preserved


def test_sidebar_exact_tie_keeps_the_other_column_and_displays_0_01():
    """I214-IR-01 (sidebar): the same 1.005 - 1.0 tie must show Other 0.01,
    never hide the column."""
    period = {
        "totals": {"annual": {"earned": 0.0, "used": 0.0, "worked": 0.0, "net": 0.0}},
        "ending_balances": {"annual": 2.005},
        "movements": {"annual": {"earned": 0.0, "used": 0.0, "adjustment": 1.005, "availability_only": 1.0}},
    }
    rows, headers = _pay_period_rows(period)
    assert headers == ["Leave Category", "Earned", "Used", "Other", "Balance"]
    assert ["Annual Leave", "", "", "0.01", "2.01"] in rows


def test_totals_use_the_original_buckets_not_rounded_period_text():
    """1.125 + 1.125 + 0.004 across three periods sums to 2.254 in the
    Totals row, displaying 2.25 - not 2.26 from rounding each period first."""
    periods = [
        _period(1, adjustment=1.125),
        _period(2, adjustment=1.125),
        _period(3, adjustment=0.004),
    ]
    result = _result(periods)
    totals_other = _other_value(result["totals"], "annual")
    assert totals_other == Decimal("2.254")
    assert format_hours_compact(totals_other) == "2.25"
    assert _subcolumn_labels(result) == ("Earned", "Used", "Other", "Bal")


def test_sub_cent_only_other_is_hidden():
    """A 0.004 adjustment rounds to zero on display, so the whole Other
    column is dropped."""
    result = _result([_period(1, adjustment=0.004)])
    assert _subcolumn_labels(result) == ("Earned", "Used", "Bal")


def test_signed_cancellation_across_rows_keeps_the_column():
    """+2 in one period and -2 in another cancel in the Totals row, but the
    period cells are nonzero so the Other column still renders (not a
    per-row or annual-net decision)."""
    result = _result([_period(1, adjustment=2.0), _period(2, adjustment=-2.0)])
    assert _subcolumn_labels(result) == ("Earned", "Used", "Other", "Bal")
    assert abs(_other_value(result["totals"], "annual")) < 1e-9


def test_totals_alone_rounding_to_nonzero_keeps_the_column():
    """Three sub-cent 0.004 adjustments: every period cell rounds to zero
    but the Totals cell (0.012 -> 0.01) does not, so the column stays."""
    result = _result([_period(1, adjustment=0.004), _period(2, adjustment=0.004), _period(3, adjustment=0.004)])
    assert _subcolumn_labels(result) == ("Earned", "Used", "Other", "Bal")
    assert format_hours_compact(_other_value(result["totals"], "annual")) == "0.01"


def test_carryover_other_cell_is_always_blank():
    """The carry-over row draws only its Bal cell; its Other cell is blank
    even when the column is visible elsewhere (opening balances are never
    movements). Verified at the pixel level: the carry-over Other cell
    contains no text-colored pixels."""
    result = _result([_period(1, adjustment=2.0, balance=10.0)], carryover={"annual": 10.0})
    assert _subcolumn_labels(result) == ("Earned", "Used", "Other", "Bal")
    png = render_png(_payload(result))
    image = Image.open(io.BytesIO(png)).convert("RGB")
    # Single category, four subcolumns: group_left=196, width=496,
    # Other = subcolumn 2 -> x 1188..1684; carry-over row y 120..140.
    for y in range(121, 140):
        for x in range(1189, 1684):
            assert image.getpixel((x, y)) != PAY_PERIOD_TEXT_RGB, f"text pixel in carry-over Other cell at {(x, y)}"


def test_nine_bank_sheet_stays_within_the_standard_canvas_at_4x():
    """The widest bank set (nine leave types) with the Other column visible
    still fits the 2200 px base canvas, and the 4x true render is exactly
    four times larger - no clipping in either layout."""
    names = [
        "annual",
        "sick",
        "credit",
        "comp",
        "travel_comp",
        "restored_annual",
        "time_off_award",
        "ppl",
        "religious_comp",
    ]
    merged = _period(1, adjustment=0.0)
    for name in names:
        merged["adjustment"][name] = 1.0
        merged["balance"][name] = 1.0
        merged["earned"][name] = 0.0
    result = _result([merged], categories=names, carryover={name: 0.0 for name in names})
    assert _subcolumn_labels(result) == ("Earned", "Used", "Other", "Bal")
    assert sheet_width(result) == 2200
    png = render_png(_payload(result))
    image = Image.open(io.BytesIO(png)).convert("RGB")
    assert image.size == (2200, 230)
    hi = render_png(_payload(result, profile="pay-period-8800"))
    hi_image = Image.open(io.BytesIO(hi)).convert("RGB")
    assert hi_image.size == (8800, 920)


def test_chart_bar_labels_format_exact_decimals():
    """The shared bar renderer labels Decimal values from the exact D4 text
    (float-only geometry), so a just-below-tie value can never be pushed
    across the tie."""
    from useorlose.render.layouts.analytics import _bar_label

    assert _bar_label({"other": Decimal("-0.025")}, "other") == "-0.03"
    assert _bar_label({"other": Decimal("-0.0249999999999999998")}, "other") == "-0.02"
    assert _bar_label({"other": Decimal("-0.0049999999999999998")}, "other") == "0"
    # Float/int rows keep the existing formatting path.
    assert _bar_label({"used": 1.125}, "used") == "1.13"


# ---- The E08 forfeiture fixture (sidebar and export) ------------------------


def test_e08_forfeiture_sidebar_other_and_export_used():
    """8 h travel forfeited on 2026-02-07: the desktop sidebar shows Used 0
    and Other -8, while the export sheet keeps Used 8 (the three loss
    buckets stay inside Used there) and shows no Other - forfeiture alone
    never produces one. The stored files stay byte-identical."""
    from test_accounting_movement_parity import _files, _lot, _year
    from useorlose.read_api import pay_period

    ledger = _year(transactions=[_lot("2026-01-20", "travel_comp", 8.0, "2026-02-06", "001")])
    files = _files(ledger)
    before = _files_digest(files)

    # --- Export sheet ------------------------------------------------------
    report = result_to_dict(
        build_report(copy.deepcopy(files), ReportRequest(family="pay_period", year=2026), local_date="2026-02-07")
    )
    labels = _subcolumn_labels(report)
    assert "Other" not in labels  # forfeiture alone: adjustment - availability = 0
    period = _period_containing(report, "2026-02-07")
    assert float(period["forfeited"].get("travel_comp", 0.0)) == 8.0
    used_cell = _subcolumn_values(period, "travel_comp", labels)[1]
    assert used_cell == 8.0  # used + expired + forfeited + paid_out
    pdf = render_pay_period_pdf(_payload(report))
    assert b"(Other)" not in pdf

    # --- Desktop sidebar ----------------------------------------------------
    activity = pay_period(copy.deepcopy(files), {"year": 2026, "date": "2026-02-07"}, local_date="2026-02-07")
    movements = activity["activity"]["movements"]
    assert movements["travel_comp"]["used"] == 0.0
    assert movements["travel_comp"]["forfeited"] == 8.0
    rows, headers = _pay_period_rows(_sidebar_period_row(activity))
    assert headers == ["Leave Category", "Earned", "Used", "Other", "Balance"]
    assert ["Travel Comp", "", "", "-8", ""] in rows

    # --- Storage is never touched by any of the reads ----------------------
    assert _files_digest(files) == before


# ---- The E06 PPL expiry fixture (sidebar) ------------------------------------


def test_e06_ppl_expiry_is_sidebar_other_without_new_fmla():
    """The distinct-event PPL expiry (464 h) lands in the sidebar Other as
    -464 with no FMLA usage invented and no stored change."""
    from test_parental_details_parity import e06_files
    from useorlose.read_api import pay_period

    files = e06_files()
    before = _files_digest(files)
    activity = pay_period(copy.deepcopy(files), {"year": 2027, "date": "2027-09-01"}, local_date="2027-09-01")
    movements = activity["activity"]["movements"]
    ppl = movements.get("ppl", {})
    assert abs(ppl.get("expired", 0.0) - 464.0) < 1e-9
    assert "fmla" not in movements  # no new FMLA usage
    rows, headers = _pay_period_rows(_sidebar_period_row(activity))
    assert headers == ["Leave Category", "Earned", "Used", "Other", "Balance"]
    labels = [row[0] for row in rows]
    assert "Family and Medical Leave Act (FMLA)" not in labels
    ppl_row = next(row for row in rows if row[0] == "Paid Parental Leave (PPL)")
    assert ppl_row[3] == "-464"
    assert _files_digest(files) == before


# ---- Sidebar formatting edge cases -------------------------------------------


def test_sidebar_adjusted_only_is_a_positive_other():
    period = {
        "totals": {"annual": {"earned": 6.0, "used": 0.0, "worked": 0.0, "net": 6.0}},
        "ending_balances": {"annual": 8.125},
        "movements": {"annual": {"earned": 6.0, "used": 0.0, "adjustment": 2.125}},
    }
    rows, headers = _pay_period_rows(period)
    assert headers == ["Leave Category", "Earned", "Used", "Other", "Balance"]
    assert ["Annual Leave", "6", "", "2.13", "8.13"] in rows


def test_sidebar_legacy_input_keeps_used_fallback_with_no_other():
    period = {
        "totals": {"annual": {"earned": 6.0, "used": 2.0, "worked": 0.0, "net": 4.0}},
        "ending_balances": {"annual": 14.0},
    }
    rows, headers = _pay_period_rows(period)
    assert headers == ["Leave Category", "Earned", "Used", "Balance"]
    assert rows == [["Annual Leave", "6", "2", "14"]]


def test_sidebar_empty_breakdown_means_zero_movement_not_legacy():
    """I214-IR-02: a supplied but empty ``movements`` map is a real modern
    response - every category has zero movement, so Used must be blank,
    never the legacy gross-Used fallback from the totals."""
    period = {
        "totals": {"annual": {"earned": 6.0, "used": 8.0, "worked": 0.0, "net": -2.0}},
        "ending_balances": {"annual": 14.0},
        "movements": {},
    }
    rows, headers = _pay_period_rows(period)
    assert headers == ["Leave Category", "Earned", "Used", "Balance"]
    assert rows == [["Annual Leave", "6", "", "14"]]


# ---- The Analytics net view projection ---------------------------------------


def test_net_view_projection_signs_losses_and_preserves_net():
    from useorlose_analytics.app import NET_COLUMNS, SEASONALITY_VIEWS, _net_view_projection

    series = SEASONALITY_VIEWS["Net Leave Accumulation by Month"][3]
    rows = [
        {
            "month": "Jan 2026",
            "month_key": "2026-01",
            "earned_or_added": 6.0,
            "used": 2.0,
            "paid_out": 1.0,
            "forfeited": 2.0,
            "expired": 5.0,
            "net_change": -4.0,
        },
        {
            "month": "Feb 2026",
            "month_key": "2026-02",
            "earned_or_added": 6.0,
            "used": 0.0,
            "paid_out": 0.0,
            "forfeited": 0.0,
            "expired": 0.0,
            "net_change": 6.0,
        },
    ]
    projected, columns, chart_series = _net_view_projection(rows, NET_COLUMNS, series)
    assert projected[0]["other"] == Decimal("-8")
    assert projected[1]["other"] == Decimal("0")
    assert projected[0]["net_change"] == -4.0  # existing net preserved
    assert columns == NET_COLUMNS
    assert [key for key, _label in chart_series] == ["earned_or_added", "used", "other", "net_change"]

    # Only the zero-loss row: every displayed Other cell rounds to zero, so
    # the column and its chart series leave together.
    projected, columns, chart_series = _net_view_projection([rows[1]], NET_COLUMNS, series)
    assert [key for key, _label in columns] == ["month", "earned_or_added", "used", "net_change"]
    assert [key for key, _label in chart_series] == ["earned_or_added", "used", "net_change"]
