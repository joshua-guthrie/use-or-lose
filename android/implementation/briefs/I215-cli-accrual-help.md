# I215 · Clarify the CLI's starting annual accrual rate

## Assignment

[#215](https://github.com/joshua-guthrie/use-or-lose/issues/215) ·
[#199](https://github.com/joshua-guthrie/use-or-lose/issues/199) audit C2, C3
and matching W7 examples · December 28, 2026. **R0: design approved for the
implementation checkpoint below.** This is a
mechanical copy edit, not a decision about anyone's leave rate or a change
to the app's calculations. Target `release/1.4.1`. Use one CLI checkpoint.
Carry the wiki check in the #206 documentation
wave without closing #215 early.

**Governing base and specification revision:** `origin/release/1.4.1` at
`a68862e3f753bd84536c3446c7077a2f3c449af5`, verified with
`git ls-remote origin release/1.4.1` before creating the brief worktree.
The #205 prerequisite is satisfied: [PR #240](https://github.com/joshua-guthrie/use-or-lose/pull/240)
merged December 27, and `git merge-base --is-ancestor
798b758d88ee3c3cd35aeb706142103dfa5583ef` against the governing base exited 0.
Read these sources at that base:

1. `AGENTS.md` (GitHub identity, spawned-agent and wiki maintenance rules);
   `docs/ARCHITECTURE.md` (CLI entry point and compatibility policy).
2. `android/README.md`, `android/specification/orchestration.md`, and
   `android/specification/chapters/07-organization/07-02-multi-model-development-workflow.md`
   (workflow, risk and review).
3. `src/useorlose/__main__.py`, `src/useorlose/cli.py` (the `help` command),
   `src/useorlose/cli_app.py` (`HELP_TEXT` and its use by Typer), and
   `src/useorlose/commands/data.py` (`init`, `annual_accrual` option and the
   later `6.0 if annual_accrual is None else annual_accrual` fallback).
4. `docs/DEVELOPMENT.md`, `Makefile`, `.github/workflows/ci.yml` (local and
   CI checks); `docs/operator-manual-specification.md` (“Owner-requested wiki
   edits” and “Publication checks,” especially 6 and 7).

**Baseline and scope confirmation:** At the governing base, `HELP_TEXT` has
one `--annual-accrual` default line (`cli_app.py:82`) and the example reason
(`cli_app.py:131`). Verified that `use-or-lose help` and `use-or-lose
--help` display both old phrases from that same string; changing it is not
two independent edits. The second C2
entry is `init`'s `annual_accrual` option help at `commands/data.py:159`.
Confirmed by running `python -m useorlose init --help` with the pinned
source: the option reads “Manual annual accrual hours per period
(default 6).” The audit also names both files. Do not try to reach the
second entry by changing command registration or rewriting help at runtime.
On December 28, 2026, the coordinator confirmed the second source path,
limited strictly to the `help=` value for this option. The two source
edits below supersede the one-file draft.

No ledger, emulator, clock or new test fixture is required for the CLI
checkpoint. The help invocations use the candidate source. The MCP check
also uses the existing parity fixture. Base file SHA-256 digests
(`sha256sum`):

| Input | SHA-256 |
| --- | --- |
| `src/useorlose/cli_app.py` | `0d65af57b157197e8a40ff2f3380f18ca1a898c753f14e77751cf485b3d9189a` |
| `src/useorlose/commands/data.py` | `ef6a3f3c97418aaaeb6af34544794dd8a0873417a2cc889f311995cbfeb23f6c` |
| `tests/fixtures/mcp-parity.json` | `0b8cea4f09ec1255b554d063406097677dacaabbf509f0dbad5636dab3e17f6c` |

## Exact write allowlist

| Path | Authorized change |
| --- | --- |
| `src/useorlose/cli_app.py` | Implementation checkpoint only: move and replace the `--annual-accrual` help line within `HELP_TEXT` as below and replace the example reason. No other changes. |
| `src/useorlose/commands/data.py` | Implementation checkpoint only: replace the `help=` value on `init`'s `annual_accrual` option with the pinned copy. Preserve `typer.Option(None, ...)` and every other option. No other changes. |
| `tests/fixtures/mcp-parity.json` | Implementation checkpoint only: replace the `fingerprint` value with the exact `fingerprint` emitted by the candidate's production `python -m useorlose.mcp --inventory` command below. Preserve `tool_count: 37`, `parameter_count: 351`, formatting, and every other byte. |
| `android/qa/reports/I215.md` (new, evidence only) | Record the frozen source/base, exact commands, actual results, and the deferred wiki check. |
| `android/implementation/passdowns/I215.md` (new, evidence only) | Record the candidate, integration and the exact dependency for the wiki closeout. |
| `android/reviews/code/I215.md` (new, independent reviewer only) | Record the candidate-bound review and link the QA; not a coder write path. |

Only the first three paths are part of the implementation checkpoint.
Write evidence after the source checkpoint is frozen and checked.
All other paths are read-only, including
this planner-owned brief, all tests and fixtures except the named
fingerprint value, wiki, manual specification,
READMEs, root `passdown.md`, root `strings.xml`, `.github/` and Gradle files.

**Parallel work checked December 28, 2026:** The coordinator confirmed
that neither I215 source path intersects open [PR #257](https://github.com/joshua-guthrie/use-or-lose/pull/257)
(`docs/DEVELOPMENT.md`, Chapter 07.02, and I224 records) or local I236 at
`8851daf4` in `/tmp/opencode/i236`, and that the release tip remained
`a68862e3`. The planner rechecked the PR file list, the I236 branch diff and
the remote tip when updating this brief. I236's separately pending
`CalendarShareTest.kt` change also does not intersect. Recheck the release tip and in-flight paths
before assignment and integration; stop for re-scope on overlap and verify
the integrated candidate if the effective base changes. #216 stays held
and is not in scope. Do not use an emulator for I215. The MCP fixture
also intersects neither PR #257 nor I236 at `8851daf4`.

**MCP parity scope decision (December 28, 2026): option (a).** The planner
authorizes the fingerprint-only refresh; no separate owner approval is
needed for this expectation update. The approved help is also exposed in
MCP as the `use_or_lose_init` tool's annual-accrual parameter help and
schema description. The production report includes both in its digest.
The planner compared the governing-base registry with the registry on the
I215 tree containing implementation `c1a1981e`: these two text fields on
the same parameter were the only changes to the tool records. The tool
set, counts, defaults, and permission classifications did not change.
This follows `I180-R11` in `android/reviews/code/I180.md`. Do not change
the registry, test assertion, or any other expectation. If a fresh report
differs beyond the approved text or the expected digest, stop and return
to the planner rather than refreshing the fixture.

## Rule and acceptance

Use the approved copy below verbatim, apart from source or terminal line
wrapping. Describe 6 hours as the app default for manual setup, not a
personal entitlement or advice. Do not add a years-of-service table.

* In `cli_app.py:HELP_TEXT`, remove the current `--annual-accrual FLOAT`
  line from below the carryover description. Insert its replacement
  immediately after the manual `--pay-periods 26|27` line and before the
  `init --from-year` synopsis. This keeps the manual rate with the command
  that accepts it; carryover rejects manual accrual.

  ```text
        --annual-accrual FLOAT     Annual leave accrual hours per pay period (app default: 6 hours).
                                   Enter the rate your agency confirms.
                                   OPM annual leave fact sheet: https://www.opm.gov/policy-data-oversight/pay-leave/leave-administration/fact-sheets/annual-leave/
  ```

* In `commands/data.py:init`, replace only
  the option's `help=` string with the following (split into adjacent
  Python string literals as needed; preserve `typer.Option(None, ...)`):

  ```text
  Manual annual leave accrual hours per pay period (app default: 6 hours). Enter the rate your agency confirms. OPM annual leave fact sheet: https://www.opm.gov/policy-data-oversight/pay-leave/leave-administration/fact-sheets/annual-leave/
  ```

* In the `HELP_TEXT` `accrual-change` example, replace only the reason
  with `"Updated rate from agency"`. Keep `--hours 6` and the other
  arguments as example inputs.

The official OPM URL above was fetched on December 28. It returned HTTP
200 with the browser user agent in the gate below, at the same URL, with
the heading “Fact Sheet: Annual Leave (General Information).” The host's
stock `curl` user agent returned 403, so use the checked command or open
the page in a browser.

The final sentence of A1 below records the original one-file scope
blocker. The December 28 scope confirmation supersedes that sentence.
Both root and leaf checks are now required to pass.

| Issue done criterion | Acceptance case and expected evidence |
| --- | --- |
| Both help entries say “app default” and ask readers to use the rate their agency confirms. | **I215-A1:** Capture root `--help`, `help`, and `init --help`. The two root renderings show the revised manual `--annual-accrual` entry; `init --help` shows the distinct revised option. All give the same app default of 6 hours and agency instruction. Under the current allowlist, the leaf part of this case cannot pass. |
| The 6-hour change example does not connect the rate to service length. | **I215-A2:** In root `--help` and `help`, the example retains `--hours 6` with `--reason "Updated rate from agency"`. Neither rendering contains `15-year service accrual`. |
| The official OPM link works. | **I215-A3:** The exact, complete URL appears with the annual accrual copy in all three outputs. Fetch that URL and confirm HTTP 200 and the fact-sheet heading. |
| Defaults and calculations do not change. | **I215-A4:** Frozen diff is limited to the approved help strings, the option's placement in the detailed text, and the matching MCP fixture fingerprint. `init`'s `typer.Option(None, ...)`, `6.0` fallback, flag/type and calculations are unchanged. The MCP check below confirms only the approved parameter text changed and both counts stayed the same. The local `make check` and required branch CI pass. |
| Matching wiki reference is updated and checked against the supported build. | **I215-A5 (deferred):** In the #206 wave, compare the affected wiki blocks to help from the installed supported 1.4.1 build containing both help changes. Confirm both default explanations, the agency instruction, the working OPM link, and the neutral example. Link the build, evidence, wiki revision and matching manual-spec revision before #215 closes. |

## Backward-compatibility risk assessment

Compatible if the patch stays within the approved text. Existing commands,
flags, types, defaults, exit codes, JSON, configuration, and stored data do
not change. The MCP parameter's readable description changes, but its
inputs, defaults and access rules do not. No class or class relationship changes; no UML or migration
applies. Human-readable help output does change: a script or wiki capture
that matches the old prose or spacing will need a refresh. No new network
call is made by the app; the link is plain text. The main reader risk is
confusing a starting value with agency guidance or seeing the old wording
in leaf help or the wiki. A1 and A5 check those surfaces separately.

## Gates and handoff

Before freezing the source checkpoint, run this from the repository root
on the candidate tree with the approved source edits in place, using the
worktree's editable `.[dev]` environment:

```bash
set -euo pipefail
report_dir=$(mktemp -d /tmp/opencode/i215-mcp.XXXXXX)
PYTHONPATH="$PWD/src" .venv/bin/python -m useorlose.mcp --inventory \
  > "$report_dir/candidate.json"
.venv/bin/python -c 'import json, sys; r = json.load(sys.stdin); assert (r["tool_count"], r["parameter_count"]) == (37, 351); print(r["fingerprint"])' \
  < "$report_dir/candidate.json"
```

Take the replacement value from that command, not from a hand-entered
digest. Expected old fingerprint:
`8ef194ce94d3b79d279c3b4ea9ceccc5287a7010e2548e9c391c4701e33bc280`.
Expected new fingerprint:
`02acfcb7fe51cb9c5823143f50dbeb7aef91463b31741ed73fd1eeb736a7a331`.
Generate a separate baseline report using the same interpreter and the
governing base's `src` tree, not the candidate imports:

```bash
mkdir "$report_dir/base"
git archive a68862e3f753bd84536c3446c7077a2f3c449af5 src \
  | tar -x -C "$report_dir/base"
PYTHONPATH="$report_dir/base/src" .venv/bin/python -m useorlose.mcp --inventory \
  > "$report_dir/base.json"
```

Compare `tools` in the two JSON reports. Only `help` and
`schema.description` for `use_or_lose_init`'s parameter with `cli_name`
`annual_accrual` may differ; both must match the pinned leaf help. Record
the commands, **old and new fingerprints**, both counts, and the exact
inventory difference in `android/qa/reports/I215.md`. Repeat the candidate
inventory command after freezing and record the tested revision. Preserve
the earlier failed-gate result as history; record the fresh results under
the new candidate.

Use a clean, frozen implementation checkpoint in the
worktree's editable `.[dev]` environment (`python -m venv .venv` and
`.venv/bin/python -m pip install -e '.[dev]'` if not already set up);
use released tooling only. Set `scope_base` to the recorded parent of the
original help commit (`c1a1981e^` on the submitted branch; use the equivalent
parent if the coordinator rebuilds it) to inspect the combined source and
fixture delta. If a brief or evidence commit is
between that parent and the frozen candidate, limit the gate diff to the
three paths below and separately inspect the full release-relative diff
at handoff. Keep the governing SHA separate from `scope_base`. At the
repository root, run:

```bash
set -euo pipefail
umask 022
test -z "$(git status --porcelain)"
base=a68862e3f753bd84536c3446c7077a2f3c449af5
scope_base=$(git rev-parse c1a1981e^)
git show "$base:src/useorlose/cli_app.py" | sha256sum
git show "$base:src/useorlose/commands/data.py" | sha256sum
git show "$base:tests/fixtures/mcp-parity.json" | sha256sum
git diff --check "$scope_base" HEAD
checkpoint=(src/useorlose/cli_app.py src/useorlose/commands/data.py tests/fixtures/mcp-parity.json)
git diff --name-status "$scope_base" HEAD -- "${checkpoint[@]}"
git diff "$scope_base" HEAD -- "${checkpoint[@]}"

qa=$(mktemp -d /tmp/opencode/i215-qa.XXXXXX)
export XDG_DATA_HOME="$qa/data" XDG_CONFIG_HOME="$qa/config" XDG_CACHE_HOME="$qa/cache"
mkdir -m 700 "$XDG_DATA_HOME" "$XDG_CONFIG_HOME" "$XDG_CACHE_HOME"
export QT_QPA_PLATFORM=offscreen
cli=.venv/bin/use-or-lose
COLUMNS=240 NO_COLOR=1 TERM=dumb "$cli" --help > "$qa/root.txt"
COLUMNS=240 NO_COLOR=1 TERM=dumb "$cli" help > "$qa/detail.txt"
COLUMNS=240 NO_COLOR=1 TERM=dumb "$cli" init --help > "$qa/init.txt"

url=https://www.opm.gov/policy-data-oversight/pay-leave/leave-administration/fact-sheets/annual-leave/
curl -fsSL -A 'Mozilla/5.0' --max-time 30 -o "$qa/opm.html" \
  -w '%{http_code} %{url_effective}\n' "$url"
grep -F 'Fact Sheet: Annual Leave (General Information)' "$qa/opm.html"
.venv/bin/python -m pytest -q tests/test_mcp_catalog.py::test_complete_registry_and_parameter_parity
make PYTHON=.venv/bin/python check
```

Expect matching base digests, a clean `diff --check`, three `M` entries
for the authorized checkpoint paths, a single replacement line in the
fixture, and one passing targeted parity test. Inspect the three captures
against A1–A3; ignore terminal
wrapping but check that the URL is complete, the annual option is in the
manual block of detailed help, and the leaf option is independently
correct. `make check` must exit 0 (Ruff format/lint, scoped mypy, pytest).
Keep `umask 022` for the local check to avoid the host permission-test
quirk; `mktemp` and mode 700 keep the XDG directories private. Desktop CI
runs the equivalent checks through `make quality` and its pytest jobs,
plus its other required checks. No local Android, packaging or emulator
run applies to the CLI checkpoint. Required push checks still apply.

**Wiki checkpoint — defer to [#206](https://github.com/joshua-guthrie/use-or-lose/issues/206).**
The [issue sequencing note](https://github.com/joshua-guthrie/use-or-lose/issues/215#issuecomment-8108166058)
calls for one refresh of build-generated help with #206 rather than
hand-editing a transcript. #206 is held, and its planner brief and the
supported build with the corrected help are not yet in hand. The CLI
checkpoint can be verified separately; A5 remains pending.

1. After #206 is released for work, the documentation planner pins the
   wiki base and the installed, supported 1.4.1 build that contains the
   corrected help. Record tag and source SHA, artifact names and digests,
   platform, and installed `use-or-lose --version` for Windows and Linux.
   If the supported build lacks the changes, keep A5 pending; an editable
   checkout or older installed help is not publication evidence.
2. On that build capture `use-or-lose --help`, `use-or-lose help`,
   `use-or-lose init --help` and `use-or-lose accrual-change --help`. Refresh
   the affected generated `init` block in
   [Operator-Manual-CLI-Command-Reference](https://github.com/joshua-guthrie/use-or-lose/wiki/Operator-Manual-CLI-Command-Reference)
   from the actual output. Check the detailed `init` defaults paragraph
   and `accrual-change` example against those captures, and refresh any
   matching root/detailed-help excerpts. Explain that manual setup uses
   the app's starting 6 hours if no rate is entered, and to enter the
   agency-confirmed rate; add the OPM link. In the `accrual-change` prose
   describe an agency-confirmed rate change rather than a service tier.
   Preserve section links and other defaults. For orientation, the
   inspected wiki snapshot `2fccfb0f0573b8f3ed1b103e59ece8018db2380e`
   has the affected sections at lines 77–79, 825 and 882 of
   `Operator-Manual-CLI-Command-Reference.md` (SHA-256
   `7f0dcb2d6c69de052d3eaf640624e5cd1cc417db26928d4dfc5448d2fc2bee8a`);
   locate them by heading on the new wiki base.
3. Follow publication checks 6 and 7 in the manual spec. Compare the
   change to the installed help and run the touched examples only against
   disposable practice data (replace any example folder with a new
   private folder). For the named change, create practice year 2026
   starting `2026-01-11` with `--annual-accrual 4`; then run the documented
   `accrual-change` example with the same `--data-dir` and `--json`. Expect
   exit 0, `action` of `accrual_changed`, previous rate 4, new rate 6,
   and the neutral reason in `accrual_rate_changes`. Check the rendered
   page, exact flags, examples, headings and working OPM link.
4. In the same #206 work item update
   `docs/operator-manual-specification.md`, “Owner-requested wiki edits,”
   with the corrected framing, affected wiki sections, source/build and
   verification record. The coordinator handles publication; record both
   revision links and the comparison evidence on #215 and #206. Check
   both locations before marking A5 complete.

**Draft note for #215 (coordinator, when source lands):** “The CLI help
correction has landed. The command reference still needs a refresh from
the supported build. We’ll check it with #206 and link the updated wiki
and manual specification here before closing this issue.”

The baseline and link were checked for this brief; no implementation
candidate or candidate QA exists yet. Do not claim a complete source pass
without linked `android/qa/reports/I215.md` and a separate, candidate-bound
verdict in `android/reviews/code/I215.md` per
[Chapter 07.02](../../specification/chapters/07-organization/07-02-multi-model-development-workflow.md#review-and-approval).
Recheck release-relative scope with `git diff --name-status
origin/release/1.4.1...HEAD` and `git diff --check
origin/release/1.4.1...HEAD` before handoff. Only the three approved
checkpoint paths, brief and named records may appear. The coder commits locally as
the bot. The coordinator waits for green branch checks before opening a
PR against `release/1.4.1`. The project owner alone approves and merges.
