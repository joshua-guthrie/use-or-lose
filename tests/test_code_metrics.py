"""Fail-closed tests for scripts/lib/common/code_metrics.py (issue #251).

These tests feed canned tokei JSON and monkeypatch the ``_run_tokei_process``
subprocess seam, so no tokei binary, matplotlib, POSIX shell, or any real
executable is required on any platform.  The one PNG-render test skips
itself when matplotlib is unavailable.
"""

from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]

_CODE_METRICS = None


def _code_metrics():
    """Load code_metrics.py once per test session (same class objects)."""
    global _CODE_METRICS
    if _CODE_METRICS is None:
        spec = importlib.util.spec_from_file_location("code_metrics", ROOT / "scripts/lib/common/code_metrics.py")
        module = importlib.util.module_from_spec(spec)
        sys.modules[spec.name] = module
        spec.loader.exec_module(module)
        _CODE_METRICS = module
    return _CODE_METRICS


def make_payload(files):
    """Build tokei-shaped JSON for (language, path, code, comments) tuples.

    ``comments`` may be None (treated as 0) and a final element may carry an
    ``incomplete`` flag.
    """
    languages: dict = {}
    for language, path, code, comments, incomplete in files:
        entry = languages.setdefault(language, {"code": 0, "comments": 0, "blanks": 0, "reports": []})
        entry["code"] += code
        entry["comments"] += comments
        entry["reports"].append(
            {"name": f"./{path}", "stats": {"blanks": 0, "code": code, "comments": comments}, "incomplete": incomplete}
        )
    languages["Total"] = {"code": sum(entry["code"] for entry in languages.values())}
    return languages


def make_config(**overrides):
    """Return a valid config with small bucket globs, then apply overrides."""
    config = {
        "buckets": {
            "shared": {"label": "Shared", "globs": ["src/useorlose/**", "tests/**"]},
            "desktop": {"label": "Desktop", "globs": ["src/useorlose_gui/**"]},
            "android": {"label": "Android", "globs": ["android/app/src/**", "android/bridge/**"]},
        },
        "test_patterns": ["tests/**", "test/**", "androidTest/**", "*_test.*", "test_*.*", "*Test.kt"],
        "doc_patterns": ["*.md", "*.rst", "*.adoc", "docs/*.txt", "help/*.html"],
        "tokei_excludes": [".git"],
        "app_test_labels": {"app": "App Code (Production)", "test": "Test Code"},
        "chart": {"dpi": 150, "language_group_threshold_pct": 1.5},
        "image_base_url": "https://example.invalid/metrics",
    }
    config.update(overrides)
    return config


def compute(files, config=None, total_override=None):
    """Run compute_report over canned files; returns the report."""
    cm = _code_metrics()
    payload = make_payload(files)
    if total_override is not None:
        payload["Total"]["code"] = total_override
    return cm.compute_report(cm.iter_file_reports(payload), config or make_config(), cm.tokei_total_code(payload))


# ---------------------------------------------------------------------------
# Fail-closed categorization


def test_file_matching_two_buckets_raises():
    cm = _code_metrics()
    config = make_config(
        buckets={
            "shared": {"label": "Shared", "globs": ["src/**"]},
            "desktop": {"label": "Desktop", "globs": ["src/useorlose_gui/**"]},
            "android": {"label": "Android", "globs": ["android/**"]},
        }
    )
    with pytest.raises(cm.CodeMetricsError, match="several buckets"):
        compute([("Python", "src/useorlose_gui/app.py", 10, 0, False)], config=config)


def test_file_matching_no_bucket_raises():
    cm = _code_metrics()
    with pytest.raises(cm.CodeMetricsError, match="no architecture bucket"):
        compute([("Python", "orphan/thing.py", 10, 0, False)])


def test_tokei_total_mismatch_raises():
    cm = _code_metrics()
    with pytest.raises(cm.CodeMetricsError, match="does not equal"):
        compute([("Python", "src/useorlose/core.py", 10, 0, False)], total_override=999)


def test_missing_tokei_total_raises():
    cm = _code_metrics()
    payload = make_payload([("Python", "src/useorlose/core.py", 10, 0, False)])
    del payload["Total"]
    with pytest.raises(cm.CodeMetricsError, match="no 'Total'"):
        cm.compute_report(cm.iter_file_reports(payload), make_config(), None)


def test_duplicate_reported_path_raises():
    cm = _code_metrics()
    with pytest.raises(cm.CodeMetricsError, match="reported the file twice"):
        compute([("Python", "src/useorlose/a.py", 10, 0, False), ("Python", "src/useorlose/a.py", 5, 0, False)])


def test_tokei_spawn_failure_raises(monkeypatch):
    cm = _code_metrics()

    def boom(command, cwd):
        raise OSError("no such executable")

    monkeypatch.setattr(cm, "_run_tokei_process", boom)
    with pytest.raises(cm.CodeMetricsError, match="could not run tokei"):
        cm.run_tokei("tokei", ROOT, [])


def test_tokei_nonzero_exit_raises(monkeypatch):
    cm = _code_metrics()
    monkeypatch.setattr(
        cm,
        "_run_tokei_process",
        lambda command, cwd: subprocess.CompletedProcess(command, 1, "", "tokei exploded"),
    )
    with pytest.raises(cm.CodeMetricsError, match="tokei failed"):
        cm.run_tokei("tokei", ROOT, [])


def test_tokei_invalid_json_raises(monkeypatch):
    cm = _code_metrics()
    monkeypatch.setattr(
        cm,
        "_run_tokei_process",
        lambda command, cwd: subprocess.CompletedProcess(command, 0, "not json", ""),
    )
    with pytest.raises(cm.CodeMetricsError, match="invalid JSON"):
        cm.run_tokei("tokei", ROOT, [])


def test_run_tokei_builds_command_and_parses_json(monkeypatch):
    cm = _code_metrics()
    captured = {}

    def fake(command, cwd):
        captured["command"] = command
        captured["cwd"] = cwd
        return subprocess.CompletedProcess(command, 0, json.dumps({"Total": {"code": 7}}), "")

    monkeypatch.setattr(cm, "_run_tokei_process", fake)
    payload = cm.run_tokei("mytokei", ROOT, ["a", "b"])
    assert captured["command"] == ["mytokei", "--output", "json", "--exclude", "a", "--exclude", "b", "."]
    assert captured["cwd"] == ROOT
    assert payload == {"Total": {"code": 7}}


# ---------------------------------------------------------------------------
# Reconciliation on a valid set


def test_valid_set_reconciles_and_percentages_sum_to_100():
    cm = _code_metrics()
    report = compute(
        [
            ("Python", "src/useorlose/core.py", 100, 5, False),
            ("Python", "src/useorlose_gui/window.py", 60, 1, False),
            ("Kotlin", "android/app/src/main/Main.kt", 40, 2, False),
            ("Python", "android/bridge/src/bridge.py", 20, 0, False),
            ("Python", "tests/test_core.py", 30, 0, False),
            ("Kotlin", "android/app/src/androidTest/FlowTest.kt", 10, 0, False),
            ("Markdown", "docs/guide.md", 0, 12, False),
        ]
    )
    assert report.total_loc == 100 + 60 + 40 + 20 + 30 + 10
    assert report.architecture == {"shared": 130, "desktop": 60, "android": 70}
    assert report.app_lines == 220
    assert report.test_lines == 40
    assert report.doc_lines == 12
    assert report.languages == {"Kotlin": 50, "Python": 210}
    for kind in ("architecture", "language", "app_test"):
        slices = cm.chart_slices(report, make_config(), kind)
        assert sum(s.pct for s in slices) == pytest.approx(100.0)
        assert sum(s.lines for s in slices) == report.total_loc


def test_documentation_never_counted_in_loc():
    report = compute(
        [
            ("Markdown", "README.md", 0, 50, False),
            ("Plain Text", "docs/notes.txt", 4, 0, False),
            ("HTML", "help/about-useorlose-calendar.html", 17, 0, False),
            ("Python", "src/useorlose/core.py", 10, 0, False),
        ]
    )
    assert report.total_loc == 10
    assert report.doc_lines == 50 + 4 + 17
    assert report.architecture == {"shared": 10, "desktop": 0, "android": 0}
    assert report.languages == {"Python": 10}


def test_doc_files_skip_bucket_classification():
    # A Markdown file whose path matches no bucket glob must not raise.
    report = compute([("Markdown", "somewhere/outside/every/bucket.md", 0, 7, False)])
    assert report.total_loc == 0
    assert report.doc_lines == 7


# ---------------------------------------------------------------------------
# Test-vs-app patterns


@pytest.mark.parametrize(
    ("path", "expected"),
    [
        ("tests/test_core.py", True),
        ("android/app/src/test/FooTest.kt", True),
        ("android/app/src/androidTest/BarTest.kt", True),
        ("android/bridge/tests/row06_host_bridge.py", True),
        ("src/useorlose/helpers_test.py", True),
        ("android/app/src/main/Main.kt", False),
        ("src/useorlose/core.py", False),
        ("android/app/src/main/calendar/ReportHitTest.kt", True),
    ],
)
def test_test_patterns_include_depth_and_pinned_name_patterns(path, expected):
    cm = _code_metrics()
    patterns = make_config()["test_patterns"]
    assert cm.is_test_file(path, patterns) is expected


# ---------------------------------------------------------------------------
# Percentages


def test_percentages_sum_exactly_100():
    cm = _code_metrics()
    percentages = cm.display_percentages({"a": 1, "b": 1, "c": 1})
    assert percentages == {"a": 33.4, "b": 33.3, "c": 33.3}
    assert sum(percentages.values()) == pytest.approx(100.0)

    percentages = cm.display_percentages({"a": 5, "b": 3, "c": 2})
    assert percentages == {"a": 50.0, "b": 30.0, "c": 20.0}

    percentages = cm.display_percentages({"a": 999999, "b": 1})
    assert sum(percentages.values()) == pytest.approx(100.0)
    assert all(0.0 <= pct <= 100.0 for pct in percentages.values())


def test_percentages_empty_and_zero_total():
    cm = _code_metrics()
    assert cm.display_percentages({}) == {}
    assert cm.display_percentages({"a": 0}) == {"a": 0.0}


# ---------------------------------------------------------------------------
# Language slices


def test_language_slices_group_small_languages_into_other():
    cm = _code_metrics()
    report = cm.MetricsReport(
        total_loc=100,
        doc_lines=0,
        architecture={"shared": 100, "desktop": 0, "android": 0},
        languages={"Python": 97, "Kotlin": 1, "Shell": 1, "XML": 1},
        app_lines=100,
        test_lines=0,
        incomplete_paths=(),
    )
    slices = cm.chart_slices(report, make_config(), "language")
    assert [(s.name, s.lines) for s in slices] == [("Python", 97), ("Other", 3)]
    # Chart labels are honest roundings (issue §4.2); in this dataset the
    # table percentages happen to equal them because the rows sum to exactly
    # 100.0 without a remainder bump.
    table_pcts = cm.display_percentages(report.languages)
    assert slices[0].pct == table_pcts["Python"] == 97.0
    assert slices[1].pct == 3.0


def test_language_other_slice_uses_honest_rounding():
    cm = _code_metrics()
    report = cm.MetricsReport(
        total_loc=179830,
        doc_lines=0,
        architecture={"shared": 179830, "desktop": 0, "android": 0},
        languages={
            "Python": 79192,
            "JSON": 53073,
            "Kotlin": 45017,
            "Shell": 907,
            "XML": 791,
            "PowerShell": 265,
            "SVG": 264,
            "TOML": 199,
            "RPM Specfile": 62,
            "Batch": 40,
            "Makefile": 20,
            "Plain Text": 0,
            "Prolog": 0,
        },
        app_lines=179830,
        test_lines=0,
        incomplete_paths=(),
    )
    slices = cm.chart_slices(report, make_config(), "language")
    other = next(slice_ for slice_ in slices if slice_.name == "Other")
    assert other.lines == 2548
    # 2548 / 179830 = 1.4169% -> the label is the honest rounding 1.4, not a
    # forced 1.5 that would make the chart labels total 100.0.
    assert other.pct == 1.4
    # Kept languages still match their table rows exactly.
    table_pcts = cm.display_percentages(report.languages)
    for slice_ in slices:
        if slice_.name != "Other":
            assert slice_.pct == table_pcts[slice_.name]
    # The table totals 100.0% (largest-remainder, issue §7) while the honest
    # chart labels may not: here they sum to 99.9.
    assert sum(table_pcts.values()) == pytest.approx(100.0)
    assert sum(slice_.pct for slice_ in slices) == pytest.approx(99.9)


def test_chart_labels_honest_while_table_bumps_one_row():
    cm = _code_metrics()
    report = cm.MetricsReport(
        total_loc=3,
        doc_lines=0,
        architecture={"shared": 1, "desktop": 1, "android": 1},
        languages={"Python": 3},
        app_lines=3,
        test_lines=0,
        incomplete_paths=(),
    )
    # Chart labels: the honest rounding of each slice (issue §4.2) - they sum
    # to 99.9 and are not forced to total 100.0.
    slices = cm.chart_slices(report, make_config(), "architecture")
    assert [s.pct for s in slices] == [33.3, 33.3, 33.3]
    # Table rows: largest-remainder totals exactly 100.0 (issue §7), so one
    # row differs from its chart label by the 0.1 remainder.
    table_pcts = cm.display_percentages({"shared": 1, "desktop": 1, "android": 1})
    assert sorted(table_pcts.values()) == [33.3, 33.3, 33.4]
    assert sum(table_pcts.values()) == pytest.approx(100.0)


def test_language_slices_keep_all_when_none_below_threshold():
    cm = _code_metrics()
    report = cm.MetricsReport(
        total_loc=100,
        doc_lines=0,
        architecture={"shared": 100, "desktop": 0, "android": 0},
        languages={"Python": 60, "Kotlin": 40},
        app_lines=100,
        test_lines=0,
        incomplete_paths=(),
    )
    slices = cm.chart_slices(report, make_config(), "language")
    assert [(s.name, s.lines) for s in slices] == [("Python", 60), ("Kotlin", 40)]


# ---------------------------------------------------------------------------
# Markdown block (§5.3 layout)


def test_markdown_block_matches_issue_layout():
    cm = _code_metrics()
    report = cm.MetricsReport(
        total_loc=1000,
        doc_lines=123,
        architecture={"shared": 500, "desktop": 300, "android": 200},
        languages={"Python": 600, "Kotlin": 400},
        app_lines=700,
        test_lines=300,
        incomplete_paths=(),
    )
    block = cm.render_markdown_block(report, make_config(), "2026-12-31 12:34", "abc1234")
    assert block.startswith(cm.BLOCK_START)
    assert block.rstrip().endswith(cm.BLOCK_END)
    assert "*Last updated: 2026-12-31 12:34 UTC (`abc1234`)*" in block
    assert "* **Total Lines of Code (LOC):** 1,000" in block
    assert "* **Total Lines of Documentation:** 123" in block
    assert "![LOC by Architecture](https://example.invalid/metrics/loc-by-architecture.png)" in block
    assert "![LOC by Language](https://example.invalid/metrics/loc-by-language.png)" in block
    assert "![App vs Test LOC](https://example.invalid/metrics/loc-app-vs-test.png)" in block
    assert "| Shared | 500 | 50.0% |" in block
    assert "| Desktop | 300 | 30.0% |" in block
    assert "| Android | 200 | 20.0% |" in block
    assert "| Python | 600 | 60.0% |" in block
    assert "| Kotlin | 400 | 40.0% |" in block
    assert "| App Code (Production) | 700 | 70.0% |" in block
    assert "| Test Code | 300 | 30.0% |" in block
    assert block.count("| **Total** | **1,000** | **100.0%** |") == 3


# ---------------------------------------------------------------------------
# Chart rendering (skipped when matplotlib is not installed)


def test_render_charts_writes_three_pngs(tmp_path):
    pytest.importorskip("matplotlib")
    cm = _code_metrics()
    report = cm.MetricsReport(
        total_loc=100,
        doc_lines=0,
        architecture={"shared": 50, "desktop": 30, "android": 20},
        languages={"Python": 100},
        app_lines=60,
        test_lines=40,
        incomplete_paths=(),
    )
    written = cm.render_charts(report, make_config(), tmp_path, "2026-12-31 12:34", "abc1234")
    names = [path.name for path in written]
    assert names == [cm.ARCHITECTURE_CHART, cm.LANGUAGE_CHART, cm.APP_TEST_CHART]
    for path in written:
        assert path.is_file() and path.stat().st_size > 0


# ---------------------------------------------------------------------------
# Config validation


def test_config_missing_bucket_key_raises(tmp_path):
    cm = _code_metrics()
    config = make_config()
    del config["buckets"]["android"]
    path = tmp_path / "config.json"
    path.write_text(json.dumps(config), encoding="utf-8")
    with pytest.raises(cm.CodeMetricsError, match="missing keys: android"):
        cm.load_config(path)


def test_config_empty_globs_raise(tmp_path):
    cm = _code_metrics()
    config = make_config()
    config["buckets"]["shared"]["globs"] = []
    path = tmp_path / "config.json"
    path.write_text(json.dumps(config), encoding="utf-8")
    with pytest.raises(cm.CodeMetricsError, match="globs"):
        cm.load_config(path)


def test_config_missing_test_patterns_raise(tmp_path):
    cm = _code_metrics()
    config = make_config()
    del config["test_patterns"]
    path = tmp_path / "config.json"
    path.write_text(json.dumps(config), encoding="utf-8")
    with pytest.raises(cm.CodeMetricsError, match="test_patterns"):
        cm.load_config(path)


def test_production_config_loads():
    cm = _code_metrics()
    config = cm.load_config(ROOT / "scripts/lib/common/metrics_config.json")
    assert set(config["buckets"]) == {"shared", "desktop", "android"}
    assert config["chart"]["dpi"] == 150
    assert config["image_base_url"].startswith("https://")
