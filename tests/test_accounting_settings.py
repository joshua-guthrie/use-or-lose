"""The shared accounting-settings validator (6B): the B1/B2/B3 host inputs.

Drives ``accounting_settings_view`` and ``plan_accounting_settings``
directly on disposable config/ledger copies; no store write or bridge call
happens here.
"""

import json
from copy import deepcopy
from datetime import date
from pathlib import Path

from typer.testing import CliRunner

from leave_year_support import store, tree
from useorlose.accounting_settings import accounting_settings_view, plan_accounting_settings
from useorlose.cli import app
from useorlose.locking import datastore_lock
from useorlose.storage import write_json

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / "android/qa/fixtures/calendar-2026"
TODAY = date(2026, 10, 1)

ANNUAL = "rules.annual.carryover_limit_hours"
SICK = "rules.sick.carryover_limit_hours"
CREDIT = "rules.credit.max_carryover_hours"


def _config():
    return json.loads((FIXTURE / "config.json").read_text(encoding="utf-8"))


def _plan(config, changes, ledgers=None):
    return plan_accounting_settings(deepcopy(config), changes, today=TODAY, ledgers=ledgers or {})


def test_increment_change_ordinary_edit_and_backup_restore_keep_historical_precision(tmp_path):
    source, restored = tmp_path / "source", tmp_path / "restored"
    _, config = store(source)
    runner = CliRunner()

    def cli(base, *args, ok=True):
        result = runner.invoke(app, [*args, "--data-dir", str(base)])
        assert (result.exit_code == 0) == ok, result.output
        return result.output

    parental = ("--category", "fmla", "--used", "0.25")
    cli(source, "add", "--date", "2026-03-04", *parental)
    year = source / "leave_years/2026.json"
    before_settings = year.read_bytes()
    original = next(row for row in json.loads(before_settings)["transactions"] if row["category"] == "fmla")
    settings = _plan(config, {"defaults.time_increment_hours": {"op": "set", "value": 0.5}})
    assert not settings.errors
    with datastore_lock(source):
        write_json(source / "config.json", settings.updated_config)
    assert year.read_bytes() == before_settings

    ordinary = ("--category", "annual", "--used", "1")
    cli(source, "add", "--date", "2026-03-05", *ordinary)
    assert original in json.loads(year.read_bytes())["transactions"]
    before_refusal = tree(source)
    assert "INVALID_PARENTAL_HOURS" in cli(source, "add", "--date", "2026-03-06", *parental, ok=False)
    correction = ("correct", "--id", original["id"], "--hours", "0.25", "--reason", "Review")
    assert "INVALID_PARENTAL_HOURS" in cli(source, *correction, "--date", "2026-03-07", ok=False)
    assert tree(source) == before_refusal
    cli(source, "validate", "--json")

    backup = tmp_path / "backup.json"
    cli(source, "export-data", "--output", str(backup))
    cli(restored, "import-data", "--input", str(backup))
    assert (restored / "leave_years/2026.json").read_bytes() == year.read_bytes()
    assert json.loads((restored / "config.json").read_bytes())["defaults"]["time_increment_hours"] == 0.5
    cli(restored, "add", "--date", "2026-03-08", *ordinary)
    cli(restored, *correction)  # No date, category, direction or hours change.
    cli(restored, "validate", "--json")

    # A settings-only restore is also allowed over existing historical rows.
    settings_backup = tmp_path / "settings.json"
    settings_backup.write_text(json.dumps({"schema_version": 1, "config": settings.updated_config, "leave_years": {}}))
    retained_year = (restored / "leave_years/2026.json").read_bytes()
    # Restore onto a datastore with a distinct config to exercise revalidation.
    with datastore_lock(restored):
        write_json(restored / "config.json", config)
    cli(restored, "import-data", "--input", str(settings_backup), "--overwrite")
    assert (restored / "leave_years/2026.json").read_bytes() == retained_year


def test_supported_paths_and_defaults():
    config = _config()
    view = accounting_settings_view(config)
    # Every frozen field is projected with an origin.
    expected = {
        ANNUAL,
        SICK,
        CREDIT,
        "rules.comp.expires",
        "rules.travel_comp.expires",
        "rules.restored_annual.expires",
        "rules.time_off_award.expires",
        "rules.comp.allow_extension",
        "rules.travel_comp.allow_extension",
        "rules.restored_annual.allow_extension",
        "rules.time_off_award.allow_extension",
        "defaults.normal_workdays",
        "defaults.workday_start",
        "defaults.workday_end",
        "defaults.lunch_start",
        "defaults.lunch_end",
        "defaults.time_increment_hours",
        "defaults.annual_leave_accrual_hours",
        "defaults.sick_leave_accrual_hours",
        "rules.fmla.history_complete_from",
        "rules.annual.standard_schedule_from_leave_year",
    }
    assert set(view.fields) == expected
    # The frozen defaults show through when no override exists.
    assert view.fields[ANNUAL]["value"] == 240
    assert view.fields[SICK]["value"] is None
    assert view.fields[CREDIT]["value"] == 24
    assert view.fields["defaults.time_increment_hours"]["value"] == 0.25
    assert view.fields["defaults.annual_leave_accrual_hours"]["value"] == 6
    assert view.fields["defaults.sick_leave_accrual_hours"]["value"] == 4
    assert view.fields["rules.fmla.history_complete_from"]["value"] is None
    # The standard-schedule profile is off (legacy flat accrual) until the
    # owner records a covered leave year (D1).
    assert view.fields["rules.annual.standard_schedule_from_leave_year"] == {
        "value": None,
        "origin": "default",
    }

    # PPL and unknown policy are not editable.
    ppl = _plan(config, {"rules.ppl.expires": {"op": "set", "value": False}})
    assert ppl.errors[0].code == "SETTINGS_UNSUPPORTED_FIELD"
    unknown = _plan(config, {"rules.unknown.field": {"op": "set", "value": 1}})
    assert unknown.errors[0].code == "SETTINGS_UNSUPPORTED_FIELD"


def test_cap_clear_presence_matrix():
    config = _config()
    config["rules"]["annual"]["carryover_limit_hours"] = 300
    config["rules"]["sick"]["carryover_limit_hours"] = 120

    # Untouched fields stay put; use_default deletes only the leaf.
    plan = _plan(config, {ANNUAL: {"op": "use_default"}})
    assert plan.errors == []
    assert "carryover_limit_hours" not in plan.updated_config["rules"]["annual"]
    assert plan.updated_config["rules"]["sick"]["carryover_limit_hours"] == 120
    # The review shows the effective default and the origin change.
    row = next(item for item in plan.review if item["field"] == ANNUAL)
    assert row["before"] == {"value": 300, "origin": "override"}
    assert row["after"] == {"value": 240, "origin": "default"}

    # no_cap writes explicit null only for sick; set never accepts null.
    sick_plan = _plan(config, {SICK: {"op": "no_cap"}})
    assert sick_plan.updated_config["rules"]["sick"]["carryover_limit_hours"] is None
    assert "carryover_limit_hours" in sick_plan.updated_config["rules"]["sick"]
    annual_no_cap = _plan(config, {ANNUAL: {"op": "no_cap"}})
    assert annual_no_cap.errors[0].code == "SETTINGS_INVALID_ACTION"
    annual_null = _plan(config, {ANNUAL: {"op": "set", "value": None}})
    assert annual_null.errors[0].code == "SETTINGS_INVALID_HOURS"

    # Zero is a value, not a reset alias; blank/nonnumeric/negative refuse.
    zero = _plan(config, {CREDIT: {"op": "set", "value": 0}})
    assert zero.errors == []
    assert zero.updated_config["rules"]["credit"]["max_carryover_hours"] == 0
    for bad in (-1, "300", True):
        refused = _plan(config, {ANNUAL: {"op": "set", "value": bad}})
        assert refused.errors[0].code == "SETTINGS_INVALID_HOURS", bad

        # Missing paths stay untouched; an absent leaf is not created by a clear.
        absent = _plan(
            config,
            {"rules.fmla.history_complete_from": {"op": "use_default"}, ANNUAL: {"op": "set", "value": 300}},
        )
        assert absent.errors == []
        assert "history_complete_from" not in absent.updated_config["rules"]["fmla"]
        assert absent.updated_config["rules"]["annual"]["carryover_limit_hours"] == 300


def test_credit_cap_is_the_sole_cap_with_24_default_and_strict_values():
    """D2: max_carryover_hours is the only credit cap. Missing means 24.0 h;
    a finite nonnegative number (zero included) is the only accepted value;
    bool, null, NaN and bad strings refuse; and only sick may have no cap."""
    config = _config()
    view = accounting_settings_view(config)
    assert view.fields[CREDIT] == {"value": 24, "origin": "override"}

    # Missing → 24.0 h default (origin: default).
    defaulted = deepcopy(config)
    defaulted["rules"]["credit"].pop("max_carryover_hours")
    assert accounting_settings_view(defaulted).fields[CREDIT] == {"value": 24, "origin": "default"}

    # The credit cap cannot be removed; clear-to-default is the reset.
    no_cap = _plan(config, {CREDIT: {"op": "no_cap"}})
    assert no_cap.errors[0].code == "SETTINGS_INVALID_ACTION"
    cleared = _plan(config, {CREDIT: {"op": "use_default"}})
    assert cleared.errors == []
    assert "max_carryover_hours" not in cleared.updated_config["rules"]["credit"]
    assert accounting_settings_view(cleared.updated_config).fields[CREDIT] == {"value": 24, "origin": "default"}

    # Finite nonnegative numbers are accepted, including zero and fractions.
    for good, expected in [(0, 0), (10, 10), (24.5, 24.5)]:
        plan = _plan(config, {CREDIT: {"op": "set", "value": good}})
        assert plan.errors == [], good
        assert plan.updated_config["rules"]["credit"]["max_carryover_hours"] == expected
        # The review confirms the signed value on every save.
        row = next(item for item in plan.review if item["field"] == CREDIT)
        assert row["after"] == {"value": expected, "origin": "override"}

    # bool, null, NaN/infinity, strings, and negatives all refuse.
    for bad in (True, False, None, float("nan"), float("inf"), "300", "", -1):
        refused = _plan(config, {CREDIT: {"op": "set", "value": bad}})
        assert refused.errors[0].code == "SETTINGS_INVALID_HOURS", bad
        assert refused.updated_config is None, bad


def test_expiration_policy_conflicts():
    config = _config()

    # Enabling time-off award expiry without a duration fails.
    award_on = _plan(config, {"rules.time_off_award.expires": {"op": "set", "value": True}})
    assert award_on.errors[0].code == "SETTINGS_CONFLICT"
    assert award_on.updated_config is None

    # With an imported 30-day duration it succeeds.
    config["rules"]["time_off_award"]["expiration_days_after_earned"] = 30
    config["rules"]["time_off_award"]["expiration_action"] = "expire"
    award_ok = _plan(config, {"rules.time_off_award.expires": {"op": "set", "value": True}})
    assert award_ok.errors == []
    assert award_ok.updated_config["rules"]["time_off_award"]["expires"] is True

    # Disabling comp extensions is refused while a verified ledger carries an
    # approved extension on an effective comp lot.
    ledger = json.loads((FIXTURE / "leave_years/2026.json").read_text(encoding="utf-8"))
    ledger["transactions"].append(
        {
            "id": "comp-extended",
            "date": "2026-06-01",
            "category": "comp",
            "direction": "earned",
            "hours": 8,
            "status": "worked",
            "source": "manual",
            "expiration_date": "2027-09-30",
            "expiration_extension_reason": "Approved fixture extension",
        }
    )
    disabled = _plan(
        config,
        {"rules.comp.allow_extension": {"op": "set", "value": False}},
        ledgers={2026: ledger},
    )
    assert disabled.errors[0].code == "SETTINGS_CONFLICT"
    assert disabled.updated_config is None

    # Without the extended lot the same flag change succeeds.
    plain_ledger = json.loads((FIXTURE / "leave_years/2026.json").read_text(encoding="utf-8"))
    enabled = _plan(
        config,
        {"rules.comp.allow_extension": {"op": "set", "value": False}},
        ledgers={2026: plain_ledger},
    )
    assert enabled.errors == []
    assert enabled.updated_config["rules"]["comp"]["allow_extension"] is False


def test_tour_accrual_increment_and_history_validation():
    config = _config()

    # A partial schedule edit creating a clock conflict refuses.
    conflict = _plan(config, {"defaults.workday_end": {"op": "set", "value": "10:00"}})
    assert conflict.errors[0].code == "SETTINGS_CONFLICT"

    # A valid tour change passes and leaves the other clocks alone.
    ok = _plan(config, {"defaults.workday_end": {"op": "set", "value": "15:00"}})
    assert ok.errors == []
    assert ok.updated_config["defaults"]["workday_end"] == "15:00"
    assert ok.updated_config["defaults"]["lunch_end"] == "12:00"

    # Invalid clock syntax refuses with the tour code.
    bad_clock = _plan(config, {"defaults.workday_start": {"op": "set", "value": "7:00"}})
    assert bad_clock.errors[0].code == "SETTINGS_INVALID_TOUR"

    # Increment must be a positive finite number.
    for bad in (0, -0.25, "0.25"):
        refused = _plan(config, {"defaults.time_increment_hours": {"op": "set", "value": bad}})
        assert refused.errors[0].code in {"SETTINGS_INVALID_HOURS", "SETTINGS_INVALID_ACTION"}, bad

    # History start must be a real date no later than today.
    future = _plan(config, {"rules.fmla.history_complete_from": {"op": "set", "value": "2027-01-01"}})
    assert future.errors[0].code == "SETTINGS_INVALID_HISTORY_START"
    malformed = _plan(config, {"rules.fmla.history_complete_from": {"op": "set", "value": "2026-13-01"}})
    assert malformed.errors[0].code == "SETTINGS_INVALID_HISTORY_START"
    valid = _plan(config, {"rules.fmla.history_complete_from": {"op": "set", "value": "2026-06-01"}})
    assert valid.errors == []
    assert valid.updated_config["rules"]["fmla"]["history_complete_from"] == "2026-06-01"


def test_untouched_legacy_and_nested_fields_preserved():
    config = _config()
    config["defaults"]["unknown_default_key"] = {"nested": None}
    config["rules"]["annual"]["unknown_annual_key"] = "keep"
    config["rules"]["unknown_category"] = {"opaque": [1, 2, 3], "null_value": None}
    config["user"] = {"timezone": "America/New_York"}
    config["rules"]["fmla"]["weekly_hours"] = 20

    plan = _plan(config, {ANNUAL: {"op": "set", "value": 320}})
    assert plan.errors == []
    updated = plan.updated_config
    assert updated["defaults"]["unknown_default_key"] == {"nested": None}
    assert updated["rules"]["annual"]["unknown_annual_key"] == "keep"
    assert updated["rules"]["unknown_category"] == {"opaque": [1, 2, 3], "null_value": None}
    assert updated["user"]["timezone"] == "America/New_York"
    assert updated["rules"]["fmla"]["weekly_hours"] == 20
    assert updated["rules"]["annual"]["carryover_limit_hours"] == 320

    # A true no-op plans nothing and returns no updated config; the review
    # row still appears with identical before/after entries.
    no_op = _plan(config, {ANNUAL: {"op": "set", "value": 240}})
    assert no_op.errors == []
    assert no_op.updated_config is None
    assert len(no_op.review) == 1
    assert no_op.review[0]["before"] == no_op.review[0]["after"]
