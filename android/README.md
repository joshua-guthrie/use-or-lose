# Use or Lose for Android

The phone app for Use or Lose. It shares the desktop accounting core, keeps its working data in private desktop-compatible JSON, and reaches reports through native Compose screens. This directory is the Android Gradle root and the home of the phone specification, implementation briefs, fixtures and evidence.

## Status

The specification, acceptance plan and orchestration rules are complete, and the Android milestone board **I01–I20 is complete** (calendar, editing, history, maintenance, expirations, parental, preferences, reports, charts, share, share backup and restore). The release sits at the owner gate: the Play test-track manifest DRAFT is at `deliverables/0.1.0-test-draft.md`, and nothing has been signed or uploaded.

| Track | State |
| --- | --- |
| Product specification and parity | Specification v1.4 (I19 rehearsal). Menu review approved November 23, 2026 |
| Orchestration specification | Complete; OR01 pilot not started |
| Implementation briefs | I01–I20 complete |
| Android project | I20 complete. 112 device + 60 JVM tests and the T-NAV-MENU-01 walkthrough green; desktop 1082/3. Pending pre-release gates: physical handset (TalkBack, large text, airplane mode, Sharesheet receivers), Windows-GUI round trip, mockup visual compares |
| Fixtures | Calendar 2026, Carryover, Editable day, History, Marker overlap, golden outputs and malformed-store variants under `qa/` (builder emits each; digests pinned in the per-fixture manifests) |

Keep this file current. Each milestone replaces planned commands and toolchain values with the tested values from its report.

## Open and run in Android Studio

Step-by-step, verified on this host (Ubuntu x86-64). The project is feature-complete (I20 of I20): it opens, builds and runs in the emulator today. Release builds, signing and Play uploads wait on the owner's approval (see `deliverables/0.1.0-test-draft.md`).

### 1. One-time prerequisites

1. **Android Studio** — install the current stable release from developer.android.com (this host used the latest Hedgehog-series stable; any recent stable works).
2. **JDK 21** — Gradle runs on JDK 21. On Ubuntu: `sudo apt install openjdk-21-jdk`. Studio bundles its own JBR, but the pinned Gradle commands below use `JAVA_HOME=/usr/lib/jvm/java-21-openjdk-amd64`.
3. **Emulator support** — the device tests and the interactive run need an API 36 `google_apis` `x86_64` system image plus the emulator. Android Studio usually offers to install these during the first sync (Settings → Languages & Frameworks → Android SDK → SDK Tools: tick *Android Emulator*; SDK Platforms: tick *Android 36* and its *Google APIs Intel x86_64 Atom System Image*). To do it all from a terminal instead (Ubuntu example, SDK root `~/Android/Sdk`):

   ```bash
   # 1. Command-line tools (needed for sdkmanager/avdmanager).
   mkdir -p ~/Android/Sdk/cmdline-tools
   curl -LO https://dl.google.com/android/repository/commandlinetools-linux-11076708_latest.zip
   unzip -q commandlinetools-linux-11076708_latest.zip -d /tmp/cmdline-tools
   mv /tmp/cmdline-tools/cmdline-tools ~/Android/Sdk/cmdline-tools/latest
   rm commandlinetools-linux-11076708_latest.zip

   # 2. The exact SDK packages this project pins (plus the emulator and image).
   ~/Android/Sdk/cmdline-tools/latest/bin/sdkmanager --sdk_root=$HOME/Android/Sdk \
     "platform-tools" "platforms;android-36" "build-tools;36.0.0" \
     "cmdline-tools;latest" "emulator" "system-images;android-36;google_apis;x86_64"

   # 3. Accept the licenses (type y at each prompt).
   yes | ~/Android/Sdk/cmdline-tools/latest/bin/sdkmanager --sdk_root=$HOME/Android/Sdk --licenses
   ```

   Hardware acceleration is required — the image is x86_64 and runs through KVM on Linux. Check and fix:

   ```bash
   ls -l /dev/kvm                      # should exist and be readable
   groups                              # your user must be in the kvm group
   sudo usermod -aG kvm "$USER"        # if not; log out and back in afterwards
   ```

   On Windows use Hyper-V or the Android Emulator Hypervisor Driver (the emulator installer warns you if acceleration is missing); on macOS it is built in (Apple Silicon needs an arm64 image instead of x86_64). The pinned AVD below is pixel_5, API 36, 1080×2340 @ 440 dpi, 1536 MB RAM — create it exactly once, with:

   ```bash
   echo no | ~/Android/Sdk/cmdline-tools/latest/bin/avdmanager create avd \
     -n fedleave_test -k "system-images;android-36;google_apis;x86_64" -d pixel_5
   ~/Android/Sdk/emulator/emulator -list-avds   # should print fedleave_test
   ```

   (`echo no` answers the "custom hardware profile?" prompt so the AVD keeps the pinned defaults.)

### 2. Open the project

1. Check out the repository: `git clone https://github.com/joshua-guthrie/use-or-lose.git`.
2. In Android Studio: **File → Open…** and select the **`android/` directory**, not the repository root. `android/settings.gradle.kts` is the Gradle root; Studio discovers the single `app` module.
3. Wait for the first Gradle sync (it downloads the pinned toolchain). If Studio asks to create `local.properties` or install SDK components, accept — `local.properties` is git-ignored and machine-specific.
4. If sync complains about the SDK location: **Settings → Languages & Frameworks → Android SDK** and point it at your SDK directory (this host: `~/Android/Sdk`).

### 3. First build

From a terminal inside `android/` (or the Studio terminal):

```bash
export JAVA_HOME=/usr/lib/jvm/java-21-openjdk-amd64
export PATH="$PWD/../.venv/bin:$PATH"   # Chaquopy's host Python must match the app's Python 3.13
./gradlew :app:assembleDebug
```

The first build creates the local Python venv only if it doesn't exist — the repository's `.venv` is the pinned one. If you built nothing before, the desktop venv lives at the repository root and the build just uses it.

### 4. Run the app in the emulator

The app's frozen-clock developer config and the pinned fixtures are wired for the test harness; a plain interactive run starts from an **empty store** and walks the real first-use flow (Welcome → Set up leave year → Calendar).

1. **Create the development AVD if it does not exist** (the pinned name, device and profile keep tests and captures reproducible — see the one-time prerequisites above for the exact `avdmanager` command; in Android Studio, Device Manager → Create Virtual Device → *Pixel 5* → **API 36, google_apis, x86_64** → name it **`fedleave_test`**). Check with `~/Android/Sdk/emulator/emulator -list-avds` and skip to step 2 if `fedleave_test` is listed.
2. **Boot it with a visible window** (stop the Gradle daemon first on memory-constrained hosts like this one):
   ```bash
   ./gradlew --stop
   ~/Android/Sdk/emulator/emulator -avd fedleave_test &
   ```
   Wait until `adb shell getprop sys.boot_completed` prints `1`. (The headless flags `-no-window -no-audio -no-boot-anim -gpu swiftshader_indirect` are for CI/capture runs only — leave them off when you want to see and touch the app.)
3. **Run the app**:
   - In Studio: select the `app` configuration and the booted device, press **Run ▸**.
   - Or from the terminal: `./gradlew :app:installDebug && adb shell am start -n com.westmouthbay.useorlose/.MainActivity`.
4. **What you'll see**: a fresh install opens **Welcome** and offers to set up a leave year. With a verified store the app opens Calendar. If the active store is damaged, **Recover leave data** lists verified saved copies and an explicit **Open saved copy** action. When no verified copy is available, the screen offers a recheck and Help.
5. **See the fixture data instead of an empty store**: the pinned fixtures (Calendar 2026, Carryover, Editable day, History, Marker overlap) are imported by the connected tests, not by the interactive app. Run the device suite to exercise them end-to-end, or `adb pull` the app-private store after a test run (`android/qa/pull-evidence.sh`) to inspect the exact bytes. The evidence screenshots the suite captures are the same screens the interactive app shows.

### 5. Run the tests

```bash
./gradlew :app:testDebugUnitTest       # JVM unit tests
./gradlew :app:connectedDebugAndroidTest   # device tests on the booted fedleave_test AVD
```

JVM bridge parity tests use `python` from the repository `.venv/bin` on `PATH`
(Python 3.13). Gradle syncs the packaged bridge sources before the tests. The
row-6 tests run their host driver in isolated mode (`python -I`) against that
generated directory, not against desktop sources or an installed app. Missing
Python, a broken response envelope or a non-standard-library dependency fails
the test; it is not a skip.

Device evidence screenshots land in the app files dir; refresh the local copies with `android/qa/pull-evidence.sh` after each run (keep `android.injected.androidTest.leaveApksInstalledAfterRun=true` in `gradle.properties`).

## Compile and test

Run from `android/` with `JAVA_HOME` pointing at the pinned JDK and the repository virtual environment on `PATH` (Chaquopy's host Python must match the app's Python 3.13). On Windows use `gradlew.bat` for the same tasks. The QA reports record the candidate and environment for each verified result.

```bash
export JAVA_HOME=/usr/lib/jvm/java-21-openjdk-amd64
export PATH="$PWD/../.venv/bin:$PATH"
./gradlew --version
./gradlew :app:assembleDebug :app:testDebugUnitTest :app:lintDebug
./gradlew :app:connectedDebugAndroidTest
./gradlew :app:bundleDebug
```

The connected test needs a booted emulator or a phone. On this machine, stop the Gradle daemon before starting the emulator to avoid memory pressure:

```bash
./gradlew --stop
~/Android/Sdk/emulator/emulator -avd fedleave_test -no-window -no-audio -no-boot-anim -gpu swiftshader_indirect &
```

Run the shared desktop core checks from the repository root. These work today:

```bash
QT_QPA_PLATFORM=offscreen .venv/bin/python -m pytest -q
make quality          # Ruff format/check and scoped strict mypy
make test             # behavior suite
make package          # Python sdist and wheel
```

Run the fixture generator in a temporary directory.

```bash
fixture_output=$(mktemp -d)
.venv/bin/python android/qa/fixtures/build_calendar_fixture.py \
  --oracle-revision 2fe230d --output-dir "$fixture_output"
```

The builder uses an archived Git source tree and writes its revision, import path, and digest to each reproduction manifest. The Calendar fixture should reproduce `03e9e1757f73015b356b900703a13a88390e854f274c7bce78bd2f9f00c7aea9` and the marker fixture should reproduce `d60bd8d0…`. [Calendar manifest](qa/fixtures/calendar-2026.manifest.json) · [Marker manifest](qa/fixtures/calendar-markers.manifest.json)

Device evidence captures land in the app files dir during the connected suite; keep `android.injected.androidTest.leaveApksInstalledAfterRun=true` and refresh them with `android/qa/pull-evidence.sh` after every run so the local evidence always matches the latest build.

Release builds and signing are owner-gated. The upload key is `android/keystore/useorlose-upload.jks` (PKCS12, RSA 2048, alias `upload`, one shared store/key password, valid to 2056, `CN=Use or Lose`), referenced by the local, gitignored `android/keystore.properties` (`storeFile`, `storePassword`, `keyAlias`, `keyPassword`; `storeFile` is relative to `android/`). Passwords may instead live in the OS keyring — set the property to `@keyring` (Linux `secret-tool lookup useorlose-upload <key>`, macOS `security find-generic-password -s useorlose-upload -w`). Do not commit `local.properties`, `keystore.properties`, `*.jks`, `*.keystore`, APKs, AABs or machine-specific SDK paths.

Debug and CI builds need no secrets: `assembleDebug`, `testDebugUnitTest`, `lintDebug` and `bundleDebug` never read the keyring. `bundleRelease` and `assembleRelease` **fail loudly** when the upload key cannot be resolved — the release variant never falls back to the debug keystore.

The single version source is the repository-root `VERSION` file (currently `1.4.1`). Android reads it for `versionName`; `versionCode` stays Android-only in `app/build.gradle.kts` (currently `4`, must exceed every code ever uploaded to any Play track). Desktop packaging and `useorlose.__version__` read the same file.

Owner-side signed bundle (from `android/` on the owner host, with the venv and `JAVA_HOME` on PATH):

```bash
./gradlew :app:bundleRelease      # signed AAB for Play: app/build/outputs/bundle/release/app-release.aab
./gradlew :app:assembleRelease    # signed APK (local check): app/build/outputs/apk/release/app-release.apk
```

Verify the signature with `$ANDROID_HOME/build-tools/36.0.0/apksigner verify --print-certs <artifact>` (expect `CN=Use or Lose`). The mapping file (issue #196) and native debug symbols (issue #197) are separate follow-ups. [Google Play delivery](specification/chapters/06-delivery/06-01-google-play.md)

## Architecture

```mermaid
flowchart LR
    UI[Kotlin and Compose UI] --> Store[App-private canonical JSON store]
    UI --> Bridge[Typed Kotlin bridge]
    Bridge --> Core[Shared Python accounting core]
    CLI[CLI and the desktop GUIs] --> Core
    CLI --> Desktop[Desktop datastore]
```

| Layer | Responsibility | Governing design |
| --- | --- | --- |
| Compose UI | Screens, navigation, accessibility, view state, lifecycle, clock injection, chart rendering, Sharesheet and document picker. | [Calendar](specification/chapters/01-calendar/01-01-main-screen.md) and [Reports](specification/chapters/03-reports-data/03-02-report-screens.md) |
| Kotlin bridge | One typed in-process interface to the Python core: `app/src/main/java/com/westmouthbay/useorlose/core/` (`CoreBridge`, `CoreModels`, `CoreError`, `TimeSource`, `AppDependencies`) over the Chaquopy module `useorlose_probe`. Writes go through `CreationBridge`/`EditingBridge`, thin request adapters over the same shared pure core the CLI uses (`cross_year.manual_ledger`/`derive_carryover`, `editing.replace_day_group`/`append_entry`, `ledger.create_transaction`) — no duplicated accounting code. The Calendar state machine lives in `.../calendar/` (`CalendarViewModel`, `CalendarUiState`, `CalendarDisplaySettings`), the screens in `calendar/` and the navigation host in `ui/`. | [Core and compatibility](specification/chapters/04-architecture/04-01-core-and-compatibility.md) |
| Shared Python core | Accounting rules, eligibility, accrual, leave-year boundaries, carryover, lots, parental windows, report inputs, and the portable restore planner and config models. Lives in the repository's root `src/`. | [Responsibilities and data flow](specification/chapters/04-architecture/04-01-core-and-compatibility.md#responsibilities-and-data-flow) |
| Shared renderer | `src/useorlose/render/` renders the typed 8A1 results (`src/useorlose/report_data.py`) to byte-reproducible PNGs (stored-DEFLATE writer, committed DejaVu glyph atlas `atlas_data.py`) and a US Letter calendar PDF (`use-or-lose calendar-pdf`). Bridged via `render/*` in the Chaquopy allowlist so the desktop, CLI and Android surfaces share one renderer. | [Renderer plan](implementation/briefs/row-08-renderer-plan.md) |
| Private store | Canonical `config.json`, `leave_years/<year>.json` and `holiday_cache/*.json` under `noBackupFilesDir/useorlose/`. The process shares one coordinator. It verifies each opened generation against its persisted digest and gives readers immutable snapshots. | [Device storage](specification/chapters/04-architecture/04-02-device-storage.md) |
| Desktop | Existing CLI and GUI entry points remain the compatibility baseline and share the same accounting rules and datastore schema. | [Architecture](../docs/ARCHITECTURE.md) |

The shared core is pure standard-library Python — no pydantic or compiled dependencies — and runs identically on Linux, Windows and Android.

Rules that every change must respect:

- Reads use an immutable snapshot. Previews and confirmations share a fingerprint; a changed store forces a new review.
- New ledger writes and generated or edited Python-bridge settings use the same `useorlose.storage.dump_store_json` encoder as the CLI: insertion order, two-space indentation, ASCII escapes, finite numbers and one final LF in UTF-8. Kotlin publishes the inner text unchanged. Opening a store does not reformat its files, and copied snapshots keep their bytes. The [SC2 handoff](implementation/briefs/storage-compatibility-plan.md#sc2-runnable-handoff--december-2-2026) records verification and pending device cases.
- Linked-year setup and reconciliation pass the full verified snapshot to the shared CLI planners. Reconciliation reviews all changed successors, then publishes their reviewed ledgers together when the plan token and store generation still match.
- The day editor gets Add entry choices and editable-row eligibility from the Python bridge. Inactive rows remain visible and stay outside group replacement.
- History binds corrections and deletions to the generation used to display the selected entry. A store change refreshes the entry and requires confirmation again.
- The writer validates and flushes a staged generation, promotes it under its digest, then atomically replaces and flushes the active pointer. A recoverable store blocks normal publication until the user opens a verified copy. The prior complete generation is retained after publication.
- The phone is offline-first. No terminal, MCP, AI, Qt or desktop chart packages enter the Android dependency graph.
- Calendar PDF and report sharing are user-initiated Sharesheet handoffs. Printing is out of scope.
- Image and PDF sharing carries the shared renderer's exact bytes (the same renderer the desktop and CLI use): every share writes a new distinct copy under `cacheDir/report-share/` (UUID names, the visible filename rides the intent's ClipData), exposed read-only through a `report-share` FileProvider path. The cache keeps files at most 7 days old and at most 64 files, evicting oldest-first and revoking read grants first; it never touches the store, backup, leave-year-share or legacy share caches.
- Share backup exports the verified generation selected at confirmation. The handoff uses a unique JSON attachment in the separate backup cache, which retains the five newest copies.
- The Share leave year bridge exports one stored ledger from a verified snapshot using the shared codec, without resolving linked years or writing the store. FileProvider exposes a separate `leave-year-share/` cache path for the future Sharesheet handoff, not the store directory.
- The canonical store stays desktop-compatible; restore is the only inbound file workflow.
- Use Share backup and Restore backup to exchange supported data with the desktop app. Android keeps its working store private.
- Restore reads up to 20 MiB from the selected document and verifies UTF-8 before preview. The SC3 Python bridge preserves each unchanged archive value's exact text (the whole file for a bare ledger), and binds the review to write-byte hashes, provenance, mode, and both input identities. It can stage blank-setup settings in a verified empty store when a backup has none. See the [SC3 handoff](implementation/briefs/storage-compatibility-plan.md#sc3-runnable-handoff--december-2-2026) for runnable host tests and pending Kotlin opt-in, publication verification, and acknowledgment wiring.

## Repository organization

| Path | Contents |
| --- | --- |
| `specification/specification.md` | Product scope, pinned desktop reference and chapter index |
| `specification/chapters/` | Normative requirements, screens, architecture, quality and delivery |
| `specification/verification/` | Feature parity matrix, acceptance cases, fixtures and exact outcomes |
| `specification/passdowns/` | Numbered specification-writing checkpoints |
| `implementation/briefs/` | One self-contained execution brief per bounded task |
| `implementation/passdowns/` | Coding-milestone handoffs once implementation starts |
| `settings.gradle.kts`, `gradle/`, `gradlew` | Android Gradle root and pinned wrapper (created by I01) |
| `app/` | Kotlin, Compose, resources, manifest, JVM and device tests (created by I01) |
| `bridge/` | Optional Android-specific Python packaging module if I02 needs it |
| `qa/fixtures/` | Synthetic input stores, the fixture builder and defect variants |
| `qa/golden/` | Expected desktop-derived outputs used by bridge and core tests |
| `qa/evidence/`, `qa/reports/` | Screenshots, logs and the per-milestone QA gate report |
| `reviews/code/` | Separate AI code review for each candidate |
| `deliverables/` | Release notes, artifact manifests and Play Console evidence |

The full ownership rules are in [Project organization](specification/chapters/07-organization/07-01-project-organization.md).

## Documentation map

| If you want to… | Start here |
| --- | --- |
| Read the phone behavior and designs | [Specification index](specification/specification.md) |
| Pick or resume implementation work | [Milestones](specification/chapters/06-delivery/06-02-implementation-milestones.md) · [Briefs](implementation/briefs/README.md) · [Root passdown](../passdown.md) |
| Check desktop coverage and exact expected values | [Feature parity](specification/verification/feature-parity.md) · [Acceptance tests](specification/verification/acceptance-tests.md) |
| Verify or review a candidate | [QA gates](specification/chapters/05-quality/05-02-quality-gates.md) · [QA template](qa/reports/template.md) · [Review template](reviews/code/template.md) |
| Plan a model handoff or the offline pilot | [Orchestration index](specification/orchestration.md) |
| Find shared code and opportunities to simplify it | [Cross-platform design review](../docs/design-review.md) |
| Find release identities and storage conventions | [Deliverables](deliverables/README.md) · [Project organization](specification/chapters/07-organization/07-01-project-organization.md) |
| Follow repository rules for commits and publication | [AGENTS.md](../AGENTS.md) |

## Keeping this README current

Update this file in the same change whenever setup, build or test commands, toolchain versions, architecture, or directory layout changes. Each milestone closeout checks it; I01 replaces the placeholder toolchain, and I02 records the final bridge module and runtime. Do not leave stale instructions for a future milestone that has already landed.
