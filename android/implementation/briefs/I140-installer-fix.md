# I140 · Recover interrupted Windows setup and select the current Linux release

## Assignment

**December 15, 2026 · R3 (installer security and release selection).** Design proposal for
[issue #140](https://github.com/joshua-guthrie/use-or-lose/issues/140); not an implementation
or release approval. Base: `6e5198fc4b68779135c85dcefcc5cf80da53943b` (`origin/master` at intake).
Use [repository rules](../../../AGENTS.md), [desktop architecture](../../../docs/ARCHITECTURE.md)
and the [review/handoff gates](../../specification/chapters/07-organization/07-03-design-and-implementation-handoffs.md)
at that revision. The current repository rule supersedes the older rolling-release text in the
Android workflow chapters. The owner approves the R3 scope and delegation; the design owner
retains control of ownership, compatibility, and release decisions. The DeepSeek coder
implements the approved brief, not a new recovery policy.

| Checkpoint | Read in order | Allowed production writes |
| --- | --- | --- |
| I140-L, independent | `.github/workflows/distribution.yml` jobs `linux` and `release`; `installer/linux/install.sh` and `installers/install.sh`; `tests/test_release_packaging.py`, `tests/test_linux_system_install_security.py` | Both bootstrap scripts, kept byte-identical. Neither is a binary artifact; the second is an existing tracked compatibility copy. |
| I140-W1, compiler and proof | `installer/package.py::validate_bundle`, `write_nsis_payload`, `sha256_file`; `installer/windows/UseOrLose.nsi` in full; `tests/test_release_packaging.py` | `installer/package.py`, `installer/windows/UseOrLose.nsi`, new `installer/windows/PayloadIdentity.nsh` for shared Windows API helpers. |
| I140-W2, publication and retry (depends on W1) | `SEC_CORE`, `SEC_DESKTOP`, `CheckLocation`, `CheckVacant`, `InstallShortcut`, `RemoveShortcut`, uninstall section; Distribution `windows` smoke; `.github/workflows/ci.yml` | Same as W1. W1 is a checkpoint, not a separately shippable installer. |

Tests: edit the two named Linux packaging test files; add
`tests/installer_windows/I140-fixture.py` and `tests/installer_windows/I140-smoke.ps1`;
extend `tests/test_release_packaging.py` for generator and compile coverage.
Do not touch `.github/`, READMEs, `installers/BUILD.txt`, root `passdown.md`, Gradle,
application data or application code. The source install helpers in `scripts/lib/common/` are
not the published installers and are out of scope. No custom install location, third-party
NSIS plug-in, new runtime dependency, release format, or binary checked into Git.

### Starting evidence

- `SEC_CORE` currently copies the payload and writes `Uninstall.exe` before writing the
  HKLM 64-bit Uninstall record. The quoted error proves neither that the folder is ours
  nor how it got there. An interrupted setup, lost/mismatched registry records, and a
  foreign directory can all produce it. It is not the distinct v1/v2 refusal.
- `write_nsis_payload` enumerates exact relative paths in both directions; it does not
  identify the bytes. `HashShortcut` verifies `.lnk` bytes only. The current native
  Distribution smoke covers fresh install, registered upgrade with an unrelated file,
  uninstall and subsequent foreign-file refusal, not unregistered recovery.
- Distribution ships `cp installer/linux/install.sh release/install.sh` unchanged;
  its only version pointer update is `installers/BUILD.txt`. Both tracked bootstrap copies
  hardcode `1.1.1`. Read-only checks at intake: GitHub's `/releases/latest` returned
  HTTP 302 to `/releases/tag/v1.2.1.1`; the Releases API confirmed a published non-draft,
  non-prerelease with the matching Linux archive and checksum. The committed pointer
  also says `1.2.1.1`. This is evidence, not a new version constant.
- Baseline from the repo root (Python 3.13.7, Linux, non-root):
  `QT_QPA_PLATFORM=offscreen python -m pytest -q -rs tests/test_release_packaging.py tests/test_windows_installer.py tests/test_linux_installer_privileges.py tests/test_linux_system_install_security.py`
  through the project venv: **46 passed, 1 skipped** (root-only ACL test).
  `bash -n` passed on both bootstraps; the two scripts were byte-identical.
  `makensis`, ShellCheck, and Wine were not installed on this host. No Windows runtime
  behavior or issue reporter's file inventory was measured in this design pass.

## Windows behavior and contracts

### W1 · Establish identity without adopting by name

1. Keep `$PROGRAMFILES64\UseOrLose`, reject `/D` elsewhere, and check ancestors before
   touching descendants. In `SEC_CORE`, read the 64-bit HKLM values `Ownership` and
   `InstallLocation` with separate error/type checks (`RegOpenKeyExW` with
   `KEY_QUERY_VALUE | KEY_WOW64_64KEY`, `RegQueryValueExW` with strict `REG_SZ`
   type, bounded length and termination; only `ERROR_FILE_NOT_FOUND` is absent).
   Keep the exact v1/v2 refusal. Keep the existing matching v3 compatibility branch
   for registered upgrades; do not treat v3 as evidence on a mismatched path. Add a
   `UseOrLose-exact-payload-v4` marker for the new completed installation. An explicitly
   unknown/mismatched marker, a conflicting location, unreadable records and unexpected
   types are refusals, not reasons to try unregistered recovery. Unregistered includes
   absent/empty marker and absent/empty or matching location, so a crash during new
   registration does not deadlock setup. Never run a destination executable in this branch.
2. `write_nsis_payload` continues to use one sorted enumeration for install, verification
   and removal. Add byte length and a streaming SHA-256 (`sha256_file`) for each regular
   file. Emit `VerifyRecoveryDirectory` dispatch data grouped by each literal parent
   (including the root), and drive `PublishPayload` and `RemovePayloadFiles` from those
   same rows. Preserve the generated `CheckPayloadDirectories`, `CheckPayloadSlots`,
   `InstallPayload` and `RemovePayloadDirectories` interfaces except that `InstallPayload`
   now takes a scratch root; `CheckPayloadSlots` is for vacant-only paths, not a bypass
   for recovery. Put no install manifest inside the destination as an authority. Reject
   case-insensitive collisions, Windows reserved DOS device names, reparse points,
   nonregular inputs and nonliteral names at generation; keep the `Uninstall.exe` reservation.
3. Add `VerifyRecoveryTree` in the NSIS script. A missing or empty root is a fresh install.
   Otherwise enumerate every entry of every existing directory, including hidden/system
   entries, with `FindFirstFileW`/`FindNextFileW` and the primary name (`cFileName`).
   Only `.` and `..` are skipped; distinguish an empty result/end-of-enumeration
   from other failures. Match literal components exactly as generated, not basename
   alone, prefix, a wildcard match, or an 8.3 alternate name. For each existing
   directory require an exact directory row (an expected empty directory is allowed);
   for each file require an exact file row, matching size and full SHA-256. Missing
   expected rows are fine. Refuse extras, wrong types, case/alias ambiguity, partial
   files, changed bytes, and unreadable objects. Only the root `Uninstall.exe` gets the
   special comparison in W2. Directory membership alone never authenticates a file.
4. In `PayloadIdentity.nsh` add `OpenVerifiedDirectory`, `OpenIdentityFile`,
   `HashOpenFile`, `CheckProtectedObject`, and the close/cleanup helpers, reusable
   with the `un.` scope. Use native released Windows APIs via `System::Call`, not an
   external executable in `PATH`. For existing directories open with `OPEN_EXISTING`,
   `BACKUP_SEMANTICS | OPEN_REPARSE_POINT`, and share read only; hold verified
   ancestors in ancestor-first order while using their paths. Inspect attributes by
   handle; reject reparse points and unexpected types. Files open `OPEN_EXISTING`,
   `OPEN_REPARSE_POINT`, `GENERIC_READ`, share read only (add `DELETE` only for
   handle-based removal). Require `FILE_TYPE_DISK`, regular/non-device/non-reparse
   attributes, one hard link, and only the unnamed data stream; check for named
   streams on directories too. Use `FindFirstStreamW`/`FindNextStreamW`; only a
   documented no-stream/end result is benign, unsupported or ambiguous checks fail
   closed. Hash to EOF in bounded chunks using `bcrypt` SHA-256, check every return,
   and check exact byte count, including the zero-byte case. Do not use the
   64 KiB limit of `HashShortcut` for payloads. Retain the verified existing
   file handles through commit on recovery, with bounded memory per handle and
   cleanup on all branches. Recheck identity and the whole inventory before committing.
5. Do not trust a Program Files path merely because of its spelling. Before adopting
   an existing object, verify its owner and DACL via `GetSecurityInfo` on its handle.
   Scope this check to Program Files, the target, its payload objects and the private
   staging tree. Trust only SYSTEM, built-in Administrators, or Windows TrustedInstaller
   for owner and ACL grants that let someone write, append, add children, change
   attributes/EA, delete, change permissions or take ownership. Map generic rights to
   file/directory rights; check applicable allow ACEs, including inherited materialized
   grants; ignore inherit-only grants on the current object and check the actual child
   ACL separately. Fail closed for NULL/unreadable DACLs or unsupported grant types.
   Do not reset permissions to make a check pass. Use the established non-reparse
   checks for Start Menu and Desktop; do not change shortcut ownership rules.
   If native QA finds a supported standard Windows ACL that the proof cannot express,
   stop for design review rather than accepting a user-writable install.

**Proof boundary.** This proves that a protected destination contains only recognized
content, not who put it there or when. A byte-identical copy at the exact expected
protected path is equivalent for payload identity. Reuse it in place, never replace it
during recovery. Do not infer ownership from timestamps, EXE metadata, a marker alone,
loose filename matches, a destination-provided manifest, or a partial byte prefix.
An older or different bundle is recoverable by this installer **only** if every surviving
member independently matches this installer's exact expectations. An old or modified
uninstaller normally will not. This design does not embed historical manifests and does
not promise automatic repair of the reporter's existing folder. If their bytes cannot be
proved, offer owner-assisted inspection and preservation of the old application folder
before a clean install; do not tell them to delete the folder, edit HKLM, or move their
leave data. The owner's support response should first ask which installer build was run.

### W2 · Publish only verified bytes and commit ownership last

1. `SEC_CORE` acquires a product-wide named Windows mutex before state inspection.
   Other v4 installers and normal v4 uninstallers fail without changes if it is held.
   The parent retains the lock across `ExecWait`; only its elevated in-place child
   (`/S /UPGRADE _?=$INSTDIR`, validate in-place execution and matching v4 registration)
   skips acquisition. An older tool cannot participate. The threat boundary is the
   protected machine install against non-admin interference and cooperative updated
   installer concurrency, not a hostile administrator or arbitrary simultaneous
   execution of obsolete installers. Atomic no-replace publication is required even
   with the mutex.
2. Add `PreparePayloadStage` and `PublishVerifiedFile`. Allocate a fresh random GUID
   sibling under the already-checked `$PROGRAMFILES64`, using `CreateDirectoryW` with
   an explicit protected security descriptor: owner built-in Administrators, SYSTEM
   and Administrators full control, Users read/execute only, inheritable to files and
   subfolders. Refuse an existing name; never reuse or recursively clean prior
   stages. Stage using `InstallPayload "$StageRoot"` and `WriteUninstaller
   "$StageRoot\Uninstall.exe"`; hash and verify stage bytes and sizes before publishing.
   Close the staging write and verification handles before renaming the files.
   Use the length/hash of this newly generated private uninstaller to verify any
   existing unregistered `Uninstall.exe`; never derive the expected hash from what is
   already installed. A different or truncated uninstaller is a refusal. Stage
   preparation can create private scratch files, but foreign/ambiguous preflight
   must not change the destination, machine product record, shortcuts or user data.
   Run location and selected Desktop checks, full tree proof, and all applicable
   vacant-slot checks before the first destination write. Validate this artifact's
   `WriteUninstaller` byte stability across separate process invocations in native QA.
3. For v4 fresh/recovery paths, create only expected missing directories,
   ancestor-first, with a checked protected parent, and verify and hold each as it is
   opened. Do not create directories by `SetOutPath` inside the live tree. Publish
   only missing verified staged files, `Uninstall.exe` last. Flush completed staged
   files, then use same-volume `MoveFileExW` with `MOVEFILE_WRITE_THROUGH` and **without**
   replace or copy-across-volume flags. Do not use direct NSIS `File`, a live
   `WriteUninstaller`, `CopyFiles`, `SetOverwrite try`, or `Delete` to clear a collision.
   When a late occupied slot causes a move to fail, do not claim or replace it.
   Classify that as an interrupted/failed publication; do not display “No files
   were changed” after publication has started. A killed process can leave scratch
   bytes, expected directories and whole published files, but cannot leave a
   half-written published file in the normal process-kill/IO-failure model.
   No promise of durability across disk corruption or power loss; retry verifies
   bytes again and refuses what it cannot prove.
4. After successful publication and verification, write and check the normal
   registration and reset shortcut claims as before, including
   `UninstallerSha256` from staging. Write and check the v4 `Ownership` value
   **last** among core registration writes, after `InstallLocation` and the digest.
   Do not put a completed marker before extraction to make a retry appear owned.
   Only after that commit run the existing `InstallShortcut` macros. Do not
   reclaim an unrecorded shortcut even if byte-identical. Keep staging cleanup
   restricted to this invocation's protected stage, known file slots and
   nonrecursive directory removal; restore the working directory to
   `$PROGRAMFILES64` before cleanup and before executing an old uninstaller.
   Abrupt kill can leave a stage beside the
   target; future setup ignores it. Report the staging path for owner support.
5. A registered matching v3 upgrade still calls its previous exact-list uninstaller
   as before; retain legacy refusal and all reparse and vacant-slot checks. For
   matching v4, verify the registered digest of `Uninstall.exe` against the opened
   file (including type, protection and links) and pin a read handle through
   `ExecWait`. The v4 in-place child leaves self-removal to the parent; the parent
   reopens with `DELETE`, re-verifies the recorded bytes and deletes via
   `SetFileInformationByHandle(FileDispositionInfo)` on that *same* handle.
   A normal v4 uninstall uses its running copy and the same checked handle
   removal for the installed uninstaller. The new `RemovePayloadFiles` invokes
   verified handle removal with the uninstaller's own embedded lengths/digests.
   A missing file is harmless; changed files and extras are left alone. A still-owned
   locked file is a retryable removal error, not a missing file. Preserve registry
   on a removal error where the uninstaller still exists. After removal of a prior
   install, run the normal `CheckPayloadSlots` and uninstaller vacancy checks before
   publication; never adopt a leftover collision on this upgrade path. Noncolliding
   unrelated entries continue to survive upgrade and uninstall. Neither the old
   upgrade nor the new upgrade promises all-or-nothing removal of the prior
   installation. A post-removal failure must say so, not claim zero changes.
   In `SEC_CORE` order these paths as: classify and preflight → prepare and
   verify stage → finish unregistered proof (including the staged uninstaller)
   **or** remove the registered previous install → applicable vacancy checks →
   publish and verify → register → shortcuts. Do not hold handles that block
   the previous uninstaller from removing its payload; recovery handles are
   for the unregistered path only.

## Linux behavior and contracts

**Decision: resolve GitHub's stable release once, then pin that tag for both downloads.**
Do not bump source on releases (source and publication can diverge and protected
`master` is not a release-job write target for scripts). Generating a version-pinned
`install.sh` asset in Distribution could make old release downloads reproducible but
would not fix the existing raw-master URL. The GitHub Releases API would also work,
but would add authenticated/rate-limit and JSON-parser considerations to a minimal
bootstrap. Use the repository's existing `/releases/latest` redirect instead.
`BUILD.txt` is a receipt advanced after publication, not the discovery authority.

- In both bootstraps remove `CURRENT_RELEASE_VERSION`; add `resolve_latest_version`
  called from `resolve_download` only when `--version` was not passed. Run
  `curl -q -fsS --proto '=https' --connect-timeout 10 --max-time 30 --retry 3 -o /dev/null -w '%{http_code} %{redirect_url}'`
  against `https://github.com/${REPOSITORY}/releases/latest`, **without** `-L`.
  Require an actual supported redirect status (`301`, `302`, `303`, `307`, `308`) and
  exactly `https://github.com/${REPOSITORY}/releases/tag/v` followed by a dotted
  numeric version (`^[0-9]+(\.[0-9]+)+$`, including four-part releases). Reject external
  repo/host, unexpected redirects, suffix/query/fragment, blank or unexpected tag,
  timeout and HTTP failure. No old pin, `master`, `BUILD.txt`, beta, or retry with
  another version as fallback. Log “Could not find the current stable Use or Lose
  release. Check your connection or use --version VERSION.” for discovery failures.
- In `parse_args` keep explicit `--version` with optional lower-case `v`; validate
  against the packaging `SAFE_VERSION` alphabet with the C locale, reject empty
  values, and never query latest on this path. Preserve explicit development builds
  (e.g. `.dev0+g…`) with `--asset-base-url`. That option changes the asset directory,
  not version selection: if no explicit version, still discover latest. The archive
  name and both download URLs use the same resolved `RELEASE_VERSION`:
  `https://github.com/${REPOSITORY}/releases/download/v${RELEASE_VERSION}/UseOrLose-${RELEASE_VERSION}-Linux-x86_64.tar.gz`
  and its `.sha256`. Official asset requests may follow HTTPS redirects to GitHub's
  CDN; constrain their protocols to HTTPS. Keep the existing explicit `file://`
  override used by Distribution and tests; do not take alternate hosts from
  discovery. Do not add credentials or source/execute a metadata response.
- In `download_and_verify`, require one 64-hex SHA-256 row naming the *selected*
  archive (accept standard text/binary markers) and check that archive with
  `sha256sum --check --strict` **before** extraction. A tar's `VERSION` must equal
  the resolved version on **both** selection paths; never adopt a different archive
  version just because no CLI pin was given. Leave the privilege, ACL, staged
  installation and atomic `current` logic alone. Replace “latest successful ...
  master build” in `usage` with “current stable Use or Lose release”.
- No workflow edit or URL change is needed. The raw URLs serve the fixed scripts
  after merge; existing release `install.sh` assets will remain unchanged and can
  still be run with `--version`. The next owner-only release will naturally include
  the fixed asset through the existing copy step. Do not replace old assets silently.
  The README's stale Windows example filename is a separate owner/editor follow-up.

## Verification

**Deterministic fixtures.** `_fake_bundle` in `tests/test_release_packaging.py` is
the source recipe. Expand the Windows recipe in `tests/installer_windows/I140-fixture.py`
to create `$scratch/bundle` with every `project_scripts()` command plus `.exe` (bytes
`not a real Windows executable`, SHA-256
`497514387d3d1edc331b5586002fe7c0d372882045a26362608b18bb2d87f13b`),
`_internal/runtime.dat` (bytes `embedded runtime`, SHA-256
`1ddcecd56f8c33aeda867d4bc32426b7a0008d4f994d56655bf5592c84a67a27`),
`_internal/nested/runtime file.dll` (bytes `runtime`, SHA-256
`d92c6a81b2ff50096bcda80885427d1f59a25b5f483f7055523504925d16ab23`),
and `empty.dat` (SHA-256 `e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855`).
No newlines. Also test a multi-read runtime file with bytes `b"A" * 131073` and assert
the generated size and SHA-256 against Python `hashlib` independently. Generate a scratch
`payload.nsh` with `python installer/package.py nsis-payload --bundle-dir "$scratch/bundle" --output "$scratch/payload.nsh"`.
Assert identical output on regeneration, exact membership for install/verify/remove,
correct literal escaping and digest, and fail-closed inputs (e.g. `CON.txt`, case-pair
on case-sensitive filesystems, reserved uninstaller, symlink). Replace shallow source
assertions tied to obsolete instructions in `test_release_packaging.py` with order
and scope assertions covering preflight, staged publication, checked registration
commit, and unchanged shortcut behavior; do not mark a regex pass as runtime proof.

On Linux, build two local fake archives with `create_linux_archive` for `1.1.1`
and `1.2.1.1` using `_fake_bundle`, with a fake CLI reporting the corresponding
version. Use a PATH-scoped curl shim in the POSIX subprocess tests: model
`302 https://github.com/joshua-guthrie/use-or-lose/releases/tag/v1.2.1.1` without a
trailing newline; double-check real requested names and serve exact local file
fixtures, no external network. Assert each companion digest is exactly the
`hashlib.sha256(archive.read_bytes())` of that run (gzip timestamps need not be fixed).
Other local-asset and root ACL tests use explicit `--version 1.2.1.1`, without discovery.

**Commands and gates, from the candidate root:**

- `bash -n installer/linux/install.sh && bash -n installers/install.sh`;
  `shellcheck installer/linux/install.sh installers/install.sh`;
  `cmp installer/linux/install.sh installers/install.sh`: exit 0, no output.
  Run the baseline pytest command above. All applicable tests pass; the root ACL test
  skips for non-root. In the isolated Linux ACL runner run
  `sudo env FEDLEAVE_TEST_UID="$(id -u)" FEDLEAVE_TEST_GID="$(id -g)" "$(command -v python)" -m pytest -q tests/test_linux_system_install_security.py`
  with the venv active, `acl` installed and a normal non-root invoking user: **1 passed**.
- Standard CI does not install NSIS or Wine in either test job; no normal push step
  builds/exercises the published EXE. Add a compiler smoke test using `shutil.which`
  with an explicit skip reason if absent. For the required compile evidence install
  released NSIS (Debian/Ubuntu `nsis` or Windows Chocolatey NSIS). With a populated
  fixture and `$scratch/out` made, from repo root run
  `makensis -WX -DVERSION=9.140.0 -DNUMERIC_VERSION=9.140.0.0 "-DSOURCE_DIR=$scratch/bundle" "-DOUTPUT_DIR=$scratch/out" "-DPAYLOAD_INCLUDE=$scratch/payload.nsh" installer/windows/UseOrLose.nsi`
  (Windows: `/WX` and `/D` instead). Expect exit 0 and
  `UseOrLose-Setup-9.140.0-Windows-x64.exe`. Run also on a genuine Windows bundle.
  A released Wine build plus a disposable prefix can offer a secondary `/S` smoke;
  it cannot prove NTFS security descriptors, streams, junctions, machine registry
  views, access sharing and native Windows publication semantics. No Wine installed
  here; do not report it as run.
- Native Windows gate: an elevated, disposable Windows VM or Windows runner reset to
  clean snapshots. Use the same commands as the Distribution Windows job for the
  real bundle, and run `pwsh -NoProfile -File tests/installer_windows/I140-smoke.ps1
  -ScratchMachine -Setup <absolute-fixture-exe> -BundleDir <absolute-fixture-bundle>
  -LegacySetup <absolute-base-v3-fixture-exe> -UpgradeSetup <absolute-changed-v4-fixture-exe>`
  there. Compile `LegacySetup` from the pinned base using its own generator and the
  same fixture bytes; for `UpgradeSetup` use `9.140.1`, remove `empty.dat` and change
  `_internal/runtime.dat` to bytes `runtime` (digest above). The harness requires
  explicit confirmation of a scratch machine, expects genuine
  `$env:ProgramFiles\UseOrLose`, uses `/S` and explicitly reads HKLM Registry64, and
  asserts exit code and inventories, not wizard timing. Use a **compile-time-only**
  `I140_TEST_PAUSE` define in the script for fixture-only named event pairs
  `Local\UseOrLose-I140-<point>-arm` / `Local\UseOrLose-I140-<point>-reached`.
  Points: `stage-write`, `subset-published`, `uninstaller-published`,
  `before-ownership`, and `before-slot-move`. The harness creates both events
  for one selected point; setup signals `reached` and waits while `arm` is set.
  Close/disarm the events after reproducing the fault and retry the **same EXE**;
  with no arm event it does not pause. For `stage-write`, write a test-only
  incomplete scratch member before pausing; a repeat without the arm event
  must follow the normal generated extraction path. Gate that define to
  `VERSION=9.140.0` (add `-DI140_TEST_PAUSE` or `/DI140_TEST_PAUSE` only
  when compiling that fixture);
  verify it is absent in the actual release build. Never create a runtime failpoint
  or alternate install location in the shipped setup. Run the existing Windows
  Distribution smoke on the normal build as well. An owner-only non-publishing
  Distribution dispatch (version empty, `make_release=false`) can give existing
  real-bundle smoke evidence; it **does not** run the new fixture harness. Either
  run that harness separately on native Windows or ask the owner to add a
  separate non-publishing test step after “Compile installer and checksum” in the
  `windows` job (compile the fixture, record its SHA-256, run the PS harness,
  and exclude fixture output from artifacts). No workflow change is required
  if separate native evidence is available. Without native evidence I140-W is **Blocked**.

### Acceptance cases

1. **W fresh:** missing and empty safe root, no registration. `/S` exits 0,
   full verified payload and uninstaller, v4/expected location and digest in
   Registry64, existing shortcut tests pass; uninstall exits 0 and preserves a
   `%LOCALAPPDATA%\use-or-lose` sentinel. Repeat on the real bundle with CLI version
   and MCP smoke as in Distribution. Alternate `/D` refuses with exit 2.
2. **W interrupted:** kill in staging mid-write, after publishing one complete
   root member and a nested member, after the uninstaller publish, and before
   the ownership write after `InstallLocation` was recorded. Restart the
   identical candidate each time: exit 0, unchanged file IDs/hashes for already
   published files, missing files filled, no partial members, no reliance on abandoned
   stage. For the post-uninstaller case assert a privately regenerated uninstaller
   matches the published file byte for byte. Remove the registration from a
   complete identical fixture install and verify the same non-destructive recovery.
3. **W foreign/unverifiable:** starting with a matching subset, test an unknown root
   file and nested file, unexpected empty directory, case/alias mismatch, one
   altered same-size file, truncated file/uninstaller, foreign executable in the
   uninstall slot, junction/reparse at root and nested entries, a hard link with
   an outside sibling, named stream, user-writable ACL, mismatched marker/location,
   v1/v2 markers and preflight access failure. Run each independently. Expect exit
   2, no execution from the destination, and unchanged before/after directory
   names, type/attributes, file sizes/hashes and file IDs, stream/link targets, product
   registry record, shortcuts, and out-of-tree and user-data sentinels. Preserve
   legacy-specific wording. General foreign refusal: “Setup cannot verify the files
   already in the installation folder. No files were changed.” Do not suggest deletion.
4. **W registered/busy:** upgrade a matching v3 and separately matching v4 (include
   changed or removed payload members in the new build); keep a noncolliding
   `_internal\ci-unrelated.txt` and preserve a replaced public `.lnk`. Check actual
   removal of obsolete verified members. Test v4 vended-file replacement before
   uninstall (preserved), modified v4 `Uninstall.exe` (refused, not executed),
   locked owned file (retryable failure), concurrent setup, and late collision at a
   vacant slot (no overwrite, no completed marker and no claim of zero prior
   changes). Re-run the published Distribution smoke without the fault-injection define.
5. **L latest:** clean scratch install and no `--version` with both archives on
   the shim. Exactly one discovery, only `v1.2.1.1` archive and checksum, CLI
   reports `useorlose 1.2.1.1`, `current` points into `releases/1.2.1.1`, and
   `releases/1.1.1` does not exist. Simulate publication changing after resolution;
   both downloads still address the original resolved tag. Repeat for both copies.
6. **L explicit/failure:** explicit `--version v1.1.1` and an explicit `.dev0+g…`
   build install from the local override with **zero** discovery requests. Invalid
   version, missing asset/checksum, non-redirect and foreign/bad redirect,
   network failure, checksum for the wrong filename, archive-byte mismatch
   and archive `VERSION` mismatch each exit nonzero without activating a release.
   A failed attempt leaves the existing `current` and command links unchanged.
   Re-run unrelated link/wrapper and system ACL regressions.

## Handoff, risk, and rollback

- Windows is intentionally conservative; hashing and full inventory add IO, and
  the same-volume stage needs room for the bundle. Log actionable storage/share
  failures; measure fresh and retry times for the actual package. A hard kill can
  leave a private scratch directory; never search for it and recursively delete it
  on a subsequent run. Test Windows defaults on the supported OS before widening
  the trust requirement. Unverified old leftovers are a support case, not silent repair.
- If W fails its gate, ship neither W1 nor W2, and keep the current guard. A prior
  installer must not be pointed at a new v4 folder or given a forged v3 marker.
  If rollback is ever needed after shipping, the owner can use the matching trusted
  v4 uninstaller, keep unrelated files untouched, and reassess the vacant
  destination before installing an earlier release. No automatic installer downgrade.
  Linux risk is a GitHub availability/redirect change or a newly published latest
  release without matching assets. Fail closed; `--version` with a known published
  tag remains the fallback. Roll back Linux discovery independently only on owner
  decision; do not silently go back to `1.1.1`.
- Owner decisions: approve the v4 ownership policy and the limited automatic
  recovery boundary, arrange native evidence, and decide whether reporter evidence
  justifies a separate historical-build recovery design. Any workflow addition
  above is owner-only. No workflow change for the Linux fix and no new release
  automation. Owner alone dispatches workflows that produce installer builds
  and approves publication.
- Worker records [QA](../../qa/reports/I140.md) and
  [implementation passdown](../passdowns/I140.md) with base and frozen candidate
  SHAs, test versions, commands, outcomes, raw evidence locations and installer
  SHA-256. Keep sensitive security evidence under `untracked/security/`; keep the
  tracked report synthetic and sanitized. The independent reviewer records stable
  `I140-W-*`/`I140-L-*` findings and Pass/Fail/Blocked for that candidate in
  [code review](../../reviews/code/I140.md), linked to QA. A source push/release,
  fixture compile, or a prior Distribution run is not a candidate-bound Pass.
