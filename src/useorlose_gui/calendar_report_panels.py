"""Report-panel content preparation for the calendar window.

These functions compute the text and table cells for the pay-period
sidebar and the balance table from explicit payloads.  The window keeps
all Qt widget construction, layout, focus, refit and parent ownership;
it passes its formatting helpers (``_fmt``, ``_nonzero``, the category
labels and the balance date label) in rather than this module importing
``MainWindow`` or copying the rules (issue #223).
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Any, Callable

from useorlose.report_format import format_hours_compact

__all__ = ["_PAY_PERIOD_USED_NOTE", "balance_panel_content", "pay_period_panel_content"]

# The exact note the desktop month-view tables render once in the section
# footer (issue #214; owner-directed, 2026-12-26).
_PAY_PERIOD_USED_NOTE = (
    "Used shows leave you took or tracked. Other shows adjustments and hours "
    "that expired, were forfeited, were paid out, or became unavailable. "
    "Those losses do not count toward FMLA."
)


def _exact_hours(value: Any) -> Decimal:
    """The decimal reading of one stored hour quantity.

    Decimal inputs are preserved exactly; floats are read through ``str``
    so the shortest decimal representation decides display ties (the same
    rule the D4 formatter applies). Never ``Decimal(float)``: that would
    carry the binary approximation into the tie decision.
    """
    if isinstance(value, Decimal):
        return value
    return Decimal(str(value))


def _fmt_signed(value: Any) -> str:
    """Signed hour text for the Other column: D4 rounding from the exact
    unrounded value with the sign kept (reductions negative, increases
    positive); zero blank and never a negative zero."""
    try:
        number = _exact_hours(value)
    except (TypeError, ValueError, InvalidOperation):
        return ""
    if abs(number) < Decimal("0.000000001"):
        return ""
    return format_hours_compact(number)


def _pay_period_rows(
    period: dict[str, Any],
    fmt: Callable[[Any], str],
    category_labels: dict[str, tuple[str, str]],
) -> tuple[list[list[str]], list[str]]:
    """The month popup table rows for one period.

    With a movement breakdown the columns are Leave Category | Earned |
    Used | Other | Balance: Used counts only taken/tracked hours (including
    existing FMLA tracking rows) and Other is the signed adjustment minus
    the hours that expired, were forfeited, were paid out or became
    unavailable - the raw buckets subtracted in exact decimal arithmetic
    before display rounding, so an exact D4 tie can never drift; a category
    missing from the breakdown has zero movement (never the legacy
    gross-Used fallback). A breakdown is "supplied" whenever the
    ``movements`` key exists, even when its map is empty - only a response
    without the key keeps the legacy totals[category].used fallback, with
    no Other inferred. When every displayed Other cell would round to zero
    the whole Other column is dropped. A loss-only bank stays visible even
    when its closing balance is zero.
    """
    totals = period.get("totals") or {}
    balances = period.get("ending_balances") or {}
    movements = period.get("movements")
    has_breakdown = movements is not None
    movement_entries = movements or {}
    categories = sorted({*totals, *balances, *movement_entries})
    rows: list[list[str]] = []
    other_values: list[Decimal] = []
    for category in categories:
        entry = movement_entries.get(category) or {}
        category_totals = totals.get(category) or {}
        earned = fmt(category_totals.get("earned"))
        if has_breakdown:
            used = fmt(float(entry.get("used") or 0.0) if entry else 0.0)
            other_raw = (
                _exact_hours(entry.get("adjustment") or 0.0)
                - _exact_hours(entry.get("expired") or 0.0)
                - _exact_hours(entry.get("forfeited") or 0.0)
                - _exact_hours(entry.get("paid_out") or 0.0)
                - _exact_hours(entry.get("availability_only") or 0.0)
                if entry
                else Decimal(0)
            )
            other = _fmt_signed(other_raw)
        else:
            used = fmt(category_totals.get("used"))
            other_raw = Decimal(0)
            other = ""
        other_values.append(other_raw)
        balance = fmt(balances.get(category))
        # A row stays visible when it displays earned/used/balance text, or
        # when its Other cell would display a nonzero value (a sub-cent
        # Other that rounds to zero never keeps an otherwise-empty row).
        if not any((earned, used, balance)) and not (has_breakdown and abs(other_raw) >= Decimal("0.005")):
            continue
        label = category_labels.get(category, (category, category))[1]
        rows.append([label, earned, used, other, balance])
    # One shared decision across the table's rows: the Other column renders
    # only when some displayed Other cell would not round to zero (D4).
    show_other = any(abs(value) >= Decimal("0.005") for value in other_values)
    if show_other:
        headers = ["Leave Category", "Earned", "Used", "Other", "Balance"]
    else:
        headers = ["Leave Category", "Earned", "Used", "Balance"]
        rows = [[label, earned, used, balance] for label, earned, used, _other, balance in rows]
    return rows, headers


def pay_period_panel_content(
    periods: list[dict[str, Any]],
    *,
    fmt: Callable[[Any], str],
    category_labels: dict[str, tuple[str, str]],
) -> tuple[list[dict[str, Any]], str]:
    """Ordered title/Pay date/headers/rows for the pay-period sidebar.

    Returns the panel list (one per touching period, each holding its
    group title, Pay date label, table headers and rows) together with
    the footer note; with no panels the second value is the empty-month
    message instead.  Pay-date offset, carryover and snapshot refresh
    stay in the window.
    """
    panels: list[dict[str, Any]] = []
    for period in periods:
        title = f"PP {period.get('number') or ''}: {period.get('start') or ''} to {period.get('end') or ''}"
        pay_date = f"Pay date: {period.get('pay_date') or 'Not available'}"
        rows, headers = _pay_period_rows(period, fmt, category_labels)
        panels.append({"title": title, "pay_date": pay_date, "headers": headers, "rows": rows})
    if not panels:
        return panels, "No pay periods touch this month."
    return panels, _PAY_PERIOD_USED_NOTE


def balance_panel_content(
    snapshot: dict[str, Any] | None,
    balance_as_of: date,
    use_or_lose_json: dict[str, Any] | None,
    month_json: dict[str, Any] | None,
    *,
    fmt: Callable[[Any], str],
    nonzero: Callable[[Any], bool],
    category_labels: dict[str, tuple[str, str]],
    balance_date_label: Callable[..., str],
) -> tuple[str, list[list[str]]]:
    """The status/tooltip text and ordered balance cells for the panel.

    ``snapshot`` is the window's balance snapshot (None means
    unavailable); warning rows join into the message, the parental/PPL
    detail and the date fallback match the window's previous text, and
    each nonzero balance becomes one [category, value, use-or-lose]
    cell row in sorted category order.  The annual Use or Lose value
    comes from the snapshot forecast, then the window's forecast JSON,
    then the month projection - unchanged from the window's rules.
    """
    snapshot = snapshot or {}
    warnings = snapshot.get("warnings", [])
    message = "; ".join(f"{row['code']}: {row.get('message', '')}" for row in warnings)
    if not snapshot:
        message = f"Balances unavailable for {balance_date_label(balance_as_of)}."
    parental = snapshot.get("parental")
    if parental:
        fmla = parental["fmla"]
        period = fmla.get("period")
        message += (
            ("; " if message else "")
            + f"PPL available {fmt(parental['ppl_available_hours'])} h; usable with FMLA {fmt(parental['ppl_usable_hours']) or 'N/A'} h. FMLA used {fmt(fmla['used_hours'])} h, remaining {fmt(fmla['remaining_hours']) or 'N/A'} h"
        )
        if period:
            message += f" ({period['start_date']} through {period['last_eligible_usage_date']})"
            if period.get("provisional"):
                message += " [Provisional: scheduled or unresolved usage]"
        for row in parental.get("warnings", []):
            message += "; " + row["message"]
        for window in parental.get("ppl_windows", []):
            message += f"; PPL {window['earned_date']}: last use {window['last_eligible_usage_date']}, unavailable {window['expiration_effective_date']}; scheduled {fmt(window['scheduled_used_hours'])} h, expired unused {fmt(window['expired_unused_hours'])} h"
    balance = snapshot.get("balances") or {}
    forecast = snapshot.get("balance_year_forecast", use_or_lose_json) or {}
    use_or_lose = forecast.get("use_or_lose")
    if not isinstance(use_or_lose, dict):
        use_or_lose = {}
    if not use_or_lose and "balance_year_forecast" not in snapshot:
        use_or_lose = ((month_json or {}).get("projected_balance") or {}).get("use_or_lose") or {}
    rows: list[list[str]] = []
    for category, value in sorted(balance.items()):
        if not nonzero(value):
            continue
        lose = use_or_lose.get("use_or_lose") if category == "annual" else None
        rows.append([category_labels.get(category, ("", category))[1], fmt(value), fmt(lose)])
    return message, rows
