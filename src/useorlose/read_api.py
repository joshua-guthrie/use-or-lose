"""Versioned read-only facade over canonical Use or Lose store files.

Every function takes a complete snapshot of parsed store files, an explicit
request, and an explicit local date. The facade never opens paths, locks,
writes, or mutates its inputs. Desktop CLI commands delegate their read
calculations here so the phone bridge and the CLI share one result pipeline.
"""

from __future__ import annotations

import calendar as _calendar
import re
from collections.abc import Callable, Mapping
from datetime import date as _date
from datetime import timedelta as _timedelta
from typing import Any

from .cross_year import AccountingError, resolve_snapshot_from
from .editing import is_editable_day_row, is_effective_day_row
from .ledger import (
    _movements_for_range,
    _parse_iso_date,
    calculate_balances,
    calculate_daily_activity,
    calculate_pay_period_activity,
    calculate_use_or_lose,
    ensure_automatic_accruals,
)
from .payperiods import normalize_pay_period, pay_period_pay_date
from .report_format import format_hours_signed
from .report_labels import DISPLAY_CATEGORY_LABELS as _DISPLAY_CATEGORY_LABELS
from .transaction_effects import signed_balance_effect, transaction_is_effective, transaction_is_physical_absence

SCHEMA_VERSION = 1

_LEAVE_YEAR_FILE = re.compile(r"^leave_years/(\d+)\.json$")
_HOLIDAY_CACHE_FILE = re.compile(r"^holiday_cache/.*\.json$")


class ReadApiError(ValueError):
    """A structured read failure with a machine-readable code and field."""

    def __init__(self, code: str, field: str, message: str):
        super().__init__(message)
        self.code = code
        self.field = field


def _config(files: Mapping[str, Any]) -> dict[str, Any]:
    if not isinstance(files, Mapping):
        raise ReadApiError("INVALID_SNAPSHOT", "files", "files must be a mapping of relative names to JSON objects.")
    config = files.get("config.json")
    if config is None:
        raise ReadApiError("MISSING_CONFIG", "config.json", "Config file not found.")
    if not isinstance(config, dict):
        raise ReadApiError("INVALID_SNAPSHOT", "config.json", "config.json must be a JSON object.")
    return config


def _load_year(files: Mapping[str, Any], year: int) -> dict[str, Any]:
    ledger = files.get(f"leave_years/{year}.json")
    if ledger is None:
        raise ReadApiError("LEAVE_YEAR_NOT_FOUND", "leave_year", f"Leave year file not found: {year}.")
    if not isinstance(ledger, dict):
        raise ReadApiError("INVALID_SNAPSHOT", "leave_year", f"leave_years/{year}.json must be a JSON object.")
    return ledger


def _find_year(files: Mapping[str, Any], target: _date) -> int:
    for name in sorted(files):
        match = _LEAVE_YEAR_FILE.match(str(name))
        if not match:
            continue
        year = int(match.group(1))
        ledger = files[name]
        if not isinstance(ledger, dict):
            raise ReadApiError("INVALID_SNAPSHOT", name, f"{name} must be a JSON object.")
        try:
            start = _parse_iso_date(str(ledger.get("leave_year_start", "")))
            end = _parse_iso_date(str(ledger.get("leave_year_end", "")))
        except ValueError:
            continue
        if start <= target <= end:
            return year
    raise ReadApiError("LEAVE_YEAR_NOT_FOUND", "as_of", f"No leave year covers {target.isoformat()}.")


def _snapshot(files: Mapping[str, Any], year: int, *, today: str | None = None) -> dict[str, Any]:
    """The linked-lineage snapshot for one leave year.

    The resolver receives the caller's injected local day, never the Python
    wall clock. A missing *selected* year keeps its typed
    ``LEAVE_YEAR_NOT_FOUND``; only a missing linked *ancestor* becomes
    ``MISSING_SOURCE_YEAR`` (carrying the resolver's missing year number),
    and a malformed (non-object) ledger stays ``INVALID_SNAPSHOT``.
    """
    config = _config(files)
    # Selected-year lookup first, so the resolver can never turn a
    # nonexistent selected year into a missing-source report.
    _load_year(files, year)
    resolver_today = _parse_iso_date(today) if today else None

    def read_year(requested: int) -> dict[str, Any]:
        try:
            return _load_year(files, requested)
        except ReadApiError as exc:
            if exc.code == "LEAVE_YEAR_NOT_FOUND":
                raise AccountingError("MISSING_SOURCE_YEAR", f"Leave year {requested} is missing.") from exc
            raise

    try:
        return resolve_snapshot_from(read_year, year, config, today=resolver_today)
    except AccountingError as exc:
        raise ReadApiError(exc.code, "leave_year", str(exc)) from exc


def _physical_absence_hours(ledger: dict[str, Any], start: str, end: str) -> float:
    return sum(
        float(row["hours"])
        for row in ledger.get("transactions", [])
        if start <= row["date"] <= end and transaction_is_physical_absence(row)
    )


# CORE-001 (H-2): the Summary headline is leave taken through today. The
# three leave rows exclude every comp category and credit, and exclude
# generated openings/disposals; those hours stay in their own labeled rows.
_SUMMARY_EXCLUDED_CATEGORIES = frozenset({"comp", "travel_comp", "religious_comp", "credit"})
# The owner-directed date split (2026-12-25) makes the date, not an approval
# or confirmation label, the only thing that separates taken from scheduled:
# every effective used entry counts, whatever its status.
_SUMMARY_BASIS_TAKEN = "Leave-year start through today, clipped at leave-year end"
_SUMMARY_BASIS_SCHEDULED = "Day after today through leave-year end, clipped to the selected year"
_SUMMARY_BASIS_FULL_YEAR = "Taken plus scheduled, summed before display rounding"
_SUMMARY_BASIS_FULL_YEAR_METRIC = "Full leave year"


def _summary_used_selector(row: Mapping[str, Any]) -> bool:
    """Whether one ledger row belongs in the Summary leave rows.

    The canonical physical-absence predicate already requires an effective
    (nonvoid, not denied/cancelled) ``used`` entry and excludes standalone
    FMLA (tracking only). This selector additionally drops the comp and
    credit categories, which the Summary reports in their own rows, and
    drops generated carryover/expiration bookkeeping so a generated opening
    or disposal can never inflate taken or scheduled leave.
    """
    if not transaction_is_physical_absence(row):
        return False
    if str(row.get("category", "")) in _SUMMARY_EXCLUDED_CATEGORIES:
        return False
    if row.get("carryover_generated") or row.get("source") == "expiration-rollover":
        return False
    return True


def summary_rows(ledger: Mapping[str, Any], *, local_date: str) -> list[dict[str, Any]]:
    """The one raw labeled Summary calculation shared by every surface.

    Rows are stable and ordered: ``taken_through_today``,
    ``future_scheduled``, ``full_leave_year``, then the separate comp,
    credit and overtime rows. Each row carries a ``key``, a ``label``,
    the raw numeric ``hours`` (never display-rounded; D4 applies only at
    presentation), inclusive ``start_date``/``end_date`` basis dates
    (null when the counting window is empty), and a plain-text ``basis``.

    The split follows the owner's 2026-12-25 rule: the date alone separates
    taken from scheduled, so every effective used entry dated on or before
    ``local_date`` counts as taken and every effective used entry after it
    counts as scheduled, regardless of status. Denied, cancelled and void
    entries count zero on either side (the canonical predicate). A selected
    leave year entirely in the future has zero taken; taken is clipped at
    the leave-year end and scheduled starts the day after ``local_date``.
    """
    start = _parse_date(ledger.get("leave_year_start"), "leave_year_start", local_date)
    end = _parse_date(ledger.get("leave_year_end"), "leave_year_end", local_date)
    today = _parse_date(local_date, "local_date", local_date)

    def _in_year_hours(predicate: Callable[[_date], bool]) -> float:
        total = 0.0
        for row in ledger.get("transactions", []):
            if not isinstance(row, Mapping) or not _summary_used_selector(row):
                continue
            try:
                day = _parse_date(row.get("date"), "date", local_date)
            except ReadApiError:
                continue
            if start <= day <= end and predicate(day):
                total += float(row.get("hours", 0.0) or 0.0)
        return total

    taken_end = min(today, end)
    has_taken_window = today >= start
    taken = _in_year_hours(lambda day: day <= taken_end) if has_taken_window else 0.0

    scheduled_start = max(today + _timedelta(days=1), start)
    has_scheduled_window = today < end
    scheduled = _in_year_hours(lambda day: day >= scheduled_start) if has_scheduled_window else 0.0

    def _full_year_sum(category: str, direction: str) -> float:
        total = 0.0
        for row in ledger.get("transactions", []):
            if not isinstance(row, Mapping):
                continue
            if str(row.get("category", "")) != category or str(row.get("direction", "")) != direction:
                continue
            if not transaction_is_effective(row):
                continue
            if row.get("carryover_generated") or row.get("source") == "expiration-rollover":
                continue
            try:
                day = _parse_date(row.get("date"), "date", local_date)
            except ReadApiError:
                continue
            if start <= day <= end:
                total += float(row.get("hours", 0.0) or 0.0)
        return total

    def _row(
        key: str,
        label: str,
        hours: float,
        window_start: _date | None,
        window_end: _date | None,
        basis: str,
    ) -> dict[str, Any]:
        return {
            "key": key,
            "label": label,
            "hours": hours,
            "start_date": window_start.isoformat() if window_start is not None else None,
            "end_date": window_end.isoformat() if window_end is not None else None,
            "basis": basis,
        }

    full_year = taken + scheduled
    return [
        _row(
            "taken_through_today",
            "Leave taken through today",
            taken,
            start if has_taken_window else None,
            taken_end if has_taken_window else None,
            _SUMMARY_BASIS_TAKEN,
        ),
        _row(
            "future_scheduled",
            "Scheduled after today",
            scheduled,
            scheduled_start if has_scheduled_window else None,
            end if has_scheduled_window else None,
            _SUMMARY_BASIS_SCHEDULED,
        ),
        _row(
            "full_leave_year",
            "Full leave year (includes scheduled leave)",
            full_year,
            start,
            end,
            _SUMMARY_BASIS_FULL_YEAR,
        ),
        _row(
            "comp_used",
            "Comp used",
            _full_year_sum("comp", "used"),
            start,
            end,
            f"{_SUMMARY_BASIS_FULL_YEAR_METRIC}; separate comp metric",
        ),
        _row(
            "travel_comp_used",
            "Travel comp used",
            _full_year_sum("travel_comp", "used"),
            start,
            end,
            f"{_SUMMARY_BASIS_FULL_YEAR_METRIC}; separate travel comp metric",
        ),
        _row(
            "religious_comp_used",
            "Religious comp used",
            _full_year_sum("religious_comp", "used"),
            start,
            end,
            f"{_SUMMARY_BASIS_FULL_YEAR_METRIC}; separate religious comp metric",
        ),
        _row(
            "credit_used", "Credit used", _full_year_sum("credit", "used"), start, end, _SUMMARY_BASIS_FULL_YEAR_METRIC
        ),
        _row(
            "credit_earned",
            "Credit earned",
            _full_year_sum("credit", "earned"),
            start,
            end,
            _SUMMARY_BASIS_FULL_YEAR_METRIC,
        ),
        _row(
            "overtime_worked",
            "Overtime worked",
            _full_year_sum("overtime", "worked"),
            start,
            end,
            _SUMMARY_BASIS_FULL_YEAR_METRIC,
        ),
    ]


def _parental_payload(
    ledger: dict[str, Any],
    as_of: str | None = None,
    *,
    local_date: str,
    freeze_use_at: str | None = None,
) -> dict[str, Any] | None:
    from .ledger import _parental_report_for_balances

    if not any(tx.get("category") in {"ppl", "fmla"} for tx in ledger.get("transactions", [])) and not getattr(
        ledger, "entitlement_history", []
    ):
        return None
    today = _parse_iso_date(local_date)
    return _parental_report_for_balances(
        ledger,
        getattr(ledger, "config", ledger.get("snapshot_rules")),
        as_of=_parse_iso_date(as_of) if as_of else today,
        today=today,
        freeze_use_at=freeze_use_at,
    )


def _display_line(transaction: dict[str, Any]) -> str:
    category_value: Any = transaction.get("category")
    category = category_value if isinstance(category_value, str) else str(category_value)
    label = _DISPLAY_CATEGORY_LABELS.get(category, category)
    # D4 (#183): one shared half-up formatter, so the day tile strings the
    # core sends to Android match every desktop/CLI surface. The raw signed
    # quantity lives in the JSON; this string is presentation only.
    return f"{label} {format_hours_signed(signed_balance_effect(transaction))}"


def _month_bounds(year: int, month: int) -> tuple[_date, _date, _date, _date]:
    if month < 1 or month > 12:
        raise ReadApiError("INVALID_MONTH", "month", "--month must be between 1 and 12.")
    month_start = _date(year, month, 1)
    month_end = _date(year, month, _calendar.monthrange(year, month)[1])
    calendar_start = month_start - _timedelta(days=(month_start.weekday() + 1) % 7)
    calendar_end = month_end + _timedelta(days=(5 - month_end.weekday()) % 7)
    return month_start, month_end, calendar_start, calendar_end


def _names_from_rows(rows: list[dict[str, Any]]) -> dict[str, str]:
    names: dict[str, str] = {}
    for holiday in rows:
        display_date = holiday.get("display_date") or holiday.get("observed_date") or holiday.get("actual_date")
        name = holiday.get("name") or holiday.get("short_name")
        if display_date and name:
            names[str(display_date)] = str(name)
    return names


def _holiday_rows_from_files(files: Mapping[str, Any]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for name in sorted(files):
        if not _HOLIDAY_CACHE_FILE.match(str(name)):
            continue
        cache = files[name]
        if not isinstance(cache, dict) or not isinstance(cache.get("holidays"), list):
            raise ReadApiError(
                "INVALID_SNAPSHOT", str(name), "Holiday cache must be a JSON object with a holidays list."
            )
        for row in cache["holidays"]:
            if not isinstance(row, dict):
                raise ReadApiError("INVALID_SNAPSHOT", str(name), "Holiday records must be objects.")
            rows.append(row)
    return rows


def _transactions_by_date(leave_year: dict[str, Any], start: _date, end: _date) -> dict[str, list[dict[str, Any]]]:
    entries: dict[str, list[dict[str, Any]]] = {}
    for transaction in leave_year.get("transactions", []):
        if transaction.get("carryover_generated") or transaction.get("source") == "expiration-rollover":
            continue
        if not transaction_is_effective(transaction):
            continue
        try:
            transaction_date = _parse_iso_date(str(transaction.get("date", "")))
        except ValueError:
            continue
        if not start <= transaction_date <= end:
            continue
        day_entries = entries.setdefault(transaction_date.isoformat(), [])
        day_entries.append(
            {
                "id": transaction.get("id"),
                "category": transaction.get("category"),
                "direction": transaction.get("direction"),
                "hours": float(transaction.get("hours", 0.0)),
                "status": transaction.get("status"),
                "source": transaction.get("source"),
                "description": transaction.get("description", ""),
            }
        )
    for day_entries in entries.values():
        day_entries.sort(key=lambda entry: str(entry.get("id") or ""))
    return entries


def _pay_periods_for_range(
    leave_year: dict[str, Any],
    range_start: _date,
    range_end: _date,
    month_start: _date,
    month_end: _date,
    *,
    activity: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    rows = []
    for pay_period in leave_year.get("pay_periods", []):
        try:
            period_start = _parse_iso_date(str(pay_period["start_date"]))
            period_end = _parse_iso_date(str(pay_period["end_date"]))
        except (KeyError, ValueError):
            continue
        if period_end < range_start or period_start > range_end:
            continue
        period_activity = calculate_pay_period_activity(leave_year, period_start.isoformat(), activity=activity)
        activity_totals = period_activity
        totals = {}
        categories = sorted(
            {*activity_totals["earned"], *activity_totals["used"], *activity_totals["worked"], *activity_totals["net"]}
        )
        for category in categories:
            totals[category] = {
                "earned": activity_totals["earned"].get(category, 0.0),
                "used": activity_totals["used"].get(category, 0.0),
                "worked": activity_totals["worked"].get(category, 0.0),
                "net": activity_totals["net"].get(category, 0.0),
            }
        row = {
            "number": pay_period.get("pay_period_number"),
            "start": period_start.isoformat(),
            "end": period_end.isoformat(),
            "pay_date": pay_period_pay_date(pay_period),
            "physical_absence_hours": _physical_absence_hours(
                leave_year, period_start.isoformat(), period_end.isoformat()
            ),
            "touches_display_month": not (period_end < month_start or period_start > month_end),
            "totals": totals,
            # H-8/ACCT-006: the row's closing balances come from the one
            # replay's walk (never a second balance pass). FMLA is owned by
            # the parental report and is not a bank figure here.
            "ending_balances": dict(
                sorted(
                    (
                        period_activity["closing_balances"].items()
                        if activity is not None
                        else calculate_balances(leave_year, until_date=period_end.isoformat()).items()
                    )
                )
            ),
        }
        # H-8/ACCT-006: the month period rows carry the movement breakdown
        # from the one shared replay, so the desktop popup explains losses
        # (forfeited/expired/paid out) instead of showing an unexplained
        # balance drop. Old responses without the key keep the legacy view.
        if activity is not None:
            row["movements"] = _movements_for_range(
                activity, period_start.isoformat(), period_end.isoformat(), include_rows=False
            )["movements"]
        rows.append(row)
    return rows


def _dates_from_pay_periods(pay_periods: list[dict[str, Any]], field: str) -> set[str]:
    return {str(period.get(field)) for period in pay_periods if period.get(field)}


def _is_leave_year_end_keyword(value: str | None) -> bool:
    return bool(value and value.strip().lower() == "leave-year-end")


def _resolve_date(value: str | None, leave_year: dict[str, Any], *, default_today: bool, local_date: str) -> str | None:
    if value is None:
        return local_date if default_today else None
    if _is_leave_year_end_keyword(value):
        leave_year_end = leave_year.get("leave_year_end")
        if not leave_year_end:
            raise ReadApiError("INVALID_DATE", "as_of", "Leave year is missing leave_year_end.")
        return _parse_iso_date(str(leave_year_end)).isoformat()
    if value.strip().lower() == "today":
        return local_date
    return _parse_iso_date(value).isoformat()


def _parse_date(value: Any, field: str, local_date: str) -> _date:
    if not isinstance(value, str):
        raise ReadApiError("INVALID_DATE", field, f"{field} must be an ISO date string.")
    if value.strip().lower() == "today":
        return _parse_iso_date(local_date)
    try:
        return _parse_iso_date(value)
    except ValueError:
        raise ReadApiError(
            "INVALID_DATE", field, f"Invalid date: {value}. Use YYYY-MM-DD, for example 2026-01-11, or today."
        ) from None


def _parental_stream_inputs(parental: dict[str, Any] | None) -> tuple[list[dict[str, Any]], dict[str, float]]:
    """The PPL window evidence and the derived-FMLA contribution map a
    movement stream needs, taken from the route's own parental report
    (H-8/ACCT-006: the stream itself never computes a parental report)."""
    if parental is None:
        return [], {}
    fmla = parental.get("fmla") or {}
    derived: dict[str, float] = {}
    for contribution in fmla.get("contributions", []) or []:
        if not contribution.get("derived"):
            continue
        day = str(contribution.get("date", ""))
        derived[day] = derived.get(day, 0.0) + float(contribution.get("hours", 0.0) or 0.0)
    return parental.get("ppl_windows") or [], derived


def _credit_cap_warning_rows(leave_year: dict[str, Any], *, horizon: str | None) -> list[dict[str, Any]]:
    """The credit carry-cap warnings for one read horizon (D2).

    Pure: the resolved snapshot is only read. The warnings carry structured
    fields (dates, raw hours, cap) alongside the plain-language message.
    """
    from .ledger import credit_cap_warnings

    if horizon is None:
        return []
    return credit_cap_warnings(leave_year, horizon=horizon)


def _scheduled_scenario(leave_year: dict[str, Any], as_of: str, *, local_date: str) -> dict[str, Any]:
    """The scheduled year-end scenario for one resolved year (D4/ACCT-005).

    One named leave-year-end horizon and one injected local day. Balances
    include every effective scheduled ordinary transaction through the
    inclusive close (denied, cancelled and void rows stay ineffective) plus
    the accrued hours, and the accrual/expiration/cap rules apply for that
    horizon. Projected risk turns into a recorded loss once the read day
    moves past the close; the hours are the same, the label is not.
    Pure: only the resolved snapshot copy is read.
    """
    horizon_raw = leave_year.get("leave_year_end")
    if not horizon_raw:
        raise ReadApiError("INVALID_DATE", "as_of", "Leave year is missing leave_year_end.")
    horizon = _parse_iso_date(str(horizon_raw)).isoformat()
    # Sparse stores: synthesize the missing automatic accruals through the
    # cutoff in memory (idempotent on seeded stores); the projection below
    # adds the accruals between the cutoff and the close.
    ensure_automatic_accruals(leave_year, as_of)
    balances = calculate_balances(
        leave_year,
        until_date=as_of,
        include_projected=True,
        project_until=horizon,
        include_scheduled=True,
        today=local_date,
    )
    config = getattr(leave_year, "config", leave_year.get("snapshot_rules"))
    use_or_lose: dict[str, Any] = dict(calculate_use_or_lose(leave_year, balances, config))
    use_or_lose["loss_state"] = "recorded_loss" if as_of > horizon else "projected_risk"
    parental = _parental_payload(leave_year, horizon, local_date=local_date)
    return {
        "scenario": "scheduled_year_end",
        "project_to": horizon,
        "balances": dict(sorted(balances.items())),
        "use_or_lose": use_or_lose,
        "parental": parental,
        "warnings": [
            *getattr(leave_year, "warnings", []),
            *((parental or {}).get("warnings", [])),
            *_credit_cap_warning_rows(leave_year, horizon=horizon),
        ],
    }


def dated_balance(
    files: Mapping[str, Any],
    request: Mapping[str, Any],
    *,
    local_date: str,
    snapshot: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Return category balances through a cutoff, matching the CLI JSON."""
    as_of_raw = request.get("as_of")
    project_to_raw = request.get("project_to")
    use_or_lose_flag = bool(request.get("use_or_lose"))
    project_flag = bool(request.get("project"))

    if snapshot is None:
        year = request.get("year")
        if year is not None and (not isinstance(year, int) or isinstance(year, bool)):
            raise ReadApiError("INVALID_REQUEST", "year", "year must be an integer.")
        if year is None:
            target = local_date if as_of_raw is None or _is_leave_year_end_keyword(as_of_raw) else as_of_raw
            year = _find_year(files, _parse_date(target, "as_of", local_date))
        leave_year = _snapshot(files, year, today=local_date)
    else:
        leave_year = snapshot
        year = request.get("year") if isinstance(request.get("year"), int) else leave_year.get("leave_year")

    as_of = _resolve_date(as_of_raw, leave_year, default_today=True, local_date=local_date)
    project_to = _resolve_date(project_to_raw, leave_year, default_today=False, local_date=local_date)
    accrual_through = as_of
    assert accrual_through is not None
    assert as_of is not None
    added_accruals = ensure_automatic_accruals(leave_year, accrual_through)

    include_projected = project_flag or use_or_lose_flag or project_to is not None
    scenario: str | None = None
    projection_label: str | None = None
    warning_horizon: str | None = None
    if use_or_lose_flag:
        # D4/ACCT-005: --use-or-lose is the scheduled year-end forecast and
        # its horizon is the real leave-year end, never an arbitrary target.
        horizon_raw = leave_year.get("leave_year_end")
        if not horizon_raw:
            raise ReadApiError("INVALID_DATE", "as_of", "Leave year is missing leave_year_end.")
        horizon = _parse_iso_date(str(horizon_raw)).isoformat()
        if project_to is not None and project_to != horizon:
            raise ReadApiError(
                "YEAR_END_HORIZON_MISMATCH",
                "project_to",
                f"--use-or-lose is the scheduled year-end forecast and always projects to the "
                f"real leave-year end ({horizon}). To project to a different date, run "
                f"'balance --project' or 'balance --project-to' without "
                f"--use-or-lose; the 'use-or-lose' command is the year-end forecast.",
            )
        scheduled = _scheduled_scenario(leave_year, as_of, local_date=local_date)
        balances = scheduled["balances"]
        use_or_lose_data = scheduled["use_or_lose"]
        parental = scheduled["parental"]
        projection_label = horizon
        warning_horizon = horizon
        scenario = "scheduled_year_end"
    else:
        # The accrual-only mode: accruals and expiry/PPL windows progress to
        # the resolved horizon, while future ordinary use (including future
        # PPL/FMLA use) stays frozen at the as-of cutoff.
        balances = calculate_balances(
            leave_year,
            until_date=as_of,
            include_projected=include_projected,
            project_until=project_to,
            today=local_date,
        )
        projection_label = str(project_to or leave_year.get("leave_year_end") or "year end")
        use_or_lose_data = None
        parental = _parental_payload(
            leave_year,
            (project_to or leave_year.get("leave_year_end")) if include_projected else as_of,
            local_date=local_date,
            freeze_use_at=as_of if include_projected else None,
        )
        warning_horizon = project_to or (leave_year.get("leave_year_end") if include_projected else as_of)
        if include_projected:
            scenario = "accrual_only"

    result = {
        "warnings": [
            *getattr(leave_year, "warnings", []),
            *((parental or {}).get("warnings", [])),
            *_credit_cap_warning_rows(leave_year, horizon=warning_horizon),
        ],
        "parental": parental,
        "year": year,
        "as_of": as_of,
        "projected": include_projected,
        "project_to": projection_label if include_projected else None,
        "balances": dict(sorted(balances.items())),
        "automatic_accruals_posted": added_accruals,
        "automatic_accruals_posted_through": accrual_through,
        "use_or_lose": use_or_lose_data,
    }
    if scenario is not None:
        result["scenario"] = scenario
    return result


def scheduled_year_end(
    files: Mapping[str, Any],
    request: Mapping[str, Any],
    *,
    local_date: str,
    snapshot: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """The scheduled year-end forecast (D4/ACCT-005).

    One resolved private year snapshot, one named leave-year-end horizon and
    one injected local day. The phone ``yearEndBalance`` bridge operation and
    the month payload's ``scheduled_year_end`` key both return this exact
    shape: ``{scenario, project_to, balances, use_or_lose, parental,
    warnings}``. The as-of only chooses the cutoff; the horizon is always the
    real leave-year end.
    """
    if snapshot is None:
        year = request.get("year")
        if year is not None and (not isinstance(year, int) or isinstance(year, bool)):
            raise ReadApiError("INVALID_REQUEST", "year", "year must be an integer.")
        if year is None:
            target = (
                local_date
                if request.get("as_of") is None or _is_leave_year_end_keyword(request.get("as_of"))
                else request.get("as_of")
            )
            year = _find_year(files, _parse_date(target, "as_of", local_date))
        leave_year = _snapshot(files, year, today=local_date)
    else:
        leave_year = snapshot
    as_of = _resolve_date(request.get("as_of"), leave_year, default_today=True, local_date=local_date)
    assert as_of is not None
    return _scheduled_scenario(leave_year, as_of, local_date=local_date)


def pay_period(
    files: Mapping[str, Any],
    request: Mapping[str, Any],
    *,
    local_date: str,
    snapshot: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Return one pay period's activity and ending balances, matching the CLI JSON."""
    date_value = _parse_date(request.get("date"), "date", local_date).isoformat()
    if snapshot is None:
        year = request.get("year")
        if year is None:
            year = _find_year(files, _date.fromisoformat(date_value))
        leave_year = _snapshot(files, year, today=local_date)
    else:
        leave_year = snapshot
        year = request.get("year") if isinstance(request.get("year"), int) else leave_year.get("leave_year")

    pay_period_data = calculate_pay_period_activity(leave_year, date_value)["pay_period"]
    accrual_through = pay_period_data.get("accrual_date") or pay_period_data.get("end_date")
    added_accruals = ensure_automatic_accruals(leave_year, accrual_through)
    # H-8/ACCT-006: the route's ONE parental report (the required parental
    # payload at the period end) also supplies the stream's PPL window
    # evidence and derived-FMLA contributions; the stream itself then runs
    # exactly one expiration synchronization.
    parental_payload = _parental_payload(leave_year, pay_period_data["end_date"], local_date=local_date)
    ppl_windows, ppl_derived_fmla = _parental_stream_inputs(parental_payload)
    from .ledger import resolve_accounting_activity

    movement_activity = resolve_accounting_activity(
        leave_year,
        horizon=_date.fromisoformat(pay_period_data["end_date"]),
        today=_date.fromisoformat(local_date),
        ppl_windows=ppl_windows,
        ppl_derived_fmla=ppl_derived_fmla,
    )
    activity = calculate_pay_period_activity(leave_year, date_value, activity=movement_activity)
    pay_period_data = activity["pay_period"]
    # H-8/ACCT-006: the ending balances come from the same replay's walk
    # (never a second balance pass). FMLA alone is owned by the parental
    # report, computed once at the same period-end boundary.
    ending_balances = dict(activity.get("closing_balances") or {})
    if parental_payload is not None:
        ending_balances["fmla"] = (parental_payload.get("fmla") or {}).get("balance")
        # The parental report owns PPL/FMLA capacity: an unknown capacity
        # stays unknown (null), never a zero.
        ending_balances["ppl"] = parental_payload.get("ppl_available_hours")
    else:
        ending_balances["fmla"] = 0.0
    ending_balances = {category: ending_balances.get(category, 0.0) for category in sorted(ending_balances)}
    daily_activity_rows: list[dict[str, Any]] | None = None
    if bool(request.get("daily")):
        daily_activity_rows = []
        current = _date.fromisoformat(pay_period_data["start_date"])
        end = _date.fromisoformat(pay_period_data["end_date"])
        while current <= end:
            day = current.isoformat()
            day_calculation = calculate_daily_activity(leave_year, day, activity=movement_activity)
            daily_activity_rows.append({"date": day, **day_calculation})
            current += _timedelta(days=1)

    activity_output = dict(activity)
    activity_output["pay_period"] = normalize_pay_period(activity["pay_period"])
    # The period opening is a balance fact, surfaced beside ``ending_balances``,
    # not inside the activity object.
    period_opening = activity_output.pop("opening_balances", None)
    activity_output.pop("closing_balances", None)
    period_end = pay_period_data.get("end_date")
    return {
        "warnings": [
            *getattr(leave_year, "warnings", []),
            *_credit_cap_warning_rows(leave_year, horizon=period_end),
        ],
        "year": year,
        "date": date_value,
        "pay_period": normalize_pay_period(pay_period_data),
        "activity": activity_output,
        "daily_activity": daily_activity_rows,
        "ending_balances": dict(sorted(ending_balances.items())),
        # H-8/ACCT-006: the period's opening balances come from the same
        # replay as the movements (never a second raw pass).
        "opening_balances": period_opening,
        "parental": parental_payload,
        "physical_absence_hours": _physical_absence_hours(
            leave_year, pay_period_data["start_date"], pay_period_data["end_date"]
        ),
        "automatic_accruals_posted": added_accruals,
        "automatic_accruals_posted_through": accrual_through,
    }


def day_activity(
    files: Mapping[str, Any],
    request: Mapping[str, Any],
    *,
    local_date: str,
    snapshot: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Return one date's activity, matching the CLI JSON."""
    date_value = _parse_date(request.get("date"), "date", local_date).isoformat()
    if snapshot is None:
        year = request.get("year")
        if year is None:
            year = _find_year(files, _date.fromisoformat(date_value))
        leave_year = _snapshot(files, year, today=local_date)
    else:
        leave_year = snapshot
        year = request.get("year") if isinstance(request.get("year"), int) else leave_year.get("leave_year")

    activity = calculate_daily_activity(leave_year, date_value)
    # H-8/ACCT-006: the route's ONE parental report supplies the stream's
    # PPL window evidence and derived-FMLA contributions; the stream itself
    # runs exactly one expiration synchronization. The horizon is the day
    # itself, so a generated disposition lands on the first ineligible day
    # and dated rows explain the balance change with zero physical absence.
    parental_payload = _parental_payload(leave_year, date_value, local_date=local_date)
    ppl_windows, ppl_derived_fmla = _parental_stream_inputs(parental_payload)
    from .ledger import resolve_accounting_activity

    movement_activity = resolve_accounting_activity(
        leave_year,
        horizon=_date.fromisoformat(date_value),
        today=_date.fromisoformat(local_date),
        ppl_windows=ppl_windows,
        ppl_derived_fmla=ppl_derived_fmla,
    )
    activity = calculate_daily_activity(leave_year, date_value, activity=movement_activity)
    has_activity = any(activity.values())
    return {
        "year": year,
        "date": date_value,
        "activity": activity,
        "has_activity": bool(has_activity),
        "physical_absence_hours": _physical_absence_hours(leave_year, date_value, date_value) if has_activity else 0.0,
        "parental": parental_payload,
    }


def month_view(
    files: Mapping[str, Any],
    request: Mapping[str, Any],
    *,
    local_date: str,
    snapshot: dict[str, Any] | None = None,
    holidays: dict[str, str] | None = None,
) -> dict[str, Any]:
    """Return a frozen month view, matching the CLI JSON."""
    year = request.get("year")
    month = request.get("month")
    if not isinstance(year, int) or isinstance(year, bool):
        raise ReadApiError("INVALID_REQUEST", "year", "year must be an integer.")
    if not isinstance(month, int) or isinstance(month, bool):
        raise ReadApiError("INVALID_REQUEST", "month", "month must be an integer.")
    calendar_year_value: Any = request.get("calendar_year")
    display_year = calendar_year_value if isinstance(calendar_year_value, int) else year
    month_start, month_end, calendar_start, calendar_end = _month_bounds(display_year, month)

    if snapshot is None:
        leave_year = _snapshot(files, year, today=local_date)
    else:
        leave_year = snapshot

    added_accruals = ensure_automatic_accruals(leave_year, calendar_end.isoformat())
    if holidays is None:
        holiday_names = _names_from_rows(_holiday_rows_from_files(files))
    else:
        holiday_names = holidays
    transactions = _transactions_by_date(leave_year, calendar_start, calendar_end)
    # H-8/ACCT-006: one movement replay for the whole-report horizon (the
    # leave-year end); each pay-period row slices it instead of recomputing.
    # The route's own scheduled-scenario parental report (the same
    # leave-year-end horizon) supplies the stream's PPL window evidence and
    # derived-FMLA contributions, so the stream runs exactly one expiration
    # synchronization. A ledger without a parseable leave-year end keeps the
    # legacy rows (policy errors still surface, exactly as the period reads
    # do).
    from .ledger import resolve_accounting_activity

    movement_activity = None
    scheduled_year_end: dict[str, Any] | None = None
    try:
        horizon_end = _parse_iso_date(str(leave_year.get("leave_year_end")))
    except ValueError:
        horizon_end = None
    if horizon_end is not None:
        # The route's scheduled year-end scenario (its own leave-year-end
        # parental report) is computed once and reused for both the payload
        # key and the stream's PPL inputs.
        scheduled_year_end = _scheduled_scenario(leave_year, local_date, local_date=local_date)
        ppl_windows, ppl_derived_fmla = _parental_stream_inputs(scheduled_year_end.get("parental"))
        movement_activity = resolve_accounting_activity(
            leave_year,
            horizon=horizon_end,
            today=_date.fromisoformat(local_date),
            ppl_windows=ppl_windows,
            ppl_derived_fmla=ppl_derived_fmla,
        )
    pay_period_rows = _pay_periods_for_range(
        leave_year, calendar_start, calendar_end, month_start, month_end, activity=movement_activity
    )
    # H-8: an unknown PPL capacity stays unknown in the period rows too
    # (never a zero) - the route's own parental report decides.
    if scheduled_year_end is not None:
        scheduled_parental = scheduled_year_end.get("parental")
        if scheduled_parental is not None and scheduled_parental.get("ppl_available_hours") is None:
            for row in pay_period_rows:
                row["ending_balances"]["ppl"] = None
    pay_dates = sorted(
        date_key
        for date_key in _dates_from_pay_periods(pay_period_rows, "pay_date")
        if calendar_start <= _parse_iso_date(date_key) <= calendar_end
    )
    pay_period_end_dates = _dates_from_pay_periods(pay_period_rows, "end")
    today = local_date

    days = []
    current = calendar_start
    while current <= calendar_end:
        date_key = current.isoformat()
        entries = transactions.get(date_key, [])
        days.append(
            {
                "date": date_key,
                "in_display_month": month_start <= current <= month_end,
                "holiday_name": holiday_names.get(date_key),
                "is_today": date_key == today,
                "is_payday": date_key in pay_dates,
                "is_pay_period_end": date_key in pay_period_end_dates,
                "entries": entries,
                "display_lines": [_display_line(entry) for entry in entries],
            }
        )
        current += _timedelta(days=1)

    today_balance = calculate_balances(leave_year, until_date=today, today=today)
    projected_balances = calculate_balances(
        leave_year,
        until_date=today,
        include_projected=True,
        project_until=leave_year.get("leave_year_end"),
        today=today,
    )
    config = getattr(leave_year, "config", leave_year.get("snapshot_rules"))
    use_or_lose = calculate_use_or_lose(leave_year, projected_balances, config)
    credit_cap_warning_rows = _credit_cap_warning_rows(leave_year, horizon=today)
    if scheduled_year_end is None:
        scheduled_year_end = _scheduled_scenario(leave_year, today, local_date=today)

    return {
        "year": display_year,
        "month": month,
        "today": today,
        "month_start": month_start.isoformat(),
        "month_end": month_end.isoformat(),
        "calendar_start": calendar_start.isoformat(),
        "calendar_end": calendar_end.isoformat(),
        "days": days,
        "pay_periods": pay_period_rows,
        "pay_dates": pay_dates,
        "pay_period_end_dates": sorted(pay_period_end_dates),
        "warnings": [*getattr(leave_year, "warnings", []), *credit_cap_warning_rows],
        "parental": _parental_payload(leave_year, local_date=local_date),
        "balance_as_of_today": {
            "parental": _parental_payload(leave_year, local_date=local_date),
            "warnings": [*getattr(leave_year, "warnings", []), *credit_cap_warning_rows],
            "as_of": today,
            "balances": dict(sorted(today_balance.items())),
        },
        "projected_balance": {
            "parental": _parental_payload(
                leave_year, leave_year.get("leave_year_end"), local_date=local_date, freeze_use_at=today
            ),
            "project_to": leave_year.get("leave_year_end"),
            "balances": dict(sorted(projected_balances.items())),
            "use_or_lose": use_or_lose,
        },
        # D4/ACCT-005: the scheduled year-end scenario sits beside the
        # accrual-only alias above. ``projected_balance`` keeps its existing
        # values (accruals projected, ordinary activity held at today);
        # ``scheduled_year_end`` charges the scheduled rows through the
        # inclusive close.
        "scheduled_year_end": scheduled_year_end,
        "automatic_accruals_posted": added_accruals,
        "automatic_accruals_posted_through": calendar_end.isoformat(),
    }


def history(files: Mapping[str, Any], request: Mapping[str, Any], *, local_date: str) -> dict[str, Any]:
    """Every entry in an inclusive date range, in initial date/ID order.

    Rows span adjacent leave years. System-generated activity (accruals,
    carryover, expirations, forced balances) carries a ``kind`` label so the
    UI can link it to its origin instead of offering ordinary editing.
    """
    start = _parse_date(request.get("start"), "start", local_date)
    end = _parse_date(request.get("end"), "end", local_date)
    if start > end:
        raise ReadApiError("INVALID_RANGE", "range", "The start date must not be after the end date.")
    rows: list[dict[str, Any]] = []
    for name in sorted(files):
        if not name.startswith("leave_years/") or not name.endswith(".json"):
            continue
        ledger = files[name]
        if not isinstance(ledger, Mapping):
            continue
        for tx in ledger.get("transactions", []) or []:
            if not isinstance(tx, Mapping):
                continue
            try:
                day = _parse_date(tx.get("date"), "date", local_date)
            except ReadApiError:
                continue
            if not (start <= day <= end):
                continue
            source = tx.get("source")
            rows.append(
                {
                    "year": ledger.get("leave_year"),
                    "id": tx.get("id"),
                    "date": tx.get("date"),
                    "category": tx.get("category"),
                    "direction": tx.get("direction"),
                    "hours": tx.get("hours"),
                    "status": tx.get("status"),
                    "source": source,
                    "description": tx.get("description"),
                    "kind": (
                        "system"
                        if tx.get("carryover_generated") is True
                        or source in {"auto_accrual", "forced-balance", "expiration-engine", "expiration-rollover"}
                        else "ordinary"
                    ),
                    # Correction/deletion eligibility follows the shared
                    # day-row rule (protected sources, carryover provenance,
                    # and effective/void handling) so the UI refuses
                    # ineligible targets without an id-bearing message.
                    "effective": is_effective_day_row(tx),
                    "editable": is_editable_day_row(
                        tx, protected_sources={"auto_accrual", "forced-balance", "expiration-engine"}
                    ),
                }
            )
    rows.sort(key=lambda row: (str(row["date"]), str(row["id"])))
    return {"start": start.isoformat(), "end": end.isoformat(), "rows": rows}


def balance_series(files: Mapping[str, Any], request: Mapping[str, Any], *, local_date: str) -> dict[str, Any]:
    """The balance-over-time chart data: the period-end balances per category."""
    year = request.get("year")
    if not isinstance(year, int):
        year = _find_year(files, _parse_date(local_date, "local_date", local_date))
    ledger = _load_year(files, year)
    category = request.get("category")
    if not isinstance(category, str):
        raise ReadApiError("INVALID_REQUEST", "category", "category must be a string.")
    from .ledger import calculate_balances

    points = []
    for period in ledger.get("pay_periods", []):
        end = _parse_date(period.get("end_date"), "end_date", local_date)
        balances = calculate_balances(ledger, until_date=end.isoformat())
        points.append(
            {
                "date": end.isoformat(),
                "hours": float(balances.get(category, 0.0)),
            }
        )
    return {"year": year, "category": category, "points": points}


def cumulative_usage(files: Mapping[str, Any], request: Mapping[str, Any], *, local_date: str) -> dict[str, Any]:
    """The cumulative used-hours series for the selected categories (T-REP-CUM-01)."""
    year = request.get("year")
    if not isinstance(year, int):
        year = _find_year(files, _parse_date(local_date, "local_date", local_date))
    ledger = _load_year(files, year)
    categories_raw = request.get("categories")
    categories = (
        [str(item) for item in categories_raw] if isinstance(categories_raw, (list, tuple)) else [str(categories_raw)]
    )
    start = _parse_date(ledger.get("leave_year_start"), "leave_year_start", local_date)
    end = _parse_date(ledger.get("leave_year_end"), "leave_year_end", local_date)
    rows = []
    from .transaction_effects import transaction_is_effective

    for row in ledger.get("transactions", []) or []:
        if not isinstance(row, Mapping):
            continue
        if not transaction_is_effective(row):
            continue
        if row.get("direction") != "used" or row.get("category") not in categories:
            continue
        try:
            day = _parse_date(row.get("date"), "date", local_date)
        except ReadApiError:
            continue
        if start <= day <= end:
            rows.append(
                (
                    day.isoformat(),
                    str(row.get("category", "")),
                    float(row.get("hours", 0.0) or 0.0),
                    str(row.get("id", "")),
                )
            )
    rows.sort()
    points = []
    running = 0.0
    for day_text, category, hours, tx_id in rows:
        running += hours
        points.append({"date": day_text, "hours": running, "category": category, "id": tx_id})
    return {"year": year, "categories": categories, "points": points}


def _month_closing_balances(
    replay_balances: Mapping[str, float], parental: Mapping[str, Any] | None
) -> dict[str, float]:
    """Encode available balances at one boundary in the numeric-only Month DTO."""
    closing = dict(replay_balances)
    closing["fmla"] = 0.0
    if parental is not None:
        # Unknown parental capacity is null in the canonical parental report.
        # Zero here is the legacy Month wire placeholder, not an eligibility ruling.
        closing["fmla"] = float(parental["fmla"]["remaining_hours"] or 0.0)
        closing["ppl"] = float(parental["ppl_available_hours"] or 0.0)
    return dict(sorted(closing.items()))


def month_report(files: Mapping[str, Any], request: Mapping[str, Any], *, local_date: str) -> dict[str, Any]:
    """Project the phone's Month table from one replay of the selected leave year."""
    from .categories import CATEGORY_POLICIES
    from .ledger import resolve_accounting_activity

    year = request.get("year")
    if not isinstance(year, int):
        year = _find_year(files, _parse_date(local_date, "local_date", local_date))
    month = request.get("month")
    if not isinstance(month, int):
        raise ReadApiError("INVALID_REQUEST", "month", "month must be an integer 1..12.")
    if not 1 <= month <= 12:
        raise ReadApiError("INVALID_REQUEST", "month", "month must be an integer 1..12.")
    today = _parse_date(local_date, "local_date", local_date)
    ledger = _snapshot(files, year, today=local_date)

    selected = []
    for period in ledger.get("pay_periods", []):
        start = _parse_date(period.get("start_date"), "start_date", local_date)
        end = _parse_date(period.get("end_date"), "end_date", local_date)
        if start.year == year and start.month == month:
            selected.append((period, start, end))

    horizon = max(today, max((end for _, _, end in selected), default=today))
    parental = _parental_payload(ledger, horizon.isoformat(), local_date=local_date)
    ppl_windows, derived_fmla = _parental_stream_inputs(parental)
    stream = resolve_accounting_activity(
        ledger, horizon=horizon, today=today, ppl_windows=ppl_windows, ppl_derived_fmla=derived_fmla
    )

    def close_at(boundary: _date, balances: Mapping[str, float]) -> dict[str, float]:
        # Horizon evidence supplies dated movements. Parental capacity is a
        # separate fact and must be read at the boundary shown in each card.
        boundary_parental = parental
        if parental is not None and boundary != horizon:
            boundary_parental = _parental_payload(ledger, boundary.isoformat(), local_date=local_date)
        return _month_closing_balances(balances, boundary_parental)

    periods = []
    for period, start, end in selected:
        activity = calculate_pay_period_activity(ledger, start.isoformat(), activity=stream)
        closing = close_at(end, activity["closing_balances"])
        movements = activity["movements"]
        earned = {category: float(movements.get(category, {}).get("earned", 0.0)) for category in closing}
        used = {
            # Tracking categories are not bank movements. In particular the
            # canonical FMLA rollup already includes explicit and derived use.
            category: float(
                activity["used"].get(category, 0.0)
                if CATEGORY_POLICIES[category].mode == "usage_tracking"
                else movements.get(category, {}).get("used", 0.0)
            )
            for category in closing
        }
        periods.append(
            {
                "number": period.get("pay_period_number"),
                "start": start.isoformat(),
                "end": end.isoformat(),
                # Issue #154: compute the pay date instead of reading the
                # raw (usually absent) field, so stores without a stored
                # pay_date still show a real payday on the month report.
                "payday": pay_period_pay_date(period) or "",
                "earned": earned,
                "used": used,
                "close": closing,
            }
        )
    day = today.isoformat()
    today_balances = _movements_for_range(stream, day, day, include_rows=False)["closing_balances"]
    return {
        "year": year,
        "month": month,
        "periods": periods,
        "today": close_at(today, today_balances),
    }


def year_over_year(files: Mapping[str, Any], request: Mapping[str, Any], *, local_date: str) -> dict[str, Any]:
    """The year-over-year comparison for one day of year (T-REP-YOY-01)."""
    month = request.get("month")
    day = request.get("day")
    if not isinstance(month, int) or not isinstance(day, int):
        raise ReadApiError("INVALID_REQUEST", "month", "month and day must be integers.")
    if not 1 <= month <= 12:
        raise ReadApiError("INVALID_REQUEST", "month", "month must be an integer 1..12.")
    category = request.get("category")
    if not isinstance(category, str):
        category = "annual"
    import calendar as _calendar
    import datetime

    from .ledger import calculate_balances

    rows = []
    for key in sorted(files):
        match = _LEAVE_YEAR_FILE.match(str(key))
        if not match:
            continue
        year = int(match.group(1))
        ledger = _load_year(files, year)
        last_day = _calendar.monthrange(year, month)[1]
        day = min(day, last_day)
        if day < 1:
            day = 1
        when = datetime.date(year, month, day)
        balances = calculate_balances(ledger, until_date=when.isoformat())
        rows.append({"year": year, "date": when.isoformat(), "hours": float(balances.get(category, 0.0))})
    return {"month": month, "day": day, "category": category, "rows": rows}


def export_backup(files: Mapping[str, Any], request: Mapping[str, Any], *, local_date: str) -> dict[str, Any]:
    """The portable schema-v1 archive of the complete canonical store (I16).

    Pure: the active ledger is unchanged. The archive shape mirrors the
    desktop ``export-data`` envelope via ``build_archive``.
    """
    exported_at = request.get("exported_at")
    if not isinstance(exported_at, str) or not exported_at:
        exported_at = local_date
    source_label = request.get("source_label")
    if not isinstance(source_label, str) or not source_label:
        source_label = "android"
    from .import_storage import build_archive

    return build_archive(files, source_label=source_label, exported_at=exported_at)


def reports(files: Mapping[str, Any], request: Mapping[str, Any], *, local_date: str) -> dict[str, Any]:
    """The read-only report inputs: the summary, series and heatmap data (I13)."""

    year = request.get("year")
    if not isinstance(year, int):
        year = _find_year(files, _parse_date(local_date, "local_date", local_date))
    ledger = _load_year(files, year)
    start = _parse_date(ledger.get("leave_year_start"), "leave_year_start", local_date)
    end = _parse_date(ledger.get("leave_year_end"), "leave_year_end", local_date)

    transactions = [
        row
        for row in ledger.get("transactions", [])
        if isinstance(row, Mapping)
        and (row.get("status") in {None, "approved", "reconciled", "worked", "submitted", "certified"})
        and not row.get("void")
    ]
    rows = []
    for row in transactions:
        try:
            day = _parse_date(row.get("date"), "date", local_date)
        except ReadApiError:
            continue
        if start <= day <= end:
            rows.append(row)
    rows.sort(key=lambda r: (str(r.get("date")), str(r.get("id"))))

    categories: dict[str, dict[str, float]] = {}
    months: dict[str, dict[str, float]] = {}
    days: dict[str, dict[str, float]] = {}
    overtime = comp = credit = 0.0
    for row in rows:
        category = str(row.get("category", ""))
        direction = str(row.get("direction", ""))
        hours = float(row.get("hours", 0.0) or 0.0)
        bucket = categories.setdefault(category, {"earned": 0.0, "used": 0.0, "worked": 0.0})
        if direction in bucket:
            bucket[direction] += hours
        if direction == "worked" and category == "overtime":
            overtime += hours
        elif direction == "used" and category == "comp":
            comp += hours
        elif direction in {"earned", "used"} and category == "credit":
            credit += hours
        month_key = str(row.get("date"))[:7]
        m = months.setdefault(month_key, {"used": 0.0})
        if direction == "used":
            m["used"] += hours
        day_key = str(row.get("date"))
        d = days.setdefault(day_key, {"used": 0.0})
        if direction == "used":
            d["used"] += hours

    return {
        "year": year,
        "start": start.isoformat(),
        "end": end.isoformat(),
        "categories": {category: values for category, values in sorted(categories.items())},
        "months": {key: value for key, value in sorted(months.items())},
        "days": {key: value for key, value in sorted(days.items())},
        "totals": {
            "physical_absence_hours": sum(
                b["used"]
                for c, b in categories.items()
                if c in {"annual", "sick", "ppl", "admin", "military", "court", "excused", "lwop", "holiday", "flex"}
            ),
            "overtime_hours": overtime,
            "comp_hours": comp,
            "credit_hours": credit,
        },
        # CORE-001: the labeled Summary rows (the one shared calculation).
        # Legacy totals/categories/months/days above stay byte-compatible
        # for other consumers; readers that lack this key show Unavailable,
        # never a derived fallback with different semantics.
        "summary_rows": summary_rows(ledger, local_date=local_date),
        "warnings": [str(w.get("code", "")) for w in ledger.get("accounting_warnings", [])],
    }


def _parental_detail(year: int, report: dict[str, Any], leave_year: dict[str, Any]) -> dict[str, Any]:
    """Map the shared parental report onto the detail DTO (T-PARENT-01/02).

    The dated-balance route exposes the same report object, so this mapping
    can only rename/carry values, never recompute them.
    """
    windows = []
    for window in report.get("ppl_windows", []):
        windows.append(
            {
                "source_leave_year": window.get("source_leave_year"),
                "source_transaction_id": window.get("transaction_id") or window.get("source_transaction_id"),
                "earned_date": window.get("earned_date"),
                "earned_hours": window.get("earned_hours"),
                "scheduled_used_hours": window.get("scheduled_used_hours"),
                "remaining_hours": window.get("remaining_hours"),
                "available_hours": window.get("available_hours"),
                "recorded_used_hours": window.get("recorded_used_hours"),
                "last_eligible_usage_date": window.get("last_eligible_usage_date"),
                "expiration_effective_date": window.get("expiration_effective_date"),
                "expired_unused_hours": window.get("expired_unused_hours"),
            }
        )
    fmla = report.get("fmla", {})
    active_period = fmla.get("period")
    physical_absence_hours = None
    if active_period is not None:
        # PPL contributions tagged physical_absence inside the same active
        # FMLA window as derived_hours; explicit FMLA is tracking only and
        # never counted here.
        physical_absence_hours = sum(
            float(row["hours"])
            for row in fmla.get("contributions", [])
            if row.get("physical_absence") and row.get("period_start") == active_period.get("start_date")
        )
    return {
        "year": year,
        "as_of": report.get("as_of"),
        "ppl_available_hours": report.get("ppl_available_hours"),
        "ppl_usable_hours": report.get("ppl_usable_hours"),
        "windows": windows,
        "fmla": {
            "remaining_hours": fmla.get("remaining_hours"),
            "used_hours": fmla.get("used_hours"),
            "balance": fmla.get("balance"),
            "confirmed_balance": fmla.get("confirmed_balance"),
            "physical_absence_hours": physical_absence_hours,
            "derived_hours": fmla.get("ppl_derived_hours"),
            # The coverage slot reports the verified history status; it is
            # never assumed "complete".
            "coverage": fmla.get("history_status"),
            "history_status": fmla.get("history_status"),
            "history_complete_from": fmla.get("history_complete_from"),
            "schedule_status": fmla.get("schedule_status"),
            "confirmed_period": fmla.get("confirmed_period"),
            "contributions": fmla.get("contributions"),
            "scheduled_contributions": fmla.get("scheduled_contributions"),
        },
        "warnings": [*getattr(leave_year, "warnings", []), *report.get("warnings", [])],
    }


def _empty_parental_detail(year: int, as_of: str | None, leave_year: dict[str, Any]) -> dict[str, Any]:
    """The detail shape for a store with no parental events at all: every
    capacity is unknown (null), never a fabricated zero or a full grant."""
    return {
        "year": year,
        "as_of": as_of,
        "ppl_available_hours": None,
        "ppl_usable_hours": None,
        "windows": [],
        "fmla": {
            "remaining_hours": None,
            "used_hours": None,
            "balance": None,
            "confirmed_balance": None,
            "physical_absence_hours": None,
            "derived_hours": None,
            "coverage": None,
            "history_status": None,
            "history_complete_from": None,
            "schedule_status": None,
            "confirmed_period": None,
            "contributions": [],
            "scheduled_contributions": [],
        },
        "warnings": [*getattr(leave_year, "warnings", [])],
    }


def parental(files: Mapping[str, Any], request: Mapping[str, Any], *, local_date: str) -> dict[str, Any]:
    """The PPL windows and the FMLA summary (T-PARENT-01/02).

    This detail resolves the same linked-lineage snapshot and runs the same
    ``parental_report`` invocation as ``dated_balance``, so the two screens
    can never disagree. The injected local day drives confirmed-versus-
    provisional status; the selected ``as_of`` only chooses the cutoff.
    A missing linked source year raises the typed ``MISSING_SOURCE_YEAR``.
    """
    year = request.get("year")
    if year is not None and (not isinstance(year, int) or isinstance(year, bool)):
        raise ReadApiError("INVALID_REQUEST", "year", "year must be an integer.")
    if year is None:
        year = _find_year(files, _parse_date(local_date, "local_date", local_date))
    leave_year = _snapshot(files, year, today=local_date)
    as_of_raw = request.get("as_of")
    if as_of_raw is not None:
        _parse_date(as_of_raw, "as_of", local_date)  # Typed INVALID_DATE for bad input.
    as_of = _resolve_date(as_of_raw, leave_year, default_today=True, local_date=local_date)
    report = _parental_payload(leave_year, as_of, local_date=local_date)
    if report is None:
        return _empty_parental_detail(year, as_of, leave_year)
    return _parental_detail(year, report, leave_year)


def expirations(files: Mapping[str, Any], request: Mapping[str, Any], *, local_date: str) -> dict[str, Any]:
    """The expiring-leave lots with remaining hours and inclusive deadlines.

    H-8/ACCT-006 adds the disposition status/action, the first ineligible
    day, the availability figure, the original lot provenance and the
    reported totals; every pre-existing field is preserved.
    """
    from copy import deepcopy

    from .expirations import expiration_report, expiration_rules, leave_year_schedule_from_files

    year = request.get("year")
    if not isinstance(year, int):
        year = _find_year(files, _parse_date(local_date, "local_date", local_date))
    # Replay on a private copy: reads never leave derived rows or links on the
    # caller's ledger (repeated reads must not double-count or persist).
    ledger = deepcopy(_load_year(files, year))
    config = _config(files)
    as_of = request.get("as_of")
    as_of_date = _parse_date(as_of, "as_of", local_date) if as_of else None
    report = expiration_report(ledger, config, as_of=as_of_date, schedule=leave_year_schedule_from_files(files))
    rules = expiration_rules(config)
    rows = []
    for row in report.get("lots", []):
        rule = rules.get(str(row.get("category")), {})
        rows.append(
            {
                "year": year,
                "id": row.get("transaction_id"),
                "category": row.get("category"),
                "earned_date": row.get("earned_date"),
                "earned_hours": row.get("earned_hours"),
                "remaining_hours": row.get("remaining_hours"),
                "paid_out_hours": row.get("paid_out_hours"),
                "available_hours": row.get("available_hours"),
                "expiration_date": row.get("expiration_date"),
                "last_eligible_usage_date": row.get("last_eligible_usage_date"),
                "first_ineligible_day": row.get("expiration_effective_date"),
                "pay_periods_remaining": row.get("pay_periods_remaining"),
                "status": row.get("status"),
                "action": str(rule.get("expiration_action") or "warn"),
                "origin_leave_year": row.get("origin_leave_year"),
                "original_lot_id": row.get("origin_transaction_id"),
                "allow_extension": bool(
                    (config.get("rules", {}).get(row.get("category"), {}) or {}).get("allow_extension", False)
                ),
            }
        )
    return {
        "year": year,
        "rows": rows,
        "warnings": report.get("warnings", []),
        "totals": {
            "hours_expiring_within_pay_periods": report.get("hours_expiring_within_pay_periods"),
            "expired_or_forfeited_this_leave_year": report.get("expired_or_forfeited_this_leave_year"),
            "paid_out_this_leave_year": report.get("paid_out_this_leave_year"),
            "unavailable_residue_hours": report.get("unavailable_residue_hours"),
            "earliest_expiration_date": report.get("earliest_expiration_date"),
        },
    }


_OPERATIONS: dict[str, Callable[..., dict[str, Any]]] = {
    "dated_balance": dated_balance,
    "scheduled_year_end": scheduled_year_end,
    "pay_period": pay_period,
    "day_activity": day_activity,
    "month_view": month_view,
    "history": history,
    "expirations": expirations,
    "parental": parental,
    "reports": reports,
    "balance_series": balance_series,
    "cumulative_usage": cumulative_usage,
    "month_report": month_report,
    "year_over_year": year_over_year,
    "export_backup": export_backup,
}


def read(files: Mapping[str, Any], request: Mapping[str, Any], *, local_date: str) -> dict[str, Any]:
    """Dispatch one read operation and return the versioned result envelope."""
    if not isinstance(request, Mapping):
        raise ReadApiError("INVALID_REQUEST", "request", "request must be an object.")
    _parse_date(local_date, "local_date", local_date)
    operation: Any = request.get("operation")
    function = _OPERATIONS.get(operation) if isinstance(operation, str) else None
    if function is None:
        raise ReadApiError("UNKNOWN_OPERATION", "operation", f"Unsupported operation: {operation}.")
    return {"schema_version": SCHEMA_VERSION, "ok": True, "result": function(files, request, local_date=local_date)}
