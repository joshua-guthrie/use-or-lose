"""The OPM leave-year fact sheet: fetch and parse the published calendar.

Reuses the same bounded network machinery the CLI and desktop apps use for
the OPM holiday feed (``validation.sanitize_url`` and
``network.read_bounded``) so every application shares one download path.

The high-level lookup fails silently: any network or parsing problem
returns ``None``, and callers keep their locally computed defaults without
telling the user an attempt was made.
"""

from __future__ import annotations

import re
import urllib.error
import urllib.request
from datetime import date, datetime

from .network import read_bounded
from .validation import sanitize_url

DEFAULT_LEAVE_YEAR_URL = (
    "https://www.opm.gov/policy-data-oversight/pay-leave/leave-administration/"
    "fact-sheets/leave-year-beginning-and-ending-dates"
)

LEAVE_YEAR_MAX_BYTES = 2 * 1024 * 1024

_YEAR_CELL_RE = re.compile(r'scope="row"[^>]*>(?:(?:<a[^>]*>.*?</a>)\s*)?\*?\s*(\d{4})')
_DATE_RE = re.compile(r"<p>([A-Za-z]+ \d{1,2}, \d{4})</p>")


def download_leave_year_html(url: str = DEFAULT_LEAVE_YEAR_URL, timeout: float = 30) -> bytes:
    """Download the fact sheet, translating URL errors for CLI callers."""
    # Network permission must never authorize urllib's local-file handlers.
    url = sanitize_url(url)
    try:
        with urllib.request.urlopen(url, timeout=timeout) as response:
            return read_bounded(response, LEAVE_YEAR_MAX_BYTES)
    except urllib.error.URLError as exc:
        raise RuntimeError(f"Failed to download the OPM leave-year fact sheet: {exc}") from exc


def parse_opm_date(text: str) -> date | None:
    """``January 11, 2026`` -> date, or None for any other text."""
    try:
        return datetime.strptime(text.strip(), "%B %d, %Y").date()
    except ValueError:
        return None


def parse_leave_year_start(html: str, year: int) -> date | None:
    """Return the published beginning date for ``year`` from the fact sheet HTML.

    The table body holds rows like
    ``<th scope="row">2026</th><td><p>January 11, 2026</p></td>...``; the
    2023 row carries a footnote anchor before the year. Anything unexpected
    returns ``None``.
    """
    start = html.find("<tbody")
    end = html.find("</tbody>", start)
    if start == -1 or end == -1:
        return None
    for row in html[start:end].split("<tr"):
        year_match = _YEAR_CELL_RE.search(row)
        if year_match is None or int(year_match.group(1)) != year:
            continue
        # The beginning date is the first <p> in the first <td>; the ending
        # date lives in the second <td> and must never be returned here.
        first_cell = row.split("<td", 1)
        if len(first_cell) != 2:
            return None
        cell = "<td" + first_cell[1]
        next_cell = cell.find("<td", 4)
        if next_cell != -1:
            cell = cell[:next_cell]
        date_match = _DATE_RE.search(cell)
        if date_match is None:
            return None
        return parse_opm_date(date_match.group(1))
    return None


def fetch_leave_year_start(year: int, url: str = DEFAULT_LEAVE_YEAR_URL) -> date | None:
    """Fetch OPM's published leave-year beginning date, failing silently."""
    try:
        html = download_leave_year_html(url).decode("utf-8", errors="replace")
        return parse_leave_year_start(html, year)
    except Exception:
        return None
