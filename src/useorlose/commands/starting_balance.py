"""Maintain one authoritative starting balance for each leave category."""

from __future__ import annotations

from pathlib import Path

import typer

from ..cli_app import console, starting_balance_app
from ..cli_helpers import get_leave_year_path, load_leave_year, sanitize_text
from ..editing import correct_starting_balance
from ..ledger import TRANSACTION_CATEGORIES
from ..report_format import format_hours
from ..storage import write_json


@starting_balance_app.command("set")
def starting_balance_set(
    year: int = typer.Option(..., help="Leave year."),
    category: str = typer.Option(..., help="Leave category to update."),
    hours: float = typer.Option(..., help="New starting balance hours."),
    reason: str = typer.Option(..., help="Reason for the starting-balance correction."),
    data_dir: Path | None = typer.Option(None, help="Data directory override."),
) -> None:
    """Set one starting balance, retaining only the final value."""
    if category in {"ppl", "fmla"} and hours != 0:
        raise ValueError(
            "PPL/FMLA have no undated starting credit; record a dated PPL earned entitlement or FMLA usage"
        )
    if category not in TRANSACTION_CATEGORIES:
        console.print(
            f"[red]ERROR:[/red] Invalid leave category: {category}. Valid leave categories: {', '.join(TRANSACTION_CATEGORIES)}."
        )
        raise typer.Exit(code=2)
    if hours < 0:
        console.print("[red]ERROR:[/red] --hours must be zero or positive.")
        raise typer.Exit(code=2)

    reason_text = sanitize_text(reason, field_name="reason")
    if not reason_text:
        console.print("[red]ERROR:[/red] --reason is required.")
        raise typer.Exit(code=2)

    try:
        leave_year = load_leave_year(year, data_dir)
    except FileNotFoundError as exc:
        console.print(f"[red]ERROR:[/red] {exc}")
        raise typer.Exit(code=1)

    outcome = correct_starting_balance(
        leave_year,
        category=category,
        hours=float(hours),
        reason=reason_text,
    )
    old_hours = outcome["old_hours"]
    new_hours = outcome["new_hours"]
    carryover_updated = outcome["carryover_updated"]

    try:
        write_json(get_leave_year_path(year, data_dir), leave_year)
    except Exception as exc:
        console.print(f"[red]ERROR:[/red] Failed to write leave year: {exc}")
        raise typer.Exit(code=4)

    console.print(f"Set {category} starting balance for {year}: {format_hours(old_hours)} -> {format_hours(new_hours)}")
    if carryover_updated:
        console.print(f"Updated {category} carryover_from_previous_year to {format_hours(new_hours)}")
