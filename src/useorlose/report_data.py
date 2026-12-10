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
from typing import Any, Mapping

from .ledger import calculate_balances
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
    "LifecycleResult",
    "CumulativeResult",
    "CalendarResult",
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


@dataclass(frozen=True)
class LifecycleResult:
    title: str
    summary: tuple[dict, ...]
    lots: tuple[dict, ...]
    allocations: tuple[dict, ...]
    matured_summary: tuple[dict, ...]
    monthly_overtime_vs_comp: tuple[dict, ...]
    monthly_comp: tuple[dict, ...]
    monthly_credit: tuple[dict, ...]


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


_FAMILIES = ("balance", "comparison", "month", "seasonality", "heatmap", "lifecycle", "cumulative", "calendar")

# Balance axis policy (the only per-category logic that survives).
_BALANCE_PROFILES = {
    "annual": ("fixed-350",),
    "sick": ("round-hundred",),
}
_BALANCE_GENERIC = ("round-ten",)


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

    points: list[tuple[str, str]] = []
    maximum = Decimal("0")
    for period in snapshot.get("pay_periods", []):
        end = str(period.get("end_date") or period.get("end") or "")
        value = Decimal(str(calculate_balances(snapshot, until_date=end).get(request.category, 0.0)))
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


def _heatmap_rows(
    snapshot: Mapping[str, Any], cutoff: _date, filter_key: str | None
) -> tuple[list[dict[str, Any]], float]:
    start = _date.fromisoformat(str(snapshot["leave_year_start"]))
    end = _date.fromisoformat(str(snapshot["leave_year_end"]))
    transactions = [
        row for row in snapshot.get("transactions", []) if isinstance(row, Mapping) and transaction_is_effective(row)
    ]
    transactions = [row for row in transactions if start <= _row_date(row) <= end]

    key = filter_key or "all-used"
    if key == "all-used":
        selected = [row for row in transactions if transaction_is_physical_absence(row)]
        category_label = None
    else:
        category, direction = key.split(":", 1)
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
        rows.append(
            {
                "date": current.isoformat(),
                "weekday": current.strftime("%A"),
                "through_today": values["through_today"],
                "future_scheduled": values["future_scheduled"],
                "full_leave_year": values["full_leave_year"],
                "full_day_total": values["full_leave_year"],
                "categories": category_label
                if category_label is not None
                else ", ".join(sorted({str(row.get("category", "")) for row in day_rows})),
            }
        )
        current += _timedelta(days=1)
    return rows, maximum


def _heatmap_result(files: Mapping[str, Any], request: ReportRequest, local_date: str) -> HeatmapResult:
    snapshot = _snapshot_for(files, request, local_date)
    cutoff = _parse_date(request.cutoff or local_date, "cutoff")
    view = request.view or "year"
    rows, maximum = _heatmap_rows(snapshot, cutoff, request.filter_key)
    year = int(snapshot.get("leave_year") or _date.fromisoformat(str(snapshot["leave_year_start"])).year)
    selection = (request.filter_key or "all-used").split(":", 1)[0]
    title = f"{selection} leave heatmap — {year}"
    return HeatmapResult(title=title, view=view, rows=tuple(rows), maximum=maximum)


def _lifecycle_result(files: Mapping[str, Any], request: ReportRequest, local_date: str) -> LifecycleResult:
    snapshot = _snapshot_for(files, request, local_date)
    today = _parse_date(request.cutoff or local_date, "cutoff")
    lifecycle = _compute_lifecycle(snapshot, today)
    return LifecycleResult(
        title="Overtime, comp and credit",
        summary=tuple(lifecycle["summary"]),
        lots=tuple(lifecycle["lots"]),
        allocations=tuple(lifecycle["allocations"]),
        matured_summary=tuple(lifecycle["matured_summary"]),
        monthly_overtime_vs_comp=tuple(lifecycle["monthly_overtime_vs_comp"]),
        monthly_comp=tuple(lifecycle["monthly_comp"]),
        monthly_credit=tuple(lifecycle["monthly_credit"]),
    )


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
    LifecycleResult: "lifecycle",
    CumulativeResult: "cumulative",
    CalendarResult: "calendar",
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
    return {
        "family": family_for(result),
        "profile": profile,
        "renderer_version": "1",
        "assets_version": "1",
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
    "lifecycle": _lifecycle_result,
    "cumulative": _cumulative_result,
    "calendar": _calendar_result,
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


# ---------------------------------------------------------------------------
# Lifecycle reproduction (analyze_leave_year's lifecycle block, gate #2).
# ---------------------------------------------------------------------------

_COMP_DISPOSAL_DIRECTIONS = {"used", "paid_out", "forfeited", "expired"}
_BALANCE_INCREASING_DIRECTIONS = {"earned", "restored", "adjusted", "corrected", "reconciled", "forced_increase"}
_BALANCE_DECREASING_DIRECTIONS = {"used", "paid_out", "forfeited", "expired", "forced_decrease"}


def _month_starts(start: _date, end: _date) -> list[_date]:
    import calendar as _calendar

    result: list[_date] = []
    cursor = start.replace(day=1)
    while cursor <= end:
        result.append(cursor)
        cursor = _date(cursor.year, cursor.month, _calendar.monthrange(cursor.year, cursor.month)[1]) + _timedelta(
            days=1
        )
    return result


def _month_label(month: _date) -> str:
    return month.strftime("%b %Y")


def _comp_lots(transactions: list[dict[str, Any]], today: _date) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    earned = [row for row in transactions if row.get("category") == "comp" and row.get("direction") == "earned"]
    linked: dict[str, list[dict[str, Any]]] = {}
    allocations: list[dict[str, Any]] = []
    for row in transactions:
        if row.get("category") != "comp" or row.get("direction") not in _COMP_DISPOSAL_DIRECTIONS:
            continue
        earned_id = str(row.get("earned_transaction_id") or "")
        if earned_id:
            linked.setdefault(earned_id, []).append(row)
            earned_row = next((c for c in earned if str(c.get("id")) == earned_id), None)
            allocations.append(
                {
                    "event_date": str(row.get("date", "")),
                    "event_type": str(row.get("direction", "")),
                    "hours": _hours(row),
                    "earned_lot_date": str(earned_row.get("date", "")) if earned_row else "N/A",
                    "expiration_date": str((earned_row or row).get("expiration_date") or "N/A"),
                    "allocation_method": str(row.get("allocation_method") or "Explicit"),
                    "transaction_id": str(row.get("id", "")),
                }
            )

    lots: list[dict[str, Any]] = []
    for lot in earned:
        lot_id = str(lot.get("id", ""))
        lot_date = _row_date(lot)
        original = _hours(lot)
        events = linked.get(lot_id, [])
        totals = {
            direction: sum(_hours(event) for event in events if event.get("direction") == direction)
            for direction in _COMP_DISPOSAL_DIRECTIONS
        }
        today_events = [event for event in events if _row_date(event) <= today]
        today_disposed = sum(_hours(event) for event in today_events)
        projected_disposed = sum(totals.values())
        remaining_today = max(0.0, original - today_disposed)
        projected_remaining = max(0.0, original - projected_disposed)
        expiration_text = str(lot.get("expiration_date") or "N/A")
        expiration = None
        if expiration_text != "N/A":
            try:
                expiration = _date.fromisoformat(expiration_text)
            except ValueError:
                expiration = None
        if remaining_today <= 1e-9:
            status = "Closed"
        elif expiration:
            days_remaining = (expiration - today).days
            status = "Expired" if days_remaining < 0 else f"Expires in {days_remaining} days"
        else:
            status = "Open; expiration unavailable"
        lots.append(
            {
                "earned_date": lot_date.isoformat() if lot_date != _date.min else "N/A",
                "original": original,
                "used": totals["used"],
                "paid_out": totals["paid_out"],
                "forfeited": totals["forfeited"],
                "expired": totals["expired"],
                "remaining_today": remaining_today,
                "projected_remaining": projected_remaining,
                "expiration": expiration_text,
                "age": (today - lot_date).days if lot_date != _date.min and lot_date <= today else "N/A",
                "status": status,
                "description": str(lot.get("description", "")),
                "source": str(lot.get("source", "")),
                "lot_id": lot_id,
            }
        )
    lots.sort(
        key=lambda row: (
            row["remaining_today"] <= 1e-9,
            row["expiration"] == "N/A",
            row["expiration"],
            row["earned_date"],
        )
    )
    allocations.sort(key=lambda row: (row["event_date"], row["transaction_id"]))
    return lots, allocations


def _compute_lifecycle(snapshot: Mapping[str, Any], today: _date) -> dict[str, Any]:
    start = _date.fromisoformat(str(snapshot["leave_year_start"]))
    end = _date.fromisoformat(str(snapshot["leave_year_end"]))
    all_transactions = [
        row for row in snapshot.get("transactions", []) if isinstance(row, Mapping) and transaction_is_effective(row)
    ]
    transactions = [row for row in all_transactions if start <= _row_date(row) <= end]
    month_starts = _month_starts(start, end)

    lifecycle_rows: list[dict[str, Any]] = []
    lookup: dict[tuple[str, str], dict[str, float]] = {}
    for category, direction, label in (
        ("overtime", "worked", "Overtime Worked"),
        ("comp", "earned", "Comp Earned"),
        ("comp", "used", "Comp Used"),
        ("comp", "paid_out", "Comp Paid Out"),
        ("comp", "forfeited", "Comp Forfeited"),
        ("comp", "expired", "Comp Expired"),
    ):
        values = _time_values(
            [row for row in transactions if row.get("category") == category and row.get("direction") == direction],
            today,
        )
        lookup[(category, direction)] = values
        lifecycle_rows.append({"metric": label, **values, "units": "hours"})

    starting_comp = float(snapshot.get("starting_balances", {}).get("comp", 0.0) or 0.0)
    comp_increases = _time_values(
        [
            row
            for row in transactions
            if row.get("category") == "comp" and row.get("direction") in _BALANCE_INCREASING_DIRECTIONS
        ],
        today,
    )
    disposal_keys = (("comp", "used"), ("comp", "paid_out"), ("comp", "forfeited"), ("comp", "expired"))
    disposed_today = sum(lookup[key]["through_today"] for key in disposal_keys)
    net_today = comp_increases["through_today"] - disposed_today
    net_future = comp_increases["future_scheduled"] - sum(lookup[key]["future_scheduled"] for key in disposal_keys)
    lifecycle_rows.extend(
        [
            {
                "metric": "Net Comp Change",
                "through_today": net_today,
                "future_scheduled": net_future,
                "full_leave_year": net_today + net_future,
                "units": "hours",
            },
            {
                "metric": "Outstanding Comp",
                "through_today": starting_comp + net_today,
                "future_scheduled": net_future,
                "full_leave_year": starting_comp + net_today + net_future,
                "units": "hours",
            },
        ]
    )

    credit_starting = float(snapshot.get("starting_balances", {}).get("credit", 0.0) or 0.0)
    credit_values: dict[str, dict[str, float]] = {}
    for direction, label in (
        ("earned", "Credit Hours Earned"),
        ("worked", "Credit Hours Worked"),
        ("used", "Credit Hours Used"),
        ("forfeited", "Credit Hours Forfeited"),
        ("expired", "Credit Hours Expired"),
    ):
        values = _time_values(
            [row for row in transactions if row.get("category") == "credit" and row.get("direction") == direction],
            today,
        )
        credit_values[direction] = values
        lifecycle_rows.append({"metric": label, **values, "units": "hours"})
    credit_added_today = credit_values["earned"]["through_today"] + credit_values["worked"]["through_today"]
    credit_added_future = credit_values["earned"]["future_scheduled"] + credit_values["worked"]["future_scheduled"]
    credit_removed_today = sum(credit_values[key]["through_today"] for key in ("used", "forfeited", "expired"))
    credit_removed_future = sum(credit_values[key]["future_scheduled"] for key in ("used", "forfeited", "expired"))
    credit_net_today = credit_added_today - credit_removed_today
    credit_net_future = credit_added_future - credit_removed_future
    lifecycle_rows.extend(
        [
            {
                "metric": "Net Credit Hours Change",
                "through_today": credit_net_today,
                "future_scheduled": credit_net_future,
                "full_leave_year": credit_net_today + credit_net_future,
                "units": "hours",
            },
            {
                "metric": "Outstanding Credit Hours",
                "through_today": credit_starting + credit_net_today,
                "future_scheduled": credit_net_future,
                "full_leave_year": credit_starting + credit_net_today + credit_net_future,
                "units": "hours",
            },
        ]
    )

    lots, allocations = _comp_lots(transactions, today)
    matured_lots = []
    for lot in lots:
        try:
            expiration = _date.fromisoformat(str(lot["expiration"]))
        except ValueError:
            continue
        if expiration <= today:
            matured_lots.append(lot)
    matured_earned = sum(float(row["original"]) for row in matured_lots)
    matured_lot_ids = {str(row["lot_id"]): _date.fromisoformat(str(row["expiration"])) for row in matured_lots}
    matured_used = sum(
        _hours(row)
        for row in transactions
        if row.get("category") == "comp"
        and row.get("direction") == "used"
        and str(row.get("earned_transaction_id") or "") in matured_lot_ids
        and _row_date(row) <= matured_lot_ids[str(row.get("earned_transaction_id"))]
    )
    consumed_percentage = None if matured_earned <= 1e-9 else matured_used / matured_earned * 100
    matured_summary = [
        {
            "matured_lots": len(matured_lots),
            "earned_hours": matured_earned,
            "used_before_expiration": matured_used,
            "paid_out": sum(float(row["paid_out"]) for row in matured_lots),
            "forfeited": sum(float(row["forfeited"]) for row in matured_lots),
            "expired": sum(float(row["expired"]) for row in matured_lots),
            "percentage_consumed": consumed_percentage,
        }
    ]

    overtime_vs_comp: list[dict[str, Any]] = []
    comp_monthly: list[dict[str, Any]] = []
    credit_monthly: list[dict[str, Any]] = []
    for month in month_starts:
        month_key = month.isoformat()[:7]
        month_rows = [row for row in transactions if _row_date(row).isoformat()[:7] == month_key]
        overtime_rows = [
            row for row in month_rows if row.get("category") == "overtime" and row.get("direction") == "worked"
        ]
        comp_earned_month = sum(
            _hours(row) for row in month_rows if row.get("category") == "comp" and row.get("direction") == "earned"
        )
        credit_earned_month = sum(
            _hours(row)
            for row in month_rows
            if row.get("category") == "credit" and row.get("direction") in {"earned", "worked"}
        )
        overtime_worked = sum(_hours(row) for row in overtime_rows)
        overtime_vs_comp.append(
            {
                "month": _month_label(month),
                "overtime_worked": overtime_worked,
                "comp_earned": comp_earned_month,
                "credit_earned": credit_earned_month,
                "combined_additional_work": overtime_worked + comp_earned_month + credit_earned_month,
            }
        )
        comp_monthly.append(
            {
                "month": _month_label(month),
                **{
                    direction: sum(
                        _hours(row)
                        for row in month_rows
                        if row.get("category") == "comp" and row.get("direction") == direction
                    )
                    for direction in ("earned", "used", "paid_out", "forfeited", "expired")
                },
            }
        )
        credit_monthly.append(
            {
                "month": _month_label(month),
                **{
                    direction: sum(
                        _hours(row)
                        for row in month_rows
                        if row.get("category") == "credit" and row.get("direction") == direction
                    )
                    for direction in ("earned", "worked", "used", "forfeited", "expired")
                },
            }
        )

    return {
        "summary": lifecycle_rows,
        "lots": lots,
        "allocations": allocations,
        "matured_summary": matured_summary,
        "monthly_overtime_vs_comp": overtime_vs_comp,
        "monthly_comp": comp_monthly,
        "monthly_credit": credit_monthly,
    }
