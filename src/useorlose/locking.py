"""OS-backed transaction locks shared by CLI, GUI backends, and MCP callers."""

from __future__ import annotations

import ctypes
import errno
import os
import re
import stat
import sys
import time
from contextlib import ExitStack, contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

import portalocker
import typer
from typer.core import TyperCommand

from .default_store import (
    RESELECT_FOLDER,
    SESSION,
    SESSION_STAMP,
    SESSION_UPDATE,
    DefaultSession,
    Selection,
    SessionIdentity,
    UnsafeStore,
    check_current_root,
    check_new_root,
    current_root_stamp,
    is_default_selection,
    session_identity,
    store_namespace,
)

LEAF_LOCK = ".useorlose.lock"
_selected_default = ContextVar("selected_default", default=None)
_session_write = ContextVar("default_session_write", default=None)
# The Calendar dispatch hands the resolved selection to ``run_calendar``.
_calendar_selection = ContextVar("calendar_selection", default=None)
# Test-only event points around the real locking, sampling and rendering.
_snapshot_observer = ContextVar("snapshot_observer", default=None)
Recovery = Literal["import", "reconciliation"]

# --- Windows native constants (values only; the bindings load lazily on
# Windows). Every value follows the Microsoft API references in the R3
# correction for issue #161. None of these is used on POSIX. ---
_STATUS_OBJECT_NAME_NOT_FOUND = 0xC0000034 - (1 << 32)
_STATUS_OBJECT_PATH_NOT_FOUND = 0xC000003A - (1 << 32)
_STATUS_NO_SUCH_FILE = 0xC000000F - (1 << 32)
# DesiredAccess bits.
_FILE_TRAVERSE = 0x00000020
_FILE_LIST_DIRECTORY = 0x00000001
_FILE_READ_ATTRIBUTES = 0x00000080
_FILE_GENERIC_READ = 0x00120089
_FILE_SHARE_READ = 0x00000001
_FILE_SHARE_WRITE = 0x00000002
_FILE_SHARE_DELETE = 0x00000004
_OBJ_CASE_INSENSITIVE = 0x00000040
# OBJ_DONT_REPARSE: 0x1000 (OBJECT_ATTRIBUTES attribute bit), NOT 0x10000000 —
# the wrong value made NtOpenFile return STATUS_INVALID_PARAMETER on every
# relative open. With this bit the object manager stops the parse at a
# reparse entry instead of following it.
_OBJ_DONT_REPARSE = 0x00001000
# SYNCHRONIZE access must be requested on every snapshot NtOpenFile: the
# handle is used with waitable synchronization (portalocker on the leaf,
# fstat/identity queries elsewhere), and Windows refuses the open without it.
_SYNCHRONIZE = 0x00100000
# CreateOptions bits. FILE_OPEN_REPARSE_POINT is deliberately NOT used: it is
# mutually exclusive with OBJ_DONT_REPARSE (the combination fails every open
# with STATUS_INVALID_PARAMETER), and this reader never opens a reparse
# point itself — OBJ_DONT_REPARSE makes the open stop at the link, which the
# caller then refuses.
_FILE_SYNCHRONOUS_IO_NONALERT = 0x00000020
_FILE_DIRECTORY_FILE = 0x00000001
_FILE_NON_DIRECTORY_FILE = 0x00000040
_OPEN_EXISTING = 3
_FILE_FLAG_BACKUP_SEMANTICS = 0x02000000
# The CreateFileW volume-root open keeps FILE_FLAG_OPEN_REPARSE_POINT: it is
# a CreateFileW flag on an open that takes no OBJECT_ATTRIBUTES (so there is
# no OBJ_DONT_REPARSE to conflict with), and the volume root must be pinned
# as itself, never a redirected target. The NtOpenFile CreateOptions bit of
# the same value is the one that is never combined with OBJ_DONT_REPARSE.
_FILE_FLAG_OPEN_REPARSE_POINT = 0x00200000
_FILE_TYPE_DISK = 1
_ERROR_NO_MORE_FILES = 18
_FILE_ATTRIBUTE_DIRECTORY = 0x00000010
_IO_REPARSE_TAG_SYMLINK = 0xA000000C
# NTSTATUS values classified into named refusals (see _win_link_status).
# On a no-follow relative open a file symlink and a directory junction both
# stop with STATUS_REPARSE_POINT_ENCOUNTERED, 0xC000050B (OBJ_DONT_REPARSE
# turns the link itself into the refusal). NtOpenFile returns these as
# negative signed c_long values, so the classifier converts.
_STATUS_REPARSE_POINT_ENCOUNTERED = 0xC000050B
_STATUS_STOPPED_ON_SYMLINK = 0x8000002D  # informational; surfaces handle-less
_STATUS_FILE_IS_A_DIRECTORY = 0xC00000BA  # FILE_NON_DIRECTORY_FILE on a directory
_STATUS_DELETE_PENDING = 0xC0000056  # an entry replaced while its handle is pinned
_FILE_ATTRIBUTE_TAG_INFO = 9
_FILE_ID_INFO = 18
_FILE_BASIC_INFO = 0
_FILE_ID_EXTD_DIRECTORY_INFO = 19
_FILE_ID_EXTD_DIRECTORY_RESTART_INFO = 20
_FILE_NAME_NORMALIZED = 0x0
_VOLUME_NAME_GUID = 0x1
_VOLUME_ROOT_PATTERN = re.compile(
    r"^\\\\\?\\Volume\{[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}\}\\$"
)
_win_bindings_cache = None


# --- Windows native structure definitions (inert on POSIX; defined with
# explicitly sized integer types so the 64-bit layouts are identical on
# every platform and checkable by a Linux test). HANDLE and pointer fields
# are pointer-sized ``c_void_p``; ULONG/DWORD fields are ``c_uint32``. ---
class _WinUnicodeString(ctypes.Structure):
    """UNICODE_STRING: byte counts plus a counted UTF-16 buffer."""

    _fields_ = [
        ("Length", ctypes.c_uint16),
        ("MaximumLength", ctypes.c_uint16),
        ("Buffer", ctypes.c_void_p),
    ]


class _WinObjectAttributes(ctypes.Structure):
    """OBJECT_ATTRIBUTES with RootDirectory for handle-relative opens."""

    _fields_ = [
        ("Length", ctypes.c_uint32),
        ("RootDirectory", ctypes.c_void_p),
        ("ObjectName", ctypes.POINTER(_WinUnicodeString)),
        ("Attributes", ctypes.c_uint32),
        ("SecurityDescriptor", ctypes.c_void_p),
        ("SecurityQualityOfService", ctypes.c_void_p),
    ]


class _WinIoStatusBlock(ctypes.Structure):
    """IO_STATUS_BLOCK with a pointer-sized status union."""

    class _Status(ctypes.Union):
        _fields_ = [("Status", ctypes.c_long), ("Pointer", ctypes.c_void_p)]

    _fields_ = [("u", _Status), ("Information", ctypes.c_size_t)]


class _WinFileId128(ctypes.Structure):
    _fields_ = [("high", ctypes.c_uint64), ("low", ctypes.c_uint64)]


class _WinFileIdInfo(ctypes.Structure):
    _fields_ = [("VolumeSerialNumber", ctypes.c_uint64), ("FileId", _WinFileId128)]


class _WinFileAttributeTagInfo(ctypes.Structure):
    _fields_ = [("FileAttributes", ctypes.c_uint32), ("ReparseTag", ctypes.c_uint32)]


class _WinFileBasicInfo(ctypes.Structure):
    _fields_ = [
        ("CreationTime", ctypes.c_int64),
        ("LastAccessTime", ctypes.c_int64),
        ("LastWriteTime", ctypes.c_int64),
        ("ChangeTime", ctypes.c_int64),
        ("FileAttributes", ctypes.c_uint32),
        ("_padding", ctypes.c_uint32),
    ]


class _WinFileIdExtdDirInfo(ctypes.Structure):
    """FILE_ID_EXTD_DIR_INFO header; FileName bytes follow at its end."""

    _fields_ = [
        ("NextEntryOffset", ctypes.c_uint32),
        ("FileIndex", ctypes.c_uint32),
        ("CreationTime", ctypes.c_int64),
        ("LastAccessTime", ctypes.c_int64),
        ("LastWriteTime", ctypes.c_int64),
        ("ChangeTime", ctypes.c_int64),
        ("EndOfFile", ctypes.c_int64),
        ("AllocationSize", ctypes.c_int64),
        ("FileAttributes", ctypes.c_uint32),
        ("FileNameLength", ctypes.c_uint32),
        ("EaSize", ctypes.c_uint32),
        ("ReparsePointTag", ctypes.c_uint32),
        ("FileId", _WinFileId128),
    ]


def _observe(point: str) -> None:
    observer = _snapshot_observer.get()
    if observer is not None:
        observer(point)


def _win_bindings():
    """Build and cache the Windows native bindings (loaded only on Windows).

    The structure layouts live at module level with explicitly sized fields
    (see ``_WinObjectAttributes`` and friends), so they are correct on both
    32- and 64-bit Windows and checkable from any platform. All Win32
    prototypes set ``argtypes``/``restype``, and ``kernel32`` is loaded with
    ``use_last_error=True``. Per the R3 correction these bindings are the
    only Windows authority for the snapshot opens.
    """
    global _win_bindings_cache
    if _win_bindings_cache is not None:
        return _win_bindings_cache
    if os.name != "nt":  # pragma: no cover - the Windows branches never run elsewhere
        raise RuntimeError("Windows-only snapshot helper used on a non-Windows host")
    import msvcrt
    from ctypes import wintypes

    ntdll = ctypes.WinDLL("ntdll")
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

    ntdll.NtOpenFile.argtypes = [
        ctypes.POINTER(ctypes.c_void_p),
        wintypes.ULONG,
        ctypes.POINTER(_WinObjectAttributes),
        ctypes.POINTER(_WinIoStatusBlock),
        wintypes.ULONG,
        wintypes.ULONG,
    ]
    ntdll.NtOpenFile.restype = ctypes.c_long
    ntdll.RtlNtStatusToDosError.argtypes = [ctypes.c_long]
    ntdll.RtlNtStatusToDosError.restype = wintypes.ULONG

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
    kernel32.GetFinalPathNameByHandleW.argtypes = [ctypes.c_void_p, wintypes.LPWSTR, wintypes.DWORD, wintypes.DWORD]
    kernel32.GetFinalPathNameByHandleW.restype = wintypes.DWORD
    kernel32.GetFileType.argtypes = [ctypes.c_void_p]
    kernel32.GetFileType.restype = wintypes.DWORD
    kernel32.GetFileInformationByHandleEx.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
    kernel32.GetFileInformationByHandleEx.restype = wintypes.BOOL

    class Bindings:
        pass

    bindings = Bindings()
    bindings.ctypes = ctypes
    bindings.msvcrt = msvcrt
    bindings.ntdll = ntdll
    bindings.kernel32 = kernel32
    bindings.UnicodeString = _WinUnicodeString
    bindings.ObjectAttributes = _WinObjectAttributes
    bindings.IoStatusBlock = _WinIoStatusBlock
    bindings.FileIdInfo = _WinFileIdInfo
    bindings.FileAttributeTagInfo = _WinFileAttributeTagInfo
    bindings.FileBasicInfo = _WinFileBasicInfo
    bindings.FileIdExtdDirInfo = _WinFileIdExtdDirInfo
    bindings.INVALID_HANDLE_VALUE = ctypes.c_void_p(-1).value
    _win_bindings_cache = bindings
    return bindings


class _SnapshotOpenRefused(ValueError):
    """A guarded Windows snapshot open refused a classified entry (issue #161).

    ``reason`` is the ``_win_link_status`` cause (``"symbolic link"``,
    ``"symbolic link or reparse point"``, ``"directory"`` or ``"changed"``) so
    each raise site can word its refusal precisely without matching message
    text. A ``ValueError`` subclass so every existing ``ValueError`` handler
    (CLI exit 2, GUI warning, journal refusal) keeps its exact behavior.
    """

    def __init__(self, message: str, reason: str):
        super().__init__(message)
        self.reason = reason


def _win_link_status(status: int) -> str | None:
    """Classify a guarded relative-open NTSTATUS into a named refusal reason.

    Returns ``None`` for statuses that keep the generic refusal. Otherwise
    returns the cause: ``"symbolic link or reparse point"`` for the reparse
    family 0xC0000509-0xC000050F (a file symlink and a directory junction
    both fail a no-follow relative open somewhere in this family, so the
    status alone cannot distinguish them), ``"symbolic link"`` for the
    informational STATUS_STOPPED_ON_SYMLINK, ``"directory"`` for
    STATUS_FILE_IS_A_DIRECTORY (a JSON-named directory or a directory lock
    leaf), and ``"changed"`` for STATUS_DELETE_PENDING (an entry replaced
    while its handle is pinned). Only the refusal wording depends on this;
    the fail-closed refusal itself is unchanged.
    """
    if status < 0:
        status += 1 << 32
    if status == _STATUS_REPARSE_POINT_ENCOUNTERED:
        return "symbolic link or reparse point"
    if status == _STATUS_STOPPED_ON_SYMLINK:
        return "symbolic link"
    if status == _STATUS_FILE_IS_A_DIRECTORY:
        return "directory"
    if status == _STATUS_DELETE_PENDING:
        return "changed"
    return None


def _refuse_snapshot_open(call: str, name: str, status: int, reason: str) -> None:
    """Raise the named-cause refusal for a classified guarded-open status."""
    if reason == "changed":
        detail = "the entry changed while opening"
    elif reason == "directory":
        detail = "it is a directory"
    else:
        detail = f"it is a {reason}"
    raise _SnapshotOpenRefused(
        f"{call} refused {name!r} for the snapshot: {detail} (NTSTATUS {(status & 0xFFFFFFFF):#010x})",
        reason,
    )


def _win_snapshot_open_at(
    parent_fd: int,
    name: str,
    *,
    access: int,
    share_delete: bool = True,
    directory: bool | None = None,
    call: str = "NtOpenFile",
):
    """Open one existing component relative to a verified directory handle.

    The object manager resolves the single nonempty ``name`` against the
    parent handle with ``OBJ_DONT_REPARSE`` only (never combined with
    ``FILE_OPEN_REPARSE_POINT`` — the pair is mutually exclusive and fails
    every open with STATUS_INVALID_PARAMETER). A reparse entry therefore
    stops the open without a handle and is refused. ``directory`` adds
    ``FILE_DIRECTORY_FILE``/``FILE_NON_DIRECTORY_FILE`` for the type-exact
    opens. Returns a C descriptor adopted with ``open_osfhandle``
    (``os.close`` owns it), or ``None`` when the name is genuinely missing.
    These are open-existing calls, never create/truncate. ``call`` names the
    NtOpenFile call site in diagnostics.
    """
    bindings = _win_bindings()
    if not name or "/" in name or "\\" in name or ":" in name or "\x00" in name or name in (".", ".."):
        raise ValueError(f"Unsafe relative open name: {name!r}")
    encoded = (bindings.ctypes.c_wchar * (len(name) + 1))()
    encoded.value = name
    unicode_string = bindings.UnicodeString()
    unicode_string.Length = len(name) * 2
    unicode_string.MaximumLength = unicode_string.Length
    unicode_string.Buffer = bindings.ctypes.cast(encoded, bindings.ctypes.c_void_p)
    attributes = bindings.ObjectAttributes()
    attributes.Length = bindings.ctypes.sizeof(bindings.ObjectAttributes)
    attributes.RootDirectory = bindings.ctypes.c_void_p(bindings.msvcrt.get_osfhandle(parent_fd))
    attributes.ObjectName = bindings.ctypes.pointer(unicode_string)
    attributes.Attributes = _OBJ_CASE_INSENSITIVE | _OBJ_DONT_REPARSE
    options = _FILE_SYNCHRONOUS_IO_NONALERT
    if directory is True:
        options |= _FILE_DIRECTORY_FILE
    elif directory is False:
        options |= _FILE_NON_DIRECTORY_FILE
    handle = bindings.ctypes.c_void_p()
    status_block = bindings.IoStatusBlock()
    status = bindings.ntdll.NtOpenFile(
        bindings.ctypes.byref(handle),
        access | _SYNCHRONIZE,
        bindings.ctypes.byref(attributes),
        bindings.ctypes.byref(status_block),
        _FILE_SHARE_READ | _FILE_SHARE_WRITE | (_FILE_SHARE_DELETE if share_delete else 0),
        options,
    )
    if status < 0:
        if status in (_STATUS_OBJECT_NAME_NOT_FOUND, _STATUS_OBJECT_PATH_NOT_FOUND, _STATUS_NO_SUCH_FILE):
            return None
        reason = _win_link_status(status)
        if reason is not None:
            # A link/reparse, wrong-type or replaced entry: refuse with the
            # named cause instead of the generic translated error.
            _refuse_snapshot_open(call, name, status, reason)
        raise OSError(
            bindings.ntdll.RtlNtStatusToDosError(status),
            f"{call} refused {name!r} for the snapshot (NTSTATUS {status:#010x})",
        )
    if not handle.value:
        # OBJ_DONT_REPARSE stops the parse at a reparse entry: informational
        # status with no handle — refuse, never follow.
        reason = _win_link_status(status)
        if reason is not None:
            _refuse_snapshot_open(call, name, status, reason)
        raise ValueError(
            f"{call} refused {name!r} for the snapshot: reparse or unsupported entry (NTSTATUS {status:#010x})"
        )
    return bindings.msvcrt.open_osfhandle(handle.value, os.O_RDONLY | os.O_BINARY | os.O_NOINHERIT)


def _win_snapshot_info(fd: int, *, kind: str, label: str) -> tuple:
    """Verify one opened entry's type, reparse state and identity.

    Requires ``FILE_TYPE_DISK``, rejects every reparse tag through
    ``FileAttributeTagInfo`` (distinguishing symbolic links), requires the
    directory bit precisely for directories, and pins the full nonzero
    128-bit file ID plus volume serial (``FileIdInfo``) and the creation
    time (``FileBasicInfo``). Refuses missing or ambiguous identity.
    """
    bindings = _win_bindings()
    handle = bindings.msvcrt.get_osfhandle(fd)
    if bindings.kernel32.GetFileType(handle) != _FILE_TYPE_DISK:
        raise ValueError(f"{label} must be an ordinary disk entry")
    tag_info = bindings.FileAttributeTagInfo()
    if not bindings.kernel32.GetFileInformationByHandleEx(
        handle, _FILE_ATTRIBUTE_TAG_INFO, bindings.ctypes.byref(tag_info), bindings.ctypes.sizeof(tag_info)
    ):
        raise OSError(bindings.ctypes.get_last_error(), f"Could not inspect {label}")
    if tag_info.ReparseTag:
        if tag_info.ReparseTag == _IO_REPARSE_TAG_SYMLINK:
            raise ValueError(f"{label} must not be a symbolic link")
        raise ValueError(f"{label} must not be a reparse point (tag {tag_info.ReparseTag:#010x})")
    is_directory = bool(tag_info.FileAttributes & _FILE_ATTRIBUTE_DIRECTORY)
    if kind == "directory" and not is_directory:
        raise ValueError(f"{label} must be a real directory")
    if kind == "file" and is_directory:
        raise ValueError(f"{label} must be an ordinary file")
    file_id = bindings.FileIdInfo()
    if not bindings.kernel32.GetFileInformationByHandleEx(
        handle, _FILE_ID_INFO, bindings.ctypes.byref(file_id), bindings.ctypes.sizeof(file_id)
    ):
        raise OSError(bindings.ctypes.get_last_error(), f"Could not establish the identity of {label}")
    if not file_id.FileId.high and not file_id.FileId.low:
        raise ValueError(f"Could not establish the identity of {label}")
    basic = bindings.FileBasicInfo()
    if not bindings.kernel32.GetFileInformationByHandleEx(
        handle, _FILE_BASIC_INFO, bindings.ctypes.byref(basic), bindings.ctypes.sizeof(basic)
    ):
        raise OSError(bindings.ctypes.get_last_error(), f"Could not establish the creation time of {label}")
    return (file_id.VolumeSerialNumber, file_id.FileId.high, file_id.FileId.low, basic.CreationTime)


def _win_volume_root_path(bindings, volume_fd: int, base: Path) -> str:
    """Require the opened handle to be a local volume root, not a path below it."""
    handle = bindings.msvcrt.get_osfhandle(volume_fd)
    flags = _FILE_NAME_NORMALIZED | _VOLUME_NAME_GUID
    required = bindings.kernel32.GetFinalPathNameByHandleW(handle, None, 0, flags)
    if required == 0:
        raise OSError(
            bindings.ctypes.get_last_error(), f"Could not identify the volume of the selected data folder: {base}"
        )
    buffer = bindings.ctypes.create_unicode_buffer(required + 2)
    written = bindings.kernel32.GetFinalPathNameByHandleW(handle, buffer, required + 2, flags)
    if written == 0 or written > required:
        raise OSError(
            bindings.ctypes.get_last_error(), f"Could not identify the volume of the selected data folder: {base}"
        )
    path = buffer[:written]
    if _VOLUME_ROOT_PATTERN.match(path) is None:
        raise ValueError(
            f"Select a local data folder; the selected path resolves to a non-local or redirected volume: {base}"
        )
    return path


def _win_snapshot_walk(base: Path, stack: ExitStack):
    """Pin the selected root and its ancestor chain (Windows snapshot).

    Opens the absolute drive root through ``CreateFileW`` and verifies via
    ``GetFinalPathNameByHandleW`` that the handle is that local volume root
    itself, then walks each remaining lexical component with no-follow
    relative opens, refusing any reparse entry. The selected name is never
    resolved here (an intentionally selected explicit alias already resolved
    once at the selection boundary). Returns ``(parent_fd, root_fd,
    chain_pin)``: the direct parent descriptor, the pinned root descriptor
    (``None`` when absent) and a chain pin holding the volume GUID, every
    verified component pin and the first missing component index. Handles
    are registered on the caller's ExitStack. Refuses network, mapped,
    device or substituted anchors.
    """
    bindings = _win_bindings()
    absolute = Path(base).absolute()
    drive = absolute.drive
    if not drive:
        raise ValueError(f"Select a local data folder; the selected path has no local drive root: {base}")
    volume_handle = bindings.kernel32.CreateFileW(
        drive + "\\",
        _FILE_READ_ATTRIBUTES | _FILE_TRAVERSE,
        _FILE_SHARE_READ | _FILE_SHARE_WRITE | _FILE_SHARE_DELETE,
        None,
        _OPEN_EXISTING,
        _FILE_FLAG_BACKUP_SEMANTICS | _FILE_FLAG_OPEN_REPARSE_POINT,
        None,
    )
    if not volume_handle or volume_handle == bindings.INVALID_HANDLE_VALUE:
        raise OSError(
            bindings.ctypes.get_last_error(), f"Could not open the volume root of the selected data folder: {base}"
        )
    volume_fd = bindings.msvcrt.open_osfhandle(volume_handle, os.O_RDONLY | os.O_BINARY | os.O_NOINHERIT)
    stack.callback(os.close, volume_fd)
    volume_path = _win_volume_root_path(bindings, volume_fd, base)
    components = absolute.parts[1:]
    last = len(components) - 1
    pins: list = [volume_path]
    current = volume_fd
    parent_fd = None
    root_fd = None
    missing = None
    for index, component in enumerate(components):
        # Ancestors need FILE_READ_ATTRIBUTES alongside FILE_TRAVERSE so the
        # identity queries below (and the fstat-based session stamp) work;
        # the access stays metadata-only, never data or listing.
        fd = _win_snapshot_open_at(
            current,
            component,
            access=_FILE_TRAVERSE | _FILE_READ_ATTRIBUTES,
            share_delete=True,
            directory=True,
            call="selected-folder walk",
        )
        if fd is None:
            missing = index
            break
        stack.callback(os.close, fd)
        pins.append(_win_snapshot_info(fd, kind="directory", label=f"Selected data folder component {component!r}"))
        current = fd
        if index == last - 1:
            parent_fd = fd
        elif index == last:
            root_fd = fd
    if not components:
        root_fd = volume_fd
    if root_fd is not None and parent_fd is None and last == 0:
        # The selected root sits directly on the volume root: its parent is
        # the volume itself, matching the existing SessionIdentity stamp.
        parent_fd = volume_fd
    return parent_fd, root_fd, (tuple(pins), missing)


def _win_session_identity(parent_fd: int | None, root_fd: int | None) -> SessionIdentity:
    """Reproduce the existing SessionIdentity stamp from verified handles."""
    parent_pin = None if parent_fd is None else _pin_of(os.fstat(parent_fd))
    root_pin = None if root_fd is None else _pin_of(os.fstat(root_fd))
    return SessionIdentity(parent_pin, root_pin)


def _verify_win_snapshot_selection(base: Path, parent_fd: int | None, root_fd: int | None, selection: Selection):
    """Verify (or pin) the desktop selection from the walked Windows chain."""
    from .cross_year import AccountingError

    if not selection.default:
        return None
    if selection.write_error is not None:
        raise AccountingError("DEFAULT_STORE_WRITE_REFUSED", selection.write_error or RESELECT_FOLDER)
    try:
        identity = _win_session_identity(parent_fd, root_fd)
    except ValueError as exc:
        raise AccountingError("UNSAFE_DEFAULT_STORE", str(exc)) from exc
    if selection.session is not None and identity.encode() != selection.session.stamp:
        raise _write_refused()
    return identity


def _verify_win_snapshot_gate(gate: "_SnapshotGate") -> None:
    """Windows: a fresh guarded walk must reproduce the pinned chain."""
    from .cross_year import AccountingError

    with ExitStack() as stack:
        parent_fd, root_fd, chain_pin = _win_snapshot_walk(gate.base, stack)
        if chain_pin != gate.chain_pin:
            raise AccountingError("STORE_CHANGED", "The selected data folder changed while reading; retry the command.")
        identity = _win_session_identity(parent_fd, root_fd)
        if gate.entry_identity is not None and identity != gate.entry_identity:
            raise _write_refused()


def _recheck_snapshot_leaf(base: Path, root_fd: int, leaf_pin: tuple) -> None:
    """Windows: the locked leaf name must still be the verified object."""
    from .cross_year import AccountingError

    fd = _win_snapshot_open_at(
        root_fd, LEAF_LOCK, access=_FILE_READ_ATTRIBUTES, share_delete=False, directory=False, call="leaf recheck"
    )
    now = None
    if fd is not None:
        try:
            now = _win_snapshot_info(fd, kind="file", label="Datastore lock")
        except (ValueError, OSError):
            now = "invalid"
        finally:
            os.close(fd)
    if now != leaf_pin:
        raise AccountingError("STORE_CHANGED", "The datastore lock changed while reading; retry the command.")


def _check_pending_operations(base: Path, recovery: Recovery | None) -> None:
    from .cross_year import RECONCILIATION_JOURNAL, AccountingError, _require_no_pending_reconciliation
    from .import_storage import JOURNAL, check_pending_import

    if recovery is not None and all(
        (path := base / name).exists() or path.is_symlink() for name in (JOURNAL, RECONCILIATION_JOURNAL)
    ):
        raise AccountingError("RECOVERY_REQUIRED", "Both recovery journals exist. Keep both for inspection.")
    if recovery != "import":
        check_pending_import(base)
    if recovery != "reconciliation":
        _require_no_pending_reconciliation(base)


def _write_refused():
    from .cross_year import AccountingError

    return AccountingError("DEFAULT_STORE_WRITE_REFUSED", RESELECT_FOLDER)


def _check_selected_root(base, *, default):
    from .cross_year import AccountingError

    try:
        check_new_root(base)
    except UnsafeStore as exc:
        if default:
            raise AccountingError("UNSAFE_DEFAULT_STORE", str(exc)) from exc
        raise


def _verify_session(base, parent, expected):
    try:
        current = session_identity(base, parent)
    except OSError as exc:
        raise _write_refused() from exc
    if current.encode() != expected:
        raise _write_refused()
    return current


def _create_session_root(base, parent, initial):
    try:
        # On Linux the nested namespace has already created (and locked) a
        # missing parent. Elsewhere, refuse if another process created it.
        if sys.platform != "linux" and initial.parent is None:
            base.parent.mkdir(parents=True)
        current = session_identity(base, parent)
        if (
            current.root is not None
            or current.parent is None
            or (initial.parent is not None and current.parent != initial.parent)
        ):
            raise _write_refused()
        base.mkdir()
        bound = session_identity(base, parent)
        if bound.root is None or bound.parent != current.parent:
            raise _write_refused()
    except OSError as exc:
        raise _write_refused() from exc
    return bound


@contextmanager
def datastore_lock(data_dir: Path | str, timeout: float | None = None, *, recovery: Recovery | None = None):
    """Hold an advisory OS lock for a complete read/modify/write operation.

    Never unlink the lock file: replacing its inode could let two writers lock
    different files. The OS releases ownership when a process exits or crashes.
    """
    # Keep an inherited name unresolved so a replaced leaf cannot redirect
    # either the lock or its identity check to a different directory.
    requested = Path(data_dir).absolute()
    selected = _selected_default.get()
    lexical = selected is not None and requested == selected[0]
    session = _session_write.get()
    expected = session[1] if session is not None and requested == session[0] else None
    data_dir = requested if lexical else requested.resolve()
    before = None if lexical else current_root_stamp(data_dir)
    timeout = float(os.environ.get("FEDLEAVE_LOCK_TIMEOUT", "30")) if timeout is None else timeout
    with ExitStack() as stack:
        if expected is not None:
            # Recheck absence before entering the parent-creating lock path.
            parent = stack.enter_context(store_namespace(data_dir))
            _verify_session(data_dir, parent, expected.encode())
        try:
            parent = stack.enter_context(store_namespace(data_dir, create_parent=True))
        except TimeoutError:
            raise
        except OSError as exc:
            if expected is not None:
                raise _write_refused() from exc
            raise
        check_current_root(data_dir, before)
        created = expected is not None and expected.root is None
        if created:
            expected = _create_session_root(data_dir, parent, expected)
        elif expected is not None:
            _verify_session(data_dir, parent, expected.encode())
        else:
            if lexical:
                _check_selected_root(data_dir, default=selected[1])
            data_dir.mkdir(parents=True, exist_ok=True)
        with _leaf_lock(data_dir / LEAF_LOCK, shared=False, timeout=timeout):
            check_current_root(data_dir, before)
            if expected is not None:
                _verify_session(data_dir, parent, expected.encode())
                if created:
                    _session_write.set((data_dir, expected))
                    typer.echo(SESSION_UPDATE + expected.encode(), err=True)
            elif lexical:
                _check_selected_root(data_dir, default=selected[1])
            _check_pending_operations(data_dir, recovery)
            yield


@contextmanager
def datastore_read_lock(
    data_dir: Path | str,
    *,
    recovery: Recovery | None = None,
    selection: Selection | None = None,
):
    """Share an existing lock without creating a datastore during a preview.

    Without ``selection`` this is the ordinary preview path and behaves exactly
    as before. With ``selection`` (the desktop snapshot adapter, issue #161)
    the selected store is verified, the root directory is pinned through a
    no-follow handle, the existing ``.useorlose.lock`` is shared through a
    validated handle on the same OS lock protocol as ``datastore_lock``, and
    both pending journals are refused. On Windows the verification and every
    open go through the native ``_win_snapshot_*`` helpers (local volume
    roots only); on POSIX the namespace gate and ``dir_fd`` opens apply. The
    yielded gate carries the pinned root for the snapshot copy.
    """
    requested = Path(data_dir).absolute()
    if selection is not None:
        base = selection.path
        lexical = selection.default
    else:
        selected = _selected_default.get()
        lexical = selected is not None and requested == selected[0]
        base = requested if lexical else requested.resolve()
    before = None if lexical else current_root_stamp(base)
    if selection is None:
        with store_namespace(base) as parent:
            check_current_root(base, before)
            session = _session_write.get()
            expected = session[1] if session is not None and requested == session[0] else None

            def recheck():
                if expected is not None:
                    _verify_session(base, parent, expected.encode())
                elif lexical:
                    _check_selected_root(base, default=selected[1])

            recheck()
            with _leaf_lock(base / LEAF_LOCK, shared=True):
                check_current_root(base, before)
                recheck()
                _check_pending_operations(base, recovery)
                yield
        return
    if os.name == "nt":
        with ExitStack() as stack:
            parent_fd, root_fd, chain_pin = _win_snapshot_walk(base, stack)
            entry = _verify_win_snapshot_selection(base, parent_fd, root_fd, selection)
            leaf_fd = leaf_pin = None
            if root_fd is not None:
                leaf = _open_snapshot_leaf(base, root_fd)
                if leaf is not None:
                    leaf_fd, leaf_pin = leaf
                    stack.callback(os.close, leaf_fd)
            if leaf_fd is not None:
                _acquire_shared_leaf(leaf_fd)
                # Register the unlock only after successful acquisition.
                stack.callback(portalocker.unlock, leaf_fd)
                _recheck_snapshot_leaf(base, root_fd, leaf_pin)
            _observe("leaf_decision")
            gate = _SnapshotGate(
                base=base,
                parent=parent_fd,
                root=root_fd,
                root_pin=None,
                leaf_present=leaf_fd is not None,
                leaf_fd=leaf_fd,
                leaf_pin=leaf_pin,
                entry_identity=entry,
                selection=selection,
                chain_pin=chain_pin,
            )
            gate.verify_selection()
            if root_fd is not None:
                _check_pending_snapshot_operations(base, root_fd)
            yield gate
        return
    with store_namespace(base) as parent:
        check_current_root(base, before)
        entry = _verify_snapshot_selection(base, parent, selection)
        root_fd, root_pin = _open_snapshot_root(base, parent)
        leaf_fd = _open_snapshot_leaf(base, root_fd) if root_fd is not None else None
        try:
            if leaf_fd is not None:
                _acquire_shared_leaf(leaf_fd)
            _observe("leaf_decision")
            check_current_root(base, before)
            gate = _SnapshotGate(
                base=base,
                parent=parent,
                root=root_fd,
                root_pin=root_pin,
                leaf_present=leaf_fd is not None,
                leaf_fd=leaf_fd,
                leaf_pin=None,
                entry_identity=entry,
                selection=selection,
                chain_pin=None,
            )
            gate.verify_selection()
            if root_fd is not None:
                _check_pending_snapshot_operations(base, root_fd)
            yield gate
        finally:
            if leaf_fd is not None:
                try:
                    portalocker.unlock(leaf_fd)
                finally:
                    os.close(leaf_fd)
            if root_fd is not None:
                os.close(root_fd)


@dataclass
class _SnapshotGate:
    """The pinned coordination state handed to the snapshot copy (issue #161)."""

    base: Path
    parent: int | None
    root: int | None
    root_pin: tuple | None
    leaf_present: bool
    leaf_fd: int | None
    entry_identity: SessionIdentity | None
    selection: Selection
    leaf_pin: tuple | None = None
    chain_pin: tuple | None = None

    def verify_selection(self) -> None:
        if os.name == "nt":
            _verify_win_snapshot_gate(self)
            return
        current = _verify_snapshot_selection(self.base, self.parent, self.selection)
        if current != self.entry_identity:
            raise _write_refused()


def _verify_snapshot_selection(base: Path, parent: int | None, selection: Selection) -> SessionIdentity | None:
    """Verify (or pin) the desktop selection under the namespace gate."""
    from .cross_year import AccountingError

    if not selection.default:
        return None
    if selection.write_error is not None:
        raise AccountingError("DEFAULT_STORE_WRITE_REFUSED", selection.write_error or RESELECT_FOLDER)
    if selection.session is not None:
        return _verify_session(base, parent, selection.session.stamp)
    # A standalone default CLI invocation has no previous GUI stamp: validate
    # and pin the current name for this one operation.
    try:
        return session_identity(base, parent)
    except UnsafeStore as exc:
        raise AccountingError("UNSAFE_DEFAULT_STORE", str(exc)) from exc


def _pin_of(info) -> tuple:
    """The identity of an opened object: device, inode, creation time."""
    return (info.st_dev, info.st_ino, getattr(info, "st_birthtime_ns", 0) or 0)


def _reparse(info) -> bool:
    return os.name == "nt" and bool(getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT)


def _stat_at(fd: int, name: str):
    """No-follow stat of ``name`` relative to a pinned directory; None if absent."""
    try:
        return os.stat(name, dir_fd=fd, follow_symlinks=False)
    except FileNotFoundError:
        return None


def _stat_path(path: Path):
    """No-follow stat of an absolute path (final component only on Windows)."""
    try:
        return os.stat(path, follow_symlinks=False)
    except FileNotFoundError:
        return None


def _open_snapshot_root(base: Path, parent: int | None) -> tuple[int | None, tuple | None]:
    """Pin the selected root directory; ``(fd, identity)`` or ``(None, None)``."""
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    try:
        if parent is not None and os.name != "nt":
            fd = os.open(base.name, flags, dir_fd=parent)
        else:
            fd = os.open(base, flags)
    except FileNotFoundError:
        return None, None
    except OSError as exc:
        if exc.errno in (errno.ELOOP, errno.ENOTDIR):
            raise ValueError(f"Selected data folder must be a real directory, not a link: {base}") from exc
        raise
    try:
        info = os.fstat(fd)
        if not stat.S_ISDIR(info.st_mode) or _reparse(info):
            raise ValueError(f"Selected data folder must be a real directory: {base}")
        named = _stat_at(parent, base.name) if (parent is not None and os.name != "nt") else _stat_path(base)
        if named is None or not os.path.samestat(named, info):
            raise ValueError(f"Selected data folder changed while opening: {base}")
        return fd, _pin_of(info)
    except BaseException:
        os.close(fd)
        raise


def _open_snapshot_leaf(base: Path, root_fd: int):
    """Open and validate the existing lock leaf; ``None`` when it is absent.

    Windows returns ``(fd, native_pin)`` (opened through
    ``_win_snapshot_open_at`` against the pinned root, with the pin recorded
    before any lock attempt); POSIX returns the validated ``fd`` alone.
    """
    if os.name == "nt":
        try:
            fd = _win_snapshot_open_at(
                root_fd, LEAF_LOCK, access=_FILE_GENERIC_READ, share_delete=False, directory=False, call="leaf open"
            )
        except _SnapshotOpenRefused as exc:
            if exc.reason in ("symbolic link", "symbolic link or reparse point"):
                raise ValueError(f"Datastore lock must not be a symbolic link or reparse point: {exc}") from exc
            raise ValueError(f"Datastore lock must be an ordinary file: {exc}") from exc
        except (ValueError, OSError) as exc:
            raise ValueError(f"Datastore lock must be an ordinary file: {exc}") from exc
        if fd is None:
            return None
        try:
            pin = _win_snapshot_info(fd, kind="file", label="Datastore lock")
        except BaseException:
            os.close(fd)
            raise
        return fd, pin
    flags = os.O_RDONLY | os.O_NOFOLLOW | (0 if os.name == "nt" else os.O_NONBLOCK)
    try:
        if os.name != "nt":
            fd = os.open(LEAF_LOCK, flags, dir_fd=root_fd)
        else:
            fd = os.open(base / LEAF_LOCK, flags)
    except FileNotFoundError:
        return None
    except OSError as exc:
        if exc.errno == errno.ELOOP:
            raise ValueError("Datastore lock must not be a symbolic link") from exc
        raise
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or _reparse(info):
            raise ValueError("Datastore lock must be an ordinary file")
        named = _stat_at(root_fd, LEAF_LOCK) if os.name != "nt" else _stat_path(base / LEAF_LOCK)
        if named is None or not os.path.samestat(named, info):
            raise ValueError("Datastore lock changed while opening; retry the command.")
        return fd
    except BaseException:
        os.close(fd)
        raise


def _acquire_shared_leaf(fd: int) -> None:
    """Share the existing leaf with the same OS lock protocol as ``datastore_lock``."""
    deadline = time.monotonic() + float(os.environ.get("FEDLEAVE_LOCK_TIMEOUT", "30"))
    while True:
        try:
            portalocker.lock(fd, portalocker.LOCK_SH | portalocker.LOCK_NB)
            return
        except portalocker.exceptions.LockException:
            _observe("leaf_contended")
            if time.monotonic() >= deadline:
                raise TimeoutError("Datastore busy: lock wait timed out; retry the command.") from None
            time.sleep(0.02)


def _check_pending_snapshot_operations(base: Path, root_fd: int) -> None:
    """Refuse both pending journals with no-follow presence on the pinned root.

    Windows uses metadata-only native opens against the pinned root: any
    final entry type (including a dangling link, directory or reparse entry)
    counts as present, and a native refusal on a journal name also prevents
    reading with the existing recovery guidance. Neither journal body is ever
    read.
    """
    from .cross_year import RECONCILIATION_JOURNAL, AccountingError
    from .import_storage import JOURNAL

    if os.name == "nt":
        guidance = {
            JOURNAL: "Interrupted backup import; run import-data --recover",
            RECONCILIATION_JOURNAL: "Interrupted reconciliation; run carryover-reconcile --recover",
        }
        present = {}
        for name in (JOURNAL, RECONCILIATION_JOURNAL):
            try:
                # Deliberately no ``directory`` flag: a pending journal may be
                # a plain file, a dangling link, a directory or a reparse
                # entry, and every one of those counts as present (the R3 #161
                # correction). A native refusal on the single name also
                # prevents reading with the existing recovery guidance.
                fd = _win_snapshot_open_at(
                    root_fd, name, access=_FILE_READ_ATTRIBUTES, share_delete=True, call="pending journal check"
                )
            except (ValueError, OSError):
                raise AccountingError("RECOVERY_REQUIRED", guidance[name]) from None
            present[name] = fd is not None
            if fd is not None:
                os.close(fd)
        if present[JOURNAL] and present[RECONCILIATION_JOURNAL]:
            raise AccountingError("RECOVERY_REQUIRED", "Both recovery journals exist. Keep both for inspection.")
        if present[JOURNAL]:
            raise AccountingError("RECOVERY_REQUIRED", guidance[JOURNAL])
        if present[RECONCILIATION_JOURNAL]:
            raise AccountingError("RECOVERY_REQUIRED", guidance[RECONCILIATION_JOURNAL])
        return
    present = {
        name: (_stat_at(root_fd, name) if os.name != "nt" else _stat_path(base / name)) is not None
        for name in (JOURNAL, RECONCILIATION_JOURNAL)
    }
    if present[JOURNAL] and present[RECONCILIATION_JOURNAL]:
        raise AccountingError("RECOVERY_REQUIRED", "Both recovery journals exist. Keep both for inspection.")
    if present[JOURNAL]:
        raise AccountingError("RECOVERY_REQUIRED", "Interrupted backup import; run import-data --recover")
    if present[RECONCILIATION_JOURNAL]:
        raise AccountingError("RECOVERY_REQUIRED", "Interrupted reconciliation; run carryover-reconcile --recover")


@contextmanager
def _leaf_lock(lock_path, *, shared, timeout=None):
    if lock_path.is_symlink():
        raise ValueError("Datastore lock must not be a symbolic link")
    if not shared or lock_path.exists():
        with portalocker.Lock(
            str(lock_path),
            mode="r" if shared else "a",
            flags=(portalocker.LOCK_SH if shared else portalocker.LOCK_EX) | portalocker.LOCK_NB,
            timeout=float(os.environ.get("FEDLEAVE_LOCK_TIMEOUT", "30")) if timeout is None else timeout,
        ):
            yield
    else:
        yield


class LockedCommand(TyperCommand):
    """Select the store before any store-dependent leaf can run."""

    def invoke(self, ctx):
        from .config import get_default_data_dir
        from .cross_year import AccountingError, preflight_creation

        if ctx.info_name in {"help", "check-for-updates", "types"}:
            return super().invoke(ctx)
        readonly = bool(
            ctx.info_name
            in {
                "snapshot",
                "balance",
                "use-or-lose",
                "use-or-loose",
                "expirations",
                "years",
                "list",
                "month",
                "pay-period",
                "pay-periods",
                "daily-activity",
                "activity",
                "compare-leave-balances",
                "export-data",
            }
            or ctx.params.get("preview")
            or (ctx.info_name == "validate" and not ctx.params.get("apply"))
            or (ctx.info_name == "carryover-status" and not ctx.params.get("acknowledge"))
            or (ctx.info_name == "holidays" and ctx.params.get("action") == "list")
            or (ctx.info_name == "import-data" and ctx.params.get("dry_run") and not ctx.params.get("recover"))
        )
        try:
            explicit = ctx.params.get("data_dir")
            default = is_default_selection(explicit)
            base = Path(get_default_data_dir(explicit)).absolute()
            inherited = explicit is not None and os.environ.get(SESSION) == str(base)
            if ctx.find_root().params.get("require_default_session_v2") and not inherited:
                raise _write_refused()
            if ctx.info_name in {"calendar", "calendar-pdf"}:
                # Calendar drawing is a pure read (issue #161 / CORE-002):
                # resolve the selection once here, then let the command copy
                # one locked snapshot instead of holding the whole-command
                # leaf lock through rendering. No leaf or namespace lock is
                # ever taken in dispatch on these names.
                if inherited and not os.environ.get(SESSION_STAMP):
                    raise _write_refused()
                if not (default or inherited):
                    base = base.resolve()
                if inherited:
                    selection = Selection(base, default=True, session=DefaultSession(os.environ[SESSION_STAMP]))
                elif default:
                    selection = Selection(base, default=True)
                else:
                    selection = Selection(base)
                token = _calendar_selection.set((base, selection))
                try:
                    if "data_dir" in ctx.params:
                        ctx.params["data_dir"] = base
                    return super().invoke(ctx)
                finally:
                    _calendar_selection.reset(token)
            if not (default or inherited):
                base = base.resolve()
            exporting = ctx.info_name == "export-data"
            guarded = inherited and (not readonly or exporting)
            before = None if default or inherited else current_root_stamp(base)
            with ExitStack() as stack:
                try:
                    parent = stack.enter_context(store_namespace(base, exclusive=default or guarded or not readonly))
                except TimeoutError:
                    raise
                except OSError as exc:
                    if guarded:
                        raise _write_refused() from exc
                    if default:
                        _check_selected_root(base, default=True)
                    raise
                check_current_root(base, before)
                if default or (inherited and readonly and not guarded):
                    _check_selected_root(base, default=default)
                stamp = _verify_session(base, parent, os.environ.get(SESSION_STAMP)) if guarded else None
                selection_token = _selected_default.set((base, default) if default or inherited else None)
                token = _session_write.set((base, stamp) if stamp is not None else None)
                try:
                    if "data_dir" in ctx.params:
                        ctx.params["data_dir"] = base
                    if (
                        ctx.info_name == "import-data"
                        or ctx.info_name == "import-wms-http"
                        or (ctx.info_name == "holidays" and ctx.params.get("action") == "import-ics")
                    ):
                        # Imports take their own leaf locks inside the namespace gate.
                        return super().invoke(ctx)
                    if ctx.info_name in {"init", "rollover"}:
                        with datastore_read_lock(base):
                            preflight_creation(base, ctx.info_name, ctx.params)
                    if readonly:
                        with datastore_read_lock(base):
                            return super().invoke(ctx)
                    recovery = (
                        "reconciliation"
                        if ctx.info_name == "carryover-reconcile" and ctx.params.get("recover")
                        else None
                    )
                    with datastore_lock(base, recovery=recovery):
                        return super().invoke(ctx)
                finally:
                    _session_write.reset(token)
                    _selected_default.reset(selection_token)
        except (portalocker.exceptions.LockException, TimeoutError):
            typer.echo("Datastore busy: lock wait timed out; retry the command.", err=True)
            raise typer.Exit(75) from None
        except (AccountingError, ValueError, OSError, TypeError, KeyError) as exc:
            from .commands.rollover import report_error

            report_error(exc, bool(ctx.params.get("json_output")))


def coordinate_commands(application) -> None:
    """Apply the same lock to all registered and nested CLI commands."""
    for command in application.registered_commands:
        # Newer Typer versions store their default class explicitly rather
        # than leaving it unset. Both forms must receive the transaction lock.
        if command.cls is None or command.cls is TyperCommand:
            command.cls = LockedCommand
    for group in application.registered_groups:
        coordinate_commands(group.typer_instance)
