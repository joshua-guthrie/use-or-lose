# Android CI — passdown

## Landed state

New `.github/workflows/android-ci.yml`: one job, `android (build, test, lint)`,
`ubuntu-latest`, path-filtered triggers (`android/**`, `src/useorlose/**`,
the workflow itself) on push/PR to `master` plus `workflow_dispatch`. Steps:
checkout → Temurin JDK 21 → Python 3.13 → bare `python -m venv .venv` (nothing
installed; the row-6 parity test runs `python -I` isolated against the generated
pure-stdlib tree) → `gradle/actions/setup-gradle@v4` → the gradle trio with the
venv on `PATH`. 45-minute timeout, concurrency cancel-in-progress, reports
artifact on failure. `ci.yml` triggers narrowed from `[ main, master ]` to
`[ master ]`; `distribution.yml` untouched.

## Verification record

Clean worktree at `/tmp/opencode/issue-7` from `adf04c7`, bare venv, JDK 21,
pinned SDK via `ANDROID_HOME`: trio green — 125 tests / 0 failures / 0 skipped,
lint clean, APK 48,466,564 bytes, 64 tasks in 19m 8s (uncached). QA report:
`android/qa/reports/ci-android.md`.

## Remaining

- Owner: merge PR for issue #7; register `android (build, test, lint)` + desktop
  CI checks in branch protection on `master`.
- Planner: independent code review of the PR before merge (brief condition).
- Watch the first GitHub run: hosted runners preinstall the SDK; if a component
  is missing, AGP auto-install should cover it — if not, add explicit
  `sdkmanager` steps.
- Issue #8 (templates) and the planner's contributor wiki page + README link are
  separate changes.
- `connectedDebugAndroidTest` stays local (AVD `fedleave_test`); adding an
  emulator job to hosted CI is deferred until it proves stable.
