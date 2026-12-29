# I216 · Android links to OPM guidance (#199 A4/A5)

**Dispatch:** #216, R1 (two display-only links), base `930ebf973afa0cf5378c55ee73ed22863a920fb5`, target `release/1.4.1`. Planner pins the copy and destinations below. No new provider, data access, or owner product decision.

**Write allowlist (main repo):**

- `android/app/src/main/java/com/westmouthbay/useorlose/calendar/SetupScreen.kt`
- `android/app/src/main/java/com/westmouthbay/useorlose/calendar/DownloadHolidaysScreen.kt`
- `android/app/src/main/res/values/strings_setup_opm.xml` (new)
- `android/app/src/main/res/values/strings_download_holidays.xml`
- `android/app/src/androidTest/java/com/westmouthbay/useorlose/calendar/SetupFlowTest.kt`
- `android/app/src/androidTest/java/com/westmouthbay/useorlose/calendar/DownloadHolidaysTest.kt`
- `android/implementation/briefs/I216-android-opm-links.md` (carry unchanged), `android/qa/reports/I216.md`, `android/implementation/passdowns/I216.md`, `android/reviews/code/I216.md` (independent reviewer).

JVM coverage is existing regression coverage, read-only: `android/app/src/test/java/com/westmouthbay/useorlose/calendar/SetupViewModelTest.kt` and `android/app/src/test/java/com/westmouthbay/useorlose/calendar/HolidayDownloadViewModelTest.kt`. Do not edit view models, routes, the shared Compose test harness, the bridge, default/feed values, manifest, Gradle or `strings.xml`. No checked-in screenshots needed; coordinator links the synthetic captures from QA.

## Exact copy and behavior

| Placement | Exact visible text and accessible name | Exact HTTPS destination | String and test tag |
| --- | --- | --- | --- |
| `SetupScreen.kt`, `ScheduleRows`, below the existing schedule/provenance text (separate from it, visible even after manual edits) | **OPM leave-year beginning and ending dates** | `https://www.opm.gov/policy-data-oversight/pay-leave/leave-administration/fact-sheets/leave-year-beginning-and-ending-dates` | `setup_opm_guidance_link` |
| `DownloadHolidaysScreen`, after `download_holidays_body` and before the download action | **OPM Federal Holidays** | `https://www.opm.gov/policy-data-oversight/pay-leave/federal-holidays/` | `download_holidays_opm_link` |

The route called a “dialog” in #216 is `DownloadHolidaysScreen` (Settings → Leave-year maintenance → Download holidays), not a separate modal. The setup URL matches the existing shared fact-sheet URL in `src/useorlose/opm_leave_year.py`. The holiday URL is the human-readable page, **not** the `.ics` feed. Keep both existing explanatory notes unchanged. Use Compose `LinkAnnotation.Url` on an underlined, theme-colored standalone label, with one focusable link and no duplicate clickable container or content description. Keep ample vertical spacing and wrapping at large font size; use the platform URI handler. If the device has no browser handler, stay on the same screen and show **No browser could open this link.** (shared `opm_link_unavailable` string in `strings_setup_opm.xml`; use a polite announcement when shown). Do not change schedule provenance visibility or write anything on link activation. Only **Download from OPM** still starts the download. System Back, screen Back and setup Cancel/continue retain their behavior.

## Gates

Use the existing test harness's `CalendarDeveloperConfig.fixtureTimeSource` (January 16, 2026, `America/New_York`), empty store for `SetupFlowTest`, and bundled `android/qa/fixtures/calendar-2026/` for `DownloadHolidaysTest`. Manifest `android/qa/fixtures/calendar-2026.manifest.json` SHA-256 `03e6c7066ed01de33ad4717d3b84b858cce4803ee683af5b98dae1036bb682cf`, tree `03e9e1757f73015b356b900703a13a88390e854f274c7bce78bd2f9f00c7aea9`. Do not edit fixtures or use personal data.

1. Add one actual click case to each named instrumented test file. Provide a recording `LocalUriHandler` via `CompositionLocalProvider` around `UseOrLoseApp(dependencies)` for the new cases, using the existing test harness state and route. Activate the real link semantics (find/activate the link by its annotated span and tag; don't call an implementation callback directly). Assert exactly one recorded URI matching the table, no new download progress/success/bridge call and no changed schedule values or setup step. Confirm the surrounding Back or Cancel still works. Preserve the existing setup completion and download route tests. Existing JVM view-model tests cover schedule lookup/fallback and continuing the actual download flow; no live request in the new link tests.
2. With JDK 21, `ANDROID_HOME=$HOME/Android/Sdk` and repository Python 3.13 environment plus `$ANDROID_HOME/platform-tools` on `PATH`, from `android/`:
   ```bash
   /tmp/opencode/build-wait.sh ./gradlew :app:assembleDebug :app:testDebugUnitTest :app:lintDebug
   /tmp/opencode/emulator-run.sh ./gradlew :app:connectedDebugAndroidTest \
     '-Pandroid.testInstrumentationRunnerArguments.class=com.westmouthbay.useorlose.calendar.SetupFlowTest,com.westmouthbay.useorlose.calendar.DownloadHolidaysTest'
   ```
   Expect `BUILD SUCCESSFUL`, both targeted suites including the new cases pass; check `android/qa/flakes.md` before any retry. Never call adb outside the serialized queue, invoke `gradlew --stop`, or nest `build-wait.sh` inside `emulator-run.sh`.
3. In a serialized API 36 device session capture the setup schedule and Download holidays with synthetic data. With TalkBack enabled, swipe to each link: it should announce the exact label (allow screen-reader punctuation/case differences) and its **link** role, as one focus stop distinct from the download button. Double-tap, observe the intended browser URI (both URLs may return a host-side HTTP 403 here; distinguish server response from intent failure), then return and verify setup remains editable and can continue/cancel; holiday download and Back are still available and no download was started by opening the link. Check large text and focus order; record actual spoken output and link activation evidence, not just the screenshot. If TalkBack or browser handoff verification is unavailable, mark those gates blocked rather than substituting a semantics-only claim.

**Backward compatibility:** Existing data, schedule calculation, download and offline navigation behavior do not change. The only addition is an explicit outbound browser action requested by the user. Link candidate, QA and independent review before integration.
