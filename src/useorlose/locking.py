"""OS-backed transaction locks shared by CLI, GUI backends, and MCP callers."""

from __future__ import annotations

import errno
import os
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


def _observe(point: str) -> None:
    observer = _snapshot_observer.get()
    if observer is not None:
        observer(point)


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
    the selected store is verified under the namespace gate, the root directory
    is pinned through a no-follow handle, the existing ``.useorlose.lock`` is
    shared through a validated handle on the same OS lock protocol as
    ``datastore_lock``, and both pending journals are refused. The yielded
    gate carries the pinned root for the snapshot copy.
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
    with store_namespace(base) as parent:
        check_current_root(base, before)
        if selection is None:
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
                entry_identity=entry,
                selection=selection,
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

    def verify_selection(self) -> None:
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


def _open_snapshot_leaf(base: Path, root_fd: int) -> int | None:
    """Open and validate the existing lock leaf; ``None`` when it is absent."""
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
    """Refuse both pending journals with no-follow presence on the pinned root."""
    from .cross_year import RECONCILIATION_JOURNAL, AccountingError
    from .import_storage import JOURNAL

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
                    if ctx.info_name == "import-data":
                        # Import takes its own leaf locks inside the namespace gate.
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
