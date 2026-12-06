# Contributor templates · Implementation brief

## Assignment

Status: assigned by owner directive 2026-12-06 (adopted workflow: GitHub issue → branch →
PR → owner approval). Starting commit: `adf04c7` (origin/master). Sibling of
`android-ci.md` (issue #7); this brief drives issue #8. Expected changed files:

- `.github/ISSUE_TEMPLATE/bug_report.md` (new)
- `.github/ISSUE_TEMPLATE/feature_request.md` (new)
- `.github/pull_request_template.md` (new)
- `android/implementation/briefs/contributor-templates.md` (this brief)

Deferred: the contributor wiki page and root README link are planner-owned
documentation, a separate change after this lands, so its wording can match the
templates. Dependency: `android-ci.yml` does not yet exist on `master`; it lands
with the sibling issue #7 (PR #9). The CI reasoning in Verification assumes PR #9
is merged; if it is not, no Android CI workflow exists to run at all.

## Behavior and contracts

Templates exist to make every issue and PR carry the information a contributor
(human or AI) needs. Markdown form templates with `name`/`about`/`title`/`labels`
front matter:

- `bug_report.md`, label `bug`: description; steps to reproduce (numbered);
  expected vs actual behavior; environment (app version and platform —
  Android/desktop/CLI — plus OS and Android version where applicable);
  screenshots or logs.
- `feature_request.md`, label `enhancement`: problem statement; proposed
  solution; alternatives considered.
- `pull_request_template.md`: summary; linked issue (`Closes #`); changed files;
  tests run (desktop `make PYTHON=.venv/bin/python check`, Android
  `./gradlew :app:assembleDebug :app:testDebugUnitTest :app:lintDebug`); QA
  report path (`android/qa/reports/…`); screenshots for visual changes; checklist
  (fixtures untouched or regenerated via
  `android/qa/fixtures/build_calendar_fixture.py`; docs updated in the same change
  when setup, commands, architecture or layout changed).

Keep wording factual and minimal — the planner's wiki contribution page is the
prose owner; templates must not contradict it.

## Screen and resource checklist

Not applicable — no UI, store, or accounting change.

## Verification

- GitHub: the issue composer must offer Bug report / Feature request choices and
  render both forms; the PR composer must prefill the PR body.
- CI: Android CI does not run for this change. `android-ci.yml` (introduced by
  PR #9, issue #7) uses positive `paths` filters limited to `android/**`,
  `src/useorlose/**`, and `.github/workflows/android-ci.yml`; the new files
  `.github/ISSUE_TEMPLATE/**` and `.github/pull_request_template.md` do not match,
  so no Android job is scheduled. Desktop `ci.yml` has **no path filters**
  (`on: pull_request: branches: [ main, master ]`), so it WILL run the desktop
  pytest/quality/package jobs on this PR. That run is expected and harmless; it is
  not a blocker and does not need to be suppressed.

## Handoff

Deliverables: PR into `master` linked to issue #8. Owner: review the wording
against the planner's contribution wiki page (to be written) before merging.
Report/passdown: covered in the root `passdown.md` update in the same PR.

## Approval

- **Date:** 2026-12-06
- **Decision:** APPROVED
- **Reviewer:** planner (DeepSeek V4 Pro), DeepSeek-only directive in effect.
- **Conditions:**
  1. Deliverables remain exactly the three template files plus this brief; do not
     add a `paths-ignore` to `ci.yml` to suppress the desktop run — the desktop CI
     run on this PR is expected and harmless.
  2. Keep template wording factual and minimal; the owner reviews it against the
     planner's contribution wiki page before merge (planner-owned prose boundary).
  3. `android-ci.yml` behavior is contingent on PR #9 (issue #7) landing; this
     brief introduces no CI workflow itself.
- **Verified against tree `adf04c7`:** `ci.yml` has no path filters and runs on the
  PR; `android-ci.yml` (issue/7-android-ci, PR #9) positive `paths` filters exclude
  `.github/ISSUE_TEMPLATE/**` and `.github/pull_request_template.md`; Android Gradle
  command matches `android/README.md`; desktop `make check` is the canonical
  `Makefile`/`docs/DEVELOPMENT.md` target.
