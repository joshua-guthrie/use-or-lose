"""I220 parity: one canonical OPM feed parser behind both download paths.

The desktop ``generate_opm_holidays`` cache bytes and the Android
maintenance bridge's staged files must be identical for the same feed, the
same frozen clock and the same leave-year inputs. Error paths never echo
feed text, and neither the preview nor a failure touches the pinned
fixture store.
"""

import io
import json
from datetime import datetime
from hashlib import sha256
from pathlib import Path

import pytest

from android_bridge_support import ROOT
from useorlose.holidays import generate_opm_holidays
from useorlose.opm_ics import parse_opm_holidays
from useorlose.storage import dump_store_json

BRIDGE_FILE = ROOT / "android/bridge/src/useorlose_maintenance.py"

FIXTURE_PATH = Path(__file__).parent / "fixtures" / "opm-holiday-sample.ics"
FIXTURE_SHA256 = "e44301ca5f7f4a6e6ac6f4d2b75086f10d079eea27db3525c8ef89264a7bd768"
URL = "https://example.com/opm.ics"
FROZEN_NOW = "2026-06-15T12:00:00"


def _sample_bytes() -> bytes:
    """The pinned fixture normalized to LF line endings.

    The .gitattributes rule keeps the committed bytes verbatim, but a
    checkout made before that rule existed may have translated them to
    CRLF; normalizing here keeps the pinned SHA-256 and the CRLF/tab-fold
    comparisons exact on every platform.
    """
    return FIXTURE_PATH.read_bytes().replace(b"\r\n", b"\n")


SAMPLE = _sample_bytes()
EXPECTED_DESCRIPTION = (
    "Notes\nA folded description that continues on the next line, with a semicolon; and a backslash\\."
)

# The all-day fixture HolidayDownloadBridgeTest.kt has served since I102
# (CRLF endings, one-fold DESCRIPTION). The shared parser must decode it to
# exactly the rows the old Android-only parser produced: 2026 = 2, 2027 = 1.
KOTLIN_ICS_FIXTURE = (
    "BEGIN:VCALENDAR\r\n"
    "VERSION:2.0\r\n"
    "PRODID:-//test//\r\n"
    "BEGIN:VEVENT\r\n"
    "DTSTART;VALUE=DATE:20260101\r\n"
    "SUMMARY:New Year's Day\r\n"
    "DESCRIPTION:Notes:\\nA folded description that continues on the \r\n"
    " next line to exercise unfolding\\, escapes and the summary.\r\n"
    "END:VEVENT\r\n"
    "BEGIN:VEVENT\r\n"
    "DTSTART;VALUE=DATE:20260119\r\n"
    "SUMMARY:Birthday of Martin Luther King\\, Jr.\r\n"
    "END:VEVENT\r\n"
    "BEGIN:VEVENT\r\n"
    "DTSTART;VALUE=DATE:20270101\r\n"
    "SUMMARY:New Year's Day\r\n"
    "END:VEVENT\r\n"
    "END:VCALENDAR\r\n"
).encode("utf-8")

CALENDAR_FIXTURE = ROOT / "android/qa/fixtures/calendar-2026"


class _FrozenDateTime(datetime):
    @classmethod
    def now(cls, tz=None):
        return cls.fromisoformat(FROZEN_NOW)


def _maintenance(payload: dict) -> dict:
    """Run one bridge maintenance call in-process with a frozen clock.

    Executes the bridge module in a private namespace (Python 3.13's
    ``run_path`` returns a copy of the module globals, so patching its
    result would not reach the functions) and freezes ``datetime.now``.
    """
    source = BRIDGE_FILE.read_text(encoding="utf-8")
    globals_dict: dict = {}
    exec(compile(source, str(BRIDGE_FILE), "exec"), globals_dict)
    globals_dict["datetime"] = _FrozenDateTime
    return json.loads(globals_dict["maintain"](json.dumps(payload)))


def _bridge_files(ics_url: str, with_future_year: bool = False) -> dict[str, str]:
    config = json.loads((CALENDAR_FIXTURE / "config.json").read_text(encoding="utf-8"))
    config["holidays"]["ics_url"] = ics_url
    files = {
        "config.json": json.dumps(config),
        "leave_years/2026.json": (CALENDAR_FIXTURE / "leave_years/2026.json").read_text(encoding="utf-8"),
    }
    if with_future_year:
        files["leave_years/2028.json"] = json.dumps({"leave_year_start": "2028-01-10", "leave_year_end": "2029-01-08"})
    return files


def _calendar(vevent_lines: str) -> bytes:
    return f"BEGIN:VCALENDAR\r\nBEGIN:VEVENT\r\n{vevent_lines}END:VEVENT\r\nEND:VCALENDAR\r\n".encode("utf-8")


def _fixture_digests() -> dict[str, str]:
    names = ["config.json", "leave_years/2026.json", "holiday_cache/federal_holidays_2026.json"]
    return {name: sha256((CALENDAR_FIXTURE / name).read_bytes()).hexdigest() for name in names}


def _row_fields(row: dict) -> set[str]:
    return set(row)


# --- The pinned sample feed -------------------------------------------------


def test_sample_fixture_has_the_pinned_sha256():
    assert sha256(SAMPLE).hexdigest() == FIXTURE_SHA256


def test_sample_fixture_parses_to_the_expected_rows():
    rows = parse_opm_holidays(SAMPLE)
    assert set(rows) == {2026, 2027}

    twenty_six = rows[2026]
    assert len(twenty_six) == 2
    first, second = twenty_six
    assert first["name"] == "New Year's Day"
    assert first["description"] == EXPECTED_DESCRIPTION
    assert first["actual_date"] == first["observed_date"] == first["display_date"] == "2026-01-01"
    # The UTC date-time row is kept (an intentional delta from the old
    # Android-only parser, which skipped it; desktop never skipped it).
    assert second["name"] == "Birthday of Martin Luther King, Jr."
    assert second["actual_date"] == second["observed_date"] == second["display_date"] == "2026-01-19"
    assert second["description"] is None

    twenty_seven = rows[2027]
    assert len(twenty_seven) == 1
    # The TZID date-time keeps its written wall-clock date: no conversion.
    assert twenty_seven[0]["name"] == "New Year's Day"
    assert twenty_seven[0]["observed_date"] == "2027-01-01"

    for row in [*twenty_six, *twenty_seven]:
        assert _row_fields(row) == {
            "name",
            "description",
            "actual_date",
            "observed_date",
            "display_date",
            "code",
            "short_name",
            "source",
            "manual_override",
        }
        assert row["code"] == "H"
        assert row["short_name"] is None
        assert row["source"] == "opm_ics"
        assert row["manual_override"] is False


def test_crlf_and_tab_fold_variants_decode_identically():
    baseline = parse_opm_holidays(SAMPLE)
    crlf = SAMPLE.replace(b"\n", b"\r\n")
    assert parse_opm_holidays(crlf) == baseline
    tab_fold = SAMPLE.replace(b"  next line", b"\t next line")
    assert parse_opm_holidays(tab_fold) == baseline


def test_old_android_all_day_fixture_decodes_to_the_same_rows():
    # The pre-existing HolidayDownloadBridgeTest.kt icsFixture bytes:
    # 2026 = 2 rows, 2027 = 1 row, with the folded description unfolded and
    # escaped text decoded exactly as the I102 Android parser did.
    rows = parse_opm_holidays(KOTLIN_ICS_FIXTURE)
    assert set(rows) == {2026, 2027}
    twenty_six = rows[2026]
    assert [row["observed_date"] for row in twenty_six] == ["2026-01-01", "2026-01-19"]
    assert twenty_six[0]["name"] == "New Year's Day"
    assert (
        twenty_six[0]["description"] == "Notes:\nA folded description that continues on the next line "
        "to exercise unfolding, escapes and the summary."
    )
    assert twenty_six[1]["name"] == "Birthday of Martin Luther King, Jr."
    assert rows[2027][0]["name"] == "New Year's Day"


# --- Structural and date validation ----------------------------------------


def test_missing_name_and_description_keep_the_desktop_defaults():
    rows = parse_opm_holidays(_calendar("DTSTART;VALUE=DATE:20260101\r\n"))
    assert rows[2026][0]["name"] == ""
    assert rows[2026][0]["description"] is None


def test_nested_components_do_not_overwrite_event_text():
    rows = parse_opm_holidays(
        _calendar(
            "DTSTART;VALUE=DATE:20260101\r\nSUMMARY:Outer Name\r\nBEGIN:VALARM\r\nSUMMARY:Alarm Text\r\nEND:VALARM\r\n"
        )
    )
    assert rows[2026][0]["name"] == "Outer Name"


# --- Round-2 regressions (planner findings I220-IR-01 and I220-IR-02) ------
#
# Each case below is pinned to the old desktop parser's observed behavior
# (icalendar behind ``holidays._parse_ics``), verified against the venv's
# icalendar before these tests were written.


@pytest.mark.parametrize(
    "vevent_lines",
    [
        "DTSTART;VALUE=DATE:202611\r\nSUMMARY:SYNTHETIC_PRIVATE_MARKER\r\n",  # short date
        "DTSTART:20260101T1234\r\nSUMMARY:SYNTHETIC_PRIVATE_MARKER\r\n",  # short time
        "DTSTART;VALUE=DATE:20260101Z\r\nSUMMARY:SYNTHETIC_PRIVATE_MARKER\r\n",  # UTC suffix on a date
        r"DTSTART;VALUE=DATE:2026\0101" + "\r\nSUMMARY:SYNTHETIC_PRIVATE_MARKER\r\n",  # TEXT escape in a date
        "DTSTART;VALUE=DATE:20260230\r\nDTSTART;VALUE=DATE:20260101\r\nSUMMARY:SYNTHETIC_PRIVATE_MARKER\r\n",
        "DTSTART;VALUE=DATE:20260101\r\nDTSTART;VALUE=DATE:20260102\r\nSUMMARY:SYNTHETIC_PRIVATE_MARKER\r\n",
    ],
)
def test_malformed_dtstart_forms_the_desktop_rejects_raise_one_safe_error(vevent_lines):
    # The old desktop parser rejects each of these (broken property, or a
    # duplicate DTSTART that hides an earlier malformed one); the shared
    # parser must raise the same constant error with no echoed text.
    with pytest.raises(ValueError, match="^Invalid holiday calendar data$"):
        parse_opm_holidays(_calendar(vevent_lines))


def test_lowercase_property_names_parse_like_the_desktop():
    # The old desktop parser recognized property names case-insensitively.
    rows = parse_opm_holidays(_calendar("dtstart;value=date:20260101\r\nsummary:Test\r\n"))
    assert rows[2026][0]["observed_date"] == "2026-01-01"
    assert rows[2026][0]["name"] == "Test"


def test_quoted_parameter_with_a_colon_keeps_the_desktop_value():
    # The value delimiter is the first colon outside quoted param-values,
    # exactly as the old desktop parser split it.
    rows = parse_opm_holidays(
        _calendar('DTSTART;VALUE=DATE:20260101\r\nSUMMARY;ALTREP="https://example.com/name":Test\r\n')
    )
    assert rows[2026][0]["name"] == "Test"


def test_lowercase_component_names_and_values_parse_like_the_desktop():
    rows = parse_opm_holidays(
        b"begin:vcalendar\r\nversion:2.0\r\nbegin:vevent\r\n"
        b"dtstart;value=date:20260101\r\nsummary:Test\r\nEND:vevent\r\nend:vcalendar\r\n"
    )
    assert rows[2026][0]["observed_date"] == "2026-01-01"
    assert rows[2026][0]["name"] == "Test"


# --- Round-3 regressions (planner re-verdict, I220-IR-01 still open) -------
#
# strptime alone is too lenient: it skips whitespace between directives
# and accepts Unicode decimal digits, so length-correct values with a
# space (``202601 1``) or full-width digits (``２０２６0101``) parsed as
# January 1, 2026. The old desktop decoder rejects every form below; the
# shared parser now requires a whole-value ASCII form match first.


@pytest.mark.parametrize(
    "vevent_lines",
    [
        "DTSTART;VALUE=DATE:202601 1\r\nSUMMARY:SYNTHETIC_PRIVATE_MARKER\r\n",  # space in the day
        "DTSTART;VALUE=DATE:２０２６0101\r\nSUMMARY:SYNTHETIC_PRIVATE_MARKER\r\n",  # full-width year digits
        "DTSTART;VALUE=DATE:202601\t01\r\nSUMMARY:SYNTHETIC_PRIVATE_MARKER\r\n",  # tab inside the date
        "DTSTART;VALUE=DATE:20260101 \r\nSUMMARY:SYNTHETIC_PRIVATE_MARKER\r\n",  # trailing space
        "DTSTART;VALUE=DATE: 20260101\r\nSUMMARY:SYNTHETIC_PRIVATE_MARKER\r\n",  # leading space
        "DTSTART;VALUE=DATE:٢٠٢٦٠١٠١\r\nSUMMARY:SYNTHETIC_PRIVATE_MARKER\r\n",  # Arabic-Indic digits
        r"DTSTART;VALUE=DATE:202601\n01" + "\r\nSUMMARY:SYNTHETIC_PRIVATE_MARKER\r\n",  # escaped newline
        "DTSTART:20260101T010000z\r\nSUMMARY:SYNTHETIC_PRIVATE_MARKER\r\n",  # lowercase UTC suffix
    ],
)
def test_non_ascii_dtstart_forms_the_desktop_rejects_raise_one_safe_error(vevent_lines):
    with pytest.raises(ValueError, match="^Invalid holiday calendar data$"):
        parse_opm_holidays(_calendar(vevent_lines))


@pytest.mark.parametrize(
    "vevent_lines",
    [
        "DTSTART;VALUE=DATE:202611\r\nSUMMARY:SYNTHETIC_PRIVATE_MARKER\r\n",
        "DTSTART;VALUE=DATE:２０２６0101\r\nSUMMARY:SYNTHETIC_PRIVATE_MARKER\r\n",
    ],
)
def test_bridge_reports_the_typed_error_without_staging_files_for_malformed_dtstart(monkeypatch, vevent_lines):
    before = _fixture_digests()
    _urlopen_stub(monkeypatch, _calendar(vevent_lines))
    result = _maintenance(
        {
            "schema_version": 1,
            "operation": "download_holidays",
            "files": _bridge_files(URL),
            "today": "2026-06-15",
        }
    )
    assert not result["ok"]
    assert result["error"]["code"] == "INVALID_HOLIDAY_CALENDAR"
    assert "result" not in result
    assert "SYNTHETIC_PRIVATE_MARKER" not in json.dumps(result)
    assert _fixture_digests() == before


@pytest.mark.parametrize(
    "body",
    [
        b"SYNTHETIC_PRIVATE_MARKER",
        _calendar("DTSTART;VALUE=DATE:20260230\r\nSUMMARY:SYNTHETIC_PRIVATE_MARKER\r\n"),
        _calendar("DTSTART;VALUE=DATE:NOTADATE\r\nSUMMARY:SYNTHETIC_PRIVATE_MARKER\r\n"),
        _calendar("SUMMARY:SYNTHETIC_PRIVATE_MARKER\r\n"),
        b"BEGIN:VCALENDAR\r\nBEGIN:VEVENT\r\nDTSTART;VALUE=DATE:20260101\r\nSUMMARY:X\r\n",  # truncated
        b"BEGIN:VCALENDAR\r\nBEGIN:VEVENT\r\nDTSTART;VALUE=DATE:20260101\r\nSUMMARY:X\r\nEND:VCALENDAR\r\n",
        b"BEGIN:VEVENT\r\nDTSTART;VALUE=DATE:20260101\r\nSUMMARY:X\r\nEND:VEVENT\r\n",  # no calendar
        b"BEGIN:VCALENDAR\r\nEND:VCALENDAR\r\nEND:VCALENDAR\r\n",
        b"BEGIN:VCALENDAR\r\nEND:VEVENT\r\nEND:VCALENDAR\r\n",
    ],
)
def test_malformed_calendars_raise_one_safe_error_without_echo(body):
    with pytest.raises(ValueError, match="^Invalid holiday calendar data$"):
        parse_opm_holidays(body)


def test_wellformed_calendar_without_events_is_not_invalid():
    assert parse_opm_holidays(b"BEGIN:VCALENDAR\r\nVERSION:2.0\r\nEND:VCALENDAR\r\n") == {}


def test_wellformed_calendar_without_the_requested_year_is_still_no_holidays():
    rows = parse_opm_holidays(_calendar("DTSTART;VALUE=DATE:20300101\r\nSUMMARY:Far Future\r\n"))
    assert set(rows) == {2030}
    assert 2026 not in rows


# --- Desktop/Android byte parity -------------------------------------------


def _urlopen_stub(monkeypatch, payload: bytes):
    monkeypatch.setattr("urllib.request.urlopen", lambda *a, **k: io.BytesIO(payload))


def test_desktop_cache_bytes_match_android_staged_files(monkeypatch):
    before = _fixture_digests()
    monkeypatch.setattr("useorlose.holidays.datetime", _FrozenDateTime)
    _urlopen_stub(monkeypatch, SAMPLE)

    desktop_2026 = dump_store_json(generate_opm_holidays(2026, URL))
    desktop_2027 = dump_store_json(generate_opm_holidays(2027, URL))

    result = _maintenance(
        {
            "schema_version": 1,
            "operation": "download_holidays",
            "files": _bridge_files(URL, with_future_year=True),
            "today": "2026-06-15",
        }
    )
    assert result["ok"], result
    assert result["result"]["files"] == {
        "holiday_cache/federal_holidays_2026.json": desktop_2026,
        "holiday_cache/federal_holidays_2027.json": desktop_2027,
    }
    assert result["result"]["preview"] == {
        "kind": "download_holidays",
        "leave_year": 2026,
        "years": [2026, 2027],
        "counts": {"2026": 2, "2027": 1},
        "source": "opm_ics",
    }
    assert _fixture_digests() == before


def test_missing_required_year_stages_no_partial_output(monkeypatch):
    before = _fixture_digests()
    _urlopen_stub(monkeypatch, _calendar("DTSTART;VALUE=DATE:20260101\r\nSUMMARY:Only 2026\r\n"))
    result = _maintenance(
        {
            "schema_version": 1,
            "operation": "download_holidays",
            "files": _bridge_files(URL),
            "today": "2026-06-15",
        }
    )
    assert not result["ok"]
    assert result["error"]["code"] == "NO_HOLIDAYS"
    assert "result" not in result
    assert _fixture_digests() == before


def test_bridge_malformed_feed_reports_one_safe_error(monkeypatch):
    before = _fixture_digests()
    _urlopen_stub(monkeypatch, b"SYNTHETIC_PRIVATE_MARKER")
    result = _maintenance(
        {
            "schema_version": 1,
            "operation": "download_holidays",
            "files": _bridge_files(URL),
            "today": "2026-06-15",
        }
    )
    assert not result["ok"]
    assert result["error"] == {
        "code": "INVALID_HOLIDAY_CALENDAR",
        "field": "request",
        "message": "INVALID_HOLIDAY_CALENDAR: Invalid holiday calendar data",
    }
    assert "SYNTHETIC_PRIVATE_MARKER" not in json.dumps(result)
    assert _fixture_digests() == before


def test_desktop_helper_without_the_requested_year_keeps_the_no_holidays_error(monkeypatch):
    _urlopen_stub(monkeypatch, SAMPLE)
    with pytest.raises(RuntimeError, match="^No holidays found for 2030 in OPM ICS feed$"):
        generate_opm_holidays(2030, URL)


def test_desktop_helper_hides_malformed_input(monkeypatch):
    _urlopen_stub(monkeypatch, b"SYNTHETIC_PRIVATE_MARKER")
    with pytest.raises(ValueError, match="^Invalid holiday calendar data$"):
        generate_opm_holidays(2026, URL)
