"""Desktop default-path validation, namespace coordination and Calendar write identity."""

from __future__ import annotations

import ctypes
import errno
import json
import os
import stat
import sys
import time
from contextlib import ExitStack, contextmanager
from contextvars import ContextVar
from dataclasses import asdict, dataclass
from pathlib import Path

from .config import get_default_data_dir

CURRENT_LEAF = "use-or-lose"
SESSION = "USE_OR_LOSE_SELECTED_DEFAULT_SESSION"
SESSION_STAMP = "USE_OR_LOSE_DEFAULT_SESSION_STAMP"
SESSION_OPTION = "--require-default-session-v2"
SESSION_UPDATE = "use-or-lose default-session-v2: "
RESELECT_FOLDER = "The selected data folder changed. Reopen the app or select the folder again, then retry."


class UnsafeStore(OSError):
    pass


@dataclass
class DefaultSession:
    # Shared across Calendar backend rebuilds. Only the child that creates a
    # previously absent root can supply its initial identity under the lock.
    stamp: str


@dataclass(frozen=True)
class Selection:
    path: Path
    default: bool = False
    session: DefaultSession | None = None
    write_error: str | None = None


def is_default_selection(explicit: Path | None) -> bool:
    return explicit is None and not os.environ.get("USE_OR_LOSE_MCP_DATA_DIR")


def _lstat(path, *, dir_fd=None):
    try:
        return os.stat(path, dir_fd=dir_fd, follow_symlinks=False)
    except FileNotFoundError:
        return None


def _plain_directory(info):
    return stat.S_ISDIR(info.st_mode) and not (
        getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
    )


def _readable(info):
    # Don't accept an explicitly inaccessible directory even when run as root.
    return os.name == "nt" or bool(info.st_mode & 0o444 and info.st_mode & 0o111)


def check_new_root(base: Path) -> None:
    """Refuse unsafe default paths; absent entries are safe to select."""
    for path in (base.parent, base):
        message = f"Unsafe or unreadable default directory: {path}"
        try:
            info = _lstat(path)
            if info is None:
                continue
            if not _plain_directory(info) or not _readable(info):
                raise UnsafeStore(message)
            if sys.platform == "linux":
                with _directory(path) as fd:
                    if not _same(_lstat(path), fd):
                        raise UnsafeStore(message)
            elif path == base:
                with os.scandir(path):
                    pass
            elif not os.access(path, os.R_OK | os.X_OK):
                # Check access without enumerating the parent's entries.
                raise UnsafeStore(message)
        except OSError as exc:
            if exc.errno in (errno.EACCES, errno.EPERM, errno.ENOTDIR, errno.ELOOP) or isinstance(exc, PermissionError):
                raise UnsafeStore(message) from exc
            raise


@contextmanager
def _directory(name, parent=None):
    fd = os.open(name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=parent)
    try:
        if not _readable(os.fstat(fd)):
            raise UnsafeStore(f"Unreadable directory: {name}")
        yield fd
    finally:
        os.close(fd)


def _same(info, fd):
    return info is not None and os.path.samestat(info, os.fstat(fd))


def _flock(fd, *, exclusive=True):
    import fcntl

    op = fcntl.LOCK_EX if exclusive else fcntl.LOCK_SH
    deadline = time.monotonic() + float(os.environ.get("FEDLEAVE_LOCK_TIMEOUT", "30"))
    while True:
        try:
            fcntl.flock(fd, op | fcntl.LOCK_NB)
            return
        except BlockingIOError:
            if time.monotonic() >= deadline:
                raise TimeoutError("Datastore busy: namespace or leaf lock wait timed out") from None
            time.sleep(0.02)


# A directory flock coordinates access to the current name even when no
# leaf lock exists. Import's leaf locks reuse the outer namespace gate.
_namespace = ContextVar("store_namespace", default=None)


@contextmanager
def store_namespace(base: Path, *, exclusive=False, create_parent=False):
    if sys.platform != "linux" or base.name != CURRENT_LEAF:
        yield None
        return
    # Normalize aliases above the parent without resolving the parent or leaf.
    parent = base.parent.parent.resolve() / base.parent.name
    held = _namespace.get()
    if held is not None and held[0] == parent:
        if exclusive and not held[2]:
            raise UnsafeStore("Cannot take namespace exclusion inside a shared store transaction")
        if held[1] is not None or not create_parent:
            yield held[1]
            return
        # A writer nested under a missing-parent guard can now create it.
        if not held[2]:
            raise UnsafeStore("Missing-parent write requires namespace exclusion")
        parent.mkdir(parents=True)
        token = _namespace.set(None)
        try:
            with store_namespace(base, exclusive=exclusive) as parent_fd:
                yield parent_fd
        finally:
            _namespace.reset(token)
        return
    while True:
        anchor = parent
        while _lstat(anchor) is None:
            anchor = anchor.parent
        with _directory(anchor) as fd:
            # Missing-parent readers must finish before a writer can create
            # the parent. Once present, the new directory has its own gate.
            _flock(fd, exclusive=exclusive or (anchor != parent and create_parent))
            if not _same(_lstat(anchor), fd) or (anchor != parent and _lstat(parent) is not None):
                continue
            if anchor != parent and create_parent:
                parent.mkdir(parents=True, exist_ok=True)
                with store_namespace(base, exclusive=exclusive) as parent_fd:
                    yield parent_fd
                return
            parent_fd = fd if anchor == parent else None
            token = _namespace.set((parent, parent_fd, exclusive))
            try:
                yield parent_fd
            finally:
                _namespace.reset(token)
            return


class _Timestamp(ctypes.Structure):
    _fields_ = [("sec", ctypes.c_int64), ("ns", ctypes.c_uint32), ("reserved", ctypes.c_int32)]


class _Statx(ctypes.Structure):
    # Linux UAPI statx layout, including room for future fields.
    _fields_ = [
        ("mask", ctypes.c_uint32),
        ("blksize", ctypes.c_uint32),
        ("attrs", ctypes.c_uint64),
        ("nlink", ctypes.c_uint32),
        ("uid", ctypes.c_uint32),
        ("gid", ctypes.c_uint32),
        ("mode", ctypes.c_uint16),
        ("reserved", ctypes.c_uint16),
        ("ino", ctypes.c_uint64),
        ("size", ctypes.c_uint64),
        ("blocks", ctypes.c_uint64),
        ("attrs_mask", ctypes.c_uint64),
        ("atime", _Timestamp),
        ("btime", _Timestamp),
        ("ctime", _Timestamp),
        ("mtime", _Timestamp),
        ("rdev_major", ctypes.c_uint32),
        ("rdev_minor", ctypes.c_uint32),
        ("dev_major", ctypes.c_uint32),
        ("dev_minor", ctypes.c_uint32),
        ("mount", ctypes.c_uint64),
        ("tail", ctypes.c_byte * 104),
    ]


def _native(name, *args):
    function = getattr(ctypes.CDLL(None, use_errno=True), name, None)
    if function is None:
        raise UnsafeStore(f"Native {name} is unavailable")
    if function(*args) != 0:
        code = ctypes.get_errno()
        raise OSError(code, os.strerror(code))


def _statx(fd, mask=0x1900):
    result = _Statx()
    # AT_EMPTY_PATH | AT_SYMLINK_NOFOLLOW; INO, BTIME and MNT_ID by default.
    _native("statx", fd, b"", 0x1100, mask, ctypes.byref(result))
    if result.mask & mask != mask:
        raise UnsafeStore("Filesystem did not supply the required creation identity or mount ID")
    return result


def _identity(fd):
    info = _statx(fd)
    if not (info.btime.sec or info.btime.ns):
        raise UnsafeStore("Filesystem returned an ambiguous creation identity")
    return (info.dev_major, info.dev_minor, info.ino, info.btime.sec, info.btime.ns)


def _open_session_root(stack, parent, name):
    if _lstat(name, dir_fd=parent) is None:
        return None
    fd = stack.enter_context(_directory(name, parent))
    if _statx(fd, mask=0x1000).mount != _statx(parent, mask=0x1000).mount:
        raise UnsafeStore(f"Selected default directory is on a different mount: {name}")
    return fd


@dataclass(frozen=True)
class SessionIdentity:
    parent: tuple | None
    root: tuple | None

    def encode(self) -> str:
        return json.dumps(asdict(self), separators=(",", ":"))


def session_identity(base: Path, parent: int | None) -> SessionIdentity:
    """Observe the selected parent and root under store_namespace."""
    check_new_root(base)
    if sys.platform != "linux":

        def stamp(path):
            info = _lstat(path)
            return None if info is None else (info.st_dev, info.st_ino, getattr(info, "st_birthtime_ns", 0))

        return SessionIdentity(stamp(base.parent), stamp(base))
    if parent is None:
        if _lstat(base.parent) is not None:
            raise UnsafeStore("Default-store parent appeared while checking the session")
        return SessionIdentity(None, None)

    parent_id = _identity(parent)
    with ExitStack() as stack:
        root_fd = _open_session_root(stack, parent, base.name)
        root_id = None if root_fd is None else _identity(root_fd)
        root_info = _lstat(base.name, dir_fd=parent)
        if not (root_info is None if root_fd is None else _same(root_info, root_fd)):
            raise UnsafeStore(f"Selected directory changed while checking the session: {base}")
        if not _same(_lstat(base.parent), parent):
            raise UnsafeStore(f"Default-store parent identity changed: {base.parent}")
    return SessionIdentity(parent_id, root_id)


def current_root_stamp(base: Path):
    """Observe an already-resolved explicit current leaf before waiting."""
    return _lstat(base) if sys.platform == "linux" and base.name == CURRENT_LEAF else None


def check_current_root(base: Path, before) -> None:
    if before is not None:
        after = _lstat(base)
        if after is None or not os.path.samestat(before, after):
            raise UnsafeStore(f"Selected directory changed while waiting: {base}. Select the new path or retry.")


def select_store(explicit: Path | None = None, *, smoke: bool = False) -> Selection:
    """GUI startup boundary. No lock survives the return to the event loop."""
    base = Path(get_default_data_dir(explicit)).absolute()
    if smoke or not is_default_selection(explicit):
        return Selection(base)
    with ExitStack() as stack:
        try:
            parent = stack.enter_context(store_namespace(base, exclusive=True))
        except TimeoutError:
            raise
        except OSError:
            # An unsafe parent can prevent entry to its gate altogether.
            check_new_root(base)
            raise
        check_new_root(base)
        try:
            identity = session_identity(base, parent)
        except OSError as exc:
            check_new_root(base)
            return Selection(base, default=True, write_error=str(exc) or RESELECT_FOLDER)
        return Selection(base, default=True, session=DefaultSession(identity.encode()))
