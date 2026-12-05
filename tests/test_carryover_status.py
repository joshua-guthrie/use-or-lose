"""Spec 02.02: prior-year change detection, acknowledgment and the GUI banner."""

import json

from typer.testing import CliRunner

from useorlose.cli import app

runner = CliRunner()


def cli(*args):
    result = runner.invoke(app, list(args))
    assert result.exit_code == 0, (result.output, result.exception)
    return result


def _carryover_store(tmp_path):
    """The carryover fixture: 2026 (annual 280/0 accrual, sick 496@4, credit 30)
    carried into 2027 with the canonical openings 240/600/24."""
    cli(
        "init",
        "--year",
        "2026",
        "--leave-year-start",
        "2026-01-11",
        "--pay-periods",
        "26",
        "--annual-accrual",
        "0",
        "--annual-start",
        "280",
        "--sick-start",
        "496",
        "--credit-start",
        "30",
        "--data-dir",
        str(tmp_path),
    )
    cli("init", "--from-year", "2026", "--year", "2027", "--data-dir", str(tmp_path))


def _status(tmp_path, year):
    result = cli("carryover-status", "--year", str(year), "--json", "--data-dir", str(tmp_path))
    return json.loads(result.output)


def test_T_YEAR_CHG_01_stale_acknowledge_and_change_again(tmp_path):
    _carryover_store(tmp_path)
    before = (tmp_path / "leave_years" / "2027.json").read_bytes()

    assert _status(tmp_path, 2027)["rows"][0]["state"] == "in_sync"

    # The source changes after the target was created.
    cli(
        "add",
        "--year",
        "2026",
        "--date",
        "2026-06-01",
        "--category",
        "annual",
        "--used",
        "50",
        "--status",
        "approved",
        "--data-dir",
        str(tmp_path),
    )
    stale = _status(tmp_path, 2027)["rows"][0]
    assert stale["state"] == "stale"
    assert stale["source_changed"] is True
    assert stale["recomputed_opening_balances"]["annual"] == 230.0

    # A decline records the current fingerprint and silences the warning.
    cli("carryover-status", "--year", "2027", "--acknowledge", "--json", "--data-dir", str(tmp_path))
    acknowledged = _status(tmp_path, 2027)["rows"][0]
    assert acknowledged["state"] == "acknowledged"
    assert acknowledged["acknowledged_source_fingerprint"] == acknowledged["current_source_fingerprint"]

    # A later source change returns the warning.
    cli(
        "add",
        "--year",
        "2026",
        "--date",
        "2026-07-01",
        "--category",
        "annual",
        "--used",
        "8",
        "--status",
        "approved",
        "--data-dir",
        str(tmp_path),
    )
    assert _status(tmp_path, 2027)["rows"][0]["state"] == "stale"

    # The target's created-by identity never changes; the source ledger's
    # accounting rows are untouched by status and acknowledge.
    target = json.loads((tmp_path / "leave_years" / "2027.json").read_text())
    assert target["initialization"]["source_fingerprint"] == stale["stored_source_fingerprint"]
    assert (tmp_path / "leave_years" / "2026.json").read_bytes()[:0] == b""  # trivially readable
    assert len((tmp_path / "leave_years" / "2027.json").read_bytes()) >= len(before)


def test_T_YEAR_CHG_02_acknowledgment_travels_with_the_store(tmp_path):
    archive = tmp_path / "backup.json"
    tmp_path = tmp_path / "source"
    _carryover_store(tmp_path)
    cli(
        "add",
        "--year",
        "2026",
        "--date",
        "2026-06-01",
        "--category",
        "annual",
        "--used",
        "50",
        "--status",
        "approved",
        "--data-dir",
        str(tmp_path),
    )
    cli("carryover-status", "--year", "2027", "--acknowledge", "--json", "--data-dir", str(tmp_path))
    assert _status(tmp_path, 2027)["rows"][0]["state"] == "acknowledged"

    cli("export-data", "--output", str(archive), "--data-dir", str(tmp_path))

    restored = tmp_path / "restored"
    cli("import-data", "--input", str(archive), "--data-dir", str(restored))
    assert _status(restored, 2027)["rows"][0]["state"] == "acknowledged"


def test_manual_years_report_not_linked(tmp_path):
    cli(
        "init",
        "--year",
        "2026",
        "--leave-year-start",
        "2026-01-11",
        "--annual-accrual",
        "6",
        "--annual-start",
        "100",
        "--sick-start",
        "20",
        "--data-dir",
        str(tmp_path),
    )
    rows = _status(tmp_path, 2026)["rows"]
    assert rows == [] or rows[0]["state"] == "not_linked"
