"""Debug-only bridge adapter over the versioned read facade."""

from __future__ import annotations

import json
import sys

from useorlose.read_api import ReadApiError, read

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


def call(payload: str) -> str:
    """Run one read operation against parsed store files and return JSON."""
    try:
        body = json.loads(payload)
    except (TypeError, ValueError):
        return _error("INVALID_REQUEST", "request", "request must be a UTF-8 JSON string.")
    if not isinstance(body, dict):
        return _error("INVALID_REQUEST", "request", "request must decode to a JSON object.")
    if body.get("schema_version") != SCHEMA_VERSION:
        return _error("INVALID_REQUEST", "schema_version", "Unsupported schema_version.")

    nested = body.get("request")
    operation = body.get("operation") or (nested.get("operation") if isinstance(nested, dict) else None) or "read"
    if operation == "report_result":
        return _report_result(body)
    if operation == "render_artifact":
        return _render_artifact(body)

    local_date = body.get("local_date")
    raw_files = body.get("files")
    request = body.get("request")
    if not isinstance(local_date, str):
        return _error("INVALID_REQUEST", "local_date", "local_date must be an ISO date string.")
    if not isinstance(raw_files, dict):
        return _error("INVALID_REQUEST", "files", "files must be an object of JSON strings.")
    if not isinstance(request, dict):
        return _error("INVALID_REQUEST", "request", "request must be an object.")

    files = {}
    for name, text in raw_files.items():
        if not isinstance(name, str):
            return _error("INVALID_REQUEST", "files", "File names must be strings.")
        try:
            files[name] = json.loads(text)
        except (TypeError, ValueError):
            return _error("INVALID_REQUEST", "files", f"{name} must be a UTF-8 JSON string.")

    # Every calculation-bearing Android read runs under the six-tier
    # final-period credit; the override is operation-local and reset in
    # finally, so the raw backup payload and the desktop policy stay
    # untouched (I277). The explicitly requested year gates the
    # fingerprint-sensitive copy correction; balance substitution applies to
    # every scoped calculation.
    from useorlose.ledger import android_final_period_credit_scope

    with android_final_period_credit_scope(target_year=_correction_target(files, request, local_date)):
        try:
            return json.dumps(read(files, request, local_date=local_date), sort_keys=True)
        except ReadApiError as exc:
            return _error(exc.code, exc.field, str(exc))


def _correction_target(files: dict, request: dict, local_date: str) -> int | None:
    """The explicitly requested leave year, or None when it cannot be named."""
    if not isinstance(request, dict):
        return None
    year = request.get("year")
    if isinstance(year, bool):
        return None
    if isinstance(year, int):
        return year
    try:
        from datetime import date as _date

        from useorlose.read_api import _find_year

        return _find_year(files, _date.fromisoformat(local_date))
    except (ReadApiError, TypeError, ValueError):
        return None


def _parse_files(raw_files: object, *, error_field: str = "files") -> dict | None:
    """Parse the standard ``{name: json string}`` store envelope (objects are
    accepted as-is). Returns the parsed dict or None with an error emitted."""
    if not isinstance(raw_files, dict):
        return None
    files = {}
    for name, text in raw_files.items():
        if not isinstance(name, str):
            return None
        if isinstance(text, str):
            try:
                files[name] = json.loads(text)
            except (TypeError, ValueError):
                return None
        else:
            files[name] = text
    return files


def _report_result(body: dict) -> str:
    """One typed report result per family (Row 8, 8B bridge seam)."""
    from useorlose.report_data import ReportRequest, build_report, result_payload

    local_date = body.get("local_date")
    if not isinstance(local_date, str):
        return _error("INVALID_REQUEST", "local_date", "local_date must be an ISO date string.")
    files = _parse_files(body.get("files"))
    if files is None:
        return _error("INVALID_REQUEST", "files", "files must be an object of JSON strings.")
    request = body.get("request")
    if request is None:
        request = body
    if not isinstance(request, dict):
        return _error("INVALID_REQUEST", "request", "request must be an object.")
    family = request.get("family")
    if family not in ("balance", "comparison", "month", "seasonality", "heatmap", "cumulative", "pay_period"):
        return _error("UNKNOWN_FAMILY", "family", f"Unknown report family: {family!r}.")
    categories = request.get("categories")
    if categories is not None and not isinstance(categories, list):
        return _error("INVALID_REQUEST", "categories", "categories must be a list of category keys.")
    report_request = ReportRequest(
        family=family,
        year=request.get("year"),
        month=request.get("month"),
        cutoff=request.get("cutoff") or local_date,
        category=request.get("category"),
        categories=tuple(categories) if categories else None,
        grouping=request.get("grouping"),
        activity=request.get("activity"),
        filter_key=request.get("filter_key"),
        view=request.get("view"),
        first_weekday=request.get("first_weekday", 6),
        profile=request.get("profile") or "balance-1610",
    )
    from useorlose.ledger import android_final_period_credit_scope

    try:
        with android_final_period_credit_scope(target_year=_correction_target(files, request, local_date)):
            result = build_report(files, report_request, local_date=local_date)
    except ReadApiError as exc:
        return _error(exc.code, exc.field, str(exc))
    envelope = result_payload(result, profile=report_request.profile)
    envelope["request"] = request
    return json.dumps(
        {"schema_version": SCHEMA_VERSION, "ok": True, "result": envelope},
        sort_keys=True,
    )


def _render_artifact(body: dict) -> str:
    """Render one PNG, calendar PDF or combined PNG+regions artifact to bytes
    (Row 8, 8C bridge seam)."""
    import base64
    import hashlib

    from useorlose.render import (
        calendar_pdf_file_name,
        render_calendar_pdf,
        render_pay_period_pdf,
        render_png,
        render_png_hit_regions,
        render_png_with_hit_regions,
    )

    request = body.get("request")
    if request is None:
        request = body
    if not isinstance(request, dict):
        return _error("INVALID_REQUEST", "request", "request must be an object.")
    fmt = request.get("format")
    if fmt == "png":
        payload = request.get("payload")
        if not isinstance(payload, dict):
            return _error("INVALID_REQUEST", "payload", "payload must be the result_payload object.")
        try:
            data = render_png(payload)
        except (KeyError, TypeError, ValueError) as exc:
            return _error("INVALID_REQUEST", "payload", f"render failed: {exc!r}")
    elif fmt == "png_hit_regions":
        payload = request.get("payload")
        if not isinstance(payload, dict):
            return _error("INVALID_REQUEST", "payload", "payload must be the result_payload object.")
        try:
            regions = render_png_hit_regions(payload)
        except (KeyError, TypeError, ValueError) as exc:
            return _error("INVALID_REQUEST", "payload", f"render failed: {exc!r}")
        return json.dumps(
            {
                "schema_version": SCHEMA_VERSION,
                "ok": True,
                "result": {"regions": regions},
            },
            sort_keys=True,
        )
    elif fmt == "png_with_hit_regions":
        payload = request.get("payload")
        if not isinstance(payload, dict):
            return _error("INVALID_REQUEST", "payload", "payload must be the result_payload object.")
        try:
            data, regions = render_png_with_hit_regions(payload)
        except (KeyError, TypeError, ValueError) as exc:
            return _error("INVALID_REQUEST", "payload", f"render failed: {exc!r}")
        return json.dumps(
            {
                "schema_version": SCHEMA_VERSION,
                "ok": True,
                "result": {
                    "bytes": base64.b64encode(data).decode("ascii"),
                    "sha256": hashlib.sha256(data).hexdigest(),
                    "size": len(data),
                    # The ordered regions of the exact draw that produced the
                    # bytes above; a legitimate empty result keeps the key.
                    "regions": regions,
                },
            },
            sort_keys=True,
        )
    elif fmt == "pdf":
        files = _parse_files(request.get("files"))
        if files is None:
            return _error("INVALID_REQUEST", "files", "files must be an object of JSON strings.")
        local_date = request.get("local_date") or body.get("local_date")
        if not isinstance(local_date, str):
            return _error("INVALID_REQUEST", "local_date", "local_date must be an ISO date string.")
        from useorlose.ledger import android_final_period_credit_scope

        try:
            with android_final_period_credit_scope(target_year=_correction_target(files, request, local_date)):
                data = render_calendar_pdf(
                    files,
                    int(request["year"]),
                    int(request["month"]),
                    local_date=local_date,
                    first_weekday=int(request.get("first_weekday", 6)),
                    profile=str(request.get("profile", "calendar-usletter")),
                    calendar_year=request.get("calendar_year") if isinstance(request.get("calendar_year"), int) else None,
                )
                name = calendar_pdf_file_name(local_date)
        except ReadApiError as exc:
            return _error(exc.code, exc.field, str(exc))
        except (KeyError, TypeError, ValueError) as exc:
            return _error("INVALID_REQUEST", "request", f"render failed: {exc!r}")
        return json.dumps(
            {
                "schema_version": SCHEMA_VERSION,
                "ok": True,
                "result": {
                    "bytes": base64.b64encode(data).decode("ascii"),
                    "sha256": hashlib.sha256(data).hexdigest(),
                    "size": len(data),
                    "name": name,
                },
            },
            sort_keys=True,
        )
    elif fmt == "pay_period_pdf":
        payload = request.get("payload")
        if not isinstance(payload, dict):
            return _error("INVALID_REQUEST", "payload", "payload must be the result_payload object.")
        try:
            data = render_pay_period_pdf(payload)
        except (KeyError, TypeError, ValueError) as exc:
            return _error("INVALID_REQUEST", "payload", f"render failed: {exc!r}")
    else:
        return _error("INVALID_REQUEST", "format", f"Unknown artifact format: {fmt!r}.")
    return json.dumps(
        {
            "schema_version": SCHEMA_VERSION,
            "ok": True,
            "result": {
                "bytes": base64.b64encode(data).decode("ascii"),
                "sha256": hashlib.sha256(data).hexdigest(),
                "size": len(data),
            },
        },
        sort_keys=True,
    )


def category_labels() -> str:
    """Issue #135: the frozen short-code/full-name table that labels the
    Calendar day-tile lines (``report_labels.CATEGORY_LABELS``). The
    Abbreviations Key screen renders this same table so its day-tile codes
    can never drift from the tiles. Requires no store files, like
    ``validate``."""
    from useorlose.report_labels import CATEGORY_LABELS

    return json.dumps(
        {
            "schema_version": SCHEMA_VERSION,
            "ok": True,
            "result": {
                "categories": [
                    {"key": key, "short": short, "full": full}
                    for key, (short, full) in CATEGORY_LABELS.items()
                ],
            },
        },
        sort_keys=True,
    )


def validate(payload: str) -> str:
    """The read-only Data check (T-DATA-VALIDATE-01): shared validation."""
    try:
        body = json.loads(payload)
    except (TypeError, ValueError):
        return _error("INVALID_REQUEST", "request", "request must be a UTF-8 JSON string.")
    if not isinstance(body, dict):
        return _error("INVALID_REQUEST", "request", "request must decode to a JSON object.")
    raw_files = body.get("files")
    if not isinstance(raw_files, dict):
        return _error("INVALID_REQUEST", "files", "files must be an object of JSON strings.")
    from useorlose.ledger import validate_leave_year

    results = []
    for name, text in sorted(raw_files.items()):
        if not name.startswith("leave_years/") or not name.endswith(".json"):
            continue
        year = int(name.split("/")[1][:-5])
        ledger = json.loads(text)
        issues = validate_leave_year(ledger)
        if not issues and (
            any(row.get("category") in {"ppl", "fmla"} for row in ledger.get("transactions", []))
            or any(ledger.get("starting_balances", {}).get(category) for category in ("ppl", "fmla"))
        ):
            from useorlose.cross_year import resolve_snapshot_from
            from useorlose.parental import validate_parental_state

            try:
                files = {}
                for file_name, file_text in raw_files.items():
                    files[file_name] = json.loads(file_text)
                snapshot = resolve_snapshot_from(
                    lambda requested: _load_year_from(files, requested), year, files.get("config.json") or {}
                )
                validate_parental_state(snapshot, snapshot.get("config") or {})
            except (ValueError, KeyError, TypeError) as exc:
                issues.append({"type": "parental", "path": "transactions", "message": str(exc)})
        results.append(
            {
                "year": year,
                "ok": not issues,
                "issues": [
                    {
                        "code": issue.get("type", "validation"),
                        "path": str(issue.get("path", "")),
                        "message": str(issue.get("message", "")),
                    }
                    for issue in issues
                ],
            }
        )
    return json.dumps(
        {"schema_version": SCHEMA_VERSION, "ok": True, "result": {"years": results}},
        sort_keys=True,
    )


def _load_year_from(files: dict, year: int) -> dict:
    from useorlose.read_api import ReadApiError

    ledger = files.get(f"leave_years/{year}.json")
    if not isinstance(ledger, dict):
        raise ReadApiError("LEAVE_YEAR_NOT_FOUND", "leave_year", f"Leave year file not found: {year}.")
    return ledger


def loaded_modules() -> str:
    """Return the sorted top-level names currently present in sys.modules."""
    names = {name.split(".")[0] for name in sys.modules if name}
    return json.dumps(sorted(names), sort_keys=True)
