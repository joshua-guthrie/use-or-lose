"""H-9 / ACCT-007 (D3 + D15): guard comp and travel-comp deadlines.

E12 and the D15 unusual-date confirmation, exercised as real CLI and
Android-bridge cases. All reasons are synthetic; no real names or notes.
"""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

from typer.testing import CliRunner

from android_bridge_support import DAY, LEDGER, bridge_call, cli, file_hashes, freeze_write_clock, put_files
from leave_year_support import store, tree, tx
from useorlose.accounting_settings import accounting_settings_view, plan_accounting_settings
from useorlose.cli import app
from useorlose.config import Config

CONFIG = "config.json"
COMMENT = "Synthetic: travel exigency extension"
# E12: 8 travel hours earned Jan 20, 2026 (PP1 Jan 11-24).
# Standard deadline: Jan 23, 2027 (inclusive), first ineligible Jan 24, 2027.
# Maximum authorized (26 extra periods = 364 days): Jan 22, 2028 (inclusive).
STANDARD_DEADLINE = "2027-01-23"
FIRST_INELIGIBLE = "2027-01-24"
MAXIMUM_DATE = "2028-01-22"
ONE_DAY_OVER = "2028-01-23"
FAR_FUTURE = "2035-01-01"


def _travel_store(base: Path, *, earned="2026-01-20", hours=8.0, id="travel", **extra) -> None:
    return store(base, transactions=[tx(id, earned, "travel_comp", "earned", hours, **extra)])


def _legacy_disabled_config(base: Path) -> None:
    path = base / CONFIG
    config = json.loads(path.read_text(encoding="utf-8"))
    config.setdefault("rules", {}).setdefault("travel_comp", {})["expires"] = False
    path.write_text(json.dumps(config), encoding="utf-8")


def _invoke(args: list[str], base: Path, input: str | None = None, **kwargs):
    result = CliRunner().invoke(app, [*args, "--data-dir", str(base)], input=input, **kwargs)
    return result


def _expirations(base: Path, as_of: str, category: str | None = None):
    arguments = ["expirations", "--year", "2026", "--as-of", as_of, "--json"]
    if category:
        arguments += ["--category", category]
    result = _invoke(arguments, base)
    assert result.exit_code == 0, result.output
    return json.loads(result.output)


def _lot_by_id(report: dict, id: str) -> dict:
    return next(row for row in report["lots"] if row["transaction_id"] == id)


def _data_tree(base: Path) -> dict[str, str]:
    """The store data tree without the coordination lock leaf, which the
    writer keeps by design and the manifest conventions exclude."""
    return {name: digest for name, digest in tree(base).items() if name != ".useorlose.lock"}


# --- E12: the standard deadline and the inclusive last day -------------------


def test_e12_standard_deadline_and_first_ineligible_day(tmp_path):
    _travel_store(tmp_path)
    report = _expirations(tmp_path, STANDARD_DEADLINE, "travel_comp")
    row = _lot_by_id(report, "travel")
    assert row["expiration_date"] == STANDARD_DEADLINE
    assert row["last_eligible_usage_date"] == STANDARD_DEADLINE
    assert row["expiration_effective_date"] == FIRST_INELIGIBLE
    assert row["remaining_hours"] == 8
    assert row["available_hours"] == 8
    assert row["status"] == "active"

    after = _expirations(tmp_path, FIRST_INELIGIBLE, "travel_comp")
    row = _lot_by_id(after, "travel")
    assert row["available_hours"] == 0
    # The disposal lands after the 2026 leave year closes, so it is conveyed
    # by the next year's opening, never posted into the closed year.
    assert row["status"] == "warning"


def test_e12_within_cap_extension_needs_no_confirmation(tmp_path):
    _travel_store(tmp_path)
    config_before = file_hashes(tmp_path, (CONFIG,))
    # CliRunner supplies no stdin: a prompt would abort, so a zero exit code
    # proves the exact-cap date (Jan 22, 2028) is accepted without a pop-up.
    result = _invoke(["expiration-extend", "--id", "travel", "--new-date", MAXIMUM_DATE, "--reason", COMMENT], tmp_path)
    assert result.exit_code == 0, result.output
    saved = json.loads((tmp_path / LEDGER).read_text(encoding="utf-8"))
    lot = next(row for row in saved["transactions"] if row["id"] == "travel")
    assert lot["expiration_date"] == MAXIMUM_DATE
    assert lot["original_expiration_date"] == STANDARD_DEADLINE
    assert lot["expiration_extension_reason"] == COMMENT
    assert lot["expiration_extensions"] == [
        {
            "previous_expiration_date": STANDARD_DEADLINE,
            "new_expiration_date": MAXIMUM_DATE,
            "reason": COMMENT,
            "approved_at": lot["expiration_extensions"][0]["approved_at"],
        }
    ]
    # Only the selected year's file changed; the config stays byte-identical.
    assert file_hashes(tmp_path, (CONFIG,)) == config_before


# --- D15: the unusual-date confirmation --------------------------------------


def test_d15_one_day_over_prompts_and_decline_saves_nothing(tmp_path):
    _travel_store(tmp_path)
    before = _data_tree(tmp_path)
    result = _invoke(
        ["expiration-extend", "--id", "travel", "--new-date", ONE_DAY_OVER, "--reason", COMMENT],
        tmp_path,
        input="n\n",
    )
    assert result.exit_code == 1, result.output
    assert "Nothing was saved." in result.output
    assert "This looks unusual" in result.output
    assert ONE_DAY_OVER in result.output
    # Decline: zero store changes, byte for byte.
    assert _data_tree(tmp_path) == before


def test_d15_far_future_continue_saves_a_normal_user_entered_date(tmp_path):
    _travel_store(tmp_path)
    result = _invoke(
        ["expiration-extend", "--id", "travel", "--new-date", FAR_FUTURE, "--reason", COMMENT],
        tmp_path,
        input="y\n",
    )
    assert result.exit_code == 0, result.output
    saved = json.loads((tmp_path / LEDGER).read_text(encoding="utf-8"))
    lot = next(row for row in saved["transactions"] if row["id"] == "travel")
    # Continue saves the date as a normal user-entered date in the existing
    # fields: the reason note stays a plain comment, with no marker, no new
    # stored field, no schema change.
    assert lot["expiration_date"] == FAR_FUTURE
    assert lot["original_expiration_date"] == STANDARD_DEADLINE
    assert lot["expiration_extension_reason"] == COMMENT
    assert lot["extension_approved_in_leave_year"] == 2026
    assert lot["expiration_extensions"][0]["new_expiration_date"] == FAR_FUTURE
    assert "agency_confirmed" not in json.dumps(lot)
    assert "confirmed" not in lot
    allowed_keys = {
        "id",
        "date",
        "category",
        "direction",
        "hours",
        "status",
        "source",
        "original_expiration_date",
        "expiration_date",
        "expiration_pay_period",
        "expiration_extension_reason",
        "expiration_extended_at",
        "expiration_extensions",
        "extension_approved_in_leave_year",
    }
    assert set(lot) <= allowed_keys

    # Read back: the stored date prevails with the plain unusual/unverified
    # warning, never a fabricated normal federal deadline.
    report = _expirations(tmp_path, "2026-12-23", "travel_comp")
    assert _lot_by_id(report, "travel")["expiration_date"] == FAR_FUTURE
    unusual = [w for w in report["warnings"] if w["code"] == "UNUSUAL_EXPIRATION_DEADLINE"]
    assert len(unusual) == 1 and unusual[0]["transaction_id"] == "travel"


def test_d15_cumulative_second_short_extension_trips_the_cap(tmp_path):
    _travel_store(tmp_path)
    first = _invoke(["expiration-extend", "--id", "travel", "--new-date", MAXIMUM_DATE, "--reason", COMMENT], tmp_path)
    assert first.exit_code == 0, first.output
    # A second short extension (14 days) whose CUMULATIVE total passes the cap
    # is still unusual: the cap is measured from the ORIGINAL standard
    # deadline, never from the latest edited deadline.
    cumulative = "2028-02-05"
    before = _data_tree(tmp_path)
    declined = _invoke(
        ["expiration-extend", "--id", "travel", "--new-date", cumulative, "--reason", COMMENT],
        tmp_path,
        input="n\n",
    )
    assert declined.exit_code == 1, declined.output
    assert _data_tree(tmp_path) == before
    confirmed = _invoke(
        ["expiration-extend", "--id", "travel", "--new-date", cumulative, "--reason", COMMENT],
        tmp_path,
        input="y\n",
    )
    assert confirmed.exit_code == 0, confirmed.output
    saved = json.loads((tmp_path / LEDGER).read_text(encoding="utf-8"))
    lot = next(row for row in saved["transactions"] if row["id"] == "travel")
    assert lot["expiration_date"] == cumulative
    assert lot["original_expiration_date"] == STANDARD_DEADLINE
    assert [event["new_expiration_date"] for event in lot["expiration_extensions"]] == [MAXIMUM_DATE, cumulative]


def test_d15_noninteractive_unusual_date_aborts_without_a_write(tmp_path):
    """No bypass: an unattended caller (no stdin, like the MCP subprocess)
    cannot confirm an unusual date; the command aborts and saves nothing."""
    _travel_store(tmp_path)
    before = _data_tree(tmp_path)
    result = _invoke(["expiration-extend", "--id", "travel", "--new-date", FAR_FUTURE, "--reason", COMMENT], tmp_path)
    assert result.exit_code == 1, result.output
    assert _data_tree(tmp_path) == before


def test_d15_confirmed_unusual_date_does_not_unlock_travel_disable(tmp_path):
    """The Settings refusal is independent of any confirmed unusual date."""
    _travel_store(tmp_path)
    confirmed = _invoke(
        ["expiration-extend", "--id", "travel", "--new-date", FAR_FUTURE, "--reason", COMMENT],
        tmp_path,
        input="y\n",
    )
    assert confirmed.exit_code == 0, confirmed.output
    config = json.loads((tmp_path / CONFIG).read_text(encoding="utf-8"))
    plan = plan_accounting_settings(
        config, {"rules.travel_comp.expires": {"op": "set", "value": False}}, today=date(2026, 12, 23), ledgers={}
    )
    assert plan.errors[0].code == "TRAVEL_EXPIRY_REQUIRED"
    assert plan.updated_config is None


# --- Settings: travel expiry can never be disabled --------------------------


def test_settings_refuse_travel_no_expiry_everywhere(tmp_path):
    _travel_store(tmp_path)
    config = json.loads((tmp_path / CONFIG).read_text(encoding="utf-8"))

    # Desktop planner refusal.
    plan = plan_accounting_settings(
        config, {"rules.travel_comp.expires": {"op": "set", "value": False}}, today=date(2026, 12, 23), ledgers={}
    )
    assert plan.errors[0].code == "TRAVEL_EXPIRY_REQUIRED"
    assert plan.errors[0].field == "rules.travel_comp.expires"
    assert plan.updated_config is None

    # Android maintenance proposal refusal (same planner behind it).
    files = {
        CONFIG: json.dumps(config),
        LEDGER: (tmp_path / LEDGER).read_text(encoding="utf-8"),
    }
    refusal = bridge_call(
        "maintenance",
        "settings_preview",
        files=files,
        today="2026-12-23",
        changes={"rules.travel_comp.expires": {"op": "set", "value": False}},
    )
    assert not refusal["ok"]
    assert refusal["error"]["code"] == "TRAVEL_EXPIRY_REQUIRED"
    assert refusal["error"]["field"] == "rules.travel_comp.expires"

    # Clear-to-default stays available (the default is the compliant True).
    cleared = plan_accounting_settings(
        config, {"rules.travel_comp.expires": {"op": "use_default"}}, today=date(2026, 12, 23), ledgers={}
    )
    assert cleared.errors == []
    assert accounting_settings_view(cleared.updated_config).fields["rules.travel_comp.expires"]["value"] is True

    # Regular comp is a separate category: its expiry flag is still editable.
    comp_off = plan_accounting_settings(
        config, {"rules.comp.expires": {"op": "set", "value": False}}, today=date(2026, 12, 23), ledgers={}
    )
    assert comp_off.errors == []


def test_travel_reenable_review_refuses_retroactive_losses(tmp_path):
    _travel_store(tmp_path)
    _legacy_disabled_config(tmp_path)
    config = json.loads((tmp_path / CONFIG).read_text(encoding="utf-8"))
    ledger = json.loads((tmp_path / LEDGER).read_text(encoding="utf-8"))

    # Re-enabling on a day after the lot's computed deadline would silently
    # create a retroactive recognized loss: refuse.
    refused = plan_accounting_settings(
        config,
        {"rules.travel_comp.expires": {"op": "set", "value": True}},
        today=date(2027, 2, 1),
        ledgers={2026: ledger},
    )
    assert refused.errors[0].code == "TRAVEL_EXPIRY_RETROACTIVE"
    assert refused.updated_config is None

    # With the affected lot reviewed and extended past the new deadline the
    # correction is permitted.
    extended = json.loads((tmp_path / LEDGER).read_text(encoding="utf-8"))
    for row in extended["transactions"]:
        if row["id"] == "travel":
            row["expiration_date"] = "2028-01-22"
            row["expiration_extension_reason"] = COMMENT
    permitted = plan_accounting_settings(
        config,
        {"rules.travel_comp.expires": {"op": "set", "value": True}},
        today=date(2027, 2, 1),
        ledgers={2026: extended},
    )
    assert permitted.errors == []
    assert permitted.updated_config["rules"]["travel_comp"]["expires"] is True

    # Before the deadline (no retroactive loss) the same correction succeeds.
    before_deadline = plan_accounting_settings(
        config,
        {"rules.travel_comp.expires": {"op": "set", "value": True}},
        today=date(2026, 12, 20),
        ledgers={2026: ledger},
    )
    assert before_deadline.errors == []


# --- Compatibility: legacy stores load intact, flagged, never rewritten ------


def test_legacy_disabled_travel_loads_with_warning_and_no_fabrication(tmp_path):
    _travel_store(tmp_path)
    _legacy_disabled_config(tmp_path)
    before = _data_tree(tmp_path)

    report = _expirations(tmp_path, "2026-12-23", "travel_comp")
    # Unavailable, not a fabricated normal deadline: no travel rows, no
    # computed deadline, no disposal - with the plain unusual/unverified
    # warning explaining why.
    assert report["lots"] == []
    warnings = [w for w in report["warnings"] if w["code"] == "TRAVEL_EXPIRY_DISABLED_UNSUPPORTED"]
    assert len(warnings) == 1 and warnings[0]["category"] == "travel_comp"
    # The read never rewrote anything.
    assert _data_tree(tmp_path) == before


def test_legacy_overlimit_unmarked_date_warns_and_keeps_the_date(tmp_path):
    _travel_store(tmp_path, expiration_date=FAR_FUTURE)
    before = _data_tree(tmp_path)

    report = _expirations(tmp_path, "2026-12-23", "travel_comp")
    row = _lot_by_id(report, "travel")
    # The user-entered date is authoritative and known; it is flagged
    # unusual/unverified, never replaced with a computed normal deadline.
    assert row["expiration_date"] == FAR_FUTURE
    assert row["available_hours"] == 8
    unusual = [w for w in report["warnings"] if w["code"] == "UNUSUAL_EXPIRATION_DEADLINE"]
    assert len(unusual) == 1 and unusual[0]["transaction_id"] == "travel"
    assert _data_tree(tmp_path) == before


def test_e08_early_explicit_deadline_is_known_and_disposes_once(tmp_path):
    # E08: 8 travel hours Jan 20 with an explicitly supplied early deadline
    # Feb 6, 2026 - a known date, not an unavailable one.
    _travel_store(tmp_path, expiration_date="2026-02-06")
    before = _data_tree(tmp_path)

    active = _expirations(tmp_path, "2026-02-06", "travel_comp")
    assert _lot_by_id(active, "travel")["available_hours"] == 8
    assert not [w for w in active["warnings"] if w["code"] == "UNUSUAL_EXPIRATION_DEADLINE"]

    settled = _expirations(tmp_path, "2026-02-07", "travel_comp")
    row = _lot_by_id(settled, "travel")
    assert row["available_hours"] == 0
    assert row["status"] == "forfeited"
    assert settled["expired_or_forfeited_this_leave_year"] == 8
    assert _data_tree(tmp_path) == before


def test_regular_comp_is_a_separate_category_not_capped(tmp_path):
    store(tmp_path, transactions=[tx("comp", "2026-01-20", "comp", "earned", 8)])
    # A comp extension far beyond any travel limit needs no confirmation
    # (ordinary comp warn-only; no inferred FLSA/statutory/cash semantics).
    result = _invoke(["expiration-extend", "--id", "comp", "--new-date", FAR_FUTURE, "--reason", COMMENT], tmp_path)
    assert result.exit_code == 0, result.output
    report = _expirations(tmp_path, "2026-12-23", "comp")
    assert _lot_by_id(report, "comp")["expiration_date"] == FAR_FUTURE
    assert not [w for w in report["warnings"] if "UNUSUAL" in w["code"]]


def test_travel_comp_never_pays_out_in_the_calculation(tmp_path):
    store(
        tmp_path,
        transactions=[
            tx("travel", "2026-01-20", "travel_comp", "earned", 8),
            tx("travel-pay", "2026-03-01", "travel_comp", "paid_out", 8),
        ],
    )
    report = _expirations(tmp_path, "2026-03-02", "travel_comp")
    # The payout is not tracked and does not reduce the lot; the engine says
    # so instead of pretending a travel payout happened.
    assert _lot_by_id(report, "travel")["remaining_hours"] == 8
    payouts = [w for w in report["warnings"] if w["code"] == "CONFLICTING_CARRYOVER"]
    assert any("Payout tracking is disabled for travel_comp" in w["message"] for w in payouts)

    # Regular comp keeps its payout tracking (a separate category rule).
    store(
        tmp_path,
        transactions=[
            tx("comp", "2026-01-20", "comp", "earned", 8),
            tx("comp-pay", "2026-03-01", "comp", "paid_out", 8),
        ],
    )
    comp_report = _expirations(tmp_path, "2026-03-02", "comp")
    assert _lot_by_id(comp_report, "comp")["remaining_hours"] == 0
    assert not [w for w in comp_report["warnings"] if "Payout tracking is disabled" in w["message"]]


# --- 27-period and linked-year round trips -----------------------------------


def test_27_period_year_extension_round_trips_as_an_ordinary_extension(tmp_path):
    # LY2023 starts Jan 1 and holds 27 periods (ends Jan 13, 2024).
    source, _ = store(
        tmp_path,
        year=2023,
        start="2023-01-01",
        count=27,
        transactions=[tx("travel", "2023-01-20", "travel_comp", "earned", 8)],
    )
    # Earned Jan 20, 2023 in PP2 (Jan 15-28): standard deadline Jan 27, 2024
    # (mapped into LY2024; the leap day shifts the 364-day walk by one), and
    # the 26-extra-period cap is Jan 25, 2025.
    within = _invoke(["expiration-extend", "--id", "travel", "--new-date", "2025-01-25", "--reason", COMMENT], tmp_path)
    assert within.exit_code == 0, within.output
    over = _invoke(
        ["expiration-extend", "--id", "travel", "--new-date", "2025-01-26", "--reason", COMMENT],
        tmp_path,
        input="n\n",
    )
    assert over.exit_code == 1, over.output
    # The accepted extension reads back as an ordinary extension across the
    # 27-period boundary.
    ledger = json.loads((tmp_path / "leave_years/2023.json").read_text(encoding="utf-8"))
    lot = next(row for row in ledger["transactions"] if row["id"] == "travel")
    assert lot["expiration_date"] == "2025-01-25"
    assert lot["original_expiration_date"] == "2024-01-27"


def test_linked_year_extension_round_trips_and_carried_cap_uses_original_provenance(tmp_path):
    from useorlose.cross_year import apply_creation, creation_plan

    _travel_store(tmp_path)
    confirmed = _invoke(
        ["expiration-extend", "--id", "travel", "--new-date", MAXIMUM_DATE, "--reason", COMMENT], tmp_path
    )
    assert confirmed.exit_code == 0, confirmed.output

    # Carry the year forward: the reviewed reconciliation preserves the
    # extension event and the stored deadline on the derived descendant.
    destination, preview = creation_plan(tmp_path, 2026, 2027)
    apply_creation(tmp_path, destination, preview)
    carried = json.loads((tmp_path / "leave_years/2027.json").read_text(encoding="utf-8"))
    descendant = next(row for row in carried["transactions"] if row.get("source") == "expiration-rollover")
    assert descendant["expiration_date"] == MAXIMUM_DATE
    assert descendant["original_expiration_date"] == STANDARD_DEADLINE
    assert descendant["expiration_extensions"][0]["new_expiration_date"] == MAXIMUM_DATE

    # Extending the carried lot in the successor year measures the cap from
    # the original earning provenance, not the successor opening date.
    over = _invoke(
        ["expiration-extend", "--id", descendant["id"], "--new-date", FAR_FUTURE, "--reason", COMMENT], tmp_path
    )
    assert over.exit_code == 1, over.output


# --- Android maintenance bridge: proposal parity and declined previews --------


def test_bridge_proposal_carries_the_guard_and_writes_nothing(tmp_path, monkeypatch):
    freeze_write_clock(monkeypatch, DAY)
    files = {
        CONFIG: json.dumps(Config().model_dump()),
        LEDGER: json.dumps(
            {
                "leave_year": 2026,
                "leave_year_start": "2026-01-11",
                "leave_year_end": "2027-01-09",
                "pay_period_count": 26,
                "pay_periods": [],
                "transactions": [tx("travel", DAY, "travel_comp", "earned", 2.25)],
            }
        ),
    }
    put_files(tmp_path, files)
    before = file_hashes(tmp_path, (CONFIG, LEDGER))

    proposal = bridge_call(
        "maintenance",
        "expiration_extend",
        files=files,
        config=files[CONFIG],
        year=2026,
        transaction_id="travel",
        new_date=FAR_FUTURE,
        reason=COMMENT,
    )
    assert proposal["ok"], proposal
    preview = proposal["result"]["preview"]
    assert preview["kind"] == "expiration_extend"
    assert preview["unusual"] is True
    # This minimal ledger carries no pay-period table, so the standard
    # deadline anchors on the earning date itself (2026-01-16 + 26 periods)
    # instead of the period end - the documented fallback for carried lots.
    assert preview["standard_deadline"] == "2027-01-15"
    assert preview["maximum_expiration_date"] == "2028-01-14"
    # The proposal returns the candidate files for the UI to hold; the
    # bridge itself wrote nothing - a declined preview publishes zero
    # generations because publication is a separate, user-confirmed step.
    assert set(proposal["result"]["files"]) == {LEDGER}
    assert file_hashes(tmp_path, (CONFIG, LEDGER)) == before

    # Deterministic: the same inputs propose the same candidate bytes.
    repeat = bridge_call(
        "maintenance",
        "expiration_extend",
        files=files,
        config=files[CONFIG],
        year=2026,
        transaction_id="travel",
        new_date=FAR_FUTURE,
        reason=COMMENT,
    )
    assert repeat["result"]["files"] == proposal["result"]["files"]
    assert repeat["result"]["preview"] == preview

    # Within the cap the same surface proposes with unusual=False.
    ordinary = bridge_call(
        "maintenance",
        "expiration_extend",
        files=files,
        config=files[CONFIG],
        year=2026,
        transaction_id="travel",
        new_date="2028-01-14",
        reason=COMMENT,
    )
    assert ordinary["ok"]
    assert ordinary["result"]["preview"]["unusual"] is False
    assert file_hashes(tmp_path, (CONFIG, LEDGER)) == before


def test_bridge_confirmed_apply_matches_cli_bytes(tmp_path, monkeypatch):
    freeze_write_clock(monkeypatch, DAY)
    ledger = {
        "leave_year": 2026,
        "leave_year_start": "2026-01-11",
        "leave_year_end": "2027-01-09",
        "pay_period_count": 26,
        "pay_periods": [],
        "transactions": [tx("travel", DAY, "travel_comp", "earned", 2.25)],
    }
    files = {CONFIG: json.dumps(Config().model_dump()), LEDGER: json.dumps(ledger)}
    put_files(tmp_path, files)

    proposal = bridge_call(
        "maintenance",
        "expiration_extend",
        files=files,
        config=files[CONFIG],
        year=2026,
        transaction_id="travel",
        new_date="2027-06-01",
        reason=COMMENT,
    )
    assert proposal["ok"], proposal
    expected_text = proposal["result"]["files"][LEDGER]
    # The CLI writes the identical bytes when the same proposal is confirmed.
    result = cli(tmp_path, "expiration-extend", "--id", "travel", "--new-date", "2027-06-01", "--reason", COMMENT)
    assert result.exit_code == 0, result.output
    assert (tmp_path / LEDGER).read_bytes() == expected_text.encode("utf-8")
    saved = json.loads(expected_text)
    lot = next(row for row in saved["transactions"] if row["id"] == "travel")
    assert lot["expiration_extensions"][0]["approved_at"] == f"{DAY}T12:00:00"


def test_read_api_expirations_relays_the_guard_warnings(tmp_path):
    from useorlose.read_api import expirations

    _travel_store(tmp_path, expiration_date=FAR_FUTURE)
    files = {
        CONFIG: json.loads((tmp_path / CONFIG).read_text(encoding="utf-8")),
        LEDGER: json.loads((tmp_path / LEDGER).read_text(encoding="utf-8")),
    }
    result = expirations(files, {"year": 2026, "as_of": "2026-12-23"}, local_date="2026-12-23")
    assert result["rows"][0]["expiration_date"] == FAR_FUTURE
    assert any(w["code"] == "UNUSUAL_EXPIRATION_DEADLINE" for w in result["warnings"])
    # The facade replays on a private copy; the caller's store is unchanged.
    assert files[LEDGER]["transactions"][0]["expiration_date"] == FAR_FUTURE


def test_settings_preview_refuses_travel_disable_and_keeps_unrelated_edits(tmp_path):
    _travel_store(tmp_path)
    files = {
        CONFIG: (tmp_path / CONFIG).read_text(encoding="utf-8"),
        LEDGER: (tmp_path / LEDGER).read_text(encoding="utf-8"),
    }
    before = _data_tree(tmp_path)
    refusal = bridge_call(
        "maintenance",
        "settings_preview",
        files=files,
        today="2026-12-23",
        changes={"rules.travel_comp.expires": {"op": "set", "value": False}},
    )
    assert not refusal["ok"]
    assert refusal["error"]["code"] == "TRAVEL_EXPIRY_REQUIRED"
    assert _data_tree(tmp_path) == before

    # A compliant, unrelated settings edit still previews config-only bytes.
    annual = bridge_call(
        "maintenance",
        "settings_preview",
        files=files,
        today="2026-12-23",
        changes={"rules.annual.carryover_limit_hours": {"op": "set", "value": 300}},
    )
    assert annual["ok"]
    assert set(annual["result"]["files"]) == {CONFIG}
    assert _data_tree(tmp_path) == before
