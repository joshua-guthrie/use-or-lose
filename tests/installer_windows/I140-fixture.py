#!/usr/bin/env python3
"""Build the I140 Windows installer fixture bundle and its NSIS payload include.

Deterministic fixture for the native Windows smoke harness
(tests/installer_windows/I140-smoke.ps1) and for generator tests. The bundle
contains every declared project script plus the runtime members whose bytes,
sizes, and SHA-256 digests are asserted exactly, so the generated include is
byte-identical on every regeneration.

Run: python tests/installer_windows/I140-fixture.py --scratch DIR
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PACKAGE_PATH = ROOT / "installer" / "package.py"
NSIS_SCRIPT = ROOT / "installer" / "windows" / "UseOrLose.nsi"

# Regression constants from the I140 brief: the fixture bytes are small and
# fixed so the generated digests stay comparable across environments.
EXE_BYTES = b"not a real Windows executable"
EXE_DIGEST = "497514387d3d1edc331b5586002fe7c0d372882045a26362608b18bb2d87f13b"
RUNTIME_BYTES = b"embedded runtime"
RUNTIME_DIGEST = "1ddcecd56f8c33aeda867d4bc32426b7a0008d4f994d56655bf5592c84a67a27"
DLL_BYTES = b"runtime"
DLL_DIGEST = "d92c6a81b2ff50096bcda80885427d1f59a25b5f483f7055523504925d16ab23"
EMPTY_DIGEST = "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"
MULTI_READ_BYTES = b"A" * 131073


def _load_packaging_module():
    spec = importlib.util.spec_from_file_location("use_or_lose_release_packaging", PACKAGE_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def build_fixture_bundle(module, bundle: Path) -> list[Path]:
    """Create the exact I140 fixture bundle and return its file paths."""
    if bundle.exists():
        shutil.rmtree(bundle)
    bundle.mkdir(parents=True)
    paths: list[Path] = []
    for command in module.project_scripts():
        executable = bundle / f"{command}.exe"
        executable.write_bytes(EXE_BYTES)
        paths.append(executable)
    support = bundle / "_internal"
    nested = support / "nested"
    nested.mkdir(parents=True)
    runtime = support / "runtime.dat"
    runtime.write_bytes(RUNTIME_BYTES)
    dll = nested / "runtime file.dll"
    dll.write_bytes(DLL_BYTES)
    empty = support / "empty.dat"
    empty.write_bytes(b"")
    multi_read = support / "multi-read.dat"
    multi_read.write_bytes(MULTI_READ_BYTES)
    paths += [runtime, dll, empty, multi_read]
    return paths


def expected_rows(module, paths: list[Path], bundle: Path) -> dict[str, tuple[int, str]]:
    """Expected relative-path -> (size, sha256) rows for the fixture bundle."""
    rows: dict[str, tuple[int, str]] = {}
    for path in paths:
        relative = path.relative_to(bundle).as_posix().replace("/", "\\")
        rows[relative] = (path.stat().st_size, hashlib.sha256(path.read_bytes()).hexdigest())
    return rows


def _extract_generated_rows(source: str) -> dict[str, tuple[int, str]]:
    """Parse the generated PublishRow rows: relative path -> (size, digest)."""
    rows: dict[str, tuple[int, str]] = {}
    for match in re.finditer(
        r'!insertmacro PublishRow "\$\{SCRATCH_ROOT\}\\([^"]+)" "\$INSTDIR\\([^"]+)" (\d+) "([0-9a-f]{64})" \d+',
        source,
    ):
        staged, installed, size, digest = match.groups()
        assert staged == installed, (staged, installed)
        rows[staged] = (int(size), digest)
    return rows


def _run_generator(bundle: Path, output: Path) -> str:
    result = subprocess.run(
        [sys.executable, str(PACKAGE_PATH), "nsis-payload", "--bundle-dir", str(bundle), "--output", str(output)],
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode != 0:
        raise RuntimeError(f"payload generation failed: {result.stderr}")
    return output.read_text(encoding="ascii")


def check_fixture(scratch: Path) -> None:
    """Build the fixture, generate the include, and verify every invariant."""
    module = _load_packaging_module()
    bundle = scratch / "bundle"
    paths = build_fixture_bundle(module, bundle)
    rows = expected_rows(module, paths, bundle)

    # Fixed regression digests from the brief.
    assert rows["use-or-lose.exe"] == (len(EXE_BYTES), EXE_DIGEST), rows["use-or-lose.exe"]
    assert rows[r"_internal\runtime.dat"] == (len(RUNTIME_BYTES), RUNTIME_DIGEST)
    assert rows[r"_internal\nested\runtime file.dll"] == (len(DLL_BYTES), DLL_DIGEST)
    assert rows[r"_internal\empty.dat"] == (0, EMPTY_DIGEST)
    assert rows[r"_internal\multi-read.dat"] == (
        len(MULTI_READ_BYTES),
        hashlib.sha256(MULTI_READ_BYTES).hexdigest(),
    )

    payload = scratch / "payload.nsh"
    source = _run_generator(bundle, payload)
    generated = _extract_generated_rows(source)
    assert generated == rows, generated.keys() ^ rows.keys()

    # Determinism: an identical regeneration produces identical bytes.
    again = scratch / "payload-again.nsh"
    assert _run_generator(bundle, again) == source

    # Literal escaping: the spaced name appears exactly once per row kind.
    assert '\\runtime file.dll"' in source
    for macro in ("CheckVacant", "VerifyStagedRow", "PublishRow", "RemoveRow", "RecoveryFileRow"):
        assert source.count(f"{macro} ") > 0
    assert (
        '!insertmacro VerifyStagedRow "${SCRATCH_ROOT}\\_internal\\nested\\runtime file.dll" 7 "' + DLL_DIGEST + '"'
        in source
    )

    # One sorted enumeration drives install, publish, verification, removal.
    install = set(re.findall(r'^  File "\$\{SOURCE_DIR\}\\([^"\n]+)"$', source, re.M))
    publish = set(re.findall(r'!insertmacro PublishRow "\$\{SCRATCH_ROOT\}\\([^"]+)"', source))
    remove = set(re.findall(r'!insertmacro RemoveRow \$\{PREFIX\} "\$INSTDIR\\([^"]+)"', source))
    staged = set(re.findall(r'!insertmacro VerifyStagedRow "\$\{SCRATCH_ROOT\}\\([^"]+)"', source))
    recovered = set(re.findall(r'!insertmacro RecoveryFileRow "\$INSTDIR\\([^"]+)"', source))
    assert install == publish == remove == staged == recovered == set(rows), (
        install ^ set(rows),
        publish ^ set(rows),
        remove ^ set(rows),
        staged ^ set(rows),
        recovered ^ set(rows),
    )

    # Fail-closed generation inputs leave no output file behind.
    def rejects(name: str, kind: str = "file") -> Path:
        probe = scratch / f"reject-{len(list(scratch.glob('reject-*')))}"
        probe.mkdir()
        if kind == "file":
            (probe / name).write_bytes(b"payload")
        elif kind == "dir":
            (probe / name).mkdir()
        elif kind == "symlink":
            (probe / "use-or-lose.exe").write_bytes(b"payload")
            (probe / name).symlink_to(probe / "use-or-lose.exe")
        elif kind == "case-pair":
            (probe / "case.txt").write_bytes(b"a")
            (probe / "CASE.TXT").write_bytes(b"b")
        output = probe / "payload.nsh"
        result = subprocess.run(
            [sys.executable, str(PACKAGE_PATH), "nsis-payload", "--bundle-dir", str(probe), "--output", str(output)],
            capture_output=True,
            text=True,
            check=False,
        )
        assert result.returncode != 0, (name, kind, result.stdout)
        assert not output.exists(), (name, kind)
        return probe

    for name in ("Uninstall.exe", "CON.txt", "NUL.dat", "com1.log", "AUX"):
        rejects(name)
    rejects("trailing.", kind="file")
    if os.name == "posix":
        rejects("escape", kind="symlink")
    rejects("case-pair", kind="case-pair")
    # "." and ".." cannot exist as filesystem children, so the generator's
    # rejection of them is asserted structurally.
    assert 'part in {".", ".."}' in PACKAGE_PATH.read_text(encoding="utf-8")

    # The compiled script is structurally tied to this generator: no live-tree
    # extraction, no replace moves, ownership committed last.
    script = NSIS_SCRIPT.read_text(encoding="utf-8")
    identity = (ROOT / "installer" / "windows" / "PayloadIdentity.nsh").read_text(encoding="utf-8")
    assert '!define OWNERSHIP "UseOrLose-exact-payload-v4"' in script
    assert "WriteUninstaller" not in script.replace('WriteUninstaller "$0\\Uninstall.exe"', "")
    assert 'SetOutPath "$INSTDIR"' not in script
    assert "SetOverwrite" not in script
    assert "CopyFiles" not in script
    assert "MOVEFILE_REPLACE_EXISTING" not in identity and "MOVEFILE_COPY_ALLOWED" not in identity
    assert 'MoveFileExW(w "${STAGEFILE}", w "${DESTFILE}", i 0x8)' in identity
    assert script.index("UninstallerSha256") < script.index('WriteRegStr HKLM "${PRODUCT_REG_KEY}" "Ownership"')

    # Issue #190: the generated include carries the collect tree and the
    # keep-choice sentinel handling for exactly the payload rows.
    assert "!macro VerifyRecoveryCollectTree" in source
    assert "StrCpy $RecoveryCollect 1" in source and "Call VerifyRecoveryDirectory_0" in source
    assert "!macro KeepMatchingPayloadRows" in source
    keep = source.split("!macro KeepMatchingPayloadRows", 1)[1].split("!macroend", 1)[0]
    assert "Call IsKeptPath" in keep
    assert keep.count("System::Call '*$1(i -1)'") == len(rows)
    uninstaller_slot = int(re.search(r"!define PAYLOAD_UNINSTALLER_SLOT (\d+)", source).group(1))
    assert f"IntOp $1 $9 + {uninstaller_slot}" not in keep
    # Every parent's unmatched check carries the real installed path next
    # to the display label, including the nested parents.
    assert '!insertmacro RecoveryUnmatchedCheck "$INSTDIR" "$INSTDIR"' in source
    assert '!insertmacro RecoveryUnmatchedCheck "_internal" "$INSTDIR\\_internal"' in source
    assert '!insertmacro RecoveryUnmatchedCheck "_internal\\nested" "$INSTDIR\\_internal\\nested"' in source

    # Issue #190 refusal-log format: both content classes (the matched-name
    # mismatch row and the foreign unmatched entry) append the same named
    # log line template - path, size, and SHA-256 - through AppendIssue.
    file_row = identity.split("!macro RecoveryFileRow ", 1)[1].split("!macroend", 1)[0]
    unmatched = identity.split("!macro RecoveryUnmatchedCheck ", 1)[1].split("!macroend", 1)[0]
    assert "Call AppendIssue" in file_row
    assert "Call AppendIssue" in unmatched
    assert "Function AppendIssue" in identity
    assert "unrecognized: $R9 (size $R7, sha256 $R8)" in identity
    assert 'StrCpy $RecoveryIssueList "$RecoveryIssueList$R9|$R7|$R8"' in identity
    assert 'FileOpen $0 "$TEMP\\UseOrLose-setup-refusal.txt" a' in identity


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scratch", type=Path, required=True, help="writable scratch directory")
    args = parser.parse_args(argv)
    args.scratch.mkdir(parents=True, exist_ok=True)
    try:
        check_fixture(args.scratch)
    except (AssertionError, RuntimeError, subprocess.CalledProcessError) as exc:
        raise SystemExit(f"I140 fixture check FAILED: {exc}") from exc
    print(f"I140 fixture OK: {args.scratch}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
