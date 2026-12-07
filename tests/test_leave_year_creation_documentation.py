"""Executable README examples and packaging discovery for issue #134."""

import re
from pathlib import Path

import pytest
from typer.testing import CliRunner

from leave_year_support import store
from useorlose.cli import app

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize(
    "text",
    [
        "# Use or Lose",
        "**The CLI** (`use-or-lose`)",
        "**Calendar** (`UseOrLoseCalendar`)",
        "**Analytics** (`UseOrLoseAnalytics`)",
        "Android (in development)",
        "**MCP server** (`use-or-lose-mcp`)",
        "| **1.1.1** |",
        "curl -fsSL https://raw.githubusercontent.com/joshua-guthrie/use-or-lose/master/installer/linux/install.sh",
        "Wiki — Operator Manuals",
        "Wiki — Software Administrator Manual",
        "releases/latest",
    ],
    ids=[f"DOC-{i:03}" for i in range(1, 12)],
)
def test_readme_advertises_and_links_the_documentation(text):
    """The public README is an advertisement; the detailed contract prose
    moved to the GitHub wiki, and every element below must stay present."""
    assert text in (ROOT / "README.md").read_text(encoding="utf-8")


def test_DOC_014_documented_examples_execute_in_isolated_store(tmp_path):
    manual = CliRunner().invoke(
        app,
        [
            "init",
            "--year",
            "2027",
            "--leave-year-start",
            "2027-01-10",
            "--annual-start",
            "120",
            "--sick-start",
            "600",
            "--travel-comp-start",
            "40",
            "--json",
            "--data-dir",
            str(tmp_path / "manual"),
        ],
    )
    assert manual.exit_code == 0, manual.output
    store(tmp_path / "linked")
    for command in (
        ["init", "--from-year", "2026", "--year", "2027", "--preview"],
        ["rollover", "--from-year", "2026", "--to-year", "2027", "--preview"],
    ):
        result = CliRunner().invoke(app, [*command, "--json", "--data-dir", str(tmp_path / "linked")])
        assert result.exit_code == 0, result.output


@pytest.mark.parametrize(
    "command,terms",
    [
        ("init", ["from-year", "manual", "preview", "pay-periods", "expected-fingerprint"]),
        ("carryover-reconcile", ["preview", "repair-openings", "recover", "expected-fingerprint"]),
        ("snapshot", ["year", "data-dir"]),
    ],
    ids=["CLI-001-init", "CLI-001-reconcile", "PKG-003"],
)
def test_cli_help_exposes_modes_and_review_options(command, terms):
    result = CliRunner().invoke(app, [command, "--help"], terminal_width=200, env={"COLUMNS": "200"})
    assert result.exit_code == 0
    # Actions forces colored Rich output, including styling inside option
    # names. Assert the visible help text independently of terminal styling.
    visible_help = re.sub(r"\x1b\[[0-?]*[ -/]*[@-~]", "", result.output)
    for term in terms:
        assert term in visible_help


def test_DOC_015_GUI_help_points_at_the_wiki_manual():
    # The bundled offline help is removed (issue #3); the Help menu opens the
    # wiki manual in the browser instead, so the architecture and the manual
    # URL are the single documented sources.
    from useorlose.project_info import OFFICIAL_USER_MANUAL_URL

    architecture = (ROOT / "docs/ARCHITECTURE.md").read_text(encoding="utf-8")
    main = (ROOT / "src/useorlose_gui/main_window.py").read_text(encoding="utf-8")
    assert OFFICIAL_USER_MANUAL_URL.endswith("/wiki/Operator-Manual-Desktop")
    assert "open_user_manual" in main
    assert "User Manual (online)" in main
    assert "cross_year.py" in architecture and "categories.py" in architecture
    assert "sole canonical ledger writer" in architecture


def test_GUI_025_PKG_005_no_GUI_ledger_writer():
    # New-year workflow and adapter must contain only CLI calls, never raw store
    # access. Settings/report export writes elsewhere in Qt remain legitimate.
    main = (ROOT / "src/useorlose_gui/main_window.py").read_text(encoding="utf-8")
    dialog = main[main.index("class StartYearDialog") : main.index("class SelectMonthDialog")]
    create = main[main.index("    def _ensure_leave_year") : main.index("    def validate_data")]
    backend = (ROOT / "src/useorlose_gui/backend.py").read_text(encoding="utf-8")
    for source in (dialog, create, backend):
        assert "write_json" not in source and "leave_years/" not in source
        assert "write_text" not in source
    assert "self.backend.create_carryover_year" in create
    assert "self.backend.init_year" in create


def test_PKG_001_002_core_modules_are_in_discovered_packages():
    import setuptools

    packages = setuptools.find_packages(where=str(ROOT / "src"))
    assert "useorlose" in packages
    for filename in ("categories.py", "cross_year.py"):
        assert (ROOT / "src/useorlose" / filename).is_file()
