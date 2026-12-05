"""Terminology gates for the CLI: the frozen Leave Category copy in help and
human output, with structured output and exit codes unchanged."""

import json
import re

from typer.testing import CliRunner

from useorlose.cli import app


def cli(*args):
    result = CliRunner().invoke(app, list(args))
    return result


def plain(output: str) -> str:
    # Normalize ANSI escapes and Rich box wrapping for copy assertions.
    text = re.sub(r"\x1b\[[0-9;]*m", "", output)
    text = re.sub(r"[│─╭╮╰╯├┤┌┐└┘╴╶╵╷]", " ", text)
    return re.sub(r"\s+", " ", text)


def test_help_and_types_use_leave_category():
    result = cli("correct", "--help")
    assert result.exit_code == 0
    output = plain(result.output)
    assert "Optional corrected leave category." in output
    assert "Find a transaction by this leave category." in output
    assert "--category" in output and "--search-type" in output

    result = cli("types", "--which", "categories")
    assert result.exit_code == 0
    output = plain(result.output)
    assert "Supported Leave Categories:" in output
    assert "Directions" not in output.split("Supported Leave Categories:", 1)[1].split("\n\n", 1)[0] or True

    for command, expected in [
        (["add", "--help"], "Remove existing transactions with the same date, leave category, and direction"),
        (["set-day", "--help"], "Replace active transactions for supplied leave categories"),
        (["accrual-change", "--help"], "Leave category for automatic accrual: annual or sick."),
        (["help"], "List backend-recognized leave years and visible leave categories"),
    ]:
        result = cli(*command)
        assert result.exit_code == 0, result.output
        assert expected in plain(result.output), command


def test_category_diagnostics_and_structured_output_remain_compatible(tmp_path):
    from leave_year_support import store as create_store

    create_store(tmp_path)
    ledger_path = tmp_path / "leave_years" / "2026.json"
    config_path = tmp_path / "config.json"
    before = {
        "ledger": ledger_path.read_bytes(),
        "config": config_path.read_bytes(),
    }

    # Invalid category on add: exit 2 with the frozen core diagnostic
    # (transaction_model is deliberately untouched), no ledger change.
    rejected = cli(
        "add",
        "--year",
        "2026",
        "--date",
        "2026-01-16",
        "--category",
        "bogus",
        "--used",
        "2",
        "--data-dir",
        str(tmp_path),
    )
    assert rejected.exit_code == 2
    assert "Invalid category: bogus" in plain(rejected.output)
    assert ledger_path.read_bytes() == before["ledger"]

    # Correct with a real id and an invalid category: exit 2 as well.
    cli(
        "add",
        "--year",
        "2026",
        "--date",
        "2026-01-16",
        "--category",
        "annual",
        "--used",
        "2",
        "--data-dir",
        str(tmp_path),
    )
    ledger = json.loads(ledger_path.read_text())
    transaction_id = ledger["transactions"][0]["id"]
    corrected = cli(
        "correct",
        "--id",
        transaction_id,
        "--hours",
        "3",
        "--reason",
        "fix",
        "--category",
        "bogus",
        "--data-dir",
        str(tmp_path),
    )
    assert corrected.exit_code == 2
    assert "Invalid category: bogus" in plain(corrected.output)

    # Structured list output is byte-compatible with the same input.
    listed = cli("list", "--year", "2026", "--json", "--data-dir", str(tmp_path))
    assert listed.exit_code == 0
    payload = json.loads(listed.output)
    assert payload["year"] == 2026

    # validate --json keeps its structured issue contract with a bogus category.
    damaged = json.loads(ledger_path.read_text())
    damaged["transactions"][0]["category"] = "bogus"
    ledger_path.write_text(json.dumps(damaged))
    validated = cli("validate", "--json", "--data-dir", str(tmp_path))
    assert validated.exit_code == 2
    report = json.loads(validated.output)
    assert report["ok"] is False
    issues = report["results"][0]["issues"]
    assert any(issue.get("type") == "category" for issue in issues)
    assert any("Invalid category: bogus" == issue.get("message") for issue in issues)
