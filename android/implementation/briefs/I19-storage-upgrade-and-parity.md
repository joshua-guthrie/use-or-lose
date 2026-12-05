# Storage and interchange verification

## Assignment

Planner-prepared R3 brief, December 1, 2026. Source baseline
`80e99b578ad3e14ae6592a97aabe500407adf8a4`, production revision `2fe230d`,
specification v1.4. This brief addresses I19-03, I03-FC01 and the
storage portion of I04-FC02. Verify supported archive and loose-file interchange
on installed Linux, Windows and Android builds.

[Owner storage directive](../../../passdown.md#storage-compatibility-policy-november-30-2026) ·
[Storage design](../../specification/detailed-design/DD-I04-01-storage-compatibility.md#desktop-default-path-safety) ·
[I19 review](../../reviews/code/I19.md#findings) ·
[I03 review](../../reviews/code/I03.md#final-candidate-supplement-november-30-2026)

## Behavior and contracts

### Verify portable format across releases

The baseline uses two explicit oracles. `97d10bc` is the installed 1.1.1
release source revision named by [the installer pointer](../../../installers/BUILD.txt).
`2fe230d` is the integrated Android source and contains later shared
operations that the published installer does not supply. Existing pins to
`7041ce9e` document historical fixture provenance. Preserve those inputs
as historical fixtures. Do not change historical metadata to claim they
were generated later.

Record import source and
oracle identity independently of editable package metadata, and direct
test generation to a disposable output directory. Preserve all
timestamp-independent data, IDs and golden amounts for the original
Calendar cases. Run a reference check against the source archive or
installed desktop corresponding to the exact manifest. Record the
current generator and fixture digests with the newly reproduced fixture.
Keep each fixture used by the normal app build isolated from personal
data and from runtime release assets.

Keep the permanent historical fixture check. At minimum, retain one original
schema-v1 desktop store, a supported single-year backup, a formerly
voided/superseded representation, a
linked successor carrying an unknown additive field, and an unsupported
schema that must be safely rejected. A manifest records release source,
original format, input digests, clock, relevant fields, exact result and
whether normalization is expected. Review or discard any synthetic
fixture that cannot be regenerated or independently attributed. I08-03's
strict write serialization decision is closed: [SC2](storage-compatibility-plan.md#sc2--one-physical-ledger-serializer-decision-3-option-a)
requires one shared LF writer. Parsed archive parity is still required but does
not prove exact bytes for current equivalent writes. Use [SC4](storage-compatibility-plan.md#sc4--release-oracle-re-verification-and-interchange-rehearsal)
for oracle re-verification and separate archive and loose-file evidence.
Recheck the identity of the supported Use or Lose desktop reference (recorded
v1.1.1, `97d10bc`) and bind results to the exact candidate.

## Screen and resource checklist

For installed interchange, preserve the Android backup notice and restore review
layouts, verify real receiving apps, and collect agreed device and desktop
screens on synthetic records. Keep the public desktop download URLs and
release assets outside the scope of this work.

## Verification

Run the current [path tests](../../../tests/test_config_default_data_dir.py),
[lock tests](../../../tests/test_datastore_locking.py),
storage safety, archive/merge and GUI bridge tests, the full desktop check and
Android host regressions. Record toolchain, fixtures and exact checks.

**Historical source controls (December 1, 2026).** The focused
128-test desktop run included path, locking, carryover, storage,
read-facade, export and import cases. The prior review confirmed five
matching fixture tree digests and all nine Calendar goldens after
translating the operation name. A separate host
check ran both CLI archive directions against 1.0.0 (`e05adaf`), 1.1.0
(`ea196b6`) and 1.1.1 (`97d10bc`). All three read the I20 schema-v1
archive and the I20 CLI read each archive back. The year ledgers, config
and cached holidays matched after parsing, including the added Unicode
and fractional-hour field on 2027. This source-level probe is not installed
interchange evidence or an acceptance matrix for the current candidate.
[Candidate verification](../../reviews/code/I19.md#candidate-verification)

For release, install the signed Android candidate over the prior supported
build where applicable, reinstall, and restore a saved archive. Verify
Linux GUI → Android, Android → Linux GUI, Windows GUI → Android and
Android → Windows GUI with real receiver and file picker. Include a manual
year, linked successor, expired and extended lots, parental leave, Unicode
comments and cached holidays. Hash files around cancel, rejected input and
read-only checks. Run COPY-01/02/03 separately with real open/edit, independent
input/received/untouched hashes and current-platform LF parity on identical
pre-edit inputs. [SC4 evidence](storage-compatibility-plan.md#sc4--release-oracle-re-verification-and-interchange-rehearsal) ·
[Interchange and recovery acceptance](../../specification/verification/acceptance-tests.md#storage-and-interchange-acceptance)

## Handoff

Use the approved storage plan to admit parity work. Obtain a
fresh code review on the exact source, keep the release owner gate,
and update the Android developer README if fixture or run instructions
change.
