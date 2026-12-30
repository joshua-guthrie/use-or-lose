"""Model transactions and calculate balances and activity from a leave ledger.

This module owns domain calculations. Command modules handle user interaction
and persistence, while all balance-changing directions are interpreted through
``transaction_effects`` so CLI, GUI, reports, and analytics share one rule set.
"""

from __future__ import annotations

import re
from bisect import bisect_right
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from copy import deepcopy
from datetime import date, timedelta
from math import isfinite
from typing import TYPE_CHECKING, Any

from .categories import CATEGORY_POLICIES

if TYPE_CHECKING:
    from .transaction_model import Transaction
from .transaction_effects import (
    TRANSACTION_DIRECTIONS as EFFECT_DIRECTIONS,
)
from .transaction_effects import (
    TRANSACTION_STATUSES as EFFECT_STATUSES,
)
from .transaction_effects import (
    BalanceEffect,
    direction_effect,
    signed_balance_effect,
    transaction_is_effective,
)

TRANSACTION_CATEGORIES = list(CATEGORY_POLICIES)

TRANSACTION_DIRECTIONS = list(EFFECT_DIRECTIONS)
TRANSACTION_STATUSES = list(EFFECT_STATUSES)


def __getattr__(name: str):
    if name == "Transaction":
        from .transaction_model import Transaction

        return Transaction
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


def generate_transaction_id(date_str: str, existing_ids: list[str]) -> str:
    """Return the first unused one-based transaction ID for a calendar date."""
    base = date_str.replace("-", "")
    sequence = 1
    used = {transaction_id.split("-")[-1] for transaction_id in existing_ids if transaction_id.startswith(base)}
    while f"{sequence:03d}" in used:
        sequence += 1
    return f"{base}-{sequence:03d}"


def normalize_direction(
    earned: float | None,
    used: float | None,
    worked: float | None,
    adjusted: float | None,
) -> tuple[str, float]:
    """Resolve exactly one CLI direction option into its name and hours."""
    values = {
        "earned": earned,
        "used": used,
        "worked": worked,
        "adjusted": adjusted,
    }
    provided = {k: v for k, v in values.items() if v is not None}
    if len(provided) != 1:
        raise ValueError("Exactly one of --earned, --used, --worked, or --adjusted must be provided")
    direction, hours = next(iter(provided.items()))
    return direction, hours


def create_transaction(
    date: str,
    category: str,
    direction: str,
    hours: float,
    description: str = "",
    status: str = "planned",
    source: str = "manual",
    existing_ids: list[str] = None,
    *,
    write_timestamp: str | None = None,
) -> Transaction:
    """Create a validated transaction with a date-based unique identifier."""
    from .pure_models import FieldValidationError
    from .transaction_model import Transaction

    existing_ids = existing_ids or []
    transaction_id = generate_transaction_id(date, existing_ids)
    try:
        return Transaction(
            id=transaction_id,
            date=date,
            category=category,
            direction=direction,
            hours=hours,
            description=description,
            status=status,
            source=source,
            **({} if write_timestamp is None else {"created_at": write_timestamp, "updated_at": write_timestamp}),
        )
    except FieldValidationError as exc:
        # Reproduce the previous pydantic reformatting exactly: field-level
        # failures carry a "<field>: " prefix; model-level failures don't.
        raise ValueError(f"{exc.field}: {exc.message}") from exc


def _parse_iso_date(date_str: str) -> date:
    normalized = _normalize_iso_date(date_str)
    try:
        return date.fromisoformat(normalized)
    except Exception as exc:
        raise ValueError(f"Invalid date: {date_str}. Use YYYY-MM-DD, for example 2026-01-11.") from exc


def _normalize_iso_date(date_str: str) -> str:
    match = re.fullmatch(r"(\d{4})-(\d{1,2})-(\d{1,2})", date_str)
    if not match:
        return date_str
    year, month, day = match.groups()
    return f"{year}-{int(month):02d}-{int(day):02d}"


def calculate_balances(
    leave_year: dict[str, Any],
    until_date: str | None = None,
    include_projected: bool = False,
    project_until: str | None = None,
    *,
    credit_config: dict[str, Any] | None = None,
    apply_credit_cap: bool | None = None,
    include_scheduled: bool = False,
    today: str | None = None,
) -> dict[str, float]:
    """Calculate category balances through a cutoff and optional projection.

    Projected automatic accruals already present in the ledger are counted once;
    missing future accruals are synthesized only for the calculation. The
    standard-schedule read-side correction (D1) counts a covered year's
    generated flat-six final placeholder as ten hours without touching the
    stored ledger.

    One resolved horizon (D4/ACCT-005): when projection is on, accrual,
    expiration/PPL and cap rules progress to ``project_until`` — or to the
    stored leave-year end when the target is left out — instead of stopping
    at the cutoff. The accrual-only alias keeps ordinary transactions frozen
    at the cutoff; ``include_scheduled`` additionally counts every effective
    ordinary row after the cutoff through the inclusive horizon (denied,
    cancelled and void rows never count), which is the scheduled year-end
    scenario. ``today`` is the injected local day for parental confirmed-vs-
    planned evidence; callers pass their explicit clock, and omitting it
    keeps the previous wall-clock behavior.

    The credit-hours carry cap (D2) is a read-side replay: the credit balance
    through a pay period's last day is still uncapped, and the synthetic
    reduction lands on the next day's opening. ``apply_credit_cap`` defaults
    to on when the ledger carries a credit policy context; callers that own
    an opt-in assumption (planning) pass it explicitly. ``credit_config``
    supplies the policy for plain (unresolved) ledgers without changing any
    other calculation.
    """
    config = _config_from_ledger(leave_year)
    expiration_state = None
    if hasattr(leave_year, "config") or "snapshot_rules" in leave_year:
        from .expirations import synchronize_expirations

        leave_year = deepcopy(leave_year)
        # One resolved horizon: a projection progresses expiry/PPL windows to
        # project_until — or to the leave-year end when the target is left
        # out — while an unprojected read uses its cutoff.
        if include_projected:
            calculation_date = project_until or leave_year.get("leave_year_end") or until_date
        else:
            calculation_date = until_date
        expiration_state = synchronize_expirations(
            leave_year,
            getattr(leave_year, "config", leave_year.get("snapshot_rules")),
            as_of=_parse_iso_date(calculation_date) if calculation_date else date.today(),
        )
    totals: dict[str, float] = {category: 0.0 for category in TRANSACTION_CATEGORIES}
    starting_balances = leave_year.get("starting_balances", {})
    if float(starting_balances.get("fmla", 0)):
        raise ValueError("FMLA_USAGE_ONLY: FMLA cannot have an opening credit")
    if float(starting_balances.get("ppl", 0)):
        raise ValueError("INVALID_PARENTAL_OPENING: record a dated PPL earned entitlement")
    for category, amount in starting_balances.items():
        totals[category] = float(amount)

    cutoff = _parse_iso_date(until_date) if until_date is not None else None
    projection_end = None
    if include_projected:
        if project_until is not None:
            projection_end = _parse_iso_date(project_until)
        else:
            projection_end = _parse_iso_date(leave_year.get("leave_year_end", ""))

    transaction_cutoff = cutoff
    if transaction_cutoff is None and include_projected:
        transaction_cutoff = projection_end

    # Read-side correction only: a covered standard year's generated flat-six
    # final placeholder counts as the single ten-hour credit. The row itself
    # (here or in a resolved copy) keeps its posting date; stored bytes never
    # change through a balance calculation.
    placeholder = _read_final_placeholder(leave_year, config)
    placeholder_id = placeholder.get("id") if placeholder is not None else None

    for transaction in leave_year.get("transactions", []):
        if not transaction_is_effective(transaction):
            continue
        # Metadata is authoritative when present; old rollover files also
        # contain mirrored opening rows. Rows alone remain supported.
        if transaction.get("direction") == "starting_balance" and transaction.get("category") in starting_balances:
            continue
        tx_date = _parse_iso_date(transaction.get("date", ""))
        if transaction_cutoff is not None and tx_date > transaction_cutoff:
            is_projectable_accrual = (
                include_projected
                and cutoff is not None
                and projection_end is not None
                and transaction.get("source") == "auto_accrual"
                and tx_date <= projection_end
            )
            # The scheduled scenario (D4/ACCT-005) also counts effective
            # ordinary activity after the cutoff through the inclusive close.
            is_scheduled = (
                include_scheduled and cutoff is not None and projection_end is not None and tx_date <= projection_end
            )
            if not (is_projectable_accrual or is_scheduled):
                continue

        category = transaction["category"]
        if category not in totals:
            totals[category] = 0.0
        if placeholder_id is not None and transaction.get("id") == placeholder_id:
            totals[category] += STANDARD_FINAL_PERIOD_HOURS
        else:
            totals[category] += signed_balance_effect(transaction)

    if include_projected:
        pay_periods = leave_year.get("pay_periods", [])

        for pay_period in pay_periods:
            accrual_date_str = pay_period.get("accrual_date") or pay_period.get("end_date")
            if not accrual_date_str:
                continue
            accrual_date = _parse_iso_date(accrual_date_str)
            if cutoff is not None and accrual_date <= cutoff:
                continue
            if accrual_date > projection_end:
                continue

            for category in ("annual", "sick"):
                if not _has_auto_accrual(leave_year, category, accrual_date.isoformat()):
                    hours = period_accrual_hours(leave_year, category, pay_period, config=config)
                    if hours > 0:
                        totals[category] += hours

    if expiration_state is not None:
        as_of = _parse_iso_date(calculation_date) if calculation_date else date.today()
        for lot in expiration_state["lots"]:
            if lot.get("expiration_date") and str(lot["expiration_date"]) < as_of.isoformat():
                # Warn-only policy removes availability without inventing a
                # forfeiture/payout transaction in the canonical ledger.
                totals[lot["category"]] -= expiration_state["remaining"].get(str(lot["id"]), 0.0)
    # D2: the credit carry cap replays stored pay-period boundaries on this
    # read only. The reduction lands at the opening of the next period, never
    # on the boundary's last day, and never changes the stored ledger.
    if apply_credit_cap is None:
        apply_credit_cap = _credit_cap_context(leave_year, config=credit_config) is not None
    if apply_credit_cap:
        cap_horizon = None
        if include_projected:
            cap_horizon = project_until or leave_year.get("leave_year_end")
        elif until_date is not None:
            cap_horizon = until_date
        else:
            cap_horizon = leave_year.get("leave_year_end")
        if cap_horizon:
            movements, _ = credit_boundary_movements(leave_year, config=credit_config)
            horizon_date = _parse_iso_date(cap_horizon)
            credit_reduction = sum(
                float(movement["reduction"])
                for movement in movements
                if _parse_iso_date(movement["effective_date"]) <= horizon_date
            )
            if credit_reduction:
                totals["credit"] = totals.get("credit", 0.0) - credit_reduction
    if any(tx.get("category") in {"ppl", "fmla"} for tx in leave_year.get("transactions", [])) or getattr(
        leave_year, "entitlement_history", leave_year.get("entitlement_history")
    ):
        horizon = (project_until or leave_year.get("leave_year_end")) if include_projected else None
        parental_as_of_raw = horizon or until_date or leave_year.get("leave_year_end")
        parental_as_of = _parse_iso_date(parental_as_of_raw) if parental_as_of_raw else date.today()
        # The accrual-only alias freezes future ordinary PPL/FMLA use at the
        # cutoff while the window itself progresses to the horizon; the
        # scheduled scenario charges it (no freeze).
        freeze_use_at = until_date if (include_projected and not include_scheduled and until_date) else None
        parental = _parental_report_for_balances(
            leave_year,
            getattr(leave_year, "config", leave_year.get("snapshot_rules")),
            as_of=parental_as_of,
            today=_parse_iso_date(today) if today else None,
            freeze_use_at=freeze_use_at,
        )
        totals["ppl"] = parental["ppl_available_hours"]
        totals["fmla"] = parental["fmla"]["balance"]
    return totals


def _parental_report_for_balances(
    leave_year: dict[str, Any],
    config: dict | None,
    *,
    as_of: date,
    today: date | None = None,
    freeze_use_at: str | None = None,
) -> dict[str, Any]:
    """The parental report for one balance horizon (D4/ACCT-005).

    ``as_of`` is the read horizon; ``today`` is the injected local day for
    confirmed-versus-planned evidence. ``freeze_use_at`` holds future
    ordinary PPL/FMLA use rows at an earlier cutoff: the accrual-only alias
    charges nothing after that day while the window still progresses to the
    horizon. The freeze marks rows on a private copy (denied rows are
    ineffective everywhere), so the stored ledger never changes.
    """
    from .parental import parental_report

    if freeze_use_at is None:
        return parental_report(leave_year, config, as_of=as_of, today=today)
    work = deepcopy(leave_year)
    freeze_day = _parse_iso_date(freeze_use_at)
    for transaction in work.get("transactions", []):
        if transaction.get("category") not in {"ppl", "fmla"} or transaction.get("direction") != "used":
            continue
        try:
            tx_date = _parse_iso_date(str(transaction.get("date", "")))
        except ValueError:
            continue
        if tx_date > freeze_day:
            transaction["status"] = "denied"
    return parental_report(work, config, as_of=as_of, today=today)


# D2 / ACCT-004: the credit-hours carry cap at pay-period boundaries.
#
# The carry limit applies only to available flexible-schedule credit, only at
# a stored pay-period boundary, and only to the amount that crosses into the
# next period. It is a read-side replay: the stored ledger is never changed,
# and the final leave-year boundary is conveyed by the carryover reduction
# into the next year instead of a second in-year deduction.

_CREDIT_CAP_INVALID_MESSAGE = "Credit rollover cap must be finite nonnegative hours."

# A recorded boundary disposal is payroll evidence: a status that reflects a
# real posted record, never a planned/requested draft or a synthetic row.
_RECORDED_BOUNDARY_STATUSES = frozenset({"approved", "reconciled", "submitted", "certified", "worked"})
_SYNTHETIC_CREDIT_SOURCES = frozenset({"credit-cap-engine", "planning"})


def _credit_cap_context(leave_year: dict[str, Any], *, config: dict[str, Any] | None = None) -> dict | None:
    """The ``rules.credit`` policy attached to a ledger, if any."""
    if config is None:
        config = _config_from_ledger(leave_year)
    if not isinstance(config, dict):
        return None
    rules = config.get("rules")
    if not isinstance(rules, dict):
        return None
    credit = rules.get("credit")
    if not isinstance(credit, dict):
        return None
    return credit


def _credit_cap_value(credit_rules: dict[str, Any]) -> tuple[float | None, str | None]:
    """The carry cap: missing means the 24.0 h default; invalid values refuse.

    A boolean, null, NaN, infinity, negative number, or unparsable string is
    refused with the shared message so the settings editor and the read-side
    replay apply the same rule (D2).
    """
    raw = credit_rules.get("max_carryover_hours", 24.0)
    if isinstance(raw, bool):
        return None, _CREDIT_CAP_INVALID_MESSAGE
    try:
        value = float(raw)
    except (TypeError, ValueError):
        return None, _CREDIT_CAP_INVALID_MESSAGE
    if not isfinite(value) or value < 0:
        return None, _CREDIT_CAP_INVALID_MESSAGE
    return value, None


def _credit_event_rows(leave_year: dict[str, Any]) -> tuple[float, list[tuple[date, float, dict]]]:
    """The opening credit and the effective signed credit rows by date.

    Mirrored opening rows are skipped exactly like ``calculate_balances`` so a
    linked successor's opening counts once.
    """
    try:
        opening = float(leave_year.get("starting_balances", {}).get("credit", 0.0) or 0.0)
    except (TypeError, ValueError):
        opening = 0.0
    rows: list[tuple[date, float, dict]] = []
    for transaction in leave_year.get("transactions", []):
        if transaction.get("category") != "credit":
            continue
        if not transaction_is_effective(transaction):
            continue
        if transaction.get("direction") == "starting_balance" and "credit" in leave_year.get("starting_balances", {}):
            continue
        rows.append((_parse_iso_date(transaction.get("date", "")), signed_balance_effect(transaction), transaction))
    rows.sort(key=lambda item: item[0])
    return opening, rows


def _genuine_boundary_disposal(transaction: dict[str, Any]) -> bool:
    """An actual recorded forfeiture/expiry row, not a plan or synthetic loss."""
    if transaction.get("source") in _SYNTHETIC_CREDIT_SOURCES:
        return False
    status = str(transaction.get("status", "planned")).strip().lower()
    return status in _RECORDED_BOUNDARY_STATUSES


def credit_boundary_movements(
    leave_year: dict[str, Any], *, config: dict[str, Any] | None = None
) -> tuple[list[dict[str, Any]], str | None]:
    """Replay the credit carry cap over stored pay-period boundaries once.

    Walk the stored, valid periods in order. The balance through a period's
    last day stays uncapped; at the next day's opening, recorded boundary
    disposals count before the residual cap reduction. A forced balance on
    the opening day is the authoritative restart and suppresses the synthetic
    reduction. The final leave-year boundary's excess is conveyed by the
    carryover into the next year, so its in-year reduction is zero.

    Returns ``(movements, status)``. ``status`` is ``None`` on success,
    ``"CREDIT_CAP_INVALID"`` for an unusable saved cap, and
    ``"CREDIT_CAP_NO_SCHEDULE"`` when credit activity exists but no valid
    stored periods describe the boundaries. Pure: the supplied ledger is only
    read.
    """
    credit_rules = _credit_cap_context(leave_year, config=config)
    if credit_rules is None:
        return [], None
    if credit_rules.get("enabled") is False or credit_rules.get("forfeit_excess_at_pay_period_rollover") is False:
        return [], None
    if credit_rules.get("expires") or credit_rules.get("carryover_mode", "balance_carryover") != "balance_carryover":
        return [], None
    opening, rows = _credit_event_rows(leave_year)
    has_activity = bool(opening) or bool(rows)
    if not has_activity:
        return [], None
    cap, cap_error = _credit_cap_value(credit_rules)
    if cap_error:
        return [], "CREDIT_CAP_INVALID"
    boundaries: list[tuple[dict, date]] = []
    periods = leave_year.get("pay_periods")
    if isinstance(periods, list):
        for period in periods:
            if not isinstance(period, dict):
                continue
            try:
                end = _parse_iso_date(str(period.get("end_date", "")))
            except ValueError:
                continue
            boundaries.append((period, end))
    if not boundaries:
        return [], "CREDIT_CAP_NO_SCHEDULE" if has_activity else None
    boundaries.sort(key=lambda item: (item[1], str(item[0].get("pay_period_number", ""))))
    year_end: date | None = None
    if leave_year.get("leave_year_end"):
        try:
            year_end = _parse_iso_date(str(leave_year.get("leave_year_end")))
        except ValueError:
            year_end = None

    dates = [row[0] for row in rows]
    cumulative: list[float] = []
    running = 0.0
    for _, signed, _transaction in rows:
        running += signed
        cumulative.append(running)

    def raw_through(day: date) -> float:
        """Opening plus every effective credit row dated on or before ``day``."""
        index = bisect_right(dates, day)
        return opening + (cumulative[index - 1] if index else 0.0)

    events_by_date: dict[date, list[dict]] = {}
    for row_date, _, transaction in rows:
        events_by_date.setdefault(row_date, []).append(transaction)

    movements: list[dict[str, Any]] = []
    applied = 0.0
    for period, end in boundaries:
        effective = end + timedelta(days=1)
        disposal = 0.0
        force_balanced = False
        for transaction in events_by_date.get(effective, []):
            direction = transaction.get("direction")
            if transaction.get("source") == "forced-balance" or direction in {
                "forced_increase",
                "forced_decrease",
            }:
                force_balanced = True
            elif direction in {"forfeited", "expired"} and _genuine_boundary_disposal(transaction):
                disposal += abs(signed_balance_effect(transaction))
        pre_cap = raw_through(end) - applied
        excess = max(0.0, pre_cap - disposal - cap)
        final_boundary = year_end is not None and effective > year_end
        reduction = 0.0 if (force_balanced or final_boundary) else excess
        movements.append(
            {
                "period_id": str(period.get("pay_period_number", "")),
                "boundary": end.isoformat(),
                "effective_date": effective.isoformat(),
                "pre_cap_balance": pre_cap,
                "known_disposal": disposal,
                "cap": cap,
                "reduction": reduction,
                "excess_beyond_cap": excess,
                "force_balanced": force_balanced,
                "force_conflict": force_balanced and disposal > 0.0,
                "conveyed_by_carryover": final_boundary,
            }
        )
        applied += reduction
    return movements, None


def credit_cap_warnings(
    leave_year: dict[str, Any], *, horizon: str | None, config: dict[str, Any] | None = None
) -> list[dict[str, Any]]:
    """Structured warnings for the credit carry cap as of one read date.

    ``horizon`` is the displayed read date (the as-of or projection end).
    A reduction is explained when its opening day is on or before the horizon;
    an upcoming boundary with an excess produces the distinct at-risk warning
    with its own date and raw amount. Pure and read-only.
    """
    movements, status = credit_boundary_movements(leave_year, config=config)
    if status == "CREDIT_CAP_INVALID":
        return [
            {
                "code": status,
                "category": "credit",
                "message": (
                    "Credit carry cap is not a finite nonnegative number of hours; "
                    "the credit balance is shown without the boundary limit."
                ),
            }
        ]
    if status == "CREDIT_CAP_NO_SCHEDULE":
        return [
            {
                "code": status,
                "category": "credit",
                "message": (
                    "Credit carry cap needs the stored pay-period schedule; "
                    "the credit balance is shown without the boundary limit."
                ),
            }
        ]
    horizon_date = _parse_iso_date(horizon) if horizon else None
    warnings: list[dict[str, Any]] = []
    at_risk: dict[str, Any] | None = None
    for movement in movements:
        effective = movement["effective_date"]
        if movement.get("force_conflict"):
            warnings.append(
                {
                    "code": "CREDIT_CAP_RECONCILE",
                    "category": "credit",
                    "date": effective,
                    "message": (
                        f"Recorded credit disposals and a forced balance conflict at the pay-period "
                        f"boundary on {effective}; reconcile with payroll before relying on the credit balance."
                    ),
                }
            )
        if movement["reduction"] > 0 and horizon_date is not None and _parse_iso_date(effective) <= horizon_date:
            warnings.append(
                {
                    "code": "CREDIT_CAP_REDUCED",
                    "category": "credit",
                    "boundary": movement["boundary"],
                    "effective_date": effective,
                    "reduced_hours": movement["reduction"],
                    "cap": movement["cap"],
                    "message": (
                        f"{movement['reduction']:g} credit hours did not carry past the pay period ending "
                        f"{movement['boundary']}; the balance is capped at {movement['cap']:g} h from {effective}."
                    ),
                }
            )
        if (
            at_risk is None
            and not movement["conveyed_by_carryover"]
            and movement["excess_beyond_cap"] > 0
            and (horizon_date is None or _parse_iso_date(effective) > horizon_date)
        ):
            at_risk = movement
    if at_risk is not None:
        warnings.append(
            {
                "code": "CREDIT_CAP_AT_RISK",
                "category": "credit",
                "boundary": at_risk["boundary"],
                "effective_date": at_risk["effective_date"],
                "at_risk_hours": at_risk["excess_beyond_cap"],
                "cap": at_risk["cap"],
                "message": (
                    f"{at_risk['excess_beyond_cap']:g} credit hours are at risk at the pay-period boundary on "
                    f"{at_risk['boundary']}; above the {at_risk['cap']:g} h carry limit they will not carry."
                ),
            }
        )
    return warnings


def calculate_use_or_lose(
    leave_year: dict[str, Any], balances: dict[str, float], config: dict[str, Any] | None = None
) -> dict[str, float]:
    """Split projected annual leave into carryover and use-or-lose hours."""
    carryover_limit = 240.0
    if config is not None:
        carryover_limit = float(config.get("rules", {}).get("annual", {}).get("carryover_limit_hours", carryover_limit))
    annual_balance = balances.get("annual", 0.0)
    carryover_amount = min(annual_balance, carryover_limit)
    use_or_lose_amount = max(0.0, annual_balance - carryover_limit)
    return {
        "carryover_limit": carryover_limit,
        "annual_carryover": carryover_amount,
        "use_or_lose": use_or_lose_amount,
    }


def calculate_daily_activity(
    leave_year: dict[str, Any],
    day: str,
    *,
    activity: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Summarize effective earned, used, and net hours for one date.

    The legacy ``earned``/``used``/``net`` rollup is preserved exactly when
    no stream is supplied. With a ``resolve_accounting_activity`` stream
    (H-8/ACCT-006, the modern surfaces), the rollup keeps its shape but the
    buckets stay honest: ``earned`` counts only bank credits (``earned`` and
    ``restored``), ``used`` counts only effective ``used`` rows — expired,
    forfeited and paid-out dispositions never appear as leave taken and
    adjustments never appear as earned; the movements carry them under their
    own buckets. The result additionally carries ``movements`` from that
    same replay.
    """
    target = _parse_iso_date(day)
    earned: dict[str, float] = {}
    used: dict[str, float] = {}
    net: dict[str, float] = {}
    # The modern path never labels a disposition as use: these directions
    # stay out of the legacy buckets and appear only in the movements.
    exclude_from_used = {"expired", "forfeited", "paid_out"} if activity is not None else set()
    exclude_from_earned = _ADJUSTMENT_DIRECTIONS if activity is not None else set()

    for transaction in leave_year.get("transactions", []):
        if not transaction_is_effective(transaction):
            continue
        if transaction.get("direction") == "starting_balance" or transaction.get("source") == "expiration-rollover":
            continue
        tx_date = _parse_iso_date(transaction.get("date", ""))
        if tx_date != target:
            continue

        category = transaction["category"]
        direction = transaction["direction"]
        if direction in exclude_from_used:
            continue
        if direction in exclude_from_earned:
            continue
        hours = abs(signed_balance_effect(transaction))

        if category not in earned:
            earned[category] = 0.0
            used[category] = 0.0
            net[category] = 0.0

        effect = direction_effect(direction)
        if effect is BalanceEffect.INCREASE:
            earned[category] += hours
            net[category] += hours
        elif effect is BalanceEffect.DECREASE:
            used[category] += hours
            net[category] -= hours

    # The FMLA compatibility rollup derives from the parental engine's
    # canonical contribution evidence (the derived-FMLA map the caller
    # passed into the stream), never by copying PPL usage directly: each PPL
    # event contributes to FMLA exactly once, even under overlapping
    # eligibility (H-8/ACCT-006). Without a stream there is no canonical
    # evidence, so the derivation is omitted rather than guessed.
    if activity is not None:
        derived_fmla = float(activity.get("ppl_derived_fmla", {}).get(day, 0.0))
        if derived_fmla:
            used["fmla"] = used.get("fmla", 0.0) + derived_fmla
            net["fmla"] = net.get("fmla", 0.0) - derived_fmla
    result: dict[str, Any] = {"earned": earned, "used": used, "net": net}
    if activity is not None:
        # The movements carry the day's opening, closing and signed net per
        # category; a top-level opening map would make quiet days look active.
        result["movements"] = _movements_for_range(activity, day, day)["movements"]
    return result


def find_pay_period(leave_year: dict[str, Any], day: str) -> dict[str, Any]:
    """Return the pay-period record containing ``day``."""
    target = _parse_iso_date(day)
    for pay_period in leave_year.get("pay_periods", []):
        start = _parse_iso_date(pay_period["start_date"])
        end = _parse_iso_date(pay_period["end_date"])
        if start <= target <= end:
            return pay_period
    raise ValueError(f"No pay period contains {day}")


def _has_auto_accrual(leave_year: dict[str, Any], category: str, accrual_date: str) -> bool:
    return any(
        transaction.get("source") == "auto_accrual"
        and transaction.get("category") == category
        and transaction.get("direction") == "earned"
        and transaction.get("date") == accrual_date
        and transaction_is_effective(transaction)
        for transaction in leave_year.get("transactions", [])
    )


def accrual_hours_for_date(leave_year: dict[str, Any], category: str, accrual_date: str) -> float:
    """Return the latest recurring accrual rate effective on a pay-period date.

    This helper stays a pure recurring-rate lookup (D1): the standard-profile
    final-period bonus is a credited-amount concern owned by
    ``period_accrual_hours``, never folded into the rate itself.
    """
    target = _parse_iso_date(accrual_date)
    if category == "annual":
        base_hours = float(leave_year.get("annual_leave_accrual_hours", 0.0))
    elif category == "sick":
        base_hours = float(leave_year.get("sick_leave_accrual_hours", 4.0))
    else:
        raise ValueError("Automatic accrual changes are supported only for annual and sick leave.")

    effective_changes: list[tuple[date, float]] = []
    for change in leave_year.get("accrual_rate_changes", []):
        if change.get("category") != category:
            continue
        try:
            effective_date = _parse_iso_date(str(change.get("effective_date", "")))
            hours = float(change.get("hours_per_pay_period", base_hours))
        except (TypeError, ValueError):
            continue
        if effective_date <= target:
            effective_changes.append((effective_date, hours))
    if not effective_changes:
        return base_hours
    effective_changes.sort(key=lambda item: item[0])
    return effective_changes[-1][1]


# H-3 / ACCT-001 (D1): the credited amount in the final pay period of the
# standard six-hour tier. Only the stored copy of an already-seeded year
# keeps a six; generated rows and read-side copies use ten.
STANDARD_FINAL_PERIOD_HOURS = 10.0
STANDARD_TIER_HOURS = 6.0


# I277: the Android boundary opts into the federal six-tier final-period
# credit for every Android calculation without storing an activation year
# (there is no Android activation control anymore). The opt-in is an
# operation-local scoped override, default off, so desktop callers and the
# CLI keep their existing policy exactly as before.
_ANDROID_FINAL_PERIOD_CREDIT: ContextVar[bool] = ContextVar("useorlose_android_final_period_credit", default=False)
# The leave year an Android call explicitly requested. The fingerprint-
# sensitive copy correction applies only to that year, so a linked
# predecessor's resolved copy stays raw and an untouched source never
# reports stale (I277-REV-02). Balance substitution and seeding stay
# ungated: every scoped calculation shows the corrected close.
_ANDROID_FINAL_PERIOD_TARGET: ContextVar[int | None] = ContextVar("useorlose_android_final_period_target", default=None)


def android_final_period_credit() -> bool:
    """True while an Android bridge call opted into the six-tier final-period
    credit (I277). Default off: direct shared-core and desktop callers never
    see this override."""
    return _ANDROID_FINAL_PERIOD_CREDIT.get()


def android_final_period_credit_target() -> int | None:
    """The explicitly requested leave year of the current Android call, or
    None when the caller did not name one (then the copy correction never
    mutates a resolved copy)."""
    return _ANDROID_FINAL_PERIOD_TARGET.get()


@contextmanager
def android_final_period_credit_scope(target_year: int | None = None) -> Iterator[None]:
    """Run one operation under the Android final-period credit.

    The ContextVars are set here and reset in ``finally``, so the override
    can never leak into a later operation, even when the wrapped call raises.
    """
    credit_token = _ANDROID_FINAL_PERIOD_CREDIT.set(True)
    target_token = _ANDROID_FINAL_PERIOD_TARGET.set(target_year)
    try:
        yield
    finally:
        _ANDROID_FINAL_PERIOD_CREDIT.reset(credit_token)
        _ANDROID_FINAL_PERIOD_TARGET.reset(target_token)


def _final_period_credit_covered(leave_year: dict[str, Any], config: Any) -> bool:
    """True when the six-tier final-period credit applies to this year.

    A stored standard-schedule profile covers the year from ``from_year``
    onward (D1). The Android scope covers every six-tier year regardless of
    the stored profile, because the Android boundary applies the federal
    rule directly instead of an on-disk activation year (I277).
    """
    if android_final_period_credit():
        return True
    from_year = standard_schedule_from(config)
    return from_year is not None and int(leave_year.get("leave_year") or 0) >= from_year


def standard_schedule_from(config: Any) -> int | None:
    """Return the first covered leave year of the standard-schedule profile.

    Only a positive integer in ``rules.annual.standard_schedule_from_leave_year``
    activates the profile; absent, null, or non-integer values mean the legacy
    flat accrual rule (an explicit null is the stored "disabled" form).
    """
    if not isinstance(config, dict):
        return None
    rules = config.get("rules")
    if not isinstance(rules, dict):
        return None
    annual = rules.get("annual")
    if not isinstance(annual, dict):
        return None
    value = annual.get("standard_schedule_from_leave_year")
    if isinstance(value, bool):
        return None
    if isinstance(value, int) and 1 <= value <= 9998:
        return value
    return None


def _config_from_ledger(leave_year: dict[str, Any]) -> dict | None:
    """The effective policy context attached to a resolved ledger, if any."""
    config = getattr(leave_year, "config", None)
    if isinstance(config, dict):
        return config
    rules = leave_year.get("snapshot_rules")
    if isinstance(rules, dict):
        return rules
    return None


def _final_pay_period(leave_year: dict[str, Any]) -> dict[str, Any] | None:
    """The last full recorded pay period of the leave year, or None."""
    periods = leave_year.get("pay_periods")
    if not isinstance(periods, list) or not periods:
        return None
    count = leave_year.get("pay_period_count") or len(periods)
    for period in reversed(periods):
        if str(period.get("pay_period_number")) == str(count):
            return period
    return periods[-1]


def _is_final_period(leave_year: dict[str, Any], pay_period: dict[str, Any]) -> bool:
    """True when the period is the year's last full recorded pay period.

    A full final period is complete in the recorded schedule: its number is
    the year's period count and its end is the recorded leave-year end. This
    is the only period the standard six-hour tier over-credits (10 h).
    """
    final = _final_pay_period(leave_year)
    if final is None:
        return False
    if str(final.get("pay_period_number")) != str(pay_period.get("pay_period_number")):
        return False
    return str(final.get("end_date")) == str(leave_year.get("leave_year_end"))


def period_accrual_hours(
    leave_year: dict[str, Any],
    category: str,
    pay_period: dict[str, Any],
    *,
    config: dict | None = None,
) -> float:
    """The credited amount for one actual pay period.

    The recurring rate applies everywhere except the standard-schedule annual
    six-hour tier: a covered leave year credits 10 h in its last full recorded
    period, on that period's existing posting date (D1). The recurring rate at
    the period's accrual date must be exactly the six-hour tier; a custom rate
    of six without the profile is not the standard tier. The Android scope
    (I277) treats every six-hour tier as covered, because the Android boundary
    applies the federal rule without a stored activation year.
    """
    accrual_date = str(pay_period.get("accrual_date") or pay_period.get("end_date") or "")
    recurring = accrual_hours_for_date(leave_year, category, accrual_date) if accrual_date else 0.0
    if category != "annual" or recurring != STANDARD_TIER_HOURS:
        return recurring
    if config is None:
        config = _config_from_ledger(leave_year)
    if not _final_period_credit_covered(leave_year, config):
        return recurring
    if not _is_final_period(leave_year, pay_period):
        return recurring
    return STANDARD_FINAL_PERIOD_HOURS


def standard_final_placeholder(leave_year: dict[str, Any], config: dict | None) -> dict[str, Any] | None:
    """Locate a demonstrably generated flat-six final-period annual row.

    Returns the stored auto-accrual annual row that posts six hours inside the
    final pay period of a standard-profile covered year — the placeholder the
    read-side replaces with the single ten-hour credit (D1). Non-canonical
    in-period posting dates still identify the generated row; the correction
    always keeps its existing date and never reallocates payroll between
    dates. Returns None when the profile is off, the year is not covered, or
    no such placeholder exists.

    The Android scope (I277) treats every six-hour tier as covered but holds
    the candidate to a stricter bar: exactly one unambiguous, effective,
    generated annual earned-six row at a date whose effective rate is exactly
    six, inside a COMPLETE final period with no already-recorded ten. The
    copy-correction call also requires the year to be the call's explicitly
    requested target (I277-REV-02): a linked predecessor's resolved copy must
    stay fingerprint-raw. The desktop (unscoped) rule is unchanged from the
    base.
    """
    if config is None:
        config = _config_from_ledger(leave_year)
    if android_final_period_credit():
        return _android_standard_final_placeholder(leave_year, require_target=True)
    from_year = standard_schedule_from(config)
    if from_year is None or int(leave_year.get("leave_year") or 0) < from_year:
        return None
    final = _final_pay_period(leave_year)
    if final is None:
        return None
    try:
        start = _parse_iso_date(str(final.get("start_date", "")))
        end = _parse_iso_date(str(final.get("end_date", "")))
    except ValueError:
        return None
    for transaction in leave_year.get("transactions", []):
        if not transaction_is_effective(transaction):
            continue
        if (
            transaction.get("source") != "auto_accrual"
            or transaction.get("category") != "annual"
            or transaction.get("direction") != "earned"
            or float(transaction.get("hours", 0.0)) != STANDARD_TIER_HOURS
        ):
            continue
        try:
            tx_date = _parse_iso_date(str(transaction.get("date", "")))
        except ValueError:
            continue
        if start <= tx_date <= end:
            return transaction
    return None


def _read_final_placeholder(leave_year: dict[str, Any], config: dict | None) -> dict[str, Any] | None:
    """The final-period placeholder for the balance substitution only.

    Desktop callers get the profile-gated placeholder. Under the Android
    scope every scoped calculation uses the strict I277 candidate, so the
    corrected close is displayed for linked predecessors too — while the
    fingerprint-sensitive copy correction stays target-gated through
    ``standard_final_placeholder`` (I277-REV-02).
    """
    if config is None:
        config = _config_from_ledger(leave_year)
    if android_final_period_credit():
        return _android_standard_final_placeholder(leave_year)
    return standard_final_placeholder(leave_year, config)


def _android_standard_final_placeholder(
    leave_year: dict[str, Any], *, require_target: bool = False
) -> dict[str, Any] | None:
    """The Android read-correction candidate (I277).

    Unambiguous by construction: the recorded schedule must be complete (the
    recorded period count equals the stated count, the last period carries
    that number and ends on the recorded leave-year end); the candidate must
    be the single effective, generated annual earned-six row inside that
    period; its posting date's effective annual rate must be exactly six; and
    no annual increase row in the period may already record ten. Anything
    else refuses the correction so stored history is never overcredited or
    credited twice.

    ``require_target`` gates the copy-correction path: the year must be the
    call's explicitly requested target, otherwise the resolved copy stays
    raw (its balance substitution still corrects the displayed close).
    """
    if require_target:
        target = _ANDROID_FINAL_PERIOD_TARGET.get()
        if target is None or target != int(leave_year.get("leave_year") or 0):
            return None
    periods = leave_year.get("pay_periods")
    count = leave_year.get("pay_period_count")
    if not isinstance(periods, list) or not periods:
        return None
    if not isinstance(count, int) or len(periods) != count:
        return None
    final = periods[-1]
    if str(final.get("pay_period_number")) != str(count):
        return None
    if str(final.get("end_date")) != str(leave_year.get("leave_year_end")):
        return None
    try:
        start = _parse_iso_date(str(final.get("start_date", "")))
        end = _parse_iso_date(str(final.get("end_date", "")))
    except ValueError:
        return None
    candidates: list[dict[str, Any]] = []
    increases: list[dict[str, Any]] = []
    for transaction in leave_year.get("transactions", []):
        if not transaction_is_effective(transaction) or transaction.get("category") != "annual":
            continue
        if transaction.get("direction") == "starting_balance":
            continue
        try:
            tx_date = _parse_iso_date(str(transaction.get("date", "")))
        except ValueError:
            continue
        if not (start <= tx_date <= end):
            continue
        try:
            effect = direction_effect(transaction.get("direction", ""))
        except ValueError:
            continue
        if effect is not BalanceEffect.INCREASE:
            continue
        increases.append(transaction)
        if (
            transaction.get("source") == "auto_accrual"
            and transaction.get("direction") == "earned"
            and float(transaction.get("hours", 0.0)) == STANDARD_TIER_HOURS
        ):
            candidates.append(transaction)
    if len(candidates) != 1:
        return None
    if any(float(row.get("hours", 0.0)) == STANDARD_FINAL_PERIOD_HOURS for row in increases):
        return None
    row = candidates[0]
    if accrual_hours_for_date(leave_year, "annual", str(row.get("date", ""))) != STANDARD_TIER_HOURS:
        return None
    return row


def _final_period_increase_rows(leave_year: dict[str, Any], config: dict | None) -> list[dict[str, Any]]:
    """Effective annual increase rows inside the final period, for review."""
    if not _final_period_credit_covered(leave_year, config):
        return []
    final = _final_pay_period(leave_year)
    if final is None:
        return []
    try:
        start = _parse_iso_date(str(final.get("start_date", "")))
        end = _parse_iso_date(str(final.get("end_date", "")))
    except ValueError:
        return []
    rows: list[dict[str, Any]] = []
    for transaction in leave_year.get("transactions", []):
        if not transaction_is_effective(transaction) or transaction.get("category") != "annual":
            continue
        if transaction.get("direction") == "starting_balance":
            continue
        try:
            effect = direction_effect(transaction.get("direction", ""))
        except ValueError:
            continue
        if effect is not BalanceEffect.INCREASE:
            continue
        try:
            tx_date = _parse_iso_date(str(transaction.get("date", "")))
        except ValueError:
            continue
        if start <= tx_date <= end:
            rows.append(transaction)
    return rows


def review_standard_final_period(leave_year: dict[str, Any], config: dict | None) -> dict[str, Any]:
    """Review the final-period annual rows of a covered open year (D1).

    Returns a status report used by the activation review. The report never
    changes the ledger; ambiguous rows must be reviewed by a person before
    activation, so callers treat ``"ambiguous"`` as a refusal with the
    offer to activate next year.
    """
    rows = _final_period_increase_rows(leave_year, config)
    placeholders = [
        row
        for row in rows
        if row.get("source") == "auto_accrual"
        and row.get("direction") == "earned"
        and float(row.get("hours", 0.0)) == STANDARD_TIER_HOURS
    ]
    ten_rows = [row for row in rows if float(row.get("hours", 0.0)) == STANDARD_FINAL_PERIOD_HOURS]
    if placeholders and len(rows) > 1:
        return {
            "status": "ambiguous",
            "rows": rows,
            "message": "Final period has the flat-six accrual plus other annual credits.",
        }
    if placeholders:
        return {
            "status": "correctable",
            "rows": rows,
            "placeholder": placeholders[0],
            "message": "The generated flat-six final accrual will read as 10 h; the stored file is unchanged.",
        }
    if not rows:
        return {
            "status": "sparse",
            "rows": [],
            "message": "No annual credit rows in the final period; new rows post 10 h.",
        }
    if len(rows) == len(ten_rows):
        return {"status": "already_ten", "rows": rows, "message": "The final period already records ten hours."}
    return {
        "status": "ambiguous",
        "rows": rows,
        "message": "The final-period ledger needs review before activation; activate next year instead.",
    }


def apply_standard_final_read_correction(leave_year: dict[str, Any], config: dict | None) -> list[dict[str, Any]]:
    """Replace the flat-six final placeholder with 10 h in this copy only.

    The resolved snapshot owns the supplied copy; the stored yearly file is
    never changed. Grandfathered or extra annual rows in the final period are
    preserved as stored and reported as ambiguity warnings, never silently
    reallocated. Returns the warnings to surface.
    """
    placeholder = standard_final_placeholder(leave_year, config)
    if placeholder is None:
        return []
    placeholder["hours"] = STANDARD_FINAL_PERIOD_HOURS
    rows = _final_period_increase_rows(leave_year, config)
    extra = [row for row in rows if row is not placeholder]
    if not extra:
        return []
    return [
        {
            "code": "STANDARD_FINAL_ADDITIONAL_ROWS",
            "category": "annual",
            "message": (
                "The standard final-period credit was applied on top of other annual rows in the "
                "final period; review them before relying on the year-end total."
            ),
        }
    ]


def upsert_accrual_rate_change(
    leave_year: dict[str, Any],
    *,
    category: str,
    effective_date: str,
    hours_per_pay_period: float,
    reason: str = "",
    config: dict | None = None,
) -> dict[str, Any]:
    """Insert or replace an accrual-rate change and update later auto accruals.

    The config parameter carries the standard-schedule profile so re-rated
    rows keep the correct credited amount per period (the final period of a
    covered six-hour tier stays ten hours).
    """
    if config is None:
        config = _config_from_ledger(leave_year)
    if category not in {"annual", "sick"}:
        raise ValueError("Automatic accrual changes are supported only for annual and sick leave.")
    if hours_per_pay_period < 0:
        raise ValueError("Accrual hours must be zero or positive.")

    effective = _parse_iso_date(effective_date).isoformat()
    previous_hours = accrual_hours_for_date(leave_year, category, effective)
    changes = leave_year.setdefault("accrual_rate_changes", [])
    replaced = False
    for change in changes:
        if change.get("category") == category and change.get("effective_date") == effective:
            change["hours_per_pay_period"] = float(hours_per_pay_period)
            change["reason"] = reason
            replaced = True
            break
    if not replaced:
        changes.append(
            {
                "category": category,
                "effective_date": effective,
                "hours_per_pay_period": float(hours_per_pay_period),
                "reason": reason,
            }
        )
    changes.sort(key=lambda item: (str(item.get("effective_date", "")), str(item.get("category", ""))))

    periods = leave_year.get("pay_periods", [])
    updated_transactions = 0
    for transaction in leave_year.get("transactions", []):
        if (
            transaction.get("source") != "auto_accrual"
            or transaction.get("category") != category
            or transaction.get("direction") != "earned"
            or not transaction_is_effective(transaction)
        ):
            continue
        tx_date = _parse_iso_date(str(transaction.get("date", "")))
        if tx_date < _parse_iso_date(effective):
            continue
        period = next(
            (
                period
                for period in periods
                if str(period.get("accrual_date") or period.get("end_date")) == tx_date.isoformat()
            ),
            None,
        )
        if period is None:
            new_hours = accrual_hours_for_date(leave_year, category, tx_date.isoformat())
        else:
            new_hours = period_accrual_hours(leave_year, category, period, config=config)
        if float(transaction.get("hours", 0.0)) != new_hours:
            transaction["hours"] = new_hours
            updated_transactions += 1

    return {
        "category": category,
        "effective_date": effective,
        "previous_hours_per_pay_period": previous_hours,
        "new_hours_per_pay_period": float(hours_per_pay_period),
        "updated_auto_accrual_transactions": updated_transactions,
        "replaced_existing_change": replaced,
    }


def ensure_automatic_accruals(leave_year: dict[str, Any], through_date: str, *, config: dict | None = None) -> int:
    """Add missing automatic annual/sick accrual transactions through a date.

    New rows post the credited amount for their actual period: with the
    standard-schedule profile active for the year, the final full period
    credits ten annual hours (D1). Existing rows are never rewritten here.
    """
    if config is None:
        config = _config_from_ledger(leave_year)
    cutoff = _parse_iso_date(through_date)
    existing_ids = [transaction.get("id", "") for transaction in leave_year.get("transactions", [])]
    added = 0

    for pay_period in leave_year.get("pay_periods", []):
        period_number = pay_period.get("pay_period_number")
        accrual_date = pay_period.get("accrual_date") or pay_period.get("end_date")
        if not accrual_date or _parse_iso_date(accrual_date) > cutoff:
            continue

        for category in ("annual", "sick"):
            hours = period_accrual_hours(leave_year, category, pay_period, config=config)
            if hours <= 0 or _has_auto_accrual(leave_year, category, accrual_date):
                continue
            transaction = create_transaction(
                date=accrual_date,
                category=category,
                direction="earned",
                hours=hours,
                description=f"Automatic {category} leave accrual for pay period {period_number}",
                status="reconciled",
                source="auto_accrual",
                existing_ids=existing_ids,
            )
            add_transaction_to_leave_year(leave_year, transaction)
            existing_ids.append(transaction.id)
            added += 1

    return added


def calculate_pay_period_activity(
    leave_year: dict[str, Any],
    day: str,
    *,
    activity: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Summarize effective activity for the pay period containing ``day``.

    The legacy ``earned``/``used``/``worked``/``net`` rollup is preserved
    exactly. When a ``resolve_accounting_activity`` stream is supplied
    (H-8/ACCT-006), the result additionally carries ``movements`` for the
    whole period, including generated dispositions, due accruals, derived
    credit-cap reductions and availability-only transitions, plus the
    period's ``opening_balances`` — both from that same replay, never from a
    second pass over the raw ledger.
    """
    pay_period = find_pay_period(leave_year, day)
    start = _parse_iso_date(pay_period["start_date"])
    end = _parse_iso_date(pay_period["end_date"])
    earned: dict[str, float] = {}
    used: dict[str, float] = {}
    worked: dict[str, float] = {}
    net: dict[str, float] = {}
    # The modern path never labels a disposition as use: these directions
    # stay out of the legacy buckets and appear only in the movements.
    exclude_from_used = {"expired", "forfeited", "paid_out"} if activity is not None else set()
    exclude_from_earned = _ADJUSTMENT_DIRECTIONS if activity is not None else set()

    for transaction in leave_year.get("transactions", []):
        if transaction.get("direction") == "starting_balance" or transaction.get("source") == "expiration-rollover":
            continue
        if not transaction_is_effective(transaction):
            continue
        tx_date = _parse_iso_date(transaction.get("date", ""))
        if not (start <= tx_date <= end):
            continue

        category = transaction["category"]
        direction = transaction["direction"]
        if direction in exclude_from_used or direction in exclude_from_earned:
            continue
        hours = abs(signed_balance_effect(transaction))
        earned.setdefault(category, 0.0)
        used.setdefault(category, 0.0)
        worked.setdefault(category, 0.0)
        net.setdefault(category, 0.0)

        effect = direction_effect(direction)
        if direction == "worked":
            worked[category] += hours
            earned[category] += hours
            net[category] += hours
        elif direction == "starting_balance":
            continue
        elif effect is BalanceEffect.INCREASE:
            earned[category] += hours
            net[category] += hours
        elif effect is BalanceEffect.DECREASE:
            used[category] += hours
            net[category] -= hours

    # The FMLA compatibility rollup derives from the parental engine's
    # canonical contribution evidence, never by copying PPL usage directly;
    # without a stream there is no canonical evidence, so it is omitted.
    if activity is not None:
        derived_fmla = sum(
            float(hours)
            for day_text, hours in activity.get("ppl_derived_fmla", {}).items()
            if start <= _parse_iso_date(day_text) <= end
        )
        if derived_fmla:
            used["fmla"] = used.get("fmla", 0.0) + derived_fmla
            net["fmla"] = net.get("fmla", 0.0) - derived_fmla
    result: dict[str, Any] = {
        "pay_period": pay_period,
        "earned": earned,
        "used": used,
        "worked": worked,
        "net": net,
    }
    if activity is not None:
        breakdown = _movements_for_range(activity, pay_period["start_date"], pay_period["end_date"])
        result["movements"] = breakdown["movements"]
        result["opening_balances"] = breakdown["opening_balances"]
        result["closing_balances"] = breakdown["closing_balances"]
    return result


# ---------------------------------------------------------------------------
# H-8 / ACCT-006: one replay explains report balances and movements.
#
# ``resolve_accounting_activity`` builds ONE private dated movement stream for
# a resolved snapshot and a declared whole-report horizon. Every day or pay
# period then takes its opening and closing balances from that stream as of
# its own boundary: never a second raw pass over the ledger, and never a
# final-state snapshot relabeled as a historical slice. The stream carries
# the genuine events, the due automatic accruals, the generated disposition,
# the derived credit-cap reductions and the availability-only transitions,
# each with its provenance. The stored ledger is never changed.
#
# Movement kinds, per balance-tracked bank:
#
#     closing           = opening + earned + adjustment - used - expired
#                         - forfeited - paid_out
#     available_closing = max(0, closing + availability_only)
#
# The availability-only loss is dated on the first ineligible day and its
# amount is what the lot still held at the deadline itself, so a later
# payout row never erases the earlier loss from the stream. ``worked`` and
# FMLA are tracking only and never ordinary bank credits; actual usage is
# always the effective ``used`` rows. PPL windows are reported separately
# and are never summed as an ordinary bank. Every movement entry carries
# ``net``, the signed change of the interval.
# ---------------------------------------------------------------------------

# The seven movement buckets of the ACCT-006 movement schema.
MOVEMENT_KINDS = (
    "earned",
    "used",
    "expired",
    "forfeited",
    "paid_out",
    "adjustment",
    "availability_only",
)

# Directions that credit a bank: ``restored`` is a lot credit just like
# ``earned`` for lot-carryover categories.
_CREDIT_DIRECTIONS = frozenset({"earned", "restored"})

# Signed adjustments: payroll corrections and forced balances keep their sign
# (a forced decrease is a negative adjustment, never a use).
_ADJUSTMENT_DIRECTIONS = frozenset({"adjusted", "corrected", "reconciled", "forced_increase", "forced_decrease"})

# A tiny epsilon for zero-comparisons in the stream (kept dependency-free).
_STREAM_EPSILON = 1e-9


def _is_opening_row(transaction: dict[str, Any]) -> bool:
    """True when the row belongs to the opening balance, never the activity.

    Mirror ``starting_balance`` rows and rolled-in carried lots enter the
    opening exactly once (H-8): the mirror is already represented by
    ``starting_balances`` and the carried lot by the carryover amount, so
    neither is an ``earned`` movement.
    """
    return transaction.get("direction") == "starting_balance" or bool(
        transaction.get("carryover_generated") or transaction.get("source") == "expiration-rollover"
    )


def _movement_kind(transaction: dict[str, Any]) -> tuple[str, float]:
    """The movement kind and signed hours of one effective transaction.

    ``earned``/``restored`` are bank credits; each disposal direction maps to
    its own bucket; ``adjusted``/``corrected``/``reconciled``/``forced_*``
    form the signed adjustment; ``worked`` returns ``"tracking"`` and never
    enters a bank identity.
    """
    direction = str(transaction.get("direction", ""))
    signed = signed_balance_effect(transaction)
    if direction in _ADJUSTMENT_DIRECTIONS:
        return "adjustment", signed
    if direction in _CREDIT_DIRECTIONS:
        return "earned", abs(signed)
    if direction in {"used", "expired", "forfeited", "paid_out"}:
        return direction, -abs(signed)
    return "tracking", signed


def _movement_origin(transaction: dict[str, Any]) -> str:
    """The provenance label of one movement row.

    Generated rows keep their engine source; everything else is a recorded
    row. The label lets a consumer tell a derived disposition apart from a
    payroll-recorded event without trusting a description string.
    """
    source = str(transaction.get("source", ""))
    if source == "expiration-engine":
        return "expiration-engine"
    if source == "auto_accrual":
        return "accrual"
    return "recorded"


def resolve_accounting_activity(
    leave_year: dict[str, Any],
    *,
    horizon: date,
    config: dict[str, Any] | None = None,
    today: date | None = None,
    ppl_windows: list[dict[str, Any]] | None = None,
    ppl_derived_fmla: dict[str, float] | None = None,
) -> dict[str, Any]:
    """Build the private dated movement stream for one resolved snapshot.

    ``horizon`` is the inclusive whole-report date, chosen once per report:
    the last period end for a full-year report, the period end for a selected
    period, or the day itself for a single day. ``today`` is the injected
    local day that separates historical rows from scheduled/forecast rows:
    recorded rows dated after it carry the declared ``scheduled`` basis and
    generated rows dated after it carry the declared ``forecast`` basis, so
    future movements are never presented as settled payroll.

    Exactly ONE expiration synchronization runs inside this function (H-8).
    The PPL window evidence and the derived-FMLA contribution map come from
    the caller's own parental report — the one the route requires — via
    ``ppl_windows`` and ``ppl_derived_fmla``; this function never computes a
    parental report itself.

    The stream works on a private deep copy: due automatic accruals are
    synthesized, expirations are synchronized once for the horizon (so the
    generated disposition lands on the first ineligible day), the credit-cap
    reductions are derived once, and warn-only lots contribute their
    availability-only transitions. Returns a JSON-able dict:

    ``{horizon, today, status, opening, events, availability_lots,
    ppl_windows, ppl_week, ppl_derived_fmla}``

    ``availability_lots`` records every warn-only lot that loses availability
    inside the horizon with its hours, deadline and first ineligible day, so
    a boundary's available balance can be derived from the ledger walk minus
    each expired lot's remaining hours — matching ``calculate_balances``
    exactly even when a recorded disposal lands after the deadline. The
    availability-only EVENT (the movement record) keeps the deadline-time
    amount, so a later payout never erases the loss from the breakdown.

    ``status`` is ``"ok"`` or the credit-cap replay status. Pure: the
    supplied snapshot is only read and no stored file changes.
    """
    if config is None:
        config = _config_from_ledger(leave_year)
    work = deepcopy(leave_year)
    # Due accruals: seeded stores are unchanged; sparse stores (E14) get the
    # same dated rows a saved ledger would carry.
    ensure_automatic_accruals(work, horizon.isoformat(), config=config)

    from .expirations import synchronize_expirations

    expiration_state = None
    if hasattr(leave_year, "config") or "snapshot_rules" in leave_year:
        expiration_state = synchronize_expirations(
            work,
            getattr(work, "config", work.get("snapshot_rules")),
            as_of=horizon,
        )
    cap_movements, cap_status = credit_boundary_movements(work, config=config)

    year_number = int(work.get("leave_year") or 0)
    starting = work.get("starting_balances", {})
    opening: dict[str, float] = {category: 0.0 for category in TRANSACTION_CATEGORIES}
    for category, amount in starting.items():
        opening[category] = float(amount or 0.0)
    # Rolled-in lot credits are openings: add every carried row that the
    # stored opening balances do not already mirror. Non-mirrored
    # ``starting_balance`` rows (legacy files) are openings too.
    for transaction in work.get("transactions", []):
        if not transaction_is_effective(transaction):
            continue
        if not _is_opening_row(transaction):
            continue
        if transaction.get("direction") == "starting_balance" and transaction.get("category") in starting:
            continue
        opening[transaction["category"]] = opening.get(transaction["category"], 0.0) + signed_balance_effect(
            transaction
        )

    events: list[dict[str, Any]] = []
    today_iso = today.isoformat() if today is not None else None

    def event_from(
        date_text: str,
        category: str,
        kind: str,
        hours: float,
        origin: str,
        transaction_id: Any,
        status: Any,
        *,
        tracking: bool = False,
        extra: dict[str, Any] | None = None,
    ) -> None:
        event_date = _parse_iso_date(date_text)
        if event_date > horizon:
            return
        scheduled = today is not None and event_date > today
        event: dict[str, Any] = {
            "date": event_date.isoformat(),
            "category": category,
            "kind": kind,
            "hours": hours,
            "origin": origin,
            "transaction_id": transaction_id,
            "source_leave_year": year_number,
            "status": status,
            "scheduled": scheduled,
            # A recorded future row is a declared schedule entry; a generated
            # future row is a declared forecast assumption. Neither is
            # settled payroll.
            "basis": "scheduled" if (scheduled and origin == "recorded") else ("forecast" if scheduled else None),
            "tracking": tracking,
        }
        if extra:
            event.update(extra)
        events.append(event)

    for transaction in work.get("transactions", []):
        if not transaction_is_effective(transaction):
            continue
        if _is_opening_row(transaction):
            continue
        category = str(transaction.get("category", ""))
        kind, hours = _movement_kind(transaction)
        if abs(hours) < _STREAM_EPSILON:
            continue
        if category == "ppl":
            # PPL movements are reported per window (overlapping windows are
            # never summed as an ordinary bank); the window aggregation below
            # uses the parental report, so the raw rows stay out of the bank
            # walk.
            continue
        policy = CATEGORY_POLICIES.get(category)
        if policy is not None and policy.mode == "usage_tracking":
            # Usage-tracking rows (worked hours, admin/lwop/court/holiday
            # absence, explicit FMLA use) stay in the stream as tracking
            # events: they accumulate their own running figure but never
            # enter a bank identity.
            event_from(
                str(transaction.get("date", "")),
                category,
                kind if kind != "tracking" else str(transaction.get("direction", "worked")),
                hours,
                _movement_origin(transaction),
                transaction.get("id"),
                transaction.get("status"),
                tracking=True,
            )
            continue
        event_from(
            str(transaction.get("date", "")),
            category,
            kind,
            hours,
            _movement_origin(transaction),
            transaction.get("id"),
            transaction.get("status"),
            extra={
                "lot_id": transaction.get("earned_transaction_id"),
                "direction": str(transaction.get("direction", "")),
            },
        )

    # Availability-only transitions: a warn-only lot loses, on the first
    # ineligible day, exactly the hours it still held at the deadline itself
    # (uses and recorded disposals dated on or before the deadline reduce
    # it). The generated forfeiture/expiry row already covers the
    # expire/forfeit actions, so this never double-counts them, and because
    # the event amount is fixed at the deadline, a later payout row can never
    # erase the earlier loss from the whole-horizon movement breakdown.
    # ``availability_lots`` records each such lot so the walk can derive any
    # boundary's available balance exactly like ``calculate_balances``: the
    # ledger walk minus each expired lot's remaining hours at that boundary
    # (a post-deadline disposal lowers the ledger, not the loss).
    availability_lots: list[dict[str, Any]] = []
    if expiration_state is not None:
        from .expirations import EPSILON as _EXPIRATION_EPSILON

        allocations_by_lot: dict[str, list[dict[str, Any]]] = {}
        for allocation in expiration_state.get("allocations", []):
            allocations_by_lot.setdefault(str(allocation.get("lot_id")), []).append(allocation)
        for lot in expiration_state["lots"]:
            deadline_text = lot.get("expiration_date")
            if not deadline_text:
                continue
            effective = _parse_iso_date(str(deadline_text)) + timedelta(days=1)
            if effective > horizon:
                continue
            rule = expiration_state["rules"].get(str(lot.get("category")), {})
            action = str(rule.get("expiration_action", "warn")).lower()
            if action in {"expire", "expired", "forfeit", "forfeited"}:
                continue
            lot_id = str(lot.get("id"))
            # The lot's remaining hours at the deadline itself: the original
            # hours minus every use/disposal the date-ordered replay had
            # allocated to this lot on or before the deadline. This is the
            # amount that drops from availability that day.
            deadline_remaining = float(lot.get("hours", 0.0)) - sum(
                float(alloc.get("hours", 0.0))
                for alloc in allocations_by_lot.get(lot_id, [])
                if str(alloc.get("date", "")) <= deadline_text
            )
            if deadline_remaining <= _EXPIRATION_EPSILON:
                continue
            event_from(
                effective.isoformat(),
                str(lot.get("category")),
                "availability_only",
                -deadline_remaining,
                "availability",
                lot.get("id"),
                None,
                extra={"lot_deadline": deadline_text, "action": action},
            )
            availability_lots.append(
                {
                    "category": str(lot.get("category")),
                    "lot_id": lot_id,
                    "hours": float(lot.get("hours", 0.0)),
                    "deadline": deadline_text,
                    "first_ineligible": effective.isoformat(),
                    "deadline_remaining": deadline_remaining,
                }
            )

    # Derived credit-cap reductions (D2): the synthetic boundary loss lands
    # on the opening of the next period and carries its deterministic derived
    # origin (the boundary date), never a fabricated transaction id.
    for movement in cap_movements:
        reduction = float(movement.get("reduction", 0.0))
        if reduction <= _STREAM_EPSILON:
            continue
        effective = _parse_iso_date(str(movement.get("effective_date", "")))
        if effective > horizon:
            continue
        event_from(
            effective.isoformat(),
            "credit",
            "forfeited",
            -reduction,
            "credit-cap",
            None,
            None,
            extra={"boundary": movement.get("boundary"), "cap": movement.get("cap")},
        )

    events.sort(key=lambda event: (event["date"], event["category"], event["kind"], str(event["transaction_id"] or "")))

    # The PPL window evidence and the derived-FMLA contribution map come
    # from the caller's own parental report (H-8: this function never
    # computes a parental report itself, so it contains exactly one
    # expiration synchronization).
    if ppl_windows is None:
        ppl_windows = []
    ppl_week: float | None = None
    has_parental = (
        bool(ppl_windows)
        or any(transaction.get("category") in {"ppl", "fmla"} for transaction in work.get("transactions", []))
        or getattr(work, "entitlement_history", None)
    )
    if has_parental:
        from .parental import weekly_hours

        ppl_week = float(weekly_hours(getattr(work, "config", work.get("snapshot_rules"))))
    if ppl_derived_fmla is None:
        ppl_derived_fmla = {}

    return {
        "horizon": horizon.isoformat(),
        "today": today_iso,
        "status": cap_status or "ok",
        "opening": opening,
        "events": events,
        "availability_lots": availability_lots,
        "ppl_windows": ppl_windows,
        "ppl_week": ppl_week,
        "ppl_derived_fmla": ppl_derived_fmla,
    }


def _movements_for_range(
    activity: dict[str, Any],
    start: str,
    end: str,
    *,
    include_rows: bool = True,
) -> dict[str, Any]:
    """The per-category movement breakdown of one inclusive date range.

    Slices the once-resolved ``resolve_accounting_activity`` stream: the
    range opening is the stream's running balance before the range, the
    ledger closing follows the bucket identity, and the availability-only
    loss is subtracted from the available closing only (clamped at zero, so
    a later ledger row never pushes availability below zero). Tracking
    categories (FMLA) carry ``tracking: true`` and no conservation; PPL
    windows are listed separately. Every entry carries ``net``, the signed
    change of the interval. Returns ``{"movements", "opening_balances",
    "closing_balances"}``; ``closing_balances`` covers every category except
    FMLA (which the parental report owns) with the displayed
    (availability-reduced) balances.
    """
    start_text = _parse_iso_date(start).isoformat()
    end_text = _parse_iso_date(end).isoformat()
    events = activity.get("events", [])
    opening = activity.get("opening", {})

    ledger: dict[str, float] = {category: 0.0 for category in TRANSACTION_CATEGORIES}
    tracked: dict[str, float] = {category: 0.0 for category in TRANSACTION_CATEGORIES}
    for category in TRANSACTION_CATEGORIES:
        ledger[category] = float(opening.get(category, 0.0))

    # The availability reduction matches ``calculate_balances`` exactly: for
    # every expired warn-only lot, its remaining hours at the boundary
    # (original hours minus every disposal dated on or before it) leave the
    # available balance. The availability-only EVENT keeps the deadline-time
    # amount in the movement breakdown; a later disposal lowers the ledger
    # and therefore the reduction, never below zero.
    availability_lots = activity.get("availability_lots") or []
    # A linked forced decrease is a lot disposal too: the engine allocates
    # it against the lot exactly like a use, payout or forfeiture, so the
    # availability reduction must count it (H-8). Matching uses the raw
    # direction the event carries, not its movement bucket.
    _DISPOSAL_DIRECTIONS = frozenset({"used", "expired", "forfeited", "paid_out", "forced_decrease"})

    def availability_reduction(boundary: str, category: str) -> float:
        total = 0.0
        for lot in availability_lots:
            if lot.get("category") != category or lot.get("first_ineligible", "") > boundary:
                continue
            disposed = sum(
                event["hours"]
                for event in events
                if event.get("lot_id") == lot.get("lot_id")
                and event.get("direction") in _DISPOSAL_DIRECTIONS
                and event["date"] <= boundary
            )
            # Disposal event hours are signed negative; the lot's remaining
            # at the boundary is its hours plus those signed effects.
            total += max(0.0, float(lot.get("hours", 0.0)) + disposed)
        return total

    def available_value(category: str, boundary: str) -> float:
        # The availability-only loss subtracts only from the available
        # closing; the per-lot reduction makes it match calculate_balances
        # even when a recorded disposal lands after the deadline.
        return ledger[category] - availability_reduction(boundary, category)

    # The range opening: the stream's running balance before the range.
    for event in events:
        if event["date"] >= start_text:
            break  # events are date-sorted
        if event.get("tracking"):
            tracked[event["category"]] += event["hours"]
        elif event["kind"] != "availability_only":
            ledger[event["category"]] += event["hours"]

    openings = {category: ledger[category] for category in ledger}
    buckets: dict[str, dict[str, float]] = {}
    rows_by_category: dict[str, list[dict[str, Any]]] = {}
    fmla_used_in_range = 0.0
    for event in events:
        if event["date"] < start_text:
            continue
        if event["date"] > end_text:
            break  # events are date-sorted
        category = event["category"]
        kind = event["kind"]
        if event.get("tracking"):
            tracked[category] += event["hours"]
            if category == "fmla":
                fmla_used_in_range += -event["hours"]
            continue  # tracking rows stay out of the bucket breakdown
        if kind == "availability_only":
            # The event itself is only a movement record; the running
            # availability is derived from the lot records above.
            pass
        else:
            ledger[category] += event["hours"]
        bucket = buckets.setdefault(category, {name: 0.0 for name in MOVEMENT_KINDS})
        if kind in bucket:
            # The aggregated breakdown stores magnitudes: the loss buckets are
            # positive and the conservation identity subtracts them (closing =
            # opening + earned + adjustment - used - expired - forfeited
            # - paid_out); adjustment keeps its sign. Event rows stay signed.
            if kind in {"earned", "adjustment"}:
                bucket[kind] += event["hours"]
            else:
                bucket[kind] += -event["hours"]
        if include_rows and kind in bucket:
            rows_by_category.setdefault(category, []).append(
                {
                    "date": event["date"],
                    "kind": kind,
                    "hours": event["hours"],
                    "origin": event["origin"],
                    "transaction_id": event["transaction_id"],
                    "source_leave_year": event["source_leave_year"],
                    "status": event["status"],
                    "scheduled": event["scheduled"],
                    "basis": event["basis"],
                }
            )

    movements: dict[str, dict[str, Any]] = {}
    for category, bucket in buckets.items():
        entry: dict[str, Any] = {
            **bucket,
            "opening": openings.get(category, 0.0),
            "closing": ledger[category],
            "available_closing": available_value(category, end_text),
            # ``net`` is the signed change of the interval, never hours
            # absent (H-8).
            "net": ledger[category] - openings.get(category, 0.0),
        }
        if include_rows:
            entry["rows"] = rows_by_category.get(category, [])
        movements[category] = entry

    # Explicit FMLA rows are tracking: used hours only, no conservation.
    if fmla_used_in_range > _STREAM_EPSILON:
        movements["fmla"] = {
            "used": fmla_used_in_range,
            "tracking": True,
            "net": -fmla_used_in_range,
        }

    # PPL windows: overlapping windows are shown separately, each with its
    # own earned/used/expired figures, never summed as an ordinary bank. The
    # entry appears only when a window actually moves inside the range, so a
    # quiet day never looks active just because windows exist.
    ppl_windows = activity.get("ppl_windows") or []
    window_entries: list[dict[str, Any]] = []
    ppl_available_at_end = 0.0
    if ppl_windows:
        week = float(activity.get("ppl_week") or 0.0)
        active_remainings: list[float] = []
        for window in ppl_windows:
            earned_date = str(window.get("earned_date", ""))
            if not earned_date or earned_date > end_text:
                # A window renders only within its grant bounds: it never
                # appears before its grant date.
                continue
            grant_week = float(window.get("weekly_hours_at_grant", 0.0) or 0.0)
            charge_cap = (
                float(window.get("earned_hours", 0.0) or 0.0) * week / grant_week
                if week > 0 and grant_week > 0
                else 0.0
            )
            uses = window.get("uses", [])
            charged_through_end = sum(
                float(row.get("current_schedule_hours", 0.0)) for row in uses if str(row.get("date", "")) <= end_text
            )
            remaining_at_end = max(0.0, charge_cap - charged_through_end)
            expiration_effective = str(window.get("expiration_effective_date", ""))
            expired = bool(expiration_effective and end_text >= expiration_effective)
            available_at_end = 0.0 if expired else remaining_at_end
            if not expired:
                active_remainings.append(remaining_at_end)
            earned_in_range = (
                float(window.get("earned_hours", 0.0) or 0.0) if start_text <= earned_date <= end_text else 0.0
            )
            used_in_range = sum(float(row["hours"]) for row in uses if start_text <= str(row["date"]) <= end_text)
            expired_in_range = (
                float(window.get("expired_unused_hours", 0.0) or 0.0)
                if start_text <= expiration_effective <= end_text
                else 0.0
            )
            window_entries.append(
                {
                    "source_leave_year": window.get("source_leave_year"),
                    "transaction_id": window.get("transaction_id"),
                    "earned_date": earned_date,
                    "earned": earned_in_range,
                    "used": used_in_range,
                    "expired": expired_in_range,
                    "net": earned_in_range - used_in_range - expired_in_range,
                    "remaining_hours": remaining_at_end,
                    "available_hours": available_at_end,
                    "last_eligible_usage_date": window.get("last_eligible_usage_date"),
                }
            )
        # Overlapping windows provide the minimum remaining allowance, never
        # a sum (parental parity); an expired window is not active.
        ppl_available_at_end = min(active_remainings) if active_remainings else 0.0
        if any(window["earned"] or window["used"] or window["expired"] for window in window_entries):
            # Distinct use events across the windows, so overlapping windows
            # never double-count the same use.
            distinct_uses: dict[tuple, float] = {}
            for window in ppl_windows:
                if str(window.get("earned_date", "")) > end_text:
                    continue
                for use in window.get("uses", []):
                    date_text = str(use.get("date", ""))
                    if not (start_text <= date_text <= end_text):
                        continue
                    key = (str(use.get("transaction_id")), date_text)
                    distinct_uses[key] = float(use.get("hours", 0.0) or 0.0)
            movements["ppl"] = {
                "windows": window_entries,
                "tracking": False,
                "earned": sum(window["earned"] for window in window_entries),
                "used": sum(distinct_uses.values()),
                "expired": sum(window["expired"] for window in window_entries),
            }

    closing_balances: dict[str, float] = {}
    for category in TRANSACTION_CATEGORIES:
        if category == "fmla":
            continue  # the parental report owns the FMLA capacity
        if category == "ppl":
            closing_balances[category] = ppl_available_at_end
            continue
        policy = CATEGORY_POLICIES.get(category)
        if policy is not None and policy.mode == "usage_tracking":
            closing_balances[category] = ledger[category] + tracked[category]
        else:
            closing_balances[category] = available_value(category, end_text)

    return {
        "movements": movements,
        "opening_balances": {category: value for category, value in sorted(openings.items())},
        "closing_balances": {category: value for category, value in sorted(closing_balances.items())},
    }


def add_transaction_to_leave_year(leave_year: dict[str, Any], transaction: Transaction) -> None:
    """Append a validated transaction's JSON-compatible representation."""
    if "transactions" not in leave_year:
        leave_year["transactions"] = []
    leave_year["transactions"].append(transaction.model_dump())


def validate_leave_year(leave_year: dict[str, Any]) -> list[dict[str, Any]]:
    """Return a list of issues found in a leave_year dict.

    Each issue is a dict with keys: 'type', 'path', 'message', and optional 'fix'.
    """
    issues: list[dict[str, Any]] = []
    # check starting balances
    sb = leave_year.get("starting_balances", {})
    if not isinstance(sb, dict):
        issues.append(
            {"type": "starting_balances", "path": "starting_balances", "message": "starting_balances must be a mapping"}
        )

    # check transactions
    for idx, tx in enumerate(leave_year.get("transactions", [])):
        path = f"transactions[{idx}]"
        # date
        date_str = tx.get("date", "")
        try:
            d = _parse_iso_date(date_str)
            normalized = d.isoformat()
            if normalized != date_str:
                issues.append(
                    {
                        "type": "date",
                        "path": path + ".date",
                        "message": f"Non-canonical date: {date_str}",
                        "fix": {"date": normalized},
                    }
                )
        except ValueError:
            # try to normalize; if normalization succeeds, suggest fix
            normalized = _normalize_iso_date(date_str)
            try:
                _ = date.fromisoformat(normalized)
                issues.append(
                    {
                        "type": "date",
                        "path": path + ".date",
                        "message": f"Non-canonical date: {date_str}",
                        "fix": {"date": normalized},
                    }
                )
            except Exception:
                issues.append({"type": "date", "path": path + ".date", "message": f"Invalid date: {date_str}"})

        # category
        cat = tx.get("category")
        if cat not in TRANSACTION_CATEGORIES:
            issues.append({"type": "category", "path": path + ".category", "message": f"Invalid category: {cat}"})

        # direction
        dirn = tx.get("direction")
        if dirn not in TRANSACTION_DIRECTIONS:
            issues.append({"type": "direction", "path": path + ".direction", "message": f"Invalid direction: {dirn}"})
        if cat == "fmla" and dirn != "used":
            issues.append(
                {"type": "direction", "path": path + ".direction", "message": "FMLA_USAGE_ONLY: record used hours only"}
            )
        if cat == "ppl" and dirn not in {"earned", "used"} and tx.get("source") != "expiration-engine":
            issues.append(
                {
                    "type": "direction",
                    "path": path + ".direction",
                    "message": "PPL supports dated earned entitlements and usage only",
                }
            )

        # status
        st = tx.get("status")
        if st not in TRANSACTION_STATUSES:
            issues.append({"type": "status", "path": path + ".status", "message": f"Invalid status: {st}"})

        # hours
        try:
            h = float(tx.get("hours", 0.0))
            if h < 0:
                issues.append({"type": "hours", "path": path + ".hours", "message": f"Negative hours: {h}"})
        except Exception:
            issues.append(
                {"type": "hours", "path": path + ".hours", "message": f"Invalid hours value: {tx.get('hours')}"}
            )

    return issues


def apply_fixes_to_leave_year(leave_year: dict[str, Any], issues: list[dict[str, Any]]) -> dict[str, Any]:
    """Apply automatic fixes suggested in issues and return new leave_year dict."""
    new = dict(leave_year)
    txs = [dict(t) for t in new.get("transactions", [])]
    for issue in issues:
        if issue.get("type") == "date" and issue.get("fix"):
            # path like transactions[3].date
            path = issue["path"]
            m = re.fullmatch(r"transactions\[(\d+)\]\.date", path)
            if m:
                idx = int(m.group(1))
                txs[idx]["date"] = issue["fix"]["date"]

    new["transactions"] = txs
    return new
