"""Exercise the Calendar entry point against a real CLI and isolated datastore."""

import hashlib
import os
import subprocess
import sysconfig
from datetime import date
from pathlib import Path

import useorlose_gui.app as app_module
import useorlose_gui.main_window as main_window_module
from useorlose_gui.app import main
from useorlose_gui.main_window import MainWindow

FROZEN_TODAY = date(2026, 1, 16)


class FrozenDate(date):
    """The pinned calendar window clock (TEST-129): Jan 16, 2026, the same
    frozen local date the Calendar fixture records."""

    @classmethod
    def today(cls):
        return cls(FROZEN_TODAY.year, FROZEN_TODAY.month, FROZEN_TODAY.day)


def test_calendar_smoke_renders_real_cli_snapshot_without_writing(qapp, tmp_path, monkeypatch):
    # TEST-129: freeze the window's date.today() so the rendered year/month
    # are pinned instead of drifting with the machine clock. This is a test
    # monkeypatch; there is no production clock hook.
    monkeypatch.setattr(main_window_module, "date", FrozenDate)
    windows = []

    class RecordingMainWindow(MainWindow):
        def __init__(self, **kwargs):
            super().__init__(**kwargs)
            windows.append(self)

    monkeypatch.setattr(app_module, "MainWindow", RecordingMainWindow)

    backend = Path(sysconfig.get_path("scripts")) / ("use-or-lose.exe" if os.name == "nt" else "use-or-lose")
    data = tmp_path / "isolated data"
    subprocess.run(
        [
            str(backend),
            "init",
            "--year",
            "2026",
            "--leave-year-start",
            "2026-01-01",
            "--pay-periods",
            "27",
            "--data-dir",
            str(data),
            "--json",
        ],
        check=True,
        capture_output=True,
    )

    def hashes():
        return {
            str(path.relative_to(data)): hashlib.sha256(path.read_bytes()).hexdigest()
            for path in data.rglob("*")
            if path.is_file()
        }

    before = hashes()
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "local"))
    assert main(["--smoke-test", "--backend", str(backend), "--data-dir", str(data)]) == 0
    assert hashes() == before

    # The window really rendered the pinned January 2026, not the host date.
    assert len(windows) == 1
    assert windows[0].today == FROZEN_TODAY
    assert windows[0].year == 2026
    assert windows[0].month == 1
