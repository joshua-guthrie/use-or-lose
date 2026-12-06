"""Shared-core coverage for the OPM leave-year fact-sheet lookup."""

import io
from datetime import date

import pytest

from useorlose import opm_leave_year

SAMPLE_TABLE = """\
<table class="DataTable">
<thead><tr><th scope="col">Leave Year</th><th scope="col">Beginning</th></tr></thead>
<tbody>
<tr style="height: 17px;">
<th scope="row" style="width: 95px; height: 17px;">2030</th>
<td style="width: 204px; height: 17px;">
<p>January 06, 2030</p>
</td>
<td style="width: 179px; height: 17px;">
<p>January 04, 2031</p>
</td>
</tr>
<tr style="height: 17px;">
<th scope="row" style="width: 95px; height: 17px;">2026</th>
<td style="width: 204px; height: 17px;">
<p>January 11, 2026</p>
</td>
<td style="width: 179px; height: 17px;">
<p>January 09, 2027</p>
</td>
</tr>
<tr style="height: 17px;">
<th scope="row" style="width: 95px; height: 17px;"><a class="Footnote" href="#Footnote1">*</a>2023</th>
<td style="width: 204px; height: 17px;">
<p>January 01, 2023</p>
</td>
<td style="width: 179px; height: 17px;">
<p>January 13, 2024</p>
</td>
</tr>
</tbody>
</table>
"""


class BudgetResponse(io.BytesIO):
    def __init__(self, body, limit):
        super().__init__(body)
        self.limit = limit

    def read(self, size=-1):
        assert 0 <= size <= self.limit + 1, "Network read must have a byte budget"
        return super().read(size)


def test_parse_leave_year_start_reads_the_published_table():
    assert opm_leave_year.parse_leave_year_start(SAMPLE_TABLE, 2026) == date(2026, 1, 11)
    assert opm_leave_year.parse_leave_year_start(SAMPLE_TABLE, 2030) == date(2030, 1, 6)


def test_parse_leave_year_start_handles_the_footnote_row():
    assert opm_leave_year.parse_leave_year_start(SAMPLE_TABLE, 2023) == date(2023, 1, 1)


def test_parse_leave_year_start_returns_none_for_missing_or_malformed_rows():
    assert opm_leave_year.parse_leave_year_start(SAMPLE_TABLE, 1999) is None
    assert opm_leave_year.parse_leave_year_start("", 2026) is None
    assert opm_leave_year.parse_leave_year_start("<html>nothing</html>", 2026) is None
    malformed = SAMPLE_TABLE.replace("January 11, 2026", "not a date")
    assert opm_leave_year.parse_leave_year_start(malformed, 2026) is None


def test_parse_opm_date():
    assert opm_leave_year.parse_opm_date("January 07, 2029") == date(2029, 1, 7)
    assert opm_leave_year.parse_opm_date("January 11, 2026") == date(2026, 1, 11)
    assert opm_leave_year.parse_opm_date("11/1/2026") is None
    assert opm_leave_year.parse_opm_date("") is None


@pytest.mark.parametrize("size", [31, 32, 33])
def test_fetch_leave_year_start_bounds_actual_bytes_and_closes_response(monkeypatch, size):
    monkeypatch.setattr(opm_leave_year, "LEAVE_YEAR_MAX_BYTES", 32, raising=False)
    response = BudgetResponse(b"x" * size, 32)
    monkeypatch.setattr(opm_leave_year.urllib.request, "urlopen", lambda *a, **k: response)
    # Oversized or unparsable bodies fail silently, never raise.
    assert opm_leave_year.fetch_leave_year_start(2026) is None
    assert response.closed


def test_fetch_leave_year_start_parses_a_served_page(monkeypatch):
    response = BudgetResponse(SAMPLE_TABLE.encode("utf-8"), 1_000_000)
    monkeypatch.setattr(opm_leave_year.urllib.request, "urlopen", lambda *a, **k: response)
    assert opm_leave_year.fetch_leave_year_start(2026) == date(2026, 1, 11)
    assert opm_leave_year.fetch_leave_year_start(2001) is None
    assert response.closed


def test_fetch_leave_year_start_fails_silently_on_network_errors(monkeypatch):
    import urllib.error

    def boom(*args, **kwargs):
        raise urllib.error.URLError("offline")

    monkeypatch.setattr(opm_leave_year.urllib.request, "urlopen", boom)
    assert opm_leave_year.fetch_leave_year_start(2026) is None


def test_download_leave_year_html_rejects_non_http_urls():
    with pytest.raises(ValueError, match="http"):
        opm_leave_year.download_leave_year_html("file:///etc/passwd")


def test_download_leave_year_html_translates_url_errors(monkeypatch):
    import urllib.error

    def boom(*args, **kwargs):
        raise urllib.error.URLError("offline")

    monkeypatch.setattr(opm_leave_year.urllib.request, "urlopen", boom)
    with pytest.raises(RuntimeError, match="Failed to download"):
        opm_leave_year.download_leave_year_html()
