"""Date-ordered lot allocation, inclusive deadlines, and auditable disposal."""

from __future__ import annotations

from collections.abc import Mapping
from copy import deepcopy
from datetime import date, timedelta
from math import ceil, isfinite
from pathlib import Path
from typing import Any

from .categories import CATEGORY_POLICIES
from .ledger import generate_transaction_id
from .payperiods import leave_year_period_count
from .rule_defaults import DEFAULT_RULES
from .transaction_effects import transaction_is_effective

EXPIRING_CATEGORIES = tuple(name for name, policy in CATEGORY_POLICIES.items() if policy.mode == "lot_carryover")
LOT_DIRECTIONS = {"earned", "restored"}
DISPOSAL_DIRECTIONS = {"used", "expired", "forfeited", "paid_out", "forced_decrease"}
EPSILON = 0.000001
EXPIRATION_DURATIONS = {
    "comp": ("expiration_pay_periods_after_earned", 1, 2600),
    "travel_comp": ("expiration_pay_periods_after_earned", 1, 2600),
    "restored_annual": ("expiration_leave_years_after_restored", 0, 100),
    "time_off_award": ("expiration_days_after_earned", 1, None),
}
_DISPOSAL_ACTIONS = {"expire", "expired", "forfeit", "forfeited"}
# D6: the standard restored-leave rule is two calendar years from the
# restoration date. Any other saved value of the configured knob keeps its
# legacy leave-year-offset unit and semantics, untouched.
STANDARD_RESTORED_YEARS = 2


class ExpirationAnchorUnknown(ValueError):
    """No trustworthy schedule anchor exists to derive the deadline.

    Raised (and converted to a warning by the engine) instead of guessing a
    loss date when the restoration anniversary cannot be placed in a verified
    or continuously derivable pay-calendar leave year.
    """


def add_calendar_years(anchor: date, years: int) -> date:
    """Add whole calendar years with the February 28 leap-day convention (D6).

    The two-calendar-year anniversary of a February 29 restoration in a
    non-leap target year is February 28, never March 1 (5 CFR 630.306).
    """
    year = anchor.year + years
    month, day = anchor.month, anchor.day
    if month == 2 and day == 29 and (year % 4 or (year % 100 == 0 and year % 400)):
        day = 28
    return date(year, month, day)


def supported_expiration_policy(category: str, rule: dict) -> bool:
    """Validate a reviewed effective duration and action without coercing it."""
    key, minimum, maximum = EXPIRATION_DURATIONS[category]
    duration = rule.get(key)
    if type(duration) is not int and not (maximum is not None and type(duration) is float and duration.is_integer()):
        return False
    action = rule.get("expiration_action")
    return (
        duration >= minimum
        and (maximum is None or duration <= maximum)
        and isinstance(action, str)
        and action.lower() in (_DISPOSAL_ACTIONS | {"warn"})
    )


def expiration_rules(config: dict[str, Any] | None) -> dict[str, dict[str, Any]]:
    defaults = deepcopy(DEFAULT_RULES)
    supplied = (config or {}).get("rules", {})
    if not isinstance(supplied, dict):
        raise ValueError("UNSUPPORTED_CATEGORY_POLICY: rules must be an object")
    result = {}
    for category in EXPIRING_CATEGORIES:
        candidate = supplied.get(category, {})
        if not isinstance(candidate, dict):
            raise ValueError(f"UNSUPPORTED_CATEGORY_POLICY: {category}")
        result[category] = {**defaults.get(category, {}), **candidate}
        if category == "ppl":
            if candidate.get("allow_extension") or candidate.get("expires") is False:
                raise ValueError("INVALID_PARENTAL_POLICY: PPL expires after 12 months and cannot be extended")
            result[category].update(expires=True, allow_extension=False)
            if result[category].get("expiration_action") != "expire":
                raise ValueError("INVALID_PARENTAL_POLICY: unused PPL expires without payout or conversion")
    return result


def leave_year_schedule_from_files(files: Mapping[str, Any]) -> dict[int, tuple[date, date]]:
    """Collect verified (start, end) boundaries from a canonical store file map.

    Only years that parse as complete, well-formed ledgers contribute; a
    malformed or unrelated file is skipped rather than trusted as a boundary.
    """
    schedule: dict[int, tuple[date, date]] = {}
    for name, payload in files.items():
        if not str(name).startswith("leave_years/"):
            continue
        if not isinstance(payload, dict) or not isinstance(payload.get("leave_year"), int):
            continue
        try:
            start = date.fromisoformat(str(payload.get("leave_year_start", "")))
            end = date.fromisoformat(str(payload.get("leave_year_end", "")))
        except ValueError:
            continue
        schedule[int(payload["leave_year"])] = (start, end)
    return schedule


def leave_year_schedule_from_dir(base: Path) -> dict[int, tuple[date, date]]:
    """Collect verified year boundaries from a store directory (read-only)."""
    files: dict[str, Any] = {}
    years_dir = base / "leave_years"
    if not years_dir.is_dir():
        return {}
    for path in sorted(years_dir.glob("*.json")):
        try:
            from .storage import load_json

            files[f"leave_years/{path.name}"] = load_json(path)
        except (OSError, ValueError, TypeError, KeyError):
            continue
    return leave_year_schedule_from_files(files)


def _restored_containing_year(
    anniversary: date, leave_year: dict[str, Any], schedule: Mapping[int, tuple[date, date]] | None
) -> tuple[int, date, date, bool] | None:
    """Locate the pay-calendar leave year containing the anniversary.

    Verified contiguous boundaries from ``schedule`` win. Otherwise the
    established biweekly schedule continues forward from the current year's
    verified end, and the containing year is marked inferred. A January start
    always uses the true period count for that start (never a forced 26 or an
    implied January 1 cutoff); a non-January schedule continues its
    established stored count. Returns ``(year, start, end, verified)`` or
    ``None`` when no trustworthy anchor exists.
    """
    start_raw = leave_year.get("leave_year_start")
    end_raw = leave_year.get("leave_year_end")
    try:
        start = date.fromisoformat(str(start_raw)) if start_raw else None
        end = date.fromisoformat(str(end_raw)) if end_raw else None
    except ValueError:
        start = end = None
    year = int(leave_year.get("leave_year", anniversary.year))
    if start is not None and end is not None and start <= anniversary <= end:
        return year, start, end, True
    if end is None or start is None:
        return None
    # A verified stored year that contains the anniversary is the authoritative
    # boundary, even when it shifts off the biweekly continuation of the
    # current year (an agency schedule recorded in the store).
    for verified_year in sorted(schedule or {}):
        vstart, vend = schedule[verified_year]
        if vstart <= anniversary <= vend:
            return verified_year, vstart, vend, True
    stored_count = int(leave_year.get("pay_period_count") or len(leave_year.get("pay_periods", [])) or 0)
    expected = end + timedelta(days=1)
    current = year + 1
    count = stored_count or None
    for _ in range(101):
        verified = (schedule or {}).get(current)
        if verified is not None:
            vstart, vend = verified
            if vstart != expected:
                # A verified year that does not continue this schedule is a
                # conflict; the anniversary lies beyond it, so its shifted
                # boundaries make the continuation unknowable. Refuse.
                return None
            expected = vend + timedelta(days=1)
            current += 1
            continue
        if expected.month == 1 and expected.year == current:
            try:
                count = leave_year_period_count(expected, current)
            except ValueError:
                count = None
        if count is None:
            return None
        walked_end = expected + timedelta(days=count * 14 - 1)
        if anniversary <= walked_end:
            return current, expected, walked_end, False
        expected = walked_end + timedelta(days=1)
        current += 1
    return None


def _restored_deadline(
    transaction: dict, rule: dict, leave_year: dict, schedule: Mapping[int, tuple[date, date]] | None
) -> dict[str, Any]:
    """Compute a restored-lot deadline (D6) with its boundary provenance.

    Returns ``deadline`` (inclusive last usable day), ``containing_leave_year``,
    ``boundary_verified`` and ``kind`` (``verified``, ``inferred`` or
    ``legacy``). A nonstandard ``expiration_leave_years_after_restored`` value
    keeps its legacy leave-year-offset semantics and unit. Raises
    ``ExpirationAnchorUnknown`` when no trustworthy anchor exists.
    """
    years = int(
        rule.get(
            "expiration_leave_years_after_restored",
            DEFAULT_RULES["restored_annual"]["expiration_leave_years_after_restored"],
        )
    )
    if not 0 <= years <= 100:
        raise ValueError("EXPIRATION_OUTSIDE_POLICY: invalid restored annual duration")
    if years != STANDARD_RESTORED_YEARS:
        # Legacy custom policy: whole leave-year offsets from the current
        # year, preserved exactly; the knob's unit is not reinterpreted.
        earned_date = str(transaction.get("original_earned_date") or transaction["date"])
        end = date.fromisoformat(str(leave_year.get("leave_year_end", earned_date)))
        year = int(leave_year.get("leave_year", date.fromisoformat(earned_date).year))
        for offset in range(1, years + 1):
            start = end + timedelta(days=1)
            count = (
                leave_year_period_count(start, year + offset)
                if start.month == 1
                else int(leave_year.get("pay_period_count", 26))
            )
            end = start + timedelta(days=count * 14 - 1)
        return {
            "deadline": end.isoformat(),
            "containing_leave_year": year + years,
            "boundary_verified": False,
            "kind": "legacy",
        }
    anchor = date.fromisoformat(str(transaction.get("original_earned_date") or transaction["date"]))
    if (transaction.get("carryover_generated") or transaction.get("source") == "expiration-rollover") and not (
        transaction.get("original_earned_date")
    ):
        # A carried row without recorded restoration provenance cannot be
        # anchored; the successor opening date is not the restoration date.
        raise ExpirationAnchorUnknown("Restored-lot restoration date is unrecorded")
    containing = _restored_containing_year(add_calendar_years(anchor, STANDARD_RESTORED_YEARS), leave_year, schedule)
    if containing is None:
        raise ExpirationAnchorUnknown("No trustworthy leave-year schedule anchor for the restoration anniversary")
    containing_year, _, end, verified = containing
    return {
        "deadline": end.isoformat(),
        "containing_leave_year": containing_year,
        "boundary_verified": verified,
        "kind": "verified" if verified else "inferred",
    }


def _periods_deadline(
    transaction: dict, leave_year: dict, periods: int, *, earned: date | None = None
) -> tuple[str, int | None]:
    """The inclusive deadline ``periods`` pay periods after the earning period.

    The earning period's end anchors the count. All biweekly periods are 14
    days; numbering follows actual year boundaries, including 27-period
    years, rather than modulo 26. A carried lot without its earning period
    in this ledger anchors on the recorded earning date itself.
    """
    if earned is None:
        earned = date.fromisoformat(str(transaction.get("original_earned_date") or transaction["date"]))
    period_end = earned
    for period in leave_year.get("pay_periods", []):
        if str(period["start_date"]) <= earned.isoformat() <= str(period["end_date"]):
            period_end = date.fromisoformat(period["end_date"])
            break
    expires = period_end + timedelta(days=14 * periods)
    if leave_year.get("leave_year_start"):
        start = date.fromisoformat(leave_year["leave_year_start"])
        year = int(leave_year.get("leave_year", start.year))
        count = int(leave_year.get("pay_period_count", 26))
        for _ in range(101):
            end = start + timedelta(days=count * 14 - 1)
            if start <= expires <= end:
                return expires.isoformat(), (expires - start).days // 14 + 1
            start, year = end + timedelta(days=1), year + 1
            count = leave_year_period_count(start, year) if start.month == 1 else count
    return expires.isoformat(), None


def standard_travel_deadline(transaction: dict, leave_year: dict) -> str:
    """The standard travel-comp base deadline: the last day of the 26th pay
    period after the earning period, from the earned date's provenance.

    This is the fixed federal reference for the unusual-date guard. It never
    reads the configured duration knob or a stored (possibly edited)
    deadline, so the guard compares every proposal against the same limit.
    """
    deadline, _ = _periods_deadline(
        transaction, leave_year, int(DEFAULT_RULES["travel_comp"]["expiration_pay_periods_after_earned"])
    )
    return deadline


def travel_extension_maximum(transaction: dict, rule: dict, leave_year: dict) -> date:
    """The maximum authorized inclusive travel-comp deadline for one lot.

    The standard base deadline plus at most ``extension_pay_periods`` (26)
    extra pay periods, measured from the ORIGINAL standard deadline. The
    same reference serves the unusual-date confirmation and the read-side
    unusual/unverified warning.
    """
    standard = date.fromisoformat(standard_travel_deadline(transaction, leave_year))
    extra = rule.get("extension_pay_periods", _TRAVEL_EXTENSION_CAP_FALLBACK)
    if not (type(extra) is int and not isinstance(extra, bool) and 0 <= extra <= 2600):
        extra = _TRAVEL_EXTENSION_CAP_FALLBACK
    return standard + timedelta(days=14 * extra)


class ExpirationProposalError(ValueError):
    """A refused extension proposal with a stable error code and field.

    The one validator raises this; the CLI and the Android maintenance
    bridge translate it onto their own error surfaces without duplicating
    the eligibility rules.
    """

    def __init__(self, code: str, field: str, message: str):
        super().__init__(message)
        self.code = code
        self.field = field


# The D15 unusual-date guard: a covered travel exigency extends a deadline
# by at most this many extra pay periods, cumulatively, from the ORIGINAL
# standard deadline - never from the latest edited deadline.
_TRAVEL_EXTENSION_CAP_FALLBACK = int(DEFAULT_RULES["travel_comp"]["extension_pay_periods"])


def extension_proposal(
    transaction: dict,
    rule: dict,
    leave_year: dict,
    new_date: str,
    *,
    schedule: Mapping[int, tuple[date, date]] | None = None,
) -> dict[str, Any]:
    """Validate one extension proposal for an expiring lot.

    The single validator behind the CLI prompt, the Android maintenance
    bridge and the read-side guardrails. It refuses the shared eligibility
    failures both surfaces report and returns the previous deadline plus,
    for travel comp, the standard deadline, the maximum authorized inclusive
    date (standard + ``extension_pay_periods`` extra, default 26) and whether
    the proposal is unusual (beyond that maximum). The maximum is cumulative
    from the recomputed standard deadline, so a chain of short extensions
    still trips the guard once their total passes the cap.
    """
    category = str(transaction.get("category", ""))
    if transaction.get("direction") not in {"earned", "restored"} or not rule.get("expires"):
        raise ExpirationProposalError(
            "INVALID_REQUEST", "id", "This transaction is not an earned lot in an expiring leave category."
        )
    if not rule.get("allow_extension", False):
        raise ExpirationProposalError("EXPIRATION_OUTSIDE_POLICY", "id", f"Extensions are disabled for {category}.")
    try:
        from .ledger import _parse_iso_date

        extended = _parse_iso_date(str(new_date))
    except (ValueError, TypeError):
        raise ExpirationProposalError(
            "INVALID_REQUEST", "new_date", "--new-date must be a valid YYYY-MM-DD date."
        ) from None
    current = date.fromisoformat(str(transaction.get("expiration_date") or transaction.get("date")))
    if extended <= current:
        raise ExpirationProposalError(
            "INVALID_REQUEST", "new_date", "--new-date must be later than the current expiration date."
        )
    proposal: dict[str, Any] = {
        "category": category,
        "current_expiration_date": current.isoformat(),
        "proposed_expiration_date": extended.isoformat(),
        "unusual": False,
        "standard_deadline": None,
        "maximum_expiration_date": None,
    }
    if category == "travel_comp":
        maximum = travel_extension_maximum(transaction, rule, leave_year)
        proposal.update(
            standard_deadline=standard_travel_deadline(transaction, leave_year),
            maximum_expiration_date=maximum.isoformat(),
            unusual=extended > maximum,
        )
    return proposal


def _expiration_for(
    transaction: dict, rule: dict, leave_year: dict, *, schedule: Mapping[int, tuple[date, date]] | None = None
) -> tuple[str, int | None]:
    earned = date.fromisoformat(str(transaction.get("original_earned_date") or transaction["date"]))
    category = transaction["category"]
    if category == "ppl":
        from .parental import anniversary

        if not transaction.get("carryover_generated") and transaction.get("source") != "expiration-rollover":
            earned = date.fromisoformat(transaction["date"])
            if transaction.get("original_earned_date") and transaction["original_earned_date"] != transaction["date"]:
                raise ValueError("INVALID_PPL_ANCHOR: the entered earned date is the event-window anchor")

        return (anniversary(earned) - timedelta(days=1)).isoformat(), None
    if category in {"comp", "travel_comp"}:
        key, minimum, maximum = EXPIRATION_DURATIONS[category]
        periods = int(rule.get(key, DEFAULT_RULES[category][key]))
        if not minimum <= periods <= maximum:
            raise ValueError(f"EXPIRATION_OUTSIDE_POLICY: {category}: invalid period count")
        return _periods_deadline(transaction, leave_year, periods, earned=earned)
    if category == "restored_annual":
        return _restored_deadline(transaction, rule, leave_year, schedule)["deadline"], None
    key, minimum, _ = EXPIRATION_DURATIONS["time_off_award"]
    days = rule.get(key)
    if not isinstance(days, int) or days < minimum:
        raise ValueError(f"UNSUPPORTED_CATEGORY_POLICY: {category} requires expiration_days_after_earned")
    return (earned + timedelta(days=days)).isoformat(), None


def _active(transaction: dict) -> bool:
    return transaction_is_effective(transaction)


def synchronize_expirations(
    leave_year: dict[str, Any],
    config: dict[str, Any] | None,
    *,
    as_of: date | None = None,
    include_nonexpiring: bool = False,
    schedule: Mapping[int, tuple[date, date]] | None = None,
) -> dict[str, Any]:
    """Resolve in date order on the supplied private or explicitly writable object.

    expiration_date is the inclusive last eligible usage date. The derived
    disposal is effective the following day. Stored dates/extensions prevail.
    A legacy forward rollover link never hides the original historical lot.
    ``schedule`` optionally supplies verified (start, end) boundaries for
    future leave years; without it the biweekly schedule continues from the
    current year and derived restored-lot deadlines are marked inferred.
    """
    as_of = as_of or date.today()
    before = deepcopy(leave_year)
    rules = expiration_rules(config)
    transactions = leave_year.setdefault("transactions", [])
    warnings: list[dict] = []
    # D3/D15: federal rules give travel comp no "never expires" option, so a
    # legacy store that disabled travel expiry cannot be presented as
    # routine. The saved policy is kept intact (no migration, no re-enable,
    # no fabricated deadline) and flagged unusual/unverified: travel
    # availability is not shown and no deadline or disposal is computed.
    travel_rule = rules.get("travel_comp") or {}
    if travel_rule.get("expires") is False:
        warnings.append(
            {
                "code": "TRAVEL_EXPIRY_DISABLED_UNSUPPORTED",
                "category": "travel_comp",
                "message": (
                    "Travel-comp expiration is turned off in the saved settings, which the federal rules "
                    "this app models do not support; travel-comp availability is not shown and no "
                    "deadline is computed. Review the travel lots and turn expiration back on in Settings."
                ),
            }
        )
    # Rebuild from scratch: rows this engine generated before are removed
    # and links it derived are cleared (next loop), so stale disposals or
    # allocations can never survive a changed ledger or policy. Links the
    # user set by hand are kept; only engine links are reset.
    transactions[:] = [tx for tx in transactions if tx.get("source") != "expiration-engine"]
    for tx in transactions:
        tx.pop("ppl_allocations", None)
        if tx.get("allocation_source") == "expiration-engine":
            # FIFO links are derived, unlike user/legacy explicit links. A
            # correction to earning dates, hours or extensions may change them.
            tx["earned_transaction_id"] = None
    lots = []
    for tx in transactions:
        rule = rules.get(str(tx.get("category")))
        if not rule or not _active(tx) or tx.get("direction") not in LOT_DIRECTIONS:
            continue
        if rule.get("expires"):
            if tx.get("category") == "ppl":
                deadline, _ = _expiration_for(tx, rule, leave_year, schedule=schedule)
                if tx.get("expiration_date") and tx["expiration_date"] != deadline:
                    raise ValueError(
                        "EXPIRATION_OUTSIDE_POLICY: PPL deadline must match its original earned-date anniversary"
                    )
            if not tx.get("expiration_date"):
                try:
                    if tx.get("category") == "restored_annual":
                        plan = _restored_deadline(tx, rule, leave_year, schedule)
                        tx["expiration_date"], tx["expiration_pay_period"] = plan["deadline"], None
                        if plan["kind"] == "inferred":
                            warnings.append(
                                {
                                    "code": "INFERRED_EXPIRATION_DEADLINE",
                                    "category": "restored_annual",
                                    "transaction_id": tx.get("id"),
                                    "message": (
                                        "Restored-leave deadline computed from the recorded restoration date; "
                                        "the containing leave-year boundary continues the saved schedule and is "
                                        "not a stored year, and the deadline is not a confirmed HR date"
                                    ),
                                }
                            )
                        elif plan["kind"] == "verified":
                            # A derived deadline is a computation, not a
                            # confirmed HR date; state that on every derived
                            # restored lot.
                            warnings.append(
                                {
                                    "code": "DERIVED_EXPIRATION_DEADLINE",
                                    "category": "restored_annual",
                                    "transaction_id": tx.get("id"),
                                    "message": (
                                        "Restored-leave deadline computed from the recorded restoration date; "
                                        "it is not a confirmed HR date"
                                    ),
                                }
                            )
                    else:
                        tx["expiration_date"], tx["expiration_pay_period"] = _expiration_for(
                            tx, rule, leave_year, schedule=schedule
                        )
                except ExpirationAnchorUnknown as exc:
                    # D6: without a trustworthy schedule anchor the deadline is
                    # unavailable. The lot stays in the ledger for balances but
                    # is excluded from expiry allocation and disposal; no loss
                    # date is guessed. (Other categories raise: their policy
                    # anchors are always present.)
                    warnings.append(
                        {
                            "code": "EXPIRATION_ANCHOR_UNKNOWN",
                            "category": str(tx.get("category")),
                            "transaction_id": tx.get("id"),
                            "message": f"Expiration deadline unavailable: {exc}",
                        }
                    )
                    continue
            if not tx.get("expiration_extension_reason"):
                tx.setdefault("original_expiration_date", tx["expiration_date"])
            expiration = date.fromisoformat(tx["expiration_date"])
            earned = date.fromisoformat(str(tx.get("original_earned_date") or tx["date"]))
            if expiration < earned or (tx.get("expiration_extension_reason") and not rule.get("allow_extension")):
                raise ValueError(f"EXPIRATION_OUTSIDE_POLICY: {tx.get('id')}")
            # D15: a stored travel-comp deadline beyond the standard limit
            # was entered by the user (perhaps through the unusual-date
            # confirmation). Stored dates prevail and stay byte-identical,
            # but a plain unusual/unverified warning marks them instead of
            # presenting the date as a routine computed federal deadline.
            if tx.get("category") == "travel_comp":
                maximum = travel_extension_maximum(tx, rule, leave_year)
                if expiration > maximum:
                    warnings.append(
                        {
                            "code": "UNUSUAL_EXPIRATION_DEADLINE",
                            "category": "travel_comp",
                            "transaction_id": tx.get("id"),
                            "message": (
                                f"Stored deadline {tx['expiration_date']} is beyond the standard travel-comp limit "
                                f"(latest standard date {maximum.isoformat()}); it was entered by the user and is "
                                "not app-verified."
                            ),
                        }
                    )
        elif not include_nonexpiring:
            continue
        if str(tx["date"]) <= as_of.isoformat():
            lots.append(tx)
    # Deadline order is the FIFO order for ordinary lots: the allocation
    # pass walks this sorted list, so lots that expire first are consumed
    # first. PPL never reaches that chain (its own branch charges every lot
    # in the event window), so this ordering cannot disturb PPL
    # entitlements.
    lots.sort(
        key=lambda tx: (
            str(tx.get("expiration_date") or "9999-12-31"),
            str(tx.get("original_earned_date") or tx["date"]),
            str(tx["id"]),
        )
    )
    remaining = {str(tx["id"]): float(tx["hours"]) for tx in lots}
    for tx in transactions:
        if tx.get("category") in {"ppl", "fmla"} and "scheduled_weekly_hours" in tx:
            tour = float(tx["scheduled_weekly_hours"])
            if not isfinite(tour) or tour <= 0:
                raise ValueError("INVALID_PARENTAL_POLICY: event weekly hours must be positive and finite")
    if any(tx.get("category") == "ppl" for tx in transactions):
        from .parental import weekly_hours

        ppl_week = weekly_hours(config)
        for lot in lots:
            if lot["category"] == "ppl":
                remaining[str(lot["id"])] *= ppl_week / float(lot.get("scheduled_weekly_hours", ppl_week))
    if len(remaining) != len(lots):
        raise ValueError("CONFLICTING_CARRYOVER: duplicate local lot IDs")
    existing_ids = [str(tx.get("id", "")) for tx in transactions]
    additions = []
    allocations = []
    events = sorted(
        [
            tx
            for tx in transactions
            if _active(tx) and tx.get("direction") in DISPOSAL_DIRECTIONS and str(tx["date"]) <= as_of.isoformat()
        ],
        key=lambda tx: (
            str(tx["date"]),
            str(tx.get("allocation_event_id", tx.get("id", ""))),
            tuple(tx.get("allocation_order", [])),
            str(tx.get("id", "")),
        ),
    )
    for use in events:
        category = str(use.get("category"))
        if category not in rules or (not rules[category].get("expires") and not include_nonexpiring):
            continue
        linked = str(use.get("earned_transaction_id") or "")
        if use["direction"] == "paid_out" and not rules[category].get("allow_payout_tracking"):
            warnings.append(
                {
                    "code": "CONFLICTING_CARRYOVER",
                    "transaction_id": use.get("id"),
                    "message": f"Payout tracking is disabled for {category}",
                }
            )
            continue
        needed = float(use["hours"])
        # PPL usage charges every PPL lot whose inclusive window contains
        # the use date — the event entitlement — rather than draining lots
        # one at a time in deadline order like ordinary categories.
        if category == "ppl" and use["direction"] == "used":
            charged = needed * ppl_week / float(use.get("scheduled_weekly_hours", ppl_week))
            active = [
                lot
                for lot in lots
                if lot["category"] == "ppl" and str(lot["date"]) <= str(use["date"]) <= str(lot["expiration_date"])
            ]
            if not active or any(remaining[str(lot["id"])] + EPSILON < charged for lot in active):
                warnings.append(
                    {
                        "code": "CONFLICTING_CARRYOVER",
                        "category": "ppl",
                        "transaction_id": use["id"],
                        "message": "PPL usage exceeds an active event entitlement or lies outside its window",
                    }
                )
                continue
            if linked and linked not in {str(lot["id"]) for lot in active}:
                warnings.append(
                    {
                        "code": "CONFLICTING_CARRYOVER",
                        "category": "ppl",
                        "transaction_id": use["id"],
                        "message": "Explicit PPL link does not identify an active event",
                    }
                )
                continue
            use["ppl_allocations"] = [
                {
                    "transaction_id": lot["id"],
                    "hours": charged
                    * float(lot.get("origin_scheduled_weekly_hours", lot.get("scheduled_weekly_hours", ppl_week)))
                    / ppl_week,
                    "current_schedule_hours": charged,
                    "origin_leave_year": lot.get("origin_leave_year", leave_year.get("leave_year")),
                    "origin_transaction_id": lot.get("origin_transaction_id", lot["id"]),
                }
                for lot in active
            ]
            for lot in active:
                remaining[str(lot["id"])] -= charged
            continue
        # A lot stays eligible through its expiration_date itself: the
        # deadline is inclusive, so usage on the last eligible day still
        # counts and can never be pushed into the next day's disposal.
        eligible = [
            lot
            for lot in lots
            if lot["category"] == category
            and str(lot["date"]) <= str(use["date"])
            and (
                use["direction"] != "used"
                or not lot.get("expiration_date")
                or str(use["date"]) <= str(lot["expiration_date"])
            )
            and remaining[str(lot["id"])] > EPSILON
            and (not linked or str(lot["id"]) == linked)
        ]
        if linked and (not eligible or remaining.get(linked, 0) + EPSILON < needed):
            warnings.append(
                {
                    "code": "CONFLICTING_CARRYOVER",
                    "transaction_id": use.get("id"),
                    "lot_id": linked,
                    "message": "Missing, exhausted, or ineligible linked lot",
                }
            )
            continue
        first = True
        part = 0
        event_id = use.get("allocation_event_id", use.get("id"))
        allocation_order = use.get("allocation_order", [])
        for lot in eligible:
            if needed <= EPSILON:
                break
            allocated = min(needed, remaining[str(lot["id"])])
            target = use if first else deepcopy(use)
            if not first:
                target["id"] = generate_transaction_id(str(use["date"]), existing_ids)
                existing_ids.append(target["id"])
                additions.append(target)
            target["hours"] = allocated
            target["earned_transaction_id"] = str(lot["id"])
            if not linked:
                target["allocation_source"] = "expiration-engine"
                target["allocation_event_id"] = event_id
                target["allocation_order"] = allocation_order if first else [*allocation_order, part]
            target["origin_leave_year"] = lot.get("origin_leave_year", leave_year.get("leave_year"))
            target["origin_transaction_id"] = lot.get("origin_transaction_id", lot["id"])
            remaining[str(lot["id"])] -= allocated
            allocations.append(
                {
                    "transaction_id": str(event_id),
                    "lot_id": str(lot["id"]),
                    "date": str(use["date"]),
                    "category": category,
                    "direction": use["direction"],
                    "hours": allocated,
                    "explicit_link": bool(linked),
                }
            )
            needed -= allocated
            first = False
            part += 1
        if needed > EPSILON and not first:
            remainder = deepcopy(use)
            remainder["id"] = generate_transaction_id(str(use["date"]), existing_ids)
            existing_ids.append(remainder["id"])
            remainder["hours"] = needed
            remainder["earned_transaction_id"] = None
            remainder["allocation_event_id"] = event_id
            remainder["allocation_order"] = [*allocation_order, part]
            additions.append(remainder)
        if needed > EPSILON and use["direction"] == "used":
            warnings.append(
                {
                    "code": "MISSING_LOT_PROVENANCE",
                    "transaction_id": use.get("id"),
                    "category": category,
                    "hours": needed,
                    "message": "Usage has no eligible earned lot",
                }
            )
    transactions.extend(additions)
    # A lot that still holds hours past its inclusive deadline gets one
    # generated disposal dated the day after the deadline. Rebuilding it on
    # every run keeps the disposal in step with the lot's current remaining
    # hours; the deadline day itself is never shadowed by the disposal.
    for lot in lots:
        lot_id = str(lot["id"])
        deadline = lot.get("expiration_date")
        if not deadline or not rules[lot["category"]].get("expires"):
            continue
        effective = date.fromisoformat(deadline) + timedelta(days=1)
        action = str(rules[lot["category"]].get("expiration_action", "warn")).lower()
        if remaining[lot_id] <= EPSILON or effective > as_of or action not in _DISPOSAL_ACTIONS:
            continue
        if leave_year.get("leave_year_end") and effective.isoformat() > leave_year["leave_year_end"]:
            continue
        direction = "forfeited" if action.startswith("forfeit") else "expired"
        tx_id = generate_transaction_id(effective.isoformat(), existing_ids)
        existing_ids.append(tx_id)
        transactions.append(
            {
                "id": tx_id,
                "date": effective.isoformat(),
                "category": lot["category"],
                "direction": direction,
                "hours": remaining[lot_id],
                "status": "reconciled",
                "source": "expiration-engine",
                "description": f"Automatic {direction} from lot {lot_id}",
                "earned_transaction_id": lot_id,
                "created_at": effective.isoformat() + "T00:00:00",
                "updated_at": effective.isoformat() + "T00:00:00",
            }
        )
        remaining[lot_id] = 0.0
    return {
        "changed": leave_year != before,
        "rules": rules,
        "lots": lots,
        "remaining": remaining,
        "warnings": warnings,
        "allocations": allocations,
    }


def expiration_report(
    leave_year: dict[str, Any],
    config: dict[str, Any] | None,
    *,
    as_of: date | None = None,
    schedule: Mapping[int, tuple[date, date]] | None = None,
) -> dict[str, Any]:
    as_of = as_of or date.today()
    state = synchronize_expirations(leave_year, config, as_of=as_of, schedule=schedule)
    rows = []
    for lot in state["lots"]:
        expiration = date.fromisoformat(lot["expiration_date"])
        remaining = state["remaining"][str(lot["id"])]
        periods = max(0, ceil((expiration - as_of).days / 14))
        disposals = [
            tx
            for tx in leave_year["transactions"]
            if _active(tx) and tx.get("earned_transaction_id") == lot["id"] and str(tx["date"]) <= as_of.isoformat()
        ]
        disposal = next((tx["direction"] for tx in disposals if tx.get("source") == "expiration-engine"), None)
        if disposal is None:
            # H-8/ACCT-006: a recorded disposition keeps its own category
            # (a stored forfeiture must never read as "used").
            disposal = next(
                (tx["direction"] for tx in disposals if tx.get("direction") in DISPOSAL_DIRECTIONS),
                None,
            )
        # H-8/ACCT-006 round 5: the hours already paid out of this lot stay
        # part of the full disposition picture, so a partial payout never
        # shrinks the upcoming-expiry totals before the deadline.
        paid_out_hours = sum(float(tx["hours"]) for tx in disposals if tx.get("direction") == "paid_out")
        # H-8/ACCT-006 round 5: a recorded disposition names the status only
        # once the lot is settled (no remaining hours or past its deadline);
        # a partially-paid lot still active before its deadline reads
        # "active" with the paid split visible on the row.
        settled = remaining <= EPSILON or expiration < as_of
        status = (
            disposal
            if disposal is not None and settled
            else ("used" if remaining <= EPSILON else "warning" if expiration < as_of else "active")
        )
        rows.append(
            {
                "transaction_id": lot["id"],
                "category": lot["category"],
                "origin_leave_year": lot.get("origin_leave_year", leave_year.get("leave_year")),
                "origin_transaction_id": lot.get("origin_transaction_id", lot["id"]),
                "origin_key": lot.get("origin_key"),
                "origin_amount_known": lot.get("origin_amount_known", True),
                "earned_date": lot.get("original_earned_date") or lot["date"],
                "earned_hours": float(
                    lot.get("origin_earned_hours") if lot.get("origin_earned_hours") is not None else lot["hours"]
                ),
                "remaining_hours": remaining,
                "paid_out_hours": paid_out_hours,
                "available_hours": remaining if expiration >= as_of else 0.0,
                "expiration_date": lot["expiration_date"],
                "last_eligible_usage_date": lot["expiration_date"],
                "expiration_effective_date": (expiration + timedelta(days=1)).isoformat(),
                "expiration_pay_period": lot.get("expiration_pay_period"),
                "expiration_pay_period_year": expiration.year,
                "pay_periods_remaining": periods,
                "hours_per_pay_period_to_use": remaining / periods if periods else remaining,
                "status": status,
            }
        )
    active = [row for row in rows if row["remaining_hours"] > EPSILON and row["status"] == "active"]
    warnings = [*leave_year.get("accounting_warnings", []), *state["warnings"]]
    for category, hours in leave_year.get("starting_balances", {}).items():
        if category in state["rules"] and state["rules"][category].get("expires") and float(hours):
            warnings.append(
                {
                    "code": "MISSING_LOT_PROVENANCE",
                    "category": category,
                    "hours": hours,
                    "message": "Opening balance has no original earned date or deadline",
                }
            )
    from .parental import parental_report

    parental = parental_report(leave_year, config, as_of=as_of)
    # H-8/ACCT-006: the expiry view shows the full disposition split - a
    # recorded payout AND the availability residue a warn-only lot still
    # drops after its deadline are never hidden from the totals.
    paid_out_this_leave_year = sum(
        float(tx["hours"])
        for tx in leave_year["transactions"]
        if _active(tx)
        and tx.get("direction") == "paid_out"
        and str(leave_year.get("leave_year_start", "")) <= str(tx["date"]) <= as_of.isoformat()
    )
    unavailable_residue_hours = 0.0
    for lot in state["lots"]:
        deadline = lot.get("expiration_date")
        if not deadline or deadline >= as_of.isoformat():
            continue
        rule = state["rules"].get(str(lot.get("category")), {})
        if str(rule.get("expiration_action", "warn")).lower() in _DISPOSAL_ACTIONS:
            continue
        unavailable_residue_hours += float(state["remaining"].get(str(lot["id"]), 0.0))
    return {
        "parental": parental,
        "as_of": as_of.isoformat(),
        "leave_year": leave_year.get("leave_year"),
        "lots": rows,
        "earliest_expiration_date": min((row["expiration_date"] for row in active), default=None),
        "hours_expiring_within_pay_periods": {
            # H-8/ACCT-006 round 5: the upcoming-expiry view keeps the FULL
            # disposition picture - the residue still available plus the
            # hours already paid out, so a partial payout never shrinks the
            # pre-deadline totals.
            str(n): sum(
                row["remaining_hours"] + float(row.get("paid_out_hours", 0.0))
                for row in active
                if row["pay_periods_remaining"] <= n
            )
            for n in (1, 3, 6, 12)
        },
        "expired_or_forfeited_this_leave_year": sum(
            float(tx["hours"])
            for tx in leave_year["transactions"]
            if _active(tx)
            and tx.get("direction") in {"expired", "forfeited"}
            and str(leave_year.get("leave_year_start", "")) <= str(tx["date"]) <= as_of.isoformat()
        ),
        "paid_out_this_leave_year": paid_out_this_leave_year,
        "unavailable_residue_hours": unavailable_residue_hours,
        "enabled_categories": [category for category, rule in state["rules"].items() if rule.get("expires")],
        "changed": state["changed"],
        "warnings": [*warnings, *parental["warnings"]]
        if parental["ppl_windows"] or parental["fmla"]["contributions"]
        else warnings,
    }
