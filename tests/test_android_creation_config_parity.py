"""Compare independent phone and CLI setup for the same fresh-store inputs."""

import json
from hashlib import sha256
from pathlib import Path

from android_bridge_support import bridge_call, cli

CONFIG = "config.json"
LEDGER = "leave_years/2027.json"
FLAT_CONFIG_HASH = "50e7fbf1f4d31e1cb8d5b26e449cb4953772741ef8bff92d950de3de24c0e3ff"
STANDARD_CONFIG_HASH = "59b52a2294acc57e4c3639a0e5f4eafb75d694d99ff7488a22da92d469f3aa3d"
LEDGER_HASH = "e1dbc5ead5a80600cf2f4cf48e2d46c176fbcf4fcd18e273435fe0ce43336d08"


def _phone_files(*, standard_schedule: bool) -> dict[str, bytes]:
    # Same wire fixture as CreationBridgeTest.manualCreationMatchesTheDesktopReference.
    response = bridge_call(
        "creation",
        "manual_create",
        year=2027,
        leave_year_start="2027-01-10",
        pay_periods=26,
        annual_accrual=1.25,
        sick_accrual=4.0,
        timezone="America/New_York",
        config=None,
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
        standard_schedule=standard_schedule,
    )
    assert response["ok"] is True, response
    result = response["result"]
    assert result["preview"]["standard_schedule"] is standard_schedule
    assert set(result["files"]) == {CONFIG, LEDGER}
    return {name: text.encode("utf-8") for name, text in result["files"].items()}


def _cli_files(store: Path, *profile_flags: str) -> dict[str, bytes]:
    """Read the files written by real desktop init, with no bridge inputs."""
    assert not store.exists()
    result = cli(
        store,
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
        *profile_flags,
    )
    report = json.loads(result.stdout)
    assert report["action"] == "applied"
    assert report["initialization_mode"] == "manual"
    assert report["pay_period_count"] == 26
    return {name: (store / name).read_bytes() for name in (CONFIG, LEDGER)}


def _assert_matched_bytes(phone: dict[str, bytes], desktop: dict[str, bytes], config_hash: str) -> None:
    for name, expected_hash in ((CONFIG, config_hash), (LEDGER, LEDGER_HASH)):
        assert phone[name] == desktop[name], name
        assert sha256(desktop[name]).hexdigest() == expected_hash, name


def test_flat_creation_matches_plain_cli_init(tmp_path: Path) -> None:
    phone = _phone_files(standard_schedule=False)
    desktop = _cli_files(tmp_path / "plain-cli")
    _assert_matched_bytes(phone, desktop, FLAT_CONFIG_HASH)


def test_standard_creation_matches_standard_cli_init(tmp_path: Path) -> None:
    phone = _phone_files(standard_schedule=True)
    desktop = _cli_files(tmp_path / "standard-cli", "--standard-schedule")
    _assert_matched_bytes(phone, desktop, STANDARD_CONFIG_HASH)


def test_standard_phone_and_plain_cli_differ_only_by_profile_key(tmp_path: Path) -> None:
    phone = _phone_files(standard_schedule=True)
    desktop = _cli_files(tmp_path / "plain-cli")
    assert phone[CONFIG] != desktop[CONFIG]
    assert phone[LEDGER] == desktop[LEDGER]

    # Compare parsed copies only for this intentionally different profile pair.
    phone_config = json.loads(phone[CONFIG])
    cli_config = json.loads(desktop[CONFIG])
    key = "standard_schedule_from_leave_year"
    assert phone_config["rules"]["annual"][key] == 2027
    assert key not in cli_config["rules"]["annual"]
    del phone_config["rules"]["annual"][key]
    assert phone_config == cli_config
