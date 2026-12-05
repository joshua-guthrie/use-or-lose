# Use or Lose — independent code review

| Item | Review record |
| --- | --- |
| Date | December 5, 2026 |
| Reviewer | Sol 6.2 |
| Revision | `master` and checkout HEAD at `b5eec3a3ab155606cd319b053c0ea5e656ed435e` (`b5eec3a`) |
| Verdict | **Fail — fix and re-review before release.** Separate device, native Windows, and installed-release gates remain unverified. |
| New findings | **0 Critical · 5 High · 5 Medium · 1 Low · 0 Info** |

## Scope, method, and evidence

This is a repository-wide, risk-weighted source review. I traced accounting and data changes from entry to validation, review, locking, save, and recovery. I compared the resulting code with the architecture, Android developer README, latest passdown, selected-folder and row-6 briefs, and the dated records in `android/reviews/code/`. The review covered:

- **Shared Python and CLI:** transaction eligibility, ledger math, accruals and pay periods, carryover and reconciliation (refreshing generated openings and carried leave from prior years), day and parental writes, accounting settings, the JSON encoder, file locks, folder selection, the read facade, planning, import/export, and recovery. Also traced MCP tool discovery, argument and policy checks, and child-process execution.
- **Desktop:** Calendar startup, preferences, subprocess routing and write identity; edit, backup and restore dialogs; Analytics, What-if Planner and comparison read paths; common and stand-alone chart entry points, month-report graphics, PDF/PNG output, and bundled Help.
- **Android:** Kotlin host, Compose routes, screen state and accessibility semantics; setup, day editor, History, maintenance, Preferences, reports and sharing; all four Python adapters (`probe`, `creation`, `editing`, `maintenance`); `prepareBridgePython`; and the coordinator for private data. A *generation* is one complete saved version of the data, identified by hashes of its files; a small pointer file names the active one.
- **Build and tests:** source CI, manual Distribution, Linux and Windows installer source, the build wrappers and helpers, `Makefile`, package/entry-point metadata, host tests and the Android JVM test design. Depth was greatest at the write, recovery, and release boundaries; this was not a proof of every arithmetic or rendering branch.

**Observed on Linux, Python 3.13.7, from this checkout:**

- Ruff lint passed for `src`, `tests`, `installer`, `scripts`, and `android/bridge`; Ruff format check passed for the 241 files under `src`, `tests`, `installer`, and `scripts`. Both Linux installer copies passed `bash -n` and were byte-identical. No removed old-folder control names found in the audited production paths. Active environment variable names and historical fixture provenance are not evidence of old-folder handling.
- **225 passed** with offscreen Qt: `test_default_store`, `test_datastore_locking`, `test_storage_safety`, `test_cross_year_reconciliation`, `test_import_merge`, `test_parental_write_check`, `test_accounting_settings`, `test_android_parental_write_parity`, `test_android_settings_parity`, `test_android_store_codec_parity`, `test_android_restore_bridge`, `test_mcp_execution`, `test_mcp_policy`, and `test_gui_backend`.
- **156 passed** in a second offscreen host run: `test_accruals_pay_period`, `test_read_api`, `test_export_security`, `test_export_import`, `test_android_historical_storage`, `test_android_history_bridge`, `test_android_leave_year_export`, `test_gui_preferences_and_balances`, `test_release_packaging`, and `test_windows_installer`. The last file was a Linux host run, not an NSIS install.
- Small checks on synthetic data confirmed lost edits after reconciliation recovery, the ordinary Calendar backend save without review identity, and the two accounting outcomes marked **host-observed** below. No personal data was used. Findings not so marked are source conclusions, not runtime results.

The parity tests are strongest where they check actual encoded bytes against independent expected data and check that untouched files keep their hashes. `tests/test_android_store_codec_parity.py` and `tests/test_android_restore_bridge.py` separately cover new encoding and byte-preserving restore. The parental/settings Python tests exercise the shared planners and bridge; the JVM design also feeds the production Kotlin decoders from the generated Python subset via `python -I` (`android/app/build.gradle.kts:43–50`, `android/bridge/tests/row06_host_bridge.py:21–49`). That is stronger than a fake response, but neither that design nor this Python run constitutes on-device bridge evidence. The selected-folder tests have specific gaps below.

## Critical

None found in this review.

## High

### CR-H01 — Reconciliation recovery can discard a later successful edit

**Where:** [`src/useorlose/locking.py:249–262`](../src/useorlose/locking.py#L249), [`src/useorlose/parental.py:620–629`](../src/useorlose/parental.py#L620), [`src/useorlose/cross_year.py:933–969`](../src/useorlose/cross_year.py#L933).

An interrupted multi-year reconciliation leaves a *recovery journal*, a file that records the prior state for rollback. The command boundary blocks pending backup imports, but does not block ordinary writes when the reconciliation journal exists. The non-parental save path skips the check too. **Host-observed:** with a pending journal on a disposable store, an ordinary annual-use `add` succeeded and wrote one new row. Recovery then restored the older ledger and removed the newly saved row. Recovery also re-encodes stored objects rather than restoring their original bytes; the current test compares parsed objects, so it misses changes to formatting or line endings ([`tests/test_cross_year_reconciliation.py:243–271`](../tests/test_cross_year_reconciliation.py#L243)).

**Disposition — planner:** Centralize pending-operation checks inside the transaction boundary. Block saves that could conflict with either recovery, while retaining an explicit route to the correct recovery action. Store and restore original bytes for new journals, with an explicit compatibility decision for already pending journals. Extend the interruption test to try an ordinary edit before recovery, assert no new backups or ledger changes, and check exact restored bytes on a noncanonical-but-supported input.

**Dispositions landed** — fixed on the working tree, commit pending. Datastore transactions check both journals under their leaf locks; only the matching recovery can proceed (`carryover-reconcile --recover` no longer needs `--year`; `import-data --recover` is unchanged). If both journals exist, neither automatic recovery is safe. New reconciliation journals record original bytes; an unversioned journal still restores its saved JSON objects by re-encoding, so it cannot promise byte identity. `test_cross_year_reconciliation.py` and `test_import_merge.py` exercise interrupted transactions, refusal without new backups or ledger changes, correct recovery, and exact CRLF restoration; the reconciliation suite also covers old journals.

### CR-H02 — Calendar can overwrite an edit made after an ordinary day review

**Where:** [`src/useorlose_gui/main_window.py:2010–2046`](../src/useorlose_gui/main_window.py#L2010), [`src/useorlose/commands/transactions.py:105–114`](../src/useorlose/commands/transactions.py#L105), [`src/useorlose/commands/transactions.py:134–167`](../src/useorlose/commands/transactions.py#L134).

The CLI returns a review ID and timestamp for ordinary previews, but Calendar sends them back only when the parental overlap question appears. The folder-identity safeguard detects a replacement folder, not edits inside the same folder. **Host-observed via the real adapter and CLI:** previewing 3 hours of annual use produced no question; after a separate save of 5 hours, the ordinary save of the previewed 3 hours succeeded and replaced the intervening entry. The existing Qt stale-review regression exercises the overlap-question branch, not this branch ([`tests/test_parental_gui.py:204–223`](../tests/test_parental_gui.py#L204)).

**Disposition — coder:** Send the returned review ID and timestamp on **every** reviewed Calendar save; send acknowledgment only after an explicit Yes. Fail closed on a missing or invalid review response and offer a fresh preview on `STALE_REVIEW`. Test the ordinary stale case with a real backend and assert the newer ledger and backup set remain untouched. Preserve unreviewed direct CLI calls as a separate contract.

### CR-H03 — Backup export can replace the files it is backing up

**Where:** [`src/useorlose_gui/main_window.py:2207–2218`](../src/useorlose_gui/main_window.py#L2207), [`src/useorlose/locking.py:220–243`](../src/useorlose/locking.py#L220), [`src/useorlose/locking.py:255–258`](../src/useorlose/locking.py#L255), [`src/useorlose/commands/data.py:300–326`](../src/useorlose/commands/data.py#L300). Compare the report guard at [`src/useorlose/exporting.py:20–26`](../src/useorlose/exporting.py#L20).

The backup save dialog passes through the chosen JSON destination. The CLI reads the store, then replaces that destination with the archive. It does not reject a destination that is itself a live ledger or settings file. A valid default-session stamp answers “is this still the same folder?”, not “is this a safe filename?”. Saving over a ledger would replace a canonical year file with an archive-shaped object, without making a separate original-file backup. In-store export also goes through the shared read-lock path, not the exclusive file lock used for ordinary mutations.

**Disposition — planner:** Prefer requiring backup destinations outside the selected folder, as for report output. If the owner needs in-folder exports, define permitted destinations that cannot replace live data or coordination files, and use the writer lock. Enforce the chosen rule in the CLI; Qt should present it clearly. Test refused destinations and unchanged source hashes, plus a successful external export and stale default-session behavior.

**Dispositions landed** — fixed on the working tree, commit pending. CLI and Qt share the destination guard; a backup must be outside the selected data folder, including when a link resolves into it. Calendar prompts for an external location and its default-session stamp must still match the backup source. The archive format did not change. `test_export_import.py` checks in-folder and aliased refusals, unchanged file hashes, a successful external archive, and refusal of a stale session after a real folder replacement.

### CR-H04 — Windows setup recursively deletes an unverified destination

**Where:** [`installer/windows/UseOrLose.nsi:48–51`](../installer/windows/UseOrLose.nsi#L48), [`installer/windows/UseOrLose.nsi:63–84`](../installer/windows/UseOrLose.nsi#L63), [`installer/windows/UseOrLose.nsi:129–140`](../installer/windows/UseOrLose.nsi#L129). The workflow smoke uses only the normal Program Files location ([`.github/workflows/distribution.yml:119–145`](../.github/workflows/distribution.yml#L119)).

The installer offers a destination-choosing page, starts with elevated permissions, and recursively removes the chosen install directory before copying files. No ownership or emptiness check precedes the removal. The uninstall path also recursively deletes its entire install directory. A mistakenly selected nonempty directory, or unrelated files added under a customized install directory, can be deleted. This is a source finding; no Windows installer was run.

**Disposition — planner:** Define an owned application directory boundary. Refuse unowned nonempty destinations before changing anything, and remove only installer-owned payload on upgrade/uninstall. Have the owner approve the custom-path behavior; verify real Windows clean install, upgrade, refusal, uninstall, and unrelated-file preservation before publishing.

**Dispositions landed** — fixed on the working tree, commit pending; **source-verified only**. The elevated installer now supports only the normal Program Files path and refuses custom overrides or an unowned nonempty destination. A machine registry ownership value plus the registered path identifies installations made by the new setup; legacy unmarked installs are not upgraded in place or auto-uninstalled. The package generator compiles exact install/delete lists from that build's bundle, and upgrade uses the previous owned uninstaller so obsolete payload is removed without recursive deletion. Unrelated files remain, including under `_internal`; a collision with new payload is refused rather than overwritten, though the prior owned payload may already have been removed. Host tests cover manifest membership, path refusal rules in the source, and unsupported names. Distribution's native smoke steps now require clean install, same-package upgrade, preservation, uninstall and unowned nonempty refusal at the normal location; those steps were not run here. Owner decision still open: whether to support custom destinations or offer any separately reviewed compatibility flow for unmarked installations.

### CR-H05 — A valid precision preference can make previously valid parental records unsavable

**Where:** [`src/useorlose/accounting_settings.py:129–134`](../src/useorlose/accounting_settings.py#L129), [`src/useorlose/accounting_settings.py:252–295`](../src/useorlose/accounting_settings.py#L252), [`src/useorlose/parental.py:380–405`](../src/useorlose/parental.py#L380), [`src/useorlose/parental.py:545–556`](../src/useorlose/parental.py#L545), [`src/useorlose/importing.py:768–775`](../src/useorlose/importing.py#L768).

The setting is the unit for entering hours, such as a quarter-hour. Preferences accepts a change from `0.25` to `0.5` without rewriting history, but later validation checks **every** parental row against the new unit. **Host-observed:** a store with a valid quarter-hour Family and Medical Leave Act (FMLA) entry accepted the half-hour preference; adding an unrelated annual-use row to that year then returned `INVALID_PARENTAL_HOURS`. The same whole-year calculation is used during import validation. The application can accept settings that strand a previously valid ledger without identifying the cause at the settings review.

**Disposition — planner:** Decide with the owner whether the new unit applies only to new or materially corrected records, or whether incompatible changes must be refused at settings review. Apply that decision consistently to save, validation and interchange. Do not round history. Add a combined settings → ordinary edit → backup/restore test, not just separate tests of allowed settings and parental writes.

**Dispositions landed** — fixed on the working tree, commit pending. Implemented owner option 1: the parental save planner checks the increment only for a new entry, changed date/category/direction/hours, or reactivated entry. State validation, carryover and import still check the accounting rules, but do not impose the current entry increment on saved or imported history. No rounding or historical precision rewrite. `test_accounting_settings.py` changes quarter-hour to half-hour, saves an unrelated entry, checks off-increment new and corrected entry refusal, validates, exports/restores, and restores settings over retained history.

## Medium

### CR-M01 — A forecast uses the base rate for a missing future accrual

**Where:** [`src/useorlose/ledger.py:199–217`](../src/useorlose/ledger.py#L199), [`src/useorlose/ledger.py:324–348`](../src/useorlose/ledger.py#L324), [`src/useorlose/ledger.py:413–439`](../src/useorlose/ledger.py#L413), [`src/useorlose/read_api.py:318–330`](../src/useorlose/read_api.py#L318). A supported source of ledgers without pre-seeded accrual rows is the WMS import skeleton ([`src/useorlose/wms_import.py:319–352`](../src/useorlose/wms_import.py#L319)).

The forecast adds fallbacks for future pay periods lacking stored automatic accrual rows, but uses the original annual and sick rates instead of the rates effective on each accrual date. **Host-observed:** a synthetic period with base annual rate 6 and an effective rate of 8 projected 6. The forecast can disagree with a later calculation for the same period after the accrual is computed. This is limited to missing projected accrual rows, not every seeded ledger or every year-end command.

**Disposition — planner:** Reuse the date-effective rate resolver for missing future rows and retain the existing no-double-count guard. Compare a projection with the corresponding realized period for both categories, including a zero base rate, a later change, and a period already represented by a stored row.

**Dispositions landed** — fixed on the working tree, commit pending. Forecasts use the same effective rates as realized accruals for missing future rows and continue to count stored automatic rows exactly once. `test_accruals_pay_period.py` compares both categories between forecast and realized balances over three sparse periods.

### CR-M02 — Android Preferences is not bound to the saved version it displays

**Where:** [`android/app/src/main/java/com/westmouthbay/useorlose/calendar/PreferencesViewModel.kt:111–149`](../android/app/src/main/java/com/westmouthbay/useorlose/calendar/PreferencesViewModel.kt#L111), [`:250–289`](../android/app/src/main/java/com/westmouthbay/useorlose/calendar/PreferencesViewModel.kt#L250), [`:338–371`](../android/app/src/main/java/com/westmouthbay/useorlose/calendar/PreferencesViewModel.kt#L338), [`android/app/src/main/java/com/westmouthbay/useorlose/calendar/PreferencesScreen.kt:187–203`](../android/app/src/main/java/com/westmouthbay/useorlose/calendar/PreferencesScreen.kt#L187).

The form stores values but not the generation they came from. Review silently opens a fresh generation and applies the old draft to that one. The final compare-and-save correctly protects against changes **after** review; it does not catch a change between form load and review, which [row 6B](../android/implementation/briefs/row-06-parental-and-preferences.md#6b-caller-inventory-and-wire-contract) requires. The preview response also has no request check, and the Review button stays active during loading, so a delayed response can present an older draft. On stale save the form goes back without reloading its field values.

**Disposition — coder:** Keep form fields and their generation together. On store change, reload fields, preserve dirty intent, and require a fresh review. Give each request an identity and disregard obsolete results; prevent competing Review and Save actions while busy. Add JVM barriers for both generation-change windows, a changed draft during preview, and a second confirmation.

### CR-M03 — Interactive `validate` can write while holding a read lock

**Where:** [`src/useorlose/locking.py:187–210`](../src/useorlose/locking.py#L187), [`src/useorlose/locking.py:135–158`](../src/useorlose/locking.py#L135), [`src/useorlose/commands/data.py:580–589`](../src/useorlose/commands/data.py#L580).

`validate` without `--apply` is classified read-only. On a terminal, however, declining or accepting automatic fixes is interactive; accepting calls `write_json` under the shared read lock, or with no per-store lock file if none exists. The Linux default-folder directory lock masks some overlaps, but not arbitrary custom folders. With concurrent use, an interactive repair can write a file computed from an obsolete read. The GUI's JSON validation and MCP's noninteractive execution are not the interactive branch.

**Disposition — planner:** Keep read-only validation read-only; either require explicit `--apply` or move interactive apply into its own revalidated writer transaction, without holding a lock across a prompt. Use a deterministic test in a custom folder that changes a ledger between review and acceptance and verifies the intervening edit survives.

**Dispositions landed** — fixed on the working tree, commit pending. Plain `validate` never prompts or saves. Explicit `--apply` starts its own writer transaction and recomputes fixes from current files. `test_cli_validate.py` makes an intervening edit after the stale read in a custom folder, supplies an implicit Yes, verifies no write or backup, then verifies explicit apply retains the newer hours. MCP still requires write permission for `--apply`; its recorded catalog reflects the intentional CLI metadata changes.

### CR-M04 — The new selected-folder tests do not enforce key parts of SR-01–06

**Where:** [`tests/test_default_store.py:45–102`](../tests/test_default_store.py#L45), [`:112–146`](../tests/test_default_store.py#L112), [`:198–223`](../tests/test_default_store.py#L198), [`:243–260`](../tests/test_default_store.py#L243), [`tests/test_gui_backend.py:413–420`](../tests/test_gui_backend.py#L413).

The purported contention test locks the **parent** as its argument; the helper does nothing unless the argument is a current store leaf named `use-or-lose` ([`src/useorlose/default_store.py:129–135`](../src/useorlose/default_store.py#L129)). Immediate success also satisfies its assertion. The “reads and writes” sentinel test only reads and does not flag enumerating the parent itself; the store-independent test patches the GUI selector, not the CLI gate. The real Calendar case covers first creation and reuse, but the refusal case only removes the old folder temporarily and checks its file exists on return. It does not test a competing replacement, original and replacement hashes, import apply/recover, or inside/outside export behavior. The existing per-store concurrency tests are valuable, but do not supply these oracles.

**Disposition — coder:** Use a two-process ready/release barrier at the actual current-folder lock. Require a deterministic wait or exact exit 75 as appropriate. Assert no former-name probes or parent scans on both read and first writes, and test metadata against the real gate. Use distinct real-backend folder identities, hash assertions, and import/recover/export cases for SR-06. Keep Windows permission and junction checks as separate native evidence.

### CR-M05 — Distribution can label new installers with an older source tag

**Where:** [`.github/workflows/distribution.yml:41–54`](../.github/workflows/distribution.yml#L41), [`:279–285`](../.github/workflows/distribution.yml#L279), [`:317–346`](../.github/workflows/distribution.yml#L317).

If a requested version tag already exists, the workflow skips tag creation without comparing its commit to the build commit. `gh release create --target` does not retarget an existing tag. A tag with no published release can therefore get installers from one commit and source downloads from another, while `BUILD.txt` advertises the build commit. Also, `make_release` alone can enter the publish job with a generated development version, contrary to the documented validation-only behavior for a blank release version. No dispatch was performed.

**Disposition — planner:** Validate the release request before building: require an explicit release version to publish and refuse an existing tag pointing at any other commit. Verify tag and artifact identity before advancing the build pointer. Have the coder add local or mocked checks for both refusal cases; actual distribution remains owner-gated.

**Dispositions landed** — fixed on the working tree, commit pending. Metadata rejects a publish request without an explicit version and rejects a conflicting remote tag (including annotated tags) before either platform build. Release checks the same commit again without moving an existing tag, verifies both build receipts and checksums, and verifies the remote tag and published asset digests before updating `BUILD.txt`. `test_release_packaging.py` exercises both refusal cases and mismatched artifact/asset identity locally. No dispatch or publication.

## Low

### CR-L01 — Android Preferences hides imported rules that explain the editable switches

**Where:** [`src/useorlose/accounting_settings.py:77–99`](../src/useorlose/accounting_settings.py#L77), [`android/bridge/src/useorlose_maintenance.py:315–344`](../android/bridge/src/useorlose_maintenance.py#L315), [`android/app/src/main/java/com/westmouthbay/useorlose/calendar/PreferencesViewModel.kt:416–427`](../android/app/src/main/java/com/westmouthbay/useorlose/calendar/PreferencesViewModel.kt#L416), [`android/app/src/main/java/com/westmouthbay/useorlose/calendar/PreferencesScreen.kt:231–287`](../android/app/src/main/java/com/westmouthbay/useorlose/calendar/PreferencesScreen.kt#L231).

The shared settings response includes a read-only view, but the screen only consumes the editable fields. Users can switch expiration on or off without seeing the saved duration and whether it warns or forfeits; the view also omits an imported FMLA weekly-hours override. The raw settings are preserved; the deficiency is what the user can inspect, not that the app overwrites them.

**Disposition — coder:** Render the allowed read-only policy values in plain language next to the affected controls. Do not offer unsupported edits or expose unrelated settings. Add an imported-duration/action and weekly-hours override case to assert both presentation and preservation.

## Findings from prior reviews: verified landed or retired

“Verified landed” here refers to code present at this HEAD, with host corroboration only where stated. It is not retroactive device acceptance. Prior findings are not counted above.

| Prior record | Present at `b5eec3a` |
| --- | --- |
| I03-FC01; I04-FC01 | Fixture regeneration now has an archived Git source and documented revision pin (`android/qa/fixtures/build_calendar_fixture.py:85`, `android/README.md:145–153`). The Android coordinator verifies saved files against the generation identifier, blocks writes while recovery is pending, and offers an explicit recovery choice (`StoreCoordinator.kt:44–53,171–214`, `UseOrLoseApp.kt:129–145`). This is not a new fixture-generation or device fault test. |
| I05-01 F1/F2 and I05-02/03 repairs | The date-advance transition itself preserves a browsed month; malformed year/period metadata is parsed without the original crash path (`CalendarViewModel.kt:261–281`, `CalendarUiState.kt:38–70`). The Calendar list includes visible event descriptions and keys its loading state (`CalendarScreen.kt:214–235,893–905`). The picker has its narrow-list branch and system Back cancellation (`BalanceDatePicker.kt:94–96,144–182`). These checks do not close final lifecycle, toolbar Back, visual, or TalkBack dispositions. |
| I06-FC01; I07-01/02/03; I10-01/02 | Setup binds review to the saved generation and Today; carryover uses the explicit predecessor chain and canonical period count unless overridden. Reconciliation carries an updated successor into the next step of its plan. Force Balance is tied to the reviewed generation (`SetupViewModel.kt:192–259,391–418`, `useorlose_creation.py:163–189`, `cross_year.py:829–904`, `MaintenanceViewModel.kt:374–404`). Full-chain CLI/bridge comparison passed in the focused run. |
| I08-01/02/03; I09-01 and parts of I09 follow-up | Add choices do not depend on existing entries; inactive rows stay out of group replacement. The common encoder is used for new writes. History checks the reviewed generation, and the shared date correction validates the canonical stored bounds (`useorlose_editing.py:143–179,197–208`, `storage.py:33–46`, `HistoryViewModel.kt:550–610`, `editing.py:133–151`). Source verifies the retained parental date/direction restriction and entry-keyed initialization, not a full History lifecycle retest. Host codec and History bridge cases passed. |
| I12-01/02, row 6 | The day Add/Edit bridge calls the portable parental review, with no output files before a required answer; Android replays the accepted review and checks the generation. Preferences uses the shared validator and publishes a settings-only change (`useorlose_editing.py:116–160`, `DayEditViewModel.kt:439–545`, `useorlose_maintenance.py:315–344`). The focused shared/parity suites passed. This confirms the main remediation landed, not full 6A/6B acceptance or the new findings above. |
| I16-01/02; I17-01–04, selected SC3 and Share leave year corrections | Backup exports from the current verified snapshot and uses JSON MIME. Restore can plan from Empty, uses the packaged pure planner, limits and strictly decodes picker content, checks the reviewed generation and output hashes, and sends the verified restored snapshot back to Calendar. Share leave year's launch-failure path now clears its prepared attachment (`ShareBackupViewModel.kt:60–103`, `ReportExporter.kt:103–110`, `RestoreArchive.kt:19–41`, `RestoreViewModel.kt:161–249,289–293`, `UseOrLoseApp.kt:735–748`, `ShareLeaveYearViewModel.kt:239–245`). The original full restore/chooser findings and their follow-up entries are not blanket-closed: parts of the decoder, cancel/navigation and handoff remain under the prior records. |
| I04-FC02; I19-03; SC1-D2-01 and SC1-GATE-09 (old-folder handling only) | **Retired by owner decision, not passed.** No old-folder detection, warning, or transfer is required. Checking and locking the selected folder is a separate safeguard. Current default selection checks that folder and its parent, and the v2 Calendar-to-CLI option keeps older backends from silently dropping write identity (`default_store.py:253–277,292–312`, `locking.py:211–245`, `backend.py:129–173`). The installer no longer treats former-install links as its own (`installer/linux/install.sh:402–424`). Supported JSON interchange remains required. |

I did not close other prior rows by inference from newer commits or from an earlier green run. The records under `android/reviews/code/` remain authoritative for outstanding report/navigation and maintenance gaps, later SC3 and Share leave year dispositions, and I19/I20 release evidence. In particular, source still shows the older Data check config call (`useorlose_probe.py:87–95`) and the fixed repair token (`useorlose_maintenance.py:441–462`); neither is counted as a new issue here.

## Priorities and release recommendation

1. **Before further release rehearsal:** planner to close or contain the three destructive storage/installer surfaces (CR-H01, H03, H04); coder to bind every Calendar day save to its review (CR-H02). Use scratch stores to verify both failure and recovery; no release dispatch to prove the workflow.
2. **Before accounting acceptance:** planner and owner to settle the time-increment rule (CR-H05), then planner to correct the projection and interactive-write contracts (CR-M01, M03). Coder to bind Android Preferences to the displayed version and expose its read-only policy (CR-M02, L01).
3. **Before sign-off:** strengthen selected-folder tests (CR-M04) and pin Distribution to the build source (CR-M05). Re-run exact-candidate host gates, re-review any unresolved prior source findings, and collect the separate platform evidence below. The owner retains release approval.

**Planner working-tree verification (December 5, 2026, based on `fbaa8af`):** `QT_QPA_PLATFORM=offscreen make PYTHON=.venv/bin/python check` passed (1,282 passed, 3 skipped, plus format, lint, and type checks). `git diff --check` and Bash syntax checks for the Linux installer and launcher passed. This is not verification of the integrated coder candidate, a native Windows run, an Android device run, or a Distribution dispatch.

## What was not reviewed or run

- No emulator, physical device, `adb`, connected Android run, fresh Gradle or JVM run, APK/AAB inspection, filesystem power-loss trial, or Android app update/reinstall. Android runtime, 16 KB pages, offline behavior, document providers and actual receiving apps remain unverified here.
- No visual comparison, physical printing, keyboard-only walkthrough, large-text acceptance or TalkBack verdict. Compose semantics and rendering/Help source were inspected; neither an offscreen test nor source review supplies those verdicts.
- No native Windows run, junction/reparse-point exercise, NSIS compile, or installed Windows/Linux release run. No installed GUI ↔ handset archive or loose-ledger exchange in either direction, no actual receiver/picker byte hashes, and no signed update or Play track review. Those are separate acceptance gates, including the remaining SC4 supported file-exchange checks.
- No full test/build matrix, dependency audit refresh, third-party implementation audit, live service or network validation, workflow dispatch, signing or publication. Historical QA, screenshots, and prior CI results were read as records of their own candidates, not reissued for this HEAD.
