"""Persist calendar GUI preferences independently from leave ledger data.

The settings file lives in a per-user application directory. On POSIX the
loader and saver verify that the application directory and the settings leaf
belong to the effective user and are not writable by anyone else before they
trust or replace the stored values. On Windows the file keeps the user's
profile permissions; observable links/reparse points and non-regular leaves
are refused with the platform's non-following metadata.
"""

from __future__ import annotations

import json
import os
import stat
import sys
import tempfile
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import BinaryIO

_SETTINGS_DIRECTORY = "useorlose-gui"
_SETTINGS_FILE = "settings.json"
# Fields that select filesystem locations; a non-string value in a saved
# file is treated as an invalid settings document instead of being applied.
_PATH_FIELDS = ("useorlose_path", "data_dir", "pdf_export_folder")
_O_DIRECTORY = getattr(os, "O_DIRECTORY", 0)
_O_NOFOLLOW = getattr(os, "O_NOFOLLOW", 0)


@dataclass
class GuiSettings:
    """User preferences and reminder state stored by the calendar GUI."""

    useorlose_path: str = ""
    data_dir: str = ""
    first_day_of_week: str = "Sunday"
    payday_offset_days: int = 6
    show_auto_accruals: bool = False
    show_holidays: bool = True
    show_paydays: bool = True
    show_pay_period_end: bool = True
    font_size: int = 10
    print_orientation: str = "Landscape"
    pdf_export_folder: str = ""
    automatic_update_checks: bool = True
    last_update_check_utc: str = ""
    last_update_notified_version: str = ""
    expiration_reminder_pay_periods: list[int] = field(default_factory=lambda: [1, 3, 6, 12])
    last_expiration_reminder_date: str = ""


def settings_path() -> Path:
    """Return the platform-appropriate per-user GUI settings path."""
    if sys.platform.startswith("win"):
        base = Path(os.getenv("LOCALAPPDATA") or Path.home() / "AppData" / "Local")
    else:
        base = Path(os.getenv("XDG_CONFIG_HOME") or Path.home() / ".config")
    return base / _SETTINGS_DIRECTORY / _SETTINGS_FILE


def _owned_by_effective_user(info: os.stat_result) -> bool:
    """Return whether the inspected entry belongs to the effective user."""
    return info.st_uid == os.geteuid()


def load_settings() -> GuiSettings:
    """Load recognized settings, falling back safely when the file is invalid."""
    path = settings_path()
    try:
        raw = _read_settings_bytes(path)
    except OSError:
        return GuiSettings()
    if raw is None:
        return GuiSettings()
    try:
        data = json.loads(raw.decode("utf-8"))
    except Exception:
        return GuiSettings()
    if not isinstance(data, dict):
        return GuiSettings()
    if any(key in data and not isinstance(data[key], str) for key in _PATH_FIELDS):
        return GuiSettings()
    settings = GuiSettings()
    for key in asdict(settings):
        if key in data:
            setattr(settings, key, data[key])
    return settings


def save_settings(settings: GuiSettings) -> None:
    """Write all current GUI settings to the per-user configuration file."""
    document = (json.dumps(asdict(settings), indent=2) + "\n").encode("utf-8")
    path = settings_path()
    if sys.platform.startswith("win"):
        _write_settings_bytes_windows(path, document)
    else:
        _write_settings_bytes_posix(path, document)


def _read_settings_bytes(path: Path) -> bytes | None:
    """Read the settings leaf only when its location and entry are trusted."""
    if sys.platform.startswith("win"):
        return _read_settings_bytes_windows(path)
    return _read_settings_bytes_posix(path)


def _write_temp_document(handle: BinaryIO, document: bytes) -> None:
    """Write the complete document and flush it before the file is closed."""
    handle.write(document)
    handle.flush()


# ---------------------------------------------------------------------------
# POSIX: owner-only settings enforced with directory-descriptor operations.


def _open_trusted_settings_directory(directory: Path) -> int:
    """Open the settings directory without following its final component.

    The returned descriptor is verified to be a real directory owned by the
    effective user with no group/other write bits. Raises OSError otherwise.
    """
    flags = os.O_RDONLY | _O_DIRECTORY | _O_NOFOLLOW
    fd = os.open(directory, flags)
    try:
        info = os.fstat(fd)
        _require_trusted_directory(info)
    except OSError:
        os.close(fd)
        raise
    return fd


def _require_trusted_directory(info: os.stat_result) -> None:
    if not stat.S_ISDIR(info.st_mode):
        raise OSError("GUI settings location is not a directory")
    if not _owned_by_effective_user(info):
        raise PermissionError("GUI settings directory is not owned by the current user")
    if info.st_mode & (stat.S_IWGRP | stat.S_IWOTH):
        raise PermissionError("GUI settings directory is writable by other users")


def _require_trusted_leaf(info: os.stat_result) -> None:
    if not stat.S_ISREG(info.st_mode):
        raise OSError("GUI settings file is not a regular file")
    if not _owned_by_effective_user(info):
        raise PermissionError("GUI settings file is not owned by the current user")
    if info.st_nlink > 1:
        raise OSError("GUI settings file has more than one hard link")
    if info.st_mode & (stat.S_IWGRP | stat.S_IWOTH):
        raise PermissionError("GUI settings file is writable by other users")


def _read_settings_bytes_posix(path: Path) -> bytes | None:
    directory = path.parent
    try:
        dir_fd = _open_trusted_settings_directory(directory)
    except FileNotFoundError:
        return None
    try:
        flags = os.O_RDONLY | _O_NOFOLLOW | os.O_NONBLOCK
        try:
            fd = os.open(path.name, flags, dir_fd=dir_fd)
        except FileNotFoundError:
            return None
        with os.fdopen(fd, "rb") as handle:
            # fstat the opened descriptor before reading bytes: a swapped
            # symlink or a FIFO is refused without following or blocking.
            _require_trusted_leaf(os.fstat(fd))
            return handle.read()
    finally:
        os.close(dir_fd)


def _write_settings_bytes_posix(path: Path, document: bytes) -> None:
    directory = path.parent
    try:
        dir_fd = _open_trusted_settings_directory(directory)
    except FileNotFoundError:
        directory.mkdir(parents=True, mode=0o700)
        dir_fd = _open_trusted_settings_directory(directory)
    try:
        _require_safe_leaf_or_missing(dir_fd, path.name)
        _write_and_replace_leaf(dir_fd, document)
    finally:
        os.close(dir_fd)


def _require_safe_leaf_or_missing(dir_fd: int, leaf_name: str) -> None:
    """Refuse an unsafe existing leaf; allow a missing or safe leaf."""
    flags = os.O_RDONLY | _O_NOFOLLOW | os.O_NONBLOCK
    try:
        fd = os.open(leaf_name, flags, dir_fd=dir_fd)
    except FileNotFoundError:
        return
    try:
        info = os.fstat(fd)
    finally:
        os.close(fd)
    _require_trusted_leaf(info)


def _write_and_replace_leaf(dir_fd: int, document: bytes) -> None:
    """Write a private sibling temp file and publish it over the settings leaf.

    Descriptor ownership model: this function is the sole owner of the raw
    descriptor from ``os.open`` until its own ``os.close``. The stream wraps
    the descriptor with ``closefd=False``, so closing the stream (successfully
    or on failure, including an allocation failure inside ``os.fdopen``)
    never releases the number; it can therefore never be reused by an
    unrelated file before the cleanup runs. The raw descriptor is closed
    with a single attempt, after the stream closes and before the
    replacement; once that attempt has been made the number is considered
    released even if the close reported an error. The single cleanup path
    closes it only while this function still owns it, and removes the temp
    file after the stream closes, so descriptor setup, write, flush, close,
    and replacement failures all leave the old leaf byte-for-byte unchanged
    and no sibling temp behind.
    """
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | _O_NOFOLLOW
    name = ""
    fd = -1
    for _ in range(16):
        candidate = f".settings-{os.urandom(8).hex()}.tmp"
        try:
            fd = os.open(candidate, flags, 0o600, dir_fd=dir_fd)
        except FileExistsError:
            continue
        name = candidate
        break
    if fd < 0:
        raise OSError("Could not reserve a temporary GUI settings file.")
    fd_open = True
    try:
        os.fchmod(fd, 0o600)
        handle = os.fdopen(fd, "wb", closefd=False)
        try:
            _write_temp_document(handle, document)
        finally:
            handle.close()
        try:
            os.close(fd)
        finally:
            # A single close attempt: Linux close(2) can release the number
            # and then report an error, so the number is considered released
            # regardless of the outcome and is never closed again.
            fd_open = False
        os.replace(name, _SETTINGS_FILE, src_dir_fd=dir_fd, dst_dir_fd=dir_fd)
    except BaseException:
        if fd_open:
            # The number still provably refers to our temp file: the stream
            # never releases it (closefd=False) and it has not been closed
            # yet, so no unrelated file can hold it.
            _close_best_effort(fd)
        _remove_temp(dir_fd, name)
        raise


def _close_best_effort(fd: int) -> None:
    """Close a raw descriptor this module still owns; ignore failures."""
    try:
        os.close(fd)
    except OSError:
        pass


def _remove_temp(dir_fd: int, name: str) -> None:
    try:
        os.unlink(name, dir_fd=dir_fd)
    except OSError:
        pass


# ---------------------------------------------------------------------------
# Windows: profile-folder permissions with observable-link refusal.


def _windows_is_reparse(info: os.stat_result) -> bool:
    """Return whether Windows metadata marks the entry as a link/reparse point."""
    flag = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)
    attributes = getattr(info, "st_file_attributes", 0)
    return bool(attributes & flag)


def _require_windows_directory(directory: Path) -> None:
    info = os.lstat(directory)
    if not stat.S_ISDIR(info.st_mode):
        raise OSError("GUI settings location is not a directory")
    if _windows_is_reparse(info):
        raise OSError("GUI settings location is a link")


def _require_windows_leaf(info: os.stat_result) -> None:
    if not stat.S_ISREG(info.st_mode):
        raise OSError("GUI settings file is not a regular file")
    if _windows_is_reparse(info):
        raise OSError("GUI settings file is a link")


def _read_settings_bytes_windows(path: Path) -> bytes | None:
    _require_windows_directory(path.parent)
    try:
        info = os.lstat(path)
    except FileNotFoundError:
        return None
    _require_windows_leaf(info)
    return path.read_bytes()


def _write_settings_bytes_windows(path: Path, document: bytes) -> None:
    directory = path.parent
    try:
        _require_windows_directory(directory)
    except FileNotFoundError:
        directory.mkdir(parents=True, exist_ok=True)
        _require_windows_directory(directory)
    try:
        info = os.lstat(path)
    except FileNotFoundError:
        info = None
    if info is not None:
        _require_windows_leaf(info)
    fd, temp_name = tempfile.mkstemp(dir=directory, prefix=".settings-", suffix=".tmp")
    temp_path = Path(temp_name)
    fd_open = True
    try:
        handle = os.fdopen(fd, "wb", closefd=False)
        try:
            _write_temp_document(handle, document)
        finally:
            handle.close()
        try:
            os.close(fd)
        finally:
            # A single close attempt: the number is considered released
            # regardless of the outcome and is never closed again.
            fd_open = False
        os.replace(temp_name, path)
    except BaseException:
        # The single cleanup path runs after the handle closes, so Windows
        # can delete the temp file even when the write, flush, or close
        # failed while the handle was still open. Descriptor ownership model:
        # the stream wraps the raw descriptor with closefd=False, so no
        # fdopen outcome ever releases the number; it still provably refers
        # to our temp file while fd_open is true and the close has not been
        # attempted. After the single close attempt the number may have been
        # reused, so the cleanup never touches it again.
        if fd_open:
            _close_best_effort(fd)
        _remove_temp_path(temp_path)
        raise


def _remove_temp_path(temp: Path) -> None:
    try:
        temp.unlink()
    except OSError:
        pass
