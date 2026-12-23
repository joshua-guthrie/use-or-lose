from __future__ import annotations

import importlib.util
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[1]
ENGINE_PATH = ROOT / "scripts" / "lib" / "common" / "installer_engine.py"
HELPER_PATH = ROOT / "scripts" / "lib" / "common" / "windows_installer_helper.py"


def _load_module(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def _engine(module, *, unattended: bool = False):
    engine = module.InstallerEngine.__new__(module.InstallerEngine)
    engine.repo_root = ROOT
    engine.options = SimpleNamespace(platform="windows", unattended=unattended)
    engine.log = lambda message: None
    return engine


def test_windows_install_prompts_and_preserves_dist_when_declined(tmp_path, monkeypatch):
    module = _load_module("windows_prompt_engine", ENGINE_PATH)
    engine = _engine(module)
    dist = tmp_path / "useorlose-Windows"
    dist.mkdir()
    called = False

    def unexpected(*args, **kwargs):
        nonlocal called
        called = True

    monkeypatch.setattr("builtins.input", lambda prompt: "no")
    monkeypatch.setattr(engine, "_run_windows_helper_elevated", unexpected)

    engine._install_from_dist(dist)

    assert called is False
    assert dist.is_dir()


def test_windows_install_requests_elevation_after_user_accepts(tmp_path, monkeypatch):
    module = _load_module("windows_elevation_engine", ENGINE_PATH)
    engine = _engine(module)
    dist = tmp_path / "useorlose-Windows"
    dist.mkdir()
    captured: dict[str, object] = {}

    monkeypatch.setattr("builtins.input", lambda prompt: "yes")
    monkeypatch.setattr(engine, "_windows_is_admin", lambda: False)
    monkeypatch.setattr(
        engine,
        "_run_windows_helper_elevated",
        lambda helper, args: captured.update(helper=helper, args=args),
    )

    engine._install_from_dist(dist)

    assert captured["helper"] == HELPER_PATH
    assert captured["args"] == ["install-system", str(dist)]


def test_windows_unattended_install_skips_prompt_when_already_elevated(tmp_path, monkeypatch):
    module = _load_module("windows_unattended_engine", ENGINE_PATH)
    engine = _engine(module, unattended=True)
    dist = tmp_path / "useorlose-Windows"
    dist.mkdir()
    captured: dict[str, object] = {}

    monkeypatch.setattr("builtins.input", lambda prompt: pytest.fail("unattended install prompted"))
    monkeypatch.setattr(engine, "_windows_is_admin", lambda: True)
    monkeypatch.setattr(
        engine,
        "_run_helper",
        lambda helper, args, description: captured.update(helper=helper, args=args, description=description),
    )

    engine._install_from_dist(dist)

    assert captured == {
        "helper": HELPER_PATH,
        "args": ["install-system", str(dist)],
        "description": "Windows system-wide install",
    }


def test_windows_helper_installs_bundle_and_creates_both_shortcuts(tmp_path, monkeypatch):
    module = _load_module("windows_install_helper", HELPER_PATH)
    source = tmp_path / "dist" / "useorlose-Windows"
    calendar = source / "UseOrLoseCalendar.exe"
    calendar.parent.mkdir(parents=True)
    calendar.write_bytes(b"calendar")
    (source / "useorlose.exe").write_bytes(b"backend")
    (source / "_internal").mkdir()
    target = tmp_path / "Program Files" / "use-or-lose"
    target.mkdir(parents=True)
    (target / "old.txt").write_text("old", encoding="utf-8")
    desktop = tmp_path / "Public" / "Desktop"
    start_menu = tmp_path / "ProgramData" / "Start Menu" / "Use or Lose"
    shortcuts: list[tuple[Path, Path, Path]] = []
    monkeypatch.setattr(
        module,
        "_create_shortcut",
        lambda shortcut, executable, working: shortcuts.append((shortcut, executable, working)),
    )

    module.install_system(source, target, desktop, start_menu)

    installed_calendar = target / "UseOrLoseCalendar.exe"
    assert installed_calendar.read_bytes() == b"calendar"
    assert (target / "useorlose.exe").read_bytes() == b"backend"
    assert not (target / "old.txt").exists()
    assert not target.with_name("useorlose.previous").exists()
    assert shortcuts == [
        (desktop / "Use or Lose Calendar.lnk", installed_calendar, installed_calendar.parent),
        (start_menu / "Use or Lose Calendar.lnk", installed_calendar, installed_calendar.parent),
    ]


def test_windows_helper_restores_previous_install_if_bundle_is_invalid(tmp_path):
    module = _load_module("windows_restore_helper", HELPER_PATH)
    source = tmp_path / "dist" / "useorlose-Windows"
    source.mkdir(parents=True)
    (source / "not-calendar.txt").write_text("invalid", encoding="utf-8")
    target = tmp_path / "Program Files" / "use-or-lose"
    target.mkdir(parents=True)
    (target / "old.txt").write_text("old", encoding="utf-8")

    with pytest.raises(FileNotFoundError, match="calendar executable"):
        module.install_system(source, target, tmp_path / "Desktop", tmp_path / "Start Menu")

    assert (target / "old.txt").read_text(encoding="utf-8") == "old"
    assert not target.with_name("useorlose.staging").exists()
    assert not target.with_name("useorlose.previous").exists()


def test_build_publish_succeeds_when_previous_windows_files_remain_locked(tmp_path, monkeypatch):
    module = _load_module("windows_publish_engine", ENGINE_PATH)
    engine = _engine(module)
    messages: list[str] = []
    engine.log = messages.append
    completed = tmp_path / "completed" / "useorlose-Windows"
    completed.mkdir(parents=True)
    (completed / "new.txt").write_text("new build", encoding="utf-8")
    published = tmp_path / "dist" / "useorlose-Windows"
    published.mkdir(parents=True)
    (published / "locked.pyd").write_text("old build", encoding="utf-8")

    def locked_cleanup(path):
        raise PermissionError(5, "Access is denied", str(path / "locked.pyd"))

    monkeypatch.setattr(engine, "_remove_tree_with_retries", locked_cleanup)

    engine._publish_build(completed, published)

    assert (published / "new.txt").read_text(encoding="utf-8") == "new build"
    assert not (published / "locked.pyd").exists()
    abandoned = list(published.parent.glob(".useorlose-Windows.previous-*"))
    assert len(abandoned) == 1
    assert (abandoned[0] / "locked.pyd").read_text(encoding="utf-8") == "old build"
    assert any("WARNING: Previous build remains" in message for message in messages)


# ---------------------------------------------------------------------------
# Issue #190 (Windows installer unrecognized-file choice dialog): host-
# provable structure of the NSIS dialog. Only what the script source can
# prove is asserted here; the delete/keep/cancel behavior itself is the
# deferred native gate on issue #156 and is NOT claimed by these tests.
# ---------------------------------------------------------------------------

INSTALLER_SCRIPT = ROOT / "installer" / "windows" / "UseOrLose.nsi"
IDENTITY_SCRIPT = ROOT / "installer" / "windows" / "PayloadIdentity.nsh"


def test_installer_choice_dialog_runs_only_on_the_unregistered_recovery_path():
    script = INSTALLER_SCRIPT.read_text(encoding="utf-8")
    # The dialog is called once, inside the SEC_CORE $8 = 0 (unregistered)
    # branch only; the registered v3/v4 upgrade paths never reach it.
    assert script.count("Call ShowUnrecognizedChoice") == 1
    branch = script.split("${If} $8 = 0", 1)[1].split("${ElseIf} $8 = 1", 1)[0]
    assert "Call ShowUnrecognizedChoice" in branch
    assert "${If} $RecoveryIssueCount <> 0" in branch
    # Silent runs refuse before the dialog (the existing /S behavior).
    assert branch.index("${If} ${Silent}") < branch.index("Call ShowUnrecognizedChoice")
    # Nothing is collected, kept, or deleted unless the pass found issues.
    assert branch.index("!insertmacro VerifyRecoveryCollectTree") < branch.index("${If} $RecoveryIssueCount <> 0")


def test_installer_choice_delete_keep_and_cancel_semantics_in_script_structure():
    script = INSTALLER_SCRIPT.read_text(encoding="utf-8")
    branch = script.split("${If} $8 = 0", 1)[1].split("${ElseIf} $8 = 1", 1)[0]
    delete_block = branch.split("${If} $RecoveryChoice = 1", 1)[1].split("${ElseIf} $RecoveryChoice = 2", 1)[0]
    keep_block = branch.split("${ElseIf} $RecoveryChoice = 2", 1)[1].split("${Else}", 1)[0]
    cancel_block = branch.split("${Else}", 1)[1].split("${EndIf}", 1)[0]
    # Delete: verified-handle deletes first, then publish into freed slots,
    # then the full recovery re-verification.
    assert delete_block.index("Call DeleteUnrecognizedFiles") < delete_block.index("!insertmacro PublishPayload")
    assert delete_block.index("!insertmacro PublishPayload") < delete_block.index("!insertmacro VerifyRecoveryTree")
    # Keep: sentinel the kept rows before publishing; publication skips
    # those rows and the re-check tolerates the exact kept records.
    assert keep_block.index("Call ApplyKeepChoice") < keep_block.index("!insertmacro PublishPayload")
    assert keep_block.index("!insertmacro PublishPayload") < keep_block.index("!insertmacro VerifyRecoveryTree")
    # Cancel: release handles, clean the private stage, exit 2, abort -
    # before any destination, registry, or shortcut write.
    assert cancel_block.index("!insertmacro ReleaseRecoveryHandles") < cancel_block.index("!insertmacro CleanupStage")
    assert "SetErrorLevel 2" in cancel_block and "Abort" in cancel_block
    # The stage path survives the collect pass and the dialog by living in
    # the named StagePath variable.
    assert "StrCpy $StagePath $0" in branch
    assert "!insertmacro CleanupStage $StagePath" in branch


def test_installer_choice_list_names_every_file_with_size_and_sha256():
    script = INSTALLER_SCRIPT.read_text(encoding="utf-8")
    identity = IDENTITY_SCRIPT.read_text(encoding="utf-8")
    # The dialog list line template: path, comma-formatted size, full digest.
    assert "Call FormatSize" in script
    assert 'StrCpy $R9 "$3 — $R9 bytes — SHA-256 $R8"' in script
    # The machine-parsed issue list and the log line carry the same trio.
    assert 'StrCpy $RecoveryIssueList "$RecoveryIssueList$R9|$R7|$R8"' in identity
    assert "unrecognized: $R9 (size $R7, sha256 $R8)" in identity
    # Keep is delete-or-cancel-only whenever Uninstall.exe is collected.
    assert "Function HasUninstallerIssue" in identity
    assert "$INSTDIR\\Uninstall.exe" in identity


def test_installer_choice_collects_only_plain_regular_files():
    identity = IDENTITY_SCRIPT.read_text(encoding="utf-8")
    unmatched = identity.split("!macro RecoveryUnmatchedCheck ", 1)[1].split("!macroend", 1)[0]
    # The attribute gate: directories, devices, and reparse points stay the
    # existing instant refusal; only a plain regular file is collected.
    assert "GetFileAttributesW" in unmatched
    assert "IntOp $R8 $R8 & 0x450" in unmatched
    assert unmatched.count("!insertmacro Refuse") >= 2
    # The proof still runs through OpenProtectedFile before any append.
    assert unmatched.index("Call CollectUnrecognized") > unmatched.index("IntOp $R8 $R8 & 0x450")
    # Collect mode tolerates only exact kept records on the verify pass.
    assert "Call IsKept" in unmatched
    assert "${If} $R3 <> 1" in unmatched
