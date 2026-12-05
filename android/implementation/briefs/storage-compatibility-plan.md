# Storage compatibility · implementation plan

**Owner-approved December 2, 2026 — implementation authorized per checkpoints.**
Planning base: `98010e61bb0e8392832f850b077e052b5b013ba2`, Android spec v1.4.
The [December 2 owner answers](final-candidate-dispositions.md#owner-decisions-answered-december-2-2026)
and [brief sign-offs](#owner-sign-offs-answered-december-2-2026) govern where
they supersede [DD-I04-01](../../specification/detailed-design/DD-I04-01-storage-compatibility.md)
and the [I19 storage and interchange brief](I19-storage-upgrade-and-parity.md). The
[November 30 policy](../../../passdown.md#storage-compatibility-policy-november-30-2026),
as narrowed below, preserves supported data formats and bidirectional JSON
interchange between the desktop GUI, CLI and Android. An Android snapshot
digest is not a portable schema version.

## Owner decision — December 5: legacy FedLeave data is out of scope

“dealing with old data from the application when it was named fedleave is NOT a requirement for this application”. This supersedes the automatic and manual migration decisions, including checkpoint 40 and A1/A2. Remove detection, adoption, warnings, write restrictions tied to the old folder, and migration instructions. Ignore old folders and adoption artifacts; do not remove or alter them. SC1-GATE-09 is retired, not passed.

Keep selected-store safety, Android generations and recovery, and supported portable JSON. SC4 retains archive and loose-file exchange and equivalent-write byte parity; it no longer rehearses desktop migration. The [removal brief](SC-legacy-removal.md) governs the work. This decision does not claim the code has changed.

## Checkpoint ownership

Sol leads R3 (storage safety, canonical writes, restore, generation policy and
release verdicts). Coder may implement the bounded test harness, reports and UI wiring
identified below after Sol freezes their contracts and admits the work; changes
to R3 behavior stay with Sol. Each checkpoint ends with a runnable subset and a
handoff. Installed Android builds have used `noBackupFilesDir/useorlose/`
from the start. I04-FC02's old-package question is closed. Keep ordinary
same-package update, recovery and reinstall/portable-restore verification.

## SC0 · Freeze the contract and test baseline

**Owner: planner (R3).** The owner decisions are closed. Update
DD-I04-01, the I19 and I16–I17 follow-up briefs, and the applicable normative
desktop architecture, Android storage/compatibility and Restore screen chapters.
Keep dated evidence tied to its original candidate. Confirm that I04 verified-generation recovery
(`c70c297`) and reviewed I17 restore (`a7020ce`, `4d1dbc9`, `66ab207`) are in the
implementation base. Run the existing history/restore/recovery and fixture suites
as a control. Do not reopen or redesign those flows to do this work.

**Technical freeze before behavior work.** SC1 marker/native proof is retired.
The removal brief governs selected-store safety. Pin the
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
baseline control is not evidence that selected-store safety, SC2 or SC3 has passed.

### Storage-generation policy and permanent regression gate

- **Portable format:** keep schema-v1 paths, types and leave-year identity; preserve
  stored dates, pay periods, IDs, balances, lot and parental provenance, rules,
  cache and compatible additive fields. Existing supported shapes (including bare
  leave-year JSON) are detected and validated by the shared reader/planner. Missing
  coverage stays unknown. Reads, recovery inspection, cancel and rejected writes
  never rewrite JSON. Only an expressly supported reviewed import/repair may normalize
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
| GEN-01 Schema-v1 store | Keep the pinned per-file hashes and tree digest. Read the same synthetic input from an ordinary selected store on desktop and Android; at `2026-01-16` (`America/New_York`) Calendar 2026 remains 90 h annual / 20 h sick. |
| GEN-02 Bare ledger and old audit rows | Keep the bare input hash, support Android first-use via SC3, and assert exact bytes with no normalization. For the separate legacy audit overlay, assert the documented normalization and surviving IDs on reviewed apply/repair, the original input hash, and idempotence; no read-time cleanup. |
| GEN-03 Linked successor/additive field | Manifest case affects 2026 and 2027; verify explicit ancestry, preserved IDs, cache, `Café` and `2.25` field after restore and after a supported edit. Hash untouched predecessor and cache. |
| GEN-04 Unsupported / damaged | Keep the pinned future archive case (`INVALID_LEDGER` today, empty writes). Include a future ledger version, pointer mismatch, missing/corrupt generation members, and failures on both sides of pointer publication. No replacement, input deletion or ordinary write in `Recoverable`; recover only a verified choice. |
| GEN-05 Supported shapes and mutual reads | Read pinned supported schema-v1 inputs and existing Android sorted-write generations with current apps; no automatic rewrite. Run SC4 archive and loose-file interchange separately; check parsed accounting and raw bytes independently. |

Use the manifest's source commits, input hashes, clock, overlays and expected
results as the fixture contract, including Calendar digest
`03e9e1757f73015b356b900703a13a88390e854f274c7bce78bd2f9f00c7aea9` and linked
History digest `f888acc3aea0235570bc0a4c9729ed12ed537886ecfc82401b20d4ac2343959f`.
Any new case records source/build, recipe, hashes, applicable readers, expected
values and whether normalization is intended. Gate failures block integration;
do not change expectations just to turn parity green.

## SC1 · Desktop default-directory adoption (decision 1)

**Superseded in full** by the [December 5 owner decision](#owner-decision--december-5-legacy-fedleave-data-is-out-of-scope). SC1-GATE-09 is retired, not passed. See the [removal brief](SC-legacy-removal.md) for the retained safety contract.

### Entry points and directory rules

The [selected-store contract](SC-legacy-removal.md#production-allowlist-and-frozen-seams)
replaces the [historical entry points](https://github.com/joshua-guthrie/use-or-lose/blob/66dd5b0498d9101b73c6464af0136423fd0e4595/android/implementation/briefs/storage-compatibility-plan.md#entry-points-and-directory-rules).

### SC1 runnable handoff · desktop candidate, release blocked

Retired. The [original handoff and results at `66dd5b0`](https://github.com/joshua-guthrie/use-or-lose/blob/66dd5b0498d9101b73c6464af0136423fd0e4595/android/implementation/briefs/storage-compatibility-plan.md#sc1-runnable-handoff--desktop-candidate-release-blocked)
remain historical evidence. Follow the [removal brief](SC-legacy-removal.md#order-admission-and-gates) for current gates.

### Decision 1 test matrix

The [original PATH and ADOPT tables](https://github.com/joshua-guthrie/use-or-lose/blob/66dd5b0498d9101b73c6464af0136423fd0e4595/android/implementation/briefs/storage-compatibility-plan.md#decision-1-test-matrix)
are historical. Use the [selected-store assertions](SC-legacy-removal.md#tests-and-acceptance-t--r0r1-coder-assertions-frozen-here) for current path and safety coverage.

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
integrated candidate with selected-store safety, SC2 and SC3. No migration
rehearsal or archived-writer evidence is required.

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
Run archive exchange in both directions between the supported Use or Lose
desktop reference (recorded as 1.1.1, `97d10bc`) and the candidate;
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

Signed Android same-package upgrade and reinstall/restore remain separate
release gates; no signing or publishing is planned here. A6 does not change
the raw-byte oracle: extraction stays test-only.
The approved [Share leave year](share-leave-year.md)
product feature is a separate follow-up after SC2; neither gate substitutes for
the other.

## Owner sign-offs (answered December 2, 2026)

A1 and A2 are retained for traceability only. The [December 5 owner decision](#owner-decision--december-5-legacy-fedleave-data-is-out-of-scope) and [removal brief](SC-legacy-removal.md) govern selected-store safety.

| ID | Owner decision | Adopted resolution |
| --- | --- | --- |
| A1 · “Any CLI use” boundary | Originally approved default-store adoption on CLI reads and writes, excluding metadata-only commands. | Superseded: no old-folder detection or adoption. Metadata-only use remains store-independent; explicit/MCP selections keep their normal behavior. |
| A2 · Safety on collision/failure | Originally approved native cutover and collision cleanup, conditional on exclusion and durability proof. | Superseded: no collision policy, warnings or cleanup. Retain checks and locks for the selected store. SC1-GATE-09 is retired, not passed. |
| A4 · Restore representation and notice | One dedicated screen with **OK**, once, only after verified apply that really staged defaults; no persistence, replay or Preferences-clearing lifecycle. This is a courtesy because a user might expect settings to accompany their data. Blank setup warns about nothing, so one acknowledgment is enough. Chose recommended byte-preservation **Option 1**. | Use SC3's in-memory acknowledgment screen and exact-request completion guard. Pass through the entire unchanged bare-ledger text or exact unchanged embedded-object spans. Keep the bounded reader, duplicate-key refusal and provenance checks; disclose and encode only genuinely changed imported content through SC2. |
| A5 · Windows newlines | “Write LF everywhere, keep everyone the same.” | SC2 writes LF on all platforms. Prior CRLF files stay untouched until normally edited and then use LF; no sweep or schema bump. |
| A6 · Product file access | Approved option (b): Android **Share leave year** → pick a year → raw JSON attachment in the Sharesheet → direct desktop/CLI import. Reverse: save the received file and pick it in Android Restore. Only the outbound Android feature is new. | Schedule the separate [Share leave year (bare ledger)](share-leave-year.md) milestone after SC2, using the same serializer. SC4 still takes exact committed bytes by test-only extraction; no product UI dependency. Keep the store private and Share backup an envelope. |

### Owner final decision (December 5, 2026)

The decision formerly recorded here is superseded. See the [current owner
decision](#owner-decision--december-5-legacy-fedleave-data-is-out-of-scope).

#### Manual desktop procedure

Retired; there is no supported procedure. This anchor is retained for dated records.
See [checkpoint 40 at `66dd5b0`](https://github.com/joshua-guthrie/use-or-lose/blob/66dd5b0498d9101b73c6464af0136423fd0e4595/android/specification/passdowns/40-sc1-owner-manual-migration-2026-12-04.md) for the superseded decision.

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
  and selected-store safety, COPY, fixture reference and
  platform matrix in `I19.md`. Update `android/specification/verification/acceptance-tests.md`
  and the parity matrix
  with the case IDs and evidence links. Obtain fresh independent review in the
  corresponding `android/reviews/code/Ixx.md` before closing any finding.
- Update `android/README.md` with the actual shared codec and Restore boundaries,
  verified fixture provenance and reproducible commands, and historical and
  loose-file gate coverage when those changes land. Keep desktop docs aligned
  with the selected-store contract. Record implementation evidence separately from
  planning decisions.

## SC0 contracts

Frozen December 2, 2026, and narrowed by the December 5 decision. These are
implementation and evidence contracts, not claims that any behavior has passed.
The [coder's SC0 control record](../../../passdown.md#storage-plan-sc0-control-record-december-2-2026)
at `e6a16f0` is the inherited baseline, not candidate evidence. SC0 pins the
selected-store safety baseline and SC2/SC3, not an adoption design.

### SC1 adoption intent and native proof

Superseded. The [original contract at `66dd5b0`](https://github.com/joshua-guthrie/use-or-lose/blob/66dd5b0498d9101b73c6464af0136423fd0e4595/android/implementation/briefs/storage-compatibility-plan.md#sc1-adoption-intent-and-native-proof)
is historical. The [removal brief](SC-legacy-removal.md) defines the selected-store checks.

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
| Desktop repo root and native CI | Full desktop pytest and `make check` per closeout commands; `.github/workflows/ci.yml` native `ubuntu-latest` (3.11) / `windows-latest` (3.13) pytest runs, with build revision, exact Python/deps, OS/filesystem and run IDs. Keep selected-store safety regressions. |
| Scratch release-source runs | Recheck v1.1.1 release tag, asset/installer build and revision against `installers/BUILD.txt` and released artifacts (`97d10bc…` is the recorded reference). Use separate empty builder outputs for release source and exact integrated commit: five stores, nine goldens, 17 defects and all historical pins. Record revision, import path, clock, command, per-file/tree SHA-256 and diffs. Run archive both ways with the supported desktop reference and candidate; list unavailable commands as capability limits, not passes. Keep original `7041ce9e…` generator attribution. |
| Android repo/packaged runner | JDK 21 / Python 3.13, clean `assembleDebug`, `testDebugUnitTest`, `lintDebug`, and `connectedDebugAndroidTest` on pinned Pixel 5/API 36 `fedleave_test`. Capture GEN and I04 recovery, REST review/apply faults and SC2 actual packaged open/edit/hash behavior. Record exact APK/build, ABI/API, profiles and reports. Clock for fixture comparison: `2026-01-16`, `America/New_York`; retain exact IDs and independent balance/rules expectations. Do not start the emulator during the owner's session without coordination. |
| Owner-installed Linux/Windows and physical handset | Four real GUI ↔ handset archive directions with native receiver/picker, and COPY-01/02/03 alternating raw ledger transfers/open/real edits on candidate plus compatible v1.1.1 open/edit. Test-only extraction from a verified disposable phone generation; never patch a live generation. Record revision, package/installer/asset identity and hash, OS/filesystem/device, actions/clock/IDs, SHA-256 of input, receipt, first open, edited and untouched files, and semantic comparison. Include cancellation/rejection, TalkBack/large-text acknowledgment and real receiver evidence. Signed same-package upgrade and reinstall/restore stay separately gated; no signing or publishing here. |

Keep archive and loose-file results separate. For new writes compare matching
operations on identical pre-edit bytes; for historical output keep raw-hash
and semantic results without applying SC2's new writer oracle retroactively.
Use synthetic data only. Evidence locations: I04 QA (GEN/recovery), I08 QA
(codec and cross-links), I17 QA (REST + mockups), I19 QA (selected-store safety, fixture,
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
| SC1 | Retired. The separate [removal brief](SC-legacy-removal.md) governs admission for the cleanup and selected-store safety tests. |
| SC2 | After Sol pins the SC2 test base, shared `dump_store_json` and the concrete equivalent CLI/bridge actions (same bytes, IDs and clock), coder may add just the literal/atomic and parity test plumbing above. Exercise device parity only against the clean APK with the shared encoder wired; record divergences, do not change the writer or historical fixtures. |
| SC3 | After I04/I17 and the reviewed SC2 codec are present on the pinned base, Sol pins the runnable planner/bridge and exact verified-completion seam (or typed test fakes for that interface), and approves the annotated mockup. Only then coder wires the approved Kotlin presentation/host state and REST cases; no planner, raw-byte provenance, commit verification or generation policy changes. |
| SC4 | Early oracle reproduction/harness runs only after release/asset/source identity is rechecked and run revisions are pinned against the SC0 control (`e6a16f0`); label them control. Candidate automation starts only after Sol pins the integrated selected-store, SC2 and SC3 revision and exact APK/desktop builds and hands off the evidence matrix. Owner handles installed runs/approval; gate closes only with all required candidate-bound interchange evidence and Sol review. Share leave year is separately admitted after SC2, not an SC4 dependency. |
