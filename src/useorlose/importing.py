"""Plan canonical Use or Lose imports without writing files or depending on a CLI."""

from __future__ import annotations

import hashlib
import json
from copy import deepcopy
from dataclasses import dataclass, field
from datetime import date
from math import copysign, isclose, isfinite
from typing import Literal

from .config_models import Config
from .cross_year import AccountingError, Snapshot, checked_ledger, effective_rules, resolve_snapshot_from
from .expirations import EPSILON, synchronize_expirations
from .ledger import TRANSACTION_CATEGORIES, calculate_balances
from .parental import validate_parental_state
from .payperiods import pay_period_pay_date
from .storage import dump_store_json, remove_legacy_transaction_history
from .transaction_effects import direction_effect, signed_balance_effect, transaction_is_effective

FORCED_DIRECTIONS = {"forced_increase", "forced_decrease"}
MERGE_CONFLICT_CODES = {"FORCED_BALANCE_CONFLICT", "FORCED_BALANCE_BASIS_CHANGED", "INCOMPATIBLE_LEDGER_BASIS"}
BASIS_ACTIONS = ("replace", "merge_as_new_data", "skip")
RESTORE_MAX_BYTES = 20 * 1024 * 1024
RESTORE_MAX_DEPTH = 128
RestoreWriteOrigin = Literal["archive_verbatim", "archive_normalized", "merged", "defaults_staged"]


@dataclass
class ImportPlan:
    mode: str
    preview_fingerprint: str
    writes: dict[str, dict] = field(default_factory=dict)
    changes: list[dict] = field(default_factory=list)
    warnings: list[dict] = field(default_factory=list)
    conflicts: list[dict] = field(default_factory=list)
    decisions: list[dict] = field(default_factory=list)
    affected_years: list[int] = field(default_factory=list)
    archive_kind: str = "archive"
    defaults_staged: bool = False
    write_origins: dict[str, RestoreWriteOrigin] = field(default_factory=dict)
    file_texts: dict[str, str] = field(default_factory=dict)

    def summary(self) -> dict:
        if self.conflicts:
            status = "blocked"
        elif self.decisions:
            status = "needs_decision"
        else:
            status = "ready"
        return {
            "status": status,
            "mode": self.mode,
            "preview_fingerprint": self.preview_fingerprint,
            "affected_years": self.affected_years,
            "changes": self.changes,
            "warnings": self.warnings,
            "conflicts": self.conflicts,
            "decisions": self.decisions,
        }

    def decide(self, code: str, year: int, *, fields: list[str], options: list[str], message: str) -> None:
        self.decisions.append(
            {"code": code, "leave_year": year, "fields": fields, "options": options, "message": message}
        )

    def block(self, code: str, message: str, **details) -> None:
        self.conflicts.append({"code": code, "message": message, **details})

    def discard_writes(self) -> None:
        self.writes.clear()
        self.write_origins.clear()
        self.file_texts.clear()
        self.defaults_staged = False


def canonical_json(value) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False).encode("ascii")


def _same_json(left: object, right: object) -> bool:
    """JSON equality without Python's bool/int/float coercion or signed-zero loss."""
    if type(left) is not type(right):
        return False
    if isinstance(left, dict) and isinstance(right, dict):
        return left.keys() == right.keys() and all(_same_json(value, right[key]) for key, value in left.items())
    if isinstance(left, list) and isinstance(right, list):
        return len(left) == len(right) and all(_same_json(a, b) for a, b in zip(left, right))
    if isinstance(left, float) and isinstance(right, float) and left == right == 0.0:
        return copysign(1.0, left) == copysign(1.0, right)
    return left == right


class _RestoreReader:
    """One bounded forward JSON scan. Index only shallow object values, not tokens.

    Leaf syntax (including escapes) is decoded by the stdlib. Spans use byte
    offsets into the same UTF-8 buffer from which the values were parsed.
    """

    def __init__(self, text: object, identity: str):
        if not isinstance(text, str):
            raise AccountingError("INVALID_REQUEST", "Restore requires the selected archive text.")
        if len(text) > RESTORE_MAX_BYTES:
            raise AccountingError("BACKUP_TOO_LARGE", "The backup exceeds the 20 MiB limit.")
        try:
            self.raw = text.encode("utf-8", errors="strict")
        except UnicodeEncodeError as exc:
            raise AccountingError("BACKUP_NOT_UTF8", "The backup is not valid UTF-8.") from exc
        if len(self.raw) > RESTORE_MAX_BYTES:
            raise AccountingError("BACKUP_TOO_LARGE", "The backup exceeds the 20 MiB limit.")
        if hashlib.sha256(self.raw).hexdigest() != identity:
            raise AccountingError("ARCHIVE_IDENTITY_MISMATCH", "The selected backup no longer matches its digest.")
        self.pos = 0
        self.spans: dict[int, tuple[int, int]] = {}

    def read(self) -> object:
        value = self._value(1, capture=True)
        self._space()
        if self.pos != len(self.raw):
            raise ValueError("Trailing data after the JSON document")
        return value

    def _space(self) -> None:
        while self.pos < len(self.raw) and self.raw[self.pos] in b" \t\r\n":
            self.pos += 1

    def _take(self, byte: bytes) -> bool:
        if self.raw.startswith(byte, self.pos):
            self.pos += 1
            return True
        return False

    def _string(self) -> str:
        start = self.pos
        if not self._take(b'"'):
            raise ValueError("Expected a JSON string")
        end = self.raw.find(b'"', self.pos)
        while end >= 0:
            slash = end - 1
            while self.raw[slash] == 92:  # backslash
                slash -= 1
            if (end - slash) % 2 == 1:
                self.pos = end + 1
                return json.loads(self.raw[start : self.pos].decode("utf-8"))
            end = self.raw.find(b'"', end + 1)
        raise ValueError("Unterminated JSON string")

    def _value(self, depth: int, *, capture: bool = False):
        self._space()
        start = self.pos
        if self._take(b"{"):
            self._check_depth(depth)
            obj = self._object(depth, capture)
            if capture:
                self.spans[id(obj)] = (start, self.pos)
            return obj
        if self._take(b"["):
            self._check_depth(depth)
            return self._array(depth)
        if self.raw.startswith(b'"', start):
            return self._string()
        while self.pos < len(self.raw) and self.raw[self.pos] not in b' \t\r\n,]}{[:"':
            self.pos += 1
        value = json.loads(self.raw[start : self.pos].decode("utf-8"))
        if isinstance(value, float) and not isfinite(value):
            raise ValueError("JSON numbers must be finite")
        return value

    @staticmethod
    def _check_depth(depth: int) -> None:
        if depth > RESTORE_MAX_DEPTH:
            raise AccountingError("BACKUP_TOO_DEEP", "The backup exceeds the 128-level JSON limit.")

    def _object(self, depth: int, capture: bool) -> dict:
        obj: dict = {}
        self._space()
        if self._take(b"}"):
            return obj
        while True:
            key = self._string()
            if key in obj:
                raise AccountingError("DUPLICATE_ARCHIVE_KEY", "The backup has duplicate JSON keys.")
            self._space()
            if not self._take(b":"):
                raise ValueError("Expected a JSON colon")
            obj[key] = self._value(depth + 1, capture=capture and depth < 3)
            self._space()
            if self._take(b"}"):
                return obj
            if not self._take(b","):
                raise ValueError("Expected a JSON comma")
            self._space()

    def _array(self, depth: int) -> list:
        items = []
        self._space()
        if self._take(b"]"):
            return items
        while True:
            items.append(self._value(depth + 1))
            self._space()
            if self._take(b"]"):
                return items
            if not self._take(b","):
                raise ValueError("Expected a JSON comma")

    def verbatim(self, source: dict, planned: dict, *, bare: bool) -> str:
        span = (0, len(self.raw)) if bare else self.spans.get(id(source))
        if span is None or not _same_json(source, planned):
            raise AccountingError("ARCHIVE_REPRESENTATION_MISMATCH", "Cannot preserve a backup entry as reviewed.")
        start, end = span
        return self.raw[start:end].decode("utf-8")


def _archive_sources(value: object, *, restore: bool) -> tuple[dict[str, dict], str]:
    if not isinstance(value, dict):
        raise ValueError("Import archive must be a JSON object")
    if (
        isinstance(value.get("leave_year"), int)
        and isinstance(value.get("transactions"), list)
        and isinstance(value.get("pay_periods"), list)
    ):
        value = {"schema_version": 1, "leave_years": {str(value["leave_year"]): value}}
        kind = "single leave-year backup"
    else:
        kind = "archive"
    version = value.get("schema_version")
    if version != 1 or (restore and type(version) is not int):
        raise ValueError("Unsupported import archive schema_version")
    years = value.get("leave_years")
    holidays = value.get("holiday_cache", {})
    if not isinstance(years, dict):
        raise ValueError("Import archive missing leave_years mapping")
    if not isinstance(holidays, dict):
        raise ValueError("holiday_cache must be an object")

    incoming = {}
    if value.get("config") is not None:
        if not isinstance(value["config"], dict):
            raise ValueError("config must be an object")
        incoming["config.json"] = value["config"]
    for year, ledger in years.items():
        if not valid_year_key(year) or not isinstance(ledger, dict):
            raise ValueError("Invalid leave-year entry in backup")
        incoming[f"leave_years/{year}.json"] = ledger
    for name, cache in holidays.items():
        if not valid_cache_key(name) or not isinstance(cache, dict):
            raise ValueError("Invalid holiday cache entry in backup")
        if restore and (not name.isascii() or not all(c.isalnum() or c in "_-" for c in name)):
            raise AccountingError("INVALID_PATH", "The backup contains a noncanonical Android cache path.")
        incoming[f"holiday_cache/{name}.json"] = cache
    return incoming, kind


def _normalize_ledger(path: str, ledger: dict) -> bool:
    if not path.startswith("leave_years/"):
        return False
    # The normalizer removes this audit-only key even when its value is null.
    had_opening_history = "starting_balance_history" in ledger
    return remove_legacy_transaction_history(ledger) or had_opening_history


def normalize_archive(value: object) -> tuple[dict[str, dict], str]:
    sources, kind = _archive_sources(value, restore=False)
    incoming = {path: deepcopy(payload) for path, payload in sources.items()}
    for path, payload in incoming.items():
        _normalize_ledger(path, payload)
    return incoming, kind


def valid_year_key(value: str) -> bool:
    return (
        isinstance(value, str)
        and 1 <= len(value) <= 4
        and value.isascii()
        and value.isdecimal()
        and 1 <= int(value) <= 9998
        and str(int(value)) == value
    )


def valid_cache_key(value: str) -> bool:
    return (
        isinstance(value, str)
        and bool(value)
        and not any(character in value for character in '/\\:<>"|?*')
        and not any(ord(character) < 32 for character in value)
        and not value.endswith((" ", "."))
        and value.split(".", 1)[0].upper() not in {"CON", "PRN", "AUX", "NUL"}
        and not (len(value.split(".", 1)[0]) == 4 and value[:3].upper() in {"COM", "LPT"} and value[3].isdigit())
    )


def _ledger(files: dict[str, dict], year: int) -> dict:
    if (ledger := files.get(f"leave_years/{year}.json")) is None:
        raise AccountingError("MISSING_SOURCE_YEAR", f"Leave year {year} is missing")
    return checked_ledger(ledger, year)


def _date(value) -> date:
    parsed = date.fromisoformat(value)
    if parsed.isoformat() != value:
        raise ValueError("Use a canonical date")
    return parsed


def _hours(value) -> float:
    result = float(value)
    if not isfinite(result):
        raise ValueError("Hours must be finite")
    return result


def _transactions(ledger: dict) -> dict[str, dict]:
    result = {}
    start, end = _date(ledger["leave_year_start"]), _date(ledger["leave_year_end"])
    if start > end:
        raise ValueError("Leave-year bounds are reversed")
    for tx in ledger.get("transactions", []):
        key = tx.get("id")
        if not isinstance(key, str) or not key or key in result:
            raise ValueError("Transactions require unique nonempty IDs within their leave year")
        result[key] = tx
        if tx.get("void") or tx.get("direction") == "voided":
            continue
        day = _date(tx["date"])
        if not start <= day <= end and tx.get("source") != "expiration-engine":
            raise ValueError("Transaction date outside its leave year")
        if tx.get("category") not in TRANSACTION_CATEGORIES:
            raise ValueError("Unrecognized transaction category")
        if _hours(tx["hours"]) < 0:
            raise ValueError("Transaction hours must be nonnegative")
        direction_effect(tx.get("direction"))
        signed_balance_effect(tx)
    return result


def _periods(ledger: dict) -> list[tuple]:
    start, end = _date(ledger["leave_year_start"]), _date(ledger["leave_year_end"])
    periods = []
    previous = None
    for row in ledger["pay_periods"]:
        first = _date(row["start_date"])
        last = _date(row["end_date"])
        accrual = _date(row.get("accrual_date") or row["end_date"])
        pay_date = _date(pay_period_pay_date(row))
        number = row["pay_period_number"]
        if (
            not start <= first <= accrual <= last <= end
            or type(number) is not int
            or number != len(periods) + 1
            or (previous is not None and previous >= first)
        ):
            raise ValueError("Invalid pay-period schedule")
        previous = last
        periods.append((number, first, last, accrual, pay_date))
    if ledger.get("pay_period_count", len(periods)) != len(periods):
        raise ValueError("Pay-period count disagrees with stored schedule")
    return periods


def _basis(ledger: dict) -> dict:
    initialization = ledger.get("initialization", {})
    mode = initialization.get("mode") or initialization.get("method") or "manual"
    if mode not in {"manual", "carryover"}:
        raise ValueError("Unknown initialization mode")
    start, end = _date(ledger["leave_year_start"]), _date(ledger["leave_year_end"])
    opening_date = _date(initialization.get("baseline_as_of") or ledger["leave_year_start"])
    annual_rate = _hours(ledger.get("annual_leave_accrual_hours", 0))
    sick_rate = _hours(ledger.get("sick_leave_accrual_hours", 4))
    if not start <= opening_date <= end or min(annual_rate, sick_rate) < 0:
        raise ValueError("Invalid opening date or accrual rate")
    opening = {key: _hours(value) for key, value in ledger.get("starting_balances", {}).items()}
    opening_rows = {}
    dated_openings = []
    for tx in ledger.get("transactions", []):
        if tx.get("direction") == "starting_balance" and transaction_is_effective(tx):
            if tx["category"] not in opening:
                category, hours, tx_date = tx["category"], _hours(tx["hours"]), _date(tx["date"])
                opening_rows[category] = opening_rows.get(category, 0.0) + hours
                if tx_date != opening_date:
                    dated_openings.append((category, tx_date, hours))
    opening.update(opening_rows)
    changes = sorted(
        (
            row["category"],
            _date(row["effective_date"]),
            _hours(row["hours_per_pay_period"]),
        )
        for row in ledger.get("accrual_rate_changes", [])
    )
    if len(changes) != len({(category, day) for category, day, _ in changes}) or any(
        category not in {"annual", "sick"} or not start <= day <= end or rate < 0 for category, day, rate in changes
    ):
        raise ValueError("Invalid accrual rate history")
    return {
        "leave-year dates": (start, end),
        "opening date": opening_date,
        "opening balances": {key: value for key, value in opening.items() if value},
        "dated opening entries": sorted(dated_openings),
        "initialization mode": mode,
        "carryover ancestry": (initialization.get("source_leave_year"), initialization.get("source_fingerprint")),
        "pay-period schedule": _periods(ledger),
        "accrual rates": (annual_rate, sick_rate, changes),
        "carried entitlements": sorted(
            (
                tx.get("category", ""),
                str(tx.get("origin_leave_year", "")),
                str(tx.get("origin_transaction_id", "")),
                tx.get("original_earned_date") or "",
                tx.get("expiration_date") or "",
                _hours(tx["hours"]),
            )
            for tx in ledger["transactions"]
            if tx.get("carryover_generated") and tx.get("direction") == "earned"
        ),
    }


def _force_key(row: dict) -> tuple[str, str] | None:
    if row.get("direction") in FORCED_DIRECTIONS and transaction_is_effective(row):
        return row["date"], row["category"]
    return None


def _force_rows(ledger: dict) -> dict[tuple[str, str], list[dict]]:
    groups: dict[tuple[str, str], list[dict]] = {}
    for row in ledger.get("transactions", []):
        if (key := _force_key(row)) is not None:
            groups.setdefault(key, []).append(row)
    return groups


def _balance_at(ledger: Snapshot, key: tuple[str, str], *, without: str | None = None) -> float:
    day, category = key
    if without is not None:
        ledger = deepcopy(ledger)
        ledger["transactions"] = [item for item in ledger["transactions"] if item.get("id") != without]
    return calculate_balances(ledger, until_date=day).get(category, 0.0)


def _value_details(snapshot: Snapshot, rows: list[dict], key: tuple[str, str]) -> dict:
    result = {"ids": [row["id"] for row in rows], "adjustments": [signed_balance_effect(row) for row in rows]}
    if len(rows) == 1:
        try:
            result["balance"] = _balance_at(snapshot, key)
        except (ValueError, KeyError, TypeError):
            pass
    return result


def _resolve(files: dict[str, dict], year: int, cache: dict[int, Snapshot]) -> Snapshot:
    return resolve_snapshot_from(
        lambda requested: _ledger(files, requested), year, files.get("config.json", {}), cache=cache
    )


def _same_row(current: dict, incoming: dict) -> bool:
    ignored = {"created_at", "updated_at", "id"}
    return {key: val for key, val in current.items() if key not in ignored} == {
        key: val for key, val in incoming.items() if key not in ignored
    }


def _references_id(value, transaction_id: str) -> bool:
    if isinstance(value, dict):
        return any(_references_id(item, transaction_id) for field, item in value.items() if field != "id")
    if isinstance(value, list):
        return any(_references_id(item, transaction_id) for item in value)
    return isinstance(value, str) and value == transaction_id


def _force_diagnostic(plan: ImportPlan, code: str, year: int, key: tuple[str, str], **details) -> None:
    day, category = key
    message = f"Leave year {year}: {category} on {day} has competing or changed Force Balance adjustments."
    if "expected_balance" in details:
        message += (
            f" The balance would change from {details['expected_balance']:g} h to {details['proposed_balance']:g} h."
        )
    plan.block(
        code,
        message,
        leave_year=year,
        date=day,
        category=category,
        **details,
    )


def _same_basis(plan: ImportPlan, year: int, current: dict, incoming: dict) -> bool:
    current_basis, incoming_basis = _basis(current), _basis(incoming)
    differing = [field for field in current_basis if current_basis[field] != incoming_basis[field]]
    if differing:
        plan.block(
            "INCOMPATIBLE_LEDGER_BASIS",
            f"Leave year {year} has different " + ", ".join(differing) + ".",
            leave_year=year,
            fields=differing,
        )
    return not differing


def _basis_decision(
    plan: ImportPlan,
    year: int,
    current: dict,
    incoming: dict,
    basis_resolutions: dict[int, str] | None,
) -> str:
    """Return 'merge', 'replace', 'merge_as_new_data', 'skip', or 'pending'.

    Only called when basis_decisions=True. `current`/`incoming` are already
    validated ledgers (_ledger output). The stored basis stays authoritative
    for merge_as_new_data; replace and skip need no basis check.
    """
    current_basis, incoming_basis = _basis(current), _basis(incoming)
    differing = [field for field in current_basis if current_basis[field] != incoming_basis[field]]
    if not differing:
        return "merge"
    mergeable = (
        current_basis["leave-year dates"] == incoming_basis["leave-year dates"]
        and current_basis["pay-period schedule"] == incoming_basis["pay-period schedule"]
    )
    options = ["replace", "merge_as_new_data", "skip"] if mergeable else ["replace", "skip"]
    resolution = (basis_resolutions or {}).get(year)
    if resolution is None:
        plan.decide(
            "INCOMPATIBLE_LEDGER_BASIS",
            year,
            fields=differing,
            options=options,
            message=f"Leave year {year} has different " + ", ".join(differing) + ".",
        )
        return "pending"
    if resolution == "replace":
        return "replace"
    if resolution == "skip":
        return "skip"
    if resolution == "merge_as_new_data":
        if not mergeable:
            plan.block(
                "INCOMPATIBLE_LEDGER_BASIS",
                f"Leave year {year} cannot be merged because its dates or pay periods differ.",
                leave_year=year,
                fields=differing,
            )
            return "pending"
        return "merge_as_new_data"
    plan.block("INVALID_BASIS_RESOLUTION", f"Unknown basis resolution for leave year {year}.", leave_year=year)
    return "pending"


def _merge_year(
    plan: ImportPlan,
    year: int,
    current_snapshot: Snapshot,
    incoming_snapshot: Snapshot,
    current: dict,
    incoming: dict,
    incoming_files: dict[str, dict],
) -> dict | None:
    current_rows, incoming_rows = _transactions(current), _transactions(incoming)
    current_forced, incoming_forced = _force_rows(current), _force_rows(incoming)
    deduplicated = set()
    for key in sorted(current_forced.keys() | incoming_forced.keys()):
        left, right = current_forced.get(key, []), incoming_forced.get(key, [])
        duplicate = (
            len(left) == len(right) == 1
            and _same_row(left[0], right[0])
            and isclose(
                _balance_at(current_snapshot, key), _balance_at(incoming_snapshot, key), abs_tol=EPSILON, rel_tol=0
            )
            and (left[0]["id"] == right[0]["id"] or not _references_id(incoming_files, right[0]["id"]))
        )
        if duplicate:
            deduplicated.add(right[0]["id"])
        elif (left and right) or len(left) > 1 or len(right) > 1:
            _force_diagnostic(
                plan,
                "FORCED_BALANCE_CONFLICT",
                year,
                key,
                current=_value_details(current_snapshot, left, key),
                incoming=_value_details(incoming_snapshot, right, key),
            )
    if plan.conflicts:
        return None

    added = []
    for transaction_id, row in incoming_rows.items():
        existing = current_rows.get(transaction_id)
        if transaction_id in deduplicated:
            continue
        if existing is not None:
            key = _force_key(existing) or _force_key(row)
            if key is not None and not _same_row(existing, row):
                _force_diagnostic(plan, "FORCED_BALANCE_CONFLICT", year, key, row_id=transaction_id)
            elif not _same_row(existing, row):
                plan.warnings.append({"code": "KEPT_CURRENT_TRANSACTION", "leave_year": year, "id": transaction_id})
            continue
        # The verified current accounting basis already represents these
        # structural records. Keep its existing identities and derived rows.
        if (
            row.get("source") == "auto_accrual"
            or row.get("carryover_generated")
            or row.get("direction") == "starting_balance"
        ):
            continue
        added.append(row)

    candidate = {**incoming, **current, "transactions": [*current_rows.values(), *added]}
    return candidate


def _validate_force_replay(
    plan: ImportPlan,
    year: int,
    candidate: Snapshot,
    originals: tuple[Snapshot, ...],
) -> None:
    for key, rows in _force_rows(candidate).items():
        if len(rows) != 1:
            _force_diagnostic(plan, "FORCED_BALANCE_CONFLICT", year, key)
            continue
        for original in originals:
            original_rows = _force_rows(original).get(key, [])
            if not original_rows:
                continue
            expected = _balance_at(original, key)
            actual = _balance_at(candidate, key)
            original_basis = _balance_at(original, key, without=original_rows[0]["id"])
            proposed_basis = _balance_at(candidate, key, without=rows[0]["id"])
            if not (
                isclose(expected, actual, rel_tol=0, abs_tol=EPSILON)
                and isclose(original_basis, proposed_basis, rel_tol=0, abs_tol=EPSILON)
            ):
                _force_diagnostic(
                    plan,
                    "FORCED_BALANCE_BASIS_CHANGED",
                    year,
                    key,
                    expected_balance=expected,
                    proposed_balance=actual,
                    row_id=rows[0]["id"],
                )
                break


def _affected_years(candidate: dict[str, dict], writes: dict[str, dict]) -> set[int]:
    affected = {int(name.split("/")[1][:-5]) for name in writes if name.startswith("leave_years/")}
    ledgers = {
        int(name.split("/")[1][:-5]): value for name, value in candidate.items() if name.startswith("leave_years/")
    }
    for year, value in sorted(ledgers.items()):
        setup = value.get("initialization", {})
        if "config.json" in writes or (
            isinstance(setup, dict)
            and isinstance(setup.get("source_leave_year"), int)
            and setup["source_leave_year"] in affected
        ):
            affected.add(year)
    return affected


def _validate_cache(cache: dict) -> None:
    rows = cache.get("holidays", [])
    if not isinstance(rows, list):
        raise ValueError("Cached holidays must be a list")
    for row in rows:
        for date_field in ("actual_date", "observed_date", "display_date"):
            if row.get(date_field) is not None:
                _date(row[date_field])


def _check_portable_paths(current: dict[str, dict], incoming: dict[str, dict]) -> None:
    seen = set()
    for path in sorted(current.keys() | incoming.keys()):
        folded = path.casefold()
        if folded in seen:
            raise AccountingError("INVALID_PATH", "Backup and datastore contain conflicting file name spellings")
        seen.add(folded)


def _validate_restore_source(path: str, value: dict) -> None:
    version = value.get("schema_version", 1)
    if type(version) is not int or version != 1:
        raise AccountingError("UNSUPPORTED_SCHEMA", f"Unsupported schema version in {path}.")
    if path == "config.json":
        if any(field in value and not isinstance(value[field], dict) for field in ("user", "defaults", "holidays")):
            raise AccountingError("INVALID_CONFIG", "Saved user, defaults and holiday settings must be objects.")
        Config.model_validate(value)
        effective_rules(value)
    elif path.startswith("leave_years/"):
        if (
            type(value.get("leave_year")) is not int
            or not isinstance(value.get("transactions"), list)
            or any(
                not isinstance(value.get(field), dict)
                for field in ("starting_balances", "carryover_from_previous_year")
            )
        ):
            raise ValueError("The backup ledger is incomplete")
    elif path.startswith("holiday_cache/"):
        if not isinstance(value.get("holidays"), list):
            raise ValueError("Cached holidays must be a list")
        _validate_cache(value)


def plan_import(
    current: dict[str, dict],
    archive: object,
    mode: str,
    *,
    current_identity: str,
    archive_identity: str,
    restore_representation: bool = False,
    first_use_defaults: dict | None = None,
    basis_decisions: bool = False,
    basis_resolutions: dict[int, str] | None = None,
) -> ImportPlan:
    """Classify and validate immutable input; never publish.

    The CLI supplies parsed JSON. Restore opts into strict archive text and
    exact file texts. Only a caller that verified Empty may pass the identity
    ``empty`` and a first-use defaults proposal; still require an empty map.
    """

    token = hashlib.sha256(canonical_json([mode, current_identity, archive_identity])).hexdigest()
    plan = ImportPlan(mode, token)
    try:
        if mode not in {"merge", "replace", "create"}:
            raise ValueError("Unsupported import mode")
        reader = _RestoreReader(archive, archive_identity) if restore_representation else None
        strict_restore = restore_representation or first_use_defaults is not None
        sources, plan.archive_kind = _archive_sources(reader.read() if reader else archive, restore=strict_restore)
        has_ledger = any(path.startswith("leave_years/") for path in sources)
        if restore_representation and not has_ledger:
            raise AccountingError("MISSING_LEDGER", "The backup must contain at least one leave year.")
        # The archive and the live store are inputs only. Everything below
        # runs on copies, and results collect in this plan's own writes map,
        # so the current store and the supplied archive are never mutated:
        # this function produces a proposal, and only the caller applies it.
        incoming = {path: deepcopy(value) for path, value in sources.items()}
        normalized = {path for path, value in incoming.items() if _normalize_ledger(path, value)}
        if strict_restore:
            for path, value in sources.items():
                _validate_restore_source(path, value)
        # First-use defaults are staged only after the caller verified the
        # store is empty: the "empty" identity and an empty current map must
        # both hold, and the backup must not already carry saved settings.
        # A populated store never gets defaults silently layered onto it.
        if (
            first_use_defaults is not None
            and current_identity == "empty"
            and not current
            and mode in {"merge", "replace"}
            and has_ledger
            and "config.json" not in incoming
        ):
            incoming["config.json"] = deepcopy(first_use_defaults)
            plan.defaults_staged = True
        if restore_representation and "config.json" not in current and "config.json" not in incoming:
            raise AccountingError("MISSING_CONFIG", "The first restore needs saved settings or reviewed defaults.")
        _check_portable_paths(current, incoming)
        # candidate is the proposed post-import store, built beside the real
        # one. Every published write below is a deep copy into this proposal.
        candidate = dict(current)
        origins = {**current, **incoming}
        current_cache: dict[int, Snapshot] = {}
        incoming_cache: dict[int, Snapshot] = {}
        for path, payload in sorted(incoming.items()):
            old = current.get(path)
            year = None
            origin: RestoreWriteOrigin = "archive_normalized" if path in normalized else "archive_verbatim"
            effective_action = mode
            if path == "config.json" and plan.defaults_staged:
                origin = "defaults_staged"
            if path.startswith("leave_years/"):
                year = int(path.split("/")[1][:-5])
                payload = _ledger(incoming, year)
                _transactions(payload)
                _basis(payload)
            if old is not None and mode == "create":
                plan.block("DESTINATION_EXISTS", f"Refusing to overwrite existing file: {path}")
                continue
            if old is not None and mode == "merge":
                if year is None:
                    plan.changes.append({"file": path, "action": "keep"})
                    continue
                old = _ledger(current, year)
                if basis_decisions:
                    action = _basis_decision(plan, year, old, payload, basis_resolutions)
                    if action == "pending":
                        continue
                    if action == "skip":
                        plan.changes.append({"file": path, "action": "skip", "year": year})
                        continue
                    if action == "replace":
                        effective_action = "replace"  # payload stays the validated incoming ledger
                    else:  # "merge" or "merge_as_new_data"
                        payload = _merge_year(
                            plan,
                            year,
                            _resolve(current, year, current_cache),
                            _resolve(origins, year, incoming_cache),
                            old,
                            payload,
                            incoming,
                        )
                        if payload is None:
                            continue
                        origin = "merged"
                else:
                    if not _same_basis(plan, year, old, payload):
                        continue
                    payload = _merge_year(
                        plan,
                        year,
                        _resolve(current, year, current_cache),
                        _resolve(origins, year, incoming_cache),
                        old,
                        payload,
                        incoming,
                    )
                    if payload is None:
                        continue
                    origin = "merged"
            if _same_json(current.get(path), payload) if strict_restore else old == payload and mode != "replace":
                plan.changes.append({"file": path, "action": "unchanged"})
                continue
            change = {"file": path, "action": "add" if old is None else effective_action}
            if year is not None:
                old_ids = {tx["id"] for tx in (old or {}).get("transactions", [])}
                new_ids = {tx["id"] for tx in payload.get("transactions", [])}
                change.update(
                    {"year": year, "added_records": len(new_ids - old_ids), "removed_records": len(old_ids - new_ids)}
                )
            plan.changes.append(change)
            plan.writes[path] = candidate[path] = deepcopy(payload)
            if strict_restore:
                plan.write_origins[path] = origin
                if path in normalized:
                    plan.warnings.append(
                        {
                            "code": "ARCHIVE_NORMALIZED",
                            "file": path,
                            "message": f"{path}: Removed legacy audit history.",
                        }
                    )
                if origin == "merged":
                    plan.warnings.append(
                        {"code": "MERGED", "file": path, "message": f"{path}: Combined saved and backup records."}
                    )

        if not plan.conflicts and not plan.decisions:
            if "config.json" in plan.writes:
                config = candidate["config.json"]
                if plan.defaults_staged:
                    _validate_restore_source("config.json", config)
                elif not strict_restore:
                    Config.model_validate(config)
                    effective_rules(config)
            for name, value in plan.writes.items():
                if name.startswith("holiday_cache/"):
                    _validate_cache(value)
            plan.affected_years = sorted(_affected_years(candidate, plan.writes))
            cache: dict[int, Snapshot] = {}
            for year in plan.affected_years:
                ledger = _ledger(candidate, year)
                _transactions(ledger)
                _basis(ledger)
                snapshot = _resolve(candidate, year, cache)
                # Both archive and retained rows are historical records. An
                # import can combine different entry increments, even within
                # one file; validate accounting, not current entry precision.
                validate_parental_state(snapshot, snapshot.config)
                state = synchronize_expirations(
                    deepcopy(snapshot), snapshot.config, as_of=_date(snapshot["leave_year_end"])
                )
                if any(warning["code"] == "CONFLICTING_CARRYOVER" for warning in state["warnings"]):
                    raise AccountingError("CONFLICTING_CARRYOVER", f"Unresolved carryover in leave year {year}")
                if mode == "merge" and _force_rows(snapshot):
                    key = f"leave_years/{year}.json"
                    sources = []
                    if key in current:
                        sources.append(_resolve(current, year, current_cache))
                    if key in incoming:
                        sources.append(_resolve(origins, year, incoming_cache))
                    _validate_force_replay(plan, year, snapshot, tuple(sources))
            canonical_json(plan.writes)
            if reader and not plan.conflicts:
                for path, payload in plan.writes.items():
                    plan.file_texts[path] = (
                        reader.verbatim(sources[path], payload, bare=plan.archive_kind == "single leave-year backup")
                        if plan.write_origins[path] == "archive_verbatim"
                        else dump_store_json(payload)
                    )
    # Accounting and validation failures become recorded conflicts instead
    # of exceptions. A plan with conflicts or unresolved decisions publishes
    # nothing: its staged writes are discarded below, so a bad preview can
    # never reach the store.
    except AccountingError as exc:
        plan.block(exc.code, str(exc))
    except ValueError as exc:
        code, _, detail = str(exc).partition(": ")
        if detail and code.isidentifier() and code.isupper():
            plan.block(code, detail)
        else:
            plan.block(
                "INVALID_LEDGER",
                "The backup or an affected ledger has invalid fields or an unreadable accounting basis.",
            )
    except (AttributeError, KeyError, TypeError, OverflowError, RecursionError):
        plan.block(
            "INVALID_LEDGER", "The backup or an affected ledger has invalid fields or an unreadable accounting basis."
        )
    if plan.conflicts or plan.decisions:
        plan.discard_writes()
    return plan
