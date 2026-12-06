"""Selected-store safety (SR-01..04): only the current Use or Lose folder.

The application must never look for, warn about, or touch former-name
folders or adoption artifacts, even when they are present, malformed or
inaccessible. These sentinel names exist only in tests.
"""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
from typer.testing import CliRunner

from useorlose import default_store
from useorlose.cli import app
from useorlose.config import get_default_data_dir
from useorlose.default_store import Selection, select_store

SENTINELS = (
    "fedleave",
    ".fedleave.lock",
    ".use-or-lose-adoption.lock",
    ".use-or-lose-adoption.json",
)


def cli(*args, env=None):
    result = CliRunner().invoke(app, list(args), env=env)
    return result


def default_parent(monkeypatch, tmp_path, *, home_root=None):
    """Point the platform default at a scratch parent with no XDG/HOME leaks."""
    root = home_root or tmp_path / "home"
    for name in ("LOCALAPPDATA", "XDG_DATA_HOME", "HOME", "USE_OR_LOSE_MCP_DATA_DIR"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("XDG_DATA_HOME", str(root / "xdg"))
    monkeypatch.setenv("HOME", str(root / "home"))
    return root / "xdg"


def probe_instrument(monkeypatch, within: Path):
    """Record filesystem calls touching a sentinel name inside `within`, and
    any enumeration of `within` itself."""
    seen = []

    def match(path):
        raw = os.fspath(path)
        candidate = Path(raw)
        if not candidate.is_absolute():
            components = raw.split(os.sep)
            return components
        try:
            candidate.relative_to(within)
        except ValueError:
            return ()
        return raw.split(os.sep)

    def record(name):
        def wrapper(original):
            def inner(path, *args, **kwargs):
                components = match(path)
                for sentinel in SENTINELS:
                    if sentinel in components:
                        seen.append((name, os.fspath(path), sentinel))
                return original(path, *args, **kwargs)

            return inner

        return wrapper

    import builtins

    for name in ("open", "stat", "lstat"):
        original = getattr(os, name)
        monkeypatch.setattr(os, name, record(name)(original))
    original_listdir = os.listdir

    def listdir(path="."):
        for sentinel in SENTINELS:
            if sentinel in match(path):
                seen.append(("listdir", os.fspath(path), sentinel))
        raw_path = os.fspath(path)
        if Path(raw_path).is_absolute():
            try:
                Path(raw_path).relative_to(within)
                if Path(raw_path) == within:
                    seen.append(("listdir-parent", raw_path, ""))
            except ValueError:
                pass
        return original_listdir(path)

    monkeypatch.setattr(os, "listdir", listdir)
    original_scandir = os.scandir

    def scandir(path="."):
        raw_path = os.fspath(path)
        for sentinel in SENTINELS:
            if sentinel in match(raw_path):
                seen.append(("scandir", raw_path, sentinel))
        if Path(raw_path).is_absolute():
            try:
                Path(raw_path).relative_to(within)
                if Path(raw_path) == within:
                    seen.append(("scandir-parent", raw_path, ""))
            except ValueError:
                pass
        return original_scandir(path)

    monkeypatch.setattr(os, "scandir", scandir)
    builtins_open = builtins.open

    def open_tracked(file, *args, **kwargs):
        for sentinel in SENTINELS:
            if sentinel in match(file):
                seen.append(("builtins.open", os.fspath(file), sentinel))
        return builtins_open(file, *args, **kwargs)

    monkeypatch.setattr(builtins, "open", open_tracked)
    return seen


def seed_store(store_dir: Path, year=2026):
    """A minimal valid one-year store rooted at the given directory."""
    from leave_year_support import store as create_store

    return create_store(store_dir, year=year)


class TestNoDetection:
    def test_reads_and_writes_never_probe_former_names(self, monkeypatch, tmp_path):
        parent = default_parent(monkeypatch, tmp_path)
        # Populate the current default and litter the parent with sentinels.
        seed_store(parent / "use-or-lose")
        for sentinel in SENTINELS:
            (parent / sentinel).mkdir(exist_ok=True) if sentinel not in (
                ".fedleave.lock",
                ".use-or-lose-adoption.lock",
                ".use-or-lose-adoption.json",
            ) else (parent / sentinel).write_text("opaque", encoding="utf-8")
        seen = probe_instrument(monkeypatch, within=parent)

        listed = cli("years", "--json")
        assert listed.exit_code == 0, listed.output
        payload = json.loads(listed.output)
        assert any(row["leave_year"] == 2026 for row in payload["years"])
        assert not seen, f"filesystem probed a former-name path: {seen}"
        scans = [entry for entry in seen if entry[0] in ("listdir-parent", "scandir-parent")]
        assert not scans, f"parent directory was enumerated during selection: {scans}"

    def test_empty_default_reports_no_years_and_creates_nothing(self, monkeypatch, tmp_path):
        parent = default_parent(monkeypatch, tmp_path)
        parent.mkdir(parents=True)
        (parent / ".fedleave.lock").write_text("opaque", encoding="utf-8")
        listed = cli("years", "--json")
        assert listed.exit_code == 0, listed.output
        payload = json.loads(listed.output)
        assert payload["years"] == []
        assert list(parent.rglob("*")) == [parent / ".fedleave.lock"]

    def test_first_write_never_probes_former_names_or_scans_the_parent(self, monkeypatch, tmp_path):

        parent = default_parent(monkeypatch, tmp_path)
        parent.mkdir(parents=True)
        for sentinel in SENTINELS:
            (parent / sentinel).mkdir(exist_ok=True) if sentinel not in (
                ".fedleave.lock",
                ".use-or-lose-adoption.lock",
                ".use-or-lose-adoption.json",
            ) else (parent / sentinel).write_text("opaque", encoding="utf-8")
        seen = probe_instrument(monkeypatch, within=parent)

        created = cli(
            "init",
            "--year",
            "2026",
            "--leave-year-start",
            "2026-01-11",
            "--annual-accrual",
            "6",
            "--annual-start",
            "90",
            "--sick-start",
            "20",
        )
        assert created.exit_code == 0, created.output
        assert (parent / "use-or-lose" / "leave_years" / "2026.json").is_file()
        assert not seen, f"former-name probe or parent scan during a first write: {seen}"
        scans = [entry for entry in seen if entry[0] in ("listdir-parent", "scandir-parent")]
        assert not scans, f"parent directory was enumerated during selection: {scans}"

    def test_instrumentation_records_a_direct_former_name_scan(self, monkeypatch, tmp_path):
        parent = default_parent(monkeypatch, tmp_path)
        parent.mkdir(parents=True)
        (parent / "fedleave").mkdir()
        seen = probe_instrument(monkeypatch, within=parent)
        os.scandir(parent / "fedleave").close()
        os.listdir(parent / "fedleave")
        assert ("scandir", str(parent / "fedleave"), "fedleave") in seen
        assert ("listdir", str(parent / "fedleave"), "fedleave") in seen

    def test_select_store_returns_the_current_leaf_only(self, monkeypatch, tmp_path):
        default_parent(monkeypatch, tmp_path)
        selected = select_store()
        assert isinstance(selected, Selection)
        assert selected.path == get_default_data_dir(None)
        assert selected.write_error is None


class TestUnsafeCurrentPath:
    def test_file_at_the_current_leaf_is_rejected(self, monkeypatch, tmp_path):
        parent = default_parent(monkeypatch, tmp_path)
        parent.mkdir(parents=True)
        (parent / "use-or-lose").write_text("not a directory", encoding="utf-8")
        result = cli("years", "--json")
        assert result.exit_code != 0
        assert "UNSAFE_DEFAULT_STORE" in result.output

    def test_symlink_at_the_current_leaf_is_rejected(self, monkeypatch, tmp_path):
        parent = default_parent(monkeypatch, tmp_path)
        elsewhere = tmp_path / "elsewhere"
        elsewhere.mkdir()
        parent.mkdir(parents=True)
        (parent / "use-or-lose").symlink_to(elsewhere)
        result = cli("years", "--json")
        assert result.exit_code != 0
        assert "UNSAFE_DEFAULT_STORE" in result.output

    @pytest.mark.skipif(os.name == "nt", reason="POSIX permissions")
    def test_unreadable_current_leaf_is_rejected(self, monkeypatch, tmp_path):
        parent = default_parent(monkeypatch, tmp_path)
        leaf = parent / "use-or-lose"
        leaf.mkdir(parents=True)
        leaf.chmod(0o000)
        try:
            result = cli("years", "--json")
        finally:
            leaf.chmod(0o700)
        assert result.exit_code != 0
        assert "UNSAFE_DEFAULT_STORE" in result.output

    def test_missing_parent_read_creates_nothing(self, monkeypatch, tmp_path):
        parent = default_parent(monkeypatch, tmp_path)
        assert cli("years", "--json").exit_code == 0
        assert not parent.exists()


class TestLeafLockAndRecovery:
    def test_reads_and_previews_create_no_artifacts(self, monkeypatch, tmp_path):
        parent = default_parent(monkeypatch, tmp_path)
        seed_store(parent / "use-or-lose")
        before = {path.name for path in (parent / "use-or-lose").rglob("*")}
        assert cli("years", "--json").exit_code == 0
        assert cli("balance", "--year", "2026", "--json").exit_code == 0
        after = {path.name for path in (parent / "use-or-lose").rglob("*")}
        assert before == after
        assert not (parent / "use-or-lose.lock").exists()

    @pytest.mark.skipif(
        os.name == "nt", reason="Linux namespace-gate semantics; native Windows evidence is a separate gate"
    )
    def test_contending_writer_waits_at_the_current_leaf_gate(self, monkeypatch, tmp_path):
        """CR-R6: the deterministic oracle — a held current-leaf gate makes the
        contender exit 75 after the configured timeout, and the same command
        completes immediately once the gate is free."""
        parent = default_parent(monkeypatch, tmp_path)
        leaf = parent / "use-or-lose"
        leaf.mkdir(parents=True)
        release = tmp_path / "release"
        env = {
            **os.environ,
            "XDG_DATA_HOME": str(parent),
            "HOME": str(tmp_path / "home"),
            "USE_OR_LOSE_MCP_DATA_DIR": "",
            "FEDLEAVE_LOCK_TIMEOUT": "1",
        }
        holder = subprocess.Popen(
            [
                sys.executable,
                "-c",
                (
                    "import sys, time\n"
                    "from pathlib import Path\n"
                    "from useorlose.default_store import store_namespace\n"
                    "release = Path(sys.argv[2])\n"
                    "with store_namespace(Path(sys.argv[1]), exclusive=True):\n"
                    "    print('ready', flush=True)\n"
                    "    deadline = time.monotonic() + 30\n"
                    "    while not release.exists() and time.monotonic() < deadline:\n"
                    "        time.sleep(0.02)\n"
                ),
                str(leaf),
                str(release),
            ],
            stdout=subprocess.PIPE,
            text=True,
        )
        assert holder.stdout.readline().strip() == "ready"
        try:
            result = cli("years", "--json", env=env)
            assert result.exit_code == 75, result.output
        finally:
            release.touch()
            holder.wait(timeout=30)
        # Control: with the gate free the identical command succeeds.
        control = cli("years", "--json", env=env)
        assert control.exit_code == 0, control.output

    def test_explicit_wins_over_mcp_and_default(self, monkeypatch, tmp_path):
        parent = default_parent(monkeypatch, tmp_path)
        seed_store(parent / "mcp", year=2027)
        explicit = tmp_path / "explicit"
        seed_store(explicit, year=2028)
        monkeypatch.setenv("USE_OR_LOSE_MCP_DATA_DIR", str(parent / "mcp"))

        listed = cli("years", "--json")
        assert listed.exit_code == 0
        assert [row["leave_year"] for row in json.loads(listed.output)["years"]] == [2027]

        listed = cli("years", "--json", "--data-dir", str(explicit))
        assert listed.exit_code == 0
        assert [row["leave_year"] for row in json.loads(listed.output)["years"]] == [2028]
        assert sorted(path.name for path in (parent / "mcp").iterdir()) == ["config.json", "leave_years"]

    def test_store_independent_commands_never_enter_the_gate(self, monkeypatch, tmp_path):
        default_parent(monkeypatch, tmp_path)
        calls = []

        def explode(*args, **kwargs):
            calls.append(args)
            raise AssertionError("store-independent command entered the store gate")

        import useorlose.locking as locking_module

        monkeypatch.setattr(default_store, "store_namespace", explode)
        monkeypatch.setattr(locking_module, "store_namespace", explode)
        for args in (
            ("--help",),
            ("help",),
            ("--version",),
            ("types", "--which", "categories"),
        ):
            result = cli(*args)
            assert result.exit_code == 0, (args, result.output)
        assert not calls
