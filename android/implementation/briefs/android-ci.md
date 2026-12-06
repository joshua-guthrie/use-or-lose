# Android CI · Implementation brief

## Assignment

Status: assigned by owner directive 2026-12-06 (adopted workflow: GitHub issue → branch →
PR → owner approval; this brief drives the first change through it). Starting commit:
`adf04c7` (origin/master) — the branch deliberately starts at origin/master because
local `master` carries unrelated unpushed commits and dirty WIP that must not enter
the PR. Expected changed files:

- `.github/workflows/android-ci.yml` (new)
- `.github/workflows/ci.yml` (triggers: `master` only, remove `main`)
- `android/implementation/briefs/android-ci.md` (this brief)
- root `passdown.md` (internal working record)

Read in order: `android/README.md` (build and test commands), `android/gradle/wrapper/gradle-wrapper.properties`
(Gradle 8.14.3), `android/app/build.gradle.kts` (JDK 17 bytecode target, Chaquopy 17.2.0,
Python 3.13), `android/gradle/libs.versions.toml` (AGP 8.13.2, Kotlin 2.2.20),
`.github/workflows/ci.yml` (house style), `.github/workflows/distribution.yml`
(master reference — do not touch).

Deferred: emulator-based `connectedDebugAndroidTest` on hosted runners (heavy and flaky;
local `fedleave_test` AVD remains the authority). The contributor wiki page and root
README link are planner-owned documentation, a separate issue.

## Behavior and contracts

`android-ci.yml`:

- `name: Android CI`
- Triggers: `push` and `pull_request` to `master` with path filters
  (`android/**`, `src/useorlose/**`, `.github/workflows/android-ci.yml`),
  plus `workflow_dispatch`.
- One job, `id: android`, `name: android (build, test, lint)` — this exact name is the
  branch-protection check name the owner registers. `runs-on: ubuntu-latest`,
  `timeout-minutes: 45` (first run downloads Chaquopy's Python).
- `concurrency`: group `android-${{ github.ref }}`, cancel-in-progress.
- Steps:
  1. `actions/checkout@v4`
  2. `actions/setup-java@v4`, Temurin **21** (Gradle JVM; the app targets Java 17
     bytecode, which is fine under 21)
  3. `actions/setup-python@v5`, Python **3.13** (Chaquopy's host Python must match the
     app's Python 3.13)
  4. Create venv: `python -m venv .venv` — nothing is installed into it. The only
     Python consumer in the Android build is the row-6 JVM bridge parity test, which
     runs `python -I` (isolated mode, site-packages ignored) against the generated
     pure-stdlib `prepareBridgePython` tree; `.[dev]` would pull desktop
     `gui`/`build` extras (PySide6, PyInstaller) for zero benefit.
  5. `gradle/actions/setup-gradle@v4` (wrapper validation + build caching)
  6. `export PATH="$GITHUB_WORKSPACE/.venv/bin:$PATH"` then, with
     `working-directory: android`, `./gradlew :app:assembleDebug :app:testDebugUnitTest
     :app:lintDebug` (JVM bridge parity tests require `python` from the repo venv on
     PATH; a missing or broken Python fails them — it is not a skip)
  7. `if: failure()`, `actions/upload-artifact@v4` of `android/app/build/reports` for
     debugging

`ci.yml`: change both trigger blocks from `branches: [ main, master ]` to
`branches: [ master ]`. No other change; desktop CI behavior is otherwise untouched.

## Screen and resource checklist

Not applicable — no UI, store, or accounting change.

## Verification

- Local (pre-PR): from `android/` with `JAVA_HOME=/usr/lib/jvm/java-21-openjdk-amd64`
  and the repo `.venv/bin` on `PATH`, run
  `./gradlew :app:assembleDebug :app:testDebugUnitTest :app:lintDebug` — all green.
  Note: the local tree carries unrelated dirty Kotlin files; the authoritative clean
  run is the CI job on the PR.
- GitHub: the PR must show the new Android CI job green, and the desktop CI jobs
  (`tests (ubuntu-latest)`, `tests (windows-latest)`, quality job) green for the
  `ci.yml` trigger change. Re-run `workflow_dispatch` on the workflow once to confirm
  the manual path.
- Negative check: a change confined to `README.md` or `docs/` must **not** trigger
  Android CI (path filters). Note: desktop `ci.yml` is intentionally unfiltered and
  untouched, so an android-only PR still runs the desktop `tests`/`quality` jobs —
  existing behavior, out of scope.

## Handoff

Deliverables: PR into `master` linked to the GitHub issue; the job name for branch
protection (`android (build, test, lint)`). Report: `android/qa/reports/ci-android.md`
(command evidence). Passdown: `android/implementation/passdowns/android-ci.md` plus a
root `passdown.md` section. Owner: register the required status checks in branch
protection. Documentation: adding CI does not change setup/build/test commands,
toolchain, architecture, or layout, so `android/README.md` needs no change here; the
planner's wiki task may mention CI. Out of scope: the issue/PR templates
(`.github/pull_request_template.md`, `.github/ISSUE_TEMPLATE/bug_report.md`,
`.github/ISSUE_TEMPLATE/feature_request.md`) are a sibling change on their own
branch and PR (issue #8), deliberately excluded from this one.

## Approval

Date: 2026-12-06

Decision: APPROVED.

All four required edits are present and consistent with the rest of the brief:
(1) step 4 is a bare `python -m venv .venv` with the isolated-mode (`python -I`)
rationale and no `.[dev]` install; (2) the Verification negative check no longer
claims android-only PRs skip desktop CI and correctly documents the unfiltered
`ci.yml` as existing, out-of-scope behavior; (3) the issue/PR templates are removed
from Expected changed files and recorded as an out-of-scope sibling change on
issue #8; (4) `pyproject.toml` is removed from the `android-ci.yml` path filters.
No remaining contradictions were found.

Conditions (non-blocking, carried into the candidate review):

- The branch-protection check name must be registered exactly as
  `android (build, test, lint)` (the single job's `name`).
- The independent code review of the eventual PR candidate remains required
  before owner merge.
