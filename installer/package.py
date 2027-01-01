#!/usr/bin/env python3
"""Create and validate Use or Lose release artifacts.

The project version is read from the repository-root VERSION file (the single
source of truth; pyproject.toml resolves its version from it dynamically) and
the executable list from pyproject.toml, so the Windows installer, Linux
archive, and CI workflow cannot drift independently.
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
import re
import subprocess
import tarfile
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PYPROJECT = ROOT / "pyproject.toml"
VERSION_FILE = ROOT / "VERSION"
MANIFEST = ROOT / "scripts" / "lib" / "common" / "application_manifest.toml"
SAFE_VERSION = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._+-]*$")
VALID_SUITES = {"gui", "cli-mcp"}


class PackagingError(RuntimeError):
    """An actionable packaging validation failure."""


def project_metadata() -> dict:
    """Return the authoritative PEP 621 project metadata table."""
    with PYPROJECT.open("rb") as handle:
        data = tomllib.load(handle)
    project = data.get("project")
    if not isinstance(project, dict):
        raise PackagingError("pyproject.toml does not contain a [project] table")
    return project


def project_manifest() -> dict:
    """Return the per-target packaging manifest that declares suite membership."""
    with MANIFEST.open("rb") as handle:
        data = tomllib.load(handle)
    return data


def suite_members(name: str, target_meta: dict) -> list[str]:
    """Return the validated suite names one manifest target belongs to."""
    declared = target_meta.get("suite")
    if declared is None:
        raise PackagingError(f"Packaging target {name!r} is missing a suite declaration")
    if isinstance(declared, str):
        members = [declared]
    elif isinstance(declared, list) and all(isinstance(item, str) for item in declared):
        members = list(declared)
    else:
        raise PackagingError(f"Invalid suite declaration for packaging target {name!r}: {declared!r}")
    invalid = sorted(set(members) - VALID_SUITES)
    if invalid:
        raise PackagingError(f"Unknown suite(s) for packaging target {name!r}: " + ", ".join(invalid))
    return members


def project_version() -> str:
    """Return the validated release version used in artifact names."""
    version = VERSION_FILE.read_text(encoding="utf-8").strip()
    if not SAFE_VERSION.fullmatch(version):
        raise PackagingError(f"VERSION is unsafe for artifact filenames: {version!r}")
    return version


def project_scripts(suite: str | None = None) -> list[str]:
    """Return every executable name declared by the package metadata.

    With a suite, return only the scripts whose packaging manifest declares
    that suite, so suite validation never requires another product's
    executables (issue #225).
    """
    scripts = project_metadata().get("scripts")
    if not isinstance(scripts, dict) or not scripts:
        raise PackagingError("pyproject.toml does not declare any project.scripts")
    if suite is None:
        return list(scripts)
    if suite not in VALID_SUITES:
        raise PackagingError(f"Unknown packaging suite: {suite!r}")
    manifest = project_manifest()
    names = []
    for name in scripts:
        if name not in manifest:
            raise PackagingError(f"Missing packaging metadata for script: {name}")
        if suite in suite_members(name, manifest[name]):
            names.append(name)
    return names


def abbreviated_sha(explicit_sha: str | None = None) -> str:
    """Return a sanitized eight-character source commit identity."""
    sha = explicit_sha or os.environ.get("GITHUB_SHA")
    if not sha:
        result = subprocess.run(
            ["git", "rev-parse", "--short=8", "HEAD"],
            cwd=ROOT,
            check=True,
            text=True,
            capture_output=True,
        )
        sha = result.stdout.strip()
    sha = re.sub(r"[^0-9A-Fa-f]", "", sha)[:8].lower()
    if not sha:
        raise PackagingError("Could not derive an abbreviated Git commit hash")
    return sha


def development_version(sha: str | None = None) -> str:
    """Return a PEP 440 build version traceable to a source commit."""
    # PEP 440 development/local suffixes retain the human-readable project
    # version while making every branch artifact traceable to a commit.
    return f"{project_version()}.dev0+g{abbreviated_sha(sha)}"


def numeric_windows_version(version: str) -> str:
    """Convert a human version to NSIS's four unsigned 16-bit components."""
    release_match = re.match(r"^(?:[0-9]+!)?(\d+)(?:\.(\d+))?(?:\.(\d+))?", version)
    if not release_match:
        raise PackagingError(f"Version has no numeric release component: {version!r}")
    values = [int(value or 0) for value in release_match.groups()]
    values.append(0)
    if any(value > 65535 for value in values):
        raise PackagingError(f"Version component exceeds the Windows limit of 65535: {version!r}")
    return ".".join(str(value) for value in values)


def expected_executable(bundle_dir: Path, platform: str, command: str) -> Path:
    """Return the platform-specific path expected for one bundled command."""
    suffix = ".exe" if platform == "windows" else ""
    return bundle_dir / f"{command}{suffix}"


def validate_bundle(bundle_dir: Path, platform: str, suite: str | None = None) -> list[Path]:
    """Require the shared runtime and the requested suite's executables."""
    if platform not in {"linux", "windows"}:
        raise PackagingError(f"Unsupported bundle platform: {platform}")
    if not bundle_dir.is_dir():
        raise PackagingError(f"Bundle directory does not exist: {bundle_dir}")

    missing: list[str] = []
    executables: list[Path] = []
    support_dir = bundle_dir / "_internal"
    if not support_dir.is_dir():
        missing.append(str(support_dir))
    for command in project_scripts(suite):
        executable = expected_executable(bundle_dir, platform, command)
        if not executable.is_file():
            missing.append(str(executable))
        elif platform == "linux" and not os.access(executable, os.X_OK):
            missing.append(f"{executable} (not executable)")
        else:
            executables.append(executable)

    if missing:
        detail = "\n".join(f"  - {path}" for path in missing)
        raise PackagingError(f"Application bundle is incomplete. Missing:\n{detail}")
    return executables


def write_nsis_payload(bundle_dir: Path, output: Path, suite: str | None = None) -> None:
    """Embed the exact installed file list, sizes, and digests in each build.

    One sorted enumeration of the bundle drives installation, publication,
    recovery verification, and removal, so the installer and its uninstaller
    can never disagree about which bytes belong to the release.
    """
    validate_bundle(bundle_dir, "windows", suite)
    directories: list[Path] = []
    files: list[tuple[Path, int, str]] = []
    seen_names: dict[str, Path] = {}
    dos_device = re.compile(r"(?:CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])(?:\..*)?", re.IGNORECASE)
    for path in sorted(
        bundle_dir.rglob("*"),
        key=lambda item: (item.relative_to(bundle_dir).as_posix().casefold(), item.relative_to(bundle_dir).as_posix()),
    ):
        relative = path.relative_to(bundle_dir)
        literal = r"[A-Za-z0-9_. +()@,=\-]+"
        # Treat build inputs as literal names, never NSIS source or wildcards.
        if (
            path.is_symlink()
            or (getattr(path.lstat(), "st_file_attributes", 0) & 0x400)  # Windows reparse point
            or any(
                not re.fullmatch(literal, part)
                or part.endswith((".", " "))
                or part in {".", ".."}
                or dos_device.fullmatch(part)
                for part in relative.parts
            )
            or relative.parts[0].casefold() == "uninstall.exe"
        ):
            raise PackagingError(f"Unsupported NSIS payload path: {relative}")
        folded = relative.as_posix().casefold()
        if folded in seen_names:
            raise PackagingError(
                f"Payload paths collide on Windows case-insensitive filesystems: {seen_names[folded]} and {relative}"
            )
        seen_names[folded] = relative
        if path.is_dir():
            directories.append(relative)
        elif path.is_file():
            files.append((relative, path.stat().st_size, sha256_file(path)))
        else:
            raise PackagingError(f"Not a regular payload member: {relative}")

    def member(path):
        return '"$INSTDIR\\' + "\\".join(path.parts) + '"'

    # Every generated macro argument that is a path or digest is a fully
    # quoted NSIS string; the macro bodies wrap those arguments in their own
    # quotes, which NSIS merges into a single token even when the value
    # contains spaces.

    by_parent: dict[Path, list[Path]] = {}
    for path in directories:
        by_parent.setdefault(path.parent, []).append(path)
    files_by_parent: dict[Path, list[tuple[Path, int, str]]] = {}
    for row in files:
        files_by_parent.setdefault(row[0].parent, []).append(row)

    install = []
    for directory in (Path(), *directories):
        if directory.parts:
            install.append('  SetOutPath "${SCRATCH_ROOT}\\' + "\\".join(directory.parts) + '"')
        else:
            install.append("  SetOutPath ${SCRATCH_ROOT}")
        for relative, _, _ in files_by_parent.get(directory, []):
            install.append('  File "${SOURCE_DIR}\\' + "\\".join(relative.parts) + '"')

    def row(path):
        return "\\".join(path.parts)

    def publish_body() -> list[str]:
        # Compile-time-only fixture fault points around the first publication
        # row; they expand to nothing unless I140_TEST_PAUSE is defined.
        # The destination directories do not exist on a fresh install, so
        # create them before the first move (MoveFileExW does not).
        create_dirs = []
        for directory in (Path(), *directories):
            if directory.parts:
                create_dirs.append('  CreateDirectory "$INSTDIR\\' + "\\".join(directory.parts) + '"')
            else:
                create_dirs.append('  CreateDirectory "$INSTDIR"')
        rows = [
            f'  !insertmacro PublishRow "${{SCRATCH_ROOT}}\\{row(path)}" "$INSTDIR\\{row(path)}" {size} "{digest}" {4 * index}'
            for index, (path, size, digest) in enumerate(files)
        ]
        if rows:
            return [
                *create_dirs,
                '  !insertmacro I140TestPause "before-slot-move"',
                rows[0],
                '  !insertmacro I140TestPause "subset-published"',
                *rows[1:],
            ]
        return rows

    macros = {
        "CheckPayloadDirectories": [
            f'  !insertmacro CheckDirectory "${{PAYLOAD_SCOPE}}" {member(path)}' for path in directories
        ],
        "CheckPayloadSlots": [f"  !insertmacro CheckVacant {member(path)}" for path, _, _ in files],
        "InstallPayload": install,
        "VerifyStagedPayload": [
            f'  !insertmacro VerifyStagedRow "${{SCRATCH_ROOT}}\\{row(path)}" {size} "{digest}"'
            for path, size, digest in files
        ],
        "VerifyPayloadTree": [
            f'  !insertmacro VerifyPayloadRow "$INSTDIR\\{row(path)}" {size} "{digest}"' for path, size, digest in files
        ],
        "PublishPayload": publish_body(),
        "RemovePayloadFiles": [
            f'  !insertmacro RemoveRow ${{PREFIX}} "$INSTDIR\\{row(path)}" {size} "{digest}"'
            for path, size, digest in files
        ],
        "RemovePayloadDirectories": [f"  RMDir {member(path)}" for path in reversed(directories)],
    }
    lines: list[str] = [
        f"!define PAYLOAD_FILE_COUNT {len(files)}",
        f"!define PAYLOAD_HANDLE_BYTES {4 * (len(files) + 1)}",
        f"!define PAYLOAD_UNINSTALLER_SLOT {4 * len(files)}",
    ]
    for name, body in macros.items():
        parameters = {
            "CheckPayloadDirectories": " PAYLOAD_SCOPE",
            "InstallPayload": " SCRATCH_ROOT",
            "VerifyStagedPayload": " SCRATCH_ROOT",
            "PublishPayload": " SCRATCH_ROOT",
            "RemovePayloadFiles": " PREFIX",
        }.get(name, "")
        lines += [f"!macro {name}{parameters}", *body, "!macroend"]

    # Recovery handle release: close and forget every held verified handle.
    # A -1 slot is the kept-file sentinel written by the keep choice
    # (issue #190): no handle was ever retained for that row, so the slot
    # is only reset, never closed.
    release = []
    for index in range(len(files) + 1):
        offset = 4 * index
        release += [
            f"  IntOp $5 $9 + {offset}",
            "  System::Call '*$5(i .R4)'",
            "  ${If} $R4 P<> 0",
            "    ${If} $R4 P= -1",
            "      ; kept-slot sentinel: no handle was retained for this row",
            "    ${Else}",
            "      System::Call 'kernel32::CloseHandle(p R4)'",
            "    ${EndIf}",
            "    System::Call '*$5(i 0)'",
            "  ${EndIf}",
        ]
    lines += ["!macro ReleaseRecoveryHandles", *release, "!macroend"]

    # The keep choice (issue #190): every payload row whose installed path
    # the administrator chose to keep gets the -1 sentinel in its verified-
    # handle slot, so publication skips that row and the kept file stays in
    # place. The uninstaller slot is never kept and is not emitted here.
    keep_rows = []
    for index, (path, _size, _digest) in enumerate(files):
        installed = f"$INSTDIR\\{row(path)}"
        keep_rows += [
            f'  StrCpy $R9 "{installed}"',
            "  Call IsKeptPath",
            "  ${If} $R3 = 1",
            f"    IntOp $1 $9 + {4 * index}",
            "    System::Call '*$1(i -1)'",
            "    Call KeptDetail",
            "  ${EndIf}",
        ]
    lines += ["!macro KeepMatchingPayloadRows", *keep_rows, "!macroend"]

    # Restricted post-commit cleanup of this invocation's private stage.
    cleanup = [f'  Delete "${{STAGE_ROOT}}\\{row(path)}"' for path, _, _ in files]
    cleanup.append('  Delete "${STAGE_ROOT}\\Uninstall.exe"')
    cleanup += [f'  RMDir "${{STAGE_ROOT}}\\{row(path)}"' for path in reversed(directories)]
    cleanup.append("  RMDir ${STAGE_ROOT}")
    lines += ["!macro CleanupStage STAGE_ROOT", *cleanup, "!macroend"]

    # Missing expected directories, created ancestor-first with a checked
    # protected parent; never created through SetOutPath in the live tree.
    create = ['  !insertmacro CreateMissingDirectory "$INSTDIR"']
    create += [f"  !insertmacro CreateMissingDirectory {member(path)}" for path in directories]
    lines += ["!macro CreatePayloadDirectories", *create, "!macroend"]

    # Recovery proof dispatch, grouped by each literal parent including the root.
    def emit_parent(parent: Path, index: int, next_indices: dict[Path, int]) -> list[str]:
        prefix = member(parent) if parent.parts else '"$INSTDIR"'
        search = prefix[:-1] + "\\*" + '"'
        body = [
            "  !insertmacro VerifyRecoveryPush",
            f"  !insertmacro BeginRecoveryParent {prefix} {search}",
            "  ${If} $R3 <> 0",
            f"    recovery_enum_{index}:",
            '    StrCpy $R9 ""',
        ]
        children = [
            *((path, "dir") for path in directories if path.parent == parent),
            *((path, "file") for path, _, _ in files if path.parent == parent),
        ]
        children.sort(key=lambda item: (item[0].name.casefold(), item[0].name))
        for path, kind in children:
            full = member(path)
            if kind == "dir":
                body.append(f'    !insertmacro RecoveryDirRow {full} "{path.name}" {next_indices[path]}')
            else:
                file_index = next(i for i, (row_path, _, _) in enumerate(files) if row_path == path)
                size, digest = next((s, d) for row_path, s, d in files if row_path == path)
                body.append(f'    !insertmacro RecoveryFileRow {full} "{path.name}" {size} "{digest}" {4 * file_index}')
        if not parent.parts:
            body.append('    !insertmacro RecoveryUninstallerRow "$INSTDIR\\Uninstall.exe"')
        parent_label = "\\".join(parent.parts) if parent.parts else "$INSTDIR"
        parent_path = member(parent) if parent.parts else '"$INSTDIR"'
        body += [
            f'    !insertmacro RecoveryUnmatchedCheck "{parent_label}" {parent_path}',
            f"    !insertmacro RecoveryAdvance recovery_enum_{index} recovery_done_{index}",
            f"    recovery_done_{index}:",
            "    !insertmacro EndRecoveryParent",
            "  ${EndIf}",
            "  !insertmacro VerifyRecoveryPop",
        ]
        return [f"Function VerifyRecoveryDirectory_{index}", *body, "FunctionEnd"]

    parents = [Path(), *directories]
    next_indices = {parent: index for index, parent in enumerate(parents)}
    lines += ["!macro VerifyRecoveryTree", "  Call VerifyRecoveryDirectory_0", "!macroend"]
    # The unrecognized-file collect pass (issue #190): the same generated
    # enumeration with RecoveryCollect set, so content mismatches and
    # foreign plain files are recorded instead of refusing. Verified rows
    # still retain their handles exactly like the normal pass.
    lines += [
        "!macro VerifyRecoveryCollectTree",
        "  StrCpy $RecoveryCollect 1",
        "  Call VerifyRecoveryDirectory_0",
        "  StrCpy $RecoveryCollect 0",
        "!macroend",
    ]
    for index, parent in enumerate(parents):
        lines += emit_parent(parent, index, next_indices)

    output.write_text("\n".join(lines) + "\n", encoding="ascii")


def sha256_file(path: Path) -> str:
    """Return the streaming SHA-256 hex digest of a file's bytes."""
    hasher = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            hasher.update(chunk)
    return hasher.hexdigest()


def write_checksum(path: Path) -> Path:
    digest = sha256_file(path)
    checksum_path = path.with_name(path.name + ".sha256")
    checksum_path.write_text(f"{digest}  {path.name}\n", encoding="utf-8")
    return checksum_path


def required_glibc_versions(version_info: str) -> set[str]:
    """Read ELF version *requirements*, not symbol definitions provided by a DSO."""
    needs = version_info.partition("Version needs section")[2]
    return set(re.findall(r"Name: (GLIBC_[A-Za-z0-9_.]+)", needs))


def audit_linux_abi(bundle_dir: Path, max_glibc: str = "2.35") -> int:
    """Reject any bundled ELF requiring a newer host libc than our baseline."""
    if not re.fullmatch(r"\d+(?:\.\d+)+", max_glibc):
        raise PackagingError("Invalid maximum GLIBC version")
    if not bundle_dir.is_dir():
        raise PackagingError(f"Bundle directory does not exist: {bundle_dir}")
    ceiling = tuple(map(int, max_glibc.split(".")))
    seen, failures = set(), []
    elf_count = 0
    for path in sorted(bundle_dir.rglob("*")):
        if not path.is_file() or path.resolve() in seen:
            continue
        seen.add(path.resolve())
        with path.open("rb") as handle:
            if handle.read(4) != b"\x7fELF":
                continue
        elf_count += 1
        result = subprocess.run(
            ["readelf", "--version-info", "--wide", str(path)],
            check=True,
            capture_output=True,
            text=True,
            env={**os.environ, "LC_ALL": "C"},
        )
        for version in sorted(required_glibc_versions(result.stdout)):
            suffix = version.removeprefix("GLIBC_")
            if not re.fullmatch(r"\d+(?:\.\d+)+", suffix) or tuple(map(int, suffix.split("."))) > ceiling:
                failures.append(f"{path.relative_to(bundle_dir)} requires {version}")
    if not elf_count:
        raise PackagingError("No ELF files found; Linux ABI audit did not inspect a real bundle")
    if failures:
        raise PackagingError(f"Linux bundle exceeds GLIBC {max_glibc} compatibility baseline:\n" + "\n".join(failures))
    return elf_count


def validate_file_size(path: Path, max_mib: float) -> int:
    """Return artifact size after enforcing a packaging regression limit."""
    if not path.is_file():
        raise PackagingError(f"File does not exist: {path}")
    if max_mib <= 0:
        raise PackagingError("Maximum size must be greater than zero")
    size = path.stat().st_size
    limit = int(max_mib * 1024 * 1024)
    if size > limit:
        raise PackagingError(f"{path.name} is {size / 1024 / 1024:.1f} MiB; the packaging limit is {max_mib:g} MiB")
    return size


def create_linux_archive(
    bundle_dir: Path, output_dir: Path, version: str, suite: str | None = None
) -> tuple[Path, Path]:
    """Atomically create the versioned Linux archive and its checksum."""
    validate_bundle(bundle_dir, "linux", suite)
    if suite is not None and suite not in VALID_SUITES:
        raise PackagingError(f"Unknown packaging suite: {suite!r}")
    if not SAFE_VERSION.fullmatch(version):
        raise PackagingError(f"Version is unsafe for artifact filenames: {version!r}")
    output_dir.mkdir(parents=True, exist_ok=True)
    # The GUI product keeps the public archive name; the CLI+MCP product uses
    # the working name from the issue #225 owner questions (Q1) until the
    # coordinator confirms the final public naming.
    if suite == "cli-mcp":
        archive = output_dir / f"UseOrLose-{version}-CLI-MCP-Linux-x86_64.tar.gz"
    else:
        archive = output_dir / f"UseOrLose-{version}-Linux-x86_64.tar.gz"
    pending_archive = archive.with_name(archive.name + ".tmp")
    pending_archive.unlink(missing_ok=True)
    # "UseOrLose" is intentionally version independent. The bootstrap installer
    # supplies the versioned /opt destination after checksum verification.
    try:
        with tarfile.open(pending_archive, "w:gz", format=tarfile.PAX_FORMAT, dereference=False) as tar:

            def release_metadata(member):
                member.uid = member.gid = 0
                member.uname = member.gname = "root"
                member.mode &= ~0o6022
                return member

            tar.add(bundle_dir, arcname="UseOrLose", recursive=True, filter=release_metadata)
            version_bytes = f"{version}\n".encode()
            version_info = tarfile.TarInfo("UseOrLose/VERSION")
            version_info.size = len(version_bytes)
            version_info.mode = 0o644
            tar.addfile(version_info, io.BytesIO(version_bytes))
        pending_archive.replace(archive)
    except BaseException:
        pending_archive.unlink(missing_ok=True)
        raise
    return archive, write_checksum(archive)


def verify_tag(tag: str) -> None:
    """Require a release tag to match the authoritative project version."""
    expected = f"v{project_version()}"
    if tag != expected:
        raise PackagingError(f"Release tag {tag!r} does not match the VERSION file; expected {expected!r}")


def check_release_tag(version: str, source: str, *, required: bool = False) -> bool:
    """Read the remote tag, peeling an annotated tag to its commit."""
    if not SAFE_VERSION.fullmatch(version) or not re.fullmatch(r"[0-9a-f]{40}", source):
        raise PackagingError("Invalid release version or source commit")
    tag = f"refs/tags/v{version}"
    peeled = tag + "^{}"
    result = subprocess.run(["git", "ls-remote", "origin", tag, peeled], check=True, capture_output=True, text=True)
    refs = {ref: sha for sha, ref in (line.split() for line in result.stdout.splitlines())}
    commit = refs.get(peeled, refs.get(tag))
    if commit is None:
        if required:
            raise PackagingError(f"Remote tag v{version} is missing")
        return False
    if commit != source:
        raise PackagingError(f"Remote tag v{version} points at {commit}, not build commit {source}")
    return True


def distribution_version(version: str, source: str, *, publish: bool) -> str:
    if publish and not version:
        raise PackagingError("Publishing requires an explicit release version")
    if version:
        check_release_tag(version, source)
        return version
    return development_version(source)


def release_artifact_name(platform: str, version: str, suite: str = "gui") -> str:
    if not SAFE_VERSION.fullmatch(version):
        raise PackagingError("Invalid artifact version")
    if suite not in VALID_SUITES:
        raise PackagingError(f"Unknown packaging suite: {suite!r}")
    if platform == "windows":
        if suite == "cli-mcp":
            return f"UseOrLose-CLI-MCP-Setup-{version}-Windows-x64.exe"
        return f"UseOrLose-Setup-{version}-Windows-x64.exe"
    if suite == "cli-mcp":
        return f"UseOrLose-{version}-CLI-MCP-Linux-x86_64.tar.gz"
    return f"UseOrLose-{version}-Linux-x86_64.tar.gz"


def write_artifact_receipt(directory: Path, platform: str, version: str, source: str, suite: str = "gui") -> None:
    name = release_artifact_name(platform, version, suite)
    (directory / f"{platform}-{suite}.json").write_text(
        json.dumps(
            {"source_commit": source, "version": version, "artifact": name, "sha256": sha256_file(directory / name)}
        ),
        encoding="utf-8",
    )


def verify_release_artifacts(directory: Path, version: str, source: str) -> None:
    for platform in ("windows", "linux"):
        for suite in ("gui", "cli-mcp"):
            name = release_artifact_name(platform, version, suite)
            digest = sha256_file(directory / name)
            receipt = json.loads((directory / f"{platform}-{suite}.json").read_text(encoding="utf-8"))
            if receipt != {"source_commit": source, "version": version, "artifact": name, "sha256": digest}:
                raise PackagingError(f"Build receipt does not match {name}, version {version}, and commit {source}")
            if (directory / f"{name}.sha256").read_text(encoding="ascii").split() != [digest, name]:
                raise PackagingError(f"Checksum does not match {name}")


def verify_published_assets(directory: Path, version: str, release: dict) -> None:
    names = [
        release_artifact_name(platform, version, suite)
        for platform in ("windows", "linux")
        for suite in ("gui", "cli-mcp")
    ]
    expected = [*names, *(f"{name}.sha256" for name in names), "install.sh"]
    remote = {asset["name"]: asset.get("digest") for asset in release["assets"]}
    if release.get("tag_name") != f"v{version}" or remote != {
        name: "sha256:" + sha256_file(directory / name) for name in expected
    }:
        raise PackagingError("Published tag or assets do not match the verified desktop release")


def build_parser() -> argparse.ArgumentParser:
    """Build the release-packaging command parser."""
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="command", required=True)

    version_parser = subparsers.add_parser("version", help="print the authoritative package version")
    version_parser.add_argument("--development", action="store_true")
    version_parser.add_argument("--sha")

    numeric_parser = subparsers.add_parser("numeric-version", help="print a four-part Windows version")
    numeric_parser.add_argument("--version", default=None)

    tag_parser = subparsers.add_parser("verify-tag", help="verify v<version> against the VERSION file")
    tag_parser.add_argument("tag")

    validate_parser = subparsers.add_parser("validate-bundle", help="verify every packaged application")
    validate_parser.add_argument("--platform", choices=("linux", "windows"), required=True)
    validate_parser.add_argument("--bundle-dir", type=Path, required=True)
    validate_parser.add_argument(
        "--suite",
        choices=("gui", "cli-mcp"),
        default=None,
        help="validate only this product's executables (default: every script)",
    )

    nsis_parser = subparsers.add_parser("nsis-payload", help="generate an exact-file NSIS payload include")
    nsis_parser.add_argument("--bundle-dir", type=Path, required=True)
    nsis_parser.add_argument("--output", type=Path, required=True)
    nsis_parser.add_argument(
        "--suite",
        choices=("gui", "cli-mcp"),
        default=None,
        help="validate only this product's executables (default: every script)",
    )

    request_parser = subparsers.add_parser("distribution-version", help="validate the build and release request")
    request_parser.add_argument("--version", required=True)
    request_parser.add_argument("--source", required=True)
    request_parser.add_argument("--publish", action="store_true")

    check_tag_parser = subparsers.add_parser("check-release-tag", help="compare the authoritative remote tag")
    check_tag_parser.add_argument("--version", required=True)
    check_tag_parser.add_argument("--source", required=True)
    check_tag_parser.add_argument("--required", action="store_true")

    for command in ("artifact-receipt", "verify-release-artifacts", "verify-published-assets"):
        artifact_parser = subparsers.add_parser(command)
        artifact_parser.add_argument("--directory", required=True, type=Path)
        artifact_parser.add_argument("--version", required=True)
        if command == "verify-published-assets":
            artifact_parser.add_argument("--release-json", required=True, type=Path)
        else:
            artifact_parser.add_argument("--source", required=True)
        if command == "artifact-receipt":
            artifact_parser.add_argument("--platform", required=True, choices=("windows", "linux"))
            artifact_parser.add_argument(
                "--suite",
                choices=("gui", "cli-mcp"),
                default="gui",
                help="write the receipt for this product (default: gui)",
            )

    archive_parser = subparsers.add_parser("linux-archive", help="create the Linux tarball and checksum")
    archive_parser.add_argument("--bundle-dir", type=Path, required=True)
    archive_parser.add_argument("--output-dir", type=Path, required=True)
    archive_parser.add_argument("--version", required=True)
    archive_parser.add_argument(
        "--suite",
        choices=("gui", "cli-mcp"),
        default=None,
        help="validate and name the archive for this product (default: GUI)",
    )

    checksum_parser = subparsers.add_parser("checksum", help="write FILE.sha256")
    checksum_parser.add_argument("file", type=Path)

    size_parser = subparsers.add_parser("check-size", help="enforce a maximum artifact size")
    size_parser.add_argument("file", type=Path)
    size_parser.add_argument("--max-mib", type=float, required=True)
    abi_parser = subparsers.add_parser("audit-linux-abi", help="check every ELF's required GLIBC versions")
    abi_parser.add_argument("--bundle-dir", type=Path, required=True)
    abi_parser.add_argument("--max-glibc", default="2.35")
    return parser


def main(argv: list[str] | None = None) -> int:
    """Dispatch one release-packaging operation."""
    args = build_parser().parse_args(argv)
    try:
        if args.command == "version":
            print(development_version(args.sha) if args.development else project_version())
        elif args.command == "numeric-version":
            print(numeric_windows_version(args.version or project_version()))
        elif args.command == "verify-tag":
            verify_tag(args.tag)
            print(f"Tag {args.tag} matches project version {project_version()}.")
        elif args.command == "validate-bundle":
            executables = validate_bundle(args.bundle_dir.resolve(), args.platform, args.suite)
            print(f"Validated {len(executables)} {args.platform} application executables.")
        elif args.command == "nsis-payload":
            write_nsis_payload(args.bundle_dir, args.output, args.suite)
        elif args.command == "distribution-version":
            print(distribution_version(args.version, args.source, publish=args.publish))
        elif args.command == "check-release-tag":
            print("matched" if check_release_tag(args.version, args.source, required=args.required) else "missing")
        elif args.command == "artifact-receipt":
            write_artifact_receipt(args.directory, args.platform, args.version, args.source, args.suite)
        elif args.command == "verify-release-artifacts":
            verify_release_artifacts(args.directory, args.version, args.source)
        elif args.command == "verify-published-assets":
            verify_published_assets(args.directory, args.version, json.loads(args.release_json.read_bytes()))
        elif args.command == "linux-archive":
            archive, checksum = create_linux_archive(
                args.bundle_dir.resolve(), args.output_dir.resolve(), args.version, args.suite
            )
            print(archive)
            print(checksum)
        elif args.command == "checksum":
            if not args.file.is_file():
                raise PackagingError(f"File does not exist: {args.file}")
            print(write_checksum(args.file.resolve()))
        elif args.command == "check-size":
            size = validate_file_size(args.file.resolve(), args.max_mib)
            print(f"{args.file.name}: {size / 1024 / 1024:.1f} MiB (limit {args.max_mib:g} MiB)")
        elif args.command == "audit-linux-abi":
            count = audit_linux_abi(args.bundle_dir, args.max_glibc)
            print(f"Validated {count} ELF files against GLIBC {args.max_glibc}.")
    except (OSError, PackagingError, subprocess.CalledProcessError) as exc:
        raise SystemExit(f"ERROR: {exc}") from exc
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
