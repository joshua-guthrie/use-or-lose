"""The `use-or-lose calendar` command and the unified render_calendar (issue #16).

Pins the PNG-by-default contract, the PDF mode's dated default name, the
deprecated `calendar-pdf` alias delegation, and the shared
``render_calendar`` entry point the desktop, CLI and Android all call.

The CLI disk inputs are scratch copies of the pinned fixture's manifest-listed
files (no lock leaf), so every invocation proves a lockless read and never
mutates the committed fixture tree. The direct renderer oracles still parse
the manifest-listed inputs from the fixture directory itself.
"""

from __future__ import annotations

import hashlib
import json
import shutil
from datetime import date
from pathlib import Path

import pytest
from typer.testing import CliRunner

from useorlose.cli import app
from useorlose.render import calendar_pdf_file_name, render_calendar, render_calendar_pdf, render_calendar_png

REPO = Path(__file__).resolve().parents[1]
CALENDAR_FIXTURE = REPO / "android" / "qa" / "fixtures" / "calendar-2026"
CALENDAR_MANIFEST = REPO / "android" / "qa" / "fixtures" / "calendar-2026.manifest.json"
GOLDEN_MANIFEST = REPO / "tests" / "goldens" / "renderer" / "manifest.json"
FROZEN_DAY = "2026-01-16"


def _golden_sha256(entry_id: str) -> str:
    manifest = json.loads(GOLDEN_MANIFEST.read_text(encoding="utf-8"))
    return next(entry["sha256"] for entry in manifest["entries"] if entry["id"] == entry_id)


def _fixture_files() -> dict:
    files: dict = {}
    for path in sorted(CALENDAR_FIXTURE.rglob("*.json")):
        files[path.relative_to(CALENDAR_FIXTURE).as_posix()] = json.loads(path.read_text(encoding="utf-8"))
    return files


def _manifest_files() -> list[str]:
    manifest = json.loads(CALENDAR_MANIFEST.read_text(encoding="utf-8"))
    return sorted(manifest["store"]["files"])


@pytest.fixture()
def calendar_store(tmp_path) -> Path:
    """A scratch copy of the manifest-listed calendar fixture (no lock leaf)."""
    store = tmp_path / "store"
    for relative in _manifest_files():
        destination = store / relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(CALENDAR_FIXTURE / relative, destination)
    assert not (store / ".useorlose.lock").exists()
    return store


class _FrozenDate(date):
    @classmethod
    def today(cls):
        return cls(2026, 1, 16)


@pytest.fixture()
def frozen_calendar_date(monkeypatch):
    from useorlose.commands import calendar as calendar_command

    monkeypatch.setattr(calendar_command, "_date", _FrozenDate)


@pytest.fixture()
def runner(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    return CliRunner()


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


# --- shared library -------------------------------------------------------


def test_render_calendar_defaults_to_png_and_matches_the_month_golden():
    files = _fixture_files()
    data = render_calendar(files, 2026, 1, local_date=FROZEN_DAY)
    assert data.startswith(b"\x89PNG")
    assert _sha256(data) == _golden_sha256("month-2026-01")
    assert render_calendar_png(files, 2026, 1, local_date=FROZEN_DAY) == data


def test_render_calendar_pdf_mode_matches_render_calendar_pdf():
    files = _fixture_files()
    unified = render_calendar(files, 2026, 1, local_date=FROZEN_DAY, format="pdf")
    direct = render_calendar_pdf(files, 2026, 1, local_date=FROZEN_DAY)
    assert unified == direct
    assert _sha256(unified) == _golden_sha256("calendar-pdf")


def test_render_calendar_rejects_unknown_formats():
    files = _fixture_files()
    with pytest.raises(ValueError, match="format"):
        render_calendar(files, 2026, 1, local_date=FROZEN_DAY, format="svg")


def test_calendar_pdf_file_name_is_the_dated_standard():
    assert calendar_pdf_file_name("2026-01-16") == "[2026-01-16] Use or Lose Monthly Leave Calendar.pdf"
    assert calendar_pdf_file_name("2026-01-16 12:00") == "[2026-01-16] Use or Lose Monthly Leave Calendar.pdf"
    with pytest.raises(ValueError, match="ISO date"):
        calendar_pdf_file_name("January 16")


# --- CLI ------------------------------------------------------------------


def test_calendar_defaults_to_png_with_the_month_golden_bytes(runner, frozen_calendar_date, calendar_store):
    result = runner.invoke(app, ["calendar", "--year", "2026", "--month", "1", "--data-dir", str(calendar_store)])
    assert result.exit_code == 0, result.output
    png = Path("use-or-lose-2026-01.png")
    assert png.exists()
    direct = render_calendar(_fixture_files(), 2026, 1, local_date=FROZEN_DAY)
    assert png.read_bytes() == direct
    assert _sha256(png.read_bytes()) == _golden_sha256("month-2026-01")
    # The Rich console may wrap the long path across lines; compare compacted.
    compact = "".join(result.output.split())
    assert f"Created{''.join(str(png.resolve()).split())}" in compact
    # The lockless scratch copy stays lockless: reading created nothing.
    assert not (calendar_store / ".useorlose.lock").exists()


def test_calendar_pdf_writes_the_dated_default_name(runner, frozen_calendar_date, calendar_store):
    result = runner.invoke(
        app,
        ["calendar", "--year", "2026", "--month", "1", "--format", "pdf", "--data-dir", str(calendar_store)],
    )
    assert result.exit_code == 0, result.output
    pdf = Path("[2026-01-16] Use or Lose Monthly Leave Calendar.pdf")
    assert pdf.exists()
    assert _sha256(pdf.read_bytes()) == _golden_sha256("calendar-pdf")
    assert pdf.read_bytes() == render_calendar(_fixture_files(), 2026, 1, local_date=FROZEN_DAY, format="pdf")


def test_calendar_pdf_honors_an_explicit_output_path(runner, frozen_calendar_date, calendar_store):
    result = runner.invoke(
        app,
        [
            "calendar",
            "--year",
            "2026",
            "--month",
            "1",
            "--format",
            "pdf",
            "--output",
            "chosen.pdf",
            "--data-dir",
            str(calendar_store),
        ],
    )
    assert result.exit_code == 0, result.output
    assert Path("chosen.pdf").exists()
    assert not Path("[2026-01-16] Use or Lose Monthly Leave Calendar.pdf").exists()


def test_calendar_pdf_alias_delegates_and_names_the_dated_file(runner, frozen_calendar_date, calendar_store):
    result = runner.invoke(app, ["calendar-pdf", "--year", "2026", "--month", "1", "--data-dir", str(calendar_store)])
    assert result.exit_code == 0, result.output
    assert "deprecated" in result.output
    pdf = Path("[2026-01-16] Use or Lose Monthly Leave Calendar.pdf")
    assert pdf.exists()
    assert _sha256(pdf.read_bytes()) == _golden_sha256("calendar-pdf")


def test_calendar_pdf_alias_honors_output_file(runner, frozen_calendar_date, calendar_store):
    result = runner.invoke(
        app,
        [
            "calendar-pdf",
            "--year",
            "2026",
            "--month",
            "1",
            "--outputFile",
            "alias.pdf",
            "--data-dir",
            str(calendar_store),
        ],
    )
    assert result.exit_code == 0, result.output
    assert "deprecated" in result.output
    assert Path("alias.pdf").exists()
    assert _sha256(Path("alias.pdf").read_bytes()) == _golden_sha256("calendar-pdf")


def test_calendar_monday_first_matches_the_direct_render(runner, frozen_calendar_date, calendar_store):
    result = runner.invoke(
        app,
        [
            "calendar",
            "--year",
            "2026",
            "--month",
            "1",
            "--first-weekday",
            "0",
            "--today",
            FROZEN_DAY,
            "--data-dir",
            str(calendar_store),
        ],
    )
    assert result.exit_code == 0, result.output
    direct = render_calendar(_fixture_files(), 2026, 1, local_date=FROZEN_DAY, first_weekday=0)
    assert Path("use-or-lose-2026-01.png").read_bytes() == direct


def test_calendar_refuses_an_output_inside_the_store(runner, frozen_calendar_date, calendar_store):
    before = _sha256((calendar_store / "leave_years" / "2026.json").read_bytes())
    result = runner.invoke(
        app,
        [
            "calendar",
            "--year",
            "2026",
            "--month",
            "1",
            "--output",
            str(calendar_store / "inside.png"),
            "--data-dir",
            str(calendar_store),
        ],
    )
    assert result.exit_code == 1
    assert "outside the selected leave datastore" in result.output
    assert not (calendar_store / "inside.png").exists()
    assert _sha256((calendar_store / "leave_years" / "2026.json").read_bytes()) == before


def test_calendar_rejects_unknown_format(runner, frozen_calendar_date, calendar_store):
    result = runner.invoke(
        app,
        ["calendar", "--year", "2026", "--month", "1", "--format", "svg", "--data-dir", str(calendar_store)],
    )
    assert result.exit_code == 2
    assert "--format" in result.output
