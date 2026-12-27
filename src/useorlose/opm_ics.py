"""Stdlib-only parser for the OPM federal-holiday iCalendar feed.

Both OPM download paths parse the feed with :func:`parse_opm_holidays`: the
desktop ``holidays generate`` command (``useorlose.holidays``) and the
Android maintenance bridge (``download_holidays``). This is the canonical
parser for that feed, not a generic iCalendar reader: it does no recurrence
expansion and applies no sanitization policy (those stay with the
``holidays`` package and the generic file importer).

Each row carries the nine desktop cache fields: ``name``, ``description``,
the three identical date fields ``actual_date`` / ``observed_date`` /
``display_date`` (the observed local calendar date — no timezone
conversion), ``code="H"``, ``short_name=None``, ``source="opm_ics"`` and
``manual_override=False``. Rows are keyed by observed calendar year and
keep feed order within each year. An event without a SUMMARY keeps the
desktop's empty name; an event without a DESCRIPTION keeps ``None``.

A structural problem (no usable calendar envelope, an unbalanced
component) or a missing/malformed event date raises
``ValueError("Invalid holiday calendar data")`` without echoing input
text. A well-formed calendar that simply has no events for a given year
is not an error: that year has no key, and the callers decide what a
missing required year means.
"""

from __future__ import annotations

from collections.abc import Iterator
from datetime import datetime


class _InvalidCalendar(Exception):
    """Internal sentinel: the calendar is unusable or an event date is bad."""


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
    """Yield (name, value) pairs, dropping property parameters."""
    for line in lines:
        name, separator, value = line.partition(":")
        if not separator:
            continue
        if ";" in name:
            name = name.split(";", 1)[0]
        yield name, value


def _observed_date(raw: str) -> str:
    """Validate one DTSTART value and return its local calendar date.

    Accepts a bare date, a floating date-time and a UTC (``Z``) date-time;
    ``TZID`` date-times keep the written wall-clock date. ``datetime``
    parsing rejects impossible dates such as February 30.
    """
    text = raw[:-1] if raw.endswith("Z") else raw
    try:
        if "T" in text:
            parsed = datetime.strptime(text, "%Y%m%dT%H%M%S")
        else:
            parsed = datetime.strptime(text, "%Y%m%d")
    except ValueError as exc:
        raise _InvalidCalendar from exc
    return parsed.date().isoformat()


def _append_vevent(events: dict[int, list[dict[str, object]]], event: dict[str, str | None]) -> None:
    """Validate one VEVENT and file it under its observed calendar year."""
    if event["dtstart"] is None:
        raise _InvalidCalendar
    observed = _observed_date(event["dtstart"])
    year = int(observed.split("-", 1)[0])
    events.setdefault(year, []).append(
        {
            "name": event["summary"] if event["summary"] is not None else "",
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
        if name == "BEGIN":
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
                current["dtstart"] = _unescape_ics_text(value)
            elif name == "SUMMARY":
                current["summary"] = _unescape_ics_text(value)
            elif name == "DESCRIPTION":
                current["description"] = _unescape_ics_text(value)
    if components or current is not None or not saw_calendar:
        raise _InvalidCalendar
    return events
