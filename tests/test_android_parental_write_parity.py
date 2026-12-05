"""6A parity: the CLI save path and the Android editing bridge produce the
same accept/reject/confirm decisions and the same accepted ledger bytes on
identical inputs with one fixed clock (A1/A3/A5 host shape). No device or
backup path is exercised here; the bridge runs in-process via runpy.
"""

import json
from copy import deepcopy
from datetime import date, datetime, timedelta, timezone

import pytest

from android_bridge_support import (
    DAY,
    ROOT,
    ZONE,
    bridge_call,
    cli,
    freeze_write_clock,
    put_files,
)
from useorlose.cross_year import read_explicit_ancestors, read_snapshot_year
from useorlose.editing import append_entry
from useorlose.parental import check_parental_write
from useorlose.storage import dump_store_json

FIXTURE = ROOT / "android/qa/fixtures/calendar-2026"
LEDGER = "leave_years/2026.json"


def _files():
    return {
        "config.json": (FIXTURE / "config.json").read_text(encoding="utf-8"),
        LEDGER: (FIXTURE / "leave_years/2026.json").read_text(encoding="utf-8"),
    }


def _frozen_clock(monkeypatch):
    """One frozen local clock for the CLI modules and the in-process bridge."""
    freeze_write_clock(monkeypatch, day=DAY)
    local = datetime.fromisoformat(f"{DAY}T12:00:00").replace(tzinfo=timezone(timedelta(hours=-5), ZONE))

    class FrozenDateTime(datetime):
        @classmethod
        def now(cls, tz=None):
            return local.replace(tzinfo=None) if tz is None else local.astimezone(tz)

    monkeypatch.setattr("datetime.datetime", FrozenDateTime)
    return local


def _grant_use_pair(bridge_dir, files, *, today: date):
    """The A1 prefix on one path: Jun 1 grant and Jul 1 PPL use, reviewed."""
    original, linked, config = _context(files)

    def accepted(current, day, category, direction, hours):
        proposed = deepcopy(current)
        append_entry(
            proposed,
            date=day,
            category=category,
            direction=direction,
            hours=hours,
            comment="parity",
            status="approved",
            source="manual",
            write_timestamp="2026-01-16T12:00:00",
        )
        decision = check_parental_write(current, proposed, config=config, linked_years=linked, today=today)
        assert decision.ledger is not None, decision.hard_blocks
        return decision.ledger

    ledger = accepted(original, "2026-06-01", "ppl", "earned", 480)
    ledger = accepted(ledger, "2026-07-01", "ppl", "used", 8)
    return ledger


def _context(files):
    original = read_snapshot_year(files, 2026)
    linked = read_explicit_ancestors(original, lambda year: read_snapshot_year(files, year))
    config = json.loads(files["config.json"])
    return original, linked, config


def _bridge_files(files):
    return files


def _cli_json(result):
    return json.loads(result.output)


def _cli_ledger_text(cli_dir):
    return (cli_dir / LEDGER).read_text(encoding="utf-8")


@pytest.fixture()
def fixture(tmp_path):
    """Two identical disposable fixture copies plus the shared frozen clock."""
    source = _files()
    cli_dir = tmp_path / "cli"
    bridge_dir = tmp_path / "bridge"
    for base in (cli_dir, bridge_dir):
        put_files(base, source)
    return cli_dir, bridge_dir


def _bridge_add(files, day, category, direction, hours, *, status="planned", comment="parity", review=None):
    body = {
        "year": 2026,
        "date": day,
        "category": category,
        "direction": direction,
        "hours": hours,
        "comment": comment,
        "status": status,
        "files": files,
    }
    if review is not None:
        body["review_id"], body["write_timestamp"] = review
    return bridge_call("editing", "add_entry", **body)


def test_cli_and_bridge_add_decisions(tmp_path, fixture, monkeypatch):
    _frozen_clock(monkeypatch)
    cli_dir, bridge_dir = fixture
    bridge_files = _files()

    def both_adds(day, category, direction, hours, *, status="planned"):
        cli(
            cli_dir,
            "add",
            "--json",
            "--year",
            "2026",
            "--date",
            day,
            "--category",
            category,
            f"--{direction}",
            str(hours),
            "--status",
            status,
            "--description",
            "parity",
        )
        bridge_result = _bridge_add(bridge_files, day, category, direction, hours, status=status)
        assert bridge_result["ok"], bridge_result
        cli_ledger = _cli_ledger_text(cli_dir)
        bridge_ledger = bridge_result["result"]["files"][LEDGER]
        assert cli_ledger == bridge_ledger, "accepted ledger bytes differ between CLI and bridge"
        bridge_files[LEDGER] = bridge_ledger

    both_adds("2026-06-01", "ppl", "earned", 480, status="approved")
    both_adds("2026-07-01", "ppl", "used", 8, status="approved")

    # The manual FMLA add asks through both paths with the same question.
    cli_preview = _cli_json(
        cli(
            cli_dir,
            "add",
            "--json",
            "--year",
            "2026",
            "--date",
            "2026-07-01",
            "--category",
            "fmla",
            "--used",
            "4",
            "--description",
            "parity",
            "--preview",
        )
    )
    assert [q["code"] for q in cli_preview["questions"]] == ["POSSIBLE_DUPLICATE_FMLA"]
    bridge_preview = _bridge_add(bridge_files, "2026-07-01", "fmla", "used", 4)
    assert bridge_preview["ok"], bridge_preview
    assert bridge_preview["result"]["files"] == {}
    assert [q["code"] for q in bridge_preview["result"]["preview"]["questions"]] == ["POSSIBLE_DUPLICATE_FMLA"]

    # Confirming through both paths writes byte-identical ledgers.
    cli(
        cli_dir,
        "add",
        "--json",
        "--year",
        "2026",
        "--date",
        "2026-07-01",
        "--category",
        "fmla",
        "--used",
        "4",
        "--description",
        "parity",
        "--acknowledge-fmla-overlap",
        "--expected-review-id",
        cli_preview["review_id"],
        "--write-timestamp",
        cli_preview["write_timestamp"],
    )
    bridge_apply = _bridge_add(
        bridge_files,
        "2026-07-01",
        "fmla",
        "used",
        4,
        review=(
            bridge_preview["result"]["preview"]["review_id"],
            bridge_preview["result"]["preview"]["write_timestamp"],
        ),
    )
    assert bridge_apply["ok"], bridge_apply
    assert bridge_apply["result"]["preview"]["questions"] == []
    cli_ledger = _cli_ledger_text(cli_dir)
    bridge_ledger = bridge_apply["result"]["files"][LEDGER]
    assert cli_ledger == bridge_ledger, "confirmed ledger bytes differ between CLI and bridge"
    fmla_row = next(row for row in json.loads(bridge_ledger)["transactions"] if row.get("category") == "fmla")
    assert fmla_row.get("fmla_overlap_acknowledged") is True


def test_cli_and_bridge_replace_decisions(tmp_path, fixture, monkeypatch):
    _frozen_clock(monkeypatch)
    cli_dir, bridge_dir = fixture
    files = _files()
    ledger = _grant_use_pair(bridge_dir, files, today=date(2026, 1, 16))
    files[LEDGER] = dump_store_json(ledger)
    put_files(bridge_dir, files)
    put_files(cli_dir, files)

    # Replace the PPL use group (8 h -> 6 h) through both paths.
    cli(
        cli_dir,
        "set-day",
        "--json",
        "--date",
        "2026-07-01",
        "--ppl",
        "-6",
        "--authoritative",
    )
    bridge_result = bridge_call(
        "editing",
        "edit_day",
        year=2026,
        date="2026-07-01",
        category="ppl",
        direction="used",
        hours=6,
        comment=None,
        files=files,
    )
    assert bridge_result["ok"], bridge_result
    assert _cli_ledger_text(cli_dir) == bridge_result["result"]["files"][LEDGER]

    # The stored grant keeps its identity and captured tour in both ledgers.
    for text in (_cli_ledger_text(cli_dir), bridge_result["result"]["files"][LEDGER]):
        ledger = json.loads(text)
        grants = [
            row for row in ledger["transactions"] if row.get("category") == "ppl" and row.get("direction") == "earned"
        ]
        assert grants and all(row.get("scheduled_weekly_hours") == 40 for row in grants)


def test_bridge_stale_or_blocked_returns_no_files(tmp_path):
    files = _files()
    ledger = _grant_use_pair(tmp_path, files, today=date(2026, 1, 16))
    files[LEDGER] = dump_store_json(ledger)

    preview = _bridge_add(files, "2026-07-01", "fmla", "used", 4)
    assert preview["ok"] and preview["result"]["files"] == {}

    # Reusing the id on changed data stales without files.
    changed = dict(files)
    changed[LEDGER] = json.dumps(json.loads(files[LEDGER]) | {"marker": True})
    stale = _bridge_add(
        changed,
        "2026-07-01",
        "fmla",
        "used",
        4,
        review=(preview["result"]["preview"]["review_id"], preview["result"]["preview"]["write_timestamp"]),
    )
    assert not stale["ok"]
    assert stale["error"]["code"] == "STALE_REVIEW"

    # A duplicate dated grant blocks outright.
    duplicate = _bridge_add(files, "2026-06-01", "ppl", "earned", 480, status="approved")
    assert not duplicate["ok"]
    assert duplicate["error"]["code"] == "DUPLICATE_PPL_EVENT"
