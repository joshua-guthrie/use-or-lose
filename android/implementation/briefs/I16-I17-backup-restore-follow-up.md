# I16 and I17 follow-up · Portable backup and reviewed restore

## Assignment

Planner-prepared R3 brief, December 1, 2026. Source baseline
`80e99b578ad3e14ae6592a97aabe500407adf8a4`, production revision `2fe230d`,
specification v1.4. The share handoff correction can proceed independently.
Restore depends on the I04 coordinator's verified Empty, Ready and
Recoverable results. Keep the shared archive envelope and import engine and
the existing CLI publishing and recovery contract.

[I16-01/02](../../reviews/code/I16.md#findings) ·
[I17-01 through I17-04](../../reviews/code/I17.md#findings) ·
[Storage design](../../specification/detailed-design/DD-I04-01-storage-compatibility.md) ·
[Portable backup and restore](../../specification/chapters/04-architecture/04-02-device-storage.md#portable-use-or-lose-archive)

Read [ShareBackupViewModel](../../app/src/main/java/com/westmouthbay/useorlose/calendar/ShareBackupViewModel.kt),
[ReportExporter](../../app/src/main/java/com/westmouthbay/useorlose/share/ReportExporter.kt),
[RestoreViewModel](../../app/src/main/java/com/westmouthbay/useorlose/calendar/RestoreViewModel.kt),
[RestoreReviewScreen](../../app/src/main/java/com/westmouthbay/useorlose/calendar/RestoreReviewScreen.kt),
and the picker/result callbacks in [UseOrLoseApp](../../app/src/main/java/com/westmouthbay/useorlose/ui/UseOrLoseApp.kt).
Check [build_archive](../../../src/useorlose/import_storage.py),
[plan_import](../../../src/useorlose/importing.py), the two restore adapters
in [useorlose_maintenance](../../bridge/src/useorlose_maintenance.py),
and the [Android build list](../../app/build.gradle.kts).

## Behavior and contracts

### Change A · Share the bytes for the confirmed action

The notice precedes an export. Confirm captures the current verified
generation once, builds the shared schema-v1 envelope with the existing
Android origin label, and hands off exactly that file. Prepare and Confirm
may share a read result only if it is attached to that selected generation
and the request is still current. An easier implementation is fresh export
on each confirmation. Abandon obsolete results when a user cancels or a
new action replaces them. The active store stays byte-identical.

Keep backup and report caches separate. Close the unique file before exposing
its URI. Repeated shares within the same second get different paths. Backup
uses `application/json`, `ACTION_SEND`, `EXTRA_STREAM` and the temporary
read grant. The existing PDF and PNG callers keep their MIME types. Retain
the latest five backup artifacts under the accepted retention rule and
revoke grants on removal. Show the export or launch failure and a retry
action. A receiver verifies the received bytes after the chooser closes.

### Change B · Restore with the packaged planner

**Supersession note (December 2, 2026).** The first-use proposal, original review
token and ordinary success-only route below are superseded where
[SC3](storage-compatibility-plan.md#sc3--reviewed-first-use-restore-without-config-decision-2)
stages defaults, binds exact write hashes, and shows a dedicated, in-memory **OK**
screen after verified completion that actually added defaults. Keep the 20 MiB
limit, strict UTF-8, reviewed Merge/Replace rules and I04 recovery. Unchanged bare
input and unchanged embedded object spans pass through verbatim. Parsed equality
does not prove physical parity: [SC2](storage-compatibility-plan.md#sc2--one-physical-ledger-serializer-decision-3-option-a)
alone encodes genuinely changed writes in shared LF form; [SC4](storage-compatibility-plan.md#sc4--release-oracle-re-verification-and-interchange-rehearsal)
verifies raw and semantic results separately. **Share backup** remains an envelope;
[Share leave year](share-leave-year.md) is separate, scheduled after SC2.

Bound the provider stream before allocating or decoding the complete file.
Keep the existing 20 MiB limit. Read at most the maximum plus one byte
to detect excess. Decode UTF-8 strictly and compute the selected archive's
identity over the original bytes. Report oversized, invalid, unreadable
and no-longer-authorized input. Closing the picker or review cancels any
pending callback. Use the host lifecycle scope and request identity to
avoid navigation from obsolete asynchronous work.

Treat Empty as an empty current mapping for preview, with a null publish
base and a distinct empty identity for the planner. Treat Recoverable as
requiring I04 recovery. Ready supplies both the file map and generation
identity. Preview operates on parsed files and the exact archive. The
returned token binds the mode, current identity and archive identity.
For the full archive's config branch, use the existing pure shape models
and rules validation on both platforms. Extract or move the lightweight
definitions behind a pure module and retain the existing desktop import
paths. Bundle the necessary pure module or modules in Gradle. The planner
validates the parsed object and writes the original compatible mapping
so additive fields survive. Android's Kotlin validator still checks the
complete staged store before publish.

**Original first-use proposal (disposition closed by SC3).** For a Ready store,
an absent or null incoming config leaves the active
config alone in either mode. For Empty with a legacy single-year or null
config backup, the planner needs a complete candidate to publish on
Android. Proposed behavior uses the existing blank-setup schema-v1
defaults in a reviewed separate config entry, with its normal configured
time zone and no inferred historical tour or coverage. Keep the imported
year bytes and dated schedule authoritative. Mark this successful path as
pending disposition until the default-config decision is approved. A missing
linked predecessor still blocks restore with its dependency error.

Apply recomputes against the current verified base and compares with the
token that the screen showed, including the mode and archive identity. If
the token or view state changed, display the fresh plan and require another
confirmation. Publish the exact reviewed writes over the current snapshot
only after a match, using the expected generation guard. A publish race
also returns to review. Keep the current safe Merge rules and the existing
Replace scope of included files. On success, reopen the exact activated snapshot
before continuing. Ordinary success retains its committed summary; staged-defaults
success follows the SC3 acknowledgment route. Record
nonempty Ready, first use, restore error, Back, process restart and
post-publish retry paths. Recovery stories go through the coordinator.

## Screen and resource checklist

Use the backup notice and restore recovery boards. Show the selected display
name, mode, review results including kept and affected counts, conflict
details, the next available action, and the committed summary. The 5 h and
8 h Force Balance conflict identifies the date, category and both values
and disables Merge apply. Mode changes receive their own review. Failure
preserves the current representation and offers the documented
retry/reselect action. Picker and chooser use native controls. Keep a
scrollable compact layout and assert spoken state changes for accessibility.

[Backups and picker](../../specification/chapters/03-reports-data/03-03-data-and-settings-screens.md#backups-and-system-file-picker) ·
[Restore and recovery](../../specification/chapters/03-reports-data/03-03-data-and-settings-screens.md#restore-review-and-recovery)

## Verification

Baseline. The I20 reviewer ran the packaged-source bundle with no desktop
site packages. Populated Merge kept the existing config and passed.
Populated Replace and empty Merge on the full archive raised
`ModuleNotFoundError` for `useorlose.config`. The earlier device suite starts
from a Ready store, passes null-config archives directly into the view model
and observes the chooser title and app cache. Those checks explain which
failures require new coverage. December 1 focused host tests passed.
[Candidate verification](../../reviews/code/I19.md#candidate-verification)

| Case | Exact expected check |
| --- | --- |
| STORE-SHARE-URI | Share the Calendar fixture, add 1 h annual use and share again immediately. Both granted URIs open after chooser return with correct JSON MIME, distinct files and the intended bytes. |
| T-DATA-RESTORE-02 | On a clean disposable app, pick the full synthetic archive from the real file picker. Cancel once at each stage, then restore. The first committed Calendar shows 90 h annual and 20 h sick on January 16, 2026. |
| STORE-RESTORE-MODES | Restore a full archive in both modes against a Ready store, leave unrelated years intact, and verify retained or replaced settings and cache entries. Repeat with a null config and current config preserved. |
| Legacy single year | After disposition, restore an approved historical independent ledger into Empty. Verify the config disclosed in the review, stable IDs and dated values. Reject a linked ledger missing its source. |
| Rejection and stale review | Use incompatible 5 h and 8 h forced balances, malformed input, denied/expired URI, and 20 MiB plus one byte. Change the generation after review and before apply. Compare active generation and hashes after each failure or cancel. |
| Durable completion | Use I04 fault seams before and after pointer publication. Confirm restart opens the verified result and produces no second write. Exercise the approved recovery screen where applicable. |

Run desktop archive, import and fixture regressions and the full `make check`.
Run a CPython probe with only the Gradle `prepareBridgePython` output, then
run Android unit tests, lint, assemble and the packaged device workflows on
the disposable fixture app. Obtain exact receiving-file and four installed
desktop GUI interchange results for release. Host JSON parity supports
those tests.

## Handoff

The expected files are the shared config/schema and import planner,
Android bridge include list, typed maintenance bridge, backup/restore view
models, the applicable cache and handoff helpers, host callbacks and
screen/tests. Add QA evidence and a fresh review tied to the post-fix
candidate. Account for any README changes to bridge packaging and platform
test procedure.
