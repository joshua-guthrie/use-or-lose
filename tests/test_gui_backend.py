"""Exercise the GUI-to-CLI subprocess contract and bundle discovery rules."""

import os
import subprocess
import sys
import types
from pathlib import Path

import pytest

import useorlose.executable_search as executable_search
import useorlose_gui.backend as backend_module
from useorlose_gui.backend import BackendOptions, UseOrLoseBackend

_NATIVE_FAKE_DIR = None


@pytest.fixture(scope="module", autouse=True)
def native_fake_backend_directory(tmp_path_factory):
    global _NATIVE_FAKE_DIR
    if sys.platform.startswith("win"):
        _NATIVE_FAKE_DIR = tmp_path_factory.mktemp("native fake backend")


def _fake_useorlose(path: Path) -> Path:
    script = path.with_suffix(".py") if sys.platform.startswith("win") else path
    script.write_text(
        """#!/usr/bin/env python3
import json
import sys

args = sys.argv[1:]
if args[:1] == ["month"]:
    print(json.dumps({"year": int(args[args.index("--year") + 1]), "month": int(args[args.index("--month") + 1]), "days": []}))
elif args[:1] == ["set-day"]:
    print(json.dumps({"action": "set-day", "args": args}))
elif args[:1] == ["accrual-change"]:
    print(json.dumps({"action": "accrual_changed", "args": args}))
elif args[:1] == ["check-for-updates"]:
    print(json.dumps({"status": "ok", "update_available": False, "args": args}))
elif args[:1] == ["validate"]:
    print(json.dumps({"ok": True}))
elif args[:1] == ["use-or-lose"]:
    print(
        json.dumps(
            {
                "year": int(args[args.index("--year") + 1]),
                "as_of": "2027-01-09",
                "projected": True,
                "project_to": "2027-01-09",
                "balances": {"annual": 166.0},
                "use_or_lose": {
                    "carryover_limit": 240.0,
                    "annual_carryover": 166.0,
                    "use_or_lose": 0.0,
                },
            }
        )
    )
elif args[:1] == ["balance"]:
    print(
        json.dumps(
            {
                "year": int(args[args.index("--year") + 1]),
                "as_of": args[args.index("--as-of") + 1],
                "balances": {"annual": 92.0, "sick": 40.0},
            }
        )
    )
elif args[:1] == ["list"]:
    print(
        json.dumps(
            {
                "year": int(args[args.index("--year") + 1]),
                "transactions": [
                    {
                        "id": "20260708-001",
                        "date": "2026-07-08",
                        "category": "annual",
                        "direction": "used",
                        "hours": 5.0,
                        "status": "planned",
                        "source": "manual",
                        "description": "Doctor",
                    }
                ],
            }
        )
    )
elif args[:1] == ["years"]:
    print(
        json.dumps(
            {
                "years": [
                    {
                        "leave_year": 2026,
                        "start_date": "2026-01-11",
                        "end_date": "2027-01-09",
                        "valid": True,
                    }
                ],
                "visible_categories": ["annual", "sick"],
                "warnings": [],
            }
        )
    )
elif args[:1] == ["--version"]:
    print("use-or-lose 0.2.0")
else:
    print("ok")
""",
        encoding="utf-8",
    )
    if sys.platform.startswith("win"):
        # Keep a real child-process contract without reintroducing cmd.exe.
        assert _NATIVE_FAKE_DIR is not None
        executable = _NATIVE_FAKE_DIR / "fake-useorlose.exe"
        if not executable.exists():
            subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "PyInstaller",
                    "--noconfirm",
                    "--onefile",
                    "--name",
                    "fake-useorlose",
                    "--distpath",
                    str(_NATIVE_FAKE_DIR),
                    "--workpath",
                    str(_NATIVE_FAKE_DIR / "work"),
                    "--specpath",
                    str(_NATIVE_FAKE_DIR),
                    str(script),
                ],
                check=True,
                capture_output=True,
                timeout=180,
            )
        return executable

    script.chmod(0o755)
    return script


def _bundle_executable(bundle_root: Path, app_name: str) -> Path:
    bundle_root.mkdir(parents=True, exist_ok=True)
    executable = bundle_root / (f"{app_name}.exe" if sys.platform.startswith("win") else app_name)
    executable.write_text("#!/usr/bin/env sh\n", encoding="utf-8")
    executable.chmod(0o755)
    return executable


def test_gui_backend_uses_useorlose_binary_for_month_and_set_day(tmp_path: Path):
    fake = _fake_useorlose(tmp_path / "use-or-lose")
    backend = UseOrLoseBackend(BackendOptions(useorlose_path=str(fake), data_dir=str(tmp_path / "data")))

    month = backend.load_month(2026, 7)
    assert month["year"] == 2026
    assert month["month"] == 7

    projection = backend.use_or_lose(2026)
    assert projection["year"] == 2026
    assert projection["use_or_lose"]["use_or_lose"] == 0.0

    balance = backend.balance(2026, as_of="2026-08-08")
    assert balance["year"] == 2026
    assert balance["as_of"] == "2026-08-08"
    assert balance["balances"]["annual"] == 92.0

    metadata = backend.leave_years()
    assert metadata["years"][0]["leave_year"] == 2026
    assert metadata["visible_categories"] == ["annual", "sick"]

    transactions = backend.list_transactions(2026)
    assert len(transactions) == 1
    assert transactions[0]["id"] == "20260708-001"
    assert transactions[0]["date"] == "2026-07-08"
    assert transactions[0]["hours"] == 5.0

    result = backend.set_day(
        "2026-07-08",
        {"annual": -5.0, "credit": 2.0},
        comments={"annual": "Leave", "credit": "Late"},
    )
    args = result["args"]
    assert args[:4] == ["set-day", "--date", "2026-07-08", "--authoritative"]
    assert "--json" in args
    assert "--annual" in args
    assert "-5" in args
    assert "--annual-comment" in args
    assert "Leave" in args
    assert "--credit" in args
    assert "2" in args
    assert "--credit-comment" in args
    assert "Late" in args
    assert args[-2:] == ["--data-dir", str(tmp_path / "data")]


def test_gui_backend_uses_useorlose_binary_for_accrual_change(tmp_path: Path):
    fake = _fake_useorlose(tmp_path / "use-or-lose")
    backend = UseOrLoseBackend(BackendOptions(useorlose_path=str(fake), data_dir=str(tmp_path / "data")))

    result = backend.accrual_change(as_of="2026-07-12", hours=8.0)

    args = result["args"]
    assert args[:8] == [
        "accrual-change",
        "--as-of",
        "2026-07-12",
        "--category",
        "annual",
        "--hours",
        "8",
        "--json",
    ]
    assert args[-2:] == ["--data-dir", str(tmp_path / "data")]


def test_update_check_does_not_pass_data_directory_to_network_only_command(tmp_path: Path):
    fake = _fake_useorlose(tmp_path / "use-or-lose")
    backend = UseOrLoseBackend(BackendOptions(useorlose_path=str(fake), data_dir=str(tmp_path / "data")))

    result = backend.check_for_updates()

    assert result["args"] == ["check-for-updates", "--json"]


def test_gui_backend_reports_version_and_executable_path(tmp_path: Path):
    fake = _fake_useorlose(tmp_path / "use-or-lose")
    backend = UseOrLoseBackend(BackendOptions(useorlose_path=str(fake), data_dir=str(tmp_path / "data")))

    assert backend.version() == "use-or-lose 0.2.0"
    assert backend.executable_path() == fake


def test_find_useorlose_uses_bundled_backend_directory(tmp_path: Path, monkeypatch):
    app_executable = _bundle_executable(tmp_path / "UseOrLoseCalendar", "UseOrLoseCalendar")
    backend_executable = _bundle_executable(tmp_path / "use-or-lose", "use-or-lose")

    monkeypatch.setattr(sys, "argv", [str(app_executable)])
    monkeypatch.setattr(
        executable_search,
        "__file__",
        str(tmp_path / "use-or-lose" / "executable_search.py"),
    )
    monkeypatch.setattr(backend_module.shutil, "which", lambda name: None)

    assert backend_module.find_useorlose() == backend_executable


def test_find_month_report_graphic_uses_bundled_backend_directory(tmp_path: Path, monkeypatch):
    app_executable = _bundle_executable(tmp_path / "UseOrLoseCalendar", "UseOrLoseCalendar")
    report_executable = _bundle_executable(tmp_path / "UseOrLoseMonthReportGraphic", "UseOrLoseMonthReportGraphic")

    monkeypatch.setattr(sys, "argv", [str(app_executable)])
    monkeypatch.setattr(
        executable_search,
        "__file__",
        str(tmp_path / "use-or-lose" / "executable_search.py"),
    )
    monkeypatch.setattr(backend_module.shutil, "which", lambda name: None)

    assert backend_module.find_month_report_graphic() == report_executable


def test_run_chart_app_uses_bundled_companion_executable(tmp_path: Path, monkeypatch):
    chart_executable = _bundle_executable(tmp_path / "CreditHoursChartForTheYear", "CreditHoursChartForTheYear")
    captured: dict[str, object] = {}

    def fake_run(command, **kwargs):
        captured["command"] = command
        captured["kwargs"] = kwargs
        return types.SimpleNamespace(returncode=0, stdout="ok", stderr="")

    monkeypatch.setattr(backend_module, "find_companion_app", lambda name, explicit=None: chart_executable)
    monkeypatch.setattr(backend_module.subprocess, "run", fake_run)

    backend = UseOrLoseBackend(BackendOptions(data_dir=str(tmp_path / "data")))
    backend.run_chart_app(
        "CreditHoursChartForTheYear",
        output_file=tmp_path / "chart.png",
        year=2026,
        data_dir=str(tmp_path / "data"),
    )

    assert captured["command"] == [
        str(chart_executable),
        "--outputFile",
        str(tmp_path / "chart.png"),
        "--resolution",
        "1920",
        "--year",
        "2026",
        "--data-dir",
        str(tmp_path / "data"),
    ]
    assert captured["kwargs"]["text"] is True
    assert captured["kwargs"]["capture_output"] is True
    assert captured["kwargs"]["check"] is False
    assert captured["kwargs"]["timeout"] == backend_module.GRAPHIC_COMMAND_TIMEOUT_SECONDS


def test_find_useorlose_reports_search_paths_when_missing(tmp_path: Path, monkeypatch):
    app_executable = _bundle_executable(tmp_path / "UseOrLoseCalendar", "UseOrLoseCalendar")

    monkeypatch.setattr(sys, "argv", [str(app_executable)])
    monkeypatch.setattr(
        executable_search,
        "__file__",
        str(tmp_path / "use-or-lose" / "executable_search.py"),
    )
    monkeypatch.setattr(
        executable_search,
        "_candidate_roots",
        lambda: iter([tmp_path / "use-or-lose" / "bin", tmp_path / "use-or-lose" / "dist"]),
    )
    monkeypatch.setattr(backend_module.shutil, "which", lambda name: None)

    with pytest.raises(backend_module.BackendMissingError, match="Searched:"):
        backend_module.find_useorlose()


def test_gui_backend_hides_windows_console_when_launching_backend(monkeypatch, tmp_path: Path):
    fake = _fake_useorlose(tmp_path / "use-or-lose")
    backend_module = __import__("useorlose_gui.backend", fromlist=["UseOrLoseBackend"])
    backend = backend_module.UseOrLoseBackend(
        backend_module.BackendOptions(useorlose_path=str(fake), data_dir=str(tmp_path / "data"))
    )

    captured: dict[str, object] = {}

    def fake_run(command, **kwargs):
        captured["command"] = command
        captured["kwargs"] = kwargs
        return types.SimpleNamespace(returncode=0, stdout="use-or-lose 0.2.0", stderr="")

    monkeypatch.setattr(backend_module.sys, "platform", "win32")
    monkeypatch.setattr(backend_module.subprocess, "CREATE_NO_WINDOW", 0x08000000, raising=False)
    monkeypatch.setattr(backend_module.subprocess, "run", fake_run)
    monkeypatch.setattr(backend_module, "find_useorlose", lambda explicit=None: fake)

    assert backend.version() == "use-or-lose 0.2.0"
    assert captured["command"] == [str(fake), "--version"]
    assert captured["kwargs"]["creationflags"] == 0x08000000
    assert captured["kwargs"]["text"] is True
    assert captured["kwargs"]["capture_output"] is True
    assert captured["kwargs"]["check"] is False
    assert captured["kwargs"]["timeout"] == backend_module.DEFAULT_COMMAND_TIMEOUT_SECONDS


def test_gui_backend_reports_command_timeout(monkeypatch, tmp_path: Path):
    fake = _fake_useorlose(tmp_path / "use-or-lose")
    backend = UseOrLoseBackend(BackendOptions(useorlose_path=str(fake)))

    def time_out(command, **kwargs):
        raise backend_module.subprocess.TimeoutExpired(command, kwargs["timeout"])

    monkeypatch.setattr(backend_module.subprocess, "run", time_out)

    with pytest.raises(backend_module.BackendError, match="did not respond within 30 seconds"):
        backend.version()


ROOT = Path(__file__).resolve().parents[1]


def test_selected_store_write_identity_binds_creates_and_guards(tmp_path, monkeypatch):
    """SR-06: the Calendar write identity binds the created root, survives a
    backend rebuild, and fails closed when the selected folder is replaced."""
    import shutil

    from useorlose.default_store import select_store
    from useorlose_gui.backend import BackendError

    cli_path = shutil.which("use-or-lose")
    if cli_path is None:
        candidate = ROOT / ".venv/bin/use-or-lose"
        if not candidate.is_file():
            pytest.skip("use-or-lose backend executable unavailable on this runner")
        cli_path = str(candidate)
    for name in ("LOCALAPPDATA", "XDG_DATA_HOME", "HOME", "USE_OR_LOSE_MCP_DATA_DIR"):
        monkeypatch.delenv(name, raising=False)
    parent = tmp_path / "data"
    monkeypatch.setenv("XDG_DATA_HOME", str(parent))
    monkeypatch.setenv("HOME", str(tmp_path / "home"))

    selected = select_store()
    assert selected.default
    assert selected.write_error is None
    assert selected.session is not None

    def backend():
        return UseOrLoseBackend(
            BackendOptions(useorlose_path=cli_path, data_dir=str(selected.path), selected_store=selected)
        )

    # First creation binds the absent root's identity under the lock.
    backend().init_year(
        year=2026,
        leave_year_start="2026-01-11",
        annual_accrual=6,
        annual_start=90.0,
        sick_start=20.0,
    )
    assert (selected.path / "leave_years" / "2026.json").is_file()

    # A backend rebuild (same mutable session) writes again successfully.
    second = backend()
    second.set_day("2026-01-16", {"annual": -3.0})
    assert second.leave_years()["years"][0]["leave_year"] == 2026

    # Replacing the selected folder fails closed without touching either tree.
    selected.path.rename(tmp_path / "moved-away")
    try:
        with pytest.raises(BackendError):
            backend().set_day("2026-01-17", {"annual": -2.0})
    finally:
        (tmp_path / "moved-away").rename(selected.path)
    assert (selected.path / "leave_years" / "2026.json").is_file()


@pytest.mark.skipif(os.name == "nt", reason="the fake pre-v2 CLI is a POSIX shell script")
def test_older_backend_without_the_session_guard_rejects_guarded_writes(tmp_path, monkeypatch):
    """A fake pre-v2 CLI must reject guarded commands before dispatch."""
    from useorlose.default_store import select_store

    for name in ("LOCALAPPDATA", "XDG_DATA_HOME", "HOME", "USE_OR_LOSE_MCP_DATA_DIR"):
        monkeypatch.delenv(name, raising=False)
    parent = tmp_path / "data"
    monkeypatch.setenv("XDG_DATA_HOME", str(parent))
    selected = select_store()
    fake_cli = tmp_path / "use-or-lose"
    fake_cli.write_text(
        "#!/bin/sh\n"
        'for arg in "$@"; do\n'
        '  [ "$arg" = "--require-default-session-v2" ] && exit 2\n'
        "done\n"
        '[ "$1" = "--version" ] && echo 0.0.0-fake\n'
        "exit 0\n",
        encoding="utf-8",
    )
    fake_cli.chmod(0o755)
    backend = UseOrLoseBackend(
        BackendOptions(useorlose_path=str(fake_cli), data_dir=str(selected.path), selected_store=selected)
    )
    from useorlose_gui.backend import BackendError

    with pytest.raises(BackendError):
        backend.init_year(year=2026, leave_year_start="2026-01-11", annual_accrual=6)
    # Store-independent reads still work without the guard.
    assert backend.version() == "0.0.0-fake"


def test_export_identity_outside_inside_and_stale(tmp_path, monkeypatch):
    """CR-M04/CR-H03: valid-stamp outside export succeeds; inside export is
    refused with the destination untouched; a stale stamp refuses outside
    export and leaves the existing archive unchanged."""
    import shutil

    from useorlose.default_store import select_store
    from useorlose_gui.backend import BackendError

    cli_path = shutil.which("use-or-lose")
    if cli_path is None:
        candidate = ROOT / ".venv/bin/use-or-lose"
        if not candidate.is_file():
            pytest.skip("use-or-lose backend executable unavailable on this runner")
        cli_path = str(candidate)
    for name in ("LOCALAPPDATA", "XDG_DATA_HOME", "HOME", "USE_OR_LOSE_MCP_DATA_DIR"):
        monkeypatch.delenv(name, raising=False)
    parent = tmp_path / "data"
    monkeypatch.setenv("XDG_DATA_HOME", str(parent))
    monkeypatch.setenv("HOME", str(tmp_path / "home"))

    selected = select_store()
    assert selected.write_error is None

    def backend():
        return UseOrLoseBackend(
            BackendOptions(useorlose_path=cli_path, data_dir=str(selected.path), selected_store=selected)
        )

    backend().init_year(year=2026, leave_year_start="2026-01-11", annual_accrual=6, annual_start=90.0, sick_start=20.0)

    # Outside export with the valid stamp succeeds.
    archive = tmp_path / "outside" / "backup.json"
    archive.parent.mkdir()
    backend().run_text(["export-data", "--output", str(archive)])
    assert archive.is_file()

    # Inside export is refused and the live destination stays untouched.
    inside = selected.path / "backup.json"
    inside.write_text("untouched", encoding="utf-8")
    with pytest.raises(BackendError):
        backend().run_text(["export-data", "--output", str(inside)])
    assert inside.read_text(encoding="utf-8") == "untouched"

    # A stale stamp refuses an outside export and preserves the archive.
    before = archive.read_bytes()
    selected.path.rename(tmp_path / "moved-away")
    try:
        with pytest.raises(BackendError):
            backend().run_text(["export-data", "--output", str(archive)])
    finally:
        (tmp_path / "moved-away").rename(selected.path)
    assert archive.read_bytes() == before
