import io
import json

import pytest
from typer.testing import CliRunner

from android_bridge_support import ROOT, bridge_call
from test_mcp_execution import call
from useorlose.cli import app
from useorlose.config import init_config
from useorlose.holidays import download_ics, generate_opm_holidays
from useorlose.mcp.catalog import discover
from useorlose.mcp.execution import Executor
from useorlose.mcp.policy import Policy

CALENDAR = b"BEGIN:VCALENDAR\r\nVERSION:2.0\r\nBEGIN:VEVENT\r\nDTSTART;VALUE=DATE:20260704\r\nSUMMARY:Holiday\r\nEND:VEVENT\r\nEND:VCALENDAR\r\n"

LIMIT = 5 * 1024 * 1024  # the shared 5,242,880-byte actual-byte cap


class _BoundedResponse:
    """A urlopen stand-in that streams actual bytes with a read budget.

    ``declared_length`` sets the response's Content-Length header claim; the
    streamed bytes are independent of it, so a lying or missing header never
    changes how many bytes the downloader accepts.
    """

    def __init__(self, payload: bytes, declared_length: int | None = None):
        self._data = payload
        self._pos = 0
        self.headers = {} if declared_length is None else {"Content-Length": str(declared_length)}

    def read(self, size: int = -1) -> bytes:
        if size is None or size < 0:
            size = len(self._data) - self._pos
        chunk = self._data[self._pos : self._pos + size]
        self._pos += len(chunk)
        return chunk

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return None


def _bridge_holiday_files(ics_url: str) -> dict[str, str]:
    fixture = ROOT / "android/qa/fixtures/calendar-2026"
    config = json.loads((fixture / "config.json").read_text(encoding="utf-8"))
    config["holidays"]["ics_url"] = ics_url
    return {
        "config.json": json.dumps(config),
        "leave_years/2026.json": (fixture / "leave_years/2026.json").read_text(encoding="utf-8"),
    }


@pytest.mark.parametrize(
    "url",
    [
        "file:///private.ics",
        "data:text/plain,secret",
        "ftp://example.com/a",
        "relative.ics",
        "http:///a",
        "https://:443/a",
        "https://example.com/\x00",
        "https://example.com/" + "x" * 2048,
    ],
)
def test_invalid_download_urls_never_open_a_resource(monkeypatch, url):
    opened = []

    def opener(*args, **kwargs):
        opened.append(args)
        return io.BytesIO(CALENDAR)

    monkeypatch.setattr("useorlose.holidays.urllib.request.urlopen", opener)
    with pytest.raises(ValueError):
        download_ics(url)
    assert opened == []


def test_valid_url_is_normalized_at_download_and_initialization(monkeypatch, tmp_path):
    opened = []

    def opener(url, **kwargs):
        opened.append(url)
        return io.BytesIO(CALENDAR)

    monkeypatch.setattr("useorlose.holidays.urllib.request.urlopen", opener)
    init_config(
        2026,
        "2026-01-11",
        6,
        {},
        data_dir=tmp_path,
        holiday_source="opm_ics",
        holiday_ics_url=" https://example.com/a.ics ",
    )
    assert opened == ["https://example.com/a.ics"]
    assert json.loads((tmp_path / "config.json").read_text())["holidays"]["ics_url"] == opened[0]


@pytest.mark.parametrize("json_output", [False, True])
@pytest.mark.parametrize(
    "body", [b"SYNTHETIC_PRIVATE_MARKER", CALENDAR.replace(b"DTSTART;VALUE=DATE:20260704\r\n", b"")]
)
def test_calendar_parse_errors_are_controlled_without_source_contents(monkeypatch, tmp_path, body, json_output):
    monkeypatch.setattr("useorlose.holidays.urllib.request.urlopen", lambda *a, **k: io.BytesIO(body))
    result = CliRunner().invoke(
        app,
        [
            "init",
            "--year",
            "2026",
            "--leave-year-start",
            "2026-01-11",
            "--holiday-source",
            "opm_ics",
            "--holiday-ics-url",
            "https://example.com/a",
            "--data-dir",
            str(tmp_path),
            *(["--json"] if json_output else []),
        ],
    )
    assert result.exit_code != 0
    assert "Invalid holiday calendar data" in result.output
    assert "SYNTHETIC_PRIVATE_MARKER" not in result.output
    assert not (tmp_path / "leave_years" / "2026.json").exists()


@pytest.mark.parametrize(
    "body", [b"SYNTHETIC_PRIVATE_MARKER", CALENDAR.replace(b"Holiday", b"SYNTHETIC_PRIVATE_MARKER")]
)
def test_restricted_mcp_network_permission_cannot_read_local_files(tmp_path, body):
    private = tmp_path / "private.ics"
    private.write_bytes(body)
    base = tmp_path / "store"
    executor = Executor(discover(), Policy(mode="unattended", data_dir=base, allow_network=True))
    result = call(
        executor,
        "init",
        {
            "year": 2026,
            "leave_year_start": "2026-01-11",
            "holiday_source": "opm_ics",
            "holiday_ics_url": private.as_uri(),
        },
    )
    assert not result["ok"]
    assert "SYNTHETIC_PRIVATE_MARKER" not in json.dumps(result)
    assert private.read_bytes() == body
    assert not (base / "leave_years" / "2026.json").exists()
    assert not (base / "holiday_cache" / "federal_holidays_2026.json").exists()


def test_invalid_unused_url_retains_offline_initialization(tmp_path):
    init_config(2026, "2026-01-11", 6, {}, data_dir=tmp_path, holiday_ics_url="file:///unused")
    assert (tmp_path / "leave_years" / "2026.json").exists()


def test_invalid_remote_calendar_helper_hides_parser_input(monkeypatch):
    monkeypatch.setattr(
        "useorlose.holidays.urllib.request.urlopen", lambda *a, **k: io.BytesIO(b"SYNTHETIC_PRIVATE_MARKER")
    )
    with pytest.raises(ValueError, match="^Invalid holiday calendar data$"):
        generate_opm_holidays(2026, "https://example.com/a.ics")


def test_bounded_read_accepts_exactly_the_limit_bytes(monkeypatch):
    # At exactly 5,242,880 actual bytes the budget is not exceeded: the
    # parser runs and rejects the non-calendar payload.
    monkeypatch.setattr("urllib.request.urlopen", lambda *a, **k: _BoundedResponse(b"x" * LIMIT, declared_length=LIMIT))
    with pytest.raises(ValueError, match="^Invalid holiday calendar data$"):
        generate_opm_holidays(2026, "https://example.com/a.ics")


@pytest.mark.parametrize("declared_length", [100, None], ids=["misleading-length", "missing-length"])
def test_bounded_read_rejects_anything_over_the_limit_before_parsing(monkeypatch, declared_length):
    # One byte over the cap fails in the downloader, never in the parser,
    # no matter what Content-Length claims (or fails to claim).
    def parser_spy(_ignored):
        raise AssertionError("the parser must never see over-limit bytes")

    monkeypatch.setattr("useorlose.holidays.parse_opm_holidays", parser_spy)
    monkeypatch.setattr(
        "urllib.request.urlopen",
        lambda *a, **k: _BoundedResponse(b"x" * (LIMIT + 1), declared_length=declared_length),
    )
    with pytest.raises(ValueError, match="5242880-byte limit"):
        generate_opm_holidays(2026, "https://example.com/a.ics")


def test_bridge_at_exactly_the_limit_reaches_the_parser(monkeypatch):
    monkeypatch.setattr("urllib.request.urlopen", lambda *a, **k: _BoundedResponse(b"x" * LIMIT, declared_length=LIMIT))
    result = bridge_call(
        "maintenance",
        operation="download_holidays",
        files=_bridge_holiday_files("https://example.com/a.ics"),
        today="2026-06-15",
    )
    assert not result["ok"]
    assert result["error"]["code"] == "INVALID_HOLIDAY_CALENDAR"


@pytest.mark.parametrize("declared_length", [100, None], ids=["misleading-length", "missing-length"])
def test_bridge_over_the_limit_reports_download_failure_before_parsing(monkeypatch, declared_length):
    monkeypatch.setattr(
        "urllib.request.urlopen",
        lambda *a, **k: _BoundedResponse(b"x" * (LIMIT + 1), declared_length=declared_length),
    )
    result = bridge_call(
        "maintenance",
        operation="download_holidays",
        files=_bridge_holiday_files("https://example.com/a.ics"),
        today="2026-06-15",
    )
    assert not result["ok"]
    assert result["error"]["code"] == "HOLIDAY_DOWNLOAD_FAILED"
