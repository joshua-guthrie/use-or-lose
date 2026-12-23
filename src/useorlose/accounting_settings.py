"""Plan explicit accounting-setting edits without changing saved history."""

from __future__ import annotations

import re
from collections.abc import Mapping
from copy import deepcopy
from dataclasses import dataclass
from datetime import date
from math import isfinite
from typing import Any

from .config_models import DefaultsConfig
from .expirations import (
    EPSILON,
    EXPIRATION_DURATIONS,
    LOT_DIRECTIONS,
    expiration_rules,
    supported_expiration_policy,
    synchronize_expirations,
)
from .parental import WriteIssue, weekly_hours
from .rule_defaults import DEFAULT_RULES
from .transaction_effects import transaction_is_effective

_CAP_FIELDS = (
    "rules.annual.carryover_limit_hours",
    "rules.sick.carryover_limit_hours",
    "rules.credit.max_carryover_hours",
)
_SICK_CAP = _CAP_FIELDS[1]
_EXPIRY_FIELDS = tuple(f"rules.{category}.expires" for category in EXPIRATION_DURATIONS)
_EXTENSION_FIELDS = tuple(f"rules.{category}.allow_extension" for category in EXPIRATION_DURATIONS)
_TOUR_FIELDS = tuple(
    f"defaults.{key}" for key in ("normal_workdays", "workday_start", "workday_end", "lunch_start", "lunch_end")
)
_INCREMENT = "defaults.time_increment_hours"
_ACCRUAL_FIELDS = ("defaults.annual_leave_accrual_hours", "defaults.sick_leave_accrual_hours")
_HISTORY_START = "rules.fmla.history_complete_from"
_STANDARD_SCHEDULE = "rules.annual.standard_schedule_from_leave_year"
_FIELDS = (
    *_CAP_FIELDS,
    *_EXPIRY_FIELDS,
    *_EXTENSION_FIELDS,
    *_TOUR_FIELDS,
    _INCREMENT,
    *_ACCRUAL_FIELDS,
    _HISTORY_START,
    _STANDARD_SCHEDULE,
)
_WORKDAYS = {"mon", "tue", "wed", "thu", "fri", "sat", "sun"}
_CLOCK = re.compile(r"(?:[01][0-9]|2[0-3]):[0-5][0-9]")
_MISSING = object()


@dataclass(frozen=True)
class SettingsView:
    fields: dict[str, dict[str, Any]]
    read_only: dict[str, Any]


@dataclass(frozen=True)
class SettingsPlan:
    errors: list[WriteIssue]
    updated_config: dict | None
    review: list[dict]


def _at(tree: Any, path: list[str]) -> Any:
    for key in path:
        if not isinstance(tree, dict) or key not in tree:
            return _MISSING
        tree = tree[key]
    return tree


def _entry(config: dict, field: str, defaults: dict) -> dict:
    parts = field.split(".")
    value = _at(config, parts)
    if field == _STANDARD_SCHEDULE:
        from .ledger import standard_schedule_from

        active = standard_schedule_from(config)
        if active is not None:
            return {"value": active, "origin": "override"}
        # Absent or explicitly disabled: the legacy flat accrual rule.
        return {"value": None, "origin": "override" if value is not _MISSING else "default"}
    if value is _MISSING:
        base = DEFAULT_RULES if parts[0] == "rules" else defaults
        return {"value": deepcopy(_at(base, parts[1:])), "origin": "default"}
    return {"value": deepcopy(value), "origin": "override"}


def accounting_settings_view(config: dict | None) -> SettingsView:
    """Project edits and origins without normalizing unrelated imported policy."""
    config = {} if config is None else config
    defaults = DefaultsConfig().model_dump()
    fields = {field: _entry(config, field, defaults) for field in _FIELDS}
    read_only = {key: deepcopy(config.get(key, {})) for key in ("rules", "defaults")}
    for field in _FIELDS:
        *parent, key = field.split(".")
        container = _at(read_only, parent)
        if isinstance(container, dict):
            container.pop(key, None)

    rules = read_only["rules"]
    if isinstance(rules, dict):
        for category, (duration, _, _) in EXPIRATION_DURATIONS.items():
            shown = rules.setdefault(category, {})
            if isinstance(shown, dict):
                for key in (duration, "expiration_action"):
                    shown.setdefault(key, deepcopy(DEFAULT_RULES[category][key]))
        fmla = rules.setdefault("fmla", {})
        if isinstance(fmla, dict):
            fmla.setdefault("weekly_hours", DEFAULT_RULES["fmla"]["weekly_hours"])
    return SettingsView(fields, read_only)


def _valid_number(value: Any) -> bool:
    return type(value) is int or (type(value) is float and isfinite(value))


def _valid_workdays(value: Any) -> bool:
    return (
        isinstance(value, list)
        and bool(value)
        and all(isinstance(token, str) and token in _WORKDAYS for token in value)
        and len(set(value)) == len(value)
    )


def _valid_clock(value: Any) -> bool:
    return isinstance(value, str) and _CLOCK.fullmatch(value) is not None


def _valid_history_start(value: Any, today: date) -> bool:
    if not isinstance(value, str):
        return False
    try:
        start = date.fromisoformat(value)
    except ValueError:
        return False
    return start.isoformat() == value and start <= today


def _value_issue(field: str, value: Any, today: date) -> WriteIssue | None:
    if field in (*_CAP_FIELDS, *_ACCRUAL_FIELDS) and not (_valid_number(value) and value >= 0):
        return WriteIssue("SETTINGS_INVALID_HOURS", field, "Enter finite hours of zero or more.")
    if field == "rules.travel_comp.expires" and value is False:
        # D3/D15: travel comp has no "never expires" option in the federal
        # rules this app models, so the setting cannot be turned off. A
        # legacy store that already carries it loads unchanged (with the
        # read-side unusual/unverified warning) - only new writes refuse.
        return WriteIssue(
            "TRAVEL_EXPIRY_REQUIRED",
            field,
            "Travel comp must expire. The federal rules this app models do not offer a never-expires "
            "option for travel comp, so this setting stays on. Clear the override to return to the standard.",
        )
    if field == _STANDARD_SCHEDULE and not (
        isinstance(value, int) and not isinstance(value, bool) and 1 <= value <= 9998
    ):
        return WriteIssue("SETTINGS_INVALID_YEAR", field, "Choose a positive leave-year number.")
    if field == _INCREMENT and not (_valid_number(value) and value > 0):
        return WriteIssue("SETTINGS_INVALID_HOURS", field, "Enter a positive, finite time increment.")
    if field in (*_EXPIRY_FIELDS, *_EXTENSION_FIELDS) and type(value) is not bool:
        return WriteIssue("SETTINGS_INVALID_FLAG", field, "Choose on or off.")
    if field == _TOUR_FIELDS[0] and not _valid_workdays(value):
        return WriteIssue("SETTINGS_INVALID_TOUR", field, "Choose at least one workday without duplicates.")
    if field in _TOUR_FIELDS[1:] and not _valid_clock(value):
        return WriteIssue("SETTINGS_INVALID_TOUR", field, "Enter a time in 24-hour HH:MM format.")
    if field == _HISTORY_START and not _valid_history_start(value, today):
        return WriteIssue(
            "SETTINGS_INVALID_HISTORY_START",
            field,
            "Enter a verified start date in YYYY-MM-DD format, no later than today.",
        )
    return None


def _parent(config: dict, parts: list[str], *, create: bool) -> dict | None:
    current = config
    for key in parts:
        if key not in current and not create:
            return None
        child = current.setdefault(key, {})
        if not isinstance(child, dict):
            raise TypeError
        current = child
    return current


def _stage(config: dict, field: str, intent: Any, today: date) -> WriteIssue | None:
    op = intent.get("op") if isinstance(intent, dict) else None
    if (
        not isinstance(op, str)
        or op not in {"set", "use_default", "no_cap"}
        or set(intent) != ({"op", "value"} if op == "set" else {"op"})
    ):
        return WriteIssue("SETTINGS_INVALID_ACTION", field, "Choose a supported change for this setting.")
    if op == "no_cap" and field != _SICK_CAP:
        return WriteIssue("SETTINGS_INVALID_ACTION", field, "No cap is available only for sick leave.")
    *path, leaf = field.split(".")
    try:
        parent = _parent(config, path, create=op != "use_default")
    except TypeError:
        return WriteIssue("SETTINGS_INVALID_CONTAINER", field, "The saved settings for this field are not an object.")
    if op == "use_default":
        if parent is not None:
            parent.pop(leaf, None)
    else:
        value = intent["value"] if op == "set" else None
        if op == "set" and (issue := _value_issue(field, value, today)):
            return issue
        assert parent is not None
        before = {"origin": "override", "value": parent.get(leaf, _MISSING)}
        if not _same_entry(before, {"origin": "override", "value": value}):
            parent[leaf] = deepcopy(value)
    return None


def _same_entry(before: dict, after: dict) -> bool:
    if before["origin"] != after["origin"]:
        return False
    a, b = before["value"], after["value"]
    # Submitted values are validated scalars or an array of weekday strings.
    return (type(a) is type(b) or (_valid_number(a) and _valid_number(b))) and a == b


def _tour_issue(view: SettingsView, field: str, today: date) -> WriteIssue | None:
    tour = {}
    for path in _TOUR_FIELDS:
        value = view.fields[path]["value"]
        if issue := _value_issue(path, value, today):
            return WriteIssue(issue.code, field, issue.message)
        tour[path.split(".")[-1]] = value
    start, end, lunch_start, lunch_end = (
        tour[key] for key in ("workday_start", "workday_end", "lunch_start", "lunch_end")
    )
    if start <= lunch_start <= lunch_end <= end:
        try:
            weekly_hours({"defaults": tour})
            return None
        except ValueError:
            pass
    return WriteIssue(
        "SETTINGS_CONFLICT", field, "Lunch must be within the workday and the tour must have positive paid hours."
    )


def _has_approved_extensions(category: str, ledgers: Mapping[int, dict]) -> bool:
    return any(
        row.get("category") == category
        and row.get("direction") in LOT_DIRECTIONS
        and transaction_is_effective(row)
        and (bool(row.get("expiration_extension_reason")) or row.get("extension_approved_in_leave_year") is not None)
        for ledger in ledgers.values()
        for row in ledger.get("transactions", [])
    )


def _travel_expiry_reenable_review(updated: dict, today: date, ledgers: Mapping[int, dict]) -> WriteIssue | None:
    """D15 compatibility: turning travel expiration back on for a formerly
    disabled store must not silently create retroactive recognized losses.

    Replays the updated travel rule on a private copy of each ledger and
    refuses when any travel lot would already be past its computed deadline
    with hours remaining on the day of the edit. The user reviews and
    extends the affected lots first (the unusual-date confirmation guards
    that review), then saves this change.
    """
    rule_only = {"rules": {"travel_comp": updated["rules"].get("travel_comp", {})}}
    for ledger in ledgers.values():
        if not isinstance(ledger, dict) or not ledger.get("transactions"):
            continue
        work = deepcopy(ledger)
        try:
            state = synchronize_expirations(work, rule_only, as_of=today)
        except (ValueError, TypeError, KeyError):
            continue
        for lot in state["lots"]:
            if lot.get("category") != "travel_comp" or not lot.get("expiration_date"):
                continue
            if (
                str(lot["expiration_date"]) < today.isoformat()
                and state["remaining"].get(str(lot["id"]), 0.0) > EPSILON
            ):
                return WriteIssue(
                    "TRAVEL_EXPIRY_RETROACTIVE",
                    "rules.travel_comp.expires",
                    "Turning travel-comp expiration back on would expire already-earned hours in the past. "
                    "Review and extend the affected travel lots first, then save this change.",
                )
    return None


def _open_leave_year(ledgers: Mapping[int, dict], today: date) -> int | None:
    """The stored leave year whose actual schedule contains ``today``."""
    for year, ledger in ledgers.items():
        if not isinstance(ledger, dict):
            continue
        try:
            start = date.fromisoformat(str(ledger.get("leave_year_start", "")))
            end = date.fromisoformat(str(ledger.get("leave_year_end", "")))
        except ValueError:
            continue
        if start <= today <= end:
            return int(ledger.get("leave_year") or year)
    return None


def _standard_schedule_review(
    original: dict | None,
    updated: dict,
    intent: Mapping[str, Any],
    today: date,
    ledgers: Mapping[int, dict],
) -> WriteIssue | None:
    """D1 activation review for the standard-schedule profile.

    Activation may cover the currently open year (with a review of its final
    period) or a later pending year, validated against the injected day and
    the stored schedules, never calendar-year labels. Once a covered year has
    begun, the covered start cannot move or be cleared retroactively; an
    ambiguous final-period ledger refuses activation for that open year and
    offers the next year instead.
    """
    from .ledger import review_standard_final_period, standard_schedule_from

    op = intent.get("op")
    current = standard_schedule_from(original)
    open_year = _open_leave_year(ledgers, today)
    if open_year is None:
        return WriteIssue(
            "STANDARD_SCHEDULE_NO_OPEN_YEAR",
            _STANDARD_SCHEDULE,
            "No stored leave year covers the selected day; the standard schedule cannot be activated.",
        )
    if op == "use_default":
        if current is None:
            return None
        if current <= open_year:
            return WriteIssue(
                "STANDARD_SCHEDULE_CLOSED",
                _STANDARD_SCHEDULE,
                f"Standard schedule already started in leave year {current}; covered years cannot be un-licensed.",
            )
        return None
    if op != "set":
        return None
    value = intent.get("value")
    if not (isinstance(value, int) and not isinstance(value, bool) and 1 <= value <= 9998):
        return WriteIssue("SETTINGS_INVALID_YEAR", _STANDARD_SCHEDULE, "Choose a positive leave-year number.")
    if current is not None and current <= open_year:
        if current == value:
            return None
        return WriteIssue(
            "STANDARD_SCHEDULE_CLOSED",
            _STANDARD_SCHEDULE,
            f"Standard schedule already starts in leave year {current}; the covered start cannot move retroactively.",
        )
    if value < open_year:
        return WriteIssue(
            "STANDARD_SCHEDULE_CLOSED",
            _STANDARD_SCHEDULE,
            f"Leave year {value} has already closed; activate for the open year {open_year} or a later year. "
            "History is left alone.",
        )
    if value == open_year and isinstance(ledgers.get(open_year), dict):
        review = review_standard_final_period(ledgers[open_year], updated)
        if review["status"] == "ambiguous":
            return WriteIssue(
                "STANDARD_FINAL_AMBIGUOUS",
                _STANDARD_SCHEDULE,
                "The final-period ledger needs review before activating this year; activate for the next year instead.",
            )
    return None


def plan_accounting_settings(
    config: dict | None,
    changes: Mapping[str, dict],
    *,
    today: date,
    ledgers: Mapping[int, dict],
) -> SettingsPlan:
    """Validate requested leaves atomically and return only the proposed config."""
    before = accounting_settings_view(config)
    updated = deepcopy(config) if config is not None else {}
    errors = []
    requested = [field for field in _FIELDS if field in changes]
    for field in requested:
        if issue := _stage(updated, field, changes[field], today):
            errors.append(issue)
    errors.extend(
        WriteIssue("SETTINGS_UNSUPPORTED_FIELD", field, "This accounting setting cannot be edited here.")
        for field in changes
        if field not in _FIELDS
    )
    invalid = {issue.field for issue in errors}
    # The standard-schedule activation review runs after value validation so
    # it can assume a well-formed intent and a staged config.
    if _STANDARD_SCHEDULE in changes and _STANDARD_SCHEDULE not in invalid:
        if issue := _standard_schedule_review(config, updated, changes[_STANDARD_SCHEDULE], today, ledgers):
            errors.append(issue)
            invalid.add(_STANDARD_SCHEDULE)
    after = accounting_settings_view(updated)
    review = [
        {"field": field, "op": changes[field]["op"], "before": before.fields[field], "after": after.fields[field]}
        for field in requested
        if field not in invalid
    ]
    changed = {row["field"] for row in review if not _same_entry(row["before"], row["after"])}
    touched_tour = [field for field in requested if field in _TOUR_FIELDS]
    if touched_tour and not invalid.intersection(touched_tour):
        if issue := _tour_issue(after, touched_tour[0], today):
            errors.append(issue)

    for category in EXPIRATION_DURATIONS:
        expiry = f"rules.{category}.expires"
        extension = f"rules.{category}.allow_extension"
        group = {expiry, extension}
        if invalid.intersection(group) or not changed.intersection(group):
            continue
        group_first = expiry if expiry in changes else extension
        rule = expiration_rules({"rules": {category: updated["rules"][category]}})[category]
        expires = rule["expires"]
        if type(expires) is not bool or (expires and not supported_expiration_policy(category, rule)):
            errors.append(
                WriteIssue(
                    "SETTINGS_CONFLICT",
                    group_first,
                    "Expiration requires a supported duration and action for this category.",
                )
            )
        if (
            before.fields[extension]["value"] is True
            and rule["allow_extension"] is False
            and _has_approved_extensions(category, ledgers)
        ):
            errors.append(
                WriteIssue(
                    "SETTINGS_CONFLICT",
                    group_first,
                    "Existing approved extensions prevent disabling extensions for this category.",
                )
            )
        if category == "travel_comp" and expires is True and before.fields[expiry]["value"] is False:
            if issue := _travel_expiry_reenable_review(updated, today, ledgers):
                errors.append(issue)
    if errors:
        rank = {field: index for index, field in enumerate(_FIELDS)}
        return SettingsPlan(sorted(errors, key=lambda issue: rank.get(issue.field, len(rank))), None, [])
    return SettingsPlan([], updated if changed else None, review)
