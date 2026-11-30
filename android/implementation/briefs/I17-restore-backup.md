# I17 · Restore backup

## Scope

The **Restore backup** workflow (T-DATA-RESTORE-01, T-DATA-RESTORE-02): the
phone's sole inbound file workflow over the shared desktop planner
`useorlose.importing.plan_import`, with the review screen, the conflict
block, and publication through the Android storage coordinator.

## Decisions

- D1: the planner stays the single source of truth. `importing.py`'s
  `Config` import becomes lazy (only inside the config-in-writes branch) so
  the module bundles for Chaquopy without the desktop-only `config.py`
  (`rich`/`holidays`/`network` stack). On Android the config shape is
  enforced by the Kotlin `StoreValidator` at publish, as today; the
  planner's deep config semantic validation remains a desktop-only check.
- D2: the bridge gains `restore_preview(files, archive, mode, identities)`
  and `restore_apply(...)` in `useorlose_maintenance.py`; both wrap
  `plan_import`. The preview returns the summary (changes, conflicts,
  warnings, blocked) and the plan token; the apply re-runs the planner
  against the current snapshot and returns the writes map, which the
  ViewModel publishes through `StoreCoordinator.publish` with
  `expectedBase = snapshot.generationId` and `fingerprint = plan token`.
- D3: the review screen shows the mode (Merge default / Replace), the
  per-file changes, and the conflict list; a conflicting Merge blocks
  publication and preserves the active store. The archive is parsed and
  shape-checked before the preview; invalid input and cancellation leave
  the store byte-identical.
- D4: the entry points are the Welcome screen ("Restore backup", fresh
  store) and Settings > Data ("Restore backup"). The picker uses
  ACTION_OPEN_DOCUMENT for application/json and feeds the decoded text to
  the ViewModel (`beginWithText` is the testable seam).
- D5: the competing 5 h/8 h forced-balance conflict reuses the desktop
  fixture shape (`tests/test_export_import.py::_force_balance_fixture`).

## Acceptance

- `T-DATA-RESTORE-01`: safe Merge adds missing IDs and keeps current values
  on ordinary ID collisions; a conflicting Merge shows the date, leave type
  and both values, blocks publication, and preserves the active 5 h balance
  and both copies; Replace updates included files after review and
  preserves unrelated years; cancel and invalid input preserve existing
  files.
- `T-DATA-RESTORE-02`: Welcome offers Set up leave year and Restore backup;
  cancellation returns to Welcome with no active ledger; success opens
  Calendar with the restored data exactly once; manual setup still opens
  independently.

## Files

- `src/useorlose/importing.py` — lazy Config import.
- `android/bridge/src/useorlose_maintenance.py` — the two restore ops.
- `android/app/build.gradle.kts` — bundle `importing.py`.
- Android: `RestoreBridge`, `RestoreViewModel`, `RestoreReviewScreen`,
  the Welcome and Settings entries, strings, and `RestoreFlowTest`.
