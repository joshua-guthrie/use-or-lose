# DD-I04-01 · Storage compatibility and recovery

## Identity and scope

Planner draft, December 1, 2026. Specification v1.4 at
`80e99b578ad3e14ae6592a97aabe500407adf8a4`. The November 30 owner directive
requires upgrades to retain readable data and desktop, CLI, and Android to
read each other's JSON in both directions. The first work items are
I04-FC01, I04-FC02 and I19-03. I06-FC01, I17-01/02/03 and I18-01 depend on
the same reviewed-generation contract.

**December 2, 2026 disposition:** the [approved storage plan and sign-offs](../../implementation/briefs/storage-compatibility-plan.md#owner-sign-offs-answered-december-2-2026)
supersede this draft's unresolved startup scope, preserve-all-collisions rule,
physical parity question and old-package inventory question. The
[December 5 final owner decision](../../implementation/briefs/storage-compatibility-plan.md#owner-final-decision-december-5-2026)
supersedes automatic desktop adoption and cleanup. These requirements are not
evidence of implementation.

[Owner directive](../../../passdown.md#storage-compatibility-policy-november-30-2026) ·
[Canonical storage and recovery](../chapters/04-architecture/04-02-device-storage.md) ·
[Storage gates](../verification/acceptance-tests.md#storage-and-interchange-acceptance) ·
[I04 final-candidate supplement](../../reviews/code/I04.md#final-candidate-supplement-november-30-2026)

## Portable formats

Keep schema-v1 paths, field types and leave-year identity. Preserve canonical
configuration, stored schedules, year-scoped transaction IDs, lot and parental
provenance, Unicode text, cache contents, and compatible additive fields.
Shape detection handles the documented single-year backup signature before
validating the resulting schema-v1 input. The published desktop behavior
remains the oracle for historical input. Preserve original bytes on reads,
cancelled operations and rejected writes. Apply the documented legacy history
normalization only through an operation where the existing contract permits it.
Report an unsupported schema before admitting a candidate. Keep private
generation pointers, presentation settings and recovery metadata out of
portable archives.

Treat raw-byte parity and accounting parity as separate assertions in tests.
Canonicalized key order is a semantic comparison only. The owner selected
[SC2 Option A](../../implementation/briefs/storage-compatibility-plan.md#sc2--one-physical-ledger-serializer-decision-3-option-a):
CLI and Android use one Python serializer for equivalent newly encoded files
on identical inputs (including IDs, row order and timestamps). It emits
insertion order, two-space indentation, ASCII escapes, finite numbers only and
exactly one terminal LF in UTF-8, including on Windows. Previously written
CRLF and sorted Android JSON stay intact until an ordinary edit changes the
file. Require exact hashes for untouched files, not a reformat sweep. A codec
change does not bump the schema or reidentify an existing generation.

[Canonical compatibility](../chapters/04-architecture/04-01-core-and-compatibility.md#parity-fixtures) ·
[I08-03](../../reviews/code/I08.md#findings)

## Android private generations

Keep `StoreCoordinator.open()`, `publish(candidate, expectedBase, fingerprint)` and
`recover(generationId)`. The application gives callers one coordinator per
private store in the process. Perform disk work on an I/O dispatcher. Return
an immutable map of verbatim UTF-8 text for the active snapshot. A generation
is complete when the canonical map passes validation and the I04 tree digest
of its decoded bytes equals its directory ID. The pointer's schema and ID
must be valid before resolving that directory. Verify both active reads and
recovery choices. A validated directory with obsolete schema or a damaged
file set must be preserved for diagnosis.

| Open result | Meaning and permitted operation |
| --- | --- |
| `Empty` | No active pointer or finalized generation requiring recovery. Stage-only files are outside the active store. First setup or restore may publish with a null expected base. |
| `Ready(snapshot)` | A valid pointer selects a verified generation. A write uses exactly `snapshot.generationId` from its review. A different current identity triggers a fresh review. |
| `Recoverable(choices)` | The active pointer is absent or damaged while finalized data exists, or it selects an invalid generation. Only a verified listed generation may be selected. An empty list is a recovery state with no local choice. |

Resolve the current state and compare the expected base under the same
mutex as publication. A recoverable state rejects normal publication with
`PublishResult.Rejected` and code `RECOVERY_REQUIRED`. A base mismatch
returns `StaleBase`. A candidate identical to the verified active generation
is a successful no-op. An ordinary publish stages files in a unique directory
under `candidates/`, verifies the complete staged bytes, flushes them and
their directory entries, and promotes the verified directory under its
digest. Reuse an existing verified digest directory. If the digest directory
exists with invalid contents, preserve it and report a storage error for
review. Atomically replace and durably flush the pointer only after promotion.
Retain the previous verified active generation and clean up after commit.
If a failure happens after pointer replacement, a reopen determines the
committed state before a retry. Use the I/O test seam to distinguish
promotion, pointer replacement, and post-publication faults.

The recovery command verifies its requested choice again inside that mutex.
An obsolete recovery screen cannot switch a store that has become Ready.
Recovery rewrites only the pointer and leaves the generation choices on
disk. A full process restart reads the new active pointer and never replays
the operation that led to recovery. The Calendar host shows the recovery
state ahead of Welcome, normal tab navigation and ledger writes.

[Private store contract](../chapters/04-architecture/04-02-device-storage.md#write-and-recovery-model) ·
[Restore and recovery screens](../chapters/03-reports-data/03-03-data-and-settings-screens.md#restore-review-and-recovery)

### Restore representation and completion

On a verified Empty store only, a supported bare ledger or schema-v1 archive
with omitted/null `config` stages one `config.json` add in review, using the
blank-setup defaults (6.0/4.0 accrual rates and the reviewed device zone). This
does not change the stored year's dates, rates, history or policy, or infer
FMLA coverage. Malformed config is not absence. Config-bearing restores and
Ready stores keep existing Merge/Replace precedence and I04 validation.

Publish the entire unchanged bare input verbatim, or the exact `{` through `}`
span of each unchanged accepted envelope object. Refuse ambiguous duplicate
keys and require both unchanged-source provenance and type-preserving equality.
Review/disclose actual normalization or synthesis and encode only those changed
writes through SC2. Keep target bytes for no-ops and unrelated files. Review
binds archive, mode, base, defaults provenance and exact write bytes.

Only verified completion of the live apply that actually added defaults shows
the dedicated **OK** acknowledgment screen once. Back does not dismiss it;
Settings → Preferences is guidance only. OK clears the in-memory state and
continues to the refreshed Calendar. Rotation retains the active screen, not
another event. No persistence or replay across process restart or later restores.
[SC3 contracts](../../implementation/briefs/storage-compatibility-plan.md#sc3-restore-spans-provenance-and-completion)

**Share leave year** is a [separate follow-up after SC2](../../implementation/briefs/share-leave-year.md):
select a year and send a bare JSON attachment via the Sharesheet for desktop/CLI
import. A received bare ledger enters Android through Restore. Share backup
remains an envelope; the store stays private. SC4 exact-byte extraction is
test-only and does not depend on this feature.

### Prior Android builds

`34bfa36` changed both the package ID and the no-backup directory name in
source. The earlier `com.westmouthbay.fedleave` and `no_backup/fedleave/`
pair was never installed. Android builds have used `com.westmouthbay.useorlose`
and `no_backup/useorlose/` from the first installation. The FedLeave rename
has no Android migration path. Keep ordinary same-package update, recovery
and reinstall/portable-restore verification.

[I04-FC02](../../reviews/code/I04.md#final-candidate-supplement-november-30-2026)

## Desktop default-path migration

The current and pre-rename desktop paths share the same parent on each
platform. Resolve the parent using the existing precedence. The source is
`fedleave` and the destination is `use-or-lose`.

| Platform | Parent in order of precedence |
| --- | --- |
| Linux | `XDG_DATA_HOME`, then the user's `.local/share` |
| Windows | `LOCALAPPDATA`, then `XDG_DATA_HOME`, then the user's `AppData/Local` |

Explicit `--data-dir` or GUI custom settings take precedence over trusted
`USE_OR_LOSE_MCP_DATA_DIR`, then the platform default. The app does not move,
merge or purge a legacy store. Legacy desktop users follow the
[manual procedure](../../implementation/briefs/storage-compatibility-plan.md#manual-desktop-procedure):
close both versions, copy the whole store, keep the original aside while
verifying, and delete it only after success. On conflict or uncertainty,
preserve both. No wizard, installer move or maintenance tool is planned.

Keep the existing startup preservation, warning and write-refusal safeguards.
SC1-GATE-09 is deferred, not passed, and automatic cutover remains disabled.
macOS is outside installer and acceptance scope; there is no Library scan.

[Desktop architecture](../../../docs/ARCHITECTURE.md#desktop-data-directory-and-startup) ·
[Current default path](../../../src/useorlose/config.py#L199) ·
[CLI locking](../../../src/useorlose/locking.py#L49)

## Verification and disposition

- Android recovery fixture. Publish the Calendar fixture and then a two-year
  generation. Remove only the second ledger from the active directory.
  Expect recovery with the prior verified generation. Null-base publish
  rejects with `RECOVERY_REQUIRED`; neither tree changes. Selecting the
  prior digest returns to Calendar with the fixture's 90 h annual and 20 h
  sick on January 16, 2026. Repeat with an invalid pointer, no valid choice,
  a staged-only directory and faults on both sides of publication.
- Upgrade fixtures. Keep exact historical schema-v1 inputs separately from
  newly generated parity fixtures. Pin release revision, generated or
  extracted synthetic source, file hashes, dates, expected IDs and
  normalized fields. Include older legacy single-year backup, prior default
  path, reviewed void/superseded normalization, linked ancestry with an
  unknown additive field, and a schema the app must reject. Current 1.1.1
  oracle source is `97d10bc97f7e69647e57b56e39ed52fc8cd1f893`.
- Desktop migration rehearsal. Use a disposable old-default profile with the
  pinned 2026 and linked 2027 ledgers and a backup. Follow the documented manual
  steps on installed Linux and Windows builds; verify original preservation,
  exact copied bytes, expected data on first open, and an ordinary write and
  reopen after cleanup. Preserve existing gated-startup safety regressions
  separately. [SC4 evidence](../../implementation/briefs/storage-compatibility-plan.md#sc4--release-oracle-re-verification-and-interchange-rehearsal)
- Required release evidence. Retain signed handset update, reinstall and
  restore evidence and all four installed Linux and Windows GUI interchange
  directions. Host and emulator tests support those gates.

The Android generation and recovery contract restates approved I04 and
04.02 invariants. [I04 recovery hardening](../../implementation/briefs/I04-recovery-hardening.md)
and reviewed I17 Restore are the base; the
[SC0–SC4 checkpoints](../../implementation/briefs/storage-compatibility-plan.md)
govern the remaining behavior and evidence.
