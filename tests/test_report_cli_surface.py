"""CLI-surface contract for the report companions (Row 8 regression net 3).

The companion command names, flags and output filenames are a preserved
contract: the shared-renderer refactor must not rename, drop, or
re-spell any of them. These tests drive each installed entry point's
--help and assert the required-argument surface survives.
"""

import os
import subprocess
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
VENV_BIN = REPO / ".venv" / "bin"
ENV = {"PATH": f"{VENV_BIN}:{os.environ['PATH']}", "QT_QPA_PLATFORM": "offscreen"}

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


def _help(command: str) -> str:
    result = subprocess.run(
        [str(VENV_BIN / command), "--help"],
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
