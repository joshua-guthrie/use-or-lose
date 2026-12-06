# QA report for the Android CI workflow

## Candidate and scope

| Item | Evidence |
| --- | --- |
| Status | Verified, awaiting owner merge |
| Spec revision and approved decisions | Brief `android/implementation/briefs/android-ci.md`, planner APPROVED 2026-12-06 (bare venv, one job named `android (build, test, lint)`, path filters without `pyproject.toml`, templates deferred to issue #8) |
| Code revision | Branch `issue/7-android-ci` from `adf04c7` (origin/master), worktree at `/tmp/opencode/issue-7` — clean tree, free of the unrelated local WIP |
| Implementation brief, starting revision | `android-ci.md`; start `adf04c7`; preflight: planner approval recorded in the brief |
| Affected requirements | None in the app — CI automation only. `ci.yml` triggers narrowed to `master` |
| Device, API, density | Not applicable (no UI or device run) |
| Fixture revision, checksum and fixed clock | Not applicable (fixtures not regenerated or touched) |
| Commands, CI run and evidence location | This report; PR checks on GitHub |
| Separate AI code review report | Planner independent review required before owner merge (condition carried from brief approval) |

## Checks on the final candidate

Clean-room local run in the worktree with a bare venv (`python3 -m venv .venv`, nothing installed),
`JAVA_HOME=/usr/lib/jvm/java-21-openjdk-amd64`, `ANDROID_HOME=$HOME/Android/Sdk`,
`.venv/bin` on `PATH`, from `android/`:

| Requirement and case | Expected | Observed | Status | Evidence |
| --- | --- | --- | --- | --- |
| `:app:assembleDebug` on a clean tree | Build succeeds | SUCCESS; `app-debug.apk` 48,466,564 bytes | Pass | Task log, 2026-12-06 |
| `:app:testDebugUnitTest` | All JVM tests pass; the row-6 bridge parity tests run `python -I` against the generated tree | 125 tests, 0 failures, 0 skipped | Pass | `test-results/testDebugUnitTest/*.xml` sums |
| `:app:lintDebug` | Lint succeeds, no errors | SUCCESS; report at `app/build/reports/lint-results-debug.html` | Pass | Task log |
| Workflow YAML well-formed | GitHub parses the workflow | PR #9: `android (build, test, lint)` green — BUILD SUCCESSFUL in 3m 36s, 64 tasks, with Gradle caching | Pass | PR checks |
| Desktop CI on the `ci.yml` trigger change | Desktop jobs stay green | `tests (ubuntu-latest)`, `tests (windows-latest)`, `formatting, linting, typing, and package build` all green on PR #9 | Pass | PR checks |
| `workflow_dispatch` manual path | Re-run succeeds from the UI/CLI | Deferred: the workflow must exist on `master` before it can be dispatched; run once after merge | Deferred | Post-merge step |

Total: 64 tasks executed, BUILD SUCCESSFUL in 19m 8s (uncached first run in a fresh tree).

Notes:
- The worktree lacks `android/local.properties` (gitignored), matching CI, where the
  hosted runner's SDK is used; locally `ANDROID_HOME` pointed at the pinned SDK.
- A local attempt without `ANDROID_HOME` failed with "SDK location not found" — expected
  and instructive: CI images ship the SDK and `ANDROID_HOME` pre-set; if the hosted SDK
  lacks a component, AGP's auto-install covers it under the image's accepted licenses.
- The desktop CI jobs will also run on the PR because `ci.yml` is intentionally
  unfiltered (existing behavior, out of scope).

## Visual comparison

Not applicable — no UI change.

## Findings, fixes, and retests

| Finding | Candidate | Fix | Status |
| --- | --- | --- | --- |
| Missing `ANDROID_HOME` in the clean worktree | First local run failed before configuration | Export `ANDROID_HOME`; CI relies on the runner image's SDK | Fixed, full trio re-run green |

## Completion gates

| Gate | Status | Evidence or applicability reason |
| --- | --- | --- |
| Spec and traceability | Pass | Planner approval in the brief |
| Build and functional behavior | Pass | Clean-room trio green; 125/125 tests |
| GUI conformance and accessibility | Not applicable | No UI change |
| Data and platform behavior | Not applicable | No app, store, or accounting change |
| Code review and retest | Pass | Planner independent review APPROVE, posted on PR #9 (issuecomment-7452648056) |
| Completion and release evidence | Not applicable | No source pushed to `master` yet; PR pending owner merge |

Next action: owner approves and merges PR for issue #7, then registers the
`android (build, test, lint)` check (plus the desktop CI checks) in branch
protection, and runs one `workflow_dispatch` of Android CI to confirm the manual
path.
