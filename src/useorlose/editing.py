"""Shared write-side day-editing operations.

Pure standard library, importable by the CLI on desktop and by the Android
app: the ledger mutations behind ``add`` and ``set-day`` live in exactly one
place. Row construction delegates to ``ledger.create_transaction``.

``replace_day_group`` reproduces the CLI's ``set-day`` semantics when
``match_direction`` is None (the category-wide replacement) and the phone
editor's group semantics when a direction is supplied (one leave type +
direction only). ``append_entry`` reproduces the CLI's ``add`` row append.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from datetime import date as _date
from datetime import datetime
from datetime import datetime as _datetime
from typing import Any

from .categories import CATEGORY_POLICIES
from .cross_year import AccountingError
from .expirations import ExpirationProposalError, expiration_rules, extension_proposal, synchronize_expirations
from .ledger import (
    _parse_iso_date,
    add_transaction_to_leave_year,
    calculate_balances,
    create_transaction,
    ensure_automatic_accruals,
    upsert_accrual_rate_change,
)
from .transaction_effects import transaction_is_effective
from .transaction_model import Transaction


def parse_write_timestamp(value: str) -> datetime:
    if not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(?:\.[0-9]{1,6})?", value):
        raise ValueError("write_timestamp must be a local ISO datetime with seconds and no UTC offset.")
    return datetime.fromisoformat(value)


def is_protected(tx: Mapping[str, Any], *, protected_sources: set[str] | None = None) -> bool:
    """Rows a replacement never consolidates."""
    return (
        tx.get("carryover_generated") is True
        or tx.get("source") == "expiration-rollover"
        or tx.get("source") in (protected_sources or set())
    )


def is_effective_day_row(tx: Mapping[str, Any]) -> bool:
    return tx.get("direction") != "voided" and transaction_is_effective(tx)


def is_editable_day_row(tx: Mapping[str, Any], *, protected_sources: set[str] | None = None) -> bool:
    return not is_protected(tx, protected_sources=protected_sources) and is_effective_day_row(tx)


def replace_day_group(
    ledger: dict,
    *,
    date: str,
    category: str,
    direction: str,
    hours: float,
    comment: str | None,
    status: str = "reconciled",
    source: str = "set-day",
    match_direction: str | None = None,
    protected_sources: set[str] | None = None,
    write_timestamp: str | None = None,
) -> dict[str, Any]:
    """Replace matching day entries with one new row (none when hours is 0).

    ``match_direction`` is None for the CLI's category-wide replacement and
    a concrete direction for the phone editor's group scope. Protected rows
    are reported but never removed. A ``None`` comment keeps the first
    non-empty description of the replaced rows, matching the CLI. The id
    pool includes the removed rows so a created id advances past them.
    """
    transactions = ledger.setdefault("transactions", [])
    matching = [
        tx
        for tx in transactions
        if tx.get("date") == date
        and tx.get("category") == category
        and (match_direction is None or tx.get("direction") == match_direction)
    ]
    if match_direction is None:
        replaced = [tx for tx in matching if not is_protected(tx, protected_sources=protected_sources)]
    else:
        replaced = [tx for tx in matching if is_editable_day_row(tx, protected_sources=protected_sources)]
    protected = [tx for tx in matching if tx not in replaced]
    existing_comment = next(
        (str(tx.get("description", "")).strip() for tx in replaced if str(tx.get("description", "")).strip()),
        "",
    )
    description = existing_comment if comment is None else comment
    removed_ids = [str(tx.get("id", "")) for tx in replaced]
    existing_ids = [str(tx.get("id", "")) for tx in transactions]
    transactions[:] = [tx for tx in transactions if tx not in replaced]
    created_ids: list[str] = []
    if hours > 0:
        row = create_transaction(
            date=date,
            category=category,
            direction=direction,
            hours=hours,
            description=description,
            status=status,
            source=source,
            existing_ids=existing_ids,
            write_timestamp=write_timestamp,
        )
        add_transaction_to_leave_year(ledger, row)
        created_ids.append(row.id)
    return {
        "removed_transaction_ids": removed_ids,
        "created_transaction_ids": created_ids,
        "comment": description,
        "replaced_rows": replaced,
        "protected_rows": protected,
    }


class _CorrectionDateError(AccountingError):
    def __init__(self, code: str, message: str):
        super().__init__(code, message)
        self.field = "date"


def validate_correction_date(ledger: Mapping[str, Any], date: str) -> None:
    """Require a supplied correction date to stay within its ledger's stored bounds."""
    try:
        stored_start, stored_end = ledger["leave_year_start"], ledger["leave_year_end"]
        start, end = _date.fromisoformat(stored_start), _date.fromisoformat(stored_end)
        if start.isoformat() != stored_start or end.isoformat() != stored_end or start > end:
            raise ValueError("Noncanonical or inverted leave-year bounds")
    except (KeyError, TypeError, ValueError):
        raise _CorrectionDateError(
            "LEAVE_YEAR_BOUNDS_UNAVAILABLE",
            "The stored leave-year dates are unavailable. The entry date was not changed.",
        ) from None

    if not start <= _parse_iso_date(date) <= end:
        raise _CorrectionDateError(
            "DATE_OUTSIDE_LEAVE_YEAR",
            "The corrected date must be within this entry's leave year. "
            "To use a different leave year, add the entry there and review this entry separately.",
        )


def correct_entry(
    ledger: dict,
    *,
    transaction_id: str,
    hours: float,
    reason: str,
    date: str | None = None,
    category: str | None = None,
    direction: str | None = None,
) -> dict:
    """Update one ordinary transaction in place, retaining only its final values.

    Mirrors the CLI's ``correct`` semantics: the replacement row keeps the
    original id, records the corrected values and the reason, and revalidates
    through the pure Transaction model. Generated carryover rows are refused.
    """
    transactions = ledger.setdefault("transactions", [])
    orig = next((tx for tx in transactions if tx.get("id") == transaction_id), None)
    if orig is None:
        raise AccountingError("TRANSACTION_NOT_FOUND", f"Transaction {transaction_id} not found")
    if orig.get("carryover_generated") or orig.get("source") == "expiration-rollover":
        raise AccountingError(
            "CONFLICTING_CARRYOVER",
            "Correct the original source entitlement, then reconcile its carryover chain",
        )
    if date is not None:
        validate_correction_date(ledger, date)
    updated = Transaction.model_validate(
        {
            **orig,
            "date": orig["date"] if date is None else date,
            "category": category or orig["category"],
            "direction": direction or orig["direction"],
            "hours": hours,
            "description": reason,
            "status": "reconciled",
            "source": "correction",
            "updated_at": datetime.now().isoformat(),
        }
    ).model_dump()
    if updated["category"] == "ppl" and updated["direction"] == "earned" and updated["date"] != orig["date"]:
        for key in ("expiration_date", "original_expiration_date", "expiration_pay_period", "original_earned_date"):
            updated.pop(key, None)
    orig.clear()
    orig.update(updated)
    return {"transaction_id": transaction_id, "transaction": updated}


def delete_entry(ledger: dict, *, transaction_id: str) -> dict:
    """Delete one ordinary transaction. Generated carryover rows are refused."""
    transactions = ledger.setdefault("transactions", [])
    target = next((tx for tx in transactions if tx.get("id") == transaction_id), None)
    if target is None:
        raise AccountingError("TRANSACTION_NOT_FOUND", f"Transaction {transaction_id} not found")
    if target.get("carryover_generated") or target.get("source") == "expiration-rollover":
        raise AccountingError(
            "CONFLICTING_CARRYOVER",
            "Void the original source entitlement, then reconcile its carryover chain",
        )
    transactions.remove(target)
    return {"transaction_id": transaction_id}


def force_balance_entry(
    ledger: dict,
    *,
    date: str,
    category: str,
    hours: float,
    comment: str,
    calculation_ledger: dict[str, Any] | None = None,
) -> dict:
    """Force one category balance as of a date (the CLI's force-balance core).

    Replaces the prior forced row for that date and category with one
    increase or decrease row whose magnitude is the difference between the
    target and the computed balance. A zero target on an accrual day is
    exact because the accrual is part of the computed balance.

    ``calculation_ledger`` is an optional detached copy the previous balance
    is computed against (I277: the Android bridge supplies a copy that has
    the standard final-period read correction applied); the default keeps the
    existing behavior of computing against ``ledger`` itself. Only the
    adjustment row is ever appended to ``ledger``.
    """
    if category not in CATEGORY_POLICIES:
        raise AccountingError("INVALID_CATEGORY", "category", f"Invalid category: {category}.")
    if category in {"ppl", "fmla"}:
        raise AccountingError(
            "INVALID_CATEGORY",
            "category",
            "PPL/FMLA balances cannot be forced; correct the original dated entitlement or usage.",
        )
    if hours < 0:
        raise AccountingError("INVALID_HOURS", "hours", "Forced balance must be zero or positive.")
    if not comment:
        raise AccountingError("INVALID_REQUEST", "comment", "A comment is required for a forced balance.")

    transactions = ledger.setdefault("transactions", [])
    replaced_ids = [
        str(tx.get("id", ""))
        for tx in transactions
        if not tx.get("void")
        and tx.get("source") == "forced-balance"
        and tx.get("date") == date
        and tx.get("category") == category
    ]
    if replaced_ids:
        transactions[:] = [tx for tx in transactions if str(tx.get("id", "")) not in replaced_ids]
        if calculation_ledger is not None:
            # The basis must exclude exactly the same replaced rows as the
            # output, otherwise repeating a Force Balance would treat the
            # soon-to-be-removed adjustment as earned and drop it (I277-REV-03).
            calculation_ledger["transactions"] = [
                tx for tx in calculation_ledger.get("transactions", []) if str(tx.get("id", "")) not in replaced_ids
            ]

    basis = ledger if calculation_ledger is None else calculation_ledger
    previous_balance = float(calculate_balances(basis, until_date=date).get(category, 0.0))
    adjustment = float(hours) - previous_balance
    transaction_id = None
    if abs(adjustment) > 0.000001:
        row = create_transaction(
            date=date,
            category=category,
            direction="forced_increase" if adjustment > 0 else "forced_decrease",
            hours=abs(adjustment),
            description=comment,
            status="reconciled",
            source="forced-balance",
            existing_ids=[str(tx.get("id", "")) for tx in transactions],
        )
        add_transaction_to_leave_year(ledger, row)
        transaction_id = row.id
    return {
        "transaction_id": transaction_id,
        "previous_balance": previous_balance,
        "adjustment": adjustment,
        "replaced_transaction_ids": replaced_ids,
    }


def change_accrual_rate(
    ledger: dict,
    *,
    category: str,
    effective_date: str,
    hours_per_pay_period: float,
    reason: str,
    config: dict | None = None,
) -> dict:
    """Change one accrual rate from a date forward and reseed the rows.

    The optional config carries the standard-schedule profile so re-rated and
    reseeded rows keep the correct credited amount per period (ten hours in
    the covered year's final full period).
    """
    result = upsert_accrual_rate_change(
        ledger,
        category=category,
        effective_date=effective_date,
        hours_per_pay_period=hours_per_pay_period,
        reason=reason,
        config=config,
    )
    added = ensure_automatic_accruals(ledger, str(ledger["leave_year_end"]), config=config)
    return {**result, "automatic_accruals_posted": added}


def correct_starting_balance(
    ledger: dict,
    *,
    category: str,
    hours: float,
    reason: str,
) -> dict:
    """Set one starting balance, retaining only the final value."""
    if category in {"ppl", "fmla"} and hours != 0:
        raise AccountingError(
            "INVALID_CATEGORY",
            "category",
            "PPL/FMLA have no undated starting credit; record a dated PPL earned entitlement or FMLA usage",
        )
    if category not in CATEGORY_POLICIES:
        raise AccountingError(
            "INVALID_CATEGORY",
            "category",
            f"Invalid category: {category}. Valid categories: {', '.join(CATEGORY_POLICIES)}.",
        )
    if hours < 0:
        raise AccountingError("INVALID_HOURS", "hours", "--hours must be zero or positive.")
    if not reason:
        raise AccountingError("INVALID_REQUEST", "reason", "--reason is required.")
    if ledger.get("initialization", {}).get("mode") == "carryover":
        raise AccountingError(
            "CONFLICTING_CARRYOVER",
            "Correct source balances and reconcile generated carryover; manual starting-balance edits cannot replace linked openings",
        )
    starting_balances = ledger.setdefault("starting_balances", {})
    old_hours = float(starting_balances.get(category, 0.0))
    starting_balances[category] = float(hours)
    carryover = ledger.setdefault("carryover_from_previous_year", {})
    old_carryover = carryover.get(category)
    carryover_updated = False
    if old_carryover is not None and float(old_carryover) == old_hours:
        carryover[category] = float(hours)
        carryover_updated = True
    return {
        "old_hours": old_hours,
        "new_hours": float(hours),
        "carryover_updated": carryover_updated,
    }


def extend_expiring_lot(
    ledger: dict,
    *,
    config: dict,
    transaction_id: str,
    new_date: str,
    reason: str,
) -> dict:
    """Extend one eligible earned lot (the CLI's expiration-extend core).

    Records the previous deadline on the first extension, appends the
    reviewed extension history, and updates exactly the extension fields.
    Eligibility and the D15 unusual-date limit delegate to the shared
    ``extension_proposal`` validator, so the CLI, the Android maintenance
    bridge and the read-side guardrails all apply the same rule.
    """
    if not reason.strip():
        raise AccountingError("INVALID_REQUEST", "reason", "--reason is required.")
    from .storage import load_json  # noqa: F401  (kept import-free at runtime)
    from .transaction_model import Transaction as _T  # noqa: F401

    synchronize_expirations(ledger, config)
    found = next(
        (tx for tx in ledger.get("transactions", []) if str(tx.get("id")) == transaction_id and not tx.get("void")),
        None,
    )
    if found is None:
        raise AccountingError("TRANSACTION_NOT_FOUND", f"Transaction not found: {transaction_id}")
    category = str(found.get("category", ""))
    rule = expiration_rules(config).get(category, {})
    try:
        proposal = extension_proposal(found, rule, ledger, new_date)
    except ExpirationProposalError as exc:
        raise AccountingError(exc.code, exc.field, str(exc)) from None
    current = _parse_iso_date(proposal["current_expiration_date"])
    extended = _parse_iso_date(proposal["proposed_expiration_date"])
    found.setdefault("original_expiration_date", current.isoformat())
    found.setdefault("expiration_extensions", []).append(
        {
            "previous_expiration_date": current.isoformat(),
            "new_expiration_date": extended.isoformat(),
            "reason": reason.strip(),
            "approved_at": _datetime.now().isoformat(),
        }
    )
    found["expiration_date"] = extended.isoformat()
    found["expiration_pay_period"] = None
    found["expiration_extension_reason"] = reason.strip()
    found["expiration_extended_at"] = _datetime.now().isoformat()
    found["extension_approved_in_leave_year"] = ledger.get("leave_year")
    synchronize_expirations(ledger, config)
    return {
        "transaction_id": transaction_id,
        "category": category,
        "previous_expiration_date": current.isoformat(),
        "new_expiration_date": extended.isoformat(),
        "reason": reason.strip(),
        "unusual": proposal["unusual"],
        "standard_deadline": proposal["standard_deadline"],
        "maximum_expiration_date": proposal["maximum_expiration_date"],
    }


def append_entry(
    ledger: dict,
    *,
    date: str,
    category: str,
    direction: str,
    hours: float,
    comment: str = "",
    status: str = "planned",
    source: str = "manual",
    existing_ids: list[str] | None = None,
    write_timestamp: str | None = None,
) -> str:
    """Append one ordinary entry and return the created transaction id."""
    transactions = ledger.setdefault("transactions", [])
    ids = existing_ids if existing_ids is not None else [str(tx.get("id", "")) for tx in transactions]
    row = create_transaction(
        date=date,
        category=category,
        direction=direction,
        hours=hours,
        description=comment,
        status=status,
        source=source,
        existing_ids=ids,
        write_timestamp=write_timestamp,
    )
    add_transaction_to_leave_year(ledger, row)
    return row.id
