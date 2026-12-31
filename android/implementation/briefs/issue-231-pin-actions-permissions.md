# Issue #231 · Implementation brief — Pin workflow actions + limit permissions (SEC-008)

Release line **1.4.1**. Critical Design Review roadmap item **24e** (SEC-008).
Starting commit (worktree base): `e0bed7d394f31cea315308f92002e5b747e10794` (`release/1.4.1` tip).

## Assignment

- **Risk class:** R3 (workflow supply-chain security). Planner-led; **every hunk is coordinator-owned** — the coder never edits `.github/`. There are **no coder-editable files** in this lane, so it can run in parallel with all app-code and workflow lanes without any file conflict.
- **Owner decision:** none required — SEC-008 is an approved CDR remediation (owner decided to do it). The issue adds its own constraints: *"Do not add secrets or bypass branch protection."* Both are honored below.

### Allowlist (all coordinator-owned)

| File | Change |
| --- | --- |
| `.github/workflows/ci.yml` | Pin every `uses:` to a full commit SHA; add top-level `permissions:` + per-job `permissions:` |
| `.github/workflows/android-ci.yml` | Same |
| `.github/workflows/distribution.yml` | Same; sequenced **after #226** |

### Sequencing

- `#231` applies **after #226 merges** (per #231's comment and #226's brief), so its `distribution.yml` SHA-pinning is written against #226's merged form. `#225`'s `distribution.yml` hunk applies after #231. Order for `distribution.yml`: **#226 → #231 → #225**.
- Independent of `#225`'s and `#251`'s *files* (no shared coder files), but its "workflows still run" verification must be re-run on the tip that includes #225's `pyproject.toml` change (the `test` job installs `pip install -e ".[dev]"`, and #225 moves `mcp` out of base deps). See Verification.

## Behavior and contracts

### Pin exact SHAs (resolved from the Marketplace/`gradle/actions` tags at tip)

Each `uses: <owner>/<repo>@<major-tag>` becomes `uses: <owner>/<repo>@<full-40-char-sha>` with a `# pin@<tag>` comment so a reviewer sees which release the SHA came from.

| Action | Current ref | Pinned SHA (the `@vN` tag's current commit) |
| --- | --- | --- |
| `actions/checkout` | `@v4` | `11d5960a326750d5838078e36cf38b85af677262` |
| `actions/setup-python` | `@v5` | `a26af69be951a213d495a4c3e4e4022e16d87065` |
| `actions/upload-artifact` | `@v4` | `ea165f8d65b6e75b540449e92b4886f43607fa02` |
| `actions/download-artifact` | `@v4` | `d3f86a106a0bac45b974a628896c90dbdf5c8093` |
| `actions/setup-java` | `@v4` | `cf277c60eb25467037889841efdb72551f06f6c3` |
| `gradle/actions/setup-gradle` | `@v4` | `0b6dd653ba04f4f93bf581ec31e66cbd7dcb644d` |

**Note (coordinator):** the `gradle/actions` `v4` tag resolves to `0b6dd653…`, which is **not** the same commit as the newest `v4.x.y` release tag (`v4.4.4` = `748248d…`). Pin to `0b6dd653…` because that is what `@v4` actually resolves to today; leave the `# pin@v4` comment to explain the choice.

Only these six actions appear across the three workflow files at the tip (verified: `distribution.yml` at `e0bed7d3` no longer contains `setup-java` or `setup-gradle` — the Android pre-alpha jobs were removed).

### Permissions (least privilege, read-only by default)

GitHub's default token permissions are read-only per job unless overridden; make that explicit and remove the one grant that is too broad.

- **`ci.yml`** — add a top-level block:
  ```yaml
  permissions:
    contents: read
  ```
  Both jobs (`test`, `quality`, `windows-python311`) are read-only. The existing `windows-python311` job already declares `permissions: contents: read`; leave it. `upload-artifact` does **not** need `actions: write` (no artifact download), so no per-job grant is added.
- **`android-ci.yml`** — add a top-level block:
  ```yaml
  permissions:
    contents: read
  ```
  The single `android` job is read-only (it only `upload-artifact` on failure).
- **`distribution.yml`** — keep the top-level `permissions: contents: read` (already present). The `release` job must retain `contents: write` (it creates the tag + release) and — after #226 — `pull-requests: write` (it opens the pointer PR). Do **not** grant anything to the build/validate jobs (`metadata`, `windows`, `linux`, `linux-compatibility`), which stay read-only under the top-level block.

**Not done / must not do:** no `id-token`, no `issues: write`, no new secrets, no PAT, no `admin`/`workflows: write`, no branch-protection change. The owner's dispatch remains the only way to run `distribution.yml` (no new trigger).

## Verification

- **Hunk review (primary):** every `uses:` in all three files is a 40-hex SHA (grep `uses:.*@[0-9a-f]{40}$`), the six SHAs match the table above, and `permissions:` blocks match the pin. This is a pure-text check the coordinator performs.
- **Workflows still run (post-merge):**
  - `ci.yml`: push the branch / open the PR → `tests (ubuntu-latest)`, `tests (windows-latest)`, and `formatting, linting, typing, and package build` must go green with the pinned SHAs.
  - `android-ci.yml`: push touching `android/**` (or `workflow_dispatch`) → `android (build, test, lint)` green.
  - `distribution.yml`: owner runs a **validation-only** dispatch (`release_version` empty, `make_release` false, no `android_prealpha`) → `metadata`/`windows`/`linux`/`linux-compatibility` succeed and publish nothing. No release, tag, or PR is created in this check.
- **No-secret/protection assertion:** confirm no diff adds `secrets.` references, `WIKI_PUSH_TOKEN`, or `contents: write` to a non-release job.

**Cross-lane note:** #225 changes `pyproject.toml` (moves `mcp` to an optional extra and re-wires `dev`). The "workflows still run" check above must run against a tip that already contains #225's `pyproject.toml` change — otherwise `pip install -e ".[dev]"` would resolve differently in the window between the two merges. Since #231 has no coder files, the coordinator just runs the final CI check after #225 lands.

## Handoff

- Deliverable: the three coordinator-owned workflow files with pinned SHAs and permissions, applied in order #226 → #231 → #225 (for `distribution.yml`).
- Record: `android/qa/reports/I231.md`, `android/implementation/passdowns/I231.md`.
- Close when: all three files use only full-SHA action pins matching the table; permissions are least-privilege; CI and the validation-only dispatch are green; no secret or protection bypass was added.
