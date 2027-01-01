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


def _fake_bundle(module, root: Path, platform: str = "linux", version: str = "0.2.0") -> Path:
    bundle = root / ("useorlose-Ubuntu" if platform == "linux" else "useorlose-Windows")
    suffix = ".exe" if platform == "windows" else ""
    bundle.mkdir(parents=True)
    for command in module.project_scripts():
        executable = bundle / f"{command}{suffix}"
        if platform == "linux":
            executable.write_text(
                f"#!/usr/bin/env bash\nif [[ ${{1:-}} == --version ]]; then echo 'useorlose {version}'; else echo help; fi\n",
                encoding="utf-8",
            )
            executable.chmod(0o755)
        else:
            executable.write_bytes(b"not a real Windows executable")
    (bundle / "_internal").mkdir()
    (bundle / "_internal" / "runtime.dat").write_bytes(b"embedded runtime")
    return bundle


def _stable_linux_assets(module, bundle: Path, artifacts: Path, version: str = "1.2.1.1") -> None:
    """Publish the local release archive the bootstrap downloads explicitly."""
    module.create_linux_archive(bundle, artifacts, version)


def test_version_and_windows_metadata_derive_from_the_single_source() -> None:
    module = _load_packaging_module()
    declared_version = module.project_version()

    assert module.development_version("ABCDEF012345") == f"{declared_version}.dev0+gabcdef01"
    assert module.numeric_windows_version("12.3.4rc1") == "12.3.4.0"


def test_version_comes_from_the_committed_version_file() -> None:
    # O-8: the single version source is the repository-root VERSION file; the
    # pyproject metadata is dynamic and must resolve to the same value.
    module = _load_packaging_module()
    version_file = module.ROOT / "VERSION"
    committed = version_file.read_text(encoding="utf-8").strip()
    assert module.project_version() == committed
    assert module.project_metadata()["dynamic"] == ["version"]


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
        for suite in ("gui", "cli-mcp"):
            path = tmp_path / module.release_artifact_name(platform, version, suite)
            path.write_bytes(platform.encode())
            names.extend([path.name, module.write_checksum(path).name])
            module.write_artifact_receipt(tmp_path, platform, version, source, suite)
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


def test_bundle_validation_is_scoped_to_the_requested_suite(tmp_path: Path) -> None:
    module = _load_packaging_module()
    bundle = _fake_bundle(module, tmp_path)

    gui = module.project_scripts("gui")
    cli_mcp = module.project_scripts("cli-mcp")
    assert "use-or-lose-mcp" not in gui
    assert "UseOrLoseCalendar" in gui and "UseOrLoseAnalytics" in gui
    assert "use-or-lose-mcp" in cli_mcp
    assert "UseOrLoseCalendar" not in cli_mcp and "UseOrLoseAnalytics" not in cli_mcp
    # The two products share the CLI and every chart companion, and their
    # union is the full project script list.
    assert "use-or-lose" in gui and "use-or-lose" in cli_mcp
    for companion in ("AnnualLeaveChartForTheYear", "AnnualLeaveYearlyComparison", "UseOrLoseMonthReportGraphic"):
        assert companion in gui and companion in cli_mcp
    assert set(gui) | set(cli_mcp) == set(module.project_scripts())

    assert len(module.validate_bundle(bundle, "linux", "gui")) == len(gui)
    assert len(module.validate_bundle(bundle, "linux", "cli-mcp")) == len(cli_mcp)

    mcp_executable = bundle / "use-or-lose-mcp"
    mcp_executable.unlink()
    # The GUI suite never requires the MCP server ...
    module.validate_bundle(bundle, "linux", "gui")
    # ... and the CLI+MCP suite never requires the Qt GUIs.
    (bundle / "UseOrLoseCalendar").unlink()
    with pytest.raises(module.PackagingError, match=re.escape(str(mcp_executable))):
        module.validate_bundle(bundle, "linux", "cli-mcp")

    with pytest.raises(module.PackagingError, match="Unknown packaging suite"):
        module.validate_bundle(bundle, "linux", "mobile")


def test_nsis_payload_uses_exact_shared_install_publish_verify_and_remove_lists(tmp_path):
    module = _load_packaging_module()
    bundle = _fake_bundle(module, tmp_path, "windows")
    nested = bundle / "_internal" / "nested"
    nested.mkdir()
    (nested / "runtime file.dll").write_bytes(b"runtime")
    (bundle / "_internal" / "empty.dat").write_bytes(b"")
    (bundle / "_internal" / "empty-dir").mkdir()
    include = tmp_path / "payload.nsh"
    module.write_nsis_payload(bundle, include)
    source = include.read_text(encoding="utf-8")

    # One sorted enumeration drives install, publication, recovery
    # verification, and removal, with sizes and digests on every row.
    expected = {
        str(path.relative_to(bundle)).replace("/", "\\"): (
            path.stat().st_size,
            hashlib.sha256(path.read_bytes()).hexdigest(),
        )
        for path in bundle.rglob("*")
        if path.is_file()
    }
    install = set(re.findall(r'^  File "\$\{SOURCE_DIR\}\\([^"\n]+)"$', source, re.M))
    publish = set(
        re.findall(
            r'!insertmacro PublishRow "\$\{SCRATCH_ROOT\}\\([^"]+)" "\$INSTDIR\\([^"]+)" (\d+) "([0-9a-f]{64})" (\d+)',
            source,
        )
    )
    remove = set(re.findall(r'!insertmacro RemoveRow \$\{PREFIX\} "\$INSTDIR\\([^"]+)" (\d+) "([0-9a-f]{64})"', source))
    staged = set(
        re.findall(r'!insertmacro VerifyStagedRow "\$\{SCRATCH_ROOT\}\\([^"]+)" (\d+) "([0-9a-f]{64})"', source)
    )
    recovered = set(
        re.findall(r'!insertmacro RecoveryFileRow "\$INSTDIR\\([^"]+)" "([^"]+)" (\d+) "([0-9a-f]{64})" (\d+)', source)
    )

    assert {m[0] for m in publish} == set(expected)
    assert {m[0] for m in remove} == set(expected)
    assert {m[0] for m in staged} == set(expected)
    assert {m[0] for m in recovered} == set(expected)
    assert install == set(expected)
    for relative, (size, digest) in expected.items():
        assert any(m[0] == relative and int(m[2]) == size and m[3] == digest for m in publish)
        assert any(m[0] == relative and int(m[1]) == size and m[2] == digest for m in remove)
        assert any(m[0] == relative and int(m[1]) == size and m[2] == digest for m in staged)
        assert any(m[0] == relative and int(m[2]) == size and m[3] == digest for m in recovered)
    offsets = sorted({int(m[4]) for m in publish})
    assert offsets == [4 * i for i in range(len(expected))]

    # Determinism: regeneration produces byte-identical output.
    again = tmp_path / "payload-again.nsh"
    module.write_nsis_payload(bundle, again)
    assert again.read_text(encoding="utf-8") == source

    # The recovery dispatch visits every literal parent, including the root
    # and an expected-empty directory, and the root alone verifies an
    # existing Uninstall.exe against the staged uninstaller.
    assert re.search(r'!insertmacro BeginRecoveryParent "\$INSTDIR" "\$INSTDIR\\\*"', source)
    assert '!insertmacro RecoveryUninstallerRow "$INSTDIR\\Uninstall.exe"' in source
    assert source.count("!insertmacro RecoveryUninstallerRow") == 1
    assert '!insertmacro RecoveryDirRow "$INSTDIR\\_internal" "_internal"' in source
    assert '!insertmacro RecoveryDirRow "$INSTDIR\\_internal\\empty-dir" "empty-dir"' in source
    assert "recovery_enum_" in source

    # RemovePayloadDirectories still reverses the ancestor-first order.
    assert re.findall(r'^  RMDir "\$INSTDIR\\([^"\n]+)"$', source, re.M) == [
        r"_internal\nested",
        r"_internal\empty-dir",
        "_internal",
    ]
    assert "!macro InstallPayload SCRATCH_ROOT" in source
    assert "!macro PublishPayload SCRATCH_ROOT" in source
    assert "!macro RemovePayloadFiles PREFIX" in source
    assert f"!define PAYLOAD_FILE_COUNT {len(expected)}" in source

    script = (ROOT / "installer/windows/UseOrLose.nsi").read_text(encoding="utf-8")
    assert "RMDir /r" not in script and "MUI_PAGE_DIRECTORY" not in script
    # Classification reads the strict registry values before any uninstaller
    # execution, and the generated proof (the collect pass on the
    # unregistered path) runs before publication.
    assert script.index('StrCpy $R9 "Ownership"') < script.index("ExecWait")
    assert script.index("!insertmacro VerifyRecoveryCollectTree") < script.index("!insertmacro PublishPayload")


def test_nsis_owned_directory_uses_numeric_attribute_comparison():
    script = (ROOT / "installer/windows/UseOrLose.nsi").read_text(encoding="utf-8")
    assert re.search(r"IntOp \$1 \$1 & 0x410\s+\$\{If\} \$1 <> 0x10", script)
    assert '!insertmacro CheckDirectories ""' in script
    assert '!insertmacro CheckDirectories "un."' in script


@pytest.fixture
def nsis_script():
    return (ROOT / "installer/windows/UseOrLose.nsi").read_text(encoding="utf-8")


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
        "System::Call 'kernel32::SetFileInformationByHandle(p r2," in remove
    )
    # Verified-handle removal also covers payload rows and the v4 uninstaller.
    assert nsis_script.count("SetFileInformationByHandle(") >= 3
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


def test_nsis_upgrade_classification_commits_ownership_last(nsis_script):
    assert '!define OWNERSHIP "UseOrLose-exact-payload-v4"' in nsis_script
    # The legacy v1/v2 refusal is kept verbatim; a registered v3 or v4
    # installation must still match the protected location exactly.
    assert re.search(
        r'\$\{ElseIf\} \$4 == "UseOrLose-exact-payload-v1"\s+\$\{OrIf\} \$4 == "UseOrLose-exact-payload-v2"\s+!insertmacro Refuse "Setup cannot safely upgrade this older Use or Lose installer\. No files were changed\."\s+'
        r'\$\{ElseIf\} \$4 == "UseOrLose-exact-payload-v3"',
        nsis_script,
        re.S,
    )
    # v4 is classified separately from v3, and only the matching location is
    # accepted as evidence; a mismatched or unknown marker refuses.
    assert re.search(r'\$\{ElseIf\} \$4 == "\$\{OWNERSHIP\}"', nsis_script)
    # The product mutex is acquired before any state inspection.
    assert nsis_script.index("Call AcquireProductMutex") < nsis_script.index('StrCpy $R9 "Ownership"')
    # The stage is prepared and verified before the unregistered proof.
    assert nsis_script.index("Call PreparePayloadStage") < nsis_script.index("!insertmacro VerifyRecoveryTree")
    # The unregistered proof retains verified bytes and publishes only
    # missing files; a second full-tree proof runs after publication.
    assert nsis_script.index("!insertmacro PublishPayload") < nsis_script.index("!insertmacro ReleaseRecoveryHandles")
    # UninstallerSha256 is recorded before Ownership, and Ownership is the
    # final core registration write, before any shortcut publication.
    assert nsis_script.index("UninstallerSha256") < nsis_script.index(
        'WriteRegStr HKLM "${PRODUCT_REG_KEY}" "Ownership"'
    )
    assert nsis_script.index('WriteRegStr HKLM "${PRODUCT_REG_KEY}" "Ownership"') < nsis_script.index(
        "!insertmacro InstallShortcut"
    )
    # The v4 upgrade path pins a read handle across ExecWait and removes the
    # prior uninstaller through a re-verified DELETE handle; the in-place
    # child runs with /UPGRADE and skips self-removal.
    assert re.search(r"ExecWait .*/S /UPGRADE _\?=\$INSTDIR", nsis_script)
    assert re.search(r"SetFileInformationByHandle\(p R3, i 4, \*i 1, i 1\)", nsis_script)
    assert "/UPGRADE" in nsis_script
    # No extraction or uninstaller generation happens inside the live tree.
    assert nsis_script.count("WriteUninstaller") == 1
    assert 'WriteUninstaller "$0\\Uninstall.exe"' in nsis_script
    assert 'SetOutPath "$INSTDIR"' not in nsis_script
    assert "SetOverwrite" not in nsis_script and "CopyFiles" not in nsis_script
    # The Desktop preflight reads the optional shortcut section by its index
    # (1); this test guards that section order so the index stays valid.
    assert nsis_script.index('Section "Use or Lose application files" SEC_CORE') < nsis_script.index(
        'Section /o "Desktop shortcut" SEC_DESKTOP'
    )
    assert nsis_script.index("SectionGetFlags 1 $R7") < nsis_script.index("Call PreparePayloadStage")


def test_nsis_recovery_identity_helpers_are_shared_by_uninstaller(nsis_script):
    identity = (ROOT / "installer" / "windows" / "PayloadIdentity.nsh").read_text(encoding="utf-8")
    # Released Windows APIs only: no executable lookup in PATH.
    assert "nsExec" not in identity and "ExecWait" not in identity
    # Strict 64-bit REG_SZ reads distinguish absent from unreadable.
    assert "RegOpenKeyExW(i 0x80000002" in identity
    assert "KEY_WOW64" in identity or "0x0101" in identity
    assert re.search(r"\$\{If\} \$2 <> 1", identity)  # REG_SZ only
    # Verified opens never follow reparse points and share reads only.
    assert "0x02200000" in identity and "0x00200000" in identity
    # Files must be regular, singly linked, stream-clean disk objects.
    assert "GetFileType" in identity and "0x450" in identity
    assert "FindFirstStreamW" in identity and "FindNextStreamW" in identity
    # Hashing is streaming bcrypt SHA-256 with an exact byte count.
    assert 'bcrypt::BCryptOpenAlgorithmProvider(*i .r0, w "SHA256"' in identity
    assert "ReadFile(p R9, p r3, i 1048576" in identity
    # Owner/DACL checks trust only SYSTEM, Administrators, TrustedInstaller.
    for sid in ("S-1-5-18", "S-1-5-32-544", "S-1-5-80-956008885-3418522649-1831038044-1853292631-2271478464"):
        assert sid in identity
    assert "GetSecurityInfo" in identity and "GetExplicitEntriesFromAclW" in identity
    assert "0xD0156" in identity  # mapped file/directory write bits
    # Both scopes are instantiated.
    assert '!insertmacro ReadProductValue ""' in nsis_script
    assert '!insertmacro ReadProductValue "un."' in nsis_script
    assert '!insertmacro HashOpenFile "un."' in nsis_script


def test_nsis_owner_and_dacl_proof_is_enabled_and_uses_explicit_buffers():
    identity = (ROOT / "installer" / "windows" / "PayloadIdentity.nsh").read_text(encoding="utf-8")
    # The disabled-era comment is gone and both the installer and the
    # uninstaller scope call the proof.
    assert "deliberately not called" not in identity
    assert identity.count("Call ${PREFIX}CheckProtectedAcl") == 1
    script = (ROOT / "installer" / "windows" / "UseOrLose.nsi").read_text(encoding="utf-8")
    assert '!insertmacro CheckProtectedAcl ""' in script
    assert '!insertmacro CheckProtectedAcl "un."' in script
    # The ACL verdict maps onto the refusal-code series: 16 = owner/DACL
    # unacceptable, 18 = internal API failure (after 2/4/6/8/10/14).
    assert "StrCpy $R7 16" in identity
    assert "StrCpy $R7 18" in identity
    # Every ACL API call uses explicit buffers with plain pointer
    # parameters; the implicit *p/*i destination forms that mis-sized
    # buffers and corrupted the heap in the 1.3.1 disabled layer are gone.
    assert "GetSecurityInfo(p R8, i 1, i 7, p r0, p r1, p r2, p 0, p r3)" in identity
    assert "GetExplicitEntriesFromAclW(p r6, p r0, p r1)" in identity
    assert 'ConvertStringSidToSidW(w "${SIDSTR}", p R0)' in identity
    assert "System::Call '*$9(i .r1, i .r2, i .r3, p .r4, i .r5, i .r6, &v4, p .r7)'" in identity
    # GetExplicitEntriesFromAclW reports GRANT_ACCESS (1) for allow ACEs
    # and DENY_ACCESS (3) for deny ACEs; only those two modes can pass.
    assert "${If} $2 = 1" in identity
    assert "${ElseIf} $2 <> 3" in identity
    # The verdict is set at the loop-exit and refuse sites; the shared
    # cleanup never rewrites $R7 (the first re-enablement kept the
    # assume-unacceptable value 2 on a clean pass, issue #156).
    assert "StrCpy $R7 1\n      Goto ${PREFIX}check_acl_entries_done" in identity
    # The verified directory open must carry READ_CONTROL so the
    # owner/DACL proof can read security information through the handle.
    assert "CreateFileW(w R9, i 0x20000" in identity
    # Review nits (F1/F2): every GetSecurityInfo holder buffer is freed on
    # every path (the pair the entry loop would clobber is freed right
    # after its final read), and the object check documents its full
    # refusal-code series.
    assert "entry loop below reuses $2/$3 as member targets" in identity
    assert "16 owner/DACL unacceptable, 18 owner/DACL internal failure" in identity
    # The proof never clobbers the caller's R registers: no R-register
    # destination appears anywhere in its body ($R5/$R6 carry the staged
    # uninstaller size/digest through publication), and the body never
    # rewrites the verdict in its cleanup ladder.
    acl_body = identity.split("!macro CheckProtectedAcl ")[1].split("!macroend")[0]
    assert ".R" not in acl_body
    assert "${If} $R7 <> 2" not in acl_body


def test_nsis_unrecognized_choice_dialog_is_a_modal_section_dialog(nsis_script):
    # Issue #190: the choice is a modal nsDialogs dialog inside SEC_CORE
    # (sections run inside INSTFILES), not a new wizard page.
    assert '!include "nsDialogs.nsh"' in nsis_script
    assert "Function ShowUnrecognizedChoice" in nsis_script
    assert "nsDialogs::Create 1018" in nsis_script
    assert "nsDialogs::Show" in nsis_script
    assert "nsDialogs::CreateControl EDIT" in nsis_script
    # The list is a read-only multiline EDIT with a vertical scroll bar and
    # a raised text limit, and the caption rides the installer title.
    assert "ES_MULTILINE" in nsis_script and "ES_READONLY" in nsis_script
    assert "WS_VSCROLL" in nsis_script and "ES_AUTOVSCROLL" in nsis_script
    assert "${NSD_Edit_SetTextLimit} $R0 1048576" in nsis_script
    assert 'SetWindowTextW(p $HWNDPARENT, w "Files this installer did not create")' in nsis_script
    # The exact owner-reviewed copy: heading, data safety, note, buttons.
    assert (
        "There are files in the Use or Lose installation folder that this installer did not create"
        " and cannot verify. They are listed below. You can delete them, keep them, or cancel." in nsis_script
    )
    assert (
        "Your saved leave data is not affected. It is stored in a separate folder"
        " (%LOCALAPPDATA%\\use-or-lose), not in this installation folder." in nsis_script
    )
    assert (
        "The file Uninstall.exe cannot be kept — the installer must be able to trust it."
        ' Choose \\"Delete\\" or \\"Cancel\\".' in nsis_script
    )
    assert "Delete the listed files and continue" in nsis_script
    assert "Keep the listed files and continue" in nsis_script
    assert "Cancel install" in nsis_script
    # Keep is disabled whenever the collected set contains Uninstall.exe.
    assert "Call HasUninstallerIssue" in nsis_script
    assert "EnableWindow $R1 0" in nsis_script


def test_nsis_unrecognized_choice_dispatch_and_logging(nsis_script):
    identity = (ROOT / "installer" / "windows" / "PayloadIdentity.nsh").read_text(encoding="utf-8")
    # The three-way dispatch inside SEC_CORE, in the brief's order.
    assert nsis_script.index("Call ShowUnrecognizedChoice") < nsis_script.index("Call DeleteUnrecognizedFiles")
    assert nsis_script.index("Call DeleteUnrecognizedFiles") < nsis_script.index("Call ApplyKeepChoice")
    assert "!insertmacro CleanupStage $StagePath" in nsis_script
    # Silent runs never delete or keep: the dialog is skipped and the
    # existing instant refusal still fires (exit 2, /S assertions in
    # I140-smoke.ps1 stay valid).
    silent_block = nsis_script.split("${If} ${Silent}", 1)[1].split("${EndIf}", 1)[0]
    assert "!insertmacro Refuse" in silent_block
    # Every collected file is logged with path, size, and SHA-256, and the
    # choice itself is recorded.
    assert "unrecognized: $R9 (size $R7, sha256 $R8)" in identity
    assert "installer choice: delete" in nsis_script
    assert "installer choice: keep" in nsis_script
    assert "installer choice: cancel" in nsis_script
    # A kept matched-name file gets its own named log line.
    assert "kept: $R9 — the update's same-named file was not installed" in identity


def test_nsis_unrecognized_choice_delete_is_verified_handle_only(nsis_script):
    identity = (ROOT / "installer" / "windows" / "PayloadIdentity.nsh").read_text(encoding="utf-8")
    delete_body = identity.split("Function DeleteIssueFile", 1)[1].split("FunctionEnd", 1)[0]
    # The only delete path re-opens with GENERIC_READ|DELETE and re-proves
    # the recorded size and digest on the fresh handle (TOCTOU guard)
    # before marking FileDispositionInfo on that same handle.
    assert "StrCpy $R7 0x10000" in delete_body
    assert "Call OpenProtectedFile" in delete_body
    assert "Call HashOpenFile" in delete_body
    assert "SetFileInformationByHandle(p r0, i 4, *i 1, i 1)" in delete_body
    # Nothing is deleted by path, searched, or recursed.
    assert "DeleteFile" not in delete_body
    assert "FindFirstFile" not in delete_body
    # The collected list is the only source of names.
    assert "StrCpy $R0 $RecoveryIssueList" in nsis_script


def test_nsis_unrecognized_choice_preserves_legacy_security_refusals(nsis_script):
    identity = (ROOT / "installer" / "windows" / "PayloadIdentity.nsh").read_text(encoding="utf-8")
    # The security-class instant refusals are byte-for-byte the pre-#190
    # messages: parent open/enumeration failures, expected-directory
    # failures, unreadable expected files, and the row-mismatch message.
    for message in (
        "Setup cannot verify the files already in the installation folder. No files were changed.",
        "Setup cannot verify the files already in the installation folder (${DIRPATH}). No files were changed.",
        "Setup cannot verify the files already in the installation folder (unexpected entry '$R2' in ${PARENT}). No files were changed.",
        "Setup cannot verify the files already in the installation folder (hash $R8 size $R7 vs ${DIGEST}/${SIZE}). No files were changed.",
        "Setup cannot verify the files already in the installation folder (hash $R8 vs $R6, size $R7 vs $R5). No files were changed.",
    ):
        assert message in identity
    # Collect mode exists only where the brief allows it: the two content
    # classes. BeginRecoveryParent, RecoveryAdvance, and RecoveryDirRow
    # stay instant refusals with no collect branch.
    begin = identity.split("!macro BeginRecoveryParent ")[1].split("!macroend")[0]
    advance = identity.split("!macro RecoveryAdvance ")[1].split("!macroend")[0]
    dir_row = identity.split("!macro RecoveryDirRow ")[1].split("!macroend")[0]
    for body in (begin, advance, dir_row):
        assert "$RecoveryCollect" not in body and "AppendIssue" not in body
    file_row = identity.split("!macro RecoveryFileRow ")[1].split("!macroend")[0]
    unmatched = identity.split("!macro RecoveryUnmatchedCheck ")[1].split("!macroend")[0]
    for body in (file_row, unmatched):
        assert "${If} $RecoveryCollect = 1" in body and "Call AppendIssue" in body


def test_nsis_kept_sentinel_literal_appears_only_in_publish_macros():
    identity = (ROOT / "installer" / "windows" / "PayloadIdentity.nsh").read_text(encoding="utf-8")
    # Raw macro bodies: the 0xFFFFFFFF documentation literal must live
    # inside the two publish macros and nowhere else in the helper file.
    publish_row = identity.split("!macro PublishRow ", 1)[1].split("!macroend", 1)[0]
    publish_uninstaller = identity.split("!macro PublishUninstaller ", 1)[1].split("!macroend", 1)[0]
    assert "0xFFFFFFFF" in publish_row
    assert "0xFFFFFFFF" in publish_uninstaller
    assert identity.count("0xFFFFFFFF") == 2
    # Payload rows skip the sentinel; the uninstaller slot (which is never
    # kept) treats a sentinel as an internal-consistency refusal.
    assert "${If} $R4 P= -1" in publish_row
    uninstaller_sentinel = publish_uninstaller.split("${If} $R4 P= -1", 1)[1].split("${ElseIf}", 1)[0]
    assert "!insertmacro Refuse" in uninstaller_sentinel


def test_nsis_payload_emits_collect_tree_and_kept_sentinels(tmp_path):
    module = _load_packaging_module()
    bundle = _fake_bundle(module, tmp_path, "windows")
    include = tmp_path / "payload.nsh"
    module.write_nsis_payload(bundle, include)
    source = include.read_text(encoding="utf-8")
    # The collect pass reuses the same generated enumeration as the
    # recovery proof, with RecoveryCollect bracketing the single call.
    assert "!macro VerifyRecoveryCollectTree" in source
    assert source.index("!macro VerifyRecoveryTree") < source.index("!macro VerifyRecoveryCollectTree")
    collect = source.split("!macro VerifyRecoveryCollectTree", 1)[1].split("!macroend", 1)[0]
    assert "StrCpy $RecoveryCollect 1" in collect
    assert "Call VerifyRecoveryDirectory_0" in collect
    assert "StrCpy $RecoveryCollect 0" in collect
    # The keep choice sentinels exactly the payload rows and never the
    # uninstaller slot.
    assert "!macro KeepMatchingPayloadRows" in source
    keep = source.split("!macro KeepMatchingPayloadRows", 1)[1].split("!macroend", 1)[0]
    assert "Call IsKeptPath" in keep
    assert "Call KeptDetail" in keep
    file_count = int(re.search(r"!define PAYLOAD_FILE_COUNT (\d+)", source).group(1))
    uninstaller_slot = int(re.search(r"!define PAYLOAD_UNINSTALLER_SLOT (\d+)", source).group(1))
    assert keep.count("System::Call '*$1(i -1)'") == file_count
    assert f"IntOp $1 $9 + {uninstaller_slot}" not in keep
    # ReleaseRecoveryHandles never closes a sentinel slot.
    release = source.split("!macro ReleaseRecoveryHandles", 1)[1].split("!macroend", 1)[0]
    assert "${If} $R4 P= -1" in release
    # Every parent's unmatched check names both the display label and the
    # real installed path (the latter is what the collector opens).
    assert '!insertmacro RecoveryUnmatchedCheck "$INSTDIR" "$INSTDIR"' in source
    assert '!insertmacro RecoveryUnmatchedCheck "_internal" "$INSTDIR\\_internal"' in source


def test_nsis_fixture_pause_is_compile_time_only_and_version_gated(nsis_script):
    identity = (ROOT / "installer" / "windows" / "PayloadIdentity.nsh").read_text(encoding="utf-8")
    assert "!ifdef I140_TEST_PAUSE" in identity
    assert '!if "${VERSION}" != "9.140.0"' in identity
    assert '!error "I140_TEST_PAUSE is a test-fixture-only define' in identity
    assert "Local\\UseOrLose-I140-${POINT}-arm" in identity
    assert "WaitForSingleObject(p R0, i 3000)" in identity
    # The release workflow never compiles with the fixture define.
    workflow = (ROOT / ".github" / "workflows" / "distribution.yml").read_text()
    assert "I140_TEST_PAUSE" not in workflow
    # Fixture artifacts are not part of the release artifact upload.
    windows_job = workflow.split("  windows:\n")[1].split("\n  linux:\n")[0]
    assert "I140" not in windows_job


@pytest.mark.skipif(
    not shutil.which("makensis"),
    reason="NSIS is not installed; install released NSIS (Debian/Ubuntu 'nsis') for compile evidence",
)
def test_nsis_fixture_compiles_with_makensis(tmp_path):
    module = _load_packaging_module()
    bundle = _fake_bundle(module, tmp_path, "windows")
    (bundle / "_internal" / "nested").mkdir()
    (bundle / "_internal" / "nested" / "runtime file.dll").write_bytes(b"runtime")
    payload = tmp_path / "payload.nsh"
    module.write_nsis_payload(bundle, payload)
    output_dir = tmp_path / "out"
    output_dir.mkdir()
    script = ROOT / "installer" / "windows" / "UseOrLose.nsi"
    result = subprocess.run(
        [
            "makensis",
            "-WX",
            "-DSUITE=gui",
            "-DVERSION=9.140.0",
            "-DNUMERIC_VERSION=9.140.0.0",
            f"-DSOURCE_DIR={bundle}",
            f"-DOUTPUT_DIR={output_dir}",
            f"-DPAYLOAD_INCLUDE={payload}",
            str(script),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert (output_dir / "UseOrLose-Setup-9.140.0-Windows-x64.exe").is_file()
    # The fixture define is gated to the fixture version: 9.140.1 must fail.
    gated = subprocess.run(
        [
            "makensis",
            "-DI140_TEST_PAUSE",
            "-DSUITE=gui",
            "-DVERSION=9.140.1",
            "-DNUMERIC_VERSION=9.140.1.0",
            f"-DSOURCE_DIR={bundle}",
            f"-DOUTPUT_DIR={output_dir}",
            f"-DPAYLOAD_INCLUDE={payload}",
            str(script),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert gated.returncode != 0 and "I140_TEST_PAUSE" in gated.stdout + gated.stderr
    paused = subprocess.run(
        [
            "makensis",
            "-WX",
            "-DI140_TEST_PAUSE",
            "-DSUITE=gui",
            "-DVERSION=9.140.0",
            "-DNUMERIC_VERSION=9.140.0.0",
            f"-DSOURCE_DIR={bundle}",
            f"-DOUTPUT_DIR={output_dir}",
            f"-DPAYLOAD_INCLUDE={payload}",
            str(script),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert paused.returncode == 0, paused.stdout + paused.stderr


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
    # The MCP SDK is an optional extra (issue #225), never a base runtime
    # dependency, and the dev extra keeps pulling it for the MCP tests.
    assert "mcp" not in runtime_requirements
    assert project["optional-dependencies"]["mcp"] == ["mcp==2.3.0"]
    assert "use-or-lose[gui,test,build]" in development_requirements
    assert "use-or-lose[mcp]" in development_requirements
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
    checksum_download = bootstrap.index('download_checksum "$TEMP_DIR/$checksum_name"')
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
    assert (install_root / "current").is_symlink()
    assert (bin_dir / "use-or-lose").is_symlink()
    assert (bin_dir / "UseOrLoseCalendar").is_symlink()
    assert (install_root / "releases" / "1.2.1.1" / "use-or-lose").is_file()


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
    archive = artifacts / "UseOrLose-1.2.1.1-Linux-x86_64.tar.gz"
    checksum = archive.with_name(archive.name + ".sha256")
    checksum.write_text(f"{'0' * 64}  {archive.name}\n", encoding="utf-8")
    install_root = tmp_path / "must-not-exist"

    result = subprocess.run(
        [
            str(BOOTSTRAP),
            "--unattended",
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
    assert not install_root.exists()


CURL_SHIM = """#!/usr/bin/env bash
# Model curl for Use or Lose bootstrap tests: one modeled discovery redirect
# and exact local asset files. Never touches the network; non-HTTPS requests
# (the file:// override used by Distribution and the tests) are handed to the
# real curl unchanged.
log() { printf '%s\\n' "$*" >> "${CURL_SHIM_LOG:?}"; }
url=""
output=""
format=""
args=("$@")
for ((i = 0; i < $#; i++)); do
  case "${args[$i]}" in
    -o|--output) i=$((i + 1)); output="${args[$i]}" ;;
    -w) i=$((i + 1)); format="${args[$i]}" ;;
    -*) : ;;
    *) url="${args[$i]}" ;;
  esac
done
[[ -n "$url" ]] || { log "NO-URL"; exit 23; }
if [[ "$url" != "https://"* ]]; then
  exec "${CURL_SHIM_REAL:-/usr/bin/curl}" "$@"
fi
log "REQ $url"
if [[ -n "$format" ]]; then
  if [[ -n "${CURL_SHIM_FAIL:-}" ]]; then
    log "DISCOVERY-FAIL $url"
    exit "${CURL_SHIM_FAIL}"
  fi
  printf '%s' "${CURL_SHIM_RESPONSE:-302 https://github.com/joshua-guthrie/use-or-lose/releases/tag/v1.2.1.1}"
  exit 0
fi
version="${CURL_SHIM_VERSION:-1.2.1.1}"
base="https://github.com/joshua-guthrie/use-or-lose/releases/download/v${version}"
archive="UseOrLose-${version}-Linux-x86_64.tar.gz"
case "$url" in
  "$base/$archive") : ;;
  "$base/$archive.sha256") : ;;
  *)
    log "UNKNOWN-URL $url"
    exit 22
    ;;
esac
[[ -n "$output" ]] || { log "NO-OUTPUT $url"; exit 23; }
src="${CURL_SHIM_ASSETS:?}/${url##*/}"
[[ -f "$src" ]] || { log "MISSING-ASSET $url"; exit 22; }
cp "$src" "$output"
exit 0
"""


def _curl_shim_env(tmp_path, assets: Path, response=None, version="1.2.1.1", fail=None):
    shim_dir = tmp_path / "shim"
    shim_dir.mkdir(exist_ok=True)
    shim = shim_dir / "curl"
    shim.write_text(CURL_SHIM, encoding="utf-8")
    shim.chmod(0o755)
    log = tmp_path / "curl.log"
    env = {
        **os.environ,
        "PATH": f"{shim_dir}{os.pathsep}{os.environ['PATH']}",
        "CURL_SHIM_LOG": str(log),
        "CURL_SHIM_ASSETS": str(assets),
        "CURL_SHIM_VERSION": version,
        "CURL_SHIM_REAL": shutil.which("curl") or "/usr/bin/curl",
    }
    if response is not None:
        env["CURL_SHIM_RESPONSE"] = response
    if fail is not None:
        env["CURL_SHIM_FAIL"] = str(fail)
    return env, log


def _bootstrap_args(bootstrap: Path, install: Path, bin_dir: Path, extra=()):
    return [str(bootstrap), "--unattended", "--install-root", str(install), "--bin-dir", str(bin_dir), *extra]


@pytest.mark.skipif(os.name == "nt", reason="Linux bootstrap")
def test_linux_discovery_resolves_latest_once_and_pins_both_downloads(tmp_path: Path) -> None:
    package = _load_packaging_module()
    assets = tmp_path / "assets"
    assets.mkdir()
    older = _fake_bundle(package, tmp_path / "older", version="1.1.1")
    newer = _fake_bundle(package, tmp_path / "newer", version="1.2.1.1")
    package.create_linux_archive(older, assets, "1.1.1")
    archive, checksum = package.create_linux_archive(newer, assets, "1.2.1.1")
    env, log = _curl_shim_env(tmp_path, assets)
    install = tmp_path / "install"

    result = subprocess.run(
        _bootstrap_args(BOOTSTRAP, install, tmp_path / "bin"), capture_output=True, text=True, env=env
    )

    assert result.returncode == 0, result.stderr + result.stdout
    entries = log.read_text().splitlines()
    # Exactly one discovery, then only the resolved tag's two assets.
    assert entries.count("REQ https://github.com/joshua-guthrie/use-or-lose/releases/latest") == 1
    downloads = [
        line.split()[-1].rsplit("/", 1)[-1]
        for line in entries
        if line.startswith("REQ https://github.com/joshua-guthrie/use-or-lose/releases/download")
    ]
    assert downloads == ["UseOrLose-1.2.1.1-Linux-x86_64.tar.gz", "UseOrLose-1.2.1.1-Linux-x86_64.tar.gz.sha256"]
    assert (install / "current").is_symlink()
    assert (install / "current").resolve() == install / "releases" / "1.2.1.1"
    assert not (install / "releases" / "1.1.1").exists()
    cli = subprocess.run([str(install / "current" / "use-or-lose"), "--version"], capture_output=True, text=True)
    assert cli.stdout.strip() == "useorlose 1.2.1.1"
    # The served checksum is exactly the digest of this run's archive bytes.
    assert (
        checksum.read_text(encoding="utf-8") == f"{hashlib.sha256(archive.read_bytes()).hexdigest()}  {archive.name}\n"
    )


@pytest.mark.skipif(os.name == "nt", reason="Linux bootstrap")
def test_linux_explicit_version_skips_discovery_entirely(tmp_path: Path) -> None:
    package = _load_packaging_module()
    assets = tmp_path / "assets"
    assets.mkdir()
    version = "1.2.1.1.dev0+gabcdef01"
    bundle = _fake_bundle(package, tmp_path / "bundle", version=version)
    package.create_linux_archive(bundle, assets, version)
    env, log = _curl_shim_env(tmp_path, assets)
    install = tmp_path / "install"

    result = subprocess.run(
        _bootstrap_args(
            BOOTSTRAP, install, tmp_path / "bin", ["--version", f"v{version}", "--asset-base-url", assets.as_uri()]
        ),
        capture_output=True,
        text=True,
        env=env,
    )

    assert result.returncode == 0, result.stderr + result.stdout
    # The file:// override serves the assets; not one discovery request ran.
    assert not log.exists() or log.read_text() == ""
    assert (install / "current").resolve() == install / "releases" / version
    assert (install / "releases" / version / "VERSION").read_text() == f"{version}\n"


@pytest.mark.skipif(os.name == "nt", reason="Linux bootstrap")
@pytest.mark.parametrize(
    "response",
    [
        "200 https://github.com/joshua-guthrie/use-or-lose/releases/tag/v1.2.1.1",  # not a redirect
        "304 https://github.com/joshua-guthrie/use-or-lose/releases/tag/v1.2.1.1",  # unsupported status
        "302 https://evil.example.com/releases/tag/v1.2.1.1",  # foreign host
        "302 https://github.com/evil-repo/use-or-lose/releases/tag/v1.2.1.1",  # foreign repository
        "302 https://github.com/joshua-guthrie/use-or-lose/releases/tag/v1.2.1.1/extra",  # suffix
        "302 https://github.com/joshua-guthrie/use-or-lose/releases/tag/v1.2.1.1?q=1",  # query
        "302 https://github.com/joshua-guthrie/use-or-lose/releases/tag/v1.2.1.1#frag",  # fragment
        "302 https://github.com/joshua-guthrie/use-or-lose/releases/tag/vbeta",  # non-numeric tag
        "302 https://github.com/joshua-guthrie/use-or-lose/releases/tag/v",  # empty tag
        "302 https://github.com/joshua-guthrie/use-or-lose/releases/tag/v1.2.1.1 ",  # trailing space
        "302",  # blank redirect
        "200",  # blank non-redirect
    ],
)
def test_linux_discovery_refuses_invalid_redirects(tmp_path: Path, response: str) -> None:
    assets = tmp_path / "assets"
    assets.mkdir()
    env, _ = _curl_shim_env(tmp_path, assets, response=response)
    install = tmp_path / "install"

    result = subprocess.run(
        _bootstrap_args(BOOTSTRAP, install, tmp_path / "bin"), capture_output=True, text=True, env=env
    )

    assert result.returncode != 0, response
    assert (
        "Could not find the current stable Use or Lose release. Check your connection or use --version VERSION."
        in result.stderr
    )
    assert not (install / "current").exists()


@pytest.mark.skipif(os.name == "nt", reason="Linux bootstrap")
def test_linux_discovery_network_failure_exits_without_activating(tmp_path: Path) -> None:
    assets = tmp_path / "assets"
    assets.mkdir()
    env, _ = _curl_shim_env(tmp_path, assets, fail=28)  # modeled timeout
    install = tmp_path / "install"

    result = subprocess.run(
        _bootstrap_args(BOOTSTRAP, install, tmp_path / "bin"), capture_output=True, text=True, env=env
    )

    assert result.returncode != 0
    assert "Could not find the current stable Use or Lose release" in result.stderr
    assert not (install / "current").exists()


def _seed_current_install(install: Path) -> None:
    """A pre-existing activated release that failed attempts must preserve."""
    release = install / "releases" / "9.9.9"
    release.mkdir(parents=True)
    (release / "use-or-lose").write_text("existing", encoding="utf-8")
    (install / "current").symlink_to(release, target_is_directory=True)


@pytest.mark.skipif(os.name == "nt", reason="Linux bootstrap")
@pytest.mark.parametrize(
    "case", ["wrong-name", "two-rows", "short-digest", "wrong-digest", "version-mismatch", "missing-asset"]
)
def test_linux_asset_verification_failures_leave_current_unchanged(tmp_path: Path, case: str) -> None:
    package = _load_packaging_module()
    assets = tmp_path / "assets"
    assets.mkdir()
    newer = _fake_bundle(package, tmp_path / "newer", version="1.2.1.1")
    archive, _ = package.create_linux_archive(newer, assets, "1.2.1.1")
    checksum = assets / "UseOrLose-1.2.1.1-Linux-x86_64.tar.gz.sha256"
    if case == "wrong-name":
        checksum.write_text(f"{'0' * 64}  UseOrLose-OTHER-Linux-x86_64.tar.gz\n", encoding="utf-8")
    elif case == "two-rows":
        checksum.write_text(f"{'a' * 64}  {archive.name}\n{'b' * 64}  {archive.name}\n", encoding="utf-8")
    elif case == "short-digest":
        checksum.write_text(f"{'0' * 63}  {archive.name}\n", encoding="utf-8")
    elif case == "wrong-digest":
        checksum.write_text(f"{'0' * 64}  {archive.name}\n", encoding="utf-8")
    elif case == "version-mismatch":
        # The archive bytes identify 1.1.1 while the resolved release is
        # 1.2.1.1; its own checksum is correct, so only the VERSION gate can
        # catch it.
        older = _fake_bundle(package, tmp_path / "older", version="1.1.1")
        older_archive, _ = package.create_linux_archive(older, assets, "1.1.1")
        import os as _os

        _os.replace(older_archive, archive)
        checksum.write_text(f"{hashlib.sha256(archive.read_bytes()).hexdigest()}  {archive.name}\n", encoding="utf-8")
    elif case == "missing-asset":
        checksum.unlink()
        archive.unlink()
    env, _ = _curl_shim_env(tmp_path, assets)
    install = tmp_path / "install"
    bin_dir = tmp_path / "bin"
    _seed_current_install(install)

    result = subprocess.run(_bootstrap_args(BOOTSTRAP, install, bin_dir), capture_output=True, text=True, env=env)

    assert result.returncode != 0, case
    assert (install / "current").resolve() == install / "releases" / "9.9.9"
    assert not (install / "releases" / "1.2.1.1").exists()


@pytest.mark.skipif(os.name == "nt", reason="Linux bootstrap")
@pytest.mark.parametrize(
    "version,message",
    [
        ("", "non-empty value"),
        ("v", "non-empty value"),
        ("1.2;3", "Invalid --version"),
        ("1.2 3", "Invalid --version"),
        ("-1.2", "Invalid --version"),
    ],
)
def test_linux_explicit_version_validation_rejects_bad_values(tmp_path: Path, version: str, message: str) -> None:
    result = subprocess.run(
        [
            str(BOOTSTRAP),
            "--unattended",
            "--version",
            version,
            "--install-root",
            str(tmp_path / "install"),
            "--bin-dir",
            str(tmp_path / "bin"),
        ],
        capture_output=True,
        text=True,
    )
    assert result.returncode != 0
    assert message in result.stderr
    assert not (tmp_path / "install").exists()


def test_linux_bootstrap_copies_stay_byte_identical_and_describe_discovery() -> None:
    bootstrap = BOOTSTRAP.read_text(encoding="utf-8")
    compatibility = (ROOT / "installers" / "install.sh").read_text(encoding="utf-8")
    assert bootstrap == compatibility
    assert "CURRENT_RELEASE_VERSION" not in bootstrap
    assert "current stable Use or Lose release" in bootstrap
    assert "master build" not in bootstrap
    assert "resolve_latest_version() {" in bootstrap
    assert "--proto '=https'" in bootstrap
    assert "--connect-timeout 10 --max-time 30 --retry 3" in bootstrap
    assert "releases/latest" in bootstrap and "-L" not in bootstrap.split("releases/latest")[0].split("\n")[-1]
    assert bootstrap.count("https://github.com/${REPOSITORY}/releases/latest") == 1
    assert (
        "Could not find the current stable Use or Lose release. Check your connection or use --version VERSION."
        in bootstrap
    )
    assert "verify_checksum_row" in bootstrap
    assert "sha256sum --check --strict" in bootstrap
    assert "must contain exactly one row" in bootstrap
    assert "--proto-redir '=https'" in bootstrap
