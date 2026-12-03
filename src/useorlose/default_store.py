"""Desktop namespace adoption; never opens or converts a ledger.

The Linux transaction is implemented, but cutover is gated: the archived
client uses pathname I/O after flock and does not participate in the namespace
protocol. Windows additionally lacks a verified native namespace backend.
"""

from __future__ import annotations

import ctypes
import json
import os
import stat
import sys
import time
from contextlib import ExitStack, contextmanager
from contextvars import ContextVar
from dataclasses import asdict, dataclass, replace
from pathlib import Path
from uuid import UUID, uuid4

from .config import get_default_data_dir

OLD, NEW = "fedleave", "use-or-lose"
INTENT = ".use-or-lose-adoption.json"
PARENT_LOCK = ".use-or-lose-adoption.lock"
LEAF_LOCKS = (".fedleave.lock", ".useorlose.lock")
SCAFFOLD = frozenset({"leave_years", "holiday_cache", "backups"})
SESSION = "USE_OR_LOSE_SELECTED_DEFAULT_SESSION"
WRITE_DENIAL = "USE_OR_LOSE_DEFAULT_WRITE_DENIAL"
SESSION_STAMP = "USE_OR_LOSE_DEFAULT_SESSION_STAMP"
SESSION_OPTION = "--require-default-session-v1"
SESSION_UPDATE = "use-or-lose default-session-v1: "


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
    warning: str = ""
    writable: bool = True
    safe: bool = True
    default: bool = False
    session: DefaultSession | None = None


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
    """Refuse ambiguous default roots; an absent root is safe to select."""
    for path in (base.parent, base):
        info = _lstat(path)
        if info is None:
            continue
        if not _plain_directory(info) or not _readable(info):
            raise UnsafeStore(f"Unsafe or unreadable default directory: {path}")
        if path == base:
            if sys.platform == "linux":
                with _directory(path):
                    pass
            else:
                with os.scandir(path):
                    pass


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


# Holding a directory flock gives no-artifact coordination even when the
# permanent adoption lock file has not been created. Candidate accesses to
# either reserved basename join this protocol, including the first writer
# and reads with no leaf lock. Import's leaf locks reuse the outer namespace.
_namespace = ContextVar("store_namespace", default=None)


@contextmanager
def store_namespace(base: Path, *, exclusive=False, create_parent=False):
    if sys.platform != "linux" or base.name not in (OLD, NEW):
        yield None
        return
    # Normalize aliases above the parent, without resolving either store leaf
    # or a symlink at the platform parent itself.
    parent = base.parent.parent.resolve() / base.parent.name
    held = _namespace.get()
    if held is not None and held[0] == parent:
        if exclusive and not held[2]:
            raise UnsafeStore("Cannot take adoption exclusion inside a store transaction")
        if held[1] is not None or not create_parent:
            yield held[1]
            return
        # A writer nested under a missing-parent guard can now create it.
        if not held[2]:
            raise UnsafeStore("Missing-parent write requires namespace exclusion")
        parent.mkdir(parents=True, exist_ok=True)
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
            # Missing-parent readers must finish before a candidate can create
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


def _statx(fd, name="", mask=0x1900):
    result = _Statx()
    # AT_EMPTY_PATH | AT_SYMLINK_NOFOLLOW; INO, BTIME and MNT_ID by default.
    _native("statx", fd, os.fsencode(name), 0x1100, mask, ctypes.byref(result))
    if result.mask & mask != mask:
        raise UnsafeStore("Filesystem did not supply the required creation identity or mount ID")
    return result


def _identity(fd):
    info = _statx(fd)
    if not (info.btime.sec or info.btime.ns):
        raise UnsafeStore("Filesystem returned an ambiguous creation identity")
    return (info.dev_major, info.dev_minor, info.ino, info.btime.sec, info.btime.ns)


def _rename(parent, src, dst):
    # Linux renameat2(..., RENAME_NOREPLACE). No check/replace or copy fallback.
    _native("renameat2", parent, os.fsencode(src), parent, os.fsencode(dst), 1)


def _require_cutover_proof():
    # No environment/config override. Scratch tests inject the cooperating-
    # candidate capability here, not in the running product.
    raise UnsafeStore("Automatic cutover is blocked: archived writers do not revalidate their pathname after waiting")


@dataclass(frozen=True)
class Intent:
    attempt: str
    action: str
    phase: str
    parent: tuple
    old: tuple
    new: tuple | None

    @property
    def private(self):
        # For adopt the private object, if any, is the displaced new scaffold.
        return f".use-or-lose-{self.action}-{self.attempt}" if self.action == "detach" or self.new else None

    @property
    def private_id(self):
        return self.old if self.action == "detach" else self.new


@contextmanager
def _regular(parent, name, flags):
    before = _lstat(name, dir_fd=parent)
    if before is not None and not stat.S_ISREG(before.st_mode):
        raise UnsafeStore(f"Unsafe control file: {name}")
    fd = os.open(name, flags | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600, dir_fd=parent)
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or not _same(_lstat(name, dir_fd=parent), fd):
            raise UnsafeStore(f"Unsafe control file: {name}")
        if _statx(fd, mask=0x1000).mount != _statx(parent, mask=0x1000).mount:
            raise UnsafeStore(f"Control file has an unrelated mount: {name}")
        yield fd
    finally:
        os.close(fd)


def _load(parent):
    if _lstat(INTENT, dir_fd=parent) is None:
        return None
    try:
        with _regular(parent, INTENT, os.O_RDONLY) as fd:
            with os.fdopen(os.dup(fd), "rb") as source:
                data = source.read(8193)
            if len(data) > 8192:
                raise ValueError("oversize intent")
            raw = json.loads(data, object_pairs_hook=_unique_fields)
            os.fsync(fd)
        version = raw.pop("version")
        if type(version) is not int or version != 1:
            raise ValueError("version")
        private, private_id = raw.pop("private"), raw.pop("private_id")
    except (ValueError, AttributeError, TypeError, KeyError, RecursionError) as exc:
        raise UnsafeStore("Invalid adoption intent; retained for inspection") from exc
    try:
        # The private name is derived only from validated, canonical fields.
        marker = Intent(**raw)
        if (
            UUID(hex=marker.attempt).hex != marker.attempt
            or marker.action not in ("adopt", "detach")
            or marker.phase not in ("intent", "switched", "cleanup_ready")
            or marker.action == "detach"
            and marker.new is None
            or marker.phase == "cleanup_ready"
            and marker.private is None
        ):
            raise ValueError("marker fields")
        for value in (marker.parent, marker.old, *(() if marker.new is None else (marker.new,))):
            if not isinstance(value, list) or len(value) != 5 or any(type(x) is not int for x in value):
                raise ValueError("identity")
        marker = replace(
            marker, parent=tuple(marker.parent), old=tuple(marker.old), new=marker.new and tuple(marker.new)
        )
        if len({marker.parent, marker.old, marker.new}) != 3:
            raise ValueError("overlapping identities")
        if private != marker.private or private_id != (list(marker.private_id) if marker.private_id else None):
            raise ValueError("cleanup authorization does not match the recorded attempt")
        os.fsync(parent)
        return marker
    except (ValueError, AttributeError, TypeError, KeyError) as exc:
        raise UnsafeStore("Invalid adoption intent; retained for inspection") from exc


def _unique_fields(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("duplicate adoption intent key")
    return result


def _publish(parent, marker):
    temp = f"{INTENT}.{uuid4().hex}.tmp"
    with _regular(parent, temp, os.O_WRONLY | os.O_CREAT | os.O_EXCL) as fd:
        try:
            with os.fdopen(os.dup(fd), "wb") as output:
                body = {"version": 1, **asdict(marker), "private": marker.private, "private_id": marker.private_id}
                output.write(json.dumps(body).encode("utf-8") + b"\n")
                output.flush()
                os.fsync(output.fileno())
            os.replace(temp, INTENT, src_dir_fd=parent, dst_dir_fd=parent)
            os.fsync(parent)
        finally:
            if _same(_lstat(temp, dir_fd=parent), fd):
                os.unlink(temp, dir_fd=parent)


def _open_root(stack, parent, name):
    if name is None or _lstat(name, dir_fd=parent) is None:
        return None
    fd = stack.enter_context(_directory(name, parent))
    if _statx(fd, mask=0x1000).mount != _statx(parent, mask=0x1000).mount:
        raise UnsafeStore(f"Mounted directory cannot be adopted or cleaned: {name}")
    return fd


def _id(fd):
    return None if fd is None else _identity(fd)


def _expect(parent, name, expected):
    with ExitStack() as stack:
        if _id(_open_root(stack, parent, name)) != expected:
            raise UnsafeStore(f"Directory identity changed or is ambiguous: {name}")


def _on_mount(fd, name):
    if _statx(fd, name, mask=0x1000).mount != _statx(fd, mask=0x1000).mount:
        raise UnsafeStore(f"Will not traverse or remove mount: {name}")


def _empty(fd):
    if fd is None:
        return True
    empty = True
    for name in os.listdir(fd):
        info = os.stat(name, dir_fd=fd, follow_symlinks=False)
        _on_mount(fd, name)
        if name in LEAF_LOCKS and stat.S_ISREG(info.st_mode) and info.st_size == 0 and info.st_nlink == 1:
            continue
        if name not in SCAFFOLD:
            empty = False
            continue
        if not _plain_directory(info):
            raise UnsafeStore(f"Ambiguous scaffold entry: {name}")
        with _directory(name, fd) as child:
            if not _same(info, child):
                raise UnsafeStore(f"Scaffold identity changed: {name}")
            if os.listdir(child):
                empty = False
    return empty


def _purge(fd, *, scaffold=False):
    if scaffold and not _empty(fd):
        raise UnsafeStore("Displaced scaffold changed; contents preserved")
    for name in os.listdir(fd):
        info = os.stat(name, dir_fd=fd, follow_symlinks=False)
        _on_mount(fd, name)
        if scaffold and not (
            name in SCAFFOLD
            and _plain_directory(info)
            or name in LEAF_LOCKS
            and stat.S_ISREG(info.st_mode)
            and info.st_size == 0
            and info.st_nlink == 1
        ):
            raise UnsafeStore("Displaced scaffold changed; contents preserved")
        if _plain_directory(info):
            with _directory(name, fd) as child:
                if not _same(info, child) or _statx(child, mask=0x1000).mount != _statx(fd, mask=0x1000).mount:
                    raise UnsafeStore(f"Cleanup identity changed: {name}")
                if scaffold and os.listdir(child):
                    raise UnsafeStore("Displaced scaffold changed; contents preserved")
                _purge(child, scaffold=scaffold)
                if not _same(_lstat(name, dir_fd=fd), child):
                    raise UnsafeStore(f"Cleanup identity changed: {name}")
                os.rmdir(name, dir_fd=fd)
        else:
            # Delete the link entry itself, not what it points to.
            if not os.path.samestat(info, os.stat(name, dir_fd=fd, follow_symlinks=False)):
                raise UnsafeStore(f"Cleanup identity changed: {name}")
            os.unlink(name, dir_fd=fd)
    os.fsync(fd)


class _Adoption:
    def __init__(self, parent, path):
        self.parent = parent
        self.path = path
        self.protected = False
        self.status = "No legacy payload was deleted by this attempt."
        self.marker = None
        self.parent_lock = None

    def _save(self, marker):
        self._parent_check()
        _publish(self.parent, marker)
        self.protected = True
        self.marker = marker
        return marker

    def _parent_check(self):
        if not _same(_lstat(self.path.parent), self.parent):
            self.protected = False
            raise UnsafeStore("Default-store parent identity changed")
        if not _same(_lstat(PARENT_LOCK, dir_fd=self.parent), self.parent_lock):
            self.protected = False
            raise UnsafeStore("Adoption lock identity changed")

    def _switch(self, source, target, identity):
        self._parent_check()
        _expect(self.parent, source, identity)
        _rename(self.parent, source, target)
        _expect(self.parent, target, identity)
        os.fsync(self.parent)

    def run(self):
        parent = self.parent
        with ExitStack() as stack:
            self.parent_lock = stack.enter_context(_regular(parent, PARENT_LOCK, os.O_CREAT | os.O_RDWR))
            _flock(self.parent_lock)
            self._parent_check()
            marker = _load(parent)
            parent_id = _identity(parent)
            if marker and marker.parent != parent_id:
                raise UnsafeStore("Adoption intent belongs to a different parent")
            old_fd = _open_root(stack, parent, OLD)
            new_fd = _open_root(stack, parent, NEW)
            old, new = _id(old_fd), _id(new_fd)
            private_fd = _open_root(stack, parent, marker.private) if marker else None
            private = _id(private_fd)
            if not marker and old is None:
                return
            self.marker = marker
            if marker and private is not None and private != marker.private_id:
                raise UnsafeStore("Private cleanup path has an unrelated identity; preserved")

            switched = marker and (
                marker.action == "adopt"
                and new == marker.old
                or marker.action == "detach"
                and new == marker.new
                and (private == marker.old or marker.phase == "cleanup_ready" and private is None)
            )
            if switched:
                if old == marker.old or (marker.private and private is None and marker.phase != "cleanup_ready"):
                    raise UnsafeStore("Contradictory switch evidence; intent retained")
                self.protected = old is None
                self.status = (
                    "The prior switch is verified; any incomplete cleanup is limited to the recorded private path."
                )
            elif marker:
                if (
                    old != marker.old
                    or marker.phase != "intent"
                    or (private is not None and (marker.action != "adopt" or new == marker.new))
                ):
                    raise UnsafeStore("Unresolved adoption identity or phase; no root will be moved or removed")
                self.protected = True
            held_locks = []
            # Pre-switch or recovery, observe both lock families in global
            # legacy -> current order. No lock file is created on a presence
            # check. Candidates with absent leaf locks share the parent gate.
            fresh = marker is None
            if fresh:
                # Persist protection even if an old process is holding a leaf
                # lock. The decision is revalidated under leaf exclusion.
                action = "detach" if new is not None and (not _empty(new_fd) or _empty(old_fd)) else "adopt"
                marker = self._save(Intent(uuid4().hex, action, "intent", parent_id, old, new))
            for lock in LEAF_LOCKS:
                for fd in dict.fromkeys((old_fd, new_fd, private_fd)):
                    if fd is not None:
                        leaf = None
                        if _lstat(lock, dir_fd=fd) is not None:
                            leaf = stack.enter_context(_regular(fd, lock, os.O_RDONLY))
                            _flock(leaf)
                        held_locks.append((fd, lock, leaf))

            def recheck():
                self._parent_check()
                _expect(parent, OLD, old)
                _expect(parent, NEW, new)
                for root, name, lock_fd in held_locks:
                    info = _lstat(name, dir_fd=root)
                    if not (info is None if lock_fd is None else _same(info, lock_fd)):
                        raise UnsafeStore(f"Leaf lock changed while checking adoption: {name}")

            recheck()
            if switched:
                _require_cutover_proof()
                if marker.phase == "intent":
                    os.fsync(parent)
                    marker = self._save(replace(marker, phase="switched"))
            else:
                new_empty = _empty(new_fd)
                if not fresh and not new_empty:
                    raise UnsafeStore("Prior intent protects the legacy source; the new store now contains data")
                if private is not None and new is not None:
                    raise UnsafeStore("A destination appeared while a scaffold was displaced; both are preserved")
                action = "detach" if fresh and new is not None and (not new_empty or _empty(old_fd)) else "adopt"
                if marker.action != action or (private is None and new != marker.new):
                    marker = self._save(Intent(uuid4().hex, action, "intent", parent_id, old, new))
                recheck()
                _require_cutover_proof()
                if action == "detach":
                    self._switch(OLD, marker.private, old)
                else:
                    try:
                        if new is not None:
                            if not _empty(new_fd):
                                raise UnsafeStore("New scaffold changed before displacement")
                            self._switch(NEW, marker.private, new)
                        elif private is not None and not _empty(private_fd):
                            raise UnsafeStore("Displaced scaffold changed; contents preserved")
                        self._switch(OLD, NEW, old)
                    except OSError as failure:
                        # Restore only our still-empty scaffold, never over a
                        # target that appeared or after an already-made move.
                        try:
                            if marker.private and _lstat(NEW, dir_fd=parent) is None:
                                with ExitStack() as rollback:
                                    fd = _open_root(rollback, parent, marker.private)
                                    if _id(fd) == marker.new and _empty(fd):
                                        self._switch(marker.private, NEW, marker.new)
                        except OSError as rollback_error:
                            raise UnsafeStore(
                                f"{failure}; could not verify scaffold rollback: {rollback_error}"
                            ) from failure
                        raise
                self.status = (
                    "The legacy tree was switched; any remaining cleanup is limited to the recorded private path."
                )
                marker = self._save(replace(marker, phase="switched"))

            self._finish(stack, marker)

    def _finish(self, stack, marker):
        parent = self.parent
        if marker.private:
            fd = _open_root(stack, parent, marker.private)
            if fd is None and marker.phase != "cleanup_ready" or fd is not None and _id(fd) != marker.private_id:
                raise UnsafeStore("Cannot establish the identity of pending cleanup")
            if fd is not None:
                self._parent_check()
                _expect(parent, marker.private, marker.private_id)
                if marker.phase != "cleanup_ready":
                    _purge(fd, scaffold=marker.action == "adopt")
                    if os.listdir(fd):
                        raise UnsafeStore("Incomplete cleanup: private tree is not empty")
                    marker = self._save(replace(marker, phase="cleanup_ready"))
                _expect(parent, marker.private, marker.private_id)
                os.rmdir(marker.private, dir_fd=parent)
            os.fsync(parent)
        self._parent_check()
        _expect(parent, NEW, marker.old if marker.action == "adopt" else marker.new)
        if _lstat(OLD, dir_fd=parent) is not None:
            self.protected = False
            raise UnsafeStore("A different fedleave root was recreated; it was preserved and the intent retained")
        os.unlink(INTENT, dir_fd=parent)
        os.fsync(parent)

    def fallback_protected(self):
        try:
            if not self.protected or not self.marker or not _same(_lstat(self.path.parent), self.parent):
                return False
            with ExitStack() as stack:
                old = _id(_open_root(stack, self.parent, OLD))
                return old is None or old == self.marker.old
        except OSError:
            return False


def _warning(base, exc, *, protected=False, safe=True, status="Legacy was not touched."):
    detail = "" if protected else " Fallback writes are refused until protection can be verified."
    if not safe:
        detail = " The new path is unsafe and will not be opened."
    return Selection(
        base,
        f"Default-store adoption: {base.with_name(OLD)} → {base}: {exc}. {status}{detail} "
        "Close other sessions and retry, or select the legacy directory explicitly if it is safe.",
        protected and safe,
        safe,
        True,
    )


@dataclass(frozen=True)
class SessionIdentity:
    parent: tuple | None
    new: tuple | None
    intent: Intent | None

    def encode(self) -> str:
        return json.dumps(asdict(self), separators=(",", ":"))


def session_identity(base: Path, parent: int | None) -> SessionIdentity:
    """Observe protection under store_namespace, without running adoption."""
    check_new_root(base)
    if parent is None:
        # No verified fallback is possible without the native namespace gate.
        if any(_lstat(base.with_name(name)) is not None for name in (OLD, INTENT)):
            raise UnsafeStore("Native durable adoption protection is unavailable")

        def stamp(path):
            info = _lstat(path)
            return None if info is None else (info.st_dev, info.st_ino, getattr(info, "st_birthtime_ns", 0))

        if sys.platform == "linux":
            if _lstat(base.parent) is not None:
                raise UnsafeStore("Default-store parent appeared while checking the session")
            return SessionIdentity(None, None, None)
        return SessionIdentity(stamp(base.parent), stamp(base), None)

    marker = _load(parent)
    parent_id = _identity(parent)
    if marker is not None and marker.parent != parent_id:
        raise UnsafeStore("Adoption intent belongs to a different parent")
    with ExitStack() as stack:
        old = _id(_open_root(stack, parent, OLD))
        if old is not None and (marker is None or old != marker.old):
            raise UnsafeStore("Legacy directory is not protected by the recorded adoption intent")
        new = _id(_open_root(stack, parent, NEW))
    if not _same(_lstat(base.parent), parent):
        raise UnsafeStore("Default-store parent identity changed")
    return SessionIdentity(parent_id, new, marker)


def session_write_warning(base: Path, exc: Exception) -> str:
    return _warning(base, exc).warning


def explicit_root_stamp(base: Path):
    """Observe only the selected name, before possibly waiting on its gate."""
    return _lstat(base) if sys.platform == "linux" and base.name in (OLD, NEW) else None


def check_explicit_root(base: Path, before) -> None:
    if before is not None:
        after = _lstat(base)
        if after is None or not os.path.samestat(before, after):
            raise UnsafeStore(f"Selected directory changed while waiting: {base}. Select the new path or retry.")


def adopt_default(base: Path, parent: int | None) -> Selection:
    """Select the new default while the caller holds its namespace gate."""
    try:
        check_new_root(base)
    except OSError as exc:
        return _warning(base, exc, safe=False)
    attempt = None
    try:
        if _lstat(base.with_name(OLD)) is None and _lstat(base.with_name(INTENT)) is None:
            return Selection(base, default=True)
        if parent is None:
            raise UnsafeStore("Native cutover and durable intent are not enabled on this platform")
        attempt = _Adoption(parent, base)
        attempt.run()
        return Selection(base, default=True)
    except (OSError, ValueError) as exc:
        try:
            check_new_root(base)
        except OSError as unsafe:
            return _warning(base, unsafe, safe=False, status=attempt.status if attempt else "Legacy was not touched.")
        return _warning(
            base,
            exc,
            protected=bool(attempt and attempt.fallback_protected()),
            status=attempt.status if attempt else "Legacy was not touched.",
        )


def select_store(explicit: Path | None = None, *, smoke=False) -> Selection:
    """GUI startup boundary. No lock survives the return to the event loop."""
    base = Path(get_default_data_dir(explicit)).absolute()
    if smoke or not is_default_selection(explicit):
        return Selection(base)
    try:
        with store_namespace(base, exclusive=True) as parent:
            selected = adopt_default(base, parent)
            if not selected.writable:
                return selected
            identity = session_identity(base, parent)
            if selected.warning and identity.intent is None:
                raise UnsafeStore("The durable adoption intent is missing")
            return replace(selected, session=DefaultSession(identity.encode()))
    except (OSError, ValueError) as exc:
        try:
            check_new_root(base)
        except OSError as unsafe:
            return _warning(base, unsafe, safe=False)
        return _warning(base, exc)
