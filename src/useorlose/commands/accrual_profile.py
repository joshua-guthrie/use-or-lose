"""Activate or cancel the standard-schedule annual accrual profile (D1).

The profile is a config-only setting: ``rules.annual.standard_schedule_from_leave_year``.
A preview shows exactly what would change, including the read-side correction
of an already-seeded open year; the apply re-plans under the writer lock and
writes only ``config.json`` when the reviewed fingerprint still matches.
Stored leave-year files are never rewritten by this command.
"""

from __future__ import annotations

from datetime import date
from pathlib import Path

import typer
from typer.models import OptionInfo

from ..accounting_settings import _open_leave_year, _STANDARD_SCHEDULE, plan_accounting_settings
from ..cli_app import _print_json, app, console
from ..cli_helpers import parse_iso_date
from ..config import get_default_data_dir, load_config
from ..cross_year import AccountingError, fingerprint, read_raw
from ..ledger import review_standard_final_period, standard_schedule_from
from ..storage import write_json


def _plan_state(base: Path, today: date) -> tuple[dict, dict[int, dict], int | None]:
    """Load the config and every stored leave year for one review."""
    config = load_config(base) if (base / "config.json").exists() else {}
    ledgers: dict[int, dict] = {}
    year_dir = base / "leave_years"
    if year_dir.exists():
        for name in sorted(p.name for p in year_dir.glob("*.json")):
            if name.removesuffix(".json").isdigit():
                year = int(name.removesuffix(".json"))
                ledgers[year] = read_raw(base, year)
    return config, ledgers, _open_leave_year(ledgers, today)


@app.command("accrual-profile")
def accrual_profile(
    from_year: int | None = typer.Option(
        None, help="The first leave year covered by the standard schedule (the currently open year or later)."
    ),
    cancel_pending: bool = typer.Option(
        False, help="Cancel a not-yet-effective standard-schedule setting instead of activating one."
    ),
    preview: bool = typer.Option(False, help="Read-only review; writes nothing."),
    json_output: bool = typer.Option(False, "--json", help="Emit machine-readable JSON."),
    data_dir: Path | None = typer.Option(None, help="Data directory override."),
    expected_fingerprint: str | None = typer.Option(
        None, help="Apply only the preview whose fingerprint matches this digest."
    ),
    as_of: str = typer.Option("today", help="The local day used to validate the open leave year."),
) -> None:
    """Review and activate the standard-schedule annual accrual profile.

    The standard schedule credits 10 annual hours in the last full pay period
    of the covered six-hour tier. Preview first, then apply with
    ``--expected-fingerprint``. Existing yearly files are never rewritten;
    an already-seeded open year only changes what reads show.
    """
    if isinstance(from_year, OptionInfo):
        from_year = None
    cancel_pending = cancel_pending is True
    preview = preview is True
    json_output = json_output is True
    if isinstance(expected_fingerprint, OptionInfo):
        expected_fingerprint = None
    if isinstance(data_dir, OptionInfo):
        data_dir = None

    base = get_default_data_dir(data_dir)
    try:
        if (from_year is None) == (not cancel_pending):
            raise AccountingError("INVALID_OPTIONS", "Provide exactly one of --from-year or --cancel-pending")
        if preview == (expected_fingerprint is not None):
            raise AccountingError(
                "INVALID_OPTIONS", "Provide exactly one of --preview or --expected-fingerprint"
            )
        today = parse_iso_date(as_of)
        config, ledgers, open_year = _plan_state(base, today)
        if from_year is not None and (isinstance(from_year, bool) or from_year <= 0):
            raise AccountingError("SETTINGS_INVALID_YEAR", "Choose a positive leave-year number.")
        if cancel_pending and standard_schedule_from(config) is None:
            raise AccountingError("NOTHING_PENDING", "No standard-schedule setting is pending cancellation.")

        changes = {_STANDARD_SCHEDULE: {"op": "use_default"} if cancel_pending else {"op": "set", "value": from_year}}
        plan = plan_accounting_settings(config, changes, today=today, ledgers=ledgers)
        if plan.errors:
            issue = plan.errors[0]
            raise AccountingError(issue.code, issue.message)

        affected_year = from_year
        final_review = None
        status = "cancelled" if cancel_pending else "active"
        if not cancel_pending and open_year is not None and from_year == open_year:
            reviewed = dict(plan.updated_config or config)
            final_review = {
                key: value
                for key, value in review_standard_final_period(ledgers[open_year], reviewed).items()
                if key != "rows"
            }
        elif not cancel_pending and open_year is not None and from_year > open_year:
            status = "pending"
        if plan.updated_config is None:
            status = "unchanged"

        token = fingerprint(
            {
                "config": config,
                "updated_config": plan.updated_config,
                "today": today.isoformat(),
                "ledgers": dict(sorted(ledgers.items())),
            }
        )
        result = {
            "action": "preview",
            "kind": "standard_schedule",
            "operation": "cancel" if cancel_pending else "activate",
            "from_year": from_year,
            "status": status,
            "open_year": open_year,
            "affected_year": affected_year,
            "final_period": final_review,
            "review": plan.review,
            "preview_fingerprint": token,
            "writes": ["config.json"] if plan.updated_config is not None else [],
        }
        if not preview:
            if expected_fingerprint != token:
                raise AccountingError(
                    "STALE_PREVIEW", "Store, policy, or inputs changed since the preview; review again"
                )
            if plan.updated_config is None:
                result["action"] = "unchanged"
            else:
                write_json(base / "config.json", plan.updated_config)
                result["action"] = "applied"
    except (ValueError, OSError, TypeError, KeyError) as exc:
        from .rollover import report_error

        report_error(exc, json_output)
    if json_output:
        _print_json(result)
        return
    console.print(f"Standard-schedule profile: {result['action']} ({result['status']})")
    if result.get("final_period"):
        console.print(f"  {result['final_period'].get('message', '')}")
    for row in result["review"]:
        before, after = row["before"], row["after"]
        console.print(
            f"  {row['field']}: {before.get('value')} ({before.get('origin')}) -> "
            f"{after.get('value')} ({after.get('origin')})"
        )
    console.print(f"Preview fingerprint: {result['preview_fingerprint']}")
