# Row 8 · Tap wiring — interactive taps over the merged hit-region seam

Planner-owned admission brief. The coder implements **the interactive tap layer**
over the landed `render_png_hit_regions` seam (PR #47, merged as `560f7ac`) for
the report charts that already display a shared-renderer PNG. This is the
"wire taps when the seam arrives" close-out of
`row-08-8b-8c-admission.md` §1.3 + Open question Q1, and the §2.4 source-entry
links + §2.5 Back contract.

- **Binds to** tree `6d1a59d` (master, December 9, 2026) — includes the
  hit-region seam (#47), the YoY seven-category swap (#48), the PPL wording
  (#49), and the day-tile fixes (#50).
- **Governed by** `row-08-8b-8c-admission.md` (§1.3 hit regions, §2.4 source
  entries, §2.5 Back, §5 test matrix, Q1), `row-08-reports-charts-and-share.md`,
  `row-08-renderer-plan.md` (§1.3, §2.3), and checkpoint
  `android/specification/passdowns/43-row-08-hit-region-seam-2026-12-08.md`.
- **Risk classes** (unchanged policy; no R3 in this slice):

  | Piece | Class | Who |
  | --- | --- | --- |
  | Tap surface + selection/Back/highlight UI | R1 (views) | coder |
  | Bridge wiring (`renderHitRegions`, `history`) + mapping | R2 (wiring) | coder |
  | Key→contributor mapping + display-transform contract | R2 (contract) | planner-pinned here; coder implements |
  | Renderer / `report_data` / hit-region surface / storage | R2/R3 | planner-owned; coder must not touch |

There is **no planner-owned Python change in this slice** — the seam is landed
and the mapping uses only already-bridged reads (`renderHitRegions`, `history`,
`reports`). The coder implements against the pinned contract below.

---

## 0. What is already landed (consume, do not re-derive)

- `src/useorlose/render/__init__.py` — `render_png_hit_regions(payload) ->
  list[{key, x0, y0, x1, y1}]` (the exact geometry of the rendered bytes; one
  draw path feeds both `render_png` and the hit regions).
- `android/bridge/src/useorlose_probe.py` — `render_artifact` with
  `"format": "png_hit_regions"` → `{"result": {"regions": [...]}}`.
- `android/app/src/main/java/com/westmouthbay/useorlose/core/CoreModels.kt` —
  `HitRegion(key, x0, y0, x1, y1)` and `RenderedHitRegions(regions)`.
- `android/app/src/main/java/com/westmouthbay/useorlose/core/CoreBridge.kt` —
  `CoreRead.renderHitRegions(request) -> RenderedHitRegions` (forces
  `operation=render_artifact`, `format=png_hit_regions`; caller supplies the
  `payload`). Also already available: `CoreRead.history` (the effective-entry
  rows), `CoreRead.reports` (leave-year `start`/`end`).
- `android/app/src/main/java/com/westmouthbay/useorlose/calendar/ReportChartViewModel.kt`
  + `ReportChartScreen.kt` — the shared 8B viewer: one typed result
  (`ReportResultEnvelope`, `result` is a raw `JSONObject`) + one shared PNG
  displayed by `ReportPng` via `Image` + `ContentScale.FillWidth` +
  `fillMaxWidth()` (uniform scale, top-aligned in a scroll column, no crop).
- Goldens: `tests/goldens/renderer/hit_regions/{manifest,balance-annual,
  heatmap-year,heatmap-month}.json` (canonical sorted-key JSON) and the bridge
  parity harness (`RendererByteParityTest` already compares the packaged subset
  against them).

**Region keys and coordinates (from checkpoint 43, pinned):**

- Schema: `{key: str, x0, y0, x1, y1: int}`; bridge returns the same list under
  `result.regions`.
- Coordinates: top-left origin, y increasing downward, integer rect
  `(x0, y0, x1, y1)` **inclusive on both ends**, in the exact space the PNG
  bytes use. No normalization — the consumer applies only its display transform.
- Per-family keys: balance `period_end=<ISO>`, comparison `year=<int>`,
  seasonality `<label_key>=<label>` (e.g. `month=Jan 2026`, `weekday=Monday`,
  `pay_period=<n>`), lifecycle `metric=<label>`, heatmap year/month `date=<ISO>`,
  cumulative `date=<ISO>`. Month graphic returns no regions.
- Region order = draw order = typed-result order (balance = pay-period order,
  heatmap-year/cumulative = ascending date). The `report_result` `result` object
  is a valid superset for the `png_hit_regions` payload — pass it through.
- Golden SHA-256s (canonical sorted-key JSON): balance-annual
  `18031a644b524848b747d30460e330b9bc00ed7ccc843a8e5833ef8e0c98f5df` (26),
  heatmap-year
  `4a91456979b9805657937ca336afb8b452cc3c290e13d0fb75f886a970b75cea` (364),
  heatmap-month
  `a555e01f21391e52b34b5b9a10569512dccfd023f5d0a1a8a4b195413d9397cd` (396).

---

## 1. Tap surface per family (pinned)

The tap layer is a **read-only overlay on the displayed PNG**. Only the report
charts that actually render a shared PNG get taps. In this tree that is exactly
the five `ReportChartScreen` families; comparison, Summary, Month and Calendar
do **not** display a PNG and are not wired here.

| Family | Screen | Gets taps in this slice | Tap action |
| --- | --- | --- | --- |
| balance | `BalanceReportScreen` | ✅ | select the point (`period_end=<ISO>`), open its contributor entries |
| seasonality | `SeasonalityReportScreen` | ✅ | select the bar row (`<label_key>=<label>`), open its bucket's entries |
| heatmap-year | `HeatmapReportScreen` (view `year`) | ✅ | select the cell (`date=<ISO>`), open that date's entries |
| heatmap-month | `HeatmapReportScreen` (view `month`) | ✅ | select the cell; **out-of-leave-year cells are a no-op** |
| lifecycle | `LifecycleReportScreen` | ✅ | select the metric (`metric=<label>`), open its lot/allocation detail where available |
| cumulative | `CumulativeReportScreen` | ✅ | select the point (`date=<ISO>`), open that date's entries |
| comparison | (no PNG; `YearOverYearScreen` is the table-only screen) | ❌ | — (mapping pinned in §2 for when the comparison chart is displayed; no display surface today) |
| month / calendar | static artifacts | ❌ | — (no regions) |

A tap **never** changes a selector, never re-renders the PNG, and never writes
the ledger (`T-REP-*` "no ledger writes" applies). It only sets the selected
region and opens the read-only entries list.

---

## 2. Key → contributor mapping (pinned)

### 2.1 The entries screen (one shared read-only list)

One new read-only composable `ReportEntriesScreen` lists the contributor rows in
the **effective-entry layout** (the `DayEntry` shape already in `CoreModels.kt`:
`id` internal and never shown; `date`, `category`, `direction`, `hours`,
`status`, `source`, `description`), sorted `(date, id)`. No correction, no
deletion, no ledger writes. The row model is `DayEntry`; `HistoryRow` (from
`CoreRead.history`) is mapped to `DayEntry` by copying the matching fields and
dropping `kind`/`effective`/`editable` (only `effective == true` rows are kept).

### 2.2 Per-family resolution (the exact mapping)

The worker resolves a tapped key to a `List<DayEntry>` and **never recomputes
report values or hit geometry**. It only (a) maps the key to a typed-result
identity, (b) selects already-present contributor rows from the typed result,
or (c) reads `CoreRead.history`/`CoreRead.reports` for the rows the typed result
does not carry. The typed result `result` is the `ReportResultEnvelope.result`
`JSONObject`.

| Family | Key | Typed-result identity | Contributor rows |
| --- | --- | --- | --- |
| balance | `period_end=<ISO>` | `result.points[]` (tuple `[period_end, hours]`) | **Series list.** `result.contributors` is one flat id tuple for the whole series (not per-point), so every point opens the same list: `CoreRead.history` over the selected leave year, filtered to `effective == true` **and** `category == result.category`. |
| comparison | `year=<int>` | `result.points[]` (tuple `[year, date, hours]`) | **Forward contract only** (no display surface this slice): `CoreRead.history` over that year's leave-year range. |
| seasonality | `<label_key>=<label>` | the `result.rows[]` entry with `row[label_key] == label` | Filter the already-present `result.transactions` (full rows) to that bucket, per §2.3. |
| heatmap (year + month) | `date=<ISO>` | the `result.rows[]` entry with `row.date == date` | `CoreRead.history` over the single day `[date, date]`, `effective == true`. **No matching `rows` entry ⇒ the region is a no-op** (this is exactly the heatmap-month out-of-leave-year cells). |
| lifecycle | `metric=<label>` | `result.summary[]` with `row.metric == label` | `result.allocations` (comp disposal events, full rows) when the metric is one of `Comp Earned`, `Comp Used`, `Comp Paid Out`, `Comp Forfeited`, `Comp Expired`; otherwise the metric has no lot/allocation detail and the tap only selects (highlight) with an empty entries list. |
| cumulative | `date=<ISO>` | `result.points[]` with `row.date == date` | Filter the already-present `result.transactions` (full rows) to `date == <iso>`. |

The `history` scope's leave-year bounds come from `CoreRead.reports(snapshot,
year, localDate)` (`start`/`end`), the same I13 read; the `snapshot` is already
open in `ReportChartViewModel`.

### 2.3 Seasonality bucket filter (no value recompute)

The typed result carries the selected transactions (`result.transactions`,
full rows, sorted `(date, transaction_id)`) but not a per-bucket split, so the
worker filters them by the tapped bucket using the row's own identity fields:

- `month=<label>`: the matching `rows[]` entry has `month_key` `"YYYY-MM"`;
  keep transactions whose `date` starts with that prefix.
- `weekday=<label>`: keep transactions whose `date` weekday equals the label
  (Monday-first, matching `calendar.day_name` order).
- `pay_period=<n>`: the matching `rows[]` entry has `start_date`/`end_date`;
  keep transactions with `start_date <= date <= end_date`.

The `pay_period` key carries the integer `n` stringified; match
`row["pay_period"].toString() == n`. This is pure membership selection over
already-selected rows — it reuses the typed result, not the `seasonality_series`
math.

### 2.4 No-contributor handling

- A key that maps to a real typed-result identity but yields zero rows (e.g. a
  zero-activity heatmap day inside the leave year, or an empty seasonality
  bucket) still selects the region and shows the entries screen with its
  explicit empty state — never "unavailable".
- A key with **no** typed-result identity (heatmap-month out-of-leave-year
  cells; comparison in this slice) is a **no-op**: not selectable, no
  navigation.

---

## 3. Display transform (pinned)

The rendered bitmap is displayed by `ReportPng` via `Image` +
`ContentScale.FillWidth` + `fillMaxWidth()` — a **uniform** scale that fills the
composable width, no crop, top-aligned in the scroll column. The inverse is a
single scale factor:

```
scale = displayedWidthPx / bitmap.width       // bitmap.width == PNG width
pngX  = (tapOffsetX - imageOffsetX) / scale   // offsets are 0 in this layout
pngY  = (tapOffsetY - imageOffsetY) / scale
```

- `bitmap.width`/`bitmap.height` are the PNG's native dims (the region space).
- `displayedWidthPx` comes from `Modifier.onSizeChanged` on the `Image`
  (measured pixel size); `tapOffset` comes from `Modifier.pointerInput` +
  `detectTapGestures` in the `Image`'s local coordinates (already image-relative,
  so no extra offset in this layout).
- Hit-test a region **inclusive** on both ends, top-left origin:

```
region contains (pngX, pngY)  ⟺  x0 <= pngX <= x1  &&  y0 <= pngY <= y1
```

**Forbidden.** The worker must **not** re-render the PNG at native size, must
**not** re-derive the plot geometry (no `x_positions`/`y_to_px`, no per-family
layout math), and must **not** compute any second geometry path. The single
uniform `FillWidth` scale is the only allowed inverse. (The portrait year-heatmap
is displayed as one scaled image by the current 8B layout; taps still map
correctly through this same transform. Scroll/zoom re-layout of the year heatmap
is §1.3/spec portrait-heatmap work and is **not** part of this slice.)

---

## 4. Selection state and Back (pinned)

- `ReportChartUiState` gains `regions: List<HitRegion>`, `selectedKey: String?`,
  `entries: List<DayEntry>`, and `entriesVisible: Boolean`. These live in the
  report's `ReportChartViewModel`/state holder and survive configuration change,
  rotation, and Back from the entries screen.
- `begin` additionally calls `CoreRead.renderHitRegions(payload)` with the same
  payload the PNG render used (family/profile/renderer_version/assets_version/
  result from the envelope) and stores `regions`. A stale-generation response is
  discarded exactly like the PNG (reuse the existing `latestRequest` guard).
- `onRegionTapped(key)` resolves the entries per §2.2, then sets `selectedKey`
  and `entriesVisible`. `dismissEntries()` hides the entries list but **keeps
  `selectedKey`**, so Back returns to the chart with the selection intact.
- `ReportChartScreen` renders `ReportEntriesScreen` when `entriesVisible`
  (arrow Back and system `BackHandler` both call `dismissEntries`). Back from
  entries → chart keeps the selected region (`T-REP-SEA-01`, `T-REP-HEAT-01`,
  `T-REP-LIFE-01`, `T-REP-CUM-01`, `T-REP-HISTORY-01`, §2.5).
- **Highlight semantics:** a tagged overlay is fine — draw a semi-transparent
  border/fill `Box` over the selected region's display rect (region PNG rect ×
  inverse transform → display rect), tagged `report_selected_region`. The worker
  must **not** re-draw the chart or re-render the PNG. No selection is drawn
  before the first tap.

---

## 5. Test matrix (pinned to §5 of the admission brief and §2.6 numbers)

### JVM (`app/src/test`) — pure, no device

| File | Pins |
| --- | --- |
| `calendar/ReportTapMappingTest.kt` (new) | The §2.2 mapping with **canned region lists + typed results**: load the hit-region goldens (`balance-annual` 26 / `heatmap-year` 364 / `heatmap-month` 396) and canned `result` JSON; assert key→identity resolution, the seasonality bucket filter (month/weekday/pay_period), the cumulative date filter, balance→`category`-scoped history scope, heatmap out-of-leave-year ⇒ no-op, lifecycle comp-metric ⇒ allocations / non-comp ⇒ empty. No device. |
| `calendar/ReportHitTestTest.kt` (new) | The §3 transform + hit-test: given bitmap dims (1610×1180, 1610×1000) and a composable pixel width, compute `scale`, map a tap point to PNG coords, assert inclusive-rect containment and `regionAt` selection, and assert the empty/no-match outcome. No device, no Compose. |
| `calendar/ReportChartViewModelTest.kt` (extend) | `begin` now also requests `renderHitRegions`; selection state (`selectedKey`) survives `dismissEntries` (Back); stale-region response discarded (existing `latestRequest` guard). The `RecordingBridge` already implements `renderHitRegions` — extend it to record the payload and return canned regions. |

### Instrumented (`app/src/androidTest`) — device behavior

| File | Pins |
| --- | --- |
| `calendar/ReportTapTest.kt` (new) | Walk each tap surface (balance, seasonality, heatmap-year, heatmap-month, lifecycle, cumulative): tap a region → `ReportEntriesScreen` opens with the expected entries → arrow Back returns with `report_selected_region` present. Hash the ledger before/after and assert unchanged bytes. |

Acceptance numbers that belong to taps (§2.6): seasonality Jan annual = **17 h
in four dated entries** (`T-REP-SEA-01`); heatmap **Jan 13 = 8 h** with its
source record (`T-REP-HEAT-01`); lifecycle comp lots/allocations
(`T-REP-LIFE-01`); cumulative **Jul 13 → its exact entry** (`T-REP-HISTORY-01`,
55 h running total); balance Jan 24 = **92 h annual / 24 h sick**
(`T-REP-CHART-01`, `period_end=2026-01-24`).

---

## 6. Scope exclusions (pinned)

1. **Desktop Qt cutover** stays a separate planner work item (checkpoint 43 item
   5; milestone-exit checklist item 5). Not this slice; do not ask the coder.
2. **Stale-label test plumbing rides this slice.** The three instrumented files
   still waiting for the 8B "Monthly usage"→"Month report" rename —
   `CalendarScreenTest.kt`, `NavMenuWalkthroughTest.kt`,
   `BottomControlsStayAboveSystemNavTest.kt` (6 wait strings total) — ride this
   slice as test-health plumbing (a mechanical label rename, no behavior
   change). They must be fixed here because they block the same Android CI
   check the new `ReportTapTest` lands in.
3. The `reports/expand/{family}/{year}` route, portrait year-heatmap
   scroll/zoom, the comparison chart display, and the Summary typed adapter
   (Q4) are **not** in this slice (recorded separately).

---

## 7. Records and gates

- **QA evidence before approval:** the new/extended JVM tests green
  (`ReportTapMappingTest`, `ReportHitTestTest`, `ReportChartViewModelTest`), the
  existing `RendererByteParityTest` still green, `:app:lintDebug` and
  `:app:testDebugUnitTest` green, and `ReportTapTest` green on the local AVD
  (Gradle daemon stopped first; disable `com.android.bluetooth` per the
  December 9 note). Every tap test hashes the ledger before/after and asserts
  unchanged bytes.
- **Independent review:** the planner reviews the candidate into
  `android/reviews/code/Ixx.md` (stable `Ixx-NN` IDs, severity, evidence, one of
  Pass/Fail/Blocked). The key→contributor mapping and display-transform contract
  are planner-pinned here and reviewed as contract adherence, not re-litigated.
- **Passdown:** dated sections in `android/specification/passdowns/` and the root
  `passdown.md` recording the tap surface, the per-family mapping, the
  display-transform contract, and the stale-label plumbing.
- **Owner sign-off:** the owner closes Row 8 only when the byte-parity matrix
  and `T-REP-*`/`T-CAL-SHARE-01` pass on an emulator + handset (unchanged from
  the admission brief §6). Taps are part of that close-out, not a separate gate.
