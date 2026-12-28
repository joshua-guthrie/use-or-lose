# I229 — Move both Kotlin build plugins to the stable patched release

**Issue:** [#229](https://github.com/joshua-guthrie/use-or-lose/issues/229), SEC-007. **Base for this brief:** `origin/release/1.4.1` at `930ebf973afa0cf5378c55ee73ed22863a920fb5`; implement after [#230](https://github.com/joshua-guthrie/use-or-lose/issues/230) and record its actual integrated base SHA. PR target: `release/1.4.1`. **Risk:** R3 build-tool security; coordinator implements; planner reviews the compatibility evidence.

## Vendor evidence and compatibility checkpoint

- [GHSA-r937-wjx7-w2jp / CVE-2026-53914](https://github.com/advisories/GHSA-r937-wjx7-w2jp) lists Maven `org.jetbrains.kotlin:kotlin-gradle-plugin` versions `< 2.4.20-Beta1` as affected, and that beta as the first patched version. [JetBrains fix commit](https://github.com/JetBrains/kotlin/commit/bf51df665b458fda7c3eaf436c4d88dc119d7ec6) is an ancestor of [JetBrains stable v2.4.20](https://github.com/JetBrains/kotlin/releases/tag/v2.4.20) (GitHub compare reports `ahead` with that exact merge base). The stable release is not a draft or prerelease. Do not install the beta.
- Both 2.4.20 plugin markers are published on the Gradle Plugin Portal: [Kotlin Android](https://plugins.gradle.org/plugin/org.jetbrains.kotlin.android/2.4.20) and [Compose compiler](https://plugins.gradle.org/plugin/org.jetbrains.kotlin.plugin.compose/2.4.20).
- [JetBrains' compatibility table](https://kotlinlang.org/docs/gradle-configure-project.html#apply-the-plugin) lists Gradle `7.6.3–9.7.0` and AGP `8.5.2–9.3.1` for 2.4.20–2.4.21. [Android's compiler table](https://developer.android.com/build/kotlin-support) lists AGP `8.5.2+` and standalone R8 `9.1.29` for Kotlin 2.4. This project uses bundled tools and disables minification; the tables support attempting the current combination, **not** a claim that the actual AGP/Compose/Chaquopy build has passed.
- **December 28, 2026 scope decision (supersedes the one-line allowlist in `a40d777f`):** The coordinator reports that the pin-only trial assembled and passed JVM tests, but `lintDebug` failed with one newly reported `StringFormatMatches` error: `conversion is 'd', received Object` in `EditDayForm`. The source uses an `Int?` from a safe lookup and already guards it as non-null and positive. The compatibility edit below makes the `Int` argument explicit without changing its value or when the button appears. Keep it with the pin: the pin introduces the lint blocker, and splitting the fix would add a prerequisite PR without isolating a behavior change. The edit is mechanical (R0 in isolation); #229 stays R3 and coordinator-implemented under the design owner. No separate owner scope decision is needed; normal owner approval and merge still apply. The pin-only trial is not acceptance evidence for the amended candidate.

## Exact edits

**Worker:** no implementation paths; optional evidence only `android/qa/reports/I229.md`, `android/implementation/passdowns/I229.md`. **Coordinator:** exactly two implementation lines. In `android/gradle/libs.versions.toml`, `[versions]`:

```diff
-kotlin = "2.2.20"
+kotlin = "2.4.20"
```

Verified in `android/app/build.gradle.kts`: the applied `libs.plugins.kotlin.android` and `libs.plugins.kotlin.compose` aliases both use `version.ref = "kotlin"` in the catalog. That one line pins **both** `org.jetbrains.kotlin.android` and `org.jetbrains.kotlin.plugin.compose` to 2.4.20.

In `android/app/src/main/java/com/westmouthbay/useorlose/calendar/DayEditScreen.kt`, `EditDayForm`, inside `if (selected != null && groupCount != null && groupCount > 0)` (line 315 on the trial base):

```diff
-            text = context.getString(R.string.day_edit_view_entries, groupCount),
+            text = context.getString(R.string.day_edit_view_entries, groupCount.toInt()),
```

Do not change the lookup, guard, resource (`View the %1$d current entries`), click handler or tests. No other product code, app build-file hunk, lint suppression or baseline change. Do not change AGP `8.13.2`, Gradle `8.14.3`, Compose BOM `2025.06.01`, Chaquopy `17.2.0`/Python `3.13`, JDK/bytecode settings, SDKs, signing, locks, repositories or caches. The existing Android README gives no literal Kotlin version to replace; no README edit in this brief. **Independent reviewer:** `android/reviews/code/I229.md`.

## Candidate gates (no signing or upload)

Use the existing host venv (3.13.7), JDK 21 and SDK 36. Run in `android/`, with the following environment; run each command to completion and retain the output for the candidate:

```bash
export JAVA_HOME=/usr/lib/jvm/java-21-openjdk-amd64
export ANDROID_HOME="$HOME/Android/Sdk"
export PATH="/home/jlguthri/bin/fedleave/.venv/bin:$ANDROID_HOME/platform-tools:$PATH"
/tmp/opencode/build-wait.sh ./gradlew --version
/tmp/opencode/build-wait.sh ./gradlew :app:buildEnvironment
/tmp/opencode/build-wait.sh ./gradlew --no-build-cache --rerun-tasks \
  :app:assembleDebug :app:testDebugUnitTest :app:lintDebug
ANDROID_SERIAL=emulator-5554 /tmp/opencode/emulator-run.sh ./gradlew \
  :app:connectedDebugAndroidTest \
  '-Pandroid.testInstrumentationRunnerArguments.class=com.westmouthbay.useorlose.BridgeProbeTest,com.westmouthbay.useorlose.LaunchSmokeTest,com.westmouthbay.useorlose.calendar.DayEditFlowTest#editDayReplacesOnlyTheReviewedGroupAndSaves'
```

The emulator queue wraps the connected Gradle invocation (do not additionally call `build-wait` inside that lock). Check `android/qa/flakes.md` before any rerun. Confirm both plugin markers and effective Kotlin Gradle and Compose compiler plugins resolve to `2.4.20`, with no older selected Kotlin **Gradle plugin**; attach classpath excerpts. Recheck the specific advisory against the resolved Maven plugin:

```bash
curl -fsS https://api.osv.dev/v1/query -H 'Content-Type: application/json' \
  -d '{"version":"2.4.20","package":{"ecosystem":"Maven","name":"org.jetbrains.kotlin:kotlin-gradle-plugin"}}'
```

Planning response was `{}`. At implementation, record advisory ID, date, target coordinate and result; require no matching GHSA/CVE in the response. A network error or unparseable scan is not evidence of resolution. Prove the fix is outside the affected range and in stable upstream; do not run a vulnerability reproduction.

Run all gates on the same committed two-line candidate. Expect `BUILD SUCCESSFUL` with actual JVM results and zero lint errors; retain `android/app/build/reports/lint-results-debug.html` (repo-relative) and confirm the `StringFormatMatches` finding at `EditDayForm` is gone without suppression. Before opening the PR, require the unchanged Android CI status `android (build, test, lint)` and the other required push checks to be green.

All selected instrumented tests must pass (confirm actual collection and the named day-edit test): Compose launch and Python bridge balances, pay period, day/month activity, malformed request and timing smoke; the day editor must render the positive-count group without a formatting failure, review `Replace 2 entries.` and return to Calendar with `88.50 h` after save. Use tracked `android/qa/fixtures/calendar-2026/`, its pinned tree SHA-256 `03e9e1757f73015b356b900703a13a88390e854f274c7bce78bd2f9f00c7aea9` and `android/qa/fixtures/calendar-2026.manifest.json` file SHA-256 `03e6c7066ed01de33ad4717d3b84b858cce4803ee683af5b98dae1036bb682cf`. For day editing use `android/qa/fixtures/editable-fixture/editable-day-2026/`, tree SHA-256 `372b4c728e79a17da89ddf04e6faf8537407f8ab2132ee611251f804e857046e`, and `android/qa/fixtures/editable-fixture/editable-day-2026.manifest.json` file SHA-256 `fb3ff2c7c5781ee67eb5599a7fef0af99af3ee306a427d6b0d5c9be92eb6d6d7`. No fixture or golden output changes. Record the integrated base, candidate and amended brief SHAs and link build/lint/unit/device receipts and effective tool versions in QA.

**Rollback/checkpoint:** If the exact edit does not clear lint, any other incompatibility appears, or the advisory evidence does not match, stop and record the first error, resolved graph and compatibility evidence. Revert only the two #229 lines on rollback (keep #230). Reverting restores the affected toolchain, not advisory closure. No alternate code edit, prerelease, AGP/Gradle/BOM change, flag to bypass diagnostics, or waiver is preapproved. The owner decides any wider toolchain move or deferral; a successful narrow candidate needs only normal approval.

**Backward-compatibility risk:** Changing the Android build compiler may affect generated code or bridge interoperability. Inside the existing guard, `Int.toInt()` returns the same count and still supplies an integer to the unchanged `%1$d` resource. No label, control flow, storage or accounting change is expected. The debug and connected gates check the affected app paths; they do not prove a signed release APK or a release dispatch.
