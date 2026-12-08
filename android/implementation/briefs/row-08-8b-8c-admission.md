# Row 8 · 8B/8C admission — reachable report routes, chart viewer, and Share

Planner-owned admission brief. The coder implements **8B** (the eight reachable
report routes + chart viewer + Back) and **8C** (Month selector + PNG/PDF Share
+ Calendar PDF Share + retention/revocation) against the pinned contract below.

- **Binds to** tree `28400df` (master). 8A1 + 8A2 and the visual-review fixes
  are already merged (`#37`, `#38`); the owner has approved everything and wants
  continuation.
- **Governed by** `row-08-reports-charts-and-share.md` and
  `row-08-renderer-plan.md` (Sections 4–5). This brief supersedes neither; it is
  the slice-level contract that unlocks coder admission for 8B/8C only.
- **Risk classes** (unchanged from the plan, lines 12–13):

  | Slice | Class | Who |
  | --- | --- | --- |
  | 8B reachable report routes + viewer | R1 (views) / R2 (wiring) | coder |
  | 8C Share UI + handoff | R2 (UI) | coder |
  | 8C file-access retention/revocation | **R3** | planner-owned numbers; coder implements |
  | Renderer / `report_data` / packaging / hit-region surface | R2/R3 | planner-owned; coder must not touch |

---

## 0. What is already landed (do not re-derive or re-litigate)

- `src/useorlose/report_data.py` — the eight frozen typed results
  (`balance`, `comparison`, `month`, `seasonality`, `heatmap`, `lifecycle`,
  `cumulative`, `calendar`), `build_report(files, ReportRequest, *, local_date)`,
  `result_to_dict`, `result_payload`, `result_sha256`, and the Section 1.2 oracle
  rulings (one snapshot, one `transaction_is_effective` gate, `_time_values`
  split, per-category axis policy). These are planner decisions; the coder reads
  them, never changes them.
- `src/useorlose/render/` — the pure stdlib renderer: `render_png(payload) ->
  bytes` (families balance/comparison/month/seasonality/heatmap/lifecycle/
  cumulative), `render_calendar_pdf(files, year, month, *, local_date,
  first_weekday, profile) -> bytes` (US Letter landscape, `calendar-usletter`),
  `RENDERER_VERSION = "1"`, `ATLAS_VERSION = "1"`.
- `src/useorlose/report_labels.py` — `CATEGORY_LABELS`, the seven
  `COMPARISON_CATEGORY_LABELS` (`annual`, `sick`, `overtime`, `credit`, `comp`,
  `travel_comp`, `time_off_award`), `short_label`, `full_label`.
- `android/app/build.gradle.kts` `prepareBridgePython` already allowlists
  `report_data.py`, `report_labels.py`, `report_format.py`, `seasonality.py`,
  `usage_comparison.py`, `render/*.py`, `render/layouts/*.py`. The renderer
  **is bridged**; no allowlist change is part of 8B/8C.
- `android/bridge/tests/row08_host_bridge.py` + JVM
  `RendererByteParityTest`/`Row08HostBridge` prove the bridged subset renders
  byte-identical to `tests/goldens/renderer/manifest.json`. (These files are in
  the working tree; the planner commits them — the coder does not edit them.)

**The production bridge seam is not yet wired.** `useorlose_probe.call` only
dispatches `read_api.read`; there is no `report_result`/`render_artifact` op and
no `CoreModels` mapping for the typed results or rendered bytes. Adding that
seam is coder-owned R2 wiring (Section 1) over already-landed pure functions.

---

## 1. Bridge seam the coder adds (R2 wiring; shapes pinned)

Add to `android/bridge/src/useorlose_probe.py` a new dispatch (alongside the
existing `read` path) and to `CoreBridge`/`CoreModels` the matching Kotlin
mapping. These call only the landed pure functions; the coder writes no math.

### 1.1 `report_result` — one typed result per family

Probe request object:

```json
{
  "operation": "report_result",
  "family": "balance|comparison|month|seasonality|heatmap|lifecycle|cumulative",
  "year": 2026,                       // int | null (comparison: null — all years)
  "month": 1,                         // int | null (month/heatmap-month)
  "cutoff": "2026-01-16",             // ISO today (the balance/seasonality cutoff)
  "category": "annual",               // str | null (balance/comparison/seasonality)
  "categories": ["annual", "sick"],   // [str] | null (cumulative; distinct, absence-only)
  "grouping": "month|weekday|pay_period", // | null (seasonality)
  "activity": "used|earned",          // | null (seasonality)
  "filter_key": "all-used",           // str | null (seasonality/heatmap selection key)
  "first_weekday": 6,                 // int 0..6, 0=Monday; calendar grid only
  "profile": "balance-1610|analytics-1610|month-1920"
}
```

Probe builds `ReportRequest(family=family, year=year, month=month,
cutoff=cutoff, category=category, categories=categories, grouping=grouping,
activity=activity, filter_key=filter_key, first_weekday=first_weekday,
profile=profile)`, calls `build_report(files, request, local_date=...)`, and
returns the **success envelope** shaped exactly like `report_data.result_payload`
plus a request echo:

```json
{
  "schema_version": 1,
  "ok": true,
  "result": {
    "family": "balance",
    "profile": "balance-1610",
    "renderer_version": "1",
    "assets_version": "1",
    "result": { "...": "result_to_dict(typed result) ..." },
    "request": { "...": "echo of the request object ..." }
  }
}
```

Errors use the existing `ReadApiError` envelope (`INVALID_REQUEST`,
`UNKNOWN_FAMILY`, `LEAVE_YEAR_NOT_FOUND`, …). `result_sha256` is available
server-side; the bridge may also return it to cross-check selection identity.

### 1.2 `render_artifact` — render PNG or calendar PDF to bytes

Two request shapes; both return base64 bytes under `result.bytes` plus
`result.sha256` (lowercase hex) and `result.size` (byte length):

- **PNG** — `{"operation": "render_artifact", "format": "png",
  "payload": <result_payload>}` → `render_png(payload)`.
- **PDF** — `{"operation": "render_artifact", "format": "pdf", "files": {...},
  "year": 2026, "month": 1, "local_date": "2026-01-16", "first_weekday": 6,
  "profile": "calendar-usletter"}` → `render_calendar_pdf(...)`.

```json
{ "schema_version": 1, "ok": true,
  "result": { "bytes": "<base64>", "sha256": "<hex>", "size": 12345 } }
```

`CoreBridge` maps `render_artifact` to a `suspend` call returning the decoded
`ByteArray` plus `sha256`/`size`, and `report_result` to a typed `ReportResult`
holder (the raw `result` object plus the `family`, `profile`, `renderer_version`,
`assets_version`, and request echo — do **not** re-type every family field by
hand; keep the `result` as a `JSONObject` the UI reads field-by-field, so label
and field language stay single-sourced in `report_data`).

### 1.3 Hit regions (planner-owned; flagged, not coder work)

Interactive families (balance, comparison, seasonality, both heatmaps,
lifecycle, cumulative) need image-space hit regions keyed to exact rows
(`date=2026-01-13`, `period_end=2026-01-24`, `year=2024`, …). The current
`render_png` returns **bytes only**; the drawers already return
`tuple[HitRegion, ...]` but `render_png` discards them. The planner will land a
`render_png_hit_regions(payload) -> list[{key, x0, y0, x1, y1}]` seam (and a
`render_artifact` `"format": "png_hit_regions"` variant) **before** the coder
wires interactive taps. The coder must consume hit regions for display transforms
and must **never** recompute hit geometry or report values. Until that seam
lands, the coder may land every route with the chart rendered as a static image
and the exact table + source entries navigable, and wire taps when the seam
arrives. (See Open questions Q1.)

---

## 2. The eight reachable report routes (8B)

The Reports tab becomes a **list of eight rows** in this exact order
(01-07 menu structure), each opening a sub-screen. The **Leave year** selector
stays at the top of the list and is the single year source for every
year-scoped report.

1. Summary
2. Seasonality
3. Calendar heatmap
4. Overtime, comp and credit
5. Cumulative usage
6. Balance charts
7. Yearly comparison
8. Month report

### 2.1 Routes and selectors (pinned)

New `AppRoutes` entries (add to `AppRoutes.kt`; keep existing constants, the
function helpers match the patterns):

| Report | Route pattern | On-screen selectors |
| --- | --- | --- |
| Summary | `reports/summary/{year}` | none (year from the list selector) |
| Seasonality | `reports/seasonality/{year}` | **Analysis** (grouping: month/weekday/pay period), **Leave category**, activity (used/earned) |
| Calendar heatmap | `reports/heatmap/{year}` | **Leave year**/**Month** toggle; metric (used/earned) |
| Overtime, comp and credit | `reports/lifecycle/{year}` | **View**: Summary, Comp lots, Allocation details, Expiration performance, Monthly overtime/comp/credit, Monthly comp, Monthly credit |
| Cumulative usage | `reports/cumulative/{year}` | multi-select absence categories |
| Balance charts | `reports/balance/{year}` | single category (six series) |
| Yearly comparison | `reports/year-over-year` (existing) | **Category** (seven), **Month**, **Day** |
| Month report | `reports/month/{year}/{month}` (existing) | **Month** (intersects the year) |
| Full-screen chart | `reports/expand/{family}/{year}` | none (read-only chart + point/cell select) |

The `chart/{year}/{category}` route, `ChartScreen`, and its single-category
launcher are **not** wired and are **deleted** at cutover (Section 4). Do not
make `chart/{year}/{category}` visible as a stand-in.

### 2.2 Year and month selection rules (pinned)

- The Reports list **Leave year** selector (activity-scoped `ReportsViewModel`)
  is the only year source. Choosing a year updates the list and the row labels;
  it never changes Calendar's month, balance cutoff, or any ledger data
  (`T-PREF-YEAR-01`).
- Each year-scoped sub-screen is opened with the **currently selected list
  year** captured as its route argument. Changing the list year later does not
  rewrite an already-open report; Back returns to the list with the selected
  year and scroll position intact (`T-NAV-MENU-01`).
- **Month report** opens with its own **Month** selector listing the calendar
  months that intersect the selected leave year (from
  `leave_year_start.month` to `leave_year_end.month`, inclusive). Default =
  Calendar's displayed month when it intersects the year, else the leave year's
  first month. On-screen detail and **both** share formats use the selected
  month (`T-REP-MONTH-01`). The old behavior (Calendar month only, no selector)
  is removed.
- **Yearly comparison** compares all stored years and has no year argument; it
  keeps its Category/Month/Day selectors but its category set becomes the
  **seven approved comparison categories** (`annual`, `sick`, `overtime`,
  `credit`, `comp`, `travel_comp`, `time_off_award`), replacing the current
  `religious_comp`/`restored_annual` set (`T-REP-YOY-01`).
- **Cumulative usage** multi-select is absence-only and distinct; FMLA/overtime
  are excluded from the sum.

### 2.3 Filter/selection/scroll/focus state rules (pinned)

- A report's selectors (grouping, category, activity, view, month, point/cell
  selection) live in that report's ViewModel/state holder and survive
  configuration change, rotation, and Back from a child route. Scroll position
  and the focused element are saved and restored on return.
- **Stale-load rejection** is universal: a response for a no-longer-selected
  year/filter/selector is discarded and must not overwrite the current
  selection (`T-REP-SUM-01`, `T-REP-CUM-01`, `T-CAL-BAL-06` pattern). An empty
  but valid result renders as explicit zero/empty, never as "unavailable", and
  never as the previous selection's figures.
- No report action writes the ledger; a before/after tree digest is identical.

### 2.4 Source-entry links (pinned)

Every plotted family carries contributor keys in its typed result. A tap on a
bar/point/date (via hit regions once landed) or the row's **View entries**
action opens the contributor list for that key: rows sorted `(date, id)`, each
showing date, category, direction, hours, status, source and description
(same presentation as the effective-entry layout). Back returns to the chart
with the selected point retained (`T-REP-SEA-01`, `T-REP-HEAT-01`,
`T-REP-LIFE-01`, `T-REP-CUM-01`, `T-REP-HISTORY-01`). Heatmap cells open
entries by exact date; lifecycle rows open lot/allocation detail where available.

### 2.5 Back behavior (pinned)

- **Report sub-screen → Reports list:** arrow and system Back both return to the
  list with its selected year and scroll position restored.
- **Full-screen chart → report:** the expanded route (`reports/expand/...`)
  requests `SCREEN_ORIENTATION_SENSOR_LANDSCAPE` for its lifetime, saves the
  prior requested orientation, and restores it on exit. Both Back actions return
  to the initiating report with prior orientation policy, filters, selected
  series/point, scroll, and focus intact. A window that ignores the orientation
  request renders the same full-screen view in the available orientation
  (`T-REP-EXPAND-01`).
- **Source entries → chart:** Back returns to the chart keeping the selected
  point/cell.
- **Reports list → Calendar:** Back returns to Calendar with its prior month and
  balance cutoff untouched (`T-NAV-MENU-01`).
- The bottom bar stays on the three main screens; detail screens use the
  upper-left arrow and their own title. No report or share action changes the
  ledger bytes.

### 2.6 Pinned values per route (the coder's fixtures)

Reference the acceptance table (`acceptance-tests.md` Reports section) and the
8A1 goldens; these are the numbers the coder's tests assert, not values to
re-derive:

- **Summary** (`T-REP-SUM-01`): 8 h annual through Today, 12 h leave-year total
  (8 h approved before Today + 4 h planned after Today + 20 h denied → 0).
- **Seasonality** (`T-REP-SEA-01`): January annual = 17 h in four dated entries;
  month/weekday/pay-period conserve the same totals; carried credit adds no new
  earnings; **All Leave Used** excludes FMLA; overtime and net accumulation
  disable the category control and restore it on return.
- **Heatmap** (`T-REP-HEAT-01`): Jan 13 = 8 h with source; 364/378 dated cells
  incl. the following January; Monday-start variant; month view; valid
  zero-activity year shows zeroes.
- **Lifecycle** (`T-REP-LIFE-01`): all seven views; lots/allocations; as-of and
  matured-lot denominator reproduce the reference performance result.
- **Cumulative** (`T-REP-CUM-01`, `T-REP-HISTORY-01`): 17 h annual / 19 h
  annual+sick; FMLA excluded; history totals 10/52/94 h; July reaches 55 h;
  June-filtered chart 12 h.
- **Balance** (`T-REP-CHART-01`): annual 92 h / sick 24 h at Jan 24; six series;
  period-end labels; fixed per-category y-axis policy.
- **Comparison** (`T-REP-YOY-01`): 19 h on Feb 29, 2024; 28 h on Feb 28, 2025;
  seven categories; per-row leap clamping independent of other years.
- **Month** (`T-REP-MONTH-01`): period 1 Jan 11–24, Jan 30 payday, annual 6 h
  earned / 14 h used / 92 h close, sick 24 h close; Today 90 h annual / 20 h sick.

---

## 3. 8C Share contract

### 3.1 PNG Share (Month report and chart reports)

- The **active artifact** is the shared renderer's output for the current
  selection: Month PNG = `month-1920`; chart PNGs = `balance-1610` /
  `analytics-1610`. The PNG is byte-identical to the desktop shared-renderer
  output for the same typed result + profile + renderer version + assets
  version (parity, `T-REP-SHARE-01`, `STORE-SHARE-URI`).
- **One distinct immutable private copy per request.** Each Share writes a new
  file (UUID name) under `cacheDir/report-share/`; a repeat Share never
  overwrites an earlier link (fixes I15). The bytes on disk are the exact
  renderer output — no re-encode, no density rescale, no timestamp.
- **Approved visible filename** = `use-or-lose-{year}-{month:02d}.png` for the
  month graphic; chart shares use
  `use-or-lose-{family}-{year}[-{selector}].png` (deterministic, lowercase).
- **MIME** `image/png`; `Intent.ACTION_SEND` + `EXTRA_STREAM` +
  `ClipData.newRawUri(visibleName, uri)` + `FLAG_GRANT_READ_URI_PERMISSION`;
  read-only FileProvider (`content://` URI from a new `<cache-path
  name="report-share" path="report-share/"/>` entry in `file_paths.xml`). No
  write grants, no `WRITE_EXTERNAL_STORAGE`, no broad shared storage.
- **Failure** offers **Retry** without opening the chooser; **cancellation**
  preserves the on-screen report, its month/selection, and the ledger bytes.

### 3.2 Month report PDF Share

- Month report Share's **PDF** option renders the shared **US Letter
  landscape** `calendar-pdf` artifact for the selected month (same bytes as
  `use-or-lose calendar-pdf --year … --month …` for the same fixture/month/
  profile/version). Visible name `use-or-lose-{year}-{month:02d}.pdf`; MIME
  `application/pdf`; same FileProvider/retention path as PNG.

### 3.3 Calendar Share (toolbar, upper-right)

- Uses the **displayed Calendar month** (`CalendarViewModel.displayMonth`),
  never the Reports year/month selector.
- Renders the shared `calendar-pdf` US Letter landscape artifact, handed
  directly to the Sharesheet after preparation; progress is shown; failure
  offers Retry without a partial file.
- **The PDF balance summary follows Today** (`timeSource.today()`/`local_date`),
  never the balance card's custom date (`T-CAL-SHARE-01`). The month grid,
  markers, pay-period tables, As-of-Today balances (90 h annual / 20 h sick on
  the fixture), year-end figures, and full legend/abbreviations match the
  desktop reference with Jan 16 Today.

### 3.4 R3 retention/revocation policy (planner-owned numbers; coder implements)

Concrete, bounded numbers. The coder implements these exactly and does not
change them; changing them is planner-only.

- **Location:** `cacheDir/report-share/` only (new FileProvider path). Never
  `cacheDir/share/` (legacy report cache), never `cacheDir/backup/`, never
  `cacheDir/leave-year-share/`, never the store root.
- **Per-request copy:** distinct immutable file per Share (UUID basename +
  correct extension); the approved visible name is carried on the `ClipData`
  label, not the on-disk basename.
- **Age bound:** evict any `report-share` file whose last-modified time is older
  than **7 days (168 h)**.
- **Count bound:** keep at most **64** `report-share` files. When a new share
  would exceed 64, evict oldest-first until within bound.
- **Revocation:** before deleting a file, call
  `context.revokeUriPermission(fileUri(file), Intent.FLAG_GRANT_READ_URI_PERMISSION)`.
- **Schedule:** eviction runs (a) on app start, before the store opens for a
  share, and (b) after each successful render. Eviction is best-effort and must
  never block or fail the share.
- **Scope:** eviction scans only `report-share`; it never touches the canonical
  store, backup cache, leave-year-share cache, or the legacy report cache, and
  it never changes ledger bytes (`STORE-SHARE-URI`, `T-DATA-SHARE-YEAR-01`
  eviction rule applies by analogy).

---

## 4. Cutover checklist (sequenced with 8B/8C)

Execute in this order; each item lands in the same change as its trigger.

1. **Delete the dead chart route** (`chart/{year}/{category}` constant + `chart`
   helper), **`ChartScreen`**, **`ChartViewModel`**, and the single-category
   launcher — when 8B's balance/comparison routes are wired and passing
   (`T-REP-CHART-01`). Do not delete before a replacement reaches the balance
   chart; do not make the old route visible as a stand-in.
2. **Replace the phone PNG exporter** — `ReportExporter.renderPng`/`renderPdf`
   (the Android `Canvas`/`PdfDocument` text layouts) are retired; all Month and
   chart shares use `render_artifact` shared bytes. `report_format.py`
   (`monthReportPage`) remains only if a pure on-screen table still needs it;
   it never feeds a shared artifact.
3. **Month report month selector** — lands with 8C; removes the Calendar-month
   coupling and the "no selector" finding (I15).
4. **Calendar PDF switch to shared bytes** — `CalendarViewModel.shareMonth`
   calls `render_artifact` `"format":"pdf"` with the displayed month and
   `local_date = today`, replacing the current `monthReportPage` + `renderPdf`
   path; byte-identical to `calendar-pdf` (`T-CAL-SHARE-01`).
5. **Desktop companions / Analytics / month graphic / calendar PDF** already
   cut over in 8A2 (`#37`); verify on this tree that the Qt PNG re-encode on
   Save PNG and the `QPrinter`/`QSvgRenderer` calendar print path are retired,
   and that desktop Save copies the generated file / Print hands it to the OS
   queue. (If any desktop cutover item is found un-done on `28400df`, stop and
   report — see Open questions Q3.)
6. **Wiki corrections (planner-owned)** — at cutover, correct every manual that
   still says A4, "print via Qt", or platform-specific rendering; describe the
   one-renderer architecture and the US Letter `calendar-pdf` path; update
   `docs/operator-manual-specification.md` per its maintenance rules. The coder
   does not author these.

---

## 5. Test matrix (which tests pin which acceptance cases)

### JVM (unit, `app/src/test`) — pure logic, no device

| Test file (new or existing) | Pins |
| --- | --- |
| `core/RendererByteParityTest.kt` (existing, planner commits) | byte parity: balance-annual, month-2026-01, calendar-pdf vs `tests/goldens/renderer/manifest.json` |
| `calendar/ReportsViewModelTest.kt` (new) | year selection independence, stale/obsolete load rejection, list state (`T-REP-SUM-01`, `T-PREF-YEAR-01`) |
| per-report ViewModel tests (new: Summary/Seasonality/Heatmap/Lifecycle/Cumulative/Balance) | selector→request mapping, filter/selection state retention, older-result rejection (`T-REP-CUM-01`, `T-REP-EXPAND-01` no-duplicate-calc), empty-vs-unavailable |
| `calendar/MonthReportViewModelTest.kt` (new) | month selector bounds (months intersecting the year), default month, selection drives both formats (`T-REP-MONTH-01`) |
| `calendar/YearOverYearViewModelTest.kt` (new) | seven-category set, per-year clamping, request shape (`T-REP-YOY-01`) |
| `core/CoreModelsTest.kt` (existing, extend) | `report_result`/`render_artifact` envelope parsing, `result_sha256`, base64/size/sha |

### Instrumented (`app/src/androidTest`) — device/emulator behavior

| Test file | Pins |
| --- | --- |
| `calendar/NavMenuWalkthroughTest.kt` (extend) | eight routes reachable in order, Back paths, focus return (`T-NAV-MENU-01`) |
| `calendar/SummaryReportTest.kt` (new) | `T-REP-SUM-01` |
| `calendar/SeasonalityReportTest.kt` (new) | `T-REP-SEA-01` |
| `calendar/HeatmapReportTest.kt` (new) | `T-REP-HEAT-01` |
| `calendar/LifecycleReportTest.kt` (new) | `T-REP-LIFE-01` |
| `calendar/CumulativeReportTest.kt` (new) | `T-REP-CUM-01` |
| `calendar/BalanceChartTest.kt` (new) | `T-REP-CHART-01` |
| `calendar/YearOverYearTest.kt` (extend) | `T-REP-YOY-01` (seven categories) |
| `calendar/ReportHistoryTest.kt` (new) | `T-REP-HISTORY-01` (10/52/94, July 55, June 12) |
| `calendar/ReportExpandTest.kt` (new) | `T-REP-EXPAND-01` (rotation, both Back, large text, TalkBack, hit selection) |
| `calendar/MonthReportShareTest.kt` (extend) | `T-REP-MONTH-01`, `T-REP-SHARE-01` (month selector + shared-bytes artifacts + cancellation) |
| `calendar/CalendarShareTest.kt` (new) | `T-CAL-SHARE-01` (US Letter byte parity, Today balances, other month, cancel, failure/Retry) |
| `calendar/ReportShareCacheTest.kt` (new) | retention/revocation: distinct copies, delayed open after second share + chooser close, age/count bounds, grant revocation, non-touch of store/backup roots (`STORE-SHARE-URI`) |
| `calendar/ReportYearTest.kt` (existing) | `T-PREF-YEAR-01` |

Every report/share test hashes the ledger before and after and asserts unchanged
bytes. The byte-parity matrix (Linux/Windows desktop + x86_64 emulator + arm64
handset, offline) and the handset email/messaging receiver runs are Row 8's
release gate, exercised here and closed in Row 9.

---

## 6. Records and gates

- **QA evidence before approval:** all new/extended JVM + instrumented tests
  green; `RendererByteParityTest` green; the Share tests assert SHA-256 and byte
  length against `tests/goldens/renderer/manifest.json`; `MonthReportShareTest`
  and `CalendarShareTest` assert the offered bytes are the shared renderer's
  (not a re-encoded copy).
- **Independent review:** the planner reviews the coder candidate into
  `android/reviews/code/Ixx.md` (stable `Ixx-NN` IDs, severity, evidence, one of
  Pass/Fail/Blocked). R3 retention numbers and the renderer/hit-region surface
  are planner-owned and not reviewed as coder candidates.
- **Passdown:** dated sections in `android/specification/passdowns/` and the
  root `passdown.md` recording the eight routes, the 8C retention numbers, and
  the cutover deletions.
- **Owner sign-off (before closing 8B/8C):** the owner has already approved the
  screens/reference graphics after the 8A2 prototype; the owner closes Row 8
  only when the byte-parity matrix passes and `T-REP-*`/`T-CAL-SHARE-01` pass on
  an emulator + handset, including "share the same month twice, open the first
  attachment after the second share and chooser close", cancellation,
  render-failure/Retry, long-content overflow, and "no report or share action
  changes the ledger bytes".

---

## 7. Open questions (could not resolve without the owner)

- **Q1 — hit-region seam (planner-owned, not blocking).** `render_png` returns
  bytes only; the planner must land `render_png_hit_regions` (or an equivalent
  `render_artifact` variant) before interactive bar/point/cell taps. The coder
  may proceed with static charts + navigable exact tables until it lands. No
  owner input needed; this is the planner's own R2 follow-up.
- **Q2 — chart-share visible filenames.** Only `use-or-lose-{year}-{month}.png`
  / `.pdf` are acceptance-pinned. The deterministic scheme for the six chart
  families in §3.1 is a planner choice and can be finalized by the owner at the
  reference-graphics review if a different naming convention is preferred.
- **Q3 — desktop cutover completeness on `28400df`.** 8A2 claims the desktop
  companions/Analytics/month-graphic/calendar-PDF cutover. If any of those
  desktop items is found un-done on this tree, that is a stop-and-report, not a
  coder item. The coder confirms, does not fix.
- **Q4 — Summary data source.** The Summary screen derives "Through Today" vs
  "Leave-year total" from the shared typed results (`_time_values` split). The
  exact field mapping in the `report_result` adapter is planner-owned; the coder
  builds the screen against the `result` object once that mapping is pinned in
  the adapter (small, planner-landed). No owner input needed.
