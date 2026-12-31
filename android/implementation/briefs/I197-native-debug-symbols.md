# I197 · Play: native debug symbols for the app bundle

Issue [#197](https://github.com/joshua-guthrie/use-or-lose/issues/197). This brief is
**design-and-verification**: it pins the decision that the app has **no native code of
its own** and therefore has **no native debug symbols to produce or upload**, and it
gives the exact verification procedure that proves it. It makes no functional build
change — the one file it touches (`android/app/build.gradle.kts`) gets a **comment
only**, and that file is coordinator-owned (spawned agents never edit Gradle files).

## Assignment

- Status: **assigned** (planner decision P-197-D1…D4 below; no owner decision
  required — this is an advisory Play warning, not a blocking upload gate).
- Starting commit: `e0bed7d3` (`origin/release/1.4.1` tip, re-verified with
  `git ls-remote origin release/1.4.1`). The build files cited below are
  byte-identical in this worktree.
- Risk class: **R3** (release / packaging). The subject is the released AAB's native
  symbol state, so it stays planner-led and coordinator-implemented.
- Scope: **Android build config + release record only.** No app code, store,
  accounting, bridge, desktop, or data change. No `ndk.debugSymbolLevel` is added.

### Facts the decision rests on (read first, in this order)

1. `android/app/build.gradle.kts` — the `ndk { abiFilters += listOf("arm64-v8a",
   "x86_64") }` block **only filters ABIs**. There is **no `externalNativeBuild`,
   no `cmake`, no `ndkBuild`, and no `debugSymbolLevel`** anywhere in the file. The
   app compiles zero native sources.
2. `android/gradle/libs.versions.toml` — `chaquopy = "17.2.0"`, `agp = "8.13.2"`.
3. `android/app/build.gradle.kts` — `chaquopy { defaultConfig { version = "3.13" } }`
   pins the bundled CPython to **3.13**.
4. Issue #197 body (verified in the versionCode 3 / 1.4.0 upload, 2026-12-23):
   the AAB contains **44 `.so` files, all under
   `base/assets/chaquopy/bootstrap-native/{arm64-v8a,x86_64}`** — Chaquopy's bundled
   CPython 3.13 runtime and its stdlib extension modules (e.g. `_ctypes`, `_lzma`,
   `_datetime`).
5. Chaquopy 17.2 documentation (android.html, "abiFilters"): *"There's no need to
   actually install the NDK, as all of Chaquopy's native libraries are already
   pre-compiled and stripped."* Chaquopy's own packaging step
   (`target/package-target.sh`) "strips debug symbols from shared libraries to
   reduce size" — it publishes **only stripped release libraries**, no unstripped
   variants.

### File ownership

| File (all coordinator-owned — release/Gradle config) | Change |
| --- | --- |
| `android/app/build.gradle.kts` | **Comment only.** A 4-line note at the `ndk { abiFilters … }` block recording the native-symbols decision (exact hunk in §Behavior and contracts). No functional edit. |

The implementer must **not** touch any other Gradle file, `proguard-rules.pro`,
`.github/`, READMEs, root `passdown.md`, `VERSION`, `pyproject.toml`,
`installer/`, or any app/bridge/core/store source. The release-manifest recording
in §Handoff is written at the release gate, not in this task.

## Pinned decisions

- **P-197-D1 · The app has no native code; there is nothing to build with
  `debugSymbolLevel`.** Play's `android.buildTypes.release.ndk.debugSymbolLevel`
  (`SYMBOL_TABLE` | `FULL`) extracts symbols **only for libraries the project's own
  NDK build compiles**. Every `.so` in this AAB is a prebuilt, already-stripped
  Chaquopy artifact delivered by its AARs. Setting `debugSymbolLevel` would make AGP
  log, per library, *"Unable to extract native debug metadata from … because the
  native debug metadata has already been stripped"* and would produce an empty (or
  near-empty) `native-debug-symbols.zip`. There is therefore **no Gradle change that
  improves symbolication**, and none is made.
- **P-197-D2 · Chaquopy does not publish unstripped symbol variants.** Its
  distribution artifacts are stripped release builds. There is no upstream
  "symbols.zip" to obtain and upload. Native crashes inside Chaquopy's runtime
  cannot be symbolicated by Play; they are diagnosed from the **exact Chaquopy +
  Python version** instead.
- **P-197-D3 · Accept the advisory warning and record the version.** Play's "native
  code, no debug symbols" message is advisory (does not block upload). The response
  is documentation: every release record pins the exact **Chaquopy version (17.2.0)**
  and **Python version (3.13)**, so a future symbolication decision is reproducible
  against the shipped runtime.
- **P-197-D4 · Record the decision in the build file for discoverability.** A
  comment at the `ndk` block tells the next reader why there is no
  `debugSymbolLevel` and where the `.so` files come from, so nobody later adds a
  no-op `debugSymbolLevel` thinking it symbolicates third-party code.

## Behavior and contracts

No runtime behavior changes. The build config change is the exact comment hunk below
(applied by the coordinator inside `defaultConfig`, immediately above the existing
`ndk { abiFilters += listOf("arm64-v8a", "x86_64") }` block):

```kotlin
        // I197: the app has no native code of its own. Every bundled .so is
        // Chaquopy's prebuilt, already-stripped CPython 3.13 runtime and its
        // stdlib extension modules (base/assets/chaquopy/bootstrap-native/...).
        // ndk.debugSymbolLevel is deliberately NOT set: it only extracts symbols
        // for NDK-compiled sources, and there are none. Play's "native code, no
        // debug symbols" warning is advisory; native crashes are diagnosed from
        // the exact Chaquopy (17.2.0) / Python (3.13) version in the release record.
```

The four existing `abiFilters` lines and everything else are byte-identical.

## Screen and resource checklist

Not applicable — no UI, store, accounting, or data change.

## Verification

Run from `android/` with `JAVA_HOME=/usr/lib/jvm/java-21-openjdk-amd64` and the repo
`.venv/bin` on `PATH` (as in `android/README.md`). Wrap Gradle in
`/tmp/opencode/build-wait.sh`. A **debug** bundle is sufficient for the `.so`
inspection — the Chaquopy libraries are identical in debug and release — so no
signing secrets are needed and **no release is required**.

```bash
cd android
./gradlew :app:bundleDebug

# 1. The bundle is a zip; enumerate every .so and its path.
unzip -l app/build/outputs/bundle/debug/app-debug.aab | grep -E '\.so$'
#    expect: 44 .so files, ALL under
#      base/assets/chaquopy/bootstrap-native/{arm64-v8a,x86_64}
#    expect: NO .so under lib/, jniLibs/, or any app-built path.

# 2. Confirm the runtime library is stripped (no symbol table, no DWARF).
#    (Confirm the exact interpreter filename from step 1's listing first; it is
#    libpython3.13.so for Chaquopy 17.2 / Python 3.13.)
unzip -p app/build/outputs/bundle/debug/app-debug.aab \
  base/assets/chaquopy/bootstrap-native/arm64-v8a/libpython3.13.so > /tmp/libpython3.13.so
file /tmp/libpython3.13.so
#    expect: ELF ... ARM aarch64 ... stripped  (or "not stripped" ONLY if a
#    symbol-less build slipped in — flag it, do not silently accept)
readelf -S /tmp/libpython3.13.so | grep -E '\.symtab|\.debug' && \
  echo "UNEXPECTED: symbol/debug sections present" || echo "OK: no .symtab/.debug sections"

# 3. Prove nothing would be produced to upload.
ls app/build/outputs/native-debug-symbols/ 2>/dev/null \
  && echo "UNEXPECTED symbol dir" || echo "OK: no native-debug-symbols dir (nothing to upload)"
```

**Optional confirmatory check** (proves P-197-D1's claim, no committed change): run
`./gradlew :app:bundleDebug --info` and confirm the build output contains no
"Unable to extract native debug metadata" line for an app-built library (there are
no app-built libraries). If a reviewer wants the AGP message, the coordinator may
set `ndk { debugSymbolLevel = "SYMBOL_TABLE" }` **temporarily in a scratch
worktree**, rebuild, and observe the per-`.so` "already been stripped" messages plus
an empty symbol zip — then **revert** that scratch edit; it is never committed.

**Acceptance cases (close the milestone):**

1. `:app:bundleDebug` succeeds with no signing secrets and no release.
2. `unzip -l` shows exactly the Chaquopy `bootstrap-native` `.so` set (44 files,
   both ABIs) and no app-built `.so` anywhere else in the bundle.
3. `file` + `readelf -S` on an extracted `.so` show it is stripped (no `.symtab`,
   no `.debug_*`), proving there is no unstripped variant to package.
4. No `app/build/outputs/native-debug-symbols/` directory is produced (nothing to
   upload to Play Console).
5. The `build.gradle.kts` diff is the single comment hunk above and nothing else;
   `git diff --stat` lists only `android/app/build.gradle.kts` (plus this brief).
6. `./gradlew :app:assembleDebug :app:testDebugUnitTest :app:lintDebug` still green
   (the comment cannot affect any build).

## Handoff

- Deliverables: this brief; the single comment hunk in `android/app/build.gradle.kts`
  (coordinator applies); a QA report `android/qa/reports/I197.md` holding the
  `unzip -l`, `file`, and `readelf` outputs above; an independent code review
  `android/reviews/code/I197.md` with a recorded verdict; a passdown
  `android/implementation/passdowns/I197.md`.
- Release-manifest recording (at the release gate, not this task): the manifest
  written in `android/deliverables/` (per `android/deliverables/README.md`, following
  `18-play-release-notes-1.4.0.md`) must include two fields — **"Native debug
  symbols: none (third-party Chaquopy runtime, shipped stripped)"** and **"Chaquopy:
  17.2.0 / Python 3.13"** — so future symbol work is reproducible.
- Condition to mark complete: the coordinator lands the comment hunk, the §Verification
  acceptance cases pass with recorded evidence, and the independent review returns
  **Pass** tied to the commit.
- `android/README.md` is **not** updated here: no setup/build/test command, toolchain,
  architecture, or directory-layout change (the README already defers #197 as a
  follow-up).
