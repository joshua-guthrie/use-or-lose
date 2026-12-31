# Issue #251 · Implementation brief — Line-of-Code metrics (owner-filed, needs owner triage)

Starting commit (worktree base): `e0bed7d394f31cea315308f92002e5b747e10794` (`release/1.4.1` tip).
Not a CDR roadmap item — owner-filed. **Status: mechanism pinned below; assignment BLOCKED on four owner questions (see "Owner questions").**

## Assignment

- **Risk class:** R3 (new workflow + chart assets + wiki write). Planner-led; the coder never edits `.github/` or wiki copy.
- **What the issue asks (summary):** a GitHub Action that counts LOC + documentation lines, renders three pie charts into `assets/code-metrics/`, writes a Markdown table, and updates the wiki page **Admin Manual Project Organization** (repo page: `Admin-Manual-Project-Organization.md`, present in `joshua-guthrie/use-or-lose.wiki` at HEAD `67909331ae94dd11eddd2de234e36d611d29d83d`).
- **Proceed decision:** **Partially.** Phase 1 (repo-only counter + charts + tests, `workflow_dispatch`-only, no secret, no wiki write) is assignable and file-disjoint from every lane. Phase 2 (wiki update + auto-push) is **blocked** on the owner questions below. Do not assign Phase 2 until they are answered.

### Allowlist

**Coder-editable (Phase 1, disjoint from all lanes):**

| File | Action |
| --- | --- |
| `scripts/lib/common/code_metrics.py` | NEW — run `tokei`, categorize, assert 100% coverage, render 3 PNGs, emit Markdown block |
| `scripts/lib/common/metrics_config.json` | NEW — path globs for the 3 architectural buckets + test-file patterns |
| `tests/test_code_metrics.py` | NEW — categorization coverage + fail-closed assertions (no `tokei`/`matplotlib` required in the test; feed canned JSON) |

**Coordinator-owned:**

| File | Hunk |
| --- | --- |
| `.github/workflows/code-metrics.yml` | NEW — `workflow_dispatch` (Phase 1); see the pinned shape |

**Generated (never hand-edited):** `assets/code-metrics/loc-by-architecture.png`, `loc-by-language.png`, `loc-app-vs-test.png`.

**Planner-owned copy:** wiki `Admin-Manual-Project-Organization.md` — a `<!-- CODE-METRICS-START --> … <!-- CODE-METRICS-END -->` block appended/replaced (Phase 2; the current page has no markers yet, so the first run appends).

### Sequencing

Independent of #226/#231/#225 and all app-code lanes (no shared files; its only `.github/` file is a new file nobody else owns).

## Behavior and contracts

### Tooling (pinned)

- **Line counter:** `tokei` (the issue's recommended option) — install pinned in the workflow: `cargo install tokei` is too slow on the runner; prefer the project's own pinned method. Pin `tokei` via a fixed release binary/version (coordinator picks the exact pin at implementation; `tokei --output json`).
- **Charts:** Python 3.11 + `matplotlib` (workflow-only dependency; never a product dependency — it stays out of `pyproject.toml` `dependencies`).
- **Config:** `scripts/lib/common/metrics_config.json` holds three **exclusive** directory globs and a test-file pattern set, so every counted LOC maps to exactly one bucket and any uncategorized file **fails the run** (fail-closed, per the issue §3.4/§3.6):

  - `shared` → `src/useorlose/**` (core/CLI/render), shared chart companions except the GUI/analytics apps.
  - `desktop` → `src/useorlose_gui/**`, `src/useorlose_analytics/**`, `src/useorlose_month_report_graphic/**`, `installer/**`, `scripts/**`.
  - `android` → `android/app/src/main/**` (Kotlin/Compose/resources), `android/bridge/**`, `android/app/build.gradle.kts`.

  (Exact boundary for the GUI sibling CLI vs the chart companions is a *config* detail the coder documents in `metrics_config.json`; the invariants are: union == total LOC, no overlap, fail on any uncounted file.)
- **Test vs app:** test files via patterns `tests/**`, `test/**`, `androidTest/**`, `*_test.*`, `test_*.*`, `*Test.kt`, `android/app/src/test/**`.
- **Exclusions:** `.git`, `.github`, `assets/`, `node_modules`, `venv`/`.venv`, `__pycache__`, `build`, `dist`, `.build`, `.gradle`, lockfiles. Documentation (`.md`, `.rst`, `.adoc`, `docs/*.txt`) counted separately and excluded from all LOC totals (issue §3.3).

### Script `scripts/lib/common/code_metrics.py`

- Reads `metrics_config.json`, runs `tokei --output json`, maps every file to a bucket, asserts `shared + desktop + android == total_loc` and `app + test == total_loc` (raise + non-zero exit on any gap/overlap).
- Renders 3 PNGs (150 DPI, white background, category name + exact count + percentage; title + UTC timestamp + short SHA) into `assets/code-metrics/`.
- Emits the Markdown block (the issue §5.3 layout) to stdout or a temp file.

### Workflow (Phase 1, coordinator-owned) `.github/workflows/code-metrics.yml`

```yaml
name: Code metrics
on:
  workflow_dispatch:
permissions:
  contents: read
jobs:
  metrics:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@<SHA pinned per #231>
      - uses: actions/setup-python@<SHA> # python 3.11
      - run: pip install matplotlib tokei  # coordinator pins exact versions
      - run: python scripts/lib/common/code_metrics.py
      - uses: actions/upload-artifact@<SHA>
        with: { name: code-metrics, path: assets/code-metrics/ }
```

Phase 1 **deliberately** has no `push` trigger, no `contents: write`, no wiki step, and no secret — it produces charts + the Markdown table as a run artifact and a step-summary, which the planner/owner can paste into the wiki page manually.

## Verification

- `python -m pytest -q tests/test_code_metrics.py` — with canned `tokei` JSON: (a) a file in two buckets → error; (b) a file in no bucket → error; (c) totals don't reconcile → error; (d) a valid set → three PNGs + correct percentages summing to 100.0; (e) documentation files never counted in LOC.
- Owner/coordinator `workflow_dispatch` run → `assets/code-metrics/` PNGs render, step summary shows the table; the `Admin-Manual-Project-Organization.md` wiki page is **not** modified by the run (Phase 1).

## Owner questions (blocking Phase 2 — answer before any wiki/auto-push work)

1. **Wiki write mechanism.** GitHub's `GITHUB_TOKEN` **cannot push to the `.wiki.git` repo**; the issue's `WIKI_PUSH_TOKEN` PAT is a repository secret that only the owner can create (the bot has no admin rights, and #231/AGENTS.md forbid the bot from adding secrets). Choose: (a) owner adds `WIKI_PUSH_TOKEN` and the workflow clones/pushes `.wiki.git`; (b) **drop the wiki write** — the workflow only commits charts + a Markdown table to the repo (e.g. `docs/code-metrics.md`) and the planner updates the wiki page by hand; (c) workflow writes the wiki block to an artifact and the owner pastes it.
2. **Branch name / image URLs.** The issue writes `main`; this repo's default is **`master`** (active dev line `release/1.4.1`). The chart image URLs in the Markdown must point at the branch the PNGs actually live on. Confirm `master` (and not `main`) for both the commit target and the `raw.githubusercontent.com/…/master/assets/…` URLs.
3. **Auto-commit on push.** The issue commits charts directly to `main` on every push, which is a bot direct-push and conflicts with the approve-to-merge rule (D8's spirit). Choose: (a) `workflow_dispatch` only (no `push` trigger); (b) open a bot PR for the chart changes like every other change; (c) accept a direct push with `[skip ci]`/path-ignore to break the commit loop.
4. **Scope/overhead.** Confirm tokei+matplotlib in CI and committing 3 PNGs to `assets/` (overwritten each run) is acceptable repo overhead; otherwise downgrade to artifact-only (no committed PNGs).

**Recommendation (planner):** Phase 1 now (artifact-only, dispatch-only); for Phase 2 choose **1(b)** (repo table, no PAT) and **3(b)** (bot PR), which need no secret and no protection bypass.

## Handoff

- Deliverables: Phase 1 coder files + green `test_code_metrics.py`; coordinator adds `code-metrics.yml` (dispatch-only); planner records the wiki-page draft in this brief's follow-up once Q1–Q4 are answered.
- Record: `android/qa/reports/I251.md`, `android/implementation/passdowns/I251.md`.
- Close: Phase 1 closes on the artifact run + tests. Phase 2 is re-opened only after the owner answers Q1–Q4; record the answers in the issue and in this brief.
