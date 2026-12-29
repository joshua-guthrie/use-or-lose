# Repository working rules

## GitHub identity and the approve-to-merge workflow (December 6, 2026)

- All AI GitHub work happens as the machine account **`joshua-guthrie-bot`**
  (Write collaborator on this repository; PAT stored in the system keyring).
  The bot has no admin rights and cannot change repository settings.
- The owner **`joshua-guthrie`** is the sole approver and merger. GitHub
  forbids approving your own PR, so a bot-authored PR always requires the
  owner's approving review; the owner then merges (squash).
- Workflow: issue → `issue/NNN-slug` branch → PR authored by the bot → CI
  status checks green → owner approval → owner merge. The bot never pushes to
  `master` directly and never merges.
- CI runs on every push to `master` and `issue/**` branches (the `ci.yml`
  and `android-ci.yml` push triggers), not only on pull requests. The bot
  must wait for the push checks to go green before opening the PR, and must
  not open a PR while any required check is red. A red push build is fixed
  on the branch before the PR exists. (Owner decision, December 7, 2026,
  after PR #24 opened red because branch pushes carried no CI signal.)
- The bot's issue and PR comments are the AI's channel; the owner replies in
  the issue, on the PR, or in chat.
- Releases are owner-only by rule: the Distribution workflow is dispatched
  only by the owner (browser), never by the bot, even though the bot token
  technically carries the `workflow` scope.
- Issue closing (owner convention, December 28, 2026): the bot closes an
  issue only when it is **completely** covered by an accepted and merged
  PR. When closing, it first posts a detailed comment on the issue that
  references the merged PR (number, title, merge date) and summarizes what
  shipped and the verification evidence, then closes. If coverage is
  partial, or any remaining work from the issue is tracked elsewhere and
  the issue itself still requires it, the issue stays open with a comment
  saying why. The bot never closes on an open, unmerged, or rejected PR.
- Branch protection on `master` (owner-managed): require a pull request,
  require one approving review, require the status checks
  `android (build, test, lint)`, `tests (ubuntu-latest)`,
  `tests (windows-latest)`, and
  `formatting, linting, typing, and package build`.

## Agent routing and the Sol usage guardrail

**Standing directive (owner, December 5, 2026): DeepSeek-only until further
notice.** Sol/OpenAI work is switched off; the `planner` agent now runs
`deepseek/deepseek-v4-pro` and skips the window checks below. The guardrail
text is dormant documentation until the owner restores Sol. Spawning the
planner still routes to the planner agent (on DeepSeek). Image recognition
uses the new `image-deepseek` agent (DeepSeek v4.1 Flash, read-only) while
Sol is inactive; when Sol is active again, use Sol for image work.

## Agent routing and the Sol usage guardrail (dormant until further notice)

Three project agents handle work by task type (`.opencode/agents/`):

- `coder` (default primary, DeepSeek V4 Pro at max) implements briefs and milestones. It spawns the other two instead of doing their work: `planner` for design, architecture, milestone planning, brief approval, storage/accounting/R3 questions and independent review; `image` for visual and mockup comparisons.
- `planner` (Sol 6.2, `openai/gpt-6.2-sol` at xhigh) owns design decisions and reviews. It also owns **all customer-facing documentation** — READMEs, manuals, wiki documents and user-facing Help copy. The coder never authors these: documentation requests route to the planner via the task tool. Internal working records (QA reports, passdowns, briefs, review files) stay with the coder. It checks the `sol_budget` tool before Sol work and obeys the usage window below.
- `image` (DeepSeek Flash at max, read-only) reports visual differences in text. Its Sol vision fallback also goes through the guardrail.

The OpenAI 5-hour usage window is guarded by the host-level **sol-guard**
plugin (`~/.config/opencode/plugins/sol-guard/`, outside this repository).
It exposes the `sol_budget` tool and injects the window status into every
session. Rules: warnings from 40% remaining and a hard stop at **20%
remaining** whenever tracked data exists; regardless of tracking,
OpenAI **usage-limit errors are the hard-stop signal** for the ChatGPT route
(which plugins cannot observe directly). On the stop, the agent finishes at a
good stopping point, writes a dated passdown section in the root
`passdown.md` (work done, work remaining, budget state), commits it locally,
and hands off to DeepSeek. Sol work resumes automatically when the window
resets. The companion proxy (`~/.config/opencode/sol-guard/proxy.py`) tracks
x-ratelimit headers for any traffic routed through it and hard-blocks at the
threshold; its emergency override is
`~/.local/share/opencode/sol-guard-override.json` (`{"allow": true, "note":
"..."}`). Only counters and timestamps are ever stored — never credentials.

Note: opencode's ChatGPT-plan route talks to `chatgpt.com` directly (like
codex), so the platform's `api.openai.com` credit state does not apply to
Sol-through-opencode work.

## Keep the operator manual specification current

Update the operator manual specification whenever you make a requested wiki change. Make both updates in the same task and follow the specification’s maintenance section for what to record. [Operator manual specification](docs/operator-manual-specification.md)

## Communication conventions with the owner

Explain storage safeguards in plain language. Distinguish checking and locking
the selected data folder from handling old data folders. Do not describe the
retired SC1 migration design as supported behavior or give migration instructions.

GitHub-facing writing (PR bodies, issue comments, commit messages) is written
for a beginning programmer: short sentences, concrete words, no jargon without
an explanation, and enough context that each change answers "what did this do,
why, and how would I know it worked". Err toward explaining more rather than
less (owner directive, December 8, 2026).

## Keep the Android developer README current

`android/README.md` is the entry point for viewing the project in Android Studio, the build and test commands, the architecture and the directory layout. Update it in the same change whenever those facts change. I01 must replace its placeholder toolchain with the tested versions; I02 records the bridge module and runtime. Do not leave stale instructions in it.

## Desktop builds and releases are on demand

Source pushes never build or publish installers. The Distribution workflow runs
only via `workflow_dispatch`: with a `release_version` it builds and validates
both desktop packages and, when `make_release` is set, creates the tagged
GitHub release with the desktop installers (no Android artifacts). A dispatch
without a release version builds a development artifact for validation only.

Only the tiny `installers/BUILD.txt` pointer is version controlled; installer
binaries live on the release and never enter the repository (this keeps LFS and
repo size quotas flat). The current published build is the newest explicit
release. No rolling `beta` channel exists; releases are created only when the
owner asks for one.

The public download URLs documented in `README.md` are compatibility surfaces.
If a URL must change, call it out explicitly in the push or issue closeout so
the project website can be updated.

## Local security reviews

Store security audit findings, working notes, and evidence under
`untracked/security/`. Git ignores this directory. Land remediation and
regression tests with the affected source.

## Spawned agent working rules (December 12, 2026)

Prompts reference this section instead of repeating it. A spawned agent:

- Works only in its own `git worktree` off `origin/master` (or the stated
  base), on branch `issue/NNN-slug`; commits locally as the bot identity
  (`Fedleave Bot <41898282+joshua-guthrie-bot@users.noreply.github.com>`);
  never pushes and never opens PRs — the coordinator reviews, merges into
  the batch, pushes, waits for CI green, and opens the PR.
- Never edits: root `passdown.md`, root `strings.xml`, READMEs, `.github/`,
  or Gradle files. Feature strings go in a per-feature resource file
  (`android/app/src/main/res/values/strings_<feature>.xml`); run lint to
  prove the resource exists.
- Wraps Gradle builds in `/tmp/opencode/build-wait.sh`; uses ONLY
  `/tmp/opencode/emulator-run.sh` for emulator work (serialized queue,
  `ANDROID_SERIAL=emulator-5554`, never adb outside it, never
  `./gradlew --stop`).
- Posts a detailed comment on its issue, writes
  `android/qa/reports/I<NN>.md` and
  `android/implementation/passdowns/I<NN>.md`, and reports strings needed,
  captures, and open questions.
- At most two issue agents run at once; batch PRs at 2–4 small issues.

## Environmental flake registry

Known emulator flakes that reproduce on pristine master live in
`android/qa/flakes.md`. Before re-running a failing test, check the
registry; a recorded flake does not get a fresh master-baseline run per
branch — one baseline per flake, ever.
