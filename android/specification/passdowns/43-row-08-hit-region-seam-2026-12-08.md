# Checkpoint 43 · Row 8 hit-region seam landed; desktop Qt cutover still open (December 8, 2026)

Planner-owned R2/R3 renderer surface, landed per the admission brief
`android/implementation/briefs/row-08-8b-8c-admission.md` §1.3 and Open question
Q1. Working tree `issue/16-hit-region-seam` on `7cf553d` (master). Uncommitted;
the coder reviews and commits. DeepSeek-only (Sol dormant).

## What landed — the hit-region seam (Q1)

- `src/useorlose/render/__init__.py` — split `render_png` into a shared
  `_draw(payload) -> (Framebuffer, tuple[HitRegion, ...])` plus the existing
  `render_png` and a new `render_png_hit_regions(payload) -> list[{key, x0, y0,
  x1, y1}]`. The hit regions are the exact geometry of the rendered bytes: the
  drawers already returned `tuple[HitRegion, ...]` and `render_png` discarded
  them; now both paths run the same draw. Also fixed the latent `__all__`
  "HitRegion" entry by importing it from `primitives`.
- `android/bridge/src/useorlose_probe.py` — `render_artifact` gains
  `"format": "png_hit_regions"`; returns
  `{"schema_version": 1, "ok": true, "result": {"regions": [...]}}`.
- `android/app/src/main/java/com/westmouthbay/useorlose/core/CoreModels.kt` —
  new `HitRegion(key, x0, y0, x1, y1)` and `RenderedHitRegions(regions)`.
- `android/app/src/main/java/com/westmouthbay/useorlose/core/CoreBridge.kt` —
  `CoreRead.renderHitRegions(request) -> RenderedHitRegions`; the implementation
  forces `operation=render_artifact` and `format=png_hit_regions` so callers
  only supply the `payload`.
- Test fakes updated to implement the new interface member:
  `CalendarViewModelTest.FakeBridge`, `HistoryViewModelTest.FakeBridge`,
  `ReportChartViewModelTest.RecordingBridge`, `BalanceLayoutTest.LayoutBridge`.
- Parity harness: `android/bridge/tests/row08_host_bridge.py` accepts
  `render_png_hit_regions` (returns `regions` + canonical `sha256`/`size`/
  `count`); `RendererByteParityTest.kt` adds `balanceAnnualHitRegions...` and
  `heatmapYearHitRegions...` comparing the bridged subset to the goldens.
- Goldens + tests: `tools/capture_renderer_hit_regions.py`,
  `tests/goldens/renderer/hit_regions/{manifest,balance-annual,heatmap-year,
  heatmap-month}.json`, `tests/test_renderer_hit_regions.py`.

## Pinned schema and coordinates

- **Schema:** `render_png_hit_regions(payload) -> list[{key: str, x0: int, y0:
  int, x1: int, y1: int}]`; bridge returns the same list under `result.regions`.
- **Coordinates:** top-left origin, y increasing downward, integer pixel rect
  `(x0, y0, x1, y1)` inclusive, in the exact space the PNG bytes use. No
  normalization — the consumer applies only its display transform.
- **Per-family keys:** balance `period_end=<ISO>`, comparison `year=<int>`,
  seasonality `<label_key>=<label>` (e.g. `month=Jan 2026`, `weekday=Monday`,
  `pay_period=<n>`), lifecycle `metric=<label>`, heatmap year/month
  `date=<ISO>`, cumulative `date=<ISO>`. Month graphic returns no regions.
- **Version bump: none.** `RENDERER_VERSION` and `ATLAS_VERSION` stay `"1"` —
  the seam is additive and does not change any rendered byte (verified below).

## Evidence

| Check | Result |
| --- | --- |
| `python3 -m pytest -q tests/test_renderer_hit_regions.py tests/renderer_equivalence.py tests/test_report_data.py` | **20 passed.** Includes the full byte-golden re-render of every family (proves the `_draw` refactor changed no bytes) and exact hit-region golden comparisons. |
| `balance-annual` PNG SHA-256 before/after the refactor | `c04a0174…b94368` unchanged (matches `tests/goldens/renderer/manifest.json`). |
| From `android/`: `PATH="$PWD/../.venv/bin:$PATH" ./gradlew testDebugUnitTest --tests "…RendererByteParityTest"` | **5 passed, 0 failures** (3 byte-parity + 2 hit-region parity) against the packaged `prepareBridgePython` subset. |

Hit-region golden SHA-256s (canonical sorted-key JSON): `balance-annual`
`18031a644b524848b747d30460e330b9bc00ed7ccc843a8e5833ef8e0c98f5df` (26),
`heatmap-year` `4a91456979b9805657937ca336afb8b452cc3c290e13d0fb75f886a970b75cea`
(364), `heatmap-month` `a555e01f21391e52b34b5b9a10569512dccfd023f5d0a1a8a4b195413d9397cd`
(396).

## Consumer (worker) notes for wiring taps

1. The `png_hit_regions` payload is the same `result_payload` envelope as the
   `png` format. The `report_result` `result` object (which includes a `request`
   echo) is a valid superset — pass it directly; `render_png_hit_regions` reads
   only `family`/`profile`/`result`.
2. Region order is draw order and matches the typed result order (balance =
   pay-period order, heatmap-year/cumulative = ascending date).
3. A region key maps directly to the typed result identity: `date=` →
   `rows[].date` (heatmap/cumulative), `period_end=` → `points[].period_end`,
   `year=` → comparison `points[].year`, `metric=` → lifecycle `summary[].metric`,
   `<label_key>=` → seasonality `rows[].<label_key>`.
4. Invert only the display transform; never recompute geometry or report values.
5. `heatmap-month` emits one region per day cell in each displayed month,
   including days outside the leave year (396 cells; 364 have data). Open
   entries only for keys whose typed row has contributors.
6. `renderHitRegions` forces `format=png_hit_regions`; the caller passes a
   request with `payload`.

## Desktop Qt cutover — separate pending planner item (not in this change)

Q3 verification confirms the desktop cutover is **not done**; this is recorded
as a separate planner work item (milestone-exit checklist item 5), not coder
work. Exact evidence on `7cf553d`:

1. `src/useorlose_gui/main_window.py` — Calendar month report `save_pdf` /
   `print_month` / `print_preview` still build the SVG via
   `render_month_report_svg(self._month_report_data(), MONTH_REPORT_WIDTH)` and
   rasterize with `QSvgRenderer` + `QPrinter` (`_print_document`, `_print_job`).
2. `src/useorlose_gui/chart_windows.py` — chart windows' `save_png` calls
   `self._pixmap.save(destination, "PNG")` (Qt re-encode); `save_pdf`/
   `print_chart` draw the scaled pixmap through `QPrinter`.
3. `src/useorlose_analytics/charts.py` — Analytics charts do the same: `save_png`
   via `self._pixmap.save(..., "PNG")`, `save_pdf`/`print_chart` via `QPrinter`.

Expected end state: desktop Save PNG/PDF copies the shared renderer's generated
bytes (month-1920 PNG / calendar-pdf), and Print hands the generated file to the
OS print queue — no `QSvgRenderer`, no `QPrinter` re-encode, no
`render_month_report_svg` on these paths. Planner-owned; do not ask the coder.
