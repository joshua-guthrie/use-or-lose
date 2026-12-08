"""The additive `use-or-lose calendar-pdf` command (Row 8, 8A2)."""

from __future__ import annotations

from datetime import date as _date
from pathlib import Path

import typer
from typer.models import OptionInfo

from ..cli_app import app, console
from ..cli_helpers import parse_iso_date
from ..config import get_default_data_dir
from ..exporting import export_file
from ..storage import load_json


def _load_store_files(data_dir: Path) -> dict:
    base = get_default_data_dir(data_dir)
    files: dict = {}
    for path in sorted(base.rglob("*")):
        if not path.is_file():
            continue
        relative = path.relative_to(base).as_posix()
        if relative == "config.json" or relative.startswith("leave_years/") or relative.startswith("holiday_cache/"):
            files[relative] = load_json(path)
    return files


@app.command(name="calendar-pdf")
def calendar_pdf(
    year: int = typer.Option(..., "--year", help="Leave year."),
    month: int = typer.Option(..., "--month", help="Calendar month number, 1-12."),
    output_file: str | None = typer.Option(None, "--outputFile", help="Output PDF file path."),
    data_dir: Path | None = typer.Option(None, "--data-dir", help="Data directory override."),
    first_weekday: int = typer.Option(6, "--first-weekday", help="First weekday of the grid, 0=Monday..6=Sunday."),
    today: str | None = typer.Option(None, "--today", help="Explicit cutoff date YYYY-MM-DD."),
) -> None:
    if isinstance(year, OptionInfo):
        year = 0
    if isinstance(month, OptionInfo):
        month = 0
    if isinstance(output_file, OptionInfo):
        output_file = None
    if isinstance(data_dir, OptionInfo):
        data_dir = None
    if isinstance(first_weekday, OptionInfo):
        first_weekday = 6
    if isinstance(today, OptionInfo):
        today = None

    if not isinstance(year, int) or year <= 0:
        console.print("[red]ERROR:[/red] --year must be a positive leave year.")
        raise typer.Exit(code=2)
    if not isinstance(month, int) or not 1 <= month <= 12:
        console.print("[red]ERROR:[/red] --month must be between 1 and 12.")
        raise typer.Exit(code=2)
    if not isinstance(first_weekday, int) or not 0 <= first_weekday <= 6:
        console.print("[red]ERROR:[/red] --first-weekday must be between 0 and 6.")
        raise typer.Exit(code=2)

    local_date = parse_iso_date(today).isoformat() if today else _date.today().isoformat()
    output = Path(output_file).expanduser() if output_file else Path(f"use-or-lose-{year}-{month:02d}.pdf")

    from ..render import render_calendar_pdf

    try:
        files = _load_store_files(data_dir)
        data = render_calendar_pdf(files, year, month, local_date=local_date, first_weekday=first_weekday)
    except FileNotFoundError as exc:
        console.print(f"[red]ERROR:[/red] {exc}")
        raise typer.Exit(code=1)
    except ValueError as exc:
        console.print(f"[red]ERROR:[/red] {exc}")
        raise typer.Exit(code=2)

    try:
        with export_file(output, data_dir, overwrite=True) as destination:
            destination.write_bytes(data)
    except (OSError, ValueError) as exc:
        console.print(f"[red]ERROR:[/red] {exc}")
        raise typer.Exit(code=1)

    console.print(f"Created {output.resolve()}")
