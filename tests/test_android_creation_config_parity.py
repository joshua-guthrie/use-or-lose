"""Compare independent phone and CLI setup for the same fresh-store inputs.

The phone bridge has no schedule-profile flag anymore (I277): for a non-six
rate the phone files are byte-identical to plain CLI init, and for the
six-hour tier only the Android boundary credits the final period (the CLI's
flat-six ledger keeps a six). The plain CLI remains the byte oracle.
"""

import json
from hashlib import sha256
from pathlib import Path

from android_bridge_support import bridge_call, cli

CONFIG = "config.json"
LEDGER = "leave_years/2027.json"
PLAIN_CONFIG_HASH = "50e7fbf1f4d31e1cb8d5b26e449cb4953772741ef8bff92d950de3de24c0e3ff"


def _phone_files(*, annual_accrual: float, sick_accrual: float = 4.0) -> dict[str, bytes]:
    # Same wire fixture as CreationBridgeTest.manualCreationMatchesTheDesktopReference.
    response = bridge_call(
        "creation",
        "manual_create",
        year=2027,
        leave_year_start="2027-01-10",
        pay_periods=26,
        annual_accrual=annual_accrual,
        sick_accrual=sick_accrual,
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
    )
    assert response["ok"] is True, response
    result = response["result"]
    assert "standard_schedule" not in result["preview"]
    assert set(result["files"]) == {CONFIG, LEDGER}
    return {name: text.encode("utf-8") for name, text in result["files"].items()}


def _cli_files(store: Path, annual_accrual: str) -> dict[str, bytes]:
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
        annual_accrual,
        "--travel-comp-start",
        "40",
        "--json",
    )
    report = json.loads(result.stdout)
    assert report["action"] == "applied"
    assert report["initialization_mode"] == "manual"
    assert report["pay_period_count"] == 26
    return {name: (store / name).read_bytes() for name in (CONFIG, LEDGER)}


def test_flat_creation_matches_plain_cli_init(tmp_path: Path) -> None:
    phone = _phone_files(annual_accrual=1.25)
    desktop = _cli_files(tmp_path / "plain-cli", "1.25")
    for name, expected_hash in (
        (CONFIG, PLAIN_CONFIG_HASH),
        (LEDGER, "e1dbc5ead5a80600cf2f4cf48e2d46c176fbcf4fcd18e273435fe0ce43336d08"),
    ):
        assert phone[name] == desktop[name], name
        assert sha256(desktop[name]).hexdigest() == expected_hash, name


def test_four_hour_creation_matches_plain_cli_init_byte_for_byte(tmp_path: Path) -> None:
    # The plain CLI byte oracle for a non-six tier: identical config and
    # ledger bytes, no bonus in the final period on either side.
    phone = _phone_files(annual_accrual=4.0)
    desktop = _cli_files(tmp_path / "four-hour-cli", "4")
    assert phone[CONFIG] == desktop[CONFIG]
    assert sha256(desktop[CONFIG]).hexdigest() == "b8fd0d8a44243eeccafecca42146b5d6c7b943d5616c1cfcb3390baab0d4c046"
    assert phone[LEDGER] == desktop[LEDGER]
    assert sha256(desktop[LEDGER]).hexdigest() == "79ba68d344eb700682e527d6b6a9c836f0fdf418bbc809297b52d46c374516ea"
    ledger = json.loads(phone[LEDGER])
    annual = [
        row for row in ledger["transactions"] if row.get("category") == "annual" and row.get("source") == "auto_accrual"
    ]
    assert sum(row["hours"] for row in annual) == 26 * 4.0


def test_six_tier_separates_phone_from_desktop_only_in_the_final_period(tmp_path: Path) -> None:
    # I277: the same six-hour request differs only by the final-period credit.
    # The phone (Android boundary) credits ten; the plain CLI stays flat. The
    # configs are byte-identical — the phone writes no activation year.
    phone = _phone_files(annual_accrual=6.0)
    desktop = _cli_files(tmp_path / "six-hour-cli", "6")
    assert phone[CONFIG] == desktop[CONFIG]
    phone_ledger = json.loads(phone[LEDGER])
    cli_ledger = json.loads(desktop[LEDGER])
    phone_annual = [
        row
        for row in phone_ledger["transactions"]
        if row.get("category") == "annual" and row.get("source") == "auto_accrual"
    ]
    cli_annual = [
        row
        for row in cli_ledger["transactions"]
        if row.get("category") == "annual" and row.get("source") == "auto_accrual"
    ]
    assert sum(row["hours"] for row in phone_annual) == 160.0
    assert phone_annual[-1]["hours"] == 10.0
    assert sum(row["hours"] for row in cli_annual) == 156.0
    assert cli_annual[-1]["hours"] == 6.0
    # Only the one row differs between the two ledgers.
    assert phone_annual[:-1] == cli_annual[:-1]
    phone_copy = json.loads(phone[LEDGER])
    cli_copy = json.loads(desktop[LEDGER])
    for ledger in (phone_copy, cli_copy):
        for row in ledger["transactions"]:
            row.pop("id", None)
            if row.get("category") == "annual" and row.get("source") == "auto_accrual" and row["date"] == "2028-01-08":
                row["hours"] = 6.0
    assert phone_copy == cli_copy
