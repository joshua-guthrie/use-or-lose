# I09 · History and corrections

**Draft for your sign-off.** I09 wires the Transactions history route and individual correction/deletion by ID, consuming the mixed-metadata boundary and the exact-ID review surface handed off by I08. Bound to the tree at `6b8fb8e` (02-02 complete, spec v1.4).

## What this milestone delivers, in plain terms

- **Transactions screen** — pick a date range and see every entry (ordinary and system-generated) in initial date/ID order, with source, status, comment and ID. Tapping a row opens its details; system activity (accruals, carryover, expirations) is labeled and links to its origin instead of being editable.
- **Correct by ID** — change one row's hours/direction/comment/reason; the ID survives; balances recompute. This is where I08's "these entries can't be combined" rows land.
- **Delete by ID** — remove one row with a confirmation review; generated rows point to their source instead of being deletable here.

Nothing new about the write plumbing: the shared pure core (`editing.py` gains `correct_entry` / `delete_entry`; the CLI's `correct`/`void` rewire to them exactly like `set-day`/`add` did in I08), the same recompute + fingerprint publish, and the same Android adapters.

## Decisions needing your sign-off

- **D-C1 · Correction scope.** Correct one ordinary row at a time by ID (hours, direction, comment, reason, date). Generated rows (accruals, carryover, expirations, forced-balance) are **not editable here** — their details link to their workflows. Editing a date still goes through I08's group editor. **Option:** later add multi-row correction — deferred to keep I09 focused.
- **D-C2 · Deletion.** Deleting a row removes it from the ledger with a review showing the exact row and the resulting balance. Cancel preserves everything. **Alternative:** soft-delete/void-with-history — the desktop keeps old `void` semantics (ineffective rows with history); I propose hard removal + the existing per-write backups as the safety net, matching the CLI's `void`.
- **D-C3 · History read surface.** The read-only Transactions snapshot resolves from the canonical store via the existing read facade (one new `history` operation mirroring the CLI's `list`): inclusive date range, initial date/ID order, per-row identity and status, plus explicit empty and invalid-range results. System rows get a `kind` label.
- **D-C4 · The route.** Transactions opens from the Calendar (Menu or the day route) with the day's period range preselected; Back restores focus and the cutoff. The Android app gets the same screen and range picker.

## Acceptance cases

- **`T-CAL-HISTORY-01`** — genuine rows on Jan 9 and Jan 10, 2027 in adjacent ledgers appear once each, in date/ID order, with source/status/comment/ID; empty ranges are explicit; inverted ranges are rejected; history writes nothing.
- **`T-CAL-TX-01`** — in the Editable fixture, correct the 1 h annual row to 2 h by ID + reason: the ID survives, annual goes 89 h → 88 h, the other 2 h row is untouched; an out-of-year correction and a cancelled deletion preserve the files; confirmed deletion gives 90 h annual and removes only the chosen row; generated rows lead to their source.

## Verification

- Desktop: shared-core correction/delete parity against the CLI `correct`/`void` (byte-identical ledgers, timestamps normalized); full `make check` unmodified except the new tests.
- Android: `./gradlew :app:assembleDebug :app:testDebugUnitTest :app:lintDebug :app:connectedDebugAndroidTest`; new history fixture pins via the fixture builder; visual loop against the `calendar-history.png` boards.

## Handoff

- I10 consumes the generated-row links and the correction/delete review surfaces for reconciliation, force-balance and accrual changes; the Android 02-02 warning card lands with I10's reconcile review.

Reply "approve" (or name the decisions to change) and I'll implement.
