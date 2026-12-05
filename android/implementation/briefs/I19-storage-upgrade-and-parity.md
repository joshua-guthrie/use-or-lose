# I19 follow-up · Legacy desktop upgrade and compatibility gate

## Assignment

Planner-prepared R3 brief, December 1, 2026. Source baseline
`80e99b578ad3e14ae6592a97aabe500407adf8a4`, production revision `2fe230d`,
specification v1.4. This brief addresses I19-03, I03-FC01 and the
storage portion of I04-FC02. The desktop migration rehearsal is separate
from regeneration of the shared fixtures. Installed Windows, Linux and
Android interchange remains a release gate.

[Owner storage directive](../../../passdown.md#storage-compatibility-policy-november-30-2026) ·
[Storage design](../../specification/detailed-design/DD-I04-01-storage-compatibility.md#desktop-default-path-migration) ·
[I19 review](../../reviews/code/I19.md#findings) ·
[I03 review](../../reviews/code/I03.md#final-candidate-supplement-november-30-2026)

## Behavior and contracts

### Change A · Document and verify manual desktop migration

The [December 5 final owner decision](storage-compatibility-plan.md#owner-final-decision-december-5-2026)
supersedes automatic first-run adoption. Legacy desktop users move their files
themselves from `fedleave` to `use-or-lose`: copy the complete store with both
versions stopped, keep the original aside through verification, and delete it
only on success. Follow the [manual procedure](storage-compatibility-plan.md#manual-desktop-procedure)
for conflicts and path overrides. No migration code, wizard, installer move or
maintenance tool is in scope. SC1-GATE-09 remains deferred and native cutover
stays disabled on Linux and Windows; keep the existing startup safeguards.

Android never had an installed FedLeave build; `useorlose` has been its data
directory from the first installation. Keep normal same-package retention,
reinstall and Restore verification, not a cross-package migration.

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

No desktop migration screen or resource change. Keep the existing startup
preservation, warning and write-refusal behavior separate from the manual steps.
For the manual gates, preserve the Android backup notice and restore review
layouts, verify real receiving apps, and collect agreed device and desktop
screens on synthetic records. Keep the public desktop download URLs and
release assets outside the scope of this work.

## Verification

In installed [SC4](storage-compatibility-plan.md#sc4--release-oracle-re-verification-and-interchange-rehearsal),
use disposable Linux and Windows profiles with the pinned History fixture, a
backup and an opaque file. Follow the written manual steps; check original
preservation through verification, copied bytes, first CLI/Calendar open and
balances, then normal write and reopen after scratch cleanup. Verify the
instructions stop safely when the destination already has data. This verifies
the instructions, not automatic behavior.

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

The first change is documentation and installed rehearsal, not production
startup, locking or migration work.
The second can change the fixture builder and manifests, attributed
fixtures, host/Android parity checks and their developer documentation.
Use the approved storage plan to admit parity work. Obtain a
fresh code review on the exact source, keep the release owner gate,
and update the Android developer README if fixture or run instructions
change.
