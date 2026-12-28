# I221 · Return the Android chart PNG and tap areas from one draw

[#221](https://github.com/joshua-guthrie/use-or-lose/issues/221) · CORE-006 /
roadmap 20. **R2**, explicitly admitted for this bridge contract and
read-only state wiring. Base and governing revision: `origin/release/1.4.1`
at `e84e8dc31b5a51e67520ee0498a13f44942c2e22`, includes prerequisite #214.
Target `release/1.4.1`. No owner decision needed.

### Exact write allowlist

- `src/useorlose/render/__init__.py`
- `android/bridge/src/useorlose_probe.py`
- `android/bridge/tests/row08_host_bridge.py`
- `android/app/src/main/java/com/westmouthbay/useorlose/core/CoreModels.kt`
- `android/app/src/main/java/com/westmouthbay/useorlose/calendar/ReportChartViewModel.kt`
- `android/app/src/test/java/com/westmouthbay/useorlose/core/RendererByteParityTest.kt`
- `android/app/src/test/java/com/westmouthbay/useorlose/calendar/ReportChartViewModelTest.kt`
- `android/qa/reports/I221.md`, `android/implementation/passdowns/I221.md`
  (evidence outside the tested source snapshot)

Independent reviewer owns `android/reviews/code/I221.md`. All other files
are read-only, including `CoreBridge.kt`, layouts/profiles, desktop
callers, taps/zoom UI, fixture files and manifests, READMEs, Gradle,
resources, CI and root passdown. No new dependency.

### Contract

1. In shared `useorlose.render`, add
   `render_png_with_hit_regions(payload: dict) -> tuple[bytes, list[dict]]`.
   Call `_draw(payload)` **once**, encode that framebuffer with the same
   `write_png` arguments as `render_png`, and project that call's
   returned regions into the existing ordered `key,x0,y0,x1,y1` dicts.
   Factor the PNG encoding and region projection into private helpers
   shared with the old entry points; do not implement the combined route
   by calling both old entry points. Separate PNG-only and region-only
   entry points still do only the work their callers asked for. Preserve
   the scaled inclusive pixel rectangles, PNG bytes, versions, and
   empty-region behavior.
2. `useorlose_probe._render_artifact`: add `format="png_with_hit_regions"`
   using the exact same `payload` envelope and validation as `"png"`.
   Success: existing schema version and `ok`, with
   `result.{bytes,sha256,size,regions}`. `bytes` is Base64 of the PNG;
   `sha256` and `size` describe those raw bytes, not the JSON. Include
   `regions: []` in a legitimate empty result. Required dictionary
   payload, unknown profile/family and existing caught render errors
   still yield `INVALID_REQUEST`, field `payload`, no partial result.
   Unexpected exceptions still follow the existing Kotlin bridge
   failure path. Keep the old `"png"`, `"png_hit_regions"`, `"pdf"` and
   `"pay_period_pdf"` envelopes unchanged.
3. `CoreModels.kt::RenderedArtifact.fromJson`: append an optional
   `regions: List<HitRegion>? = null` property and parse it using the
   existing `HitRegion` projection. Distinguish old/absent regions from
   a present empty array; malformed present arrays must fail decoding,
   not silently become empty. Include the new property in equality
   while preserving comparisons between old payloads (no change to
   existing attachment name handling).
   `CoreBridge.renderArtifact` already passes the selected format and
   parses `RenderedArtifact`; no interface change or shared fake churn.
4. `ReportChartViewModel.begin` makes one standard `renderArtifact` call
   with the new format, requires non-null regions, and publishes bytes,
   SHA and regions together. Keep the existing request generation check,
   clearing behavior, and error conversion. The existing
   `renderHiRes`/zoom/share use `"png"` only and the current family
   profiles; leave those paths and PDF sharing unchanged. Do not
   reactivate on-chart taps or change drilldown mapping.

### Backward-compatibility risk assessment

There is one additive internal format; the existing artifact contracts
and every public report surface stay put. The main risk is mixing
coordinates or failures from different render requests; test atomic
publication and stale/failing selections, not just PNG success. No
speed-up claim: report the observed draw count, not elapsed-time savings.

### Frozen fixtures and verification

Use `tests/goldens/results/*.json`, selecting the manifest's typed inputs
and matching profile/version. Raw file manifest SHA-256
`3f3de7080514c620e223c3756291e1ffb0b1fabcce85d923cd3e60a8428accce`.
`tests/goldens/renderer/manifest.json` SHA-256
`a5f9822fe9ee9b6e763aa2c9aa37b891d9165f26725d4ab578fa0d1eca483fa7`
pins output SHA/size and canonical typed-result SHA;
`tests/goldens/renderer/hit_regions/manifest.json` SHA-256
`09db6b6376371434155f13922f8bb7986bebf8d029fc9d248c36cc5f9764f39b`
pins ordered region data and counts. Use existing
`android/qa/fixtures/calendar-2026/` (adjacent manifest tree SHA
`03e9e1757f73015b356b900703a13a88390e854f274c7bce78bd2f9f00c7aea9`,
date `2026-01-16`, America/New_York) for store-backed JVM tests and
derived `heatmap-month` if needed. No golden updates.

- **Packaged-source JVM parity:** in `row08_host_bridge.py::main`, use the
  generated bridge source path already supplied by `Row08HostBridge`.
  For a test-only combined operation, call the real
  `useorlose_probe.call` with schema version 1, nested `request`,
  `operation="render_artifact"` and the combined format. Cast no vote
  from a mocked draw: wrap `useorlose.render._draw` with
  `unittest.mock.patch.object(..., wraps=original)` while making the one
  combined call; add its real `call_count` to the **test driver**
  response, not the production envelope. Assert exactly one in
  `RendererByteParityTest`. Save the count before any oracle renders.
  In the same test driver use a separate uncounted legacy PNG-only call
  (or `render_png`) to supply legacy Base64, and a region-only call
  (or `render_png_hit_regions`) for the old ordered regions. Test
  `RenderedArtifact.fromJson` on the real combined JSON and use
  `assertArrayEquals` for decoded combined vs. legacy raw PNG bytes;
  recompute raw SHA-256/length and compare to the pinned renderer entry.
  Compare every ordered `(key,x0,y0,x1,y1)` with the old path and the
  independent region files where available. Do not rely on two equal
  self-reported hashes. Do the Kotlin raw-byte comparisons on standard
  profiles. For high-res profiles, Base64-decode and compare the raw
  bytes in the Python driver, then transport only the recomputed
  hash/size, IHDR dimensions, region data and draw count to the JVM.
  Fail the driver on unequal bytes. In particular the high-res
  pay-period PNG is about 27 MiB before Base64; never send two copies
  through `JSONObject` on the host test JVM.
- **Matrix:** standard `balance-annual`, `comparison-annual`,
  `seasonality-month`, `heatmap-year`, `heatmap-monthly`,
  `cumulative-annual`, `month-2026-01` and `pay_period` (typed filename
  `pay-period-2026.json`); include `balance-annual-hi`,
  `heatmap-monthly-hi` and `pay_period-hi`. Run large draws sequentially.
  Check `month` legitimately gives `[]`. Also take `comparison-annual`
  and replace only `result.points` with `[]` for an empty-data chart;
  compare bytes and regions to the legacy empty path. For 4x balance,
  compare PNG IHDR dimensions and inclusive rectangle scale against
  standard (`x0*k`, `y0*k`, `(x1+1)*k-1`, `(y1+1)*k-1`) plus hi-res
  golden bytes. Assert invalid payload/profile produces the typed
  failure and no artifact. Keep legacy PDF and PNG checks.
- **State/recovery:** in `ReportChartViewModelTest.RecordingBridge` return
  `cannedRegions` only on the new format; fail if a region-only call is
  made. Assert one standard request with the expected payload, empty list
  as success, zoom as one separate PNG-only high-res request (existing
  profile matrix), and no replacement of the standard artifact by zoom.
  Gate one combined response, complete the newer selection, then release
  the older response with different bytes and regions; assert neither
  overwrites the newer state. Inject typed render failure from a
  selection after a success: no loading, envelope, PNG, SHA or stale
  regions, typed error intact; retry successfully and clear the error.
  Missing regions in a combined-success response is a failure, not
  an apparently successful empty chart. Keep existing tap identity tests.

```bash
QT_QPA_PLATFORM=offscreen python -m pytest -q tests/renderer_equivalence.py tests/test_renderer_hit_regions.py \
  tests/test_pay_period_layout.py tests/test_charting_baseline.py
make check
# android/, candidate Python 3.13 on PATH:
export JAVA_HOME=/usr/lib/jvm/java-21-openjdk-amd64 ANDROID_HOME="$HOME/Android/Sdk"
/tmp/opencode/build-wait.sh ./gradlew :app:testDebugUnitTest :app:assembleDebug :app:lintDebug
```

On the base, the planner observed the two calls in `begin` and one
`_draw` in each old renderer path. The four Python renderer/layout
suites above passed at that base on Linux/Python 3.13.7. The planner did
not run Android builds for this brief.
Expect green Python tests, `BUILD SUCCESSFUL`, the existing zoom/tap JVM
suites passing, and recorded baseline-bytes/manifest/one-draw evidence.
No device run is required. If independent review needs one, only use
`/tmp/opencode/emulator-run.sh ./gradlew :app:connectedDebugAndroidTest
-Pandroid.testInstrumentationRunnerArguments.class=com.westmouthbay.useorlose.calendar.ReportChartZoomTest`
from `android/`; do not nest `build-wait.sh` inside the emulator lock.
Record source, QA and independent verdict per
[07.02](../../specification/chapters/07-organization/07-02-multi-model-development-workflow.md).
