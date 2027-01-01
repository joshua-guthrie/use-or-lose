"""Issue #225: the GUI and CLI+MCP installer products split cleanly.

Covers the C1 optional-extra contract (the MCP SDK leaves the base
dependencies; the launcher reports a friendly error without it) and the C2
suite mechanics: manifest suite membership, suite-scoped target selection,
the collect_all exclusion of useorlose.mcp, per-suite build-venv extras,
suite-scoped bundle validation, Linux wrappers, the CLI+MCP bootstrap path,
and the per-product NSIS required-entry-point checks.
"""

from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tomllib
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[1]
PACKAGE_PATH = ROOT / "installer" / "package.py"
ENGINE_PATH = ROOT / "scripts" / "lib" / "common" / "installer_engine.py"
HELPER_PATH = ROOT / "scripts" / "lib" / "common" / "linux_installer_helper.py"
MANIFEST_PATH = ROOT / "scripts" / "lib" / "common" / "application_manifest.toml"
BOOTSTRAP = ROOT / "installer" / "linux" / "install.sh"
NSIS_SCRIPT = ROOT / "installer" / "windows" / "UseOrLose.nsi"

CHART_COMPANIONS = [
    "AnnualLeaveChartForTheYear",
    "SickLeaveChartForTheYear",
    "CreditHoursChartForTheYear",
    "CompTimeChartForTheYear",
    "TravelCompChartForTheYear",
    "TimeOffAwardChartForTheYear",
    "AnnualLeaveYearlyComparison",
    "SickLeaveYearlyComparison",
    "CreditHoursYearlyComparison",
    "CompTimeYearlyComparison",
    "TravelCompYearlyComparison",
    "TimeOffAwardYearlyComparison",
    "OvertimeYearlyComparison",
    "UseOrLoseMonthReportGraphic",
]


def _load_module(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def _engine(module):
    engine = module.InstallerEngine.__new__(module.InstallerEngine)
    engine.repo_root = ROOT
    engine.log = lambda message: None
    return engine


def _manifest() -> dict:
    return tomllib.loads(MANIFEST_PATH.read_text(encoding="utf-8"))


def _members(name: str) -> set[str]:
    declared = _manifest()[name]["suite"]
    return set(declared) if isinstance(declared, list) else {declared}


def _fake_suite_bundle(module, root: Path, suite: str, version: str = "1.2.1.1") -> Path:
    """A minimal executable bundle containing exactly one suite's scripts."""
    bundle = root / "useorlose-Ubuntu"
    bundle.mkdir(parents=True)
    for command in module.project_scripts(suite):
        executable = bundle / command
        executable.write_text(
            f"#!/usr/bin/env bash\nif [[ ${{1:-}} == --version ]]; then echo 'useorlose {version}'; else echo help; fi\n",
            encoding="utf-8",
        )
        executable.chmod(0o755)
    (bundle / "_internal").mkdir()
    (bundle / "_internal" / "runtime.dat").write_bytes(b"embedded runtime")
    return bundle


# ---------------------------------------------------------------------------
# C1 - the MCP SDK is an optional extra and the launcher says so.
# ---------------------------------------------------------------------------


def test_mcp_sdk_is_an_optional_extra_only() -> None:
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    dependencies = "\n".join(project["dependencies"]).lower()

    assert "mcp==" not in dependencies
    assert project["optional-dependencies"]["mcp"] == ["mcp==2.3.0"]
    assert "use-or-lose[mcp]" in project["optional-dependencies"]["dev"]
    # The pinned dev-extra composition is unchanged around the addition.
    assert "use-or-lose[gui,test,build]" in project["optional-dependencies"]["dev"]


BLOCKER = """\
import importlib.abc
import sys

BLOCKED = ("mcp", "mcp_types", "jsonschema", "jsonschema_specifications")


class _MissingSdk(importlib.abc.MetaPathFinder):
    def find_spec(self, fullname, path=None, target=None):
        if fullname in BLOCKED or any(fullname.startswith(f"{name}.") for name in BLOCKED):
            raise ModuleNotFoundError(f"No module named {fullname!r}", name=fullname)
        return None


sys.meta_path.insert(0, _MissingSdk())
"""


def test_mcp_launcher_reports_a_friendly_error_without_the_sdk(tmp_path) -> None:
    blocker_dir = tmp_path / "blocker"
    blocker_dir.mkdir()
    (blocker_dir / "sitecustomize.py").write_text(BLOCKER, encoding="utf-8")
    env = {**os.environ, "PYTHONPATH": os.pathsep.join([str(blocker_dir), str(ROOT / "src")])}

    for args in (["--version"], ["--inventory"], []):
        result = subprocess.run(
            [sys.executable, "-m", "useorlose.mcp", *args],
            text=True,
            capture_output=True,
            env=env,
            check=False,
        )
        assert result.returncode == 1, result.stderr
        assert result.stdout == ""
        assert "Use or Lose MCP server requires the optional 'mcp' dependency." in result.stderr
        assert 'pip install "use-or-lose[mcp]"' in result.stderr


def test_mcp_launcher_version_and_inventory_work_with_the_sdk() -> None:
    env = {**os.environ, "PYTHONPATH": str(ROOT / "src")}
    version = (ROOT / "VERSION").read_text(encoding="utf-8").strip()

    result = subprocess.run(
        [sys.executable, "-m", "useorlose.mcp", "--version"],
        text=True,
        capture_output=True,
        env=env,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == f"use-or-lose-mcp {version}"

    inventory = subprocess.run(
        [sys.executable, "-m", "useorlose.mcp", "--inventory"],
        text=True,
        capture_output=True,
        env=env,
        check=False,
    )
    assert inventory.returncode == 0, inventory.stderr
    assert "tools" in json.loads(inventory.stdout)


# ---------------------------------------------------------------------------
# C2 - manifest membership and target selection.
# ---------------------------------------------------------------------------


def test_manifest_declares_exact_suite_membership() -> None:
    manifest = _manifest()
    pyproject = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    scripts = set(pyproject["project"]["scripts"])

    assert set(manifest) == scripts
    gui = {name for name in scripts if "gui" in _members(name)}
    cli_mcp = {name for name in scripts if "cli-mcp" in _members(name)}

    assert gui == {"use-or-lose", "UseOrLoseCalendar", "UseOrLoseAnalytics", *CHART_COMPANIONS}
    assert cli_mcp == {"use-or-lose", "use-or-lose-mcp", *CHART_COMPANIONS}
    # The challenger's finding: removing the launcher alone cannot prove SDK
    # absence, so the CLI target must exclude useorlose.mcp explicitly.
    assert manifest["use-or-lose"]["excludes"] == ["useorlose.mcp"]
    assert "excludes" not in manifest["use-or-lose-mcp"]


def test_project_scripts_returns_each_suites_commands() -> None:
    module = _load_module("mcp_split_packaging", PACKAGE_PATH)

    gui = module.project_scripts("gui")
    cli_mcp = module.project_scripts("cli-mcp")
    assert set(gui) == {"use-or-lose", "UseOrLoseCalendar", "UseOrLoseAnalytics", *CHART_COMPANIONS}
    assert set(cli_mcp) == {"use-or-lose", "use-or-lose-mcp", *CHART_COMPANIONS}
    assert set(gui) | set(cli_mcp) == set(module.project_scripts())
    with pytest.raises(module.PackagingError, match="Unknown packaging suite"):
        module.project_scripts("mobile")


def test_engine_selects_only_the_requested_suites_targets() -> None:
    module = _load_module("mcp_split_engine", ENGINE_PATH)
    engine = _engine(module)

    gui_names = [target.name for target in engine._load_targets("gui")]
    cli_names = [target.name for target in engine._load_targets("cli-mcp")]

    assert "use-or-lose-mcp" not in gui_names
    assert "UseOrLoseCalendar" in gui_names and "UseOrLoseAnalytics" in gui_names
    assert "use-or-lose-mcp" in cli_names
    assert "UseOrLoseCalendar" not in cli_names and "UseOrLoseAnalytics" not in cli_names
    assert all(name in gui_names for name in CHART_COMPANIONS)
    assert all(name in cli_names for name in CHART_COMPANIONS)
    assert "use-or-lose" in gui_names and "use-or-lose" in cli_names
    with pytest.raises(module.InstallerError, match="No packaging targets selected"):
        engine._load_targets("mobile")


def test_suite_config_excludes_mcp_sdk_only_from_the_gui_suite(tmp_path) -> None:
    module = _load_module("mcp_split_engine_config", ENGINE_PATH)
    engine = _engine(module)

    def write_config(suite: str) -> dict:
        targets = engine._load_targets(suite)
        entry_paths = {target.name: tmp_path / f"{target.name}.py" for target in targets}
        config_path = tmp_path / f"{suite}-config.json"
        engine._write_suite_config(targets, entry_paths, config_path, f"useorlose-{suite}-Ubuntu")
        return json.loads(config_path.read_text(encoding="utf-8"))

    gui_config = write_config("gui")
    cli_config = write_config("cli-mcp")

    # The GUI suite's Analysis excludes useorlose.mcp so collect_all
    # ("useorlose") cannot silently import the MCP SDK ...
    assert "useorlose.mcp" in gui_config["excludes"]
    # ... while the CLI+MCP suite ships the MCP server whose entry module
    # lives under useorlose.mcp, so the exclusion must not apply there.
    assert "useorlose.mcp" not in cli_config["excludes"]
    assert {target["name"] for target in gui_config["targets"]} == {
        "use-or-lose",
        "UseOrLoseCalendar",
        "UseOrLoseAnalytics",
        *CHART_COMPANIONS,
    }
    assert {target["name"] for target in cli_config["targets"]} == {
        "use-or-lose",
        "use-or-lose-mcp",
        *CHART_COMPANIONS,
    }


def test_build_venv_installs_the_suite_extras() -> None:
    module = _load_module("mcp_split_engine_venv", ENGINE_PATH)
    commands: list[list[str]] = []

    for suite in ("gui", "cli-mcp"):
        engine = module.InstallerEngine.__new__(module.InstallerEngine)
        engine.repo_root = ROOT
        engine.options = SimpleNamespace(offline=False, suite=suite)
        engine.log = lambda message: None
        engine._run = commands.append
        engine._install_build_requirements(Path("/build-venv/bin/python"))

    editable = [cmd[-1] for cmd in commands if len(cmd) >= 2 and cmd[-2] == "-e"]
    assert len(editable) == 2
    # The GUI build venv never installs the SDK; only the CLI+MCP venv does.
    assert editable[0].endswith("[gui,build]")
    assert editable[1].endswith("[gui,build,mcp]")


# ---------------------------------------------------------------------------
# C2 - suite-scoped validation.
# ---------------------------------------------------------------------------


def test_validate_bundle_is_scoped_to_the_requested_suite(tmp_path) -> None:
    module = _load_module("mcp_split_packaging_validate", PACKAGE_PATH)
    bundle = tmp_path / "useorlose-Ubuntu"
    bundle.mkdir()
    (bundle / "_internal").mkdir()
    for command in module.project_scripts("cli-mcp"):
        executable = bundle / command
        executable.write_text("#!/bin/sh\n", encoding="utf-8")
        executable.chmod(0o755)

    # The CLI+MCP bundle validates without the Qt GUIs ...
    executables = module.validate_bundle(bundle, "linux", "cli-mcp")
    assert len(executables) == len(module.project_scripts("cli-mcp"))
    # ... and the GUI suite correctly refuses it.
    with pytest.raises(module.PackagingError, match="UseOrLoseCalendar"):
        module.validate_bundle(bundle, "linux", "gui")


# ---------------------------------------------------------------------------
# C2 - Linux wrappers and the CLI+MCP bootstrap path.
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "suite, present, absent",
    [
        ("gui", ("UseOrLoseCalendar", "UseOrLoseAnalytics"), ("use-or-lose-mcp",)),
        ("cli-mcp", ("use-or-lose-mcp",), ("UseOrLoseCalendar", "UseOrLoseAnalytics")),
    ],
)
def test_linux_wrappers_follow_the_installed_suite(tmp_path, monkeypatch, suite, present, absent) -> None:
    module = _load_module("mcp_split_helper", HELPER_PATH)
    bin_dir = tmp_path / "bin"
    share_dir = tmp_path / "share"
    real_path = module.Path

    def routed(value, *args, **kwargs):
        path = real_path(value, *args, **kwargs)
        if path == real_path("/usr/local/bin"):
            return bin_dir
        if path == real_path("/usr/local/share/applications"):
            return share_dir
        return path

    monkeypatch.setattr(module, "Path", routed)
    current_link = tmp_path / "current"
    current_link.mkdir()
    for app in (
        "use-or-lose",
        "use-or-lose-mcp",
        "UseOrLoseCalendar",
        "UseOrLoseAnalytics",
        "AnnualLeaveChartForTheYear",
    ):
        (current_link / app / app).mkdir(parents=True)

    module.write_linux_wrappers(ROOT, current_link, suite)

    wrappers = sorted(path.name for path in bin_dir.iterdir())
    assert "use-or-lose" in wrappers
    assert "AnnualLeaveChartForTheYear" in wrappers
    for name in present:
        assert name in wrappers
    for name in absent:
        assert name not in wrappers
    # The desktop entry exists only for the GUI product.
    assert (share_dir / "useorlose-calendar.desktop").is_file() == (suite == "gui")


@pytest.mark.skipif(os.name == "nt", reason="Linux bootstrap is exercised on POSIX hosts")
def test_bootstrap_installs_the_cli_mcp_product(tmp_path: Path) -> None:
    module = _load_module("mcp_split_packaging_bootstrap", PACKAGE_PATH)
    bundle = _fake_suite_bundle(module, tmp_path / "bundle", "cli-mcp")
    artifacts = tmp_path / "assets"
    artifacts.mkdir()
    archive, _ = module.create_linux_archive(bundle, artifacts, "1.2.1.1", "cli-mcp")
    assert archive.name == "UseOrLose-1.2.1.1-CLI-MCP-Linux-x86_64.tar.gz"

    install_root = tmp_path / "install"
    bin_dir = tmp_path / "bin"

    result = subprocess.run(
        [
            str(BOOTSTRAP),
            "--unattended",
            "--product",
            "cli-mcp",
            "--version",
            "1.2.1.1",
            "--asset-base-url",
            artifacts.as_uri(),
            "--install-root",
            str(install_root),
            "--bin-dir",
            str(bin_dir),
        ],
        text=True,
        capture_output=True,
        check=False,
    )

    assert result.returncode == 0, result.stderr or result.stdout
    assert (bin_dir / "use-or-lose").is_symlink()
    assert (bin_dir / "use-or-lose-mcp").is_symlink()
    assert (bin_dir / "AnnualLeaveChartForTheYear").is_symlink()
    assert not (bin_dir / "UseOrLoseCalendar").exists()
    assert not (bin_dir / "UseOrLoseAnalytics").exists()
    assert "Start the MCP server with: use-or-lose-mcp" in result.stdout
    assert "Launch the calendar with: UseOrLoseCalendar" not in result.stdout


@pytest.mark.skipif(os.name == "nt", reason="Linux bootstrap is exercised on POSIX hosts")
def test_bootstrap_refuses_a_mislabelled_product_archive(tmp_path: Path) -> None:
    module = _load_module("mcp_split_packaging_bootstrap_mismatch", PACKAGE_PATH)
    gui_bundle = _fake_suite_bundle(module, tmp_path / "gui-bundle", "gui")
    artifacts = tmp_path / "assets"
    artifacts.mkdir()
    archive, _ = module.create_linux_archive(gui_bundle, artifacts, "1.2.1.1", "gui")
    mislabelled = artifacts / "UseOrLose-1.2.1.1-CLI-MCP-Linux-x86_64.tar.gz"
    shutil.copy(archive, mislabelled)
    (artifacts / f"{mislabelled.name}.sha256").write_text(
        f"{hashlib.sha256(mislabelled.read_bytes()).hexdigest()}  {mislabelled.name}\n",
        encoding="utf-8",
    )
    install_root = tmp_path / "install"

    result = subprocess.run(
        [
            str(BOOTSTRAP),
            "--unattended",
            "--product",
            "cli-mcp",
            "--version",
            "1.2.1.1",
            "--asset-base-url",
            artifacts.as_uri(),
            "--install-root",
            str(install_root),
            "--bin-dir",
            str(tmp_path / "bin"),
        ],
        text=True,
        capture_output=True,
        check=False,
    )

    assert result.returncode != 0
    assert "contains the gui product, not the requested cli-mcp product" in result.stderr
    assert not (install_root / "current").exists()


@pytest.mark.skipif(os.name == "nt", reason="Linux bootstrap is exercised on POSIX hosts")
@pytest.mark.skipif(os.name == "nt", reason="Linux bootstrap is exercised on POSIX hosts")
def test_bootstrap_rejects_unknown_products() -> None:
    result = subprocess.run(
        [
            str(BOOTSTRAP),
            "--unattended",
            "--product",
            "mobile",
            "--install-root",
            "/tmp/use-or-lose-rejected",
            "--bin-dir",
            "/tmp/use-or-lose-rejected-bin",
        ],
        text=True,
        capture_output=True,
        check=False,
    )
    assert result.returncode != 0
    assert "Invalid --product value: mobile (expected gui or cli-mcp)" in result.stderr


# ---------------------------------------------------------------------------
# C2 - per-product NSIS required-entry-point checks.
# ---------------------------------------------------------------------------


def test_nsis_required_entry_points_are_per_product() -> None:
    script = NSIS_SCRIPT.read_text(encoding="utf-8")

    # The shared CLI is required for both products; the Qt GUIs only for
    # gui, and the MCP server only for cli-mcp.
    assert '!if "${SUITE}" == "gui"' in script
    assert '!else if "${SUITE}" == "cli-mcp"' in script
    assert '!error "Required use-or-lose CLI is missing from SOURCE_DIR"' in script
    gui_block = script.split('!if "${SUITE}" == "gui"', 1)[1].split("!else if", 1)[0]
    assert "UseOrLoseCalendar.exe" in gui_block and "UseOrLoseAnalytics.exe" in gui_block
    assert "use-or-lose-mcp.exe" not in gui_block
    cli_block = script.split('!else if "${SUITE}" == "cli-mcp"', 1)[1].split("!else", 1)[0]
    assert "use-or-lose-mcp.exe" in cli_block
    assert "UseOrLoseCalendar.exe" not in cli_block and "UseOrLoseAnalytics.exe" not in cli_block
    # An undefined or unknown suite fails closed at compile time.
    assert "!ifndef SUITE" in script
    assert '!error "SUITE is required and must be gui or cli-mcp' in script
    assert '!error "SUITE must be gui or cli-mcp"' in script


@pytest.mark.skipif(
    not shutil.which("makensis"),
    reason="NSIS is not installed; install released NSIS (Debian/Ubuntu 'nsis') for compile evidence",
)
def test_nsis_compiles_both_products_and_rejects_the_wrong_suite(tmp_path):
    module = _load_module("mcp_split_packaging_nsis", PACKAGE_PATH)
    bundle = tmp_path / "cli-windows"
    bundle.mkdir()
    for command in module.project_scripts("cli-mcp"):
        (bundle / f"{command}.exe").write_bytes(b"not a real Windows executable")
    (bundle / "_internal").mkdir()
    (bundle / "_internal" / "runtime.dat").write_bytes(b"runtime")
    payload = tmp_path / "payload.nsh"
    module.write_nsis_payload(bundle, payload, "cli-mcp")
    output_dir = tmp_path / "out"
    output_dir.mkdir()

    base = [
        "makensis",
        "-WX",
        "-DVERSION=9.140.0",
        "-DNUMERIC_VERSION=9.140.0.0",
        f"-DSOURCE_DIR={bundle}",
        f"-DOUTPUT_DIR={output_dir}",
        f"-DPAYLOAD_INCLUDE={payload}",
        str(NSIS_SCRIPT),
    ]

    result = subprocess.run([*base[:3], "-DSUITE=cli-mcp", *base[3:]], capture_output=True, text=True, check=False)
    assert result.returncode == 0, result.stdout + result.stderr
    assert (output_dir / "UseOrLose-CLI-MCP-Setup-9.140.0-Windows-x64.exe").is_file()

    wrong = subprocess.run([*base[:3], "-DSUITE=gui", *base[3:]], capture_output=True, text=True, check=False)
    assert wrong.returncode != 0
    assert "Required Use or Lose Calendar executable is missing from SOURCE_DIR" in wrong.stdout + wrong.stderr
