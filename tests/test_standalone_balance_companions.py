"""Checkpoint A contract and base-vs-candidate parity for the standalone balance companions.

Issue #236: the annual and sick chart companions now share command setup, discovery,
snapshot and Pillow helpers in ``useorlose.standalone_balance_chart`` while keeping
their published commands, diagnostics and PNG/JSON outputs unchanged.

The two-source (base vs candidate) captures are opt-in: set ``I236_BASE_SRC`` to an
unpacked ``git archive 799e0c4f src`` directory to run the real before/after
parity cases. When the variable is set the tests assert the selected source inside
every subprocess and never skip. Without it, CI still runs the contract and
failure-mode checks that only need the candidate tree.
"""

import json
import os
import shutil
import subprocess
import sys
from datetime import date
from decimal import Decimal
from hashlib import sha256
from io import BytesIO
from pathlib import Path

import PIL
import pytest
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
CALENDAR = ROOT / "android" / "qa" / "fixtures" / "calendar-2026"
BASE_SRC = Path(os.environ["I236_BASE_SRC"]) if os.environ.get("I236_BASE_SRC") else None

FROZEN_TODAY = "2026-01-16"

_LAUNCHER = """\
import importlib
import os
from datetime import date

chart = importlib.import_module(os.environ["I236_CHART_MODULE"])

if os.environ.get("I236_FREEZE_TODAY") == "1":
    class _FrozenDate(date):
        @classmethod
        def today(cls):
            return cls(2026, 1, 16)

    chart.date = _FrozenDate

log = os.environ.get("I236_MODULE_FILE_LOG")
if log:
    with open(log, "w", encoding="utf-8") as handle:
        handle.write(chart.__file__ + "\\n")

chart.main()
"""

_FAKE_BACKEND = (
    "#!/bin/sh\n"
    'if [ -n "$I236_BACKEND_LOG" ]; then\n'
    '  { printf \'argc=%s\\n\' "$#"; for arg in "$@"; do printf \'%s\\n\' "$arg"; done; } >> "$I236_BACKEND_LOG"\n'
    "fi\n"
    'case "${I236_BACKEND_MODE:-snapshot}" in\n'
    '  snapshot) cat "$I236_BACKEND_PAYLOAD" ;;\n'
    '  fail) echo "backend exploded" >&2; exit 3 ;;\n'
    "  malformed) printf 'this is not json\\n' ;;\n"
    "  nonsnapshot) printf '{\"ok\": true}\\n' ;;\n"
    "esac\n"
)

CHART_MODULES = {
    "annual": ("annual_leave_chart.chart", "annual-leave-chart-png", "Annual Leave Chart for the Year"),
    "sick": ("sick_leave_chart.chart", "sick-leave-chart-png", "Sick Leave Chart for the Year"),
}


# ---------------------------------------------------------------- contract tests


def test_parse_chart_args_keeps_validation_order_and_values(monkeypatch, tmp_path):
    from useorlose.standalone_balance_chart import _parse_chart_args

    calls = {"default_dir": 0, "infer_year": 0}

    def fake_default_dir():
        calls["default_dir"] += 1
        return tmp_path / "default"

    def fake_infer_year(data_dir):
        calls["infer_year"] += 1
        return 2026

    # A bad suffix is reported before a bad resolution, and neither adapter runs.
    monkeypatch.setattr(sys, "argv", ["chart", "--outputFile", "out.txt", "--resolution", "0"])
    with pytest.raises(SystemExit) as excinfo:
        _parse_chart_args("desc", 1610, fake_default_dir, fake_infer_year)
    assert str(excinfo.value) == "Error: Output file must have .png extension. Got: out.txt"
    assert calls == {"default_dir": 0, "infer_year": 0}

    monkeypatch.setattr(sys, "argv", ["chart", "--outputFile", "out.png", "--resolution", "0"])
    with pytest.raises(SystemExit) as excinfo:
        _parse_chart_args("desc", 1610, fake_default_dir, fake_infer_year)
    assert str(excinfo.value) == "Error: Resolution must be a positive number of pixels. Got: 0"
    assert calls == {"default_dir": 0, "infer_year": 0}

    # A supplied year and data dir suppress both adapters; the output path stays
    # relative (main makes it absolute later) and `expanduser` is applied.
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "chart",
            "--outputFile",
            "out.png",
            "--resolution",
            "900",
            "--year",
            "2026",
            "--data-dir",
            str(tmp_path / "data"),
        ],
    )
    year, output_path, resolution, data_dir = _parse_chart_args("desc", 1610, fake_default_dir, fake_infer_year)
    assert (year, output_path, resolution, data_dir) == (2026, Path("out.png"), 900, tmp_path / "data")
    assert not output_path.is_absolute()
    assert calls == {"default_dir": 0, "infer_year": 0}

    # Defaults: resolution falls back to base_width, the year comes from the
    # injected infer_year and the data dir from the injected resolver.
    monkeypatch.setattr(sys, "argv", ["chart", "--outputFile", "out.png"])
    year, output_path, resolution, data_dir = _parse_chart_args("desc", 1610, fake_default_dir, fake_infer_year)
    assert (year, resolution, data_dir) == (2026, 1610, tmp_path / "default")
    assert calls == {"default_dir": 1, "infer_year": 1}

    # The .png suffix check stays case-insensitive.
    monkeypatch.setattr(sys, "argv", ["chart", "--outputFile", "OUT.PNG", "--year", "2026"])
    year, output_path, resolution, data_dir = _parse_chart_args("desc", 1610, fake_default_dir, fake_infer_year)
    assert output_path == Path("OUT.PNG")
    assert calls == {"default_dir": 2, "infer_year": 1}


def test_shared_helper_operations_keep_the_original_behavior():
    from useorlose.standalone_balance_chart import decimal_hours, format_hours, pay_period_end_date, x_positions

    assert decimal_hours("") == Decimal("0")
    assert decimal_hours(None) == Decimal("0")
    assert decimal_hours("4.5") == Decimal("4.5")

    assert format_hours(Decimal("126")) == "126"
    assert format_hours(Decimal("184.5")) == "184.5"
    assert format_hours(Decimal("0")) == "0"

    assert pay_period_end_date({"end_date": "2026-01-24"}) == date(2026, 1, 24)
    assert pay_period_end_date({"end": "2026-01-24"}) == date(2026, 1, 24)
    assert pay_period_end_date(date(2026, 1, 24)) == date(2026, 1, 24)
    with pytest.raises(SystemExit, match="Pay period is missing end_date"):
        pay_period_end_date({"nope": True})

    assert x_positions(1, 78, 1580) == [(78 + 1580) / 2]
    assert x_positions(0, 78, 1580) == [(78 + 1580) / 2]
    assert x_positions(3, 78, 1580) == [78.0, 829.0, 1580.0]


def _run_candidate_check(script: str) -> subprocess.CompletedProcess:
    """Run a short check in a fresh interpreter against the candidate src only.

    Kept out-of-process so this file never caches the chart modules in-process:
    the discovery suite installs stub PIL modules while it imports them.
    """
    env = os.environ.copy()
    env["PYTHONPATH"] = str(ROOT / "src")
    return subprocess.run([sys.executable, "-c", script], capture_output=True, text=True, env=env, check=False)


def test_both_companions_share_the_same_helper_objects():
    result = _run_candidate_check(
        "import annual_leave_chart.chart as annual\n"
        "import sick_leave_chart.chart as sick\n"
        "shared = ['decimal_hours', 'format_hours', 'pay_period_end_date', 'rotated_label', 'draw_diamond',"
        " 'get_default_data_dir']\n"
        "assert all(getattr(annual, name) is getattr(sick, name) for name in shared),"
        " [name for name in shared if getattr(annual, name) is not getattr(sick, name)]\n"
        "for name in ['find_useorlose_app', 'run_useorlose', 'infer_leave_year', 'get_leave_year_data',"
        " 'load_font', 'x_positions']:\n"
        "    assert callable(getattr(annual, name)) and callable(getattr(sick, name)), name\n"
        "assert annual.x_positions(3, annual.ChartDimensions()) == sick.x_positions(3, sick.ChartDimensions())\n"
    )
    assert result.returncode == 0, result.stderr


def test_companion_bindings_pass_their_own_command_name():
    result = _run_candidate_check(
        "from pathlib import Path\n"
        "import annual_leave_chart.chart as annual\n"
        "import sick_leave_chart.chart as sick\n"
        "names = []\n"
        "annual.find_useorlose_app_common = lambda name: (names.append(name) or Path('/tmp/useorlose'))\n"
        "sick.find_useorlose_app_common = lambda name: (names.append(name) or Path('/tmp/useorlose'))\n"
        "assert annual.find_useorlose_app() == Path('/tmp/useorlose')\n"
        "assert sick.find_useorlose_app() == Path('/tmp/useorlose')\n"
        "assert names == ['AnnualLeaveChartForTheYear', 'SickLeaveChartForTheYear'], names\n"
    )
    assert result.returncode == 0, result.stderr


def test_missing_backend_diagnostics_name_each_published_command(monkeypatch):
    from useorlose import standalone_balance_chart

    candidates = [Path("/fixed/app-dir/use-or-lose"), Path("/fixed/bundle/use-or-lose/use-or-lose")]
    monkeypatch.setattr(standalone_balance_chart, "iter_executable_candidates", lambda name: iter(candidates))
    monkeypatch.setattr(standalone_balance_chart, "is_executable", lambda candidate: False)
    monkeypatch.setattr(standalone_balance_chart.shutil, "which", lambda name: None)

    for command_name in ("AnnualLeaveChartForTheYear", "SickLeaveChartForTheYear"):
        with pytest.raises(SystemExit) as excinfo:
            standalone_balance_chart.find_useorlose_app(command_name)
        # The full message, byte for byte (the eight-space padding is spelled
        # out so this source file has no literal trailing whitespace either).
        padding = " " * 8
        expected = (
            f"\n{padding}\n"
            "Error: use-or-lose application not found.\n"
            "\n"
            f"The {command_name} application requires use-or-lose to be installed.\n"
            "\n"
            "Install the current Use or Lose suite and keep its companion applications together.\n"
            "\n"
            "Searched:\n"
            "  - /fixed/app-dir/use-or-lose\n"
            "  - /fixed/bundle/use-or-lose/use-or-lose\n"
            "\n"
            "If you downloaded both applications together, the backend should be inside the\n"
            "useorlose bundle directory next to this application.\n"
            f"{padding}\n"
        )
        assert str(excinfo.value) == expected


def test_snapshot_adapter_uses_the_callers_runner_and_default_resolver():
    from useorlose.standalone_balance_chart import get_leave_year_data

    calls = {"runner": 0, "default": 0}
    payload = {"leave_year_start": "2026-01-11", "ok": True}

    def runner(args):
        calls["runner"] += 1
        assert args == ["snapshot", "--year", "2026", "--json", "--data-dir", "/data"]
        return payload

    def default_dir():
        calls["default"] += 1
        return Path("/data")

    assert get_leave_year_data(2026, Path("/data"), runner=runner, default_data_dir=default_dir) is payload
    assert calls == {"runner": 1, "default": 0}

    assert get_leave_year_data(2026, None, runner=runner, default_data_dir=default_dir) is payload
    assert calls == {"runner": 2, "default": 1}

    with pytest.raises(SystemExit, match="useorlose returned an invalid accounting snapshot"):
        get_leave_year_data(2026, None, runner=lambda args: {"ok": True}, default_data_dir=default_dir)


def test_infer_leave_year_checks_for_files_before_calling_today(tmp_path):
    from useorlose.standalone_balance_chart import infer_leave_year

    calls = {"today": 0}

    def today():
        calls["today"] += 1
        return date(2026, 6, 1)

    with pytest.raises(SystemExit, match="No leave-year files found"):
        infer_leave_year(tmp_path, today=today)
    assert calls == {"today": 0}

    leave_years = tmp_path / "leave_years"
    leave_years.mkdir()
    (leave_years / "2025.json").write_text(
        json.dumps({"leave_year_start": "2025-01-12", "leave_year_end": "2026-01-10"})
    )
    (leave_years / "2026.json").write_text(
        json.dumps({"leave_year_start": "2026-01-11", "leave_year_end": "2027-01-09"})
    )
    assert infer_leave_year(tmp_path, today=today) == 2026
    assert calls == {"today": 1}

    assert infer_leave_year(tmp_path, today=lambda: date(2030, 6, 1)) == 2026

    (leave_years / "2026.json").write_text("not json")
    (leave_years / "2025.json").unlink()
    with pytest.raises(SystemExit, match="No readable leave-year files found"):
        infer_leave_year(tmp_path, today=today)


def test_default_data_dir_follows_xdg_and_home(monkeypatch):
    from useorlose.standalone_balance_chart import get_default_data_dir

    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setenv("XDG_DATA_HOME", "/xdg")
    assert get_default_data_dir() == Path("/xdg") / "useorlose"

    monkeypatch.delenv("XDG_DATA_HOME", raising=False)
    monkeypatch.setenv("HOME", "/home/tester")
    assert get_default_data_dir() == Path("/home/tester") / ".local" / "share" / "useorlose"


def test_published_console_scripts_resolve_and_keep_their_options():
    annual = shutil.which("AnnualLeaveChartForTheYear")
    sick = shutil.which("SickLeaveChartForTheYear")
    assert annual and sick, "both companion console scripts must resolve in the editable environment"
    for script in (annual, sick):
        result = subprocess.run([script, "--help"], capture_output=True, text=True, check=False)
        assert result.returncode == 0
        for option in ("--year", "--outputFile", "--resolution", "--data-dir", "-h, --help"):
            assert option in result.stdout


# ---------------------------------------------------------------- parity harness


def _verify_calendar_fixture() -> str:
    manifest = json.loads(CALENDAR.with_suffix(".manifest.json").read_text(encoding="utf-8"))["store"]
    hashes = {name: sha256((CALENDAR / name).read_bytes()).hexdigest() for name in manifest["files"]}
    assert hashes == manifest["files"], "calendar fixture file hashes drifted from the manifest"
    digest = sha256("".join(f"{name}\0{digest}\n" for name, digest in sorted(hashes.items())).encode()).hexdigest()
    assert digest == manifest["tree_digest"] == "03e9e1757f73015b356b900703a13a88390e854f274c7bce78bd2f9f00c7aea9"
    return digest


@pytest.fixture(scope="module")
def parity_data(tmp_path_factory):
    if sys.platform.startswith("win"):
        pytest.skip("the two-source companion captures run on Linux only")
    if BASE_SRC is None:
        pytest.skip("set I236_BASE_SRC to an unpacked git archive of the base src to run the parity captures")
    if (
        not (BASE_SRC / "useorlose" / "__init__.py").is_file()
        or not (BASE_SRC / "annual_leave_chart" / "chart.py").is_file()
    ):
        raise AssertionError(f"I236_BASE_SRC ({BASE_SRC}) does not look like an unpacked src tree")

    scratch = tmp_path_factory.mktemp("i236-parity")
    for revision in ("base", "candidate"):
        source = BASE_SRC if revision == "base" else ROOT / "src"
        shutil.copytree(source, scratch / revision / "src", ignore=shutil.ignore_patterns("__pycache__"))
        (scratch / revision / "run_chart.py").write_text(_LAUNCHER, encoding="utf-8")
        fake = scratch / revision / "use-or-lose"
        fake.write_text(_FAKE_BACKEND, encoding="utf-8")
        fake.chmod(0o755)

    digest = _verify_calendar_fixture()
    shutil.copytree(CALENDAR, scratch / "calendar")
    shutil.copytree(CALENDAR, scratch / "xdg" / "useorlose")
    (scratch / "out").mkdir()
    (scratch / "logs").mkdir()
    for name in ("cache", "config", "data", "state", "runtime", "tmp"):
        (scratch / "xdg-env" / name).mkdir(parents=True)

    # Capture the real base snapshot once; both revisions then consume these bytes.
    # The snapshot subprocess asserts its own source: it imports useorlose
    # (so the import resolves under the requested tree), records the module
    # file in a dedicated log, and then runs the real snapshot entry point
    # in the same process via runpy - the captured stdout stays pure JSON.
    capture_env = os.environ.copy()
    capture_env.update(
        {
            "PYTHONPATH": str(scratch / "base" / "src"),
            "XDG_CACHE_HOME": str(scratch / "xdg-env" / "cache"),
            "XDG_CONFIG_HOME": str(scratch / "xdg-env" / "config"),
            "XDG_DATA_HOME": str(scratch / "xdg-env" / "data"),
            "XDG_STATE_HOME": str(scratch / "xdg-env" / "state"),
            "XDG_RUNTIME_DIR": str(scratch / "xdg-env" / "runtime"),
            "TMPDIR": str(scratch / "xdg-env" / "tmp"),
            "QT_QPA_PLATFORM": "offscreen",
            "LC_ALL": "C",
            "TZ": "America/New_York",
            "I236_USEORLOSE_FILE_LOG": str(scratch / "logs" / "capture-useorlose-file.log"),
        }
    )
    captured = subprocess.run(
        [
            sys.executable,
            "-c",
            "import os, runpy, sys, useorlose\n"
            "log = os.environ.get('I236_USEORLOSE_FILE_LOG')\n"
            "if log:\n"
            "    with open(log, 'w', encoding='utf-8') as handle:\n"
            "        handle.write(useorlose.__file__ + '\\n')\n"
            "sys.argv = ['use-or-lose', *sys.argv[1:]]\n"
            "runpy.run_module('useorlose', run_name='__main__', alter_sys=True)\n",
            "snapshot",
            "--year",
            "2026",
            "--json",
            "--data-dir",
            str(scratch / "calendar"),
        ],
        capture_output=True,
        env=capture_env,
        cwd=str(scratch),
        check=False,
    )
    assert captured.returncode == 0, captured.stderr.decode(errors="replace")
    capture_file = (scratch / "logs" / "capture-useorlose-file.log").read_text(encoding="utf-8").strip()
    assert capture_file.startswith(str(scratch / "base" / "src") + "/"), capture_file
    payload = json.loads(captured.stdout)
    assert payload["leave_year"] == 2026
    assert payload.get("pay_period_count") == 26
    assert payload["leave_year_start"] == "2026-01-11"
    assert payload["leave_year_end"] == "2027-01-09"
    payload_path = scratch / "snapshot.json"
    payload_path.write_bytes(captured.stdout)

    def host_font() -> str:
        """The first font candidate the shared load_font would use on this host."""
        windows_fonts = Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts"
        for candidate in (
            "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
            "/usr/share/fonts/truetype/liberation2/LiberationSans-Regular.ttf",
            windows_fonts / "arial.ttf",
            windows_fonts / "segoeui.ttf",
            windows_fonts / "calibri.ttf",
        ):
            if Path(candidate).exists():
                return str(candidate)
        return "default"

    receipts = {
        "host": {
            "python": sys.version,
            "pillow": PIL.__version__,
            "font": host_font(),
            "platform": sys.platform,
        },
        "base_src": str(BASE_SRC),
        "candidate_src": str(ROOT / "src"),
        "fixture_tree_digest": digest,
        "snapshot": {
            "sha256": sha256(captured.stdout).hexdigest(),
            "bytes": len(captured.stdout),
        },
        "pngs": {},
    }

    parity_data = {
        "scratch": scratch,
        "base": scratch / "base",
        "candidate": scratch / "candidate",
        "calendar": scratch / "calendar",
        "xdg": scratch / "xdg",
        "out": scratch / "out",
        "logs": scratch / "logs",
        "xdg_env": scratch / "xdg-env",
        "payload": payload_path,
        "receipts": receipts,
    }
    yield parity_data

    receipts_dir = os.environ.get("I236_RECEIPTS_DIR")
    receipts_path = (
        Path(receipts_dir) / "i236-parity-receipts.json" if receipts_dir else scratch / "i236-parity-receipts.json"
    )
    receipts_path.parent.mkdir(parents=True, exist_ok=True)
    receipts_path.write_text(json.dumps(receipts, indent=2) + "\n", encoding="utf-8")


def _run_revision(parity_data, tree, outdir, args, *, module, freeze=False, mode="snapshot", backend_log, module_log):
    backend_log.unlink(missing_ok=True)
    module_log.unlink(missing_ok=True)
    env = os.environ.copy()
    env.update(
        {
            "PYTHONPATH": str(tree / "src"),
            "XDG_CACHE_HOME": str(parity_data["xdg_env"] / "cache"),
            "XDG_CONFIG_HOME": str(parity_data["xdg_env"] / "config"),
            "XDG_DATA_HOME": str(parity_data["xdg"]),
            "XDG_STATE_HOME": str(parity_data["xdg_env"] / "state"),
            "XDG_RUNTIME_DIR": str(parity_data["xdg_env"] / "runtime"),
            "TMPDIR": str(parity_data["xdg_env"] / "tmp"),
            "QT_QPA_PLATFORM": "offscreen",
            "LC_ALL": "C",
            "TZ": "America/New_York",
            "I236_CHART_MODULE": module,
            "I236_FREEZE_TODAY": "1" if freeze else "0",
            "I236_BACKEND_MODE": mode,
            "I236_BACKEND_PAYLOAD": str(parity_data["payload"]),
            "I236_BACKEND_LOG": str(backend_log),
            "I236_MODULE_FILE_LOG": str(module_log),
        }
    )
    result = subprocess.run(
        [sys.executable, str(tree / "run_chart.py"), *args], env=env, cwd=outdir, capture_output=True, check=False
    )
    # Assert the selected source: the chart module resolved under this revision's tree.
    assert module_log.read_text(encoding="utf-8").strip() == str(tree / "src" / (module.replace(".", "/") + ".py"))
    return result


def _png_metadata(raw: bytes) -> tuple[int, int]:
    assert raw.startswith(b"\x89PNG\r\n\x1a\n")
    with Image.open(BytesIO(raw)) as image:
        return image.size


# ---------------------------------------------------------------- parity tests


def test_a1_balance_chart_png_parity(parity_data):
    for chart_key, (module, product, agent) in CHART_MODULES.items():
        for case_id, builder, size in (
            (
                "explicit-900",
                lambda outdir: (
                    [
                        "--year",
                        "2026",
                        "--data-dir",
                        str(parity_data["calendar"]),
                        "--resolution",
                        "900",
                        "--outputFile",
                        str(outdir / f"{agent} 2026.PNG"),
                    ],
                    outdir / f"{agent} 2026.PNG",
                ),
                (900, 659),
            ),
            (
                "default-1610",
                lambda outdir: (["--outputFile", str(outdir / "default.png")], outdir / "default.png"),
                (1610, 1180),
            ),
        ):
            outdir = parity_data["out"] / f"a1-{chart_key}-{case_id}"
            outdir.mkdir(exist_ok=True)
            expected_data_dir = (
                str(parity_data["calendar"]) if case_id == "explicit-900" else str(parity_data["xdg"] / "useorlose")
            )
            runs = {}
            for revision in ("base", "candidate"):
                tree = parity_data[revision]
                args, output_file = builder(outdir)
                backend_log = parity_data["logs"] / f"a1-{chart_key}-{case_id}-{revision}-backend.log"
                module_log = parity_data["logs"] / f"a1-{chart_key}-{case_id}-{revision}-module.log"
                result = _run_revision(
                    parity_data,
                    tree,
                    outdir,
                    args,
                    module=module,
                    freeze=True,
                    backend_log=backend_log,
                    module_log=module_log,
                )
                assert result.returncode == 0, result.stderr.decode(errors="replace")
                assert result.stderr == b""

                # One backend request per success, with the exact argv. The log
                # keeps argument boundaries (argc line + one argument per line)
                # so regrouped arguments like "--year 2026 --json" as a single
                # token can never masquerade as the real three-token shape.
                assert backend_log.read_text(encoding="utf-8").splitlines() == [
                    "argc=6",
                    "snapshot",
                    "--year",
                    "2026",
                    "--json",
                    "--data-dir",
                    expected_data_dir,
                ]

                # The requested filename only; no default, rename or sidecar.
                assert output_file.is_file()
                assert sorted(entry.name for entry in outdir.iterdir()) == [output_file.name]
                raw = output_file.read_bytes()
                assert _png_metadata(raw) == size
                payload = json.loads(result.stdout)
                assert payload["ok"] is True
                assert payload["agent"] == agent
                assert payload["source_of_truth"] == "useorlose"
                assert payload["product"] == product
                assert payload["year"] == 2026
                assert payload["leave_year_start"] == "2026-01-11"
                assert payload["leave_year_end"] == "2027-01-09"
                assert payload["point_count"] == 26
                assert payload["warnings"] == []
                assert payload["resolution_pixels"] == (900 if case_id == "explicit-900" else 1610)
                assert payload["image_dimensions"] == {"width": size[0], "height": size[1]}
                assert payload["output_png"] == str(output_file.absolute())
                points = payload["points"]
                assert len(points) == 26
                hours_key = "annual_balance_hours" if chart_key == "annual" else "sick_balance_hours"
                assert [list(point) for point in points] == [["pay_period_end", hours_key]] * 26
                ends = [point["pay_period_end"] for point in points]
                assert ends == sorted(ends)
                assert ends[0] == "2026-01-24"
                assert ends[-1] == "2027-01-09"
                for point in points:
                    Decimal(point[hours_key])
                if chart_key == "annual":
                    assert list(payload) == [
                        "ok",
                        "agent",
                        "source_of_truth",
                        "product",
                        "year",
                        "leave_year_start",
                        "leave_year_end",
                        "point_count",
                        "warnings",
                        "resolution_pixels",
                        "image_dimensions",
                        "y_axis",
                        "use_or_lose_hours",
                        "output_png",
                        "points",
                    ]
                    assert payload["y_axis"] == {"min": 0, "max": 350}
                    assert payload["use_or_lose_hours"] == 240
                else:
                    assert list(payload) == [
                        "ok",
                        "agent",
                        "source_of_truth",
                        "product",
                        "year",
                        "leave_year_start",
                        "leave_year_end",
                        "point_count",
                        "warnings",
                        "resolution_pixels",
                        "image_dimensions",
                        "y_axis",
                        "max_sick_leave_balance",
                        "output_png",
                        "points",
                    ]
                    assert payload["y_axis"] == {"min": 0, "max": 200}
                    assert payload["max_sick_leave_balance"] == "124"
                # One two-space-indented JSON object and a newline, field order included.
                assert result.stdout == json.dumps(payload, indent=2).encode() + b"\n"

                runs[revision] = {"result": result, "raw": raw}
                if revision == "base":
                    # Same output path per pair: save the bytes, then unlink for the candidate run.
                    output_file.unlink()

            # Byte-for-byte parity between the governing base and the candidate.
            assert runs["base"]["result"].stdout == runs["candidate"]["result"].stdout
            assert runs["base"]["result"].stderr == runs["candidate"]["result"].stderr
            assert runs["base"]["raw"] == runs["candidate"]["raw"]
            base_hash = sha256(runs["base"]["raw"]).hexdigest()
            candidate_hash = sha256(runs["candidate"]["raw"]).hexdigest()
            assert base_hash == candidate_hash
            parity_data["receipts"]["pngs"][f"{chart_key}-{case_id}"] = {
                "base_sha256": base_hash,
                "candidate_sha256": candidate_hash,
                "bytes": len(runs["candidate"]["raw"]),
            }


def _assert_help_stdout_parity(base: bytes, candidate: bytes) -> None:
    """Require exact help output with only the approved I236-05 line replaced."""
    # #233 changed this line on the release branch after the archive was
    # pinned. Keep independent literals so a new candidate URL cannot pass.
    old_line = b"Official project website: https://www.westmouthbay.com/UseOrLose-application/"
    new_line = b"Official project website: https://useorloseapp.com/"
    base_lines = base.split(b"\n")
    assert base_lines.count(old_line) == 1
    assert candidate.split(b"\n").count(new_line) == 1
    base_lines[base_lines.index(old_line)] = new_line
    assert candidate == b"\n".join(base_lines)


def test_a2_failure_mode_parity(parity_data):
    calendar = str(parity_data["calendar"])
    for chart_key, (module, _product, _agent) in CHART_MODULES.items():
        cases = [
            ("help", ["--help"], "snapshot", False),
            ("missing-outputfile", ["--year", "2026", "--resolution", "900"], "snapshot", False),
            ("bad-suffix", ["--year", "2026", "--outputFile", "out.jpg"], "snapshot", False),
            ("zero-width", ["--year", "2026", "--outputFile", "out.png", "--resolution", "0"], "snapshot", False),
            ("negative-width", ["--year", "2026", "--outputFile", "out.png", "--resolution", "-1"], "snapshot", False),
            ("backend-fails", ["--year", "2026", "--data-dir", calendar, "--outputFile", "out.png"], "fail", True),
            (
                "malformed-json",
                ["--year", "2026", "--data-dir", calendar, "--outputFile", "out.png"],
                "malformed",
                True,
            ),
            (
                "non-snapshot-json",
                ["--year", "2026", "--data-dir", calendar, "--outputFile", "out.png"],
                "nonsnapshot",
                True,
            ),
        ]
        for case_id, args, mode, backend_invoked in cases:
            outdir = parity_data["out"] / f"a2-{chart_key}-{case_id}"
            outdir.mkdir(exist_ok=True)
            runs = {}
            for revision in ("base", "candidate"):
                tree = parity_data[revision]
                backend_log = parity_data["logs"] / f"a2-{chart_key}-{case_id}-{revision}-backend.log"
                module_log = parity_data["logs"] / f"a2-{chart_key}-{case_id}-{revision}-module.log"
                result = _run_revision(
                    parity_data,
                    tree,
                    outdir,
                    args,
                    module=module,
                    mode=mode,
                    backend_log=backend_log,
                    module_log=module_log,
                )
                assert sorted(entry.name for entry in outdir.iterdir()) == [], "no output image on failure"
                if backend_invoked:
                    assert backend_log.read_text(encoding="utf-8").splitlines() == [
                        "argc=6",
                        "snapshot",
                        "--year",
                        "2026",
                        "--json",
                        "--data-dir",
                        calendar,
                    ]
                else:
                    assert not backend_log.exists(), "argument errors must not invoke the backend"
                runs[revision] = result

            base_result, candidate_result = runs["base"], runs["candidate"]
            assert candidate_result.returncode == base_result.returncode
            assert candidate_result.stderr == base_result.stderr
            if case_id == "help":
                _assert_help_stdout_parity(base_result.stdout, candidate_result.stdout)
            else:
                assert candidate_result.stdout == base_result.stdout

            if case_id == "help":
                assert base_result.returncode == 0
                assert base_result.stderr == b""
                for option in (b"--year", b"--outputFile", b"--resolution", b"--data-dir", b"-h, --help"):
                    assert option in base_result.stdout
            elif case_id == "missing-outputfile":
                assert base_result.returncode == 2
                assert base_result.stdout == b""
                assert b"the following arguments are required: --outputFile" in base_result.stderr
            elif case_id == "bad-suffix":
                assert base_result.returncode == 1
                assert base_result.stdout == b""
                assert base_result.stderr == b"Error: Output file must have .png extension. Got: out.jpg\n"
            elif case_id == "zero-width":
                assert base_result.returncode == 1
                assert base_result.stdout == b""
                assert base_result.stderr == b"Error: Resolution must be a positive number of pixels. Got: 0\n"
            elif case_id == "negative-width":
                assert base_result.returncode == 1
                assert base_result.stdout == b""
                assert base_result.stderr == b"Error: Resolution must be a positive number of pixels. Got: -1\n"
            elif case_id == "backend-fails":
                assert base_result.returncode == 1
                assert base_result.stdout == b""
                assert base_result.stderr == b"useorlose command failed with exit code 3:\nbackend exploded\n"
            elif case_id == "malformed-json":
                assert base_result.returncode == 1
                assert base_result.stdout == b""
                assert base_result.stderr == (
                    b"Failed to parse useorlose output as JSON: Expecting value: line 1 column 1 (char 0)\n"
                    b"Output: this is not json\n\n"
                )
            elif case_id == "non-snapshot-json":
                assert base_result.returncode == 1
                assert base_result.stdout == b""
                assert base_result.stderr == b"useorlose returned an invalid accounting snapshot\n"
