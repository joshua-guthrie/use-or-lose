"""Adapt GUI actions to the packaged Use or Lose command-line executables.

The calendar deliberately uses subprocesses instead of importing command code,
keeping the GUI and CLI as independently packaged applications with a stable
JSON boundary.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from useorlose.config import get_default_data_dir
from useorlose.default_store import (
    RESELECT_FOLDER,
    SESSION,
    SESSION_OPTION,
    SESSION_STAMP,
    SESSION_UPDATE,
    Selection,
    check_new_root,
)
from useorlose.executable_search import is_executable, iter_executable_candidates, validate_backend


class BackendError(RuntimeError):
    """A backend process failed or returned an invalid response."""

    pass


class BackendMissingError(BackendError):
    """A required packaged executable could not be located."""

    pass


DEFAULT_COMMAND_TIMEOUT_SECONDS = 30.0
GRAPHIC_COMMAND_TIMEOUT_SECONDS = 120.0


@dataclass(frozen=True)
class BackendOptions:
    """Optional executable and data-directory overrides from GUI settings."""

    useorlose_path: str | None = None
    data_dir: str | None = None
    selected_store: Selection | None = None


def _find_companion_app(app_name: str, *, explicit: str | None = None, description: str) -> Path:
    if explicit:
        try:
            path = validate_backend(explicit)
        except ValueError as exc:
            raise BackendMissingError(str(exc)) from exc
        if is_executable(path):
            return path
        raise BackendMissingError(f"{description} executable was not found.")

    searched: list[Path] = []
    for candidate in iter_executable_candidates(app_name):
        searched.append(candidate)
        if is_executable(candidate):
            return candidate

    path_hit = shutil.which(f"{app_name}.exe" if sys.platform.startswith("win") else app_name)
    if path_hit and is_executable(Path(path_hit)):
        return Path(path_hit)

    details = "\n".join(f"  - {candidate}" for candidate in searched)
    raise BackendMissingError(
        f"{description} executable was not found.\n\n"
        f"Searched:\n{details}\n\n"
        "Set the backend path in Preferences or place the companion bundle next "
        "to this application."
    )


def find_useorlose(explicit: str | None = None) -> Path:
    return _find_companion_app("use-or-lose", explicit=explicit, description="use-or-lose backend")


def find_companion_app(app_name: str, explicit: str | None = None) -> Path:
    return _find_companion_app(app_name, explicit=explicit, description=app_name)


def find_month_report_graphic(explicit: str | None = None) -> Path:
    return _find_companion_app(
        "UseOrLoseMonthReportGraphic",
        explicit=explicit,
        description="UseOrLoseMonthReportGraphic",
    )


def find_analytics(explicit: str | None = None) -> Path:
    return _find_companion_app("UseOrLoseAnalytics", explicit=explicit, description="UseOrLoseAnalytics")


class UseOrLoseBackend:
    """Provide typed GUI operations over Use or Lose CLI subprocess calls."""

    def __init__(self, options: BackendOptions | None = None) -> None:
        self.options = options or BackendOptions()

    def _run_command(
        self,
        command: list[str],
        *,
        timeout: float = DEFAULT_COMMAND_TIMEOUT_SECONDS,
        env: dict[str, str] | None = None,
    ) -> subprocess.CompletedProcess[str]:
        kwargs: dict[str, Any] = {"text": True, "capture_output": True, "check": False}
        if env is not None:
            kwargs["env"] = env
        if sys.platform.startswith("win"):
            kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
        try:
            return subprocess.run(command, timeout=timeout, **kwargs)
        except subprocess.TimeoutExpired as exc:
            raise BackendError(f"useorlose backend did not respond within {timeout:g} seconds.") from exc

    def _run_cli(self, args, include_data_dir, readonly):
        selected = self.options.selected_store
        env = None
        data_dir = self.options.data_dir
        guard = False
        session = None
        sent_stamp = None
        if include_data_dir and selected and selected.default:
            exporting = args[0] == "export-data"
            if readonly or exporting:
                try:
                    check_new_root(selected.path)
                except OSError as exc:
                    raise BackendError(str(exc)) from exc
            if exporting:
                readonly = not Path(args[args.index("--output") + 1]).resolve().is_relative_to(selected.path.resolve())
            session = selected.session
            if not readonly and (selected.write_error is not None or session is None):
                raise BackendError(selected.write_error or RESELECT_FOLDER)
            env = {**os.environ, SESSION: str(selected.path)}
            env.pop(SESSION_STAMP, None)
            if session is not None and selected.write_error is None:
                sent_stamp = session.stamp
                env[SESSION_STAMP] = sent_stamp
            data_dir = str(selected.path)
            # An older backend rejects the option before dispatch; it must
            # not interpret guarded writes as ordinary explicit selections.
            guard = not readonly or exporting
        elif SESSION in os.environ or SESSION_STAMP in os.environ:
            env = {key: value for key, value in os.environ.items() if key not in {SESSION, SESSION_STAMP}}

        useorlose = find_useorlose(self.options.useorlose_path)
        command = [str(useorlose), *([SESSION_OPTION] if guard else []), *args]
        if include_data_dir and data_dir:
            command.extend(["--data-dir", data_dir])
        result = self._run_command(command, env=env) if env is not None else self._run_command(command)
        if SESSION_UPDATE in result.stderr:
            messages = []
            for line in result.stderr.splitlines(keepends=True):
                if line.startswith(SESSION_UPDATE):
                    if guard and session is not None and sent_stamp is not None and session.stamp == sent_stamp:
                        session.stamp = line.removeprefix(SESSION_UPDATE).rstrip("\r\n")
                else:
                    messages.append(line)
            result.stderr = "".join(messages)
        return result

    def run_json(
        self,
        args: list[str],
        *,
        include_data_dir: bool = True,
        accepted_exit_codes: tuple[int, ...] = (0,),
        readonly=False,
    ) -> dict[str, Any]:
        """Run a CLI command and require a successful JSON object response."""
        result = self._run_cli(args, include_data_dir, readonly)
        if result.returncode not in accepted_exit_codes:
            message = (result.stderr or result.stdout or "useorlose command failed").strip()
            raise BackendError(message)
        try:
            payload = json.loads(result.stdout)
        except json.JSONDecodeError as exc:
            raise BackendError("useorlose returned invalid JSON.") from exc
        if not isinstance(payload, dict):
            raise BackendError("useorlose returned an unexpected JSON payload.")
        return payload

    def preview_import(self, path: str, mode: str) -> dict[str, Any]:
        return self.run_json(
            ["import-data", "--input", path, mode, "--dry-run", "--json"],
            accepted_exit_codes=(0, 1, 2, 3),
            readonly=True,
        )

    def apply_import(self, path: str, mode: str, fingerprint: str) -> dict[str, Any]:
        return self.run_json(["import-data", "--input", path, mode, "--expected-fingerprint", fingerprint, "--json"])

    def recover_import(self) -> dict[str, Any]:
        return self.run_json(["import-data", "--recover", "--json"])

    def run_text(self, args: list[str], *, include_data_dir: bool = True, readonly=False) -> str:
        """Run a CLI command and return its successful standard output."""
        result = self._run_cli(args, include_data_dir, readonly)
        if result.returncode != 0:
            message = (result.stderr or result.stdout or "useorlose command failed").strip()
            raise BackendError(message)
        return result.stdout

    def executable_path(self) -> Path:
        return find_useorlose(self.options.useorlose_path)

    def data_directory(self) -> Path:
        configured = Path(self.options.data_dir).expanduser() if self.options.data_dir else None
        return get_default_data_dir(configured)

    def version(self) -> str:
        version = self.run_text(["--version"], include_data_dir=False).strip()
        if not version:
            raise BackendError("useorlose backend returned an empty version response.")
        return version

    def accrual_change(
        self,
        *,
        as_of: str,
        hours: float,
        category: str = "annual",
        reason: str = "",
        year: int | None = None,
    ) -> dict[str, Any]:
        command = [
            "accrual-change",
            "--as-of",
            as_of,
            "--category",
            category,
            "--hours",
            _format_number(hours),
            "--json",
        ]
        if year is not None:
            command.extend(["--year", str(year)])
        if reason:
            command.extend(["--reason", reason])
        return self.run_json(command)

    def use_or_lose(self, year: int) -> dict[str, Any]:
        return self.run_json(["use-or-lose", "--year", str(year), "--json"], readonly=True)

    def balance(self, year: int, *, as_of: str) -> dict[str, Any]:
        return self.run_json(["balance", "--year", str(year), "--as-of", as_of, "--json"], readonly=True)

    def force_balance(self, *, date: str, category: str, hours: float, comment: str) -> dict[str, Any]:
        return self.run_json(
            [
                "force-balance",
                "--date",
                date,
                "--category",
                category,
                "--hours",
                _format_number(hours),
                "--comment",
                comment,
                "--json",
            ]
        )

    def check_for_updates(self) -> dict[str, Any]:
        return self.run_json(["check-for-updates", "--json"], include_data_dir=False)

    def expirations(self, year: int) -> dict[str, Any]:
        return self.run_json(["expirations", "--year", str(year), "--json"], readonly=True)

    def carryover_status(self, year: int) -> dict[str, Any]:
        """Read-only staleness for one carryover-linked year (spec 02.02)."""
        return self.run_json(["carryover-status", "--year", str(year), "--json"], readonly=True)

    def acknowledge_carryover(self, year: int) -> dict[str, Any]:
        """Record a reviewed decline of the current source fingerprint."""
        return self.run_json(["carryover-status", "--year", str(year), "--acknowledge", "--json"])

    def load_month(self, year: int, month: int, *, calendar_year: int | None = None) -> dict[str, Any]:
        args = ["month", "--year", str(year), "--month", str(month), "--json"]
        if calendar_year is not None and calendar_year != year:
            args.extend(["--calendar-year", str(calendar_year)])
        return self.run_json(args, readonly=True)

    def leave_years(self) -> dict[str, Any]:
        payload = self.run_json(["years", "--json"], readonly=True)
        records = payload.get("years")
        categories = payload.get("visible_categories")
        warnings = payload.get("warnings")
        if not isinstance(records, list) or not all(
            isinstance(record, dict)
            and isinstance(record.get("leave_year"), int)
            and isinstance(record.get("valid"), bool)
            for record in records
        ):
            raise BackendError("useorlose returned an unexpected leave-year payload.")
        if not isinstance(categories, list) or not all(isinstance(category, str) for category in categories):
            raise BackendError("useorlose returned unexpected metadata for visible leave categories.")
        if not isinstance(warnings, list) or not all(isinstance(warning, str) for warning in warnings):
            raise BackendError("useorlose returned unexpected leave-year warnings.")
        return payload

    def list_transactions(self, year: int) -> list[dict[str, Any]]:
        payload = self.run_json(["list", "--year", str(year), "--json"], readonly=True)
        transactions = payload.get("transactions")
        if not isinstance(transactions, list):
            raise BackendError("useorlose returned an unexpected transaction list payload.")
        return [item for item in transactions if isinstance(item, dict)]

    def _set_day_args(
        self,
        day: str,
        values: dict[str, float],
        comments: dict[str, str] | None = None,
    ) -> list[str]:
        args = ["set-day", "--date", day, "--authoritative", "--json"]
        for category, value in values.items():
            option = f"--{category.replace('_', '-')}"
            args.extend([option, _format_number(value)])
            if comments is not None:
                args.extend([f"{option}-comment", comments.get(category, "")])
        return args

    def preview_set_day(
        self,
        day: str,
        values: dict[str, float],
        comments: dict[str, str] | None = None,
    ) -> dict[str, Any]:
        return self.run_json([*self._set_day_args(day, values, comments), "--preview"], readonly=True)

    def set_day(
        self,
        day: str,
        values: dict[str, float],
        comments: dict[str, str] | None = None,
        *,
        acknowledge_fmla_overlap: bool = False,
        expected_review_id: str | None = None,
        write_timestamp: str | None = None,
    ) -> dict[str, Any]:
        args = self._set_day_args(day, values, comments)
        if acknowledge_fmla_overlap:
            args.append("--acknowledge-fmla-overlap")
        if expected_review_id is not None:
            args.extend(["--expected-review-id", expected_review_id])
        if write_timestamp is not None:
            args.extend(["--write-timestamp", write_timestamp])
        return self.run_json(args)

    def _creation_args(
        self,
        *,
        year: int,
        from_year: int | None = None,
        pay_periods: int | None = None,
        expected_fingerprint: str | None = None,
        **manual_options,
    ) -> list[str]:
        args = ["init", "--year", str(year)]
        if from_year is not None:
            if manual_options:
                raise BackendError("Carryover cannot include manual starting balances.")
            args.extend(["--from-year", str(from_year)])
        else:
            for key, value in manual_options.items():
                args.extend(
                    [
                        "--" + key.replace("_", "-"),
                        _format_number(value) if isinstance(value, (int, float)) else str(value),
                    ]
                )
        if pay_periods is not None:
            args.extend(["--pay-periods", str(pay_periods)])
        if expected_fingerprint is not None:
            args.extend(["--expected-fingerprint", expected_fingerprint])
        return args

    def init_year(self, **options) -> str:
        """Create an independent manual year using the configured CLI and store."""
        return self.run_text(self._creation_args(**options))

    def preview_year(self, **options) -> dict[str, Any]:
        return self.run_json([*self._creation_args(**options), "--preview", "--json"], readonly=True)

    def create_carryover_year(
        self, *, year: int, from_year: int, expected_fingerprint: str, pay_periods: int | None = None
    ) -> dict[str, Any]:
        return self.run_json(
            [
                *self._creation_args(
                    year=year, from_year=from_year, pay_periods=pay_periods, expected_fingerprint=expected_fingerprint
                ),
                "--json",
            ]
        )

    def reconcile_carryover(
        self, year: int, *, preview: bool = True, expected_fingerprint: str | None = None
    ) -> dict[str, Any]:
        args = ["carryover-reconcile", "--year", str(year), "--json"]
        if preview:
            args.append("--preview")
        if expected_fingerprint:
            args.extend(["--expected-fingerprint", expected_fingerprint])
        return self.run_json(args, readonly=preview)

    def validate(self) -> dict[str, Any]:
        return self.run_json(["validate", "--json"], readonly=True)

    def run_chart_app(
        self,
        app_name: str,
        *,
        output_file: Path,
        year: int | None = None,
        as_of: str | None = None,
        resolution: int = 1920,
        data_dir: str | None = None,
    ) -> None:
        """Run a packaged chart executable with the selected GUI context."""
        chart_app = find_companion_app(app_name)
        command = [
            str(chart_app),
            "--outputFile",
            str(output_file),
            "--resolution",
            str(resolution),
        ]
        if year is not None:
            command.extend(["--year", str(year)])
        if as_of is not None:
            command.extend(["--as-of", as_of])
        if data_dir:
            command.extend(["--data-dir", data_dir])
        kwargs: dict[str, Any] = {"text": True, "capture_output": True, "check": False}
        if sys.platform.startswith("win"):
            kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
        try:
            result = subprocess.run(command, timeout=GRAPHIC_COMMAND_TIMEOUT_SECONDS, **kwargs)
        except subprocess.TimeoutExpired as exc:
            raise BackendError(
                f"{app_name} did not respond within {GRAPHIC_COMMAND_TIMEOUT_SECONDS:g} seconds."
            ) from exc
        if result.returncode != 0:
            message = (result.stderr or result.stdout or f"{app_name} command failed").strip()
            raise BackendError(message)


def run_month_report_graphic(
    *,
    output_file: Path,
    year: int,
    month: int,
    useorlose_path: str | None = None,
    data_dir: str | None = None,
    graphic_path: str | None = None,
) -> None:
    """Run the month-report companion and require successful completion."""
    graphic = find_month_report_graphic(graphic_path)
    command = [
        str(graphic),
        "--year",
        str(year),
        "--month",
        str(month),
        "--outputFile",
        str(output_file),
        "--overwrite",
    ]
    if useorlose_path:
        command.extend(["--use-or-lose", useorlose_path])
    if data_dir:
        command.extend(["--data-dir", data_dir])
    kwargs: dict[str, Any] = {"text": True, "capture_output": True, "check": False}
    if sys.platform.startswith("win"):
        kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
    try:
        result = subprocess.run(command, timeout=GRAPHIC_COMMAND_TIMEOUT_SECONDS, **kwargs)
    except subprocess.TimeoutExpired as exc:
        raise BackendError(
            f"UseOrLoseMonthReportGraphic did not respond within {GRAPHIC_COMMAND_TIMEOUT_SECONDS:g} seconds."
        ) from exc
    if result.returncode != 0:
        message = (result.stderr or result.stdout or "UseOrLoseMonthReportGraphic command failed").strip()
        raise BackendError(message)


def _format_number(value: float) -> str:
    number = float(value)
    if number.is_integer():
        return str(int(number))
    return f"{number:.2f}".rstrip("0").rstrip(".")
