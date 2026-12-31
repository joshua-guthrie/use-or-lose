"""Pin the build-pointer helper contract and the workflow shape it enables.

The helper (scripts/lib/common/build_pointer.py) owns the content of the
committed installers/BUILD.txt pointer and the changed/unchanged decision.
The last two tests read the Distribution workflow and pin the approved
replacement of the direct push to master with a bot branch plus `gh pr create`;
they pass only once the coordinator-owned workflow hunk is applied.
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
BUILD_POINTER = ROOT / "scripts" / "lib" / "common" / "build_pointer.py"
WORKFLOW = ROOT / ".github" / "workflows" / "distribution.yml"

SOURCE = "a" * 40
VERSION = "1.4.1"


def _load_build_pointer():
    spec = importlib.util.spec_from_file_location("use_or_lose_build_pointer", BUILD_POINTER)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def _pointer_step(workflow_text: str) -> str:
    """Return the body of the workflow's pointer step, up to the next job."""
    assert "      - name: Update the committed build pointer\n" in workflow_text
    step = workflow_text.split("      - name: Update the committed build pointer\n", 1)[1]
    return step.split("\n  android-prealpha:", 1)[0]


def test_pointer_content_matches_committed_format():
    module = _load_build_pointer()
    assert module.pointer_content(SOURCE, VERSION) == f"source_commit={SOURCE}\nversion={VERSION}\n"


def test_pointer_content_keeps_development_versions_verbatim():
    module = _load_build_pointer()
    version = "1.4.1.dev0+g0123abcd"
    assert module.pointer_content(SOURCE, version) == f"source_commit={SOURCE}\nversion={version}\n"


def test_pointer_status_unchanged_when_file_matches(tmp_path):
    module = _load_build_pointer()
    pointer = tmp_path / "BUILD.txt"
    pointer.write_bytes(module.pointer_content(SOURCE, VERSION).encode("utf-8"))
    before = pointer.read_bytes()
    assert module.pointer_status(SOURCE, VERSION, pointer) == "unchanged"
    assert pointer.read_bytes() == before


def test_pointer_status_changed_and_write_updates(tmp_path):
    module = _load_build_pointer()
    expected = module.pointer_content(SOURCE, VERSION).encode("utf-8")
    # A missing pointer file reports changed, and write_pointer creates it.
    missing = tmp_path / "missing-BUILD.txt"
    assert module.pointer_status(SOURCE, VERSION, missing) == "changed"
    assert module.write_pointer(SOURCE, VERSION, missing) == "changed"
    assert missing.read_bytes() == expected
    # A stale pointer file reports changed, and write_pointer rewrites it.
    stale = tmp_path / "stale-BUILD.txt"
    stale.write_bytes(f"source_commit={'b' * 40}\nversion=1.4.0\n".encode("utf-8"))
    assert module.pointer_status(SOURCE, VERSION, stale) == "changed"
    assert module.write_pointer(SOURCE, VERSION, stale) == "changed"
    assert stale.read_bytes() == expected


def test_pointer_rejects_bad_input():
    module = _load_build_pointer()
    for source in ["deadbeef", "a" * 39, "a" * 41, "g" * 40]:
        with pytest.raises(ValueError):
            module.pointer_status(source, VERSION, Path("/nonexistent/BUILD.txt"))
    for version in ["1.4.1; rm", "-1.4.1", "1.4.1 rm"]:
        with pytest.raises(ValueError):
            module.pointer_status(SOURCE, version, Path("/nonexistent/BUILD.txt"))
    with pytest.raises(ValueError):
        module.pointer_content("deadbeef", VERSION)


def test_main_exits_2_on_bad_values_and_missing_arguments():
    module = _load_build_pointer()
    assert module.main(["--version", "1.4.1; rm", "--source", SOURCE]) == 2
    assert module.main(["--version", VERSION, "--source", "deadbeef"]) == 2
    with pytest.raises(SystemExit) as missing_version:
        module.main(["--source", SOURCE])
    assert missing_version.value.code == 2


def test_main_prints_exactly_changed_or_unchanged(tmp_path, capsys):
    module = _load_build_pointer()
    pointer = tmp_path / "BUILD.txt"
    assert module.main(["--version", VERSION, "--source", SOURCE, "--write", str(pointer)]) == 0
    assert capsys.readouterr().out == "changed\n"
    assert pointer.read_bytes() == module.pointer_content(SOURCE, VERSION).encode("utf-8")
    assert module.main(["--version", VERSION, "--source", SOURCE, "--write", str(pointer)]) == 0
    assert capsys.readouterr().out == "unchanged\n"
    # Check-only mode names no file, so nothing on disk can match.
    assert module.main(["--version", VERSION, "--source", SOURCE]) == 0
    assert capsys.readouterr().out == "changed\n"


def test_workflow_opens_pr_instead_of_direct_push():
    workflow = WORKFLOW.read_text(encoding="utf-8")
    assert "gh pr create" in workflow
    assert "git push origin HEAD:master" not in workflow
    assert "bot/build-pointer-v" in workflow
    assert "--base master" in workflow
    assert "pull-requests: write" in workflow
    pointer = _pointer_step(workflow)
    assert pointer.index("verify-published-assets") < pointer.index("build_pointer.py")
    assert pointer.index("check-release-tag --required") < pointer.index("build_pointer.py")


def test_unchanged_pointer_skips_pr():
    workflow = WORKFLOW.read_text(encoding="utf-8")
    pointer = _pointer_step(workflow)
    assert 'if [[ "$state" == "unchanged" ]]; then' in pointer
    assert "exit 0" in pointer
    guard = pointer.index('if [[ "$state" == "unchanged" ]]')
    assert guard < pointer.index("git checkout")
    assert guard < pointer.index("gh pr create")
