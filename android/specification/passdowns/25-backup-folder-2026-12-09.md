# Passdown 25 · Backup-eligible store location (issue #25, December 9, 2026)

Planner-led storage change. DeepSeek V4 Pro. Base `b3418b4` (`origin/master`).
Branch `issue/25-backup-folder`.

## Decision

The canonical Android store moves from `noBackupFilesDir/useorlose` to
`filesDir/useorlose`. `noBackupFilesDir` is always excluded from Android's
automatic cloud backup, so a manifest-only change could not satisfy the issue:
the files themselves must live in a backup-eligible directory. `filesDir`
(Android Auto Backup / data extraction) is that directory.

**Location rule.** `StorePaths.forContext(context)` now resolves to
`File(context.filesDir, "useorlose")`. The pre-#25 root remains reachable as
`StorePaths.legacyRoot(context)` for the one-time move only.

**What is backed up.** The whole `useorlose/` tree — the `active.json` pointer
and every `generations/<digest>/` directory (plus the reserved `recovery.json`
slot, unused today) — via new backup rules. The transient `candidates/` staging
area is excluded. Share caches (already under `cacheDir`, auto-excluded) and the
presentation-preferences file (`filesDir/useorlose_prefs.json`, not under
`useorlose/`) stay out of the backup.

**Backup configuration.** `android:allowBackup="true"`;
`android:fullBackupContent="@xml/backup_rules"` (API ≤ 30) and
`android:dataExtractionRules="@xml/data_extraction_rules"` (API 31+). Both
include `file:useorlose/` and exclude `file:useorlose/candidates/`, for cloud
backup and device-to-device transfer alike.

## Migration rule (existing stores)

One-time, at the composition root (`AppDependencies.create`), before any
coordinator opens the store:

- If `filesDir/useorlose` already holds content, it is authoritative and nothing
  is touched (a reinstall that restored from cloud backup lands there directly).
- Otherwise, if `noBackupFilesDir/useorlose` holds content, the whole tree is
  renamed (same filesystem, atomic, no copy) into the new location. Generation
  digests and the pointer stay byte-identical; no file is rewritten.
- Otherwise nothing exists to migrate.

The move is idempotent and never deletes user data: the only thing removed is
the now-empty legacy directory left behind by the rename.

## Backup/restore and recovery compatibility

Share backup, Restore backup, and recovery are unchanged. They read and write
the same canonical JSON through the same `StoreCoordinator`; only the on-disk
root moved. The archive envelope and `useorlose.importing.plan_import` flow are
untouched. Write ordering (a generation is fully flushed and synced before the
pointer is switched) means a backup snapshot is always coherent: the pointer
never references a missing generation.

## Assumption stated to the owner

Device-to-device transfer is enabled alongside cloud backup (they share the
same rules file and the same user goal). If the owner wants cloud backup only,
only the `<device-transfer>` section of `data_extraction_rules.xml` changes.

## Files changed

- `app/src/main/java/com/westmouthbay/useorlose/storage/StorePaths.kt` — new
  root, `legacyRoot`, `DIRECTORY` constant, KDoc.
- `app/src/main/java/com/westmouthbay/useorlose/storage/StoreMigration.kt` — new.
- `app/src/main/java/com/westmouthbay/useorlose/core/AppDependencies.kt` — calls
  `StoreMigration.migrate` before constructing the coordinator.
- `app/src/main/AndroidManifest.xml` — `allowBackup`, `fullBackupContent`.
- `app/src/main/res/xml/backup_rules.xml` — new (API ≤ 30).
- `app/src/main/res/xml/data_extraction_rules.xml` — include store, exclude
  candidates (API 31+).
- `app/src/main/java/com/westmouthbay/useorlose/storage/StoreCoordinator.kt` —
  stale "no-backup directory" comment corrected only.
- `app/src/test/java/com/westmouthbay/useorlose/storage/StoreMigrationTest.kt` —
  new JVM tests.
- `app/src/androidTest/java/com/westmouthbay/useorlose/storage/PrivateStoreTest.kt`
  — path assertion now checks `filesDir`, method renamed.
- `specification/chapters/04-architecture/04-02-device-storage.md` — normative
  rule and a new "Issue #25 relocation" paragraph.

## Deliberately not edited (per working rules)

`README.md` architecture table (line ~176) still says `noBackupFilesDir/useorlose/`
and `qa/reports/I04.md`, `reviews/code/I04.md`, `implementation/briefs/I04-private-store.md`,
`implementation/passdowns/I04.md` and `storage-compatibility-plan.md` still
describe the pre-#25 location. These are README/README-like or historical
records; the coordinator/owner should refresh the README table in a separate
step.

## Tests

- `:app:testDebugUnitTest` — **201 tests, 0 failures, 0 errors, 0 skipped**
  across 24 suites. Includes the new `StoreMigrationTest` (4 cases: move keeps
  bytes identical, new-root-wins, nothing-to-migrate, idempotent).
- `:app:lintDebug` — **0 errors**, 80 warnings + 3 hints, all pre-existing
  (dependency versions, deprecated Compose APIs, `strings.xml` plurals). No
  `AllowBackup`/`DataExtractionRules` warning was introduced by the manifest or
  rules change.

Instrumented (`connectedDebugAndroidTest`) not run: optional, and the emulator
queue is under contention. The only instrumented assertion that referenced the
old location (`PrivateStoreTest.fixtureImportsUnderNoBackupDirectoryAndReopens`)
was renamed and updated to assert `filesDir`; it runs on the device matrix
during release rehearsal.
