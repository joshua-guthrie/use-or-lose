"""I239: enforce shared text rules at new-input boundaries, not on reads."""

from __future__ import annotations

import json
from hashlib import sha256
from pathlib import Path
from runpy import run_path

import pytest
from typer.testing import CliRunner

from android_bridge_support import DAY, LEDGER, ROOT, file_hashes, tree_digest
from test_local_import_limits import _fixture_store
from test_opm_ics_parity import (
    EXPECTED_DESCRIPTION,
    FIXTURE_SHA256,
    SAMPLE,
    URL,
    _bridge_files,
    _fixture_digests,
    _FrozenDateTime,
    _maintenance,
    _urlopen_stub,
)
from test_wms_http_import import _data_row, _wms_html
from useorlose.cli import app
from useorlose.holidays import generate_opm_holidays
from useorlose.storage import dump_store_json
from useorlose.wms_import import parse_wms_http_leave_report

MARKER = "SYNTHETIC_PRIVATE_MARKER"
WMS_DESCRIPTION = "FRC-E WMS HTTP Leave Report LA start 07:00 3.00 hours"
PREFIX = WMS_DESCRIPTION + " "
TITLE_LINE = b"SUMMARY:New Year's Day\n"
CACHE = "holiday_cache/federal_holidays_2026.json"
NULL_ERROR = "contains null byte which is not allowed"
LENGTH_ERROR = "too long (max 1024 characters)"

# Values and digests from the brief. The last column is the decoded, trimmed
# title for accepted fixtures and the safe diagnostic suffix for refusals.
CASES = {
    "seed": (
        "",
        "0a8c2392b4eadd4ebb8268f8bdfb4d3091c61297214d6e42703c4bd8d29f7a3d",
        "New Year's Day",
        FIXTURE_SHA256,
        "New Year's Day",
    ),
    "punctuation": (
        "Supervisor's note: café (A/B), OK!",
        "8ea76a6586bbdd98629b411ab433d20b6175f55812773200f60c086090a42fab",
        r"  L’été\, fête\; A/B!  ",
        "a1592162678bd7291357ac685c12c5e37986826e66084fd60f8348866b3ad3b5",
        "L’été, fête; A/B!",
    ),
    "1024": (
        "x" * (1024 - len(PREFIX)),
        "7c4d012f68a4ea5c4e92685e8256ec4d52f2a791ab79fd120288cfa843702336",
        "é" * 1024,
        "bb6ceb92890119dab38c1135aaacc48f0d8646394ddb3dca61b9c5ee843c3cf6",
        "é" * 1024,
    ),
    "nul": (
        MARKER + "\x00end",
        "32761fc4e255c1a79ce2c955c1f04e8a941e0435f0d6d5d53750f21024159b96",
        MARKER + "\x00end",
        "ab2db7e6b48a726da1201b874004fece00926e0b4e45e717c257a4258b71df76",
        NULL_ERROR,
    ),
    "1025": (
        MARKER + "x" * (1025 - len(PREFIX) - len(MARKER)),
        "302835cf565a24e3abafa1c7eec8b2ea81425fdcd39a35fe48cb686c0932b785",
        MARKER + "é" * (1025 - len(MARKER)),
        "8d67c4e112fddcea220f0a2f9fb697921b6c745a7cd94b2d98429857be62075d",
        LENGTH_ERROR,
    ),
}


def _row(status: str = "", *, date: str = "13-Jan-2026", code: str = "LA") -> str:
    return _data_row(date=date, code=code, start_time="7.00", hours="3.00", status=status)


def _summary_line(title: str) -> bytes:
    return f"SUMMARY:{title}\n".encode("utf-8")


def _inputs(case: str) -> tuple[bytes, bytes]:
    status, wms_hash, summary, ics_hash, _ = CASES[case]
    wms = _wms_html([_row(status)]).encode("utf-8")
    ics = SAMPLE.replace(TITLE_LINE, _summary_line(summary), 1)
    assert sha256(wms).hexdigest() == wms_hash
    assert sha256(ics).hexdigest() == ics_hash
    return wms, ics


def _snapshot(store: Path) -> dict:
    """Capture existence, sorted paths, file hashes and all entry mtimes."""
    if not store.exists():
        return {"exists": False, "entries": []}
    return {
        "exists": True,
        "entries": [
            (
                path.relative_to(store).as_posix(),
                sha256(path.read_bytes()).hexdigest() if path.is_file() else None,
                path.stat().st_mtime_ns,
            )
            for path in (store, *sorted(store.rglob("*"), key=lambda path: path.relative_to(store).as_posix()))
        ],
    }


def _invoke(store: Path, *args: str):
    return CliRunner().invoke(app, [*args, "--data-dir", str(store)], terminal_width=200)


def _import_wms(store: Path, source: Path, body: bytes):
    source.write_bytes(body)
    return _invoke(store, "import-wms-http", "--input", str(source))


def _import_ics(store: Path, source: Path, body: bytes):
    source.write_bytes(body)
    return _invoke(store, "holidays", "--action", "import-ics", "--year", "2026", "--file", str(source))


def _download(monkeypatch: pytest.MonkeyPatch, body: bytes) -> dict:
    _urlopen_stub(monkeypatch, body)
    return _maintenance(
        {
            "schema_version": 1,
            "operation": "download_holidays",
            "files": _bridge_files(URL),
            "today": "2026-06-15",
        }
    )


def _assert_download_refused(monkeypatch: pytest.MonkeyPatch, body: bytes) -> None:
    before = _fixture_digests()
    response = _download(monkeypatch, body)
    with pytest.raises(ValueError, match="^Invalid holiday calendar data$"):
        generate_opm_holidays(2026, URL)
    assert not response["ok"]
    assert response["error"]["code"] == "INVALID_HOLIDAY_CALENDAR"
    assert "result" not in response
    assert MARKER not in json.dumps(response)
    assert _fixture_digests() == before


@pytest.mark.parametrize("case", ["seed", "punctuation", "1024"])
def test_valid_imports_and_download_cache_parity(tmp_path, monkeypatch, record_property, case):
    wms, ics = _inputs(case)
    expected_title = CASES[case][-1]
    wms_store, ics_store = tmp_path / "wms", tmp_path / "ics"
    imported = _import_wms(wms_store, tmp_path / "report.html", wms)
    assert imported.exit_code == 0, imported.output
    transactions = json.loads((wms_store / LEDGER).read_bytes())["transactions"]
    assert [
        (tx["date"], tx["category"], tx["direction"], tx["hours"], tx["source"], tx["description"])
        for tx in transactions
    ] == [
        (
            "2026-01-13",
            "annual",
            "used",
            3.0,
            "wms-http",
            WMS_DESCRIPTION if case == "seed" else PREFIX + CASES[case][0],
        )
    ]

    imported = _import_ics(ics_store, tmp_path / "calendar.ics", ics)
    assert imported.exit_code == 0, imported.output
    local_rows = json.loads((ics_store / CACHE).read_bytes())["holidays"]
    assert [(h["actual_date"], h["name"], h["description"]) for h in local_rows] == [
        ("2026-01-01", expected_title, EXPECTED_DESCRIPTION),
        ("2026-01-19", "Birthday of Martin Luther King, Jr.", None),
        ("2027-01-01", "New Year's Day", None),
    ]

    before = _fixture_digests()
    monkeypatch.setattr("useorlose.holidays.datetime", _FrozenDateTime)
    response = _download(monkeypatch, ics)
    assert response["ok"], response
    staged = response["result"]["files"]
    assert response["result"]["preview"]["counts"] == {"2026": 2, "2027": 1}
    assert staged == {
        f"holiday_cache/federal_holidays_{year}.json": dump_store_json(generate_opm_holidays(year, URL))
        for year in (2026, 2027)
    }
    assert (
        json.loads(staged[CACHE])["holidays"]
        + json.loads(staged["holiday_cache/federal_holidays_2027.json"])["holidays"]
        == local_rows
    )
    assert _fixture_digests() == before
    record_property(
        "staged_hashes", json.dumps({name: sha256(text.encode()).hexdigest() for name, text in staged.items()})
    )


@pytest.mark.parametrize("store_kind", ["missing", "with-lock", "without-lock"])
@pytest.mark.parametrize("case", ["nul", "1025", "good-then-bad"])
def test_cli_refusal_leaves_store_unchanged(tmp_path, record_property, store_kind, case):
    store = tmp_path / "store"
    if store_kind != "missing":
        _fixture_store(tmp_path, remove_lock=store_kind == "without-lock")
    if case == "good-then-bad":
        wms, ics = _mixed_inputs()
        suffix = NULL_ERROR
        record_property("mixed_wms_sha256", sha256(wms).hexdigest())
        record_property("mixed_ics_sha256", sha256(ics).hexdigest())
    else:
        wms, ics = _inputs(case)
        suffix = CASES[case][-1]

    before = _snapshot(store)
    record_property("before", json.dumps(before))
    result = _import_wms(store, tmp_path / "report.html", wms)
    assert result.exit_code == 2, result.output
    assert "WMS IMPORT COULD NOT CONTINUE" in result.output
    assert f"Problem: WMS description {suffix}" in result.output
    assert f"Report row: {5 if case == 'good-then-bad' else 4}" in result.output
    assert not any(text in result.output for text in (MARKER, "Row cells:", "Leave code:", "<td>", "Traceback"))
    after_wms = _snapshot(store)
    assert after_wms == before
    record_property("after_wms", json.dumps(after_wms))

    result = _import_ics(store, tmp_path / "calendar.ics", ics)
    assert result.exit_code == 2, result.output
    # Rich may wrap this message even when Click's test width is wider.
    assert f"Failed to import ICS: Holiday title {suffix}" in " ".join(result.output.split())
    assert not any(text in result.output for text in (MARKER, "SUMMARY:", "Traceback"))
    after_ics = _snapshot(store)
    assert after_ics == before
    record_property("after_ics", json.dumps(after_ics))


def _mixed_inputs() -> tuple[bytes, bytes]:
    wms = _wms_html([_row(), _row(MARKER + "\x00end", date="14-Jan-2026")]).encode("utf-8")
    # Keep the valid 2026 title, but give the second event (2027) a bad one.
    header, first_event, _, last_event = SAMPLE.split(b"BEGIN:VEVENT\n")
    ics = b"BEGIN:VEVENT\n".join(
        (header, first_event, last_event.replace(TITLE_LINE, _summary_line(MARKER + "\x00end")))
    )
    return wms, ics


@pytest.mark.parametrize("case", ["nul", "1025", "good-then-bad"])
def test_download_refuses_whole_feed_without_staging(monkeypatch, case):
    _, ics = _mixed_inputs() if case == "good-then-bad" else _inputs(case)
    _assert_download_refused(monkeypatch, ics)


def test_holiday_title_limit_is_checked_before_outer_whitespace_is_stripped(tmp_path, monkeypatch):
    ics = SAMPLE.replace(TITLE_LINE, _summary_line(" " + "é" * 1024), 1)
    store = tmp_path / "missing"
    result = _import_ics(store, tmp_path / "padded.ics", ics)
    assert result.exit_code == 2, result.output
    assert f"Failed to import ICS: Holiday title {LENGTH_ERROR}" in result.output
    assert not store.exists()
    _assert_download_refused(monkeypatch, ics)


def test_ignored_wms_row_never_builds_or_validates_a_description():
    report = parse_wms_http_leave_report(_wms_html([_row(MARKER + "\x00end", code="RG"), _row()]))
    assert report.ignored_rows == 1
    assert [spec.description for spec in report.specs] == [WMS_DESCRIPTION]


def test_fixture_store_tree_has_pinned_digest():
    store = ROOT / "android/qa/fixtures/calendar-2026"
    manifest = json.loads(store.with_suffix(".manifest.json").read_bytes())["store"]
    hashes = file_hashes(store, manifest["files"])
    assert hashes == manifest["files"]
    assert (
        tree_digest(hashes)
        == manifest["tree_digest"]
        == ("03e9e1757f73015b356b900703a13a88390e854f274c7bce78bd2f9f00c7aea9")
    )


def test_legacy_title_and_wms_description_remain_readable_and_unchanged(tmp_path):
    store = _fixture_store(tmp_path, remove_lock=False)
    legacy = MARKER + "é" * 1025
    cache = json.loads((store / CACHE).read_bytes())
    cache["holidays"][0]["name"] = legacy
    (store / CACHE).write_bytes(dump_store_json(cache).encode("utf-8"))
    ledger = json.loads((store / LEDGER).read_bytes())
    tx = next(row for row in ledger["transactions"] if row["date"] == "2026-01-13" and row["direction"] == "used")
    tx.update(description=legacy, source="wms-http")
    (store / LEDGER).write_bytes(dump_store_json(ledger).encode("utf-8"))
    before = _snapshot(store)

    listed = _invoke(store, "holidays", "--action", "list", "--year", "2026")
    assert listed.exit_code == 0, listed.output
    # The console can wrap a long title; compare the full value across lines.
    assert legacy in listed.output.replace("\n", "")
    listed = _invoke(store, "list", "--year", "2026", "--json")
    assert listed.exit_code == 0, listed.output
    assert (
        next(row for row in json.loads(listed.output)["transactions"] if row["id"] == tx["id"])["description"] == legacy
    )

    call = run_path(str(ROOT / "android/bridge/src/useorlose_probe.py"))["call"]
    response = json.loads(
        call(
            json.dumps(
                {
                    "schema_version": 1,
                    "local_date": DAY,
                    "files": {
                        name: (store / name).read_text(encoding="utf-8") for name in ("config.json", LEDGER, CACHE)
                    },
                    "request": {"operation": "history", "start": tx["date"], "end": DAY},
                }
            )
        )
    )
    assert response["ok"], response
    assert next(row for row in response["result"]["rows"] if row["id"] == tx["id"])["description"] == legacy
    assert _snapshot(store) == before
