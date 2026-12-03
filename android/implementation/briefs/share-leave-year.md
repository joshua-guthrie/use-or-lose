# Follow-up scope · Share leave year (bare ledger)

**Product scope approved December 2, 2026 (A6). Schedule after SC2 lands.**
This is a separate small milestone, not part of SC0–SC4 execution or an SC4
prerequisite. The scope below is implemented only within the
[admitted boundary](#contract-and-admission--december-2-2026). No changes to
canonical storage or import behavior.
[Approval and SC4 boundary](storage-compatibility-plan.md#owner-sign-offs-answered-december-2-2026)

## Entry and year selection

- **Primary placement:** **Settings → Data**, directly beside **Share backup**
  (proposed order: Share backup, Share leave year, Restore backup). This is
  where users already transfer data; Calendar Share continues to mean the
  displayed month's PDF. No second entry on Calendar in this milestone.
- **Share leave year** opens a scrollable single-choice list of stored years
  from one verified Ready snapshot, newest first, labeled by leave year with
  actual start/end dates. No default selection or auto-handoff, even for one
  year. **Share** enables after selection; **Cancel** or Back returns to Data
  with focus on the action. The picker explains that the file includes one
  year's leave records and comments, not preferences, caches, or other years;
  use **Share backup** for a complete backup. A linked year may require its
  predecessor on the receiving store. No export on Empty or Recoverable;
  keep the existing recovery path authoritative.
- Bind the selection to the verified generation. If it changed before
  confirmation, reload the list and require a new confirmation. After capture,
  prepare only that immutable year's data. Show progress and allow cancellation;
  report preparation or chooser-launch failure with Retry. Discard obsolete
  callbacks after cancel or replacement. Dismissal/return from the Sharesheet
  returns to Data without replay.

## Attachment and scope boundary

Export the stored `leave_years/<year>.json` **object**, not a calculated report
or the Share backup envelope. Use the exact shared SC2 serializer through the
packaged bridge, without normalization or dropping compatible fields. An
already SC2-encoded ledger has matching attachment bytes; older representations
may differ in formatting only. No write to the source generation, and no
promise that this attachment is a forensic copy. SC4 instead extracts exact
committed bytes with test-only instrumentation/adb and does not exercise this
feature. SC3's unchanged Restore passthrough is also a separate byte contract.

Hand off one attachment named `use-or-lose-leave-year-2026.json` for 2026 via
native Sharesheet (`ACTION_SEND`, `application/json`, `EXTRA_STREAM`, temporary
read grant; no inline JSON). Reuse the existing FileProvider handoff with a
narrow cache scope, a unique internal directory per export so repeated shares
never overwrite an earlier URI, and a separate bounded retention policy fixed
before assignment. Close the file before handoff; never grant access to the
store itself. Offer any installed target Android advertises for JSON attachments
(e.g. email, Bluetooth, messaging); the app does not choose or filter receivers.

Starting anchors to recheck at intake: `MaintenanceSettingsScreen.kt` (Data
rows), `UseOrLoseApp.kt` (navigation/handoff), `ShareBackupViewModel.kt`
(verified snapshot and cancellation pattern), `ReportExporter.shareUri`,
`res/xml/file_paths.xml`, and the SC2 serializer. Desktop/CLI bare `import-data`
and Android bare-ledger Restore already support this shape on compatible
targets. Only Android's outbound action is new; SC3 independently enables
no-config first use on Empty. No changes to Share backup or app-private paths.

## Mockups and milestone acceptance

Before coding, add annotated editable-source mockups for the Data row, year
picker (one and multiple years), progress, unavailable/error and return states.
Update the Data/settings and navigation chapters, parity matrix and acceptance
list in the follow-up. Run the [visual and accessibility gates](../../specification/chapters/05-quality/05-02-quality-gates.md#compare-every-affected-gui-to-the-mockups)
on compact and regular screens with large text, TalkBack and light/dark themes.
The Sharesheet and receiver chrome are system-owned; capture the actual handoff.

| Proposed case | Acceptance obligation |
| --- | --- |
| `T-DATA-SHARE-YEAR-01` · selector and bytes | Use the pinned Calendar 2026 and linked History fixture inputs from SC0; verify selection with one and multiple years. Export 2026 and receive a single `use-or-lose-leave-year-2026.json` with JSON MIME and shared-codec bytes. Assert stored fields/IDs and absence of a wrapper, config, caches and other years. Hash the source tree before/after and check both URIs from two rapid shares of the same year. |
| `T-DATA-SHARE-YEAR-02` · supported round trip | Share from a handset to a real attachment receiver (exercise email save and an additional available target such as Bluetooth or messaging). Import the received file directly with existing CLI `import-data --input` on a disposable matching desktop store; verify the installed desktop import path too. Reverse: send a compatible desktop bare ledger, save the received file on the handset, and pick it in the existing Android Restore picker against a compatible store. Verify IDs, dates, balances and transfer hashes without hand editing or an envelope. Verify linked-year context is preserved, not bundled or inferred. |
| `T-DATA-SHARE-YEAR-03` · cancellation and failure | Cancel from the selector, preparation and chooser; test unavailable store, stale selection, cache/chooser failure, retry, rotation and late callbacks. Assert no unintended launch, store mutation or replay; rerun Share backup, Calendar PDF Share and Restore controls. |

Record candidate-bound JVM/connected results, screenshots, actual receiver bytes
and handset/desktop identities in the milestone QA report with fresh independent
review and a passdown. The [SC0 manifest and digests](storage-compatibility-plan.md#storage-generation-policy-and-permanent-regression-gate)
are the starting fixture references. The intake below pins the inputs and run
commands; it is not candidate evidence.

## Contract and admission · December 2, 2026

**Status:** A6 approved in `6ce8e8b`; bounded R2 coder work admitted, not implemented or verified. Pin production base `fb2fa7c50f7ddca8445616bacc26efef2907b4bf` (includes SC3 Restore wiring) with SC2 codec ancestor `f2825ab0cfba5ad793c0e6f5f871aa133160e8ef`. This brief, the accompanying chapters, and the editable `settings.json` boards are the governing intake revision. No SC4 or device dependency for starting the coder slice.

### Frozen export contract

- **Source and wire.** Use one immutable, verified `OpenResult.Ready.snapshot`. Call the new `leave_year_export` operation on `android/bridge/src/useorlose_maintenance.py::maintain` with `{"schema_version":1,"operation":"leave_year_export","year":2026,"files":{"leave_years/2026.json":"<stored JSON text>"}}`. Kotlin supplies `StorageSnapshot.files` as the relative-path → raw JSON string map; the bridge looks up only `leave_years/<year>.json`. Require an integer year 1–9998 (not a Boolean), an existing ledger, and valid shape via `useorlose.cross_year.read_snapshot_year`, with matching integer `leave_year`, supported schema (absent or 1), and valid ordered ISO `leave_year_start`/`leave_year_end`. The Ready snapshot already passed store validation. Do not validate or resolve the receiving store or the predecessor chain during export.
- **Result and bytes.** Success is `{"schema_version":1,"ok":true,"result":{"text":"<encoded ledger>"}}`; failure is `{"schema_version":1,"ok":false,"error":{"code":"…","field":"…","message":"…"}}` with no `result`. Use `INVALID_REQUEST` for malformed request fields, `INVALID_YEAR` for an out-of-range year, `MISSING_SOURCE_YEAR` for an absent ledger, and `INVALID_LEDGER` for invalid ledger data or encoding failure. Use `year` or `files` as appropriate for input fields and `leave_years/<year>.json` for missing/invalid ledger errors. Encode the parsed stored object with `useorlose.storage.dump_store_json`: insertion order, two-space indentation, ASCII escapes, finite numbers only, one terminal LF. No normalization, calculation, field filtering, ledger mutation, `result.files`, or other file contents. A SC2-encoded input yields the same attachment bytes; this is not raw-file extraction for SC4 or SC3 passthrough.
- **Typed adapter.** Add `suspend fun leaveYearExport(snapshot: StorageSnapshot, year: Int): String` to `core/MaintenanceBridge.kt`'s `MaintenanceRead`, implemented by `MaintenanceBridge` off main. Decode only a string `result.text`, unchanged; map the error envelope through existing `CoreError`, and reject a malformed response. Do not route this through the `MaintenanceResult(files, preview)` write-result shape.
- **Cache and handoff.** Add `<cache-path name="leave-year-share" path="leave-year-share/" />` to `res/xml/file_paths.xml`; keep existing `share/` (reports) and `backup/` separate and untouched. Write the text verbatim as UTF-8 with no BOM into `cacheDir/leave-year-share/<unique-export-id>/use-or-lose-leave-year-<year>.json`; write to a temporary file in that directory and close it before giving it the final name or issuing its URI. Use the existing `ReportExporter.shareUri` and `ReportExporter.chooser`: native `ACTION_SEND`, `application/json`, one `EXTRA_STREAM` content URI, the same URI in `ClipData`, temporary read grant only. No inline JSON, receiver filtering, directory grant, or exposure of the store directory.
- **Retention.** At most five export directories across all years, including the in-flight export. Serialize cache operations; before allocation, remove incomplete leftovers and evict all but the four newest complete entries. Order by an allocation ordinal in the directory name (one greater than the largest remaining ordinal, plus a UUID for unique identity), not wall time. Revoke read grants before deleting evicted attachments; if pruning fails, fail preparation rather than exceed the cap. Clean up this attempt on cancel before launch, preparation/launch failure, or discarded completion. On successful chooser launch, keep its copy even if the chooser is dismissed; do not purge on return or replace a previous URI when sharing the same year. Two rapid shares of one year get distinct, readable URIs. Only the new cache subtree is pruned; Android may also evict its cache.

### Frozen flow and tags

- `Loading → Picking`: call `StoreCoordinator.open()` from **Settings → Data → Share leave year**. From the single verified snapshot list canonical year paths newest-first as `ShareLeaveYearOption(year: Int, start: LocalDate, end: LocalDate)`, using the stored date bounds. Use accessible single-choice rows in a scrollable picker, no default even for one year. **Share** enables only after explicit selection. Empty or no eligible years → `Unavailable` with no Share; Recoverable follows existing recovery, never a saved-copy fallback or an export. Show the same cancellable progress while loading; a load failure offers **Retry** to load the list again.
- `Picking → Preparing`: **Share** reopens the store and compares the verified generation ID to the list's ID. On change, replace the list, clear selection, announce the change and require new selection and **Share**. Empty/Recoverable at recheck follow the same availability rules. On match, capture the reopened snapshot and export only that snapshot; later store changes cannot replace it. Show cancellable progress while rechecking/preparing. A preparation or launch failure shows `Error` and **Retry**; Retry is explicit, repeats the generation check for the same selection and uses a fresh attempt and file. If stale, it returns to unselected `Picking` instead.
- `Preparing → Handoff → Data`: only a resumed `UseOrLoseApp` host on the live route may claim the current prepared attachment, once. Claim and launch on main without suspension. Accepting the launch returns the underlying screen to Data, so dismissal or return restores focus to **Share leave year** with no replay or claim of delivery. **Cancel** or Back before launch returns to Data and restores that focus. Bind callbacks to the live route and a unique attempt token; invalidate on cancel, replacement or route exit and discard/clean up late artifacts. Keep live state across rotation, never persist or replay selection, tasks or launch events after return or process restart. If navigation restores a share route without a live session, pop it to Data.
- **Tags:** `share_year_row`, `share_year_picker`, `share_year_option_<year>`, `share_year_confirm`, `share_year_cancel`, `share_year_stale`, `share_year_progress`, `share_year_unavailable`, `share_year_error`, `share_year_retry`. Reuse `share_year_row` to assert focus on return; system chooser has no app test tag.

### Screen copy and mockups

The editable [settings boards](../../specification/artwork/mockups/settings.json) define the [numbered callouts](../../specification/chapters/03-reports-data/03-03-data-and-settings-screens.md#share-leave-year). Use **Share leave year** for the row, picker title and chooser title. Picker copy: “This file includes one year’s leave records and comments, not preferences, caches, or other years. Use Share backup for a complete backup.” and “A linked year may require its predecessor on the receiving store.” Use the action labels **Share**, **Cancel**, and **Retry**; use localized year and date bounds. Stale: “Leave data changed. Choose a year again.” Progress: “Preparing leave year…” Unavailable: “No verified leave years are available to share.” Preparation failure: “Couldn’t prepare the leave year.” Launch failure: “Couldn’t open the Sharesheet.” Return shows ordinary Data, not a success message.

### Admitted work (R2)

1. `ui/MaintenanceSettingsScreen.kt`: add the **Share leave year** row between **Share backup** and **Restore backup**; restore focus and preserve the Data caller on return.
2. `ui/UseOrLoseApp.kt`: add the detail route (`AppRoutes.SHARE_LEAVE_YEAR = "settings/share-leave-year"` in `ui/AppRoutes.kt`), one-shot chooser handoff and recovery/Back integration. Mechanical attachment preparation under `share/` may live in a new `LeaveYearAttachment.kt`; use the frozen cache path and existing `ReportExporter` helpers, without modifying existing shares.
3. New `calendar/ShareLeaveYearViewModel.kt` and `ui/ShareLeaveYearScreen.kt`: generation-scoped picker and progress, unavailable, error/retry and return behavior. Inject the read call as `suspend (StorageSnapshot, Int) -> String`, a verified opener, and attachment preparation/cleanup for JVM fakes. Start the state machine and UI against those seams; bind the callback to `MaintenanceRead.leaveYearExport` when Sol's adapter/provider slice lands. No Kotlin codec or production fake.
4. `android/app/src/main/res/values/strings.xml`: implement the exact copy above and reuse existing generic labels where equal.
5. New `calendar/ShareLeaveYearViewModelTest.kt` under `app/src/test`: no auto-selection, ordering and stored bounds, stale recheck/no launch, same-generation capture, Empty/Recoverable, preparation/launch error and Retry, cancel/replacement/late completion and cleanup, rotation/claim once/no replay.
6. New `calendar/ShareLeaveYearFlowTest.kt` under `app/src/androidTest`: stage `01` selector and attachment (MIME, name, stream/ClipData/grant, exact bytes and unchanged source, two rapid readable URIs and cache cap); stage `03` cancel/back/focus, unavailable/recovery, stale reselect, injected cache/launch failure, retry, rotation and no replay. Use existing disposable harnesses and synthetic inputs. Compile for later device execution; `02` real receivers and installed round trips stay manual, not an instrumentation substitute.

Kotlin paths 1–3 are under `android/app/src/main/java/com/westmouthbay/useorlose/`; test paths 5–6 use the equivalent test source sets/package. **Sol retains** the bridge contract and implementation slice (Python operation, thin Kotlin adapter and any interface-fake compile updates), FileProvider scope declaration, and review of bytes, grants, lifecycle and preservation. No worker changes to the shared codec, storage/coordinator, Restore/import, existing Share backup or PDF, fixtures, release or SC0–SC4. Escalate any needed change outside the listed surface. This intake changes none of that code or tests.

### Inputs and gates

Use the existing [Calendar 2026 manifest](../../qa/fixtures/calendar-2026.manifest.json) and [linked History manifest](../../qa/fixtures/history-fixture/history-2027.manifest.json), freeze Today to 2026-01-16 in `America/New_York`, and do not regenerate either fixture. The read-only host codec check at intake matched each listed stored-file SHA-256:

| Store under `android/qa/fixtures/` | Pinned tree digest | Expected attachment SHA-256 |
| --- | --- | --- |
| `calendar-2026/` | `03e9e1757f73015b356b900703a13a88390e854f274c7bce78bd2f9f00c7aea9` | 2026 `c361f5afac82c494876088e399940b8c04b58cadc50c21086e6f4191d000e2be` |
| `history-fixture/history-2027/` | `f888acc3aea0235570bc0a4c9729ed12ed537886ecfc82401b20d4ac2343959f` | 2026 `2c608cecbfa5b1bdbc83dcf39507d90d8c68aeb3d393b1fa1715189aa3562e44`; 2027 `3a436acef918c3fffac6e33b11197a4783eb522d4589f3ec211180f536427bb8`, linked to 2026 |

- Coder host gate from `android/`, JDK 21 and the root `.venv/bin` on `PATH`: `./gradlew :app:assembleDebug :app:testDebugUnitTest :app:lintDebug :app:assembleDebugAndroidTest`. Existing SC2 assembly/JVM/lint evidence is linked in the [SC2 handoff](storage-compatibility-plan.md#sc2-runnable-handoff--december-2-2026); it is not fresh evidence on this candidate. Sol's bridge slice separately exercises malformed/missing/wrong-year requests, legacy encoding and byte equality without changing fixtures.
- Later, with a device authorized: `./gradlew :app:connectedDebugAndroidTest`, including `ShareLeaveYearFlowTest` and existing `ShareBackupFlowTest`, `MonthReportShareTest`, `RestoreFlowTest`, and `CalendarScreenTest.calendarShareOpensTheSharesheetWithTheRenderedMonthPdf`. `T-DATA-SHARE-YEAR-02` uses `use-or-lose import-data --input "$received" --data-dir "$disposable_matching_store"` (matching settings and required predecessor, no destination ledger for the imported year), installed desktop Import, and the existing Android Restore picker, checking receiver/transfer hashes, IDs, dates, balances and predecessor context. Record exact installed build and target identities; capture native handoff plus compact/regular, large text, TalkBack, light/dark comparisons.
- Close only with [acceptance 01–03](../../specification/verification/acceptance-tests.md#share-leave-year-acceptance) evidence in `android/qa/reports/share-leave-year.md`, fresh independent review in `android/reviews/code/share-leave-year.md` and a candidate passdown. No additional product decision blocks coding; handset/receiver and installed-build evidence is pending, not accepted by intake.
