"""Present balances, pay-period activity, daily activity, and month views."""

from __future__ import annotations

from datetime import date as _date
from pathlib import Path

import typer
from typer.models import OptionInfo

from ..cli_app import _print_json, app, console
from ..cli_helpers import load_read_snapshot as load_leave_year
from ..cli_helpers import parse_iso_date, resolve_leave_year_for_date
from ..config import get_default_data_dir
from ..ledger import (
    calculate_pay_period_activity,
    ensure_automatic_accruals,
)
from ..payperiods import normalize_pay_period
from ..read_api import (
    _is_leave_year_end_keyword,
    _month_bounds,
    _names_from_rows,
)
from ..read_api import (
    dated_balance as read_dated_balance,
)
from ..read_api import (
    day_activity as read_day_activity,
)
from ..read_api import (
    month_view as read_month_view,
)
from ..read_api import (
    pay_period as read_pay_period,
)
from ..report_format import format_hours, format_hours_compact, format_hours_signed
from ..storage import load_json


def _show_accounting_warnings(leave_year: dict, json_output: bool) -> None:
    if not json_output:
        for warning in getattr(leave_year, "warnings", []):
            console.print(f"{warning['code']}: {warning.get('message', '')}")


def _holiday_names_by_date(year: int, data_dir: Path | None) -> dict[str, str]:
    cache_file = get_default_data_dir(data_dir) / "holiday_cache" / f"federal_holidays_{year}.json"
    if not cache_file.exists():
        return {}
    try:
        cache = load_json(cache_file)
    except Exception:
        return {}
    return _names_from_rows(cache.get("holidays", []))


def _resolve_balance_leave_year(
    year: int | None,
    as_of: str | None,
    data_dir: Path | None,
) -> tuple[int, dict]:
    if year is not None:
        return year, load_leave_year(year, data_dir)

    target = "today" if as_of is None or _is_leave_year_end_keyword(as_of) else as_of
    year, _ = resolve_leave_year_for_date(target, data_dir)
    return year, load_leave_year(year, data_dir)


@app.command()
def balance(
    year: int | None = typer.Option(None, help="Leave year. Defaults to the leave year containing --as-of or today."),
    as_of: str | None = typer.Option(
        None, help="Compute balances through this date YYYY-MM-DD, today, or leave-year-end."
    ),
    project: bool = typer.Option(
        False, help="Deprecated compatibility flag; projection is enabled by --project-to or --use-or-lose."
    ),
    project_to: str | None = typer.Option(
        None,
        help="Projection end date YYYY-MM-DD, today, or leave-year-end. Defaults to leave year end when projection is enabled.",
    ),
    use_or_lose: bool = typer.Option(
        False,
        help="Scheduled year-end forecast: project annual carryover and use-or-lose through the real leave-year close, including scheduled leave.",
    ),
    json_output: bool = typer.Option(False, "--json", help="Emit machine-readable JSON."),
    data_dir: Path | None = typer.Option(None, help="Data directory override."),
) -> None:
    if isinstance(year, OptionInfo):
        year = None
    if isinstance(as_of, OptionInfo):
        as_of = None
    if not isinstance(project, bool):
        project = False
    if isinstance(project_to, OptionInfo):
        project_to = None
    if not isinstance(use_or_lose, bool):
        use_or_lose = False
    if not isinstance(json_output, bool):
        json_output = False
    if isinstance(data_dir, OptionInfo):
        data_dir = None

    try:
        year, leave_year = _resolve_balance_leave_year(year, as_of, data_dir)
        _show_accounting_warnings(leave_year, json_output)
        local_date = _date.today().isoformat()
        result = read_dated_balance(
            {},
            {
                "year": year,
                "as_of": as_of,
                "project": project,
                "project_to": project_to,
                "use_or_lose": use_or_lose,
            },
            local_date=local_date,
            snapshot=leave_year,
        )
    except FileNotFoundError as exc:
        console.print(f"[red]ERROR:[/red] {exc}")
        raise typer.Exit(code=1)
    except ValueError as exc:
        if getattr(exc, "code", None):
            from .rollover import report_error

            report_error(exc, json_output)
        console.print(f"[red]ERROR:[/red] {exc}")
        raise typer.Exit(code=2)

    as_of = result["as_of"]
    projection_label = result["project_to"]
    include_projected = result["projected"]
    balances = result["balances"]
    added_accruals = result["automatic_accruals_posted"]
    accrual_through = result["automatic_accruals_posted_through"]
    parental = result["parental"]
    use_or_lose_data = result["use_or_lose"]

    if json_output:
        _print_json(result)
        return

    # Warnings the snapshot and the parental report already cover are printed
    # in their own sections; the balance result may add structured warnings
    # (for example the credit carry cap). Print only the new ones here.
    seen_warnings = {
        (warning.get("code"), warning.get("message"))
        for warning in [*getattr(leave_year, "warnings", []), *((parental or {}).get("warnings") or [])]
    }
    for warning in result["warnings"]:
        if (warning.get("code"), warning.get("message")) not in seen_warnings:
            console.print(f"{warning['code']}: {warning.get('message', '')}")

    if include_projected:
        if result.get("scenario") == "scheduled_year_end":
            console.print(f"Scheduled year-end forecast for {year} through the leave-year close {projection_label}:")
        else:
            console.print(f"Projected balances for {year} as of {projection_label}:")
    else:
        console.print(f"Balances for {year} as of {as_of}:")

    for category, amount in sorted(balances.items()):
        console.print(
            f"  {category}: {format_hours(amount)}"
            if amount is not None
            else f"  {category}: N/A (history requires review)"
        )
    if parental:
        for warning in parental["warnings"]:
            console.print(f"{warning['code']}: {warning['message']}")
        fmla = parental["fmla"]
        remaining = "N/A" if fmla["remaining_hours"] is None else f"{format_hours(fmla['remaining_hours'])} h"
        console.print(f"FMLA recorded usage: {format_hours(fmla['used_hours'])} h; remaining capacity: {remaining}")
        if fmla["period"]:
            period = fmla["period"]
            console.print(
                f"FMLA period: {period['start_date']} through {period['last_eligible_usage_date']}"
                + (" (provisional)" if period["provisional"] else "")
            )

    if added_accruals:
        console.print(
            f"Computed {added_accruals} automatic annual/sick accrual transactions in memory through {accrual_through}."
        )

    if use_or_lose:
        console.print("")
        console.print(f"Carryover limit: {format_hours(use_or_lose_data['carryover_limit'])}")
        console.print(f"Projected annual carryover: {format_hours(use_or_lose_data['annual_carryover'])}")
        # D4/ACCT-005: the same hours are at risk before the close and a
        # recorded loss once the read day has moved past it.
        if use_or_lose_data.get("loss_state") == "recorded_loss":
            console.print(f"Recorded year-end loss: {format_hours(use_or_lose_data['use_or_lose'])}")
        else:
            console.print(f"Projected use-or-lose: {format_hours(use_or_lose_data['use_or_lose'])}")


@app.command(name="use-or-lose")
@app.command(name="use-or-loose")
def use_or_lose(
    year: int | None = typer.Option(None, help="Leave year. Defaults to the current leave year."),
    json_output: bool = typer.Option(False, "--json", help="Emit machine-readable JSON."),
    data_dir: Path | None = typer.Option(None, help="Data directory override."),
) -> None:
    balance(
        year=year,
        as_of="leave-year-end",
        use_or_lose=True,
        json_output=json_output,
        data_dir=data_dir,
    )


@app.command(name="pay-period")
def pay_period_summary(
    year: int = typer.Option(..., help="Leave year."),
    date: str = typer.Option(..., help="Date inside the pay period YYYY-MM-DD or today."),
    daily: bool = typer.Option(False, help="Show activity for each day in the pay period."),
    json_output: bool = typer.Option(False, "--json", help="Emit machine-readable JSON."),
    data_dir: Path | None = typer.Option(None, help="Data directory override."),
) -> None:
    if not isinstance(daily, bool):
        daily = False
    if not isinstance(json_output, bool):
        json_output = False
    if isinstance(data_dir, OptionInfo):
        data_dir = None

    try:
        leave_year = load_leave_year(year, data_dir)
        _show_accounting_warnings(leave_year, json_output)
    except FileNotFoundError as exc:
        console.print(f"[red]ERROR:[/red] {exc}")
        raise typer.Exit(code=1)

    try:
        date = parse_iso_date(date).isoformat()
        result = read_pay_period(
            {},
            {"year": year, "date": date, "daily": daily},
            local_date=_date.today().isoformat(),
            snapshot=leave_year,
        )
    except ValueError as exc:
        if getattr(exc, "code", None):
            from .rollover import report_error

            report_error(exc, json_output)
        console.print(f"[red]ERROR:[/red] {exc}")
        raise typer.Exit(code=2)

    pay_period = result["pay_period"]
    activity = result["activity"]
    ending_balances = result["ending_balances"]
    added_accruals = result["automatic_accruals_posted"]
    daily_activity_rows = result["daily_activity"] or []

    if json_output:
        _print_json(result)
        return

    console.print(
        f"Pay period {pay_period.get('pay_period_number')} "
        f"({pay_period.get('start_date')} to {pay_period.get('end_date')})"
    )
    if added_accruals:
        console.print(f"Posted {added_accruals} automatic annual/sick accrual transactions for this pay period.")

    if daily:
        console.print("")
        console.print("Daily activity:")
        for row in daily_activity_rows:
            day = row["date"]
            day_activity = {key: value for key, value in row.items() if key != "date"}
            day_categories = sorted({*day_activity["earned"], *day_activity["used"], *day_activity["net"]})
            if day_categories:
                console.print(f"  {day}:")
                for category in day_categories:
                    earned = day_activity["earned"].get(category, 0.0)
                    used = day_activity["used"].get(category, 0.0)
                    net = day_activity["net"].get(category, 0.0)
                    console.print(
                        f"    {category}: earned={format_hours(earned)} used={format_hours(used)} net={format_hours(net)}"
                    )
            else:
                console.print(f"  {day}: no activity")

    categories = sorted({*activity["earned"], *activity["used"], *activity["worked"], *activity["net"]})
    if not categories:
        console.print("No leave or overtime activity recorded for this pay period.")
        return

    console.print("")
    console.print("Pay period totals:")
    for category in categories:
        earned = activity["earned"].get(category, 0.0)
        used = activity["used"].get(category, 0.0)
        worked = activity["worked"].get(category, 0.0)
        net = activity["net"].get(category, 0.0)
        if category == "overtime":
            console.print(f"  {category}: worked={format_hours(worked)} net={format_hours(net)}")
        else:
            console.print(
                f"  {category}: earned={format_hours(earned)} used={format_hours(used)} net={format_hours(net)}"
            )
    # H-8/ACCT-006: the movement breakdown explains every balance change
    # (expiry, forfeiture, payout, adjustments and availability losses are
    # not use, and never count against FMLA).
    movements = activity.get("movements") or {}
    for category in sorted(movements):
        entry = movements[category]
        if entry.get("tracking"):
            continue
        for kind in ("expired", "forfeited", "paid_out"):
            hours = entry.get(kind, 0.0)
            if hours:
                console.print(f"  {category}: {kind}={format_hours(hours)}")
        adjustment = entry.get("adjustment", 0.0)
        if adjustment:
            console.print(f"  {category}: adjustment={format_hours_signed(adjustment)}")
        availability = entry.get("availability_only", 0.0)
        if availability:
            console.print(f"  {category}: unavailable after deadline={format_hours(availability)}")

    console.print("")
    console.print(f"Balances at end of pay period {pay_period.get('pay_period_number')}:")
    for category, amount in sorted(ending_balances.items()):
        if amount:
            console.print(f"  {category}: {format_hours(amount)}")


@app.command(name="pay-periods")
def pay_periods_summary(
    year: int = typer.Option(..., help="Leave year."),
    json_output: bool = typer.Option(False, "--json", help="Emit machine-readable JSON."),
    data_dir: Path | None = typer.Option(None, help="Data directory override."),
) -> None:
    if not isinstance(json_output, bool):
        json_output = False
    if isinstance(data_dir, OptionInfo):
        data_dir = None

    try:
        leave_year = load_leave_year(year, data_dir)
        _show_accounting_warnings(leave_year, json_output)
    except FileNotFoundError as exc:
        console.print(f"[red]ERROR:[/red] {exc}")
        raise typer.Exit(code=1)

    pay_periods = leave_year.get("pay_periods", [])
    if not pay_periods:
        console.print(f"No pay periods found for {year}.")
        raise typer.Exit(code=1)

    final_accrual_date = pay_periods[-1].get("accrual_date") or pay_periods[-1].get("end_date")
    try:
        added_accruals = ensure_automatic_accruals(leave_year, final_accrual_date)
    except ValueError as exc:
        if getattr(exc, "code", None):
            from .rollover import report_error

            report_error(exc, json_output)
        console.print(f"[red]ERROR:[/red] {exc}")
        raise typer.Exit(code=2)

    # H-8/ACCT-006: one movement replay for the whole-report horizon (the
    # last period end); every period row takes its movements from it. The
    # command's own parental report supplies the stream's PPL inputs.
    from ..ledger import resolve_accounting_activity
    from ..read_api import _parental_payload, _parental_stream_inputs

    ppl_windows, ppl_derived_fmla = _parental_stream_inputs(
        _parental_payload(leave_year, final_accrual_date, local_date=_date.today().isoformat())
    )
    movement_activity = resolve_accounting_activity(
        leave_year,
        horizon=parse_iso_date(final_accrual_date),
        today=_date.today(),
        ppl_windows=ppl_windows,
        ppl_derived_fmla=ppl_derived_fmla,
    )

    summaries = []
    if not json_output:
        console.print(f"Pay period summary for {year}:")
        if added_accruals:
            console.print(
                f"Posted {added_accruals} automatic annual/sick accrual transactions through {final_accrual_date}."
            )

    for pay_period in pay_periods:
        activity = calculate_pay_period_activity(leave_year, pay_period["start_date"], activity=movement_activity)
        activity_output = dict(activity)
        activity_output["pay_period"] = normalize_pay_period(activity["pay_period"])
        # H-8/ACCT-006: the ending balances are the one replay's walk at this
        # period's boundary (FMLA stays with the parental report).
        balances = activity_output.pop("closing_balances", None) or activity_output.pop("opening_balances", {}) or {}
        summaries.append(
            {
                "pay_period": normalize_pay_period(pay_period),
                "activity": activity_output,
                "ending_balances": dict(sorted(balances.items())),
            }
        )
        if json_output:
            continue
        console.print(
            f"Pay period {pay_period.get('pay_period_number')} "
            f"({pay_period.get('start_date')} to {pay_period.get('end_date')})"
        )
        categories = sorted({*activity["earned"], *activity["used"], *activity["worked"], *activity["net"]})
        if categories:
            for category in categories:
                earned = activity["earned"].get(category, 0.0)
                used = activity["used"].get(category, 0.0)
                worked = activity["worked"].get(category, 0.0)
                net = activity["net"].get(category, 0.0)
                if category == "overtime":
                    console.print(f"  {category}: worked={format_hours(worked)} net={format_hours(net)}")
                else:
                    console.print(
                        f"  {category}: earned={format_hours(earned)} used={format_hours(used)} net={format_hours(net)}"
                    )
        else:
            console.print("  no activity")
        # H-8/ACCT-006: expiry, forfeiture, payout, adjustment and
        # availability losses are explained separately from use.
        movements = activity.get("movements") or {}
        for category in sorted(movements):
            entry = movements[category]
            if entry.get("tracking"):
                continue
            for kind in ("expired", "forfeited", "paid_out"):
                hours = entry.get(kind, 0.0)
                if hours:
                    console.print(f"  {category}: {kind}={format_hours(hours)}")
            adjustment = entry.get("adjustment", 0.0)
            if adjustment:
                console.print(f"  {category}: adjustment={format_hours_signed(adjustment)}")
            availability = entry.get("availability_only", 0.0)
            if availability:
                console.print(f"  {category}: unavailable after deadline={format_hours(availability)}")
        nonzero_balances = {category: amount for category, amount in sorted(balances.items()) if amount}
        balance_text = ", ".join(f"{category}={format_hours(amount)}" for category, amount in nonzero_balances.items())
        console.print(f"  ending balances: {balance_text or 'none'}")

    if json_output:
        _print_json(
            {
                "warnings": getattr(leave_year, "warnings", []),
                "year": year,
                "pay_periods": summaries,
                "automatic_accruals_posted": added_accruals,
                "automatic_accruals_posted_through": final_accrual_date,
            }
        )
        return


@app.command()
def month(
    year: int = typer.Option(..., help="Leave year."),
    month: int = typer.Option(..., help="Calendar month number, 1-12."),
    json_output: bool = typer.Option(False, "--json", help="Emit machine-readable JSON."),
    data_dir: Path | None = typer.Option(None, help="Data directory override."),
    calendar_year: int | None = typer.Option(
        None, help="Display this calendar year when it differs from the ledger year."
    ),
) -> None:
    if not isinstance(json_output, bool):
        json_output = False
    if isinstance(data_dir, OptionInfo):
        data_dir = None

    display_year = calendar_year if isinstance(calendar_year, int) else year
    try:
        _month_bounds(display_year, month)
    except ValueError as exc:
        if getattr(exc, "code", None):
            from .rollover import report_error

            report_error(exc, json_output)
        console.print(f"[red]ERROR:[/red] {exc}")
        raise typer.Exit(code=2)

    try:
        leave_year = load_leave_year(year, data_dir)
        _show_accounting_warnings(leave_year, json_output)
    except FileNotFoundError as exc:
        console.print(f"[red]ERROR:[/red] {exc}")
        raise typer.Exit(code=1)

    holidays = _holiday_names_by_date(display_year, data_dir)
    today = _date.today()
    try:
        result = read_month_view(
            {},
            {"year": year, "month": month, "calendar_year": calendar_year},
            local_date=today.isoformat(),
            snapshot=leave_year,
            holidays=holidays,
        )
    except ValueError as exc:
        if getattr(exc, "code", None):
            from .rollover import report_error

            report_error(exc, json_output)
        console.print(f"[red]ERROR:[/red] {exc}")
        raise typer.Exit(code=2)

    days = result["days"]
    calendar_start = result["calendar_start"]
    calendar_end = result["calendar_end"]
    added_accruals = result["automatic_accruals_posted"]

    if json_output:
        _print_json(result)
        return

    console.print(f"Month view for {display_year}-{month:02d} ({calendar_start} to {calendar_end})")
    if added_accruals:
        console.print(f"Posted {added_accruals} automatic annual/sick accrual transactions through {calendar_end}.")
    for day in days:
        if (
            not day["in_display_month"]
            and not day["entries"]
            and not day["holiday_name"]
            and not day["is_payday"]
            and not day["is_pay_period_end"]
        ):
            continue
        details = list(day["display_lines"])
        if day["holiday_name"]:
            details.append(str(day["holiday_name"]))
        if day["is_payday"]:
            details.append("Pay day")
        if day["is_pay_period_end"]:
            details.append("Pay period end")
        if day["is_today"]:
            details.append("Today")
        console.print(f"  {day['date']}: {', '.join(details) if details else 'no activity'}")


@app.command(name="activity")
def daily_activity(
    year: int = typer.Option(..., help="Leave year."),
    date: str = typer.Option(..., help="Date to query YYYY-MM-DD or today."),
    json_output: bool = typer.Option(False, "--json", help="Emit machine-readable JSON."),
    data_dir: Path | None = typer.Option(None, help="Data directory override."),
) -> None:
    if not isinstance(json_output, bool):
        json_output = False
    if isinstance(data_dir, OptionInfo):
        data_dir = None

    try:
        leave_year = load_leave_year(year, data_dir)
        _show_accounting_warnings(leave_year, json_output)
    except FileNotFoundError as exc:
        console.print(f"[red]ERROR:[/red] {exc}")
        raise typer.Exit(code=1)

    try:
        date = parse_iso_date(date).isoformat()
        result = read_day_activity(
            {},
            {"year": year, "date": date},
            local_date=_date.today().isoformat(),
            snapshot=leave_year,
        )
    except ValueError as exc:
        if getattr(exc, "code", None):
            from .rollover import report_error

            report_error(exc, json_output)
        console.print(f"[red]ERROR:[/red] {exc}")
        raise typer.Exit(code=2)

    activity = result["activity"]
    if not result["has_activity"]:
        if json_output:
            _print_json(result)
            return
        console.print(f"No leave activity recorded on {date} for {year}.")
        raise typer.Exit(code=0)

    if json_output:
        _print_json(result)
        return

    console.print(f"Leave activity for {date} ({year}):")
    for category in sorted({*activity["earned"], *activity["used"], *activity["net"]}):
        earned = activity["earned"].get(category, 0.0)
        used = activity["used"].get(category, 0.0)
        net = activity["net"].get(category, 0.0)
        console.print(f"  {category}: earned={format_hours(earned)} used={format_hours(used)} net={format_hours(net)}")
    # H-8/ACCT-006: dated movements explain the balance change (a forfeiture
    # is never physical absence).
    movements = activity.get("movements") or {}
    for category in sorted(movements):
        entry = movements[category]
        for kind in ("expired", "forfeited", "paid_out"):
            hours = entry.get(kind, 0.0)
            if hours:
                console.print(f"  {category}: {kind}={format_hours(hours)}")
        adjustment = entry.get("adjustment", 0.0)
        if adjustment:
            console.print(f"  {category}: adjustment={format_hours_signed(adjustment)}")
        availability = entry.get("availability_only", 0.0)
        if availability:
            console.print(f"  {category}: unavailable after deadline={format_hours(availability)}")


@app.command(name="compare-leave-balances")
def compare_leave_balances(
    category: str = typer.Option(..., help="Leave category to compare across all available leave years."),
    as_of: str = typer.Option("today", "--as-of", help="Comparison date YYYY-MM-DD or today."),
    json_output: bool = typer.Option(False, "--json", help="Emit machine-readable JSON."),
    data_dir: Path | None = typer.Option(None, help="Data directory override."),
) -> None:
    if isinstance(category, OptionInfo):
        raise typer.Exit(code=2)
    if isinstance(as_of, OptionInfo):
        as_of = "today"
    if not isinstance(json_output, bool):
        json_output = False
    if isinstance(data_dir, OptionInfo):
        data_dir = None

    from ..charting import COMPARISON_CATEGORY_LABELS, comparison_chart_points

    if category not in COMPARISON_CATEGORY_LABELS:
        console.print(
            f"[red]ERROR:[/red] Invalid leave category: {category}. Valid leave categories: {', '.join(COMPARISON_CATEGORY_LABELS)}"
        )
        raise typer.Exit(code=2)

    try:
        points, max_value, resolved_as_of = comparison_chart_points(category, as_of, data_dir)
    except FileNotFoundError as exc:
        console.print(f"[red]ERROR:[/red] {exc}")
        raise typer.Exit(code=1)
    except ValueError as exc:
        if getattr(exc, "code", None):
            from .rollover import report_error

            report_error(exc, json_output)
        console.print(f"[red]ERROR:[/red] {exc}")
        raise typer.Exit(code=2)

    title = COMPARISON_CATEGORY_LABELS[category]
    y_rounding = 50 if category in {"annual", "sick"} else 10
    y_max = int((float(max_value) + (49 if y_rounding == 50 else 9)) // y_rounding * y_rounding) if max_value else 10

    if json_output:
        _print_json(
            {
                "ok": True,
                "category": category,
                "title": title,
                "as_of": resolved_as_of,
                "y_axis": {"min": 0, "max": y_max},
                "point_count": len(points),
                "max_value_hours": float(max_value),
                "years": [point["year"] for point in points],
                "points": points,
            }
        )
        return

    console.print(f"{title} as of {resolved_as_of}:")
    for point in points:
        display_value = format_hours_compact(point["value"])
        console.print(f"  {point['year']}\t{display_value}")
