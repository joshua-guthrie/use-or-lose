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
from copy import deepcopy
from dataclasses import asdict, dataclass
from datetime import date, datetime

from useorlose.categories import CATEGORY_POLICIES
from useorlose.config_models import project_default_hours
from useorlose.cross_year import AccountingError, read_explicit_ancestors, read_snapshot_year
from useorlose.editing import (
    append_entry,
    correct_entry,
    delete_entry,
    is_editable_day_row,
    is_effective_day_row,
    is_protected,
    parse_write_timestamp,
    replace_day_group,
)
from useorlose.parental import check_parental_write
from useorlose.read_api import dated_balance
from useorlose.storage import dump_store_json
from useorlose.transaction_model import TRANSACTION_DIRECTIONS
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


@dataclass(frozen=True)
class ReviewInputs:
    year: int
    original: dict
    config: dict | None
    linked_years: dict[int, dict]
    review_id: str | None
    timestamp: str
    today: date


def _review_inputs(body: dict) -> ReviewInputs:
    year = _require_int(body, "year")
    files = body.get("files")
    if not isinstance(files, dict) or any(not isinstance(text, str) for text in files.values()):
        raise EditRequestError("INVALID_REQUEST", "files", "files must map store file names to JSON strings.")
    try:
        original = read_snapshot_year(files, year)
        linked_years = read_explicit_ancestors(original, lambda ancestor: read_snapshot_year(files, ancestor))
    except AccountingError as exc:
        raise EditRequestError(exc.code, "year", str(exc).partition(": ")[2]) from exc
    config = json.loads(files["config.json"]) if "config.json" in files else None
    if "config.json" in files and not isinstance(config, dict):
        raise EditRequestError("INVALID_REQUEST", "config", "config.json must decode to a JSON object.")
    review_id, timestamp = body.get("review_id"), body.get("write_timestamp")
    if review_id is None and timestamp is None:
        timestamp = datetime.now().isoformat()
    elif not isinstance(review_id, str) or not isinstance(timestamp, str):
        raise EditRequestError(
            "INVALID_REQUEST", "review_id", "review_id and write_timestamp must be supplied together."
        )
    try:
        today = parse_write_timestamp(timestamp).date()
    except ValueError as exc:
        raise EditRequestError("INVALID_REQUEST", "write_timestamp", str(exc)) from exc
    return ReviewInputs(year, original, config, linked_years, review_id, timestamp, today)


def _review_output(inputs: ReviewInputs, ledger: dict, preview: dict) -> tuple[dict, dict]:
    decision = check_parental_write(
        inputs.original,
        ledger,
        config=inputs.config,
        linked_years=inputs.linked_years,
        today=inputs.today,
        expected_review_id=inputs.review_id,
        acknowledged_review_id=inputs.review_id,
    )
    if decision.hard_blocks:
        issue = decision.hard_blocks[0]
        raise EditRequestError(issue.code, issue.field, issue.message)
    preview.update(review_id=decision.review_id, write_timestamp=inputs.timestamp, questions=[])
    if decision.ledger is None:
        preview["questions"] = [asdict(question) for question in decision.questions]
        return {}, preview
    return {f"leave_years/{inputs.year}.json": dump_store_json(decision.ledger)}, preview


def _day_options(body: dict) -> tuple[dict, dict]:
    _, ledger = _parse_ledger(body)
    date = _require_str(body, "date")
    raw_config = body.get("config")
    defaults = None
    if raw_config is not None:
        if not isinstance(raw_config, str):
            raise AccountingError("INVALID_REQUEST", "config must be a JSON string or null.")
        try:
            decoded = json.loads(raw_config)
        except ValueError as exc:
            raise AccountingError("INVALID_REQUEST", f"config is not valid JSON: {exc}")
        if not isinstance(decoded, dict):
            raise AccountingError("INVALID_REQUEST", "config must decode to a JSON object.")
        defaults = decoded.get("defaults")
    increment = project_default_hours(defaults if isinstance(defaults, dict) else None).time_increment_hours
    # Issue #90: the registry policy decides which categories can be
    # earned. Carryover categories (balance or lot) take Use and Earn;
    # usage-tracking categories record usage only, so the add form hides the
    # direction selector for them. Overtime is the one usage-tracking
    # exception: the established convention (issue #60, the desktop set-day
    # mapping, and the Summary aggregation) records overtime as direction
    # "worked", never "used".
    choices = {
        category: (
            ["worked"]
            if category == "overtime"
            else ["used"]
            if policy.mode == "usage_tracking"
            else ["used", "earned"]
        )
        for category, policy in CATEGORY_POLICIES.items()
    }
    rows = [
        {
            "category": row.get("category", ""),
            "direction": row.get("direction", ""),
            "hours": row.get("hours", 0.0),
            "status": "voided" if row.get("void") or row.get("direction") == "voided" else row.get("status", "planned"),
            "effective": is_effective_day_row(row),
            "editable": _editable(row),
            # Issue #100: the stored comment/description rides along so the
            # edit screen can show it next to each leave instance.
            "description": row.get("description") or "",
        }
        for row in ledger.get("transactions", [])
        if row.get("date") == date
    ]
    return {}, {
        "kind": "day_options",
        "choices": choices,
        "rows": rows,
        # The shared defaults resolve the hour hint; an unusable increment
        # falls back to the 0.25 h default without touching saved config.
        "time_increment_hours": increment,
    }


def _edit_day(body: dict) -> tuple[dict, dict]:
    """Replace one ordinary category+direction group on a date (set-day semantics)."""
    inputs = _review_inputs(body)
    year = inputs.year
    ledger = deepcopy(inputs.original)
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
        raise EditRequestError(
            "NO_EDITABLE_GROUP", "category", "There are no editable entries for this leave category and direction."
        )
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
        generated_elsewhere = [
            tx
            for tx in transactions
            if tx.get("date") == date
            and tx not in editable
            and tx not in protected
            and is_protected(tx, protected_sources=_PROTECTED_SOURCES)
        ]
        return {}, {
            "kind": "mixed_metadata",
            "year": year,
            "date": date,
            "category": category,
            "direction": direction,
            "rows": [dict(tx) for tx in editable],
            # The blocked group's non-editable rows plus the generated
            # activity elsewhere on the date: rendered under "Not part of
            # this change" and never consolidated.
            "protected_rows": [dict(tx) for tx in [*protected, *generated_elsewhere]],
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
        write_timestamp=inputs.timestamp,
    )

    before = sum(float(tx.get("hours", 0.0)) for tx in editable)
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
    return _review_output(inputs, ledger, preview)


def _add_entry(body: dict) -> tuple[dict, dict]:
    """Append one ordinary entry (desktop add semantics)."""
    inputs = _review_inputs(body)
    year = inputs.year
    ledger = deepcopy(inputs.original)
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
        write_timestamp=inputs.timestamp,
    )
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
    return _review_output(inputs, ledger, preview)


def _correction_direction_choices(target: dict | None) -> list[str]:
    """The directions an ordinary row may be changed to (I09 D-C1).

    Use/Earn/Worked/Adjust are the ordinary choices; PPL restricts to
    Use/Earn and FMLA to Use only. A row's existing supported direction is
    shown when it is not itself a new choice, but only so it can stay
    unchanged.
    """
    category = (target or {}).get("category", "")
    if category == "fmla":
        choices = ["used"]
    elif category == "ppl":
        choices = ["used", "earned"]
    else:
        choices = ["used", "earned", "worked", "adjusted"]
    current = (target or {}).get("direction")
    if current in TRANSACTION_DIRECTIONS and current not in choices:
        choices = [*choices, current]
    return choices


def _require_editable_target(ledger: dict, transaction_id: str) -> dict:
    target = next((tx for tx in ledger.get("transactions", []) if tx.get("id") == transaction_id), None)
    if target is None:
        raise EditRequestError("TRANSACTION_NOT_FOUND", "transaction_id", "This entry no longer exists.")
    if not _editable(target):
        raise EditRequestError("ENTRY_NOT_EDITABLE", "transaction_id", "This entry can no longer be changed here.")
    return target


def _correct_options(body: dict) -> tuple[dict, dict]:
    year, ledger = _parse_ledger(body)
    transaction_id = _require_str(body, "transaction_id")
    target = _require_editable_target(ledger, transaction_id)
    return {}, {
        "kind": "correct_options",
        "year": year,
        "transaction_id": transaction_id,
        "directions": _correction_direction_choices(target),
    }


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
    target = _require_editable_target(ledger, transaction_id)
    if direction is not None and direction != target.get("direction"):
        if direction not in _correction_direction_choices(target):
            raise EditRequestError(
                "INVALID_DIRECTION",
                "direction",
                "This direction is not available for this entry.",
            )
    # The I12-01 portable parental write guard: PPL and FMLA date and
    # direction changes stay locked until that milestone clears.
    if target.get("category") in ("ppl", "fmla") and (
        (date is not None and date != target.get("date"))
        or (direction is not None and direction != target.get("direction"))
    ):
        changed_field = "date" if (date is not None and date != target.get("date")) else "direction"
        raise EditRequestError(
            "PARENTAL_FIELD_LOCKED",
            changed_field,
            "PPL and FMLA dates and directions cannot be changed here yet.",
        )
    correct_entry(
        ledger,
        transaction_id=transaction_id,
        hours=hours,
        reason=sanitize_text(reason, field_name="reason"),
        date=date,
        category=category,
        direction=direction,
    )
    files = {f"leave_years/{year}.json": dump_store_json(ledger)}
    preview = {
        "kind": "correct_entry",
        "year": year,
        "transaction_id": transaction_id,
        "hours": hours,
        "reason": reason,
        "corrected": next((tx for tx in ledger["transactions"] if tx.get("id") == transaction_id), None),
    }
    return files, preview


def _balance_for(candidate_files: dict, year: int, as_of: str, category: str) -> float | None:
    # The reviewed balances read through the Android six-tier final-period
    # credit (I277); the scope is operation-local, the requested year gates
    # the copy correction, and the candidate store copy is never serialized.
    from useorlose.ledger import android_final_period_credit_scope

    try:
        with android_final_period_credit_scope(target_year=year):
            result = dated_balance(candidate_files, {"year": year, "as_of": as_of}, local_date=as_of)
    except (ValueError, KeyError, TypeError):
        return None
    value = result.get("balances", {}).get(category)
    if not isinstance(value, (int, float)) or not math.isfinite(value):
        return None
    return float(value)


def _delete_entry(body: dict) -> tuple[dict, dict]:
    """Delete one ordinary transaction by id (the CLI's void semantics).

    The preview computes the reviewed post-delete balances on the candidate
    store at two cutoffs (the entry date and the stored leave-year end) via
    the shared read facade; only the edited ledger is returned as a file.
    """
    year, ledger = _parse_ledger(body)
    transaction_id = _require_str(body, "transaction_id")
    raw_files = body.get("files")
    if not isinstance(raw_files, dict) or not all(
        isinstance(name, str) and isinstance(text, str) for name, text in raw_files.items()
    ):
        raise AccountingError("INVALID_REQUEST", "files must map store file names to JSON strings.")
    target = _require_editable_target(ledger, transaction_id)
    category = target.get("category")
    entry_date = target.get("date")
    delete_entry(ledger, transaction_id=transaction_id)
    try:
        candidate_files = {name: json.loads(text) for name, text in raw_files.items()}
    except ValueError as exc:
        raise AccountingError("INVALID_REQUEST", f"files contains invalid JSON: {exc}") from exc
    # Balance reads mutate their snapshot (synthesized accruals); compute on
    # a copy and serialize only the deleted ledger, never read adjustments.
    candidate_files[f"leave_years/{year}.json"] = deepcopy(ledger)
    leave_year_end = ledger.get("leave_year_end")
    entry_balance = _balance_for(candidate_files, year, entry_date, category) if entry_date else None
    year_end_balance = _balance_for(candidate_files, year, leave_year_end, category) if leave_year_end else None
    files = {f"leave_years/{year}.json": dump_store_json(ledger)}
    preview = {
        "kind": "delete_entry",
        "year": year,
        "transaction_id": transaction_id,
        "category": category,
        "entry_date": entry_date,
        "entry_date_balance": entry_balance,
        "leave_year_end": leave_year_end,
        "year_end_balance": year_end_balance,
    }
    return files, preview


_OPERATIONS = {
    "day_options": _day_options,
    "edit_day": _edit_day,
    "add_entry": _add_entry,
    "correct_options": _correct_options,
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
