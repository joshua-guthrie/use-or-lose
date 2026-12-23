"""Android maintenance and leave-year export adapter over the shared pure core.

Calls the same core functions the CLI uses for carryover status and
acknowledgment (02.02), reconciliation previews, force balance, accrual
changes and starting-balance corrections, and downloads the official OPM
federal-holiday feed the CLI's ``holidays generate/import-ics`` commands
produce (I102; the download covers only the current leave year since I116). This module only parses the request envelope, composes the
pure builders over the store file map, and formats previews or encodes a
selected stored ledger for export. The final store publish remains the
Kotlin I04 writer.
"""

from __future__ import annotations

import json
import re
import urllib.error
import urllib.request
from dataclasses import asdict
from datetime import date, datetime
from hashlib import sha256

from useorlose.accounting_settings import accounting_settings_view, plan_accounting_settings
from useorlose.config_models import DEFAULT_OPM_ICS_URL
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
from useorlose.network import read_bounded
from useorlose.parental import WriteIssue
from useorlose.storage import dump_store_json, remove_legacy_transaction_history
from useorlose.validation import sanitize_text, sanitize_url

SCHEMA_VERSION = 1

# The same byte budget the CLI's OPM feed download enforces (holidays.py).
HOLIDAY_ICS_MAX_BYTES = 5 * 1024 * 1024

_LEAVE_YEAR_PATH = re.compile(r"leave_years/([1-9][0-9]{0,3})\.json")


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
    # The store's own config carries the standard-schedule profile; the phone
    # accrual editor never sends a separate config document.
    store_config = files.get("config.json")
    config = store_config if isinstance(store_config, dict) else _config(body)
    outcome = change_accrual_rate(
        ledger,
        category=category,
        effective_date=effective_date,
        hours_per_pay_period=hours,
        reason=reason,
        config=config,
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


# --- Download holidays (I102, I116) --------------------------------------
#
# The CLI's OPM download lives in ``src/useorlose/holidays.py``
# (``generate_federal_holidays(..., source="opm_ics")`` behind the
# ``useorlose holidays --action generate/import-ics`` commands). That module
# is not part of the pinned bridge subset and needs the third-party
# ``icalendar`` package, so this adapter reproduces the same download path
# with the same shared plumbing the CLI uses (``validation.sanitize_url``
# and ``network.read_bounded``) and writes the identical cache payload the
# CLI writes. Parity is verified against ``holidays._parse_ics`` over the
# live OPM feed (see android/qa/reports/I102.md).
#
# I116 narrows the download to the CURRENT leave year only: the stored
# leave year whose inclusive bounds contain the request's ``today`` date
# (the same rule the shared read API uses in ``read_api._find_year``).
# Holidays are staged for that leave year alone, one cache file per
# calendar year its bounds cover.


def _current_holiday_years(files: dict[str, dict], today: date) -> tuple[int, list[int]]:
    """The current leave year and the calendar years its bounds cover.

    The current leave year is the stored leave year whose inclusive bounds
    (``leave_year_start`` <= ``today`` <= ``leave_year_end``) contain
    ``today``, scanning stored years in name order exactly like
    ``read_api._find_year``. Only that leave year's calendar years are
    returned (ascending); other stored years are ignored (I116).
    """
    for name in sorted(files):
        if not _LEAVE_YEAR_PATH.match(name):
            continue
        ledger = files[name]
        try:
            start = date.fromisoformat(str(ledger.get("leave_year_start", "")))
            end = date.fromisoformat(str(ledger.get("leave_year_end", "")))
        except (TypeError, ValueError):
            continue
        if start <= today <= end:
            return int(_LEAVE_YEAR_PATH.match(name).group(1)), sorted(range(start.year, end.year + 1))
    raise AccountingError(
        "NO_CURRENT_LEAVE_YEAR",
        "No leave year covers today. Set up the current leave year before downloading holidays.",
    )


def _holiday_ics_url(files: dict[str, dict]) -> str:
    """The configured OPM feed URL, falling back to the known default when
    the optional override is absent or invalid (the CLI does the same)."""
    config = files.get("config.json")
    if isinstance(config, dict):
        holiday_settings = config.get("holidays")
        if isinstance(holiday_settings, dict):
            override = holiday_settings.get("ics_url")
            if isinstance(override, str):
                try:
                    return sanitize_url(override)
                except ValueError:
                    pass
    return DEFAULT_OPM_ICS_URL


def _download_opm_ics(url: str) -> bytes:
    """Download the OPM iCalendar feed through the shared bounded path."""
    url = sanitize_url(url)
    try:
        with urllib.request.urlopen(url, timeout=30) as response:
            return read_bounded(response, HOLIDAY_ICS_MAX_BYTES)
    except urllib.error.URLError as exc:
        raise RuntimeError(f"Failed to download ICS from {url}: {exc}") from exc


def _unfold_ics(text: str) -> list[str]:
    """RFC 5545 line unfolding (CRLF or LF endings, one leading space)."""
    unfolded: list[str] = []
    for line in text.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        if line.startswith((" ", "\t")) and unfolded:
            unfolded[-1] += line[1:]
        else:
            unfolded.append(line)
    return [line for line in unfolded if line]


def _unescape_ics_text(value: str) -> str:
    """Undo RFC 5545 TEXT escapes (\\, \\;, \\\\ and \\n newlines)."""
    out: list[str] = []
    index = 0
    while index < len(value):
        char = value[index]
        if char == "\\" and index + 1 < len(value):
            following = value[index + 1]
            if following in ("n", "N"):
                out.append("\n")
            else:
                out.append(following)
            index += 2
        else:
            out.append(char)
            index += 1
    return "".join(out)


def _parse_opm_ics(ics_bytes: bytes) -> dict[int, list[dict]]:
    """VEVENT rows keyed by observed calendar year, in feed order.

    Rows carry exactly the fields ``useorlose.holidays._parse_ics_payload``
    produces for the same feed.
    """
    events: dict[int, list[dict]] = {}
    current: dict | None = None
    for name, value in _split_ics_lines(_unfold_ics(ics_bytes.decode("utf-8", errors="replace"))):
        if name == "BEGIN" and value == "VEVENT":
            current = {"dtstart": None, "summary": None, "description": None}
        elif name == "END" and value == "VEVENT" and current is not None:
            _append_vevent(events, current)
            current = None
        elif current is not None:
            if name == "DTSTART":
                current["dtstart"] = _unescape_ics_text(value)
            elif name == "SUMMARY":
                current["summary"] = _unescape_ics_text(value)
            elif name == "DESCRIPTION":
                current["description"] = _unescape_ics_text(value)
    return events


def _split_ics_lines(lines: list[str]):
    for line in lines:
        name, separator, value = line.partition(":")
        if not separator:
            continue
        if ";" in name:
            name = name.split(";", 1)[0]
        yield name, value


def _append_vevent(events: dict[int, list[dict]], event: dict) -> None:
    """Validate one VEVENT and file it under its observed calendar year."""
    if event["dtstart"] is None or event["summary"] is None:
        return
    try:
        raw = event["dtstart"]
        if "T" in raw:
            observed = datetime.strptime(raw, "%Y%m%dT%H%M%S").date().isoformat()
        else:
            observed = f"{raw[0:4]}-{raw[4:6]}-{raw[6:8]}"
        year = int(observed.split("-", 1)[0])
    except (ValueError, IndexError):
        return
    events.setdefault(year, []).append(
        {
            "name": event["summary"],
            "description": event["description"],
            "actual_date": observed,
            "observed_date": observed,
            "display_date": observed,
            "code": "H",
            "short_name": None,
            "source": "opm_ics",
            "manual_override": False,
        }
    )


def _download_holidays(body: dict) -> tuple[dict, dict]:
    """Download the official federal holidays from OPM and stage one cache
    file per calendar year the CURRENT leave year covers (I116; I102)."""
    files = _parse_files(body)
    if not any(_LEAVE_YEAR_PATH.match(name) for name in files):
        raise AccountingError("NO_LEAVE_YEARS", "Set up a leave year before downloading holidays.")
    raw_today = body.get("today")
    try:
        today = date.fromisoformat(raw_today)
        if today.isoformat() != raw_today:
            raise ValueError
    except (TypeError, ValueError) as exc:
        raise AccountingError("INVALID_REQUEST", "today must be a local YYYY-MM-DD date.") from exc
    leave_year, years = _current_holiday_years(files, today)
    ics_url = _holiday_ics_url(files)
    try:
        raw = _download_opm_ics(ics_url)
    except (RuntimeError, ValueError, OSError) as exc:
        raise AccountingError("HOLIDAY_DOWNLOAD_FAILED", str(exc)) from exc
    try:
        events = _parse_opm_ics(raw)
    except ValueError as exc:
        raise AccountingError("INVALID_HOLIDAY_CALENDAR", f"Invalid holiday calendar data: {exc}") from exc
    generated_at = datetime.now().isoformat()
    writes: dict[str, str] = {}
    counts: dict[str, int] = {}
    for year in years:
        rows = events.get(year, [])
        if not rows:
            raise AccountingError("NO_HOLIDAYS", f"No holidays found for {year} in the OPM ICS feed.")
        writes[f"holiday_cache/federal_holidays_{year}.json"] = dump_store_json(
            {
                "schema_version": 1,
                "year": year,
                "source": "opm_ics",
                "generated_at": generated_at,
                "holidays": rows,
            }
        )
        counts[str(year)] = len(rows)
    preview = {
        "kind": "download_holidays",
        "leave_year": leave_year,
        "years": years,
        "counts": counts,
        "source": "opm_ics",
    }
    return writes, preview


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
    "download_holidays": _download_holidays,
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
