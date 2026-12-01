# I04 follow-up · Verify and recover private generations

## Assignment

Planner-prepared R3 brief for I04-FC01. Source baseline
`80e99b578ad3e14ae6592a97aabe500407adf8a4`, production revision `2fe230d`,
specification v1.4. The design restates the approved I04 invariants for the
current app host. The changes cover Android's private coordinator and the
recovery screen. Desktop adoption and the cross-package Android inventory
have separate dispositions.

[Storage design](../../specification/detailed-design/DD-I04-01-storage-compatibility.md#android-private-generations) ·
[I04 acceptance](I04-private-store.md#verification) ·
[STORE-RECOVERY](../../specification/verification/acceptance-tests.md#storage-and-interchange-acceptance) ·
[I04 review](../../reviews/code/I04.md#final-candidate-supplement-november-30-2026)

Read these entry points in order.

1. [StoreCoordinator](../../app/src/main/java/com/westmouthbay/useorlose/storage/StoreCoordinator.kt)
   methods `open`, `beginCandidate`, `publish`, `recover` and `loadGeneration`.
   [StoreIo](../../app/src/main/java/com/westmouthbay/useorlose/storage/StoreIo.kt)
   distinguishes disk failures through a test double.
2. [StorePaths](../../app/src/main/java/com/westmouthbay/useorlose/storage/StorePaths.kt),
   [StoreDigest](../../app/src/main/java/com/westmouthbay/useorlose/storage/StoreDigest.kt),
   [StoreValidator](../../app/src/main/java/com/westmouthbay/useorlose/storage/StoreValidator.kt)
   and [result types](../../app/src/main/java/com/westmouthbay/useorlose/storage/StoreModels.kt).
3. [AppDependencies](../../app/src/main/java/com/westmouthbay/useorlose/core/AppDependencies.kt),
   [CalendarViewModel](../../app/src/main/java/com/westmouthbay/useorlose/calendar/CalendarViewModel.kt)
   startup and refresh, and [UseOrLoseApp](../../app/src/main/java/com/westmouthbay/useorlose/ui/UseOrLoseApp.kt)
   launch and Welcome routing.
4. [Coordinator JVM tests](../../app/src/test/java/com/westmouthbay/useorlose/storage/StoreCoordinatorTest.kt)
   and [device tests](../../app/src/androidTest/java/com/westmouthbay/useorlose/storage/PrivateStoreTest.kt).

Changes may reach `storage/`, setup of the process-scoped coordinator,
Calendar startup state and factory, the navigation host and recovery screen,
string resources, and associated unit and device tests. Preserve the
existing canonical JSON and backup format, digest, stable IDs, app ID,
private location, and debug-fixture behavior.

## Behavior and contracts

- Parse the pointer and verify its schema, canonical SHA-256 ID and exact
  file digest. A valid two-year generation with one ledger missing must
  never open as a single-year Ready generation. Preserve the invalid
  directory for recovery. Close the same hole on the recovery-choice path.
- Reject publication on a recoverable store under the writer mutex, even
  with null expected base or the raw ID from the damaged pointer. Include
  structured issue code `RECOVERY_REQUIRED`. Compare the expected base to
  the verified Ready snapshot or to null for Empty. Setup preview and
  confirmation separately bind the reviewed snapshot in the next brief.
- Verify fully staged bytes before promotion and flush write and metadata
  boundaries before publishing. An already verified digest can be reused.
  An identical active candidate returns success with the same ID. Discard
  only abandoned staging and obsolete generations after verified commit.
  Leave room to detect the recorded post-pointer-write fault without
  changing the success criteria for a process restart.
- Keep recovery explicit. Reverify the chosen digest and current recovery
  state under the writer. An old choice while the store is already Ready
  or an unavailable choice leaves the pointer alone. Select a verified
  generation and reopen it. The previous candidates remain available
  immediately after this action.
- Maintain the single coordinator for the application process, including
  Activity recreation. General test instances still use isolated roots.
  Recovery and disk-backed calls run on the I/O dispatcher. All user-facing
  state transitions and navigation use the main dispatcher.

## Screen and resource checklist

Follow the interrupted restore and interrupted reconciliation mockups. A
recoverable store opens its recovery screen before the three tabs. Present
verified choices with their known dates and affected years. The primary
action opens the selected complete version. Failure shows a retryable
diagnostic and keeps the choices. With no verified local choice, show the
unavailable state and the help path. First-use Welcome remains reserved for
Empty. Successful recovery opens Calendar on the activated snapshot exactly
once, without replaying any interrupted write.

Add stable semantics for the recovery surface, each listed choice, confirm,
retry and the empty-choice message. Supply meaningful labels, ordered focus,
48 dp controls and a scrollable body for compact and large-text profiles.
Capture the applicable states with synthetic data.
[Restore recovery mockup](../../specification/chapters/03-reports-data/03-03-data-and-settings-screens.md#restore-review-and-recovery) ·
[Data health mockup](../../specification/chapters/03-reports-data/03-03-data-and-settings-screens.md#data-check-carryover-and-repair)

## Verification

Baseline on December 1 used Python 3.13.7, Gradle 8.14.3 and JDK 21. A fresh
`:app:testDebugUnitTest --rerun` passed 60 tests. The candidate review
recorded fixture and prior fault evidence. A compiled-coordinator probe
confirmed that removing one active ledger left the old digest marked Ready,
and that a null-base publish during Recoverable replaced the pointer and
purged the damaged generation. The production host routes Recoverable to
Welcome. [Probe and baseline](final-candidate-dispositions.md#baseline-record)

Use the [Calendar fixture](../../qa/fixtures/calendar-2026.manifest.json) and
fixed clock January 16, 2026 in the debug app. For a second complete
generation add the existing linked 2027 ledger from the [History fixture](../../qa/fixtures/history-fixture/history-2027.manifest.json).
The closeout must include the following new assertions.

| Case | Expected evidence |
| --- | --- |
| Active ledger deleted | Removing the second ledger leaves a shape-valid subset. Reopen returns Recoverable with the first digest only. Candidate writes and recovery choices leave both directories byte-identical. |
| Bad pointer and both generations | Invalid or absent pointer exposes both verified generations. A null-base publish returns `RECOVERY_REQUIRED`. Selecting the first pointer restores the Calendar fixture digest `03e9e1757f73015b356b900703a13a88390e854f274c7bce78bd2f9f00c7aea9`. |
| No valid choice | A mismatching active generation with no verified alternative displays the unavailable recovery state. Back and restart keep the stored bytes. |
| Staging and interruption | Inject failures while writing, after staging before pointer replacement, on low space, and just after pointer replacement. The first cases retain the prior verified store. The last opens the new verified generation on restart. Retry leaves one committed write. |
| Stale or repeated recovery | Recovery happens under the writer. A stale screen after another recovery cannot replace the active generation. An invalid digest or an entry deleted after the screen loaded cannot update the pointer. |
| Host flow | Seed two generations, damage the pointer and verify the normal app opens recovery without rendering Calendar or Welcome. Recover and assert 90 h annual and 20 h sick. Rerun Welcome and first setup from Empty. |
| Upgrade | An intact generation made by the baseline app opens with the same ID and contents. Opening or browsing writes nothing. |

From `android/`, run `./gradlew --no-daemon :app:testDebugUnitTest :app:lintDebug :app:assembleDebug`
with the pinned README environment. Run the device cases on a disposable
API 36 `fedleave_test` store under the owner’s device schedule. The test
harness clears the private app store. Record interrupted write, restart,
compact, large-text and TalkBack evidence in the I04 QA follow-up. Physical
device durability and signed upgrade remain release gates.

## Handoff

Append evidence to the I04 QA report and leave the historical review intact.
Obtain a fresh review on the exact candidate before closing I04-FC01.
The first consumers are [reviewed ledger writes](I06-I10-reviewed-ledger-writes.md)
and [backup and restore follow-up](I16-I17-backup-restore-follow-up.md).
Update the Android developer README for the new recovery entry point and
private-store transaction sequence in the implementation change.
