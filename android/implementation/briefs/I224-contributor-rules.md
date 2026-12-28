# I224 · Add commenting checks to contributor and review rules

## Assignment

[#224](https://github.com/joshua-guthrie/use-or-lose/issues/224) · Critical
Design Review M-14/OOP-010, roadmap item 21c · December 28, 2026.
**R0, design approved for the scope below.** This records an already approved
review habit in two existing documents. It does not change accounting rules
or add a new CI gate. One docs-only checkpoint, before the code cleanup wave
as recorded in [the 1.4.1 sequencing note](https://github.com/joshua-guthrie/use-or-lose/issues/224#issuecomment-8108136210).
Target the implementation PR at `release/1.4.1`.

**Governing base and specification revision:** `origin/release/1.4.1` at
`a68862e3f753bd84536c3446c7077a2f3c449af5`, verified with
`git ls-remote origin release/1.4.1` before creating the brief worktree.
Read these paths at that revision, in order:

1. `AGENTS.md`, “GitHub identity and the approve-to-merge workflow” and
   “Spawned agent working rules.”
2. `docs/DEVELOPMENT.md`, especially “Project configuration” and “Generated
   files.” This is the existing in-repository contributor guidance; it has
   no explicit commenting check yet.
3. `android/specification/chapters/07-organization/07-02-multi-model-development-workflow.md`,
   “Review and approval,” step 2. It already asks reviewers to look for
   explanations of subtle reasons or rules in changed nontrivial Python.
4. `.github/pull_request_template.md` and `android/reviews/code/template.md`,
   for context only. Neither needs to change.

**Baseline:** [PR #171](https://github.com/joshua-guthrie/use-or-lose/pull/171)
merged as `4effc08669959d0352aac89860e1eb1c54e6c9ab`; `git merge-base
--is-ancestor` confirmed it is in the governing base. Those five accounting
comment patches (`src/useorlose/cross_year.py`, `expirations.py`,
`importing.py`, `parental.py`, and `seasonality.py`, all in that directory)
are examples, not work to repeat. No runtime fixture,
golden output, clock, device, or new test applies. For the manual doc check,
the pinned inputs are the two existing rules documents. Their base file
SHA-256 digests (from `sha256sum`) are:

| Input | SHA-256 |
| --- | --- |
| `docs/DEVELOPMENT.md` | `ab974f8d51346ce105b916bdecd242042723b12180fd87489f5fbec344a62daa` |
| `android/specification/chapters/07-organization/07-02-multi-model-development-workflow.md` | `8827682659567a2a145f8566d281d4128ff21c46dfb9364f63417e130148e8a4` |

## Exact write allowlist

| Path | Authorized change |
| --- | --- |
| `docs/DEVELOPMENT.md` | Insert `## Comments in changed code` before `## Generated files`. Tell contributors what to explain and what not to comment on. Link to Chapter 07.02, “Review and approval.” |
| `android/specification/chapters/07-organization/07-02-multi-model-development-workflow.md` | In `## Review and approval`, extend step 2 with the explicit reviewer check below. Keep the existing Python guidance and all other review and approval requirements. |
| `android/qa/reports/I224.md` (new, evidence only) | Record the frozen source and base, acceptance results, commands and actual results, and any missing evidence. |
| `android/implementation/passdowns/I224.md` (new, evidence only) | Record the candidate and remaining integration work. |

Only the first two files are part of the implementation checkpoint. Write
the evidence records after freezing and checking that checkpoint.
`android/reviews/code/I224.md` is reserved for the independent reviewer;
this brief is planner-owned. All other paths are read-only, including app
code and comments, fixtures, tests, READMEs, root `passdown.md`, root
`strings.xml`, `AGENTS.md`, `.github/`, and Gradle files.

**Placement:** The PR template under `.github/` could surface this check
when a PR is opened, but a spawned coder cannot edit it. Use
`docs/DEVELOPMENT.md` and Chapter 07.02 instead. A template change would
require separate owner approval and assignment outside this brief. The
linked contributor wiki is also out of scope. Neither is a blocker.

**Parallel work checked December 28:** `gh pr list --repo
joshua-guthrie/use-or-lose --state open` returned no PRs. `git ls-remote
--heads origin issue/236-shared-chart-renderer` returned no matching
branch. I236 is local at `8851daf41cba55277de06353cd02b84b018354b6`
and its worktree status was clean. The I236 brief allows Python and test
edits plus its own QA and passdown. The actual branch diff also carries
I236's brief and independent review. Comparing both its allowlist and
`git diff --name-only HEAD...issue/236-shared-chart-renderer` at the
governing base showed no intersection with I224. Recheck the release tip,
open PR file lists, and I236 scope before implementation and integration.
Stop for planner re-scope if paths overlap. If the effective base changes,
confirm the scope still applies and run the gates on the integrated candidate.

## Rule and acceptance

Apply the rule when writing **and** reviewing code that the current change
adds or modifies, regardless of language. If a rule or choice would surprise
a reader, explain **why** it exists and **what must stay true** when someone
edits it later. State any relevant boundary, such as whether an end date
counts or which records can be changed. Skip comments that merely say what
the code already says. Straightforward code needs no comment just to pass
review. Do not request comment cleanup in untouched code.

| Issue done criterion | Acceptance case and expected evidence |
| --- | --- |
| Make the habit explicit for contributors. | **I224-A1:** Read the new contributor section. It tells the author when to explain a surprising rule, why it exists, and what boundary the edit must preserve. It tells them to skip restatements. Follow its relative link to Chapter 07.02's `#review-and-approval` heading. |
| Make the same habit an explicit review check. | **I224-A2:** Read Chapter 07.02 step 2 as a reviewer. A surprising change with no reason or missing boundary calls for a review note; a comment like “Increment the count” beside `count += 1` adds nothing; clear code without that comment passes this check. For a positive example, [PR #171](https://github.com/joshua-guthrie/use-or-lose/pull/171) explains in `src/useorlose/expirations.py`, `synchronize_expirations`, that the last eligible day still counts and a disposal must not take effect until the next day. Use these examples to check the wording, not to edit code. |
| Apply only to touched code; do not redo the five patches. | **I224-A3:** Both documents limit the check to code added or modified by the current change. A similar problem in untouched code does not trigger cleanup in that change. The frozen candidate scope check lists only the two rule documents; all five source files from #171 and all fixtures remain untouched. |
| Brief before implementation; PR against the release branch. | **I224-A4:** The coordinator carries this approved brief before the implementation checkpoint, links the candidate QA and independent review, and verifies the PR base is `release/1.4.1` after green push checks. |

## Backward-compatibility risk assessment

Compatible. The only implementation changes are to internal Markdown
guidance. No CLI or API, runtime behavior, class contract, UI, saved data,
configuration, dependency, packaging, or release surface changes. No
migration, install test or class diagram applies. The practical risk is
wording that creates blanket comment cleanup or makes a comment mandatory
on clear code. Cases A1–A3 guard against that.

## Gates and handoff

From the repository root at the clean, frozen implementation commit, with
the repository's editable `.[dev]` environment in `.venv`, run the following.
Set `scope_base` to the coordinator's recorded parent immediately before the
docs checkpoint (after carrying the brief); retain the governing release
SHA separately. This isolates the docs patch from the brief and later evidence.

```bash
set -euo pipefail
test -z "$(git status --porcelain)"
scope_base=$(git rev-parse HEAD^)
git diff --check "$scope_base" HEAD
git diff --name-status "$scope_base" HEAD
git diff "$scope_base" HEAD
QT_QPA_PLATFORM=offscreen make PYTHON=.venv/bin/python check
```

`git diff --check` must exit 0 with no diagnostics. The name/status output
must be exactly two `M` entries for the two rule documents in the allowlist.
Inspect the full diff and check the relative link and heading in A1.
No dedicated Markdown lint or link checker was found in the tracked
`Makefile`, workflows, or development tooling at the governing base.
`make ... check` must exit 0 (Ruff format/lint, scoped mypy, pytest); it is
the normal regression gate, not a Markdown check. No local Android build,
emulator, screenshot, or packaging run is needed for this Markdown patch.
Normal required push CI still applies to the final `issue/**` branch.
Before handoff, inspect the full release-relative diff with `git diff
--name-status origin/release/1.4.1...HEAD` and `git diff --check
origin/release/1.4.1...HEAD`: only the two rule docs and the issue's brief,
QA, passdown, and independent review records may appear.

Baseline document, patch-history and in-flight scope checks were done for
this brief; implementation checks are not yet run. Require passing linked
QA in `android/qa/reports/I224.md` and an independent candidate-bound
verdict in `android/reviews/code/I224.md` per
[Chapter 07.02](../../specification/chapters/07-organization/07-02-multi-model-development-workflow.md#review-and-approval).
A spawned coder commits locally as the bot and does not push or open the
PR. The coordinator waits for green branch checks before opening it.
The project owner alone approves and merges.
