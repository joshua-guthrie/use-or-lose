"""Verify CLI validation applies safe canonicalization fixes to stored data."""

import json
import sys
from pathlib import Path

import pytest
from typer.testing import CliRunner

from useorlose.cli import app, validate
from useorlose.commands import data


def test_validate_applies_fixes(tmp_path: Path):
    data_dir = tmp_path / "data"
    ly_dir = data_dir / "leave_years"
    ly_dir.mkdir(parents=True)
    bad = {
        "starting_balances": {"annual": 10.0},
        "transactions": [{"date": "2026-1-11", "category": "annual", "direction": "used", "hours": 4.0}],
    }
    (ly_dir / "2026.json").write_text(json.dumps(bad), encoding="utf-8")

    with pytest.raises(SystemExit):
        # Direct command-function calls expose Typer's requested exit as the
        # ``SystemExit`` raised by its public exception boundary.
        validate(data_dir=data_dir, apply=True)

    updated = json.loads((ly_dir / "2026.json").read_text(encoding="utf-8"))
    assert updated["transactions"][0]["date"] == "2026-01-11"


def test_validate_blocks_implicit_acceptance_after_intervening_edit(tmp_path, monkeypatch):
    base = tmp_path / "custom"
    year_dir = base / "leave_years"
    year_dir.mkdir(parents=True)
    path = year_dir / "2026.json"
    path.write_text(
        json.dumps(
            {
                "starting_balances": {"annual": 10},
                "transactions": [{"date": "2026-1-11", "category": "annual", "direction": "used", "hours": 4}],
            }
        )
    )
    prompts = []
    reviewed = []
    real_validate = data.validate_leave_year

    def edit_after_review(ledger):
        issues = real_validate(ledger)
        assert issues
        # Deterministic barrier: an editor updates the file after validate has
        # read it, before the former interactive branch could accept fixes.
        monkeypatch.setattr(sys.stdin, "isatty", lambda: True)
        latest = json.loads(path.read_bytes())
        latest["transactions"][0]["hours"] = 7
        path.write_text(json.dumps(latest))
        reviewed.append(path.read_bytes())
        return issues

    def confirm(message):
        prompts.append(message)
        return True

    args = ["validate", "--data-dir", str(base)]
    runner = CliRunner()
    with monkeypatch.context() as review:
        review.setattr(data, "validate_leave_year", edit_after_review)
        review.setattr("typer.confirm", confirm)
        result = runner.invoke(app, args, input="y\n")
    assert result.exit_code == 2 and "--apply" in result.output
    assert not prompts and len(reviewed) == 1
    assert path.read_bytes() == reviewed[0]
    assert not (base / "backups").exists()

    applied = runner.invoke(app, [*args, "--apply"])
    assert applied.exit_code == 2 and "Applied fixes" in applied.output
    row = json.loads(path.read_bytes())["transactions"][0]
    assert (row["date"], row["hours"]) == ("2026-01-11", 7)
