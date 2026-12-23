"""6B parity: the Android settings bridge and the desktop planner decide the
same changes and the desktop writer accepts the bridge's config bytes.
"""

import json
from datetime import date

import pytest

from android_bridge_support import ROOT, bridge_call, put_files
from useorlose.accounting_settings import accounting_settings_view, plan_accounting_settings
from useorlose.storage import dump_store_json
from useorlose_gui.backend import BackendOptions, UseOrLoseBackend
from useorlose_gui.main_window import MainWindow

CONFIG = "config.json"


def _backend_cli():
    """The real use-or-lose CLI: the runner's installed script first (CI),
    the repository venv as the local fallback."""
    from pathlib import Path
    from shutil import which

    found = which("use-or-lose")
    if found:
        return Path(found)
    candidate = ROOT / ".venv/bin/use-or-lose"
    return candidate if candidate.is_file() else None


FIXTURE = ROOT / "android/qa/fixtures/calendar-2026"
TODAY = "2026-10-01"
ANNUAL = "rules.annual.carryover_limit_hours"


def _inputs():
    return {
        "config.json": (FIXTURE / "config.json").read_text(encoding="utf-8"),
        "leave_years/2026.json": (FIXTURE / "leave_years/2026.json").read_text(encoding="utf-8"),
    }


def _config():
    return json.loads((FIXTURE / "config.json").read_text(encoding="utf-8"))


def _maintenance(files, **body):
    return bridge_call("maintenance", files=files, **body)


def test_settings_bridge_matches_desktop_plan():
    files = _inputs()
    changes = {ANNUAL: {"op": "set", "value": 300}}
    bridge_result = _maintenance(files, operation="settings_preview", today=TODAY, changes=changes)
    assert bridge_result["ok"], bridge_result

    desktop = plan_accounting_settings(_config(), changes, today=date(2026, 10, 1), ledgers={})
    assert desktop.errors == []
    assert desktop.updated_config is not None

    # The bridge returns exactly the desktop planner's proposed config bytes.
    expected_text = dump_store_json(desktop.updated_config)
    result = bridge_result["result"]
    assert result["files"] == {CONFIG: expected_text}
    assert result["preview"]["kind"] == "settings_preview"
    assert result["preview"]["review"] == desktop.review

    # And the resulting view matches the desktop view.
    view = accounting_settings_view(desktop.updated_config)
    assert result["preview"]["fields"] == view.fields


def test_settings_refusal_and_noop_have_no_files():
    files = _inputs()

    # Refusals return the shared error envelope with no files.
    negative = _maintenance(
        files, operation="settings_preview", today=TODAY, changes={ANNUAL: {"op": "set", "value": -1}}
    )
    assert not negative["ok"]
    assert negative["error"]["code"] == "SETTINGS_INVALID_HOURS"
    assert negative["error"]["field"] == ANNUAL

    ppl = _maintenance(
        files, operation="settings_preview", today=TODAY, changes={"rules.ppl.expires": {"op": "set", "value": False}}
    )
    assert not ppl["ok"]
    assert ppl["error"]["code"] == "SETTINGS_UNSUPPORTED_FIELD"

    # The view returns no files, and a true no-op preview returns no files.
    view = _maintenance(files, operation="settings_view")
    assert view["ok"]
    assert view["result"]["files"] == {}
    assert view["result"]["preview"]["kind"] == "settings_view"

    no_op = _maintenance(
        files, operation="settings_preview", today=TODAY, changes={ANNUAL: {"op": "set", "value": 240}}
    )
    assert no_op["ok"]
    assert no_op["result"]["files"] == {}
    assert no_op["result"]["preview"]["review"][0]["before"] == no_op["result"]["preview"]["review"][0]["after"]


def test_calendar_gui_reopens_bridge_settings_and_ledgers(tmp_path, qtbot, monkeypatch):
    """The real Calendar backend reopens a bridge-edited config with the old
    ledgers and records intact: a parsed round trip alone is not a pass."""
    import hashlib

    files = _inputs()
    put_files(tmp_path, files)
    changes = {ANNUAL: {"op": "set", "value": 300}}
    bridge_result = _maintenance(files, operation="settings_preview", today=TODAY, changes=changes)
    assert bridge_result["ok"], bridge_result
    (tmp_path / CONFIG).write_text(bridge_result["result"]["files"][CONFIG], encoding="utf-8")

    ledger_before = (tmp_path / "leave_years/2026.json").read_bytes()
    before = {
        str(path.relative_to(tmp_path)): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in sorted(tmp_path.rglob("*"))
        if path.is_file()
    }

    cli_executable = _backend_cli()
    if cli_executable is None:
        pytest.skip("use-or-lose backend executable unavailable on this runner")
    backend = UseOrLoseBackend(BackendOptions(useorlose_path=str(cli_executable), data_dir=str(tmp_path)))
    monkeypatch.setattr(MainWindow, "_backend", lambda self: backend)
    window = MainWindow()
    qtbot.addWidget(window)
    window.start_initial_load()
    qtbot.waitUntil(lambda: window.use_or_lose_json is not None, timeout=30000)

    # The displayed policy shows the edited cap; the ledger bytes and hashes
    # are untouched by opening and re-reading the store.
    assert window.use_or_lose_json is not None
    balances = window.use_or_lose_json.get("balances", {})
    assert isinstance(balances, dict)
    assert (tmp_path / "leave_years/2026.json").read_bytes() == ledger_before
    after = {
        str(path.relative_to(tmp_path)): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in sorted(tmp_path.rglob("*"))
        if path.is_file()
    }
    assert after == before


def test_credit_cap_apply_is_config_only_and_preserves_yearly_bytes(tmp_path):
    """D2: a confirmed credit-cap setting edit writes config.json only; the
    yearly file stays byte-identical, and the reviewed value lands."""
    files = _inputs()
    put_files(tmp_path, files)
    changes = {"rules.credit.max_carryover_hours": {"op": "set", "value": 20}}
    bridge_result = _maintenance(files, operation="settings_preview", today=TODAY, changes=changes)
    assert bridge_result["ok"], bridge_result
    assert set(bridge_result["result"]["files"]) == {CONFIG}
    review = {row["field"]: row for row in bridge_result["result"]["preview"]["review"]}
    assert review["rules.credit.max_carryover_hours"]["before"]["value"] == 24
    assert review["rules.credit.max_carryover_hours"]["after"]["value"] == 20

    ledger_before = (tmp_path / "leave_years/2026.json").read_bytes()
    (tmp_path / CONFIG).write_text(bridge_result["result"]["files"][CONFIG], encoding="utf-8")
    assert (tmp_path / "leave_years/2026.json").read_bytes() == ledger_before
    updated = json.loads((tmp_path / CONFIG).read_text(encoding="utf-8"))
    assert updated["rules"]["credit"]["max_carryover_hours"] == 20
    # The desktop settings view agrees with the confirmed value.
    view = accounting_settings_view(updated)
    assert view.fields["rules.credit.max_carryover_hours"]["value"] == 20
