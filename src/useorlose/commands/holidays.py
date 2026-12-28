"""Generate, import, and display cached federal holidays."""

from __future__ import annotations

import json
from pathlib import Path

import typer

from ..cli_app import app, console
from ..cli_helpers import sanitize_text
from ..config import get_default_data_dir
from ..holidays import HOLIDAY_ICS_MAX_BYTES, generate_federal_holidays
from ..local_import import read_local_import
from ..locking import datastore_lock, datastore_read_lock
from ..storage import write_json
from ..storage_guard import check_write


@app.command()
def holidays(
    action: str = typer.Option(..., help="Action: generate|list|import-ics"),
    year: int = typer.Option(..., help="Year for the holiday action."),
    file: str | None = typer.Option(None, help="Path to ICS file for import-ics."),
    data_dir: Path | None = typer.Option(None, help="Data directory override."),
) -> None:
    """Manage federal holiday data: generate, list, import-ics.

    - `generate`: generate using python-holidays and write cache.
    - `list`: print cached holidays.
    - `import-ics`: import an OPM ICS file (file path required).
    """
    base = get_default_data_dir(data_dir)
    cache_dir = base / "holiday_cache"
    if action == "generate" and not cache_dir.exists():
        check_write(cache_dir)
        cache_dir.mkdir(parents=True, exist_ok=True)
    cache_file = cache_dir / f"federal_holidays_{year}.json"

    if action == "generate":
        data = generate_federal_holidays(year, base)
        write_json(cache_file, data)
        console.print(f"Generated holidays for {year} -> {cache_file}")
        return

    if action == "list":
        if not cache_file.exists():
            console.print(f"No holiday cache for {year}. Run `useorlose holidays --action generate` first.")
            raise typer.Exit(code=1)
        data = json.loads(cache_file.read_text())
        for h in data.get("holidays", []):
            console.print(f"{h.get('display_date')} {h.get('name')} ({h.get('code')})")
        return

    if action == "import-ics":
        # Bound-read and parse the ICS under a shared lock that creates
        # nothing in the store; the cache is only written after the input
        # has parsed, under the exclusive datastore lock. The lock also
        # checks the pending journals first, so a store that needs recovery
        # is refused before any input inspection.
        with datastore_read_lock(base):
            if not file:
                console.print("[red]ERROR:[/red] --file is required for import-ics")
                raise typer.Exit(code=2)
            try:
                from ..holidays import _parse_ics

                # sanitize file path
                try:
                    file_text = sanitize_text(file, field_name="file")
                except ValueError as exc:
                    console.print(f"[red]ERROR:[/red] {exc}")
                    raise typer.Exit(code=2)

                raw = read_local_import(Path(file_text), HOLIDAY_ICS_MAX_BYTES)
                parsed = _parse_ics(raw)
                # Approved addendum (planner, 2026-12-27): validate each
                # newly parsed holiday title at this command seam before
                # anything is written. #239 owns the parser/record boundary.
                for h in parsed.get("holidays", []):
                    h["name"] = sanitize_text(h["name"], field_name="Holiday title")
                # set year if possible
                for h in parsed.get("holidays", []):
                    if parsed.get("year") is None and h.get("actual_date"):
                        parsed["year"] = int(h.get("actual_date").split("-")[0])
            except RuntimeError as exc:
                console.print(f"[red]ERROR:[/red] {exc}")
                raise typer.Exit(code=2)
            except Exception as exc:
                console.print(f"[red]ERROR:[/red] Failed to import ICS: {exc}")
                raise typer.Exit(code=2)
        with datastore_lock(base):
            if not cache_dir.exists():
                check_write(cache_dir)
                cache_dir.mkdir(parents=True, exist_ok=True)
            # Publication failures keep the base's local import contract:
            # a refused or failed cache write is this command's error, not a
            # dispatcher-level guard failure.
            try:
                write_json(cache_file, parsed)
            except Exception as exc:
                console.print(f"[red]ERROR:[/red] Failed to import ICS: {exc}")
                raise typer.Exit(code=2) from None
        console.print(f"Imported ICS to cache: {cache_file}")
        return

    console.print(f"Unknown holidays action: {action}")
    raise typer.Exit(code=2)
