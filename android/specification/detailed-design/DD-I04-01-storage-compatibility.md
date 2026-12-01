# DD-I04-01 · Storage compatibility and recovery

## Identity and scope

Planner draft, December 1, 2026. Specification v1.4 at
`80e99b578ad3e14ae6592a97aabe500407adf8a4`. The November 30 owner directive
requires upgrades to retain readable data and desktop, CLI, and Android to
read each other's JSON in both directions. The first work items are
I04-FC01, I04-FC02 and I19-03. I06-FC01, I17-01/02/03 and I18-01 depend on
the same reviewed-generation contract.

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
The approved v1.4 parity chapter canonicalizes object key order for semantic
comparison. The I08 brief and owner policy also reference byte-for-byte
CLI writes. The current CLI codec emits indented, insertion-ordered JSON
with a final newline. Keep that output stable. Require exact byte equality
for untouched files and timestamp-controlled exact comparisons wherever
the brief requires them. The owner needs to settle whether changed Android
and CLI ledgers must share the same physical serialization, or whether a
canonical JSON comparison of the changed ledger satisfies that part of the
policy.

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

### Prior Android builds

`34bfa36` changed both the package ID and the no-backup directory name.
The earlier package `com.westmouthbay.fedleave` used `no_backup/fedleave/`.
The current package `com.westmouthbay.useorlose` uses `no_backup/useorlose/`.
An ordinary app cannot read another package's private storage. The review
found no committed build using the old directory with the new package ID
before that switch. Verify release and owner-test inventory before planning
same-package migration or an owner-controlled export for private old
debug data. Any confirmed same-package path adoption belongs in an explicit
startup operation outside `open()` and must preserve all generation and
recovery bytes. The install/update/reinstall gate also requires a real
portable-restore test.

[I04-FC02](../../reviews/code/I04.md#final-candidate-supplement-november-30-2026)

## Desktop default-path adoption

The current and pre-rename desktop paths share the same parent on each
platform. Resolve the parent using the existing precedence. The source is
`fedleave` and the destination is `use-or-lose`.

| Platform | Parent in order of precedence |
| --- | --- |
| Linux | `XDG_DATA_HOME`, then the user's `.local/share` |
| Windows | `LOCALAPPDATA`, then `XDG_DATA_HOME`, then the user's `AppData/Local` |

Use a read-only decision step and a separate adoption operation. Explicit
`--data-dir`, a GUI custom directory, and the trusted
`USE_OR_LOSE_MCP_DATA_DIR` select their existing stores directly. Backend
version/help/discovery keep their read-only behavior. For the ordinary
default store, when the legacy directory is the only populated default,
adopt the entire directory at one reviewed startup boundary. Include
backups, cache, pending recovery artifacts and unknown files. Recheck both
paths under cross-process coordination. Reuse the installed old lock
contract where available, and ensure that a still-running prior version
cannot be moved underneath a write. Use an atomic same-parent move or
preserve the old directory and surface a retryable error. Verify the
coordination and rename mechanism on Windows as well as Linux.

If the destination already exists, preserve both directories and show their
selection or explicit import path. A directory created by a previous
attempt and an actual second store both remain on disk until verified.
Malformed, inaccessible and symbolic-link default paths require a clear
diagnostic and preservation. After a successful adoption, reads and writes
through the default path see the exact migrated data. A retry sees the
destination and has no migration work. A failed adoption leaves the source
readable and prevents a mutation from creating an empty competing store.
Canonical import remains the explicit mechanism for combining two stores.

The owner approved automatic first-run adoption. The scope of “first run”
still needs a decision for standalone CLI preview and read commands.
The recommended implementation starts adoption on the first GUI session or
first CLI mutation. Ordinary CLI reads and previews can resolve a sole
legacy default root without changing it. This preserves the existing
read-only command promise. Including a first CLI read in automatic adoption
would need an explicit exception in the desktop architecture and its tests.
Determine Windows locking and directory adoption before committing to the
desktop implementation path.

[Desktop architecture](../../../docs/ARCHITECTURE.md#compatibility-policy) ·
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
- Desktop migration fixture. Copy the pinned 2026 and linked 2027 ledgers
  into the old default root with an extra backup file. Compare all bytes
  after adoption. Exercise restart, two new invocations, old-writer busy,
  target collision, and permission/I/O failure. Confirm read-only explicit
  and MCP calls have no effects on either default root.
- Required release evidence. Retain signed handset update, reinstall and
  restore evidence and all four installed Linux and Windows GUI interchange
  directions. Host and emulator tests support those gates.

The Android generation and recovery contract restates approved I04 and
04.02 invariants. Desktop activation scope and physical write-parity
interpretation remain owner decisions. Legacy Android package data handling
depends on the old-build inventory. The first assignment is
[I04 recovery hardening](../../implementation/briefs/I04-recovery-hardening.md).
