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

## Remediation dispositions for I09-02 and I09-03 (December 1, 2026)

Planner dispositions closing the two open review findings, recorded here for
the implementation pass:

- **Mixed review (I09-02a).** The day editor's mixed-metadata review shows
  descriptive cards (date + category title, activity, status, source,
  comment; "Not recorded" for missing values) and never renders transaction
  ids — ids stay Compose keys and test tags only (`day_mixed_row_<id>`,
  `day_mixed_correct_<id>`, `day_mixed_origin_<id>`). Each ordinary row gets
  a **Correct this entry** action that opens History's correction form
  through a private `HISTORY_ENTRY` route (year + date + transactionId args;
  not a public deep link). Protected/generated same-day activity renders
  under **Not part of this change** with no group Save. The editor starts
  once per back-stack entry and, on return from History, keeps the mixed
  review when the generation is unchanged or reloads to the form with the
  draft intact and "The entries changed. Review this day again." when it
  changed. A saved correction refreshes Calendar and pops back to the
  editor; it never applies the group draft.
- **Origin links (I09-02b).** Generated history rows link to their
  maintenance workflow with the row's stored leave year: expirations →
  Expirations ("Open expirations"), forced-balance → Force Balance ("Open
  Force Balance"), carryover-generated → reconciliation ("Review carryover",
  destination year), auto_accrual → the accrual rate editor ("Open accrual
  rate editor" — the workflow named in YEAR-ACC-01; no new schedule screen).
  The notice reads "This entry was generated automatically and cannot be
  edited here." Unknown provenance or a missing year shows the notice only.
  Origin opening never proposes or submits a mutation.
- **Correction fields (I09-03a).** The correct form adds the approved
  Date (YYYY-MM-DD, prefilled) and Direction (Use/Earn/Worked/Adjust;
  FMLA read-only, PPL Use/Earn, policy enforced in the Python adapter) and
  keeps hours + a single Reason field: **the sanitized reason is the new
  stored comment** (one editable text field, exactly like the CLI; no
  separate comment column). Category stays read-only (`category = null`
  from Android). The shared-core out-of-year date validation
  (`DATE_OUTSIDE_LEAVE_YEAR` / `LEAVE_YEAR_BOUNDS_UNAVAILABLE` in
  `editing.correct_entry`, mirrored by the CLI preview and apply) is an
  **R3 change kept in a separately reviewable Sol-led step**; this pass
  lands the form plumbing and relies on the core/bridge error mapping once
  R3 lands. New PPL/FMLA date or direction writes stay gated behind the
  I12-01 portable parental write guard.
- **Delete balance review (I09-03b).** The delete bridge preview computes
  both cutoffs on the post-delete candidate with the bundled
  `read_api.dated_balance`: the balance as of the entry date and the
  projected year-end balance (explicit stored `leave_year_end` cutoff).
  Fixture values for the Editable day ledger: Jan 16, 2026 → 89 h, 88 h
  after correction, 90 h after deletion; year-end (Jan 9, 2027) → 238 h,
  237 h after correction, 239 h after deletion. The review shows both
  lines with the exact row; an unavailable balance disables confirmation.
  Confirmation publishes the exact previewed files over the reviewed
  generation; a stale base clears both numbers and re-previews.
- **Retests.** JVM `HistoryViewModelTest`, `DayEditViewModelTest` and a new
  `HistoryOriginTest`; device `DayEditFlowTest.mixedReviewShowsDescriptiveRowsAndOpensChosenCorrection`,
  `HistoryEditableFlowTest.editableAnnualCorrectionAndReviewedDeletion`,
  `HistoryOriginFlowTest.generatedRowsOpenTheirWorkflowsAndBackReturnsToDetail`;
  host Python bridge contract tests (delete balances, direction options,
  generated/inactive target rejection) plus the later R3 core/CLI
  date-boundary tests. Pinned fixture trees: editable-day-2026
  `372b4c72…`, history-2027 `f888acc3…`.
