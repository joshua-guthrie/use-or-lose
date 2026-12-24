"""Read-only linked snapshots and shared creation and reconciliation plans.

Manual metadata is an authoritative ancestry boundary. Only explicit carryover
links are traversed, once per operation. Plans are deterministic and bound to
canonical source, target, and policy fingerprints, never modification times.
"""

from __future__ import annotations

import base64
import hashlib
import json
from collections.abc import Callable, Mapping
from copy import deepcopy
from datetime import date, timedelta
from math import isfinite
from pathlib import Path
from typing import Any

from .categories import CATEGORY_POLICIES, category_policy
from .expirations import (
    EPSILON,
    STANDARD_RESTORED_YEARS,
    ExpirationAnchorUnknown,
    _restored_deadline,
    add_calendar_years,
    leave_year_schedule_from_files,
    synchronize_expirations,
)
from .ledger import accrual_hours_for_date, calculate_balances, ensure_automatic_accruals
from .payperiods import generate_pay_periods, leave_year_period_count, validate_pay_periods
from .rule_defaults import DEFAULT_RULES
from .storage import (
    atomic_write_bytes,
    atomic_write_json,
    backup_file,
    dump_store_json,
    load_json,
    remove_legacy_transaction_history,
)
from .storage_guard import check_write
from .transaction_effects import signed_balance_effect, transaction_is_effective


class AccountingError(ValueError):
    def __init__(self, code: str, message: str):
        self.code = code
        super().__init__(f"{code}: {message}")


class Snapshot(dict):
    """JSON-compatible state with operation-only configuration and warnings."""

    config: dict
    warnings: list[dict]
    entitlement_history: list[dict]


def seed_accruals(ledger: dict, *, config: dict | None = None) -> None:
    """Generate reproducible preview records independent of the wall clock.

    The optional config carries the standard-schedule profile so seeded rows
    post the correct credited amount per period (ten hours in the final full
    period of a covered six-hour tier). When omitted, a resolved ledger's own
    attached policy context is used.
    """
    if config is None:
        config = getattr(ledger, "config", None)
        if not isinstance(config, dict):
            config = ledger.get("snapshot_rules")
    ensure_automatic_accruals(ledger, str(ledger["leave_year_end"]), config=config)
    for tx in ledger["transactions"]:
        if tx.get("source") == "auto_accrual":
            tx["created_at"] = tx["date"] + "T00:00:00"
            tx["updated_at"] = tx["date"] + "T00:00:00"


def fingerprint(value: Any) -> str:
    def canonical(item):
        if isinstance(item, dict):
            result = {key: canonical(val) for key, val in item.items() if key != "accounting_warnings"}
            if isinstance(result.get("transactions"), list):
                result["transactions"].sort(key=lambda tx: (str(tx.get("date", "")), str(tx.get("id", ""))))
            return result
        if isinstance(item, list):
            return [canonical(val) for val in item]
        return item

    value = canonical(value)
    encoded = json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
    return hashlib.sha256(encoded).hexdigest()


def effective_rules(config: dict | None) -> dict:
    defaults = deepcopy(DEFAULT_RULES)
    supplied = (config or {}).get("rules", {})
    if not isinstance(supplied, dict):
        raise AccountingError("UNSUPPORTED_CATEGORY_POLICY", "rules must be an object")
    for category, rule in supplied.items():
        if not isinstance(rule, dict):
            raise AccountingError("UNSUPPORTED_CATEGORY_POLICY", f"Malformed rule for {category}")
        defaults[category] = {**defaults.get(category, {}), **rule}
        for flag in ("expires", "allow_extension", "enabled"):
            if flag in rule and not isinstance(rule[flag], bool):
                raise AccountingError("UNSUPPORTED_CATEGORY_POLICY", f"{category}.{flag} must be true or false")
    return defaults


def source_fingerprint(source: dict, config: dict) -> str:
    return fingerprint({"ledger": fingerprint(source), "rules": effective_rules(config)})


def read_raw(base: Path, year: int) -> dict:
    if not 1 <= year <= 9998:
        raise AccountingError("INVALID_YEAR", "Leave-year identifier must be between 1 and 9998")
    path = base / "leave_years" / f"{year}.json"
    try:
        payload = load_json(path)
    except FileNotFoundError as exc:
        raise AccountingError("MISSING_SOURCE_YEAR", f"Leave year {year} is missing from {base}") from exc
    except (ValueError, OSError) as exc:
        raise AccountingError("INVALID_LEDGER", f"Cannot load {year}: {exc}") from exc
    return checked_ledger(payload, year)


def read_snapshot_year(files: Mapping[str, str], year: int) -> dict:
    """Read and validate a ledger from an in-memory canonical store."""
    if not 1 <= year <= 9998:
        raise AccountingError("INVALID_YEAR", "Leave-year identifier must be between 1 and 9998")
    raw = files.get(f"leave_years/{year}.json")
    if raw is None:
        raise AccountingError("MISSING_SOURCE_YEAR", f"Leave year {year} is missing.")
    try:
        payload = json.loads(raw)
    except (TypeError, ValueError) as exc:
        raise AccountingError("INVALID_LEDGER", f"Cannot load leave year {year}.") from exc
    return checked_ledger(payload, year)


def checked_ledger(payload: object, year: int) -> dict:
    """Check the common ledger shape for filesystem and in-memory callers."""
    if not isinstance(payload, dict) or payload.get("leave_year") != year:
        raise AccountingError("INVALID_LEDGER", f"Year metadata does not match {year}.json")
    if not isinstance(payload.get("transactions", []), list):
        raise AccountingError("INVALID_LEDGER", f"Transactions in {year} must be a list")
    if any(not isinstance(tx, dict) for tx in payload.get("transactions", [])):
        raise AccountingError("INVALID_LEDGER", f"Transactions in {year} must be objects")
    for field in ("starting_balances", "carryover_from_previous_year"):
        values = payload.get(field, {})
        if not isinstance(values, dict):
            raise AccountingError("INVALID_LEDGER", f"{field} in {year} must be an object")
        for category, amount in values.items():
            _number(amount, f"{year}.{field}.{category}")
    return payload


def opening_warnings(ledger: dict) -> list[dict]:
    mirrored = {}
    for tx in ledger.get("transactions", []):
        if (
            tx.get("direction") == "starting_balance"
            and not tx.get("carryover_generated")
            and transaction_is_effective(tx)
        ):
            category = tx.get("category")
            mirrored[category] = mirrored.get(category, 0) + float(tx["hours"])
    return [
        {
            "code": "DUPLICATE_OPENING_BALANCE",
            "category": category,
            "metadata_hours": ledger["starting_balances"][category],
            "transaction_hours": amount,
            "message": "Opening metadata counted once; use carryover-reconcile --repair-openings to remove mirrors",
        }
        for category, amount in sorted(mirrored.items())
        if category in ledger.get("starting_balances", {})
    ]


def _initialization(ledger: dict) -> dict:
    metadata = ledger.get("initialization", {})
    if not isinstance(metadata, dict):
        raise AccountingError("CONFLICTING_CARRYOVER", "Malformed initialization metadata")
    mode = metadata.get("mode", metadata.get("method"))
    if metadata.get("mode") and metadata.get("method") and metadata["mode"] != metadata["method"]:
        raise AccountingError("CONFLICTING_CARRYOVER", "Initialization mode and method disagree")
    if mode is None and metadata.get("source_leave_year") is not None:
        raise AccountingError("CONFLICTING_CARRYOVER", "Source linkage has no verified initialization mode")
    if mode == "manual" and metadata.get("source_leave_year") is not None:
        raise AccountingError("CONFLICTING_CARRYOVER", "Manual year cannot have a predecessor")
    if mode not in {None, "manual", "carryover"}:
        raise AccountingError("CONFLICTING_CARRYOVER", f"Unknown initialization mode {mode}")
    if mode == "carryover" and not isinstance(metadata.get("source_leave_year"), int):
        raise AccountingError("CONFLICTING_CARRYOVER", "Carryover source year is missing")
    return metadata


def explicit_predecessor(ledger: dict) -> int | None:
    metadata = _initialization(ledger)
    if metadata.get("mode", metadata.get("method")) != "carryover":
        return None
    source = metadata["source_leave_year"]
    year = ledger["leave_year"]
    if source != year - 1:
        raise AccountingError("SOURCE_NOT_CONTIGUOUS", f"Invalid predecessor {source} for {year}")
    return source


def read_explicit_ancestors(target: dict, read_year: Callable[[int], dict]) -> dict[int, dict]:
    """Read only the explicit chain, nearest ancestor first, retaining raw objects."""
    ancestors = {}
    while (year := explicit_predecessor(target)) is not None:
        try:
            target = ancestors[year] = read_year(year)
        except AccountingError as exc:
            if exc.code == "MISSING_SOURCE_YEAR":
                raise AccountingError(
                    exc.code, "History incomplete: PPL/FMLA availability cannot be verified. " + str(exc)
                ) from exc
            raise
    return ancestors


RECONCILIATION_JOURNAL = "carryover-reconciliation.json"


def _require_no_pending_reconciliation(base: Path) -> None:
    journal = base / RECONCILIATION_JOURNAL
    if journal.exists() or journal.is_symlink():
        raise AccountingError("RECOVERY_REQUIRED", "Interrupted reconciliation; run carryover-reconcile --recover")


def resolve_snapshot(
    base: Path, year: int, config: dict | None = None, *, cache: dict[int, Snapshot] | None = None
) -> Snapshot:
    """Resolve only this explicit ancestry chain, without writing any file."""
    _require_no_pending_reconciliation(base)
    config = config or (load_json(base / "config.json") if (base / "config.json").exists() else {})
    return resolve_snapshot_from(lambda requested: read_raw(base, requested), year, config, cache=cache)


def resolve_snapshot_from(
    read_year: Callable[[int], dict],
    year: int,
    config: dict,
    *,
    cache: dict[int, Snapshot] | None = None,
    today: date | None = None,
) -> Snapshot:
    """Resolve a leave year against stored or proposed ledgers supplied by the caller."""
    cache = {} if cache is None else cache
    if year in cache:
        return deepcopy(cache[year])
    raw = read_year(year)
    rules = effective_rules(config)
    ledger = deepcopy(raw)
    remove_legacy_transaction_history(ledger)
    # D1 read-side copy: a covered standard year's generated flat-six final
    # placeholder reads as the single ten-hour credit in this resolved copy.
    # The stored yearly file never changes; ambiguous extra rows surface as
    # warnings for human review, never as a silent payroll reallocation.
    from .ledger import apply_standard_final_read_correction

    correction_warnings = apply_standard_final_read_correction(ledger, config)
    source_year = explicit_predecessor(ledger)
    warnings = []
    entitlement_history = []
    if source_year is not None:
        try:
            source = resolve_snapshot_from(read_year, source_year, config, cache=cache, today=today)
        except AccountingError as exc:
            if exc.code == "MISSING_SOURCE_YEAR":
                raise AccountingError(
                    exc.code, "History incomplete: PPL/FMLA availability cannot be verified. " + str(exc)
                ) from exc
            raise
        from .parental import history

        entitlement_history = history(source)
        warnings.extend(source.warnings)
        if ledger["initialization"].get("source_fingerprint") != source_fingerprint(source, config):
            derived, _ = derive_carryover(source, year, config, pay_periods=ledger.get("pay_period_count"))
            ledger = replace_generated(ledger, derived, config, allow_parental_conflicts=True)
            warnings.append(
                {
                    "code": "STALE_CARRYOVER",
                    "leave_year": year,
                    "source_leave_year": source_year,
                    "message": "Source changed; balances recomputed in memory. Run carryover-reconcile.",
                }
            )
    warnings.extend(opening_warnings(ledger))
    warnings.extend(correction_warnings)
    for category, hours in ledger.get("starting_balances", {}).items():
        if float(hours) and rules.get(category, {}).get("expires"):
            warnings.append(
                {
                    "code": "MISSING_LOT_PROVENANCE",
                    "category": category,
                    "hours": hours,
                    "message": "Opening balance has no original earning date or expiration",
                }
            )
    snapshot = Snapshot(ledger)
    snapshot.config = config
    snapshot.warnings = warnings
    snapshot.entitlement_history = entitlement_history
    from .parental import validate_parental_state

    try:
        # H-8/ACCT-006: read-side ancestry resolution validates fields only;
        # it never synchronizes expirations (one replay per report). The
        # strict conflict check stays on the write/preview paths.
        validate_parental_state(snapshot, config, today=today, sync=False)
    except ValueError as exc:
        snapshot.warnings.append({"code": "INVALID_PARENTAL_HISTORY", "message": str(exc)})
    cache[year] = deepcopy(snapshot)
    return snapshot


def _number(value: Any, description: str) -> float:
    try:
        number = float(value)
    except (ValueError, TypeError) as exc:
        raise AccountingError("INVALID_LEDGER", f"Invalid {description}") from exc
    if not isfinite(number):
        raise AccountingError("INVALID_LEDGER", f"Nonfinite {description}")
    return number


def derive_carryover(
    source: dict, year: int, config: dict, *, start: str | None = None, pay_periods: int | None = None
) -> tuple[dict, dict]:
    validate_pay_periods(source)
    # Carryover reads only the explicitly linked, immediately previous leave
    # year: the destination year must be source + 1 and its start the day
    # after the source ends. Anything else is refused here instead of being
    # silently re-sourced from some other year.
    if year != int(source["leave_year"]) + 1:
        raise AccountingError("SOURCE_NOT_CONTIGUOUS", "Select the immediately previous leave year")
    boundary = date.fromisoformat(source["leave_year_end"]) + timedelta(days=1)
    if start is not None and start != boundary.isoformat():
        raise AccountingError("SOURCE_NOT_CONTIGUOUS", f"Destination must start {boundary.isoformat()}")
    count = pay_periods if pay_periods is not None else leave_year_period_count(boundary, year)
    if count not in {26, 27}:
        raise AccountingError("UNSUPPORTED_PAY_PERIODS", "Choose 26 or 27 pay periods")
    periods = generate_pay_periods(boundary, count)
    cutoff = date.fromisoformat(source["leave_year_end"])
    # From here on, every check and change happens on a private copy. The
    # supplied source snapshot is only read (and fingerprinted), never
    # changed, so a refused or re-planned preview leaves the stored source
    # exactly as it was.
    work = deepcopy(dict(source))
    work["entitlement_history"] = deepcopy(
        getattr(source, "entitlement_history", source.get("entitlement_history", []))
    )
    remove_legacy_transaction_history(work)
    ids = []
    for tx in work.get("transactions", []):
        if not isinstance(tx, dict) or not tx.get("id") or tx["id"] in ids:
            raise AccountingError("INVALID_LEDGER", "Transactions require unique IDs")
        ids.append(tx["id"])
        signed_balance_effect(tx)
        tx_date = date.fromisoformat(tx["date"])
        if not date.fromisoformat(source["leave_year_start"]) <= tx_date <= cutoff:
            if tx.get("source") != "expiration-engine":
                raise AccountingError("INVALID_LEDGER", f"Transaction {tx['id']} is outside the leave year")
    ensure_automatic_accruals(work, cutoff.isoformat(), config=config)
    state = synchronize_expirations(work, config, as_of=cutoff, include_nonexpiring=True)
    conflicts = [w for w in state["warnings"] if w["code"] == "CONFLICTING_CARRYOVER"]
    if conflicts:
        raise AccountingError("CONFLICTING_CARRYOVER", str(conflicts))
    # D2: the source closing balance replays the credit carry cap, so a
    # prior excess already lost at a pay-period boundary is never carried
    # (and never reported a second time at the year-end boundary). The final
    # boundary itself is conveyed by the opening below, not by the replay.
    balances = calculate_balances(work, until_date=cutoff.isoformat(), credit_config=config)
    rules = effective_rules(config)
    openings = {category: 0.0 for category in CATEGORY_POLICIES if category_policy_safe(category, rules)}
    transactions = []
    adjustments = []
    warnings = [*opening_warnings(work), *state["warnings"]]
    category_results = {}
    for category in sorted(set(balances) | set(work.get("starting_balances", {}))):
        balance = _number(balances.get(category, 0), f"{category} balance")
        retained_expired = sum(
            state["remaining"][str(lot["id"])]
            for lot in state["lots"]
            if lot["category"] == category
            and lot.get("expiration_date")
            and lot["expiration_date"] < cutoff.isoformat()
        )
        if category == "ppl":
            retained_expired = 0.0  # PPL balance already resolves its event window.
        available_balance = balance - retained_expired
        try:
            policy = category_policy(category, rules)
        except ValueError:
            if abs(balance) <= EPSILON:
                continue
            raise
        if policy.mode in {"usage_tracking", "noncarryable"}:
            category_results[category] = {"mode": policy.mode, "source_balance": balance, "opening": 0.0}
            continue
        # A configured policy cap bounds what a category may carry into the
        # new year. Negative caps are refused outright, and hours above a cap
        # become a reported reduction in the summary, never a hidden extra
        # credit.
        cap = rules.get(category, {}).get(policy.cap_key) if policy.cap_key else None
        if cap is not None:
            cap = _number(cap, f"{category} carryover cap")
            if cap < 0:
                raise AccountingError("UNSUPPORTED_CATEGORY_POLICY", f"Negative {category} cap")
        opening = balance if cap is None else min(balance, cap)
        if policy.mode == "lot_carryover":
            category_lots = [lot for lot in state["lots"] if lot["category"] == category]
            known = sum(state["remaining"][str(lot["id"])] for lot in category_lots)
            unresolved = balance - known
            if category == "ppl":
                unresolved = float(work.get("starting_balances", {}).get("ppl", 0.0))
            if abs(unresolved) < EPSILON:
                unresolved = 0.0
            openings[category] = unresolved
            if unresolved:
                warnings.append(
                    {
                        "code": "MISSING_LOT_PROVENANCE",
                        "category": category,
                        "hours": unresolved,
                        "message": "Undated opening retained numerically; expiration unknown",
                    }
                )
            # Every surviving lot keeps its provenance: the original earning
            # (year, id, earned date, amount) and its past dispositions ride
            # along into the new row. Duplicate or over-claimed origins are
            # refused, and an undated opening remainder is kept numerically
            # with a provenance warning instead of a made-up earning history.
            carried = 0.0
            origins = set()
            for lot in category_lots:
                hours = state["remaining"][str(lot["id"])]
                if (hours <= EPSILON and category != "ppl") or (
                    lot.get("expiration_date") and lot["expiration_date"] < boundary.isoformat()
                ):
                    continue
                legacy = lot.get("source") == "expiration-rollover" and not lot.get("origin_key")
                origin_year = lot.get("origin_leave_year", None if legacy else source["leave_year"])
                origin_id = str(
                    lot.get("origin_transaction_id")
                    or (lot.get("carried_from_transaction_id") if legacy else None)
                    or lot["id"]
                )
                earned_date = (
                    lot.get("original_earned_date")
                    if lot.get("source") == "expiration-rollover"
                    else lot.get("original_earned_date") or lot["date"]
                )
                origin_key = lot.get("origin_key") or (
                    "legacy:" + fingerprint({"id": origin_id, "earned": earned_date, "category": category})
                    if legacy
                    else f"{origin_year}:{origin_id}"
                )
                origin_amount = lot.get("origin_earned_hours", None if legacy else lot["hours"])
                origin_remaining = hours
                if category == "ppl":
                    from .parental import weekly_hours

                    current_week = weekly_hours(config)
                    origin_week = float(
                        lot.get("origin_scheduled_weekly_hours", lot.get("scheduled_weekly_hours", current_week))
                    )
                    origin_remaining = hours * origin_week / current_week
                if origin_year is not None and (not isinstance(origin_year, int) or origin_year > source["leave_year"]):
                    raise AccountingError("CONFLICTING_CARRYOVER", f"Invalid origin year for lot {lot['id']}")
                if (
                    origin_amount is not None
                    and _number(origin_amount, "origin earned amount") + EPSILON < origin_remaining
                ):
                    raise AccountingError("CONFLICTING_CARRYOVER", f"Lot {lot['id']} exceeds its original entitlement")
                origin = origin_key
                if legacy:
                    warnings.append(
                        {
                            "code": "MISSING_LOT_PROVENANCE",
                            "transaction_id": lot["id"],
                            "message": "Legacy carryover original grant/year is unverified; retained stable legacy origin",
                        }
                    )
                if origin in origins:
                    raise AccountingError("CONFLICTING_CARRYOVER", f"Duplicate origin {origin}")
                origins.add(origin)
                dispositions = dict(lot.get("origin_dispositions", {}))
                for event in work["transactions"]:
                    if (
                        (
                            event.get("earned_transaction_id") == lot["id"]
                            or any(
                                allocation.get("transaction_id") == lot["id"]
                                for allocation in event.get("ppl_allocations", [])
                            )
                        )
                        and transaction_is_effective(event)
                        and event.get("direction") in {"used", "paid_out", "forfeited", "expired", "forced_decrease"}
                        and str(event["date"]) <= cutoff.isoformat()
                    ):
                        direction = event["direction"]
                        allocated = next(
                            (
                                allocation["hours"]
                                for allocation in event.get("ppl_allocations", [])
                                if allocation["transaction_id"] == lot["id"]
                            ),
                            event["hours"],
                        )
                        dispositions[direction] = dispositions.get(direction, 0.0) + float(allocated)
                row = deepcopy(lot)
                local_id = f"carry-{origin_year}-{fingerprint(origin_key)[:20]}"
                row.update(
                    {
                        "id": local_id,
                        "date": boundary.isoformat(),
                        "hours": hours,
                        "source": "expiration-rollover",
                        "status": "reconciled",
                        "carryover_generated": True,
                        "original_earned_date": earned_date,
                        "origin_key": origin_key,
                        "origin_dispositions": dispositions,
                        "origin_leave_year": origin_year,
                        "origin_transaction_id": origin_id,
                        "origin_earned_hours": origin_amount,
                        "origin_amount_known": origin_amount is not None,
                        "previously_consumed_hours": None
                        if origin_amount is None
                        else float(origin_amount) - origin_remaining,
                        "carried_from_leave_year": source["leave_year"],
                        "carried_from_transaction_id": lot["id"],
                        "carryover_chain": [*lot.get("carryover_chain", []), source["leave_year"]],
                        "created_at": boundary.isoformat() + "T00:00:00",
                        "updated_at": boundary.isoformat() + "T00:00:00",
                    }
                )
                if category == "ppl":
                    row.update(scheduled_weekly_hours=current_week, origin_scheduled_weekly_hours=origin_week)
                row.pop("rolled_over_to_transaction_id", None)
                transactions.append(row)
                carried += hours
            opening = unresolved + carried
            if category == "ppl":
                opening = unresolved + min(
                    (row["hours"] for row in transactions if row["category"] == "ppl"), default=0.0
                )
        else:
            # One generated row carries the category's entire (positive)
            # opening. Its hours come from a balance that counts opening
            # metadata once and skips mirrored opening rows, and the row is
            # marked derived, so a mirrored opening can never turn into a
            # second credit in the target ledger.
            openings[category] = opening
            if opening > EPSILON:
                transactions.append(
                    {
                        "id": f"opening-{year}-{category}",
                        "date": boundary.isoformat(),
                        "category": category,
                        "direction": "starting_balance",
                        "hours": opening,
                        "status": "reconciled",
                        "source": "carryover",
                        "carryover_generated": True,
                    }
                )
        if abs(available_balance - opening) > EPSILON:
            adjustments.append(
                {
                    "category": category,
                    "hours": available_balance - opening,
                    "reason": "cap" if cap is not None else "expired_at_boundary",
                    "disposition": "reported_reduction",
                    "posted_transaction": False,
                }
            )
        category_results[category] = {
            "mode": policy.mode,
            "source_balance": available_balance,
            "source_ledger_balance": balance,
            "retained_expired_hours": retained_expired,
            "opening": opening,
            "cap": cap,
        }
    metadata = {
        "mode": "carryover",
        "method": "carryover",
        "source_leave_year": source["leave_year"],
        "source_cutoff": source["leave_year_end"],
        "source_fingerprint": source_fingerprint(source, config),
    }
    target = {
        "schema_version": 1,
        "leave_year": year,
        "leave_year_start": boundary.isoformat(),
        "leave_year_end": periods[-1]["end_date"],
        "pay_period_count": count,
        "pay_periods": periods,
        "annual_leave_accrual_hours": accrual_hours_for_date(source, "annual", source["leave_year_end"]),
        "sick_leave_accrual_hours": accrual_hours_for_date(source, "sick", source["leave_year_end"]),
        "starting_balances": openings,
        "carryover_from_previous_year": {
            category: row["opening"]
            for category, row in category_results.items()
            if row["mode"] not in {"usage_tracking", "noncarryable"}
        },
        "transactions": transactions,
        "holidays": [],
        "initialization": metadata,
        "rollover_status": {
            "rolled_from_previous_year": True,
            "rolled_to_next_year": False,
            "rollover_completed_at": None,
        },
    }
    seed_accruals(target, config=config)
    summary = {
        "initialization_mode": "carryover",
        "source_leave_year": source["leave_year"],
        "from_year": source["leave_year"],
        "to_year": year,
        "source_start": source["leave_year_start"],
        "source_end": source["leave_year_end"],
        "leave_year_start": target["leave_year_start"],
        "leave_year_end": target["leave_year_end"],
        "pay_period_count": count,
        "categories": category_results,
        "opening_balances": target["carryover_from_previous_year"],
        "adjustments": adjustments,
        "lots": [tx for tx in transactions if tx.get("source") == "expiration-rollover"],
        "source_fingerprint": metadata["source_fingerprint"],
        "warnings": warnings,
        "annual_balance": balances.get("annual", 0),
        "sick_balance": balances.get("sick", 0),
        "carryover_limit": rules["annual"].get("carryover_limit_hours", 240),
        "carry_forward": openings.get("annual", 0),
        "forfeiture": max(0, balances.get("annual", 0) - openings.get("annual", 0)),
        "carried_expiring_lots": len([tx for tx in transactions if tx.get("source") == "expiration-rollover"]),
    }
    return target, summary


def carryover_status_for(target: dict, source: dict | None, config: dict) -> dict:
    """Read-only staleness status for one linked target year (02.02).

    Compares the stored creation fingerprint and the acknowledged
    fingerprint against the freshly computed source fingerprint. When the
    state is stale or acknowledged, the recomputed openings and reductions
    are included so the prompt can show exact numbers.
    """
    metadata = target.get("initialization", {})
    stored = metadata.get("source_fingerprint")
    if metadata.get("mode") != "carryover" or not stored:
        return {"year": target.get("leave_year"), "state": "not_linked"}
    if source is None:
        return {
            "year": target.get("leave_year"),
            "state": "broken",
            "reason": "MISSING_SOURCE_YEAR",
            "source_year": metadata.get("source_leave_year"),
        }
    try:
        current = source_fingerprint(source, config)
    except (ValueError, KeyError, TypeError):
        return {
            "year": target.get("leave_year"),
            "state": "broken",
            "reason": "INVALID_LEDGER",
            "source_year": metadata.get("source_leave_year"),
        }
    acknowledged = metadata.get("acknowledged_source_fingerprint")
    if current == stored:
        return {
            "year": target.get("leave_year"),
            "source_year": metadata.get("source_leave_year"),
            "state": "in_sync",
            "stored_source_fingerprint": stored,
            "current_source_fingerprint": current,
        }
    if current == acknowledged:
        return {
            "year": target.get("leave_year"),
            "source_year": metadata.get("source_leave_year"),
            "state": "acknowledged",
            "stored_source_fingerprint": stored,
            "current_source_fingerprint": current,
            "acknowledged_source_fingerprint": acknowledged,
        }
    recomputed = _recomputed_openings(target, source, config)
    return {
        "year": target.get("leave_year"),
        "source_year": metadata.get("source_leave_year"),
        "state": "stale",
        "source_changed": True,
        "stored_source_fingerprint": stored,
        "current_source_fingerprint": current,
        "acknowledged_source_fingerprint": acknowledged,
        **recomputed,
    }


def _recomputed_openings(target: dict, source: dict, config: dict) -> dict:
    """The openings and reductions derive_carryover would produce today."""
    try:
        _, summary = derive_carryover(
            source,
            target["leave_year"],
            config,
            start=target.get("leave_year_start"),
            pay_periods=target.get("pay_period_count"),
        )
    except AccountingError:
        return {}
    return {
        "recomputed_opening_balances": summary.get("opening_balances", {}),
        "reductions": summary.get("adjustments", []),
    }


def carryover_chain_status(files: dict[str, dict], config: dict) -> list[dict]:
    """Staleness for every linked year in a store file map (read-only).

    ``files`` maps ``leave_years/<year>.json`` to the parsed ledger, and the
    walker resolves each linked year's source from the same map.
    """
    rows: list[dict] = []
    years = sorted(int(name.removeprefix("leave_years/").removesuffix(".json")) for name in files)
    for year in years:
        target = files.get(f"leave_years/{year}.json")
        if target is None or target.get("initialization", {}).get("mode") != "carryover":
            continue
        source_year = target["initialization"].get("source_leave_year")
        source = files.get(f"leave_years/{source_year}.json") if isinstance(source_year, int) else None
        rows.append(carryover_status_for(target, source, config))
    return rows


def acknowledge_carryover(target: dict, fingerprint: str) -> dict:
    """Record a reviewed-and-declined source fingerprint on the target ledger.

    Returns a copy of the target with the acknowledgment marker set; the
    caller publishes it through its own writer.
    """
    work = deepcopy(target)
    initialization = work.setdefault("initialization", {})
    initialization["acknowledged_source_fingerprint"] = fingerprint
    return work


def category_policy_safe(category: str, rules: dict) -> bool:
    try:
        return category_policy(category, rules).mode in {"balance_carryover", "lot_carryover"}
    except ValueError:
        return False


def replace_generated(target: dict, derived: dict, config: dict, *, allow_parental_conflicts: bool = False) -> dict:
    """Replace only marked derived records; reject orphan links and deficits."""
    result = deepcopy(target)
    genuine = [
        deepcopy(tx)
        for tx in target.get("transactions", [])
        if not tx.get("carryover_generated") and tx.get("source") != "expiration-engine"
    ]
    generated = [deepcopy(tx) for tx in derived["transactions"] if tx.get("carryover_generated")]
    old_by_id = {tx.get("id"): tx for tx in target.get("transactions", [])}
    for row in generated:
        old = old_by_id.get(row["id"], {})
        if old.get("extension_approved_in_leave_year") == target.get("leave_year"):
            rule = effective_rules(config).get(row["category"], {})
            if not rule.get("allow_extension"):
                raise AccountingError("EXPIRATION_OUTSIDE_POLICY", f"Extension disabled for {row['category']}")
            if str(old.get("expiration_date", "")) > str(row.get("expiration_date", "")):
                for field in (
                    "original_expiration_date",
                    "expiration_date",
                    "expiration_pay_period",
                    "expiration_extension_reason",
                    "expiration_extended_at",
                    "expiration_extensions",
                    "extension_approved_in_leave_year",
                ):
                    if field in old:
                        row[field] = deepcopy(old[field])
    if not any(tx.get("carryover_generated") for tx in target.get("transactions", [])) and any(
        tx.get("source") == "expiration-rollover" for tx in genuine
    ):
        raise AccountingError("CONFLICTING_CARRYOVER", "Legacy rollover requires explicit opening repair")
    ids = {tx["id"] for tx in generated}
    if any(tx.get("id") in ids for tx in genuine):
        raise AccountingError("CONFLICTING_CARRYOVER", "Generated ID collides with genuine activity")
    for key in ("starting_balances", "carryover_from_previous_year", "initialization"):
        result[key] = deepcopy(derived[key])
    result["transactions"] = [*generated, *genuine]
    work = deepcopy(result)
    state = synchronize_expirations(
        work, config, as_of=date.fromisoformat(result["leave_year_end"]), include_nonexpiring=True
    )
    conflicts = [w for w in state["warnings"] if w["code"] == "CONFLICTING_CARRYOVER"]
    conflicts.extend(
        w
        for w in state["warnings"]
        if w["code"] == "MISSING_LOT_PROVENANCE"
        and not float(result.get("starting_balances", {}).get(w.get("category"), 0))
    )
    if allow_parental_conflicts:
        # Reads preserve orphaned historical PPL usage for diagnostics. Explicit
        # reconciliation/mutations must still reject an invalid proposed state.
        conflicts = [row for row in conflicts if row.get("category") != "ppl"]
    if conflicts:
        raise AccountingError("CONFLICTING_CARRYOVER", str(conflicts))
    return result


def creation_plan(
    base: Path, from_year: int, to_year: int, *, start: str | None = None, pay_periods: int | None = None
) -> tuple[dict, dict]:
    path = base / "leave_years" / f"{to_year}.json"
    if path.exists() or path.is_symlink():
        raise AccountingError("DESTINATION_EXISTS", f"{path}; use carryover-reconcile for an existing linked year")
    config = load_json(base / "config.json") if (base / "config.json").exists() else {}
    _require_no_pending_reconciliation(base)
    return creation_plan_from(
        lambda year: read_raw(base, year), config, from_year, to_year, start=start, pay_periods=pay_periods
    )


def creation_plan_from(
    read_year: Callable[[int], dict],
    config: dict,
    from_year: int,
    to_year: int,
    *,
    start: str | None = None,
    pay_periods: int | None = None,
) -> tuple[dict, dict]:
    """Plan a new linked year from an explicit snapshot shared by both clients."""
    source = resolve_snapshot_from(read_year, from_year, config)
    target, summary = derive_carryover(source, to_year, config, start=start, pay_periods=pay_periods)
    summary["warnings"].extend(source.warnings)
    summary.update(
        {
            "preview_fingerprint": fingerprint({"target": target, "source": read_year(from_year), "config": config}),
            "created_file": None,
            "created_transaction_ids": [],
        }
    )
    return target, summary


def apply_creation(base: Path, target: dict, summary: dict, expected: str | None = None) -> dict:
    current_target, current_summary = creation_plan(
        base,
        target["initialization"]["source_leave_year"],
        target["leave_year"],
        start=target["leave_year_start"],
        pay_periods=target["pay_period_count"],
    )
    if current_summary["preview_fingerprint"] != summary["preview_fingerprint"]:
        raise AccountingError("STALE_PREVIEW", "Source or policy changed; regenerate the preview")
    target = current_target
    if expected is not None and expected != summary["preview_fingerprint"]:
        raise AccountingError("STALE_PREVIEW", "Source or policy changed; regenerate the preview")
    path = base / "leave_years" / f"{target['leave_year']}.json"
    if path.parent.is_symlink() or path.is_symlink():
        raise AccountingError("INVALID_PATH", "Leave-year paths must not be symbolic links")
    path.parent.mkdir(parents=True, exist_ok=True)
    atomic_write_json(path, target, overwrite=False)
    return {
        **summary,
        "action": "applied",
        "created_file": str(path),
        "created_transaction_ids": [tx["id"] for tx in target["transactions"] if tx.get("carryover_generated")],
    }


def reconciliation_plan(base: Path, year: int, *, repair_openings: bool = False) -> tuple[dict[int, dict], dict]:
    journal = base / "carryover-reconciliation.json"
    if journal.exists():
        raise AccountingError("RECOVERY_REQUIRED", "Run carryover-reconcile --recover before another apply")
    config = load_json(base / "config.json") if (base / "config.json").exists() else {}
    return reconciliation_plan_from(
        lambda requested: read_raw(base, requested),
        lambda requested: (base / "leave_years" / f"{requested}.json").exists(),
        config,
        year,
        repair_openings=repair_openings,
    )


def reconciliation_plan_from(
    read_year: Callable[[int], dict],
    year_exists: Callable[[int], bool],
    config: dict,
    year: int,
    *,
    repair_openings: bool = False,
) -> tuple[dict[int, dict], dict]:
    """Plan linked changes using the revised successor as the next source."""
    changes = {}
    originals = {}
    rows = []
    cache: dict[int, Snapshot] = {}
    current = year
    while year_exists(current):
        raw = read_year(current)
        originals[current] = raw
        metadata = _initialization(raw)
        mode = metadata.get("mode", metadata.get("method"))
        year_warnings = []
        if mode != "carryover":
            if current != year:
                break
            if not repair_openings:
                raise AccountingError(
                    "MANUAL_BOUNDARY",
                    "This leave year was set up with its own starting balances, not a "
                    "carryover from the previous year, so it can't be reconciled with "
                    "it. Its starting balances stay independent and can be corrected "
                    "individually.",
                )
            updated = deepcopy(raw)
        else:
            source_year = metadata["source_leave_year"]
            source = cache.get(source_year) or resolve_snapshot_from(read_year, source_year, config, cache=cache)
            if source_year != current - 1:
                raise AccountingError("SOURCE_NOT_CONTIGUOUS", f"Invalid predecessor for {current}")
            derived, derivation = derive_carryover(
                source, current, config, start=raw["leave_year_start"], pay_periods=raw["pay_period_count"]
            )
            year_warnings = derivation["warnings"]
            updated = replace_generated(raw, derived, config)
        if repair_openings:
            updated["transactions"] = [
                tx
                for tx in updated.get("transactions", [])
                if not (
                    tx.get("direction") == "starting_balance"
                    and not tx.get("carryover_generated")
                    and tx.get("category") in updated.get("starting_balances", {})
                )
            ]
        snapshot = Snapshot(updated)
        snapshot.config, snapshot.warnings = config, []
        from .parental import history, validate_parental_state

        snapshot.entitlement_history = history(source) if mode == "carryover" else []
        validate_parental_state(snapshot, config)
        cache[current] = snapshot
        old_lots = [tx for tx in raw.get("transactions", []) if tx.get("source") == "expiration-rollover"]
        new_lots = [tx for tx in updated.get("transactions", []) if tx.get("source") == "expiration-rollover"]
        changed = fingerprint(raw) != fingerprint(updated)
        rows.append(
            {
                "leave_year": current,
                "warnings": year_warnings,
                "changed": changed,
                "old_openings": raw.get("carryover_from_previous_year", raw.get("starting_balances", {})),
                "new_openings": updated.get("carryover_from_previous_year", updated.get("starting_balances", {})),
                "old_lots": old_lots,
                "new_lots": new_lots,
                "removed_lot_ids": sorted({tx["id"] for tx in old_lots} - {tx["id"] for tx in new_lots}),
            }
        )
        if changed:
            changes[current] = updated
        current += 1
        if year_exists(current):
            next_raw = read_year(current)
            if _initialization(next_raw).get("source_leave_year") != current - 1:
                break
    if not rows:
        raise AccountingError("MISSING_SOURCE_YEAR", f"Leave year {year} does not exist")
    summary = {
        "action": "preview",
        "repair_openings": repair_openings,
        "years": rows,
        "affected_years": sorted(changes),
        "warnings": [warning for row in rows for warning in row.get("warnings", [])],
        "preview_fingerprint": fingerprint({"originals": originals, "changes": changes, "config": config}),
    }
    return changes, summary


def apply_reconciliation(base: Path, changes: dict[int, dict], summary: dict, expected: str | None = None) -> dict:
    # Recheck the original files even for direct service callers. CLI callers
    # also hold the datastore lock across planning and all writes.
    _require_no_pending_reconciliation(base)
    if summary.get("years"):
        _, current_summary = reconciliation_plan(
            base, summary["years"][0]["leave_year"], repair_openings=summary.get("repair_openings", False)
        )
        if current_summary["preview_fingerprint"] != summary["preview_fingerprint"]:
            raise AccountingError("STALE_PREVIEW", "Source, destination, or policy changed; regenerate preview")
    if expected is not None and summary["preview_fingerprint"] != expected:
        raise AccountingError("STALE_PREVIEW", "Source, destination, or policy changed; regenerate the preview")
    if not changes:
        return {**summary, "action": "unchanged", "backups": []}
    paths = {year: base / "leave_years" / f"{year}.json" for year in changes}
    if any(path.is_symlink() or path.parent.is_symlink() for path in paths.values()):
        raise AccountingError("INVALID_PATH", "Leave-year paths must not be symbolic links")
    originals = {str(year): base64.b64encode(path.read_bytes()).decode("ascii") for year, path in paths.items()}
    backups = [str(backup_file(path)) for path in paths.values()]
    journal = base / RECONCILIATION_JOURNAL
    atomic_write_json(
        journal, {"version": 1, "state": "pending", "originals": originals, "backups": backups}, overwrite=False
    )
    try:
        for year, updated in changes.items():
            atomic_write_json(paths[year], updated)
    except Exception as exc:
        try:
            recover_reconciliation(base)
        except Exception as recovery:
            raise AccountingError(
                "INCOMPLETE_RECONCILIATION", f"Apply failed: {exc}; recovery required: {recovery}; backups: {backups}"
            ) from exc
        raise AccountingError(
            "RECONCILIATION_ROLLED_BACK", f"Apply failed and all original ledgers restored: {exc}"
        ) from exc
    journal.unlink()
    return {**summary, "action": "applied", "backups": backups}


def recover_reconciliation(base: Path) -> dict:
    journal = base / RECONCILIATION_JOURNAL
    if journal.is_symlink():
        raise AccountingError("INVALID_PATH", "Reconciliation recovery journal cannot be a symbolic link")
    if not journal.exists():
        return {"action": "unchanged", "recovered_years": []}
    state = load_json(journal)
    if (
        not isinstance(state, dict)
        or state.get("state") != "pending"
        or not isinstance(state.get("originals"), dict)
        or state.get("version", 0) not in (0, 1)
    ):
        raise AccountingError("RECOVERY_REQUIRED", "Invalid reconciliation recovery journal. Keep it for inspection.")
    # Legacy journals stored objects, not bytes. Recover them as before, by
    # encoding their contents; do not trust the recorded backup paths.
    check_write(journal)
    targets = {}
    for year, encoded in state["originals"].items():
        raw = base64.b64decode(encoded, validate=True) if state.get("version") == 1 else None
        original = json.loads(raw.decode("utf-8")) if raw is not None else encoded
        if not (
            year.isascii()
            and year.isdecimal()
            and str(int(year)) == year
            and isinstance(original, dict)
            and int(year) == original.get("leave_year")
        ):
            raise AccountingError("INVALID_LEDGER", "Invalid recovery journal year")
        path = base / "leave_years" / f"{year}.json"
        if path.is_symlink() or path.parent.is_symlink():
            raise AccountingError("INVALID_PATH", "Invalid recovery target")
        check_write(path)
        targets[path] = raw if raw is not None else dump_store_json(original).encode("utf-8")
    for path, raw in targets.items():
        atomic_write_bytes(path, raw)
    journal.unlink()
    return {"action": "recovered", "recovered_years": sorted(int(year) for year in state["originals"])}


_RESTORED_EXTENSION_FIELDS = (
    "expiration_extension_reason",
    "expiration_extensions",
    "extension_approved_in_leave_year",
)
_RESTORED_REPAIR_DISPOSITIONS = {"expired", "forfeited", "paid_out"}


def _restored_chain(files: dict[int, dict], origin_year: int, origin_id: str) -> dict[int, list[dict]]:
    """Follow one restored lot's explicitly linked descendant rows.

    Modern carried rows carry the origin key; every carried row also links its
    immediate predecessor through ``carried_from_transaction_id``, so legacy
    rows without an origin key are still followed one hop at a time. Returns a
    map of leave year -> descendant rows, nearest year first.
    """
    origin_key = f"{origin_year}:{origin_id}"
    chain: dict[int, list[dict]] = {}
    heads = {origin_id}
    for descendant_year in sorted(year for year in files if year > origin_year):
        rows = [
            tx
            for tx in files[descendant_year].get("transactions", [])
            if tx.get("origin_key") == origin_key or str(tx.get("carried_from_transaction_id") or "") in heads
        ]
        if rows:
            chain[descendant_year] = rows
            heads = {str(row["id"]) for row in rows}
    return chain


def _repair_restored_lot_changes(
    files: dict[int, dict], config: dict, year: int, transaction_id: str, *, attest_app_computed: bool
) -> tuple[dict[int, dict], dict]:
    """Plan a single-lot restored-deadline repair (D6) without writing.

    The operator attests that the stored deadline of one app-computed lot (and
    its explicitly linked carried copies) came from the old rule. The plan
    updates only derived deadline fields and removes the engine disposal the
    old deadline produced; every genuine row stays byte-identical or the
    repair refuses. Nothing is written here.
    """
    if not attest_app_computed:
        raise AccountingError(
            "ATTESTATION_REQUIRED",
            "Repair requires --confirm-app-computed: attest from payroll evidence that this "
            "stored deadline was computed by the app, never confirmed by HR.",
        )
    origin_raw = files.get(year)
    if origin_raw is None:
        raise AccountingError("MISSING_SOURCE_YEAR", f"Leave year {year} is missing")
    origin = next((tx for tx in origin_raw.get("transactions", []) if str(tx.get("id")) == transaction_id), None)
    if origin is None:
        raise AccountingError("TRANSACTION_NOT_FOUND", f"Transaction not found: {transaction_id}")
    if origin.get("category") != "restored_annual" or origin.get("direction") not in {"earned", "restored"}:
        raise AccountingError("INVALID_REPAIR", f"{transaction_id} is not a restored annual lot in {year}")
    if not transaction_is_effective(origin):
        raise AccountingError("INVALID_REPAIR", f"{transaction_id} is void or inactive")
    restored_rule = effective_rules(config).get("restored_annual", {})
    knob = int(restored_rule.get("expiration_leave_years_after_restored", STANDARD_RESTORED_YEARS))
    if knob != STANDARD_RESTORED_YEARS:
        raise AccountingError(
            "INVALID_REPAIR",
            f"rules.restored_annual.expiration_leave_years_after_restored is {knob}: a legacy custom "
            "policy, not the standard two-calendar-year rule; the stored deadline is not eligible "
            "for this repair",
        )
    if any(origin.get(field) for field in _RESTORED_EXTENSION_FIELDS):
        raise AccountingError(
            "INVALID_REPAIR", f"{transaction_id} has an explicit approved extension or HR date; repair refuses"
        )
    carried_origin = bool(origin.get("carryover_generated") or origin.get("source") == "expiration-rollover")
    if carried_origin and not origin.get("original_earned_date"):
        raise AccountingError(
            "INVALID_REPAIR",
            "The named lot is an ambiguous legacy carried row: its restoration date is unrecorded, "
            "so the standard deadline cannot be computed",
        )
    anchor = date.fromisoformat(str(origin.get("original_earned_date") or origin["date"]))
    anniversary = add_calendar_years(anchor, STANDARD_RESTORED_YEARS)
    schedule = leave_year_schedule_from_files({f"leave_years/{y}.json": raw for y, raw in files.items()})
    try:
        deadline_plan = _restored_deadline(origin, restored_rule, origin_raw, schedule)
    except ExpirationAnchorUnknown as exc:
        raise AccountingError("INVALID_REPAIR", f"No trustworthy restoration anchor: {exc}") from exc
    containing_year = int(deadline_plan["containing_leave_year"])
    proposed_iso = str(deadline_plan["deadline"])
    verified = bool(deadline_plan["boundary_verified"])
    proposed = date.fromisoformat(proposed_iso)
    current = origin.get("expiration_date")
    if current is None:
        raise AccountingError(
            "INVALID_REPAIR",
            "The named lot has no stored deadline: reads already derive the corrected value from the "
            "restoration date, so there is nothing to repair",
        )
    current_iso = str(current)
    current_date = date.fromisoformat(current_iso)
    chain_ids = {str(origin["id"])}
    known_chain = {transaction_id}
    descendants: dict[int, list[dict]] = {}
    warnings: list[dict] = []
    for descendant_year, rows in _restored_chain(files, year, transaction_id).items():
        for row in rows:
            row_id = str(row["id"])
            chain_ids.add(row_id)
            link = row.get("carried_from_transaction_id")
            if link and str(link) not in known_chain:
                warnings.append(
                    {
                        "code": "REPAIR_CHAIN_GAP",
                        "leave_year": descendant_year,
                        "transaction_id": row_id,
                        "message": (
                            "This carried copy links a missing predecessor; its origin key still "
                            "identifies the repaired lot, so its deadline is updated"
                        ),
                    }
                )
            known_chain.add(row_id)
            if row.get("category") != "restored_annual":
                raise AccountingError("INVALID_REPAIR", f"Descendant {row_id} is not a restored annual lot")
            if any(row.get(field) for field in _RESTORED_EXTENSION_FIELDS):
                raise AccountingError(
                    "INVALID_REPAIR",
                    f"Descendant {row_id} has an explicit approved extension or HR date; repair refuses",
                )
            if not row.get("original_earned_date"):
                raise AccountingError(
                    "INVALID_REPAIR",
                    f"Descendant {row_id} is an ambiguous legacy carried row without a recorded restoration date",
                )
            stored = row.get("expiration_date")
            if stored not in (None, current_iso, proposed_iso):
                raise AccountingError(
                    "INVALID_REPAIR",
                    f"Descendant {row_id} carries a different deadline ({stored}); an HR date downstream "
                    "cannot be overwritten safely",
                )
        descendants[descendant_year] = rows
    # Refuse settled payroll losses tied to the chain: genuine (non-engine)
    # disposals are history; only engine rows derived from the old deadline
    # are regenerated by the repair.
    for candidate_year in sorted({year, *descendants}):
        for tx in files[candidate_year].get("transactions", []):
            if (
                transaction_is_effective(tx)
                and tx.get("category") == "restored_annual"
                and tx.get("direction") in _RESTORED_REPAIR_DISPOSITIONS
                and str(tx.get("earned_transaction_id") or "") in chain_ids
                and tx.get("source") != "expiration-engine"
            ):
                raise AccountingError(
                    "INVALID_REPAIR",
                    f"A settled {tx.get('direction')} of this lot exists in {candidate_year}; "
                    "a real payroll loss is never restored",
                )
    originals: dict[int, dict] = {}
    changes: dict[int, dict] = {}
    rows_plan = []
    old_effective = (current_date + timedelta(days=1)).isoformat()
    for candidate_year in sorted({year, *descendants}):
        stored = deepcopy(files[candidate_year])
        originals[candidate_year] = files[candidate_year]
        edited = deepcopy(stored)
        edited_ids = (
            {transaction_id} if candidate_year == year else {str(row["id"]) for row in descendants[candidate_year]}
        )
        for tx in edited.get("transactions", []):
            if (
                str(tx.get("id")) in edited_ids
                and tx.get("expiration_date") is not None
                and str(tx.get("expiration_date")) != proposed_iso
            ):
                tx["expiration_date"] = proposed_iso
                tx["original_expiration_date"] = proposed_iso
                tx["expiration_pay_period"] = None
        removed = [
            tx
            for tx in edited.get("transactions", [])
            if tx.get("source") == "expiration-engine"
            and str(tx.get("earned_transaction_id") or "") in edited_ids
            and str(tx.get("date")) == old_effective
        ]
        edited["transactions"] = [
            tx
            for tx in edited.get("transactions", [])
            if not (
                tx.get("source") == "expiration-engine"
                and str(tx.get("earned_transaction_id") or "") in edited_ids
                and str(tx.get("date")) == old_effective
            )
        ]
        # Safety replay at the year-end horizon: the repaired state must keep
        # every genuine row byte-identical. Any intervening use whose
        # allocation would change makes the repair unsafe and refuses it.
        year_end = date.fromisoformat(stored["leave_year_end"])
        before_probe = deepcopy(stored)
        after_probe = deepcopy(edited)
        synchronize_expirations(before_probe, config, as_of=year_end, include_nonexpiring=True, schedule=schedule)
        synchronize_expirations(after_probe, config, as_of=year_end, include_nonexpiring=True, schedule=schedule)

        def genuine(ledger: dict) -> dict:
            # The chain rows themselves are the approved repair surface, so
            # their deadline fields are excluded from the comparison; every
            # other genuine row must stay byte-identical.
            return {
                str(tx["id"]): tx
                for tx in ledger.get("transactions", [])
                if str(tx.get("id")) not in edited_ids
                and not tx.get("carryover_generated")
                and tx.get("source") != "expiration-engine"
            }

        if genuine(before_probe) != genuine(after_probe):
            raise AccountingError(
                "INVALID_REPAIR",
                f"Intervening use in {candidate_year} cannot be reconciled safely with the corrected "
                "deadline; the repair refuses rather than reallocate history",
            )
        lot_rows = []
        for tx in edited.get("transactions", []):
            if str(tx.get("id")) not in edited_ids:
                continue
            stored_row = next(
                (s for s in stored.get("transactions", []) if str(s.get("id")) == str(tx.get("id"))), None
            )
            stored_deadline = stored_row.get("expiration_date") if stored_row else None
            lot_rows.append(
                {
                    "lot_id": tx["id"],
                    "role": "origin" if candidate_year == year else "descendant",
                    "hours": tx.get("hours"),
                    "current_deadline": str(stored_deadline or proposed_iso),
                    "proposed_deadline": proposed_iso,
                    "updated": bool(stored_deadline is not None and str(stored_deadline) != proposed_iso),
                }
            )
        changed = fingerprint(edited) != fingerprint(stored)
        if changed:
            changes[candidate_year] = edited
        rows_plan.append(
            {
                "path": f"leave_years/{candidate_year}.json",
                "leave_year": candidate_year,
                "changed": changed,
                "lots": lot_rows,
                "removed_derived_transaction_ids": [str(tx["id"]) for tx in removed],
                "added_derived_transaction_ids": [],
            }
        )
    summary = {
        "action": "preview",
        "repair_restored_lot": {
            "transaction_id": transaction_id,
            "source_leave_year": year,
            "anchor_date": anchor.isoformat(),
            "anniversary_date": anniversary.isoformat(),
            "containing_leave_year": containing_year,
            "deadline_boundary_verified": verified,
            "current_deadline": current_iso,
            "proposed_deadline": proposed_iso,
            "first_ineligible_day": (proposed + timedelta(days=1)).isoformat(),
        },
        "files": rows_plan,
        "affected_years": sorted(changes),
        "warnings": warnings,
        "preview_fingerprint": fingerprint({"originals": originals, "changes": changes, "config": config}),
    }
    return changes, summary


def repair_restored_lot_plan(
    base: Path, year: int, transaction_id: str, *, attest_app_computed: bool = False
) -> tuple[dict[int, dict], dict]:
    """Read the store and plan one reviewed restored-lot deadline repair."""
    _require_no_pending_reconciliation(base)
    config = load_json(base / "config.json") if (base / "config.json").exists() else {}
    files: dict[int, dict] = {}
    years_dir = base / "leave_years"
    if years_dir.is_dir():
        for path in sorted(years_dir.glob("*.json")):
            try:
                year_number = int(path.name.removesuffix(".json"))
            except ValueError:
                continue
            files[year_number] = read_raw(base, year_number)
    return _repair_restored_lot_changes(files, config, year, transaction_id, attest_app_computed=attest_app_computed)


def apply_restored_lot_repair(base: Path, changes: dict[int, dict], summary: dict, expected: str | None = None) -> dict:
    """Write a reviewed repair under the same backup/journal protection.

    The plan is re-read and re-fingerprinted first, so any edit between the
    preview and this apply raises ``STALE_PREVIEW`` and writes nothing. The
    interrupted-apply journal and recovery are the existing shared ones.
    """
    _require_no_pending_reconciliation(base)
    repair = summary.get("repair_restored_lot") or {}
    _, current_summary = repair_restored_lot_plan(
        base,
        int(repair["source_leave_year"]),
        str(repair["transaction_id"]),
        attest_app_computed=True,
    )
    if current_summary["preview_fingerprint"] != summary["preview_fingerprint"]:
        raise AccountingError("STALE_PREVIEW", "Lot, chain, source, or policy changed; regenerate the preview")
    if expected is not None and summary["preview_fingerprint"] != expected:
        raise AccountingError("STALE_PREVIEW", "Source or policy changed; regenerate the preview")
    if not changes:
        return {**summary, "action": "unchanged", "backups": []}
    paths = {year: base / "leave_years" / f"{year}.json" for year in changes}
    if any(path.is_symlink() or path.parent.is_symlink() for path in paths.values()):
        raise AccountingError("INVALID_PATH", "Leave-year paths must not be symbolic links")
    originals = {str(year): base64.b64encode(path.read_bytes()).decode("ascii") for year, path in paths.items()}
    backups = [str(backup_file(path)) for path in paths.values()]
    journal = base / RECONCILIATION_JOURNAL
    atomic_write_json(
        journal, {"version": 1, "state": "pending", "originals": originals, "backups": backups}, overwrite=False
    )
    try:
        for year, updated in changes.items():
            atomic_write_json(paths[year], updated)
    except Exception as exc:
        try:
            recover_reconciliation(base)
        except Exception as recovery:
            raise AccountingError(
                "INCOMPLETE_RECONCILIATION", f"Apply failed: {exc}; recovery required: {recovery}; backups: {backups}"
            ) from exc
        raise AccountingError(
            "RECONCILIATION_ROLLED_BACK", f"Apply failed and all original ledgers restored: {exc}"
        ) from exc
    journal.unlink()
    return {**summary, "action": "applied", "backups": backups}


def manual_ledger(
    year: int,
    start: str,
    annual_accrual: float,
    balances: dict,
    *,
    pay_periods: int | None = None,
    config: dict | None = None,
) -> dict:
    """Independent manual baseline; never discovers or imports older years."""
    if any(float(balances.get(category, 0.0)) for category in ("ppl", "fmla")):
        raise AccountingError("INVALID_PARENTAL_OPENING", "PPL needs a dated earned entitlement; FMLA is usage only")
    if not 1 <= year <= 9998:
        raise AccountingError("INVALID_YEAR", "Leave-year identifier must be between 1 and 9998")
    increment = _number((config or {}).get("defaults", {}).get("time_increment_hours", 0.25), "time increment")
    if increment <= 0:
        raise AccountingError("INVALID_HOURS", "Time increment must be positive")
    for category, value in {**balances, "annual_accrual": annual_accrual}.items():
        hours = _number(value, category)
        if hours < 0 or abs(hours / increment - round(hours / increment)) > EPSILON:
            raise AccountingError("INVALID_HOURS", f"{category} must be nonnegative in increments of {increment}")
    first = date.fromisoformat(start)
    count = (
        pay_periods
        if pay_periods is not None
        else (
            leave_year_period_count(first, year) if first.month == 1 and first.year == year and first.day <= 14 else 26
        )
    )
    if count not in {26, 27}:
        raise AccountingError("UNSUPPORTED_PAY_PERIODS", "Choose 26 or 27 periods")
    periods = generate_pay_periods(first, count)
    ledger = {
        "schema_version": 1,
        "leave_year": year,
        "leave_year_start": start,
        "leave_year_end": periods[-1]["end_date"],
        "pay_period_count": count,
        "pay_periods": periods,
        "annual_leave_accrual_hours": annual_accrual,
        "sick_leave_accrual_hours": (config or {}).get("defaults", {}).get("sick_leave_accrual_hours", 4.0),
        "starting_balances": deepcopy(balances),
        "carryover_from_previous_year": deepcopy(balances),
        "transactions": [],
        "holidays": [],
        "initialization": {"mode": "manual", "method": "manual", "source_leave_year": None},
        "rollover_status": {
            "rolled_from_previous_year": False,
            "rolled_to_next_year": False,
            "rollover_completed_at": None,
        },
    }
    seed_accruals(ledger, config=config)
    return ledger


def preflight_creation(base: Path, command: str, parameters: dict) -> None:
    """Validate creation before even creating a datastore lock file.

    Planning is repeated under the writer lock before apply; this first pass
    ensures rejected modes, existing destinations, and stale previews are inert.
    """
    year = parameters.get("year", parameters.get("to_year"))
    source_year = parameters.get("from_year")
    if command == "init" and source_year is not None:
        manual_values = [
            value for name, value in parameters.items() if name.endswith("_start") and name != "leave_year_start"
        ]
        if (
            parameters.get("manual")
            or any(value is not None for value in manual_values)
            or parameters.get("annual_accrual") is not None
            or parameters.get("standard_schedule")
            or parameters.get("custom_schedule")
        ):
            raise AccountingError(
                "MIXED_INITIALIZATION_MODES", "--from-year cannot include manual options, even zero-valued flags"
            )
    path = base / "leave_years" / f"{year}.json"
    if path.exists() or path.is_symlink():
        raise AccountingError("DESTINATION_EXISTS", str(path))
    expected = parameters.get("expected_fingerprint")
    if source_year is not None:
        from .cli_helpers import parse_iso_date

        start = parameters.get("leave_year_start")
        _, summary = creation_plan(
            base,
            source_year,
            year,
            start=parse_iso_date(start).isoformat() if start else None,
            pay_periods=parameters.get("pay_periods"),
        )
        token = summary["preview_fingerprint"]
    else:
        from .cli_helpers import parse_iso_date

        start = parameters.get("leave_year_start")
        if not start:
            raise AccountingError("MISSING_START_DATE", "Manual mode requires --leave-year-start")
        config = load_json(base / "config.json") if (base / "config.json").exists() else {}
        ledger_config = config
        if parameters.get("standard_schedule"):
            # The profile choice is a fresh-setup feature; existing stores
            # activate through the reviewed accrual-profile flow. Preflight
            # mirrors the command so the reviewed fingerprint stays stable.
            if (base / "config.json").exists():
                raise AccountingError(
                    "EXISTING_STORE",
                    "--standard-schedule activates the profile for existing stores; "
                    "use accrual-profile --from-year YEAR --preview instead",
                )
            ledger_config = deepcopy(config)
            ledger_config.setdefault("rules", {}).setdefault("annual", {})["standard_schedule_from_leave_year"] = year
        balances = {
            name[:-6]: 0.0 if value is None else value
            for name, value in parameters.items()
            if name.endswith("_start") and name != "leave_year_start"
        }
        ledger = manual_ledger(
            year,
            parse_iso_date(start).isoformat(),
            6.0 if parameters.get("annual_accrual") is None else parameters["annual_accrual"],
            balances,
            pay_periods=parameters.get("pay_periods"),
            config=ledger_config,
        )
        token = fingerprint({"ledger": ledger, "config": config})
    if expected is not None and expected != token:
        raise AccountingError("STALE_PREVIEW", "Source, inputs or policy changed; regenerate preview")
