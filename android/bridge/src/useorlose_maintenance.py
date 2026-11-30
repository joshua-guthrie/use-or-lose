"""Android write-side maintenance adapter over the shared pure core.

Calls the same core functions the CLI uses for carryover status and
acknowledgment (02.02), reconciliation previews, force balance, accrual
changes and starting-balance corrections. This module only parses the
request envelope, composes the pure builders over the store file map, and
formats previews. The final store publish remains the Kotlin I04 writer.
"""

from __future__ import annotations

import json

from useorlose.cross_year import (
    AccountingError,
    acknowledge_carryover,
    carryover_status_for,
    derive_carryover,
    fingerprint,
    replace_generated,
)
from useorlose.editing import (
    change_accrual_rate,
    correct_starting_balance,
    extend_expiring_lot,
    force_balance_entry,
)
from useorlose.validation import sanitize_text

SCHEMA_VERSION = 1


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
    return number


def _parse_files(body: dict) -> dict[str, dict]:
    raw = body.get("files")
    if not isinstance(raw, dict):
        raise AccountingError("INVALID_REQUEST", "files must be an object of JSON strings.")
    files: dict[str, dict] = {}
    for name, text in raw.items():
        if not isinstance(text, str):
            raise AccountingError("INVALID_REQUEST", "File values must be JSON strings.")
        try:
            parsed = json.loads(text)
        except ValueError as exc:
            raise AccountingError("INVALID_REQUEST", f"{name} is not valid JSON.") from exc
        if not isinstance(parsed, dict):
            raise AccountingError("INVALID_REQUEST", f"{name} must decode to a JSON object.")
        files[name] = parsed
    return files


def _config(body: dict) -> dict:
    raw = body.get("config")
    if raw is None:
        return {}
    if not isinstance(raw, str):
        raise AccountingError("INVALID_REQUEST", "config must be a JSON string or null.")
    config = json.loads(raw)
    if not isinstance(config, dict):
        raise AccountingError("INVALID_REQUEST", "config must decode to a JSON object.")
    return config


def _files_out(files: dict[str, dict]) -> dict[str, str]:
    return {name: json.dumps(value, sort_keys=True) for name, value in files.items()}


def _carryover_status(body: dict) -> tuple[dict, dict]:
    files = _parse_files(body)
    config = _config(body)
    year = body.get("year")
    if year is not None:
        year = _require_int(body, "year")
        target = files.get(f"leave_years/{year}.json")
        if target is None:
            raise AccountingError("MISSING_SOURCE_YEAR", f"Leave year {year} is missing from the store")
        source_year = target.get("initialization", {}).get("source_leave_year")
        source = files.get(f"leave_years/{source_year}.json") if isinstance(source_year, int) else None
        rows = [carryover_status_for(target, source, config)]
    else:
        rows = []
        for name in sorted(files):
            if not name.startswith("leave_years/") or not name.endswith(".json"):
                continue
            target = files[name]
            if target.get("initialization", {}).get("mode") != "carryover":
                continue
            source_year = target["initialization"].get("source_leave_year")
            source = files.get(f"leave_years/{source_year}.json") if isinstance(source_year, int) else None
            rows.append(carryover_status_for(target, source, config))
    preview = {
        "kind": "carryover_status",
        "rows": rows,
        "stale": [row for row in rows if row.get("state") == "stale"],
        "broken": [row for row in rows if row.get("state") == "broken"],
    }
    return {}, preview


def _acknowledge_carryover(body: dict) -> tuple[dict, dict]:
    files = _parse_files(body)
    config = _config(body)
    year = _require_int(body, "year")
    target = files.get(f"leave_years/{year}.json")
    if target is None:
        raise AccountingError("MISSING_SOURCE_YEAR", f"Leave year {year} is missing from the store")
    source_year = target.get("initialization", {}).get("source_leave_year")
    source = files.get(f"leave_years/{source_year}.json") if isinstance(source_year, int) else None
    status = carryover_status_for(target, source, config)
    if status.get("state") != "stale":
        raise AccountingError("INVALID_REQUEST", "year", f"The {year} carryover is not stale.")
    updated = acknowledge_carryover(target, status["current_source_fingerprint"])
    files[f"leave_years/{year}.json"] = updated
    preview = {
        "kind": "acknowledge_carryover",
        "year": year,
        "acknowledged_source_fingerprint": status["current_source_fingerprint"],
    }
    return _files_out({f"leave_years/{year}.json": updated}), preview


def _reconcile_preview(body: dict) -> tuple[dict, dict]:
    """Recompute the stale linked successors and refresh only the generated rows."""
    files = _parse_files(body)
    config = _config(body)
    year = _require_int(body, "year")
    target = files.get(f"leave_years/{year}.json")
    if target is None:
        raise AccountingError("MISSING_SOURCE_YEAR", f"Leave year {year} is missing from the store")
    candidates: dict[str, dict] = {}
    affected: list[dict] = []
    current = year
    while True:
        work = files.get(f"leave_years/{current}.json")
        if work is None:
            break
        source_year = work.get("initialization", {}).get("source_leave_year")
        if work.get("initialization", {}).get("mode") != "carryover" or not isinstance(source_year, int):
            break
        source = files.get(f"leave_years/{source_year}.json")
        status = carryover_status_for(work, source, config)
        if status.get("state") not in {"stale", "acknowledged", "broken"}:
            break
        if source is None:
            raise AccountingError("MISSING_SOURCE_YEAR", f"The {current} source ledger is missing")
        derived, summary = derive_carryover(
            source,
            current,
            config,
            start=work.get("leave_year_start"),
            pay_periods=work.get("pay_period_count"),
        )
        refreshed = replace_generated(work, derived, config)
        candidates[f"leave_years/{current}.json"] = refreshed
        affected.append(
            {
                "year": current,
                "source_year": source_year,
                "opening_balances": summary.get("opening_balances", {}),
                "adjustments": summary.get("adjustments", []),
            }
        )
        current = current + 1
    if not candidates:
        raise AccountingError("INVALID_REQUEST", "year", f"No stale carryover found for {year}.")
    preview_fingerprint_value = fingerprint({"candidates": candidates, "sources": files, "config": config})
    preview = {
        "kind": "reconcile_preview",
        "affected_years": affected,
        "preview_fingerprint": preview_fingerprint_value,
    }
    return _files_out(candidates), preview


def _force_balance(body: dict) -> tuple[dict, dict]:
    files = _parse_files(body)
    year = _require_int(body, "year")
    ledger = files.get(f"leave_years/{year}.json")
    if ledger is None:
        raise AccountingError("MISSING_SOURCE_YEAR", f"Leave year {year} is missing from the store")
    date = _require_str(body, "date")
    category = _require_str(body, "category")
    hours = _require_number(body, "hours")
    comment = sanitize_text(_require_str(body, "comment"), field_name="comment")
    outcome = force_balance_entry(ledger, date=date, category=category, hours=hours, comment=comment)
    files[f"leave_years/{year}.json"] = ledger
    preview = {
        "kind": "force_balance",
        "year": year,
        "date": date,
        "category": category,
        "target_hours": hours,
        **outcome,
    }
    return _files_out({f"leave_years/{year}.json": ledger}), preview


def _accrual_change(body: dict) -> tuple[dict, dict]:
    files = _parse_files(body)
    year = _require_int(body, "year")
    ledger = files.get(f"leave_years/{year}.json")
    if ledger is None:
        raise AccountingError("MISSING_SOURCE_YEAR", f"Leave year {year} is missing from the store")
    category = _require_str(body, "category")
    effective_date = _require_str(body, "effective_date")
    hours = _require_number(body, "hours")
    reason = sanitize_text(_require_str(body, "reason"), field_name="reason")
    outcome = change_accrual_rate(
        ledger, category=category, effective_date=effective_date, hours_per_pay_period=hours, reason=reason
    )
    files[f"leave_years/{year}.json"] = ledger
    preview = {
        "kind": "accrual_change",
        "year": year,
        "category": category,
        "effective_date": effective_date,
        "hours": hours,
        **outcome,
    }
    return _files_out({f"leave_years/{year}.json": ledger}), preview


def _starting_balance(body: dict) -> tuple[dict, dict]:
    files = _parse_files(body)
    year = _require_int(body, "year")
    ledger = files.get(f"leave_years/{year}.json")
    if ledger is None:
        raise AccountingError("MISSING_SOURCE_YEAR", f"Leave year {year} is missing from the store")
    category = _require_str(body, "category")
    hours = _require_number(body, "hours")
    reason = sanitize_text(_require_str(body, "reason"), field_name="reason")
    outcome = correct_starting_balance(ledger, category=category, hours=hours, reason=reason)
    files[f"leave_years/{year}.json"] = ledger
    preview = {
        "kind": "starting_balance",
        "year": year,
        "category": category,
        **outcome,
    }
    return _files_out({f"leave_years/{year}.json": ledger}), preview


def _expiration_extend(body: dict) -> tuple[dict, dict]:
    files = _parse_files(body)
    config = _config(body)
    year = _require_int(body, "year")
    ledger = files.get(f"leave_years/{year}.json")
    if ledger is None:
        raise AccountingError("MISSING_SOURCE_YEAR", f"Leave year {year} is missing from the store")
    transaction_id = _require_str(body, "transaction_id")
    new_date = _require_str(body, "new_date")
    reason = sanitize_text(_require_str(body, "reason"), field_name="reason")
    outcome = extend_expiring_lot(
        ledger, config=config, transaction_id=transaction_id, new_date=new_date, reason=reason
    )
    files[f"leave_years/{year}.json"] = ledger
    preview = {"kind": "expiration_extend", "year": year, **outcome}
    return _files_out({f"leave_years/{year}.json": ledger}), preview


def _set_rules(body: dict) -> tuple[dict, dict]:
    """Validate and rewrite the stored config's rules (T-PREF-RULE-01)."""
    raw = body.get("config")
    if not isinstance(raw, str):
        raise AccountingError("INVALID_REQUEST", "config must be the existing config JSON string.")
    config = json.loads(raw)
    if not isinstance(config, dict):
        raise AccountingError("INVALID_REQUEST", "config must decode to a JSON object.")
    rules_patch = body.get("rules")
    if not isinstance(rules_patch, dict):
        raise AccountingError("INVALID_REQUEST", "rules must be an object.")
    updated = dict(config)
    updated_rules = dict(updated.get("rules", {}))
    for category, patch in rules_patch.items():
        if not isinstance(patch, dict):
            raise AccountingError("INVALID_REQUEST", f"rules.{category} must be an object.")
        merged = dict(updated_rules.get(category, {}))
        merged.update(patch)
        updated_rules[category] = merged
    updated["rules"] = updated_rules
    files = {"config.json": json.dumps(updated, sort_keys=True)}
    preview = {"kind": "set_rules", "categories": sorted(rules_patch.keys())}
    return files, preview


def _restore_plan(body: dict, apply: bool):
    """Run the shared import planner for the restore review or the apply (I17)."""
    import hashlib

    from useorlose.importing import plan_import

    files = _parse_files(body)
    archive_raw = body.get("archive")
    if not isinstance(archive_raw, str):
        raise AccountingError("INVALID_REQUEST", "archive must be a JSON string.")
    try:
        archive = json.loads(archive_raw)
    except ValueError as exc:
        raise AccountingError("INVALID_REQUEST", "archive is not valid JSON.") from exc
    mode = body.get("mode", "merge")
    if mode not in {"merge", "replace"}:
        raise AccountingError("INVALID_REQUEST", "mode must be merge or replace.")
    current_identity = body.get("current_identity")
    if not isinstance(current_identity, str):
        current_identity = ""
    archive_identity = body.get("archive_identity")
    if not isinstance(archive_identity, str):
        archive_identity = hashlib.sha256(archive_raw.encode("utf-8")).hexdigest()
    plan = plan_import(
        files,
        archive,
        mode,
        current_identity=current_identity,
        archive_identity=archive_identity,
    )
    if apply and plan.conflicts:
        raise AccountingError("RESTORE_BLOCKED", "request", "The restore plan is blocked by conflicts.")
    summary = plan.summary()
    summary["token"] = plan.preview_fingerprint
    summary["archive_kind"] = "archive"
    if apply:
        writes = {name: json.dumps(payload, sort_keys=True) for name, payload in plan.writes.items()}
    else:
        writes = {}
    return writes, summary


def _repair_plan(body: dict, apply: bool):
    """The legacy-opening repair (T-DATA-REPAIR-01) over the shared
    normalization; preview lists the changed files, apply returns them."""
    files = _parse_files(body)
    from useorlose.storage import remove_legacy_transaction_history

    writes = {}
    preview_rows = []
    for name in sorted(files):
        if not name.startswith("leave_years/") or not name.endswith(".json"):
            continue
        import copy

        ledger = copy.deepcopy(files[name])
        if remove_legacy_transaction_history(ledger):
            writes[name] = json.dumps(ledger, sort_keys=True)
            preview_rows.append({"file": name, "action": "normalize"})
    preview = {
        "kind": "repair",
        "changes": preview_rows,
        "ready": True,
        "token": "repair",
    }
    if not apply:
        writes = {}
    return writes, preview


def _repair_preview(body: dict):
    return _repair_plan(body, apply=False)


def _repair_apply(body: dict):
    return _repair_plan(body, apply=True)


def _restore_preview(body: dict):
    return _restore_plan(body, apply=False)


def _restore_apply(body: dict):
    return _restore_plan(body, apply=True)


_OPERATIONS = {
    "repair_preview": _repair_preview,
    "repair_apply": _repair_apply,
    "restore_preview": _restore_preview,
    "restore_apply": _restore_apply,
    "carryover_status": _carryover_status,
    "expiration_extend": _expiration_extend,
    "set_rules": _set_rules,
    "acknowledge_carryover": _acknowledge_carryover,
    "reconcile_preview": _reconcile_preview,
    "force_balance": _force_balance,
    "accrual_change": _accrual_change,
    "starting_balance": _starting_balance,
}


def maintain(payload: str) -> str:
    """Run one maintenance operation and return the candidate files plus the preview."""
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
