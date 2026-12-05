# Storage compatibility · implementation plan

**Owner-approved December 2, 2026 — implementation authorized per checkpoints.**
Planning base: `98010e61bb0e8392832f850b077e052b5b013ba2`, Android spec v1.4.
The [December 2 owner answers](final-candidate-dispositions.md#owner-decisions-answered-december-2-2026)
and [brief sign-offs](#owner-sign-offs-answered-december-2-2026) govern where
they supersede [DD-I04-01](../../specification/detailed-design/DD-I04-01-storage-compatibility.md)
and the older [I19 upgrade brief](I19-storage-upgrade-and-parity.md). The
[November 30 policy](../../../passdown.md#storage-compatibility-policy-november-30-2026)
requires new builds to read older data and current desktop GUI, CLI and Android to
interchange JSON in both directions. A path rename, an Android snapshot digest and
a portable schema version are three different things.

**SC1 scope update:** The [December 5 final owner decision](#owner-final-decision-december-5-2026)
supersedes the November 30 automatic first-run move and the automatic rollout
portions of A1/A2. Legacy desktop users move their own files. There is no
automatic migration feature to build or maintain. JSON compatibility and data
preservation requirements are unchanged.

Sol leads R3 (migration, canonical writes, restore, generation policy and release
verdicts). Coder may implement the bounded test harness, reports and UI wiring
identified below after Sol freezes their contracts and admits the work; changes
to R3 behavior stay with Sol. Each checkpoint ends with a runnable subset and a
handoff. No Android migration work for the FedLeave rename: no build was
distributed or installed with `com.westmouthbay.fedleave` or FedLeave storage
locations. Installed Android builds have used `noBackupFilesDir/useorlose/`
from the start. I04-FC02's old-package question is closed. Keep ordinary
same-package update, recovery and reinstall/portable-restore verification.

## SC0 · Freeze the contract and test baseline

**Owner: planner (R3).** The owner decisions are closed. Update
DD-I04-01, the I19 and I16–I17 follow-up briefs, and the applicable normative
desktop architecture, Android storage/compatibility and Restore screen chapters.
Mark the superseded startup, collision, restore and physical parity rules as such;
do not rewrite dated evidence. Confirm that I04 verified-generation recovery
(`c70c297`) and reviewed I17 restore (`a7020ce`, `4d1dbc9`, `66ab207`) are in the
implementation base. Run the existing history/restore/recovery and fixture suites
as a control. Do not reopen or redesign those flows to do this work.

**Technical freeze before behavior work.** Retain the SC1 marker/native proof
contract as historical design evidence, not implementation work. Pin the
shared codec interface and literal byte oracles (SC2); pin
the span-reader bounds, provenance/write-hash contract and verified completion
handoff, and review the acknowledgment-screen mockup (SC3). Pin the platform
runners and evidence inputs for SC4. These are planner-owned execution details,
not outstanding owner sign-offs. Escalate only if evidence requires a departure
from the approved behavior.

**Starter coder slice.** On the pinned base above, run the existing control
suites and prepare scratch-only hash/fixture harness plumbing in
`tests/test_android_historical_storage.py` and `StoreCoordinatorTest.kt` using
the manifest below. Compare the existing expected values and hashes; report
failures or missing environments, not revised expectations. No production
seams, fixture changes or new R3 behavior in this slice. Run the focused host
control from repo root and the JVM control from `android/` (JDK 21, Python 3.13
venv on `PATH`):

```sh
QT_QPA_PLATFORM=offscreen .venv/bin/python -m pytest -q tests/test_android_historical_storage.py tests/test_android_history_bridge.py tests/test_import_merge.py
```

```sh
./gradlew :app:testDebugUnitTest --tests '*StoreCoordinatorTest' --tests '*RestoreArchiveTest'
```

Planner freezes the remaining test interfaces and admits later slices. The
baseline control is not evidence that SC1–SC3 behavior has landed.

### Storage-generation policy and permanent regression gate

- **Portable format:** keep schema-v1 paths, types and leave-year identity; preserve
  stored dates, pay periods, IDs, balances, lot and parental provenance, rules,
  cache and compatible additive fields. Existing supported shapes (including bare
  leave-year JSON) are detected and validated by the shared reader/planner. Missing
  coverage stays unknown. Reads, recovery inspection, cancel and rejected writes
  never rewrite JSON. SC1 is a narrowly scoped directory operation, not schema
  migration. Only an expressly supported reviewed import/repair may normalize
  legacy audit data; preserve source/recovery bytes. A path or codec change alone
  does not bump the schema. Reject an unsupported future format before publication.
- **Private Android storage:** `storage/Store{Coordinator,Candidate,Validator,Digest,Io,Paths,Models}.kt`
  stays the single reviewed-generation boundary: strict UTF-8, canonical paths,
  expected-base compare and verified digest, atomic pointer publication, previous
  verified generation retained. Reads do not convert even an older phone-written
  snapshot. On incompatible or damaged data, preserve bytes and use the existing
  recovery state, not an empty replacement. Do not export pointers, digests as
  schema identifiers, UI state or journals in portable backups.
- **Future incompatible change:** require a Sol design and owner decision before a
  new schema is emitted. Document supported reader/writer versions, what an older
  reader can reject or still read, rollback/recovery and exact losslessness limits.
  Add an old-reader-compatible export if needed to keep the declared interchange
  contract, or seek explicit approval before changing that contract. Introduce
  readers and historical fixtures before enabling any new writer; convert a reviewed
  candidate with a verified original and atomic/recoverable commit, never in-place
  on open. Retain fixtures for every supported storage generation; add, never
  silently rebase the only copy of a historical input.

**Gate ownership and files:** planner owns the assertions and go/no-go; coder adds
bounded cases to `tests/test_android_historical_storage.py`, the Android `StoreCoordinatorTest.kt`
and packaged bridge/device suites. Reuse `android/qa/fixtures/compatibility.manifest.json`
and `build_calendar_fixture.py` from `5f6dba8`/`f116265`. The existing desktop CI
matrix already runs pytest; keep the history gate in normal pytest (no remote Git
or release download needed). Make the private-generation subset part of normal JVM
tests and the real bridge/open/edit checks mandatory in connected/release QA. Keep
any extra assets in test sources only (`android/app/build.gradle.kts` if needed).

| Gate case | Required regression |
| --- | --- |
| GEN-01 Original schema-v1 / pre-rename default | Pin the per-file hashes and tree digest. Read untouched on desktop and Android; at `2026-01-16` (`America/New_York`) Calendar 2026 remains 90 h annual / 20 h sick. Test the manual transfer into the new default in SC4, not just an explicit read of the old path. |
| GEN-02 Bare ledger and old audit rows | Keep the bare input hash, support Android first-use via SC3, and assert exact bytes with no normalization. For the separate legacy audit overlay, assert the documented normalization and surviving IDs on reviewed apply/repair, the original input hash, and idempotence; no read-time cleanup. |
| GEN-03 Linked successor/additive field | Manifest case affects 2026 and 2027; verify explicit ancestry, preserved IDs, cache, `Café` and `2.25` field after restore and after a supported edit. Hash untouched predecessor and cache. |
| GEN-04 Unsupported / damaged | Keep the pinned future archive case (`INVALID_LEDGER` today, empty writes). Include a future ledger version, pointer mismatch, missing/corrupt generation members, and failures on both sides of pointer publication. No replacement, input deletion or ordinary write in `Recoverable`; recover only a verified choice. |
| GEN-05 Backward and mutual reads | Read historical release inputs and existing Android sorted-write generations with current apps; no automatic rewrite. Run SC4 archive and loose-file interchange separately; check parsed accounting and raw bytes independently. |

Use the manifest's source commits, input hashes, clock, overlays and expected
results as the fixture contract, including Calendar digest
`03e9e1757f73015b356b900703a13a88390e854f274c7bce78bd2f9f00c7aea9` and linked
History digest `f888acc3aea0235570bc0a4c9729ed12ed537886ecfc82401b20d4ac2343959f`.
Any new case records source/build, recipe, hashes, applicable readers, expected
values and whether normalization is intended. Gate failures block integration;
do not change expectations just to turn parity green.

## SC1 · Desktop default-directory adoption (decision 1)

**Manual migration only for legacy FedLeave desktop users.** Follow the
[owner-approved procedure](#owner-final-decision-december-5-2026). The rest of
this SC1 section records the gated candidate and the superseded automatic
rollout contract, not work to implement or maintain. Keep the existing
preserve/warn and write-refusal safeguards and their regressions.

**SC1-GATE-09: deferred, not passed.** Automatic cutover stays disabled on
Linux and Windows. The gate is not a prerequisite for manual migration or its
SC4 rehearsal. Any reversal would require a new owner decision, Sol-led native
proof and independent review under
[DD-SC1](../../specification/detailed-design/DD-SC1-cutover-exclusion.md): a real
pre-move admission fence, both post-move checks, and retained intent and write
refusal on unresolved switches. Quiet lock checks do not exclude an archived writer.

### Entry points and directory rules

Historical automatic-adoption design; not the current release contract.

1. Keep `src/useorlose/config.py::get_default_data_dir` pure. Factor one platform
   parent resolver; form exactly the sibling pair `fedleave`, `use-or-lose`. An
   explicit `--data-dir` or GUI setting takes precedence over
   `USE_OR_LOSE_MCP_DATA_DIR`, then the platform default. An explicit override or
   trusted MCP child selects its own store and **bypasses** adoption, even if it
   names one of the default paths. `USE_OR_LOSE_MCP_DATA_DIR` currently selects a
   path (set by `mcp/policy.py`); there is no eager adoption behind it.
   Replace the stale comment in `config.py` and the no-migration startup comment
   in `cli_app.py`; do not activate from config loads or module import, and do not
   call `migrate_leave_year_files` to move a directory. A3 (scope only): macOS is
   out of scope for acceptance and installer gates. Derive the sibling pair
   from the path returned by the existing pre-rename non-Windows resolver
   branch; no `~/Library/Application Support` scan.
2. Put the CLI hook in `locking.py::LockedCommand.invoke` after effective CLI path
   arguments are parsed, **before** `import-data`'s early dispatch, creation
   preflight and any store lock/read. Verify recursive registration via
   `cli.py::coordinate_commands`. Every default-store use triggers, including
   reads, `export-data`, `--preview`, `import-data --dry-run` and recovery; afterward
   each leaf runs its existing read/write/recovery contract on the selected new
   root. For help/version/discovery and other metadata-only entry points, see A1.
3. Use one adoption service (new `src/useorlose/default_store.py`) from
   `src/useorlose_gui/app.py::main` and `src/useorlose_analytics/app.py::main` after
   settings/arguments resolve and before window startup loads or child requests.
   Wire `useorlose_gui/main_window.py` and `backend.py` to pass the already selected
   path to data subprocesses, without writing it back as a custom preference.
   Keep smoke and custom-store sessions out of adoption and hold no lock across
   a GUI event loop or subprocess. A failed move must reach the Qt user, not get
   swallowed as successful backend stderr.
4. Under a stable per-parent OS-backed adoption lock recheck both names and their
   identities without following symlinks/junctions. Acquire in order: parent,
   legacy `.fedleave.lock` (confirmed in `4ece606^`), current `.useorlose.lock`;
   never acquire the parent while holding a leaf lock. Explicit commands still
   take their normal per-store locks; verify they cannot race a root replacement
   (including explicit selection of legacy). Do not use the root-creating
   `datastore_lock` for presence tests or unlink a live lock file. Prove atomic
   no-clobber same-parent rename while exclusion holds. Test Windows sharing and
   rename with native processes, including a waiter that opened the old lock before
   the cutover; a wait on a moved lock file is not proof of safe exclusion. Do not
   close a lock and rename in an unprotected gap, use cross-volume copy/delete,
   or claim protection from an old writer that never honored a compatible lock.
   If exclusion or atomic rename cannot be proved, preserve and warn at runtime;
   lack of a proven-safe native rename blocks release (A2).
5. With no legacy root, return the new path without creating anything. With only
   a legacy directory, atomically move it intact, including config, ledgers,
   backups, cache, journals and unknown files. No normalization or merge. A new
   directory containing only empty known scaffolding is empty; any file outside
   recognized lock metadata, including a backup, journal or unknown payload, is
   material. For empty-new + material-old, clear only verified empty scaffolding
   under coordination (or move it aside for rollback), then adopt the old tree.
   For an ordinary two-store collision, keep the new store and remove the old
   root including its backups, with no merge or hidden retained copy. To separate
   the decision from recursive deletion, atomically detach the checked old root
   to a private same-parent cleanup name, then purge only that detached tree.
   Verify cleanup identity, report incomplete cleanup, never follow links, and
   never apply a cleanup retry to a recreated `fedleave`.
   If both are empty keep the new scaffold and remove the verified old scaffold.
6. On a failed/unsafe move, start on the **new** path and warn with both paths,
   preservation status and next steps (close other sessions and retry, or select
   the legacy path explicitly). Do not delete from legacy or read it as fallback.
   Use stderr without disturbing CLI `--json` stdout/exit semantics of the leaf;
   use a visible startup notice in both GUIs. Protect a failed source across runs:
   if a fallback session creates new data, a later run must not treat that legacy
   tree as a fresh collision to purge. Record a durable, identity-bound intent in
   the parent before an adoption attempt; a failure or unresolved intent protects
   that source across restart. Retry adoption automatically only while new is
   absent or empty. If protection cannot be recorded, allow reads on a safe new
   path but refuse the unprotected fallback write with a diagnostic. If the new
   path itself is unsafe, report the error rather than follow it or substitute the
   old path. Failed detach and ambiguous roots are preservation cases too (A2).

### SC1 runnable handoff · desktop candidate, release blocked

Historical handoff under A2's original release scope; see the
[final owner decision](#owner-final-decision-december-5-2026) for current scope.

`default_store.py` owns selection, the Linux namespace transaction and the
version-1 parent intent; `LockedCommand.invoke` calls it before preflight or
early import dispatch. Calendar and standalone Analytics select before their
first read and pass an explicit path to children without saving it as a custom
preference. Calendar keeps a failed default session's write restriction at its
backend boundary and passes it to candidate CLI children. Warnings go to stderr
or a visible Qt dialog. Metadata (including `types`), explicit and MCP selections,
and smoke startup do not run adoption. No codec, fixture or Android runtime change.

The Linux implementation takes an artifact-free parent directory `flock`, then
the stable `.use-or-lose-adoption.lock` for pending work, then any existing
`.fedleave.lock` and `.useorlose.lock` in that order. Candidate leaf operations
participate even with no leaf lock. No-follow directory FDs and `statx` bind
attempts to device, inode and birth time; mount IDs prevent cleanup traversal
across mount boundaries (including bind mounts). Durability order: unique
same-parent temp → write and file `fsync` → atomic marker publication → parent
`fsync` → `renameat2(RENAME_NOREPLACE)` → identity verification and parent
`fsync` → durable `switched`. Cleanup verifies the recorded private identity,
flushes emptied directories, commits `cleanup_ready`, removes the checked empty
entry and flushes the parent. Retirement follows namespace verification and is
itself parent-`fsync`ed. Conflicting identities and a recreated old name are
preserved and diagnosed, not swept later.

**Linux ADOPT-09 is positive for the native primitive, negative for archived
client exclusion.** On Linux 6.17.0-41-generic, ext4 (and regular-suite tmpfs),
two cooperating defaults made one cutover. Existing legacy and current leaf
holders and an explicit pre-lock selection were exercised. Separate processes
created empty destinations after the last check. The kernel returned `EEXIST`
for both adoption and detach instead of replacing them. With the archived
`07813ab58da586c12255c64c29bbcfba2ea1d29b` lock code (`4ece606^`), a process
paused before opening the lock aborted after the scratch rename, but a waiter
that had already opened `.fedleave.lock` resumed on its moved inode and
recreated `fedleave` via pathname I/O. Holding `flock` across rename did not
prevent it. Production therefore **does not move, detach, or purge** on Linux
yet: it records durable protection when possible, warns, and selects safe new.
Only scratch tests inject the cooperating-client proof prerequisite; there is
no product override. No deviation from the frozen preserve-on-unproven rule
is requested. Sol/owner must resolve archived-client exclusion before enabling
cutover.

**Windows CI/owner gate:** cutover and durable intent publication are disabled.
With legacy or pending work, safe new can serve reads but fallback writes are
refused. The coder should verify that gated behavior on native Windows. Closing
the gate still requires an R3-reviewed implementation and native proof of
no-follow identity, handle sharing/exclusion, atomic no-clobber and file/namespace
durability, including the archived waiter. Mocked or safety-only tests do not
enable it. Installed Linux and Windows upgrade verification remains in SC4.

Runnable commands from repo root (the second command assumes `.pytest_cache`
is on ext4 and the checkout contains the archived Git object):

```sh
QT_QPA_PLATFORM=offscreen make PYTHON=.venv/bin/python check
QT_QPA_PLATFORM=offscreen SC1_ARCHIVED_LOCK_PROOF=1 .venv/bin/python -m pytest -q \
  --basetemp=.pytest_cache/sc1-native-ext4 tests/test_default_store_adoption.py \
  tests/test_datastore_locking.py tests/test_mcp_execution.py::test_full_access_lock_contention_reports_cli_exit_75
```

For an ordered Linux syscall trace, run the adoption file with `-k adopt_09`
under `strace -f -e trace=flock,renameat2,fsync`. The archived flag only changes
the scratch harness: it loads the archived lock function directly from Git and
instruments portalocker's open for the barrier. It cannot enable product
cutover. The process assertions compare payload SHA-256 by relative path and
assert control files separately.

Linux handoff results: full `make check` **1188 passed / 5 skipped** (format,
lint and mypy green); the ext4 focused command **70 passed / 2 skipped** (the
two junction cases require Windows); traced ADOPT-09 **6 passed**. These are
runnable candidate results, not installed or release acceptance.

### Decision 1 test matrix

Historical automatic-adoption matrix. Keep path and gated-safety regressions;
the positive automatic-move cases are not release acceptance criteria.

Use temporary homes/overrides exclusively. Run the unit path table host-independently
with mocked platform, env and home; assert the exact pair and that resolution creates
nothing. Test the expected result on both leaves, not just the parent.

| Case | Setup | Selected parent (append `fedleave` / `use-or-lose`) |
| --- | --- | --- |
| PATH-01 | Linux with `XDG_DATA_HOME` and `HOME` | `XDG_DATA_HOME` |
| PATH-02 | Linux, unset/empty XDG, set `HOME` | `$HOME/.local/share` |
| PATH-03 | Linux, unset/empty XDG and HOME | `Path.home()/.local/share` |
| PATH-04 | Windows (`win32`), `LOCALAPPDATA` and XDG set | `%LOCALAPPDATA%` |
| PATH-05 | Windows, unset/empty `LOCALAPPDATA`, set XDG | `XDG_DATA_HOME` |
| PATH-06 | Windows, both unset/empty, conflicting `HOME` | `Path.home()/AppData/Local` |
| PATH-07 | Generic non-Windows resolver branch (mocked), XDG / HOME only / neither | Same three non-Windows branches as PATH-01–03; no OS-specific acceptance obligation. |
| PATH-08 | Precedence with CLI/GUI explicit and MCP overrides | Explicit > MCP > default. Explicit/MCP act only on the selected store; no adoption or inspection of its peer for adoption, even when the selected path is a default leaf. |

| Case / layer | Input and action | Required outcome |
| --- | --- | --- |
| ADOPT-01 unit | Neither root, or new-only (run empty and populated) | No creation, move, purge or warning; repeated resolution unchanged. |
| ADOPT-02 unit + CLI | Legacy only: pinned History tree plus backup, opaque file and journal for physical check; first `years --json` on a ready copy, `init --preview`/export and import dry-run on separate ready copies | Adoption occurs before first read; no other store write from reads/previews. New has intact copied-by-rename bytes and years; old name gone. With journal, move it intact and retain existing recovery-required behavior. |
| ADOPT-03 unit + CLI | Legacy only; first `add` against the historical year, then `import-data` apply on a separate copy | Command acts on new root and sees migrated records; only reviewed writes and normal lock/backup artifacts differ from adopted input. No legacy recreation. |
| ADOPT-04 unit + CLI/Qt | Both populated; distinct rows, years, config, cache and backups | New is authoritative and unchanged on read; old is removed, no union, no data copied from old. Assert cleanup and preserve unrelated siblings. |
| ADOPT-05 unit + CLI/Qt | Literal empty-new, then scaffold-only new; old populated; both-empty control | Populated old adopted exactly in the first two cases. Both empty: retain new and remove only the old scaffold. A material-only file in new is not empty. |
| ADOPT-06 unit + CLI/Qt | Inject rename denied, target-appeared, or I/O failure; repeat empty-new failure, failed detach and inability to durably record intent | Use safe new, old payload hashes unchanged, no copy/delete fallback. `--json` parses without warning text; actionable path/reason in stderr or visible Qt startup warning. Test later retry on empty new, protected legacy on populated fallback, and write refusal when protection cannot be recorded. |
| ADOPT-07 unit | Symbolic link/broken link, junction, regular-file root, unreadable root, identity change during recheck, ambiguous or unsafe collision | Do not follow, classify as empty, or destructively clean; preserve and diagnose. If cleanup after an authorized detach fails, only that detached tree is eligible for retry. |
| ADOPT-08 unit + process | Repeat after move and successful old-root removal; interrupt after detach and before purge | Idempotent path and byte hashes, no second adoption, no duplicate success notice. Scope resumed cleanup to the original detached tree, including test with an unrelated recreated old root. |
| ADOPT-09 native processes | Two simultaneous candidate defaults; hold legacy writer/read lock or destination writer; queued old writer and Windows open handles | At most one adoption; never move/delete under an active legacy/new writer or clobber a raced target, and no lock inversion. Unsafe/busy branches use the warning/preservation contract. Verify actual behavior on Windows and Linux, not just mocked `sys.platform`. |
| ADOPT-10 integration | Calendar and standalone Analytics ordinary launch, then restart; custom GUI, smoke, explicit CLI/MCP commands; discovery, `--help`, per-command `help`, `--version` and store-independent update controls | First ordinary default session adopts before first snapshot, displays correct data and no migration retry by each child. Overrides/probes leave default data untouched per A1. Test MCP subprocess cannot adopt even for read or mutation. |

Test files: extend `tests/test_config_default_data_dir.py`,
`tests/test_datastore_locking.py`, `tests/test_gui_backend.py`,
`tests/test_analytics_gui.py`, `tests/test_mcp_execution.py`; add
`tests/test_default_store_adoption.py` with subprocess and fault seams. Compare
SHA-256 by relative path for the full payload before/after, including noncanonical
files and exact line endings; assert lock/control files separately. Run real
installed Linux and Windows GUI upgrade tests with a disposable profile in SC4.

## SC2 · One physical ledger serializer (decision 3, Option A)

**Owner: planner (R3); coder may build parity test plumbing.** Extract a pure
text encoder in `src/useorlose/storage.py` (e.g. `dump_store_json`). Use it in
`atomic_write_json` (therefore `write_json` and the CLI create/import paths), and
from the bridge for newly produced ledger content. Preserve desktop insertion
order, two-space indentation, ASCII escapes, rejection of non-finite numbers,
UTF-8 bytes with one terminal LF. New encoded writes use LF on every platform
(A5); write bytes using the existing atomic primitive, without text-mode
newline translation. Old CRLF files remain untouched until normally edited,
when the changed file is rewritten with LF. No reformat sweep or schema bump.
`write_json` still performs parental validation/backups; do not call it in Android
with a temporary fake datastore. Keep validation/accounting at the existing
planners and bind candidate data to the same reviewed generation on apply.

- Replace **inner file** `json.dumps(..., sort_keys=True)` calls in
  `android/bridge/src/useorlose_editing.py` (Edit day, Add, Correct, Delete),
  `useorlose_creation.py` (Manual, Today, Carryover) and
  `useorlose_maintenance.py` (Force Balance, rates, openings, expiry extension,
  carryover acknowledgment/chain reconciliation, explicit repair, synthesized
  import/merge writes). Use the same encoder for newly generated config from
  blank setup/SC3 and maintenance, without converting imported/unchanged config
  or caches merely for style. Leave sorted bridge envelopes and
  `importing.canonical_json` semantic hashing alone. A copied snapshot and a
  byte-preserving Restore entry are not new encodings.
- Verified: `android/app/build.gradle.kts::prepareBridgePython` already includes
  `storage.py`, `storage_guard.py`, `parental.py`, `config_models.py`, `importing.py`
  and all three bridge adapters. Keeping the encoder in `storage.py` requires no
  new bundle dependency. Prove a clean APK uses the shared source; do not add Qt,
  Typer, Rich, pydantic, or a second encoder. Kotlin carries inner UTF-8 text
  unchanged to `StoreCandidate` and `StoreCoordinator`; do not pass ledgers through
  Kotlin `JSONObject.toString()`.
- Test `tests/test_storage_safety.py`, `tests/test_android_history_bridge.py`,
  new host bridge parity cases and Android `CreationBridgeTest.kt` plus
  `DayEditFlowTest.kt`, `HistoryFlowTest.kt`, `MaintenanceFlowTest.kt`,
  `PrivateStoreTest.kt` as applicable. Compare the CLI file on disk to bridge
  output and to the verified device snapshot for equivalent supported actions on
  **identical input bytes**. Match inputs, row order, ID/source/status, date, zone
  and timestamp; freeze clock where the operation uses it. For a phone-only route,
  compare the shared plan result via desktop atomic writer plus separate semantic
  expected values. Use independent literal codec cases (nested unsorted keys,
  accented/non-BMP text, fractional values, non-finite rejection, final LF) so one
  shared encoder bug cannot pass solely by agreement. Read an old CRLF ledger
  without rewriting it, then make a supported edit and verify LF in the changed
  output and intact hashes for unedited files.
- Retain parsed balance/field expectations and all unedited-file hash assertions.
  Replace only expectations for affected *new write outputs* that used sorted
  Android JSON or parsed equality as the write oracle. Derive their expected bytes
  from the CLI operation, not by sorting both outputs or regenerating historical
  inputs. A changed ledger changes its generation digest; old generation IDs and
  the published Calendar fixture digest do not change. Read/cancel/reject/no-op
  checks must not rewrite the old sorted data. Close codec acceptance with SC4.

### SC2 runnable handoff · December 2, 2026

The uncommitted candidate on `1df7d74` implements Option A. The pure
`storage.dump_store_json` uses insertion order at every depth, two-space
indentation, ASCII escapes, finite numbers, and one terminal LF. Desktop
`atomic_write_json` encodes UTF-8 and delegates to the existing atomic byte
writer, including for CLI create/import. `write_json` still validates parental
records and takes its normal backups. All three Python bridge adapters use the
same encoder for new ledgers and generated or edited settings. Blank setup
builds its settings with the bundled `Config` model in desktop field order.
The bridge still sorts response envelopes; semantic hashes, copied files and
Kotlin generation publication are unchanged. Restore's materialized ledger
writes use SC2; its pre-SC3 imported config/cache representation is unchanged.
Raw Restore passthrough, first-use Restore defaults and its review contract
remain SC3 work. No read-time normalization or format migration is performed.

The independent literal oracles passed both directly and against bytes on disk:

```python
# Nested insertion order and array order
b'{\n  "z": {\n    "b": 2,\n    "a": 1\n  },\n  "a": [\n    2,\n    1\n  ]\n}\n'
# Café 😀 (ASCII escapes including a lowercase surrogate pair)
b'{\n  "text": "Caf\\u00e9 \\ud83d\\ude00"\n}\n'
# Fractional values, float versus integer, and signed zero
b'{\n  "hours": [\n    2.25,\n    0.125,\n    1.0,\n    -0.0,\n    1\n  ]\n}\n'
# Minimal object, hex 7b 7d 0a
b"{}\n"
```

Nested NaN, +Infinity and −Infinity each raise `ValueError` with no bytes
produced, no new file, and no replacement or temp residue on disk. Host cases
compare CLI files with bridge writes for matched Manual/Carryover creation,
Edit day/Add/Correct/Delete, Force Balance, accrual and opening changes, expiry
extension, carryover acknowledgment, full-chain reconciliation and Restore
Merge. Today setup and rules editing use the equivalent desktop core/atomic
writer; repair uses `migrate_leave_year_files`. Time-dependent writes freeze
local time in New York. Separate assertions check balances, IDs, provenance,
and unedited hashes. Old CRLF and old sorted inputs remain untouched on read,
discarded/rejected review and tested semantic no-ops. The edited member gains
LF and changes its generation digest. No existing fixture or golden was
rebased: Calendar still hashes to
`03e9e1757f73015b356b900703a13a88390e854f274c7bce78bd2f9f00c7aea9`.

Verified on Linux:

- `QT_QPA_PLATFORM=offscreen make PYTHON=.venv/bin/python check`: format, lint
  and mypy green; **1,212 passed / 5 skipped** (35 focused SC2 tests passed).
- From `android/`, with JDK 21 and `.venv/bin` on `PATH`,
  `./gradlew clean :app:assembleDebug :app:testDebugUnitTest :app:lintDebug :app:assembleDebugAndroidTest`
  was green: **94 JVM passed / 0 skipped**; instrumentation APK built only.
- The clean `app/build/outputs/apk/debug/app-debug.apk` (SHA-256
  `3ba4c1cda516b2921e67d68a4058713942b66a7022d5fed28b9734a784a9d3c5`)
  was inspected directly. In `assets/chaquopy/app.imy`, Python 3.13 code
  objects for `useorlose/storage.pyc` and the three adapters equal `compile`
  of their checkout sources using the embedded filenames. All three adapters
  import `dump_store_json` from `useorlose.storage`; all three requirements
  archives are empty. `prepareBridgePython` needed no changes. Kotlin
  extracts each inner result with `getString`, passes it as a `String` to
  `StoreCandidate`, and writes `Charsets.UTF_8` bytes, without a re-dump.

**Waiting for the emulator:** no device or connected command was attempted.
Rerun `CreationBridgeTest`, `SetupFlowTest`, `CarryoverFlowTest`,
`DayEditFlowTest`, `HistoryFlowTest`, `HistoryEditableFlowTest`,
`MaintenanceFlowTest`, `HistoryOriginFlowTest`, `RepairFlowTest`,
`RestoreFlowTest`, and `PrivateStoreTest`. Recheck rule/expiry writes, the
read/cancel/reject/no-op controls, and recovery on the device. The new byte
assertions in `CreationBridgeTest` and `PrivateStoreTest` compare the verified
generation files with CLI-derived hashes (Manual config + ledger and `void`
against a CRLF scratch copy of Calendar 2026); the existing assertions that
parse JSON and the JVM fakes needed no updates. Native Windows LF validation,
installed interchange, and independent review remain pending; this is not
SC4 or release acceptance and does not change the SC1 cutover gate.

## SC3 · Reviewed first-use Restore without config (decision 2)

**Owner: planner (R3) for planner, write-set and lifecycle contract; coder may wire
the approved Kotlin presentation and test cases after admission.** Depends on I04,
I17 and SC2. Current `useorlose_maintenance.py::_restore_plan` invokes
`useorlose.importing.plan_import`, then blocks `MISSING_CONFIG` when both sources lack
it. I04 requires config and at least one ledger. Do not relax that validation.

1. Give `plan_import` an explicit opt-in first-use defaults input (CLI callers
   keep their existing behavior). Detect a supported bare ledger or schema-v1
   envelope with omitted/null config only on verified `Empty`. Stage a single
   `config.json` add and a distinct `defaults_staged` provenance flag **before**
   candidate validation, not an after-apply patch. Reuse Android blank-setup
   `useorlose_creation.py::default_config` with the blank proposal's 6.0/4.0 rates
   and the device zone (`SetupViewModel` uses `ZoneId.systemDefault().id`); snapshot
   that input at review and share the defaults source. Keep the exact `user`,
   `defaults`, `holidays` and `rules` shape of blank setup, not a new ledger, cache,
   date, tour history or inferred FMLA start. Config-bearing input and Ready stores
   retain their current merge/replace precedence. Malformed settings are errors,
   not absence. Review explicitly lists the generated file and what will default,
   distinguishing future preferences from the imported year facts.
2. Preserve representation as well as accounting. `RestoreArchive` already has
   strict UTF-8 text and a digest of the selected bytes; `_restore_plan` currently
   parses and re-dumps them. For a bare ledger that the planner leaves unchanged,
   publish the **entire** selected text verbatim. For an envelope, capture each
   accepted unchanged embedded object's exact JSON value span (opening `{` through
   closing `}`, not the envelope's separators or padding). Use a bounded,
   JSON-aware span reader next to the shared import shape detection, not regex or
   a second source of schema rules. Map only validated canonical paths, reject
   ambiguous duplicate keys for raw passthrough, and require both unchanged-source
   provenance and type-preserving comparison to the planned value before selecting
   raw bytes. Reviewed normalization or a real merge uses SC2 with a disclosed change;
   never silently re-emit a passthrough entry. Keep target bytes for no-ops and
   unrelated files. The archive itself is always read-only (A4 defines the raw
   boundary for envelopes and documented normalization).
3. Keep review, apply and publication identity checks. In `MaintenanceBridge.kt`
   type the config provenance and staged summary; bind the existing archive digest,
   mode, verified base, defaults provenance and exact sorted path-to-file-hash write
   set to the review. The current `canonical_json(plan.writes)` fingerprint alone
   cannot detect a formatting change. Regenerate on apply and require a new review
   for a changed base, defaults input or bytes; do not publish on stale or blocked
   plans. Base reopen and I04 publication must agree on the committed candidate.
4. **Warning lifecycle (A4):** only a verified successful apply that actually adds
   staged defaults shows a dedicated acknowledgment screen, once. Suggested copy:
    “This backup had no saved settings. Use or Lose is using defaults. Review
    them in Settings → Preferences.” The user taps **OK** to acknowledge and
   continue to the Calendar refreshed from the committed generation. Back does not
   dismiss the screen; Preferences is guidance, not an acknowledgment action.
   The app host's retained ViewModel holds only the active screen state in memory.
   Consume the active apply request's completion once; recomposition or rotation
   keeps the same already-shown screen, not a new event. **OK** immediately clears
   the state. No saved navigation/instance state, store, config, archive or queue
   for this acknowledgment; no lingering notice or replay on process restart or
   another restore. Keep ordinary success/no-change feedback for other restores.
   If apply reports failure after pointer replacement, only verified reopen of
   the exact expected candidate can complete that same live apply; do not replay
   apply or synthesize a warning at startup. Review still discloses defaults
   before confirmation.

**Files:** `src/useorlose/importing.py` (opt-in staging/shape boundary),
`android/bridge/src/useorlose_{maintenance,creation}.py`,
`core/MaintenanceBridge.kt`, `calendar/RestoreViewModel.kt`, `RestoreReviewScreen.kt`,
`RestoreArchive.kt` only if needed at the byte-input boundary,
`ui/UseOrLoseApp.kt` (completion, Calendar refresh, acknowledgment routing),
a dedicated acknowledgment composable, app string resources and the app-host
ViewModel state. Match the annotated screen mockup and verify **OK** focus and
legibility at large text. Preserve I04 storage wire format and sole coordinator;
only an independently reviewed R3 change may alter it. Extend host
`tests/test_import_merge.py` / historical tests and add
bridge-specific byte cases, JVM `CalendarViewModelTest.kt` / `RestoreArchiveTest.kt`
or a dedicated `RestoreViewModelTest.kt`, and connected `RestoreFlowTest.kt`.

### Decision 2 test matrix

| Case / layer | Setup and action | Required outcome |
| --- | --- | --- |
| REST-01 Python planner + bridge unit | Empty; bare ledger and no-config envelope (omitted and null); parameterize Merge and Replace | Preview ready with `defaults_staged`, exactly one config add, expected ledger/cache entries only, no disk effects. Full config dict and encoded bytes equal blank setup for a fixed zone (run New York and another device zone). Apply returns exactly the reviewed hash set. |
| REST-02 Python + bridge unit | Non-default stored schedule/rates/openings, recorded policy, Unicode/fractional additive fields, CRLF/noncanonical formatting and escape spellings; envelope with cache, and bare ledger with outer whitespace | Hash raw entry spans or entire bare input against output; preserve IDs, dates, rates, balances and recorded policy. No synthesized history; incomplete prior FMLA coverage reports unknown/null capacity. Legacy audit case discloses only documented normalization and keeps original archive hash. Test span decoding with braces in strings and duplicate-key refusal. |
| REST-03 Python + bridge unit | Config-bearing restore on Empty and Ready (Merge/Replace); no-config on Ready; repeat a same-backup Merge | No default staging/flag or defaults warning. Preserve supplied config when added, current config when kept, and unspecified paths. Idempotent merge causes no generation change. Default CLI planner call unchanged. |
| REST-04 Python + JVM | Invalid UTF-8, oversize, malformed/unsupported archive or config, no ledger, conflicting Merge; cancel picker/review | No settings or ledger writes, no defaults warning/completion, original archive and pointer/file hashes preserved. Recovery state blocks ordinary restore. |
| REST-05 JVM | Review; mode, archive, generated default inputs or base change; formatting-only write-set change; stale publish | Invalidate the review and require fresh confirmation; zero commits/notice from superseded review. Preview flag alone never shows post-apply warning. |
| REST-06 JVM state machine | Verified defaults apply; duplicate completion/recomposition/rotation; Back and OK; new host instance; ordinary/identical restore | Idle → acknowledgment screen once for the verified request. Back stays on that screen; OK clears it and reveals refreshed Calendar. The same completion cannot reopen it; a new host after process death starts idle even if no OK was tapped. Later restores do not replay it; config-bearing and no-op completions never raise it. |
| REST-07 JVM/store faults | Inject rejection, interruption before pointer switch and after switch on separate stores | Before: no acknowledgment, original active bytes. After: only verified reopen of the exact expected commit can show the screen once for the same live apply. Recovery stays recovery; reopening after process death never shows it. No partial config or apply replay. |
| REST-08 Device acceptance | Real picker from Welcome (bare `.json` and envelope on separate fresh stores), cancel, then review/apply; tap OK; restart without OK on a separate fresh run; config-bearing control | Review discloses defaults; cancel leaves Welcome with no active generation. Verified apply shows the dedicated screen readable with TalkBack/large text; OK opens refreshed Calendar on restored dates/balances without a Preferences visit. No replay on restart or another restore; no screen for the config-bearing control. Compare ledger/cache and source hashes, check unknown FMLA and unchanged hashes on restart. Retest `T-DATA-RESTORE-01/02`. |

### SC3 runnable handoff · December 2, 2026

**Scope/status:** planner candidate on `f2825ab`; no Kotlin, Gradle, fixture or
I04 format changes. `importing.plan_import` stages opt-in defaults before
validating the combined candidate, and the maintenance adapter reuses blank
setup's `default_config(6.0, 4.0, deviceZoneId)`. The shared reader retains the
entire unchanged bare ledger or the exact unchanged envelope value spans.
Only defaults, reviewed legacy audit normalization and real merges use SC2;
unchanged target members and unrelated paths are omitted. CLI callers still
plan parsed JSON with existing semantics. This candidate is not end-to-end
acceptance; the Android client has not opted in or wired completion yet.

#### Frozen Python bridge and Kotlin types

```python
def plan_import(
    current: dict[str, dict],
    archive: object,
    mode: str,
    *,
    current_identity: str,
    archive_identity: str,
    restore_representation: bool = False,
    first_use_defaults: dict | None = None,
) -> ImportPlan: ...


def _restore_plan(body: dict, apply: bool) -> tuple[dict[str, str], dict]: ...
```

`maintain` takes `schema_version: 1`, `operation: "restore_preview" |
"restore_apply"`, `files: {path: inner UTF-8 text}`, `archive: String`,
`mode: "merge" | "replace"`, `current_identity: String`,
`archive_identity: String`, `default_zone_id: String | null`. Mode defaults to
`merge`; omitted zone is null. `"empty"` requires an empty file map and means
`expectedBase = null`; Ready requires the verified generation ID and its exact
file map, with no zone input. The bridge independently hashes the base map and
archive. Kotlin obtains **Empty or Ready from I04**, never by inference from
an empty map or missing config; do not call Restore on Recoverable.

On `ok: true`, `result.files` is `{}` on preview or blocked, otherwise the
effective path → exact inner text map on apply (possibly empty). `result.preview`
contains the existing summary fields plus the fields below. `archive_kind`
is `archive` or `single leave-year backup`; `preview_fingerprint` equals `token`
in this wire response only. Request/base errors use the existing `ok: false`
error envelope. A blocked plan has empty hashes/origins and no staged summary
or defaults hash. A ready plan has matching hash/origin key sets.

```kotlin
// MaintenanceRead (existing methods with explicit nullable last parameter)
suspend fun restorePreview(snapshot: StorageSnapshot?, archiveText: String, mode: String,
    archiveIdentity: String, defaultZoneId: String?): RestoreSummary
suspend fun restoreApply(snapshot: StorageSnapshot?, archiveText: String, mode: String,
    archiveIdentity: String, defaultZoneId: String?): RestoreSummary

enum class RestoreConfigProvenance(val wire: String) {
    KEPT("kept"), ARCHIVE("archive"), DEFAULTS_STAGED("defaults_staged"),
}
enum class RestoreWriteOrigin(val wire: String) {
    ARCHIVE_VERBATIM("archive_verbatim"), ARCHIVE_NORMALIZED("archive_normalized"),
    MERGED("merged"), DEFAULTS_STAGED("defaults_staged"),
}
data class RestoreStagedDefaults(val annualAccrualHours: Double, val sickAccrualHours: Double, val zoneId: String)
data class RestoreSummary(
    val status: String, val mode: String, val token: String, val writesFingerprint: String,
    val affectedYears: List<Int>, val changes: List<RestoreChange>, val warnings: List<String>,
    val conflicts: List<RestoreConflict>, val files: Map<String, String>,
    val archiveIdentity: String, val currentIdentity: String, val defaultZoneId: String?,
    val defaultsSha256: String?, val configProvenance: RestoreConfigProvenance?,
    val defaultsStaged: Boolean, val stagedDefaults: RestoreStagedDefaults?,
    val writeHashes: Map<String, String>, val writeOrigins: Map<String, RestoreWriteOrigin>,
) { val blocked: Boolean get() = status == "blocked" }
```

Use the snake_case equivalents in `preview` (`staged_defaults` members:
`annual_accrual_hours`, `sick_accrual_hours`, `zone_id`). Hash UTF-8 file text
with lowercase SHA-256. `writes_fingerprint` is SHA-256 of the UTF-8 manifest
`path + NUL + lowercaseFileSha256 + LF`, sorted by ascending path. `token` is
SHA-256 of `canonical_json(["restore-v1", mode, current_identity,
archive_identity, default_zone_id, defaults_sha256, config_provenance,
sorted_write_hash_pairs, sorted_write_origin_pairs])`, with JSON nulls for
unset inputs and `[path, value]` pairs in path order. Warnings for
`ARCHIVE_NORMALIZED` and `MERGED` include `file` and a path-specific `message`;
normalization is disclosed even for a changed member whose origin is `merged`.

#### Frozen verified completion and bounded Kotlin wiring

```kotlin
data class RestoreCompletion(
    val requestId: Int, val snapshot: StorageSnapshot, val changedFiles: Int, val defaultsAdded: Boolean,
)
// RestoreViewModel; take-and-clear on the main thread.
fun consumeCompletion(requestId: Int): RestoreCompletion?

// StoreCoordinator; a verification-only seam, under its existing mutex.
suspend fun verifyPublishedRestore(expectedGenerationId: String, fingerprint: String,
    retryPointerDirectorySync: Boolean): OpenResult?
```

1. **`core/MaintenanceBridge.kt`**: implement exactly the typed contract above,
   preserving inner text. Decode required fields strictly; reject unknown enum
   values or inconsistent/null/missing ready metadata instead of defaulting
   them. A staged summary, hash and flag are present together only for
   `defaults_staged`, from an Empty base, with a `config.json` add, mapping and
   matching file hash. Keep `RestoreArchive.kt` unchanged: it already limits
   and strictly decodes the picker bytes and computes their SHA-256.
2. **`calendar/RestoreViewModel.kt`**: preserve an immutable review with the live
   archive digest, confirmed mode, verified base, all typed defaults inputs and
   provenance, token, fingerprint and maps. For Empty sample
   `ZoneId.systemDefault().id` at review and again at apply, not just from the
   cached review; use null on Ready. Reopen the verified base and regenerate
   `restoreApply`; independently hash every returned file and check the exact
   reviewed keys, digests and origins, and check active request/mode/archive,
   zone, base and review identity before `publish`. On any mismatch or
   `StaleBase`, discard returned files and get a fresh preview that requires
   confirmation. Blocked plans, stale requests, Cancel and recovery do not
   publish. No-op Ready completes with zero changed files from the exact
   reopened base and no publication or defaults acknowledgment.
3. **`storage/StoreCoordinator.kt`**: only the seam above and reading the
   *existing* pointer's `fingerprint`. Use `openLocked` and check pointer ID
   and fingerprint under `withStore`; return exact `Ready` on a match, pass
   through `Recoverable`, otherwise return null. If
   `retryPointerDirectorySync` is true, retry only `io.syncDirectory(root)`
   after the match and return null if it throws `IOException`. No pointer
   rewrite, cleanup, new metadata or change to `publish`. The VM overlays the
   reviewed files, computes `StoreDigest.treeOfStrings(candidateFiles)`, and
   publishes once with the reviewed expected base and
   `restore:<review-token>:<apply-uuid>` (fresh UUID per attempt). On `Published`
   require the returned ID to equal the expected ID and use the seam with
   `false`; on `Failed` use it with `true`. Only exact verified durable `Ready`
   for the still-live request can count as this commit. Follow existing error
   or recovery routes otherwise; do not retry publication. This narrowly
   specified coordinator wiring requires independent R3 review.
4. **`calendar/RestoreReviewScreen.kt`, `ui/UseOrLoseApp.kt`,
   `ui/AppHostViewModel.kt`, `ui/RestoreDefaultsAcknowledgmentScreen.kt`,
   and `res/values/strings.xml`**: display the
   staged settings and per-path change disclosures in review. In the restore VM
   install a single pending completion only for the matching live request;
   `defaultsAdded` is true only for a verified Empty commit that actually added
   `config.json` with `defaults_staged` provenance. `consumeCompletion` returns
   null after consumption, cancellation or supersession. Replace composition
   disposal cancellation with explicit navigation/cancel handling so rotation
   does not invalidate an in-flight apply. Do not allow competing UI actions
   during publication. Host consumes once from the active Restore route and
   synchronously refreshes Calendar from the returned snapshot and sets the
   in-memory `showRestoreDefaultsAcknowledgment` flag in the activity-scoped
   `AppHostViewModel` if `defaultsAdded`. Render
   `RestoreDefaultsAcknowledgmentScreen(onOk: () -> Unit)` above navigation
   while active, not as a saved or restorable route. Use test tags
   `restore_defaults_ack` and `restore_defaults_ok` for the screen and button.
   OK clears that flag and reveals refreshed Calendar. Do not show ordinary
   success feedback on the defaults path; retain it for other successful
   restores. Fresh process, other restores, and stale/error paths start idle.
5. **Verification and admission**: the text design below is approved for
   building the board. Nonvisual bridge/review identity and completion plumbing
   is admitted to the stated seams only; screen/host presentation wiring waits
   for review of the editable board and render. Then the coder adds
   REST-04/05/06/07 JVM coverage with `RestoreViewModelTest.kt` (and existing
   `StoreCoordinatorTest.kt` fault seams), and REST-08 in `RestoreFlowTest.kt`
   when a device is authorized. Use the pinned Calendar/History fixture paths
   and hashes in `android/qa/fixtures/compatibility.manifest.json`; test regular
   and staged paths independently. Re-run the commands below before committing,
   record I17 evidence, and return for independent R3 review. Do not enlarge
   scope to accounting, generation schema, or SC4/release behavior.

```sh
QT_QPA_PLATFORM=offscreen .venv/bin/python -m pytest -q tests/test_import_merge.py \
  tests/test_android_historical_storage.py tests/test_android_restore_bridge.py \
  tests/test_android_store_codec_parity.py
QT_QPA_PLATFORM=offscreen make PYTHON=.venv/bin/python check
# From android/, JDK 21 / Python 3.13 on PATH:
./gradlew :app:testDebugUnitTest
```

**Planner-slice verdict: Pass for the host contract on the uncommitted
`f2825ab`-based candidate; Android integration remains open.** On Linux the
focused run passed **84** tests; full `make check` passed **1,258**, with **5**
skips (format, lint and scoped mypy green). Android's unchanged JVM suite
passed **94**, with **0** skipped or failed (JDK 21 / Python 3.13, forced-run
baseline and successful recheck after bridge source refresh). No emulator or
connected command was attempted. See [I17 QA](../../qa/reports/I17.md#sc3-planner-slice-december-2-2026).

## SC4 · Release oracle re-verification and interchange rehearsal

**Owner: planner (R3 release/compatibility verdict); coder runs bounded fixture
reproduction and automated harnesses; owner runs/approves installed evidence.**
Start the oracle check early against the SC0 control; close the gate only on the
integrated candidate with SC1 safeguards and cutover disabled, plus SC2 and SC3.

**Fixture parity.** Keep historical source attribution
`7041ce9e9921dd4c407595ed3269de1aca43e699` (object unavailable locally), historical
fixtures and hash pins. The December 2 release list and `installers/BUILD.txt`
identify current desktop **v1.1.1**, source
`97d10bc97f7e69647e57b56e39ed52fc8cd1f893`; recheck tag/asset/build identity at
execution, not the local tag list or older v1.0.0/v1.1.0 instructions. The I19
follow-up already reproduced five stores, nine Calendar goldens and 17 defect
files from that release source; use it as control, not integrated candidate
evidence. In a new empty scratch directory run from repo root:

```sh
fixture_output=$(mktemp -d)
.venv/bin/python android/qa/fixtures/build_calendar_fixture.py \
  --oracle-revision 97d10bc97f7e69647e57b56e39ed52fc8cd1f893 \
  --output-dir "$fixture_output"
```

Run the same builder against the exact candidate revision with a separate output
directory. Compare the Calendar, marker, Carryover, Editable day and History
stores, all nine golden responses and all 17 defects. This builder normalizes
fixtures; compare raw codec bytes separately with SC2's CLI-on-disk oracle.
In app, open those inputs using packaged Python/I04 and compare the responses,
digests, rejection paths and published release CLI results on the frozen clock.
Repeat the historical archive pairs in both directions against
1.0.0 (`e05adaf`), 1.1.0 (`ea196b6`), 1.1.1 (`97d10bc`) and the candidate;
use installed GUI/phone evidence for the four Linux/Windows ↔ Android archive
directions, real receiver/picker, and unchanged source hashes. Where an older
release lacks a later command, record that as a capability limit, not a new
oracle for that operation. Record any mismatch with raw and semantic diffs. Only
after a passing review, record the new **verified-against** reference separately
in `android/specification/specification.md` and `android/qa/fixtures/` metadata or
the QA report; do not replace original generator provenance with a new source claim.

**Loose `.json` file interchange (no archive wrapper or reserialization in transit).**
Use two disposable matched stores with the Calendar ledger, linked successor,
config and cache. Preserve the context needed for the linked year. Work with
the raw `leave_years/<year>.json` file bytes, transfer in binary mode and hash
before transfer, on receipt, and immediately after the first open. Never patch a
live Android generation behind `active.json`.

| Case | Procedure and assertion |
| --- | --- |
| COPY-01 Desktop first | On current Linux, then Windows, use the CLI or real GUI to add an ordinary approved test entry (fixed date/arguments, fractional hours and Unicode description). Copy the raw changed ledger to Android's document provider; review bare-ledger Replace into a prepared matching target (also exercise Empty/SC3). Open Calendar/History, verify transfer and installed file hashes, date/ID/balance, then correct or add an entry using Android UI. |
| COPY-02 Android first | Edit the same fixture in the phone app, then obtain the exact committed ledger bytes via read-only test instrumentation/adb from the disposable debuggable app (A6). Copy into the stopped desktop test store's `leave_years/`; open both CLI and installed GUI, verify hashes and accounting, make an actual desktop edit and reopen. |
| COPY-03 Alternate both orders | Continue COPY-01 back to desktop and COPY-02 back to Android, with distinct ordinary edits each hop. For each hop, mirror the *same operation on the same pre-edit bytes* with CLI and bridge and compare exact resulting bytes. Check semantic parity including row IDs, linked metadata and unknown fields separately. Hash unrelated ledgers/config/cache on each hop; cancelled and rejected operations leave all active hashes unchanged. |

Host/connected tests are required, plus installed Linux/Windows and handset
evidence on the exact candidate. Record source/build/OS/device and raw input,
received, edited and untouched SHA-256 values for each direction. Do not use a
backup envelope as a substitute for the loose-file cases. Repeat raw open/edit
against published v1.1.1 desktop to test compatibility with earlier output
(including CRLF if produced there); strict physical parity applies to the new
shared writer, not the old release's encoder.

**Desktop migration rehearsal (documentation and verification only).** Follow
the [documented steps](#manual-desktop-procedure) with the exact
installed candidate and disposable v1.0.0 profiles on Linux and Windows.
Verify the original stays intact through the first open, the copied payload
hashes match, and the CLI and GUI show the expected years, entries and balances.
Only after verification, remove the scratch original, then make an ordinary
write and reopen the new store. Confirm the stop instructions preserve both
copies on a conflict or unexpected result. Record any instructions that need
clarifying. This does not test an app migration feature. Keep gated-startup
preservation and warning/refusal checks separate.

Signed Android same-package upgrade and reinstall/restore remain separate
release gates; no FedLeave storage transfer or signing/publishing is planned
here. A6 does not change the raw-byte oracle: extraction stays test-only.
The approved [Share leave year](share-leave-year.md)
product feature is a separate follow-up after SC2; neither gate substitutes for
the other.

## Owner sign-offs (answered December 2, 2026)

| ID | Owner decision | Adopted resolution |
| --- | --- | --- |
| A1 · “Any CLI use” boundary | Originally approved default-store adoption on CLI reads and writes, excluding metadata-only commands. | Automatic activation superseded December 5. No first-run move. Metadata-only use remains store-independent; explicit/MCP selections keep their normal behavior. |
| A2 · Safety on collision/failure | Originally approved native cutover and collision cleanup, conditional on exclusion and durability proof. | Automatic cutover and cleanup superseded December 5. Keep existing preservation, warnings and fail-closed write safeguards. SC1-GATE-09 remains deferred, not passed; it is not a manual migration gate. |
| A4 · Restore representation and notice | One dedicated screen with **OK**, once, only after verified apply that really staged defaults; no persistence, replay or Preferences-clearing lifecycle. This is a courtesy because a user might expect settings to accompany their data. Blank setup warns about nothing, so one acknowledgment is enough. Chose recommended byte-preservation **Option 1**. | Use SC3's in-memory acknowledgment screen and exact-request completion guard. Pass through the entire unchanged bare-ledger text or exact unchanged embedded-object spans. Keep the bounded reader, duplicate-key refusal and provenance checks; disclose and encode only genuinely changed imported content through SC2. |
| A5 · Windows newlines | “Write LF everywhere, keep everyone the same.” | SC2 writes LF on all platforms. Prior CRLF files stay untouched until normally edited and then use LF; no sweep or schema bump. |
| A6 · Product file access | Approved option (b): Android **Share leave year** → pick a year → raw JSON attachment in the Sharesheet → direct desktop/CLI import. Reverse: save the received file and pick it in Android Restore. Only the outbound Android feature is new. | Schedule the separate [Share leave year (bare ledger)](share-leave-year.md) milestone after SC2, using the same serializer. SC4 still takes exact committed bytes by test-only extraction; no product UI dependency. Keep the store private and Share backup an envelope. |

### Owner final decision (December 5, 2026)

**Any legacy FedLeave desktop user who wants to keep their data must move
their files manually.** The owner accepts that users must do this themselves,
even if FedLeave is still installed. The project will not build or maintain
automatic migration code, an app wizard, installer migration, or an offline
maintenance tool. This supersedes both the November 30 automatic first-run
move and the owner-only scope of [checkpoint 40's December 4 ruling](../../specification/passdowns/40-sc1-owner-manual-migration-2026-12-04.md).

This is desktop-only. FedLeave is expected to be retired well before Android
releases. No Android build was distributed or installed under
`com.westmouthbay.fedleave` or used a FedLeave storage location in an
installation. Android has used the `useorlose` data directory from its first
installed build. Normal Android updates, recovery, and Restore are unchanged.

#### Manual desktop procedure

An old command still running or waiting on a lock can write to or recreate
`fedleave`. Keep FedLeave closed throughout and after the transfer.

1. **Quit both versions** before copying. Let old CLI commands finish and stop
   any background jobs using either store. Do not reopen FedLeave during or
   after the transfer; a later launch can recreate the old folder.
2. **Copy the whole store** (settings, leave years, backups and other files) to
   the new folder. First check that the destination has no data and there is no
   adoption intent (`.use-or-lose-adoption.json` in the data parent). Otherwise
   stop and preserve everything; do not merge, overwrite, clear the intent or
   bypass a write refusal. On Linux, copy `~/.local/share/fedleave` to
   `~/.local/share/use-or-lose`. On Windows, copy `%LOCALAPPDATA%\FedLeave` to
   `%LOCALAPPDATA%\use-or-lose` (the current default is hyphenated, not
   `UseOrLose`). Confirm the actual paths if you set a different data location
   or use a platform data-directory override.
3. **Verify in Use or Lose.** Before opening it, rename the untouched original
   to an unused backup name such as `fedleave-before-use-or-lose`. This keeps
   the original and leaves the old default name unused. Open Use or Lose
   on the new folder; check all expected leave years, familiar entries and
   balances for the same dates. Optionally run **Tools → Validate Data**.
4. **Delete the renamed original only after verification succeeds.** If anything
   is missing, wrong, or the app reports a migration or recovery problem, close
   it and keep both copies. Do not delete or start entering data until resolved.

**Disposition:** SC1-GATE-09 remains deferred, not passed; automatic cutover
remains disabled on Linux and Windows. SC4 documents and verifies the manual
steps on disposable profiles, not an app feature. Other storage and release
gates remain. No production changes or release approval in this ruling.

## Verification and closeout files

- Run `QT_QPA_PLATFORM=offscreen .venv/bin/python -m pytest -q` and
  `make PYTHON=.venv/bin/python check` from root, including the native Windows CI
  matrix. From `android/`, with JDK 21 and the Python 3.13 venv on `PATH`, run
  `./gradlew :app:assembleDebug :app:testDebugUnitTest :app:lintDebug` and
  `./gradlew :app:connectedDebugAndroidTest`. Tie results, including missing
  platform/device evidence, to the exact candidate; keep unrelated release gates
  in I19/I20 open until run. No status claim from source probes alone.
- This brief is indexed in the [briefs README](README.md) and has a
  [dated approval record](../../specification/passdowns/32-storage-compatibility-approved-2026-12-02.md).
  Update the governing docs in SC0.
  At each implementation checkpoint update root `passdown.md` and append to the
  applicable `android/implementation/passdowns/I04.md`, `I08.md`, `I17.md`, `I19.md`.
- Record GEN and I04 continuity in `android/qa/reports/I04.md`, codec retests in
  `I08.md` (cross-link Creation/History/Maintenance evidence), REST in `I17.md`,
  and manual migration, gated-startup safety, COPY, fixture reference and
  platform matrix in `I19.md`. Update `android/specification/verification/acceptance-tests.md`
  and the parity matrix
  with the case IDs and evidence links. Obtain fresh independent review in the
  corresponding `android/reviews/code/Ixx.md` before closing any finding.
- Update `android/README.md` with the actual shared codec and Restore boundaries,
  verified fixture provenance and reproducible commands, and historical and
  loose-file gate coverage when those changes land. Keep desktop docs aligned
  with the manual procedure. Record implementation evidence separately from
  planning decisions.

## SC0 contracts

Frozen December 2, 2026. These are implementation and evidence contracts, not
claims that any new behavior has passed. The [coder's SC0 control record](../../../passdown.md#storage-plan-sc0-control-record-december-2-2026)
at `e6a16f0` is the inherited baseline; it is not SC1–SC4 evidence. The
checkpoint split remains; the December 5 decision supersedes the automatic
rollout scope of the SC1 contract below.

### SC1 adoption intent and native proof

Historical automatic-cutover contract. No implementation or positive proof is
scheduled under the manual-only decision. It does not gate manual migration.

**Identity and durable record.** Use one versioned parent-side intent
(`.use-or-lose-adoption.json`, version 1) under the stable per-parent adoption
lock. No marker in either store; never export it or treat it as a schema
version. Record an attempt UUID, action (`adopt` or `detach`), identities of
the verified parent and legacy root, expected new identity or verified absence,
and any attempt-owned same-parent detached or temporarily displaced scaffold
name and its expected identity **before** that namespace operation. A record
authorizes only those exact objects at those locations. Identity must come
from no-follow native handles (filesystem/volume + directory object ID with
creation/generation evidence as needed to disambiguate reuse across restart),
not leaf name, timestamp alone, a content hash or lexical path. Revalidate
at the operation and on restart. Missing, inaccessible, replaced, reparse-point
or ambiguous objects cannot inherit a previous authorization. A malformed,
unsupported, unreadable or contradictory marker is a preservation case, not
permission to overwrite it and start a fresh collision decision.

Persist a restart phase: `intent` before the switch; `switched` once the move
or detach is verified and the namespace flushed; `cleanup_ready` once any
attempt-owned cleanup tree has been emptied, verified and flushed, before
removing that final directory entry. Phase transitions use the same durable
record protocol. A restart between switch and phase update may establish
`switched` from the exact moved identity at the recorded destination and
namespace sync, not from absence at the original name.

Create/replace the intent using a unique same-parent temp, flush its bytes,
atomically publish it and prove parent namespace durability before renaming,
detaching, moving a scaffold aside or allowing a fallback writer. Revalidate
identity and exclusion after writing the intent. Persist committed namespace
changes before retiring the marker; remove it and flush the retirement under
the same parent lock. On Linux document the file and directory `fsync` order;
on Windows demonstrate the native durability barriers for both file and
namespace on the tested volume. A temp file, close, atomic visibility or a
successful reread is not evidence of durable publication. Keep the stable
lock file; never unlink a live lock. With neither legacy nor pending work,
the no-op path creates no root, marker or lock artifact.

**Restart and fallback rules.** Interpret the record plus observed identities,
not an in-memory success flag:

- If the recorded source is still at `fedleave`, the unfinished attempt
  protects it. Retry adoption only with absent or verified empty new and a
  safe, freshly checked namespace; never convert a protected source into a
  collision purge. A failed detach that left legacy attached protects it too;
  do not retry destructive collision cleanup from the old name. If new is
  material, retain the protected source and give explicit-selection guidance.
- A source found at `use-or-lose` after an authorized move must match the
  recorded source identity. Verify the move and any checked scaffold cleanup
  before retiring intent. If empty scaffolding was displaced, restore only
  that verified scaffold on a failed move when safe, without clobbering an
  appeared destination; otherwise preserve and diagnose. Do not remove or
  overwrite a changed or unverified scaffold. A recreated `fedleave` is not
  part of the recorded attempt.
- After an authorized detach, only the recorded private detached name with
  the recorded legacy identity is eligible for traversal or cleanup retry.
  Never follow links or reparse points inside it; don't traverse a mounted
  or unverified subtree. Finish with a checked empty-directory removal; a
  restart after that removal may verify absence and sync under `cleanup_ready`,
  without touching another identity. Use the same phase for any displaced
  scaffold cleanup. Report incomplete cleanup. Do not apply the retry to a
  recreated `fedleave`, even if its contents match; if observed, preserve and
  diagnose it without making a new collision decision while resolving the
  recorded attempt. Absence of the old leaf by itself proves neither move
  nor detach; with missing/conflicting evidence keep the record and diagnose
  rather than guessing. No normal success notice on verified retries or startup
  after a completed attempt.
- On unproven protection, a safe new path can serve reads, but no default
  fallback writer (including late import dispatch, GUI child write or future
  write in that same fallback session) may proceed until protection is
  established. The GUI must carry the fallback write restriction across its
  selected-path handoff; passing a path to a CLI child cannot promote a denied
  default-session write into a custom session. Independently chosen explicit
  stores retain normal transaction/exclusion rules. An unsafe new path errors
  rather than following it or falling back to legacy.

**Proof before rollout.** On real Linux and Windows filesystems, identify the
native identity, lock, no-clobber rename/detach and durability calls, handle
sharing flags, filesystem, OS and process/build IDs. Record an ordered trace
of acquired locks/handles, identity rechecks, attempted operation and results,
and relative-path hashes before/after (payloads including backups, journals,
unknown files and line endings; control files separately). Use barriers and
separate processes, including the unmodified archived `4ece606^` writer with
`.fedleave.lock`, and record the lock contract of the installed v1.0.0 build
separately in SC4. Use temporary profiles only. Prove all of the following:

- Active legacy readers/writers, candidate current readers/writers and explicit
  selection of either default leaf cannot be moved under a transaction. Prove
  parent → legacy → current order, exclusion spanning the namespace switch,
  and safe CLI/GUI handoff without a lock spanning a child or event loop.
  Include absent leaf-lock and pre-lock/path-resolution interleavings; do not
  assume a legacy reader took a lock when one did not exist.
- An old process that has opened or queued on the old lock before cutover
  cannot resume on a moved/detached lock and touch the wrong tree or recreate
  the old root for a command already in flight. Exercise this ordering
  explicitly, including native Windows opens/sharing violations; merely
  acquiring a moved inode's lock is not proof. The archived writer resolves
  the path and creates the root before waiting on that lock, and its command
  can still refer to the old pathname after the wait. Test both that window
  and a waiter with the old handle already open. If existing old clients make an
  interleaving unprovable, preserve and warn, and leave release blocked. Never
  claim exclusion from clients that ignore the lock or close the last
  protective handle in an unprotected gap.
- Two simultaneous defaults cause at most one move. A destination appearing
  after the last check is not clobbered; the native primitive (not just an
  existence check followed by replace) enforces same-filesystem no-replace
  semantics. Prove the same for collision detach/private names. Unsafe/busy
  outcomes preserve payloads and use the warning contract. A safe abort is
  required but is not proof that a successful rename is available on that OS.

**Fault seams.** Sol owns the I/O boundary; tests may observe/inject failures
before and after lock/identity recheck, intent temp flush/publish/parent sync,
scaffold displacement, rename/detach and namespace sync, during detached-tree
purge, and before/after marker retirement. Exercise target-appeared, identity
swap, access denied, sharing/busy and incomplete cleanup as well as simulated
interruption with a new process at each durable boundary. Verify intent/write
refusal, restart decisions, JSON stdout and visible Qt warnings; native lock,
rename and durability evidence cannot be replaced by mocked seams. No
copy/delete alternative or installed rollout without proof on both platforms.

### SC2 codec and byte oracles

Planned pure interface: `src/useorlose/storage.py::dump_store_json(value) -> str`.
For JSON objects and their JSON values, it has the bytes of Python's
`json.dumps(value, indent=2, sort_keys=False, ensure_ascii=True, allow_nan=False)`
plus one `\n`. Callers UTF-8 encode exactly once. Desktop uses the existing
atomic **byte** writer; Android adapters return the text as an inner string
and Kotlin writes its UTF-8 bytes unchanged. Do not use the semantic hash or
sorted bridge envelope as a file encoder. No sweep, schema change, or rewriting
of copied/untouched input.

Pin these independent literals: notation is Python `bytes` literal syntax
(adjacent literals concatenate); `\\` represents one literal backslash on
disk. Do not generate expectations with either encoder under test.

```python
# Nested unsorted object keys and array order.
{"z": {"b": 2, "a": 1}, "a": [2, 1]}
(b'{\n  "z": {\n    "b": 2,\n    "a": 1\n  },\n  "a": [\n    2,\n    1\n  ]\n}\n')

# Literal accented + non-BMP string (U+1F600); lowercase escapes, surrogate pair.
{"text": "Café 😀"}
b'{\n  "text": "Caf\\u00e9 \\ud83d\\ude00"\n}\n'

# Fractional and float-versus-integer forms are not rounded or coerced.
{"hours": [2.25, 0.125, 1.0, -0.0, 1]}
b'{\n  "hours": [\n    2.25,\n    0.125,\n    1.0,\n    -0.0,\n    1\n  ]\n}\n'

# Minimal object: exactly 7b 7d 0a, not zero/two terminal newlines or CRLF.
{}
b"{}\n"
```

Each of `{"nested": [float("nan")]}`, `{"nested": [float("inf")]}` and
`{"nested": [float("-inf")]}` raises `ValueError`: **no output bytes**.
For an atomic write, assert no new file or replacement and the old file hash
intact. A user-facing planner rejection is not a new encoded write. None of
the accepted literal outputs contains byte `0d`, regardless of platform.

Use `tests/test_storage_safety.py` for literals/atomic rejection,
`tests/test_android_history_bridge.py` and host bridge parity cases for
shared-operation CLI-on-disk comparisons, and the SC2 JVM/connected suites
for the clean packaged APK. First read old CRLF and old sorted data unchanged;
then verify the edited member only has SC2 bytes and all unrelated hashes hold.

### SC3 Restore spans, provenance and completion

**Input and span contract (Sol).** `RestoreArchive.read` captures immutable
strict UTF-8 text and lowercase SHA-256 of the original bytes, with a 20 MiB
limit and at most one excess byte read. Preview/apply take that same text and
hash; the bridge checks strict UTF-8 round trip, size and digest even for
direct bridge callers. At the shared import shape boundary, a bounded
JSON-aware forward reader returns the parsed value and half-open UTF-8 byte
ranges `[start, end)` for eligible payloads. Use one forward scan, with
bounded stack (128 container levels inclusive, root at 1), no per-byte index
table or repeated full-prefix rescans. Honor quoted braces, escapes, JSON
whitespace and arrays; reject malformed or trailing documents, non-finite
values, and duplicate decoded keys (including escaped aliases) in Restore's
archive parser. Exceeding limits blocks with no writes. Do not relax the CLI
parser or introduce a second format/shape detector. Map spans using the shared
shape and canonical path validation, then require membership in Android's
canonical path set. For bare input the span is `[0, inputByteCount)`, including
outer whitespace and final bytes; for validated envelope `config`,
`leave_years` values and `holiday_cache` values it is exactly `{` through `}`,
excluding envelope padding, colon/comma and any external newline. Missing or
null config supplies no span. Never insert envelope value text into Kotlin
JSON for reserialization.

**Planner contract (Sol).** Extend `plan_import` with keyword-only
`restore_representation: bool = False` and `first_use_defaults: dict | None = None`;
the existing CLI call and its portable Merge/Replace semantics remain the
default. Android supplies defaults only from verified `Empty` (wire identity
`"empty"`, publish base `null`, empty file map), using
`default_config(6.0, 4.0, deviceZoneId)` from blank setup. Stage exactly one
`config.json` add before candidate validation only on a supported bare ledger
or v1 envelope with omitted/null config and a supplied ledger; no date, ledger,
cache or history is synthesized. On `Ready`, use the verified generation ID
and file map, and pass no defaults. `Recoverable` cannot preview or publish
ordinary Restore. Invalid settings are errors, not absence. Do not relax
complete-store, dependency, or accounting validation.

Record explicit source provenance as changes are planned, not inferred from
the final object alone. For each effective write return one origin
(`archive_verbatim`, `archive_normalized`, `merged`, `defaults_staged`), and
disclose documented normalization separately if it also occurred in a merged
member. A passthrough requires unmodified incoming-source provenance **and**
recursive type-preserving equality between the decoded span and planned value:
exact keys (ignoring object sequence for comparison), array order, scalar types
and values, including `true` vs `1`, `1` vs `1.0` and signed float zero. Never
substitute identical-looking archive bytes for a synthesized write. An
unchanged-source span that fails this check is an error, not a silent re-dump.
Real normalization/merges and staged defaults use SC2, with reviewed
disclosure. A no-op uses type-preserving equality to the stored target value
before any read-time normalization. Retain target bytes for no-op members
(including formatting-only differences) and unrelated files; omit them from
the effective write set. Blocked plans have no publishable files or write entries.

**Bridge and review contract.** Keep `restore_preview`/`restore_apply` and
`MaintenanceRead.restorePreview`/`restoreApply` over the existing inputs; add
nullable `defaultZoneId` (`default_zone_id` on the wire) for verified Empty.
Capture the device zone when previewing, check the current input again at
apply and demand a fresh review if it changed. In addition to existing status,
items, warnings and conflicts, expose:

| Wire field | Kotlin contract and meaning |
| --- | --- |
| `config_provenance` | `configProvenance: RestoreConfigProvenance?`, enum wire values `kept`, `archive`, `defaults_staged` (null when blocked); `archive` means supplied config will be written. No-op, omitted or merge-kept on Ready is `kept`. |
| `staged_defaults` | `stagedDefaults: RestoreStagedDefaults?` with `annualAccrualHours: Double`, `sickAccrualHours: Double`, `zoneId: String` (wire `annual_accrual_hours`, `sick_accrual_hours`, `zone_id`); only for `defaults_staged`. Review also states standard blank-setup preferences/rules and that stored records remain authoritative. |
| `write_hashes`, `write_origins` | `writeHashes: Map<String, String>` and `writeOrigins: Map<String, RestoreWriteOrigin>`, with the exact same effective write keys and the four wire origins above. `write_hashes[path]` is lowercase SHA-256 of the proposed file UTF-8 bytes. Include path-specific normalization/merge disclosure in review. |
| `writes_fingerprint` | `writesFingerprint`: SHA-256 of the UTF-8 concatenation of `path + NUL + lowercaseFileSha256 + LF` in ascending path order (same manifest encoding as I04 `StoreDigest.tree`; empty set hashes the empty byte string). |
| `token` | `token`: SHA-256 of `importing.canonical_json` of `["restore-v1", mode, current_identity, archive_identity, default_zone_id, defaults_sha256, config_provenance, sorted_write_hash_pairs, sorted_write_origin_pairs]`; use `null` for unset zone or unstaged defaults hash, otherwise the hash of SC2 config bytes. Pairs are `[path, value]` arrays in path order. |
| `files` | `files: Map<String,String>` is empty on preview or blocked, and exact inner UTF-8 text by effective path on ready apply. |

At confirmation reopen the base, regenerate the plan, and require the same
live request, mode/identities, defaults input/provenance, review token and exact
hash/origin maps. Independently hash returned apply text and require the exact
reviewed key set and digests before overlaying it on verified base bytes. A
format-only difference invalidates confirmation. Mismatch/staleness requires
fresh review, not automatic reapply. Blocked/error/cancel produces no
publication. Empty-write Ready is an ordinary no-op, not defaults success.

**Verified completion (Sol owns verification; coder consumes it).** Compute
the expected complete candidate ID with `StoreDigest.treeOfStrings` before
calling I04 `publish` with the reviewed expected base. A `Published` result
must identify that candidate and exact `Ready` reopen must verify it. Never
refresh Calendar from an unrelated reopened snapshot. On `Failed`, only
verified reopen of that ID **and** the publication fingerprint of this live
apply can count; use `restore:<review-token>:<apply-uuid>` in the existing
I04 pointer fingerprint field and check both under the coordinator mutex.
This is commit metadata, not acknowledgment persistence. Confirm
pointer durability (retry only the failed flush if necessary), not a new
publication. A pre-switch failure, wrong fingerprint/ID, rejection, recovery
state or obsolete request gives no completion; follow the existing error,
fresh-review or recovery route. Do not replay apply or change the I04 wire
format or single-writer boundary.

Expose a single-use in-memory `RestoreCompletion(requestId: Int,
snapshot: StorageSnapshot, changedFiles: Int, defaultsAdded: Boolean)` via
`RestoreViewModel.consumeCompletion(requestId: Int): RestoreCompletion?`
for the matching active apply only; a second or obsolete consumption returns
`null`. `snapshot` is the verified `Ready` candidate. `defaultsAdded` is
true only for an effective `config.json` add with `defaults_staged` provenance
from verified Empty. The app host consumes once, refreshes Calendar from that
snapshot, and sets active acknowledgment state only for `defaultsAdded`.
The retained host ViewModel keeps only the active screen flag in memory for
this acknowledgment. OK clears it immediately; rotation/recomposition do not
recreate the event. No saved navigation/instance state, config, archive,
store flag, acknowledgment queue, or startup replay. Ordinary success and
no-change paths retain existing feedback. Keep the live apply valid through
configuration changes, but never navigate on a superseded/cancelled callback.

### SC3 acknowledgment-screen mockup

The existing `settings-restore` board has the ordinary result, not this screen.
Before admitting UI wiring, prepare an annotated editable-source board and its
render under `android/specification/artwork/mockups/`, link them from chapter
03.03, and have Sol review against this textual contract. Show (1) review with
the generated settings row, rates 6.0/4.0 hours per pay period, reviewed device
zone and distinction from saved ledger facts, (2) the dedicated result screen,
and (3) OK → refreshed Calendar. Verify the ordinary config-bearing result as
a control. The approved target is not a dialog, snackbar, error or settings flow.

Add the three frames to the **`settings-restore` board**, whose editable source
is the `settings-restore.png` board entry in `artwork/mockups/settings.json`.
Retain `RESTORE-RESULT` as the ordinary result control; do not repurpose it.

| Annotation | Approved text/layout target |
| --- | --- |
| A · `RESTORE-DEFAULTS-REVIEW` | Existing review layout, with `config.json` visibly marked **Add · Default settings** before Apply. List annual **6.0 h per pay period**, sick **4.0 h per pay period**, and the captured device zone verbatim. Note standard blank-setup preferences/rules are used and imported leave-year facts are still authoritative. Keep the existing archive name, mode, changes, normalization disclosures and Cancel/Apply actions. |
| B · `RESTORE-DEFAULTS-ACK` | Dedicated opaque, themed full-screen surface with safe drawing insets. Start-aligned content with 24 dp side and initial top padding inside those insets. Headline (`headlineSmall`, heading and pane title) **Default settings applied**; 16 dp below, `bodyLarge`, “This backup had no saved settings. Use or Lose is using defaults. Review them in Settings → Preferences.” Then 24 dp to the sole start-aligned filled primary **OK** button (at least 48 dp touch target). Use theme surface/foreground/primary roles; this is informational, not an error. No dialog, scrim, up arrow, close, visible underlying Calendar, app navigation or links. Back, including gesture Back, stays here. |
| C · `RESTORE-DEFAULTS-CALENDAR` | OK immediately clears the active flag and reveals ordinary Calendar refreshed from the verified committed snapshot. Show restored year/date/balances; no snackbar or persistent defaults badge, no required Preferences visit. |

Announce arrival with the pane/heading semantics. TalkBack order is heading →
explanation → OK; do not jump straight to OK on entry. OK has a visible
keyboard/switch focus indicator and standard button semantics; no fake focus
stops or links. Use a vertically scrollable column including OK; let the title,
body and action grow and wrap (no ellipsis or fixed text height) at large font
and compact height. Do not re-announce as a new completion on recomposition or
rotation. Only the retained host ViewModel's active in-memory flag drives this
screen, never `config.json` or saved navigation.

Image agent: compare candidate with the annotated board side by side on the
matched compact and regular profiles, light/dark and normal/large text; pin
build, API, density, locale, font scale, theme, fixture and clock. Check label,
hierarchy, wrapping, contrast, insets, focus indicator and absence of clipping.
JVM/connected and manual TalkBack evidence separately prove traversal, OK,
Back, rotation, process restart, and no warning for ordinary/no-op/error
paths. Link reviewed board, captures and differences in I17 QA; a screenshot
comparison is not lifecycle proof.

### SC4 evidence inputs and runners

| Where | Candidate-bound evidence to collect |
| --- | --- |
| Desktop repo root and native CI | Full desktop pytest and `make check` per closeout commands; `.github/workflows/ci.yml` native `ubuntu-latest` (3.11) / `windows-latest` (3.13) pytest runs, with build revision, exact Python/deps, OS/filesystem and run IDs. Keep gated-startup safety regressions. Positive SC1 native cutover traces and proof are required only if automatic adoption is revived. |
| Scratch archived-source runs | Recheck v1.1.1 release tag, asset/installer build and revision against `installers/BUILD.txt` and released artifacts (`97d10bc…` is the recorded reference). Use separate empty builder outputs for release source and exact integrated commit: five stores, nine goldens, 17 defects and all historical pins. Record revision, import path, clock, command, per-file/tree SHA-256 and diffs. Run archive both ways with 1.0.0/1.1.0/1.1.1 and candidate; list unavailable commands as capability limits, not passes. Keep original `7041ce9e…` generator attribution. |
| Android repo/packaged runner | JDK 21 / Python 3.13, clean `assembleDebug`, `testDebugUnitTest`, `lintDebug`, and `connectedDebugAndroidTest` on pinned Pixel 5/API 36 `fedleave_test`. Capture GEN and I04 recovery, REST review/apply faults and SC2 actual packaged open/edit/hash behavior. Record exact APK/build, ABI/API, profiles and reports. Clock for fixture comparison: `2026-01-16`, `America/New_York`; retain exact IDs and independent balance/rules expectations. Do not start the emulator during the owner's session without coordination. |
| Owner-installed Linux/Windows and physical handset | Installed v1.0.0 disposable-profile → exact candidate manual migration as above, four real GUI ↔ handset archive directions with native receiver/picker, and COPY-01/02/03 alternating raw ledger transfers/open/real edits on candidate plus compatible v1.1.1 open/edit. Test-only extraction from a verified disposable phone generation; never patch a live generation. Record revision, package/installer/asset identity and hash, OS/filesystem/device, actions/clock/IDs, SHA-256 of input, receipt, first open, edited and untouched files, and semantic comparison. Include cancellation/rejection, TalkBack/large-text acknowledgment and real receiver evidence. Signed same-package upgrade and reinstall/restore stay separately gated; no signing or publishing here. |

Keep archive and loose-file results separate. For new writes compare matching
operations on identical pre-edit bytes; for historical output keep raw-hash
and semantic results without applying SC2's new writer oracle retroactively.
Use synthetic data only. Evidence locations: I04 QA (GEN/recovery), I08 QA
(codec and cross-links), I17 QA (REST + mockups), I19 QA (adoption, fixture,
archive and COPY matrix), supporting `android/qa/evidence/`, and fresh
candidate-bound `android/reviews/code/Ixx.md`. Record expected vs observed,
links, run/build identity and Pass/Fail/Blocked per applicable case. Missing
required native, installed or handset evidence is Blocked, not inferred from
host or emulator success. Sol owns the verdict; the owner supplies/approves installed
evidence. After a passing review record `verified-against` separately from
immutable historical provenance. No release authorization is implied.

### Coder admission · checkpoint split unchanged

SC0 is closed from the inherited controls and this freeze. The following
conditions admit only the named bounded slices; absent a condition, stop at
the prior handoff and report what is missing. R3 behavior and verdicts stay
Sol-led; a failed test does not authorize changing policy or pins.

| Checkpoint | Precise admission for the bounded coder portion |
| --- | --- |
| SC1 | No automatic migration work under the December 5 final decision. Retain the existing resolver and gated-startup safety checks. The original scratch-only admission on `e6a16f0` did not authorize resolver, lock, rename, delete or UI behavior changes. |
| SC2 | After Sol records the runnable SC1 handoff and pins the SC2 test base, shared `dump_store_json` and the concrete equivalent CLI/bridge actions (same bytes, IDs and clock), coder may add just the literal/atomic and parity test plumbing above. Exercise device parity only against the clean APK with the shared encoder wired; record divergences, do not change the writer or historical fixtures. |
| SC3 | After I04/I17 and the reviewed SC2 codec are present on the pinned base, Sol pins the runnable planner/bridge and exact verified-completion seam (or typed test fakes for that interface), and approves the annotated mockup. Only then coder wires the approved Kotlin presentation/host state and REST cases; no planner, raw-byte provenance, commit verification or generation policy changes. |
| SC4 | Early oracle reproduction/harness runs only after release/asset/source identity is rechecked and run revisions are pinned against the SC0 control (`e6a16f0`); label them control. Candidate automation starts only after Sol pins the integrated SC1–SC3 revision and exact APK/desktop builds and hands off the evidence matrix. Owner handles installed runs/approval; gate closes only with all required candidate-bound evidence and Sol review. Share leave year is separately admitted after SC2, not an SC4 dependency. |

First SC1 harness check from repo root (do not commit red production-behavior
assertions against the SC0 baseline):

```sh
QT_QPA_PLATFORM=offscreen .venv/bin/python -m pytest -q tests/test_config_default_data_dir.py tests/test_datastore_locking.py tests/test_gui_backend.py tests/test_analytics_gui.py tests/test_mcp_execution.py
```

Add `tests/test_default_store_adoption.py` to the focused run when the new
scratch harness exists. Report fixture/hash and subprocess barrier results,
and separate missing native runners from tested outcomes.
