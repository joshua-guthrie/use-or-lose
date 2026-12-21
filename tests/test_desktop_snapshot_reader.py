"""The locked desktop snapshot reader (issue #161): copy, selection, refusal,
two-process barriers, and the real CLI/GUI callers it feeds.

Fixture inputs are the manifest-listed canonical files copied into tmp_path;
byte oracles come from the unchanged renderer goldens and from independent
direct renders of parsed inputs, never from the candidate reader's return.
Barrier tests synchronize real processes with pipe/event acknowledgements and
use the real ``datastore_lock`` / ``datastore_read_lock`` — no sleeps-as-sync,
no fake reader. Windows-only reparse cases carry a capability skip that names
the operation the Linux host cannot perform.
"""

from __future__ import annotations

import contextvars
import hashlib
import json
import os
import shutil
import subprocess
import sys
import threading
from datetime import date
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication, QFileDialog, QMessageBox

from useorlose import locking
from useorlose.cli import app
from useorlose.cross_year import AccountingError
from useorlose.default_store import SESSION, SESSION_STAMP, select_store
from useorlose.render import render_calendar, render_png
from useorlose.report_data import ReportRequest, build_report, result_payload
from useorlose.snapshot_reader import read_desktop_snapshot
from useorlose_gui.main_window import MainWindow
from useorlose_gui.settings import GuiSettings

REPO = Path(__file__).resolve().parents[1]
CALENDAR_FIXTURE = REPO / "android" / "qa" / "fixtures" / "calendar-2026"
CALENDAR_MANIFEST = REPO / "android" / "qa" / "fixtures" / "calendar-2026.manifest.json"
YOY_FIXTURE = REPO / "android" / "qa" / "fixtures" / "yoy-fixture" / "yoy-comparison"
YOY_MANIFEST = REPO / "android" / "qa" / "fixtures" / "yoy-fixture" / "yoy-comparison.manifest.json"
GOLDEN_MANIFEST = REPO / "tests" / "goldens" / "renderer" / "manifest.json"
FROZEN_DAY = "2026-01-16"
CANONICAL = ("config.json", "leave_years/2026.json", "holiday_cache/federal_holidays_2026.json")


def _golden_sha256(entry_id: str) -> str:
    manifest = json.loads(GOLDEN_MANIFEST.read_text(encoding="utf-8"))
    return next(entry["sha256"] for entry in manifest["entries"] if entry["id"] == entry_id)


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _sha256_path(path: Path) -> str:
    return _sha256_bytes(path.read_bytes())


def _tree_digest(store_files: dict[str, str]) -> str:
    return hashlib.sha256(
        "".join(f"{name}\0{sha}\n" for name, sha in sorted(store_files.items())).encode("utf-8")
    ).hexdigest()


def _inventory(root: Path) -> dict[str, tuple]:
    """Relative name -> (kind, sha256 or link target); never follows links."""
    result: dict[str, tuple] = {}
    for path in sorted(root.rglob("*")):
        relative = path.relative_to(root).as_posix()
        if path.is_symlink():
            result[relative] = ("link", os.readlink(path))
        elif path.is_file():
            result[relative] = ("file", _sha256_path(path))
        else:
            result[relative] = ("dir", None)
    return result


def copy_fixture(tmp_path: Path, fixture: Path, manifest: Path, name: str = "store") -> Path:
    """Copy only the manifest-listed canonical files (no lock leaf)."""
    manifest_json = json.loads(manifest.read_text(encoding="utf-8"))
    store = tmp_path / name
    for relative in sorted(manifest_json["store"]["files"]):
        destination = store / relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(fixture / relative, destination)
    assert not (store / ".useorlose.lock").exists()
    return store


@pytest.fixture()
def calendar_store(tmp_path) -> Path:
    return copy_fixture(tmp_path, CALENDAR_FIXTURE, CALENDAR_MANIFEST)


@pytest.fixture()
def yoy_store(tmp_path) -> Path:
    return copy_fixture(tmp_path, YOY_FIXTURE, YOY_MANIFEST, name="yoy")


def _fixture_files(manifest_path: Path, fixture_path: Path) -> dict:
    manifest_json = json.loads(manifest_path.read_text(encoding="utf-8"))
    files: dict = {}
    for relative in sorted(manifest_json["store"]["files"]):
        files[relative] = json.loads((fixture_path / relative).read_text(encoding="utf-8"))
    return files


def _direct_month_png(files: dict) -> bytes:
    return render_calendar(files, 2026, 1, local_date=FROZEN_DAY)


def _direct_pdf(files: dict) -> bytes:
    return render_calendar(files, 2026, 1, local_date=FROZEN_DAY, format="pdf")


def _direct_balance_png(files: dict, category: str = "annual", year: int = 2026) -> bytes:
    result = build_report(
        files,
        ReportRequest(family="balance", year=year, cutoff=FROZEN_DAY, category=category),
        local_date=FROZEN_DAY,
    )
    return render_png(result_payload(result, profile="balance-1610"))


def _cli_run(tmp_path: Path, *args, env=None, name: str = "output"):
    """Run the CLI in an output directory under tmp_path and return (result, output)."""
    from typer.testing import CliRunner

    output = tmp_path / name
    output.mkdir(exist_ok=True)
    previous = os.getcwd()
    os.chdir(output)
    try:
        result = CliRunner().invoke(app, list(args), env=env)
    finally:
        os.chdir(previous)
    return result, output


def _application() -> QApplication:
    return QApplication.instance() or QApplication([])


def _explicit_window(monkeypatch, data_dir: Path, *, today: str = FROZEN_DAY) -> MainWindow:
    """A MainWindow reading the configured path explicitly (no Selection)."""
    _application()
    monkeypatch.setattr(MainWindow, "refresh", lambda self: None)
    monkeypatch.setattr("useorlose_gui.main_window.load_settings", lambda: GuiSettings(data_dir=str(data_dir)))
    window = MainWindow()
    window.year = 2026
    window.month = 1
    window.today = date.fromisoformat(today)
    return window


def _default_env(monkeypatch, tmp_path) -> Path:
    """Point the platform default at a scratch XDG parent, no leaks."""
    root = tmp_path / "home"
    for name in ("LOCALAPPDATA", "XDG_DATA_HOME", "HOME", "USE_OR_LOSE_MCP_DATA_DIR", SESSION, SESSION_STAMP):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("XDG_DATA_HOME", str(root / "xdg"))
    monkeypatch.setenv("HOME", str(root / "home"))
    (root / "home").mkdir(parents=True, exist_ok=True)
    return root / "xdg"


def _seed_default_store(xdg: Path, files: dict) -> Path:
    """A real default leaf named use-or-lose holding the given canonical files."""
    leaf = xdg / "use-or-lose"
    for relative, value in files.items():
        destination = leaf / relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_text(json.dumps(value), encoding="utf-8")
    return leaf


def _child_env(*, lock_timeout: str = "30") -> dict[str, str]:
    env = {
        key: value
        for key, value in os.environ.items()
        if key not in ("USE_OR_LOSE_MCP_DATA_DIR", SESSION, SESSION_STAMP, "XDG_DATA_HOME", "LOCALAPPDATA")
    }
    env["PYTHONPATH"] = str(REPO / "src")
    env["FEDLEAVE_LOCK_TIMEOUT"] = lock_timeout
    return env


def _marker_store(tmp_path: Path, tx_hours: float, probe_name: str) -> Path:
    """The calendar fixture plus two recognized marker files (TEST-120)."""
    store = copy_fixture(tmp_path, CALENDAR_FIXTURE, CALENDAR_MANIFEST, name="markers")
    ledger = json.loads((store / "leave_years" / "2026.json").read_text(encoding="utf-8"))
    ledger["transactions"] = [t for t in ledger["transactions"] if t.get("id") != "writer-marker"]
    ledger["transactions"].append(
        {
            "id": "writer-marker",
            "date": "2026-01-15",
            "category": "annual",
            "direction": "used",
            "hours": tx_hours,
            "status": "approved",
            "source": "manual",
        }
    )
    (store / "leave_years" / "2026.json").write_text(json.dumps(ledger), encoding="utf-8")
    (store / "holiday_cache" / "probe.json").write_text(
        json.dumps({"holidays": [{"name": probe_name, "display_date": "2026-01-20"}]}), encoding="utf-8"
    )
    return store


def _parsed_store(root: Path) -> dict:
    files: dict = {}
    for relative in (
        "config.json",
        "leave_years/2026.json",
        "holiday_cache/federal_holidays_2026.json",
        "holiday_cache/probe.json",
    ):
        path = root / relative
        if path.is_file() and not path.is_symlink():
            files[relative] = json.loads(path.read_text(encoding="utf-8"))
    return files


# ---------------------------------------------------------------------------
# Fixture identity
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("fixture", "manifest"),
    [(CALENDAR_FIXTURE, CALENDAR_MANIFEST), (YOY_FIXTURE, YOY_MANIFEST)],
    ids=["calendar-2026", "yoy-comparison"],
)
def test_pinned_fixture_trees_match_their_manifests(fixture, manifest):
    manifest_json = json.loads(manifest.read_text(encoding="utf-8"))
    files = manifest_json["store"]["files"]
    assert _tree_digest(files) == manifest_json["store"]["tree_digest"]
    for relative, expected in sorted(files.items()):
        assert _sha256_path(fixture / relative) == expected, relative


def test_calendar_fixture_lock_is_outside_the_manifest():
    manifest_json = json.loads(CALENDAR_MANIFEST.read_text(encoding="utf-8"))
    assert (CALENDAR_FIXTURE / ".useorlose.lock").exists()
    assert ".useorlose.lock" not in manifest_json["store"]["files"]


# ---------------------------------------------------------------------------
# Copy shape and immutability (TEST-118)
# ---------------------------------------------------------------------------


def test_read_desktop_snapshot_returns_sorted_detached_canonical_values(calendar_store):
    first = read_desktop_snapshot(calendar_store)
    expected = {relative: json.loads((calendar_store / relative).read_text(encoding="utf-8")) for relative in CANONICAL}
    assert list(first) == sorted(CANONICAL)
    assert first == expected
    first["config.json"]["name"] = "MUTATED"
    first["leave_years/2026.json"]["transactions"].clear()
    second = read_desktop_snapshot(calendar_store)
    assert second == expected


def test_noncanonical_files_never_change_snapshot_or_artifact_bytes(calendar_store, tmp_path):
    (calendar_store / "leave_years" / "notes.txt").write_text("not json", encoding="utf-8")
    (calendar_store / "holiday_cache" / "junk.txt").write_text("junk", encoding="utf-8")
    nested = calendar_store / "leave_years" / "nested"
    nested.mkdir()
    (nested / "2025.json").write_text('{"nested": true}', encoding="utf-8")
    before = _inventory(calendar_store)

    snapshot = read_desktop_snapshot(calendar_store)
    assert list(snapshot) == sorted(CANONICAL)

    png_result, output = _cli_run(
        tmp_path, "calendar", "--year", "2026", "--month", "1", "--today", FROZEN_DAY, "--data-dir", str(calendar_store)
    )
    pdf_result, _ = _cli_run(
        tmp_path,
        "calendar",
        "--year",
        "2026",
        "--month",
        "1",
        "--format",
        "pdf",
        "--today",
        FROZEN_DAY,
        "--data-dir",
        str(calendar_store),
    )
    assert png_result.exit_code == 0, png_result.output
    assert pdf_result.exit_code == 0, pdf_result.output
    assert _sha256_path(output / "use-or-lose-2026-01.png") == _golden_sha256("month-2026-01")
    assert _sha256_path(output / "[2026-01-16] Use or Lose Monthly Leave Calendar.pdf") == _golden_sha256(
        "calendar-pdf"
    )
    assert _inventory(calendar_store) == before


def test_lockless_read_creates_nothing(calendar_store):
    before = _inventory(calendar_store)
    read_desktop_snapshot(calendar_store)
    assert _inventory(calendar_store) == before
    assert not (calendar_store / ".useorlose.lock").exists()


def test_absent_root_snapshots_empty_and_creates_nothing(tmp_path):
    missing = tmp_path / "does" / "not" / "exist"
    assert read_desktop_snapshot(missing) == {}
    assert not missing.exists()


# ---------------------------------------------------------------------------
# CLI selection and session contracts
# ---------------------------------------------------------------------------


def test_cli_standalone_default_reads_the_current_default(monkeypatch, tmp_path):
    xdg = _default_env(monkeypatch, tmp_path)
    leaf = _seed_default_store(xdg, _fixture_files(CALENDAR_MANIFEST, CALENDAR_FIXTURE))
    before = _inventory(leaf)
    result, output = _cli_run(tmp_path, "calendar", "--year", "2026", "--month", "1", "--today", FROZEN_DAY)
    assert result.exit_code == 0, result.output
    assert _sha256_path(output / "use-or-lose-2026-01.png") == _golden_sha256("month-2026-01")
    assert _inventory(leaf) == before


def test_cli_absent_default_store_creates_nothing(monkeypatch, tmp_path):
    xdg = _default_env(monkeypatch, tmp_path)
    result, output = _cli_run(tmp_path, "calendar", "--year", "2026", "--month", "1", "--today", FROZEN_DAY)
    assert result.exit_code == 2
    assert "Config file not found" in result.output
    assert not xdg.exists()
    assert not (output / "use-or-lose-2026-01.png").exists()


def test_cli_inherited_session_reads_with_a_valid_stamp(monkeypatch, tmp_path):
    xdg = _default_env(monkeypatch, tmp_path)
    leaf = _seed_default_store(xdg, _fixture_files(CALENDAR_MANIFEST, CALENDAR_FIXTURE))
    selection = select_store()
    env = {**os.environ, SESSION: str(leaf), SESSION_STAMP: selection.session.stamp}
    result, output = _cli_run(
        tmp_path,
        "--require-default-session-v2",
        "calendar",
        "--year",
        "2026",
        "--month",
        "1",
        "--today",
        FROZEN_DAY,
        "--data-dir",
        str(leaf),
        env=env,
    )
    assert result.exit_code == 0, result.output
    assert _sha256_path(output / "use-or-lose-2026-01.png") == _golden_sha256("month-2026-01")


def test_cli_inherited_session_without_the_guard_flag_still_verifies(monkeypatch, tmp_path):
    xdg = _default_env(monkeypatch, tmp_path)
    leaf = _seed_default_store(xdg, _fixture_files(CALENDAR_MANIFEST, CALENDAR_FIXTURE))
    selection = select_store()
    env = {**os.environ, SESSION: str(leaf), SESSION_STAMP: selection.session.stamp}
    result, output = _cli_run(
        tmp_path, "calendar", "--year", "2026", "--month", "1", "--today", FROZEN_DAY, "--data-dir", str(leaf), env=env
    )
    assert result.exit_code == 0, result.output


@pytest.mark.parametrize("stamp", [None, "stale-stamp"], ids=["missing-stamp", "stale-stamp"])
def test_cli_inherited_session_refuses_missing_or_stale_stamps(monkeypatch, tmp_path, stamp):
    xdg = _default_env(monkeypatch, tmp_path)
    leaf = _seed_default_store(xdg, _fixture_files(CALENDAR_MANIFEST, CALENDAR_FIXTURE))
    env = {**os.environ, SESSION: str(leaf)}
    if stamp is not None:
        env[SESSION_STAMP] = stamp
    result, output = _cli_run(
        tmp_path,
        "--require-default-session-v2",
        "calendar",
        "--year",
        "2026",
        "--month",
        "1",
        "--today",
        FROZEN_DAY,
        "--data-dir",
        str(leaf),
        env=env,
    )
    assert result.exit_code == 8, result.output
    assert "select the folder again" in result.output
    assert not (output / "use-or-lose-2026-01.png").exists()


def test_cli_guard_flag_without_an_inherited_session_refuses(monkeypatch, tmp_path, calendar_store):
    result, output = _cli_run(
        tmp_path,
        "--require-default-session-v2",
        "calendar",
        "--year",
        "2026",
        "--month",
        "1",
        "--today",
        FROZEN_DAY,
        "--data-dir",
        str(calendar_store),
    )
    assert result.exit_code == 8, result.output


def test_cli_explicit_alias_resolves_once(tmp_path, calendar_store):
    alias = tmp_path / "selected-alias"
    _link_or_skip(alias, calendar_store, directory=True)
    result, output = _cli_run(
        tmp_path, "calendar", "--year", "2026", "--month", "1", "--today", FROZEN_DAY, "--data-dir", str(alias)
    )
    assert result.exit_code == 0, result.output
    assert _sha256_path(output / "use-or-lose-2026-01.png") == _golden_sha256("month-2026-01")


def test_cli_mcp_directory_is_used_and_explicit_wins(monkeypatch, tmp_path, calendar_store):
    mcp_dir = copy_fixture(tmp_path, CALENDAR_FIXTURE, CALENDAR_MANIFEST, name="mcp")
    holidays = json.loads((mcp_dir / "holiday_cache" / "federal_holidays_2026.json").read_text(encoding="utf-8"))
    for row in holidays["holidays"]:
        row["name"] = f"MCP {row['name']}"
    (mcp_dir / "holiday_cache" / "federal_holidays_2026.json").write_text(json.dumps(holidays), encoding="utf-8")
    monkeypatch.setenv("USE_OR_LOSE_MCP_DATA_DIR", str(mcp_dir))
    via_mcp, mcp_output = _cli_run(
        tmp_path, "calendar", "--year", "2026", "--month", "1", "--today", FROZEN_DAY, name="mcp-output"
    )
    via_explicit, explicit_output = _cli_run(
        tmp_path,
        "calendar",
        "--year",
        "2026",
        "--month",
        "1",
        "--today",
        FROZEN_DAY,
        "--data-dir",
        str(calendar_store),
        name="explicit-output",
    )
    assert via_mcp.exit_code == 0, via_mcp.output
    assert via_explicit.exit_code == 0, via_explicit.output
    assert _sha256_path(mcp_output / "use-or-lose-2026-01.png") == _sha256_bytes(
        _direct_month_png(_parsed_store(mcp_dir))
    )
    assert _sha256_path(mcp_output / "use-or-lose-2026-01.png") != _golden_sha256("month-2026-01")
    assert _sha256_path(explicit_output / "use-or-lose-2026-01.png") == _golden_sha256("month-2026-01")


# ---------------------------------------------------------------------------
# Refusal matrix
# ---------------------------------------------------------------------------


def _link_or_skip(path: Path, target: Path, *, directory: bool = False) -> None:
    """Create a test link, or report a real platform/capability denial.

    A skip is only for an established capability denial (for example Windows
    without the symbolic-link privilege); it names the operation and the
    native error so the Windows acceptance run can investigate it.
    """
    operation = "directory symlink" if directory else "file symlink"
    try:
        if directory:
            path.symlink_to(target, target_is_directory=True)
        else:
            path.symlink_to(target)
    except OSError as exc:
        pytest.skip(f"host denied {operation} creation at {path} (operation: symlink; native error: {exc})")


def _junction_or_fail(path: Path, target: Path) -> None:
    """Create a directory junction on Windows; a failure is investigated, not skipped."""
    try:
        subprocess.run(
            ["cmd", "/c", "mklink", "/J", str(path), str(target)],
            check=True,
            capture_output=True,
            text=True,
        )
    except (OSError, subprocess.CalledProcessError) as exc:
        stderr = getattr(exc, "stderr", "") or str(exc)
        pytest.fail(f"junction creation failed on the Windows host — investigate, do not skip: {stderr}")


def test_win_link_status_classifies_the_refusal_families():
    """The NTSTATUS classifier names each refusal cause (issue #161).

    The observed Windows values arrive as negative signed c_long results:
    a file symlink and a directory junction both fail a no-follow relative
    open with STATUS_REPARSE_POINT_ENCOUNTERED (0xC000050B). Only that
    evidenced status classifies as a link; neighbors like 0xC0000509 stay
    generic.
    """
    assert locking._win_link_status(0xC000050B - (1 << 32)) == "symbolic link or reparse point"
    assert locking._win_link_status(0xC0000509 - (1 << 32)) is None
    assert locking._win_link_status(0x8000002D - (1 << 32)) == "symbolic link"
    assert locking._win_link_status(0xC00000BA - (1 << 32)) == "directory"
    assert locking._win_link_status(0xC0000056 - (1 << 32)) == "changed"
    # Object-not-found and unrelated statuses keep the generic refusal.
    assert locking._win_link_status(0xC0000034 - (1 << 32)) is None
    assert locking._win_link_status(0xC0000043 - (1 << 32)) is None  # sharing violation
    assert locking._win_link_status(0) is None


@pytest.mark.parametrize(
    ("relative", "kind"),
    [
        ("config.json", "file"),
        ("leave_years/2026.json", "file"),
        ("holiday_cache/federal_holidays_2026.json", "file"),
        ("leave_years", "container"),
        ("holiday_cache", "container"),
    ],
)
def test_links_in_every_recognized_location_are_refused(calendar_store, tmp_path, relative, kind):
    if kind == "file":
        outside = tmp_path / "outside.json"
        outside.write_text("{this is not valid json", encoding="utf-8")  # never read: the link must refuse first
    else:
        outside = tmp_path / "outside-dir"
        outside.mkdir()
        marker = outside / "2026.json"
        marker.write_text(json.dumps({"outside-marker": True}), encoding="utf-8")
    destination = calendar_store / relative
    if kind == "file":
        destination.unlink()
    else:
        shutil.rmtree(destination)
    _link_or_skip(destination, outside, directory=(kind == "container"))
    before_link = os.readlink(destination)
    before_inventory = _inventory(calendar_store)
    result, output = _cli_run(
        tmp_path,
        "calendar",
        "--year",
        "2026",
        "--month",
        "1",
        "--today",
        FROZEN_DAY,
        "--data-dir",
        str(calendar_store),
    )
    assert result.exit_code == 2, result.output
    assert relative in result.output
    if kind == "file":
        assert "symbolic link" in result.output
    else:
        # Windows junctions report as reparse points, POSIX as links.
        assert "symbolic link" in result.output or "reparse" in result.output
    assert not (output / "use-or-lose-2026-01.png").exists()
    # The link value and the outside content are untouched after the refusal.
    assert os.readlink(destination) == before_link
    if kind == "container":
        assert json.loads(marker.read_text(encoding="utf-8")) == {"outside-marker": True}
    else:
        assert outside.read_text(encoding="utf-8") == "{this is not valid json"
    assert _inventory(calendar_store) == before_inventory


def test_wrong_type_container_is_refused(calendar_store):
    shutil.rmtree(calendar_store / "leave_years")
    (calendar_store / "leave_years").write_text("plain file", encoding="utf-8")
    with pytest.raises(ValueError, match="must be a real directory"):
        read_desktop_snapshot(calendar_store)


def test_json_named_directory_is_refused(calendar_store):
    (calendar_store / "leave_years" / "2026.json").unlink()
    (calendar_store / "leave_years" / "2026.json").mkdir()
    with pytest.raises(ValueError, match="must be an ordinary file"):
        read_desktop_snapshot(calendar_store)


@pytest.mark.skipif(os.name == "nt", reason="POSIX named pipes; Windows has no FIFO to plant")
@pytest.mark.parametrize("location", ["leave_years/2026.json", "holiday_cache/federal_holidays_2026.json"])
def test_fifo_is_refused_without_hanging(calendar_store, location):
    (calendar_store / location).unlink()
    os.mkfifo(calendar_store / location)
    with pytest.raises(ValueError, match="must be an ordinary file"):
        read_desktop_snapshot(calendar_store)


@pytest.mark.skipif(os.name == "nt", reason="POSIX named pipes; Windows has no FIFO to plant")
def test_fifo_lock_entry_is_refused_without_hanging(calendar_store):
    os.mkfifo(calendar_store / ".useorlose.lock")
    with pytest.raises(ValueError, match="Datastore lock must be an ordinary file"):
        read_desktop_snapshot(calendar_store)


def test_symlink_lock_entry_is_refused(calendar_store, tmp_path):
    outside = tmp_path / "lock-target"
    outside.write_text("opaque", encoding="utf-8")
    _link_or_skip(calendar_store / ".useorlose.lock", outside)
    with pytest.raises(ValueError, match="Datastore lock must not be a symbolic link"):
        read_desktop_snapshot(calendar_store)


def test_directory_lock_entry_is_refused(calendar_store):
    (calendar_store / ".useorlose.lock").mkdir()
    with pytest.raises(ValueError, match="Datastore lock must be an ordinary file"):
        read_desktop_snapshot(calendar_store)


@pytest.mark.skipif(os.name == "nt", reason="POSIX permissions do not apply on Windows")
def test_unreadable_input_is_refused_with_the_relative_name(calendar_store):
    ledger = calendar_store / "leave_years" / "2026.json"
    ledger.chmod(0o000)
    try:
        with pytest.raises(OSError, match="leave_years/2026.json"):
            read_desktop_snapshot(calendar_store)
    finally:
        ledger.chmod(0o644)


@pytest.mark.skipif(
    os.name != "nt",
    reason="Windows share-mode denial; the POSIX unreadable case is covered by the chmod test above. "
    "Candidate-bound native Windows run required (see android/implementation/passdowns/I161.md).",
)
def test_windows_unreadable_data_is_refused(calendar_store):
    import ctypes
    from ctypes import wintypes

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateFileW.argtypes = [
        wintypes.LPCWSTR,
        wintypes.DWORD,
        wintypes.DWORD,
        ctypes.c_void_p,
        wintypes.DWORD,
        wintypes.DWORD,
        ctypes.c_void_p,
    ]
    kernel32.CreateFileW.restype = ctypes.c_void_p
    kernel32.CloseHandle.argtypes = [ctypes.c_void_p]
    kernel32.CloseHandle.restype = wintypes.BOOL
    path = calendar_store / "leave_years" / "2026.json"
    # GENERIC_READ with share mode 0: every later open requesting read sharing
    # is denied with a sharing violation.
    handle = kernel32.CreateFileW(str(path), 0x80000000, 0, None, 3, 0, None)
    assert handle and handle != ctypes.c_void_p(-1).value
    try:
        with pytest.raises(OSError, match="leave_years/2026.json"):
            read_desktop_snapshot(calendar_store)
    finally:
        kernel32.CloseHandle(handle)


@pytest.mark.parametrize(
    ("content", "match"),
    [
        (b"\xff\xfe\x00 not utf-8", "not UTF-8 JSON"),
        (b'{"unterminated":', "not valid JSON"),
        (b"[1, 2, 3]", "must contain a JSON object"),
    ],
    ids=["non-utf8", "malformed", "non-object"],
)
def test_invalid_store_json_is_refused_with_the_relative_name(calendar_store, content, match):
    ledger = calendar_store / "leave_years" / "2026.json"
    ledger.write_bytes(content)
    with pytest.raises(ValueError) as excinfo:
        read_desktop_snapshot(calendar_store)
    message = str(excinfo.value)
    assert "leave_years/2026.json" in message
    assert match in message


_WINDOWS_NATIVE_SKIP = (
    "Windows-native junction/reparse, share-mode and identity proof requires a native Windows host; "
    "this Linux host cannot create junctions. Candidate-bound native Windows run required "
    "(see android/implementation/passdowns/I161.md)."
)


@pytest.mark.skipif(os.name != "nt", reason=_WINDOWS_NATIVE_SKIP)
def test_windows_junction_container_is_refused(calendar_store, tmp_path):
    target = tmp_path / "junction-target"
    target.mkdir()
    (target / "2026.json").write_text(json.dumps({"outside-marker": True}), encoding="utf-8")
    shutil.rmtree(calendar_store / "leave_years")
    _junction_or_fail(calendar_store / "leave_years", target)
    with pytest.raises(ValueError, match="reparse"):
        read_desktop_snapshot(calendar_store)


@pytest.mark.skipif(os.name != "nt", reason=_WINDOWS_NATIVE_SKIP)
def test_windows_junction_above_the_selected_root_is_refused(tmp_path):
    """A junction in an ancestor invalidates an unresolved default selection."""
    from useorlose.default_store import DefaultSession, Selection

    parent = tmp_path / "data"
    parent.mkdir()
    outside = tmp_path / "outside-root"
    outside.mkdir()
    junction = parent / "mid"
    _junction_or_fail(junction, outside)
    leaf = junction / "use-or-lose"
    leaf.mkdir(parents=True)
    (leaf / "leave_years").mkdir()
    (leaf / "leave_years" / "2026.json").write_text(json.dumps({"outside-marker": True}), encoding="utf-8")
    selection = Selection(leaf, default=True, session=DefaultSession("placeholder-stamp"))
    with pytest.raises((ValueError, AccountingError), match="reparse"):
        read_desktop_snapshot(leaf, selection=selection)


@pytest.mark.skipif(os.name != "nt", reason=_WINDOWS_NATIVE_SKIP)
def test_windows_container_replaced_by_junction_after_enumeration_is_refused(monkeypatch, calendar_store, tmp_path):
    """A pinned container swapped for a junction after enumeration must refuse.

    The reader keeps the original container handle through the copy, so the
    outside body is never parsed (proved by instrumenting parser entry) and
    the acceptance reopen by name refuses the junction.
    """
    import useorlose.snapshot_reader as reader_module

    outside = tmp_path / "outside-junction"
    outside.mkdir()
    (outside / "2026.json").write_text(json.dumps({"outside-marker": True}), encoding="utf-8")
    (outside / "federal_holidays_2026.json").write_text(json.dumps({"outside-marker": True}), encoding="utf-8")
    parsed = []
    original_parse = reader_module._parse_json_fd

    def instrumented(fd, relative):
        value = original_parse(fd, relative)
        parsed.append((relative, value))
        return value

    monkeypatch.setattr(reader_module, "_parse_json_fd", instrumented)
    state = {"swapped": False}

    def observer(point):
        if point == "container_enumerated" and not state["swapped"]:
            state["swapped"] = True
            shutil.rmtree(calendar_store / "leave_years")
            _junction_or_fail(calendar_store / "leave_years", outside)

    token = locking._snapshot_observer.set(observer)
    try:
        with pytest.raises(AccountingError, match="retry the command"):
            read_desktop_snapshot(calendar_store)
    finally:
        locking._snapshot_observer.reset(token)
    assert state["swapped"]
    # Two valid protection orders prove the outside body was never read:
    # the parser ran only on the pinned originals, OR the refusal fired
    # before any parse (fail-early — the stronger guarantee, seen natively
    # when the swapped-in junction reports DELETE_PENDING at the first open).
    assert not any("outside-marker" in json.dumps(value) for _relative, value in parsed)


def test_checked_file_replaced_after_copy_is_refused(calendar_store):
    replaced = []
    replacement = json.dumps({"marker": "replacement"})

    def observer(point):
        if point == "snapshot_copied":
            ledger = calendar_store / "leave_years" / "2026.json"
            ledger.rename(calendar_store / "leave_years" / "2026.json.old")
            ledger.write_text(replacement, encoding="utf-8")
            replaced.append(True)

    token = locking._snapshot_observer.set(observer)
    try:
        with pytest.raises(AccountingError, match="changed while reading"):
            read_desktop_snapshot(calendar_store)
    finally:
        locking._snapshot_observer.reset(token)
    assert replaced


def test_explicit_root_replaced_after_pinning_is_refused_or_os_prevented(calendar_store, tmp_path):
    renamed = tmp_path / "renamed-root"
    state = {"prevented": False}
    # Capture the expected data BEFORE the barrier, so a refusal after a
    # successful rename can never be confused with OS prevention.
    expected = {relative: json.loads((calendar_store / relative).read_text(encoding="utf-8")) for relative in CANONICAL}

    def observer(point):
        if point == "snapshot_copied":
            try:
                calendar_store.rename(renamed)
                shutil.copytree(renamed, calendar_store)
            except OSError:
                # Only a verified rename denial with the original still in
                # place counts as OS prevention.
                if calendar_store.exists() and not renamed.exists():
                    state["prevented"] = True

    token = locking._snapshot_observer.set(observer)
    try:
        try:
            snapshot = read_desktop_snapshot(calendar_store)
        except AccountingError as exc:
            assert not state["prevented"]
            assert "retry the command" in str(exc)
        else:
            assert state["prevented"] and calendar_store.exists()
            assert snapshot == expected
    finally:
        locking._snapshot_observer.reset(token)


# ---------------------------------------------------------------------------
# Pending recovery refusal (TEST-119)
# ---------------------------------------------------------------------------

JOURNALS = {
    "import-recovery.json": "run import-data --recover",
    "carryover-reconciliation.json": "run carryover-reconcile --recover",
}


def _plant_journal(store: Path, journal: str, *, dangling_link: bool = False, directory: bool = False) -> None:
    path = store / journal
    if dangling_link:
        _link_or_skip(path, store / "does-not-exist.json")
    elif directory:
        path.mkdir()
    else:
        path.write_text("{malformed journal", encoding="utf-8")


@pytest.mark.parametrize("journal", list(JOURNALS))
@pytest.mark.parametrize(
    "arguments",
    [
        ["calendar", "--year", "2026", "--month", "1", "--today", FROZEN_DAY],
        ["calendar", "--year", "2026", "--month", "1", "--format", "pdf", "--today", FROZEN_DAY],
        ["calendar-pdf", "--year", "2026", "--month", "1", "--today", FROZEN_DAY],
    ],
    ids=["png", "pdf", "alias"],
)
def test_cli_refuses_pending_journal_without_rendering_or_writing(calendar_store, journal, arguments, tmp_path):
    _plant_journal(calendar_store, journal)
    before = _inventory(calendar_store)
    result, output = _cli_run(tmp_path, *arguments, "--data-dir", str(calendar_store))
    assert result.exit_code == 8, result.output
    compact = "".join(result.output.split())
    assert "RECOVERY_REQUIRED" in compact
    assert "".join(JOURNALS[journal].split()) in compact
    assert not (output / "use-or-lose-2026-01.png").exists()
    assert not (output / "[2026-01-16] Use or Lose Monthly Leave Calendar.pdf").exists()
    assert _inventory(calendar_store) == before


@pytest.mark.parametrize("journal", list(JOURNALS))
def test_cli_refuses_a_dangling_linked_journal(calendar_store, journal, tmp_path):
    _plant_journal(calendar_store, journal, dangling_link=True)
    result, output = _cli_run(
        tmp_path,
        "calendar",
        "--year",
        "2026",
        "--month",
        "1",
        "--today",
        FROZEN_DAY,
        "--data-dir",
        str(calendar_store),
    )
    assert result.exit_code == 8, result.output
    assert "".join(JOURNALS[journal].split()) in "".join(result.output.split())


@pytest.mark.parametrize("journal", list(JOURNALS))
def test_cli_refuses_a_directory_journal(calendar_store, journal, tmp_path):
    _plant_journal(calendar_store, journal, directory=True)
    result, _ = _cli_run(
        tmp_path,
        "calendar",
        "--year",
        "2026",
        "--month",
        "1",
        "--today",
        FROZEN_DAY,
        "--data-dir",
        str(calendar_store),
    )
    assert result.exit_code == 8, result.output


@pytest.mark.parametrize("journal", list(JOURNALS))
def test_gui_chart_and_pdf_callers_refuse_pending_journals(monkeypatch, calendar_store, journal):
    _plant_journal(calendar_store, journal)
    window = _explicit_window(monkeypatch, calendar_store)
    rendered = []
    monkeypatch.setattr("useorlose_gui.main_window.render_png", lambda payload: rendered.append(payload) or b"")
    with pytest.raises(AccountingError, match="RECOVERY_REQUIRED"):
        window._render_balance_png("annual")
    with pytest.raises(AccountingError, match="RECOVERY_REQUIRED"):
        window._calendar_pdf_bytes()
    assert rendered == []


def test_gui_warns_on_pending_journal_through_the_chart_action(monkeypatch, calendar_store):
    _plant_journal(calendar_store, "import-recovery.json")
    window = _explicit_window(monkeypatch, calendar_store)
    warnings = []
    monkeypatch.setattr(QMessageBox, "warning", lambda parent, title, message: warnings.append(message))
    window.open_leave_chart("AnnualLeaveChartForTheYear", "Annual Leave")
    assert warnings and "import-data --recover" in warnings[0]


def test_gui_warns_on_pending_journal_through_save_pdf(monkeypatch, calendar_store, tmp_path):
    _plant_journal(calendar_store, "carryover-reconciliation.json")
    window = _explicit_window(monkeypatch, calendar_store)
    output = tmp_path / "month.pdf"
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *args, **kwargs: (str(output), "PDF files (*.pdf)"))
    warnings = []
    monkeypatch.setattr(QMessageBox, "warning", lambda parent, title, message: warnings.append(message))
    window.save_pdf()
    assert warnings and "carryover-reconcile --recover" in warnings[0]
    assert not output.exists()


# ---------------------------------------------------------------------------
# GUI byte oracles and the default-selection swap (TEST-121)
# ---------------------------------------------------------------------------


def test_gui_balance_png_matches_the_golden(monkeypatch, calendar_store):
    window = _explicit_window(monkeypatch, calendar_store)
    data = window._render_balance_png("annual")
    assert len(data) == 1_901_226
    assert _sha256_bytes(data) == _golden_sha256("balance-annual")


def test_gui_comparison_png_matches_the_golden(monkeypatch, yoy_store):
    window = _explicit_window(monkeypatch, yoy_store)
    data = window._render_comparison_png("annual", "2024-02-29")
    assert len(data) == 1_901_226
    assert _sha256_bytes(data) == _golden_sha256("comparison-annual")


def test_gui_calendar_pdf_bytes_match_the_golden(monkeypatch, calendar_store):
    window = _explicit_window(monkeypatch, calendar_store)
    data = window._calendar_pdf_bytes()
    assert len(data) == 16_742
    assert _sha256_bytes(data) == _golden_sha256("calendar-pdf")


def test_gui_trailing_january_2027_uses_the_display_calendar_year(monkeypatch, calendar_store):
    window = _explicit_window(monkeypatch, calendar_store, today="2027-01-05")
    window.year = 2027
    window.month = 1
    window.display_ledger_year = 2026
    data = window._calendar_pdf_bytes()
    assert b"January 2027" in data
    assert b"January 2026" not in data
    direct = render_calendar(
        _fixture_files(CALENDAR_MANIFEST, CALENDAR_FIXTURE),
        2026,
        1,
        local_date="2027-01-05",
        first_weekday=6,
        calendar_year=2027,
        format="pdf",
    )
    assert data == direct


def test_gui_monday_first_pdf_matches_the_direct_render(monkeypatch, calendar_store):
    window = _explicit_window(monkeypatch, calendar_store)
    window.settings.first_day_of_week = "Monday"
    data = window._calendar_pdf_bytes()
    direct = render_calendar(
        _fixture_files(CALENDAR_MANIFEST, CALENDAR_FIXTURE),
        2026,
        1,
        local_date=FROZEN_DAY,
        first_weekday=0,
        format="pdf",
    )
    assert data == direct


def test_gui_default_selection_renders_then_refuses_a_substituted_root(monkeypatch, tmp_path):
    import useorlose_gui.main_window as gui_module

    xdg = _default_env(monkeypatch, tmp_path)
    leaf = _seed_default_store(xdg, _fixture_files(CALENDAR_MANIFEST, CALENDAR_FIXTURE))
    selection = select_store()
    assert selection.session is not None
    _application()
    monkeypatch.setattr(MainWindow, "refresh", lambda self: None)
    monkeypatch.setattr("useorlose_gui.main_window.load_settings", lambda: GuiSettings())
    window = MainWindow(selected_store=selection)
    window.year = 2026
    window.month = 1
    window.today = date.fromisoformat(FROZEN_DAY)

    first = window._render_balance_png("annual")
    assert _sha256_bytes(first) == _golden_sha256("balance-annual")

    # Substitute a different root at the same name while the GUI keeps its
    # original Selection: the pinned session identity must refuse.
    leaf.rename(xdg / "use-or-lose.old")
    substituted = _fixture_files(CALENDAR_MANIFEST, CALENDAR_FIXTURE)
    ledger = substituted["leave_years/2026.json"]
    ledger["transactions"] = [dict(t) for t in ledger["transactions"]]
    ledger["transactions"].append(
        {
            "id": "substitute-marker",
            "date": "2026-01-15",
            "category": "annual",
            "direction": "used",
            "hours": 8.0,
            "status": "approved",
            "source": "manual",
        }
    )
    _seed_default_store(xdg, substituted)
    drawn = []
    original_render_png = gui_module.render_png
    monkeypatch.setattr(gui_module, "render_png", lambda payload: drawn.append(payload) or b"")
    with pytest.raises(AccountingError, match="select the folder again"):
        window._render_balance_png("annual")
    assert drawn == []

    warnings = []
    monkeypatch.setattr(QMessageBox, "warning", lambda parent, title, message: warnings.append(message))
    window.open_leave_chart("AnnualLeaveChartForTheYear", "Annual Leave")
    assert warnings and "select the folder again" in warnings[0]

    # An explicit reselection (new stamp) reads the substituted store.
    monkeypatch.setattr(gui_module, "render_png", original_render_png)
    window._selected_store = select_store()
    window.backend = window._backend()
    second = window._render_balance_png("annual")
    assert second != first
    assert _sha256_bytes(second) != _golden_sha256("balance-annual")
    direct = _direct_balance_png(substituted)
    assert second == direct


# ---------------------------------------------------------------------------
# Two-process barriers (TEST-120)
# ---------------------------------------------------------------------------

WRITER = """
import json, sys, time
from pathlib import Path
from useorlose.locking import datastore_lock
from useorlose.storage import atomic_write_json
base, ready, release = Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3])
def ledger_with(mark):
    ledger = json.loads((base / "leave_years/2026.json").read_text(encoding="utf-8"))
    ledger["transactions"] = [t for t in ledger["transactions"] if t.get("id") != "writer-marker"]
    ledger["transactions"].append({"id": "writer-marker", "date": "2026-01-15", "category": "annual",
                                   "direction": "used", "hours": float(mark), "status": "approved",
                                   "source": "manual"})
    return ledger
with datastore_lock(base):
    atomic_write_json(base / "leave_years/2026.json", ledger_with(2))
    ready.touch()
    deadline = time.monotonic() + 120
    while not release.exists() and time.monotonic() < deadline:
        time.sleep(0.01)
    atomic_write_json(base / "holiday_cache/probe.json",
                      {"holidays": [{"name": "Probe-2", "display_date": "2026-01-20"}]})
"""

READER_WAIT = """
import hashlib, json, sys
from pathlib import Path
from useorlose import locking
from useorlose.snapshot_reader import read_desktop_snapshot
from useorlose.render import render_calendar
base, signal_file = Path(sys.argv[1]), Path(sys.argv[2])
state = {"signaled": False}
def observer(point):
    if point == "leaf_contended" and not state["signaled"]:
        state["signaled"] = True
        signal_file.write_text("contended")
locking._snapshot_observer.set(observer)
files = read_desktop_snapshot(base)
data = render_calendar(files, 2026, 1, local_date="2026-01-16")
marker = next(t for t in files["leave_years/2026.json"]["transactions"] if t.get("id") == "writer-marker")
probe = files["holiday_cache/probe.json"]["holidays"][0]["name"]
print(json.dumps({"tx": marker["hours"], "holiday": probe, "digest": hashlib.sha256(data).hexdigest()}))
"""

READER_PLAIN = """
import hashlib, json, sys
from pathlib import Path
from useorlose.snapshot_reader import read_desktop_snapshot
from useorlose.render import render_calendar
base = Path(sys.argv[1])
files = read_desktop_snapshot(base)
data = render_calendar(files, 2026, 1, local_date="2026-01-16")
marker = next(t for t in files["leave_years/2026.json"]["transactions"] if t.get("id") == "writer-marker")
probe = files["holiday_cache/probe.json"]["holidays"][0]["name"]
print(json.dumps({"tx": marker["hours"], "holiday": probe, "digest": hashlib.sha256(data).hexdigest()}))
"""

READER_TIMEOUT = """
import sys
from pathlib import Path
from useorlose.snapshot_reader import read_desktop_snapshot
try:
    read_desktop_snapshot(Path(sys.argv[1]))
except TimeoutError:
    print("busy")
    sys.exit(75)
print("rendered")
"""

READER_PAUSE = """
import sys, time
from pathlib import Path
from useorlose import locking
from useorlose.snapshot_reader import read_desktop_snapshot
from useorlose.cross_year import AccountingError
base, copied, go = Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3])
def observer(point):
    if point == "snapshot_copied":
        copied.write_text("copied")
        deadline = time.monotonic() + 120
        while not go.exists() and time.monotonic() < deadline:
            time.sleep(0.01)
locking._snapshot_observer.set(observer)
try:
    read_desktop_snapshot(base)
except AccountingError as exc:
    print("refused:" + str(exc))
    sys.exit(1)
print("accepted")
"""

WRITER_PROBE = """
import sys
from pathlib import Path
from useorlose.locking import datastore_lock
with datastore_lock(Path(sys.argv[1]), timeout=2):
    pass
"""


def _spawn_writer(base: Path, ready: Path, release: Path) -> subprocess.Popen:
    return subprocess.Popen(
        [sys.executable, "-c", WRITER, str(base), str(ready), str(release)],
        env=_child_env(),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )


def _wait_for(path: Path, process: subprocess.Popen, timeout: float = 60) -> None:
    import time as _time

    deadline = _time.monotonic() + timeout
    while not path.exists():
        if process.poll() is not None:
            pytest.fail(f"worker exited before readiness: {process.communicate()}")
        if _time.monotonic() > deadline:
            pytest.fail("worker did not become ready")
        _time.sleep(0.01)


def _run_reader(script: str, *args: str, lock_timeout: str = "30") -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, "-c", script, *args],
        env=_child_env(lock_timeout=lock_timeout),
        capture_output=True,
        text=True,
        timeout=120,
    )


def test_existing_leaf_wait_reader_receives_the_complete_writer_state(tmp_path):
    store = _marker_store(tmp_path, 1, "Probe-1")
    ready, release, signal_file = tmp_path / "ready", tmp_path / "release", tmp_path / "contended"
    writer = _spawn_writer(store, ready, release)
    try:
        # The reader starts only after the writer's ready acknowledgement,
        # so the writer is already mid-transaction with the leaf held.
        _wait_for(ready, writer)
        reader = subprocess.Popen(
            [sys.executable, "-c", READER_WAIT, str(store), str(signal_file)],
            env=_child_env(),
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        try:
            _wait_for(signal_file, reader)
            release.touch()  # the writer replaces the second file and exits
            stdout, stderr = reader.communicate(timeout=120)
            assert reader.returncode == 0, stderr
            payload = json.loads(stdout.strip())
            assert (payload["tx"], payload["holiday"]) == (2.0, "Probe-2")
            assert payload["digest"] == _sha256_bytes(_direct_month_png(_parsed_store(store)))
        finally:
            release.touch()
            if reader.poll() is None:
                reader.communicate(timeout=30)
    finally:
        release.touch()
        writer.communicate(timeout=60)
        assert writer.returncode == 0


def test_existing_leaf_wait_gui_chart_receives_the_complete_writer_state(monkeypatch, tmp_path):
    store = _marker_store(tmp_path, 1, "Probe-1")
    ready, release = tmp_path / "ready", tmp_path / "release"
    writer = _spawn_writer(store, ready, release)
    try:
        _wait_for(ready, writer)
        window = _explicit_window(monkeypatch, store)
        contention = threading.Event()
        context = contextvars.copy_context()

        def observer(point):
            if point == "leaf_contended":
                contention.set()

        context.run(lambda: locking._snapshot_observer.set(observer))
        results: dict[str, bytes] = {}
        failures: list[BaseException] = []

        def render():
            try:
                results["data"] = context.run(window._render_balance_png, "annual")
            except BaseException as exc:  # pragma: no cover - failure path
                failures.append(exc)

        thread = threading.Thread(target=render)
        thread.start()
        try:
            assert contention.wait(timeout=30), "the GUI reader never observed lock contention"
            release.touch()
            thread.join(timeout=60)
            assert not thread.is_alive()
            assert not failures
            assert results["data"] == _direct_balance_png(_parsed_store(store))
        finally:
            release.touch()
            if thread.is_alive():
                thread.join(timeout=30)
    finally:
        release.touch()
        writer.communicate(timeout=60)


@pytest.mark.parametrize(
    "command",
    [
        ["calendar", "--year", "2026", "--month", "1", "--today", FROZEN_DAY],
        ["calendar-pdf", "--year", "2026", "--month", "1", "--today", FROZEN_DAY],
    ],
    ids=["calendar", "calendar-pdf"],
)
def test_held_leaf_times_out_with_exit_75_and_no_render(tmp_path, command):
    store = _marker_store(tmp_path, 1, "Probe-1")
    ready, release = tmp_path / "ready", tmp_path / "release"
    writer = _spawn_writer(store, ready, release)
    try:
        _wait_for(ready, writer)
        cli = subprocess.run(
            [sys.executable, "-m", "useorlose", *command, "--data-dir", str(store)],
            env=_child_env(lock_timeout="1"),
            cwd=tmp_path,
            capture_output=True,
            text=True,
            timeout=120,
        )
        assert cli.returncode == 75, cli.stderr
        assert "Datastore busy: lock wait timed out; retry the command." in cli.stderr
        assert not (tmp_path / "use-or-lose-2026-01.png").exists()
        assert not (tmp_path / "[2026-01-16] Use or Lose Monthly Leave Calendar.pdf").exists()
        # The reader-level proof: the process exits 75 before any render.
        reader = _run_reader(READER_TIMEOUT, str(store), lock_timeout="1")
        assert reader.returncode == 75
        assert "rendered" not in reader.stdout
    finally:
        release.touch()
        writer.communicate(timeout=60)
    # A post-release read succeeds and sees the complete (2, 2) state.
    after = _run_reader(READER_PLAIN, str(store))
    payload = json.loads(after.stdout.strip())
    assert (payload["tx"], payload["holiday"]) == (2.0, "Probe-2")
    assert payload["digest"] == _sha256_bytes(_direct_month_png(_parsed_store(store)))


def test_gui_warns_when_the_leaf_is_busy(monkeypatch, tmp_path):
    store = _marker_store(tmp_path, 1, "Probe-1")
    ready, release = tmp_path / "ready", tmp_path / "release"
    writer = _spawn_writer(store, ready, release)
    try:
        _wait_for(ready, writer)
        monkeypatch.setenv("FEDLEAVE_LOCK_TIMEOUT", "1")
        window = _explicit_window(monkeypatch, store)
        with pytest.raises(TimeoutError, match="Datastore busy"):
            window._render_balance_png("annual")
        warnings = []
        monkeypatch.setattr(QMessageBox, "warning", lambda parent, title, message: warnings.append(message))
        window.open_leave_chart("AnnualLeaveChartForTheYear", "Annual Leave")
        assert warnings and "Datastore busy" in warnings[0]
    finally:
        release.touch()
        writer.communicate(timeout=60)


def _run_writer_once(store: Path) -> subprocess.CompletedProcess:
    """A real first writer: create the persistent leaf, then commit (2, 2)."""
    return subprocess.run(
        [
            sys.executable,
            "-c",
            (
                "import json, sys\n"
                "from pathlib import Path\n"
                "from useorlose.locking import datastore_lock\n"
                "from useorlose.storage import atomic_write_json\n"
                "base = Path(sys.argv[1])\n"
                "with datastore_lock(base):\n"
                "    ledger = json.loads((base / 'leave_years/2026.json').read_text())\n"
                "    ledger['transactions'] = [t for t in ledger['transactions'] if t.get('id') != 'writer-marker']\n"
                "    ledger['transactions'].append({'id': 'writer-marker', 'date': '2026-01-15', 'category': 'annual',\n"
                "                                   'direction': 'used', 'hours': 2.0, 'status': 'approved', 'source': 'manual'})\n"
                "    atomic_write_json(base / 'leave_years/2026.json', ledger)\n"
                "    atomic_write_json(base / 'holiday_cache/probe.json',\n"
                "                      {'holidays': [{'name': 'Probe-2', 'display_date': '2026-01-20'}]})\n"
            ),
            str(store),
        ],
        env=_child_env(),
        capture_output=True,
        text=True,
        timeout=120,
    )


def test_initially_absent_leaf_refuses_when_a_first_writer_appears(tmp_path):
    store = _marker_store(tmp_path, 1, "Probe-1")
    assert not (store / ".useorlose.lock").exists()
    copied, go = tmp_path / "copied", tmp_path / "go"
    reader = subprocess.Popen(
        [sys.executable, "-c", READER_PAUSE, str(store), str(copied), str(go)],
        env=_child_env(),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    try:
        _wait_for(copied, reader)
        writer = _run_writer_once(store)
        assert writer.returncode == 0, writer.stderr
        go.touch()
        stdout, stderr = reader.communicate(timeout=120)
        assert reader.returncode == 1, stderr
        assert "refused:" in stdout and "retry the command" in stdout
    finally:
        if reader.poll() is None:
            go.touch()
            reader.communicate(timeout=30)
    # A fresh locked read now sees the complete (2, 2) state.
    after = _run_reader(READER_PLAIN, str(store))
    payload = json.loads(after.stdout.strip())
    assert (payload["tx"], payload["holiday"]) == (2.0, "Probe-2")
    assert payload["digest"] == _sha256_bytes(_direct_month_png(_parsed_store(store)))


def test_initially_absent_leaf_with_no_writer_succeeds_and_creates_nothing(tmp_path):
    store = _marker_store(tmp_path, 1, "Probe-1")
    before = _inventory(store)
    result = _run_reader(READER_PLAIN, str(store))
    assert result.returncode == 0, result.stderr
    payload = json.loads(result.stdout.strip())
    assert (payload["tx"], payload["holiday"]) == (1.0, "Probe-1")
    assert payload["digest"] == _sha256_bytes(_direct_month_png(_parsed_store(store)))
    assert _inventory(store) == before
    assert not (store / ".useorlose.lock").exists()


def test_cli_holds_no_lock_while_rendering(monkeypatch, tmp_path, calendar_store):
    import useorlose.render as render_module

    original = render_module.render_calendar
    writers: list[subprocess.CompletedProcess] = []

    def hooked(files, *args, **kwargs):
        writers.append(
            subprocess.run(
                [sys.executable, "-c", WRITER_PROBE, str(calendar_store)],
                env=_child_env(),
                capture_output=True,
                text=True,
                timeout=120,
            )
        )
        return original(files, *args, **kwargs)

    monkeypatch.setattr(render_module, "render_calendar", hooked)
    result, output = _cli_run(
        tmp_path,
        "calendar",
        "--year",
        "2026",
        "--month",
        "1",
        "--today",
        FROZEN_DAY,
        "--data-dir",
        str(calendar_store),
    )
    assert result.exit_code == 0, result.output
    assert writers and writers[0].returncode == 0, writers[0].stderr
    assert _sha256_path(output / "use-or-lose-2026-01.png") == _golden_sha256("month-2026-01")


def test_cli_default_selection_holds_no_namespace_or_leaf_lock_while_rendering(monkeypatch, tmp_path):
    xdg = _default_env(monkeypatch, tmp_path)
    leaf = _seed_default_store(xdg, _fixture_files(CALENDAR_MANIFEST, CALENDAR_FIXTURE))
    import useorlose.render as render_module

    original = render_module.render_calendar
    writers: list[subprocess.CompletedProcess] = []

    def hooked(files, *args, **kwargs):
        writers.append(
            subprocess.run(
                [
                    sys.executable,
                    "-c",
                    (
                        "import sys\n"
                        "from pathlib import Path\n"
                        "from useorlose.default_store import store_namespace\n"
                        "from useorlose.locking import datastore_lock\n"
                        "base = Path(sys.argv[1])\n"
                        "with store_namespace(base, exclusive=True):\n"
                        "    with datastore_lock(base, timeout=2):\n"
                        "        pass\n"
                    ),
                    str(leaf),
                ],
                env=_child_env(),
                capture_output=True,
                text=True,
                timeout=120,
            )
        )
        return original(files, *args, **kwargs)

    monkeypatch.setattr(render_module, "render_calendar", hooked)
    result, output = _cli_run(tmp_path, "calendar", "--year", "2026", "--month", "1", "--today", FROZEN_DAY)
    assert result.exit_code == 0, result.output
    assert writers and writers[0].returncode == 0, writers[0].stderr
    assert _sha256_path(output / "use-or-lose-2026-01.png") == _golden_sha256("month-2026-01")


def test_gui_holds_no_lock_while_rendering(monkeypatch, calendar_store):
    import useorlose_gui.main_window as gui_module

    original = gui_module.render_png
    writers: list[subprocess.CompletedProcess] = []

    def hooked(payload):
        writers.append(
            subprocess.run(
                [sys.executable, "-c", WRITER_PROBE, str(calendar_store)],
                env=_child_env(),
                capture_output=True,
                text=True,
                timeout=120,
            )
        )
        return original(payload)

    monkeypatch.setattr(gui_module, "render_png", hooked)
    window = _explicit_window(monkeypatch, calendar_store)
    data = window._render_balance_png("annual")
    assert writers and writers[0].returncode == 0, writers[0].stderr
    assert _sha256_bytes(data) == _golden_sha256("balance-annual")
