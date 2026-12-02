"""Android write-side day-editing adapter over the approved desktop semantics.

Mirrors the CLI writes for the phone without importing the CLI stack
(typer, rich): ``edit_day`` follows the shared ``useorlose.editing`` operations
``_set_day_values`` scoped to one category+direction group, and ``add_entry``
follows ``add``. Row shape and validation mirror the desktop ``Transaction``
model dump; IDs and direction/status/category rules delegate to the bundled
pure modules. The final store publish remains the Kotlin I04 writer.
"""

from __future__ import annotations

import json
import math

from useorlose.cross_year import AccountingError
from useorlose.editing import (
    append_entry,
    correct_entry,
    delete_entry,
    is_editable_day_row,
    is_effective_day_row,
    replace_day_group,
)
from useorlose.transaction_model import TRANSACTION_CATEGORIES
from useorlose.validation import sanitize_text

SCHEMA_VERSION = 1

# Rows the day editor never consolidates: generated carryover/expiration
# provenance and system-generated records stay as separate activity.
_PROTECTED_SOURCES = {"auto_accrual", "forced-balance", "expiration-engine"}


class EditRequestError(AccountingError):
    def __init__(self, code: str, field: str, message: str):
        super().__init__(code, message)
        self.field = field


def _error(code: str, field: str, message: str) -> str:
    return json.dumps(
        {
            "schema_version": SCHEMA_VERSION,
            "ok": False,
            "error": {"code": code, "field": field, "message": message},
        },
        sort_keys=True,
    )


def _require_str(body: dict, field: str) -> str:
    value = body.get(field)
    if not isinstance(value, str):
        raise AccountingError("INVALID_REQUEST", f"{field} must be a string.")
    return value


def _require_int(body: dict, field: str) -> int:
    value = body.get(field)
    if isinstance(value, bool) or not isinstance(value, int):
        raise AccountingError("INVALID_REQUEST", f"{field} must be an integer.")
    return value


def _require_number(body: dict, field: str) -> float:
    value = body.get(field)
    try:
        number = float(value)
    except (TypeError, ValueError) as exc:
        raise AccountingError("INVALID_REQUEST", f"{field} must be a number.") from exc
    if not math.isfinite(number):
        raise AccountingError("INVALID_REQUEST", f"{field} must be finite.")
    return number


def _parse_ledger(body: dict) -> tuple[int, dict]:
    year = _require_int(body, "year")
    raw = body.get("ledger")
    if not isinstance(raw, str):
        raise AccountingError("INVALID_REQUEST", "ledger must be the leave-year JSON string.")
    try:
        parsed = json.loads(raw)
    except ValueError as exc:
        raise AccountingError("INVALID_REQUEST", f"ledger is not valid JSON: {exc}") from exc
    if not isinstance(parsed, dict):
        raise AccountingError("INVALID_REQUEST", "ledger must decode to a JSON object.")
    if parsed.get("leave_year") != year:
        raise EditRequestError("YEAR_MISMATCH", "year", "The ledger does not match the requested leave year.")
    return year, parsed


def _editable(tx: dict) -> bool:
    return is_editable_day_row(tx, protected_sources=_PROTECTED_SOURCES)


def _day_options(body: dict) -> tuple[dict, dict]:
    _, ledger = _parse_ledger(body)
    date = _require_str(body, "date")
    choices = {category: ["used"] if category == "fmla" else ["used", "earned"] for category in TRANSACTION_CATEGORIES}
    rows = [
        {
            "category": row.get("category", ""),
            "direction": row.get("direction", ""),
            "hours": row.get("hours", 0.0),
            "status": "voided" if row.get("void") or row.get("direction") == "voided" else row.get("status", "planned"),
            "effective": is_effective_day_row(row),
            "editable": _editable(row),
        }
        for row in ledger.get("transactions", [])
        if row.get("date") == date
    ]
    return {}, {"kind": "day_options", "choices": choices, "rows": rows}


def _edit_day(body: dict) -> tuple[dict, dict]:
    """Replace one ordinary category+direction group on a date (set-day semantics)."""
    year, ledger = _parse_ledger(body)
    date = _require_str(body, "date")
    category = _require_str(body, "category")
    direction = _require_str(body, "direction")
    hours = _require_number(body, "hours")
    comment = body.get("comment")
    if comment is not None and not isinstance(comment, str):
        raise AccountingError("INVALID_REQUEST", "comment must be a string or null.")
    if hours < 0:
        raise EditRequestError("INVALID_HOURS", "hours", "Hours must be zero or positive.")

    transactions = ledger.setdefault("transactions", [])
    group = [
        tx
        for tx in transactions
        if tx.get("date") == date and tx.get("category") == category and tx.get("direction") == direction
    ]
    editable = [tx for tx in group if _editable(tx)]
    if not editable:
        raise EditRequestError("NO_EDITABLE_GROUP", "category", "This group has no editable entries.")
    protected = [tx for tx in group if tx not in editable]

    # Consolidation is only safe when the editable rows agree on stored
    # metadata; otherwise the review routes to individual correction (I09).
    metadata = {
        (
            str(tx.get("status", "")),
            str(tx.get("source", "")),
            str(tx.get("description", "")).strip(),
        )
        for tx in editable
    }
    if len(metadata) > 1:
        return {}, {
            "kind": "mixed_metadata",
            "year": year,
            "date": date,
            "category": category,
            "direction": direction,
            "rows": [dict(tx) for tx in editable],
            "protected_rows": [dict(tx) for tx in protected],
        }

    if comment is not None:
        comment = sanitize_text(comment, field_name="comment")
    outcome = replace_day_group(
        ledger,
        date=date,
        category=category,
        direction=direction,
        hours=hours,
        comment=comment,
        match_direction=direction,
        protected_sources=_PROTECTED_SOURCES,
    )

    before = sum(float(tx.get("hours", 0.0)) for tx in editable)
    files = {f"leave_years/{year}.json": json.dumps(ledger, sort_keys=True)}
    preview = {
        "kind": "edit_day",
        "year": year,
        "date": date,
        "category": category,
        "direction": direction,
        "before_hours": before,
        "after_hours": hours if hours > 0 else 0.0,
        "removed_transaction_ids": outcome["removed_transaction_ids"],
        "created_transaction_ids": outcome["created_transaction_ids"],
        "comment": outcome["comment"],
        "protected_rows": [dict(tx) for tx in protected],
    }
    return files, preview


def _add_entry(body: dict) -> tuple[dict, dict]:
    """Append one ordinary entry (desktop add semantics)."""
    year, ledger = _parse_ledger(body)
    date = _require_str(body, "date")
    category = _require_str(body, "category")
    direction = _require_str(body, "direction")
    hours = _require_number(body, "hours")
    description = sanitize_text(_require_str(body, "comment"), field_name="comment")
    status = body.get("status") or "planned"
    if not isinstance(status, str):
        raise AccountingError("INVALID_REQUEST", "status must be a string.")
    if hours <= 0:
        raise EditRequestError("INVALID_HOURS", "hours", "Hours must be positive.")

    row_id = append_entry(
        ledger,
        date=date,
        category=category,
        direction=direction,
        hours=hours,
        comment=description,
        status=status,
        source="manual",
    )
    files = {f"leave_years/{year}.json": json.dumps(ledger, sort_keys=True)}
    preview = {
        "kind": "add_entry",
        "year": year,
        "date": date,
        "category": category,
        "direction": direction,
        "hours": hours,
        "comment": description,
        "status": status,
        "created_transaction_ids": [row_id],
    }
    return files, preview


def _correct_entry(body: dict) -> tuple[dict, dict]:
    """Correct one ordinary transaction by id (the CLI's correct semantics)."""
    year, ledger = _parse_ledger(body)
    transaction_id = _require_str(body, "transaction_id")
    hours = _require_number(body, "hours")
    reason = _require_str(body, "reason")
    date = body.get("date")
    if date is not None and not isinstance(date, str):
        raise AccountingError("INVALID_REQUEST", "date must be an ISO date string or null.")
    category = body.get("category")
    if category is not None and not isinstance(category, str):
        raise AccountingError("INVALID_REQUEST", "category must be a string or null.")
    direction = body.get("direction")
    if direction is not None and not isinstance(direction, str):
        raise AccountingError("INVALID_REQUEST", "direction must be a string or null.")
    correct_entry(
        ledger,
        transaction_id=transaction_id,
        hours=hours,
        reason=sanitize_text(reason, field_name="reason"),
        date=date,
        category=category,
        direction=direction,
    )
    files = {f"leave_years/{year}.json": json.dumps(ledger, sort_keys=True)}
    preview = {
        "kind": "correct_entry",
        "year": year,
        "transaction_id": transaction_id,
        "hours": hours,
        "reason": reason,
        "corrected": next((tx for tx in ledger["transactions"] if tx.get("id") == transaction_id), None),
    }
    return files, preview


def _delete_entry(body: dict) -> tuple[dict, dict]:
    """Delete one ordinary transaction by id (the CLI's void semantics)."""
    year, ledger = _parse_ledger(body)
    transaction_id = _require_str(body, "transaction_id")
    delete_entry(ledger, transaction_id=transaction_id)
    files = {f"leave_years/{year}.json": json.dumps(ledger, sort_keys=True)}
    preview = {
        "kind": "delete_entry",
        "year": year,
        "transaction_id": transaction_id,
    }
    return files, preview


_OPERATIONS = {
    "day_options": _day_options,
    "edit_day": _edit_day,
    "add_entry": _add_entry,
    "correct_entry": _correct_entry,
    "delete_entry": _delete_entry,
}


def edit(payload: str) -> str:
    """Run one editing preview and return the candidate files plus the preview."""
    try:
        body = json.loads(payload)
    except (TypeError, ValueError):
        return _error("INVALID_REQUEST", "request", "request must be a UTF-8 JSON string.")
    if not isinstance(body, dict):
        return _error("INVALID_REQUEST", "request", "request must decode to a JSON object.")
    if body.get("schema_version") != SCHEMA_VERSION:
        return _error("INVALID_REQUEST", "schema_version", "Unsupported schema_version.")
    operation = body.get("operation")
    function = _OPERATIONS.get(operation) if isinstance(operation, str) else None
    if function is None:
        return _error("UNKNOWN_OPERATION", "operation", f"Unsupported operation: {operation}.")
    try:
        files, preview = function(body)
    except AccountingError as exc:
        return _error(exc.code, getattr(exc, "field", None) or "request", str(exc))
    except (ValueError, TypeError, KeyError) as exc:
        return _error("INVALID_REQUEST", "request", str(exc))
    return json.dumps(
        {
            "schema_version": SCHEMA_VERSION,
            "ok": True,
            "result": {"files": files, "preview": preview},
        },
        sort_keys=True,
    )


def loaded_modules() -> str:
    """Return the sorted top-level names currently present in sys.modules."""
    import sys

    names = {name.split(".")[0] for name in sys.modules if name}
    return json.dumps(sorted(names), sort_keys=True)
