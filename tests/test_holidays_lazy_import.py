"""I235: the third-party ``holidays`` package loads only when it is needed.

Each check runs in a fresh Python process. An ``atexit`` marker is
installed to stderr **before** the CLI (or the generation call) runs, so
``HOLIDAYS_LOADED=False`` means the whole process never imported the
``holidays`` package. A failed or unexecuted CLI cannot pass: exit status
and useful command output are asserted alongside the marker.

Store and fixture paths are passed as command-line arguments; they are
never interpolated into the Python source executed by the child process.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

SRC = Path(__file__).resolve().parent.parent / "src"
FIXTURE_STORE = Path(__file__).resolve().parent.parent / "android" / "qa" / "fixtures" / "calendar-2026"
ICS_FIXTURE = Path(__file__).resolve().parent / "fixtures" / "opm-holiday-sample.ics"

ICS_SHA256 = "e44301ca5f7f4a6e6ac6f4d2b75086f10d079eea27db3525c8ef89264a7bd768"
STORE_DIGESTS = {
    "config.json": "af661f09d1e11368202bd278d6538fe9f609959db63649f02c4d32fb92302aaf",
    "leave_years/2026.json": "c361f5afac82c494876088e399940b8c04b58cadc50c21086e6f4191d000e2be",
    "holiday_cache/federal_holidays_2026.json": ("f252e13278065cf60000966accddc8d567e138448924862030545eb9458f5341"),
}

# atexit marker goes in before any useorlose import. sys.argv[1:] carries
# the CLI arguments passed after the -c program text.
MARKER_CLI_CODE = """\
import atexit
import sys

atexit.register(
    lambda: print(
        "HOLIDAYS_LOADED=" + ("True" if "holidays" in sys.modules else "False"),
        file=sys.stderr,
    )
)
from useorlose.__main__ import main

sys.argv = ["useorlose", *sys.argv[1:]]
main()
"""

# OPM path with a stubbed download: no network, no `holidays` import.
MARKER_OPM_CODE = """\
import atexit
import json
import sys
from pathlib import Path

atexit.register(
    lambda: print(
        "HOLIDAYS_LOADED=" + ("True" if "holidays" in sys.modules else "False"),
        file=sys.stderr,
    )
)
import useorlose.holidays as holidays_module

ics_path, store_path = Path(sys.argv[1]), Path(sys.argv[2])
holidays_module.download_ics = lambda url: ics_path.read_bytes()
result = holidays_module.generate_federal_holidays(2026, store_path, source="opm_ics")
json.dump(result, sys.stdout)
"""


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _candidate_env() -> dict[str, str]:
    """Child environment that always resolves the candidate source first."""
    env = os.environ.copy()
    existing = env.get("PYTHONPATH")
    env["PYTHONPATH"] = str(SRC) if not existing else f"{SRC}{os.pathsep}{existing}"
    return env


def _run_cli(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-c", MARKER_CLI_CODE, *args],
        capture_output=True,
        text=True,
        timeout=180,
        env=_candidate_env(),
    )


def _marker(proc: subprocess.CompletedProcess[str]) -> str:
    lines = [line for line in proc.stderr.splitlines() if line.startswith("HOLIDAYS_LOADED=")]
    assert len(lines) == 1, (
        f"expected exactly one HOLIDAYS_LOADED marker on stderr, got {lines!r}\n"
        f"stderr={proc.stderr!r}\nstdout={proc.stdout!r}"
    )
    return lines[0].split("=", 1)[1]


@pytest.fixture()
def fixture_store(tmp_path: Path) -> Path:
    """A scratch copy of the pinned calendar-2026 fixture, digests checked."""
    store = tmp_path / "calendar-2026-copy"
    shutil.copytree(FIXTURE_STORE, store)
    for rel, digest in STORE_DIGESTS.items():
        assert _sha256(store / rel) == digest, f"fixture digest drift: {rel}"
    return store


@pytest.fixture()
def ics_copy(tmp_path: Path) -> Path:
    ics = tmp_path / "opm-holiday-sample.ics"
    shutil.copyfile(ICS_FIXTURE, ics)
    assert _sha256(ics) == ICS_SHA256
    return ics


def test_help_does_not_load_holidays() -> None:
    proc = _run_cli("--help")
    assert proc.returncode == 0, f"stderr={proc.stderr!r}"
    assert "holidays" in proc.stdout
    assert _marker(proc) == "False"


def test_years_json_does_not_load_holidays(fixture_store: Path) -> None:
    proc = _run_cli("years", "--json", "--data-dir", str(fixture_store))
    assert proc.returncode == 0, f"stderr={proc.stderr!r}"
    payload = json.loads(proc.stdout)
    years = {record.get("leave_year"): record for record in payload.get("years", [])}
    assert years.get(2026, {}).get("valid") is True, payload
    assert _marker(proc) == "False"


def test_cached_list_does_not_load_holidays(fixture_store: Path) -> None:
    proc = _run_cli("holidays", "--action", "list", "--year", "2026", "--data-dir", str(fixture_store))
    assert proc.returncode == 0, f"stderr={proc.stderr!r}"
    assert "2026-01-01" in proc.stdout
    assert "New Year's Day" in proc.stdout
    assert _marker(proc) == "False"


def test_generate_loads_holidays(tmp_path: Path) -> None:
    gen = tmp_path / "gen-store"
    proc = _run_cli("holidays", "--action", "generate", "--year", "2026", "--data-dir", str(gen))
    assert proc.returncode == 0, f"stderr={proc.stderr!r}"
    assert _marker(proc) == "True"
    cache = json.loads((gen / "holiday_cache" / "federal_holidays_2026.json").read_text())
    assert cache["source"] == "python_holidays"
    assert cache["year"] == 2026
    new_years = [h for h in cache["holidays"] if h.get("name") == "New Year's Day"]
    assert any(h.get("actual_date") == "2026-01-01" for h in new_years)


def test_import_ics_does_not_load_holidays(tmp_path: Path, ics_copy: Path) -> None:
    store = tmp_path / "ics-store"
    proc = _run_cli(
        "holidays",
        "--action",
        "import-ics",
        "--year",
        "2026",
        "--file",
        str(ics_copy),
        "--data-dir",
        str(store),
    )
    assert proc.returncode == 0, f"stderr={proc.stderr!r}"
    assert _marker(proc) == "False"
    cache = json.loads((store / "holiday_cache" / "federal_holidays_2026.json").read_text())
    assert cache["source"] == "opm_ics"
    assert sorted(h.get("actual_date") for h in cache["holidays"]) == [
        "2026-01-01",
        "2026-01-19",
        "2027-01-01",
    ]


def test_opm_generation_with_stubbed_download_does_not_load_holidays(tmp_path: Path, ics_copy: Path) -> None:
    store = tmp_path / "opm-store"
    proc = subprocess.run(
        [sys.executable, "-c", MARKER_OPM_CODE, str(ics_copy), str(store)],
        capture_output=True,
        text=True,
        timeout=180,
        env=_candidate_env(),
    )
    assert proc.returncode == 0, f"stderr={proc.stderr!r}"
    assert _marker(proc) == "False"
    result = json.loads(proc.stdout)
    assert result["source"] == "opm_ics"
    assert result["year"] == 2026
    rows = [(h["actual_date"], h["name"]) for h in result["holidays"]]
    assert len(rows) == 2
    assert ("2026-01-01", "New Year's Day") in rows
    assert ("2026-01-19", "Birthday of Martin Luther King, Jr.") in rows
