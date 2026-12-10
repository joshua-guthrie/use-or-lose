# QA report: Issue 55 — remove "Share backup" from Android Settings

## Candidate and scope

| Item | Evidence |
| --- | --- |
| Status | Pass (pending coordinator review) |
| Issue | [#55 Remove the "Share backup" option from Android Settings](https://github.com/joshua-guthrie/use-or-lose/issues/55) |
| Branch | `issue/55-remove-share-backup` (worktree `fedleave-55`), based on `origin/master` b3418b4 |
| Scope | Settings (Data) screen rows, the share-backup ViewModel and flow test, its dead FileProvider path, and the option's wiring in `UseOrLoseApp` |
| Preserved | Share leave year, Restore backup, Data check, Repair legacy data, Help, all maintenance/preferences rows; restore flow, leave-year share cache, store, and existing backup files untouched |

## Changes

| File | Change |
| --- | --- |
| `app/src/main/java/com/westmouthbay/useorlose/ui/MaintenanceSettingsScreen.kt` | Removed the Share backup row, pre-handoff notice dialog, loading/error UI, Sharesheet handoff effect, the four share-backup parameters, and their now-unused imports. All other rows unchanged. |
| `app/src/main/java/com/westmouthbay/useorlose/ui/UseOrLoseApp.kt` | Removed `ShareBackupViewModel` creation/state collection, the three Settings call-site callbacks, the bottom-bar tab-leave `cancel()` hook, and the import. `restoreViewModel` wiring re-verified intact. |
| `app/src/main/java/com/westmouthbay/useorlose/calendar/ShareBackupViewModel.kt` | Deleted (exclusive to the removed option). |
| `app/src/androidTest/java/com/westmouthbay/useorlose/calendar/ShareBackupFlowTest.kt` | Deleted (exclusive to the removed option; T-DATA-SHARE-01 cases). |
| `app/src/main/res/xml/file_paths.xml` | Removed the `backup` cache-path entry (only the removed flow exposed `cacheDir/backup/`). No files are deleted; existing backup artifacts stay in the app cache. |

## Checks

| Check | Command | Result |
| --- | --- | --- |
| Kotlin compile (app) | `:app:compileDebugKotlin` | Pass |
| Kotlin compile (androidTest) | `:app:compileDebugAndroidTestKotlin` | Pass |
| JVM unit tests | `:app:testDebugUnitTest` | Pass (197 tests, 0 failures, 0 errors) |
| Lint | `:app:lintDebug` | Pass; HTML report `app/build/reports/lint-results-debug.html` |
| Device tests | not run | Optional for this issue; the only deleted test was the removed flow's own. `DataSettingsTest`, `ShareLeaveYearFlowTest`, `NavMenuWalkthroughTest` do not reference any removed tag. |

All runs: `JAVA_HOME=/usr/lib/jvm/java-21-openjdk-amd64`, repo `.venv/bin` on `PATH`.

## Unused resources and dead code found (left in place — outside coder territory)

- `values/strings.xml` — now-unused entries (NOT edited, per working rules):
  `settings_share_backup`, `share_backup_notice`, `share_backup_continue`,
  `share_backup_chooser`, `share_backup_export_failed`, `share_backup_launch_failed`.
- `share_year_body` (strings.xml line 160) is still used by the Share leave
  year screen but its wording says "use Share backup for a complete backup";
  the wording needs an owner/planner update.
- `CoreRead.exportBackup` / `CoreBridge.exportBackup` (interface + Chaquopy
  implementation and the Python probe side) now has no Android caller. It is
  kept because removing it touches the shared bridge, the Python probe, and
  five JVM test fakes plus `BalanceLayoutTest` — beyond this task's territory.
- Customer-facing docs referencing the option (online wiki user manual;
  `android/README.md` "Use Share backup and Restore backup…" rule) need a
  planner-owned update.

## Findings, fixes, and retests

| Finding | Fix | Result |
| --- | --- | --- |
| Initial compile error: unresolved `shareBackupViewModel` at the bottom-bar tab-leave hook | Removed the `AppRoutes.SETTINGS` cancel line | Compile pass |
| Accidental drop of the `restoreViewModel` block during wiring removal | Restored the block | Re-verified by reading the diff; compile and tests pass |
| Host contention: other workers' `gradlew --stop` killed in-flight builds | Retried; coordinator ruled no more `--stop`, RAM-friendly flags (`--max-workers=2`, `-Xmx1536m`) | Pass |

## Open questions for the coordinator

1. Remove `CoreRead.exportBackup` now-unused bridge method (Python probe included) or keep it as an internal backup mechanism?
2. Who updates `share_year_body` wording and the wiki/README references to the removed option?
