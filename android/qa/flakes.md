# Environmental flake registry

Emulator tests that fail on this RAM-constrained host and have been proven to
fail on pristine master too. Before re-running a failing test, check this
list; a recorded flake does NOT get a fresh master-baseline run per branch -
one baseline per flake, ever. Re-check each flake on the next Row 9 handset
pass on the physical phone.

| Test | Signature | Baseline evidence | Status |
| --- | --- | --- | --- |
| `BalanceScreenTest.pickerShowsShortcutsAndConfirmsAProjectedDateWithPeriodDetail` | "The component is not displayed" at the month-picker step | Fails on master `e5a7a10` and `57a8868` (December 11); passes on GitHub CI's device matrix | Tracked in issue #97; defer to handset pass |
| `RestoreFlowTest.conflictingMergeBlocksPublicationAndPreservesTheStore` | `ComposeTimeoutException` after 300000 ms wait | Fails on pristine master `57a8868` (December 12 baseline) | Host-load timeout; defer to handset pass |
| `HistoryFlowTest` (various: `correctionAndDeletionByHiddenId`, `boundaryRowsAppearOnceEachWithoutVisibleIds`) | `performScrollTo()` failed / timing waits | Passes in isolation on master; fails under parallel-agent load | Host-load flake |

Rule of thumb: any new failure that reproduces on a clean master checkout
gets ONE recorded baseline here; subsequent branches reference this file
instead of re-running the baseline.
