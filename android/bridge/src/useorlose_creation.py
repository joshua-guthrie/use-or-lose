"""Android write-side creation adapter over the shared pure core.

Calls the same bundled core builders the CLI uses — ``cross_year.manual_ledger``,
``cross_year.derive_carryover``, ``ledger.ensure_automatic_accruals``,
``ledger.upsert_accrual_rate_change``, ``ledger.create_transaction`` — so the
phone creates desktop-compatible schema-v1 ledgers with no duplicated
accounting logic. The final store publish remains the Kotlin I04 writer.
"""

from __future__ import annotations

import json
import math
from copy import deepcopy
from datetime import date

import useorlose.cross_year as cross_year
from useorlose.config_models import Config, project_default_hours
from useorlose.cross_year import AccountingError, creation_plan_from, read_snapshot_year
from useorlose.ledger import (
    accrual_hours_for_date,
    android_final_period_credit_scope,
    calculate_balances,
    create_transaction,
    ensure_automatic_accruals,
    period_accrual_hours,
    upsert_accrual_rate_change,
)
from useorlose.opm_leave_year import fetch_leave_year_start
from useorlose.payperiods import (
    biweekly_period_count,
    leave_year_period_count,
    standard_leave_year_start,
)
from useorlose.storage import dump_store_json

SCHEMA_VERSION = 1

SETUP_REASON = "Balances as of Today \u00b7 leave year setup"


def _error(code: str, field: str, message: str) -> str:
    return json.dumps(
        {
            "schema_version": SCHEMA_VERSION,
            "ok": False,
            "error": {"code": code, "field": field, "message": message},
        },
        sort_keys=True,
    )


def default_config(annual_accrual: float, sick_accrual: float, timezone: str) -> dict:
    """Build blank setup settings in the same field order as desktop init.

    The fresh config carries the accrual defaults and the holiday source,
    never a standard-schedule activation year: the Android boundary applies
    the six-tier final-period credit directly (I277).
    """
    config = Config()
    config.user.timezone = timezone
    config.defaults.annual_leave_accrual_hours = float(annual_accrual)
    config.defaults.sick_leave_accrual_hours = float(sick_accrual)
    config.holidays.source_preference = "python_holidays"
    return config.model_dump()


def _require_str(body: dict, field: str) -> str:
    value = body.get(field)
    if not isinstance(value, str) or not value:
        raise AccountingError("INVALID_REQUEST", f"{field} must be a non-empty string.")
    return value


def _require_number(body: dict, field: str) -> float:
    value = body.get(field)
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise AccountingError("INVALID_REQUEST", f"{field} must be a number.")
    return float(value)


def _require_int(body: dict, field: str) -> int:
    value = body.get(field)
    if isinstance(value, bool) or not isinstance(value, int):
        raise AccountingError("INVALID_REQUEST", f"{field} must be an integer.")
    return value


def _balances(body: dict) -> dict:
    raw = body.get("balances")
    if not isinstance(raw, dict):
        raise AccountingError("INVALID_REQUEST", "balances must be an object.")
    balances = {}
    for category, hours in raw.items():
        if not isinstance(category, str) or isinstance(hours, bool) or not isinstance(hours, (int, float)):
            raise AccountingError("INVALID_REQUEST", f"balances.{category} must be a number.")
        balances[category] = float(hours)
    return balances


def _preview(
    ledger: dict,
    today: str | None = None,
    config: dict | None = None,
    annual_accrual: float | None = None,
    sick_accrual: float | None = None,
) -> dict:
    """The review summary. ``annual_accrual``/``sick_accrual`` override the
    ledger's base-rate fields when the previewed rates live in dated changes
    instead (the Today flow builds with deliberately zero base rates, I277).
    """
    preview = {
        "year": ledger["leave_year"],
        "start": ledger["leave_year_start"],
        "end": ledger["leave_year_end"],
        "pay_period_count": ledger["pay_period_count"],
        "first_pay_period": ledger["pay_periods"][0]["start_date"],
        "annual_accrual": float(
            ledger["annual_leave_accrual_hours"] if annual_accrual is None else annual_accrual
        ),
        "sick_accrual": float(ledger["sick_leave_accrual_hours"] if sick_accrual is None else sick_accrual),
        "openings": deepcopy(ledger.get("starting_balances", {})),
        "next_accrual": None,
    }
    if today is not None:
        for period in ledger.get("pay_periods", []):
            accrual = period.get("accrual_date") or period.get("end_date")
            if accrual and str(accrual) >= today:
                preview["next_accrual"] = {
                    "date": str(accrual),
                    "annual": period_accrual_hours(ledger, "annual", period, config=config),
                    "sick": period_accrual_hours(ledger, "sick", period, config=config),
                }
                break
    return preview


def _config(body: dict) -> dict | None:
    """The existing store's config as a JSON string (Chaquopy-safe) or None."""
    raw_config = body.get("config")
    if raw_config is None:
        return None
    if not isinstance(raw_config, str):
        raise AccountingError("INVALID_REQUEST", "config must be a JSON string or null.")
    config = json.loads(raw_config)
    if not isinstance(config, dict):
        raise AccountingError("INVALID_REQUEST", "config must decode to a JSON object.")
    return config


def _number(value, description: str) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError) as exc:
        raise AccountingError("INVALID_HOURS", f"{description} must be a number") from exc
    if not math.isfinite(number):
        raise AccountingError("INVALID_HOURS", f"{description} must be finite")
    return number


def _manual_create(body: dict) -> dict:
    year = _require_int(body, "year")
    start = _require_str(body, "leave_year_start")
    pay_periods = body.get("pay_periods")
    if pay_periods is not None and (isinstance(pay_periods, bool) or not isinstance(pay_periods, int)):
        raise AccountingError("INVALID_REQUEST", "pay_periods must be an integer or null.")
    annual_accrual = _require_number(body, "annual_accrual")
    sick_accrual = _require_number(body, "sick_accrual")
    timezone = _require_str(body, "timezone")
    config = _config(body)
    balances = _balances(body)

    # The accepted rates govern; the saved sick rate in an existing config
    # never overrides the year being created. The six-tier final-period
    # credit is applied by the Android scope, not by a config key (I277).
    build_config = deepcopy(config) if config is not None else {}
    build_config.setdefault("defaults", {})["sick_leave_accrual_hours"] = sick_accrual
    ledger = cross_year.manual_ledger(
        year,
        start,
        annual_accrual,
        balances,
        pay_periods=pay_periods,
        config=build_config,
    )
    files = {f"leave_years/{year}.json": dump_store_json(ledger)}
    if config is None:
        files["config.json"] = dump_store_json(default_config(annual_accrual, sick_accrual, timezone))
    return files, _preview(ledger, config=build_config)


def _carryover_create(body: dict) -> tuple[dict, dict]:
    """Preview a carryover from the same verified store snapshot as the CLI."""
    year = _require_int(body, "year")
    source_year = _require_int(body, "source_year")
    store = body.get("files")
    if not isinstance(store, dict):
        raise AccountingError("INVALID_REQUEST", "files must be an object of JSON strings.")
    if f"leave_years/{year}.json" in store:
        raise AccountingError("DESTINATION_EXISTS", f"The {year} leave year already exists.")
    config = _config({"config": store.get("config.json")}) or {}

    pay_periods = body.get("pay_periods")
    if pay_periods is not None and (isinstance(pay_periods, bool) or not isinstance(pay_periods, int)):
        raise AccountingError("INVALID_REQUEST", "pay_periods must be an integer or null.")
    start = body.get("leave_year_start")
    if start is not None and not isinstance(start, str):
        raise AccountingError("INVALID_REQUEST", "leave_year_start must be an ISO date string or null.")

    target, summary = creation_plan_from(
        lambda requested: read_snapshot_year(store, requested),
        config,
        source_year,
        year,
        start=start,
        pay_periods=pay_periods,
    )
    # I277-REV-02: the creation scope applies the final-period credit only
    # through the balance substitution (never as a copy mutation), so the
    # source fingerprint creation_plan_from recorded is the uncorrected,
    # resolved-copy fingerprint — the same representation carryover status
    # recomputes against the raw source. An untouched predecessor therefore
    # never reports stale.
    files = {f"leave_years/{year}.json": dump_store_json(target)}
    preview = {
        "kind": "carryover",
        "year": year,
        "source_year": summary["source_leave_year"],
        "source_start": summary["source_start"],
        "source_end": summary["source_end"],
        "start": summary["leave_year_start"],
        "end": summary["leave_year_end"],
        "pay_period_count": summary["pay_period_count"],
        "first_pay_period": target["pay_periods"][0]["start_date"],
        # The actual target rates the shared carryover inherits from the
        # predecessor — never the independent-start draft rates (I277).
        "annual_accrual": float(target["annual_leave_accrual_hours"]),
        "sick_accrual": float(target["sick_leave_accrual_hours"]),
        "openings": summary["opening_balances"],
        "reductions": summary["adjustments"],
        "lots": summary["lots"],
        "warnings": summary["warnings"],
        "source_fingerprint": summary["source_fingerprint"],
        "preview_fingerprint": summary["preview_fingerprint"],
    }
    return files, preview


def _today_create(body: dict) -> dict:
    year = _require_int(body, "year")
    start = _require_str(body, "leave_year_start")
    today = _require_str(body, "today")
    pay_periods = body.get("pay_periods")
    if pay_periods is not None and (isinstance(pay_periods, bool) or not isinstance(pay_periods, int)):
        raise AccountingError("INVALID_REQUEST", "pay_periods must be an integer or null.")
    annual_accrual = _require_number(body, "annual_accrual")
    sick_accrual = _require_number(body, "sick_accrual")
    timezone = _require_str(body, "timezone")
    config = _config(body)
    targets = _balances(body)

    # Build with zero base rates; the configured rates become dated changes
    # effective Today, so nothing accrues before Today. The six-tier
    # final-period credit is applied by the Android scope, not by a config
    # key (I277).
    build_config = deepcopy(config) if config is not None else {}
    build_config.setdefault("defaults", {})["sick_leave_accrual_hours"] = 0.0
    ledger = cross_year.manual_ledger(year, start, 0.0, {}, pay_periods=pay_periods, config=build_config)
    ledger["annual_leave_accrual_hours"] = 0.0
    ledger["sick_leave_accrual_hours"] = 0.0
    upsert_accrual_rate_change(
        ledger,
        category="annual",
        effective_date=today,
        hours_per_pay_period=annual_accrual,
        reason=SETUP_REASON,
        config=build_config,
    )
    upsert_accrual_rate_change(
        ledger,
        category="sick",
        effective_date=today,
        hours_per_pay_period=sick_accrual,
        reason=SETUP_REASON,
        config=build_config,
    )
    # Seed the scheduled accruals through year-end at the dated rates, so an
    # accrual scheduled for Today is part of the pre-adjustment balance (the
    # target includes it and must still be exact).
    ensure_automatic_accruals(ledger, str(ledger["leave_year_end"]), config=build_config)

    current = calculate_balances(ledger, until_date=today)
    existing_ids = [str(tx.get("id", "")) for tx in ledger.get("transactions", [])]
    for category, target in sorted(targets.items()):
        difference = float(target) - float(current.get(category, 0.0))
        if abs(difference) <= 0.000001:
            continue
        # The canonical forced-balance row from the desktop command, built
        # through the same shared create_transaction the CLI uses.
        transaction = create_transaction(
            date=today,
            category=category,
            direction="forced_increase" if difference > 0 else "forced_decrease",
            hours=abs(difference),
            description=SETUP_REASON,
            status="reconciled",
            source="forced-balance",
            existing_ids=existing_ids,
        )
        ledger.setdefault("transactions", []).append(transaction.model_dump())
        existing_ids.append(transaction.id)

    initialization = ledger.setdefault("initialization", {})
    initialization["baseline_as_of"] = today

    files = {f"leave_years/{year}.json": dump_store_json(ledger)}
    if config is None:
        files["config.json"] = dump_store_json(default_config(annual_accrual, sick_accrual, timezone))
    # The review previews the accepted rates effective Today (the ledger's
    # base-rate fields are deliberately zero), so the dated-change values
    # ride along explicitly instead of a zeroed fallback (I277).
    return files, _preview(ledger, today, config=build_config, annual_accrual=annual_accrual, sick_accrual=sick_accrual)


_OPERATIONS = {
    "manual_create": _manual_create,
    "today_create": _today_create,
    "carryover_create": _carryover_create,
}


def _parse_config(body: dict) -> tuple[dict | None, str | None]:
    """The optional saved config as a decoded object, or a structured error."""
    raw_config = body.get("config")
    if raw_config is None:
        return None, None
    if not isinstance(raw_config, str):
        return None, _error("INVALID_REQUEST", "config", "config must be a JSON string or null.")
    try:
        decoded = json.loads(raw_config)
    except ValueError as exc:
        return None, _error("INVALID_REQUEST", "config", f"config is not valid JSON: {exc}")
    if not isinstance(decoded, dict):
        return None, _error("INVALID_REQUEST", "config", "config must decode to a JSON object.")
    return decoded, None


def _parse_successor_start(body: dict) -> tuple[date | None, str | None]:
    raw = body.get("successor_start")
    if raw is None:
        return None, None
    if not isinstance(raw, str):
        return None, _error("INVALID_REQUEST", "successor_start", "successor_start must be an ISO date string or null.")
    try:
        return date.fromisoformat(raw), None
    except ValueError:
        return None, _error("INVALID_REQUEST", "successor_start", "successor_start must be an ISO date string or null.")


def _setup_defaults_result(year: int, body: dict) -> str:
    """The network-free setup defaults: grid or successor plus shared accruals."""
    successor, error = _parse_successor_start(body)
    if error is not None:
        return error
    config, error = _parse_config(body)
    if error is not None:
        return error
    defaults = config.get("defaults") if config is not None else None
    projection = project_default_hours(defaults if isinstance(defaults, dict) else None)
    if successor is not None:
        # An existing store resumes exactly one day after its latest year;
        # the successor date is used as-is (never snapped to the grid) and
        # the count is the pure editable suggestion before preview validates.
        start = successor
        count = biweekly_period_count(start, year)
    else:
        start = standard_leave_year_start(year)
        count = leave_year_period_count(start, year)
    return json.dumps(
        {
            "schema_version": SCHEMA_VERSION,
            "ok": True,
            "result": {
                "leave_year_start": start.isoformat(),
                "pay_period_count": count,
                "annual_accrual": projection.annual_leave_accrual_hours,
                "sick_accrual": projection.sick_leave_accrual_hours,
            },
        },
        sort_keys=True,
    )


def _parse_mode_year(body: dict) -> tuple[int | None, str | None]:
    """The explicit modes' year as a bounded integer, or a structured error.

    The explicit modes compute dates up to ``year + 1``, so the year must be
    a real calendar-year integer inside the arithmetic's bounds. Non-integral
    floats, non-finite values and out-of-range years are structured errors,
    never truncated or left to raise in the date arithmetic. The legacy
    mode-less request keeps its own unchanged check.
    """
    year = body.get("year")
    if isinstance(year, bool):
        return None, _error("INVALID_REQUEST", "year", "year must be a calendar year.")
    if isinstance(year, int):
        value = year
    elif isinstance(year, float):
        if not math.isfinite(year) or not year.is_integer():
            return None, _error("INVALID_REQUEST", "year", "year must be a calendar year.")
        value = int(year)
    else:
        return None, _error("INVALID_REQUEST", "year", "year must be a calendar year.")
    if not 2000 <= value <= 9998:
        return None, _error("INVALID_REQUEST", "year", "year must be a calendar year.")
    return value, None


def opm_leave_year_start(payload: str) -> str:
    """The leave-year defaults lookup over the creation bridge.

    The legacy ``{year}`` request still makes the existing optional live
    lookup and returns exactly ``result.leave_year_start`` (null on fetch
    failure), so the phone keeps its locally computed standard calendar.
    Two explicit modes extend the same entry point: ``setup_defaults`` is
    network-free and returns the standard grid or an explicit successor
    with the shared accrual defaults; ``published_schedule`` returns the
    live date and its Python-computed count (both null when the fetch
    fails). Unknown or invalid new-mode inputs return structured errors.
    """
    try:
        body = json.loads(payload)
    except (TypeError, ValueError):
        return _error("INVALID_REQUEST", "request", "request must be a UTF-8 JSON string.")
    if not isinstance(body, dict):
        return _error("INVALID_REQUEST", "request", "request must decode to a JSON object.")
    mode = body.get("mode")
    if mode is None:
        # The legacy contract is unchanged: the original year check and the
        # exact result.leave_year_start shape (null on fetch failure).
        year = body.get("year")
        if isinstance(year, bool) or not isinstance(year, (int, float)) or int(year) < 2000:
            return _error("INVALID_REQUEST", "year", "year must be a calendar year.")
        start = fetch_leave_year_start(int(year))
        return json.dumps(
            {
                "schema_version": SCHEMA_VERSION,
                "ok": True,
                "result": {"leave_year_start": start.isoformat() if start else None},
            },
            sort_keys=True,
        )
    if mode == "setup_defaults":
        year, error = _parse_mode_year(body)
        if error is not None:
            return error
        return _setup_defaults_result(year, body)
    if mode == "published_schedule":
        year, error = _parse_mode_year(body)
        if error is not None:
            return error
        start = fetch_leave_year_start(year)
        count = biweekly_period_count(start, year) if start is not None else None
        return json.dumps(
            {
                "schema_version": SCHEMA_VERSION,
                "ok": True,
                "result": {
                    "leave_year_start": start.isoformat() if start else None,
                    "pay_period_count": count,
                },
            },
            sort_keys=True,
        )
    return _error("INVALID_REQUEST", "mode", f"Unsupported mode: {mode}.")


def create(payload: str) -> str:
    """Run one creation preview and return the candidate files plus the preview."""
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
        # Every Android creation previews and seeds accruals under the
        # six-tier final-period credit; the override is operation-local and
        # never escapes this call (I277).
        with android_final_period_credit_scope():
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
