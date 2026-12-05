"""SC0 control harness: reads, recovery inspection, previews and rejected
writes never rewrite store bytes.

Copies the pinned fixtures into a scratch directory and runs the shared read
facade, the import planner preview and a rejected correction over parsed
copies; the on-disk bytes must be identical before and after. This is the
read-immutability control for the storage-compatibility plan (GEN policy:
"Reads, recovery inspection, cancel and rejected writes never rewrite
JSON"), independent of any R3 behavior change.
"""

import hashlib
import json
import shutil
from pathlib import Path

import pytest

from useorlose.editing import correct_entry
from useorlose.importing import plan_import
from useorlose.read_api import (
    balance_series,
    cumulative_usage,
    dated_balance,
    expirations,
    history,
    parental,
    reports,
)

REPO = Path(__file__).resolve().parents[1]
FIXTURES = {
    "calendar-2026": REPO / "android/qa/fixtures/calendar-2026",
    "history-2027": REPO / "android/qa/fixtures/history-fixture/history-2027",
    "editable-day-2026": REPO / "android/qa/fixtures/editable-fixture/editable-day-2026",
}


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def snapshot_hashes(root: Path) -> dict[str, str]:
    return {p.relative_to(root).as_posix(): sha256(p) for p in sorted(root.rglob("*")) if p.is_file()}


def parsed_store(root: Path) -> dict[str, dict]:
    store: dict[str, dict] = {}
    for path in sorted(root.rglob("*")):
        if not path.is_file():
            continue
        relative = path.relative_to(root).as_posix()
        if relative.endswith(".json") and not relative.endswith(".manifest.json"):
            store[relative] = json.loads(path.read_text())
    return store


def run_read_ops(files: dict[str, dict]) -> None:
    """Run the representative shared read facade operations on parsed copies."""
    dated_balance(files, {"year": 2026, "as_of": "2026-01-16"}, local_date="2026-01-16")
    dated_balance(files, {"year": 2026, "as_of": "2027-01-09", "project_to": "2027-01-09"}, local_date="2026-01-16")
    history(files, {"start": "2026-01-01", "end": "2027-01-31"}, local_date="2026-01-16")
    reports(files, {"year": 2026}, local_date="2026-01-16")
    expirations(files, {"year": 2026}, local_date="2026-01-16")
    parental(files, {"year": 2026}, local_date="2026-01-16")
    balance_series(files, {"year": 2026, "category": "annual"}, local_date="2026-01-16")
    cumulative_usage(files, {"year": 2026, "categories": ["annual", "sick"]}, local_date="2026-01-16")


@pytest.mark.parametrize("name", list(FIXTURES))
def test_pinned_fixture_bytes_unchanged_after_shared_reads(name, tmp_path):
    source = FIXTURES[name]
    scratch = tmp_path / name
    shutil.copytree(source, scratch)
    before = snapshot_hashes(scratch)

    run_read_ops(parsed_store(scratch))
    after = snapshot_hashes(scratch)
    assert after == before


def test_import_plan_preview_does_not_rewrite_the_store(tmp_path):
    source = FIXTURES["calendar-2026"]
    scratch = tmp_path / "store"
    shutil.copytree(source, scratch)
    before = snapshot_hashes(scratch)

    current = parsed_store(scratch)
    # A bare single-year ledger as the incoming archive payload.
    incoming = json.loads((scratch / "leave_years/2026.json").read_text())
    plan = plan_import(
        current,
        {"leave_years/2026.json": incoming},
        "merge",
        current_identity="control",
        archive_identity="control-incoming",
    )
    assert plan.preview_fingerprint
    # A blocked or ready preview writes nothing to disk either way.
    assert snapshot_hashes(scratch) == before


def test_rejected_correction_leaves_ledger_bytes_unchanged(tmp_path):
    source = FIXTURES["editable-day-2026"]
    scratch = tmp_path / "store"
    shutil.copytree(source, scratch)
    ledger_path = scratch / "leave_years/2026.json"
    before = ledger_path.read_bytes()

    ledger = json.loads(ledger_path.read_text())
    row = next(tx for tx in ledger["transactions"] if tx.get("id") == "20260116-002")
    with pytest.raises(Exception, match="DATE_OUTSIDE_LEAVE_YEAR"):
        correct_entry(ledger, transaction_id=row["id"], hours=2.0, reason="Wrong date", date="2026-01-10")

    assert ledger_path.read_bytes() == before
