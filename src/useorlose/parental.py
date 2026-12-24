"""PPL event windows and FMLA first-use periods on canonical private snapshots.

No derived FMLA credit/debit is persisted. PPL use contributes once to FMLA and
once to physical absence; explicit FMLA is entitlement tracking only.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from copy import deepcopy
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from hashlib import sha256
from math import isfinite
from pathlib import Path

from .transaction_effects import transaction_is_effective

EPSILON = 1e-6
CATEGORY_LABELS = {"ppl": "Paid Parental Leave (PPL)", "fmla": "Family and Medical Leave Act (FMLA)"}
_ENTRY_FIELDS = ("date", "category", "direction", "hours")
_EVENT_FIELDS = (*_ENTRY_FIELDS, "status", "void")
_REQUEST_FIELDS = (
    "_fmla_overlap_acknowledged",
    "acknowledge_fmla_overlap",
    "review_id",
    "expected_review_id",
    "acknowledged_review_id",
    "write_timestamp",
)
_OVERLAP_MESSAGE = "PPL already consumes FMLA. Confirm the manual FMLA is additional non-PPL use."


@dataclass(frozen=True)
class WriteIssue:
    code: str
    field: str
    message: str


@dataclass(frozen=True)
class ParentalQuestion(WriteIssue):
    date: str
    transaction_ids: list[str]


@dataclass(frozen=True)
class ParentalWriteCheck:
    hard_blocks: list[WriteIssue]
    questions: list[ParentalQuestion]
    review_id: str | None
    ledger: dict | None


def anniversary(first: date) -> date:
    """First ineligible day after twelve calendar months (Feb 29 -> Feb 28)."""
    try:
        return first.replace(year=first.year + 1)
    except ValueError:
        return first.replace(year=first.year + 1, day=28)


def weekly_hours(config: dict | None) -> float:
    config = config or {}
    explicit = config.get("rules", {}).get("fmla", {}).get("weekly_hours")
    defaults = config.get("defaults", {})
    if explicit is not None:
        result = float(explicit)
    else:

        def clock(value):
            return datetime.strptime(value, "%H:%M")

        start, end = clock(defaults.get("workday_start", "07:00")), clock(defaults.get("workday_end", "15:30"))
        lunch_start, lunch_end = clock(defaults.get("lunch_start", "11:30")), clock(defaults.get("lunch_end", "12:00"))
        result = ((end - start).total_seconds() - (lunch_end - lunch_start).total_seconds()) / 3600
        result *= len(set(defaults.get("normal_workdays", ["mon", "tue", "wed", "thu", "fri"])))
    if not isfinite(result) or result <= 0:
        raise ValueError("INVALID_PARENTAL_POLICY: weekly scheduled hours must be positive and finite")
    return result


def history(ledger: dict) -> list[dict]:
    """Combine explicit ancestors and genuine local events, never carried credits."""
    supplied = getattr(ledger, "entitlement_history", ledger.get("entitlement_history", []))
    rows = [deepcopy(row) for row in supplied]
    for tx in ledger.get("transactions", []):
        if (
            tx.get("category") not in CATEGORY_LABELS
            or tx.get("carryover_generated")
            or tx.get("source") in {"expiration-rollover", "expiration-engine"}
        ):
            continue
        row = deepcopy(tx)
        row.setdefault("source_leave_year", ledger.get("leave_year"))
        rows.append(row)
    unique = {}
    for row in rows:
        key = (row.get("source_leave_year"), str(row.get("id")))
        if key in unique and unique[key] != row:
            raise ValueError(f"CONFLICTING_PARENTAL_HISTORY: duplicate event {key}")
        unique[key] = row
    return sorted(unique.values(), key=lambda row: (row["date"], str(row.get("source_leave_year")), row["id"]))


def fmla_report(
    ledger: dict,
    config: dict | None,
    as_of: date,
    *,
    today: date | None = None,
    _confirmed_only: bool = False,
    strict: bool = True,
) -> dict:
    today = today or date.today()
    week = weekly_hours(config)
    periods = []
    contributions = []
    warnings = []
    missing_tours = [
        row
        for row in history(ledger)
        if transaction_is_effective(row)
        and row.get("direction") in {"earned", "used"}
        and row["date"] <= as_of.isoformat()
        and "scheduled_weekly_hours" not in row
    ]
    if missing_tours:
        warnings.append(
            {
                "code": "UNVERIFIED_HISTORICAL_TOUR",
                "transaction_ids": [row["id"] for row in missing_tours],
                "message": "Historical tour is unverified; arithmetic assumes the configured weekly hours. Import agency-confirmed scheduled_weekly_hours for these events before relying on capacity.",
            }
        )
    # Every qualifying use belongs to exactly one 12-month window. The
    # window opens on the use's own date and stays eligible through the day
    # before its first anniversary — both ends inclusive — and a use on or
    # after that anniversary opens a fresh window instead of stretching the
    # old one past its limit.
    for tx in history(ledger):
        if not transaction_is_effective(tx) or tx.get("direction") != "used" or tx["date"] > as_of.isoformat():
            continue
        hours = float(tx["hours"])
        if hours <= EPSILON:
            continue
        day = date.fromisoformat(tx["date"])
        if not periods or day >= date.fromisoformat(periods[-1]["expiration_effective_date"]):
            periods.append(
                {
                    "start_date": day.isoformat(),
                    "last_eligible_usage_date": (anniversary(day) - timedelta(days=1)).isoformat(),
                    "expiration_effective_date": anniversary(day).isoformat(),
                    "used_hours": 0.0,
                    "used_weeks": 0.0,
                    "explicit_used_hours": 0.0,
                    "ppl_derived_hours": 0.0,
                    "provisional": False,
                }
            )
        period = periods[-1]
        # Each actual event is converted with its own recorded weekly tour.
        # The configured tour is only a fallback for rows that never
        # recorded one, and those rows were already flagged as unverified
        # above.
        event_week = float(tx.get("scheduled_weekly_hours", week))
        if not isfinite(event_week) or event_week <= 0:
            raise ValueError("INVALID_PARENTAL_POLICY: event weekly hours must be positive")
        period["used_hours"] += hours
        period["used_weeks"] += hours / event_week
        # Each PPL event is visited exactly once, so it contributes to FMLA
        # once, in the single window containing its date, as derived (not
        # explicit) consumption. Manual FMLA rows add to their own total;
        # a day holding both only gets a warning further down.
        period["ppl_derived_hours" if tx["category"] == "ppl" else "explicit_used_hours"] += hours
        # Only dated, past usage with a final status is confirmed. Planned,
        # requested, unresolved or future usage stays provisional: it is
        # included as an assumption, never reported as attendance that
        # actually happened.
        confirmed = day <= today and tx.get("status") in {"worked", "submitted", "certified", "reconciled"}
        if not confirmed:
            period["provisional"] = True
            warnings.append(
                {
                    "code": "PROVISIONAL_FMLA_USAGE",
                    "transaction_id": tx["id"],
                    "message": "Scheduled or unresolved usage is a planning assumption; reconcile actual leave taken.",
                }
            )
        if period["used_weeks"] > 12 + EPSILON:
            message = f"FMLA_LIMIT_EXCEEDED: {tx['id']} exceeds 12 workweeks starting {period['start_date']}"
            if strict:
                raise ValueError(message)
            warnings.append({"code": "FMLA_LIMIT_EXCEEDED", "transaction_id": tx["id"], "message": message})
        contributions.append(
            {
                "transaction_id": tx["id"],
                "source_leave_year": tx.get("source_leave_year"),
                "date": tx["date"],
                "hours": hours,
                "category": tx["category"],
                "physical_absence": tx["category"] == "ppl",
                "period_start": period["start_date"],
                "derived": tx["category"] == "ppl",
                "status": tx.get("status", "planned"),
                "confirmed": confirmed,
            }
        )
    current = periods[-1] if periods and as_of.isoformat() < periods[-1]["expiration_effective_date"] else None
    coverage = (config or {}).get("rules", {}).get("fmla", {}).get("history_complete_from")
    first = min((row["date"] for row in contributions), default=as_of.isoformat())
    complete = bool(coverage and date.fromisoformat(coverage).isoformat() <= first)
    for period in periods:
        period["history_verified"] = complete
        period["limit_verified"] = complete and not missing_tours
        period["provisional"] = period["provisional"] or not complete
    if not complete:
        warnings.append(
            {
                "code": "INCOMPLETE_FMLA_HISTORY",
                "message": "History incomplete: PPL/FMLA availability cannot be verified. Review prior FMLA period origins and usage, then set rules.fmla.history_complete_from to the verified coverage start.",
            }
        )
    for day in sorted({row["date"] for row in contributions}):
        same_day = [row for row in contributions if row["date"] == day]
        if {row["category"] for row in same_day} == {"ppl", "fmla"}:
            warnings.append(
                {
                    "code": "POSSIBLE_DUPLICATE_FMLA",
                    "date": day,
                    "message": "PPL already consumes FMLA automatically. Manual FMLA on this day must represent additional non-PPL use.",
                }
            )
    known_remaining = max(0.0, (12 - current["used_weeks"]) * week) if current else 12 * week
    confirmed = None
    if not _confirmed_only:
        confirmed_rows = [
            row
            for row in history(ledger)
            if row["date"] <= today.isoformat()
            and row.get("status") in {"worked", "submitted", "certified", "reconciled"}
        ]
        confirmed = fmla_report(
            {"transactions": confirmed_rows},
            config,
            min(as_of, today),
            today=today,
            _confirmed_only=True,
            strict=strict,
        )
    return {
        "balance": -current["used_hours"] if current else 0.0,
        "used_hours": current["used_hours"] if current else 0.0,
        "remaining_hours": known_remaining
        if complete and not missing_tours and not any(row["code"] == "FMLA_LIMIT_EXCEEDED" for row in warnings)
        else None,
        "known_remaining_hours": known_remaining,
        "limit_hours": 12 * week,
        "limit_workweeks": 12,
        "weekly_hours": week,
        "history_complete_from": coverage,
        "history_status": "complete" if complete else "incomplete",
        "schedule_status": "unverified" if missing_tours else "recorded",
        "provisional": bool(current and current["provisional"]),
        "confirmed_periods": confirmed["periods"] if confirmed else periods,
        "confirmed_period": confirmed["period"] if confirmed else current,
        "confirmed_balance": confirmed["balance"] if confirmed else (-current["used_hours"] if current else 0.0),
        "scheduled_contributions": [
            {
                "transaction_id": row["id"],
                "source_leave_year": row.get("source_leave_year"),
                "date": row["date"],
                "category": row["category"],
                "hours": float(row["hours"]),
                "status": row.get("status", "planned"),
                "derived": row["category"] == "ppl",
            }
            for row in history(ledger)
            if transaction_is_effective(row)
            and row["direction"] == "used"
            and row["date"] > min(as_of, today).isoformat()
        ],
        "explicit_used_hours": current["explicit_used_hours"] if current else 0.0,
        "ppl_derived_hours": current["ppl_derived_hours"] if current else 0.0,
        "period": current,
        "periods": periods,
        "contributions": contributions,
        "warnings": warnings,
    }


def parental_report(
    ledger: dict,
    config: dict | None = None,
    *,
    as_of: date | None = None,
    strict: bool = False,
    today: date | None = None,
) -> dict:
    from .expirations import synchronize_expirations

    as_of = as_of or date.today()
    work = deepcopy(ledger)
    state = synchronize_expirations(work, config, as_of=as_of)
    conflicts = [warning for warning in state["warnings"] if warning.get("category") == "ppl"]
    conflicts.extend(
        row
        for row in getattr(ledger, "warnings", ledger.get("accounting_warnings", []))
        if row.get("code") == "INVALID_PARENTAL_HISTORY"
    )
    if conflicts and strict:
        raise ValueError("INVALID_PPL_USAGE: " + str(conflicts))
    active = [lot for lot in state["lots"] if lot["category"] == "ppl" and lot["expiration_date"] >= as_of.isoformat()]
    available = min((state["remaining"][str(lot["id"])] for lot in active), default=0.0)
    fmla = fmla_report(ledger, config, as_of, strict=strict, today=today)
    details = ppl_windows(ledger, config, as_of, today=today)
    return {
        "as_of": as_of.isoformat(),
        "ppl_available_hours": available if not conflicts else None,
        "ppl_usable_hours": min(available, fmla["remaining_hours"])
        if fmla["remaining_hours"] is not None and not conflicts
        else None,
        "ppl_windows": details,
        "warnings": [*conflicts, *fmla["warnings"]],
        "fmla": fmla,
    }


def ppl_windows(ledger: dict, config: dict | None, as_of: date, *, today: date | None = None) -> list[dict]:
    """Audit original event windows, including future protected use and loss."""
    from .expirations import synchronize_expirations

    today = today or date.today()
    events = history(ledger)
    # IDs are unique within a year, not necessarily across legacy year files.
    # Namespace only this private audit calculation, retaining public source IDs.
    for event in events:
        event["_source_transaction_id"] = event["id"]
        event["id"] = f"{event.get('source_leave_year')}:{event['id']}"
        event.pop("earned_transaction_id", None)
    past = {"transactions": deepcopy(events)}
    state = synchronize_expirations(past, config, as_of=as_of)
    future = {"transactions": deepcopy(events)}
    horizon = max([as_of, *(date.fromisoformat(row["date"]) for row in events)])
    synchronize_expirations(future, config, as_of=horizon)
    rows = []
    week = weekly_hours(config)
    for lot in state["lots"]:
        if lot["category"] != "ppl":
            continue
        grant_week = float(lot.get("scheduled_weekly_hours", week))
        uses = []
        for use in future["transactions"]:
            allocation = next(
                (row for row in use.get("ppl_allocations", []) if row["transaction_id"] == lot["id"]), None
            )
            if allocation and transaction_is_effective(use) and use["direction"] == "used":
                uses.append(
                    {
                        "transaction_id": use["_source_transaction_id"],
                        "date": use["date"],
                        "hours": float(use["hours"]),
                        "current_schedule_hours": allocation["current_schedule_hours"],
                        "source_leave_year": use.get("source_leave_year"),
                        "status": use.get("status", "planned"),
                        "overlap_debit": len(use["ppl_allocations"]) > 1,
                    }
                )
        charged = sum(row["current_schedule_hours"] for row in uses if row["date"] <= as_of.isoformat())
        scheduled = sum(row["current_schedule_hours"] for row in uses if row["date"] > as_of.isoformat())
        remaining = max(0.0, float(lot["hours"]) * week / grant_week - charged)
        expired = lot["expiration_date"] < as_of.isoformat()
        rows.append(
            {
                "transaction_id": lot["_source_transaction_id"],
                "source_leave_year": lot.get("source_leave_year"),
                "earned_date": lot["date"],
                "earned_hours": float(lot["hours"]),
                "weekly_hours_at_grant": grant_week,
                "remaining_hours": remaining,
                "available_hours": 0.0 if expired else remaining,
                "recorded_used_hours": sum(
                    row["hours"] for row in uses if row["date"] <= min(as_of, today).isoformat()
                ),
                "scheduled_used_hours": scheduled,
                "protected_scheduled_hours": min(remaining, scheduled),
                "potential_unused_loss_hours": max(0.0, remaining - scheduled),
                "expired_unused_hours": remaining if expired else 0.0,
                "last_eligible_usage_date": lot["expiration_date"],
                "expiration_effective_date": anniversary(date.fromisoformat(lot["date"])).isoformat(),
                "uses": uses,
            }
        )
    return rows


def validate_parental_state(ledger: dict, config: dict | None, *, today: date | None = None, sync: bool = True) -> None:
    """Validate saved accounting, without imposing today's entry precision on history.

    The field-level checks run on every caller. The final strict conflict
    report (which synchronizes expirations) only runs when ``sync`` is true:
    read-side ancestry resolution passes ``sync=False`` so resolving one
    report never synchronizes expirations (H-8/ACCT-006: one replay per
    report), while the write/preview paths keep the strict check.
    """
    for category in CATEGORY_LABELS:
        if float(ledger.get("starting_balances", {}).get(category, 0.0)):
            raise ValueError("INVALID_PARENTAL_OPENING: PPL needs a dated earned entitlement; FMLA is usage only")
    relevant = [tx for tx in ledger.get("transactions", []) if tx.get("category") in CATEGORY_LABELS]
    if not relevant:
        return
    grants = set()
    for tx in relevant:
        hours = float(tx["hours"])
        if not isfinite(hours) or hours < 0:
            raise ValueError("INVALID_PARENTAL_HOURS: hours must be finite and nonnegative")
        if not tx.get("carryover_generated") and tx.get("source") != "expiration-engine":
            if hours <= 0:
                raise ValueError("INVALID_PARENTAL_HOURS: record positive hours; void unused entries")
            if (
                ledger.get("leave_year_start")
                and not ledger["leave_year_start"] <= tx["date"] <= ledger["leave_year_end"]
            ):
                raise ValueError("INVALID_PARENTAL_DATE: record the transaction in the leave year containing its date")
        event_week = float(tx.get("scheduled_weekly_hours", weekly_hours(config)))
        if not isfinite(event_week) or event_week <= 0:
            raise ValueError("INVALID_PARENTAL_POLICY: event weekly hours must be positive and finite")
        if tx["category"] == "fmla" and tx["direction"] != "used":
            raise ValueError("FMLA_USAGE_ONLY: FMLA cannot be earned or adjusted")
        if tx["category"] == "fmla" and (
            tx.get("carryover_generated")
            or tx.get("source") in {"carryover", "expiration-rollover", "expiration-engine"}
        ):
            raise ValueError("FMLA_USAGE_ONLY: FMLA has no generated rollover or expiration transactions")
        if tx["category"] == "ppl":
            if tx["direction"] not in {"earned", "used"} and not (
                tx["direction"] == "expired" and tx.get("source") == "expiration-engine"
            ):
                raise ValueError("INVALID_PPL_DIRECTION: record a dated earned entitlement or usage")
            if tx.get("source") == "expiration-engine" and tx["direction"] != "expired":
                raise ValueError("INVALID_PPL_SOURCE: expiration-engine is reserved for derived expiry")
            if tx.get("carryover_generated") or tx.get("source") == "expiration-rollover":
                metadata = ledger.get("initialization", {})
                if (
                    metadata.get("mode", metadata.get("method")) != "carryover"
                    or metadata.get("source_leave_year") != ledger.get("leave_year", 0) - 1
                ):
                    raise ValueError(
                        "INVALID_PPL_PROVENANCE: a carried PPL lot requires verified adjacent-year lineage"
                    )
            if not transaction_is_effective(tx):
                continue
            if tx["direction"] == "earned":
                anchor = tx.get("original_earned_date") or tx["date"]
                if anchor in grants:
                    raise ValueError(
                        "DUPLICATE_PPL_EVENT: same-date births/placements form one entitlement; correct the existing grant"
                    )
                grants.add(anchor)
                grant_week = float(tx.get("scheduled_weekly_hours", weekly_hours(config)))
                if not isfinite(grant_week) or grant_week <= 0:
                    raise ValueError("INVALID_PARENTAL_POLICY: grant weekly hours must be positive")
                if not tx.get("carryover_generated") and float(tx["hours"]) > 12 * grant_week + EPSILON:
                    raise ValueError("PPL_LIMIT_EXCEEDED: grant exceeds 12 scheduled workweeks")
    cutoff = max(date.fromisoformat(tx["date"]) for tx in relevant)
    if sync:
        parental_report(ledger, config, as_of=cutoff, strict=True, today=today)


def _has_parental_activity(data: dict) -> bool:
    return any(
        tx.get("category") in CATEGORY_LABELS for tx in data.get("transactions", []) if isinstance(tx, dict)
    ) or any(data.get("starting_balances", {}).get(category) for category in CATEGORY_LABELS)


def _write_issue(exc: Exception) -> WriteIssue:
    code, _, message = str(exc).partition(": ")
    if not message or not code.isupper() or not code.isidentifier():
        return WriteIssue("INVALID_PARENTAL_DATA", "ledger", str(exc))
    if code in {"INVALID_PARENTAL_HOURS", "FMLA_LIMIT_EXCEEDED", "PPL_LIMIT_EXCEEDED", "INVALID_PPL_USAGE"}:
        field = "hours"
    elif code in {"INVALID_PARENTAL_DATE", "INVALID_PPL_ANCHOR", "EXPIRATION_OUTSIDE_POLICY"}:
        field = "date"
    elif code in {"INVALID_PARENTAL_POLICY", "UNSUPPORTED_CATEGORY_POLICY"}:
        field = "config"
    elif code in {
        "MISSING_SOURCE_YEAR",
        "INVALID_YEAR",
        "INVALID_LEDGER",
        "SOURCE_NOT_CONTIGUOUS",
        "CONFLICTING_CARRYOVER",
        "INVALID_PPL_PROVENANCE",
        "UNSUPPORTED_PAY_PERIODS",
        "RECOVERY_REQUIRED",
    }:
        field = "year"
    else:
        field = "category"
    return WriteIssue(code, field, message)


def _changed_event(row: dict, previous: dict | None) -> bool:
    return previous is None or any(row.get(key) != previous.get(key) for key in _EVENT_FIELDS)


def _validate_entry_precision(rows: list[dict], previous: dict[str, dict], config: dict | None) -> None:
    for row in rows:
        if (
            row.get("category") not in CATEGORY_LABELS
            or row.get("carryover_generated")
            or row.get("source") in {"expiration-engine", "expiration-rollover"}
        ):
            continue
        old = previous.get(row.get("id"))
        if (
            old is not None
            and all(row.get(key) == old.get(key) for key in _ENTRY_FIELDS)
            and not (transaction_is_effective(row) and not transaction_is_effective(old))
        ):
            continue
        increment = float((config or {}).get("defaults", {}).get("time_increment_hours", 0.25))
        if not isfinite(increment) or increment <= 0:
            raise ValueError("INVALID_PARENTAL_POLICY: time increment must be positive and finite")
        hours = float(row["hours"])
        units = hours / increment
        if hours <= 0 or not isfinite(units) or abs(units - round(units)) > EPSILON:
            raise ValueError(
                f"INVALID_PARENTAL_HOURS: record positive hours in increments of {increment}; void unused entries"
            )


def _questions(rows: list[dict], previous: dict[str, dict]) -> list[ParentalQuestion]:
    by_date: dict[str, list[dict]] = {}
    for row in rows:
        if row.get("category") in CATEGORY_LABELS and row.get("direction") == "used" and transaction_is_effective(row):
            by_date.setdefault(row["date"], []).append(row)
    questions = []
    for day, uses in sorted(by_date.items()):
        if {row["category"] for row in uses} == CATEGORY_LABELS.keys():
            changed = sorted(row["id"] for row in uses if _changed_event(row, previous.get(row["id"])))
            if changed:
                questions.append(ParentalQuestion("POSSIBLE_DUPLICATE_FMLA", "hours", _OVERLAP_MESSAGE, day, changed))
    return questions


def _validate_candidate(candidate: dict, config: dict | None, ancestors: dict[int, dict], today: date) -> None:
    from .cross_year import Snapshot, derive_carryover, replace_generated, resolve_snapshot_from

    snapshot = Snapshot(deepcopy(candidate))
    entitlement_history = []
    if ancestors:
        ancestor = resolve_snapshot_from(ancestors.__getitem__, next(iter(ancestors)), config or {}, today=today)
        for warning in ancestor.warnings:
            if warning["code"] == "INVALID_PARENTAL_HISTORY":
                raise ValueError(warning["message"])
        derived, _ = derive_carryover(
            ancestor, candidate["leave_year"], config or {}, pay_periods=candidate.get("pay_period_count")
        )
        snapshot = Snapshot(replace_generated(snapshot, derived, config or {}))
        entitlement_history = history(ancestor)
    snapshot.config, snapshot.warnings, snapshot.entitlement_history = config or {}, [], entitlement_history
    validate_parental_state(snapshot, config, today=today)


def check_parental_write(
    original: dict | None,
    proposed: dict,
    *,
    config: dict | None,
    linked_years: Mapping[int, dict],
    today: date,
    expected_review_id: str | None = None,
    acknowledged_review_id: str | None = None,
) -> ParentalWriteCheck:
    """Validate and review one raw edit; stamp only a publishable private copy."""
    from .cross_year import AccountingError, checked_ledger, read_explicit_ancestors

    def read_year(year: int) -> dict:
        if not 1 <= year <= 9998:
            raise AccountingError("INVALID_YEAR", "Leave-year identifier must be between 1 and 9998")
        if year not in linked_years:
            raise AccountingError("MISSING_SOURCE_YEAR", f"Leave year {year} is missing.")
        return checked_ledger(linked_years[year], year)

    try:
        candidate = deepcopy(proposed)
        rows = candidate.get("transactions", [])
        for obj in (candidate, *rows):
            for field in _REQUEST_FIELDS:
                obj.pop(field, None)
        ancestors = read_explicit_ancestors(candidate, read_year)
        previous = {row.get("id"): row for row in (original or {}).get("transactions", [])}
        tour = None
        if _has_parental_activity(candidate):
            try:
                tour = weekly_hours(config)
            except (ValueError, TypeError, AttributeError, OverflowError) as exc:
                issue = _write_issue(exc)
                return ParentalWriteCheck(
                    [WriteIssue("INVALID_PARENTAL_POLICY", "config", issue.message)], [], None, None
                )
            _validate_candidate(candidate, config, ancestors, today)
            _validate_entry_precision(rows, previous, config)
        # Serialize the precise pre-stamp state, not the resolved accounting snapshot.
        digest_input = [
            "parental-write-v1",
            today.isoformat(),
            original,
            candidate,
            config,
            {str(year): raw for year, raw in ancestors.items()},
        ]
        encoded = json.dumps(digest_input, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False)
        questions = _questions(rows, previous) if tour is not None else []
    except (ValueError, TypeError, KeyError, AttributeError, OverflowError, RecursionError) as exc:
        return ParentalWriteCheck([_write_issue(exc)], [], None, None)

    review_id = sha256(encoded.encode("utf-8")).hexdigest()
    if any(token is not None and token != review_id for token in (expected_review_id, acknowledged_review_id)):
        issue = WriteIssue("STALE_REVIEW", "review_id", "The reviewed change is no longer current. Review it again.")
        return ParentalWriteCheck([issue], [], None, None)
    if questions and acknowledged_review_id != review_id:
        return ParentalWriteCheck([], questions, review_id, None)

    candidate.pop("entitlement_history", None)
    candidate.pop("accounting_warnings", None)
    confirmed = {row_id for question in questions for row_id in question.transaction_ids}
    for row in rows:
        row.pop("ppl_allocations", None)
        old = previous.get(row.get("id"))
        if row.get("category") not in CATEGORY_LABELS and (old is None or old.get("category") not in CATEGORY_LABELS):
            continue
        changed = _changed_event(row, old)
        if row.get("id") in confirmed:
            row["fmla_overlap_acknowledged"] = True
        elif changed or not old.get("fmla_overlap_acknowledged"):
            row.pop("fmla_overlap_acknowledged", None)
        if row.get("category") in CATEGORY_LABELS and old is None:
            row.setdefault("scheduled_weekly_hours", tour)
        if (
            row["category"] == "ppl"
            and row["direction"] == "earned"
            and not row.get("carryover_generated")
            and row.get("source") != "expiration-rollover"
            and changed
        ):
            try:
                row["expiration_date"] = (anniversary(date.fromisoformat(row["date"])) - timedelta(days=1)).isoformat()
            except ValueError as exc:
                return ParentalWriteCheck([_write_issue(exc)], [], None, None)
    return ParentalWriteCheck([], questions, review_id, candidate)


def validate_write(
    path: Path,
    data: dict,
    *,
    preview: bool = False,
    today: date | None = None,
    expected_review_id: str | None = None,
    acknowledge_fmla_overlap: bool = False,
) -> ParentalWriteCheck | None:
    """Adapt the portable check to the locked desktop storage boundary."""
    from .cross_year import AccountingError, read_explicit_ancestors, read_raw
    from .storage import load_json

    if path.parent.name != "leave_years":
        return None
    if not (preview or expected_review_id is not None or _has_parental_activity(data)):
        for obj in (data, *(row for row in data.get("transactions", []) if isinstance(row, dict))):
            for field in _REQUEST_FIELDS:
                obj.pop(field, None)
        return None

    base = path.parent.parent
    config = load_json(base / "config.json") if (base / "config.json").exists() else None
    original = load_json(path) if path.exists() else None
    ancestors = read_explicit_ancestors(data, lambda year: read_raw(base, year))
    today = today or date.today()

    def check(acknowledged_id: str | None = None) -> ParentalWriteCheck:
        return check_parental_write(
            original,
            data,
            config=config,
            linked_years=ancestors,
            today=today,
            expected_review_id=expected_review_id,
            acknowledged_review_id=acknowledged_id,
        )

    decision = check(expected_review_id if acknowledge_fmla_overlap and not preview else None)
    if (
        not decision.hard_blocks
        and decision.questions
        and acknowledge_fmla_overlap
        and not preview
        and expected_review_id is None
    ):
        decision = check(decision.review_id)
    if decision.hard_blocks:
        issue = decision.hard_blocks[0]
        raise AccountingError(issue.code, issue.message)
    if preview:
        return decision
    if decision.ledger is None:
        raise AccountingError("POSSIBLE_DUPLICATE_FMLA", _OVERLAP_MESSAGE[:-1] + " with --acknowledge-fmla-overlap.")

    # Keep row references for existing CLI callers that display their saved row.
    for row, stamped in zip(data.get("transactions", []), decision.ledger.get("transactions", []), strict=True):
        row.clear()
        row.update(stamped)
    if "transactions" in decision.ledger:
        decision.ledger["transactions"] = data["transactions"]
    data.clear()
    data.update(decision.ledger)
    return decision
