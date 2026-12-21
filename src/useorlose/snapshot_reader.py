"""The locked, identity-checked desktop snapshot reader (issue #161).

Closes CORE-002 / SEC-001: the desktop Calendar and the CLI calendar commands
draw from one detached copy of the canonical store files, taken under the
shared datastore read lock with the selected root pinned and every opened
object verified. All locks are released before the caller renders; reading
creates, rewrites and removes nothing.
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
    LEAF_LOCK,
    _observe,
    _pin_of,
    _reparse,
    _SnapshotGate,
    _stat_at,
    _stat_path,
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
        if _stat_path(gate.base) is not None:
            raise AccountingError("STORE_CHANGED", _RETRY)
        _observe("snapshot_accepted")
        return {}
    files: dict[str, Any] = {}
    containers: list[tuple[str, int]] = []
    recognized: list[tuple[int, str, str, tuple]] = []
    try:
        for container in _CANONICAL_CONTAINERS:
            try:
                container_fd = _open_container(gate, container)
            except FileNotFoundError:
                continue
            containers.append((container, container_fd))
            try:
                names = sorted(
                    entry.name
                    for entry in _container_entries(gate, container, container_fd)
                    if entry.name.endswith(".json")
                )
                for name in names:
                    relative = f"{container}/{name}"
                    files[relative], pin = _read_regular_json(gate, container_fd, name, relative)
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
                files["config.json"], pin = _read_opened_json(gate, config_fd, gate.root, "config.json", "config.json")
                recognized.append((gate.root, "config.json", "config.json", pin))
            finally:
                os.close(config_fd)
        _observe("snapshot_copied")
        _accept(gate, containers, recognized)
        _observe("snapshot_accepted")
        return {key: files[key] for key in sorted(files)}
    finally:
        for _, fd in containers:
            os.close(fd)


def _container_entries(gate: _SnapshotGate, container: str, container_fd: int):
    """Direct children of a pinned container (handle-relative where possible)."""
    if not _WINDOWS:
        return os.scandir(container_fd)
    return os.scandir(gate.base / container)


def _open_container(gate: _SnapshotGate, container: str) -> int:
    """Pin one canonical container directory with a no-follow handle."""
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    try:
        if not _WINDOWS:
            fd = os.open(container, flags, dir_fd=gate.root)
        else:
            fd = os.open(gate.base / container, flags)
    except FileNotFoundError:
        raise
    except OSError as exc:
        if exc.errno == errno.ELOOP:
            raise ValueError(f"Store container {container!r} must not be a symbolic link") from exc
        if exc.errno == errno.ENOTDIR:
            # Some kernels report ENOTDIR (not ELOOP) for a linked container;
            # distinguish a link from a plain wrong-type entry.
            entry = _stat_at(gate.root, container) if not _WINDOWS else _stat_path(gate.base / container)
            if entry is not None and stat.S_ISLNK(entry.st_mode):
                raise ValueError(f"Store container {container!r} must not be a symbolic link") from exc
            raise ValueError(f"Store container {container!r} must be a real directory") from exc
        raise
    try:
        info = os.fstat(fd)
        if not stat.S_ISDIR(info.st_mode) or _reparse(info):
            raise ValueError(f"Store container {container!r} must be a real directory")
        named = _stat_at(gate.root, container) if not _WINDOWS else _stat_path(gate.base / container)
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
    flags = os.O_RDONLY | os.O_NOFOLLOW | (0 if _WINDOWS else os.O_NONBLOCK)
    try:
        if not _WINDOWS:
            fd = os.open(name, flags, dir_fd=dir_fd)
        else:
            fd = os.open(gate.base / relative, flags)
    except FileNotFoundError as exc:
        raise FileNotFoundError(f"Store file {relative!r} disappeared during the snapshot") from exc
    except OSError as exc:
        if exc.errno == errno.ELOOP:
            raise ValueError(f"Store file {relative!r} must not be a symbolic link") from exc
        raise OSError(exc.errno, f"Store file {relative!r} is unreadable: {exc.strerror}") from exc
    return fd


def _read_regular_json(gate: _SnapshotGate, dir_fd: int, name: str, relative: str) -> tuple[Any, tuple]:
    """Read one opened, verified regular file as a JSON object."""
    fd = _open_regular(gate, dir_fd, name, relative)
    try:
        return _read_opened_json(gate, fd, dir_fd, name, relative)
    finally:
        os.close(fd)


def _read_opened_json(gate: _SnapshotGate, fd: int, dir_fd: int, name: str, relative: str) -> tuple[Any, tuple]:
    info = os.fstat(fd)
    if not stat.S_ISREG(info.st_mode) or _reparse(info):
        raise ValueError(f"Store file {relative!r} must be an ordinary file")
    named = _stat_at(dir_fd, name) if not _WINDOWS else _stat_path(gate.base / relative)
    if named is None or not os.path.samestat(named, info):
        raise AccountingError("STORE_CHANGED", f"Store file {relative!r} changed while opening; retry the command.")
    return _parse_json_fd(fd, relative), _pin_of(info)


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
    containers: list[tuple[str, int]],
    recognized: list[tuple[int, str, str, tuple]],
) -> None:
    """Re-verify the root, selection, leaf and every recognized object."""
    root_info = os.fstat(gate.root)
    current = _stat_path(gate.base)
    if current is None or not os.path.samestat(current, root_info):
        raise AccountingError("STORE_CHANGED", "The selected data folder changed while reading; retry the command.")
    if _pin_of(root_info) != gate.root_pin:
        raise AccountingError("STORE_CHANGED", "The selected data folder changed while reading; retry the command.")
    gate.verify_selection()
    leaf = _stat_at(gate.root, LEAF_LOCK) if not _WINDOWS else _stat_path(gate.base / LEAF_LOCK)
    if gate.leaf_present:
        if leaf is None or not os.path.samestat(leaf, os.fstat(gate.leaf_fd)):
            raise AccountingError("STORE_CHANGED", "The datastore lock changed while reading; retry the command.")
    elif leaf is not None:
        raise AccountingError("STORE_CHANGED", _RETRY)
    for container, fd in containers:
        now = _stat_at(gate.root, container) if not _WINDOWS else _stat_path(gate.base / container)
        if now is None or not os.path.samestat(now, os.fstat(fd)):
            raise AccountingError(
                "STORE_CHANGED", f"Store container {container!r} changed while reading; retry the command."
            )
    for dir_fd, relative, name, pin in recognized:
        now = _stat_at(dir_fd, name) if not _WINDOWS else _stat_path(gate.base / relative)
        if now is None or _pin_of(now) != pin:
            raise AccountingError("STORE_CHANGED", f"Store file {relative!r} changed while reading; retry the command.")
