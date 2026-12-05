"""SC1 scratch-only process harness for the desktop default-store adoption.

Native and fault-injected coverage runs against scratch directories only.

Native runner availability (host report):
- Linux: native subprocess + file-lock behavior available on this host.
- Windows: not available locally; ADOPT-09's Windows sharing/rename proof
  must run on CI or the owner's Windows machine.
- macOS: out of scope per owner sign-off A3.
"""

import base64
import errno
import hashlib
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

import portalocker
import pytest
from typer.testing import CliRunner

from useorlose import default_store as store
from useorlose.cli import app

REPO = Path(__file__).resolve().parents[1]
HARNESS_MODE = "--adoption-harness"
LINUX = pytest.mark.skipif(sys.platform != "linux", reason="Linux native namespace and intent backend")


def tree_hash(root: Path) -> dict[str, str]:
    """SHA-256 of every file under root, keyed by relative POSIX path."""
    return {
        p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in sorted(root.rglob("*"))
        if p.is_file()
    }


def _harness_main() -> None:
    """Subprocess mode: write a payload file, hold a lock file open, and wait
    on a barrier file before exiting. Used to emulate a live legacy/new
    writer during adoption proofs."""
    args = sys.argv[sys.argv.index(HARNESS_MODE) + 1 :]
    payload, lock, barrier = (Path(v) for v in args[:3])
    mode = args[3]
    if mode == "hold":
        with portalocker.Lock(lock):
            payload.write_text(json.dumps({"pid": os.getpid(), "ready": True}))
            _wait(barrier)
        return

    original = portalocker.Lock

    class PausedLock(original):
        def _get_fh(self):
            if mode == "before-open":
                payload.touch()
                _wait(barrier)
            fh = super()._get_fh()
            if mode == "opened":
                payload.write_text(str(os.fstat(fh.fileno()).st_ino))
                _wait(barrier)
            return fh

    if os.environ.get("SC1_ARCHIVED_LOCK_PROOF"):
        source = subprocess.check_output(["git", "show", "4ece606^:src/fedleave/locking.py"], cwd=REPO)
        archived = {}
        exec(compile(source, "4ece606^:src/fedleave/locking.py", "exec"), archived)
        portalocker.Lock = PausedLock
        guard = archived["datastore_lock"](lock.parent)
    else:
        lock.parent.mkdir(parents=True, exist_ok=True)
        guard = PausedLock(lock)
    try:
        with guard:
            # Like the archived callbacks, address the original pathname after
            # acquisition rather than verifying the lock still belongs there.
            lock.parent.mkdir(exist_ok=True)
            (lock.parent / "queued-write").write_text("old pathname used")
    except FileNotFoundError:
        sys.exit(19)


def spawn_holder(payload: Path, lock: Path, barrier: Path, mode="hold") -> subprocess.Popen:
    return subprocess.Popen(
        [sys.executable, __file__, HARNESS_MODE, str(payload), str(lock), str(barrier), mode],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )


def _wait(path, worker=None):
    deadline = time.monotonic() + 15
    while not path.exists():
        if worker is not None and worker.poll() is not None:
            raise AssertionError(worker.communicate())
        if time.monotonic() > deadline:
            raise AssertionError(f"Timed out waiting for {path}")
        time.sleep(0.02)


def _stop(worker):
    if worker.poll() is None:
        worker.kill()
    worker.communicate(timeout=15)


@pytest.mark.skipif(
    sys.platform == "win32",
    reason="SC1-GATE-09: scratch harness stats and hashes live lock files; Windows native exclusion/durability proof is pending.",
)
def test_harness_self_check(tmp_path):
    """Two holders rendezvous on barriers; payload hashes stay stable and the
    seams behave the same way the ADOPT-09 process cases will drive them."""
    payload_a = tmp_path / "a.json"
    payload_b = tmp_path / "b.json"
    lock_a = tmp_path / "leaf-a.lock"
    lock_b = tmp_path / "leaf-b.lock"
    barrier_a = tmp_path / "barrier-a"
    barrier_b = tmp_path / "barrier-b"

    holder_a = spawn_holder(payload_a, lock_a, barrier_a)
    holder_b = spawn_holder(payload_b, lock_b, barrier_b)

    try:
        _wait(payload_a, holder_a)
        _wait(payload_b, holder_b)
        assert lock_a.exists() and lock_b.exists()
        before = tree_hash(tmp_path)
        barrier_a.touch()
        barrier_b.touch()
        assert holder_a.wait(timeout=30) == 0
        assert holder_b.wait(timeout=30) == 0
    finally:
        _stop(holder_a)
        _stop(holder_b)
    after = tree_hash(tmp_path)

    # Payload bytes never change; never unlink a live lock file.
    for name, digest in before.items():
        if name.endswith(".json"):
            assert after.get(name) == digest


@pytest.fixture
def roots(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path))
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    for name in ("USE_OR_LOSE_MCP_DATA_DIR", store.SESSION, store.SESSION_STAMP, store.WRITE_DENIAL):
        monkeypatch.delenv(name, raising=False)
    return tmp_path / store.OLD, tmp_path / store.NEW


@pytest.fixture
def cooperating(monkeypatch):
    # This is NOT a user option. The archived process does not obey the
    # protocol. These tests exercise the gated state machine on real Linux.
    monkeypatch.setattr(store, "_require_cutover_proof", lambda: None)


def _history(path, *, year=2026):
    source = REPO / "android/qa/fixtures"
    fixture = "history-fixture/history-2027" if year == 2026 else "editable-fixture/editable-day-2026"
    shutil.copytree(source / fixture, path)
    (path / "backups").mkdir(exist_ok=True)
    (path / "backups/opaque.bak").write_bytes(b"backup\r\n")
    (path / "unknown").write_bytes(b"\xff\r\n")
    return tree_hash(path)


def _cli(*args, exit_code=0):
    result = CliRunner().invoke(app, list(args))
    assert result.exit_code == exit_code, (result.output, result.exception)
    return result


@pytest.mark.parametrize("new_content", [None, b"", b"current\r\n"])
def test_adopt_01_no_legacy_no_artifacts(roots, new_content):
    old, new = roots
    if new_content is not None:
        new.mkdir()
        if new_content:
            (new / "opaque").write_bytes(new_content)
    before = list(new.parent.iterdir()), tree_hash(new.parent)
    for _ in range(2):
        result = store.select_store()
        assert result.path == new and not result.warning
        assert (list(new.parent.iterdir()), tree_hash(new.parent)) == before
    assert not old.exists()


@LINUX
@pytest.mark.parametrize("command", ["unit-journal", "years", "preview", "export", "dry-run", "blocked", "recovery"])
def test_adopt_02_adoption_precedes_every_read(roots, cooperating, command):
    old, new = roots
    before = _history(old)
    if command in {"unit-journal", "blocked"}:
        (old / "import-recovery.json").write_bytes(b"{}\r\n")
        before = tree_hash(old)
    if command == "recovery":
        restored = base64.b64encode((old / "unknown").read_bytes()).decode()
        (old / "import-recovery.json").write_text(json.dumps({"version": 1, "originals": {"config.json": restored}}))
    inode = old.stat().st_ino
    if command == "unit-journal":
        assert not store.select_store().warning
    elif command == "years":
        assert {r["leave_year"] for r in json.loads(_cli("years", "--json").stdout)["years"]} == {2026, 2027}
    elif command == "preview":
        _cli("init", "--from-year", "2027", "--year", "2028", "--preview", "--json")
    elif command == "export":
        output = new.parent / "backup.json"
        _cli("export-data", "--output", str(output))
        assert set(json.loads(output.read_text())["leave_years"]) == {"2026", "2027"}
    elif command == "dry-run":
        source = new.parent / "backup.json"
        shutil.copyfile(old / "leave_years/2026.json", source)
        assert json.loads(_cli("import-data", "--merge", "--dry-run", "--json", "--input", str(source)).stdout)
    elif command == "blocked":
        assert "RECOVERY_REQUIRED" in _cli("years", "--json", exit_code=8).stdout
    else:
        assert json.loads(_cli("import-data", "--recover", "--json").stdout)["status"] == "recovered"
        before["config.json"] = before["unknown"]
        assert before["config.json"] == hashlib.sha256(base64.b64decode(restored)).hexdigest()
        before[store.LEAF_LOCKS[1]] = hashlib.sha256(b"").hexdigest()
    assert new.stat().st_ino == inode and not old.exists() and tree_hash(new) == before


@LINUX
@pytest.mark.parametrize("command", ["add", "import"])
def test_adopt_03_mutate_adopted_records(roots, cooperating, command):
    old, new = roots
    before = _history(old)
    inode = old.stat().st_ino
    if command == "add":
        _cli("add", "--year", "2026", "--date", "2026-02-01", "--category", "annual", "--used", "1", "--json")
    else:
        archive = new.parent / "input.json"
        ledger = json.loads((old / "leave_years/2026.json").read_bytes())
        ledger["starting_balances"]["annual"] += 1
        archive.write_text(json.dumps(ledger))
        assert (
            json.loads(_cli("import-data", "--overwrite", "--input", str(archive), "--json").stdout)["action"]
            == "applied"
        )
    after = tree_hash(new)
    assert new.stat().st_ino == inode and not old.exists()
    assert after["leave_years/2026.json"] != before.pop("leave_years/2026.json")
    assert all(after[k] == v for k, v in before.items())


@LINUX
@pytest.mark.parametrize("new_kind", ["populated", "literal", "scaffold", "both-empty", "material-only"])
def test_adopt_04_05_collisions_and_scaffolds(roots, cooperating, new_kind):
    old, new = roots
    if new_kind == "both-empty":
        old.mkdir()
        (old / "backups").mkdir()
    else:
        _history(old)
    (old.parent / "unrelated").write_bytes(b"do not touch")
    if new_kind == "populated":
        _history(new, year=2025)
    else:
        new.mkdir()
    if new_kind in {"scaffold", "both-empty"}:
        for directory in store.SCAFFOLD:
            (new / directory).mkdir()
        (new / store.LEAF_LOCKS[1]).touch()
    if new_kind == "material-only":
        (new / "a-sole-backup").write_bytes(b"content")
    winner = old if new_kind in {"literal", "scaffold"} else new
    before = tree_hash(winner)
    inode = winner.stat().st_ino
    if new_kind == "populated":
        assert [r["leave_year"] for r in json.loads(_cli("years", "--json").stdout)["years"]] == [2026]
    else:
        assert not store.select_store().warning
    assert not old.exists() and tree_hash(new) == before and new.stat().st_ino == inode
    assert {path.name for path in new.parent.iterdir()} == {new.name, store.PARENT_LOCK, "unrelated"}
    assert (new.parent / "unrelated").read_bytes() == b"do not touch"
    assert not store.select_store().warning and tree_hash(new) == before


@LINUX
@pytest.mark.parametrize("failure", ["denied", "io", "appeared", "scaffold", "detach"])
def test_adopt_06_preservation_and_retry(roots, cooperating, monkeypatch, failure):
    old, new = roots
    before = _history(old)
    if failure == "detach":
        _history(new, year=2025)
    if failure == "scaffold":
        new.mkdir()
        (new / "backups").mkdir()
    native = store._rename

    def fail(parent, src, dst):
        if src == old.name:
            if failure == "appeared":
                new.mkdir()
                (new / "raced").write_bytes(b"unclobbered")
            else:
                raise OSError(errno.EIO if failure == "io" else errno.EACCES, "injected rename failure")
        native(parent, src, dst)

    with monkeypatch.context() as m:
        m.setattr(store, "_rename", fail)
        result = _cli("years", "--json")
        assert json.loads(result.stdout)["years"] is not None
        assert all(str(p) in result.stderr for p in (old, new)) and "explicitly" in result.stderr
    assert tree_hash(old) == before
    marker = json.loads(old.with_name(store.INTENT).read_bytes())
    assert marker["action"] == ("detach" if failure == "detach" else "adopt") and marker["phase"] == "intent"
    if failure in {"appeared", "detach"}:
        assert "Prior intent protects" in store.select_store().warning
        assert tree_hash(old) == before
        shutil.rmtree(new)
    if failure == "scaffold":
        assert (new / "backups").is_dir()
    assert not store.select_store().warning and tree_hash(new) == before and not old.exists()


@LINUX
@pytest.mark.parametrize("fault", ["publish", "parent-sync"])
def test_adopt_06_failed_durability_refuses_default_writes(roots, cooperating, monkeypatch, fault):
    old, new = roots
    before = _history(old)
    archive = old / "leave_years/2026.json"
    if fault == "publish":
        monkeypatch.setattr(store.os, "replace", lambda *a, **k: (_ for _ in ()).throw(OSError("intent publish fault")))
    else:
        fsync = os.fsync

        def sync(fd):
            if os.fstat(fd).st_ino == new.parent.stat().st_ino:
                raise OSError("intent namespace sync fault")
            fsync(fd)

        monkeypatch.setattr(store.os, "fsync", sync)
    assert json.loads(_cli("years", "--json").stdout)["years"] == []
    assert "DEFAULT_STORE_WRITE_REFUSED" in _cli("import-data", "--input", str(archive), "--json", exit_code=8).stdout
    assert "DEFAULT_STORE_WRITE_REFUSED" in _cli("import-data", "--recover", "--json", exit_code=8).stdout
    assert tree_hash(old) == before and not new.exists()


@LINUX
def test_adopt_06_successful_fallback_write_never_turns_failed_move_into_purge(roots, cooperating, monkeypatch):
    old, new = roots
    before = _history(old)
    with monkeypatch.context() as m:

        def denied(*args):
            raise PermissionError("rename denied")

        m.setattr(store, "_rename", denied)
        _cli("import-data", "--input", str(old / "leave_years/2026.json"), "--json")
    assert "Prior intent protects" in _cli("years", "--json").stderr
    assert tree_hash(old) == before and (new / "leave_years/2026.json").exists()


@pytest.mark.parametrize("leaf", ["new", "old"])
@pytest.mark.parametrize("kind", ["file", "link", "broken", "unreadable", "junction"])
def test_adopt_07_unsafe_roots_stay_untouched(roots, leaf, kind):
    if kind == "junction" and sys.platform != "win32" or kind == "unreadable" and os.name == "nt":
        pytest.skip("Native root kind not available")
    old, new = roots
    unsafe, other = (new, old) if leaf == "new" else (old, new)
    target = unsafe.with_name("link-target")
    other.mkdir()
    if kind == "file":
        unsafe.write_bytes(b"not a directory")
    elif kind in {"link", "broken"}:
        if kind == "link":
            target.mkdir()
        try:
            unsafe.symlink_to(target, target_is_directory=True)
        except OSError:
            pytest.skip("Symlink privilege not available")
    elif kind == "junction":
        target.mkdir()
        subprocess.run(["cmd", "/c", "mklink", "/J", str(unsafe), str(target)], check=True)
    else:
        unsafe.mkdir()
        unsafe.chmod(0)
    try:
        before = unsafe.lstat()
        result = store.select_store()
        assert result.warning and not result.writable and result.safe == (leaf == "old")
        assert os.path.samestat(before, unsafe.lstat()) and other.is_dir()
    finally:
        if kind == "unreadable":
            unsafe.chmod(0o700)


@LINUX
def test_adopt_07_marker_and_replaced_identity_not_inherited(roots, cooperating, monkeypatch):
    old, new = roots
    _history(old)
    marker = old.with_name(store.INTENT)
    original = store._publish

    def swap(parent, intent):
        original(parent, intent)
        old.rename(old.with_name("original"))
        old.mkdir()
        (old / "different").touch()

    with monkeypatch.context() as m:
        m.setattr(store, "_publish", swap)
        result = store.select_store()
    assert "identity changed" in result.warning and not result.writable
    before = tree_hash(old.parent)
    assert not store.select_store().writable and tree_hash(old.parent) == before
    marker.write_bytes(b'{"version": 999}\r\n')
    assert "Invalid adoption intent" in store.select_store().warning
    assert marker.read_bytes() == b'{"version": 999}\r\n' and not new.exists()


@pytest.fixture
def gui_child(monkeypatch):
    from useorlose_gui import backend

    # Use the real CLI and GUI environment construction without depending on
    # discovery of an installed bundle. No cutover seam is set in the child.
    monkeypatch.setattr(backend, "find_useorlose", lambda _: Path(sys.executable))
    run = backend.UseOrLoseBackend._run_command

    def python_module(self, command, **kwargs):
        return run(self, [command[0], "-m", "useorlose", *command[1:]], **kwargs)

    monkeypatch.setattr(backend.UseOrLoseBackend, "_run_command", python_module)
    return lambda selection: backend.UseOrLoseBackend(backend.BackendOptions(selected_store=selection))


@LINUX
@pytest.mark.parametrize(
    "change",
    ["none", "legacy-absent", "legacy-replaced", "parent-replaced", "intent-missing", "intent-changed", "new-replaced"],
)
def test_inherited_gui_write_rechecks_durable_protection(roots, gui_child, change):
    from useorlose_gui.backend import BackendError

    old, new = roots
    old_hash = _history(old)
    _history(new, year=2025)
    selected = store.select_store()
    assert selected.writable and "Automatic cutover is blocked" in selected.warning
    child = gui_child(selected)
    intent = new.with_name(store.INTENT)
    keeper = old.with_name("original")
    if change == "parent-replaced":
        # A copied intent cannot authorize a write in another parent, even if
        # both roots still have their original identities.
        parent = new.parent
        retained_parent = parent.rename(parent.with_name(parent.name + "-original"))
        parent.mkdir()
        for path in (old, new, intent):
            (retained_parent / path.name).rename(path)
    elif change in {"legacy-absent", "legacy-replaced"}:
        old.rename(keeper)
        if change == "legacy-replaced":
            _history(old, year=2025)
    elif change == "new-replaced":
        new.rename(new.with_name("original-new"))
        _history(new, year=2025)
    elif change == "intent-missing":
        intent.unlink()
    elif change == "intent-changed":
        raw = json.loads(intent.read_bytes())
        raw["attempt"] = "0" * 32 if raw["attempt"] != "0" * 32 else "1" * 32
        intent.write_text(json.dumps(raw))

    before = tree_hash(new.parent)
    args = ["add", "--year", "2026", "--date", "2026-02-01", "--category", "annual", "--used", "1", "--json"]
    if change in {"none", "legacy-absent"}:
        child.run_json(args)
        assert tree_hash(new.parent)["use-or-lose/leave_years/2026.json"] != before["use-or-lose/leave_years/2026.json"]
        assert tree_hash(keeper if change == "legacy-absent" else old) == old_hash
        assert tree_hash(new.parent)[store.INTENT] == before[store.INTENT]
    else:
        assert child.leave_years()["years"]  # safe reads do not retry adoption or require valid protection
        for write in (
            lambda: child.run_json(args),
            lambda: child.apply_import("input.json", "--merge", "fingerprint"),
            child.recover_import,
            lambda: child.run_text(["export-data", "--output", str(new / "export.json")], readonly=True),
        ):
            with pytest.raises(BackendError, match=r"Fallback\s+writes are refused") as failure:
                write()
            assert all(str(path) in str(failure.value) for path in (old, new))
        assert tree_hash(new.parent) == before


@LINUX
@pytest.mark.parametrize("protected", [False, True])
def test_inherited_gui_write_binds_first_created_root(roots, gui_child, protected):
    old, new = roots
    old_hash = _history(old) if protected else {}
    if not protected:
        # Also exercise the absent platform parent path.
        new.parent.rmdir()
    selected = store.select_store()
    assert selected.writable and not new.exists()

    gui_child(selected).run_text(["init", "--year", "2026", "--leave-year-start", "2026-01-11"])
    # Calendar rebuilds its backend after the first write. The identity of the
    # newly created root survives that rebuild, not just the first process.
    assert gui_child(selected).set_day("2026-02-01", {"annual": -1})
    assert tree_hash(old) == old_hash


@LINUX
def test_inherited_gui_write_requires_a_compatible_backend(roots, gui_child, monkeypatch):
    from useorlose_gui.backend import BackendError, UseOrLoseBackend

    old, new = roots
    _history(old)
    _history(new, year=2025)
    child = gui_child(store.select_store())
    before = tree_hash(new.parent)
    # Model an older option parser that ignores the session environment.
    code = """
import click
from pathlib import Path

@click.group()
def app():
    pass

@app.command()
@click.option('--data-dir')
def mutate(data_dir):
    Path(data_dir, 'unexpected-write').touch()

app()
"""

    def older_backend(self, command, **kwargs):
        return subprocess.run(
            [sys.executable, "-c", code, *command[1:]], capture_output=True, text=True, timeout=15, **kwargs
        )

    monkeypatch.setattr(UseOrLoseBackend, "_run_command", older_backend)
    with pytest.raises(BackendError, match=store.SESSION_OPTION):
        child.run_text(["mutate"])
    assert tree_hash(new.parent) == before


def _worker(code):
    return subprocess.Popen(
        [sys.executable, "-c", code],
        env={**os.environ, "PYTHONPATH": str(REPO / "src")},
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )


_PROCESS_SETUP = "from useorlose import default_store as s; s._require_cutover_proof = lambda: None; "


@LINUX
@pytest.mark.parametrize("interrupt", ["before-switched", "after-detach", "before-rmdir", "after-rmdir"])
def test_adopt_08_restart_cleanup_only_the_original_detached_root(roots, interrupt):
    old, new = roots
    _history(old)
    before = _history(new, year=2025)
    unrelated = new.with_name("unrelated")
    unrelated.mkdir()
    (unrelated / "keep").touch()
    (old / "link").symlink_to(unrelated, target_is_directory=True)
    code = {
        "before-switched": "publish = s._publish; s._publish = lambda fd, marker: s.os._exit(70) if marker.phase == 'switched' else publish(fd, marker); ",
        "after-detach": "s._purge = lambda *a, **k: s.os._exit(70); ",
        "before-rmdir": "s.os.rmdir = lambda *a, **k: s.os._exit(70); ",
        "after-rmdir": "s.os.unlink_old = s.os.unlink; s.os.unlink = lambda n, **k: s.os._exit(70) if n == s.INTENT else s.os.unlink_old(n, **k); ",
    }[interrupt]
    if interrupt == "before-rmdir":
        # Stop at the final private entry, not at a descendant.
        code = "s.os.rmdir_old = s.os.rmdir; s.os.rmdir = lambda n, **k: s.os._exit(70) if n.startswith('.use-or-lose-detach-') else s.os.rmdir_old(n, **k); "
    process = _worker(_PROCESS_SETUP + code + "s.select_store()")
    assert process.wait(timeout=15) == 70, process.communicate()
    assert not old.exists()
    old.mkdir()
    (old / "replacement").write_bytes(b"must survive every restart")
    for _ in range(2):
        process = _worker(_PROCESS_SETUP + "print(s.select_store().warning)")
        stdout, stderr = process.communicate(timeout=15)
        assert process.returncode == 0 and "was preserved" in stdout, (stdout, stderr)
        assert (old / "replacement").read_bytes() == b"must survive every restart"
        assert not list(old.parent.glob(".use-or-lose-detach-*"))
        assert (unrelated / "keep").exists() and tree_hash(new) == before


@LINUX
def test_adopt_07_private_cleanup_failure_cannot_delete_a_replacement(roots, cooperating, monkeypatch):
    old, new = roots
    before = _history(old)
    new_hash = _history(new, year=2025)
    with monkeypatch.context() as m:

        def fail(*a, **k):
            raise OSError("injected incomplete cleanup")

        m.setattr(store, "_purge", fail)
        result = store.select_store()
    assert "incomplete cleanup" in result.warning and result.writable
    (private,) = old.parent.glob(".use-or-lose-detach-*")
    retained = private.rename(old.with_name("retained"))
    private.mkdir()
    (private / "replacement").touch()
    result = store.select_store()
    assert "unrelated identity" in result.warning and not result.writable
    assert not old.exists() and (private / "replacement").exists()
    assert tree_hash(retained) == before and tree_hash(new) == new_hash


@LINUX
def test_adopt_09_explicit_prelock_path_change_aborts_existing_invocation(roots, cooperating):
    old, new = roots
    before = _history(old)
    ready, release = old.with_name("ready"), old.with_name("release")
    worker = _worker(
        f"""
import time
from pathlib import Path
from useorlose import locking
from useorlose.cli import app

stamp = locking.explicit_root_stamp
def pause(path):
    value = stamp(path)
    Path({str(ready)!r}).touch()
    while not Path({str(release)!r}).exists():
        time.sleep(0.02)
    return value

locking.explicit_root_stamp = pause
app(['years', '--json', '--data-dir', {str(old)!r}])
"""
    )
    try:
        _wait(ready, worker)
        assert not store.select_store().warning
        release.touch()
        stdout, stderr = worker.communicate(timeout=15)
        assert worker.returncode == 8 and "Selected directory changed while waiting" in stdout, (stdout, stderr)
        assert not old.exists() and tree_hash(new) == before
    finally:
        _stop(worker)


@LINUX
def test_adopt_09_candidate_and_leaf_exclusion(roots, cooperating, monkeypatch):
    old, new = roots
    before = _history(old)
    ready, release = old.with_name("ready"), old.with_name("release")
    monkeypatch.setenv("FEDLEAVE_LOCK_TIMEOUT", ".15")
    worker = spawn_holder(ready, old / store.LEAF_LOCKS[0], release)
    try:
        _wait(ready, worker)
        assert "lock wait timed out" in store.select_store().warning
        assert not new.exists()
        assert tree_hash(old) == {**before, store.LEAF_LOCKS[0]: hashlib.sha256(b"").hexdigest()}
    finally:
        release.touch()
        assert worker.wait(timeout=15) == 0
        _stop(worker)

    # An explicit candidate lease blocks adoption before there is a current
    # leaf lock. Do not take the parent while holding a leaf lock.
    with store.store_namespace(old):
        worker = _worker(_PROCESS_SETUP + "print(s.select_store().warning)")
        out, err = worker.communicate(timeout=15)
        assert "lock wait timed out" in out, (out, err)
        assert not new.exists()

    new.mkdir()
    release.unlink()
    ready.unlink()
    worker = spawn_holder(ready, new / store.LEAF_LOCKS[1], release)
    try:
        _wait(ready, worker)
        assert "lock wait timed out" in store.select_store().warning
        assert old.is_dir() and (new / store.LEAF_LOCKS[1]).exists()
    finally:
        release.touch()
        assert worker.wait(timeout=15) == 0
        _stop(worker)

    monkeypatch.setenv("FEDLEAVE_LOCK_TIMEOUT", "5")
    inode = old.stat().st_ino
    workers = [_worker(_PROCESS_SETUP + "from useorlose.cli import app; app(['years', '--json'])") for _ in range(2)]
    try:
        for worker in workers:
            out, err = worker.communicate(timeout=15)
            assert worker.returncode == 0 and not err and len(json.loads(out)["years"]) == 2, (out, err)
        assert new.stat().st_ino == inode and not old.exists()
    finally:
        for worker in workers:
            _stop(worker)


@LINUX
@pytest.mark.parametrize("mode", ["opened", "before-open"])
def test_adopt_09_archived_interleaving_blocks_release(roots, mode):
    old, new = roots
    before = _history(old)
    lock = old / store.LEAF_LOCKS[0]
    ready, release = old.with_name("ready"), old.with_name("release")
    worker = spawn_holder(ready, lock, release, mode)
    try:
        _wait(ready, worker)
        result = store.select_store()  # No proof seam: production must preserve.
        assert "Automatic cutover is blocked" in result.warning and result.writable
        assert not new.exists() and all(tree_hash(old)[k] == v for k, v in before.items())
        # Negative native proof on scratch: do the forbidden cutover with
        # flock held across rename, then show why this lock is not sufficient.
        with portalocker.Lock(lock), store._directory(old.parent) as parent:
            if mode == "opened":
                assert int(ready.read_text()) == lock.stat().st_ino
            store._rename(parent, store.OLD, store.NEW)
            release.touch()
        assert worker.wait(timeout=15) == (0 if mode == "opened" else 19), worker.communicate()
        assert (old / "queued-write").exists() == (mode == "opened")
        assert not (new / "queued-write").exists()
        assert all(tree_hash(new)[k] == v for k, v in before.items())
    finally:
        _stop(worker)


@LINUX
@pytest.mark.parametrize("action", ["adopt", "detach"])
def test_adopt_09_native_no_clobber_of_raced_destination(roots, cooperating, monkeypatch, action):
    old, new = roots
    before = _history(old)
    if action == "detach":
        _history(new, year=2025)
    native = store._rename

    def race(parent, src, dst):
        target = old.with_name(dst)
        runner = _worker(f"from pathlib import Path; p=Path({str(target)!r}); p.mkdir()")
        assert runner.wait(timeout=15) == 0, runner.communicate()
        # Linux plain rename would replace this empty directory. NOREPLACE
        # must reject it in-kernel, even after the final application recheck.
        native(parent, src, dst)

    monkeypatch.setattr(store, "_rename", race)
    assert "File exists" in store.select_store().warning
    assert old.is_dir() and tree_hash(old) == before
    assert new.exists() if action == "adopt" else len(list(old.parent.glob(".use-or-lose-detach-*"))) == 1


@pytest.mark.parametrize(
    "mode", ["--help", "help", "--version", "types", "discovery", "leaf-help", "update", "mcp", "explicit"]
)
def test_adopt_10_metadata_and_overrides_bypass(roots, monkeypatch, mode):
    old, new = roots
    before = _history(old)
    if mode in {"--help", "help", "--version", "types"}:
        _cli(mode)
    elif mode == "discovery":
        from useorlose.mcp.catalog import discover

        assert discover()["use_or_lose_years"].path == ("years",)
    elif mode == "leaf-help":
        _cli("starting-balance", "set", "--help")
    elif mode == "update":
        from useorlose.commands import updates

        monkeypatch.setattr(updates, "check_for_updates", lambda: {"status": "current"})
        _cli("check-for-updates", "--json")
    elif mode == "explicit":
        _cli("years", "--data-dir", str(old), "--json")
    else:
        monkeypatch.setenv("USE_OR_LOSE_MCP_DATA_DIR", str(new))
        _cli("years", "--json")
        _cli("import-data", "--input", str(old / "leave_years/2026.json"), "--json")
    assert tree_hash(old) == before and not old.with_name(store.PARENT_LOCK).exists()
    assert new.exists() == (mode == "mcp")


@LINUX
@pytest.mark.parametrize("entry", ["calendar", "analytics"])
@pytest.mark.parametrize("scenario", ["collision", "scaffold", "denied", "unprotected", "custom"])
def test_adopt_qt_startup_and_selected_path(roots, cooperating, monkeypatch, entry, scenario):
    from PySide6.QtWidgets import QApplication

    old, new = roots
    old_hash = _history(old)
    expected = [2026, 2027]
    warnings = []
    reads = []
    explicit = None
    if scenario == "collision":
        _history(new, year=2025)
        expected = [2026]
    elif scenario == "scaffold":
        new.mkdir()
        (new / "leave_years").mkdir()
    elif scenario in {"denied", "unprotected"}:
        expected = []

        def refused(*a, **k):
            raise PermissionError("injected startup failure")

        monkeypatch.setattr(store, "_rename" if scenario == "denied" else "_publish", refused)
    else:
        explicit = new.with_name("explicit")
        _history(explicit, year=2025)
        expected = [2026]

    qt = QApplication.instance() or QApplication([])
    monkeypatch.setattr(QApplication, "exec", lambda *args: 0)

    def read(path):
        assert bool(warnings) == (scenario in {"denied", "unprotected"})
        assert Path(path) == (explicit or new)
        reads.append(
            [r["leave_year"] for r in json.loads(_cli("years", "--json", "--data-dir", str(path)).stdout)["years"]]
        )

    if entry == "calendar":
        from useorlose_gui import app as gui
        from useorlose_gui.backend import BackendError, UseOrLoseBackend

        settings = gui.GuiSettings(data_dir=str(explicit) if explicit else "")
        monkeypatch.setattr(gui, "load_settings", lambda: settings)
        monkeypatch.setattr(gui.MainWindow, "show", lambda self: None)
        monkeypatch.setattr(gui.MainWindow, "start_background_checks", lambda self: None)

        def fake_backend(command, **kwargs):
            if kwargs.get("env"):
                assert kwargs["env"][store.SESSION] == str(new)
                assert (store.WRITE_DENIAL in kwargs["env"]) == (scenario == "unprotected")
            read(command[-1])
            return subprocess.CompletedProcess(
                command, 0, '{"years": [], "visible_categories": [], "warnings": []}', ""
            )

        monkeypatch.setattr("useorlose_gui.backend.find_useorlose", lambda path: Path("backend"))
        monkeypatch.setattr(UseOrLoseBackend, "_run_command", lambda self, *a, **k: fake_backend(*a, **k))

        def initial(self):
            self.backend.leave_years()
            if scenario == "unprotected":
                # Refresh rebuilds the backend; denied writes remain denied.
                with pytest.raises(BackendError, match="Fallback writes are refused"):
                    self._backend().apply_import("input.json", "--merge", "fingerprint")

        monkeypatch.setattr(gui.MainWindow, "start_initial_load", initial)
        args = []
    else:
        from useorlose_analytics import app as gui

        class Analytics:
            def __init__(self, backend, data_dir, *args, **kwargs):
                read(data_dir)

            def show(self):
                pass

        monkeypatch.setattr(gui, "AnalyticsWindow", Analytics)
        args = ["--data-dir", str(explicit)] if explicit else []

    monkeypatch.setattr(gui.QMessageBox, "warning", lambda parent, title, message: warnings.append(message))
    assert gui.main(args) == 0
    if scenario in {"scaffold", "collision"}:
        assert gui.main(args) == 0  # no second adoption or notice
    assert all(sorted(years) == expected for years in reads)
    assert reads and qt is QApplication.instance()
    if scenario in {"denied", "unprotected", "custom"}:
        assert tree_hash(old) == old_hash
    else:
        assert not old.exists()
    if warnings:
        assert len(warnings) == 1 and all(str(p) in warnings[0] for p in (old, new))


if __name__ == "__main__" and HARNESS_MODE in sys.argv:
    _harness_main()
