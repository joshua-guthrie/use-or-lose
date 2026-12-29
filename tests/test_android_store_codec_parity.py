"""SC2 physical parity for creation, maintenance, and synthesized Restore."""

import json

import pytest

from android_bridge_support import (
    DAY,
    LEDGER,
    ZONE,
    assert_cli_bytes,
    bridge_call,
    cli,
    file_hashes,
    freeze_write_clock,
    old_sorted_text,
    put_files,
    restore_request,
)
from leave_year_support import tx
from useorlose.config_models import Config
from useorlose.cross_year import manual_ledger
from useorlose.editing import force_balance_entry
from useorlose.ledger import calculate_balances, ensure_automatic_accruals, upsert_accrual_rate_change
from useorlose.storage import atomic_write_json, migrate_leave_year_files

SUCCESSOR = "leave_years/2027.json"
CONFIG = "config.json"
CACHE = "holiday_cache/federal_holidays_2026.json"
COMMENT = "Payroll · Café 😀"


def _maintenance(operation, **body):
    return bridge_call("maintenance", operation, year=2026, **body)


def _inputs(base, *rows, annual=6.0):
    # I277: the annual rate is parameterized so the six-tier Android
    # boundary credit (which intentionally changes bridge bytes versus the
    # desktop CLI) never disturbs the physical codec-parity oracle; the
    # default keeps the unrelated tests' fixture unchanged.
    ledger = manual_ledger(2026, "2026-01-11", annual, {"annual": 100.0}, pay_periods=26)
    ledger["transactions"].extend(rows)
    ledger["extra"] = {"text": "Café 😀", "fraction": 2.25}
    files = {
        LEDGER: old_sorted_text(ledger),
        CONFIG: old_sorted_text(Config().model_dump()),
        CACHE: old_sorted_text({"year": 2026, "holidays": []}),
    }
    put_files(base, files)
    return files


def test_blank_manual_creation_matches_cli_ledger_and_settings(tmp_path, monkeypatch):
    freeze_write_clock(monkeypatch, "2027-01-15")
    result = bridge_call(
        "creation",
        "manual_create",
        year=2027,
        leave_year_start="2027-01-10",
        pay_periods=26,
        annual_accrual=1.25,
        sick_accrual=4.0,
        timezone=ZONE,
        balances={
            "annual": 0.0,
            "sick": 0.0,
            "comp": 0.0,
            "credit": 0.0,
            "travel_comp": 40.0,
            "time_off_award": 0.0,
            "religious_comp": 0.0,
            "restored_annual": 0.0,
        },
    )
    cli(
        tmp_path,
        "init",
        "--year",
        "2027",
        "--leave-year-start",
        "2027-01-10",
        "--pay-periods",
        "26",
        "--annual-accrual",
        "1.25",
        "--travel-comp-start",
        "40",
        "--json",
    )
    candidate = assert_cli_bytes(result, tmp_path, CONFIG, SUCCESSOR)
    assert candidate[SUCCESSOR]["leave_year_end"] == "2028-01-08"
    assert calculate_balances(candidate[SUCCESSOR], until_date="2027-01-20")["travel_comp"] == 40.0
    assert candidate[CONFIG]["user"]["timezone"] == ZONE


def test_today_creation_writes_shared_plan_bytes_and_preserves_existing_settings(tmp_path, monkeypatch):
    today = "2026-02-10"
    freeze_write_clock(monkeypatch, today)
    config = Config().model_dump()
    files = {CONFIG: old_sorted_text(config), CACHE: old_sorted_text({"holidays": []})}
    put_files(tmp_path, files)
    before = file_hashes(tmp_path, files)
    targets = {"annual": 80.0, "sick": 24.0, "credit": 2.25}
    # I277: a non-six annual tier keeps the exact desktop byte oracle (the
    # six-tier boundary credit is pinned separately).
    result = bridge_call(
        "creation",
        "today_create",
        year=2026,
        leave_year_start="2026-01-11",
        pay_periods=26,
        annual_accrual=4.0,
        sick_accrual=4.0,
        timezone=ZONE,
        today=today,
        balances=targets,
        config=files[CONFIG],
    )

    # No Today CLI command: compose the equivalent plan from desktop core
    # operations, then write with the desktop atomic primitive.
    build_config = json.loads(files[CONFIG])
    build_config["defaults"]["sick_leave_accrual_hours"] = 0.0
    expected = manual_ledger(2026, "2026-01-11", 0.0, {}, pay_periods=26, config=build_config)
    reason = "Balances as of Today · leave year setup"
    for category, rate in (("annual", 4.0), ("sick", 4.0)):
        upsert_accrual_rate_change(
            expected, category=category, effective_date=today, hours_per_pay_period=rate, reason=reason
        )
    ensure_automatic_accruals(expected, expected["leave_year_end"])
    for category, target in sorted(targets.items()):
        force_balance_entry(expected, date=today, category=category, hours=target, comment=reason)
    expected["initialization"]["baseline_as_of"] = today
    (tmp_path / "leave_years").mkdir()
    atomic_write_json(tmp_path / LEDGER, expected)
    ledger = assert_cli_bytes(result, tmp_path, LEDGER)[LEDGER]
    assert result["result"]["preview"]["next_accrual"] == {"date": "2026-02-21", "annual": 4.0, "sick": 4.0}
    for day, amounts in (
        ("2026-01-24", (0.0, 0.0, 0.0)),
        (today, (80.0, 24.0, 2.25)),
        ("2026-02-21", (84.0, 28.0, 2.25)),
    ):
        balances = calculate_balances(ledger, until_date=day)
        assert tuple(balances[category] for category in targets) == amounts
    assert file_hashes(tmp_path, files) == before


@pytest.mark.parametrize("followup", ["none", "acknowledge", "chain"])
def test_linked_creation_and_maintenance_match_cli_bytes(tmp_path, monkeypatch, followup):
    freeze_write_clock(monkeypatch)
    # I277: a non-six annual source keeps the exact desktop byte oracle for
    # the linked pair (the six-tier boundary credit is pinned separately).
    files = _inputs(tmp_path, annual=4.0)
    before = file_hashes(tmp_path, files)
    carryover = bridge_call("creation", "carryover_create", year=2027, source_year=2026, files=files)
    cli(tmp_path, "init", "--year", "2027", "--from-year", "2026", "--json")
    successor = assert_cli_bytes(carryover, tmp_path, SUCCESSOR)[SUCCESSOR]
    assert successor["initialization"]["source_leave_year"] == 2026
    assert successor["starting_balances"]["annual"] == 204.0
    assert file_hashes(tmp_path, before) == before
    if followup == "none":
        return

    # Make an actual second linked descendant for the full-chain case.
    tail = "leave_years/2028.json"
    if followup == "chain":
        cli(tmp_path, "init", "--year", "2028", "--from-year", "2027", "--json")
    cli(
        tmp_path, "add", "--year", "2026", "--date", DAY, "--category", "annual", "--used", "40", "--status", "approved"
    )
    names = [*files, SUCCESSOR] + ([tail] if followup == "chain" else [])
    files = {name: (tmp_path / name).read_bytes().decode("utf-8") for name in names}
    before = file_hashes(tmp_path, files)
    if followup == "acknowledge":
        result = bridge_call("maintenance", "acknowledge_carryover", year=2027, files=files, config=files[CONFIG])
        cli(tmp_path, "carryover-status", "--year", "2027", "--acknowledge")
        written = assert_cli_bytes(result, tmp_path, SUCCESSOR)
        assert written[SUCCESSOR]["starting_balances"] == successor["starting_balances"]
        fingerprint = result["result"]["preview"]["acknowledged_source_fingerprint"]
        assert written[SUCCESSOR]["initialization"]["acknowledged_source_fingerprint"] == fingerprint
    else:
        result = bridge_call("maintenance", "reconcile_preview", year=2027, files=files)
        assert file_hashes(tmp_path, files) == before
        cli(tmp_path, "carryover-reconcile", "--year", "2027", "--json")
        written = assert_cli_bytes(result, tmp_path, SUCCESSOR, tail)
        assert written[SUCCESSOR]["starting_balances"]["annual"] == 164.0
        assert written[tail]["initialization"]["source_leave_year"] == 2027
    assert file_hashes(tmp_path, (name for name in before if name not in written)) == {
        name: digest for name, digest in before.items() if name not in written
    }


@pytest.mark.parametrize(
    ("operation", "arguments", "fields", "as_of", "balance"),
    [
        (
            "force_balance",
            ("force-balance", "--date", DAY, "--comment", COMMENT),
            {"date": DAY, "comment": COMMENT},
            DAY,
            82.25,
        ),
        (
            "accrual_change",
            ("accrual-change", "--year", "2026", "--as-of", DAY, "--reason", COMMENT),
            {"effective_date": DAY, "reason": COMMENT},
            "2026-01-24",
            182.25,
        ),
        (
            "starting_balance",
            ("starting-balance", "set", "--year", "2026", "--reason", COMMENT),
            {"reason": COMMENT},
            DAY,
            82.25,
        ),
    ],
)
def test_maintenance_ledger_write_has_cli_bytes(tmp_path, monkeypatch, operation, arguments, fields, as_of, balance):
    freeze_write_clock(monkeypatch)
    files = _inputs(tmp_path)
    before = file_hashes(tmp_path, (CONFIG, CACHE))
    result = _maintenance(operation, files=files, category="annual", hours=82.25, **fields)
    cli(tmp_path, *arguments, "--category", "annual", "--hours", "82.25")
    ledger = assert_cli_bytes(result, tmp_path, LEDGER)[LEDGER]
    assert calculate_balances(ledger, until_date=as_of)["annual"] == balance
    assert ledger["extra"] == {"text": "Café 😀", "fraction": 2.25}
    assert file_hashes(tmp_path, (CONFIG, CACHE)) == before


def test_maintenance_no_ops_do_not_reencode_an_old_sorted_ledger(tmp_path, monkeypatch):
    freeze_write_clock(monkeypatch)
    # I277: a non-six tier keeps the genuine same-rate no-op byte-identical
    # (the six-tier boundary re-rate is pinned separately).
    files = _inputs(tmp_path, annual=4.0)
    ledger = json.loads(files[LEDGER])
    upsert_accrual_rate_change(ledger, category="annual", effective_date=DAY, hours_per_pay_period=4.0, reason=COMMENT)
    files[LEDGER] = json.dumps(ledger, sort_keys=True)
    put_files(tmp_path, files)
    before = file_hashes(tmp_path, files)

    for operation, fields in (
        ("force_balance", {"date": DAY, "hours": 100.0, "comment": COMMENT}),
        ("accrual_change", {"effective_date": DAY, "hours": 4.0, "reason": COMMENT}),
        ("starting_balance", {"hours": 100.0, "reason": COMMENT}),
    ):
        result = _maintenance(operation, files=files, category="annual", **fields)
        assert result["ok"] and result["result"]["files"] == {}, result
    assert file_hashes(tmp_path, files) == before


def test_expiration_extension_matches_cli(tmp_path, monkeypatch):
    freeze_write_clock(monkeypatch)
    files = _inputs(tmp_path, tx("lot", DAY, "travel_comp", "earned", 2.25))
    before = file_hashes(tmp_path, (CONFIG, CACHE))
    result = _maintenance(
        "expiration_extend",
        files=files,
        config=files[CONFIG],
        transaction_id="lot",
        new_date="2027-06-01",
        reason=COMMENT,
    )
    cli(tmp_path, "expiration-extend", "--id", "lot", "--new-date", "2027-06-01", "--reason", COMMENT)
    ledger = assert_cli_bytes(result, tmp_path, LEDGER)[LEDGER]
    lot = next(row for row in ledger["transactions"] if row["id"] == "lot")
    assert lot["hours"] == 2.25
    assert lot["expiration_date"] == "2027-06-01"
    assert lot["expiration_extensions"][0]["approved_at"] == f"{DAY}T12:00:00"
    assert file_hashes(tmp_path, (CONFIG, CACHE)) == before


def test_legacy_repair_matches_desktop_storage_migration(tmp_path, monkeypatch):
    freeze_write_clock(monkeypatch)
    files = _inputs(tmp_path, tx("retired", DAY, "annual", "used", 2, void=True))
    before = file_hashes(tmp_path, files)
    preview = _maintenance("repair_preview", files=files)
    assert preview["ok"] and preview["result"]["files"] == {}
    assert preview["result"]["preview"]["changes"] == [{"file": LEDGER, "action": "normalize"}]
    assert file_hashes(tmp_path, files) == before
    result = _maintenance("repair_apply", files=files)
    assert migrate_leave_year_files(tmp_path) == 1
    ledger = assert_cli_bytes(result, tmp_path, LEDGER)[LEDGER]
    assert not any(row["id"] == "retired" for row in ledger["transactions"])
    assert calculate_balances(ledger, until_date=DAY)["annual"] == 100.0
    files[LEDGER] = (tmp_path / LEDGER).read_bytes().decode("utf-8")
    assert _maintenance("repair_apply", files=files)["result"]["files"] == {}
    assert file_hashes(tmp_path, (CONFIG, CACHE)) == {name: before[name] for name in (CONFIG, CACHE)}


def test_restore_merge_uses_cli_bytes_only_for_synthesized_ledger(tmp_path, monkeypatch):
    freeze_write_clock(monkeypatch)
    files = _inputs(tmp_path, tx("current", DAY, "annual", "used", 1))
    before = file_hashes(tmp_path, files)
    incoming = json.loads(files[LEDGER])
    incoming["transactions"].append(tx("added", DAY, "annual", "used", 2.25, description=COMMENT))
    archive = old_sorted_text(
        {
            "schema_version": 1,
            "leave_years": {"2026": incoming},
            "config": {"schema_version": 1},
            "holiday_cache": {"federal_holidays_2026": {"holidays": []}},
        }
    )
    archive_path = tmp_path / "backup.json"
    archive_path.write_bytes(archive.encode("utf-8"))
    preview = _maintenance("restore_preview", **restore_request(files, archive, "merge"))
    assert preview["ok"] and preview["result"]["files"] == {}
    assert preview["result"]["preview"]["status"] == "ready"
    assert file_hashes(tmp_path, files) == before
    result = _maintenance("restore_apply", **restore_request(files, archive, "merge"))
    cli(tmp_path, "import-data", "--input", str(archive_path), "--merge", "--json")
    ledger = assert_cli_bytes(result, tmp_path, LEDGER)[LEDGER]
    assert [row["id"] for row in ledger["transactions"][-2:]] == ["current", "added"]
    assert calculate_balances(ledger, until_date=DAY)["annual"] == 96.75
    assert archive_path.read_bytes() == archive.encode("utf-8")
    assert file_hashes(tmp_path, (CONFIG, CACHE)) == {name: before[name] for name in (CONFIG, CACHE)}

    # A previously phone-written sorted generation remains a physical no-op.
    files[LEDGER] = json.dumps(ledger, sort_keys=True)
    put_files(tmp_path, files)
    before = file_hashes(tmp_path, files)
    again = _maintenance("restore_apply", **restore_request(files, archive, "merge"))
    assert again["ok"] and again["result"]["preview"]["status"] == "ready"
    assert again["result"]["files"] == {}
    cli(tmp_path, "import-data", "--input", str(archive_path), "--merge", "--json")
    assert file_hashes(tmp_path, files) == before


def test_rules_write_uses_desktop_atomic_codec_without_touching_ledger_or_cache(tmp_path, monkeypatch):
    freeze_write_clock(monkeypatch)
    files = _inputs(tmp_path)
    before = file_hashes(tmp_path, files)
    original = json.loads(files[CONFIG])
    field = "rules.annual.carryover_limit_hours"
    same = _maintenance(
        "settings_preview",
        files=files,
        today=DAY,
        changes={field: {"op": "set", "value": original["rules"]["annual"]["carryover_limit_hours"]}},
    )
    assert same["ok"] and same["result"]["files"] == {}
    assert file_hashes(tmp_path, files) == before
    # No equivalent CLI rules editor: compare the resulting config against the
    # desktop byte writer, with a separate independent expectation for the patch.
    expected = json.loads(files[CONFIG])
    expected["rules"]["annual"]["carryover_limit_hours"] = 300.0
    result = _maintenance("settings_preview", files=files, today=DAY, changes={field: {"op": "set", "value": 300.0}})
    atomic_write_json(tmp_path / CONFIG, expected)
    assert assert_cli_bytes(result, tmp_path, CONFIG)[CONFIG] == expected
    assert file_hashes(tmp_path, (LEDGER, CACHE)) == {name: before[name] for name in (LEDGER, CACHE)}
