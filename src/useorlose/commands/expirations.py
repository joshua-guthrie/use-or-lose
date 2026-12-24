"""Report expiring leave lots and record approved expiration extensions."""

from __future__ import annotations

from datetime import date, datetime
from pathlib import Path

import typer
from typer.models import OptionInfo

from ..cli_app import _print_json, app, console
from ..cli_helpers import load_read_snapshot as load_leave_year
from ..cli_helpers import parse_iso_date
from ..config import get_default_data_dir, load_config
from ..expirations import (
    EXPIRING_CATEGORIES,
    ExpirationProposalError,
    expiration_report,
    expiration_rules,
    extension_proposal,
    synchronize_expirations,
)
from ..report_format import format_hours
from ..storage import load_json, write_json


def _config(data_dir: Path | None) -> dict | None:
    try:
        return load_config(data_dir)
    except FileNotFoundError:
        return None


@app.command("expirations")
def expirations(
    year: int | None = typer.Option(None, help="Leave year; defaults to the year containing today."),
    within_pay_periods: int | None = typer.Option(
        None, help="Only include lots expiring within this many pay periods."
    ),
    category: str | None = typer.Option(None, help="Only include one expiring leave category."),
    json_output: bool = typer.Option(False, "--json", help="Emit machine-readable JSON."),
    data_dir: Path | None = typer.Option(None, help="Data directory override."),
    as_of: str | None = typer.Option(None, help="Historical or prospective as-of date YYYY-MM-DD; default today."),
) -> None:
    if isinstance(as_of, OptionInfo):
        as_of = None
    if isinstance(year, OptionInfo):
        year = None
    if isinstance(within_pay_periods, OptionInfo):
        within_pay_periods = None
    if isinstance(category, OptionInfo):
        category = None
    if isinstance(data_dir, OptionInfo):
        data_dir = None
    if not isinstance(json_output, bool):
        json_output = False
    if category and category not in EXPIRING_CATEGORIES:
        console.print(
            f"[red]ERROR:[/red] Expiration tracking is supported only for these leave categories: {', '.join(EXPIRING_CATEGORIES)}."
        )
        raise typer.Exit(code=2)
    if within_pay_periods is not None and within_pay_periods < 0:
        console.print("[red]ERROR:[/red] --within-pay-periods must be zero or positive.")
        raise typer.Exit(code=2)
    try:
        if year is None:
            base = get_default_data_dir(data_dir) / "leave_years"
            candidates = sorted(base.glob("*.json"))
            today = date.today()
            selected = None
            for path in candidates:
                payload = load_json(path)
                if (
                    parse_iso_date(str(payload.get("leave_year_start", "")))
                    <= today
                    <= parse_iso_date(str(payload.get("leave_year_end", "")))
                ):
                    selected = int(payload.get("leave_year", path.stem))
                    break
            if selected is None:
                raise FileNotFoundError("No leave year contains today.")
            year = selected
        leave_year = load_leave_year(year, data_dir)
    except (FileNotFoundError, ValueError) as exc:
        console.print(f"[red]ERROR:[/red] {exc}")
        raise typer.Exit(code=1)

    selected_date = parse_iso_date(as_of) if as_of else date.today()
    from ..expirations import leave_year_schedule_from_dir

    schedule = leave_year_schedule_from_dir(get_default_data_dir(data_dir))
    report = expiration_report(leave_year, _config(data_dir), as_of=selected_date, schedule=schedule)
    report.pop("changed", None)
    report["warnings"].extend(getattr(leave_year, "warnings", []))
    rows = report["lots"]
    if category:
        rows = [row for row in rows if row["category"] == category]
    if within_pay_periods is not None:
        rows = [row for row in rows if row["pay_periods_remaining"] <= within_pay_periods]
    report["lots"] = rows
    report["filters"] = {"category": category, "within_pay_periods": within_pay_periods}
    if json_output:
        _print_json(report)
        return
    for warning in report["warnings"]:
        console.print(f"{warning['code']}: {warning.get('message', '')}")
    console.print(f"Expiration status as of {report['as_of']}")
    if report["earliest_expiration_date"]:
        console.print(f"Earliest expiration: {report['earliest_expiration_date']}")
    for threshold, hours in report["hours_expiring_within_pay_periods"].items():
        console.print(f"Within {threshold} pay period(s): {format_hours(hours)} hours")
    # H-8/ACCT-006: the full disposition split - payouts and the
    # availability residue of warn-only lots are never hidden.
    paid_out = report.get("paid_out_this_leave_year") or 0.0
    residue = report.get("unavailable_residue_hours") or 0.0
    if paid_out:
        console.print(f"Paid out this leave year: {format_hours(paid_out)} hours")
    if residue:
        console.print(f"Unavailable after deadline (warn-only): {format_hours(residue)} hours")
    for row in rows:
        status = row.get("status") or "active"
        console.print(
            f"{row['transaction_id']}  {row['category']}  {format_hours(row['remaining_hours'])} hours  "
            f"expires {row['expiration_date']} (PP {row.get('expiration_pay_period') or '?'} of "
            f"{row.get('expiration_pay_period_year')}; {row['pay_periods_remaining']} PP; "
            f"{format_hours(row['hours_per_pay_period_to_use'])} hours/PP)"
        )
        # H-8/ACCT-006: the disposition status/action and the first
        # ineligible day explain what happened to a settled lot.
        if status not in {"active", "warning"}:
            console.print(f"    status: {status}; first ineligible day: {row.get('expiration_effective_date')}")


@app.command("expiration-extend")
def expiration_extend(
    id: str = typer.Option(..., "--id", help="Earned transaction ID."),
    new_date: str = typer.Option(..., help="New expiration date YYYY-MM-DD."),
    reason: str = typer.Option(..., help="Reason for the extension."),
    json_output: bool = typer.Option(False, "--json", help="Emit machine-readable JSON."),
    data_dir: Path | None = typer.Option(None, help="Data directory override."),
) -> None:
    if isinstance(data_dir, OptionInfo):
        data_dir = None
    if not isinstance(json_output, bool):
        json_output = False
    try:
        extended_date = parse_iso_date(new_date)
    except ValueError as exc:
        console.print(f"[red]ERROR:[/red] {exc}")
        raise typer.Exit(code=2)
    if not reason.strip():
        console.print("[red]ERROR:[/red] --reason is required.")
        raise typer.Exit(code=2)

    base = get_default_data_dir(data_dir)
    found = None
    found_path = None
    leave_year = None
    config = _config(data_dir)
    for path in sorted((base / "leave_years").glob("*.json")):
        payload = load_json(path)
        synchronize_expirations(payload, config)
        for transaction in payload.get("transactions", []):
            if str(transaction.get("id")) == id and not transaction.get("void"):
                found, found_path, leave_year = transaction, path, payload
                break
        if found:
            break
    if not found or found_path is None or leave_year is None:
        console.print(f"[red]ERROR:[/red] Transaction not found: {id}")
        raise typer.Exit(code=1)
    rule = expiration_rules(config).get(str(found.get("category", "")), {})
    # One shared validator decides eligibility and the D15 unusual-date
    # limit; the CLI, the Android bridge and the read-side guardrails all
    # apply the same rule. No new flag: the confirmation is a prompt.
    try:
        proposal = extension_proposal(found, rule, leave_year, extended_date.isoformat())
    except ExpirationProposalError as exc:
        console.print(f"[red]ERROR:[/red] {exc}")
        raise typer.Exit(code=2)
    if proposal["unusual"] and not typer.confirm(
        f"[yellow]This looks unusual.[/yellow] {proposal['proposed_expiration_date']} is beyond the "
        f"standard travel-comp limit (latest standard date {proposal['maximum_expiration_date']}). "
        "Continue, or go back and change?",
        default=False,
        err=True,
    ):
        console.print("Nothing was saved.")
        raise typer.Exit(code=1)
    current = parse_iso_date(proposal["current_expiration_date"])
    found.setdefault("original_expiration_date", current.isoformat())
    found.setdefault("expiration_extensions", []).append(
        {
            "previous_expiration_date": current.isoformat(),
            "new_expiration_date": extended_date.isoformat(),
            "reason": reason.strip(),
            "approved_at": datetime.now().isoformat(),
        }
    )
    found["expiration_date"] = extended_date.isoformat()
    found["expiration_pay_period"] = None
    found["expiration_extension_reason"] = reason.strip()
    found["expiration_extended_at"] = datetime.now().isoformat()
    found["extension_approved_in_leave_year"] = leave_year.get("leave_year")
    synchronize_expirations(leave_year, config)
    write_json(found_path, leave_year)
    result = {
        "action": "expiration_extended",
        "transaction_id": id,
        "category": str(found.get("category", "")),
        "previous_expiration_date": current.isoformat(),
        "new_expiration_date": extended_date.isoformat(),
        "reason": reason.strip(),
    }
    if json_output:
        _print_json(result)
    else:
        console.print(f"Extended {id} from {current.isoformat()} to {extended_date.isoformat()}.")
