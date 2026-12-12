"""CLI-surface contract for the report companions (Row 8 regression net 3).

The companion command names, flags and output filenames are a preserved
contract: the shared-renderer refactor must not rename, drop, or
re-spell any of them. These tests drive each installed entry point's
--help and assert the required-argument surface survives.
"""

import os
import shutil
import subprocess
import sysconfig
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
# Console scripts are installed next to the interpreter that installed the
# package: a developer venv's bin/, or the runner Python's bin/Scripts on CI
# (the CI workflow does `pip install -e ".[dev]"` without creating a repo
# .venv). Resolve from sysconfig instead of hard-coding a local venv path.
SCRIPTS_DIR = Path(sysconfig.get_path("scripts"))
ENV = {
    "PATH": os.pathsep.join((str(SCRIPTS_DIR), os.environ.get("PATH", ""))),
    "QT_QPA_PLATFORM": "offscreen",
}

BALANCE_COMMANDS = [
    "AnnualLeaveChartForTheYear",
    "SickLeaveChartForTheYear",
    "CreditHoursChartForTheYear",
    "CompTimeChartForTheYear",
    "TravelCompChartForTheYear",
    "TimeOffAwardChartForTheYear",
]

COMPARISON_COMMANDS = [
    "AnnualLeaveYearlyComparison",
    "SickLeaveYearlyComparison",
    "CreditHoursYearlyComparison",
    "CompTimeYearlyComparison",
    "TravelCompYearlyComparison",
    "TimeOffAwardYearlyComparison",
    "OvertimeYearlyComparison",
]


def _command_path(command: str) -> Path:
    found = shutil.which(command, path=str(SCRIPTS_DIR))
    if found is None:
        raise AssertionError(
            f"console script {command!r} not found in {SCRIPTS_DIR}. "
            "Install the package (`pip install -e '.[dev]'`) with the same "
            "interpreter that runs pytest."
        )
    return Path(found)


def _help(command: str) -> str:
    result = subprocess.run(
        [str(_command_path(command)), "--help"],
        cwd=REPO,
        env=ENV,
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert result.returncode == 0, f"{command} --help failed:\n{result.stderr}"
    return result.stdout


@pytest.mark.parametrize("command", BALANCE_COMMANDS)
def test_balance_companion_requires_output_file(command):
    help_text = _help(command)
    assert "--outputFile" in help_text
    assert "--data-dir" in help_text


@pytest.mark.parametrize("command", COMPARISON_COMMANDS)
def test_comparison_companion_keeps_its_flags(command):
    help_text = _help(command)
    assert "--outputFile" in help_text
    assert "--as-of" in help_text


def test_month_graphic_keeps_its_flag_surface():
    help_text = _help("UseOrLoseMonthReportGraphic")
    for flag in ("--outputFile", "--year", "--month", "--resolution", "--data-dir", "--overwrite", "--version"):
        assert flag in help_text, flag


def test_calendar_pdf_surface_is_pinned():
    """The additive `use-or-lose calendar-pdf` command ships with 8A2.

    Its exact surface is fixed by the renderer plan: --year, --month,
    --outputFile, --data-dir, --first-weekday, --today.
    """
    help_text = _help_useorlose("calendar-pdf")
    for flag in ("--year", "--month", "--outputFile", "--data-dir", "--first-weekday", "--today"):
        assert flag in help_text, flag


def test_calendar_surface_is_pinned():
    """The `use-or-lose calendar` command (issue #16) defaults to PNG.

    Its surface: --year, --month, --format (png|pdf, default png), --output,
    --data-dir, --first-weekday, --today. The deprecated calendar-pdf alias
    keeps its own spelling and delegates to --format pdf.
    """
    help_text = _help_useorlose("calendar")
    for flag in ("--year", "--month", "--format", "--output", "--data-dir", "--first-weekday", "--today"):
        assert flag in help_text, flag
    assert "--format" in help_text and "png" in help_text and "pdf" in help_text


def _help_useorlose(subcommand: str) -> str:
    import subprocess as sp

    result = sp.run(
        [str(SCRIPTS_DIR / "use-or-lose"), subcommand, "--help"],
        cwd=REPO,
        env=ENV,
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert result.returncode == 0, f"use-or-lose {subcommand} --help failed:\n{result.stderr}"
    return result.stdout
