"""Portable store inputs attributed to the desktop release source archives."""

import json
from hashlib import sha256
from pathlib import Path

import pytest

from useorlose.cross_year import resolve_snapshot
from useorlose.import_storage import build_archive
from useorlose.importing import canonical_json, plan_import
from useorlose.ledger import calculate_balances
from useorlose.storage import dump_store_json

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = json.loads((ROOT / "android/qa/fixtures/compatibility.manifest.json").read_text(encoding="utf-8"))
CASES = MANIFEST["cases"]


def _fixture_bytes(store):
    source = ROOT / store["path"]
    payloads = {name: (source / name).read_bytes() for name in store["files"]}
    hashes = {name: sha256(payload).hexdigest() for name, payload in payloads.items()}
    assert hashes == store["files"]
    tree = "".join(f"{name}\0{digest}\n" for name, digest in sorted(hashes.items()))
    assert sha256(tree.encode()).hexdigest() == store["tree_digest"]
    return payloads


def _preview(archive, mode):
    return plan_import(
        {},
        archive,
        mode,
        current_identity="empty",
        archive_identity=sha256(canonical_json(archive)).hexdigest(),
    )


def _restore_from_empty(raw, mode, *, defaults=None):
    return plan_import(
        {},
        raw.decode("utf-8"),
        mode,
        current_identity="empty",
        archive_identity=sha256(raw).hexdigest(),
        restore_representation=True,
        first_use_defaults=defaults,
    )


def _linked_archive(case):
    files = {name: json.loads(payload) for name, payload in _fixture_bytes(case["store"]).items()}
    overlay = case["overlays"]
    files[overlay["file"]][overlay["field"]] = overlay["value"]
    return files, build_archive(
        files, source_label=MANIFEST["archive_source_label"], exported_at=MANIFEST["archive_exported_at"]
    )


def test_pre_rename_desktop_store_and_bare_leave_year_are_readable(tmp_path):
    case = CASES["pre_rename_store_and_single_year"]
    files = _fixture_bytes(case["store"])
    legacy = tmp_path / case["legacy_default_leaf"]
    for name, payload in files.items():
        target = legacy / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(payload)

    snapshot = resolve_snapshot(legacy, 2026)
    balances = calculate_balances(snapshot, until_date=MANIFEST["frozen_local_date"])
    assert {name: balances[name] for name in case["expected_balances"]} == case["expected_balances"]
    assert {name: (legacy / name).read_bytes() for name in files} == files

    path = case["single_year_file"]
    ledger = json.loads(files[path])
    assert _preview(ledger, "merge").writes == {path: ledger}
    restore = _restore_from_empty(files[path], "merge", defaults={"user": {"timezone": MANIFEST["timezone"]}})
    assert restore.defaults_staged
    assert restore.write_origins == {"config.json": "defaults_staged", path: "archive_verbatim"}
    assert sha256(restore.file_texts[path].encode()).hexdigest() == case["store"]["files"][path]


def test_legacy_void_and_superseded_activity_normalizes_to_the_pinned_ledger():
    store = CASES["pre_rename_store_and_single_year"]
    path = store["single_year_file"]
    original = _fixture_bytes(store["store"])[path]
    ledger = json.loads(original)
    case = CASES["legacy_transaction_audit"]
    overlay = case["overlays"]
    survivor = next(row for row in ledger["transactions"] if row["id"] == overlay["surviving_id"])
    survivor.update(overlay["surviving_fields"])
    ledger["transactions"].extend(overlay["retired_rows"])
    ledger["starting_balance_history"] = overlay["starting_balance_history"]
    assert sha256(canonical_json(ledger)).hexdigest() == case["input_sha256"]
    result = _preview(ledger, "merge")
    assert result.writes == {path: json.loads(original)}
    assert sha256(canonical_json(ledger)).hexdigest() == case["input_sha256"]
    raw = canonical_json(ledger)
    defaults = {"user": {"timezone": MANIFEST["timezone"]}}
    restore = _restore_from_empty(raw, "replace", defaults=defaults)
    assert restore.write_origins == {"config.json": "defaults_staged", path: "archive_normalized"}
    assert [(warning["code"], warning["file"]) for warning in restore.warnings] == [("ARCHIVE_NORMALIZED", path)]
    assert restore.file_texts[path] == dump_store_json(json.loads(original))
    assert sha256(raw).hexdigest() == case["input_sha256"]
    kept = plan_import(
        restore.writes,
        raw.decode(),
        "merge",
        current_identity="ready",
        archive_identity=case["input_sha256"],
        restore_representation=True,
    )
    assert not kept.conflicts and kept.file_texts == {} and kept.warnings == []


@pytest.mark.parametrize("mode", ["merge", "replace"])
def test_linked_archive_keeps_unknown_successor_fields(mode):
    case = CASES["linked_successor_additive_field"]
    files, archive = _linked_archive(case)
    assert sha256(canonical_json(archive)).hexdigest() == case["input_sha256"]
    plan = _preview(archive, mode)
    assert plan.writes == files
    assert plan.affected_years == case["expected_affected_years"]
    restore = _restore_from_empty(canonical_json(archive), mode)
    assert not restore.conflicts and not restore.defaults_staged
    assert restore.file_texts == {path: canonical_json(value).decode("utf-8") for path, value in files.items()}
    assert set(restore.write_origins.values()) == {"archive_verbatim"}


def test_future_archive_version_blocks_without_any_writes():
    _, archive = _linked_archive(CASES["linked_successor_additive_field"])
    case = CASES["unsupported_archive_schema"]
    archive["schema_version"] = case["input_schema_version"]
    assert sha256(canonical_json(archive)).hexdigest() == case["input_sha256"]
    plan = _preview(archive, "replace")
    assert plan.summary()["status"] == "blocked"
    assert plan.conflicts[0]["code"] == case["expected_conflict"]
    assert plan.writes == {}
    restore = _restore_from_empty(canonical_json(archive), "replace", defaults={})
    assert restore.conflicts[0]["code"] == case["expected_conflict"]
    assert not restore.defaults_staged and restore.file_texts == restore.write_origins == {}
