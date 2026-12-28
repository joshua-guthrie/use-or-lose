# I219 · Read setup and time-entry defaults from shared Python

## Assignment

[#219](https://github.com/joshua-guthrie/use-or-lose/issues/219) · CORE-009 ·
**R1**, transport and removal of duplicate defaults only; changes to
accrual, saved setup or publication rules would be R3 and are not approved.
Design base `origin/release/1.4.1` at
`80cd238458bf2a9293be9c0f49d10eda37fb5a01`, before pending #240/#241.
If either or another preceding merge lands first, rebase onto the actual
tip and re-pin/reverify before dispatch or integration. Read
[I06](I06-leave-year-setup.md), [I08](I08-day-editing.md) and the
[handoff gate](../../specification/chapters/07-organization/07-03-design-and-implementation-handoffs.md).

## Exact allowlist and contract

Python:

- `src/useorlose/payperiods.py`: move the offline schedule anchor
  (**2026-01-11**, 14-day cycle, first boundary on/after Jan 1) from
  Kotlin into new pure `standard_leave_year_start(year)`. Share the
  count arithmetic with `leave_year_period_count`; leave that API's
  validation and error behavior intact. If an existing custom successor
  needs the old **editable suggestion** before preview rejects an
  unsupported count, provide a pure count helper in this same module
  for that suggestion, not a validation bypass.
- `src/useorlose/config_models.py`: source existing `DefaultsConfig`
  rates/increment, adding only a pure projection for saved `defaults`
  overrides. The untouched fallback values are annual **6 h**, sick
  **4 h**, increment **0.25 h**. Keep valid saved numeric overrides
  (including zero accrual and numeric string compatibility); absent,
  unreadable or unusable fields fall back individually. A time
  increment must be finite and positive. Never reserialize saved config.
- `android/bridge/src/useorlose_creation.py::opm_leave_year_start`:
  **no new Python entry point or operation**. Legacy `{year}` request
  still makes the existing optional live lookup and returns exactly
  `result.leave_year_start` (null on fetch failure). Add an explicit
  `mode=setup_defaults` request with `year`, optional `successor_start`
  and optional raw `config` JSON string. It is network-free; return
  `result.{leave_year_start,pay_period_count,annual_accrual,sick_accrual}`
  with ISO date, integer and numeric hours. `successor_start` wins over
  the grid; preserve the current Kotlin selection of successor/year
  from the latest stored year and do not silently snap its date.
  Add `mode=published_schedule` to return the live date **and its
  Python-computed count** (both null if unavailable), only when the
  UI already requests opportunistic lookup. Invalid new-mode inputs
  return structured errors. Do not touch `create` or any preview/write.
- `android/bridge/src/useorlose_editing.py::_day_options`: accept
  optional raw `config` JSON string and add
  `preview.time_increment_hours`, resolved via the shared defaults.
  Keep `edit` / `day_options` entry and existing choices/rows exactly;
  no new endpoint, no files in the response, no changed edit validation.

Kotlin below uses prefix `android/app/src/main/java/com/westmouthbay/useorlose/`:

- `core/CreationBridge.kt` (`CreationRead`, `CreationBridge`,
  `opmLeaveYearStart` and typed methods for the new *modes*);
  `core/OpmLookup.kt` (published date/count type);
  `core/OpmSchedule.kt` (delete after all calls migrate).
- `calendar/CalendarViewModel.kt::setupProposalFor` takes defaults from
  the creation bridge off main, retaining metadata selection,
  formatting and provenance. `calendar/SetupViewModel.kt::begin` uses
  the returned live count; keep cancellation, source labels and
  request guards so neither a stale fetch nor a fetch after manual
  edits overwrites a draft. `ui/UseOrLoseApp.kt` only the three
  `setupProposalFor` call sites: run the suspending load once on the
  existing setup destination, not also in its launch callbacks;
  preserve target/resume-date and Back. `calendar/SetupUiState.kt` and
  `calendar/SetupScreen.kt` only to guard the unfilled/loading/error
  state: use existing feedback, don't offer confirmation of an
  unfilled setup or substitute a Kotlin default. Keep manual edits and
  26/27 controls. No new screen or resources.
- `core/EditingBridge.kt::{EditingRead,EditingBridge.dayOptions,
  DayEditorOptions}` and `calendar/DayEditViewModel.kt::loadDay` (and
  its other `dayOptions` call to pass the same config),
  `calendar/DayEditUiState.kt` and `calendar/DayEditScreen.kt` (use the
  existing hour hint once options are loaded). Remove Kotlin config
  parsing and hard-coded increment fallback, including initial UI
  state. A missing-year/error state must not present an invented hint.
  Keep day request guards, edit review and commits unchanged.

Test writes only: `tests/test_payperiods.py`,
`tests/test_android_setup_defaults_parity.py` (new);
under `android/app/src/test/java/com/westmouthbay/useorlose/`,
`core/OpmScheduleTest.kt` (remove after moving its behavioral coverage),
`core/EditingBridgeTest.kt`, `calendar/CalendarViewModelTest.kt`,
`calendar/SetupViewModelTest.kt`, `calendar/DayEditViewModelTest.kt`,
and `calendar/HistoryViewModelTest.kt` (interface fake only if needed).
Under `android/app/src/androidTest/java/com/westmouthbay/useorlose/`,
`core/CreationBridgeTest.kt` and `calendar/SetupFlowTest.kt`.
No Gradle, store, file schema, rule tables, payable accrual or default
profile changes. Do not add an Android desktop dependency.

## Oracle, focus and goldens

- Pure Python, Android native bridge and setup consumer: `2023 →
  2023-01-01 / 27` (last end `2024-01-13`); `2026 → 2026-01-11 /
  26` (last end `2027-01-09`); `2027 → 2027-01-10 / 26`;
  `2028 → 2028-01-09 / 26`; `2033 → 2033-01-02 / 26`. Compare the
  returned tuples against shared `generate_pay_periods`/desktop init
  using the returned dates, **not** a claim that the CLI auto-picks
  the first date. Extend the moved schedule property over 2000–2100:
  boundary on/after Jan 1 within 13 days, consecutive standard
  years have contiguous periods, only 26 or 27 periods. A stored
  year ending Jan 2, 2027 proposes **Jan 3 / 26**, not Jan 10.
- Calendar input `android/qa/fixtures/calendar-2026/`, adjacent
  `calendar-2026.manifest.json`, tree digest
  `03e9e1757f73015b356b900703a13a88390e854f274c7bce78bd2f9f00c7aea9`,
  `2026-01-16` America/New_York. In scratch configs cover absent,
  partial and invalid settings, explicit **0** annual, and custom
  **1.25/3.5/0.5**; verify the year form and time-entry hint use the
  supplied values without saving config. Count zero network calls
  on offline defaults. Stub the published lookup for success,
  failure and a late response after manual editing/navigation; verify
  matching date/count and existing provenance. Preserve the
  `CreationBridgeTest` manual-creation CLI file digests and exercise
  both 26/27-year setup previews; only existing confirmation may
  publish a generation.
- `tests/fixtures/config-golden.json`, setup/creation byte oracles,
  all tracked fixtures, persisted schema fields and all report goldens
  remain unchanged. Compare `config.json` and the full file map/active
  generation across repeated suggestions, day options and cancel.
  Only the explicitly additive response fields/modes above may differ.
- From root: `QT_QPA_PLATFORM=offscreen .venv/bin/python -m pytest -q
  tests/test_payperiods.py tests/test_opm_leave_year.py
  tests/test_android_setup_defaults_parity.py tests/test_android_history_bridge.py
  tests/test_leave_year_creation_cli.py tests/test_standard_accrual_profile.py`;
  then offscreen `make PYTHON=.venv/bin/python check`. From `android/`
  with Python 3.13 on PATH and
  `JAVA_HOME=/usr/lib/jvm/java-21-openjdk-amd64`:
  `/tmp/opencode/build-wait.sh ./gradlew :app:assembleDebug :app:testDebugUnitTest
  :app:lintDebug`. Read `android/qa/flakes.md` then run
  `ANDROID_SERIAL=emulator-5554 /tmp/opencode/emulator-run.sh
  /tmp/opencode/build-wait.sh ./gradlew :app:connectedDebugAndroidTest
  -Pandroid.testInstrumentationRunnerArguments.class=com.westmouthbay.useorlose.core.CreationBridgeTest,com.westmouthbay.useorlose.calendar.SetupFlowTest,com.westmouthbay.useorlose.calendar.DayEditFlowTest`.
  Expect exit 0; a mocked Kotlin-only schedule test is not bridge proof.

## Handoff and issue comment

Record immutable-input and offline evidence in `android/qa/reports/I219.md`,
handoff in `android/implementation/passdowns/I219.md`, independent review
in `android/reviews/code/I219.md`. `git diff --check <effective-base> HEAD`
and candidate checks must pass before coordinator push.

> Brief: `android/implementation/briefs/I219-shared-setup-defaults.md`.
> Pinned base: `80cd238458bf2a9293be9c0f49d10eda37fb5a01` (`release/1.4.1`).
> Setup still works offline. We’ll check 26- and 27-period years and
> show that looking up defaults does not change saved settings.
