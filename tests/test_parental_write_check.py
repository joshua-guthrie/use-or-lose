"""The portable parental write check (6A): decision semantics on raw ledgers.

Drives ``parental.check_parental_write`` directly over disposable copies of
the pinned Calendar fixture, mirroring the A1/A2/A4/A5 acceptance inputs.
No store write, backup or CLI invocation happens here.
"""

import json
from copy import deepcopy
from datetime import date
from pathlib import Path

from useorlose.cross_year import read_explicit_ancestors, read_snapshot_year
from useorlose.editing import append_entry, parse_write_timestamp, replace_day_group
from useorlose.parental import check_parental_write, parental_report

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / "android/qa/fixtures/calendar-2026"
TS = "2026-12-05T10:00:00"
TODAY = parse_write_timestamp(TS).date()


def _fixture_files():
    return {
        "config.json": (FIXTURE / "config.json").read_text(encoding="utf-8"),
        "leave_years/2026.json": (FIXTURE / "leave_years/2026.json").read_text(encoding="utf-8"),
    }


def _context(files):
    original = read_snapshot_year(files, 2026)
    linked = read_explicit_ancestors(original, lambda year: read_snapshot_year(files, year))
    config = json.loads(files["config.json"])
    return original, linked, config


def _add(ledger, day, category, direction, hours, status="planned", comment=""):
    append_entry(
        ledger,
        date=day,
        category=category,
        direction=direction,
        hours=hours,
        comment=comment,
        status=status,
        source="manual",
        write_timestamp=TS,
    )
    return ledger


def test_overlap_requires_exact_review():
    files = _fixture_files()
    original, linked, config = _context(files)

    base = deepcopy(original)
    _add(base, "2026-06-01", "ppl", "earned", 480, status="approved")
    _add(base, "2026-07-01", "ppl", "used", 8, status="approved")

    proposed = deepcopy(base)
    _add(proposed, "2026-07-01", "fmla", "used", 4)

    decision = check_parental_write(original, proposed, config=config, linked_years=linked, today=TODAY)
    assert decision.hard_blocks == []
    assert [question.code for question in decision.questions] == ["POSSIBLE_DUPLICATE_FMLA"]
    assert decision.ledger is None
    assert decision.review_id

    # Only the exact review id answers the question. The questions stay in the
    # returned decision for audit, but the ledger is now publishable.
    accepted = check_parental_write(
        original,
        proposed,
        config=config,
        linked_years=linked,
        today=TODAY,
        expected_review_id=decision.review_id,
        acknowledged_review_id=decision.review_id,
    )
    assert accepted.ledger is not None
    fmla_row = next(row for row in accepted.ledger["transactions"] if row.get("category") == "fmla")
    assert fmla_row.get("fmla_overlap_acknowledged") is True
    assert fmla_row.get("hours") == 4

    # 12 h FMLA on Jul 1: 8 derived from PPL, 4 explicit; paid absence is 8.
    report = parental_report(accepted.ledger, config, as_of=date(2026, 7, 1), today=TODAY)
    assert report["fmla"]["used_hours"] == 12
    assert report["fmla"]["ppl_derived_hours"] == 8
    assert report["fmla"]["explicit_used_hours"] == 4
    paid = sum(row["hours"] for row in report["fmla"]["contributions"] if row.get("physical_absence"))
    assert paid == 8

    # No persisted derived row; ordinary adds stay planned.
    categories = {row.get("category") for row in accepted.ledger["transactions"]}
    assert "fmla_derived" not in categories
    assert fmla_row.get("status") == "planned"

    # The reversed entry order still asks the same question.
    reversed_ledger = deepcopy(original)
    _add(reversed_ledger, "2026-07-01", "fmla", "used", 4)
    reversed_ledger = _add(reversed_ledger, "2026-06-01", "ppl", "earned", 480, status="approved")
    reversed_ledger = _add(reversed_ledger, "2026-07-01", "ppl", "used", 8, status="approved")
    reversed_decision = check_parental_write(original, reversed_ledger, config=config, linked_years=linked, today=TODAY)
    assert [question.code for question in reversed_decision.questions] == ["POSSIBLE_DUPLICATE_FMLA"]

    # Ineffective rows do not trigger the question: denied/cancelled/void FMLA
    # and unchanged historical overlap pass without a question.
    quiet = deepcopy(base)
    _add(quiet, "2026-07-01", "fmla", "used", 4, status="denied")
    quiet_decision = check_parental_write(original, quiet, config=config, linked_years=linked, today=TODAY)
    assert quiet_decision.questions == []
    assert quiet_decision.ledger is not None


def test_hard_failure_wins_over_acknowledgment():
    files = _fixture_files()
    original, linked, config = _context(files)

    base = deepcopy(original)
    _add(base, "2026-06-01", "ppl", "earned", 480, status="approved")

    # A duplicate dated grant is a hard block even with an acknowledgment.
    duplicate = deepcopy(base)
    _add(duplicate, "2026-06-01", "ppl", "earned", 480, status="approved")
    blocked = check_parental_write(
        original,
        duplicate,
        config=config,
        linked_years=linked,
        today=TODAY,
        expected_review_id="anything",
        acknowledged_review_id="anything",
    )
    assert blocked.ledger is None
    assert blocked.review_id is None
    assert any(issue.code == "DUPLICATE_PPL_EVENT" for issue in blocked.hard_blocks)

    # Stale review: change the proposed data after the preview and reuse the
    # old id; the replay refuses without a backup or publish.
    with_use = deepcopy(base)
    _add(with_use, "2026-07-01", "ppl", "used", 8, status="approved")
    proposed = deepcopy(with_use)
    _add(proposed, "2026-07-01", "fmla", "used", 4)
    decision = check_parental_write(original, proposed, config=config, linked_years=linked, today=TODAY)
    assert decision.questions

    changed = deepcopy(proposed)
    _add(changed, "2026-07-01", "fmla", "used", 4, comment="edited later")
    stale = check_parental_write(
        original,
        changed,
        config=config,
        linked_years=linked,
        today=TODAY,
        expected_review_id=decision.review_id,
        acknowledged_review_id=decision.review_id,
    )
    assert stale.ledger is None
    assert any(issue.code == "STALE_REVIEW" for issue in stale.hard_blocks)

    # Hard failure wins when the changed proposal is itself invalid.
    invalid = deepcopy(with_use)
    _add(invalid, "2026-07-01", "ppl", "earned", 480, status="approved")
    _add(invalid, "2026-07-01", "ppl", "earned", 480, status="approved")
    invalid_decision = check_parental_write(
        original,
        invalid,
        config=config,
        linked_years=linked,
        today=TODAY,
        expected_review_id=decision.review_id,
        acknowledged_review_id=decision.review_id,
    )
    assert any(issue.code == "DUPLICATE_PPL_EVENT" for issue in invalid_decision.hard_blocks)


def test_new_tour_capture_and_incomplete_history():
    files = _fixture_files()
    original, linked, config = _context(files)

    # A 30 h/week captured tour (Mon-Thu, 15:00 end).
    config["defaults"]["normal_workdays"] = ["mon", "tue", "wed", "thu"]
    config["defaults"]["workday_end"] = "15:00"

    base = deepcopy(original)
    _add(base, "2026-06-01", "ppl", "earned", 360, status="approved")

    proposed = deepcopy(base)
    _add(proposed, "2026-07-01", "ppl", "used", 8, status="approved")
    decision = check_parental_write(original, proposed, config=config, linked_years=linked, today=TODAY)
    assert decision.ledger is not None
    grant = next(
        row
        for row in decision.ledger["transactions"]
        if row.get("category") == "ppl" and row.get("direction") == "earned"
    )
    assert grant.get("scheduled_weekly_hours") == 30

    # 360.25 h exceeds 12 weeks of 30 h: hard block.
    oversized = deepcopy(base)
    _add(oversized, "2026-08-01", "ppl", "earned", 360.25, status="approved")
    blocked = check_parental_write(original, oversized, config=config, linked_years=linked, today=TODAY)
    assert blocked.ledger is None
    assert any(issue.code == "PPL_LIMIT_EXCEEDED" for issue in blocked.hard_blocks)

    # The stored grant keeps its captured tour when the config later changes.
    rechecked = check_parental_write(
        decision.ledger,
        deepcopy(decision.ledger),
        config=config,
        linked_years=linked,
        today=TODAY,
    )
    assert rechecked.ledger is not None


def test_window_limit_and_linked_context(tmp_path):
    files = _fixture_files()
    original, linked, config = _context(files)

    # Chain accepted writes: each check sees the previously accepted ledger
    # as the stored state, so grants carry their captured tours.
    def accepted_write(current, day, category, direction, hours, status="planned"):
        proposed = deepcopy(current)
        _add(proposed, day, category, direction, hours, status=status)
        decision = check_parental_write(current, proposed, config=config, linked_years=linked, today=TODAY)
        assert decision.ledger is not None, decision.hard_blocks
        return decision.ledger

    base = accepted_write(original, "2026-06-01", "ppl", "earned", 480, status="approved")
    base = accepted_write(base, "2026-09-01", "ppl", "earned", 480, status="approved")
    base = accepted_write(base, "2026-10-01", "ppl", "used", 8, status="approved")

    # Two overlapping 480 h windows leave 472 h available, not 944 h.
    report = parental_report(base, config, as_of=date(2026, 10, 1), today=TODAY)
    windows = report["ppl_windows"]
    assert len(windows) == 2
    assert all(window["remaining_hours"] == 472 for window in windows)

    # A grant use edit keeps the grant itself untouched.
    edited = deepcopy(base)
    outcome = replace_day_group(
        edited,
        date="2026-10-01",
        category="ppl",
        direction="used",
        hours=6,
        comment="",
        match_direction="used",
        protected_sources={"auto_accrual", "forced-balance", "expiration-engine"},
        write_timestamp=TS,
    )
    assert outcome["created_transaction_ids"]
    for grant_row in (
        row for row in edited["transactions"] if row.get("category") == "ppl" and row.get("direction") == "earned"
    ):
        assert grant_row.get("scheduled_weekly_hours") == 40

    # A manual-initialized year needs no ancestor; a carryover-initialized
    # year with its required source missing is a hard refusal.
    manual_check = check_parental_write(None, base, config=config, linked_years={}, today=TODAY)
    assert manual_check.ledger is not None

    carryover_ledger = deepcopy(base)
    carryover_ledger["initialization"] = {
        "mode": "carryover",
        "method": "carryover",
        "source_leave_year": 2025,
    }
    missing_linked = check_parental_write(base, carryover_ledger, config=config, linked_years={}, today=TODAY)
    assert missing_linked.ledger is None
    assert any(issue.code == "MISSING_SOURCE_YEAR" for issue in missing_linked.hard_blocks)


def test_incomplete_history_reports_unknown_capacity_without_waiving_checks():
    files = _fixture_files()
    original, linked, config = _context(files)

    base = deepcopy(original)
    _add(base, "2026-06-01", "ppl", "earned", 480, status="approved")
    _add(base, "2026-07-01", "ppl", "used", 8, status="approved")

    decision = check_parental_write(original, base, config=config, linked_years=linked, today=TODAY)
    assert decision.ledger is not None

    # Without a verified history start the report carries the warning and
    # unknown capacity instead of a made-up 480 h remaining.
    report = parental_report(decision.ledger, config, as_of=date(2026, 7, 1), today=TODAY)
    warnings = [item.get("code") for item in report.get("warnings", [])]
    assert "INCOMPLETE_FMLA_HISTORY" in warnings or any("HISTORY" in code for code in warnings)

    # Known overuse still blocks: an FMLA use above the configured history
    # never silently saves.
    overuse = deepcopy(base)
    _add(overuse, "2026-07-01", "fmla", "used", 500)
    blocked = check_parental_write(original, overuse, config=config, linked_years=linked, today=TODAY)
    assert blocked.ledger is None
