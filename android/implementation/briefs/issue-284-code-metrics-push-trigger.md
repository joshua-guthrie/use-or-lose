# Issue #284 · Implementation brief — Push trigger for the code-metrics workflow

Release line **1.4.1**. Owner-filed follow-up to PR #283 ("can we give it a push trigger? if so do it as another issue, but implement as it is for now").
Starting commit (worktree base): `999bd63e977419b5a08ce03c607cf0b51b37607f` (`release/1.4.1` tip, after PR #285 merged).

## Assignment

- **Risk class:** R3 (workflow/`.github/`, supply-chain surface). Planner-led; **the single hunk is coordinator-owned** — the coder never edits `.github/`. There are **no coder-editable files** in this lane, so it is file-disjoint from every app-code and workflow lane.
- **What the issue asks:** give the Phase 1 code-metrics workflow (`.github/workflows/code-metrics.yml`, merged via PR #283) an automatic push trigger, in addition to the existing manual `workflow_dispatch`.
- **Proceed decision:** **Yes — small, self-contained.** The merged workflow is already read-only (`permissions: contents: read`) and already artifact-only (count lines → upload three PNGs + the Markdown table; no commit, no PR, no wiki step, no secret). A push trigger therefore only *starts* the same safe job more often. Nothing about the counting pipeline, its tests, or its permissions changes. This issue is **strictly narrower** than #251's Phase 2 (the wiki update and any automatic writing remain gated on the four owner questions posted on #251 and are **not** part of #284).

### Allowlist (all coordinator-owned)

| File | Change |
| --- | --- |
| `.github/workflows/code-metrics.yml` | Extend the `on:` block with a `push` trigger (branches + paths-ignore); update the header comment. No other file changes. |

### Sequencing

Independent of every other lane (no shared files; its only touched file is `code-metrics.yml`, which nobody else owns). It may land before or after #251 Phase 2 (`issue/251-committed-charts`); see the "committed charts" decision below for why the two do not conflict.

## Decisions (the three things this brief pins)

### Decision 1 — Trigger on `release/**` only (not `issue/**`, not `master`)

```yaml
  push:
    branches:
      - 'release/**'
```

- **`release/**` is the active integration line.** Every recent PR (#281–#285) merged into `release/1.4.1`; the branch is 340 commits ahead of `master`. The repo's `ci.yml`/`android-ci.yml` already treat `release/**` as merge-only (their `push` legs cover `master` + `issue/**`, and `release/**` is reached via `pull_request`), so a push to `release/**` happens **exactly once per merged PR** — precisely when the codebase's LOC changes, at a low, predictable frequency.
- **`issue/**` is rejected.** Feature branches are ephemeral and pushed often (the coordinator pushes each batch, and agents commit locally), so a metrics run there would fire many times per issue on half-finished code — multiplied runner cost with no meaningful signal. LOC metrics only make sense on the integrated line.
- **`master` alone is rejected.** It is currently divergent and stale: `git rev-list --left-right --count origin/master...origin/release/1.4.1` = `2  340`, and `master`'s only unique content is the "published build 1.4.0" record (`installers/BUILD.txt`). Triggering on `master` would count stale code and not reflect the active release line. If the project later returns to `master` as the integration target, extend the branch list then — one line, no other change.

### Decision 2 — Paths-ignore mirrors the script's own documentation classification, plus the chart output dir

```yaml
    paths-ignore:
      - 'assets/code-metrics/**'   # chart artifacts: a chart re-commit must never re-trigger the run
      - 'docs/**'                  # operator manuals + spec prose
      - '**/*.md'                  # remaining Markdown records/docs anywhere
      - '**/*.rst'                 #   (the three extensions are exactly code_metrics.py's
      - '**/*.adoc'                #    documentation file classes, per metrics_config.json)
      - 'help/*.html'              # desktop GUI's About page (documentation)
```

Rationale and scope guard:

- **Anti-churn.** `assets/code-metrics/**` is the guard against the chart re-commit loop: #251 Phase 2 (`issue/251-committed-charts`) commits the three PNGs + `code-metrics.md` there, and any future refresh of those committed charts must **not** re-trigger this workflow. In this artifact-only design the workflow itself never commits, so it cannot self-trigger directly; the path-ignore is the defense for the *other* path (a deliberate chart commit).
- **Docs never change LOC.** The ignore list mirrors `metrics_config.json`'s `doc_patterns` (`.md`, `.rst`, `.adoc`, `docs/*.txt`, `help/*.html`) — anything `code_metrics.py` classifies as documentation (excluded from all LOC totals) should not fire a LOC-metrics run. This also satisfies the issue's acceptance note ("does not run for … a wiki-only or records-only push"), since briefs, passdowns, QA reports, reviews, and spec chapters are all `.md`.
- **Deliberately NOT ignored:** broad trees like `assets/**` (only `assets/code-metrics/**` is excluded, keeping the guard narrow) and `.github/**`. A workflow-file change is rare, and it *should* fire the metrics run — in fact the #284 merge itself is the end-to-end proof of the trigger (see Verification). Keeping the list minimal avoids silently excluding future product code.
- `paths-ignore` skips the run **only when every changed path matches an ignore pattern**; a push that touches one ignored file plus one source file still fires. This is the semantics we want.

### Decision 3 — Push runs do **not** regenerate the committed charts (wiki source)

- The committed charts in `assets/code-metrics/` (Phase 2 of #251) remain the wiki's source of truth and are updated **only deliberately** — `workflow_dispatch` + an explicit coordinator/owner commit (or a future owner-approved auto-commit that is out of #284's scope).
- The push-triggered run is **artifact-only**: it counts lines, writes fresh PNGs + `code-metrics.md` into the runner's checkout at `assets/code-metrics/`, and uploads them as a run artifact. It has **no commit/push/PR step**, so the committed charts in the repository are never touched.
- Consequence to accept: the uploaded artifact reflects the *pushed* code state (fresh timestamp + short SHA), while the committed charts reflect the *last deliberate* update. They differ by design. Nobody mistakes the artifact for the wiki source, and the wiki image URLs (still #251's Q2 concern — the config's `image_base_url` currently says `main`) are not this issue's scope.

## Behavior and contracts — the exact workflow diff

Only the header comment and the `on:` block change. `permissions: contents: read`, the jobs, the SHA-pinned actions, and every step are untouched.

**Before** (current tip `999bd63e`):

```yaml
name: Code metrics

# Phase 1: dispatch-only, artifact-only. No push trigger, no contents
# write, no wiki step, no secret. Produces the three charts and the
# Markdown table as a run artifact + step summary.
on:
  workflow_dispatch:

permissions:
  contents: read
# ... (jobs unchanged)
```

**After:**

```yaml
name: Code metrics

# Phase 1 + push trigger (#284): dispatch and push to release/**, still
# read-only and artifact-only. No contents write, no wiki step, no secret.
# A run counts lines and uploads the three charts + Markdown table as an
# artifact + step summary; it never commits, so the committed charts in
# assets/code-metrics/ (the wiki source) are never regenerated by a run.
on:
  workflow_dispatch:
  push:
    branches:
      - 'release/**'
    paths-ignore:
      - 'assets/code-metrics/**'
      - 'docs/**'
      - '**/*.md'
      - '**/*.rst'
      - '**/*.adoc'
      - 'help/*.html'

permissions:
  contents: read
# ... (jobs unchanged)
```

The full `on:` block, in final form:

```yaml
on:
  workflow_dispatch:
  push:
    branches:
      - 'release/**'
    paths-ignore:
      - 'assets/code-metrics/**'
      - 'docs/**'
      - '**/*.md'
      - '**/*.rst'
      - '**/*.adoc'
      - 'help/*.html'
```

**Constraints honored (all verified against the diff shape):**

- Read-only: `permissions: contents: read` is unchanged; the run has no `git commit`, no `git push`, no `gh pr create`, no wiki step, no new secret, no `contents: write`.
- Artifact-only: the only outputs are the uploaded `code-metrics` artifact and the step summary (unchanged steps).
- No self-trigger: no commit step exists, and `assets/code-metrics/**` is path-ignored.
- No churn: documentation-only and chart-only pushes are ignored; `release/**` fires ~once per merged PR.
- **Runner cost** (issue Q4): one short ubuntu job (tokei + matplotlib + three charts, ≈1–2 min) per PR merge into `release/**`. Acceptable.

## Verification

1. **Trigger-shape review (primary, pre-merge).** The `on:` block matches the pinned form above: `push.branches == ['release/**']`, and the six `paths-ignore` entries exactly match the Decision 2 list. No `tags:`, no `pull_request:` was added (out of scope). A pure-text check the coordinator performs; the workflow also still parses (Actions would reject a malformed `on:` at run time).
2. **Negative check (pre-merge).** Opening the #284 PR from `issue/284-code-metrics-push-trigger` (an `issue/**` branch) must **not** start a "Code metrics" run — the branch filter excludes `issue/**`. The PR's own `ci.yml`/`android-ci.yml` runs still appear; only the Code metrics run must be absent. This proves the trigger is gated to `release/**`.
3. **End-to-end check (post-merge).** The owner's merge of the #284 PR into `release/1.4.1` is itself a `release/**` push whose changed files include `.github/workflows/code-metrics.yml` (not path-ignored), so it **must** fire one Code metrics run. Assert: the run exits 0 and uploads the `code-metrics` artifact (three PNGs + `code-metrics.md`).
4. **Read-only assertion.** Confirm the merged workflow's `permissions` is still `contents: read` and the diff adds no write/PR/secret surface — grep the diff for `contents: write`, `pull-requests`, `git push`, `gh pr`, `secrets.` and expect no matches outside the already-present artifact step.
5. **Churn assertion.** Confirm a later docs-only or chart-only merge into `release/**` (e.g., #251 Phase 2's chart commit) does **not** fire a Code metrics run — the `paths-ignore` list covers those paths.
6. **Regression.** `workflow_dispatch` is unchanged and still works (owner presses "Run workflow" after merge → same artifact). The counting logic and `tests/test_code_metrics.py` are untouched (no change, no re-run needed for this lane beyond the normal CI legs that run on the PR).

## Handoff

- Deliverable: the single coordinator-owned `.github/workflows/code-metrics.yml` hunk (header comment + `on:` block), applied to a branch off `999bd63e` and opened as a bot PR against `release/1.4.1`.
- Record: `android/qa/reports/I284.md`, `android/implementation/passdowns/I284.md`.
- Close when: the `on:` block matches this brief exactly; the negative check shows no Code metrics run on the issue branch; the owner merges and the merge fires one green artifact-only run; the read-only/churn assertions hold.
- **Not in scope / do not do:** no `contents: write`, no PR-creating step, no wiki step, no secret, no `tags:` trigger, no `pull_request:` trigger, no change to `code_metrics.py` / `metrics_config.json` / the committed charts / the wiki page (those stay #251's).
