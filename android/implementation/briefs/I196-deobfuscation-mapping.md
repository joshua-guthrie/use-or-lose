# I196 · Play: deobfuscation file for the app bundle (R8/minify)

Issue [#196](https://github.com/joshua-guthrie/use-or-lose/issues/196). This brief pins
the planner's decision: **leave R8/minification off for the release build (option b)**,
document that the app is **not obfuscated**, and record the mapping-file status in every
release record. It also pins the full **option (a) forward path** (enable `minifyEnabled`
+ `shrinkResources`, keep rules, retain/upload `mapping.txt`, verify with `retrace`) so
the decision is reversible and the work is reproducible if the owner ever wants the
shrunk build. The files it touches — `android/app/build.gradle.kts` and
`android/app/proguard-rules.pro` — are coordinator-owned (spawned agents never edit
Gradle files).

## Assignment

- Status: **assigned** (planner decision P-196-D1…D4 below; no owner decision
  required — the warning is advisory and this is a diagnostics-quality question,
  priority low-medium).
- Starting commit: `e0bed7d3` (`origin/release/1.4.1` tip, re-verified with
  `git ls-remote origin release/1.4.1`). The build files cited below are
  byte-identical in this worktree.
- Risk class: **R3** (release / packaging). The subject is the released AAB's
  obfuscation state, so it stays planner-led and coordinator-implemented.
- Scope: **Android build config + release record only.** No app code, store,
  accounting, bridge, desktop, or data change. Minification is **not** enabled in
  this milestone.

### Facts the decision rests on (read first, in this order)

1. `android/app/build.gradle.kts` — `buildTypes.release` already sets
   `isMinifyEnabled = false` and lists
   `proguardFiles(getDefaultProguardFile("proguard-android-optimize.txt"),
   "proguard-rules.pro")`. Because `isMinifyEnabled` is false, R8 **never runs** and
   **no `mapping.txt` is produced**.
2. `android/app/proguard-rules.pro` — **empty** (0 bytes). Keep rules only matter
   when R8 runs; today they are inert.
3. O-8 brief (`untracked/Critical Deisgn Review/20-o8-signing-brief.md` §3.3) already
   records this: *"Deobfuscation/mapping … **absent today** — `isMinifyEnabled =
   false` produces no mapping; this is the subject of **#196**."*
4. Play's rule (Play Console Help "Deobfuscate or symbolicate crash stack traces"):
   only **ReTrace-compatible** `mapping.txt` files are accepted, and a mapping file is
   only meaningful when R8/ProGuard actually obfuscated the bytecode. An
   un-obfuscated build has **nothing to map**, so Play's "no deobfuscation file"
   warning is a false positive for this app today.

### File ownership

| File (all coordinator-owned — release/Gradle config) | Change |
| --- | --- |
| `android/app/build.gradle.kts` | **Comment only.** A note inside `buildTypes.release` above `isMinifyEnabled = false` recording the deliberate decision (exact hunk in §Behavior and contracts). No functional edit. |
| `android/app/proguard-rules.pro` | **Comment header only.** A 3-line header stating the file is intentionally empty because R8 is off. No keep rules added. |

The implementer must **not** touch any other Gradle file, `.github/`, READMEs, root
`passdown.md`, `VERSION`, `pyproject.toml`, `installer/`, or any app/bridge/core/store
source. Do **not** flip `isMinifyEnabled` or add `shrinkResources` in this milestone —
that is the option (a) forward path, gated on §Forward path below.

## Pinned decisions

- **P-196-D1 · Keep R8 off (option b).** The release build stays un-obfuscated:
  `isMinifyEnabled = false`, no `shrinkResources`. Rationale: (1) the warning is
  advisory and does not block upload; (2) the app's size is dominated by Chaquopy's
  bundled Python runtime (assets), which R8 cannot shrink, so minification yields
  little size benefit; (3) enabling R8 introduces obfuscation risk into the Play
  build for a diagnostics-only gain and needs verified Chaquopy keep rules plus full
  bridge + connected regression before it is safe.
- **P-196-D2 · Document "not obfuscated" in code and in the release record.** A
  build-file comment records the decision; every release manifest records
  **"Deobfuscation file: none — the release build is not minified/obfuscated."**
- **P-196-D3 · Do not delete the `proguardFiles` line.** It stays so the option (a)
  forward path is a two-line flip, and so the default Android optimize rules are
  already referenced for when minification is ever enabled.
- **P-196-D4 · The release checklist requirement stands either way.** Issue #196
  says "the release checklist must record whether the uploaded bundle has a mapping
  file." This brief satisfies that by pinning the per-release field in §Handoff.

## Behavior and contracts

No runtime behavior changes. The two exact edits (coordinator applies):

1. In `android/app/build.gradle.kts`, inside `buildTypes { release { … } }`, add the
   comment above the existing `isMinifyEnabled = false` line (the surrounding lines
   are shown for context and are unchanged):

```kotlin
        release {
            // I196: R8/minification is deliberately OFF. The app is not
            // obfuscated, so no mapping.txt is produced and none is uploaded;
            // Play's "no deobfuscation file" warning is advisory. Enabling
            // minifyEnabled + shrinkResources requires the Chaquopy keep rules
            // and full bridge + connected regression pinned in I196 before it
            // is safe — do not flip these without that brief.
            isMinifyEnabled = false
```

2. In `android/app/proguard-rules.pro` (currently empty), add the header:

```
# Intentionally empty (I196). R8/minification is disabled for the release build,
# so no keep rules are needed and this file is inert. If minifyEnabled is ever
# enabled, the keep rules for the Kotlin bridge and Chaquopy must be added here
# first (see I196 "Forward path").
```

## Screen and resource checklist

Not applicable — no UI, store, accounting, or data change.

## Verification

Run from `android/` with `JAVA_HOME=/usr/lib/jvm/java-21-openjdk-amd64` and the repo
`.venv/bin` on `PATH`. Wrap Gradle in `/tmp/opencode/build-wait.sh`.

**Acceptance cases (close the milestone):**

1. **Debug/CI unaffected.** `./gradlew :app:assembleDebug :app:testDebugUnitTest
   :app:lintDebug` green (matches `android-ci.yml`; the comments cannot affect any
   build).
2. **No mapping file produced.** With the owner key present, `./gradlew
   :app:bundleRelease` succeeds and
   `app/build/outputs/mapping/release/` does **not** exist (or is empty) — proving
   R8 did not run and there is no mapping to upload. If the owner key is not
   available to the coordinator, this same fact is proven by `bundleDebug`
   (R8 is off for both variants; debug never produces a mapping).
3. **Bundle is not obfuscated.** `unzip -p app/build/outputs/bundle/release/app-release.aab
   base/dex/classes.dex > /tmp/classes.dex` (or the equivalent `classes*.dex`), then
   `strings /tmp/classes.dex | grep -c 'com/westmouthbay/useorlose'` returns a
   non-zero count (class names are readable, not shrunk to `a.a.a`). This is the
   positive proof the app ships un-obfuscated.
4. **Diff is comment-only.** `git diff --stat` lists only `android/app/build.gradle.kts`
   and `android/app/proguard-rules.pro` (plus this brief), and neither file has a
   functional change.
5. **Keep-rules file still resolves.** `./gradlew :app:lintDebug` passes with the
   non-empty `proguard-rules.pro` (the header comments parse; no malformed rule).

## Forward path (option a — NOT this milestone; recorded for reproducibility)

Only if the owner later asks for the shrunk/obfuscated build does the coordinator
open a fresh brief with these steps, in this order (all R3, all coordinator-owned):

1. **Keep rules first.** Populate `android/app/proguard-rules.pro` with the Chaquopy
   consumer rules (Chaquopy's AARs ship `consumer-rules.pro` automatically — verify
   they are applied) plus explicit `-keep` for the Kotlin bridge entry points
   (`com.westmouthbay.useorlose.core.CoreBridge` and the `CreationBridge` /
   `EditingBridge` request adapters) and anything reachable only by reflection or by
   Chaquopy's JNI (`useorlose_probe` module boundary).
2. **Enable minification.** Set `isMinifyEnabled = true` and
   `isShrinkResources = true` in `buildTypes.release`.
3. **Full regression.** `./gradlew :app:assembleRelease :app:testReleaseUnitTest
   :app:lintRelease` plus `/tmp/opencode/emulator-run.sh ./gradlew
   :app:connectedReleaseAndroidTest` — the bridge and connected suites must be green,
   because R8 can strip classes the Chaquopy bridge or the ViewModels reach only at
   runtime.
4. **Retain the mapping.** Record the produced
   `app/build/outputs/mapping/release/mapping.txt` with its SHA-256 and upload it to
   Play Console (AABs auto-include it under AGP 4.1+; if an APK were uploaded,
   attach it manually on the artifact's Downloads → Assets page).
5. **Verify deobfuscation.** Confirm a deliberately-obfuscated trace round-trips:
   `retrace` (from the Android SDK's `cmdline-tools`) with the mapping file turns a
   `a.a.a` frame back into `com.westmouthbay.useorlose…`.

None of the forward-path steps is performed here.

## Handoff

- Deliverables: this brief; the two comment-only edits (coordinator applies); a QA
  report `android/qa/reports/I196.md` holding the §Verification outputs; an
  independent code review `android/reviews/code/I196.md` with a recorded verdict; a
  passdown `android/implementation/passdowns/I196.md`.
- Release-manifest recording (at the release gate, not this task): the manifest
  written in `android/deliverables/` must include **"Deobfuscation file: none — the
  release build is not minified/obfuscated"**, satisfying issue #196's "record
  whether the uploaded bundle has a mapping file".
- Condition to mark complete: the coordinator lands the comment edits, the
  §Verification acceptance cases pass with recorded evidence, and the independent
  review returns **Pass** tied to the commit.
- `android/README.md` is **not** updated here: no setup/build/test command, toolchain,
  architecture, or directory-layout change (the README already defers #196 as a
  follow-up).
