# Android final-candidate review dispositions

December 1, 2026. Applies to the review of `2fe230d` and the planning base
`80e99b578ad3e14ae6592a97aabe500407adf8a4`. The original review verdicts
describe their pinned revision. Closing a finding requires a retest and
an independent review of the candidate that fixes it.
[Final verdicts](../../../passdown.md#independent-android-final-candidate-review-november-30-2026)

## Repair in dependency order

| Order | Disposition and acceptance boundary | Findings | Implementation entry |
| --- | --- | --- | --- |
| 1 | Verify generations, reject writes while recovery is unresolved and reopen a verified candidate through the actual app entry point. Retest both sides of publication. | I04-FC01 | [Private store recovery](I04-recovery-hardening.md) |
| 2 | Bind setup and Force Balance to the reviewed generation. Extract one planning implementation for carryover and full-chain reconciliation. Test 230 h linked carryover, 27-period default, unchanged source bytes and all successors. | I06-FC01, I07-01/02/03, I10-01/02 | [Reviewed ledger writes](I06-I10-reviewed-ledger-writes.md) |
| 3 | Correct backup MIME and snapshot identity, then exercise a packaged full restore on Empty or Ready. Preserve the reviewed token across plan and apply and refresh Calendar after commit. | I16-01/02, I17-01/02/03/04 | [Backup and restore](I16-I17-backup-restore-follow-up.md) |
| 4 | Adopt the desktop default directory with approved activation and failure rules, repair fixture regeneration and preserve historical and release oracles. Confirm applicability of an Android old-package transfer. | I03-FC01, I04-FC02, I19-03 | [Upgrade and parity](I19-storage-upgrade-and-parity.md) |
| 5 | Authorize supported Add entry choices independently of existing groups. Keep denied/cancelled rows intact. Bind History correction/deletion to the reviewed selection and make descriptive action paths reachable. Run full acceptance on empty day, mixed rows, date-boundary rejection and destructive-review staleness. | I08-01/02, I09-01/02/03 | [Day editing](I08-day-editing.md) · [History](I09-history-and-corrections.md) |
| 6 | Restore shared parental and rules validation on the normal edit path. Verify additional manual FMLA acknowledgment, duplicate PPL rejection, validated policy changes, exact preserved fields and defaults. Close the write-serialization contract decision alongside the editing parity work. | I08-03, I12-01/02 | [Parental and preferences](I12-parental-and-preferences.md) · [Storage format design](../../specification/detailed-design/DD-I04-01-storage-compatibility.md#portable-formats) |
| 7 | Split payroll, data check, and legacy repair from display, help and reminder work. Reuse the verified-generation guard for repair. Resolve the affected year and parental config for validation. Complete extension confirmation and once-per-day reminder behavior with the actual thresholds. | I11-01/02, I18-01/02/03 | [Expirations](I11-expirations.md) · [Settings and Data](I18-settings-data.md) |
| 8 | Finish approved Reports routes and source drill-down. Show both Today and full-year results, deliver the chart families, and restore filters and accessibility on return. Render the Calendar month PDF in the approved landscape layout. Bind the on-screen month and immutable share artifacts to the same selection. | I13-01/02, I14-01/02, I15-01/02 | [Initial reports](I13-initial-report-families.md) · [Report cases and handoffs](milestone-inputs.md) |
| 9 | Wire the existing Today rollover transition to the production lifecycle. Route both picker Back actions through cancellation. Check the final month, cutoff and focus restoration. Exercise every approved Settings and Reports destination and Back. | I05-01-FC01, I05-02-FC01, I05-03-FC01, I19-02 | [Calendar brief](I05-calendar.md) · [I19 review](../../reviews/code/I19.md#findings) |
| 10 | Rehearse the repaired exact candidate in the release matrix. Attach candidate-bound handset, 16 KB, TalkBack/large text, visual, receiver, upgrade and Linux/Windows GUI evidence. Bind the eventual I20 manifest to an exact approved build, track and signing record. | I01-FC01, I02-FC01, I19-01, I20-01/02 | [Device matrix](../../specification/chapters/05-quality/05-01-developer-setup-and-testing.md#test-devices-and-api-levels) · [Release draft](../../deliverables/0.1.0-test-draft.md) |

The first four rows have scoped implementation drafts. Rows 5–9 use the
existing approved acceptance requirements and need bounded briefs when
selected. Report scope reductions, replacement of a required path, and
desktop/Android format changes need approval in the governing spec.

## Questions at the December 1 review (superseded)

| Decision | Recommended disposition |
| --- | --- |
| What starts desktop default-path adoption | First ordinary GUI session or CLI data mutation. Read-only CLI queries and previews resolve a sole legacy default without moving it. Approve an explicit exception if those reads must perform adoption. |
| First-use legacy restore without config | Disclose and stage the existing blank-setup config defaults in the restore review. Keep imported dates and historical recorded policy authoritative and leave unknown prior coverage unknown. |
| Physical write serialization | Keep CLI bytes stable. Confirm whether Android should use the same codec for modified ledgers or whether canonical comparison of the modified content meets the owner policy. Continue exact hash assertions for untouched data either way. |
| Data in previous Android test packages | Confirm whether any old `com.westmouthbay.fedleave` installation has records to carry forward. Source history shows the app ID and private path changed together. Inventory determines whether an explicit cross-package data transfer is needed. |

## Owner decisions (answered December 2, 2026)

All four decisions and the brief's follow-up sign-offs are answered. The owner
approved the [storage-compatibility implementation plan](storage-compatibility-plan.md)
on December 2, 2026. **Next step:** planner-led [SC0](storage-compatibility-plan.md#sc0--freeze-the-contract-and-test-baseline)
freezes the governing docs, interfaces and baseline; coder can begin its admitted
test-only starter slice. [Approval record](../../specification/passdowns/32-storage-compatibility-approved-2026-12-02.md)

1. **Default-path adoption trigger.** Every CLI command that touches the default
   store — read or write — attempts adoption first, as does the first ordinary
   default-store GUI session. Metadata-only help, version, discovery and
   store-independent update checks stay read-only and do not adopt. In ordinary
   verified collisions use new and remove old without merging; adopt material
   legacy data instead if new is empty, including scaffold-only. Preserve and
   warn on a failed or unsafe move; start on new only when safe, with the
   protection and fallback-write rules in SC1. Require native Linux/Windows
   proof and the approved resolver, trigger, collision, failure and byte matrix.
2. **First-use legacy restore without a config.** Stage the blank-setup
   config defaults in the Restore review (not applied silently). After
   a verified apply that actually staged defaults, show one dedicated
   acknowledgment screen explaining that the file had no saved settings and
   pointing to Settings → Preferences. The user taps **OK** to continue to
   Calendar; the screen is not persisted or replayed and a Preferences visit
   is not required. Imported dates, accruals, balances and recorded policy
   stay authoritative; unchanged bare text or embedded object spans pass
   through verbatim, and only genuinely changed content is re-encoded and
   disclosed. Uncovered coverage (e.g. FMLA history) stays unknown. Test exact
   staging and passthrough, config-bearing controls, and the JVM/device
   acknowledgment flow.
3. **Physical write serialization — Option A.** The Android bridge
   serializes modified ledgers through the exact same shared serializer as
   the desktop CLI so every platform writes byte-identical LF JSON; owners
   copy `.json` files between Android and desktop in any order. Untouched
   files keep exact-hash assertions. The brief must include a direct
   file-copy interchange test (copy ledgers each direction; both apps open
   and edit them). SC4 extraction stays test-only; the owner-approved Android
   [Share leave year](share-leave-year.md) Sharesheet action is a separate
   milestone after SC2.
4. **Previous Android package data.** The old `com.westmouthbay.fedleave`
   package was never installed anywhere (it could not run by then), so no
   cross-package data transfer is needed and the item is closed.

## Baseline record

- At the pinned source on December 1, the focused desktop run passed
  128 tests from `test_config_default_data_dir.py`, `test_storage_safety.py`,
  `test_datastore_locking.py`, `test_leave_year_creation_carryover.py`,
  `test_carryover_status.py`, `test_read_api.py`, `test_export_import.py`,
  `test_import_merge.py` and `test_parental_properties.py`, using
  `QT_QPA_PLATFORM=offscreen .venv/bin/python -m pytest -q`.
- Android ran `./gradlew --no-daemon --offline :app:testDebugUnitTest --rerun`
  on JDK 21 and Gradle 8.14.3. All 60 tests passed. Device and GUI results
  remain tied to their earlier candidate records.
- A JVM probe used the compiled coordinator and the pinned synthetic
  Calendar fixture plus the History successor in a disposable directory.
  After deleting the active generation's 2027 ledger, it opened Ready
  with the original two-year ID and one remaining ledger. After a malformed
  pointer forced Recoverable, null-base publish returned Published and
  removed the damaged second generation. The first change must reverse
  both results without touching either input directory during open.
- A Linux default-path probe set `XDG_DATA_HOME` to a disposable directory
  containing only the pre-rename `fedleave` root. `years --json` returned
  an empty list by default. The same command with explicit `--data-dir`
  returned valid 2026 and 2027. This confirms the first-run data gap.
- CLI archive exports from the 1.0.0, 1.1.0 and 1.1.1 release source
  trees each imported into the I20 CLI. The I20 export imported into
  all three release sources. Parsed canonical objects matched the
  two-year fixture, including cached holidays and a synthetic additive
  field containing Unicode and fractional hours. The installed GUI and
  Android receiver runs remain open.
- The previous host evidence gives packaged restore outcomes and exact
  parity examples. [Candidate verification](../../reviews/code/I19.md#candidate-verification)
