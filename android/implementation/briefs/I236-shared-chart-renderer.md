# I236 · Share the remaining chart companion and renderer helpers

[#236](https://github.com/joshua-guthrie/use-or-lose/issues/236) ·
CDR BLT-002/003 / roadmap 28c · **R1** for two bounded extractions within
existing interfaces. Governing base: `origin/release/1.4.1` at
`799e0c4f675bd7f6ce6a1d8af8256e81d5b7875b`, checked with `git ls-remote
origin release/1.4.1` before creating the brief worktree. Target
`release/1.4.1`. No new dependencies, class or class-relationship
changes, accounting, storage, security, packaging, or release changes.

### Sequence and dependencies

1. **A — standalone companions.** Take this checkpoint first. Keep the
   standalone Pillow commands; do not route them through Qt or the
   atlas renderer.
2. **B — shared renderer text.** Keep this diff and its checks separate
   from A. The issue's prerequisites are met: #214 / PR #241 merged
   2026-12-27 (`48082062685d4f3168a1250abd0aa3a6667cf5cf`); CORE-006
   (#221) / PR #256 merged 2026-12-28 15:53:01Z at the governing base.
   The [recorded 1.4.1 sequencing note](https://github.com/joshua-guthrie/use-or-lose/issues/236#issuecomment-8108140316)
   also puts B after #223. Its PR #253 was still open when checked, so
   A can start now; hold B until #223 lands. Integrate the then-current
   release tip before B and rerun acceptance on the integrated candidate.
   Keep the original revision as the parity oracle; a changed oracle
   requires planner review, not an updated golden.

### Exact write allowlist

| Checkpoint | Path | Authorized change |
| --- | --- | --- |
| A | `src/useorlose/standalone_balance_chart.py` (new) | Common command setup, snapshot adapter and identical Pillow support functions specified below. |
| A | `src/annual_leave_chart/chart.py` | Delegate duplicated work to the common functions. Retain annual entry point, layout and JSON. |
| A | `src/sick_leave_chart/chart.py` | Same delegation. Retain sick entry point, layout and JSON. |
| A | `tests/test_standalone_balance_companions.py` (new) | Contract, failure and base-vs-candidate companion captures. |
| B | `src/useorlose/render/_month_text.py` (new) | The four common month text helpers only. |
| B | `src/useorlose/render/layouts/month.py` | Import and use the four helpers in the atlas PNG layout. |
| B | `src/useorlose/render/calendar_pdf.py` | Import and use the same helpers in the calendar PDF layout; retain existing private name `_wrap` for tests. |
| B | `tests/test_shared_month_render_text.py` (new) | Text edge cases and base-vs-candidate artifact/region byte checks. |
| A/B | `android/qa/reports/I236.md` (new) | Candidate-bound gate receipts and parity evidence, appended by checkpoint. |
| A/B | `android/implementation/passdowns/I236.md` (new) | Checkpoint state and remaining work. |

`android/reviews/code/I236.md` is reserved for independent review, not
coder-writable. All other files are read-only, including existing tests,
fixtures/goldens, GUI callers, render entry points, profiles, atlas,
bridge/Kotlin, companion `__main__.py` files, build metadata, installer
maps, READMEs, root passdown, resources, CI and Gradle.

**File-disjointness verified (2026-12-28):** `gh pr list --repo
joshua-guthrie/use-or-lose --state open` returned only #253.
`gh pr view 253 --repo joshua-guthrie/use-or-lose --json headRefOid,files`
showed `8588c0c42db78564b3a314e0806217803ba66aff`. Its files are
`src/useorlose_gui/main_window.py`, `src/useorlose_gui/calendar_print_export.py`,
`src/useorlose_gui/calendar_report_panels.py`, `tests/test_calendar_window_splits.py`,
the I223 brief, QA, passdown and review, and the four
`assets/github/pull-requests/0251/calendar-window-{before,after}.{mmd,png}`
assets. The intersection with this allowlist is empty. Recheck the full
open-PR file lists before each checkpoint starts; stop for planner
re-scope if any path overlaps.

### A · Design and compatibility contract

- Extract common parser/validation/path preparation as
  `_parse_chart_args(description, base_width, default_data_dir, infer_year)`,
  returning `(year, output_path, resolution, data_dir)`. Keep validation
  order, `expanduser`, and the original point at which `main` makes the
  output path absolute. Share `get_default_data_dir`, `infer_leave_year`,
  `find_useorlose_app`, `run_useorlose` and `get_leave_year_data`. Keep
  thin per-command bindings where needed: `infer_leave_year` supplies
  that chart's `date.today` (call only after the no-files check);
  discovery supplies the original command name; the subprocess adapter
  accepts the caller's finder; the snapshot adapter accepts its runner
  and default-directory resolver. Keep old local names and call
  signatures so the existing discovery, date and snapshot substitution
  tests run unchanged. Preserve sibling/bundle/PATH search order,
  diagnostic wording (including which companion is missing its backend),
  data folder fallback and readable-year fallback. Do not switch to a
  different default-directory or backend adapter.
- Share the identical `decimal_hours`, `format_hours`, `pay_period_end_date`,
  `load_font`, `rotated_label`, `draw_diamond` and `x_positions` operations
  (pass plot bounds to the last one; keep the current chart-level
  signatures). Use the same font candidate order and fallback, glyph
  padding/rotation, colors and numeric operations. Companion decimal
  display is not renderer hour rounding. Keep `ChartDimensions`,
  `annual_balance_points`, `sick_leave_balance_points`, `y_to_px` and
  both `render` layouts separate. Keep `snapshot_balance_points`, the
  sick opening/peak calculation and `round_up_to_hundred`, the annual
  240 h threshold and 0–350 h axis, all grid/drawing order, and the
  `export_file` call and error path unchanged. The CLI request remains
  `use-or-lose snapshot --year YEAR --json --data-dir PATH` once per run.
- Published commands stay `AnnualLeaveChartForTheYear` and
  `SickLeaveChartForTheYear` (same names with `.exe` on Windows); source
  equivalents stay `python -m annual_leave_chart` and
  `python -m sick_leave_chart`. Both accept required `--outputFile PATH`,
  optional `--year YEAR` (current leave year, otherwise latest readable
  year per existing logic), `--resolution PIXELS` (positive integer,
  default 1610; height `int(width * (1180 / 1610))`), `--data-dir PATH`
  (the companion's existing `LOCALAPPDATA/useorlose` or home
  `AppData/Local/useorlose` on Windows; `XDG_DATA_HOME/useorlose` or
  home `.local/share/useorlose` elsewhere), plus `-h` / `--help`.
  Preserve case-insensitive
  `.png` suffix validation. The image name is the caller's exact
  `--outputFile` basename (no generated default, rename or sidecar);
  leave the published `examples/annual-leave-chart-sample.png` and
  `examples/sick-leave-chart-sample.png` names/assets unchanged.
- Success still saves one PNG and prints one two-space-indented JSON
  object and newline to stdout, exit 0. In order: `ok` (`true`), `agent`
  (`Annual Leave Chart for the Year` / `Sick Leave Chart for the Year`),
  `source_of_truth` (`useorlose`), `product` (`annual-leave-chart-png` /
  `sick-leave-chart-png`), `year`, `leave_year_start`, `leave_year_end`,
  `point_count`, `warnings`, `resolution_pixels`, `image_dimensions`
  (`width`, `height`), `y_axis` (`min`, `max`), `use_or_lose_hours`
  (annual, integer 240) or `max_sick_leave_balance` (sick, decimal
  string), `output_png` (absolute path), and ordered `points` with
  `pay_period_end` and `annual_balance_hours` or `sick_balance_hours`
  (decimal strings). Preserve errors, exit status and output streams;
  failed requests must not print a success object.

### B · Design and byte contract

Extract only `_month_name`, `_format_generated`, `_wrap` and
`_entry_parts` from `layouts/month.py` and `calendar_pdf.py` into
`render/_month_text.py`. Reuse their existing logic: locale month name,
literal-space timestamp split with `00:00` fallback and invalid ISO
date returned unchanged, whitespace wrapping capped at two lines
(do not split oversized words), and short category label plus signed
balance-effect display. Preserve evaluation order in the entry helper
if needed to keep each caller's behavior. Keep the imports package-local
and free of Pillow, Qt, and new dependencies. `render/*.py` is already
copied into Chaquopy by `prepareBridgePython`; do not change Gradle.
Do **not** merge the two `_fmt` functions: the month PNG has a signed
path and can show a minus where the PDF balance-table helper displays
an absolute value. Do not change pay-period text, PDF encoding/metadata,
wrapping widths, fonts, geometry, hit-region code or caller layout.

### Backward-compatibility risk assessment

A can break scripts even if charts still look right: option spelling,
diagnostics, JSON field order, PNG encoding or the chosen executable can
change. Preserve them with real command/snapshot tests and same-host
raw captures (Pillow fonts and encoder are host inputs, not portable
goldens). B can shift text or change PDF bytes without changing data
or image dimensions. Require complete byte equality and ordered hit
regions; a pixel similarity or equal totals is not a substitute. A
helper that cannot pass parity stays separate. If preserving parity
requires a new layout, interface, or a change outside the allowlist,
stop and ask the owner; no such change is approved by this brief.

### Fixtures and acceptance

Use these pinned trees under `android/qa/fixtures/` with the adjacent
`.manifest.json` files, verifying the input file hashes and tree digests:

| Fixture | Tree SHA-256 | Use |
| --- | --- | --- |
| `calendar-2026/` | `03e9e1757f73015b356b900703a13a88390e854f274c7bce78bd2f9f00c7aea9` | Both companion charts; shared January PNG/PDF; renderer/region matrix. |
| `dense-month-fixture/dense-month/` | `3ace148e2c472087616f773c5152ff519dac8ed9f71914548a2ed0958f7bbcc8` | Additional January PNG/PDF coverage of dense entries. |
| `yoy-fixture/yoy-comparison/` | `ab8beff3e6ee21df073f77c5ca54e9db92eeb8dabd139a93342eaa59ee243b76` | Existing renderer matrix for comparison charts. |

Use `2026-01-16`, `America/New_York`, `LC_ALL=C` unless a case explicitly
selects another day. Use existing committed fixtures. If regeneration
is needed, use only `.venv/bin/python android/qa/fixtures/build_calendar_fixture.py
--oracle-revision 799e0c4f675bd7f6ce6a1d8af8256e81d5b7875b
--only <calendar|dense-month|yoy> --output-dir <empty-scratch-dir>`
(one invocation per family); require pinned input bytes before use.
Never hand-edit generated files or update fixtures/goldens to pass.

| Issue done criterion | Acceptance case and expected evidence |
| --- | --- |
| Consolidate common standalone work without breaking the commands, options, image names or output contract. | **A1:** Both executable names resolve in the candidate's editable environment; `--help` still advertises the same options. Existing source smoke tests and discovery tests stay green. In `test_standalone_balance_companions.py`, capture the real base `python -m useorlose snapshot --year 2026 --json --data-dir PATH` once (scratch copy of Calendar), then have both revisions consume those same raw bytes through a scratch sibling `use-or-lose` executable on Linux that asserts/logs the exact argv. Require one request per success; run each revision's actual parser, point adapters and PNG writer in separate subprocesses, freezing the chart module's `date.today()` to `2026-01-16`. Run each chart with explicit year/data-dir and `--resolution 900`, then without `--year`, `--data-dir`, or `--resolution` using a private `XDG_DATA_HOME/useorlose` copy. Exercise an uppercase `.PNG` and a basename with spaces. Use the same output path per before/after pair, save bytes then unlink before the second run. Compare exit code, stdout/stderr and raw PNG bytes; require the requested filename only, dimensions 900×659 and 1610×1180 respectively, 26 ordered points and the JSON contract above. Record base/candidate PNG hashes and host Pillow/font versions in QA. |
| Do not break failed requests or executable discovery. | **A2:** Through the same before/after driver compare help (same command name/`argv[0]`), missing `--outputFile`, bad suffix, nonpositive width, backend nonzero exit, malformed backend JSON and non-snapshot JSON. Require the same status/stdout/stderr, no success JSON or output image on failure; argument errors must not invoke the backend. Existing `test_chart_use_or_lose_discovery.py` cases pin sibling/bundle/PATH, year inference, snapshot and font behavior; add missing-backend diagnostic coverage for the two distinct names if not otherwise covered. |
| Separately share text helpers only where byte checks agree; do not force different layouts together. | **B1:** Check helper outputs independently: empty/whitespace-only wrap, exact fit, third-line discard, oversized word, ordinary/date-only/invalid generated stamp, and positive/negative/zero signed entry text. Test code must not derive its expected text by calling a second importer of the same new helper. Compare raw base/candidate PNGs and PDFs as specified below, keeping caller layouts intact. |
| Keep output and hit regions stable, including the shared Android caller. | **B2:** Compare every existing manifest entry and region fixture using the focused gates below. For both month profiles check empty ordered regions from both `render_png_hit_regions` and `render_png_with_hit_regions`; require its combined PNG is the same raw PNG as the PNG-only path. Android JVM renderer parity must pass and connected Month Report PNG share and Calendar PDF share must still produce the same shared bytes. No layout/region version bumps. |

#### A2 amendment · I236-05 (planner-approved, 2026-12-28)

For stdout from `--help` on both companion commands, require exactly
one `Official project website: https://www.westmouthbay.com/UseOrLose-application/`
line in the `799e0c4f` archive and exactly one
`Official project website: https://useorloseapp.com/` line in the
candidate. The new line is pinned to the value from owner-approved
[#233 / PR #263](https://github.com/joshua-guthrie/use-or-lose/pull/263)
in the integrated release tip `1a275b8178902d47d10133582c88f348e7bfa2d9`.
Replace that one complete line in the expected stdout, in place, then
compare every byte, including line endings. Do not derive the expected
new address from the candidate. Exit status, stderr, the checks for
no image and no backend call on help, every other A2 case, and all
A1/B1/B2 checks are unchanged. Keep using the `799e0c4f` archive in
the gate commands below.

This is a correction to the parity expectation, not permission to
change a product interface or skip a gate. The owner already approved
the website change in #233; I236 adds no website change against the
release tip. Only the existing allowlisted
`tests/test_standalone_balance_companions.py::test_a2_failure_mode_parity`
comparison and its test helper need updating. No scope expansion (as
was needed for I236-01), risk class change, or further owner decision
is needed. Rerun the A and B suites against the approved archive and
the full desktop check, then submit the frozen candidate and QA to
independent review.

**B1 artifact oracle:** in `test_shared_month_render_text.py`, run the
same small worker in separate Python subprocesses with `PYTHONPATH`
set to the archived base `src` or candidate `src` (not both); check
that `useorlose.render.__file__` resolves under the requested tree.
Use `build_report` with `ReportRequest(family="month", year=2026,
month=1, cutoff="2026-01-16")` and that local date for both January
fixtures, `result_payload` with `month-1920` and `month-3840`, and
`render_png`. Also compare `render_calendar(..., format="png")` at
the standard profile and `render_calendar_pdf` (calendar US Letter
landscape). On Calendar also compare trailing January 2027 PDF
(`year=2026, month=1, calendar_year=2027, local_date="2027-01-05"`).
Collect raw artifacts in scratch, compare bytes, report SHA-256/size,
and retain no generated artifacts in git. These are before/after
comparisons for each format, not PNG-versus-PDF equality.

For the pinned Calendar January matrix, the committed
`tests/goldens/renderer/manifest.json` (file SHA-256
`a5f9822fe9ee9b6e763aa2c9aa37b891d9165f26725d4ab578fa0d1eca483fa7`)
requires:

| ID | SHA-256 | Bytes |
| --- | --- | ---: |
| `month-2026-01` | `c4dc039285f29dedff0fd98aa4f308e5118277cd9a57e91c43548479e16924dd` | 2074966 |
| `month-2026-01-hi` | `d97c42b8cb0f15d2e221493484fe6e2b8011a835e229ded9636c4c60f4139dd6` | 8297321 |
| `calendar-pdf` | `6046b9053e2a5b802023f79c0d55cf3c2bd1411a46a96fb4d282b2e50065ce77` | 16742 |

The planner also measured these dense-month outputs on the governing
base. Keep the raw comparison as well as these independent receipts:

| Artifact | SHA-256 | Bytes |
| --- | --- | ---: |
| `month-1920` PNG | `f77980b5b1c8554ab4908152443790560a92a0c0970f1adae83b65e3951c1de2` | 2074966 |
| `month-3840` PNG | `1ffe33d5372b32469d1d6123392486cf81213bf38e9b7e534fdc5c7407149971` | 8297321 |
| Calendar PDF | `695f5ae053306ed801fa3842d26e6b7e354ce10f143da9d291661ce3a5c63ed2` | 18306 |

`tests/renderer_equivalence.py` uses the non-writing
`tools/capture_renderer_goldens.py::build_manifest`; require all
entries (including unrelated charts, high-res variants, and pay-period
PNG/PDF) to match hash, size, dimensions and, where present, typed-result
hash. `tests/test_renderer_hit_regions.py` checks the pinned ordered
regions under `tests/goldens/renderer/hit_regions/` (manifest SHA-256
`09db6b6376371434155f13922f8bb7986bebf8d029fc9d248c36cc5f9764f39b`);
the Android JVM suite uses `tests/goldens/results/*.json` (manifest
SHA-256 `3f3de7080514c620e223c3756291e1ffb0b1fabcce85d923cd3e60a8428accce`).

### Gate commands and evidence

Run from candidate root using its Python 3.13 editable `.[dev]` venv.
New tests may make the two-source captures opt-in via `I236_BASE_SRC`
for regular CI, but when set, assert the selected source in each
subprocess and do not skip the parity cases. Keep the contract/helper
tests that do not need the base runnable without that variable.

```bash
set -euo pipefail
umask 022
root="$PWD"
scratch=$(mktemp -d /tmp/opencode/i236-qa.XXXXXX)
mkdir -m 700 "$scratch"/{base,cache,config,data,state,runtime,tmp}
export XDG_CACHE_HOME="$scratch/cache" XDG_CONFIG_HOME="$scratch/config"
export XDG_DATA_HOME="$scratch/data" XDG_STATE_HOME="$scratch/state"
export XDG_RUNTIME_DIR="$scratch/runtime" TMPDIR="$scratch/tmp"
export QT_QPA_PLATFORM=offscreen LC_ALL=C TZ=America/New_York
export PATH="$root/.venv/bin:$PATH"
git archive 799e0c4f675bd7f6ce6a1d8af8256e81d5b7875b src | tar -x -C "$scratch/base"
export I236_BASE_SRC="$scratch/base/src"

# A (repeat on the integrated A+B candidate)
.venv/bin/AnnualLeaveChartForTheYear --help
.venv/bin/SickLeaveChartForTheYear --help
.venv/bin/python -m pytest -q tests/test_standalone_balance_companions.py \
  tests/test_chart_use_or_lose_discovery.py tests/test_companion_apps_smoke.py \
  tests/test_usage_and_sick_baseline.py tests/test_project_identity.py
# B (after #223 lands)
.venv/bin/python -m pytest -q tests/test_shared_month_render_text.py \
  tests/renderer_equivalence.py tests/test_renderer_hit_regions.py \
  tests/test_calendar_pdf_text_encoding.py tests/test_pay_period_layout.py
unset I236_BASE_SRC
make PYTHON=.venv/bin/python check
git diff --check

# Run at A and on the integrated A+B candidate.
(
  cd android
  export JAVA_HOME=/usr/lib/jvm/java-21-openjdk-amd64 ANDROID_HOME="$HOME/Android/Sdk"
  export PATH="$root/.venv/bin:$ANDROID_HOME/platform-tools:$PATH"
  # Host bridge tests spawn literal "python". If absent, supply a scratch
  # Python 3.13 shim as in I221; do not edit Gradle or system paths.
  if ! command -v python >/dev/null; then
    mkdir -m 700 "$scratch/bin"
    ln -s /usr/bin/python3 "$scratch/bin/python"
    export PATH="$scratch/bin:$PATH"
  fi
  python -c 'import sys; assert sys.version_info[:2] == (3, 13)'
  /tmp/opencode/build-wait.sh ./gradlew :app:testDebugUnitTest :app:assembleDebug :app:lintDebug
)
```

Use disk-backed scratch/TMPDIR with room for Gradle rather than a full
`/tmp` tmpfs. See [I221 host notes](../../qa/reports/I221.md#environment-notes-for-future-workers)
and [flake registry](../../qa/flakes.md) before retrying. The Android
gate must end `BUILD SUCCESSFUL`. A changes desktop-only code: no
connected tests. B changes Python bundled into Android even though
there are no Kotlin changes: run the targeted connected gate below
with the same Android environment from `android/`. Use only the
serialized emulator wrapper; no raw `adb`, nested build-wait wrapper
or `gradlew --stop`.

```bash
ANDROID_SERIAL=emulator-5554 /tmp/opencode/emulator-run.sh ./gradlew \
  :app:connectedDebugAndroidTest \
  '-Pandroid.testInstrumentationRunnerArguments.class=com.westmouthbay.useorlose.calendar.MonthReportShareTest#zMonthReportSharePngWritesTheSharedRendererBytes,com.westmouthbay.useorlose.calendar.CalendarShareTest#calendarShareProducesTheDesktopCalendarPdfBytes'
```

Planner baseline observation at the governing base: 61 passed across
`test_chart_use_or_lose_discovery.py`, `test_companion_apps_smoke.py`,
`test_usage_and_sick_baseline.py`, `renderer_equivalence.py`,
`test_renderer_hit_regions.py`, and `test_pay_period_layout.py` on
Linux with the host Python 3.13 venv. No candidate tests or Android
builds have been run for this brief. Freeze the candidate before
checking; record source/base SHAs, allowlist diff, fixture/toolchain
identities, commands, receipts, hashes and any missing checks in
I236 QA. Require independent review with a candidate-bound verdict
and linked passing QA per
[07.02](../../specification/chapters/07-organization/07-02-multi-model-development-workflow.md).
No open owner design question within this scope; #223 is a sequencing
gate for B, not permission to change its files.
