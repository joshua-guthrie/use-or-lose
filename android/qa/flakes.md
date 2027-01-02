# Environmental flake registry

Emulator tests that fail on this RAM-constrained host and have been proven to
fail on pristine master too. Before re-running a failing test, check this
list; a recorded flake does NOT get a fresh master-baseline run per branch -
one baseline per flake, ever. Re-check each flake on the next Row 9 handset
pass on the physical phone.

| Test | Signature | Baseline evidence | Status |
| --- | --- | --- | --- |
| `BalanceScreenTest.pickerShowsShortcutsAndConfirmsAProjectedDateWithPeriodDetail` | "The component is not displayed" at the month-picker step | Fails on master `e5a7a10` and `57a8868` (December 11); passes on GitHub CI's device matrix | Tracked in issue #97; defer to handset pass |
| `ParentalViewModelTest.aSupersededSelectionNeverPublishesItsStaleResult` | `kotlinx.coroutines.TimeoutCancellationException` on the GitHub Actions Android leg (JVM unit test, not the emulator) | Three occurrences across two branches (#179 twice on Dec 23, #198 once on Dec 24); byte-identical Android code passed on the same head on rerun every time; the PR-triggered run failed while the push-triggered run on the same SHA passed | GitHub CI-runner load flake; re-run the job, no fresh master baseline |
| `ReportsViewModelTest.aSupersededLoadNeverPublishesItsStaleResult` | `kotlinx.coroutines.TimeoutCancellationException` at the 30 s `waitFor` bound on the GitHub Actions Android leg (JVM unit test, not the emulator) | PR #240 (issue/205 branch, Dec 26): the PR-triggered Android run failed while the push-triggered run on the same SHA passed; the job re-run went green; the test passes on this host and in every other CI leg | GitHub CI-runner load flake; re-run the job, no fresh master baseline |
| `RestoreFlowTest.conflictingMergeBlocksPublicationAndPreservesTheStore` | `ComposeTimeoutException` after 300000 ms wait | Fails on pristine master `57a8868` (December 12 baseline) | Host-load timeout; defer to handset pass |
| `HistoryFlowTest` (various: `correctionAndDeletionByHiddenId`, `boundaryRowsAppearOnceEachWithoutVisibleIds`) and `CreditCarryBoundaryTest.balanceShowsAtRiskBeforeTheBoundaryAndTheReductionAfter` | `performScrollTo()` failed / timing waits | Passes in isolation on master; fails under parallel-agent load | Host-load flake |
| `ReportChartZoomTest.payPeriodSheetTapOpensTheZoomViewerInLandscape` | "No compose hierarchies found in the app" (also a 40 s zoom-image timeout under full-class load) | Reproduces on pristine master `6e5198f` in isolation (December 16, I142 baseline); the test locks landscape before setting content, which races the compose startup on the RAM-constrained emulator | Host-load flake, unchanged test code |
| `CalendarMarkersCaptureTest` (capture tests, e.g. `captureJanuary9DayRoute`, `captureJanuary2027Collision`) and `CalendarMarkersTest` (`january9_2027CarriesAllFourEventsTogether`, `dayRouteNamesTheJanuary9EventsAndLeavesTheCutoffUntouched`) | "could not find" a day tag in the merged tree / touch-injection misses | Reproduces on pristine master `6e5198f` (December 16, I136 baseline); capture classes run under host memory pressure | Host-load flake, evidence-capture only |
| `DayEditVisualCaptureTest.captureDayAddEntry` and the `tenBalancesPreviewWithHintAndFullList` trio (`BalanceLayoutTest`, `BalanceVisualCaptureTest`, `SummaryCategoriesCardCaptureTest`) | "The component is not displayed" | Reproduces on pristine master `6e5198f` (December 16, I136 baseline) | Host-load flake, evidence-capture only |

| `CarryoverFlowTest.carryoverReviewCreatesTheSuccessorAndPreservesTheSource` | "No compose hierarchies found in the app" at the first wait (app activity never rendered); also observed as "The component is not displayed" at the first wait (Jan 2, I277 final receipt) | Two consecutive failures on the issue/179 branch host (December 23), then a clean pass on the third run in the same session; `CreditCarryBoundaryTest` on the same fixture launched and passed in the same window | Host-load launch flake; passes on retry. Defer to handset pass |
| `SplashScreenTest.disclaimerReadingPausesTheAutoDismissTimer` | "No compose hierarchies found in the app" at launch | Passed on the identical app build in the first connected cycle (issue/198, December 24); failed twice at launch on the next two consecutive boot cycles while the changed-copy tests (`showsApprovedCopy…`, `termsLinkOpensTheDisclaimer…`) passed every time | Host-load launch flake (same recorded signature class); defer to handset pass |

| `BridgeProbeTest.rejectsMalformedRequestsWithoutLoadingDesktopModules` (and any test touching the Chaquopy bridge: `SetupVisualCaptureTest.captureCustomErrorAndCorrectedReview` and `RestoreFlowTest.thePinnedOldBackupOpensThroughReviewAndApplyWithoutActivation` — the latter also observed as `PyException: SystemError: frame does not exist` — are the later observed cases) | `shortMsg=Process crashed.`; logcat `Zygote: Process NNNN exited cleanly (1)` ~150 ms after the Chaquopy native libs load; no Python traceback, no FATAL EXCEPTION; UI-only tests on the same app build pass | Reproduces on pristine bases `d519ad5a` AND `1a275b81` on this host on December 30 (I277 wake); the `1a275b81` connected suite PASSED on this host on December 28; `pm clear` and a non-full `/data` (33%) rule out the disk-full hypothesis | Host/AVD environment degraded since Dec 28; one baseline, ever; remediation belongs to the planner (AVD data wipe, CI evidence lane, or owner handset) |
| `StandardAccrualProfileTest.settingsActivationChangesTheForecastWithoutRewritingTheYearFile` | "No compose hierarchies found in the app" at the first balance-card wait (the app activity renders — logcat shows "Displayed +2.4s" — but the compose test rule never sees hierarchies) | Reproduces on pristine `29f6afa0` (December 23, issue/180 host, one run) and six consecutive times on the issue/180 candidate heads with the same signature; in the same sessions `ScheduledYearEndForecastTest` (2/2) and `StandardAccrualProfileSetupTest` (1/1) pass, and the test passed on this host for the #176 worker's connected run | Host-load launch flake (test-rule/window race under RAM pressure); defer to handset pass |

Rule of thumb: any new failure that reproduces on a clean master checkout
gets ONE recorded baseline here; subsequent branches reference this file
instead of re-running the baseline.

### GitHub Actions CI-runner flakes

One additional class is tracked for the GitHub-hosted Android leg, which is
not this host's emulator: a test that times out on the Actions runner while
the identical Android code passes elsewhere. One baseline per flake, ever;
do not re-run a fresh master baseline for it.

| Test | Signature | Baseline evidence | Status |
| --- | --- | --- | --- |
| `ParentalViewModelTest.aSupersededSelectionNeverPublishesItsStaleResult` | `kotlinx.coroutines.TimeoutCancellationException` on the GitHub Actions Android leg (not reproducible on this host's emulator) | First seen on the issue/179 branch push `648c75b4` (December 23, 2026); the Android code on that SHA is byte-identical to `f3e15fe`, where the same leg passed green, and the test passed on the CI rerun | CI-runner load flake; one baseline, defer to handset pass |

### Date-dependent tests (time bombs)

`tests/test_read_api.py::test_expirations_read_returns_the_lots` initially
asserted `pay_periods_remaining == 3` computed against the real current
date - it silently broke when a pay-period boundary passed (Dec 13, 2026).
Rule: any test whose expected value depends on "today" must pin an explicit
`as_of`/`local_date`. Fixed in the December 13 hotfix.
