# I16 · Share backup

## Scope

The **Share backup** workflow (T-DATA-SHARE-01): a point-in-time schema-v1
portable archive of the complete canonical store, shared through the system
Sharesheet as `application/json`. No restore work in this milestone; I17
consumes this archive and the validator contract.

## Decisions

- D1: the archive envelope is built by ONE shared function,
  `useorlose.import_storage.build_archive(files, source_label, exported_at)`,
  and the desktop CLI `export-data` rewires to it, so Android and the CLI
  produce byte-compatible envelopes. Envelope: `schema_version` 1,
  `exported_at` (ISO timestamp), `source_data_dir` (origin label),
  `config` (object or null), `leave_years` keyed by year stem,
  `holiday_cache` keyed by filename stem.
- D2: the read facade gains an `export_backup` operation that returns the
  archive dict from the snapshot files (pure read; the active ledger is
  unchanged). The request carries `exported_at` and `source_label`.
- D3: the Android entry is a **Share backup** row in Settings, with a
  pre-handoff notice that the archive contains leave records and comments.
  One tap renders the archive into the app-private share cache
  (`use-or-lose-backup-YYYYMMDD-HHMMSS.json`), purges older share-backup
  artifacts beyond the most recent five, and opens the Sharesheet with the
  `application/json` artifact through the existing FileProvider.
- D4: no Print action is added; the backup artifact is separate from the
  report artifacts (report retention untouched by the backup purge).

## Acceptance

- `T-DATA-SHARE-01`: the received JSON is a readable schema-v1 archive with
  matching fields and IDs; the active ledger is unchanged; cancelling a
  second share returns to Settings.
- Desktop: `build_archive` pinned by a new test; the CLI `export-data`
  round trip unchanged (existing `tests/test_export_import.py` green).

## Files

- `src/useorlose/import_storage.py` — `build_archive`.
- `src/useorlose/read_api.py` — `export_backup` op.
- `src/useorlose/commands/data.py` — `export-data` rewired.
- `tests/test_export_import.py` + a new `tests/test_build_archive.py`.
- Android: `ShareBackupViewModel`, the Settings entry + notice dialog,
  `CoreBridge.exportBackup`, strings, and `ShareBackupFlowTest`.
