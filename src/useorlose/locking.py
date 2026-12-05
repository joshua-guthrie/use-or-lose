"""OS-backed transaction locks shared by CLI, GUI backends, and MCP callers."""

from __future__ import annotations

import os
import sys
from contextlib import ExitStack, contextmanager
from contextvars import ContextVar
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
Recovery = Literal["import", "reconciliation"]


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
def datastore_read_lock(data_dir: Path | str, *, recovery: Recovery | None = None):
    """Share an existing lock without creating a datastore during a preview."""
    requested = Path(data_dir).absolute()
    selected = _selected_default.get()
    lexical = selected is not None and requested == selected[0]
    base = requested if lexical else requested.resolve()
    before = None if lexical else current_root_stamp(base)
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
