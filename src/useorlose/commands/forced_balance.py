"""Set an exact balance by recording an auditable difference transaction."""

from __future__ import annotations

from pathlib import Path

import typer
from typer.models import OptionInfo

from ..cli_app import _print_json, app, console
from ..cli_helpers import get_leave_year_path, parse_iso_date, resolve_leave_year_for_date, sanitize_text
from ..editing import force_balance_entry
from ..ledger import TRANSACTION_CATEGORIES
from ..report_format import format_hours, format_hours_signed
from ..storage import write_json


@app.command("force-balance")
def force_balance(
    date: str = typer.Option(..., help="Effective date YYYY-MM-DD or today."),
    category: str = typer.Option(..., help="Leave category whose balance will be forced."),
    hours: float = typer.Option(..., help="Required balance as of the effective date."),
    comment: str = typer.Option(..., help="Required explanation for the adjustment."),
    json_output: bool = typer.Option(False, "--json", help="Emit machine-readable JSON."),
    data_dir: Path | None = typer.Option(None, help="Data directory override."),
) -> None:
    if isinstance(data_dir, OptionInfo):
        data_dir = None
    if not isinstance(json_output, bool):
        json_output = False
    try:
        effective_date = parse_iso_date(date).isoformat()
        if category not in TRANSACTION_CATEGORIES:
            raise ValueError(f"Invalid leave category: {category}.")
        if category in {"ppl", "fmla"}:
            raise ValueError("PPL/FMLA balances cannot be forced; correct the original dated entitlement or usage.")
        if hours < 0:
            raise ValueError("Forced balance must be zero or positive.")
        comment = sanitize_text(comment, field_name="comment")
        if not comment:
            raise ValueError("A comment is required for a forced balance.")
        year, leave_year = resolve_leave_year_for_date(effective_date, data_dir)
    except FileNotFoundError as exc:
        console.print(f"[red]ERROR:[/red] {exc}")
        raise typer.Exit(code=1)
    except ValueError as exc:
        console.print(f"[red]ERROR:[/red] {exc}")
        raise typer.Exit(code=2)

    outcome = force_balance_entry(
        leave_year,
        date=effective_date,
        category=category,
        hours=float(hours),
        comment=comment,
    )
    replaced_ids = outcome["replaced_transaction_ids"]
    previous_balance = outcome["previous_balance"]
    adjustment = outcome["adjustment"]
    transaction = (
        next(tx for tx in leave_year["transactions"] if tx.get("id") == outcome["transaction_id"])
        if outcome["transaction_id"]
        else None
    )

    write_json(get_leave_year_path(year, data_dir), leave_year)
    result = {
        "action": "balance_forced",
        "year": year,
        "date": effective_date,
        "category": category,
        "previous_balance": previous_balance,
        "forced_balance": float(hours),
        "adjustment": adjustment,
        "transaction_id": transaction["id"] if transaction else None,
        "replaced_transaction_ids": replaced_ids,
        "comment": comment,
    }
    if json_output:
        _print_json(result)
        return
    console.print(
        f"Forced {category} balance to {format_hours(hours)} as of {effective_date} "
        f"(adjustment {format_hours_signed(adjustment)})."
    )
