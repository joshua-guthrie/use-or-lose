# I244 · Restore the independent phone-vs-CLI setup config check

[#244](https://github.com/joshua-guthrie/use-or-lose/issues/244) ·
follow-up to CORE-009 / roadmap 19a ([#219](https://github.com/joshua-guthrie/use-or-lose/issues/219))
and ACCT-001 / accounting review H-3
([#176](https://github.com/joshua-guthrie/use-or-lose/issues/176)).
**R3, planner-led**: the patch is test-only, but the test decides which
outputs count as equivalent across the D1 accrual-profile boundary. This
honors #244's planner-only scope. It does not authorize changes to
accounting, defaults, config serialization, or storage generations.

**Base and governing revision:** `origin/release/1.4.1` at
`d802d140bfdd23d802ea6ba33917fcf516d6f6dc`, verified against the remote
2026-12-28. [PR #246](https://github.com/joshua-guthrie/use-or-lose/pull/246)
merged at `e84e8dc31b5a51e67520ee0498a13f44942c2e22`; the prerequisite
is satisfied. Implement on `issue/244-config-parity-check`, targeting
`release/1.4.1`. No wait for #221 or #223 and no new policy decision is
needed for the verified comparisons below. Recheck the remote tip and
path overlap at dispatch; if the base moves, record the new full SHA
and reverify the recipe, pins and scope before proceeding.

### Exact write allowlist

- `tests/test_android_creation_config_parity.py` (new)
- `android/qa/reports/I244.md`, `android/implementation/passdowns/I244.md`
  (evidence outside the tested source snapshot)

Independent reviewer owns `android/reviews/code/I244.md`. All other
files are read-only, including `CreationBridgeTest.kt`,
`tests/android_bridge_support.py`, production Python/Kotlin, fixtures,
READMEs, root `passdown.md`, strings, CI and Gradle. No dependency change.

**No-conflict check (2026-12-28):** `gh pr list --repo
joshua-guthrie/use-or-lose --state open --limit 100` listed only #253
(I223, head `8588c0c42db78564b3a314e0806217803ba66aff`); its paginated
changed-file list has 12 paths and no overlap. The seven paths supplied
for in-flight I221 (its report view model and JVM test, `CoreModels.kt`,
`RendererByteParityTest.kt`, `useorlose_probe.py`, `row08_host_bridge.py`,
and `src/useorlose/render/__init__.py`) also have no overlap. Both checks
include the evidence paths and the reserved review path as well as the
new test.

### Contract

1. In `tests/test_android_creation_config_parity.py`, use the existing
   `android_bridge_support.bridge_call("creation", "manual_create", ...)`
   to run the real `android/bridge/src/useorlose_creation.py::create`
   entry point with schema version 1. Pass `config=None` and the frozen
   inputs below. Independently call the real desktop `init` through
   `android_bridge_support.cli` (`CliRunner` against `useorlose.cli.app`,
   reaching `src/useorlose/commands/data.py::init`). Give each CLI
   invocation a separate, not-yet-created path under pytest's `tmp_path`
   via the helper's `--data-dir`. Never use a live store. Require bridge
   `ok: true`, the expected `preview.standard_schedule` boolean and
   exactly the two staged file names below. Require CLI exit 0 and
   JSON `action: "applied"`, `initialization_mode: "manual"` and
   `pay_period_count: 26`. No network lookup; keep the CLI's default
   `python_holidays` source.
2. `test_flat_creation_matches_plain_cli_init`: use
   `standard_schedule=False` on the bridge and no profile flag on CLI
   `init`. `test_standard_creation_matches_standard_cli_init`: use
   `standard_schedule=True` on the bridge (what Kotlin's
   `ManualCreateRequest` sends by default) and `--standard-schedule`
   on fresh CLI `init`. In both cases use `assert_cli_bytes` or the same
   direct comparison: staged UTF-8 bytes against the bytes the CLI
   actually wrote, for **both** `config.json` and `leave_years/2027.json`.
   Require the corresponding CLI hashes below as well. Do not copy
   bridge data to the CLI directory, build expected config via shared
   helpers, reserialize either output, or substitute a hash comparison
   for comparing raw bytes. The test checks the adapters independently;
   it is not an independent implementation of leave accounting.
3. `test_standard_phone_and_plain_cli_differ_only_by_profile_key`:
   compare the standard bridge config with fresh plain CLI `init`.
   Require unequal raw config bytes, equal raw ledger bytes, and exactly
   one JSON difference: `rules.annual.standard_schedule_from_leave_year`
   is `2027` on the phone and absent from plain CLI config. Compare all
   remaining fields on parsed copies after checking/removing just this
   key; never use the reduced JSON for either byte comparison in item 2.
   The QA report must distinguish this known **different profile
   selection** from an unexpected difference with equivalent selections.
4. Leave `CreationBridgeTest.manualCreationMatchesTheDesktopReference`
   unchanged. It checks the default standard request on Chaquopy,
   including the bytes saved by the app in a scratch store. Confirm that
   its config and ledger pins are the same ones regenerated by standard
   CLI `init`. Before #219, it pinned plain CLI's config and ledger;
   #219 changed only the config expectation to the bridge's standard
   output ([review history](../../reviews/code/I219.md)). The new host
   test restores a live CLI reference; the device test is the separate
   check that the packaged app produces and preserves those bytes.
5. Do not use `accrual-profile` activation. The #219 reviewer tried
   activation after plain `init` for this fixture (`--from-year 2027
   --as-of 2027-01-16 --preview`) and got `STANDARD_FINAL_AMBIGUOUS`.
   Fresh `init --standard-schedule` is an existing CLI choice and needs
   neither activation nor a fingerprint apply. If either matched case
   differs, or the known difference is no longer exactly as described,
   keep the failing evidence and stop. Give the planner and owner the
   two commands/requests, hashes and a field-level diff. Do not widen
   exceptions, change pins to make a run green, or edit D1 rules, legacy
   config, canonical writes, or generation/publication code. Any
   difference requiring a product decision blocks closeout until the
   owner records its disposition.

### Backward-compatibility risk assessment

**Compatible by scope.** The allowlist adds a host test and records
only. The CLI's unflagged and standard choices, Kotlin request default,
bridge JSON, and stored bytes are not changed. Existing stores, clients
and workflows do not need migration or new dependencies; there is no
new format to test across versions. The main test risk is either hiding
a real regression by ignoring a field in both comparisons or calling
different profile choices a regression. The two full-byte checks and
separate single-key difference check address those risks. This fixture
uses a custom 1.25 h rate, not the D1 six-hour tier; the existing
accounting tests remain the authority for the 10 h final-period rule.

### Frozen fixtures and verification

Use the fresh 2027 input in
`android/app/src/androidTest/java/com/westmouthbay/useorlose/core/CreationBridgeTest.kt::manualCreationMatchesTheDesktopReference`.
There are no input files or golden updates. Pin the wire values:
`year=2027`, `leave_year_start="2027-01-10"`, `pay_periods=26`,
`annual_accrual=1.25`, `sick_accrual=4.0`, `timezone="America/New_York"`,
`config=null`. Pass balances in this order: `annual=0.0`, `sick=0.0`,
`comp=0.0`, `credit=0.0`, `travel_comp=40.0`, `time_off_award=0.0`,
`religious_comp=0.0`, `restored_annual=0.0`. The CLI equivalents use its
existing defaults for sick accrual, timezone, and zero openings.
The common desktop recipe is:

```bash
use-or-lose init --year 2027 --leave-year-start 2027-01-10 \
  --pay-periods 26 --annual-accrual 1.25 --travel-comp-start 40 \
  --data-dir "$SCRATCH_STORE" --json
# For the standard case append --standard-schedule and use a different absent path.
```

Expected SHA-256 of unmodified UTF-8 file bytes:

| File | Profile selection | SHA-256 |
| --- | --- | --- |
| `config.json` | Flat bridge / plain CLI | `50e7fbf1f4d31e1cb8d5b26e449cb4953772741ef8bff92d950de3de24c0e3ff` |
| `config.json` | Standard bridge / `init --standard-schedule` | `59b52a2294acc57e4c3639a0e5f4eafb75d694d99ff7488a22da92d469f3aa3d` |
| `leave_years/2027.json` | Both | `e1dbc5ead5a80600cf2f4cf48e2d46c176fbcf4fcd18e273435fe0ce43336d08` |

**Observed on the pinned base:** with Linux/Python 3.13.7, the planner
ran the real host bridge and CLI against separate scratch inputs.
Both matched pairs returned equal bytes with the hashes above.
Explicit CLI `--custom-schedule` also matched plain CLI in this fixture;
it is not required for the test. The two profile configs differed
only at the stated key; all ledgers matched. No Android run or
candidate test implementation was performed for this brief.

Use the candidate's existing dev environment (`python -m pip install
-e '.[dev]'` if not already installed with released dependencies);
record versions. On the host use Python 3.13.7; for Android use JDK 21,
the Gradle 8.14.3 wrapper, AGP 8.13.2, Chaquopy 17.2.0 / Python 3.13 and
the `fedleave_test` API 36 Google APIs x86_64 emulator.

```bash
# Repository root, with the candidate's Python 3.13 environment active.
QT_QPA_PLATFORM=offscreen TZ=America/New_York python -m pytest -q \
  tests/test_android_creation_config_parity.py \
  tests/test_leave_year_creation_cli.py tests/test_standard_accrual_profile.py
QT_QPA_PLATFORM=offscreen make PYTHON="$(command -v python)" check
git diff --check d802d140bfdd23d802ea6ba33917fcf516d6f6dc HEAD
git diff --name-only d802d140bfdd23d802ea6ba33917fcf516d6f6dc HEAD

cd android
export JAVA_HOME=/usr/lib/jvm/java-21-openjdk-amd64 ANDROID_HOME="$HOME/Android/Sdk"
export PATH="$ANDROID_HOME/platform-tools:$PATH"
/tmp/opencode/build-wait.sh ./gradlew :app:assembleDebug :app:assembleDebugAndroidTest
/tmp/opencode/emulator-run.sh ./gradlew :app:connectedDebugAndroidTest \
  '-Pandroid.testInstrumentationRunnerArguments.class=com.westmouthbay.useorlose.core.CreationBridgeTest#manualCreationMatchesTheDesktopReference'
```

Expect all three new cases to run and pass, existing desktop gates
green, no diff whitespace errors or unexpected paths, and Android
`BUILD SUCCESSFUL` with the named connected test executed once,
zero failures, errors or skips. Do not nest the build wrapper inside
the emulator queue or use `adb` outside it; consult
[`android/qa/flakes.md`](../../qa/flakes.md) before any retry. Record the
tested source SHA, brief SHA, exact commands, toolchain versions,
per-side file hashes, known key difference, logs and connected XML in
the QA report or link retained evidence there. The independent reviewer
must verify the two actual producers, the raw-byte checks, and the
candidate-bound QA before recording a verdict under
[07.02](../../specification/chapters/07-organization/07-02-multi-model-development-workflow.md).
