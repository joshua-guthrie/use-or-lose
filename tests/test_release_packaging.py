"""Verify release artifacts, on-demand publication policy, and bootstrap safety."""

from __future__ import annotations

import hashlib
import importlib.util
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tomllib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
PACKAGE_PATH = ROOT / "installer" / "package.py"
BOOTSTRAP = ROOT / "installer" / "linux" / "install.sh"


def _load_packaging_module():
    spec = importlib.util.spec_from_file_location("use_or_lose_release_packaging", PACKAGE_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def _fake_bundle(module, root: Path, platform: str = "linux") -> Path:
    bundle = root / ("useorlose-Ubuntu" if platform == "linux" else "useorlose-Windows")
    suffix = ".exe" if platform == "windows" else ""
    bundle.mkdir(parents=True)
    for command in module.project_scripts():
        executable = bundle / f"{command}{suffix}"
        if platform == "linux":
            executable.write_text(
                "#!/usr/bin/env bash\nif [[ ${1:-} == --version ]]; then echo 'useorlose 0.2.0'; else echo help; fi\n",
                encoding="utf-8",
            )
            executable.chmod(0o755)
        else:
            executable.write_bytes(b"not a real Windows executable")
    (bundle / "_internal").mkdir()
    (bundle / "_internal" / "runtime.dat").write_bytes(b"embedded runtime")
    return bundle


def _stable_linux_assets(module, bundle: Path, artifacts: Path) -> None:
    """Publish the current stable release archive the bootstrap downloads by default."""
    module.create_linux_archive(bundle, artifacts, "1.1.1")


def test_version_and_windows_metadata_come_from_pyproject() -> None:
    module = _load_packaging_module()
    declared_version = module.project_metadata()["version"]

    assert module.project_version() == declared_version
    assert module.development_version("ABCDEF012345") == f"{declared_version}.dev0+gabcdef01"
    assert module.numeric_windows_version("12.3.4rc1") == "12.3.4.0"


def test_release_tag_must_match_project_version() -> None:
    module = _load_packaging_module()
    expected_tag = f"v{module.project_version()}"

    module.verify_tag(expected_tag)
    with pytest.raises(module.PackagingError, match=expected_tag):
        module.verify_tag(f"{expected_tag}-mismatch")


def test_distribution_requires_an_explicit_version_to_publish(monkeypatch):
    module = _load_packaging_module()
    source = "a" * 40

    def no_git(*args, **kwargs):
        pytest.fail("A missing release version must be resolved before touching Git")

    monkeypatch.setattr(module.subprocess, "run", no_git)
    with pytest.raises(module.PackagingError, match="requires an explicit release version"):
        module.distribution_version("", source, publish=True)
    assert module.distribution_version("", source, publish=False).endswith(".dev0+gaaaaaaaa")


@pytest.mark.parametrize("annotated", (False, True))
def test_distribution_checks_remote_tag_target_before_build(monkeypatch, annotated):
    module = _load_packaging_module()
    source, older, tag_object = "a" * 40, "b" * 40, "c" * 40
    ref = "refs/tags/v1.0.0"
    response = ""

    def git(args, **kwargs):
        assert args == ["git", "ls-remote", "origin", ref, ref + "^{}"]
        assert kwargs["check"]
        return subprocess.CompletedProcess(args, 0, stdout=response)

    monkeypatch.setattr(module.subprocess, "run", git)
    assert module.distribution_version("1.0.0", source, publish=True) == "1.0.0"
    with pytest.raises(module.PackagingError, match="is missing"):
        module.check_release_tag("1.0.0", source, required=True)
    response = f"{tag_object}\t{ref}\n{older}\t{ref}^{{}}\n" if annotated else f"{older}\t{ref}\n"
    with pytest.raises(module.PackagingError, match="not build commit"):
        module.distribution_version("1.0.0", source, publish=True)
    response = response.replace(older, source)
    assert module.check_release_tag("1.0.0", source, required=True)


def test_release_artifact_and_published_asset_identity(tmp_path):
    module = _load_packaging_module()
    version, source = "1.0.0", "a" * 40
    names = []
    for platform in ("windows", "linux"):
        path = tmp_path / module.release_artifact_name(platform, version)
        path.write_bytes(platform.encode())
        names.extend([path.name, module.write_checksum(path).name])
        module.write_artifact_receipt(tmp_path, platform, version, source)
    module.verify_release_artifacts(tmp_path, version, source)
    with pytest.raises(module.PackagingError, match="Build receipt"):
        module.verify_release_artifacts(tmp_path, version, "b" * 40)
    (tmp_path / "install.sh").write_bytes(b"bootstrap")
    published = {
        "tag_name": f"v{version}",
        "assets": [
            {"name": name, "digest": "sha256:" + module.sha256_file(tmp_path / name)} for name in [*names, "install.sh"]
        ],
    }
    module.verify_published_assets(tmp_path, version, published)
    published["assets"][0]["digest"] = "sha256:" + "0" * 64
    with pytest.raises(module.PackagingError, match="Published tag or assets"):
        module.verify_published_assets(tmp_path, version, published)


def test_bundle_validation_is_driven_by_all_project_scripts(tmp_path: Path) -> None:
    module = _load_packaging_module()
    bundle = _fake_bundle(module, tmp_path)

    assert len(module.validate_bundle(bundle, "linux")) == len(module.project_scripts())
    missing = bundle / module.project_scripts()[-1]
    missing.unlink()
    with pytest.raises(module.PackagingError, match=re.escape(str(missing))):
        module.validate_bundle(bundle, "linux")


def test_nsis_payload_uses_exact_shared_install_and_remove_lists(tmp_path):
    module = _load_packaging_module()
    bundle = _fake_bundle(module, tmp_path, "windows")
    nested = bundle / "_internal" / "nested"
    nested.mkdir()
    (nested / "runtime file.dll").write_bytes(b"runtime")
    include = tmp_path / "payload.nsh"
    module.write_nsis_payload(bundle, include)
    source = include.read_text()
    installed = re.findall(r'^  File "\$\{SOURCE_DIR\}\\([^"\n]+)"$', source, re.M)
    removed = re.findall(r'^  Delete "\$INSTDIR\\([^"\n]+)"$', source, re.M)
    assert sorted(installed) == sorted(removed)
    assert set(installed) == {
        str(path.relative_to(bundle)).replace("/", "\\") for path in bundle.rglob("*") if path.is_file()
    }
    assert re.findall(r'^  RMDir "\$INSTDIR\\([^"\n]+)"$', source, re.M) == [r"_internal\nested", "_internal"]

    script = (ROOT / "installer/windows/UseOrLose.nsi").read_text()
    assert "RMDir /r" not in script and "MUI_PAGE_DIRECTORY" not in script
    assert script.index('ReadRegStr $0 HKLM "${PRODUCT_REG_KEY}" "Ownership"') < script.index("ExecWait")
    assert script.index("FindFirst") < script.index("!insertmacro InstallPayload")


def test_nsis_owned_directory_uses_numeric_attribute_comparison():
    script = (ROOT / "installer/windows/UseOrLose.nsi").read_text()
    assert re.search(r"IntOp \$1 \$1 & 0x410\s+\$\{If\} \$1 <> 0x10", script)
    assert '!insertmacro CheckDirectories ""' in script
    assert '!insertmacro CheckDirectories "un."' in script


@pytest.fixture
def nsis_script():
    return (ROOT / "installer/windows/UseOrLose.nsi").read_text()


def _nsis_macro(script, name):
    body = script.split(f"!macro {name} ", 1)[1].split("!macroend", 1)[0]
    return "\n".join(line.split(";", 1)[0].strip() for line in body.splitlines() if line.split(";", 1)[0].strip())


def test_nsis_shortcut_slots_use_matched_registry_records(nsis_script):
    install = re.findall(r'!insertmacro InstallShortcut "([^"]+)" "([^"]+)" "([^"]+)"', nsis_script)
    remove = re.findall(r'!insertmacro RemoveShortcut "([^"]+)" "([^"]+)" "([^"]+)"', nsis_script)
    assert {(path, record) for path, _, record in install} == {
        (f"{parent}\\{name}", record) for parent, name, record in remove
    }
    assert len(install) == len(remove) == 4
    for path, exe, record in install:
        reset = f'WriteRegStr HKLM "${{PRODUCT_REG_KEY}}" "{record}" ""'
        publish = f'!insertmacro InstallShortcut "{path}" "{exe}" "{record}"'
        assert nsis_script.index(reset) < nsis_script.index(publish)


def test_nsis_same_target_shortcut_with_different_arguments_requires_full_file_hash(nsis_script):
    # No shortcut resolution: even an argument-only change alters the input to SHA-256.
    hash_function = _nsis_macro(nsis_script, "ShortcutHashFunction")
    assert "System::Call '*$4(i .r2, &v28, i .r3, i .r5, i .r6)'" in hash_function
    assert (
        "System::Call 'kernel32::ReadFile(p r0, p r4, i r5, *i .r3, p 0) i .r2'\n"
        "${If} $2 = 0\n${OrIf} $3 <> $5\nGoto free_file_buffer" in hash_function
    )
    assert 'CryptHashCertificate2(w "SHA256", i 0, p 0, p r4, i r5, p r6, *i 32 .r3)' in hash_function
    remove = _nsis_macro(nsis_script, "RemoveShortcut")
    assert (
        'Call un.HashShortcut\nPop $3\n${If} $3 != ""\n${AndIf} $1 S== "$3|$0"\n'
        "System::Call 'kernel32::SetFileInformationByHandle(" in remove
    )
    assert nsis_script.count("SetFileInformationByHandle(") == 1
    assert re.findall(r'^\s*Delete "([^"]+\.lnk)"', nsis_script, re.M) == [r"$PLUGINSDIR\UseOrLose-shortcut.lnk"]


def test_nsis_untouched_owned_shortcut_records_staged_hash_and_removes_verified_handle(nsis_script):
    install = _nsis_macro(nsis_script, "InstallShortcut")
    assert r'CreateShortcut "$PLUGINSDIR\UseOrLose-shortcut.lnk" "$INSTDIR\${EXE}"' in install
    assert (
        'StrCpy $1 "$PLUGINSDIR\\UseOrLose-shortcut.lnk"\n!insertmacro OpenShortcut r1 0x80000000 r2\n'
        'StrCpy $3 ""\n${If} $2 P<> -1\nPush $2\nCall HashShortcut\nPop $3' in install
    )
    assert (
        '${If} $3 != ""\n'
        "System::Call 'kernel32::CopyFileExW(w r1, w r0, p 0, p 0, p 0, i 0x801) i .r2'\n"
        '${If} $2 <> 0\nWriteRegStr HKLM "${PRODUCT_REG_KEY}" "${RECORD}" "$3|$0"' in install
    )
    remove = _nsis_macro(nsis_script, "RemoveShortcut")
    assert re.search(
        r"!insertmacro OpenShortcut r0 0x80010000 r2.*?Push \$2\s+Call un\.HashShortcut.*?"
        r"SetFileInformationByHandle\(p r2, i 4, \*i 1, i 1\).*?CloseHandle\(p r2\)",
        remove,
        re.S,
    )


def test_nsis_unowned_shortcut_collision_is_not_claimed_or_removed(nsis_script):
    install = _nsis_macro(nsis_script, "InstallShortcut")
    assert (
        "System::Call 'kernel32::GetFileAttributesW(w r0) i .r1 ?e'\nPop $2\n"
        "${If} $1 = -1\n${AndIf} $2 = 2\nInitPluginsDir\nClearErrors\nCreateShortcut" in install
    )
    assert "CopyFileExW(w r1, w r0, p 0, p 0, p 0, i 0x801)" in install  # also refuses a late collision
    remove = _nsis_macro(nsis_script, "RemoveShortcut")
    assert (
        'ReadRegStr $1 HKLM "${PRODUCT_REG_KEY}" "${RECORD}"\nStrCpy $2 $1 "" 64\n'
        '${IfNot} ${Errors}\n${AndIf} $2 S== "|$0"\n'
        '!insertmacro CheckDirectory "un." "${DIRECTORY}"\n!insertmacro OpenShortcut' in remove
    )


def test_nsis_shortcut_hash_refuses_ambiguous_files(nsis_script):
    open_shortcut = _nsis_macro(nsis_script, "OpenShortcut")
    # Do not follow a symlink or permit writes/renames while checking the file.
    assert "CreateFileW(w ${PATH_ARG}, i ${ACCESS}, i 1, p 0, i 3, i 0x00200000, p 0)" in open_shortcut
    hash_function = _nsis_macro(nsis_script, "ShortcutHashFunction")
    assert (
        "IntOp $2 $2 & 0x450\n${If} $2 <> 0\n${OrIf} $3 <> 0\n${OrIf} $5 <= 0\n"
        "${OrIf} $5 > 65536\n${OrIf} $6 <> 1\nGoto free_file_buffer" in hash_function
    )
    assert (
        "CryptBinaryToStringW(p r6, i 32, i 0x4000000c, w .r1, *i 65) i .r2'\n"
        'StrLen $3 $1\n${If} $2 = 0\n${OrIf} $3 <> 64\nStrCpy $1 ""' in hash_function
    )


def test_nsis_upgrade_refuses_uninstallers_without_full_shortcut_identity(nsis_script):
    assert '!define OWNERSHIP "UseOrLose-exact-payload-v3"' in nsis_script
    assert re.search(
        r'\$\{If\} \$0 == "UseOrLose-exact-payload-v1"\s+\$\{OrIf\} \$0 == "UseOrLose-exact-payload-v2"'
        r'\s+!insertmacro Refuse .*?\$\{EndIf\}\s+\$\{If\} \$0 == "\$\{OWNERSHIP\}".*?ExecWait',
        nsis_script,
        re.S,
    )


@pytest.mark.parametrize("name", ["Uninstall.exe", "$INSTDIR.txt"])
def test_nsis_payload_rejects_reserved_or_nonliteral_filenames(tmp_path, name):
    module = _load_packaging_module()
    bundle = _fake_bundle(module, tmp_path, "windows")
    (bundle / name).write_bytes(b"not installer payload")
    include = tmp_path / "payload.nsh"
    with pytest.raises(module.PackagingError, match="Unsupported NSIS payload path"):
        module.write_nsis_payload(bundle, include)
    assert not include.exists()


def test_glibc_audit_reads_requirements_not_exported_version_definitions():
    module = _load_packaging_module()
    info = "Version definition section '.gnu.version_d':\n Name: GLIBC_2.99\nVersion needs section '.gnu.version_r':\n Name: GLIBC_2.9\n Name: GLIBC_2.35\n"
    assert module.required_glibc_versions(info) == {"GLIBC_2.9", "GLIBC_2.35"}


@pytest.mark.skipif(
    os.name == "nt" or not shutil.which("gcc") or not shutil.which("readelf"), reason="ELF compiler/binutils test"
)
def test_glibc_audit_rejects_real_elf_with_the_reported_243_requirement(tmp_path):
    module = _load_packaging_module()
    bundle = tmp_path / "bundle"
    bundle.mkdir()
    (tmp_path / "provider.c").write_text("int future_glib(void) { return 43; }\n")
    (tmp_path / "consumer.c").write_text("extern int future_glib(void); int entry(void) { return future_glib(); }\n")
    versions = tmp_path / "versions.map"
    provider = bundle / "libfuture.so"
    consumer = bundle / "libglib-2.0.so.0"
    for version in ("2.43", "2.9"):
        versions.write_text(f"GLIBC_{version} {{ global: future_glib; }};\n")
        subprocess.run(
            [
                "gcc",
                "-shared",
                "-fPIC",
                str(tmp_path / "provider.c"),
                f"-Wl,--version-script={versions}",
                "-o",
                str(provider),
            ],
            check=True,
        )
        subprocess.run(
            ["gcc", "-shared", "-fPIC", str(tmp_path / "consumer.c"), f"-L{bundle}", "-lfuture", "-o", str(consumer)],
            check=True,
        )
        if version == "2.43":
            with pytest.raises(module.PackagingError, match=r"libglib-2.0.so.0 requires GLIBC_2.43"):
                module.audit_linux_abi(bundle)
        else:
            assert module.audit_linux_abi(bundle) == 2


def test_glibc_audit_rejects_empty_or_fake_bundles(tmp_path):
    module = _load_packaging_module()
    (tmp_path / "not-elf").write_bytes(b"GLIBC_2.43")
    with pytest.raises(module.PackagingError, match="No ELF files"):
        module.audit_linux_abi(tmp_path)


def test_linux_publication_requires_pinned_build_abi_audit_and_independent_runtime_tests():
    workflow = (ROOT / ".github/workflows/distribution.yml").read_text()
    linux = workflow.split("\n  linux:\n")[1].split("\n  linux-compatibility:")[0]
    assert "runs-on: ubuntu-22.04" in linux
    assert "audit-linux-abi" in linux and "--max-glibc 2.35" in linux
    compatibility = workflow.split("\n  linux-compatibility:")[1].split("\n  publish-latest:")[0]
    assert '"ubuntu:22.04"' in compatibility and '"debian:12"' in compatibility
    assert "linux_runtime_smoke.py" in compatibility
    assert "--archive-dir /work/artifacts" in compatibility
    assert "needs: [metadata, windows, linux, linux-compatibility]" in workflow


@pytest.mark.parametrize(
    "relative", ["UseOrLose-test-Linux-x86_64.tar.gz", "artifacts/UseOrLose-test-Linux-x86_64.tar.gz"]
)
def test_runtime_smoke_discovers_flat_and_preserved_artifact_layouts(tmp_path, relative):
    spec = importlib.util.spec_from_file_location(
        "linux_runtime_smoke", ROOT / "scripts/lib/common/linux_runtime_smoke.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    with pytest.raises(RuntimeError, match="found 0"):
        module.release_archive(tmp_path)
    archive = tmp_path / relative
    archive.parent.mkdir(parents=True, exist_ok=True)
    archive.write_bytes(b"fixture")
    assert module.release_archive(tmp_path) == archive
    (tmp_path / "UseOrLose-other-Linux-x86_64.tar.gz").write_bytes(b"fixture")
    with pytest.raises(RuntimeError, match="found 2"):
        module.release_archive(tmp_path)


def test_linux_archive_has_stable_root_and_matching_checksum(tmp_path: Path) -> None:
    module = _load_packaging_module()
    bundle = _fake_bundle(module, tmp_path)

    archive, checksum = module.create_linux_archive(bundle, tmp_path / "artifacts", "0.2.0")

    with tarfile.open(archive, "r:gz") as handle:
        names = handle.getnames()
        assert all(member.uid == member.gid == 0 for member in handle)
        assert all(not member.mode & 0o6022 for member in handle if not member.issym())
        version_file = handle.extractfile("UseOrLose/VERSION")
        version = version_file.read() if version_file is not None else None
    assert names[0] == "UseOrLose"
    assert "UseOrLose/use-or-lose" in names
    assert version == b"0.2.0\n"
    digest = hashlib.sha256(archive.read_bytes()).hexdigest()
    assert checksum.read_text(encoding="utf-8") == f"{digest}  {archive.name}\n"


def test_artifact_size_gate_reports_regressions(tmp_path: Path) -> None:
    module = _load_packaging_module()
    artifact = tmp_path / "artifact.bin"
    artifact.write_bytes(b"x" * 2048)

    assert module.validate_file_size(artifact, 1) == 2048
    with pytest.raises(module.PackagingError, match="packaging limit"):
        module.validate_file_size(artifact, 0.001)


def test_distribution_workflow_publishes_only_on_explicit_dispatch() -> None:
    workflow = (ROOT / ".github" / "workflows" / "distribution.yml").read_text(encoding="utf-8")

    # No automatic publication: builds are on demand only.
    assert "workflow_dispatch:" in workflow
    assert "  push:" not in workflow
    assert "pull_request:" not in workflow
    assert "make_release" in workflow
    assert "if: inputs.make_release && inputs.release_version != ''" in workflow
    assert "release_version" in workflow

    # Desktop-only release: no Android artifacts, no rolling channel.
    assert "gh release create" in workflow
    assert "no Android artifacts" in workflow
    assert "beta" not in workflow
    assert "git lfs" not in workflow
    assert "git add installers/BUILD.txt" in workflow
    assert workflow.index("distribution-version") < workflow.index("\n  windows:")
    pointer = workflow.split("      - name: Update the committed build pointer\n")[1]
    assert pointer.index("verify-published-assets") < pointer.index("git add installers/BUILD.txt")
    assert pointer.index("check-release-tag --required") < pointer.index("git add installers/BUILD.txt")

    # Only the tiny build pointer is version controlled.
    assert "installers/BUILD.txt" in workflow


def test_no_installer_binaries_are_version_controlled() -> None:
    attributes = (ROOT / ".gitattributes").read_text(encoding="utf-8")
    installers_dir = ROOT / "installers"

    # Installer binaries live on the release, never in the repository.
    assert "installers/" not in attributes
    for name in sorted(installers_dir.iterdir()):
        if name.is_dir():
            continue
        assert not name.name.endswith((".exe", ".tar.gz")), name
    # The tiny build pointer stays committed for the update check.
    assert (installers_dir / "BUILD.txt").is_file()


def test_runtime_dependencies_and_bundle_manifest_remain_lean() -> None:
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    runtime_requirements = "\n".join(project["dependencies"]).lower()
    development_requirements = "\n".join(project["optional-dependencies"]["dev"]).lower()
    manifest = (ROOT / "scripts" / "lib" / "common" / "application_manifest.toml").read_text(encoding="utf-8")
    charting = (ROOT / "src" / "useorlose" / "charting.py").read_text(encoding="utf-8")

    for dependency in ("numpy", "pytest", "hypothesis", "pyinstaller"):
        assert dependency not in runtime_requirements
    assert "use-or-lose[gui,test,build]" in development_requirements
    assert "ruff" in development_requirements
    assert "mypy" in development_requirements
    assert 'collect_all = ["shiboken6"]' not in manifest
    assert '"numpy"' not in manifest
    assert "import numpy" not in charting


def test_pyproject_is_the_only_dependency_definition() -> None:
    for obsolete_file in (
        ROOT / "requirements.txt",
        ROOT / "requirements-gui.txt",
        ROOT / "requirements-dev.txt",
        ROOT / "scripts" / "lib" / "common" / "installer-requirements.txt",
    ):
        assert not obsolete_file.exists()

    installer_engine = (ROOT / "scripts" / "lib" / "common" / "installer_engine.py").read_text(encoding="utf-8")
    assert 'f"{self.repo_root}[gui,build]"' in installer_engine
    assert "requirements.txt" not in installer_engine


def test_linux_bootstrap_checks_tmp_capacity_before_extracting() -> None:
    bootstrap = BOOTSTRAP.read_text(encoding="utf-8")

    assert 'df -Pk "$TEMP_DIR"' in bootstrap
    assert "unpacked_bytes" in bootstrap
    assert "Temporary-space check passed" in bootstrap
    assert bootstrap.index("Temporary-space check passed") < bootstrap.index('tar -xzf "$TEMP_DIR/$ARCHIVE_NAME"')


def test_linux_bootstrap_authenticates_sudo_through_the_terminal_when_piped() -> None:
    bootstrap = BOOTSTRAP.read_text(encoding="utf-8")

    assert "run_privileged() {" in bootstrap
    assert '"${SUDO[@]}" -v </dev/tty' in bootstrap
    assert "run_privileged apt-get update" in bootstrap
    assert bootstrap.count('"${SUDO[@]}"') == 4  # Only the tty-aware helper invokes sudo directly.
    assert "  prepare_privileges\n  download_and_verify\n" in bootstrap


def test_linux_bootstrap_shows_archive_download_progress_for_interactive_terminals() -> None:
    bootstrap = BOOTSTRAP.read_text(encoding="utf-8")

    assert "download_archive() {" in bootstrap
    assert "[[ -t 2 ]]" in bootstrap
    assert "--progress-bar" in bootstrap
    assert 'download_archive "$TEMP_DIR/$ARCHIVE_NAME"' in bootstrap
    archive_download = bootstrap.index("download_archive() {")
    checksum_download = bootstrap.index('curl -fsSL --retry 3 --output "$TEMP_DIR/$checksum_name"')
    assert archive_download < checksum_download


@pytest.mark.skipif(os.name == "nt", reason="Linux bootstrap is exercised on POSIX hosts")
def test_bootstrap_installs_local_verified_release_without_python(tmp_path: Path) -> None:
    module = _load_packaging_module()
    bundle = _fake_bundle(module, tmp_path / "bundle")
    artifacts = tmp_path / "assets"
    _stable_linux_assets(module, bundle, artifacts)
    install_root = tmp_path / "install root"
    bin_dir = tmp_path / "command links"

    result = subprocess.run(
        [
            str(BOOTSTRAP),
            "--unattended",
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
    assert (install_root / "current").is_symlink()
    assert (bin_dir / "use-or-lose").is_symlink()
    assert (bin_dir / "UseOrLoseCalendar").is_symlink()
    assert (install_root / "releases" / "1.1.1" / "use-or-lose").is_file()


@pytest.mark.skipif(os.name == "nt", reason="Linux bootstrap is exercised on POSIX hosts")
def test_bootstrap_migrates_legacy_useorlose_command_wrappers(tmp_path: Path) -> None:
    module = _load_packaging_module()
    bundle = _fake_bundle(module, tmp_path / "bundle")
    artifacts = tmp_path / "assets"
    _stable_linux_assets(module, bundle, artifacts)
    install_root = tmp_path / "install root"
    bin_dir = tmp_path / "command links"
    bin_dir.mkdir()
    legacy_wrapper = bin_dir / "use-or-lose"
    legacy_wrapper.write_text(
        f'#!/usr/bin/env bash\nexec {install_root}/current/useorlose/use-or-lose "$@"\n',
        encoding="utf-8",
    )
    legacy_wrapper.chmod(0o755)

    result = subprocess.run(
        [
            str(BOOTSTRAP),
            "--unattended",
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
    assert "Migrating legacy Use or Lose command wrapper" in result.stdout
    assert legacy_wrapper.is_symlink()
    assert legacy_wrapper.readlink() == install_root / "current" / "use-or-lose"


@pytest.mark.skipif(os.name == "nt", reason="Linux bootstrap is exercised on POSIX hosts")
def test_bootstrap_preserves_unrelated_regular_commands(tmp_path: Path) -> None:
    module = _load_packaging_module()
    bundle = _fake_bundle(module, tmp_path / "bundle")
    artifacts = tmp_path / "assets"
    _stable_linux_assets(module, bundle, artifacts)
    install_root = tmp_path / "install root"
    bin_dir = tmp_path / "command links"
    bin_dir.mkdir()
    unrelated = bin_dir / "use-or-lose"
    original = "#!/usr/bin/env bash\necho unrelated\n"
    unrelated.write_text(original, encoding="utf-8")
    unrelated.chmod(0o755)

    result = subprocess.run(
        [
            str(BOOTSTRAP),
            "--unattended",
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

    assert result.returncode != 0
    assert "not owned by Use or Lose" in result.stderr
    assert unrelated.read_text(encoding="utf-8") == original


@pytest.mark.skipif(os.name == "nt", reason="Linux bootstrap is exercised on POSIX hosts")
def test_bootstrap_preserves_unrelated_command_links(tmp_path: Path) -> None:
    """A dangling foreign link is not an old install of ours to replace."""
    module = _load_packaging_module()
    bundle = _fake_bundle(module, tmp_path / "bundle")
    artifacts = tmp_path / "assets"
    _stable_linux_assets(module, bundle, artifacts)
    install_root = tmp_path / "install root"
    bin_dir = tmp_path / "command links"
    bin_dir.mkdir()
    foreign = tmp_path / "gone"
    legacy_link = bin_dir / "UseOrLoseCalendar"
    legacy_link.symlink_to(foreign / "UseOrLoseCalendar")

    result = subprocess.run(
        [
            str(BOOTSTRAP),
            "--unattended",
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

    assert result.returncode != 0, result.stderr or result.stdout
    # The unrelated literal link is preserved; no `current` activation replaced it.
    assert legacy_link.is_symlink()
    assert legacy_link.readlink() == foreign / "UseOrLoseCalendar"
    assert not (install_root / "current").exists()


@pytest.mark.skipif(os.name == "nt", reason="Linux bootstrap is exercised on POSIX hosts")
def test_bootstrap_checksum_failure_does_not_create_install_root(tmp_path: Path) -> None:
    module = _load_packaging_module()
    bundle = _fake_bundle(module, tmp_path / "bundle")
    artifacts = tmp_path / "assets"
    _stable_linux_assets(module, bundle, artifacts)
    archive = artifacts / "UseOrLose-1.1.1-Linux-x86_64.tar.gz"
    checksum = archive.with_name(archive.name + ".sha256")
    checksum.write_text(f"{'0' * 64}  {archive.name}\n", encoding="utf-8")
    install_root = tmp_path / "must-not-exist"

    result = subprocess.run(
        [
            str(BOOTSTRAP),
            "--unattended",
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
    assert not install_root.exists()
