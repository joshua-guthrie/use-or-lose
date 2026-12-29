# I228 — Exercise Windows installer recovery in ordinary CI

**Issue:** [#228](https://github.com/joshua-guthrie/use-or-lose/issues/228), M-10/PLAT-006. **Base:** `origin/release/1.4.1` at `930ebf973afa0cf5378c55ee73ed22863a920fb5` (#258 already merged). PR target: `release/1.4.1`. **Risk:** R3, planner-led; the worker may implement only the disposable test harness below. Native ACL-specific acceptance and owner verification stay parked under [#156](https://github.com/joshua-guthrie/use-or-lose/issues/156). Do not disable or change any check to make the test pass.

## Exact allowlist

| Owner | Files and symbols |
| --- | --- |
| Worker | Add `tests/installer_windows/I228-recovery.ps1` (compilation and native cases below), `tests/installer_windows/I228-recovery.preflight-tests.ps1` (isolated harness safety and failure-path tests), `android/qa/reports/I228.md`, `android/implementation/passdowns/I228.md`. |
| Coordinator | `.github/workflows/ci.yml`: add sibling job `windows-recovery` only; no changes to existing jobs, runtime selections, status names or events. |
| Independent reviewer | `android/reviews/code/I228.md`. |

Read-only dependencies: `tests/installer_windows/I140-fixture.py:check_fixture`, `installer/package.py` (`nsis-payload` and generated `PublishPayload` rows), `installer/windows/UseOrLose.nsi`, `installer/windows/PayloadIdentity.nsh:I140TestPause`. Do **not** run the old `I140-smoke.ps1` wholesale or edit it: it expects a legacy v3 binary, double-defines its inventory assertion, lists an `uninstaller-published` hook not emitted on this base, and can release before trying to kill. The new bounded harness uses the real installer code, current generator, and existing hooks only. Do not edit `installer/`, `installers/`, `scripts/`, Distribution, shipping binaries, or release inputs; never fetch or publish a released installer to run these tests.

## Harness and fixtures

New script parameters: `-ScratchMachine` (mandatory explicit confirmation), `-ScratchRoot` (new absolute child of `RUNNER_TEMP`, no reparse components), `-MakeNsis` (absolute released compiler path). Refuse before writes unless 64-bit elevated Windows, disposable-runner confirmation and a fresh scratch root. The real NSIS script only accepts its normal `%ProgramFiles%\UseOrLose` path. Verify that destination, 64-bit HKLM `SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\Use or Lose`, Common Programs `Use or Lose`, the product desktop shortcut, and `%LOCALAPPDATA%\use-or-lose` are absent and no `UseOrLose-stage*` exists before touching product paths. Otherwise fail with no cleanup. Use the hosted VM only, never an installed/user machine. Build under scratch and direct test process TEMP/TMP to scratch for refusal logs.

Run `python tests/installer_windows/I140-fixture.py --scratch <ScratchRoot>`; expected `I140 fixture OK`, a `bundle` and byte-identical `payload.nsh`/`payload-again.nsh`. Generator SHA-256 at base: `6a93e9ccb43196885a647eef49abfc1bb80c5402debe07750deebdce612ed554`. Its fixtures are not runnable app binaries:

| Relative path | Bytes | SHA-256 |
| --- | --- | --- |
| each `<pyproject command>.exe` | `not a real Windows executable` | `497514387d3d1edc331b5586002fe7c0d372882045a26362608b18bb2d87f13b` |
| `_internal/runtime.dat` | `embedded runtime` | `1ddcecd56f8c33aeda867d4bc32426b7a0008d4f994d56655bf5592c84a67a27` |
| `_internal/nested/runtime file.dll` | `runtime` | `d92c6a81b2ff50096bcda80885427d1f59a25b5f483f7055523504925d16ab23` |
| `_internal/empty.dat` | empty | `e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855` |
| `_internal/multi-read.dat` | 131073 ASCII `A` bytes | `027834c3408428d92caa105b4da46b5da61005c84c4e49528a396b6afb363503` |

From the repository root use `$MakeNsis` with `/WX /DI140_TEST_PAUSE /DVERSION=9.140.0 /DNUMERIC_VERSION=9.140.0.0 /DSOURCE_DIR=<ScratchRoot>\bundle /DOUTPUT_DIR=<ScratchRoot>\out /DPAYLOAD_INCLUDE=<ScratchRoot>\payload.nsh installer\windows\UseOrLose.nsi` (each argument separate, paths absolute, create `out` first). Require compiler exit 0 and `out\UseOrLose-Setup-9.140.0-Windows-x64.exe`. Record compiler version and executable digest; do not upload the file.

Use a bounded process wait per invocation (60 s; terminate an owned timed-out process and fail); for NSIS uninstall also wait up to 30 s for its child to finish removing the expected entries. For fault cases create both `Local\UseOrLose-I140-<point>-arm` and `-reached` events in that same session before `/S` launch; require the reached event and the expected on-disk phase. The pause is only 3000 ms: for kill cases terminate and verify exit **without signaling arm**, checking the exact pre-retry footprint (otherwise fail as a missed fault, never count as recovery). For mutation cases make the change and signal arm promptly, then assert exit 2 and the actual refusal reason. Close events and terminate any still-running owned process in `finally`. Use generated first `PublishRow` as the `before-slot-move` target (not an assumed EXE). Create only plain test files/directories, use literal paths and no traversals through reparse points. Capture inventories using relative names, file lengths and SHA-256 including hidden/empty files. Compare exact payload vs fixture and allow `Uninstall.exe` only as an explicit extra; check its digest against the registry on successful installs.

## Acceptance cases (native, not inferred from compilation)

| Case | Pass criterion |
| --- | --- |
| `stage-write` | Corrupt staged `_internal/runtime.dat` to ASCII `truncated` before verification; exit 2 on stage verification, no destination bytes or ownership record. Retry same setup unarmed: exact install and matching v4 record. |
| `subset-published` | Kill after the first exact payload row reached the destination, before any other file/ownership record. Unarmed retry exits 0, adds missing rows, retains prior row bytes and identity (compare NTFS `fsutil file queryfileid`), and records v4 ownership. |
| `before-ownership` | Kill with complete payload and matching `InstallLocation`/uninstaller digest but no ownership marker. Retry unarmed: exit 0, same payload bytes and file identities, valid `UseOrLose-exact-payload-v4` marker, version `9.140.0`. |
| `before-slot-move` | Place exact ASCII `late collision` in the first vacant destination slot. Setup exits 2, leaves its bytes intact and no ownership committed. After harness removes **only** its collision, retry succeeds. |
| Silent refusal and safe cleanup | Seed an unregistered destination with unknown regular file `foreign.txt` (`b"foreign"`) and verify `/S` exit 2 with exact inventory and no registration change. On a separate successful run, verify that ordinary stage cleanup removes only its own stage; an inert stage-prefixed sibling seeded by the harness remains unchanged. After a successful install, seed `_internal\ci-unrelated.txt` with `b"unrelated file"` and the synthetic user-data file with `b"must survive"`. Uninstall `/S`, verify owned files and registration gone, both sentinels still byte-identical; verify these assertions **before** teardown. |

Canonical sentinel hashes (SHA-256): `foreign` = `656771905e1ef731f65cd0a0d9fb061238380a1a012e6abdf846ecc7d2ea36fd`; `unrelated file` = `75743635296f79045e65cbf563f1584c135e0024db57305f290ba1bace118f2e`; `must survive` = `ec85499e87a7a5ef6fb65d96638c516d655ca90b3cdb779616fc0259e86389bb`. Terminate fixtures and tear down only exact paths created during the run. Identify a newly created stage by set difference before/after each start, not “latest” or wildcard deletion. A hard kill may leave that exact stage for explicit test cleanup; don't require a retry to delete it. Fail on ambiguous cleanup; the hosted VM is discarded. Do not exercise hostile owner/DACL, change ACL settings, or count these successful operations as verifying ACL policy. Legacy upgrade cases are not part of this lane.

## Coordinator gate and review

`.github/workflows/ci.yml`: `name: Windows installer recovery (fixture only)`, `runs-on: windows-latest` (GitHub-hosted), `timeout-minutes: 20`, `permissions: {contents: read}`. Checkout and setup-python refs match normal CI (if #231 has landed use its exact pins); Python `3.13` x64. Install released NSIS as Distribution does (`choco install nsis --no-progress -y`); check exit status, resolve `makensis.exe` in `${env:ProgramFiles(x86)}\NSIS` or with `Get-Command`, and record actual version. Run `pwsh -NoProfile -NonInteractive -File tests/installer_windows/I228-recovery.ps1 -ScratchMachine -ScratchRoot (Join-Path $env:RUNNER_TEMP "i228-$env:GITHUB_RUN_ID-$env:GITHUB_RUN_ATTEMPT") -MakeNsis $makensis` from the workspace. No artifact upload, release permissions, dispatch or production build. Existing host check before handoff: `QT_QPA_PLATFORM=offscreen /home/jlguthri/bin/fedleave/.venv/bin/python -m pytest -q tests/test_release_packaging.py -k 'nsis_fixture'` (install released NSIS on the verification host to count the compiler test; a skip is not compile evidence).

Planning baseline only: the I140 fixture generator returned `I140 fixture OK` on Linux. The compiler test skips without `makensis` on this host; the Windows job must supply real compile and recovery evidence.

**Closure:** Record candidate SHA, native CI run URL and runner image, fixture and compiler IDs, case-by-case exit codes and inventory receipts, host checks, unchanged shipping diff, and explicit #156 exclusion. All listed cases must pass natively; report a safe refusal as such only when it was the planned outcome. If the candidate fails to install on the normal runner (including an ACL refusal), or the timing/uncertain state prevents a proof, record the exact result and mark it blocked for planner/owner review; no skip-to-green. No additional owner decision to run the fixture lane; #156 and any release decision remain the owner's.

**Backward-compatibility risk:** Test-only use of the existing compile-time gated hook, fixture and code. No installer version, installed behavior, distribution path, or public binary changes. Native evidence remains pending.
