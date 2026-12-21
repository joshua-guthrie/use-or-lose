"""The `use-or-lose calendar` command: one month as PNG (default) or PDF (issue #16).

The default artifact is the shared calendar PNG (the month report picture);
``--format pdf`` writes the printable US Letter page with the standard dated
name ``[YYYY-MM-DD] Use or Lose Monthly Leave Calendar.pdf``. The legacy
``calendar-pdf`` command delegates here with ``--format pdf``.
"""

from __future__ import annotations

from datetime import date as _date
from pathlib import Path

import typer
from typer.models import OptionInfo

from ..cli_app import app, console
from ..cli_helpers import parse_iso_date
from ..config import get_default_data_dir
from ..exporting import export_file
from ..render.calendar import calendar_pdf_file_name


def _validate(year: object, month: object, first_weekday: object, format: object) -> None:
    if not isinstance(year, int) or year <= 0:
        console.print("[red]ERROR:[/red] --year must be a positive leave year.")
        raise typer.Exit(code=2)
    if not isinstance(month, int) or not 1 <= month <= 12:
        console.print("[red]ERROR:[/red] --month must be between 1 and 12.")
        raise typer.Exit(code=2)
    if not isinstance(first_weekday, int) or not 0 <= first_weekday <= 6:
        console.print("[red]ERROR:[/red] --first-weekday must be between 0 and 6.")
        raise typer.Exit(code=2)
    if format not in ("png", "pdf"):
        console.print("[red]ERROR:[/red] --format must be 'png' or 'pdf'.")
        raise typer.Exit(code=2)


def run_calendar(
    year: int,
    month: int,
    *,
    format: str,
    output: str | None,
    data_dir: Path | None,
    first_weekday: int,
    today: str | None,
    deprecated_alias: bool = False,
) -> None:
    """Render one calendar month and write it (shared by both commands)."""
    _validate(year, month, first_weekday, format)
    if deprecated_alias:
        console.print(
            "[yellow]Note:[/yellow] `calendar-pdf` is deprecated; use `use-or-lose calendar --format pdf` instead."
        )

    local_date = parse_iso_date(today).isoformat() if today else _date.today().isoformat()
    if output:
        output_path = Path(output).expanduser()
    elif format == "pdf":
        output_path = Path(calendar_pdf_file_name(local_date))
    else:
        output_path = Path(f"use-or-lose-{year}-{month:02d}.png")

    from ..cross_year import AccountingError
    from ..locking import _calendar_selection
    from ..render import render_calendar
    from ..snapshot_reader import read_desktop_snapshot

    dispatch = _calendar_selection.get()
    if dispatch is None:
        # Direct callers outside the locked dispatch read the explicit path.
        selected_base = get_default_data_dir(data_dir)
        selection = None
        publish_base = data_dir
    else:
        selected_base, selection = dispatch
        publish_base = selected_base

    try:
        files = read_desktop_snapshot(selected_base, selection=selection)
        data = render_calendar(
            files,
            year,
            month,
            local_date=local_date,
            first_weekday=first_weekday,
            format=format,
        )
    except AccountingError:
        # Session and pending-recovery refusals keep the dispatcher's exit 8.
        raise
    except FileNotFoundError as exc:
        console.print(f"[red]ERROR:[/red] {exc}")
        raise typer.Exit(code=1)
    except ValueError as exc:
        console.print(f"[red]ERROR:[/red] {exc}")
        raise typer.Exit(code=2)

    try:
        with export_file(output_path, publish_base, overwrite=True) as destination:
            destination.write_bytes(data)
    except (OSError, ValueError) as exc:
        console.print(f"[red]ERROR:[/red] {exc}")
        raise typer.Exit(code=1)

    console.print(f"Created {output_path.resolve()}")


@app.command(name="calendar")
def calendar(
    year: int = typer.Option(..., "--year", help="Leave year."),
    month: int = typer.Option(..., "--month", help="Calendar month number, 1-12."),
    format: str = typer.Option("png", "--format", help="Output format: 'png' (default) or 'pdf'."),
    output: str | None = typer.Option(None, "--output", help="Output file path."),
    data_dir: Path | None = typer.Option(None, "--data-dir", help="Data directory override."),
    first_weekday: int = typer.Option(6, "--first-weekday", help="First weekday of the grid, 0=Monday..6=Sunday."),
    today: str | None = typer.Option(None, "--today", help="Explicit cutoff date YYYY-MM-DD."),
) -> None:
    """Save one calendar month as a picture (PNG by default) or a PDF."""
    if isinstance(year, OptionInfo):
        year = 0
    if isinstance(month, OptionInfo):
        month = 0
    if isinstance(format, OptionInfo):
        format = "png"
    if isinstance(output, OptionInfo):
        output = None
    if isinstance(data_dir, OptionInfo):
        data_dir = None
    if isinstance(first_weekday, OptionInfo):
        first_weekday = 6
    if isinstance(today, OptionInfo):
        today = None

    run_calendar(
        year,
        month,
        format=format,
        output=output,
        data_dir=data_dir,
        first_weekday=first_weekday,
        today=today,
    )
