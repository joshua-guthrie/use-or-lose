"""Typed report results for the one shared renderer (Row 8, 8A1).

Every family is computed from one resolved snapshot via ``read_api._snapshot``
and one effectiveness predicate (``transaction_is_effective``), with explicit
inputs only: no wall clock, no subprocesses, no OS fonts. Output ordering,
rounding and label language are frozen here and asserted in
``tests/test_report_data.py``.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date as _date
from datetime import timedelta as _timedelta
from decimal import Decimal
from typing import Any, Callable, Mapping

from .categories import CATEGORY_POLICIES
from .ledger import calculate_balances, calculate_pay_period_activity
from .read_api import ReadApiError
from .report_format import (
    comparison_date_for_year,
    comparison_y_tick_step,
    format_hours,
    format_hours_signed,
    round_up_to_hundred,
    round_up_to_nearest_ten,
    y_tick_step,
)
from .report_labels import COMPARISON_CATEGORY_LABELS, full_label, short_label
from .seasonality import seasonality_series
from .transaction_effects import transaction_is_effective, transaction_is_physical_absence
from .usage_comparison import cumulative_usage

__all__ = [
    "ReportRequest",
    "BalanceChartResult",
    "ComparisonResult",
    "MonthResult",
    "SeasonalityResult",
    "HeatmapResult",
    "HeatmapCompatibility",
    "heatmap_rows",
    "CumulativeResult",
    "CalendarResult",
    "PayPeriodReportResult",
    "build_report",
    "format_hours_signed",
]


@dataclass(frozen=True)
class ReportRequest:
    family: str
    year: int | None = None
    month: int | None = None
    calendar_year: int | None = None
    cutoff: str | None = None
    category: str | None = None
    categories: tuple[str, ...] | None = None
    grouping: str | None = None
    activity: str | None = None
    filter_key: str | None = None
    view: str | None = None
    first_weekday: int = 6
    profile: str = "balance-1610"
    renderer_version: str = "1"
    assets_version: str = "1"


@dataclass(frozen=True)
class BalanceChartResult:
    title: str
    category: str
    year: int
    cutoff: str
    points: tuple[tuple[str, str], ...]
    y_axis: tuple[int, int]
    y_step: Decimal
    use_or_lose_threshold: Decimal | None
    warnings: tuple[dict, ...]
    contributors: tuple[str, ...]


@dataclass(frozen=True)
class ComparisonResult:
    title: str
    category: str
    as_of: str
    points: tuple[tuple[int, str, str], ...]
    y_axis: tuple[int, int]
    y_step: Decimal
    x_label: str


@dataclass(frozen=True)
class MonthResult:
    year: int
    month: int
    title: str
    days: tuple[dict, ...]
    pay_periods: tuple[dict, ...]
    today_balances: tuple[tuple[str, str], ...]
    use_or_lose: dict
    abbreviations: tuple[tuple[str, str], ...]
    generated_at: str


@dataclass(frozen=True)
class SeasonalityResult:
    title: str
    grouping: str
    category: str
    activity: str
    cutoff: str
    units: str = "hours"
    columns: tuple[tuple[str, str], ...] = ()
    label_key: str = ""
    series: tuple[tuple[str, str], ...] = ()
    rows: tuple[dict, ...] = ()
    transactions: tuple[dict, ...] = ()
    warnings: tuple[dict, ...] = ()


@dataclass(frozen=True)
class HeatmapResult:
    title: str
    view: str
    rows: tuple[dict, ...]
    maximum: float
    first_weekday: int = 6


@dataclass(frozen=True)
class HeatmapCompatibility:
    """Named compatibility inputs for the one shared heatmap engine.

    ``heatmap_rows`` has a single implementation with two callers. The
    report wire (I13 selector) calls it with no compatibility input and
    gets the default semantics. The desktop Analytics heatmap passes this
    object so its legacy view keeps its own eligibility predicate, its
    category-selection projection (the PPL-derived FMLA tracking rows for
    ``fmla:used``) and its category cell text - never a second heatmap
    engine.

    ``effective`` replaces ``transaction_is_effective`` when filtering the
    snapshot's transactions. ``projection`` receives ``(category,
    direction, transactions)`` and returns the candidate rows for that
    selection. ``category_text`` receives ``(day_rows, category)`` and
    returns the ``categories`` cell text for a category selection.
    """

    effective: Callable[[Mapping[str, Any]], bool] = transaction_is_effective
    projection: Callable[[str, str, list[Mapping[str, Any]]], list[Mapping[str, Any]]] | None = None
    category_text: Callable[[list[Mapping[str, Any]], str], str] | None = None


@dataclass(frozen=True)
class CumulativeResult:
    title: str
    categories: tuple[str, ...]
    points: tuple[dict, ...]
    summary: dict
    transactions: tuple[dict, ...]
    warnings: tuple[dict, ...]


@dataclass(frozen=True)
class CalendarResult:
    year: int
    month: int
    days: tuple[dict, ...]
    pay_periods: tuple[dict, ...]
    today_balances: tuple[tuple[str, str], ...]
    projected: tuple[tuple[str, str], ...]
    use_or_lose: dict
    abbreviations: tuple[tuple[str, str], ...]
    first_weekday: int
    generated_at: str = ""


@dataclass(frozen=True)
class PayPeriodReportResult:
    """The Excel-style pay-period report (issue #83): one row per pay period for
    the whole selected year, with Earned/Used/balance per earnable category and
    a totals row.

    Issue #128: ``carryover`` is the opening balance each leave type starts the
    year with (the prior-year carry-over), keyed by the same candidate set as
    the per-period ``earned``/``used``/``balance`` maps."""

    title: str
    year: int
    categories: tuple[str, ...]
    periods: tuple[dict, ...]
    totals: dict
    carryover: dict


_FAMILIES = ("balance", "comparison", "month", "seasonality", "heatmap", "cumulative", "calendar", "pay_period")

# Balance axis policy (the only per-category logic that survives).
_BALANCE_PROFILES = {
    "annual": ("fixed-350",),
    "sick": ("round-hundred",),
}
_BALANCE_GENERIC = ("round-ten",)

# Heatmap selection -> display label, matching the desktop analytics companion
# (`useorlose_analytics/analytics.py` heatmap_options): "all-used" reads
# "All Leave Used", the category keys title-cased.
_HEATMAP_SELECTION_LABELS = {
    "all-used": "All Leave Used",
    "annual": "Annual",
    "sick": "Sick",
    "comp": "Comp",
    "credit": "Credit",
}


def _parse_date(value: str, field: str) -> _date:
    try:
        return _date.fromisoformat(value)
    except ValueError:
        raise ReadApiError("INVALID_DATE", field, f"Invalid date: {value}. Use YYYY-MM-DD.") from None


def _contributor_ids(snapshot: Mapping[str, Any]) -> tuple[str, ...]:
    """The effective transaction ids the balance series depends on, sorted (date, id)."""
    rows = [
        tx
        for tx in snapshot.get("transactions", [])
        if isinstance(tx, Mapping) and tx.get("id") and transaction_is_effective(tx)
    ]
    rows.sort(key=lambda tx: (str(tx.get("date", "")), str(tx.get("id", ""))))
    return tuple(str(tx["id"]) for tx in rows)


def _hours(row: Mapping[str, Any]) -> float:
    try:
        return abs(float(row.get("hours", 0.0)))
    except (TypeError, ValueError):
        return 0.0


def _split(rows: list[Mapping[str, Any]], today: _date) -> tuple[float, float]:
    through = sum(_hours(row) for row in rows if _row_date(row) <= today)
    return through, sum(_hours(row) for row in rows) - through


def _row_date(row: Mapping[str, Any]) -> _date:
    try:
        return _date.fromisoformat(str(row.get("date", "")))
    except ValueError:
        return _date.min


def _time_values(rows: list[Mapping[str, Any]], today: _date) -> dict[str, float]:
    through, future = _split(rows, today)
    return {"through_today": through, "future_scheduled": future, "full_leave_year": through + future}


def _snapshot_for(files: Mapping[str, Any], request: ReportRequest, local_date: str) -> dict[str, Any]:
    from .read_api import _snapshot

    year = request.year
    if year is None:
        target = request.cutoff or local_date
        from .read_api import _find_year

        year = _find_year(files, _parse_date(target, "cutoff"))
    return _snapshot(files, year)


def _year_for(request: ReportRequest, snapshot: Mapping[str, Any], local_date: str) -> int:
    if isinstance(request.year, int) and not isinstance(request.year, bool):
        return request.year
    return int(snapshot.get("leave_year") or 0)


def _balance_result(files: Mapping[str, Any], request: ReportRequest, local_date: str) -> BalanceChartResult:
    if not isinstance(request.category, str):
        raise ReadApiError("INVALID_REQUEST", "category", "balance requires a category.")
    snapshot = _snapshot_for(files, request, local_date)
    year = _year_for(request, snapshot, local_date)
    cutoff = request.cutoff or local_date
    _parse_date(cutoff, "cutoff")

    # H-8/ACCT-006: the full-year chart resolves one movement replay at the
    # last period end; each point is that replay's closing at its period
    # boundary (never a second raw pass or a per-point balance pass), and the
    # due automatic accruals are synthesized on the private resolved copy so
    # a sparse store (E14) shows the same final point as the seeded one.
    from .ledger import _movements_for_range, ensure_automatic_accruals, resolve_accounting_activity

    stored_periods = list(snapshot.get("pay_periods", []))
    last_end = str(stored_periods[-1].get("end_date") or "") if stored_periods else ""
    if not last_end:
        raise ReadApiError("INVALID_REQUEST", "year", "The leave year has no pay periods.")
    ensure_automatic_accruals(snapshot, last_end)
    from .read_api import _parental_payload, _parental_stream_inputs

    chart_parental = _parental_payload(snapshot, last_end, local_date=local_date)
    ppl_windows, ppl_derived_fmla = _parental_stream_inputs(chart_parental)
    movement_activity = resolve_accounting_activity(
        snapshot,
        horizon=_parse_date(last_end, "end_date"),
        today=_parse_date(local_date, "local_date"),
        ppl_windows=ppl_windows,
        ppl_derived_fmla=ppl_derived_fmla,
    )
    # H-8: an unknown PPL capacity renders as blank chart points (like the
    # renderer's blank cells), never zero.
    ppl_unknown = (
        request.category == "ppl" and chart_parental is not None and chart_parental.get("ppl_available_hours") is None
    )

    points: list[tuple[str, str]] = []
    maximum = Decimal("0")
    for period in stored_periods:
        end = str(period.get("end_date") or period.get("end") or "")
        start = str(period.get("start_date") or period.get("start") or "")
        if ppl_unknown:
            # An unknown PPL capacity stays unknown on the chart: blank
            # points, never zero.
            points.append((end, ""))
            continue
        closing = _movements_for_range(movement_activity, start, end, include_rows=False)["closing_balances"]
        raw = closing.get(request.category, 0.0)
        if raw is None:
            # An unknown balance stays unknown on the chart (a blank point),
            # never zero.
            points.append((end, ""))
            continue
        value = Decimal(str(raw))
        maximum = max(maximum, value)
        points.append((end, format_hours(value)))

    if request.category == "annual":
        y_axis = (0, 350)
        y_step = Decimal("50")
        threshold: Decimal | None = Decimal("240")
    elif request.category == "sick":
        y_max = round_up_to_hundred(maximum)
        y_axis = (0, int(y_max))
        y_step = max(Decimal("50"), (y_max - Decimal("0")) // 5)
        threshold = None
    else:
        y_max = max(Decimal("10"), round_up_to_nearest_ten(maximum))
        y_axis = (0, int(y_max))
        y_step = y_tick_step(y_max)
        threshold = None

    title = COMPARISON_CATEGORY_LABELS.get(request.category, full_label(request.category))
    return BalanceChartResult(
        title=title,
        category=request.category,
        year=year,
        cutoff=cutoff,
        points=tuple(points),
        y_axis=y_axis,
        y_step=y_step,
        use_or_lose_threshold=threshold,
        warnings=tuple(getattr(snapshot, "warnings", [])),
        contributors=_contributor_ids(snapshot),
    )


def _comparison_result(files: Mapping[str, Any], request: ReportRequest, local_date: str) -> ComparisonResult:
    if not isinstance(request.category, str):
        raise ReadApiError("INVALID_REQUEST", "category", "comparison requires a category.")
    as_of = request.cutoff or local_date
    selected = _parse_date(as_of, "cutoff")

    from .read_api import _LEAVE_YEAR_FILE, _load_year

    points: list[tuple[int, str, str]] = []
    maximum = Decimal("0")
    years = sorted(int(m.group(1)) for m in (_LEAVE_YEAR_FILE.match(str(name)) for name in files) if m)
    for year in years:
        ledger = _load_year(files, year)
        comparison_date = comparison_date_for_year(selected, year)
        value = Decimal(
            str(calculate_balances(ledger, until_date=comparison_date.isoformat()).get(request.category, 0.0))
        )
        maximum = max(maximum, value)
        points.append((year, comparison_date.isoformat(), format_hours(value)))

    y_max = maximum if maximum > 0 else Decimal("10")
    y_axis = (0, int(y_max))
    title = f"{COMPARISON_CATEGORY_LABELS.get(request.category, full_label(request.category))} Yearly Comparison"
    return ComparisonResult(
        title=title,
        category=request.category,
        as_of=selected.isoformat(),
        points=tuple(points),
        y_axis=y_axis,
        y_step=comparison_y_tick_step(y_max),
        x_label="year",
    )


def _six_week_days(days: list[dict[str, Any]], year: int, month: int) -> tuple[dict, ...]:
    mapped = {str(day.get("date")): day for day in days}
    if not days:
        return ()
    start = _date.fromisoformat(str(days[0]["date"]))
    result = list(days)
    while len(result) < 42:
        next_date = start.fromordinal(start.toordinal() + len(result))
        key = next_date.isoformat()
        result.append(
            mapped.get(
                key,
                {
                    "date": key,
                    "in_display_month": next_date.year == year and next_date.month == month,
                    "holiday_name": None,
                    "entries": [],
                    "display_lines": [],
                },
            )
        )
    return tuple(result[:42])


def _month_view(files: Mapping[str, Any], request: ReportRequest, local_date: str) -> dict[str, Any]:
    from .read_api import month_view

    if not isinstance(request.year, int) or isinstance(request.year, bool):
        raise ReadApiError("INVALID_REQUEST", "year", "month requires an integer year.")
    if not isinstance(request.month, int) or isinstance(request.month, bool):
        raise ReadApiError("INVALID_REQUEST", "month", "month requires an integer month.")
    request_payload: dict[str, Any] = {"year": request.year, "month": request.month}
    if isinstance(request.calendar_year, int) and not isinstance(request.calendar_year, bool):
        request_payload["calendar_year"] = request.calendar_year
    return month_view(files, request_payload, local_date=local_date)


def _month_result(files: Mapping[str, Any], request: ReportRequest, local_date: str) -> MonthResult:
    view = _month_view(files, request, local_date)
    year = int(view["year"])
    month = int(view["month"])
    import calendar as _calendar

    title = f"Use or Lose Month Report - {_calendar.month_name[month]} {year}"
    days = _six_week_days(view.get("days", []), year, month)
    # Mirror the SVG month report's _balance_rows: skip rows where both the
    # balance and (for annual) the use-or-lose figure are blank, then cap at
    # ten rows so the panel always fits its fixed canvas.
    lose_value = Decimal(str((view["projected_balance"]["use_or_lose"] or {}).get("use_or_lose") or 0))
    today_rows: list[tuple[str, str]] = []
    for category, value in sorted(view["balance_as_of_today"]["balances"].items()):
        balance = Decimal(str(value))
        lose = lose_value if category == "annual" else Decimal(0)
        if balance == 0 and lose == 0:
            continue
        today_rows.append((full_label(category), format_hours(balance)))
    today_balances = tuple(today_rows[:10])
    use_or_lose = view["projected_balance"]["use_or_lose"]
    abbreviations = tuple((short_label(c), full_label(c)) for c in _abbreviation_categories())
    return MonthResult(
        year=year,
        month=month,
        title=title,
        days=days,
        pay_periods=tuple(view["pay_periods"]),
        today_balances=today_balances,
        use_or_lose=dict(use_or_lose),
        abbreviations=abbreviations,
        generated_at=f"{local_date} 00:00",
    )


def _abbreviation_categories() -> tuple[str, ...]:
    from .ledger import TRANSACTION_CATEGORIES

    return tuple(TRANSACTION_CATEGORIES)


def _seasonality_result(files: Mapping[str, Any], request: ReportRequest, local_date: str) -> SeasonalityResult:
    snapshot = _snapshot_for(files, request, local_date)
    cutoff = _parse_date(request.cutoff or local_date, "cutoff")
    grouping = request.grouping or "month"
    category = request.category
    activity = request.activity or "used"
    series = seasonality_series(snapshot, grouping=grouping, category=category, activity=activity, cutoff=cutoff)
    selection = series["selection"]
    return SeasonalityResult(
        title=series["title"],
        grouping=grouping,
        category=selection["category"],
        activity=selection["activity"],
        cutoff=series["cutoff"],
        units=series["units"],
        columns=tuple(series["columns"]),
        label_key=series["label_key"],
        series=tuple(series["series"]),
        rows=tuple(series["rows"]),
        transactions=tuple(series["transactions"]),
        warnings=tuple(series["warnings"]),
    )


def heatmap_rows(
    snapshot: Mapping[str, Any],
    cutoff: _date,
    filter_key: str | None = None,
    *,
    compat: HeatmapCompatibility | None = None,
) -> tuple[list[dict[str, Any]], float]:
    """One heatmap filter grid from one normalized snapshot (the shared engine).

    The single engine behind the report wire's heatmap family and the
    desktop Analytics heatmap: the same date grid, bucketing, cutoff split
    and maximum. The default call implements the I13 selector (all-used
    reads physical absence; ``category:direction`` reads effective
    transactions of that category and direction). A desktop caller
    supplies ``compat`` for its legacy eligibility, selection projection
    and category text; nothing else changes.
    """
    effective = compat.effective if compat is not None else transaction_is_effective
    start = _date.fromisoformat(str(snapshot["leave_year_start"]))
    end = _date.fromisoformat(str(snapshot["leave_year_end"]))
    transactions = [row for row in snapshot.get("transactions", []) if isinstance(row, Mapping) and effective(row)]
    transactions = [row for row in transactions if start <= _row_date(row) <= end]

    key = filter_key or "all-used"
    if key == "all-used":
        selected = [row for row in transactions if transaction_is_physical_absence(row)]
        category_label: str | None = None
    else:
        category, direction = key.split(":", 1)
        if compat is not None and compat.projection is not None:
            selected = compat.projection(category, direction, transactions)
        else:
            selected = [
                row for row in transactions if row.get("category") == category and row.get("direction") == direction
            ]
        category_label = category

    maximum = 0.0
    rows: list[dict[str, Any]] = []
    current = start
    while current <= end:
        day_rows = [row for row in selected if _row_date(row) == current]
        values = _time_values(day_rows, cutoff)
        maximum = max(maximum, values["full_leave_year"])
        if category_label is None:
            categories = ", ".join(sorted({str(row.get("category", "")) for row in day_rows}))
        elif compat is not None and compat.category_text is not None:
            categories = compat.category_text(day_rows, category_label)
        else:
            categories = category_label
        rows.append(
            {
                "date": current.isoformat(),
                "weekday": current.strftime("%A"),
                "through_today": values["through_today"],
                "future_scheduled": values["future_scheduled"],
                "full_leave_year": values["full_leave_year"],
                "full_day_total": values["full_leave_year"],
                "categories": categories,
            }
        )
        current += _timedelta(days=1)
    return rows, maximum


def _heatmap_result(files: Mapping[str, Any], request: ReportRequest, local_date: str) -> HeatmapResult:
    snapshot = _snapshot_for(files, request, local_date)
    cutoff = _parse_date(request.cutoff or local_date, "cutoff")
    view = request.view or "year"
    rows, maximum = heatmap_rows(snapshot, cutoff, request.filter_key)
    year = int(snapshot.get("leave_year") or _date.fromisoformat(str(snapshot["leave_year_start"])).year)
    selection = (request.filter_key or "all-used").split(":", 1)[0]
    label = _HEATMAP_SELECTION_LABELS.get(selection, selection)
    title = f"{label} Heatmap — {year}"
    return HeatmapResult(title=title, view=view, rows=tuple(rows), maximum=maximum, first_weekday=request.first_weekday)


def _cumulative_result(files: Mapping[str, Any], request: ReportRequest, local_date: str) -> CumulativeResult:
    snapshot = _snapshot_for(files, request, local_date)
    categories = request.categories or ("annual",)
    result = cumulative_usage(snapshot, categories)
    return CumulativeResult(
        title="Cumulative Usage — " + ", ".join(categories),
        categories=tuple(categories),
        points=tuple(result.points),
        summary=dict(result.summary),
        transactions=tuple(result.transactions),
        warnings=tuple(result.warnings),
    )


def _calendar_result(files: Mapping[str, Any], request: ReportRequest, local_date: str) -> CalendarResult:
    view = _month_view(files, request, local_date)
    year = int(view["year"])
    month = int(view["month"])
    days = _six_week_days(view.get("days", []), year, month)
    # Same rule as _month_result (mirrors the SVG _balance_rows): skip rows
    # where both the balance and (for annual) the use-or-lose figure are
    # blank, then cap at ten rows.
    lose_value = Decimal(str((view["projected_balance"]["use_or_lose"] or {}).get("use_or_lose") or 0))
    today_rows: list[tuple[str, str]] = []
    for category, value in sorted(view["balance_as_of_today"]["balances"].items()):
        balance = Decimal(str(value))
        lose = lose_value if category == "annual" else Decimal(0)
        if balance == 0 and lose == 0:
            continue
        today_rows.append((full_label(category), format_hours(balance)))
    today_balances = tuple(today_rows[:10])
    projected = tuple(
        (full_label(category), format_hours(Decimal(str(value))))
        for category, value in sorted(view["projected_balance"]["balances"].items())
    )
    use_or_lose = view["projected_balance"]["use_or_lose"]
    abbreviations = tuple((short_label(c), full_label(c)) for c in _abbreviation_categories())
    return CalendarResult(
        year=year,
        month=month,
        days=days,
        pay_periods=tuple(view["pay_periods"]),
        today_balances=today_balances,
        projected=projected,
        use_or_lose=dict(use_or_lose),
        abbreviations=abbreviations,
        first_weekday=request.first_weekday,
        generated_at=f"{local_date} 00:00",
    )


# The leave types the pay-period report shows: every category that can be
# earned (balance or lot carryover), in registry order. Usage-tracking
# categories have no Earned column and are excluded (issue #83).
_PAY_PERIOD_REPORT_CATEGORIES = tuple(
    category for category, policy in CATEGORY_POLICIES.items() if policy.mode in ("balance_carryover", "lot_carryover")
)

# Issue #105: Annual and Sick stay visible even when their balances are zero
# the entire year; every other leave type appears only when it has a
# non-zero balance at some point in the selected leave year.
_PAY_PERIOD_ALWAYS_SHOWN = ("annual", "sick")

_ZERO = 1e-9


def _category_is_visible(category: str, periods: list[dict]) -> bool:
    """A leave type is shown when its balance is non-zero at any point in the
    year: a non-zero period-end balance, or any earned/used activity inside a
    period, or any loss movement (expired, forfeited, paid out, adjustment or
    availability-only) — a bank whose only event is a first-period forfeiture
    still appears, so the loss is never dropped from the export. An unknown
    (null) balance is not zero: the bank stays visible."""
    for period in periods:
        balance = period["balance"].get(category, 0.0)
        if balance is None:
            return True
        if abs(float(balance)) > _ZERO:
            return True
        if abs(float(period["earned"].get(category, 0.0))) > _ZERO:
            return True
        if abs(float(period["used"].get(category, 0.0))) > _ZERO:
            return True
        for column in ("expired", "forfeited", "paid_out", "adjustment", "availability_only"):
            if abs(float(period[column].get(category, 0.0))) > _ZERO:
                return True
    return False


def _pay_period_report_result(
    files: Mapping[str, Any], request: ReportRequest, local_date: str
) -> PayPeriodReportResult:
    snapshot = _snapshot_for(files, request, local_date)
    year = _year_for(request, snapshot, local_date)
    candidates = _PAY_PERIOD_REPORT_CATEGORIES
    periods: list[dict] = []
    total_earned = {category: 0.0 for category in candidates}
    total_used = {category: 0.0 for category in candidates}
    total_expired = {category: 0.0 for category in candidates}
    total_forfeited = {category: 0.0 for category in candidates}
    total_paid_out = {category: 0.0 for category in candidates}
    total_adjustment = {category: 0.0 for category in candidates}
    total_availability_only = {category: 0.0 for category in candidates}

    # H-8/ACCT-006: one movement replay for the explicit whole-report
    # horizon (the last period end). Every period row reads the same stream,
    # so generated dispositions, due accruals, derived credit-cap reductions
    # and availability-only transitions each appear exactly once and every
    # closing balance is that replay's balance at that period's boundary.
    from .ledger import _movements_for_range, resolve_accounting_activity

    stored_periods = snapshot.get("pay_periods", [])
    horizon_end = str(stored_periods[-1].get("end_date") or "") if stored_periods else None
    movement_activity = None
    report_parental = None
    if horizon_end:
        # Due accruals land on the private resolved copy once, so the balance
        # column and the movement stream read the same sparse store (E14).
        from .ledger import ensure_automatic_accruals

        ensure_automatic_accruals(snapshot, horizon_end)
        # H-8/ACCT-006: the report route's ONE parental report (at the same
        # horizon) supplies the stream's PPL window evidence and derived-FMLA
        # contributions; the stream runs exactly one expiration sync.
        from .read_api import _parental_payload, _parental_stream_inputs

        report_parental = _parental_payload(snapshot, horizon_end, local_date=local_date)
        ppl_windows, ppl_derived_fmla = _parental_stream_inputs(report_parental)
        movement_activity = resolve_accounting_activity(
            snapshot,
            horizon=_parse_date(horizon_end, "end_date"),
            today=_parse_date(local_date, "local_date"),
            ppl_windows=ppl_windows,
            ppl_derived_fmla=ppl_derived_fmla,
        )

    for period in stored_periods:
        end = str(period.get("end_date") or period.get("end") or "")
        start = str(period.get("start_date") or period.get("start") or "")
        if movement_activity is not None:
            breakdown = _movements_for_range(movement_activity, start, end, include_rows=False)
            earned = {category: 0.0 for category in candidates}
            used = {category: 0.0 for category in candidates}
            expired = {category: 0.0 for category in candidates}
            forfeited = {category: 0.0 for category in candidates}
            paid_out = {category: 0.0 for category in candidates}
            adjustment = {category: 0.0 for category in candidates}
            availability_only = {category: 0.0 for category in candidates}
            for category, entry in breakdown["movements"].items():
                if category not in candidates:
                    continue
                if "windows" in entry:
                    # PPL windows are never summed as an ordinary bank: the
                    # report columns take the entry's distinct-event totals
                    # (overlapping windows never double-count), so the
                    # balance drop (the expiry) is explained in the period
                    # where it happens.
                    earned[category] += float(entry.get("earned", 0.0))
                    used[category] += float(entry.get("used", 0.0))
                    expired[category] += float(entry.get("expired", 0.0))
                    continue
                earned[category] = float(entry.get("earned", 0.0))
                used[category] = float(entry.get("used", 0.0))
                expired[category] = float(entry.get("expired", 0.0))
                forfeited[category] = float(entry.get("forfeited", 0.0))
                paid_out[category] = float(entry.get("paid_out", 0.0))
                adjustment[category] = float(entry.get("adjustment", 0.0))
                availability_only[category] = float(entry.get("availability_only", 0.0))
            # The balance column is the same replay's availability-reduced
            # closing at this period's boundary, never a second balance pass.
            balance = {category: float(breakdown["closing_balances"].get(category, 0.0)) for category in candidates}
        else:
            activity = calculate_pay_period_activity(snapshot, end)
            earned = {category: float(activity["earned"].get(category, 0.0)) for category in candidates}
            used = {category: float(activity["used"].get(category, 0.0)) for category in candidates}
            expired = {category: 0.0 for category in candidates}
            forfeited = {category: 0.0 for category in candidates}
            paid_out = {category: 0.0 for category in candidates}
            adjustment = {category: 0.0 for category in candidates}
            availability_only = {category: 0.0 for category in candidates}
            balances = calculate_balances(snapshot, until_date=end)
            balance = {category: float(balances.get(category, 0.0)) for category in candidates}
        for category in candidates:
            total_earned[category] += earned[category]
            total_used[category] += used[category]
            total_expired[category] += expired[category]
            total_forfeited[category] += forfeited[category]
            total_paid_out[category] += paid_out[category]
            total_adjustment[category] += adjustment[category]
            total_availability_only[category] += availability_only[category]
        periods.append(
            {
                "number": period.get("pay_period_number"),
                "start_date": start,
                "end_date": end,
                "pay_date": period.get("pay_date") or "",
                "earned": earned,
                "used": used,
                "expired": expired,
                "forfeited": forfeited,
                "paid_out": paid_out,
                "adjustment": adjustment,
                "availability_only": availability_only,
                "balance": balance,
            }
        )
    # The totals row's balance is each category's ending balance (the final
    # period's running balance = starting balance + earned - used, already
    # including expirations/forfeitures). It is not a column sum.
    ending_balances = periods[-1]["balance"] if periods else {category: 0.0 for category in candidates}
    totals = {
        "earned": total_earned,
        "used": total_used,
        "expired": total_expired,
        "forfeited": total_forfeited,
        "paid_out": total_paid_out,
        "adjustment": total_adjustment,
        "availability_only": total_availability_only,
        "balance": dict(ending_balances),
    }
    # H-8: an unknown PPL capacity stays unknown in the report (never a
    # zero) - the route's own parental report decides. Applied BEFORE the
    # visibility pass so an unknown bank stays visible.
    if report_parental is not None and report_parental.get("ppl_available_hours") is None:
        for period in periods:
            period["balance"]["ppl"] = None
        totals["balance"]["ppl"] = None
    # Issue #105: drop the always-zero leave types, keeping Annual and Sick.
    categories = tuple(
        category
        for category in candidates
        if category in _PAY_PERIOD_ALWAYS_SHOWN or _category_is_visible(category, periods)
    )
    # Issue #128: the opening balances the year starts with (the prior-year
    # carry-over). The resolved snapshot already carries them in
    # ``carryover_from_previous_year`` (the carried amounts, including carried
    # lots for lot-carryover types); ``starting_balances`` is the fallback for
    # ledgers that predate the parallel field. This is existing read_api data,
    # not a new accounting derivation.
    opening = snapshot.get("carryover_from_previous_year") or snapshot.get("starting_balances", {})
    carryover = {category: float(opening.get(category, 0.0)) for category in candidates}
    return PayPeriodReportResult(
        title=f"Pay Period Report — {year}",
        year=year,
        categories=categories,
        periods=tuple(periods),
        totals=totals,
        carryover=carryover,
    )


def _jsonable(value: Any) -> Any:
    import dataclasses as _dc

    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, (tuple, list)):
        return [_jsonable(item) for item in value]
    if isinstance(value, dict):
        return {key: _jsonable(item) for key, item in value.items()}
    if _dc.is_dataclass(value) and not isinstance(value, type):
        return {field.name: _jsonable(getattr(value, field.name)) for field in _dc.fields(value)}
    return value


_FAMILY_BY_TYPE = {
    BalanceChartResult: "balance",
    ComparisonResult: "comparison",
    MonthResult: "month",
    SeasonalityResult: "seasonality",
    HeatmapResult: "heatmap",
    CumulativeResult: "cumulative",
    CalendarResult: "calendar",
    PayPeriodReportResult: "pay_period",
}


def family_for(result: object) -> str:
    for result_type, family in _FAMILY_BY_TYPE.items():
        if isinstance(result, result_type):
            return family
    raise ReadApiError("UNKNOWN_FAMILY", "result", f"Unknown result type: {type(result).__name__}.")


def result_to_dict(result: object) -> dict[str, Any]:
    """The canonical JSON-serializable form of one typed result."""
    return _jsonable(result)


def result_payload(result: object, *, profile: str = "balance-1610") -> dict[str, Any]:
    """The renderer's byte-parity input envelope for one typed result."""
    from .render.atlas_data import ATLAS_VERSION

    return {
        "family": family_for(result),
        "profile": profile,
        "renderer_version": "1",
        "assets_version": ATLAS_VERSION,
        "result": result_to_dict(result),
    }


def result_sha256(result: object) -> str:
    """The SHA-256 of the canonical typed-result JSON (byte-parity cross-check)."""
    import hashlib
    import json as _json

    payload = _json.dumps(result_to_dict(result), sort_keys=True, separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


_BUILDERS = {
    "balance": _balance_result,
    "comparison": _comparison_result,
    "month": _month_result,
    "seasonality": _seasonality_result,
    "heatmap": _heatmap_result,
    "cumulative": _cumulative_result,
    "calendar": _calendar_result,
    "pay_period": _pay_period_report_result,
}


def build_report(files: Mapping[str, Any], request: ReportRequest, *, local_date: str) -> object:
    """Resolve one snapshot from ``files`` and return the family's typed result.

    Never mutates ``files``; raises ``ReadApiError`` on unknown family or bad
    inputs.
    """
    if not isinstance(request, ReportRequest):
        raise ReadApiError("INVALID_REQUEST", "request", "request must be a ReportRequest.")
    if request.family not in _FAMILIES:
        raise ReadApiError("UNKNOWN_FAMILY", "family", f"Unsupported family: {request.family}.")
    if not isinstance(files, Mapping):
        raise ReadApiError("INVALID_SNAPSHOT", "files", "files must be a mapping of relative names to JSON objects.")
    _parse_date(local_date, "local_date")
    return _BUILDERS[request.family](files, request, local_date)
