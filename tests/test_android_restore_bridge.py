"""SC3 Restore review and exact-byte contract, without an Android writer."""

import json
from datetime import date
from hashlib import sha256

import pytest

from android_bridge_support import ROOT, bridge_call, old_sorted_text, restore_request, tree_digest
from leave_year_support import tx
from useorlose.cross_year import manual_ledger, resolve_snapshot_from
from useorlose.parental import fmla_report

YEAR = "leave_years/2026.json"
CONFIG = "config.json"
CACHE = "holiday_cache/year_2026.json"
CACHE_TEXT = '{ "label": "Café 😀", "holidays": [], "fraction" : 2.25 }'
CONFIG_TEXT = '{ "user" : {"display_name": "Caf\\u00E9"} , "extra":2.250e+0 }'


def _ledger():
    ledger = manual_ledger(
        2026,
        "2026-01-04",
        3.5,
        {"annual": 23.25},
        pay_periods=27,
        config={"defaults": {"sick_leave_accrual_hours": 2.25}},
    )
    ledger["rules"] = {"annual": {"carryover_cap_hours": 168}}
    ledger["extra"] = {"text": 'Café 😀 escaped "} ] {\\', "fraction": 2.25}
    ledger["transactions"].append(
        tx("record", "2026-01-16", "fmla", "used", 2.25, status="certified", scheduled_weekly_hours=32.0)
    )
    return ledger


def _selected(ledger_text, config_text=None, *, cache=False):
    config = "" if config_text is None else f'\t"config" : \r\n {config_text}  ,\n'
    cache_entry = f', "holiday_cache" : {{ "year_2026" : \t {CACHE_TEXT} \r\n }}' if cache else ""
    return f' \r\n{{ {config}"leave_years": {{ "20\\u00326" : \r\n {ledger_text} \r\n }}, "schema_version": 1{cache_entry} }}\t'


def _restore(operation, **request):
    response = bridge_call("maintenance", f"restore_{operation}", **request)
    assert response["ok"], response
    return response["result"]


def _check_review(preview, apply):
    assert preview["files"] == {}
    summary = preview["preview"]
    assert summary == apply["preview"]
    hashes = {name: sha256(text.encode()).hexdigest() for name, text in apply["files"].items()}
    assert list(summary["write_hashes"]) == sorted(hashes)
    assert summary["write_hashes"] == hashes
    assert set(summary["write_origins"]) == set(hashes)
    assert summary["writes_fingerprint"] == tree_digest(hashes)
    binding = [
        "restore-v1",
        summary["mode"],
        summary["current_identity"],
        summary["archive_identity"],
        summary["default_zone_id"],
        summary["defaults_sha256"],
        summary["config_provenance"],
        sorted(hashes.items()),
        sorted(summary["write_origins"].items()),
    ]
    assert summary["token"] == sha256(json.dumps(binding, separators=(",", ":")).encode("ascii")).hexdigest()
    return summary


@pytest.fixture(autouse=True)
def _adapter_path(monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT / "android/bridge/src"))


@pytest.mark.parametrize("mode", ["merge", "replace"])
@pytest.mark.parametrize("shape", ["bare", "omitted", "null"])
@pytest.mark.parametrize("zone", ["America/New_York", "Asia/Tokyo"])
def test_rest_01_and_02_defaults_and_exact_bare_or_embedded_bytes(tmp_path, mode, shape, zone):
    ledger = _ledger()
    value = old_sorted_text(ledger).strip().replace("Café", r"Caf\u00E9").replace("2.25", "2.250e+0")
    archive = (
        f" \t\r\n{value} \r\n" if shape == "bare" else _selected(value, "null" if shape == "null" else None, cache=True)
    )
    source = tmp_path / "backup.json"
    source.write_bytes(archive.encode())
    request = restore_request({}, source.read_bytes().decode(), mode, default_zone_id=zone)
    preview = _restore("preview", **request)
    applied = _restore("apply", **request)
    summary = _check_review(preview, applied)
    assert summary["status"] == "ready" and summary["defaults_staged"]
    assert summary["config_provenance"] == "defaults_staged"
    assert summary["staged_defaults"] == {"annual_accrual_hours": 6.0, "sick_accrual_hours": 4.0, "zone_id": zone}
    assert summary["changes"].count({"file": CONFIG, "action": "add"}) == 1
    assert summary["warnings"] == []
    assert summary["archive_identity"] == sha256(source.read_bytes()).hexdigest()
    blank = bridge_call(
        "creation",
        "manual_create",
        year=2026,
        leave_year_start="2026-01-11",
        pay_periods=26,
        annual_accrual=6.0,
        sick_accrual=4.0,
        balances={},
        timezone=zone,
    )
    assert blank["ok"], blank
    config = blank["result"]["files"][CONFIG]
    expected = {CONFIG: config, YEAR: archive if shape == "bare" else value}
    if shape != "bare":
        expected[CACHE] = CACHE_TEXT
    assert applied["files"] == expected
    assert summary["defaults_sha256"] == sha256(config.encode()).hexdigest()
    assert summary["write_origins"] == dict.fromkeys(expected, "archive_verbatim") | {CONFIG: "defaults_staged"}
    restored_config = json.loads(applied["files"][CONFIG])
    assert restored_config == json.loads(config)
    assert set(restored_config) == {"schema_version", "user", "defaults", "holidays", "rules"}
    assert restored_config["rules"]["fmla"].get("history_complete_from") is None
    restored = json.loads(applied["files"][YEAR])
    assert restored == ledger
    snapshot = resolve_snapshot_from(lambda year: restored, 2026, restored_config)
    report = fmla_report(snapshot, snapshot.config, date(2026, 1, 16), today=date(2026, 1, 16))
    assert report["history_status"] == "incomplete" and report["remaining_hours"] is None
    assert report["used_hours"] == 2.25 and report["contributions"][0]["transaction_id"] == "record"
    assert list(tmp_path.iterdir()) == [source] and source.read_bytes() == archive.encode()


@pytest.mark.parametrize("mode", ["merge", "replace"])
@pytest.mark.parametrize("base", ["empty", "ready"])
def test_rest_03_archive_config_precedence_and_no_op(mode, base):
    ledger = _ledger()
    raw = old_sorted_text(ledger).strip()
    archive = _selected(raw, CONFIG_TEXT, cache=True)
    files = (
        {}
        if base == "empty"
        else {
            CONFIG: '{ "user": {"display_name": "Current"} }\r\n',
            YEAR: json.dumps(ledger),
            CACHE: '\r\n  { "holidays": [] }\r\n',
            "holiday_cache/unrelated.json": '{"holidays":[]}',
        }
    )
    request = restore_request(files, archive, mode, default_zone_id="Asia/Tokyo" if base == "empty" else None)
    result = _restore("apply", **request)
    summary = _check_review(_restore("preview", **request), result)
    expected = {CONFIG: CONFIG_TEXT, CACHE: CACHE_TEXT}
    if not files:
        expected[YEAR] = raw
    elif mode == "merge":
        expected = {}
    assert result["files"] == expected
    assert summary["config_provenance"] == ("archive" if CONFIG in expected else "kept")
    assert not summary["defaults_staged"] and summary["staged_defaults"] is summary["defaults_sha256"] is None
    target = {**files, **result["files"]}
    assert _restore("apply", **restore_request(target, archive, "merge"))["files"] == {}
    no_config = _restore("apply", **restore_request(target, raw, mode))
    assert no_config["files"] == {} and no_config["preview"]["config_provenance"] == "kept"


@pytest.mark.parametrize("mode", ["merge", "replace"])
@pytest.mark.parametrize(("target", "source"), [(True, 1), (1, 1.0), (-0.0, 0.0)])
def test_type_preserving_no_op_check_applies_to_raw_target(mode, target, source):
    old = _ledger()
    new = {**old, "extra": {"nested": [source]}}
    old["extra"] = {"nested": [target]}
    result = _restore("apply", **restore_request({YEAR: json.dumps(old), CONFIG: CONFIG_TEXT}, json.dumps(new), mode))
    # Merge deliberately keeps the existing value on a colliding key. Replace writes the new type.
    assert result["files"] == ({} if mode == "merge" else {YEAR: json.dumps(new)})


@pytest.mark.parametrize(
    ("archive", "code"),
    [
        ('{"x":1,"\\u0078":2}', "DUPLICATE_ARCHIVE_KEY"),
        ('{"x":[{"key":1,"key":2}]}', "DUPLICATE_ARCHIVE_KEY"),
        ('{"x":1e999}', "INVALID_LEDGER"),
        ('{"x":NaN}', "INVALID_LEDGER"),
        ("{} {}", "INVALID_LEDGER"),
        ('{"x":[0,]}', "INVALID_LEDGER"),
        ('{"x":"bad\\q"}', "INVALID_LEDGER"),
        ('{"x":"\ud800"}', "BACKUP_NOT_UTF8"),
        ('{"schema_version":2,"leave_years":{}}', "INVALID_LEDGER"),
        ('{"schema_version":1,"leave_years":{}}', "MISSING_LEDGER"),
    ],
)
def test_bad_archive_never_returns_files(archive, code):
    request = restore_request({}, archive, "merge", default_zone_id="America/New_York")
    result = _restore("apply", **request)
    summary = _check_review(_restore("preview", **request), result)
    assert summary["status"] == "blocked" and summary["conflicts"][0]["code"] == code
    assert result["files"] == {} and summary["config_provenance"] is None and not summary["defaults_staged"]


def test_restore_bounds_and_untrusted_wire_identities(monkeypatch):
    from useorlose import importing

    ledger = json.dumps(_ledger())
    assert (
        _restore("apply", **restore_request({}, ledger, "merge", archive_identity="f" * 64))["preview"]["conflicts"][0][
            "code"
        ]
        == "ARCHIVE_IDENTITY_MISMATCH"
    )
    request = restore_request({YEAR: ledger, CONFIG: CONFIG_TEXT}, ledger, "merge", current_identity="empty")
    invalid = bridge_call("maintenance", "restore_apply", **request)
    assert not invalid["ok"] and invalid["error"]["code"] == "INVALID_RESTORE_BASE"
    for depth in (128, 129):
        archive = ledger[:-1] + ',"nested":' + "[" * (depth - 1) + "0" + "]" * (depth - 1) + "}"
        result = _restore("apply", **restore_request({}, archive, "merge", default_zone_id="Asia/Tokyo"))
        if depth == 128:
            assert result["files"][YEAR] == archive
        else:
            assert result["preview"]["conflicts"][0]["code"] == "BACKUP_TOO_DEEP" and not result["files"]
    unicode_archive = ledger[:-1] + ', "unicode": "😀"}'
    monkeypatch.setattr(importing, "RESTORE_MAX_BYTES", len(unicode_archive.encode()))
    assert (
        _restore("apply", **restore_request({}, unicode_archive, "merge", default_zone_id="Asia/Tokyo"))["files"][YEAR]
        == unicode_archive
    )
    result = _restore("apply", **restore_request({}, unicode_archive + " ", "merge", default_zone_id="Asia/Tokyo"))
    assert result["preview"]["conflicts"][0]["code"] == "BACKUP_TOO_LARGE" and not result["files"]


@pytest.mark.parametrize("field", ["config", "schema", "path", "basis"])
def test_invalid_candidate_refuses_staged_writes(field):
    basis_field = field == "basis"
    ledger = _ledger()
    current = {}
    archive = {"schema_version": 1, "leave_years": {"2026": ledger}}
    if field == "config":
        archive["config"] = {"user": False}
    elif field == "schema":
        ledger["schema_version"] = 2
    elif field == "path":
        archive["holiday_cache"] = {"name.dot": {"holidays": []}}
    else:
        current = {YEAR: json.dumps({**ledger, "starting_balances": {"annual": 123}}), CONFIG: CONFIG_TEXT}
    result = _restore(
        "apply",
        **restore_request(current, json.dumps(archive), "merge", default_zone_id=None if current else "Asia/Tokyo"),
    )
    if basis_field:
        # The basis mismatch is now a user decision (issue #20), not a block:
        # the plan asks for a choice and stages nothing.
        assert result["preview"]["status"] == "needs_decision"
        assert result["preview"]["decisions"][0]["code"] == "INCOMPATIBLE_LEDGER_BASIS"
        assert result["preview"]["decisions"][0]["leave_year"] == 2026
        assert result["preview"]["decisions"][0]["options"] == ["replace", "merge_as_new_data", "skip"]
        assert (
            not result["files"] and not result["preview"]["write_hashes"] and not result["preview"]["defaults_staged"]
        )
    else:
        assert result["preview"]["status"] == "blocked"
        assert (
            not result["files"] and not result["preview"]["write_hashes"] and not result["preview"]["defaults_staged"]
        )


def test_rest_05_every_review_input_is_bound_including_format_only(monkeypatch):
    from useorlose import importing

    ledger = json.dumps(_ledger())
    initial = restore_request({}, ledger, "merge", default_zone_id="America/New_York")
    reviewed = _restore("preview", **initial)["preview"]
    changed_zone = _restore("apply", **(initial | {"default_zone_id": "Asia/Tokyo"}))["preview"]
    assert changed_zone["defaults_sha256"] != reviewed["defaults_sha256"]
    changed_mode = _restore("apply", **(initial | {"mode": "replace"}))["preview"]
    assert changed_mode["write_hashes"] == reviewed["write_hashes"]
    changed_archive = _restore(
        "apply", **restore_request({}, ledger + "\n", "merge", default_zone_id="America/New_York")
    )["preview"]
    assert changed_archive["write_hashes"][YEAR] != reviewed["write_hashes"][YEAR]
    changed_base = _restore("apply", **restore_request({CONFIG: CONFIG_TEXT, YEAR: ledger}, ledger, "merge"))["preview"]
    assert changed_base["current_identity"] != "empty" and changed_base["config_provenance"] == "kept"
    encode = importing.dump_store_json
    monkeypatch.setattr(importing, "dump_store_json", lambda value: encode(value) + "\n")
    changed_format = _restore("apply", **initial)["preview"]
    assert changed_format["archive_identity"] == reviewed["archive_identity"]
    assert changed_format["staged_defaults"] == reviewed["staged_defaults"]
    assert changed_format["write_origins"] == reviewed["write_origins"]
    assert changed_format["writes_fingerprint"] != reviewed["writes_fingerprint"]
    for fresh in (changed_zone, changed_mode, changed_archive, changed_base, changed_format):
        assert fresh["token"] != reviewed["token"]


def test_normalized_merge_discloses_both_even_when_values_match_archive_after_normalization():
    existing = _ledger()
    incoming = json.loads(json.dumps(existing))
    incoming["transactions"].append(tx("additional", "2026-02-02", "annual", "used", 2.25))
    incoming["starting_balance_history"] = None  # Removal must still count as normalization.
    result = _restore(
        "apply", **restore_request({CONFIG: CONFIG_TEXT, YEAR: json.dumps(existing)}, json.dumps(incoming), "merge")
    )
    assert result["preview"]["write_origins"] == {YEAR: "merged"}
    assert [(w["file"], w["code"]) for w in result["preview"]["warnings"]] == [
        (YEAR, "ARCHIVE_NORMALIZED"),
        (YEAR, "MERGED"),
    ]
    written = result["files"][YEAR]
    assert written.endswith("\n") and json.loads(written)["transactions"][-1]["id"] == "additional"
    assert "starting_balance_history" not in json.loads(written)


def test_unexpected_type_drift_cannot_fall_back_to_serialization(monkeypatch):
    from useorlose import importing

    ledger = _ledger()
    ledger["signed_zero"] = -0.0
    check = importing.checked_ledger

    def drift(value, year):
        checked = check(value, year)
        checked["signed_zero"] = 0.0
        return checked

    monkeypatch.setattr(importing, "checked_ledger", drift)
    result = _restore("apply", **restore_request({}, json.dumps(ledger), "merge", default_zone_id="Asia/Tokyo"))
    assert result["preview"]["conflicts"][0]["code"] == "ARCHIVE_REPRESENTATION_MISMATCH"
    assert result["files"] == result["preview"]["write_hashes"] == {} and not result["preview"]["defaults_staged"]


# --- Issue #20: basis-decision flow -----------------------------------------


def _basis_ledger(opening=23.25, rate=3.5):
    ledger = _ledger()
    ledger["starting_balances"]["annual"] = opening
    ledger["annual_leave_accrual_hours"] = rate
    return ledger


def _basis_pair():
    stored = _basis_ledger(23.25, 3.5)
    backup = _basis_ledger(50.0, 3.5)
    backup["transactions"].append(tx("record-2", "2026-01-20", "annual", "used", 4.0, status="approved"))
    return stored, backup


def test_issue20_preview_requests_a_decision_without_resolutions():
    stored, backup = _basis_pair()
    archive = _selected(json.dumps(backup))
    request = restore_request(
        {YEAR: json.dumps(stored), CONFIG: CONFIG_TEXT},
        archive,
        "merge",
    )
    result = _restore("preview", **request)
    preview = result["preview"]
    assert preview["status"] == "needs_decision"
    assert result["files"] == {} and preview["write_hashes"] == {}
    decision = preview["decisions"][0]
    assert decision["code"] == "INCOMPATIBLE_LEDGER_BASIS"
    assert decision["leave_year"] == 2026
    assert decision["options"] == ["replace", "merge_as_new_data", "skip"]


def test_issue20_apply_with_replace_resolution_returns_the_year():
    stored, backup = _basis_pair()
    archive = _selected(json.dumps(backup))
    request = restore_request(
        {YEAR: json.dumps(stored), CONFIG: CONFIG_TEXT},
        archive,
        "merge",
    )
    resolved = dict(request, basis_resolutions={"2026": "replace"})
    applied = _restore("apply", **resolved)
    assert applied["preview"]["status"] == "ready"
    assert YEAR in applied["files"]
    assert applied["preview"]["changes"][0]["action"] == "replace"


def test_issue20_token_binds_the_resolutions():
    stored, backup = _basis_pair()
    archive = _selected(json.dumps(backup))
    base = restore_request({YEAR: json.dumps(stored), CONFIG: CONFIG_TEXT}, archive, "merge")
    without = _restore("preview", **base)["preview"]
    with_skip = _restore("preview", **dict(base, basis_resolutions={"2026": "skip"}))["preview"]
    with_replace = _restore("preview", **dict(base, basis_resolutions={"2026": "replace"}))["preview"]
    assert without["token"] != with_skip["token"]
    assert with_skip["token"] != with_replace["token"]
    applied = _restore("apply", **dict(base, basis_resolutions={"2026": "skip"}))["preview"]
    assert applied["token"] == with_skip["token"]


@pytest.mark.parametrize(
    "resolutions",
    [
        {"2026": "bogus"},
        {"abc": "replace"},
        ["2026"],
    ],
)
def test_issue20_invalid_resolutions_are_rejected(resolutions):
    stored, backup = _basis_pair()
    archive = _selected(json.dumps(backup))
    request = restore_request({YEAR: json.dumps(stored), CONFIG: CONFIG_TEXT}, archive, "merge")
    response = bridge_call("maintenance", "restore_preview", **dict(request, basis_resolutions=resolutions))
    assert not response["ok"]
    assert response["error"]["code"] == "INVALID_REQUEST"
