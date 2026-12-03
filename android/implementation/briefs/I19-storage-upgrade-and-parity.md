# I19 follow-up · Legacy desktop upgrade and compatibility gate

## Assignment

Planner-prepared R3 brief, December 1, 2026. Source baseline
`80e99b578ad3e14ae6592a97aabe500407adf8a4`, production revision `2fe230d`,
specification v1.4. This brief addresses I19-03, I03-FC01 and the
storage portion of I04-FC02. Desktop upgrade behavior should land
separately from regeneration of the shared fixtures. Installed Windows,
Linux and Android round trips remain a release gate.

[Owner storage directive](../../../passdown.md#storage-compatibility-policy-november-30-2026) ·
[Storage design](../../specification/detailed-design/DD-I04-01-storage-compatibility.md#desktop-default-path-adoption) ·
[I19 review](../../reviews/code/I19.md#findings) ·
[I03 review](../../reviews/code/I03.md#final-candidate-supplement-november-30-2026)

## Behavior and contracts

### Change A · Adopt a legacy desktop default safely

**Superseded for implementation, December 2, 2026.** The original startup,
collision and package-inventory proposal below is retained for context, not as
instructions. [SC1](storage-compatibility-plan.md#sc1--desktop-default-directory-adoption-decision-1)
requires all default-store use (including CLI reads/previews) to adopt first,
except metadata-only use; explicit, MCP and smoke selection bypass adoption.
Verified empty new permits adoption; ordinary verified collisions keep new and
remove old including backups. Failure or ambiguity instead requires preservation,
warning, durable source protection and fail-closed fallback writes if unprotected.
Native Linux/Windows proof is required; macOS is outside acceptance/installer
scope, and the old Android package transfer question is closed.

Read [config.get_default_data_dir](../../../src/useorlose/config.py#L199),
[LockedCommand.invoke](../../../src/useorlose/locking.py#L49),
[Calendar startup](../../../src/useorlose_gui/app.py),
[Backend.data_directory](../../../src/useorlose_gui/backend.py),
[Analytics startup](../../../src/useorlose_analytics/app.py) and
[the existing desktop compatibility policy](../../../docs/ARCHITECTURE.md#compatibility-policy).
The pre-rename resolver and lock are available with
`git show 4ece606^:src/fedleave/config.py` and
`git show 4ece606^:src/fedleave/locking.py`.

The owner approved automatic first-run adoption from `fedleave` to
`use-or-lose`. Keep resolution side-effect-free until reaching the
approved adoption entry. Apply the policy only when the app actually uses
the default path. Explicit paths, MCP-selected stores and data-independent
CLI actions retain their behavior. Calendar and Analytics must agree with
the CLI about the selected path before sending requests or reading
directly. Test the import command's separate lock path as well as the
ordinary CLI wrapper.

If the legacy root is the only default store, move its complete directory
under verified coordination. Preserve backups, recovery journals, unknown
data and exact bytes. The physical move neither imports nor rewrites data.
Do not follow symlink defaults. If both paths exist, a prior process is
active, an I/O error occurs, or the move primitive is unavailable,
preserve both paths and provide a retry or explicit store-selection
instruction. A failed attempt cannot silently create a second default
store. Keep the existing exit codes and stderr/JSON separation.

**Original decision proposal (superseded by SC1).** The then-current desktop policy prohibits writes from
startup and read-only operations. The recommended first-run trigger is the
first ordinary GUI session or first CLI data mutation, with a read-only
legacy fallback for CLI queries and previews. An alternative is adoption on
the first CLI data-access command, including a read, with a narrowly
approved exception to the no-write promise. Help, version, discovery and
explicit paths remain read-only in either proposal. Verify the Windows
move and synchronization mechanism before implementation. Resolving
concurrent old GUI/CLI processes is part of the regression contract.

The Android path rename differs from desktop. The old and new package IDs
have separate private storage. No tracked revision used the new ID with the
old private path. Confirm whether any old Android installation with data
exists before implementing path adoption. Use an owner-approved transfer for
cross-package records, and test normal same-package retention regardless.

### Change B · Verify portable format across releases

The baseline uses two explicit oracles. `97d10bc` is the installed 1.1.1
release source revision named by [the installer pointer](../../../installers/BUILD.txt).
`2fe230d` is the integrated Android source and contains later shared
operations that the published installer does not supply. Existing pins to
`7041ce9e` document historical fixture provenance. Preserve those inputs
as historical fixtures. Do not change historical metadata to claim they
were generated later.

Fix the general fixture builder's obsolete `fedleave` imports and the
manifest/adapter pay-period operation name. Record import source and
oracle identity independently of editable package metadata, and direct
test generation to a disposable output directory. Preserve all
timestamp-independent data, IDs and golden amounts for the original
Calendar cases. Run a reference check against the source archive or
installed desktop corresponding to the exact manifest. Record the
current generator and fixture digests with the newly reproduced fixture.
Keep each fixture used by the normal app build isolated from personal
data and from runtime release assets.

Add a permanent historical fixture check. At minimum, retain one original
schema-v1 desktop store, a pre-rename default directory, the legacy
single-year envelope, a formerly voided/superseded representation, a
linked successor carrying an unknown additive field, and an unsupported
schema that must be safely rejected. A manifest records release source,
original format, input digests, clock, relevant fields, exact result and
whether normalization is expected. Review or discard any synthetic
fixture that cannot be regenerated or independently attributed. I08-03's
strict write serialization decision is closed: [SC2](storage-compatibility-plan.md#sc2--one-physical-ledger-serializer-decision-3-option-a)
requires one shared LF writer. Parsed archive parity is still required but does
not prove exact bytes for current equivalent writes. Use [SC4](storage-compatibility-plan.md#sc4--release-oracle-re-verification-and-interchange-rehearsal)
for oracle re-verification and separate archive and loose-file evidence.
Use the archived 1.0.0 and 1.1.0 desktop source references as well as 1.1.1.
These span the directory rename and the switch to pure data models.

## Screen and resource checklist

Desktop GUI adoption uses the existing startup/error presentation. Display
both paths, reason, preservation status and retry/explicit-selection guidance
on failed or unsafe adoption. The former collision path-selection rule is
superseded by SC1's automatic handling of ordinary verified collisions. Keep
file and command diagnostics actionable.
For the manual gates, preserve the Android backup notice and restore review
layouts, verify real receiving apps, and collect agreed device and desktop
screens on synthetic records. Keep the public desktop download URLs and
release assets outside the scope of this work.

## Verification

In a temporary per-user root create `fedleave` from the pinned History
fixture, and add a backup and a file the current app does not understand.
Run a first data command and load the Calendar from the default path.
After the approved adoption point, the renamed root contains the exact
original map and the balances match the pinned ledger. Repeat on first
run, process restart, Linux XDG/home, Windows LOCALAPPDATA/fallback,
permission failure, target collision, two simultaneous new processes,
busy old process, and explicit or MCP directory. Compare raw hashes.
Use a Windows process for rename and open-file behavior.

Run the current [path tests](../../../tests/test_config_default_data_dir.py),
[lock tests](../../../tests/test_datastore_locking.py),
storage safety, archive/merge and GUI bridge tests. The December 1 focused
128-test desktop run included path, locking, carryover, storage,
read-facade, export and import cases. The prior review confirmed five
matching fixture tree digests and all nine Calendar goldens after
translating the operation name. Re-run those and the full desktop check
and Android host regressions after changing the builder. A separate host
check ran both CLI archive directions against 1.0.0 (`e05adaf`), 1.1.0
(`ea196b6`) and 1.1.1 (`97d10bc`). All three read the I20 schema-v1
archive and the I20 CLI read each archive back. The year ledgers, config
and cached holidays matched after parsing, including the added Unicode
and fractional-hour field on 2027. This was a source-level probe.
Record toolchain, fixtures and exact checks.
[Candidate verification](../../reviews/code/I19.md#candidate-verification)

For release, install the signed Android candidate over the prior supported
build where applicable, reinstall, and restore a saved archive. Verify
Linux GUI → Android, Android → Linux GUI, Windows GUI → Android and
Android → Windows GUI with real receiver and file picker. Include a manual
year, linked successor, expired and extended lots, parental leave, Unicode
comments and cached holidays. Hash files around cancel, rejected input and
read-only checks. [Interchange and recovery acceptance](../../specification/verification/acceptance-tests.md#storage-and-interchange-acceptance)

## Handoff

The first change may affect desktop config/path resolution, CLI locking and
GUI startup/diagnostics, regression tests and desktop architecture docs.
The second can change the fixture builder and manifests, attributed
fixtures, host/Android parity checks and their developer documentation.
Use the approved storage plan, not the original activation proposal above, to
admit startup and parity work. Obtain a
fresh code review on the exact source, keep the release owner gate,
and update the Android developer README if fixture or run instructions
change.
