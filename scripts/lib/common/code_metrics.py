#!/usr/bin/env python3
"""Count repository lines of code with tokei into exclusive buckets (issue #251).

The pipeline, per `metrics_config.json` next to this file:

1. Run ``tokei --output json`` over the repository root with the configured
   exclusions, so tokei's own totals already exclude generated/vendor files.
   Before counting, immediate child directories of the root that contain a
   ``.git`` entry (nested checkouts and linked worktrees) are detected and
   added to the exclusions dynamically - a stray full-project copy inside
   the repository must never be counted twice (issue #251 defect fix).
2. Reconcile against git (the owner's "only count code we wrote"
   guarantee): every counted file must be in ``git ls-files``, and every
   tracked file that tokei's own defaults would report must be counted
   unless it matches a configured exclusion pattern.  A second,
   exclude-free tokei pass establishes tokei's default universe so its
   built-in skips (ignore files, hidden paths, binaries, unknown
   languages) are never second-guessed.  Violations fail the run with a
   named list.
3. Map every reported file to exactly one of the three mutually exclusive
   architecture buckets (shared / desktop / android) and to exactly one of
   app vs. test.  Documentation files are counted separately and excluded
   from all LOC totals.
4. Fail closed (non-zero exit) whenever a file matches zero or several
   buckets, whenever tokei's own totals do not reconcile with the per-file
   numbers, whenever the bucket/app-test sums do not add up to the total,
   or whenever tokei still reports a file inside an excluded nested
   repository.
5. Render three pie charts (150 DPI, white background, name + exact count +
   percentage labels, title + UTC timestamp + short SHA) into
   ``assets/code-metrics/``.
6. Emit the ``<!-- CODE-METRICS-START -->`` ... ``<!-- CODE-METRICS-END -->``
   Markdown block (issue #251 §5.3) to stdout, optionally to a file
   (``--write-markdown``), and to the GitHub step summary when
   ``GITHUB_STEP_SUMMARY`` is set.  Phase 1 renders text only; this script
   never writes the wiki.

matplotlib is imported lazily inside :func:`render_charts` so that the
categorization and reconciliation logic stays usable without it.
"""

from __future__ import annotations

import argparse
import fnmatch
import json
import math
import os
import subprocess
import sys
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping

DEFAULT_CONFIG = Path(__file__).with_name("metrics_config.json")

REQUIRED_BUCKET_KEYS = ("shared", "desktop", "android")
ARCHITECTURE_CHART = "loc-by-architecture.png"
LANGUAGE_CHART = "loc-by-language.png"
APP_TEST_CHART = "loc-app-vs-test.png"
BLOCK_START = "<!-- CODE-METRICS-START -->"
BLOCK_END = "<!-- CODE-METRICS-END -->"


class CodeMetricsError(RuntimeError):
    """Raised whenever any fail-closed invariant of issue #251 is violated."""


@dataclass(frozen=True)
class FileReport:
    """One file as reported by tokei."""

    path: str
    language: str
    code: int
    comments: int
    blanks: int
    incomplete: bool


@dataclass(frozen=True)
class Slice:
    """One pie-chart slice with its display percentage."""

    name: str
    lines: int
    pct: float


@dataclass(frozen=True)
class MetricsReport:
    """Reconciled metrics ready for charts and the Markdown block."""

    total_loc: int
    doc_lines: int
    architecture: dict[str, int]
    languages: dict[str, int]
    app_lines: int
    test_lines: int
    incomplete_paths: tuple[str, ...]
    excluded_nested_repos: tuple[str, ...] = ()


# ---------------------------------------------------------------------------
# Configuration


def load_config(path: Path | str) -> dict[str, Any]:
    """Load and validate ``metrics_config.json``; raise on malformed input."""
    raw = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise CodeMetricsError(f"config {path} must be a JSON object")
    buckets = raw.get("buckets")
    if not isinstance(buckets, dict) or not buckets:
        raise CodeMetricsError("config 'buckets' must be a non-empty object")
    missing = [key for key in REQUIRED_BUCKET_KEYS if key not in buckets]
    if missing:
        raise CodeMetricsError(f"config 'buckets' is missing keys: {', '.join(missing)}")
    for key, bucket in buckets.items():
        if not isinstance(bucket, dict):
            raise CodeMetricsError(f"config bucket '{key}' must be an object")
        label = bucket.get("label")
        globs = bucket.get("globs")
        if not isinstance(label, str) or not label:
            raise CodeMetricsError(f"config bucket '{key}' needs a non-empty 'label'")
        if not isinstance(globs, list) or not globs or not all(isinstance(g, str) for g in globs):
            raise CodeMetricsError(f"config bucket '{key}' needs a non-empty 'globs' list of strings")
    for field in ("test_patterns", "doc_patterns", "tokei_excludes"):
        value = raw.get(field)
        if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
            raise CodeMetricsError(f"config '{field}' must be a list of strings")
    labels = raw.get("app_test_labels")
    if not isinstance(labels, dict) or "app" not in labels or "test" not in labels:
        raise CodeMetricsError("config 'app_test_labels' needs 'app' and 'test' entries")
    chart = raw.get("chart", {})
    if not isinstance(chart, dict) or not isinstance(chart.get("dpi"), int) or chart["dpi"] < 1:
        raise CodeMetricsError("config 'chart.dpi' must be a positive integer")
    if not isinstance(chart.get("language_group_threshold_pct"), (int, float)):
        raise CodeMetricsError("config 'chart.language_group_threshold_pct' must be a number")
    image_base_url = raw.get("image_base_url")
    if not isinstance(image_base_url, str) or not image_base_url:
        raise CodeMetricsError("config 'image_base_url' must be a non-empty string")
    return raw


# ---------------------------------------------------------------------------
# tokei


def _run_tokei_process(command: list[str], cwd: Path) -> subprocess.CompletedProcess[str]:
    """Run one tokei subprocess and return the completed result.

    Kept as a single-call seam so tests can inject canned results without
    creating real executables (the Windows CI runner has no POSIX shell or
    ``/bin/false``).
    """
    return subprocess.run(command, cwd=cwd, capture_output=True, text=True, check=False)


def run_tokei(tokei_binary: str, root: Path, excludes: list[str]) -> dict[str, Any]:
    """Run tokei on ``root`` and return the parsed JSON output."""
    command = [tokei_binary, "--output", "json"]
    for pattern in excludes:
        command.extend(["--exclude", pattern])
    command.append(".")
    try:
        completed = _run_tokei_process(command, root)
    except OSError as exc:
        raise CodeMetricsError(f"could not run tokei binary {tokei_binary!r}: {exc}") from exc
    if completed.returncode != 0:
        detail = (completed.stderr or completed.stdout or "").strip()
        raise CodeMetricsError(f"tokei failed (exit {completed.returncode}): {detail}")
    try:
        payload = json.loads(completed.stdout)
    except json.JSONDecodeError as exc:
        raise CodeMetricsError(f"tokei returned invalid JSON: {exc}") from exc
    if not isinstance(payload, dict):
        raise CodeMetricsError("tokei JSON output must be an object")
    return payload


def iter_file_reports(payload: Mapping[str, Any]) -> list[FileReport]:
    """Extract every per-file report from tokei's JSON output."""
    reports: list[FileReport] = []
    for language, entry in payload.items():
        if language == "Total" or not isinstance(entry, dict):
            continue
        for item in entry.get("reports", []):
            name = item.get("name")
            stats = item.get("stats", {})
            if not isinstance(name, str) or not isinstance(stats, Mapping):
                raise CodeMetricsError(f"malformed tokei report for language {language!r}")
            path = name[2:] if name.startswith("./") else name
            reports.append(
                FileReport(
                    path=path,
                    language=language,
                    code=int(stats.get("code", 0)),
                    comments=int(stats.get("comments", 0)),
                    blanks=int(stats.get("blanks", 0)),
                    incomplete=bool(item.get("incomplete", False)),
                )
            )
    return reports


def tokei_total_code(payload: Mapping[str, Any]) -> int | None:
    """Return tokei's own total code lines, tolerating output-schema drift."""
    total = payload.get("Total")
    if isinstance(total, Mapping) and "code" in total:
        return int(total["code"])
    return None


# ---------------------------------------------------------------------------
# Nested repository detection (issue #251 defect fix)


def find_nested_repos(root: Path) -> list[Path]:
    """Return immediate child directories of ``root`` that contain a ``.git`` entry.

    A nested checkout carries ``.git`` as a directory; a linked worktree
    carries it as a file (``gitdir: <path>``).  Both are detected.  Only
    immediate children are scanned - nested copies deeper in the tree are
    covered by the fail-closed re-check in :func:`compute_report` only when
    a ``.git`` marker sits directly under the root, which is the defect's
    shape.  Symlinked directories are skipped because tokei's walker does
    not follow symlinks, so they cannot be counted anyway.  The result is
    sorted by name for deterministic exclusion lists and output.
    """
    nested: list[Path] = []
    try:
        children = list(root.iterdir())
    except OSError:
        return nested
    for child in children:
        if not child.is_dir() or child.is_symlink():
            continue
        if (child / ".git").exists():
            nested.append(child)
    return sorted(nested, key=lambda path: path.name)


def build_excludes(configured: list[str], nested: list[Path], root: Path) -> list[str]:
    """Return the tokei exclusion list: configured patterns plus nested repos.

    Nested repository directories are appended as their root-relative POSIX
    names (e.g. ``fedleave-i156``), deduplicated against the configured
    patterns so the command line stays deterministic.
    """
    excludes = list(configured)
    for path in nested:
        name = path.relative_to(root).as_posix()
        if name not in excludes:
            excludes.append(name)
    return excludes


def assert_nested_repos_excluded(file_reports: list[FileReport], excluded_nested_repos: tuple[str, ...]) -> None:
    """Fail closed when tokei still reported a file inside an excluded nested repo."""
    for report in file_reports:
        for name in excluded_nested_repos:
            if report.path == name or report.path.startswith(name + "/"):
                raise CodeMetricsError(
                    f"nested repository '{name}' was excluded from tokei but tokei still reported '{report.path}'"
                )


# ---------------------------------------------------------------------------
# Git-tracked reconciliation (owner guarantee: only count code we wrote)


def tracked_files(root: Path) -> set[str]:
    """Return every git-tracked path (POSIX, root-relative) via ``git ls-files -z``.

    Fails closed when git is unavailable, exits non-zero, or reports no
    files: without the tracked set the "count only code we wrote" guarantee
    cannot be established.
    """
    try:
        completed = subprocess.run(["git", "ls-files", "-z"], cwd=root, capture_output=True, text=True, check=False)
    except OSError as exc:
        raise CodeMetricsError(f"could not run git to enumerate tracked files: {exc}") from exc
    if completed.returncode != 0:
        detail = (completed.stderr or completed.stdout or "").strip()
        raise CodeMetricsError(f"git ls-files failed (exit {completed.returncode}): {detail}")
    names = [name for name in completed.stdout.split("\0") if name]
    if not names:
        raise CodeMetricsError("git ls-files returned no tracked files; cannot reconcile the count")
    return set(names)


def matches_exclude_pattern(path: str, pattern: str) -> bool:
    """True when an exclusion ``pattern`` (tokei-style) hides ``path``.

    tokei applies exclude patterns like ignore rules: a pattern without a
    slash matches a path segment at any depth (so ``assets`` hides
    ``assets/docs/uml/x.svg``); a pattern with a slash is anchored to the
    repository root and, when it names a directory, hides everything
    beneath it (so ``android/gradle/wrapper`` hides
    ``android/gradle/wrapper/gradle-wrapper.jar``).
    """
    if "/" not in pattern:
        return any(fnmatch.fnmatch(segment, pattern) for segment in path.split("/"))
    if fnmatch.fnmatch(path, pattern) or path == pattern:
        return True
    return path.startswith(pattern.rstrip("/") + "/")


def run_tokei_universe(tokei_binary: str, root: Path) -> set[str]:
    """Return tokei's default report universe: one pass with no exclusions.

    The universe is exactly what tokei's own defaults (ignore files, hidden
    paths, binaries, unknown languages) would ever report, so the tracked
    reconciliation never second-guesses tokei's built-in skips.
    """
    payload = run_tokei(tokei_binary, root, [])
    return {report.path for report in iter_file_reports(payload)}


def reconcile_with_git(
    file_reports: list[FileReport],
    tokei_binary: str,
    root: Path,
    config: Mapping[str, Any],
) -> None:
    """Fail closed unless the counted set matches the git-tracked set.

    Direction 1: every counted file must be tracked.  A counted untracked
    file - a nested checkout, a stray website copy, a junk directory -
    fails the run with a named list.

    Direction 2: every tracked file that tokei's own defaults would report
    must be counted, unless it matches one of the configured exclusion
    patterns (the deliberate, documented exclusions).  A tracked file
    hidden by anything else - including a dynamically excluded nested
    repository or a future config edit - fails the run with a named list.
    """
    tracked = tracked_files(root)
    counted = {report.path for report in file_reports}
    untracked_counted = sorted(counted - tracked)
    if untracked_counted:
        raise CodeMetricsError(
            f"tokei counted {len(untracked_counted)} file(s) that are not git-tracked: " + ", ".join(untracked_counted)
        )
    visible_universe = run_tokei_universe(tokei_binary, root)
    hidden_tracked = sorted((tracked & visible_universe) - counted)
    allowed_patterns = config["tokei_excludes"]
    unexplained = [
        path
        for path in hidden_tracked
        if not any(matches_exclude_pattern(path, pattern) for pattern in allowed_patterns)
    ]
    if unexplained:
        raise CodeMetricsError(
            "git-tracked file(s) hidden from the count by an undeclared exclusion "
            f"({len(unexplained)}): " + ", ".join(unexplained)
        )


# ---------------------------------------------------------------------------
# Classification


def is_documentation(path: str, doc_patterns: list[str]) -> bool:
    """True when ``path`` is a documentation file, per issue #251 §3.3."""
    return any(fnmatch.fnmatch(path, pattern) for pattern in doc_patterns)


def matching_buckets(path: str, buckets: Mapping[str, Mapping[str, Any]]) -> list[str]:
    """Return every architecture bucket whose globs match ``path``."""
    return [name for name, bucket in buckets.items() if any(fnmatch.fnmatch(path, g) for g in bucket["globs"])]


def is_test_file(path: str, test_patterns: list[str]) -> bool:
    """True when ``path`` is test code, per issue #251 §3.6.

    Directory-style patterns (ending in ``/**``) are additionally matched at
    any depth, so ``androidTest/**`` catches
    ``android/app/src/androidTest/...`` and ``tests/**`` catches nested
    ``tests/`` directories such as ``android/bridge/tests/...``.
    """
    for pattern in test_patterns:
        if fnmatch.fnmatch(path, pattern):
            return True
        if pattern.endswith("/**") and fnmatch.fnmatch(path, "**/" + pattern):
            return True
    return False


# ---------------------------------------------------------------------------
# Reconciliation and percentages


def display_percentages(counts: Mapping[str, int]) -> dict[str, float]:
    """Return per-row table percentages (one decimal) that sum to 100.0.

    Uses largest-remainder rounding so the Markdown tables always total
    exactly 100.0%, as issue #251 §7 requires.  Chart labels instead use the
    honest rounding in :func:`chart_slices`.
    """
    total = sum(counts.values())
    if total <= 0:
        return {name: 0.0 for name in counts}
    tenths: dict[str, int] = {}
    remainders: dict[str, float] = {}
    for name, value in counts.items():
        raw = 100.0 * value / total
        tenths[name] = math.floor(raw * 10)
        remainders[name] = raw * 10 - tenths[name]
    leftover = 1000 - sum(tenths.values())
    order = sorted(counts, key=lambda name: (-remainders[name], -counts[name], name))
    for name in order[:leftover]:
        tenths[name] += 1
    return {name: tenth / 10.0 for name, tenth in tenths.items()}


def compute_report(
    file_reports: list[FileReport],
    config: dict[str, Any],
    tokei_total: int | None,
    excluded_nested_repos: tuple[str, ...] = (),
) -> MetricsReport:
    """Classify every reported file and assert all fail-closed invariants."""
    seen: set[str] = set()
    for report in file_reports:
        if report.path in seen:
            raise CodeMetricsError(f"tokei reported the file twice: {report.path}")
        seen.add(report.path)

    assert_nested_repos_excluded(file_reports, excluded_nested_repos)

    per_file_code = sum(report.code for report in file_reports)
    if tokei_total is None:
        raise CodeMetricsError("tokei output has no 'Total' entry; cannot reconcile totals")
    if tokei_total != per_file_code:
        raise CodeMetricsError(
            f"tokei total ({tokei_total}) does not equal the sum of per-file lines ({per_file_code})"
        )

    buckets: Mapping[str, Mapping[str, Any]] = config["buckets"]
    doc_patterns: list[str] = config["doc_patterns"]
    test_patterns: list[str] = config["test_patterns"]

    architecture: dict[str, int] = {name: 0 for name in buckets}
    languages: dict[str, int] = {}
    app_lines = 0
    test_lines = 0
    doc_lines = 0
    incomplete_paths: list[str] = []

    for report in file_reports:
        if report.incomplete:
            incomplete_paths.append(report.path)
        if is_documentation(report.path, doc_patterns):
            doc_lines += report.code + report.comments
            continue
        matches = matching_buckets(report.path, buckets)
        if len(matches) > 1:
            joined = ", ".join(matches)
            raise CodeMetricsError(f"{report.path} matches several buckets ({joined}); bucket globs overlap")
        if not matches:
            raise CodeMetricsError(f"{report.path} matches no architecture bucket; every counted file needs one")
        architecture[matches[0]] += report.code
        languages[report.language] = languages.get(report.language, 0) + report.code
        if is_test_file(report.path, test_patterns):
            test_lines += report.code
        else:
            app_lines += report.code

    total_loc = sum(architecture.values())
    if total_loc != per_file_code - sum(r.code for r in file_reports if is_documentation(r.path, doc_patterns)):
        raise CodeMetricsError("internal error: bucket totals do not match the non-documentation line count")
    if app_lines + test_lines != total_loc:
        raise CodeMetricsError(f"app ({app_lines}) + test ({test_lines}) != total LOC ({total_loc})")
    return MetricsReport(
        total_loc=total_loc,
        doc_lines=doc_lines,
        architecture=architecture,
        languages=dict(sorted(languages.items())),
        app_lines=app_lines,
        test_lines=test_lines,
        incomplete_paths=tuple(incomplete_paths),
        excluded_nested_repos=tuple(excluded_nested_repos),
    )


# ---------------------------------------------------------------------------
# Charts


def chart_slices(report: MetricsReport, config: dict[str, Any], kind: str) -> list[Slice]:
    """Build the display slices for one of the three charts.

    Chart labels always carry the honest rounding of each slice's share
    (``round(100 * lines / total, 1)``, issue §4.2).  The Markdown tables are
    computed separately with :func:`display_percentages`, which distributes
    the rounding remainder so table rows total exactly 100.0% (issue §7);
    when the honest roundings do not happen to sum to 100.0, one table row
    can therefore differ from its chart label by 0.1.
    """

    def honest(lines: int) -> float:
        return round(100.0 * lines / report.total_loc, 1)

    threshold: float = config["chart"]["language_group_threshold_pct"]
    if kind == "architecture":
        buckets = config["buckets"]
        counts = {buckets[name]["label"]: report.architecture[name] for name in REQUIRED_BUCKET_KEYS}
        return [Slice(name=name, lines=value, pct=honest(value)) for name, value in counts.items()]
    if kind == "language":
        counts = dict(report.languages)
        big = {name: value for name, value in counts.items() if 100.0 * value / report.total_loc >= threshold}
        small = {name: value for name, value in counts.items() if name not in big}
        slices = [Slice(name=name, lines=value, pct=honest(value)) for name, value in big.items()]
        if small:
            other_lines = sum(small.values())
            slices.append(Slice(name="Other", lines=other_lines, pct=honest(other_lines)))
        return sorted(slices, key=lambda slice_: -slice_.lines)
    if kind == "app_test":
        counts = {
            config["app_test_labels"]["app"]: report.app_lines,
            config["app_test_labels"]["test"]: report.test_lines,
        }
        return [Slice(name=name, lines=value, pct=honest(value)) for name, value in counts.items()]
    raise CodeMetricsError(f"unknown chart kind {kind!r}")  # pragma: no cover - guarded by the caller


def render_charts(
    report: MetricsReport, config: dict[str, Any], out_dir: Path, generated_at: str, short_sha: str
) -> list[Path]:
    """Render the three pie charts into ``out_dir``; returns the written paths.

    matplotlib is imported lazily: it is a workflow-only dependency and must
    not be required to import or test this module's counting logic.
    """
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    dpi = config["chart"]["dpi"]
    subtitle = f"Generated {generated_at} UTC · {short_sha}"
    specs = [
        ("Lines of Code by Platform / Component", ARCHITECTURE_CHART, chart_slices(report, config, "architecture")),
        ("Lines of Code by Programming Language", LANGUAGE_CHART, chart_slices(report, config, "language")),
        ("App Code vs. Test Code", APP_TEST_CHART, chart_slices(report, config, "app_test")),
    ]
    out_dir.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []
    for title, filename, slices in specs:
        figure, axis = plt.subplots(figsize=(8, 5.5))
        figure.set_facecolor("white")
        axis.set_facecolor("white")
        labels = [f"{s.name}\n{format_lines(s.lines)} ({s.pct:.1f}%)" for s in slices]
        axis.pie(
            [s.lines for s in slices],
            labels=labels,
            startangle=90,
            counterclock=False,
            textprops={"fontsize": 9},
        )
        axis.set_title(title, fontsize=13, fontweight="bold", pad=12)
        figure.text(0.5, 0.02, subtitle, ha="center", fontsize=8, color="#444444")
        destination = out_dir / filename
        figure.savefig(destination, dpi=dpi, facecolor="white", bbox_inches="tight")
        plt.close(figure)
        written.append(destination)
    return written


# ---------------------------------------------------------------------------
# Markdown block (issue #251 §5.3 layout)


def format_lines(count: int) -> str:
    """Format a line count with thousands separators (e.g. 12,450)."""
    return f"{count:,}"


def format_nested_repos(names: tuple[str, ...]) -> str:
    """Format the excluded nested repository list for provenance, or 'None'."""
    if not names:
        return "None"
    return ", ".join(f"`{name}`" for name in names)


def render_markdown_block(report: MetricsReport, config: dict[str, Any], generated_at: str, short_sha: str) -> str:
    """Emit the §5.3 report block; text only - this function never writes anything.

    Table percentages come from :func:`display_percentages` so every table
    totals exactly 100.0% (issue §7); chart labels are honest roundings.
    """
    buckets = config["buckets"]
    base = config["image_base_url"].rstrip("/")
    architecture_counts = {buckets[name]["label"]: report.architecture[name] for name in REQUIRED_BUCKET_KEYS}
    architecture_pcts = display_percentages(architecture_counts)
    app_test_labels = (config["app_test_labels"]["app"], config["app_test_labels"]["test"])
    app_test_counts = {
        config["app_test_labels"]["app"]: report.app_lines,
        config["app_test_labels"]["test"]: report.test_lines,
    }
    app_test_pcts = display_percentages(app_test_counts)
    language_pcts = display_percentages(report.languages)

    lines = [
        BLOCK_START,
        "## Codebase & Documentation Metrics",
        "",
        f"*Last updated: {generated_at} UTC (`{short_sha}`)*",
        "",
        "### Summary",
        f"* **Total Lines of Code (LOC):** {format_lines(report.total_loc)}",
        f"* **Total Lines of Documentation:** {format_lines(report.doc_lines)}",
        f"* **Nested repositories excluded:** {format_nested_repos(report.excluded_nested_repos)}",
        "",
        "---",
        "",
        "### 1. Lines of Code by Platform / Component",
        f"![LOC by Architecture]({base}/{ARCHITECTURE_CHART})",
        "",
        "| Component | Lines of Code | Percentage |",
        "| :--- | ---: | ---: |",
    ]
    for name in REQUIRED_BUCKET_KEYS:
        label = buckets[name]["label"]
        lines.append(f"| {label} | {format_lines(architecture_counts[label])} | {architecture_pcts[label]:.1f}% |")
    lines.append(f"| **Total** | **{format_lines(report.total_loc)}** | **100.0%** |")
    lines += [
        "",
        "---",
        "",
        "### 2. Lines of Code by Programming Language",
        f"![LOC by Language]({base}/{LANGUAGE_CHART})",
        "",
        "| Language | Lines of Code | Percentage |",
        "| :--- | ---: | ---: |",
    ]
    for name, value in sorted(report.languages.items(), key=lambda item: (-item[1], item[0])):
        lines.append(f"| {name} | {format_lines(value)} | {language_pcts[name]:.1f}% |")
    lines.append(f"| **Total** | **{format_lines(report.total_loc)}** | **100.0%** |")
    lines += [
        "",
        "---",
        "",
        "### 3. App Code vs. Test Code",
        f"![App vs Test LOC]({base}/{APP_TEST_CHART})",
        "",
        "| Code Type | Lines of Code | Percentage |",
        "| :--- | ---: | ---: |",
    ]
    for label in app_test_labels:
        lines.append(f"| {label} | {format_lines(app_test_counts[label])} | {app_test_pcts[label]:.1f}% |")
    lines.append(f"| **Total** | **{format_lines(report.total_loc)}** | **100.0%** |")
    lines.append(BLOCK_END)
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------------------
# Driver


def resolve_root(requested: Path | None) -> Path:
    """Resolve the repository root from ``--root`` or from git itself."""
    if requested is not None:
        return requested.resolve()
    try:
        completed = subprocess.run(
            ["git", "rev-parse", "--show-toplevel"],
            capture_output=True,
            text=True,
            check=False,
        )
        if completed.returncode == 0 and completed.stdout.strip():
            return Path(completed.stdout.strip())
    except OSError:
        pass
    return Path.cwd()


def git_toplevel(root: Path) -> Path | None:
    """Return the git toplevel of ``root``, or None when it is not in a repo.

    Canonicalizing to the toplevel keeps tokei's root-relative paths and
    ``git ls-files`` paths in the same coordinate system.
    """
    try:
        completed = subprocess.run(
            ["git", "rev-parse", "--show-toplevel"],
            cwd=root,
            capture_output=True,
            text=True,
            check=False,
        )
        if completed.returncode == 0 and completed.stdout.strip():
            return Path(completed.stdout.strip())
    except OSError:
        pass
    return None


def short_commit_sha(root: Path) -> str:
    """Return the short commit SHA, or 'unknown' when git is unavailable."""
    try:
        completed = subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"],
            cwd=root,
            capture_output=True,
            text=True,
            check=False,
        )
        if completed.returncode == 0 and completed.stdout.strip():
            return completed.stdout.strip()
    except OSError:
        pass
    return "unknown"


def build_parser() -> argparse.ArgumentParser:
    """Build the command-line parser."""
    parser = argparse.ArgumentParser(
        prog="code_metrics.py",
        description="Count repository LOC with tokei into exclusive buckets and render metrics charts.",
    )
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG, help="path to metrics_config.json")
    parser.add_argument("--root", type=Path, default=None, help="repository root (default: git toplevel of cwd)")
    parser.add_argument("--tokei", default="tokei", help="tokei binary to run (default: 'tokei' on PATH)")
    parser.add_argument(
        "--out-dir",
        type=Path,
        default=None,
        help="directory for the three PNGs (default: <root>/assets/code-metrics)",
    )
    parser.add_argument(
        "--write-markdown",
        type=Path,
        default=None,
        help="also write the Markdown block to this file",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    """Run the full pipeline; returns a process exit code."""
    args = build_parser().parse_args(argv)
    try:
        config = load_config(args.config)
        root = resolve_root(args.root)
        root = git_toplevel(root) or root
        nested_repos = find_nested_repos(root)
        excludes = build_excludes(config["tokei_excludes"], nested_repos, root)
        excluded_names = tuple(path.relative_to(root).as_posix() for path in nested_repos)
        if excluded_names:
            print(f"code_metrics: excluding nested repositories: {', '.join(excluded_names)}", file=sys.stderr)
        out_dir = args.out_dir if args.out_dir is not None else root / "assets" / "code-metrics"
        payload = run_tokei(args.tokei, root, excludes)
        file_reports = iter_file_reports(payload)
        reconcile_with_git(file_reports, args.tokei, root, config)
        report = compute_report(file_reports, config, tokei_total_code(payload), excluded_names)
        for path in report.incomplete_paths:
            print(f"code_metrics: warning: tokei marked this file incomplete: {path}", file=sys.stderr)
        generated_at = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M")
        sha = short_commit_sha(root)
        render_charts(report, config, out_dir, generated_at, sha)
        block = render_markdown_block(report, config, generated_at, sha)
    except CodeMetricsError as exc:
        print(f"code_metrics: {exc}", file=sys.stderr)
        return 1
    except ImportError as exc:
        print(f"code_metrics: matplotlib is required to render charts: {exc}", file=sys.stderr)
        return 1

    print(block, end="")
    if args.write_markdown is not None:
        args.write_markdown.parent.mkdir(parents=True, exist_ok=True)
        args.write_markdown.write_text(block, encoding="utf-8")
        print(f"code_metrics: wrote {args.write_markdown}", file=sys.stderr)
    step_summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if step_summary:
        with open(step_summary, "a", encoding="utf-8") as handle:
            handle.write(block)
    return 0


if __name__ == "__main__":
    sys.exit(main())
