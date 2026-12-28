"""Security tests for the local GUI settings file.

Fixtures are written under pytest tmp_path only. The pinned SHA-256 digests
come from the I237 brief; the bytes are Python literals with the same values.
"""

import hashlib
import json
import os
import stat
import subprocess
import sys
from dataclasses import asdict
from pathlib import Path
from types import SimpleNamespace

import pytest

import useorlose_gui.settings as settings_module
from useorlose_gui.settings import GuiSettings, load_settings, save_settings, settings_path

posix_only = pytest.mark.skipif(os.name == "nt", reason="POSIX permission and ownership model")

KNOWN_BYTES = b'{"useorlose_path":"./synthetic-backend","data_dir":"./synthetic-store","show_holidays":false}\n'
MALFORMED_BYTES = b"{broken\n"
NON_OBJECT_BYTES = b"[]\n"
INVALID_UTF8_BYTES = b"\xff"

KNOWN_SHA256 = "c6da7ae7077c4d148cd34f50b1e806f4646fbaab515e85e1d94fa66206a9d9b1"
MALFORMED_SHA256 = "8f9302f65614f26c0ac129b3a69b2617d858989920ca60be65da649dc4b34118"
NON_OBJECT_SHA256 = "37517e5f3dc66819f61f5a7bb8ace1921282415f10551d2defa5c3eb0985b570"
INVALID_UTF8_SHA256 = "a8100ae6aa1940d0b663bb31cd466142ebbdbd5187131b92d93818987832eb89"


@pytest.fixture
def posix_config(tmp_path, monkeypatch):
    """Point the POSIX settings base at tmp_path/config."""
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    return tmp_path / "config"


def _document(settings: GuiSettings) -> bytes:
    return (json.dumps(asdict(settings), indent=2) + "\n").encode("utf-8")


def _app_dir(tmp_path: Path) -> Path:
    return tmp_path / "config" / "useorlose-gui"


def _leaf(tmp_path: Path) -> Path:
    return _app_dir(tmp_path) / "settings.json"


def _make_app_dir(tmp_path: Path) -> Path:
    """Create a private, trusted application directory for POSIX tests."""
    app = _app_dir(tmp_path)
    app.mkdir(parents=True, mode=0o700)
    return app


def _run_child(tmp_path: Path, script: str, timeout: float = 60.0) -> subprocess.CompletedProcess[str]:
    env = dict(os.environ)
    env["XDG_CONFIG_HOME"] = str(tmp_path / "config")
    src = str(Path(settings_module.__file__).resolve().parents[1])
    env["PYTHONPATH"] = os.pathsep.join(filter(None, [src, env.get("PYTHONPATH", "")]))
    return subprocess.run(
        [sys.executable, "-c", script], env=env, capture_output=True, text=True, timeout=timeout, check=False
    )


def test_fixture_digests_match_brief_pins():
    assert hashlib.sha256(KNOWN_BYTES).hexdigest() == KNOWN_SHA256
    assert hashlib.sha256(MALFORMED_BYTES).hexdigest() == MALFORMED_SHA256
    assert hashlib.sha256(NON_OBJECT_BYTES).hexdigest() == NON_OBJECT_SHA256
    assert hashlib.sha256(INVALID_UTF8_BYTES).hexdigest() == INVALID_UTF8_SHA256


# ---------------------------------------------------------------------------
# POSIX creation, modes, and replacement


_UMASK_CHILD = r"""
import json
import os
import stat
from useorlose_gui.settings import GuiSettings, load_settings, save_settings

app = os.path.join(os.environ["XDG_CONFIG_HOME"], "useorlose-gui")
leaf = os.path.join(app, "settings.json")
os.umask(0)

save_settings(GuiSettings(useorlose_path="./child-backend", data_dir="./child-store", show_holidays=False))
assert stat.S_IMODE(os.stat(app).st_mode) == 0o700, oct(os.stat(app).st_mode)
assert stat.S_IMODE(os.stat(leaf).st_mode) == 0o600, oct(os.stat(leaf).st_mode)
loaded = load_settings()
assert loaded.useorlose_path == "./child-backend", loaded.useorlose_path
assert loaded.data_dir == "./child-store"
assert loaded.show_holidays is False
with open(leaf, "rb") as handle:
    document = handle.read()
assert document.endswith(b"\n")
assert json.loads(document.decode("utf-8"))["useorlose_path"] == "./child-backend"
assert b'"payday_offset_days": 6' in document
assert b'"show_holidays": false' in document

os.chmod(leaf, 0o644)
assert stat.S_IMODE(os.stat(leaf).st_mode) == 0o644
assert load_settings().useorlose_path == "./child-backend"
save_settings(GuiSettings(useorlose_path="./child-backend-2", data_dir="./child-store-2"))
assert stat.S_IMODE(os.stat(leaf).st_mode) == 0o600, oct(os.stat(leaf).st_mode)
assert load_settings().useorlose_path == "./child-backend-2"
print("UMASK-CHILD-OK")
"""


@posix_only
def test_new_directory_and_leaf_modes_under_permissive_umask(tmp_path):
    result = _run_child(tmp_path, _UMASK_CHILD)
    assert result.returncode == 0, result.stderr
    assert "UMASK-CHILD-OK" in result.stdout
    assert stat.S_IMODE(_app_dir(tmp_path).stat().st_mode) == 0o700
    assert stat.S_IMODE(_leaf(tmp_path).stat().st_mode) == 0o600


_FIFO_CHILD = r"""
import os
import stat
from useorlose_gui.settings import GuiSettings, load_settings, save_settings

app = os.path.join(os.environ["XDG_CONFIG_HOME"], "useorlose-gui")
leaf = os.path.join(app, "settings.json")
os.makedirs(app, mode=0o700)
os.mkfifo(leaf)
assert load_settings().useorlose_path == ""
try:
    save_settings(GuiSettings(useorlose_path="./fifo-back"))
except OSError:
    pass
else:
    raise AssertionError("save accepted a FIFO settings entry")
assert stat.S_ISFIFO(os.stat(leaf).st_mode)
print("FIFO-CHILD-OK")
"""


@posix_only
def test_fifo_leaf_load_and_save_fail_safely_within_timeout(tmp_path):
    try:
        result = _run_child(tmp_path, _FIFO_CHILD, timeout=30.0)
    except subprocess.TimeoutExpired as exc:
        pytest.fail(f"FIFO settings check hung: {exc}")
    assert result.returncode == 0, result.stderr
    assert "FIFO-CHILD-OK" in result.stdout


@posix_only
def test_replace_seam_publishes_private_complete_document(monkeypatch, tmp_path, posix_config):
    first = GuiSettings(useorlose_path="./seam-back", data_dir="./seam-store", show_holidays=False)
    second = GuiSettings(useorlose_path="./seam-back-2", payday_offset_days=4)
    first_document = _document(first)
    second_document = _document(second)
    real_replace = os.replace
    seen = []

    def seam(src, dst, **kwargs):
        with os.fdopen(os.open(src, os.O_RDONLY, dir_fd=kwargs["src_dir_fd"]), "rb") as handle:
            content = handle.read()
        temp_mode = stat.S_IMODE(os.stat(src, dir_fd=kwargs["src_dir_fd"]).st_mode)
        try:
            with os.fdopen(os.open(dst, os.O_RDONLY, dir_fd=kwargs["dst_dir_fd"]), "rb") as handle:
                previous_leaf = handle.read()
        except FileNotFoundError:
            previous_leaf = None
        seen.append({"temp": content, "mode": temp_mode, "previous_leaf": previous_leaf})
        return real_replace(src, dst, **kwargs)

    monkeypatch.setattr(os, "replace", seam)
    save_settings(first)
    save_settings(second)

    assert seen[0]["temp"] == first_document
    assert seen[0]["mode"] == 0o600
    assert seen[0]["previous_leaf"] is None
    assert seen[1]["temp"] == second_document
    assert seen[1]["mode"] == 0o600
    assert seen[1]["previous_leaf"] == first_document
    loaded = load_settings()
    assert loaded.useorlose_path == "./seam-back-2"
    assert loaded.payday_offset_days == 4


@posix_only
def test_existing_0644_leaf_loads_and_tightens_on_next_save(tmp_path, posix_config):
    _make_app_dir(tmp_path)
    leaf = _leaf(tmp_path)
    leaf.write_bytes(KNOWN_BYTES)
    leaf.chmod(0o644)

    loaded = load_settings()
    assert loaded.useorlose_path == "./synthetic-backend"
    assert loaded.data_dir == "./synthetic-store"
    assert loaded.show_holidays is False

    save_settings(GuiSettings(useorlose_path="./tightened", data_dir="./tightened-store"))
    assert load_settings().useorlose_path == "./tightened"
    assert stat.S_IMODE(leaf.stat().st_mode) == 0o600


@posix_only
def test_successful_replacement_updates_values_and_mode(tmp_path, posix_config):
    _make_app_dir(tmp_path)
    leaf = _leaf(tmp_path)
    leaf.write_bytes(KNOWN_BYTES)
    leaf.chmod(0o600)

    save_settings(GuiSettings(useorlose_path="./new-back", data_dir="./new-store", show_holidays=True))
    loaded = load_settings()
    assert loaded.useorlose_path == "./new-back"
    assert loaded.show_holidays is True
    assert stat.S_IMODE(leaf.stat().st_mode) == 0o600
    assert loaded.expiration_reminder_pay_periods == [1, 3, 6, 12]


# ---------------------------------------------------------------------------
# POSIX unsafe entries: load returns defaults, save raises OSError, nothing changes


@posix_only
def test_directory_at_leaf_is_refused(tmp_path, posix_config):
    _make_app_dir(tmp_path)
    _leaf(tmp_path).mkdir()
    assert load_settings().useorlose_path == ""
    with pytest.raises(OSError):
        save_settings(GuiSettings(useorlose_path="./x"))
    assert _leaf(tmp_path).is_dir()


@posix_only
def test_symlink_leaf_is_refused_and_target_untouched(tmp_path, posix_config):
    target = tmp_path / "target.json"
    target.write_bytes(KNOWN_BYTES)
    target.chmod(0o644)
    _make_app_dir(tmp_path)
    leaf = _leaf(tmp_path)
    try:
        leaf.symlink_to(target)
    except OSError:
        pytest.skip("Creating symlinks requires privileges on this system")
    assert load_settings().useorlose_path == ""
    with pytest.raises(OSError):
        save_settings(GuiSettings(useorlose_path="./x"))
    assert leaf.is_symlink()
    assert target.read_bytes() == KNOWN_BYTES
    assert stat.S_IMODE(target.stat().st_mode) == 0o644


@posix_only
def test_dangling_symlink_leaf_is_refused(tmp_path, posix_config):
    _make_app_dir(tmp_path)
    leaf = _leaf(tmp_path)
    try:
        leaf.symlink_to(tmp_path / "missing-target.json")
    except OSError:
        pytest.skip("Creating symlinks requires privileges on this system")
    assert load_settings().useorlose_path == ""
    with pytest.raises(OSError):
        save_settings(GuiSettings(useorlose_path="./x"))
    assert leaf.is_symlink()


@posix_only
def test_hard_linked_leaf_is_refused_and_original_untouched(tmp_path, posix_config):
    original = tmp_path / "original.json"
    original.write_bytes(KNOWN_BYTES)
    _make_app_dir(tmp_path)
    os.link(original, _leaf(tmp_path))
    assert load_settings().useorlose_path == ""
    with pytest.raises(OSError):
        save_settings(GuiSettings(useorlose_path="./x"))
    assert original.read_bytes() == KNOWN_BYTES
    assert original.stat().st_nlink == 2


@posix_only
def test_world_writable_leaf_is_refused_and_mode_untouched(tmp_path, posix_config):
    _make_app_dir(tmp_path)
    leaf = _leaf(tmp_path)
    leaf.write_bytes(KNOWN_BYTES)
    leaf.chmod(0o666)
    assert load_settings().useorlose_path == ""
    with pytest.raises(OSError):
        save_settings(GuiSettings(useorlose_path="./x"))
    assert leaf.read_bytes() == KNOWN_BYTES
    assert stat.S_IMODE(leaf.stat().st_mode) == 0o666


@posix_only
def test_wrong_owner_leaf_is_refused_via_injected_ownership(tmp_path, posix_config, monkeypatch):
    _make_app_dir(tmp_path)
    leaf = _leaf(tmp_path)
    leaf.write_bytes(KNOWN_BYTES)
    leaf.chmod(0o600)
    # The directory stays owned by the effective user; only the leaf's stat
    # metadata reports a foreign owner.
    monkeypatch.setattr(settings_module, "_owned_by_effective_user", lambda info: not stat.S_ISREG(info.st_mode))
    assert load_settings().useorlose_path == ""
    with pytest.raises(OSError):
        save_settings(GuiSettings(useorlose_path="./x"))
    assert leaf.read_bytes() == KNOWN_BYTES


@posix_only
def test_symlinked_app_directory_is_refused(tmp_path, posix_config):
    real = tmp_path / "elsewhere" / "useorlose-gui"
    real.mkdir(parents=True)
    real_leaf = real / "settings.json"
    real_leaf.write_bytes(KNOWN_BYTES)
    link = _app_dir(tmp_path)
    link.parent.mkdir(parents=True)
    try:
        link.symlink_to(real, target_is_directory=True)
    except OSError:
        pytest.skip("Creating symlinks requires privileges on this system")
    assert load_settings().useorlose_path == ""
    with pytest.raises(OSError):
        save_settings(GuiSettings(useorlose_path="./x"))
    assert link.is_symlink()
    assert real_leaf.read_bytes() == KNOWN_BYTES


@posix_only
def test_wrong_owner_app_directory_is_refused_via_injected_ownership(tmp_path, posix_config, monkeypatch):
    _make_app_dir(tmp_path)
    leaf = _leaf(tmp_path)
    leaf.write_bytes(KNOWN_BYTES)
    leaf.chmod(0o600)
    # The leaf stays owned by the effective user; only the directory's stat
    # metadata reports a foreign owner.
    monkeypatch.setattr(settings_module, "_owned_by_effective_user", lambda info: not stat.S_ISDIR(info.st_mode))
    assert load_settings().useorlose_path == ""
    with pytest.raises(OSError):
        save_settings(GuiSettings(useorlose_path="./x"))
    assert leaf.read_bytes() == KNOWN_BYTES


@posix_only
def test_file_at_app_directory_path_is_refused(tmp_path, posix_config):
    (tmp_path / "config").mkdir(parents=True)
    (tmp_path / "config" / "useorlose-gui").write_bytes(b"not a directory")
    assert load_settings().useorlose_path == ""
    with pytest.raises(OSError):
        save_settings(GuiSettings(useorlose_path="./x"))


@posix_only
def test_group_writable_app_directory_is_refused(tmp_path, posix_config):
    _make_app_dir(tmp_path)
    leaf = _leaf(tmp_path)
    leaf.write_bytes(KNOWN_BYTES)
    leaf.chmod(0o600)
    _app_dir(tmp_path).chmod(0o777)
    assert load_settings().useorlose_path == ""
    with pytest.raises(OSError):
        save_settings(GuiSettings(useorlose_path="./x"))
    assert leaf.read_bytes() == KNOWN_BYTES
    assert stat.S_IMODE(_app_dir(tmp_path).stat().st_mode) == 0o777


# ---------------------------------------------------------------------------
# POSIX invalid documents and recovery


@posix_only
def test_missing_leaf_returns_fresh_defaults_without_creating_files(tmp_path, posix_config):
    loaded = load_settings()
    assert loaded.useorlose_path == ""
    assert loaded.data_dir == ""
    assert loaded.show_holidays is True
    assert not (tmp_path / "config").exists()


@posix_only
@pytest.mark.parametrize("content", [INVALID_UTF8_BYTES, MALFORMED_BYTES, NON_OBJECT_BYTES])
def test_invalid_leaf_returns_defaults_without_modifying_bytes(tmp_path, posix_config, content):
    _make_app_dir(tmp_path)
    leaf = _leaf(tmp_path)
    leaf.write_bytes(content)
    leaf.chmod(0o600)
    loaded = load_settings()
    assert loaded.useorlose_path == ""
    assert loaded.data_dir == ""
    assert leaf.read_bytes() == content


@posix_only
@pytest.mark.parametrize(
    "document", [b'{"useorlose_path":["x"]}\n', b'{"data_dir":42}\n', b'{"pdf_export_folder":null}\n']
)
def test_non_string_path_field_fails_closed(tmp_path, posix_config, document):
    _make_app_dir(tmp_path)
    leaf = _leaf(tmp_path)
    leaf.write_bytes(document)
    leaf.chmod(0o600)
    assert load_settings().useorlose_path == ""
    assert leaf.read_bytes() == document


@posix_only
def test_unknown_keys_are_ignored_on_safe_object(tmp_path, posix_config):
    _make_app_dir(tmp_path)
    leaf = _leaf(tmp_path)
    leaf.write_bytes(b'{"show_holidays":false,"useorlose_path":"./synthetic-backend","future_key":{"nested":true}}\n')
    leaf.chmod(0o600)
    loaded = load_settings()
    assert loaded.show_holidays is False
    assert loaded.useorlose_path == "./synthetic-backend"
    assert loaded.payday_offset_days == 6


@posix_only
def test_safe_malformed_leaf_recovers_on_next_save(tmp_path, posix_config):
    _make_app_dir(tmp_path)
    leaf = _leaf(tmp_path)
    leaf.write_bytes(MALFORMED_BYTES)
    leaf.chmod(0o600)
    assert load_settings().useorlose_path == ""
    save_settings(GuiSettings(useorlose_path="./recovered", data_dir="./recovered-store"))
    assert load_settings().useorlose_path == "./recovered"
    assert stat.S_IMODE(leaf.stat().st_mode) == 0o600


# ---------------------------------------------------------------------------
# POSIX injected failure recovery


@posix_only
def test_injected_replace_failure_preserves_old_settings(monkeypatch, tmp_path, posix_config):
    _make_app_dir(tmp_path)
    leaf = _leaf(tmp_path)
    leaf.write_bytes(KNOWN_BYTES)
    leaf.chmod(0o600)

    def failing_replace(src, dst, **kwargs):
        raise OSError("injected replace failure")

    monkeypatch.setattr(os, "replace", failing_replace)
    with pytest.raises(OSError, match="injected replace failure"):
        save_settings(GuiSettings(useorlose_path="./replaced"))
    assert leaf.read_bytes() == KNOWN_BYTES
    assert stat.S_IMODE(leaf.stat().st_mode) == 0o600
    assert sorted(entry.name for entry in _app_dir(tmp_path).iterdir()) == ["settings.json"]
    loaded = load_settings()
    assert loaded.useorlose_path == "./synthetic-backend"
    assert loaded.show_holidays is False


@posix_only
def test_failed_replace_does_not_close_an_unrelated_reused_descriptor(monkeypatch, tmp_path, posix_config):
    _make_app_dir(tmp_path)
    leaf = _leaf(tmp_path)
    leaf.write_bytes(KNOWN_BYTES)
    leaf.chmod(0o600)
    scratch = tmp_path / "unrelated.txt"
    scratch.write_bytes(b"scratch")
    temp_numbers = []
    real_fdopen = os.fdopen

    def recording_fdopen(fd, mode="r", closefd=True, **kwargs):
        temp_numbers.append(fd)
        return real_fdopen(fd, mode, closefd=closefd)

    def failing_replace(src, dst, **kwargs):
        # Force the temp stream's released descriptor number onto an
        # unrelated file, exactly like an unrelated open racing the cleanup.
        temp_fd = temp_numbers[0]
        scratch_fd = os.open(scratch, os.O_RDONLY)
        if scratch_fd != temp_fd:
            os.dup2(scratch_fd, temp_fd)
            os.close(scratch_fd)
        raise OSError("injected replace failure")

    monkeypatch.setattr(settings_module.os, "fdopen", recording_fdopen)
    monkeypatch.setattr(os, "replace", failing_replace)
    with pytest.raises(OSError, match="injected replace failure"):
        save_settings(GuiSettings(useorlose_path="./replaced"))
    # The unrelated descriptor must still be open and readable.
    assert os.read(temp_numbers[0], 16) == b"scratch"
    os.close(temp_numbers[0])
    assert leaf.read_bytes() == KNOWN_BYTES
    assert sorted(entry.name for entry in _app_dir(tmp_path).iterdir()) == ["settings.json"]
    assert load_settings().useorlose_path == "./synthetic-backend"


@posix_only
def test_raw_close_that_releases_then_fails_is_a_single_attempt(monkeypatch, tmp_path, posix_config):
    _make_app_dir(tmp_path)
    leaf = _leaf(tmp_path)
    leaf.write_bytes(KNOWN_BYTES)
    leaf.chmod(0o600)
    scratch = tmp_path / "unrelated.txt"
    scratch.write_bytes(b"scratch")
    temp_numbers = []
    scratch_handles = []
    real_fdopen = os.fdopen
    real_close = os.close

    def recording_fdopen(fd, mode="r", closefd=True, **kwargs):
        temp_numbers.append(fd)
        return real_fdopen(fd, mode, closefd=closefd)

    def releasing_then_failing_close(number):
        if temp_numbers and number == temp_numbers[0]:
            # Linux close(2) releases the number before it can report an
            # error; the released number then goes to an unrelated file.
            real_close(number)
            scratch_handles.append(open(scratch, "rb"))
            raise OSError("injected close error")
        real_close(number)

    with monkeypatch.context() as patch:
        patch.setattr(settings_module.os, "fdopen", recording_fdopen)
        patch.setattr(settings_module.os, "close", releasing_then_failing_close)
        with pytest.raises(OSError, match="injected close error"):
            save_settings(GuiSettings(useorlose_path="./replaced"))
    # The cleanup must not have retried the released number: the unrelated
    # handle stays open and readable.
    for handle in scratch_handles:
        assert handle.read() == b"scratch"
        handle.close()
    assert leaf.read_bytes() == KNOWN_BYTES
    assert sorted(entry.name for entry in _app_dir(tmp_path).iterdir()) == ["settings.json"]
    assert load_settings().useorlose_path == "./synthetic-backend"


@posix_only
def test_injected_write_failure_cleans_temp_and_preserves_old_settings(monkeypatch, tmp_path, posix_config):
    _make_app_dir(tmp_path)
    leaf = _leaf(tmp_path)
    leaf.write_bytes(KNOWN_BYTES)
    leaf.chmod(0o600)

    def failing_write(handle, document):
        raise OSError("injected write failure")

    monkeypatch.setattr(settings_module, "_write_temp_document", failing_write)
    with pytest.raises(OSError, match="injected write failure"):
        save_settings(GuiSettings(useorlose_path="./replaced"))
    assert leaf.read_bytes() == KNOWN_BYTES
    assert sorted(entry.name for entry in _app_dir(tmp_path).iterdir()) == ["settings.json"]
    assert load_settings().useorlose_path == "./synthetic-backend"


@posix_only
def test_injected_flush_failure_cleans_temp_and_preserves_old_settings(monkeypatch, tmp_path, posix_config):
    _make_app_dir(tmp_path)
    leaf = _leaf(tmp_path)
    leaf.write_bytes(KNOWN_BYTES)
    leaf.chmod(0o600)

    def failing_flush(handle, document):
        handle.write(document)
        raise OSError("injected flush failure")

    monkeypatch.setattr(settings_module, "_write_temp_document", failing_flush)
    with pytest.raises(OSError, match="injected flush failure"):
        save_settings(GuiSettings(useorlose_path="./replaced"))
    assert leaf.read_bytes() == KNOWN_BYTES
    assert sorted(entry.name for entry in _app_dir(tmp_path).iterdir()) == ["settings.json"]
    assert load_settings().useorlose_path == "./synthetic-backend"


class _CloseFailingHandle:
    """Wrap a real file handle; closing it succeeds, then raises."""

    def __init__(self, handle):
        self._handle = handle

    def write(self, data):
        return self._handle.write(data)

    def flush(self):
        return self._handle.flush()

    def close(self):
        self._handle.close()
        raise OSError("injected close failure")


def _patch_fdopen_with_failing_close(monkeypatch):
    real_fdopen = os.fdopen

    def failing_fdopen(fd, mode="r", closefd=True, **kwargs):
        return _CloseFailingHandle(real_fdopen(fd, mode, closefd=closefd))

    monkeypatch.setattr(settings_module.os, "fdopen", failing_fdopen)


@posix_only
def test_injected_close_failure_cleans_temp_and_preserves_old_settings(monkeypatch, tmp_path, posix_config):
    _make_app_dir(tmp_path)
    leaf = _leaf(tmp_path)
    leaf.write_bytes(KNOWN_BYTES)
    leaf.chmod(0o600)
    with monkeypatch.context() as patch:
        _patch_fdopen_with_failing_close(patch)
        with pytest.raises(OSError, match="injected close failure"):
            save_settings(GuiSettings(useorlose_path="./replaced"))
    assert leaf.read_bytes() == KNOWN_BYTES
    assert sorted(entry.name for entry in _app_dir(tmp_path).iterdir()) == ["settings.json"]
    assert load_settings().useorlose_path == "./synthetic-backend"


@posix_only
def test_injected_fdopen_failure_cleans_temp_and_preserves_old_settings(monkeypatch, tmp_path, posix_config):
    _make_app_dir(tmp_path)
    leaf = _leaf(tmp_path)
    leaf.write_bytes(KNOWN_BYTES)
    leaf.chmod(0o600)

    def failing_fdopen(fd, mode="r", closefd=True, **kwargs):
        raise OSError("injected fdopen failure")

    with monkeypatch.context() as patch:
        patch.setattr(settings_module.os, "fdopen", failing_fdopen)
        with pytest.raises(OSError, match="injected fdopen failure"):
            save_settings(GuiSettings(useorlose_path="./replaced"))
    assert leaf.read_bytes() == KNOWN_BYTES
    assert sorted(entry.name for entry in _app_dir(tmp_path).iterdir()) == ["settings.json"]
    assert load_settings().useorlose_path == "./synthetic-backend"


@posix_only
def test_fdopen_that_consumes_then_fails_keeps_the_descriptor_ours(monkeypatch, tmp_path, posix_config):
    _make_app_dir(tmp_path)
    leaf = _leaf(tmp_path)
    leaf.write_bytes(KNOWN_BYTES)
    leaf.chmod(0o600)
    scratch = tmp_path / "unrelated.txt"
    scratch.write_bytes(b"scratch")
    scratch_numbers = []
    real_fdopen = os.fdopen

    def consuming_then_failing_fdopen(fd, mode="r", closefd=True, **kwargs):
        # Real CPython wrapper: the descriptor is consumed. Whether this
        # failed setup releases the descriptor number is decided by closefd,
        # exactly like a buffered-allocation failure inside io.open
        # (reproduced for real in the QA report with a memory-limited child).
        handle = real_fdopen(fd, mode, closefd=closefd)
        handle.close()
        scratch_numbers.append(os.open(scratch, os.O_RDONLY))
        raise MemoryError("simulated buffered allocation failure")

    with monkeypatch.context() as patch:
        patch.setattr(settings_module.os, "fdopen", consuming_then_failing_fdopen)
        with pytest.raises(MemoryError, match="buffered allocation failure"):
            save_settings(GuiSettings(useorlose_path="./replaced"))
    assert os.read(scratch_numbers[0], 16) == b"scratch"
    os.close(scratch_numbers[0])
    assert leaf.read_bytes() == KNOWN_BYTES
    assert sorted(entry.name for entry in _app_dir(tmp_path).iterdir()) == ["settings.json"]
    assert load_settings().useorlose_path == "./synthetic-backend"


# ---------------------------------------------------------------------------
# Windows path, replacement, recovery, and refusal


def test_windows_settings_path_uses_localappdata(tmp_path, monkeypatch):
    monkeypatch.setattr(sys, "platform", "win32")
    local = tmp_path / "local"
    monkeypatch.setenv("LOCALAPPDATA", str(local))
    assert settings_path() == local / "useorlose-gui" / "settings.json"


def test_windows_round_trip_replacement_and_recovery(tmp_path, monkeypatch):
    monkeypatch.setattr(sys, "platform", "win32")
    local = tmp_path / "local"
    monkeypatch.setenv("LOCALAPPDATA", str(local))

    save_settings(GuiSettings(useorlose_path="./win-back", data_dir="./win-store"))
    leaf = local / "useorlose-gui" / "settings.json"
    assert leaf.is_file()
    loaded = load_settings()
    assert loaded.useorlose_path == "./win-back"
    assert loaded.data_dir == "./win-store"

    save_settings(GuiSettings(useorlose_path="./win-back-2"))
    assert load_settings().useorlose_path == "./win-back-2"

    leaf.write_bytes(MALFORMED_BYTES)
    assert load_settings().useorlose_path == ""
    assert leaf.read_bytes() == MALFORMED_BYTES

    save_settings(GuiSettings(useorlose_path="./win-back-3"))
    assert load_settings().useorlose_path == "./win-back-3"


def test_windows_failed_replacement_preserves_old_settings(tmp_path, monkeypatch):
    monkeypatch.setattr(sys, "platform", "win32")
    local = tmp_path / "local"
    monkeypatch.setenv("LOCALAPPDATA", str(local))
    save_settings(GuiSettings(useorlose_path="./win-back"))
    directory = local / "useorlose-gui"
    leaf = directory / "settings.json"
    old_bytes = leaf.read_bytes()

    def failing_replace(src, dst, **kwargs):
        raise OSError("injected replace failure")

    monkeypatch.setattr(os, "replace", failing_replace)
    with pytest.raises(OSError, match="injected replace failure"):
        save_settings(GuiSettings(useorlose_path="./win-back-2"))
    assert leaf.read_bytes() == old_bytes
    assert sorted(entry.name for entry in directory.iterdir()) == ["settings.json"]
    assert load_settings().useorlose_path == "./win-back"


def test_windows_failed_replace_does_not_close_an_unrelated_reused_descriptor(tmp_path, monkeypatch):
    monkeypatch.setattr(sys, "platform", "win32")
    local = tmp_path / "local"
    monkeypatch.setenv("LOCALAPPDATA", str(local))
    save_settings(GuiSettings(useorlose_path="./win-back"))
    directory = local / "useorlose-gui"
    leaf = directory / "settings.json"
    old_bytes = leaf.read_bytes()
    scratch = tmp_path / "unrelated.txt"
    scratch.write_bytes(b"scratch")
    temp_numbers = []
    real_fdopen = os.fdopen

    def recording_fdopen(fd, mode="r", closefd=True, **kwargs):
        temp_numbers.append(fd)
        return real_fdopen(fd, mode, closefd=closefd)

    def failing_replace(src, dst, **kwargs):
        # Force the temp stream's released descriptor number onto an
        # unrelated file, exactly like an unrelated open racing the cleanup.
        temp_fd = temp_numbers[0]
        scratch_fd = os.open(scratch, os.O_RDONLY)
        if scratch_fd != temp_fd:
            os.dup2(scratch_fd, temp_fd)
            os.close(scratch_fd)
        raise OSError("injected replace failure")

    monkeypatch.setattr(settings_module.os, "fdopen", recording_fdopen)
    monkeypatch.setattr(os, "replace", failing_replace)
    with pytest.raises(OSError, match="injected replace failure"):
        save_settings(GuiSettings(useorlose_path="./win-back-2"))
    # The unrelated descriptor must still be open and readable.
    assert os.read(temp_numbers[0], 16) == b"scratch"
    os.close(temp_numbers[0])
    assert leaf.read_bytes() == old_bytes
    assert sorted(entry.name for entry in directory.iterdir()) == ["settings.json"]
    assert load_settings().useorlose_path == "./win-back"


def test_windows_raw_close_that_releases_then_fails_is_a_single_attempt(tmp_path, monkeypatch):
    monkeypatch.setattr(sys, "platform", "win32")
    local = tmp_path / "local"
    monkeypatch.setenv("LOCALAPPDATA", str(local))
    save_settings(GuiSettings(useorlose_path="./win-back"))
    directory = local / "useorlose-gui"
    leaf = directory / "settings.json"
    old_bytes = leaf.read_bytes()
    scratch = tmp_path / "unrelated.txt"
    scratch.write_bytes(b"scratch")
    temp_numbers = []
    scratch_handles = []
    real_fdopen = os.fdopen
    real_close = os.close

    def recording_fdopen(fd, mode="r", closefd=True, **kwargs):
        temp_numbers.append(fd)
        return real_fdopen(fd, mode, closefd=closefd)

    def releasing_then_failing_close(number):
        if temp_numbers and number == temp_numbers[0]:
            # The OS releases the number before it can report an error; the
            # released number then goes to an unrelated file.
            real_close(number)
            scratch_handles.append(open(scratch, "rb"))
            raise OSError("injected close error")
        real_close(number)

    with monkeypatch.context() as patch:
        patch.setattr(settings_module.os, "fdopen", recording_fdopen)
        patch.setattr(settings_module.os, "close", releasing_then_failing_close)
        with pytest.raises(OSError, match="injected close error"):
            save_settings(GuiSettings(useorlose_path="./win-back-2"))
    # The cleanup must not have retried the released number: the unrelated
    # handle stays open and readable.
    for handle in scratch_handles:
        assert handle.read() == b"scratch"
        handle.close()
    assert leaf.read_bytes() == old_bytes
    assert sorted(entry.name for entry in directory.iterdir()) == ["settings.json"]
    assert load_settings().useorlose_path == "./win-back"


def test_windows_write_failure_cleans_temp_and_preserves_old_settings(tmp_path, monkeypatch):
    monkeypatch.setattr(sys, "platform", "win32")
    local = tmp_path / "local"
    monkeypatch.setenv("LOCALAPPDATA", str(local))
    save_settings(GuiSettings(useorlose_path="./win-back"))
    directory = local / "useorlose-gui"
    leaf = directory / "settings.json"
    old_bytes = leaf.read_bytes()

    def failing_write(handle, document):
        raise OSError("injected write failure")

    monkeypatch.setattr(settings_module, "_write_temp_document", failing_write)
    with pytest.raises(OSError, match="injected write failure"):
        save_settings(GuiSettings(useorlose_path="./win-back-2"))
    assert leaf.read_bytes() == old_bytes
    assert sorted(entry.name for entry in directory.iterdir()) == ["settings.json"]
    assert load_settings().useorlose_path == "./win-back"


def test_windows_flush_failure_cleans_temp_and_preserves_old_settings(tmp_path, monkeypatch):
    monkeypatch.setattr(sys, "platform", "win32")
    local = tmp_path / "local"
    monkeypatch.setenv("LOCALAPPDATA", str(local))
    save_settings(GuiSettings(useorlose_path="./win-back"))
    directory = local / "useorlose-gui"
    leaf = directory / "settings.json"
    old_bytes = leaf.read_bytes()

    def failing_flush(handle, document):
        handle.write(document)
        raise OSError("injected flush failure")

    monkeypatch.setattr(settings_module, "_write_temp_document", failing_flush)
    with pytest.raises(OSError, match="injected flush failure"):
        save_settings(GuiSettings(useorlose_path="./win-back-2"))
    assert leaf.read_bytes() == old_bytes
    assert sorted(entry.name for entry in directory.iterdir()) == ["settings.json"]
    assert load_settings().useorlose_path == "./win-back"


def test_windows_close_failure_cleans_temp_and_preserves_old_settings(tmp_path, monkeypatch):
    monkeypatch.setattr(sys, "platform", "win32")
    local = tmp_path / "local"
    monkeypatch.setenv("LOCALAPPDATA", str(local))
    save_settings(GuiSettings(useorlose_path="./win-back"))
    directory = local / "useorlose-gui"
    leaf = directory / "settings.json"
    old_bytes = leaf.read_bytes()

    with monkeypatch.context() as patch:
        _patch_fdopen_with_failing_close(patch)
        with pytest.raises(OSError, match="injected close failure"):
            save_settings(GuiSettings(useorlose_path="./win-back-2"))
    assert leaf.read_bytes() == old_bytes
    assert sorted(entry.name for entry in directory.iterdir()) == ["settings.json"]
    assert load_settings().useorlose_path == "./win-back"


def test_windows_fdopen_failure_cleans_temp_and_preserves_old_settings(tmp_path, monkeypatch):
    monkeypatch.setattr(sys, "platform", "win32")
    local = tmp_path / "local"
    monkeypatch.setenv("LOCALAPPDATA", str(local))
    save_settings(GuiSettings(useorlose_path="./win-back"))
    directory = local / "useorlose-gui"
    leaf = directory / "settings.json"
    old_bytes = leaf.read_bytes()

    def failing_fdopen(fd, mode="r", closefd=True, **kwargs):
        raise OSError("injected fdopen failure")

    with monkeypatch.context() as patch:
        patch.setattr(settings_module.os, "fdopen", failing_fdopen)
        with pytest.raises(OSError, match="injected fdopen failure"):
            save_settings(GuiSettings(useorlose_path="./win-back-2"))
    assert leaf.read_bytes() == old_bytes
    assert sorted(entry.name for entry in directory.iterdir()) == ["settings.json"]
    assert load_settings().useorlose_path == "./win-back"


def test_windows_fdopen_that_consumes_then_fails_keeps_the_descriptor_ours(tmp_path, monkeypatch):
    monkeypatch.setattr(sys, "platform", "win32")
    local = tmp_path / "local"
    monkeypatch.setenv("LOCALAPPDATA", str(local))
    save_settings(GuiSettings(useorlose_path="./win-back"))
    directory = local / "useorlose-gui"
    leaf = directory / "settings.json"
    old_bytes = leaf.read_bytes()
    scratch = tmp_path / "unrelated.txt"
    scratch.write_bytes(b"scratch")
    scratch_numbers = []
    real_fdopen = os.fdopen

    def consuming_then_failing_fdopen(fd, mode="r", closefd=True, **kwargs):
        # Real CPython wrapper: the descriptor is consumed. Whether this
        # failed setup releases the descriptor number is decided by closefd,
        # exactly like a buffered-allocation failure inside io.open.
        handle = real_fdopen(fd, mode, closefd=closefd)
        handle.close()
        scratch_numbers.append(os.open(scratch, os.O_RDONLY))
        raise MemoryError("simulated buffered allocation failure")

    with monkeypatch.context() as patch:
        patch.setattr(settings_module.os, "fdopen", consuming_then_failing_fdopen)
        with pytest.raises(MemoryError, match="buffered allocation failure"):
            save_settings(GuiSettings(useorlose_path="./win-back-2"))
    assert os.read(scratch_numbers[0], 16) == b"scratch"
    os.close(scratch_numbers[0])
    assert leaf.read_bytes() == old_bytes
    assert sorted(entry.name for entry in directory.iterdir()) == ["settings.json"]
    assert load_settings().useorlose_path == "./win-back"


def test_windows_refuses_symlink_leaf(tmp_path, monkeypatch):
    monkeypatch.setattr(sys, "platform", "win32")
    local = tmp_path / "local"
    monkeypatch.setenv("LOCALAPPDATA", str(local))
    target = tmp_path / "win-target.json"
    target.write_bytes(KNOWN_BYTES)
    directory = local / "useorlose-gui"
    directory.mkdir(parents=True)
    leaf = directory / "settings.json"
    try:
        leaf.symlink_to(target)
    except OSError:
        pytest.skip("Creating links requires privileges on this system")
    assert load_settings().useorlose_path == ""
    with pytest.raises(OSError):
        save_settings(GuiSettings(useorlose_path="./x"))
    assert target.read_bytes() == KNOWN_BYTES


def test_windows_refuses_symlinked_app_directory(tmp_path, monkeypatch):
    monkeypatch.setattr(sys, "platform", "win32")
    local = tmp_path / "local"
    monkeypatch.setenv("LOCALAPPDATA", str(local))
    real = tmp_path / "win-real" / "useorlose-gui"
    real.mkdir(parents=True)
    real_leaf = real / "settings.json"
    real_leaf.write_bytes(KNOWN_BYTES)
    link = local / "useorlose-gui"
    link.parent.mkdir(parents=True)
    try:
        link.symlink_to(real, target_is_directory=True)
    except OSError:
        pytest.skip("Creating links requires privileges on this system")
    assert load_settings().useorlose_path == ""
    with pytest.raises(OSError):
        save_settings(GuiSettings(useorlose_path="./x"))
    assert real_leaf.read_bytes() == KNOWN_BYTES


def test_windows_refuses_file_at_app_directory_path(tmp_path, monkeypatch):
    monkeypatch.setattr(sys, "platform", "win32")
    local = tmp_path / "local"
    monkeypatch.setenv("LOCALAPPDATA", str(local))
    local.mkdir(parents=True)
    (local / "useorlose-gui").write_bytes(b"not a directory")
    assert load_settings().useorlose_path == ""
    with pytest.raises(OSError):
        save_settings(GuiSettings(useorlose_path="./x"))


def test_windows_refuses_reparse_leaf_via_injected_metadata(tmp_path, monkeypatch):
    monkeypatch.setattr(sys, "platform", "win32")
    local = tmp_path / "local"
    monkeypatch.setenv("LOCALAPPDATA", str(local))
    directory = local / "useorlose-gui"
    directory.mkdir(parents=True)
    leaf = directory / "settings.json"
    leaf.write_bytes(KNOWN_BYTES)
    real_lstat = os.lstat
    reparse = SimpleNamespace(st_mode=stat.S_IFREG | 0o600, st_file_attributes=0x400)
    monkeypatch.setattr(settings_module.os, "lstat", lambda path: reparse if Path(path) == leaf else real_lstat(path))
    assert load_settings().useorlose_path == ""
    with pytest.raises(OSError):
        save_settings(GuiSettings(useorlose_path="./x"))
    assert leaf.read_bytes() == KNOWN_BYTES


def test_windows_refuses_reparse_directory_via_injected_metadata(tmp_path, monkeypatch):
    monkeypatch.setattr(sys, "platform", "win32")
    local = tmp_path / "local"
    monkeypatch.setenv("LOCALAPPDATA", str(local))
    directory = local / "useorlose-gui"
    directory.mkdir(parents=True)
    leaf = directory / "settings.json"
    leaf.write_bytes(KNOWN_BYTES)
    real_lstat = os.lstat
    reparse = SimpleNamespace(st_mode=stat.S_IFDIR | 0o700, st_file_attributes=0x400)
    monkeypatch.setattr(
        settings_module.os, "lstat", lambda path: reparse if Path(path) == directory else real_lstat(path)
    )
    assert load_settings().useorlose_path == ""
    with pytest.raises(OSError):
        save_settings(GuiSettings(useorlose_path="./x"))
    assert leaf.read_bytes() == KNOWN_BYTES


@pytest.mark.skipif(os.name != "nt", reason="Native Windows filesystem evidence runs in Windows CI")
def test_native_windows_settings_save_replacement_and_recovery(tmp_path, monkeypatch):
    local = tmp_path / "local"
    monkeypatch.setenv("LOCALAPPDATA", str(local))
    save_settings(GuiSettings(useorlose_path="./native-back", data_dir="./native-store"))
    leaf = local / "useorlose-gui" / "settings.json"
    assert leaf.is_file()
    assert load_settings().useorlose_path == "./native-back"

    save_settings(GuiSettings(useorlose_path="./native-back-2"))
    assert load_settings().useorlose_path == "./native-back-2"

    leaf.write_bytes(MALFORMED_BYTES)
    assert load_settings().useorlose_path == ""

    save_settings(GuiSettings(useorlose_path="./native-back-3"))
    assert load_settings().useorlose_path == "./native-back-3"


@pytest.mark.skipif(os.name != "nt", reason="Native Windows filesystem evidence runs in Windows CI")
def test_native_windows_replace_failure_preserves_old_settings(tmp_path, monkeypatch):
    local = tmp_path / "local"
    monkeypatch.setenv("LOCALAPPDATA", str(local))
    save_settings(GuiSettings(useorlose_path="./native-back"))
    directory = local / "useorlose-gui"
    leaf = directory / "settings.json"
    old_bytes = leaf.read_bytes()

    def failing_replace(src, dst, **kwargs):
        raise OSError("injected replace failure")

    monkeypatch.setattr(os, "replace", failing_replace)
    with pytest.raises(OSError, match="injected replace failure"):
        save_settings(GuiSettings(useorlose_path="./native-back-2"))
    assert leaf.read_bytes() == old_bytes
    assert sorted(entry.name for entry in directory.iterdir()) == ["settings.json"]
    assert load_settings().useorlose_path == "./native-back"


@pytest.mark.skipif(os.name != "nt", reason="Native Windows filesystem evidence runs in Windows CI")
def test_native_windows_write_failure_preserves_old_settings(tmp_path, monkeypatch):
    local = tmp_path / "local"
    monkeypatch.setenv("LOCALAPPDATA", str(local))
    save_settings(GuiSettings(useorlose_path="./native-back"))
    directory = local / "useorlose-gui"
    leaf = directory / "settings.json"
    old_bytes = leaf.read_bytes()

    def failing_write(handle, document):
        raise OSError("injected write failure")

    monkeypatch.setattr(settings_module, "_write_temp_document", failing_write)
    with pytest.raises(OSError, match="injected write failure"):
        save_settings(GuiSettings(useorlose_path="./native-back-2"))
    assert leaf.read_bytes() == old_bytes
    assert sorted(entry.name for entry in directory.iterdir()) == ["settings.json"]
    assert load_settings().useorlose_path == "./native-back"


@pytest.mark.skipif(os.name != "nt", reason="Native Windows filesystem evidence runs in Windows CI")
def test_native_windows_flush_failure_preserves_old_settings(tmp_path, monkeypatch):
    local = tmp_path / "local"
    monkeypatch.setenv("LOCALAPPDATA", str(local))
    save_settings(GuiSettings(useorlose_path="./native-back"))
    directory = local / "useorlose-gui"
    leaf = directory / "settings.json"
    old_bytes = leaf.read_bytes()

    def failing_flush(handle, document):
        handle.write(document)
        raise OSError("injected flush failure")

    monkeypatch.setattr(settings_module, "_write_temp_document", failing_flush)
    with pytest.raises(OSError, match="injected flush failure"):
        save_settings(GuiSettings(useorlose_path="./native-back-2"))
    assert leaf.read_bytes() == old_bytes
    assert sorted(entry.name for entry in directory.iterdir()) == ["settings.json"]
    assert load_settings().useorlose_path == "./native-back"


@pytest.mark.skipif(os.name != "nt", reason="Native Windows filesystem evidence runs in Windows CI")
def test_native_windows_close_failure_preserves_old_settings(tmp_path, monkeypatch):
    local = tmp_path / "local"
    monkeypatch.setenv("LOCALAPPDATA", str(local))
    save_settings(GuiSettings(useorlose_path="./native-back"))
    directory = local / "useorlose-gui"
    leaf = directory / "settings.json"
    old_bytes = leaf.read_bytes()

    _patch_fdopen_with_failing_close(monkeypatch)
    with pytest.raises(OSError, match="injected close failure"):
        save_settings(GuiSettings(useorlose_path="./native-back-2"))
    assert leaf.read_bytes() == old_bytes
    assert sorted(entry.name for entry in directory.iterdir()) == ["settings.json"]
    assert load_settings().useorlose_path == "./native-back"


@pytest.mark.skipif(os.name != "nt", reason="Native Windows filesystem evidence runs in Windows CI")
def test_native_windows_refuses_symlink_leaf(tmp_path, monkeypatch):
    local = tmp_path / "local"
    monkeypatch.setenv("LOCALAPPDATA", str(local))
    target = tmp_path / "native-target.json"
    target.write_bytes(KNOWN_BYTES)
    directory = local / "useorlose-gui"
    directory.mkdir(parents=True)
    leaf = directory / "settings.json"
    try:
        leaf.symlink_to(target)
    except OSError:
        pytest.skip("Creating links requires privileges on this system")
    assert load_settings().useorlose_path == ""
    with pytest.raises(OSError):
        save_settings(GuiSettings(useorlose_path="./x"))
    assert target.read_bytes() == KNOWN_BYTES


@pytest.mark.skipif(os.name != "nt", reason="Native Windows filesystem evidence runs in Windows CI")
def test_native_windows_refuses_symlinked_app_directory(tmp_path, monkeypatch):
    local = tmp_path / "local"
    monkeypatch.setenv("LOCALAPPDATA", str(local))
    real_dir = tmp_path / "native-real" / "useorlose-gui"
    real_dir.mkdir(parents=True)
    real_leaf = real_dir / "settings.json"
    real_leaf.write_bytes(KNOWN_BYTES)
    directory = local / "useorlose-gui"
    directory.parent.mkdir(parents=True)
    try:
        directory.symlink_to(real_dir, target_is_directory=True)
    except OSError:
        pytest.skip("Creating links requires privileges on this system")
    assert load_settings().useorlose_path == ""
    with pytest.raises(OSError):
        save_settings(GuiSettings(useorlose_path="./x"))
    assert real_leaf.read_bytes() == KNOWN_BYTES
