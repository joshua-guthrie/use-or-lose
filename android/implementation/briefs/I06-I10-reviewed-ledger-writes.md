# I06, I07 and I10 follow-up · Publish reviewed accounting plans

## Assignment

Planner-prepared R3 brief, December 1, 2026. Source baseline
`80e99b578ad3e14ae6592a97aabe500407adf8a4`, production revision `2fe230d`,
specification v1.4. Implement in two bounded changes after the
[I04 coordinator hardening](I04-recovery-hardening.md). The first change
binds setup and Force Balance confirmation to the reviewed generation.
The second shares carryover creation and reconciliation with the CLI.
Keep CLI flags, exit codes, JSON keys, tokens, and desktop journals stable.

[I06-FC01](../../reviews/code/I06.md#final-candidate-supplement-november-30-2026) ·
[I07-01 through I07-03](../../reviews/code/I07.md#findings) ·
[I10-01 and I10-02](../../reviews/code/I10.md#findings) ·
[Storage write boundary](../../specification/chapters/04-architecture/04-02-device-storage.md#write-and-recovery-model)

### Existing entry points

- [SetupViewModel](../../app/src/main/java/com/westmouthbay/useorlose/calendar/SetupViewModel.kt)
  owns manual, Today and carryover review and confirmation. `SetupUiState`
  already retains candidate files, preview kind, date and base.
- [MaintenanceViewModel](../../app/src/main/java/com/westmouthbay/useorlose/calendar/MaintenanceViewModel.kt)
  owns Force Balance, acknowledgment and reconcile review and confirmation.
  `applyReviewed` currently ignores its recorded base.
- [Shared Python core](../../../src/useorlose/cross_year.py)
  already has `resolve_snapshot_from`, `creation_plan`, `reconciliation_plan`,
  `replace_generated`, and separate desktop apply and journal recovery.
- [Creation adapter](../../bridge/src/useorlose_creation.py) and
  [maintenance adapter](../../bridge/src/useorlose_maintenance.py)
  currently derive against a raw predecessor and repeat reconciliation.
  The associated typed Kotlin adapters are `CreationBridge` and
  `MaintenanceBridge`.

## Behavior and contracts

### Change A · Setup and Force Balance confirmation

Each review captures a complete Ready snapshot or an explicit Empty state,
the operation inputs and the invocation date before any bridge suspension.
Use that snapshot alone for config, existence checks and candidate bytes.
The result goes with the same generation identity and request identity.
A subsequent request or cancellation invalidates an older response.
Keep a distinct no-review state because a null reviewed base is valid for
first use.

Manual and Today creation require the target to be absent before preview
and in the current verified snapshot at confirmation. A newly occupied
target returns `DESTINATION_EXISTS`. A changed config/base or a changed
local date refreshes the display and requires renewed confirmation. The
automatic refresh preserves the original setup kind and entered rates and
amounts. Confirm through the coordinator with the reviewed base, so a
second competing writer cannot slip between the existence check and
publication. Force Balance uses its captured base and exact reviewed
ledger. On stale rejection, derive the candidate again from the new
generation and show the resulting target/delta before enabling another
Confirm. Keep the form and date on error. Never publish a preview result
while the user is still in another step or after they cancelled.

### Change B · Shared carryover and reconciliation planning

Extract pure planning entry points from the existing CLI planners. Use
year lookup and presence callables plus parsed config for portable
planning. Keep filesystem path checks, user-visible CLI path details, and
publication in the current CLI wrappers. The core owns exact year and
schedule validation, lineage resolution, config application, warnings,
generated lot identity and exact preview token construction. Keep the
CLI token inputs and order as implemented. The Android coordinator adds
the full raw-store generation check independently of that token.

Pass the complete store snapshot strings into the Android carryover
operation. The Kotlin request carries destination year, source year,
nullable explicit pay-period override, and store files from the same
generation. Resolve the complete source lineage with the shared loader,
then derive from that resolved source. Default to a null override and
display the canonical computed schedule. Sending an override requires
an explicit 26 or 27 selection in the review. Both preview and confirm
honor it. Rebuild the review on any changed generation and require another
confirmation even if an unrelated file changed and the accounting token
is equal. Destination absence remains mandatory. Never write the
predecessor as part of creation.

Reconciliation uses the same working cache as the CLI planner so each
newly reconciled successor feeds the next. Respect independent years,
raw-read failures, malformed lineage, entitlement over-consumption and
the desktop's no-op behavior for unchanged reconciliations. Return the
originals-derived before and after openings and lots, affected years,
warnings, proposed removals and the shared plan token to the Kotlin
adapter. Publish only changed ledgers over the reviewed base through
one Android generation. Recompute and verify the reviewed plan token
and generation at Confirm. Keep the canonical Desktop recovery journal
and CLI apply/recover entry points where they are.

Cover `AccountingError` codes for these operations at the bridge boundary.
The shared exception constructor accepts code and message. When adding
field information to a bridge error, use the bridge's own error envelope
instead of passing a third argument to that constructor. Preserve existing
CLI error shape and text.

[Setup and reconciliation requirements](../../specification/chapters/02-ledger/02-01-ledger-and-leave-years.md) ·
[Carryover brief](I07-carryover.md) · [Maintenance brief](I10-reconciliation-and-adjustments.md)

## Screen and resource checklist

Keep the approved setup kind, schedule and Force Balance presentation.
The refreshed review keeps the date/window, explains the intervening
change, and requires a new confirmation. A blocked proposal leaves Back
and the in-scope manual or recovery option available. Show all changed
links in reconciliation in leave-year order. Expose the exact before and
after values, effects and warning/recovery actions. Follow the existing
carryover and reconciliation mockups, including readable labels at large
text. Preserve the user's Calendar month and committed cutoff on return.

[Force Balance review](../../specification/chapters/01-calendar/01-06-force-balance.md) ·
[Carryover recovery and data health](../../specification/chapters/03-reports-data/03-03-data-and-settings-screens.md)

## Verification

Baseline December 1. The selected desktop config, storage, carryover,
read-facade and interchange suites passed 128 tests. Android JVM passed
60 tests. On the same source as the review, the bridge used the raw stale
2027 source and gave 240 h annual for 2028. The CLI derived 230 h and
reconciled both 2027 and 2028 where the bridge changed only 2027.
[Candidate verification](../../reviews/code/I19.md#candidate-verification)

| Case | Exact setup and expected result |
| --- | --- |
| I06-FC01 | Hold a manual/Today bridge response after reading config from generation A. Publish B with changed rates, or with the same destination year that the form proposes. Accept neither stale write. B remains byte-identical. |
| T-YEAR-TODAY-01 | Hold a Today preview over local midnight and then confirm. The next review remains Today with 80 h annual, 24 h sick and 2.25 h credit. Two confirms create one ledger. |
| I07-01 | Change an unrelated year after reviewing carryover. First confirmation refreshes without writing a destination. Confirm the refreshed review and publish once. |
| I07-02 | Source 2022 starts January 2 with 26 periods. Canonical successor starts January 1, 2023 and displays 27 periods on first review. Selecting 26 is an explicit override. First confirmation on an unchanged base agrees with both displays. |
| I07-03 | Use the pinned carryover fixture. Create 2027, add 50 h annual use on October 1, 2026, then plan 2028 from 2027. The phone and CLI preview the same opening of 230 h annual, matching lots, lineage and warnings. |
| I10-01 | Create 2027 and 2028 before the same source edit. Reconcile from 2027. Both years are in the write set. The 2026 bytes and genuine successor activity stay fixed. The unchanged repeat writes nothing. Use the existing desktop chain tests for manual boundary, missing source and lot conflicts. |
| I10-02 | Review Force Balance from A, add an ordinary entry in that same ledger to produce B, then confirm. First Confirm leaves B exactly unchanged. The new review reflects the adjustment required to reach the same target from B. |

Run the desktop `test_leave_year_creation_carryover.py`,
`test_cross_year_reconciliation.py`, `test_carryover_status.py`,
`test_read_api.py` and the full `make PYTHON=.venv/bin/python check`.
Add host bridge/CLI comparisons with fixed inputs and generation-specific
assertions before changing bridge consumers. Add the JVM stale interleavings
to `SetupViewModelTest` and the maintenance tests. From `android/` run
`:app:testDebugUnitTest`, `:app:lintDebug` and `:app:assembleDebug`.
Re-run SetupFlowTest, CarryoverFlowTest, CreationBridgeTest and
MaintenanceFlowTest on a disposable device store. Record visual and
TalkBack evidence for the changed review states and interrupted publish.

## Handoff

Share only pure planning with the desktop. The scope is
`cross_year.py`, the creation/maintenance Python and Kotlin adapters,
the setup/maintenance view models and affected review presentation,
regressions and records. Keep canonical disk format unchanged.
Record the exact observed baseline and post-change revision in QA and
obtain a fresh code review. Review fixes for I09, I11, I12 and I18
can reuse the same generation-bound confirmation contract.
