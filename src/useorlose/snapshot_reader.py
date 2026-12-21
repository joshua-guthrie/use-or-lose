"""The locked, identity-checked desktop snapshot reader (issue #161).

Closes CORE-002 / SEC-001: the desktop Calendar and the CLI calendar commands
draw from one detached copy of the canonical store files, taken under the
shared datastore read lock with the selected root pinned and every opened
object verified. All locks are released before the caller renders; reading
creates, rewrites and removes nothing.

Windows (per the R3 correction) performs every open through the native
``_win_snapshot_*`` helpers relative to verified directory handles — never a
path-based fallback — so intermediate reparse points cannot redirect a read.
POSIX keeps the ``dir_fd`` no-follow opens unchanged.
"""

from __future__ import annotations

import errno
import json
import os
import stat
from pathlib import Path
from typing import Any

from .cross_year import AccountingError
from .default_store import Selection
from .locking import (
    _ERROR_NO_MORE_FILES,
    _FILE_GENERIC_READ,
    _FILE_ID_EXTD_DIRECTORY_INFO,
    _FILE_ID_EXTD_DIRECTORY_RESTART_INFO,
    _FILE_LIST_DIRECTORY,
    _FILE_READ_ATTRIBUTES,
    _FILE_TRAVERSE,
    LEAF_LOCK,
    _observe,
    _pin_of,
    _reparse,
    _SnapshotGate,
    _SnapshotOpenRefused,
    _stat_at,
    _stat_path,
    _win_bindings,
    _win_snapshot_info,
    _win_snapshot_open_at,
    datastore_read_lock,
)

_CANONICAL_CONTAINERS = ("leave_years", "holiday_cache")
_WINDOWS = os.name == "nt"
_RETRY = "A writer started while the calendar was being read; retry the command."


def read_desktop_snapshot(data_dir: Path, *, selection: Selection | None = None) -> dict[str, Any]:
    """Copy the canonical store files for rendering, then release every lock.

    ``selection`` pins the desktop selection: the GUI passes its original
    ``Selection``; the CLI dispatch passes the selection it resolved (default,
    inherited or explicit). With ``selection=None`` the path is read as an
    explicit, already-resolved store. The returned values are freshly parsed,
    detached objects in sorted relative-key order; nothing on disk is created
    or rewritten.
    """
    base = selection.path if selection is not None else Path(data_dir).absolute()
    if selection is None:
        base = base.resolve()
        selection = Selection(base)
    with datastore_read_lock(base, selection=selection) as gate:
        return _copy_canonical(gate)


def _copy_canonical(gate: _SnapshotGate) -> dict[str, Any]:
    if gate.root is None:
        # An absent root snapshots as an empty store; reading creates nothing.
        if _WINDOWS:
            # A fresh guarded walk must still find the root absent.
            gate.verify_selection()
        elif _stat_path(gate.base) is not None:
            raise AccountingError("STORE_CHANGED", _RETRY)
        _observe("snapshot_accepted")
        return {}
    files: dict[str, Any] = {}
    containers: list[tuple[str, int, tuple]] = []
    recognized: list[tuple[int, str, str, tuple]] = []
    try:
        for container in _CANONICAL_CONTAINERS:
            try:
                opened = _open_container(gate, container)
            except FileNotFoundError:
                continue
            if _WINDOWS:
                container_fd, container_pin = opened
            else:
                container_fd, container_pin = opened, None
            containers.append((container, container_fd, container_pin))
            try:
                entries = [
                    (entry_name, identity)
                    for entry_name, identity in _container_entries(gate, container, container_fd)
                    if entry_name.endswith(".json")
                ]
                _observe("container_enumerated")
                for name, expected in sorted(entries):
                    relative = f"{container}/{name}"
                    files[relative], pin = _read_regular_json(gate, container_fd, name, relative, expected=expected)
                    recognized.append((container_fd, relative, name, pin))
            except BaseException:
                os.close(container_fd)
                containers.pop()
                raise
        try:
            config_fd = _open_regular(gate, gate.root, "config.json", "config.json")
        except FileNotFoundError:
            config_fd = None
        if config_fd is not None:
            try:
                verified_pin = None
                if _WINDOWS:
                    verified_pin = _verify_win_config_reopen(gate, config_fd)
                files["config.json"], pin = _read_opened_json(
                    gate, config_fd, gate.root, "config.json", "config.json", pin=verified_pin
                )
                recognized.append((gate.root, "config.json", "config.json", pin))
            finally:
                os.close(config_fd)
        _observe("snapshot_copied")
        _accept(gate, containers, recognized)
        _observe("snapshot_accepted")
        return {key: files[key] for key in sorted(files)}
    finally:
        for _, fd, _pin in containers:
            os.close(fd)


def _container_entries(gate: _SnapshotGate, container: str, container_fd: int):
    """Direct children of a pinned container with their enumerated identity.

    POSIX yields ``(name, None)`` from a handle-relative scandir. Windows
    yields ``(name, (file_id_high, file_id_low, creation_time))`` from
    ``GetFileInformationByHandleEx`` directory batches, so each recognized
    child can be compared with its verified open before parsing.
    """
    if not _WINDOWS:
        return ((entry.name, None) for entry in os.scandir(container_fd))
    return _win_enumerate_directory(gate, container, container_fd)


def _win_enumerate_directory(gate: _SnapshotGate, container: str, container_fd: int):
    """Handle-based directory enumeration with bounded records (Windows)."""
    bindings = _win_bindings()
    handle = bindings.msvcrt.get_osfhandle(container_fd)
    buffer = bindings.ctypes.create_string_buffer(65536)
    info_class = _FILE_ID_EXTD_DIRECTORY_RESTART_INFO
    header_size = bindings.ctypes.sizeof(bindings.FileIdExtdDirInfo)
    while True:
        ok = bindings.kernel32.GetFileInformationByHandleEx(handle, info_class, buffer, bindings.ctypes.sizeof(buffer))
        if not ok:
            if bindings.ctypes.get_last_error() == _ERROR_NO_MORE_FILES:
                return
            raise OSError(bindings.ctypes.get_last_error(), f"Could not enumerate store container {container!r}")
        info_class = _FILE_ID_EXTD_DIRECTORY_INFO
        offset = 0
        while True:
            try:
                record = bindings.FileIdExtdDirInfo.from_buffer(buffer, offset)
            except ValueError as exc:
                raise ValueError(f"Corrupt directory enumeration for store container {container!r}") from exc
            name_length = record.FileNameLength
            if not name_length or name_length % 2 or offset + header_size + name_length > len(buffer):
                raise ValueError(f"Corrupt directory enumeration for store container {container!r}")
            name = buffer[offset + header_size : offset + header_size + name_length].decode("utf-16-le")
            if "\x00" in name or "/" in name or "\\" in name:
                raise ValueError(f"Corrupt directory enumeration for store container {container!r}")
            yield name, (record.FileId.high, record.FileId.low, record.CreationTime)
            if record.NextEntryOffset == 0:
                break
            offset += record.NextEntryOffset


def _open_container(gate: _SnapshotGate, container: str):
    """Pin one canonical container directory with a no-follow handle.

    Windows returns ``(fd, native_pin)``; POSIX returns the verified ``fd``.
    """
    if _WINDOWS:
        try:
            fd = _win_snapshot_open_at(
                gate.root,
                container,
                access=_FILE_TRAVERSE | _FILE_LIST_DIRECTORY | _FILE_READ_ATTRIBUTES,
                directory=True,
                call="container open",
            )
        except _SnapshotOpenRefused as exc:
            if exc.reason in ("symbolic link", "symbolic link or reparse point"):
                raise ValueError(f"Store container {container!r} must not be {exc.reason}: {exc}") from exc
            raise ValueError(f"Store container {container!r} must be a real directory: {exc}") from exc
        except (ValueError, OSError) as exc:
            raise ValueError(f"Store container {container!r} must be a real directory: {exc}") from exc
        if fd is None:
            raise FileNotFoundError(container)
        try:
            pin = _win_snapshot_info(fd, kind="directory", label=f"Store container {container!r}")
        except BaseException:
            os.close(fd)
            raise
        return fd, pin
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    try:
        fd = os.open(container, flags, dir_fd=gate.root)
    except FileNotFoundError:
        raise
    except OSError as exc:
        if exc.errno == errno.ELOOP:
            raise ValueError(f"Store container {container!r} must not be a symbolic link") from exc
        if exc.errno == errno.ENOTDIR:
            # Some kernels report ENOTDIR (not ELOOP) for a linked container;
            # distinguish a link from a plain wrong-type entry.
            entry = _stat_at(gate.root, container)
            if entry is not None and stat.S_ISLNK(entry.st_mode):
                raise ValueError(f"Store container {container!r} must not be a symbolic link") from exc
            raise ValueError(f"Store container {container!r} must be a real directory") from exc
        raise
    try:
        info = os.fstat(fd)
        if not stat.S_ISDIR(info.st_mode) or _reparse(info):
            raise ValueError(f"Store container {container!r} must be a real directory")
        named = _stat_at(gate.root, container)
        if named is None or not os.path.samestat(named, info):
            raise AccountingError(
                "STORE_CHANGED", f"Store container {container!r} changed while opening; retry the command."
            )
        return fd
    except BaseException:
        os.close(fd)
        raise


def _open_regular(gate: _SnapshotGate, dir_fd: int, name: str, relative: str) -> int:
    """Open one recognized file through a pinned directory, never a name alone."""
    if _WINDOWS:
        try:
            fd = _win_snapshot_open_at(
                dir_fd, name, access=_FILE_GENERIC_READ, share_delete=True, directory=False, call="store file open"
            )
        except _SnapshotOpenRefused as exc:
            if exc.reason == "changed":
                # STATUS_DELETE_PENDING: the pinned container was replaced
                # while the snapshot copy held its handle (issue #161).
                raise AccountingError(
                    "STORE_CHANGED", f"Store file {relative!r} changed while opening; retry the command."
                ) from exc
            if exc.reason == "directory":
                raise ValueError(f"Store file {relative!r} must be an ordinary file: {exc}") from exc
            raise ValueError(f"Store file {relative!r} must not be {exc.reason}: {exc}") from exc
        except OSError as exc:
            raise OSError(exc.errno, f"Store file {relative!r} is unreadable: {exc}") from exc
        if fd is None:
            raise FileNotFoundError(f"Store file {relative!r} disappeared during the snapshot")
        return fd
    flags = os.O_RDONLY | os.O_NOFOLLOW | (0 if _WINDOWS else os.O_NONBLOCK)
    try:
        fd = os.open(name, flags, dir_fd=dir_fd)
    except FileNotFoundError as exc:
        raise FileNotFoundError(f"Store file {relative!r} disappeared during the snapshot") from exc
    except OSError as exc:
        if exc.errno == errno.ELOOP:
            raise ValueError(f"Store file {relative!r} must not be a symbolic link") from exc
        raise OSError(exc.errno, f"Store file {relative!r} is unreadable: {exc.strerror}") from exc
    return fd


def _read_regular_json(
    gate: _SnapshotGate, dir_fd: int, name: str, relative: str, *, expected: tuple | None = None
) -> tuple[Any, tuple]:
    """Read one opened, verified regular file as a JSON object."""
    fd = _open_regular(gate, dir_fd, name, relative)
    try:
        return _read_opened_json(gate, fd, dir_fd, name, relative, expected=expected)
    finally:
        os.close(fd)


def _read_opened_json(
    gate: _SnapshotGate,
    fd: int,
    dir_fd: int,
    name: str,
    relative: str,
    *,
    expected: tuple | None = None,
    pin: tuple | None = None,
) -> tuple[Any, tuple]:
    if _WINDOWS:
        if pin is None:
            pin = _win_snapshot_info(fd, kind="file", label=f"Store file {relative!r}")
        if expected is not None and (pin[1], pin[2], pin[3]) != expected:
            raise AccountingError("STORE_CHANGED", f"Store file {relative!r} changed while opening; retry the command.")
        return _parse_json_fd(fd, relative), pin
    info = os.fstat(fd)
    if not stat.S_ISREG(info.st_mode) or _reparse(info):
        raise ValueError(f"Store file {relative!r} must be an ordinary file")
    named = _stat_at(dir_fd, name)
    if named is None or not os.path.samestat(named, info):
        raise AccountingError("STORE_CHANGED", f"Store file {relative!r} changed while opening; retry the command.")
    return _parse_json_fd(fd, relative), _pin_of(info)


def _verify_win_config_reopen(gate: _SnapshotGate, config_fd: int) -> tuple:
    """Windows: config.json must match a metadata reopen of the same name."""
    reopen = _win_snapshot_open_at(
        gate.root, "config.json", access=_FILE_READ_ATTRIBUTES, share_delete=True, directory=False, call="config reopen"
    )
    if reopen is None:
        raise FileNotFoundError("Store file 'config.json' disappeared during the snapshot")
    try:
        pin = _win_snapshot_info(config_fd, kind="file", label="Store file 'config.json'")
        again = _win_snapshot_info(reopen, kind="file", label="Store file 'config.json'")
        if pin != again:
            raise AccountingError("STORE_CHANGED", "Store file 'config.json' changed while opening; retry the command.")
        return pin
    finally:
        os.close(reopen)


def _parse_json_fd(fd: int, relative: str) -> Any:
    try:
        with os.fdopen(os.dup(fd), "r", encoding="utf-8") as handle:
            text = handle.read()
    except UnicodeDecodeError as exc:
        raise ValueError(f"Store file {relative!r} is not UTF-8 JSON") from exc
    try:
        value = json.loads(text)
    except json.JSONDecodeError as exc:
        raise ValueError(f"Store file {relative!r} is not valid JSON: {exc.msg}") from exc
    if not isinstance(value, dict):
        raise ValueError(f"Store file {relative!r} must contain a JSON object")
    return value


def _accept(
    gate: _SnapshotGate,
    containers: list[tuple[str, int, tuple]],
    recognized: list[tuple[int, str, str, tuple]],
) -> None:
    """Re-verify the root, selection, leaf and every recognized object."""
    if _WINDOWS:
        return _accept_windows(gate, containers, recognized)
    root_info = os.fstat(gate.root)
    current = _stat_path(gate.base)
    if current is None or not os.path.samestat(current, root_info):
        raise AccountingError("STORE_CHANGED", "The selected data folder changed while reading; retry the command.")
    if _pin_of(root_info) != gate.root_pin:
        raise AccountingError("STORE_CHANGED", "The selected data folder changed while reading; retry the command.")
    gate.verify_selection()
    leaf = _stat_at(gate.root, LEAF_LOCK)
    if gate.leaf_present:
        if leaf is None or not os.path.samestat(leaf, os.fstat(gate.leaf_fd)):
            raise AccountingError("STORE_CHANGED", "The datastore lock changed while reading; retry the command.")
    elif leaf is not None:
        raise AccountingError("STORE_CHANGED", _RETRY)
    for container, fd, _pin in containers:
        now = _stat_at(gate.root, container)
        if now is None or not os.path.samestat(now, os.fstat(fd)):
            raise AccountingError(
                "STORE_CHANGED", f"Store container {container!r} changed while reading; retry the command."
            )
    for dir_fd, relative, name, pin in recognized:
        now = _stat_at(dir_fd, name)
        if now is None or _pin_of(now) != pin:
            raise AccountingError("STORE_CHANGED", f"Store file {relative!r} changed while reading; retry the command.")


def _accept_windows(
    gate: _SnapshotGate,
    containers: list[tuple[str, int, tuple]],
    recognized: list[tuple[int, str, str, tuple]],
) -> None:
    """Windows acceptance: guarded root rewalk plus relative metadata reopens.

    An absent leaf that appears invalidates the speculative copy (a retry,
    never a second lock acquisition). A recognized entry that disappeared or
    changed after discovery is an error, never an omitted key.
    """
    gate.verify_selection()
    leaf_fd = _win_snapshot_open_at(
        gate.root, LEAF_LOCK, access=_FILE_READ_ATTRIBUTES, share_delete=False, directory=False, call="leaf recheck"
    )
    leaf_now = None
    if leaf_fd is not None:
        try:
            leaf_now = _win_snapshot_info(leaf_fd, kind="file", label="Datastore lock")
        except (ValueError, OSError):
            leaf_now = "invalid"
        finally:
            os.close(leaf_fd)
    if gate.leaf_present:
        if leaf_now != gate.leaf_pin:
            raise AccountingError("STORE_CHANGED", "The datastore lock changed while reading; retry the command.")
    elif leaf_fd is not None:
        raise AccountingError("STORE_CHANGED", _RETRY)
    for container, fd, pin in containers:
        now = _win_reopen_identity(
            gate.root,
            container,
            access=_FILE_TRAVERSE | _FILE_LIST_DIRECTORY | _FILE_READ_ATTRIBUTES,
            kind="directory",
            directory=True,
        )
        if now != pin:
            raise AccountingError(
                "STORE_CHANGED", f"Store container {container!r} changed while reading; retry the command."
            )
    for dir_fd, relative, name, pin in recognized:
        now = _win_reopen_identity(dir_fd, name, access=_FILE_READ_ATTRIBUTES, kind="file", directory=False)
        if now != pin:
            raise AccountingError("STORE_CHANGED", f"Store file {relative!r} changed while reading; retry the command.")


def _win_reopen_identity(parent_fd: int, name: str, *, access: int, kind: str, directory: bool):
    """Reopen one name relative to its pinned parent and re-verify it."""
    fd = _win_snapshot_open_at(
        parent_fd, name, access=access, share_delete=True, directory=directory, call="acceptance reopen"
    )
    if fd is None:
        return None
    try:
        return _win_snapshot_info(fd, kind=kind, label=f"Store entry {name!r}")
    except (ValueError, OSError):
        return "invalid"
    finally:
        os.close(fd)
