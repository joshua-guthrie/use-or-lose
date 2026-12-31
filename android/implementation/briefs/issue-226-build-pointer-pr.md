# Issue #226 · Implementation brief — Build pointer via pull request (M-9/PLAT-004)

Release line **1.4.1**. Critical Design Review roadmap item **23** (M-9 / PLAT-004).
Starting commit (worktree base): `e0bed7d394f31cea315308f92002e5b747e10794` (`release/1.4.1` tip).

## Assignment

- **Risk class:** R3 (release tooling). Planner-led; the coder never edits `.github/`.
- **Owner decision:** already made — D8 (2026-12-20): *"the release workflow opens a bot-authored PR for the `installers/BUILD.txt` pointer; the owner approves and merges like every other change. No automated direct push to master."* No new owner decision is required. See `untracked/Critical Deisgn Review/Owner_Decisions.md` §Decision 8.
- **What changes.** The Distribution workflow's `release` job currently runs a step `Update the committed build pointer` that ends with `git push origin HEAD:master` (bypasses the approve-to-merge rule). Replace that final push with: write the pointer via a new standalone helper, and — only when the pointer actually changed — push a bot branch and open a normal PR for the owner to review and merge. Release creation itself stays owner-dispatched and untouched.
- **PR targets.** The *implementation* PR for this issue opens against `release/1.4.1` (per the issue). The *runtime* pointer PR opened by the workflow targets `master` (unchanged from today) because `update_check.py` reads `master/installers/BUILD.txt` (compatibility surface — do not change it).

### Allowlist

**Coder-editable (this lane, disjoint from all other lanes):**

| File | Action |
| --- | --- |
| `scripts/lib/common/build_pointer.py` | NEW — pointer compare/write helper + CLI |
| `tests/test_build_pointer.py` | NEW — unit tests + workflow-shape assertions |

**Coordinator-owned (never edited by a spawned agent — pin the exact hunks):**

| File | Hunk |
| --- | --- |
| `.github/workflows/distribution.yml` | (1) `release` job `permissions:` gains `pull-requests: write`; (2) rewrite the `Update the committed build pointer` step body |

**Planner copy (deferred to #225's doc pass — see cross-lane note):**

| File | Note |
| --- | --- |
| `installers/README.md` | The sentence "GitHub Actions updates it when a release is created" must become "GitHub Actions opens a bot pull request…". **Folded into #225** (which already rewrites this file for the MCP split) to avoid a double edit. #226 does not touch it. |

### Sequencing

- `#226` **before** `#231` (both change `distribution.yml`; #231's comment pins this order). `#231` applies its `distribution.yml` SHA-pinning hunk on top of #226's merged form.
- Independent of `#225` and `#251` (no shared coder files). `#225` also edits `distribution.yml`; apply the `distribution.yml` hunks in the order **#226 → #231 → #225** (all coordinator-owned; no coder conflict).

## Behavior and contracts

### New module `scripts/lib/common/build_pointer.py`

Standalone, stdlib-only (mirrors `dependency_inventory.py`; it does **not** import `installer/package.py`, which #225 owns, keeping the lanes file-disjoint).

- `POINTER_FORMAT = "source_commit={source}\nversion={version}\n"` (exactly the two lines the workflow writes today; `version` may be a PEP 440 development version such as `1.4.1.dev0+g<sha8>`, so keep the value verbatim).
- `SAFE_SOURCE = re.compile(r"[0-9a-f]{40}")`; `SAFE_VERSION = re.compile(r"[A-Za-z0-9][A-Za-z0-9._+-]*")` (same rules `installer/package.py` uses for `check_release_tag`/artifact names; document the duplication with a comment pointing at `installer/package.py`).
- `pointer_content(source: str, version: str) -> str` → returns the two-line file.
- `pointer_status(source: str, version: str, pointer_file: Path) -> str` → validate `source`/`version` (raise `ValueError` on a bad value); if `pointer_file` exists and its bytes equal `pointer_content(...)`, return `"unchanged"`, else return `"changed"`.
- `write_pointer(source, version, pointer_file)` → write `pointer_content(...)` only when `pointer_status(...) == "changed"`.
- `main(argv)` → `argparse` with `--version` (required), `--source` (required), `--write PATH` (optional). Prints exactly `changed` or `unchanged` to stdout; `--write` writes the file only when changed. Exit `2` on invalid input (argparse/`ValueError`).

Rationale: the *changed vs unchanged* decision and the file content are now unit-testable without a release; the workflow calls this helper and branches on its stdout.

### Workflow hunk (coordinator-owned) — `.github/workflows/distribution.yml`

Hunk 1 — `release` job `permissions` (currently lines 327–329):

```yaml
    permissions:
      contents: write
```
becomes:
```yaml
    permissions:
      contents: write
      pull-requests: write
```

Hunk 2 — the step `- name: Update the committed build pointer` (currently lines 385–407). Replace the entire `run:` block so the final push-to-master becomes a branch push + `gh pr create`:

```yaml
      - name: Update the committed build pointer
        env:
          GH_TOKEN: ${{ github.token }}
        shell: bash
        run: |
          set -Eeuo pipefail
          gh api "repos/$GITHUB_REPOSITORY/releases/tags/v$PACKAGE_VERSION" > "$RUNNER_TEMP/release.json"
          python installer/package.py verify-published-assets --directory release --version "$PACKAGE_VERSION" \
            --release-json "$RUNNER_TEMP/release.json"
          python installer/package.py check-release-tag --required --version "$PACKAGE_VERSION" --source "$SOURCE_COMMIT"
          # Only the tiny BUILD.txt is version controlled; the installer
          # binaries live on the release and never enter the repository.
          state="$(python scripts/lib/common/build_pointer.py --version "$PACKAGE_VERSION" --source "$SOURCE_COMMIT" \
            --write installers/BUILD.txt)"
          if [[ "$state" == "unchanged" ]]; then
            echo "BUILD.txt unchanged; no pull request needed."
            exit 0
          fi
          git config user.name "github-actions[bot]"
          git config user.email "41898282+github-actions[bot]@users.noreply.github.com"
          branch="bot/build-pointer-v$PACKAGE_VERSION"
          git checkout -b "$branch"
          git add installers/BUILD.txt
          git commit -m "Record published build $PACKAGE_VERSION"
          git push origin "HEAD:refs/heads/$branch"
          gh pr create --base master --head "$branch" \
            --title "Build pointer $PACKAGE_VERSION" \
            --body "Records the published desktop release \`$PACKAGE_VERSION\` (source \`$SOURCE_COMMIT\`) in \`installers/BUILD.txt\`. Please review and merge."
```

Notes the coordinator must preserve:
- The checkout at `ref: ${{ github.sha }}` is detached; `git checkout -b "$branch"` creates the PR branch at the release source commit (the pointer PR records the exact released commit, independent of `master`).
- The PR is authored by `github-actions[bot]` via `GITHUB_TOKEN` (the workflow's existing identity). Keep it — no PAT, no secret, no protection bypass.
- `verify-published-assets` and `check-release-tag --required` still run **before** any pointer write, so an unsuccessful/partial build (missing asset, wrong tag, checksum mismatch) aborts the step and never creates a PR.
- The unchanged-pointer path (`state == "unchanged"`) exits before any commit, branch, or PR — a re-dispatch of an already-recorded release is a no-op.

## Verification

All coder checks run from a clean checkout of the worktree base (`e0bed7d3`). No real release, tag, push, or PR is created in any test.

`tests/test_build_pointer.py` (new):

1. `test_pointer_content_matches_committed_format` — `pointer_content("a"*40, "1.4.1") == "source_commit=aaaa…(40)\nversion=1.4.1\n"`.
2. `test_pointer_status_unchanged_when_file_matches` — write the exact content to a temp file; `pointer_status` returns `"unchanged"` and the file bytes are untouched.
3. `test_pointer_status_changed_and_write_updates` — no file (or a different file) → `"changed"`; `write_pointer` then writes the correct content.
4. `test_pointer_rejects_bad_input` — short SHA (`"deadbeef"`), 41-char SHA, or an unsafe version (`"1.4.1; rm"`) raises `ValueError`; `main` exits `2`.
5. `test_workflow_opens_pr_instead_of_direct_push` — read `.github/workflows/distribution.yml`; assert: `"gh pr create" in wf`, `"git push origin HEAD:master" not in wf`, `"bot/build-pointer-v" in wf`, `"--base master" in wf`, `"pull-requests: write" in wf`, and the pointer step still contains `verify-published-assets` and `check-release-tag --required` **before** `build_pointer.py`.
6. `test_unchanged_pointer_skips_pr` — assert the workflow's pointer step contains the `if [[ "$state" == "unchanged" ]] … exit 0` guard before `git checkout`/`gh pr create`.

Run: `python -m pytest -q tests/test_build_pointer.py` (and the existing `tests/test_release_packaging.py` must remain green — its `test_distribution_workflow_publishes_only_on_explicit_dispatch` assertions still hold because `git add installers/BUILD.txt` and the verification ordering are preserved; #226 does **not** edit that file).

Coordinator/owner verification (post-merge, no release):
- Push the branch to `release/1.4.1` as a PR; confirm `ci.yml` (tests) stays green. `distribution.yml` runs only on `workflow_dispatch`, so it is not exercised by the push — the hunk is reviewed against the pin above.
- The true end-to-end bot-PR exercise is the **owner's next real release** (dispatched with `make_release=true`); the issue forbids creating a release in a test, so no fake release is attempted.

## Handoff

- Deliverables: the two coder files above + a candidate that passes `test_build_pointer.py` and `test_release_packaging.py`. Coordinator applies the `distribution.yml` hunks in order #226 → #231 → #225.
- Record: `android/qa/reports/I226.md`, `android/implementation/passdowns/I226.md`, and a code review under `android/reviews/code/` (Fail/Blocked if the workflow hunk re-introduces any direct push-to-master or drops the pre-write verification).
- Close when: the workflow no longer pushes to `master` directly; the helper and tests are merged; `#231`'s `distribution.yml` hunk is sequenced after this merge.
