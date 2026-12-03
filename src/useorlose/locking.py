"""OS-backed transaction locks shared by CLI, GUI backends, and MCP callers."""

from __future__ import annotations

import os
from contextlib import ExitStack, contextmanager
from contextvars import ContextVar
from pathlib import Path

import portalocker
import typer
from typer.core import TyperCommand

from .default_store import (
    INTENT,
    LEAF_LOCKS,
    OLD,
    PARENT_LOCK,
    SESSION,
    SESSION_STAMP,
    SESSION_UPDATE,
    WRITE_DENIAL,
    UnsafeStore,
    adopt_default,
    check_explicit_root,
    check_new_root,
    explicit_root_stamp,
    is_default_selection,
    session_identity,
    session_write_warning,
    store_namespace,
)

_session_write = ContextVar("default_session_write", default=None)


def _write_refused(base, exc):
    from .cross_year import AccountingError

    return AccountingError("DEFAULT_STORE_WRITE_REFUSED", session_write_warning(base, exc))


def _verify_session(base, parent, expected):
    try:
        current = session_identity(base, parent)
        if current.encode() != expected:
            raise UnsafeStore("Inherited default-store identity or durable adoption intent changed")
        return current
    except OSError as exc:
        raise _write_refused(base, exc) from exc


def _create_session_root(base, parent, initial):
    try:
        current = session_identity(base, parent)
        if (
            current.new is not None
            or current.intent != initial.intent
            or (initial.parent is not None and current.parent != initial.parent)
        ):
            raise UnsafeStore("Default-store identity or protection changed before creation")
        base.mkdir(parents=True)
        bound = session_identity(base, parent)
        if (
            bound.new is None
            or bound.intent != initial.intent
            or (current.parent is not None and bound.parent != current.parent)
        ):
            raise UnsafeStore("Could not bind the created directory to the default session")
    except OSError as exc:
        raise _write_refused(base, exc) from exc
    return bound


@contextmanager
def datastore_lock(data_dir: Path | str, timeout: float | None = None):
    """Hold an advisory OS lock for a complete read/modify/write operation.

    Never unlink the lock file: replacing its inode could let two writers lock
    different files. The OS releases ownership when a process exits or crashes.
    """
    # Keep an inherited name unresolved so a replaced leaf cannot redirect
    # either the lock or its identity check to a different directory.
    requested = Path(data_dir).absolute()
    session = _session_write.get()
    expected = session[1] if session is not None and requested == session[0] else None
    data_dir = requested if expected is not None else requested.resolve()
    before = explicit_root_stamp(data_dir) if expected is None else None
    timeout = float(os.environ.get("FEDLEAVE_LOCK_TIMEOUT", "30")) if timeout is None else timeout
    with store_namespace(data_dir, create_parent=True) as parent:
        check_explicit_root(data_dir, before)
        created = expected is not None and expected.new is None
        if created:
            expected = _create_session_root(data_dir, parent, expected)
        elif expected is not None:
            _verify_session(data_dir, parent, expected.encode())
        else:
            data_dir.mkdir(parents=True, exist_ok=True)
        with _legacy_lock(data_dir, shared=False), _leaf_lock(data_dir / LEAF_LOCKS[1], shared=False, timeout=timeout):
            if expected is not None:
                _verify_session(data_dir, parent, expected.encode())
                if created:
                    _session_write.set((data_dir, expected))
                    typer.echo(SESSION_UPDATE + expected.encode(), err=True)
            yield


@contextmanager
def datastore_read_lock(data_dir: Path | str):
    """Share an existing lock without creating a datastore during a preview."""
    base = Path(data_dir).resolve()
    before = explicit_root_stamp(base)
    with store_namespace(base):
        check_explicit_root(base, before)
        with _legacy_lock(base, shared=True), _leaf_lock(base / LEAF_LOCKS[1], shared=True):
            yield


@contextmanager
def _legacy_lock(base, *, shared):
    path = base / LEAF_LOCKS[0]
    if base.name == OLD and (path.exists() or path.is_symlink()):
        with _leaf_lock(path, shared=shared, create=False):
            yield
    else:
        yield


@contextmanager
def _leaf_lock(lock_path, *, shared, timeout=None, create=True):
    if lock_path.is_symlink():
        raise ValueError("Datastore lock must not be a symbolic link")
    if (create and not shared) or lock_path.exists():
        with portalocker.Lock(
            str(lock_path),
            mode="r" if shared else "a" if create else "r+",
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
        from .import_storage import check_pending_import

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
            if ctx.find_root().params.get("require_default_session_v1") and not inherited:
                raise _write_refused(
                    base, UnsafeStore("The inherited default session does not match the selected path")
                )
            if not (default or inherited):
                base = base.resolve()
            exporting = ctx.info_name == "export-data"
            guarded = inherited and (not readonly or exporting)
            before = explicit_root_stamp(base) if not (default or guarded) else None
            with ExitStack() as stack:
                try:
                    parent = stack.enter_context(store_namespace(base, exclusive=default or guarded or not readonly))
                except TimeoutError:
                    raise
                except OSError as exc:
                    if guarded:
                        raise _write_refused(base, exc) from exc
                    raise
                check_explicit_root(base, before)
                denial = os.environ.get(WRITE_DENIAL) if inherited else None
                if default:
                    selected = adopt_default(base, parent)
                    if selected.warning:
                        typer.echo(selected.warning, err=True)
                    if not selected.safe:
                        raise AccountingError("UNSAFE_DEFAULT_STORE", selected.warning)
                    if not selected.writable:
                        denial = selected.warning
                store_write = not readonly
                if exporting:
                    output = Path(ctx.params["output"]).resolve()
                    if default or inherited:
                        parent_path = base.parent.resolve()
                        if output.name in {INTENT, PARENT_LOCK} and output.parent == parent_path:
                            raise AccountingError("INVALID_PATH", "Export cannot replace adoption control files")
                        if output.is_relative_to(parent_path / OLD):
                            raise AccountingError("INVALID_PATH", "Export cannot write into the legacy default store")
                    store_write = output.is_relative_to(base.resolve())
                if denial and store_write:
                    raise AccountingError("DEFAULT_STORE_WRITE_REFUSED", denial)
                stamp = None
                if inherited:
                    if store_write:
                        stamp = _verify_session(base, parent, os.environ.get(SESSION_STAMP))
                    else:
                        check_new_root(base)
                token = _session_write.set((base, stamp) if stamp is not None else None)
                try:
                    if "data_dir" in ctx.params:
                        ctx.params["data_dir"] = base
                    if ctx.info_name == "import-data":
                        # Import takes its own leaf locks inside the namespace gate.
                        return super().invoke(ctx)
                    if ctx.info_name in {"init", "rollover"}:
                        check_pending_import(base)
                        preflight_creation(base, ctx.info_name, ctx.params)
                    if readonly:
                        with datastore_read_lock(base):
                            if stamp is not None:  # export to the store, after waiting for the leaf lock
                                _verify_session(base, parent, stamp.encode())
                            check_pending_import(base)
                            return super().invoke(ctx)
                    check_pending_import(base)
                    with datastore_lock(base):
                        check_pending_import(base)
                        return super().invoke(ctx)
                finally:
                    _session_write.reset(token)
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
