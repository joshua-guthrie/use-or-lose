"""Checkpoint B contract and base-vs-candidate byte parity for the shared month text helpers.

Issue #236: ``render/_month_text.py`` now holds the four text operations the
month PNG layout and the calendar PDF layout both need — ``_month_name``,
``_format_generated``, ``_wrap`` and ``_entry_parts`` — so the two layouts can
never drift apart. The two ``_fmt`` functions stay separate on purpose: the
month PNG has a signed path that can show a minus where the PDF balance-table
helper displays an absolute value.

The two-source (base vs candidate) artifact captures are opt-in: set
``I236_BASE_SRC`` to an unpacked ``git archive <base-revision> src`` directory.
When set, the worker subprocesses assert ``useorlose.render.__file__`` resolves
under the requested tree and the parity cases never skip. Without it, CI still
runs the helper edge cases and the candidate-side checks.
"""

import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
CALENDAR = ROOT / "android" / "qa" / "fixtures" / "calendar-2026"
DENSE = ROOT / "android" / "qa" / "fixtures" / "dense-month-fixture" / "dense-month"
BASE_SRC = Path(os.environ["I236_BASE_SRC"]) if os.environ.get("I236_BASE_SRC") else None

_WORKER = """\
import hashlib
import json
import sys
from pathlib import Path

import useorlose.render


def load_files(fixture: Path) -> dict:
    files: dict = {}
    for path in sorted(fixture.rglob("*.json")):
        files[path.relative_to(fixture).as_posix()] = json.loads(path.read_text(encoding="utf-8"))
    return files


def main() -> None:
    outdir = Path(sys.argv[1])
    calendar = load_files(Path(sys.argv[2]))
    dense = load_files(Path(sys.argv[3]))

    from useorlose.render import render_calendar, render_calendar_pdf, render_png
    from useorlose.report_data import ReportRequest, build_report, result_payload

    artifacts = {}

    def record(name: str, data: bytes) -> None:
        artifacts[name] = {"sha256": hashlib.sha256(data).hexdigest(), "size": len(data)}
        (outdir / name).write_bytes(data)

    request = ReportRequest(family="month", year=2026, month=1, cutoff="2026-01-16")
    for label, files in (("calendar", calendar), ("dense", dense)):
        result = build_report(files, request, local_date="2026-01-16")
        for profile in ("month-1920", "month-3840"):
            record(f"{label}-{profile}.png", render_png(result_payload(result, profile=profile)))
        record(f"{label}-calendar-png.png", render_calendar(files, 2026, 1, local_date="2026-01-16", format="png"))
        record(f"{label}-calendar.pdf", render_calendar_pdf(files, 2026, 1, local_date="2026-01-16"))

    record(
        "calendar-january-2027.pdf",
        render_calendar_pdf(calendar, 2026, 1, local_date="2027-01-05", calendar_year=2027),
    )

    print("useorlose.render file:", useorlose.render.__file__)
    print(json.dumps(artifacts, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
"""


# ---------------------------------------------------------------- helper edge cases


def test_wrap_keeps_two_lines_and_never_splits_oversized_words():
    from useorlose.render._month_text import _wrap

    assert _wrap("", 10) == []
    assert _wrap("   ", 10) == []
    assert _wrap("ab cd", 5) == ["ab cd"]
    assert _wrap("ab cd", 4) == ["ab", "cd"]
    assert _wrap("aa bb cc", 4) == ["aa", "bb"]  # the third line is discarded
    assert _wrap("verylongword", 4) == ["verylongword"]  # oversized words are never split
    assert _wrap("aa verylongword cc", 6) == ["aa", "verylongword"]
    assert _wrap("New Year\u2019s Day", 16) == ["New Year\u2019s Day"]


def test_format_generated_handles_ordinary_date_only_and_invalid_stamps():
    from useorlose.render._month_text import _format_generated

    assert _format_generated("2026-01-16 12:00") == "January 16, 2026 12:00"
    assert _format_generated("2026-01-16") == "January 16, 2026 00:00"
    assert _format_generated("2026-12-31 23:59") == "December 31, 2026 23:59"
    assert _format_generated("not-a-date 12:00") == "not-a-date 12:00"
    assert _format_generated("2026-13-40 09:30") == "2026-13-40 09:30"


def test_month_name_is_the_locale_month():
    from useorlose.render._month_text import _month_name

    assert _month_name(1) == "January"
    assert _month_name(12) == "December"
    assert _month_name(0) == ""


def test_entry_parts_keep_the_short_label_and_signed_balance_display():
    from useorlose.render._month_text import _entry_parts

    assert _entry_parts({"category": "annual", "direction": "used", "hours": 8, "status": "approved"}) == (
        "A",
        "-8.00",
    )
    assert _entry_parts({"category": "sick", "direction": "earned", "hours": 4, "status": "reconciled"}) == (
        "S",
        "+4.00",
    )
    # D4 (#183): hundredths with ties away from zero.
    assert _entry_parts({"category": "annual", "direction": "used", "hours": 1.125, "status": "approved"}) == (
        "A",
        "-1.13",
    )
    # A denied entry contributes nothing, and the display keeps positive zero.
    assert _entry_parts({"category": "annual", "direction": "used", "hours": 8, "status": "denied"}) == (
        "A",
        "+0.00",
    )
    # A tiny negative value rounds to positive zero, never "-0.00".
    assert _entry_parts({"category": "annual", "direction": "used", "hours": 0.004, "status": "approved"}) == (
        "A",
        "+0.00",
    )
    # Unknown categories fall back to the key.
    assert _entry_parts({"category": "custom", "direction": "used", "hours": 1, "status": "approved"}) == (
        "custom",
        "-1.00",
    )
    # An entry with no direction is malformed and raises (unchanged behavior).
    with pytest.raises(ValueError):
        _entry_parts({})


def test_both_layouts_share_one_copy_of_each_helper():
    from useorlose.render._month_text import _entry_parts, _format_generated, _month_name, _wrap
    from useorlose.render.calendar_pdf import _entry_parts as pdf_entry_parts
    from useorlose.render.calendar_pdf import _format_generated as pdf_format_generated
    from useorlose.render.calendar_pdf import _month_name as pdf_month_name
    from useorlose.render.calendar_pdf import _wrap as pdf_wrap
    from useorlose.render.layouts.month import _entry_parts as month_entry_parts
    from useorlose.render.layouts.month import _format_generated as month_format_generated
    from useorlose.render.layouts.month import _month_name as month_month_name
    from useorlose.render.layouts.month import _wrap as month_wrap

    for shared, pdf_name, month_name in (
        (_wrap, pdf_wrap, month_wrap),
        (_month_name, pdf_month_name, month_month_name),
        (_format_generated, pdf_format_generated, month_format_generated),
        (_entry_parts, pdf_entry_parts, month_entry_parts),
    ):
        assert shared is pdf_name is month_name

    # The private `_wrap` name stays available on calendar_pdf for the existing
    # encoding tests, and the two `_fmt` functions remain separate by design.
    from useorlose.render.calendar_pdf import _fmt as pdf_fmt
    from useorlose.render.layouts.month import _fmt as month_fmt

    assert pdf_fmt is not month_fmt
    assert pdf_fmt(-1.125) == "1.13"  # the PDF table shows the absolute value
    assert month_fmt(-1.125) == "-1.13"  # the month PNG has the signed path


def test_month_profiles_keep_empty_regions_and_the_combined_png_is_the_png_only_bytes():
    from useorlose.render import render_png, render_png_hit_regions, render_png_with_hit_regions
    from useorlose.report_data import ReportRequest, build_report, result_payload

    files = _load_fixture(CALENDAR)
    result = build_report(
        files, ReportRequest(family="month", year=2026, month=1, cutoff="2026-01-16"), local_date="2026-01-16"
    )
    for profile in ("month-1920", "month-3840"):
        payload = result_payload(result, profile=profile)
        assert render_png_hit_regions(payload) == []
        combined_bytes, regions = render_png_with_hit_regions(payload)
        assert regions == []
        assert combined_bytes == render_png(payload)


def _load_fixture(fixture: Path) -> dict:
    files: dict = {}
    for path in sorted(fixture.rglob("*")):
        if path.is_file() and path.suffix == ".json":
            files[path.relative_to(fixture).as_posix()] = json.loads(path.read_text(encoding="utf-8"))
    return files


def _fixture_digest(fixture: Path) -> str:
    manifest = json.loads(fixture.with_suffix(".manifest.json").read_text(encoding="utf-8"))["store"]
    hashes = {name: hashlib.sha256((fixture / name).read_bytes()).hexdigest() for name in manifest["files"]}
    assert hashes == manifest["files"], f"{fixture.name} file hashes drifted from the manifest"
    return hashlib.sha256(
        "".join(f"{name}\0{digest}\n" for name, digest in sorted(hashes.items())).encode()
    ).hexdigest()


# ---------------------------------------------------------------- B1 artifact oracle


@pytest.fixture(scope="module")
def parity_data(tmp_path_factory):
    if sys.platform.startswith("win"):
        pytest.skip("the two-source month artifact captures run on Linux only")
    if BASE_SRC is None:
        pytest.skip("set I236_BASE_SRC to an unpacked git archive of the base src to run the parity captures")
    if not (BASE_SRC / "useorlose" / "render" / "__init__.py").is_file():
        raise AssertionError(f"I236_BASE_SRC ({BASE_SRC}) does not look like an unpacked src tree")

    scratch = tmp_path_factory.mktemp("i236-b-parity")
    worker = scratch / "worker.py"
    worker.write_text(_WORKER, encoding="utf-8")
    (scratch / "out-base").mkdir()
    (scratch / "out-candidate").mkdir()

    calendar_digest = _fixture_digest(CALENDAR)
    dense_digest = _fixture_digest(DENSE)
    assert calendar_digest == "03e9e1757f73015b356b900703a13a88390e854f274c7bce78bd2f9f00c7aea9"
    assert dense_digest == "3ace148e2c472087616f773c5152ff519dac8ed9f71914548a2ed0958f7bbcc8"

    parity_data = {
        "scratch": scratch,
        "worker": worker,
        "base_src": BASE_SRC,
        "candidate_src": ROOT / "src",
        "calendar": CALENDAR,
        "dense": DENSE,
        "receipts": {"calendar_fixture_digest": calendar_digest, "dense_fixture_digest": dense_digest},
    }
    yield parity_data

    receipts_dir = os.environ.get("I236_RECEIPTS_DIR")
    receipts_path = (
        Path(receipts_dir) / "i236-b1-parity-receipts.json"
        if receipts_dir
        else scratch / "i236-b1-parity-receipts.json"
    )
    receipts_path.parent.mkdir(parents=True, exist_ok=True)
    receipts_path.write_text(json.dumps(parity_data["receipts"], indent=2) + "\n", encoding="utf-8")


def _run_worker(parity_data, tree_src: Path, outdir: Path):
    env = os.environ.copy()
    env.update(
        {
            "PYTHONPATH": str(tree_src),
            "XDG_CACHE_HOME": str(parity_data["scratch"] / "xdg" / "cache"),
            "XDG_CONFIG_HOME": str(parity_data["scratch"] / "xdg" / "config"),
            "XDG_DATA_HOME": str(parity_data["scratch"] / "xdg" / "data"),
            "XDG_STATE_HOME": str(parity_data["scratch"] / "xdg" / "state"),
            "XDG_RUNTIME_DIR": str(parity_data["scratch"] / "xdg" / "runtime"),
            "TMPDIR": str(parity_data["scratch"] / "xdg" / "tmp"),
            "QT_QPA_PLATFORM": "offscreen",
            "LC_ALL": "C",
            "TZ": "America/New_York",
        }
    )
    for key in ("XDG_CACHE_HOME", "XDG_CONFIG_HOME", "XDG_DATA_HOME", "XDG_STATE_HOME", "XDG_RUNTIME_DIR", "TMPDIR"):
        Path(env[key]).mkdir(parents=True, exist_ok=True)
    result = subprocess.run(
        [
            sys.executable,
            str(parity_data["worker"]),
            str(outdir),
            str(parity_data["calendar"]),
            str(parity_data["dense"]),
        ],
        capture_output=True,
        env=env,
        cwd=str(parity_data["scratch"]),
        check=False,
    )
    assert result.returncode == 0, result.stderr.decode(errors="replace")
    lines = result.stdout.decode().splitlines()
    assert lines[0].startswith("useorlose.render file: ")
    resolved = lines[0].split("useorlose.render file: ", 1)[1]
    assert resolved.startswith(str(tree_src) + "/"), resolved
    artifacts = json.loads("\n".join(lines[1:]))
    return artifacts, resolved


def test_b1_month_and_calendar_artifacts_are_byte_identical_across_revisions(parity_data):
    runs = {}
    for revision, tree_src, outdir in (
        ("base", parity_data["base_src"], parity_data["scratch"] / "out-base"),
        ("candidate", parity_data["candidate_src"], parity_data["scratch"] / "out-candidate"),
    ):
        artifacts, resolved = _run_worker(parity_data, tree_src, outdir)
        runs[revision] = (artifacts, resolved)

    base_artifacts, _ = runs["base"]
    candidate_artifacts, _ = runs["candidate"]
    assert set(base_artifacts) == set(candidate_artifacts)
    for name, base_meta in sorted(base_artifacts.items()):
        candidate_meta = candidate_artifacts[name]
        assert candidate_meta == base_meta, name
        base_bytes = (parity_data["scratch"] / "out-base" / name).read_bytes()
        candidate_bytes = (parity_data["scratch"] / "out-candidate" / name).read_bytes()
        assert base_bytes == candidate_bytes, name
        assert len(base_bytes) == base_meta["size"]
        assert hashlib.sha256(base_bytes).hexdigest() == base_meta["sha256"]
        if name.endswith(".png"):
            assert base_bytes.startswith(b"\x89PNG\r\n\x1a\n")
        else:
            assert base_bytes.startswith(b"%PDF-1.4")
        parity_data["receipts"].setdefault("artifacts", {})[name] = {
            "sha256": base_meta["sha256"],
            "size": base_meta["size"],
        }

    # Both revisions resolved their own tree (never the editable install).
    assert runs["base"][1].startswith(str(parity_data["base_src"]) + "/")
    assert runs["candidate"][1].startswith(str(parity_data["candidate_src"]) + "/")

    # No generated artifacts are retained in git: everything lives in scratch.
