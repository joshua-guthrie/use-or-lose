"""CLI entry points for the common carryover and reconciliation service."""

from __future__ import annotations

from pathlib import Path

import typer
from typer.models import OptionInfo

from ..cli_app import _print_json, app, console
from ..cli_helpers import get_leave_year_path, resolve_data_dir
from ..config import get_default_data_dir, load_config
from ..cross_year import (
    AccountingError,
    acknowledge_carryover,
    apply_creation,
    apply_reconciliation,
    apply_restored_lot_repair,
    carryover_chain_status,
    carryover_status_for,
    creation_plan,
    read_raw,
    reconciliation_plan,
    recover_reconciliation,
    repair_restored_lot_plan,
)
from ..report_format import format_hours
from ..storage import write_json


def report_error(exc: Exception, json_output: bool) -> None:
    code = getattr(exc, "code", str(exc).split(":", 1)[0] if ":" in str(exc) else "INVALID_LEDGER")
    if json_output:
        _print_json({"ok": False, "error": {"code": code, "message": str(exc)}})
    else:
        console.print(f"[red]ERROR:[/red] {exc}")
    raise typer.Exit(8)


def create_from_previous(
    from_year: int,
    to_year: int,
    base: Path,
    *,
    preview: bool = False,
    json_output: bool = False,
    start: str | None = None,
    pay_periods: int | None = None,
    expected: str | None = None,
) -> None:
    try:
        target, summary = creation_plan(base, from_year, to_year, start=start, pay_periods=pay_periods)
        result = {**summary, "action": "preview"}
        if not preview:
            result = apply_creation(base, target, summary, expected)
    except (ValueError, OSError, TypeError, KeyError) as exc:
        report_error(exc, json_output)
    if json_output:
        _print_json(result)
    else:
        console.print(f"Carryover {from_year} to {to_year}: {result['action']}")
        console.print(
            f"  {result['leave_year_start']} through {result['leave_year_end']} ({result['pay_period_count']} periods)"
        )
        for category, amount in result["opening_balances"].items():
            console.print(f"  {category}: {format_hours(amount)}")
        for adjustment in result["adjustments"]:
            console.print(
                f"  Reduction: {adjustment['category']} {format_hours(adjustment['hours'])} ({adjustment['reason']})"
            )
        for warning in result["warnings"]:
            console.print(f"  {warning['code']}: {warning.get('message', '')}")
        console.print(f"Preview fingerprint: {result['preview_fingerprint']}")


@app.command()
def rollover(
    from_year: int = typer.Option(..., help="Explicit immediately previous leave year."),
    to_year: int = typer.Option(..., help="New destination leave year (create only)."),
    preview: bool = typer.Option(False, help="Read-only carryover preview."),
    json_output: bool = typer.Option(False, "--json", help="Emit machine-readable JSON."),
    data_dir: Path | None = typer.Option(None, help="Data directory override."),
    pay_periods: int | None = typer.Option(None, help="Explicit agency schedule: 26 or 27 periods."),
    expected_fingerprint: str | None = typer.Option(None, help="Require the fingerprint returned by preview."),
) -> None:
    """Create from the prior year using the same service as init --from-year."""
    create_from_previous(
        from_year,
        to_year,
        get_default_data_dir(None if isinstance(data_dir, OptionInfo) else data_dir),
        preview=preview is True,
        json_output=json_output is True,
        pay_periods=None if isinstance(pay_periods, OptionInfo) else pay_periods,
        expected=None if isinstance(expected_fingerprint, OptionInfo) else expected_fingerprint,
    )


@app.command("carryover-status")
def carryover_status(
    year: int | None = typer.Option(None, help="One linked year to inspect; omit to walk every linked year."),
    acknowledge: bool = typer.Option(False, help="Record the current source fingerprint as reviewed and declined."),
    json_output: bool = typer.Option(False, "--json", help="Emit machine-readable JSON."),
    data_dir: Path | None = typer.Option(None, help="Data directory override."),
) -> None:
    """Read-only staleness for carryover-linked years (spec 02.02).

    Compares each linked year's stored creation fingerprint against the
    freshly computed source fingerprint. ``--acknowledge`` records the
    current fingerprint on the listed stale years (a reviewed decline) so
    the warning stays silent until the source changes again.
    """
    if not isinstance(json_output, bool):
        json_output = False
    if not isinstance(acknowledge, bool):
        acknowledge = False
    try:
        base = resolve_data_dir(data_dir)
        config = load_config(base) if (base / "config.json").exists() else {}
        files = {}
        for name in sorted(p.name for p in (base / "leave_years").glob("*.json")):
            files[f"leave_years/{name}"] = read_raw(base, int(name.removesuffix(".json")))
        if year is not None:
            target = files.get(f"leave_years/{year}.json")
            if target is None:
                raise AccountingError("MISSING_SOURCE_YEAR", f"Leave year {year} is missing from {base}")
            source_year = target.get("initialization", {}).get("source_leave_year")
            source = files.get(f"leave_years/{source_year}.json") if isinstance(source_year, int) else None
            rows = (
                [carryover_status_for(target, source, config)]
                if target.get("initialization", {}).get("mode") == "carryover"
                else []
            )
        else:
            rows = carryover_chain_status(files, config)
    except (FileNotFoundError, AccountingError, ValueError) as exc:
        report_error(exc, json_output)
        raise typer.Exit(code=1 if isinstance(exc, FileNotFoundError) else 2)

    if acknowledge:
        written = []
        for row in rows:
            if row["state"] != "stale":
                continue
            target = files[f"leave_years/{row['year']}.json"]
            updated = acknowledge_carryover(target, row["current_source_fingerprint"])
            write_json(get_leave_year_path(row["year"], base), updated)
            written.append(row["year"])
        if written:
            console.print(f"[green]Acknowledged[/green] the current source for {', '.join(map(str, written))}")
            for row in rows:
                if row["year"] in written:
                    row["state"] = "acknowledged"
                    row["acknowledged_source_fingerprint"] = row["current_source_fingerprint"]

    stale = [row for row in rows if row["state"] == "stale"]
    broken = [row for row in rows if row["state"] == "broken"]
    if json_output:
        _print_json({"ok": True, "stale": stale, "broken": broken, "rows": rows})
        return
    if not rows:
        console.print("No carryover-linked years found.")
    for row in rows:
        if row["state"] == "in_sync":
            console.print(f"{row['year']}: in sync with {row.get('source_year')}")
        elif row["state"] == "acknowledged":
            console.print(f"{row['year']}: acknowledged (source changed since creation; decline recorded)")
        elif row["state"] == "stale":
            console.print(f"{row['year']}: STALE — the {row.get('source_year')} source changed after creation")
            for category, hours in (row.get("recomputed_opening_balances") or {}).items():
                console.print(f"  recomputed {category} starting balance: {hours} h")
        elif row["state"] == "broken":
            console.print(f"{row['year']}: broken ({row.get('reason')})")
        elif row["state"] == "not_linked":
            console.print(f"{row['year']}: not linked (set up with its own starting balances)")


@app.command("carryover-reconcile")
def carryover_reconcile(
    year: int | None = typer.Option(None, help="First linked year to reconcile; not needed with --recover."),
    preview: bool = typer.Option(False, help="Preview all changes without writing."),
    expected_fingerprint: str | None = typer.Option(None, help="Fingerprint from the reviewed preview."),
    repair_openings: bool = typer.Option(
        False, help="Explicitly remove legacy mirrored opening rows without changing metadata."
    ),
    recover: bool = typer.Option(False, help="Restore originals from an interrupted reconciliation journal."),
    json_output: bool = typer.Option(False, "--json"),
    data_dir: Path | None = typer.Option(None),
    repair_restored_lot: str | None = typer.Option(
        None,
        help="Repair one app-computed restored-lot deadline (with --year and --confirm-app-computed).",
    ),
    confirm_app_computed: bool = typer.Option(
        False,
        help="Attest from payroll evidence that the stored deadline was computed by the app, not HR.",
    ),
) -> None:
    """Explicitly refresh generated carryovers, preserving genuine activity.

    Backups and a recoverable journal protect multi-year apply. --recover rolls
    an interrupted operation back; preview and ordinary reads never repair files.

    A restored-lot repair is a separate, single-lot action: select the lot with
    --repair-restored-lot and its source year with --year, attest with
    --confirm-app-computed, review with --preview, then apply with the same
    selection plus --expected-fingerprint from that preview.
    """
    base = get_default_data_dir(data_dir)
    repair_lot = None if isinstance(repair_restored_lot, OptionInfo) else repair_restored_lot
    attested = confirm_app_computed is True
    try:
        if repair_lot is not None or attested:
            if repair_lot is None or not attested:
                raise AccountingError(
                    "INVALID_OPTIONS", "--repair-restored-lot and --confirm-app-computed must be used together"
                )
            if recover:
                raise AccountingError("INVALID_OPTIONS", "--repair-restored-lot cannot be combined with --recover")
            if repair_openings:
                raise AccountingError(
                    "INVALID_OPTIONS", "--repair-restored-lot cannot be combined with --repair-openings"
                )
            if year is None:
                raise AccountingError("INVALID_OPTIONS", "--year is required with --repair-restored-lot")
            if bool(preview) == bool(expected_fingerprint is not None):
                raise AccountingError(
                    "INVALID_OPTIONS",
                    "Use --preview first, then apply separately with --expected-fingerprint from that preview",
                )
            changes, result = repair_restored_lot_plan(base, year, repair_lot, attest_app_computed=True)
            if not preview:
                result = apply_restored_lot_repair(base, changes, result, expected_fingerprint)
        elif recover:
            if preview:
                raise AccountingError("INVALID_OPTIONS", "--recover cannot be combined with --preview")
            result = recover_reconciliation(base)
        else:
            if year is None:
                raise AccountingError("INVALID_OPTIONS", "--year is required unless recovering")
            changes, result = reconciliation_plan(base, year, repair_openings=repair_openings)
            if not preview:
                result = apply_reconciliation(base, changes, result, expected_fingerprint)
    except (ValueError, OSError, TypeError, KeyError) as exc:
        report_error(exc, json_output)
    if json_output:
        _print_json(result)
    elif repair_lot is not None:
        _print_repair_result(result)
    else:
        console.print(result)


def _print_repair_result(result: dict) -> None:
    repair = result["repair_restored_lot"]
    console.print(f"[bold]Restored-lot repair[/bold] — {result['action']}")
    console.print(
        f"  Lot {repair['transaction_id']} (leave year {repair['source_leave_year']}), "
        f"restoration date {repair['anchor_date']}, anniversary {repair['anniversary_date']}"
    )
    boundary = "a verified stored year" if repair["deadline_boundary_verified"] else "the continued biweekly schedule"
    console.print(f"  Containing leave year {repair['containing_leave_year']} ({boundary})")
    console.print(
        f"  Deadline: {repair['current_deadline']} -> {repair['proposed_deadline']} "
        f"(first ineligible day {repair['first_ineligible_day']})"
    )
    for row in result["files"]:
        marker = "changed" if row["changed"] else "unchanged"
        console.print(f"  {row['path']}: {marker}")
        for lot in row["lots"]:
            action = "update" if lot["updated"] else "keep"
            console.print(
                f"    {lot['role']} lot {lot['lot_id']} ({format_hours(lot['hours'])} h): "
                f"{lot['current_deadline']} -> {lot['proposed_deadline']} ({action})"
            )
        for removed in row["removed_derived_transaction_ids"]:
            console.print(f"    remove derived disposal {removed}")
        for added in row["added_derived_transaction_ids"]:
            console.print(f"    add derived disposal {added}")
    for warning in result["warnings"]:
        console.print(f"  {warning['code']}: {warning.get('message', '')}")
    console.print(f"Preview fingerprint: {result['preview_fingerprint']}")
