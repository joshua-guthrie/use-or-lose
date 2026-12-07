"""Android maintenance and leave-year export adapter over the shared pure core.

Calls the same core functions the CLI uses for carryover status and
acknowledgment (02.02), reconciliation previews, force balance, accrual
changes and starting-balance corrections. This module only parses the
request envelope, composes the pure builders over the store file map, and
formats previews or encodes a selected stored ledger for export. The final
store publish remains the Kotlin I04 writer.
"""

from __future__ import annotations

import json
import re
from dataclasses import asdict
from datetime import date
from hashlib import sha256

from useorlose.accounting_settings import accounting_settings_view, plan_accounting_settings
from useorlose.cross_year import (
    AccountingError,
    acknowledge_carryover,
    carryover_status_for,
    read_snapshot_year,
    reconciliation_plan_from,
)
from useorlose.editing import (
    change_accrual_rate,
    correct_starting_balance,
    extend_expiring_lot,
    force_balance_entry,
)
from useorlose.parental import WriteIssue
from useorlose.storage import dump_store_json, remove_legacy_transaction_history
from useorlose.validation import sanitize_text

SCHEMA_VERSION = 1


class SettingsRefusal(ValueError):
    def __init__(self, issue: WriteIssue):
        super().__init__(issue.message)
        self.issue = issue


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
    return {name: dump_store_json(value) for name, value in files.items()}


def _changed_ledger(body: dict, year: int, ledger: dict) -> dict[str, str]:
    """Don't turn an accounting no-op into a format-only generation change."""
    name = f"leave_years/{year}.json"
    return {} if ledger == json.loads(body["files"][name]) else {name: dump_store_json(ledger)}


def _leave_year_export(body: dict) -> str:
    year = body.get("year")
    if type(year) is not int:
        return _error("INVALID_REQUEST", "year", "year must be an integer.")
    if not 1 <= year <= 9998:
        return _error("INVALID_YEAR", "year", "Leave-year identifier must be between 1 and 9998.")
    files = body.get("files")
    if not isinstance(files, dict) or any(not isinstance(text, str) for text in files.values()):
        return _error("INVALID_REQUEST", "files", "files must be an object of JSON strings.")

    path = f"leave_years/{year}.json"
    try:
        ledger = read_snapshot_year(files, year)
        # The shared shape check compares values; export also requires integer metadata.
        if type(ledger["leave_year"]) is not int:
            raise AccountingError("INVALID_LEDGER", f"Year metadata does not match {year}.json")
        schema = ledger.get("schema_version", 1)
        if type(schema) is not int or schema != 1:
            raise AccountingError("INVALID_LEDGER", "Unsupported ledger schema_version.")
        start, end = ledger.get("leave_year_start"), ledger.get("leave_year_end")
        try:
            first, last = date.fromisoformat(start), date.fromisoformat(end)
            ordered = first.isoformat() == start and last.isoformat() == end and first <= last
        except (TypeError, ValueError):
            ordered = False
        if not ordered:
            raise AccountingError("INVALID_LEDGER", "Leave-year bounds must be ordered ISO dates (YYYY-MM-DD).")
        text = dump_store_json(ledger)
    except AccountingError as exc:
        return _error(exc.code, path, str(exc))
    except (TypeError, ValueError, OverflowError, RecursionError):
        return _error("INVALID_LEDGER", path, f"Cannot export leave year {year}.")

    return json.dumps({"schema_version": SCHEMA_VERSION, "ok": True, "result": {"text": text}}, sort_keys=True)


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
        raise AccountingError("INVALID_REQUEST", f"The {year} carryover is not stale.")
    updated = acknowledge_carryover(target, status["current_source_fingerprint"])
    files[f"leave_years/{year}.json"] = updated
    preview = {
        "kind": "acknowledge_carryover",
        "year": year,
        "acknowledged_source_fingerprint": status["current_source_fingerprint"],
    }
    return _files_out({f"leave_years/{year}.json": updated}), preview


def _reconcile_preview(body: dict) -> tuple[dict, dict]:
    """Plan the full linked chain and return only the ledgers that change."""
    files = body.get("files")
    if not isinstance(files, dict):
        raise AccountingError("INVALID_REQUEST", "files must be an object of JSON strings.")
    config = _config({"config": files.get("config.json")})
    year = _require_int(body, "year")
    changes, summary = reconciliation_plan_from(
        lambda requested: read_snapshot_year(files, requested),
        lambda requested: f"leave_years/{requested}.json" in files,
        config,
        year,
    )
    return _files_out({f"leave_years/{changed_year}.json": ledger for changed_year, ledger in changes.items()}), {
        "kind": "reconcile_preview",
        **summary,
    }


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
    return _changed_ledger(body, year, ledger), preview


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
    return _changed_ledger(body, year, ledger), preview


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
    return _changed_ledger(body, year, ledger), preview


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


def _settings_view(body: dict) -> tuple[dict, dict]:
    config = _parse_files(body).get("config.json")
    return {}, {"kind": "settings_view", **asdict(accounting_settings_view(config))}


def _settings_preview(body: dict) -> tuple[dict, dict]:
    files = _parse_files(body)
    config = files.get("config.json")
    changes = body.get("changes")
    if not isinstance(changes, dict):
        raise SettingsRefusal(WriteIssue("INVALID_REQUEST", "changes", "changes must be an object."))
    raw_today = body.get("today")
    try:
        today = date.fromisoformat(raw_today)
        if today.isoformat() != raw_today:
            raise ValueError
    except (TypeError, ValueError) as exc:
        raise SettingsRefusal(WriteIssue("INVALID_REQUEST", "today", "today must be a local YYYY-MM-DD date.")) from exc
    ledgers = {}
    for path, ledger in files.items():
        match = re.fullmatch(r"leave_years/([1-9][0-9]{0,3})\.json", path)
        if match:
            ledgers[int(match[1])] = ledger
    plan = plan_accounting_settings(config, changes, today=today, ledgers=ledgers)
    if plan.errors:
        raise SettingsRefusal(plan.errors[0])
    updated = plan.updated_config
    view = accounting_settings_view(config if updated is None else updated)
    writes = {} if updated is None else {"config.json": dump_store_json(updated)}
    return writes, {"kind": "settings_preview", **asdict(view), "review": plan.review}


def _restore_plan(body: dict, apply: bool) -> tuple[dict[str, str], dict]:
    """Regenerate the pure SC3 review; only I04 can publish returned files."""
    from useorlose.importing import BASIS_ACTIONS, canonical_json, plan_import, valid_year_key

    files = _parse_files(body)
    archive = _require_str(body, "archive")
    mode = body.get("mode", "merge")
    if mode not in ("merge", "replace"):
        raise AccountingError("INVALID_REQUEST", "mode must be merge or replace.")
    basis_resolutions = body.get("basis_resolutions")
    if basis_resolutions is not None:
        if not isinstance(basis_resolutions, dict):
            raise AccountingError("INVALID_REQUEST", "basis_resolutions must be an object.")
        parsed: dict[int, str] = {}
        for key, value in basis_resolutions.items():
            if not valid_year_key(str(key)) or not isinstance(value, str) or value not in BASIS_ACTIONS:
                raise AccountingError(
                    "INVALID_REQUEST",
                    "basis_resolutions must map years to replace, merge_as_new_data, or skip.",
                )
            parsed[int(key)] = value
        basis_resolutions = parsed
    current_identity = _require_str(body, "current_identity")
    archive_identity = _require_str(body, "archive_identity")
    base_hashes = _restore_file_hashes(body["files"])
    expected_identity = _restore_manifest_digest(base_hashes) if files else "empty"
    if current_identity != expected_identity or (
        files and ("config.json" not in files or not any(path.startswith("leave_years/") for path in files))
    ):
        raise AccountingError("INVALID_RESTORE_BASE", "Restore requires the verified Empty or Ready base.")

    default_zone_id = body.get("default_zone_id")
    first_use_defaults = None
    if default_zone_id is not None:
        if current_identity != "empty" or not isinstance(default_zone_id, str) or not default_zone_id.strip():
            raise AccountingError("INVALID_REQUEST", "default_zone_id requires a device zone and an Empty base.")
        default_zone_id.encode("utf-8", errors="strict")
        from useorlose_creation import default_config

        first_use_defaults = default_config(6.0, 4.0, default_zone_id)

    plan = plan_import(
        files,
        archive,
        mode,
        current_identity=current_identity,
        archive_identity=archive_identity,
        restore_representation=True,
        first_use_defaults=first_use_defaults,
        basis_decisions=True,
        basis_resolutions=basis_resolutions,
    )
    write_hashes = _restore_file_hashes(plan.file_texts)
    config_provenance = None
    staged_defaults = None
    defaults_sha256 = None
    if plan.defaults_staged:
        config_provenance = "defaults_staged"
        defaults_sha256 = write_hashes["config.json"]
        staged = plan.writes["config.json"]
        staged_defaults = {
            "annual_accrual_hours": staged["defaults"]["annual_leave_accrual_hours"],
            "sick_accrual_hours": staged["defaults"]["sick_leave_accrual_hours"],
            "zone_id": staged["user"]["timezone"],
        }
    elif not plan.conflicts:
        config_provenance = "archive" if "config.json" in write_hashes else "kept"
    resolution_pairs = sorted((str(year), action) for year, action in (basis_resolutions or {}).items())
    token_parts = [
        "restore-v1",
        mode,
        current_identity,
        archive_identity,
        default_zone_id,
        defaults_sha256,
        config_provenance,
    ]
    if resolution_pairs:
        token_parts.append(resolution_pairs)
    token_parts.extend([sorted(write_hashes.items()), sorted(plan.write_origins.items())])
    token = sha256(canonical_json(token_parts)).hexdigest()
    return (plan.file_texts if apply else {}), dict(
        plan.summary(),
        token=token,
        preview_fingerprint=token,
        archive_kind=plan.archive_kind,
        archive_identity=archive_identity,
        current_identity=current_identity,
        default_zone_id=default_zone_id,
        defaults_sha256=defaults_sha256,
        config_provenance=config_provenance,
        defaults_staged=plan.defaults_staged,
        staged_defaults=staged_defaults,
        write_hashes=write_hashes,
        write_origins=plan.write_origins,
        writes_fingerprint=_restore_manifest_digest(write_hashes),
    )


def _restore_file_hashes(files: dict[str, str]) -> dict[str, str]:
    return {path: sha256(files[path].encode("utf-8", errors="strict")).hexdigest() for path in sorted(files)}


def _restore_manifest_digest(file_hashes: dict[str, str]) -> str:
    manifest = "".join(f"{path}\0{file_hashes[path]}\n" for path in sorted(file_hashes))
    return sha256(manifest.encode("utf-8")).hexdigest()


def _repair_plan(body: dict, apply: bool):
    """The legacy-opening repair (T-DATA-REPAIR-01) over the shared
    normalization; preview lists the changed files, apply returns them."""
    files = _parse_files(body)
    writes = {}
    preview_rows = []
    for name in sorted(files):
        if not name.startswith("leave_years/") or not name.endswith(".json"):
            continue
        import copy

        ledger = copy.deepcopy(files[name])
        if remove_legacy_transaction_history(ledger):
            if apply:
                writes[name] = dump_store_json(ledger)
            preview_rows.append({"file": name, "action": "normalize"})
    preview = {
        "kind": "repair",
        "changes": preview_rows,
        "ready": True,
        "token": "repair",
    }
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
    "settings_view": _settings_view,
    "settings_preview": _settings_preview,
    "acknowledge_carryover": _acknowledge_carryover,
    "reconcile_preview": _reconcile_preview,
    "force_balance": _force_balance,
    "accrual_change": _accrual_change,
    "starting_balance": _starting_balance,
}


def maintain(payload: str) -> str:
    """Run one maintenance operation and return its result envelope."""
    try:
        body = json.loads(payload)
    except (TypeError, ValueError):
        return _error("INVALID_REQUEST", "request", "request must be a UTF-8 JSON string.")
    if not isinstance(body, dict):
        return _error("INVALID_REQUEST", "request", "request must decode to a JSON object.")
    operation = body.get("operation")
    schema = body.get("schema_version")
    if schema != SCHEMA_VERSION or (operation == "leave_year_export" and type(schema) is not int):
        return _error("INVALID_REQUEST", "schema_version", "Unsupported schema_version.")
    if operation == "leave_year_export":
        return _leave_year_export(body)
    function = _OPERATIONS.get(operation) if isinstance(operation, str) else None
    if function is None:
        return _error("UNKNOWN_OPERATION", "operation", f"Unsupported operation: {operation}.")
    try:
        files, preview = function(body)
    except SettingsRefusal as exc:
        return _error(exc.issue.code, exc.issue.field, exc.issue.message)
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
