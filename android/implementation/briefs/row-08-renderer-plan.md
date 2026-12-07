# Implementation Plan — Row 8 / Issue #16: One shared renderer, three platforms

Owner-approved direction (issue #16, "Specification for approval" comment; owner reply "yes, and the same thing for the image creation"). DeepSeek-only (Sol dormant). This plan is the planner-owned implementation brief for the **8A1 / 8A2** slices plus the byte-parity gate, coder admission, and record gates. It supersedes the "landscape A4" and Qt `QPrinter`/`QSvgRenderer` calendar wording in `android/implementation/briefs/row-08-reports-charts-and-share.md`.

Risk classes for this milestone (per `AGENTS.md` R0–R3):

| Slice | Class | Why |
| --- | --- | --- |
| 8A1 typed result + oracle resolution | **R3** (accounting rules) | Decides which aggregate counts; changes `read_api.py`/`report_data.py` numbers. |
| 8A2 renderer contract (PNG/PDF emitters, atlas) | **R2** (contract) | Byte-determinism is a cross-platform contract. |
| 8A2 packaging (allowlist, console script, setuptools, glyph-atlas data module) | **R3** (packaging) | `prepareBridgePython` allowlist, `pyproject.toml`, release packaging. |
| 8B reachable report routes | R1 (views) / R2 (wiring) | Coder-owned after admission. |
| 8C Share + file access | R2 (UI) / **R3** (file-access policy) | Bounded retention/revocation is planner-owned. |

The **R3 seams below (Section 4.2) are planner-led and I land them myself.** Everything else in 8A1/8A2 that is not an R3 seam is also planner-owned in this slice (the renderer is a contract artifact, not a coder slice).

---

## 0. Grounding facts (do not re-derive)

- Fixture: `android/qa/fixtures/calendar-2026`, tree digest `03e9e1757f73015b356b900703a13a88390e854f274c7bce78bd2f9f00c7aea9`, frozen Today `2026-01-16`, TZ `America/New_York`, `PYTHONHASHSEED=0`, `TZ=America/New_York`, `QT_QPA_PLATFORM=offscreen`, locale `C`.
- Characterization references: `tests/goldens/manifest.json` (15 entries across balance/comparison/month/analytics/calendar families, schema_version 1).
- CLI-surface contract already pinned by `tests/test_report_cli_surface.py` (companion command names, `--outputFile`/`--data-dir`/`--as-of`/`--resolution`/`--overwrite`/`--version`, `UseOrLoseMonthReportGraphic` flags).
- Value-level baselines pinned by `tests/test_charting_baseline.py` (rounding/tick/date/pixel transforms) and `tests/test_usage_and_sick_baseline.py` (cumulative + sick).
- Accounting seams already shared and bridged: `src/useorlose/ledger.py::calculate_balances`, `calculate_use_or_lose`, `calculate_pay_period_activity`, `calculate_daily_activity`, `ensure_automatic_accruals`; `src/useorlose/cross_year.py::resolve_snapshot_from`; `src/useorlose/transaction_effects.py::transaction_is_effective`/`transaction_is_physical_absence`; `src/useorlose/read_api.py::read` + `_snapshot`/`month_view`/`year_over_year`/`balance_series`/`cumulative_usage`/`month_report`.
- Pure computations to reuse as-is: `src/useorlose/usage_comparison.py::cumulative_usage` (returns `CumulativeUsage`, method_version `cumulative-usage-2`), `src/useorlose_analytics/seasonality.py::seasonality_series` (pure; returns rows/series/warnings/transactions).
- Android bridge: `android/app/src/main/java/com/westmouthbay/useorlose/core/CoreBridge.kt` (dispatches `useorlose_probe.call`), `CoreModels.kt` (typed `fromJson`), `android/bridge/src/useorlose_probe.py` (JSON → `read_api.read`), allowlist `android/app/build.gradle.kts` `prepareBridgePython`.

---

## 1. 8A1 — the typed report data model (`src/useorlose/report_data.py`)

### 1.1 One typed result per family

New module `src/useorlose/report_data.py` (pure, stdlib-only, bridgeable). Eight frozen dataclasses, one per family, all constructed from **the resolved snapshot** and **explicit inputs only** (no wall clock, no shelling out, no OS fonts):

```python
# src/useorlose/report_data.py
from dataclasses import dataclass
from typing import Mapping

@dataclass(frozen=True)
class ReportRequest:
    family: str                       # "balance" | "comparison" | "month" | "seasonality"
                                      # | "heatmap" | "lifecycle" | "cumulative" | "calendar"
    year: int | None                  # leave-year id (calendar year for calendar/may be None for YOY)
    month: int | None                 # 1..12
    cutoff: str                       # ISO "today" (the balance/seasonality cutoff); explicit
    category: str | None              # single category
    categories: tuple[str, ...] | None# cumulative multi-select (distinct, absence-only)
    grouping: str | None              # "month" | "weekday" | "pay_period"
    activity: str | None              # "used" | "earned"
    filter_key: str | None            # seasonality/heatmap selection key ("all-used" | "cat:dir")
    first_weekday: int = 6            # 0=Monday..6=Sunday; calendar grid only
    profile: str = "balance-1610"     # or analytics-1610 | month-1920 | calendar-usletter
    renderer_version: str = RENDERER_VERSION   # import from useorlose.render
    assets_version: str = ATLAS_VERSION        # import from useorlose.render.atlas_data
```

The eight results (frozen; fixed field order; every numeric field is a `Decimal` or a 2-decimal string; contributors are transaction-id tuples):

```python
@dataclass(frozen=True)
class BalanceChartResult:     # family "balance"
    title: str
    category: str
    year: int
    points: tuple[tuple[str, str], ...]        # (pay-period end ISO, format_hours(balance))
    y_axis: tuple[int, int]                    # (min, max) resolved ceiling
    y_step: Decimal
    use_or_lose_threshold: Decimal | None      # annual -> Decimal("240"), else None
    warnings: tuple[dict, ...]
    contributors: tuple[str, ...]              # sorted transaction ids used by the series

@dataclass(frozen=True)
class ComparisonResult:       # family "comparison"
    title: str
    category: str
    as_of: str                                  # ISO, resolved (leap-clamped per year)
    points: tuple[tuple[int, str, str], ...]    # (year, comparison date ISO, format_hours)
    y_axis: tuple[int, int]
    y_step: Decimal
    x_label: str

@dataclass(frozen=True)
class MonthResult:            # family "month"
    year: int
    month: int
    title: str
    days: tuple[dict, ...]                      # 42 six-week cells (see 1.3)
    pay_periods: tuple[dict, ...]               # PP number, range, payday, totals, ending balances
    today_balances: tuple[tuple[str, str], ...] # (category full label, format_hours)
    use_or_lose: dict                           # {"annual_carryover", "use_or_lose", "carryover_limit"}
    abbreviations: tuple[tuple[str, str], ...]  # (short, full) from report_labels.CATEGORY_LABELS
    generated_at: str                           # explicit input (pinned); NOT wall clock

@dataclass(frozen=True)
class SeasonalityResult:      # family "seasonality"
    title: str
    grouping: str; category: str; activity: str
    cutoff: str; units: str = "hours"
    columns: tuple[tuple[str, str], ...]
    label_key: str
    series: tuple[tuple[str, str], ...]
    rows: tuple[dict, ...]
    transactions: tuple[dict, ...]              # the selected contributor rows (sorted)
    warnings: tuple[dict, ...]

@dataclass(frozen=True)
class HeatmapResult:          # family "heatmap" (view = "year" | "month")
    title: str
    view: str
    rows: tuple[dict, ...]                      # {"date","weekday","through_today","future_scheduled","full_leave_year","full_day_total","categories"}
    maximum: float

@dataclass(frozen=True)
class LifecycleResult:        # family "lifecycle"
    title: str
    summary: tuple[dict, ...]                   # the seven+ "metric" rows (ordered)
    lots: tuple[dict, ...]                      # comp lots (the _comp_lots sort key, frozen)
    allocations: tuple[dict, ...]
    matured_summary: tuple[dict, ...]
    monthly_overtime_vs_comp: tuple[dict, ...]
    monthly_comp: tuple[dict, ...]
    monthly_credit: tuple[dict, ...]

@dataclass(frozen=True)
class CumulativeResult:       # family "cumulative"
    title: str
    categories: tuple[str, ...]
    points: tuple[dict, ...]                    # per-day running total (364/378 points)
    summary: dict
    transactions: tuple[dict, ...]
    warnings: tuple[dict, ...]

@dataclass(frozen=True)
class CalendarResult:         # family "calendar" (PDF)
    year: int
    month: int
    days: tuple[dict, ...]                      # same six-week cells as MonthResult
    pay_periods: tuple[dict, ...]
    today_balances: tuple[tuple[str, str], ...] # follows cutoff (Today), NOT the balance card's custom date
    projected: tuple[tuple[str, str], ...]
    use_or_lose: dict
    abbreviations: tuple[tuple[str, str], ...]
    first_weekday: int
```

Single entry point and dispatch:

```python
def build_report(files: Mapping[str, Any], request: ReportRequest, *, local_date: str) -> object:
    """Resolve one resolved snapshot from `files` and return the family result.
    Raises ReadApiError on unknown family/bad inputs. Never mutates `files`."""
```

plus eight private builders: `_balance_result`, `_comparison_result`, `_month_result`, `_seasonality_result`, `_heatmap_result`, `_lifecycle_result`, `_cumulative_result`, `_calendar_result`. `build_report` obtains the snapshot once via `read_api._snapshot(files, year)` (for calendar/month/year-over-year it loads per-year ledgers exactly as `read_api` does today) and threads it through.

### 1.2 The three data paths reconciled, and the oracle rulings

Three current data paths produce today's numbers; report_data.py collapses them to one:

| Path | Today reads | Effective predicate | Reconcile action |
| --- | --- | --- | --- |
| **Companion** (`useorlose/charting.py`, `annual_leave_chart/chart.py`, `sick_leave_chart/chart.py`, `yearly_leave_comparison_chart/*`) | `use-or-lose snapshot --json` (resolved cross-year snapshot) + `compare-leave-balances --json`; computes via `calculate_balances` | `transaction_is_effective` (via `calculate_balances`) | **Balance & comparison oracle.** Keep `calculate_balances`; fold the annual/sick y-axis specializations into per-category profile parameters (1.3). |
| **Analytics** (`useorlose_analytics/analytics.py`, `seasonality.py`, `usage_comparison.py`) | `use-or-lose list --json` (raw payload); own `_included`/`_split`/`_time_values` | `_included` (`EXCLUDED_STATUSES` + `void` + `hours>ε`) | **Re-express `analyze_leave_year` tables in report_data.py** on the resolved snapshot with the single `transaction_is_effective` gate. Reuse `seasonality_series` and `cumulative_usage` unchanged. |
| **Month/calendar** (`useorlose_month_report_graphic/report.py`, `read_api.month_view`) | `use-or-lose month --json` + `balance --as-of today --json` + `use-or-lose --json` | `transaction_is_effective` (via `calculate_balances`) | **Month & calendar oracle.** `read_api.month_view` is already the shared input; derive the two balance panels from `calculate_balances`/`calculate_use_or_lose`. |

**Decisive oracle rulings (I rule, do not re-litigate):**

1. **One snapshot.** Every family is computed from `read_api._snapshot(files, year)` (= `cross_year.resolve_snapshot_from`). No family shells out to a CLI subprocess, reads the raw `list` payload, or applies a parallel balance formula. Year-over-year loads each year's ledger with `read_api._load_year`.
2. **One effectiveness predicate.** `transaction_is_effective(row)` (from `transaction_effects.py`) is the single gate; `transaction_is_physical_absence(row)` is the single "absence" gate. The analytics `_included`/`EXCLUDED_STATUSES` logic is retired; its `through_today`/`future_scheduled`/`full_leave_year` split (`_split`/`_time_values`) is re-expressed in report_data.py as `_time_values(rows, cutoff) -> (through_today, future_scheduled, full_leave_year)` over effective rows.
3. **Balance oracle** = `calculate_balances(snapshot, until_date=period_end)` per period (exactly `charting.snapshot_balance_points` today). The annual companion's fixed `Y_MAX=350` + red 240 h use-or-lose line, and the sick companion's `round_up_to_hundred`, become per-category **profile parameters** (below) so the *installed companion output* is preserved while the renderer unifies.
4. **Comparison oracle** = `calculate_balances(ledger, until_date=comparison_date_for_year(as_of, year))`, date clamped per year via `charting.comparison_date_for_year` (≡ `read_api.year_over_year`'s `min(day, last_day)`). Seven approved categories and labels from `charting.COMPARISON_CATEGORY_LABELS`.
5. **Month oracle** = `read_api.month_view` (already shared/desktop+bridge) + `calculate_balances(until_date=today)` for the "As of Today" panel + `calculate_balances(project_until=year_end)`/`calculate_use_or_lose` for the End-of-Year panel. The month PNG carries the **same** resolved cells as the SVG today (`_six_week_days` pads to 42).
6. **Seasonality oracle** = `seasonality_series(resolved_snapshot, grouping=…, category=…, activity=…, cutoff=…)`, **relocated** to `src/useorlose/seasonality.py` (re-export from `useorlose_analytics.seasonality` for the desktop until 8A2 cutover). It already returns rows/series/transactions/warnings/title in fixed order.
7. **Heatmap oracle** = a report_data helper reproducing `analyze_leave_year`'s `heatmap`/`heatmap_series` (year view: one row per day `start..end`; month view: per-month grids) on the resolved snapshot with gate #2. The `read_api.reports` (I13) op is **kept** for the on-screen Summary cards until 8B, but is **not** the chart oracle.
8. **Lifecycle oracle** = a report_data helper reproducing `analyze_leave_year`'s `lifecycle` block + `_comp_lots`/`_comp_lots` matured-lot math (`matured_lots`, `percentage_consumed`, `oldest_lot`, `average_days`) on the resolved snapshot with gate #2.
9. **Cumulative oracle** = `usage_comparison.cumulative_usage(resolved_snapshot, categories)` (per-day, 364 points, planned rows flagged `UNRESOLVED_RECORDED_STATUS`, FMLA/overtime excluded). The `read_api.cumulative_usage` op (per-transaction points) is **superseded** for the chart and left intact for backward compatibility.
10. **Calendar PDF oracle** = `read_api.month_view` + the month layout; the PDF balance summary follows **Today** (`local_date`), never the balance card's custom date (T-CAL-SHARE-01).

**T-REP-SUM-01 aggregate (8/12/20 h) ruling:** "Through Today" = sum of effective, category-`annual`, `used` (physical-absence) rows with `date <= cutoff`; "Leave-year total" = same set with `date <= year_end`; denied rows contribute 0 (gate #2). This is exactly `_time_values` over effective annual-absence rows, which fixes I13.

### 1.3 Fixed output ordering, rounding, and label language

- **Single formatter:** `format_hours(value: Decimal) -> str` = `str(value.quantize(Decimal("0.01")))` (two decimals, trailing zeros kept) — the issue-#26 directive already pinned in `charting.format_hours`. report_data imports it; the month report's `_fmt` (strip-trailing / blank-near-zero) is retired for *new* families; month panel uses `format_hours` for balances and a `format_hours_signed` (`+`/`-` prefix) for earned/used cells. Intentional-difference note: tiny non-zero values now render `0.00`/`+0.00` instead of blank — recorded under the definition-equivalence gate, not the math gate.
- **Single label source:** new `src/useorlose/report_labels.py` exports `CATEGORY_LABELS: dict[str, tuple[str, str]]` = `{category: (short_code, full_name)}` **merged from** `useorlose_month_report_graphic/report.py::CATEGORY_LABELS` (authoritative short+full), with `useorlose/read_api.py::_DISPLAY_CATEGORY_LABELS` re-exporting the short codes and `charting.COMPARISON_CATEGORY_LABELS` re-exporting the full names. The seven approved comparison categories: `annual`→"Annual Leave", `sick`→"Sick Leave", `overtime`→"Overtime Worked", `credit`→"Credit Hours", `comp`→"Comp Time", `travel_comp`→"Travel Comp", `time_off_award`→"Time-Off Award".
- **Fixed orderings** (each pinned and asserted in tests):
  - Balance/comparison points: pay-period order (balance) / ascending year (comparison).
  - Seasonality rows: month buckets in calendar order, weekday buckets Monday→Sunday, pay-period buckets by `pay_period_number`; `transactions` sorted `(date, transaction_id)`.
  - Heatmap rows: ascending date (year view); months ascending, days ascending (month view).
  - Lifecycle `summary`: the seven metric rows in `analyze_leave_year`'s existing `lifecycle_rows` order, then the two comp-net rows, then the five credit rows, then the two credit-net rows (preserve the exact 2026-12-07 order).
  - Cumulative points: ascending date.
  - `contributors`/`transactions`: sorted `(date, id)`.
- **Balance/comparison per-category axis policy** (the only place per-category logic survives):
  - `annual`: `y_max = 350`, `y_step = 50`, `use_or_lose_threshold = 240` (red line).
  - `sick`: `y_max = round_up_to_hundred(max)`, `y_step = max(50, (y_max - 0) // 5)`.
  - `credit`, `comp`, `travel_comp`, `time_off_award`: `y_max = max(10, round_up_to_nearest_ten(max))`, `y_step = y_tick_step(y_max)`, no threshold.
  - comparison (all seven): `y_max` from the resolved `y_axis.max` (compare-leave-balances), `y_step = comparison_y_tick_step(y_max)`.

### 1.4 Acceptance for 8A1

Close 8A1 when `tests/test_report_data.py` asserts, against `android/qa/fixtures/calendar-2026` and the analytics-history/YOY/lifecycle fixtures, that every family result matches the characterization-reference values in `tests/goldens/manifest.json` (and the acceptance numbers in `acceptance-tests.md`: Jan 13 = 8 h / Jan 16 = 2 h / 92 h Jan 24 / 90 h Today; YOY 19 h Feb 29 2024 / 28 h Feb 28 2025; cumulative 17 h annual / 19 h annual+sick; lifecycle seven views; seasonality 17 h January in four entries; history totals 10/52/94 and July 55 h). JSON goldens are written by a new `tools/capture_report_results.py` (sorted keys, no wall clock) under `tests/goldens/results/`.

---

## 2. 8A2 — the pure-standard-library renderer (`src/useorlose/render/`)

### 2.1 Module layout

```
src/useorlose/render/
  __init__.py        # RENDERER_VERSION = "1"; re-export render_png, render_calendar_pdf, PROFILE_BY_NAME
  profiles.py        # Profile(name, format, width, height_policy, palette, fonts, layout) + the four fixed profiles
  atlas.py           # Atlas: load committed atlas_data, glyph(text)->bitmap, text advance/measure, .notdef box fallback
  atlas_data.py      # COMMITTED versioned glyph bitmaps + codepoint map + ATLAS_VERSION (generated by tools/render_atlas.py)
  primitives.py      # indexed framebuffer + integer primitives: fill_rect, frame_rect, hline, vline, line, diamond,
                     #   blit_glyph, text() with anchor; hit-region recorder
  png_writer.py      # write_png(width, height, palette, index_rows) -> bytes  (struct/zlib.crc32/zlib.adler32, stored DEFLATE)
  pdf_writer.py      # write_pdf(...) -> bytes  (objects, xref, content stream; standard base fonts)
  calendar_pdf.py    # build_calendar_pdf(result, profile, assets_version, renderer_version) -> bytes
                     #   + render_calendar_pdf(files, year, month, *, local_date, first_weekday, profile) -> bytes
  layouts/
    __init__.py
    balance.py       # balance + comparison (replicates charting/companion geometry + style)
    analytics.py     # seasonality (horizontal bars), heatmap-year, heatmap-month, lifecycle, cumulative
    month.py         # month report (replicates the 1920x1080 SVG/PNG layout)
    calendar.py      # US Letter landscape calendar PDF content stream
```

Version constants: `RENDERER_VERSION = "1"` in `__init__.py`; `ATLAS_VERSION = "1"` in `atlas_data.py`. Both are explicit parity inputs (Section 3).

### 2.2 PNG engine and canonical writer

- **Framebuffer** (`primitives.py`): `class Framebuffer(width, height, palette: tuple[tuple[int,int,int], ...])` holding a bytearray `index_rows` (one index per pixel). All primitives take **integer** coordinates and round float geometry once, deterministically (round-half-up, matching `charting`'s `round()`). Fixed palette per profile (the existing hex constants: `BACKGROUND #FFFFFF`, `TEXT #000000`, `BORDER #808080`, `GRID_MAJOR #8F8F8F`, `GRID_MINOR #A9A9A9`, `BLUE #4F81BD`, `RED #C0504D`, the month report's table of fills/strokes, and the heatmap alpha ramp precomputed as discrete palette entries). **No antialiasing** on the export path (Qt/Pillow antialiasing is a characterization difference, not a parity promise); text is the committed atlas bitmap, not vector.
- **Hit-region contract** (`primitives.py::HitRegion(key: str, rect: tuple[int,int,int,int])`): the renderer returns `tuple[HitRegion, ...]` in image coordinates for interactive families (balance, comparison, seasonality, both heatmaps, lifecycle, cumulative). Keys are the row/date/point identities from the typed result (e.g. `date=2026-01-13`, `period_end=2026-01-24`, `metric=…`, `year=2024`). The typed result already carries the key→contributor-id mapping, so display can invert the transform and open entries without a second calculation. Month graphic and calendar PDF return no hit regions (static artifacts); the month *view* retains `read_api.month_view` day cells for taps.
- **Canonical PNG writer** (`png_writer.py::write_png(width, height, palette, index_rows) -> bytes`):
  - PNG signature; IHDR (bit depth 8, color type 3 indexed, no interlace); PLTE (palette); IDAT; IEND.
  - IDAT data = **manually framed DEFLATE stored blocks**: for each ≤65535-byte run emit `[0x00|0x01 final]`, 2-byte `LEN`, 2-byte `~LEN`, raw bytes. The raw deflate stream is `zlib.adler32`-checksummed for the zlib wrapper (`0x78 0x01` header + raw stored blocks + big-endian adler32). Chunk CRCs via `binascii.crc32` (== `zlib.crc32`).
  - Deterministic because stored blocks avoid zlib-version dependence on the *compression*; only `adler32`/`crc32` (stable) are used. Expected size ~2 MiB at 1920×1080 (1 byte/pixel indexed). Record encode time/memory/file size in the prototype report (Section 5).
- **Glyph atlas** (`tools/render_atlas.py` → commits `src/useorlose/render/atlas_data.py`):
  - Font: **DejaVu Sans** (regular + bold), SIL OFL 1.1 (redistributable); Liberation Sans (SIL OFL, metric-compatible with Arial) is the documented fallback if glyph metrics must match the Qt/Arial reference more closely. Decisive: DejaVu Sans.
  - `tools/render_atlas.py` uses Pillow **at build time only** (Pillow stays a `dev`/`build` dependency; it never appears on the generation path). It rasterizes each frozen codepoint at each frozen point size (e.g. 8, 9, 11, 13, 15, 16, 17, 18, 21, 22, 24, 32, 50 pt scaled to profile) to a monochrome bitmap, and emits `atlas_data.py` containing `GLYPHS: dict[(size, weight, codepoint), bytes]`, `ADVANCES`, `ATLAS_VERSION`, and a `FROZEN_CODEPOINTS` tuple.
  - **Frozen codepoints** = the union of the printable ASCII set (` `..`~`) plus `—` (U+2014), `’` (U+2019), `·` (U+00B7), `≤`, and every code point present in `report_labels.CATEGORY_LABELS` values, the month titles, day/month names, and the legend strings. The tool refuses to commit if a new label introduces an unmapped codepoint (fails with a named-codepoint error). `.notdef` = hollow box.
  - `atlas.py::text(text, size, weight) -> list[glyph rows]` returns blittable rows and advances; `measure(text, size, weight) -> (width, height)` for the layout geometry. Rotated labels (balance/comparison x-axis) are pre-rotated glyph blits via a 90° transform in `atlas.py`.

### 2.3 Fixed profiles (`profiles.py`)

```python
@dataclass(frozen=True)
class Profile:
    name: str
    format: str              # "PNG" | "PDF"
    width: int
    height_policy: str       # "fixed" | "heatmap-year" | "heatmap-month" | "bars"
    palette: tuple[tuple[int,int,int], ...]
    page: str | None         # "US Letter landscape" for PDF

PROFILES = {
  "balance-1610":    Profile("balance-1610", "PNG", 1610, "fixed",   BALANCE_PALETTE, None),   # 1610x1180
  "analytics-1610":  Profile("analytics-1610", "PNG", 1610, "bars",  ANALYTICS_PALETTE, None), # 1610x1000; heatmaps dynamic height
  "month-1920":      Profile("month-1920", "PNG", 1920, "fixed",     MONTH_PALETTE, None),     # 1920x1080
  "calendar-usletter": Profile("calendar-usletter", "PDF", 792, "fixed", (), "US Letter landscape"), # MediaBox [0 0 792 612]
}
```

The phone always uses `balance-1610`/`analytics-1610`/`month-1920`/`calendar-usletter` (device-independent); the desktop keeps the supported `--resolution` flags but the byte-parity contract is only asserted at the named profiles.

### 2.4 Layout definitions (`layouts/`)

Each layout file is a pure function `draw(fb: Framebuffer, result: <FamilyResult>, profile: Profile, atlas: Atlas) -> tuple[HitRegion, ...]`, replicating the existing geometry with integer coordinates and the fixed palette:

- `balance.py::draw_balance` — replicate `charting.render_balance_chart` + `chart_style.draw_historical_and_future_line` (solid past / dashed future, cutoff = `local_date`), the annual red 240 line, the rotated ISO-date x labels, diamonds. `draw_comparison` replicates `render_comparison_chart` (catmull-rom smoothing, diamonds, rotated year labels, x-label "year").
- `analytics.py::draw_horizontal_bars` (seasonality + lifecycle summary) — replicate `charts.render_horizontal_bar_chart` (6 grid lines, 0.08 padding, series colors `SERIES_COLORS`, value labels). `draw_heatmap_year` / `draw_heatmap_month` replicate `render_heatmap` / `render_monthly_heatmap` (week-day rows/columns, Monday-first weekday labels, `future_scheduled` red "F", alpha ramp as discrete palette entries). `draw_cumulative` replicates `render_cumulative_usage`.
- `month.py::draw_month` — replicate `useorlose_month_report_graphic/report.py::render_png` at 1920×1080 (six-week grid, pay-period side panel, "As of Today" + use-or-lose panel, abbreviations panel, marker legend). The generation stamp `generated_at` is an explicit `MonthResult.generated_at` input (pinned `2026-01-16 00:00`), never `datetime.now()`.
- `calendar.py::draw_calendar_pdf` — emits the US Letter landscape content stream: the same six-week grid + pay-period tables + "As of Today" balances + year-end figures + full abbreviations legend, on a `[0 0 792 612]` MediaBox. Text via standard base fonts (Helvetica/Helvetica-Bold/Courier for tabular numbers), pinned metadata (`/Producer` and `/CreationDate` fixed to `renderer_version`, never wall-clock).

### 2.5 `calendar-pdf` CLI command surface (additive only)

New typer subcommand registered in `src/useorlose/cli.py` (desktop only; the pure function `render_calendar_pdf` is what the Android bridge calls):

```
use-or-lose calendar-pdf --year 2026 --month 1 [--outputFile use-or-lose-2026-01.pdf]
                         [--data-dir PATH] [--first-weekday 6] [--today 2026-01-16]
```

- `--year` int required; `--month` int 1..12 required; `--outputFile` default `use-or-lose-{year}-{month:02d}.pdf` (matches T-CAL-SHARE-01 and the existing desktop `save_pdf` default); `--data-dir` as elsewhere; `--first-weekday` int 0..6 default **6 (Sunday)** to match the desktop month graphic reference; `--today` ISO explicit cutoff (defaults to system date for interactive use, pinned in tests).
- Additive only: no existing companion flag/command changes. The command writes exactly `render_calendar_pdf(...)` bytes. Desktop `MainWindow.save_pdf` copies the generated file and `print_month` hands it to the OS queue; `_print_document`/`_print_job` (QPrinter+QSvgRenderer) are **retired**. `tests/test_gui_print_formatting.py` drops the A4 parametrization and pins US Letter.

---

## 3. Byte-parity verification

**Parity statement.** For identical (typed result + profile + `renderer_version` + `assets_version`), the PNG and PDF bytes are identical across Linux, Windows, x86_64, and arm64. The renderer takes only these four inputs plus the frozen atlas; screen size, DPI, orientation, theme, host locale, and wall clock never enter.

**The equivalence contract (definition-equivalence gate, net #2).** Byte equality with the *old* Pillow/Qt/SVG outputs is **not** required. `tests/goldens/manifest.json` entries remain characterization references; after 8A2 each migrated family is compared to its reference by **content and layout**, not bytes:
- Decode both PNGs with Pillow **in the test harness only** (Pillow is already a `dev` dependency; it never runs on the generation path). Compare: dimensions, palette membership, axis tick values (probe at the tick label bounding boxes), title text presence, and data-point pixel colors at the recorded hit-region rects.
- Record intentional differences (antialiasing→none, `0.00` vs blank, font metrics, stored-DEFLATE size) in `tests/goldens/renderer/differences.md`, separately from any math change.

**Byte goldens (net #4) after 8A2.** The shared renderer's deterministic output on the pinned fixture becomes the byte golden. A new `tools/capture_renderer_goldens.py` writes `tests/goldens/renderer/manifest.json` with, per entry: `{id, family, profile, request, renderer_version, assets_version, typed_result_sha256, sha256, size, dimensions}`. The `typed_result_sha256` pins the 8A1 result so "identical bytes from equally-wrong data" cannot pass.

**Fixtures and the cross-platform matrix.**

| Family | Fixture(s) | Profile | Notes |
| --- | --- | --- | --- |
| balance (6) | `calendar-2026` | balance-1610 | annual red line + fixed 350; sick round-up-hundred |
| comparison (7) | YOY synthetic (2024 open 20, 2025 open 30, Feb 29/28) | balance-1610 | leap-day clamping, non-leap-before-leap |
| seasonality | `calendar-2026` (17 h Jan, four entries) + analytics-history (10/52/94) | analytics-1610 | month/weekday/pay-period, all-used |
| heatmap year+month | `calendar-2026` + 27-period Monday-start variant + empty year | analytics-1610 | 364/378 dated cells |
| lifecycle | `test_comp_lifecycle_reconciles_and_uses_matured_lots_only` fixture | analytics-1610 | seven views + lots/allocations |
| cumulative | `calendar-2026` + 2 h sick + FMLA excluded | analytics-1610 | 17 h annual / 19 h annual+sick |
| month | `calendar-2026` Jan + a dense month | month-1920 | 1920×1080 |
| calendar PDF | `calendar-2026` Jan (Today Jan 16) + another month | calendar-usletter | `use-or-lose-2026-01.pdf`, MediaBox [0 0 792 612] |

**Proving identical bytes:** run the real Linux and Windows desktop generators (and `use-or-lose calendar-pdf`) and the packaged Android bridge on an x86_64 emulator and arm64 handset, offline. Capture the bridge-encoded PNG/PDF bytes, the original bytes backing any preview/viewer, and the offered `image/png`/`application/pdf` bytes through a receiver's content URI (before any third-party conversion). `cmp`/`Path.read_bytes()` equality against the desktop output; record SHA-256 + byte length + dimensions + case/fixture/request + renderer/asset versions + candidate + platform + ABI. Repeat at distinct device densities/font scales and after reload, zoom, rotation. A screenshot, a copied common golden, or matching pixels in a differently-encoded file is **not** a pass.

---

## 4. Coder admission

Branch: **`issue/16-shared-renderer`** (per `AGENTS.md` naming; bot-authored, PR to `master` only after CI green and my review).

### 4.1 The coder may start immediately (before my sign-off)

These are regression-net 1–3 and test-harness work that does not decide accounting, contract, or packaging:

1. **Fixtures** — extend `android/qa/fixtures/` (via `build_calendar_fixture.py` and a new analytics-history fixture builder) for: analytics-history 10/52/94, the YOY 2024/2025 synthetic, the lifecycle fixture, and the dense-month fixture. Do not hand-edit generated files; regenerate the fixture manifest + tree digests.
2. **Value/CLI-surface tests** — new `tests/test_report_cli_surface.py` additions asserting the additive `use-or-lose calendar-pdf --help` surface (`--year`, `--month`, `--outputFile`, `--data-dir`, `--first-weekday`, `--today`) and that every existing companion `--help` surface is unchanged; `tests/test_gui_print_formatting.py` update to pin US Letter (drop A4).
3. **Definition-equivalence harness** — `tests/renderer_equivalence.py` skeleton that decodes a PNG (Pillow, test-only) and diffs dimensions/palette/ticks/hit-region pixels against a characterization reference, plus `tools/capture_report_results.py` for the typed-result JSON goldens.
4. **Byte-parity driver skeleton** — `bridge/tests/row08_host_bridge.py` (mirrors `row06_host_bridge.py`) that, once the renderer + allowlist land, runs `render_png`/`render_calendar_pdf` in Chaquopy host mode and asserts SHA-256 against the desktop output.
5. **CLI-surface stub only** — the argparse/typer *surface* for `calendar-pdf` with the exact flags above and a `raise NotImplementedError` body (so `--help` tests pass; the body is mine).

### 4.2 R3 seams I own and land myself (coder must not touch)

1. **Accounting oracle** — every ruling in Section 1.2, the `report_data.py` implementation, the `seasonality.py` relocation to `src/useorlose/`, the `read_api.py` label re-export, and any change to `ledger.py`/`cross_year.py`/`transaction_effects.py` predicates.
2. **Renderer contract** — `src/useorlose/render/` PNG/PDF writers, framebuffer, atlas loader, layout definitions, `calendar_pdf.py`. (Coder writes the *tests*, not the implementation.)
3. **Glyph atlas production** — `tools/render_atlas.py`, the committed `atlas_data.py`, the frozen codepoint set, `ATLAS_VERSION`.
4. **Packaging** — `android/app/build.gradle.kts` `prepareBridgePython` allowlist additions (`report_data.py`, `report_labels.py`, `seasonality.py`, `usage_comparison.py`, `render/**` minus `atlas_data.py`? no — include `render/*.py` including `atlas_data.py`), `pyproject.toml` `[project.scripts]` (the `calendar-pdf` subcommand needs no new console script, but `[tool.setuptools.packages.find]` `include` must add `useorlose.render*`), and the `useorlose/cli.py` subcommand registration.
5. **Storage/file-access policy** (8C) — bounded retention/revocation of shared PNG/PDF copies.

The coder's branch merges after I land 8A1+8A2 and record the admission brief; the coder then builds 8B/8C against the admitted contract.

---

## 5. Records (QA / review / passdown / owner gates)

**QA evidence required before I approve any candidate:**
- `tests/test_report_data.py` (8A1 values) + `tests/test_charting_baseline.py` + `tests/test_usage_and_sick_baseline.py` + `tests/test_report_cli_surface.py` green on Linux **and** Windows CI.
- `tests/goldens/renderer/manifest.json` byte goldens with `typed_result_sha256` cross-checks; `tests/goldens/results/*.json` typed-result goldens.
- `tests/renderer_equivalence.py` definition-equivalence diff against `tests/goldens/manifest.json` references, with `tests/goldens/renderer/differences.md` listing only intentional differences.
- The parity matrix (Linux/Windows desktop + x86_64 emulator + arm64 handset, offline) with SHA-256/byte-length/dimensions per case.

**Independent code review:** I review each coder candidate into `android/reviews/code/Ixx.md` with stable finding IDs (`Ixx-NN`), severity, evidence, and one of Pass/Fail/Blocked. R3 seams are landed by me, not reviewed as coder candidates.

**Passdown:** dated sections in `android/specification/passdowns/` and the root `passdown.md` recording the oracle rulings (Section 1.2), the renderer/atlas versions, the byte goldens, and any intentional visual differences vs. the characterization references.

**Owner sign-off points (gate the Android screens):**
1. **After the 8A2 prototype** — the owner reviews actual report screens and sample exports (balance plot, dense Month graphic, US Letter calendar PDF) before any 8B presentation wiring; the method approval in issue #16 is **not** approval of reference images. Freeze the approved visuals, fixtures, size/timing budgets, and byte comparisons here.
2. **Before 8B/8C admission** — the owner signs off the pinned fixtures and byte comparisons; only then do I admit live presentation wiring per family.
3. **Shared-PNG/PDF release gate** — the owner closes Row 8 only when the byte-parity matrix passes and `T-CAL-SHARE-01`/`T-REP-*` pass on an emulator + handset, including "share the same month twice, open the first attachment after the second share and chooser close", cancellation, render-failure/Retry, long-content overflow, and "no report or share action changes the ledger bytes".

**Milestone exit:** 8A1 + 8A2 + byte goldens land; desktop companions/Analytics/month graphic/calendar PDF cut over to the shared bytes (Qt PNG re-encode and `QPrinter`/`QSvgRenderer` calendar path retired); `chart/{year}/{category}` route, `ChartScreen`, and the single-category launcher are deleted at cutover; the wiki manuals (`docs/operator-manual-specification.md` maintenance rules) are corrected in the same change.
