"""Unified calendar rendering: PNG by default, PDF on request (issue #16).

One entry point, one typed data path. ``render_calendar`` renders the shared
calendar picture — the month report at the ``month-1920`` profile — by
default, and the US Letter landscape calendar page when ``format="pdf"`` is
requested. Both artifacts come from the same report data, so the picture and
the printable page always agree. The desktop GUI, the CLI and the Android
bridge all call this one function; the phone never re-renders the calendar
itself.
"""

from __future__ import annotations

_VALID_FORMATS = ("png", "pdf")


def render_calendar(
    files,
    year: int,
    month: int,
    *,
    local_date: str,
    first_weekday: int = 6,
    calendar_year: int | None = None,
    format: str = "png",
) -> bytes:
    """Render one calendar month to a byte-reproducible artifact.

    ``format`` selects the artifact and defaults to ``"png"``. ``"pdf"``
    produces the US Letter landscape calendar page (the same bytes the
    desktop Calendar's Save/Print write); ``"png"`` produces the shared
    calendar picture.

    ``year`` is the leave year (which ledger's balances feed the report);
    ``calendar_year`` is the displayed calendar year when it differs from
    the leave year — the trailing January of a cross-calendar-year leave
    year belongs to the *next* calendar year even though the leave year
    number is the previous one. When omitted, the displayed year falls back
    to ``year``.
    """
    if format == "png":
        return render_calendar_png(
            files,
            year,
            month,
            local_date=local_date,
            first_weekday=first_weekday,
            calendar_year=calendar_year,
        )
    if format == "pdf":
        from .calendar_pdf import render_calendar_pdf

        return render_calendar_pdf(
            files,
            year,
            month,
            local_date=local_date,
            first_weekday=first_weekday,
            calendar_year=calendar_year,
        )
    raise ValueError(f"Unsupported calendar format {format!r}; expected one of {_VALID_FORMATS!r}.")


def render_calendar_png(
    files,
    year: int,
    month: int,
    *,
    local_date: str,
    first_weekday: int = 6,
    calendar_year: int | None = None,
) -> bytes:
    """Render the shared calendar picture: the month report at ``month-1920``."""
    from ..report_data import ReportRequest, build_report, result_payload
    from . import render_png

    result = build_report(
        files,
        ReportRequest(
            family="month",
            year=year,
            month=month,
            calendar_year=calendar_year,
            cutoff=local_date,
            first_weekday=first_weekday,
            profile="month-1920",
        ),
        local_date=local_date,
    )
    return render_png(result_payload(result, profile="month-1920"))


def calendar_pdf_file_name(local_date: str) -> str:
    """The standard dated Calendar PDF name (issue #16).

    ``[YYYY-MM-DD] Use or Lose Monthly Leave Calendar.pdf`` where
    ``YYYY-MM-DD`` is the generation date — the same local date that renders
    the artifact. Used by the CLI default output name and, through the
    Android bridge, the Calendar Share attachment name.
    """
    import re

    match = re.match(r"(\d{4}-\d{2}-\d{2})", str(local_date))
    if match is None:
        raise ValueError(f"local_date must be an ISO date; got {local_date!r}.")
    return f"[{match.group(1)}] Use or Lose Monthly Leave Calendar.pdf"
