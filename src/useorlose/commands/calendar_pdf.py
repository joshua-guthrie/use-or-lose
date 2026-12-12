"""The deprecated `use-or-lose calendar-pdf` command (Row 8, 8A2).

Kept for backward compatibility: it renders the same US Letter landscape
calendar PDF as `use-or-lose calendar --format pdf`, which superseded it in
issue #16. The flag surface is preserved exactly (`--year`, `--month`,
`--outputFile`, `--data-dir`, `--first-weekday`, `--today`); only the
default file name follows the dated `[YYYY-MM-DD] Use or Lose Monthly Leave
Calendar.pdf` standard.
"""

from __future__ import annotations

from pathlib import Path

import typer
from typer.models import OptionInfo

from ..cli_app import app
from .calendar import run_calendar


@app.command(name="calendar-pdf")
def calendar_pdf(
    year: int = typer.Option(..., "--year", help="Leave year."),
    month: int = typer.Option(..., "--month", help="Calendar month number, 1-12."),
    output_file: str | None = typer.Option(None, "--outputFile", help="Output PDF file path."),
    data_dir: Path | None = typer.Option(None, "--data-dir", help="Data directory override."),
    first_weekday: int = typer.Option(6, "--first-weekday", help="First weekday of the grid, 0=Monday..6=Sunday."),
    today: str | None = typer.Option(None, "--today", help="Explicit cutoff date YYYY-MM-DD."),
) -> None:
    """Deprecated alias: render the calendar PDF (use `calendar --format pdf`)."""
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

    run_calendar(
        year,
        month,
        format="pdf",
        output=output_file,
        data_dir=data_dir,
        first_weekday=first_weekday,
        today=today,
        deprecated_alias=True,
    )
