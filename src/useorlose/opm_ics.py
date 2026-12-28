"""Stdlib-only parser for the OPM federal-holiday iCalendar feed.

Both OPM download paths parse the feed with :func:`parse_opm_holidays`: the
desktop ``holidays generate`` command (``useorlose.holidays``) and the
Android maintenance bridge (``download_holidays``). This is the canonical
parser for that feed, not a generic iCalendar reader: it does no recurrence
expansion. It applies the shared text policy to decoded holiday titles,
but not to descriptions.

Each row carries the nine desktop cache fields: ``name``, ``description``,
the three identical date fields ``actual_date`` / ``observed_date`` /
``display_date`` (the observed local calendar date — no timezone
conversion), ``code="H"``, ``short_name=None``, ``source="opm_ics"`` and
``manual_override=False``. Rows are keyed by observed calendar year and
keep feed order within each year. An event without a SUMMARY keeps the
desktop's empty name; an event without a DESCRIPTION keeps ``None``.

A structural problem (no usable calendar envelope, an unbalanced
component), a missing/malformed event date or an invalid title raises
``ValueError("Invalid holiday calendar data")`` without echoing input
text. A well-formed calendar that simply has no events for a given year
is not an error: that year has no key, and the callers decide what a
missing required year means.
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from datetime import datetime

from .validation import sanitize_text


class _InvalidCalendar(Exception):
    """Internal sentinel for unusable calendar data."""


# ASCII-only decimal digits: unlike ``\d``, ``[0-9]`` never matches
# Unicode digits (full-width, Arabic-Indic, …) or whitespace lookalikes.
_DATE_RE = re.compile(r"[0-9]{8}")
_DATE_TIME_RE = re.compile(r"[0-9]{8}T[0-9]{6}Z?")


def _unfold_ics(text: str) -> list[str]:
    """RFC 5545 line unfolding (CRLF or LF endings, one leading space/tab)."""
    unfolded: list[str] = []
    for line in text.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        if line.startswith((" ", "\t")) and unfolded:
            unfolded[-1] += line[1:]
        else:
            unfolded.append(line)
    return [line for line in unfolded if line]


def _unescape_ics_text(value: str) -> str:
    """Undo RFC 5545 TEXT escapes (``\\n``, ``\\,``, ``\\;``, ``\\\\``)."""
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


def _split_ics_lines(lines: list[str]) -> Iterator[tuple[str, str]]:
    """Yield (name, value) pairs, dropping property parameters.

    The value delimiter is the first ``:`` outside a double-quoted
    parameter value, and the parameter list ends at the first ``;``
    outside quotes (RFC 5545 quoted param-values may contain colons and
    semicolons). Names keep their original case; callers compare them
    case-insensitively, matching the desktop parser.
    """
    for line in lines:
        name_end: int | None = None
        value_start: int | None = None
        quoted = False
        for index, char in enumerate(line):
            if char == '"':
                quoted = not quoted
            elif char == ":" and not quoted:
                value_start = index
                break
            elif char == ";" and not quoted and name_end is None:
                name_end = index
        if value_start is None:
            continue
        name = line[: name_end if name_end is not None else value_start]
        if not name:
            continue
        yield name, line[value_start + 1 :]


def _observed_date(raw: str) -> str:
    """Validate one DTSTART value and return its local calendar date.

    The value must match exactly one ASCII-only form — a bare date
    (``YYYYMMDD``), a floating date-time (``YYYYMMDDTHHMMSS``) or the
    same with a trailing ``Z`` (``TZID`` date-times keep the written
    wall-clock date). The whole-value pattern rejects embedded
    whitespace, Unicode digits and other lookalikes before ``strptime``
    validates the real Gregorian date/time, so short fields, February 30
    and forms like ``202601 1`` or ``２０２６0101`` all fail.
    """
    if _DATE_TIME_RE.fullmatch(raw):
        text = raw[:-1] if raw.endswith("Z") else raw
        try:
            return datetime.strptime(text, "%Y%m%dT%H%M%S").date().isoformat()
        except ValueError as exc:
            raise _InvalidCalendar from exc
    if not _DATE_RE.fullmatch(raw):
        raise _InvalidCalendar
    try:
        return datetime.strptime(raw, "%Y%m%d").date().isoformat()
    except ValueError as exc:
        raise _InvalidCalendar from exc


def _append_vevent(events: dict[int, list[dict[str, object]]], event: dict[str, str | None]) -> None:
    """Validate one VEVENT and file it under its observed calendar year."""
    if event["dtstart"] is None:
        raise _InvalidCalendar
    observed = _observed_date(event["dtstart"])
    year = int(observed.split("-", 1)[0])
    try:
        name = sanitize_text(event["summary"] or "", field_name="Holiday title")
    except ValueError:
        raise _InvalidCalendar from None
    events.setdefault(year, []).append(
        {
            "name": name,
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


def parse_opm_holidays(ics_bytes: bytes) -> dict[int, list[dict[str, object]]]:
    """Parse the OPM holiday feed into rows keyed by observed calendar year."""
    try:
        return _parse_opm_holidays(ics_bytes)
    except _InvalidCalendar:
        raise ValueError("Invalid holiday calendar data") from None


def _parse_opm_holidays(ics_bytes: bytes) -> dict[int, list[dict[str, object]]]:
    events: dict[int, list[dict[str, object]]] = {}
    components: list[str] = []
    saw_calendar = False
    current: dict[str, str | None] | None = None
    lines = _split_ics_lines(_unfold_ics(ics_bytes.decode("utf-8", errors="replace")))
    for name, value in lines:
        name = name.upper()
        if name == "BEGIN":
            value = value.upper()
            if value == "VCALENDAR":
                if components or saw_calendar:
                    raise _InvalidCalendar
                saw_calendar = True
            elif value == "VEVENT":
                if not saw_calendar or current is not None or components[-1:] != ["VCALENDAR"]:
                    raise _InvalidCalendar
                current = {"dtstart": None, "summary": None, "description": None}
            components.append(value)
            continue
        if name == "END":
            value = value.upper()
            if not components or components[-1] != value:
                raise _InvalidCalendar
            components.pop()
            if value == "VEVENT":
                if current is None:
                    raise _InvalidCalendar
                _append_vevent(events, current)
                current = None
            elif value == "VCALENDAR" and current is not None:
                raise _InvalidCalendar
            continue
        if current is not None and components[-1:] == ["VEVENT"]:
            if name == "DTSTART":
                # DTSTART is a date/time value, not TEXT: no escaping, and
                # a second occurrence must not mask a malformed first one.
                if current["dtstart"] is not None:
                    raise _InvalidCalendar
                current["dtstart"] = value
            elif name == "SUMMARY":
                current["summary"] = _unescape_ics_text(value)
            elif name == "DESCRIPTION":
                current["description"] = _unescape_ics_text(value)
    if components or current is not None or not saw_calendar:
        raise _InvalidCalendar
    return events
