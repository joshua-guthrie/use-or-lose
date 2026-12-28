"""Bounded local import reads, clean refusals, and no-write guarantees (issue #238).

Boundary fixtures copy the real seeds and pad them with newlines to the byte
sizes below; the per-command caps are patched to the middle size so each
boundary runs at production speed. Digests pin every fixture against the
approved brief. Refusal cases must leave the selected data folder byte- and
timestamp-identical, including a previously missing store staying missing.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
from typer.testing import CliRunner

import useorlose.holidays as holidays_core
from test_wms_http_import import _data_row, _wms_html
from useorlose import importing
from useorlose.cli import app
from useorlose.commands import data as data_cli
from useorlose.commands import holidays as holidays_cli
from useorlose.local_import import read_local_import

ROOT = Path(__file__).resolve().parents[1]
CALENDAR_FIXTURE = ROOT / "android" / "qa" / "fixtures" / "calendar-2026"
BACKUP_SEED_PATH = CALENDAR_FIXTURE / "leave_years" / "2026.json"
ICS_SEED_PATH = ROOT / "tests" / "fixtures" / "opm-holiday-sample.ics"

# Patched per-command caps (the middle size) for the boundary tables.
BACKUP_CAP = 36108
WMS_CAP = 761
ICS_CAP = 457

BACKUP_DIGESTS = {
    36107: "4954d4a45f9d3873e6ce1bca099f4d8a194d17d43d87b245ebfef5a22c3a4270",
    36108: "5fb00985281602adc5da1360b16f848b1462ee1de20c76846597c377b594627f",
    36109: "38ee7ba4b1c1f738b6ce8822e888900c5ecbd4932664c876f196bbcf78da0554",
}
CLOCKING_DIGESTS = {
    760: "fc93d20423f2c472a0ac8525387b67796d7dd68802d14653d80d200a3dda8211",
    761: "0261a23603e18503df64be7982aa5a23b349d1876bf290c51744d6e61da08c3c",
    762: "3491348e0d08dbee1ccb146d9e073639364123c8262b8b0f13d411746083c8b0",
}
ICS_DIGESTS = {
    456: "4fd22602d878037e06d89d65c4047b84bb6cdc50a364d8d89cb2d6ec3ef4efcd",
    457: "71c96f5c217fea981b617777337e6e0e0b68362bd9612e0a9f794468fda6d88d",
    458: "73e301cfed77183404b8a3434df4456e9c8c5492d1d57bb9cdbf9e9191b3ffdf",
}

STORE_DIGESTS = {
    "config.json": "af661f09d1e11368202bd278d6538fe9f609959db63649f02c4d32fb92302aaf",
    "leave_years/2026.json": "c361f5afac82c494876088e399940b8c04b58cadc50c21086e6f4191d000e2be",
    "holiday_cache/federal_holidays_2026.json": "f252e13278065cf60000966accddc8d567e138448924862030545eb9458f5341",
    ".useorlose.lock": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855",
}


def _sha256(payload: bytes) -> str:
    return hashlib.sha256(payload).hexdigest()


def _padded(seed: bytes, size: int) -> bytes:
    return seed + b"\n" * (size - len(seed))


def _backup_seed() -> bytes:
    return BACKUP_SEED_PATH.read_bytes()


def _clocking_seed() -> bytes:
    return _wms_html([_data_row(date="13-Jan-2026", code="LA", start_time="7.00", hours="3.00")]).encode("utf-8")


def _ics_seed() -> bytes:
    return ICS_SEED_PATH.read_bytes()


def _store_snapshot(path: Path) -> list[tuple]:
    """Record existence, relative paths, types, digests, and mtimes of a store."""
    if not path.exists():
        return []
    rows: list[tuple] = []
    for entry in sorted(path.rglob("*"), key=lambda p: p.relative_to(path).as_posix()):
        rel = entry.relative_to(path).as_posix()
        if entry.is_dir():
            rows.append((rel, "dir", None, None))
        elif entry.is_symlink():
            rows.append((rel, "symlink", None, None))
        else:
            stat = entry.stat()
            rows.append((rel, "file", _sha256(entry.read_bytes()), stat.st_mtime_ns))
    return rows


def _fixture_store(tmp_path: Path, *, remove_lock: bool) -> Path:
    """A copy of the calendar-2026 fixture with its seed bytes pinned."""
    store = tmp_path / "store"
    shutil.copytree(CALENDAR_FIXTURE, store)
    for relative, digest in STORE_DIGESTS.items():
        path = store / relative
        if remove_lock and relative == ".useorlose.lock":
            continue
        assert _sha256(path.read_bytes()) == digest, relative
    if remove_lock:
        (store / ".useorlose.lock").unlink()
    return store


def _refusal_sources(tmp_path: Path) -> dict[str, Path]:
    """Build every refusal input once, outside any store, as raw bytes."""
    base = tmp_path / "sources"
    base.mkdir()
    sources = {
        "backup-over": base / "backup-over.json",
        "deep": base / "deep.json",
        "bad": base / "bad.json",
        "not-utf8": base / "not-utf8.json",
        "clocking-over": base / "clocking-over.html",
        "not-wms": base / "not-wms.html",
        "not-utf8-html": base / "not-utf8.html",
        "ics-over": base / "calendar-over.ics",
        "invalid-ics": base / "invalid.ics",
    }
    sources["backup-over"].write_bytes(_padded(_backup_seed(), 36109))
    sources["deep"].write_bytes(b"[" * 10_000 + b"0" + b"]" * 10_000)
    sources["bad"].write_bytes(b"{bad")
    sources["not-utf8"].write_bytes(b"\xff")
    sources["clocking-over"].write_bytes(_padded(_clocking_seed(), 762))
    sources["not-wms"].write_bytes(b"<html></html>\n")
    sources["not-utf8-html"].write_bytes(b"\xff")
    sources["ics-over"].write_bytes(_padded(_ics_seed(), 458))
    sources["invalid-ics"].write_bytes(b"not an ICS\n")
    return sources


# --- The local byte reader itself ---


class _ShortReadStream:
    """A sentinel reader that honors request sizes like an unbuffered file."""

    def __init__(self, payload: bytes) -> None:
        self.payload = payload
        self.pos = 0
        self.requests: list[int] = []
        self.closed = False

    def read(self, size: int) -> bytes:
        self.requests.append(size)
        if self.pos >= len(self.payload):
            return b""
        block = self.payload[self.pos : self.pos + size]
        self.pos += len(block)
        return block

    def close(self) -> None:
        self.closed = True

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_value, traceback) -> bool:
        self.close()
        return False


class _ChunkStream:
    """A sentinel reader whose read() returns scripted chunks of any length."""

    def __init__(self, chunks: list[bytes]) -> None:
        self.chunks = list(chunks)
        self.requests: list[int] = []
        self.closed = False

    def read(self, size: int) -> bytes:
        self.requests.append(size)
        if not self.chunks:
            return b""
        return self.chunks.pop(0)

    def close(self) -> None:
        self.closed = True

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_value, traceback) -> bool:
        self.close()
        return False


class _FailStream:
    def __init__(self) -> None:
        self.closed = False

    def read(self, size: int) -> bytes:
        raise OSError("injected read failure")

    def close(self) -> None:
        self.closed = True

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_value, traceback) -> bool:
        self.close()
        return False


class _FakePath:
    """Duck-typed path whose open() pins the binary, unbuffered contract."""

    def __init__(self, stream) -> None:
        self.stream = stream

    def open(self, mode: str, buffering: int):
        assert mode == "rb"
        assert buffering == 0
        return self.stream


def test_read_local_import_requests_only_remaining_plus_one() -> None:
    chunks = [b"a", b"bc", b"def", b"ghij"]
    stream = _ChunkStream(chunks)
    result = read_local_import(_FakePath(stream), 10)
    assert result == b"abcdefghij"
    assert stream.closed
    size = 0
    for index, requested in enumerate(stream.requests):
        assert requested == min(65536, 10 + 1 - size)
        if index < len(chunks):
            size += len(chunks[index])
    assert size == 10
    # The final request is the EOF probe after exactly limit bytes.
    assert stream.requests[-1] == 1


def test_read_local_import_accepts_exactly_the_limit() -> None:
    stream = _ShortReadStream(b"x" * 64)
    assert read_local_import(_FakePath(stream), 64) == b"x" * 64
    assert stream.requests == [65, 1]
    assert stream.closed


def test_read_local_import_clamps_large_requests_to_65536() -> None:
    payload = b"x" * 200_000
    stream = _ShortReadStream(payload)
    assert read_local_import(_FakePath(stream), 200_000) == payload
    assert stream.requests == [65536, 65536, 65536, 3393, 1]
    assert stream.closed


def test_read_local_import_consumes_cap_plus_one_then_raises() -> None:
    stream = _ShortReadStream(b"x" * 101)
    with pytest.raises(ValueError, match="The selected file exceeds the 100-byte limit."):
        read_local_import(_FakePath(stream), 100)
    assert stream.requests == [101]
    assert stream.pos == 101
    assert stream.closed


def test_read_local_import_keeps_oserror_an_io_error_and_closes() -> None:
    stream = _FailStream()
    with pytest.raises(OSError, match="injected read failure"):
        read_local_import(_FakePath(stream), 100)
    assert stream.closed


# --- Real constants and the synthetic over-cap smoke ---


def test_real_caps_and_synthetic_over_cap_smoke(tmp_path: Path) -> None:
    assert importing.RESTORE_MAX_BYTES == 20 * 1024 * 1024
    assert data_cli.WMS_HTML_MAX_BYTES == 20 * 1024 * 1024
    assert holidays_core.HOLIDAY_ICS_MAX_BYTES == 5 * 1024 * 1024

    archive = b"x" * (importing.RESTORE_MAX_BYTES + 1)
    assert _sha256(archive) == "b0849bc28f66b0531cd1789a8e5c38abfca458a7997f39210814ec6f861d5378"
    ics = b"x" * (holidays_core.HOLIDAY_ICS_MAX_BYTES + 1)
    assert _sha256(ics) == "0dfe91c1523276cb57173a627b31502cba3d10d606ad32573494f6e134d8b1b0"

    archive_path = tmp_path / "huge.json"
    archive_path.write_bytes(archive)
    wms_path = tmp_path / "huge.html"
    wms_path.write_bytes(b"x" * (data_cli.WMS_HTML_MAX_BYTES + 1))
    ics_path = tmp_path / "huge.ics"
    ics_path.write_bytes(ics)

    runner = CliRunner()
    store = tmp_path / "store-archive"
    result = runner.invoke(app, ["import-data", "--input", str(archive_path), "--json", "--data-dir", str(store)])
    assert result.exit_code == 2, result.output
    payload = json.loads(result.output)
    assert payload["status"] == "blocked"
    assert payload["action"] == "blocked"
    assert payload["conflicts"][0]["code"] == "BACKUP_TOO_LARGE"
    assert payload["conflicts"][0]["message"] == "The backup exceeds the 20 MiB limit."
    assert not store.exists()

    store = tmp_path / "store-wms"
    result = runner.invoke(app, ["import-wms-http", "--input", str(wms_path), "--data-dir", str(store)])
    assert result.exit_code == 2
    assert "WMS IMPORT COULD NOT CONTINUE" in result.output
    assert "Problem: The WMS report file exceeds the 20971520-byte size limit." in result.output
    assert not store.exists()

    store = tmp_path / "store-ics"
    result = runner.invoke(
        app, ["holidays", "--action", "import-ics", "--year", "2026", "--file", str(ics_path), "--data-dir", str(store)]
    )
    assert result.exit_code == 2
    assert "ERROR: Failed to import ICS: The selected file exceeds the 5242880-byte limit." in result.output
    assert not store.exists()


# --- Archive JSON boundaries ---


def test_import_data_boundary_preview_apply_and_stale(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(data_cli, "RESTORE_MAX_BYTES", BACKUP_CAP)
    seed = _backup_seed()
    sources = {}
    for size in (36107, 36108, 36109):
        path = tmp_path / f"backup-{size}.json"
        path.write_bytes(_padded(seed, size))
        sources[size] = path
        assert _sha256(path.read_bytes()) == BACKUP_DIGESTS[size]

    runner = CliRunner()
    for size in (36107, 36108):
        store = tmp_path / f"store-{size}"
        preview = runner.invoke(
            app, ["import-data", "--input", str(sources[size]), "--dry-run", "--json", "--data-dir", str(store)]
        )
        assert preview.exit_code == 0, preview.output
        payload = json.loads(preview.output)
        assert payload["status"] == "ready"
        assert payload["action"] == "preview"
        assert not payload["conflicts"]
        assert not store.exists()

        applied = runner.invoke(
            app,
            [
                "import-data",
                "--input",
                str(sources[size]),
                "--expected-fingerprint",
                payload["preview_fingerprint"],
                "--json",
                "--data-dir",
                str(store),
            ],
        )
        assert applied.exit_code == 0, applied.output
        applied_payload = json.loads(applied.output)
        assert applied_payload["action"] == "applied"
        assert (store / "leave_years" / "2026.json").exists()

    # Changing the source bytes between preview and apply still refuses.
    store = tmp_path / "store-stale"
    preview = runner.invoke(
        app, ["import-data", "--input", str(sources[36107]), "--dry-run", "--json", "--data-dir", str(store)]
    )
    fingerprint = json.loads(preview.output)["preview_fingerprint"]
    sources[36107].write_bytes(_padded(seed, 36108))
    stale = runner.invoke(
        app,
        [
            "import-data",
            "--input",
            str(sources[36107]),
            "--expected-fingerprint",
            fingerprint,
            "--json",
            "--data-dir",
            str(store),
        ],
    )
    assert stale.exit_code == 2
    stale_payload = json.loads(stale.output)
    assert stale_payload["status"] == "blocked"
    assert stale_payload["action"] == "blocked"
    assert stale_payload["conflicts"][0]["code"] == "STALE_IMPORT_PREVIEW"
    assert not store.exists()


def test_import_data_refuses_cap_plus_one_before_parsing(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(data_cli, "RESTORE_MAX_BYTES", BACKUP_CAP)
    source = tmp_path / "backup-over.json"
    source.write_bytes(_padded(_backup_seed(), 36109))
    assert _sha256(source.read_bytes()) == BACKUP_DIGESTS[36109]

    class ParserSpyJson:
        """Proxy for data.py's json import: any loads() call fails the test."""

        JSONDecodeError = json.JSONDecodeError

        def loads(self, *args, **kwargs):
            raise AssertionError("input parser called for a refused import")

        def __getattr__(self, name: str):
            return getattr(json, name)

    monkeypatch.setattr(data_cli, "json", ParserSpyJson())

    runner = CliRunner()
    store = tmp_path / "store"
    result = runner.invoke(app, ["import-data", "--input", str(source), "--json", "--data-dir", str(store)])
    assert result.exit_code == 2, result.output
    payload = json.loads(result.output)
    assert payload["status"] == "blocked"
    assert payload["action"] == "blocked"
    assert payload["conflicts"][0]["code"] == "BACKUP_TOO_LARGE"
    assert payload["conflicts"][0]["message"] == "The backup exceeds the 20 MiB limit."
    assert not store.exists()

    human = runner.invoke(app, ["import-data", "--input", str(source), "--data-dir", str(store)])
    assert human.exit_code == 2
    assert "BACKUP_TOO_LARGE: The backup exceeds the 20 MiB limit." in human.output
    assert not store.exists()


def test_import_data_reports_invalid_json_for_deep_bad_and_non_utf8(tmp_path: Path) -> None:
    sources = {
        "deep.json": b"[" * 10_000 + b"0" + b"]" * 10_000,
        "bad.json": b"{bad",
        "not-utf8.json": b"\xff",
    }
    assert _sha256(sources["deep.json"]) == "bdac01fae96e38fb30b2955615672752ffb9ddb477ba705aa4e079c50c7021bd"
    assert _sha256(sources["bad.json"]) == "17eed55d881c0dd5fe0935a98d89dd9e52d62aed941f3fb7d17bd490e5aa3e8f"
    assert _sha256(sources["not-utf8.json"]) == "a8100ae6aa1940d0b663bb31cd466142ebbdbd5187131b92d93818987832eb89"

    runner = CliRunner()
    for name, payload in sources.items():
        source = tmp_path / name
        source.write_bytes(payload)
        store = tmp_path / f"store-{name}"
        result = runner.invoke(app, ["import-data", "--input", str(source), "--json", "--data-dir", str(store)])
        assert result.exit_code == 3, (name, result.output)
        parsed = json.loads(result.output)
        assert parsed["status"] == "blocked"
        assert parsed["conflicts"][0]["code"] == "INVALID_JSON"
        assert "Traceback" not in result.output
        assert not store.exists()


def test_import_data_deep_fixture_exercises_the_decoder_recursion_ceiling(tmp_path: Path) -> None:
    """The real deep fixture must hit RecursionError on this runtime (3.13.7)."""
    source = tmp_path / "deep.json"
    payload = b"[" * 10_000 + b"0" + b"]" * 10_000
    source.write_bytes(payload)
    with pytest.raises(RecursionError):
        json.loads(payload.decode("utf-8"))

    runner = CliRunner()
    store = tmp_path / "store"
    result = runner.invoke(app, ["import-data", "--input", str(source), "--json", "--data-dir", str(store)])
    assert result.exit_code == 3
    parsed = json.loads(result.output)
    assert parsed["conflicts"][0]["code"] == "INVALID_JSON"
    assert "Traceback" not in result.output
    assert not store.exists()

    human = runner.invoke(app, ["import-data", "--input", str(source), "--data-dir", str(store)])
    assert human.exit_code == 3
    assert "A backup or datastore file is not readable UTF-8 JSON." in human.output
    assert "Traceback" not in human.output


def test_import_data_deep_case_via_module_invocation(tmp_path: Path) -> None:
    """Exclude a test-runner-only result: the real CLI process behaves the same."""
    source = tmp_path / "deep.json"
    source.write_bytes(b"[" * 10_000 + b"0" + b"]" * 10_000)
    store = tmp_path / "store"
    env = {**os.environ, "PYTHONPATH": str(ROOT / "src"), "QT_QPA_PLATFORM": "offscreen"}
    result = subprocess.run(
        [sys.executable, "-m", "useorlose", "import-data", "--input", str(source), "--data-dir", str(store)],
        env=env,
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert result.returncode == 3, result.stdout + result.stderr
    assert "A backup or datastore file is not readable UTF-8 JSON." in result.stdout
    assert "Traceback" not in result.stdout
    assert not store.exists()


def test_import_data_translates_an_injected_decoder_recursion(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Pin the RecursionError translation independently of interpreter ceilings."""
    ledger = {
        "schema_version": 1,
        "leave_year": 2026,
        "leave_year_start": "2026-01-11",
        "leave_year_end": "2027-01-09",
        "pay_period_count": 1,
        "annual_leave_accrual_hours": 6.0,
        "sick_leave_accrual_hours": 4.0,
        "starting_balances": {"annual": 120.0, "sick": 180.0},
        "carryover_from_previous_year": {"annual": 120.0, "sick": 180.0},
        "transactions": [
            {
                "id": "20260124-001",
                "date": "2026-01-24",
                "category": "annual",
                "direction": "earned",
                "hours": 6.0,
                "description": "I238-injected-recursion",
                "status": "reconciled",
                "source": "auto_accrual",
            }
        ],
        "pay_periods": [
            {"pay_period_number": 1, "start_date": "2026-01-11", "end_date": "2026-01-24", "accrual_date": "2026-01-24"}
        ],
        "holidays": [],
    }
    source = tmp_path / "backup.json"
    source.write_text(json.dumps(ledger), encoding="utf-8")

    class RecursionSpyJson:
        """Decode only the marked archive through a raised RecursionError."""

        JSONDecodeError = json.JSONDecodeError

        def loads(self, text: str, *args, **kwargs):
            if "I238-injected-recursion" in text:
                raise RecursionError("injected decoder recursion")
            return json.loads(text, *args, **kwargs)

        def __getattr__(self, name: str):
            return getattr(json, name)

    monkeypatch.setattr(data_cli, "json", RecursionSpyJson())

    store = tmp_path / "store"
    result = CliRunner().invoke(app, ["import-data", "--input", str(source), "--json", "--data-dir", str(store)])
    assert result.exit_code == 3, result.output
    parsed = json.loads(result.output)
    assert parsed["conflicts"][0]["code"] == "INVALID_JSON"
    assert "Traceback" not in result.output
    assert not store.exists()


# --- WMS HTML boundaries ---


def test_wms_import_boundary(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(data_cli, "WMS_HTML_MAX_BYTES", WMS_CAP)
    seed = _clocking_seed()
    sources = {}
    for size in (760, 761, 762):
        path = tmp_path / f"clocking-{size}.html"
        path.write_bytes(_padded(seed, size))
        sources[size] = path
        assert _sha256(path.read_bytes()) == CLOCKING_DIGESTS[size]

    runner = CliRunner()
    for size in (760, 761):
        store = tmp_path / f"store-{size}"
        result = runner.invoke(app, ["import-wms-http", "--input", str(sources[size]), "--data-dir", str(store)])
        assert result.exit_code == 0, result.output
        year = json.loads((store / "leave_years" / "2026.json").read_text(encoding="utf-8"))
        assert [(t["date"], t["category"], t["direction"], t["hours"]) for t in year["transactions"]] == [
            ("2026-01-13", "annual", "used", 3.0)
        ]

    def parser_was_called(text: str):
        raise AssertionError("parser called for a refused WMS import")

    monkeypatch.setattr(data_cli, "parse_wms_http_leave_report", parser_was_called)
    store = tmp_path / "store-over"
    result = runner.invoke(app, ["import-wms-http", "--input", str(sources[762]), "--data-dir", str(store)])
    assert result.exit_code == 2
    assert "WMS IMPORT COULD NOT CONTINUE" in result.output
    assert "Problem: The WMS report file exceeds the 761-byte size limit." in result.output
    assert not store.exists()


def test_wms_import_rejects_unreadable_reports(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    not_utf8 = tmp_path / "not-utf8.html"
    not_utf8.write_bytes(b"\xff")
    not_wms = tmp_path / "not-wms.html"
    not_wms.write_bytes(b"<html></html>\n")
    assert _sha256(b"\xff") == "a8100ae6aa1940d0b663bb31cd466142ebbdbd5187131b92d93818987832eb89"
    assert _sha256(b"<html></html>\n") == "b0693dc92f76e08bf1485b3dd9b514a2e31dfd6f39422a6b60edb722671dc98f"

    runner = CliRunner()
    for source, problem in (
        (not_utf8, "The WMS report file is not valid UTF-8."),
        (not_wms, "The supplied file does not look like a WMS clocking report."),
    ):
        store = tmp_path / f"store-{source.stem}"
        result = runner.invoke(app, ["import-wms-http", "--input", str(source), "--data-dir", str(store)])
        assert result.exit_code == 2
        assert "WMS IMPORT COULD NOT CONTINUE" in result.output
        assert f"Problem: {problem}" in result.output
        assert "Traceback" not in result.output
        assert not store.exists()

    valid = tmp_path / "clocking.html"
    valid.write_bytes(_clocking_seed())

    # A genuinely missing input keeps the exit 1 missing-input diagnostic.
    missing = tmp_path / "missing.html"
    store = tmp_path / "store-missing"
    result = runner.invoke(app, ["import-wms-http", "--input", str(missing), "--data-dir", str(store)])
    assert result.exit_code == 1
    assert "Import report not found:" in result.output
    assert not store.exists()

    def read_failure(path: Path, limit: int):
        raise OSError("injected read failure")

    monkeypatch.setattr(data_cli, "read_local_import", read_failure)
    store = tmp_path / "store-oserror"
    result = runner.invoke(app, ["import-wms-http", "--input", str(valid), "--data-dir", str(store)])
    assert result.exit_code == 2
    assert "WMS IMPORT COULD NOT CONTINUE" in result.output
    assert "Problem: Could not read the WMS report file: injected read failure" in result.output
    assert not store.exists()

    # A report missing at the bounded open keeps the missing-input
    # diagnostic (I238-02 open-boundary classification).

    def vanished(path: Path, limit: int):
        raise FileNotFoundError(2, "No such file or directory")

    monkeypatch.setattr(data_cli, "read_local_import", vanished)
    store = tmp_path / "store-vanished"
    result = runner.invoke(app, ["import-wms-http", "--input", str(valid), "--data-dir", str(store)])
    assert result.exit_code == 1
    assert "Import report not found:" in result.output
    assert not store.exists()


def test_wms_import_access_denied_uses_the_support_report(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """I238-02: an access refusal at the bounded open exits 2, not 1 or 8.

    The failure is injected at the open boundary (not on Path.exists), so
    the classification also holds under Python 3.14, where Path.exists()
    returns False instead of raising for inaccessible paths.
    """
    denied = tmp_path / "denied-clock.html"
    denied.write_bytes(_clocking_seed())

    original_read = data_cli.read_local_import

    def guarded_read(path: Path, limit: int) -> bytes:
        if path.name == "denied-clock.html":
            raise PermissionError(13, "Permission denied")
        return original_read(path, limit)

    monkeypatch.setattr(data_cli, "read_local_import", guarded_read)

    store = tmp_path / "store"
    result = CliRunner().invoke(app, ["import-wms-http", "--input", str(denied), "--data-dir", str(store)])
    assert result.exit_code == 2
    assert "WMS IMPORT COULD NOT CONTINUE" in result.output
    assert "Problem: Could not read the WMS report file:" in result.output
    assert "Permission denied" in result.output
    assert "Import report not found:" not in result.output
    assert not store.exists()


# --- Local ICS boundaries ---


def test_holidays_import_ics_boundary(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(holidays_cli, "HOLIDAY_ICS_MAX_BYTES", ICS_CAP)
    seed = _ics_seed()
    sources = {}
    for size in (456, 457, 458):
        path = tmp_path / f"calendar-{size}.ics"
        path.write_bytes(_padded(seed, size))
        sources[size] = path
        assert _sha256(path.read_bytes()) == ICS_DIGESTS[size]

    runner = CliRunner()
    for size in (456, 457):
        store = tmp_path / f"store-{size}"
        result = runner.invoke(
            app,
            [
                "holidays",
                "--action",
                "import-ics",
                "--year",
                "2026",
                "--file",
                str(sources[size]),
                "--data-dir",
                str(store),
            ],
        )
        assert result.exit_code == 0, result.output
        cache = json.loads((store / "holiday_cache" / "federal_holidays_2026.json").read_text(encoding="utf-8"))
        names = [holiday.get("name") for holiday in cache["holidays"]]
        assert len(cache["holidays"]) == 3
        assert any("New Year's Day" in name for name in names)
        assert any("Martin Luther King" in name for name in names)

    def parser_was_called(raw: bytes):
        raise AssertionError("parser called for a refused ICS import")

    monkeypatch.setattr(holidays_core, "_parse_ics", parser_was_called)
    store = tmp_path / "store-over"
    result = runner.invoke(
        app,
        ["holidays", "--action", "import-ics", "--year", "2026", "--file", str(sources[458]), "--data-dir", str(store)],
    )
    assert result.exit_code == 2
    assert "ERROR: Failed to import ICS: The selected file exceeds the 457-byte limit." in result.output
    assert not store.exists()


def test_holidays_import_ics_rejects_malformed_calendars_and_missing_file(tmp_path: Path) -> None:
    invalid = tmp_path / "invalid.ics"
    invalid.write_bytes(b"not an ICS\n")
    assert _sha256(b"not an ICS\n") == "7382491524f6d2c53c950b1130fb8349a3351e10857c6d0dc22c164bcac83ddb"

    runner = CliRunner()
    store = tmp_path / "store-invalid"
    result = runner.invoke(
        app, ["holidays", "--action", "import-ics", "--year", "2026", "--file", str(invalid), "--data-dir", str(store)]
    )
    assert result.exit_code == 2
    assert "ERROR: Failed to import ICS: Invalid holiday calendar data" in result.output
    assert not store.exists()

    store = tmp_path / "store-nofile"
    result = runner.invoke(app, ["holidays", "--action", "import-ics", "--year", "2026", "--data-dir", str(store)])
    assert result.exit_code == 2
    assert "--file is required for import-ics" in result.output
    assert not store.exists()


def test_holidays_import_ics_sanitizes_parsed_titles(tmp_path: Path) -> None:
    """Approved addendum (planner, 2026-12-27): the title seam for #239."""
    runner = CliRunner()

    ok = tmp_path / "ok.ics"
    ok.write_text(
        "BEGIN:VCALENDAR\n"
        "VERSION:2.0\n"
        "BEGIN:VEVENT\n"
        "UID:1@example.com\n"
        "DTSTAMP:20260101T000000Z\n"
        "DTSTART;VALUE=DATE:20260101\n"
        "SUMMARY:New Year's Day\n"
        "END:VEVENT\n"
        "END:VCALENDAR\n",
        encoding="utf-8",
    )
    store = tmp_path / "store-ok"
    result = runner.invoke(
        app, ["holidays", "--action", "import-ics", "--year", "2026", "--file", str(ok), "--data-dir", str(store)]
    )
    assert result.exit_code == 0, result.output
    cache = json.loads((store / "holiday_cache" / "federal_holidays_2026.json").read_text(encoding="utf-8"))
    assert [holiday["name"] for holiday in cache["holidays"]] == ["New Year's Day"]

    rejected = tmp_path / "rejected-title.ics"
    rejected.write_text(
        "BEGIN:VCALENDAR\n"
        "VERSION:2.0\n"
        "BEGIN:VEVENT\n"
        "UID:2@example.com\n"
        "DTSTAMP:20260101T000000Z\n"
        "DTSTART;VALUE=DATE:20260102\n"
        f"SUMMARY:{'A' * 1100}\n"
        "END:VEVENT\n"
        "END:VCALENDAR\n",
        encoding="utf-8",
    )
    store = tmp_path / "store-rejected"
    result = runner.invoke(
        app,
        ["holidays", "--action", "import-ics", "--year", "2026", "--file", str(rejected), "--data-dir", str(store)],
    )
    assert result.exit_code == 2
    assert "ERROR: Failed to import ICS: Holiday title too long (max 1024 characters)" in result.output
    assert not store.exists()


def test_holidays_import_ics_maps_publication_failures_to_exit_2(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """I238-03: refused cache writes keep the base's command-level exit 2."""
    from useorlose.storage_guard import RestrictedWriteError

    ics = tmp_path / "calendar.ics"
    ics.write_bytes(_ics_seed())
    runner = CliRunner()
    for exc, marker in (
        (PermissionError(13, "Permission denied"), "Permission denied"),
        (
            RestrictedWriteError("CLI write targets a protected configuration or executable file"),
            "CLI write targets a protected configuration",
        ),
    ):
        store = tmp_path / f"store-{type(exc).__name__}"
        cache_dir = store / "holiday_cache"
        cache_dir.mkdir(parents=True)
        cache_file = cache_dir / "federal_holidays_2026.json"
        cache_file.write_text(json.dumps({"holidays": []}), encoding="utf-8")

        def fail(path, data, **kwargs):
            raise exc

        monkeypatch.setattr(holidays_cli, "write_json", fail)
        result = runner.invoke(
            app,
            ["holidays", "--action", "import-ics", "--year", "2026", "--file", str(ics), "--data-dir", str(store)],
        )
        assert result.exit_code == 2, (exc, result.output)
        assert "ERROR: Failed to import ICS:" in result.output
        assert marker in result.output
        assert json.loads(cache_file.read_text(encoding="utf-8")) == {"holidays": []}


def test_holidays_import_ics_reuses_an_existing_cache_directory(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """I238-03: an existing cache directory skips the guarded creation checks."""
    ics = tmp_path / "calendar.ics"
    ics.write_bytes(_ics_seed())
    store = tmp_path / "store"
    cache_dir = store / "holiday_cache"
    cache_dir.mkdir(parents=True)
    cache_file = cache_dir / "federal_holidays_2026.json"
    cache_file.write_text(json.dumps({"holidays": []}), encoding="utf-8")

    def check_write_skipped(path):
        raise AssertionError("check_write called for an existing cache directory")

    monkeypatch.setattr(holidays_cli, "check_write", check_write_skipped)
    result = CliRunner().invoke(
        app, ["holidays", "--action", "import-ics", "--year", "2026", "--file", str(ics), "--data-dir", str(store)]
    )
    assert result.exit_code == 0, result.output
    cache = json.loads(cache_file.read_text(encoding="utf-8"))
    names = [holiday.get("name") for holiday in cache["holidays"]]
    assert len(cache["holidays"]) == 3
    assert "New Year's Day" in names
    assert any("Martin Luther King" in name for name in names)


# --- A refused import never changes the selected data folder ---


@pytest.mark.parametrize("store_kind", ["nonexistent", "fixture-without-lock", "fixture-with-lock"])
def test_refused_imports_leave_the_selected_folder_unchanged(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, store_kind: str
) -> None:
    monkeypatch.setattr(data_cli, "RESTORE_MAX_BYTES", BACKUP_CAP)
    monkeypatch.setattr(data_cli, "WMS_HTML_MAX_BYTES", WMS_CAP)
    monkeypatch.setattr(holidays_cli, "HOLIDAY_ICS_MAX_BYTES", ICS_CAP)

    sources = _refusal_sources(tmp_path)
    if store_kind == "nonexistent":
        store = tmp_path / "store"
    else:
        store = _fixture_store(tmp_path, remove_lock=store_kind == "fixture-without-lock")

    scenarios = [
        (["import-data", "--input", str(sources["backup-over"]), "--data-dir", str(store)], 2),
        (["import-data", "--input", str(sources["deep"]), "--data-dir", str(store)], 3),
        (["import-data", "--input", str(sources["bad"]), "--data-dir", str(store)], 3),
        (["import-data", "--input", str(sources["not-utf8"]), "--data-dir", str(store)], 3),
        (["import-wms-http", "--input", str(sources["clocking-over"]), "--data-dir", str(store)], 2),
        (["import-wms-http", "--input", str(sources["not-wms"]), "--data-dir", str(store)], 2),
        (["import-wms-http", "--input", str(sources["not-utf8-html"]), "--data-dir", str(store)], 2),
        (
            [
                "holidays",
                "--action",
                "import-ics",
                "--year",
                "2026",
                "--file",
                str(sources["ics-over"]),
                "--data-dir",
                str(store),
            ],
            2,
        ),
        (
            [
                "holidays",
                "--action",
                "import-ics",
                "--year",
                "2026",
                "--file",
                str(sources["invalid-ics"]),
                "--data-dir",
                str(store),
            ],
            2,
        ),
    ]

    runner = CliRunner()
    for argv, expected_exit in scenarios:
        before = (store.exists(), _store_snapshot(store))
        result = runner.invoke(app, argv)
        assert result.exit_code == expected_exit, (argv, result.output)
        after = (store.exists(), _store_snapshot(store))
        assert after == before, (argv, result.output)


# --- Missing input still surfaces pending recovery (I238-01) ---


def test_missing_input_refuses_a_pending_journal(tmp_path: Path) -> None:
    """A pending import journal wins over the missing-input diagnostics."""
    runner = CliRunner()

    store = tmp_path / "store-wms"
    store.mkdir()
    (store / "import-recovery.json").write_bytes(b"{}\n")
    missing = tmp_path / "missing.html"
    before = _store_snapshot(store)
    result = runner.invoke(app, ["import-wms-http", "--input", str(missing), "--data-dir", str(store)])
    assert result.exit_code == 8, result.output
    assert "RECOVERY_REQUIRED" in result.output
    assert "Import report not found:" not in result.output
    assert _store_snapshot(store) == before

    store = tmp_path / "store-ics"
    store.mkdir()
    (store / "import-recovery.json").write_bytes(b"{}\n")
    before = _store_snapshot(store)
    result = runner.invoke(app, ["holidays", "--action", "import-ics", "--year", "2026", "--data-dir", str(store)])
    assert result.exit_code == 8, result.output
    assert "RECOVERY_REQUIRED" in result.output
    assert "--file is required for import-ics" not in result.output
    assert _store_snapshot(store) == before


# --- Both self-locking routes refuse a pending import journal ---


def test_self_locking_routes_refuse_a_pending_import_journal(tmp_path: Path) -> None:
    journal_bytes = b"{}\n"
    assert _sha256(journal_bytes) == "ca3d163bab055381827226140568f3bef7eaac187cebd76878e0b63e9e442356"

    clocking = tmp_path / "clocking.html"
    clocking.write_bytes(_clocking_seed())
    ics = tmp_path / "calendar.ics"
    ics.write_bytes(_ics_seed())

    runner = CliRunner()
    for argv, store_name in (
        (["import-wms-http", "--input", str(clocking), "--data-dir", "{store}"], "store-wms"),
        (
            [
                "holidays",
                "--action",
                "import-ics",
                "--year",
                "2026",
                "--file",
                str(ics),
                "--data-dir",
                "{store}",
            ],
            "store-ics",
        ),
    ):
        store = tmp_path / store_name
        store.mkdir()
        (store / "import-recovery.json").write_bytes(journal_bytes)
        before = _store_snapshot(store)
        result = runner.invoke(app, [argument.replace("{store}", str(store)) for argument in argv])
        assert result.exit_code == 8, (argv, result.output)
        assert "RECOVERY_REQUIRED" in result.output
        assert _store_snapshot(store) == before
