"""Accounting and publishing regressions for issue #152."""

import json
import re
import subprocess
import sys
from copy import deepcopy
from pathlib import Path
from shutil import copyfile

import pytest
from typer.testing import CliRunner

from android_bridge_support import restore_request
from leave_year_support import save, store, tree, tx
from useorlose.cli import app
from useorlose.cross_year import manual_ledger
from useorlose.import_storage import JOURNAL, publish_import
from useorlose.importing import ImportPlan, plan_import
from useorlose.storage import atomic_write_json, load_json

YEAR = "leave_years/2026.json"


def cli(base, *args, success=True):
    result = CliRunner().invoke(app, [*args, "--data-dir", str(base), "--json"])
    assert (result.exit_code == 0) == success, result.output
    return json.loads(result.output) if success else result


def _ledger():
    return manual_ledger(2026, "2026-01-11", 0, {"annual": 20}, pay_periods=26)


def _plan(current, incoming):
    return plan_import(
        {YEAR: current},
        {"schema_version": 1, "leave_years": {"2026": incoming}},
        "merge",
        current_identity="current",
        archive_identity="backup",
    )


def test_android_packaged_restore_handles_full_config_in_both_modes(tmp_path):
    root = Path(__file__).resolve().parents[1]
    build_script = (root / "android/app/build.gradle.kts").read_text()
    python_sources = build_script.split('into("useorlose")', 1)[0]
    package = tmp_path / "useorlose"
    package.mkdir()
    for name in re.findall(r'include\("([\w.]+\.py)"\)', python_sources):
        copyfile(root / "src/useorlose" / name, package / name)
    bridge = root / "android/bridge/src/useorlose_maintenance.py"
    copyfile(bridge.with_name("useorlose_creation.py"), tmp_path / "useorlose_creation.py")
    config = {"schema_version": 1, "future_setting": {"name": "Café", "hours": 2.25}}
    archive = {"schema_version": 1, "config": config, "leave_years": {"2026": _ledger()}}
    current_config = {"schema_version": 1, "user": {"display_name": "Current"}}
    current = {"config.json": json.dumps(current_config), YEAR: json.dumps(_ledger())}
    no_config = {**archive, "config": None}
    bad_config = {**archive, "config": {"rules": {"annual": False}}}
    cases = [
        ({}, archive, "merge", None, "archive", config, None),
        (current, archive, "replace", None, "archive", config, None),
        (current, archive, "merge", None, "kept", None, None),
        (current, no_config, "merge", None, "kept", None, None),
        (current, no_config, "replace", None, "kept", None, None),
        ({}, no_config, "merge", None, None, None, "MISSING_CONFIG"),
        ({}, no_config, "merge", "Asia/Tokyo", "defaults_staged", None, None),
        ({}, bad_config, "merge", "Asia/Tokyo", None, None, "UNSUPPORTED_CATEGORY_POLICY"),
        (current, bad_config, "merge", None, None, None, "UNSUPPORTED_CATEGORY_POLICY"),
    ]
    requests = [
        {
            "schema_version": 1,
            "operation": operation,
            **restore_request(files, json.dumps(selected), mode, default_zone_id=zone),
        }
        for files, selected, mode, zone, _, _, _ in cases
        for operation in ("restore_preview", "restore_apply")
    ]
    script = """\
import json, runpy, sys
sys.path.insert(0, sys.argv[1])
maintain = runpy.run_path(sys.argv[2])["maintain"]
print(json.dumps([json.loads(maintain(json.dumps(request))) for request in json.load(sys.stdin)]))
"""
    outcome = subprocess.run(
        [sys.executable, "-I", "-S", "-c", script, str(tmp_path), str(bridge)],
        input=json.dumps(requests),
        capture_output=True,
        text=True,
        timeout=20,
    )
    assert outcome.returncode == 0, outcome.stderr
    responses = json.loads(outcome.stdout)
    for index, (_, _, _, zone, provenance, expected_config, conflict) in enumerate(cases):
        preview, apply = responses[index * 2 : index * 2 + 2]
        assert preview["ok"] and apply["ok"], (preview, apply)
        summary = preview["result"]["preview"]
        assert summary["status"] == ("blocked" if conflict else "ready")
        assert summary == apply["result"]["preview"]
        assert preview["result"]["files"] == {}
        writes = apply["result"]["files"]
        actual_config = writes.get("config.json")
        assert summary["config_provenance"] == provenance
        assert summary["defaults_staged"] is (provenance == "defaults_staged")
        if provenance == "defaults_staged":
            assert json.loads(actual_config)["user"]["timezone"] == zone
        else:
            assert (json.loads(actual_config) if actual_config is not None else None) == expected_config
        if conflict:
            assert summary["conflicts"][0]["code"] == conflict
            assert writes == {}


@pytest.mark.parametrize("mode", ["merge", "replace"])
@pytest.mark.parametrize("shape", ["bare", "omitted", "null"])
def test_first_use_defaults_are_opt_in_on_verified_empty_only(mode, shape):
    ledger = _ledger()
    archive = ledger if shape == "bare" else {"schema_version": 1, "leave_years": {"2026": ledger}}
    if shape == "null":
        archive["config"] = None
    config = {"user": {"timezone": "Asia/Tokyo"}}
    plain = plan_import({}, archive, mode, current_identity="empty", archive_identity="backup")
    assert not plain.defaults_staged and plain.writes == {YEAR: ledger}
    first = plan_import(
        {}, archive, mode, current_identity="empty", archive_identity="backup", first_use_defaults=config
    )
    assert first.defaults_staged and first.writes == {YEAR: ledger, "config.json": config}
    assert first.changes.count({"file": "config.json", "action": "add"}) == 1
    for current, identity in (({}, "not-empty"), ({YEAR: ledger}, "empty"), ({YEAR: ledger}, "base")):
        wrong = plan_import(
            current, archive, mode, current_identity=identity, archive_identity="backup", first_use_defaults=config
        )
        assert not wrong.defaults_staged and "config.json" not in wrong.writes
    invalid = plan_import(
        {}, archive, mode, current_identity="empty", archive_identity="backup", first_use_defaults={"user": False}
    )
    assert invalid.conflicts and not invalid.writes and not invalid.defaults_staged


@pytest.mark.parametrize("field", ["opening", "schedule", "accrual", "rate history", "baseline", "lineage"])
def test_incompatible_year_basis_blocks_entire_candidate(field):
    current = _ledger()
    incoming = deepcopy(current)
    if field == "opening":
        incoming["starting_balances"]["annual"] = 24
    elif field == "schedule":
        incoming = manual_ledger(2026, "2026-01-04", 0, {"annual": 20}, pay_periods=26)
    elif field == "accrual":
        incoming["annual_leave_accrual_hours"] = 2
    elif field == "rate history":
        incoming["accrual_rate_changes"] = [
            {"category": "annual", "effective_date": "2026-01-24", "hours_per_pay_period": 2}
        ]
    elif field == "baseline":
        incoming["initialization"]["baseline_as_of"] = "2026-02-01"
    else:
        incoming["initialization"] = {"mode": "carryover", "method": "carryover", "source_leave_year": 2025}
    plan = _plan(current, incoming)
    assert not plan.writes
    assert plan.conflicts[0]["code"] == "INCOMPATIBLE_LEDGER_BASIS"


def _adjustment(row_id, hours=15, day="2026-02-01"):
    return {
        **tx(row_id, day, "annual", "forced_decrease", hours),
        "source": "forced-balance",
        "status": "reconciled",
    }


@pytest.mark.parametrize("id_matches", [True, False])
def test_equivalent_forces_keep_existing_identity(id_matches):
    current = _ledger()
    incoming = deepcopy(current)
    current["transactions"].append(_adjustment("current"))
    incoming["transactions"].append(_adjustment("current" if id_matches else "backup"))
    before_current, before_incoming = deepcopy(current), deepcopy(incoming)
    plan = _plan(current, incoming)
    assert plan.summary()["status"] == "ready"
    assert not plan.writes
    assert (current, incoming) == (before_current, before_incoming)


def test_equivalent_force_with_a_referenced_incoming_id_blocks():
    current = _ledger()
    incoming = deepcopy(current)
    current["transactions"].append(_adjustment("current"))
    incoming["transactions"].extend(
        [_adjustment("backup"), tx("record", "2026-02-02", "sick", "used", 1, linked_transaction_id="backup")]
    )
    plan = _plan(current, incoming)
    assert plan.conflicts[0]["code"] == "FORCED_BALANCE_CONFLICT"
    assert not plan.writes


def test_changed_ordinary_entry_cannot_change_a_reviewed_force_balance():
    current = _ledger()
    incoming = deepcopy(current)
    current["transactions"].append(_adjustment("current"))
    incoming["transactions"].append(tx("earlier", "2026-01-30", "annual", "used", 2))
    result = _plan(current, incoming)
    assert not result.writes
    conflict = result.conflicts[0]
    assert conflict["code"] == "FORCED_BALANCE_BASIS_CHANGED"
    assert (conflict["expected_balance"], conflict["proposed_balance"]) == (5, 3)


def test_distinct_dates_are_compatible_when_an_earlier_force_is_shared():
    current = _ledger()
    current["transactions"].append(_adjustment("old"))
    incoming = deepcopy(current)
    incoming["transactions"].append(_adjustment("later", 1, "2026-02-02"))
    plan = _plan(current, incoming)
    assert not plan.conflicts
    assert [row["id"] for row in plan.writes[YEAR]["transactions"][-2:]] == ["old", "later"]


def test_inactive_force_and_unrelated_negative_balance_are_mergeable():
    current = _ledger()
    incoming = deepcopy(current)
    current["transactions"].append({**_adjustment("inactive"), "status": "cancelled"})
    incoming["transactions"].extend([_adjustment("backup"), tx("negative", "2026-02-02", "annual", "used", 6)])
    plan = _plan(current, incoming)
    assert not plan.conflicts
    assert [row["id"] for row in plan.writes[YEAR]["transactions"][-3:]] == ["inactive", "backup", "negative"]


def test_equivalent_legacy_schedule_and_mirrored_opening_keep_current_authority():
    current = _ledger()
    current["transactions"].append(tx("opening", "2026-01-11", "annual", "starting_balance", 20))
    incoming = deepcopy(current)
    incoming.pop("initialization")
    incoming["transactions"].pop()
    incoming["transactions"].append(tx("used", "2026-02-02", "annual", "used", 1, extra_field={"preserve": "yes"}))
    for row in incoming["pay_periods"]:
        row.pop("pay_date")
    plan = _plan(current, incoming)
    assert not plan.conflicts
    result = plan.writes[YEAR]
    assert result["transactions"][-2:] == [current["transactions"][-1], incoming["transactions"][-1]]


@pytest.mark.parametrize("changed", ["active", "archive"])
def test_review_is_bound_to_both_exact_inputs(tmp_path: Path, changed: str):
    base = tmp_path / "store"
    ledger, _ = store(base)
    incoming = deepcopy(ledger)
    incoming["transactions"].append(tx("new", "2026-02-02", "annual", "used", 1))
    archive = tmp_path / "backup.json"
    atomic_write_json(archive, incoming)
    arguments = ["import-data", "--input", str(archive), "--merge"]
    before = tree(base)
    preview = cli(base, *arguments, "--dry-run")
    assert preview["status"] == "ready" and tree(base) == before

    path = base / YEAR if changed == "active" else archive
    path.write_bytes(path.read_bytes() + b"\n")
    after = tree(base)
    result = cli(base, *arguments, "--expected-fingerprint", preview["preview_fingerprint"], success=False)
    assert "STALE_IMPORT_PREVIEW" in result.output
    assert tree(base) == after


@pytest.mark.parametrize("interruption", [True, False])
def test_failed_import_restores_byte_exact_files_and_removes_new_members(tmp_path, monkeypatch, interruption):
    base = tmp_path / "store"
    ledger, _ = store(base)
    original_bytes = (base / YEAR).read_bytes()
    added = manual_ledger(2027, "2027-01-10", 0, {}, pay_periods=26)
    plan = ImportPlan("replace", "token", writes={"leave_years/2027.json": added, YEAR: {**ledger, "new": "value"}})
    real_write = atomic_write_json

    def fail_on_last_write(path, payload, **kwargs):
        if path.name == "2026.json":
            if interruption:
                raise KeyboardInterrupt
            raise OSError("simulated write failure")
        real_write(path, payload, **kwargs)

    with monkeypatch.context() as scoped:
        from useorlose.locking import datastore_lock

        scoped.setattr("useorlose.import_storage.atomic_write_json", fail_on_last_write)
        with pytest.raises(KeyboardInterrupt if interruption else ValueError), datastore_lock(base):
            publish_import(base, plan)
    if interruption:
        assert (base / JOURNAL).exists()
        assert (base / "leave_years/2027.json").exists()
        blocked = cli(base, "years", success=False)
        assert "RECOVERY_REQUIRED" in blocked.output
        before = tree(base)
        for arguments in (
            ("add", "--date", "2026-02-02", "--category", "annual", "--used", "1"),
            ("carryover-reconcile", "--recover"),
        ):
            assert "import-data --recover" in cli(base, *arguments, success=False).output
        assert tree(base) == before
        result = cli(base, "import-data", "--recover")
        assert result["status"] == "recovered"
    assert (base / YEAR).read_bytes() == original_bytes
    assert not (base / "leave_years/2027.json").exists()
    assert not (base / JOURNAL).exists()


def test_replacing_source_validates_already_stored_linked_successors(tmp_path):
    base = tmp_path / "store"
    ledger, _ = store(base, transactions=[tx("lot", "2026-06-01", "comp", "earned", 8, expiration_date="2027-06-01")])
    cli(base, "init", "--year", "2027", "--from-year", "2026")
    cli(base, "add", "--date", "2027-02-01", "--category", "comp", "--used", "6")
    archive = tmp_path / "backup.json"
    ledger["transactions"][0]["hours"] = 4
    atomic_write_json(archive, ledger)
    before = tree(base)
    result = cli(base, "import-data", "--input", str(archive), "--overwrite", success=False)
    assert "CONFLICTING_CARRYOVER" in result.output
    assert tree(base) == before


def test_reviewed_replace_backs_up_included_year_and_preserves_omitted_year(tmp_path):
    base = tmp_path / "store"
    ledger, _ = store(base)
    other = manual_ledger(2027, "2027-01-10", 0, {}, pay_periods=26)
    save(base, 2027, other)
    omitted_bytes = (base / "leave_years/2027.json").read_bytes()
    original_bytes = (base / YEAR).read_bytes()
    archive = tmp_path / "backup.json"
    atomic_write_json(archive, {**ledger, "starting_balances": {"annual": 8}})
    archive_bytes = archive.read_bytes()
    args = ["import-data", "--input", str(archive), "--overwrite"]
    preview = cli(base, *args, "--dry-run")
    cli(base, *args, "--expected-fingerprint", preview["preview_fingerprint"])
    assert load_json(base / YEAR)["starting_balances"]["annual"] == 8
    assert [path.read_bytes() for path in (base / "backups").glob("2026.json.*.bak")] == [original_bytes]
    assert (base / "leave_years/2027.json").read_bytes() == omitted_bytes
    assert archive.read_bytes() == archive_bytes
