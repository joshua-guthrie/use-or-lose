# I239 · Validate imported holiday titles and WMS descriptions

[#239](https://github.com/joshua-guthrie/use-or-lose/issues/239) · SEC-010 /
roadmap 28f. **R3, planner-led**: enforce the existing text policy at two
new-input boundaries. This is not permission to change that policy or
delegate security design. An implementation worker may run characterization
and fixture checks; the planner owns the production changes and review
coordination. No new owner decision on behavior is needed.

**Base and dispatch gate:** planning base `origin/release/1.4.1` at
`e84e8dc31b5a51e67520ee0498a13f44942c2e22`; #245 (shared OPM parser) is
included. **Implementation must not begin until #238's PR exists. At
dispatch, re-pin to the then-current `origin/release/1.4.1` tip.** Confirm
the pinned source actually contains #238's bounded readers and preflight
placement (wait for integration if the PR is only open). Record the PR,
the new full base SHA and the seam check in the candidate handoff.

### Exact write allowlist

- `src/useorlose/wms_import.py`
- `src/useorlose/opm_ics.py`
- `tests/test_import_text_validation.py` (new)
- `android/qa/reports/I239.md`, `android/implementation/passdowns/I239.md`
  (evidence outside the tested source snapshot)

`android/reviews/code/I239.md` is reserved for independent review. No other
paths are writable; in particular do not change `holidays.py` (#235),
`local_import.py`, either command module, `locking.py`, or #238's tests.
No Android source, schema, codec, archive/restore, dependency, README,
root passdown, resource, CI or Gradle changes. `validation.py` is read-only;
it is already shipped in the Android shared Python subset.

### Required dependency seam: desktop local ICS

There are **two** ICS decoders. The shared OPM parser serves the Android
download and `holidays.generate_opm_holidays`. #238's approved local command
instead passes bytes from `local_import.read_local_import` to
`holidays._parse_ics` (generic `icalendar`). Changing `opm_ics.py` cannot
validate that second path, and replacing its decoder would change accepted
input. The original I238 brief does not provide a title-validation seam.

Before dispatch the coordinator must incorporate this narrow planner
addendum in **#238**, under its existing `src/useorlose/commands/holidays.py`
allowlist (it supersedes only I238's instruction to leave titles alone
for this local command). **Status 2026-12-27: the planner approved this
addendum and it is recorded as a superseding section in the I238 brief
(`I238-bounded-local-imports.md`), with its required test in
`tests/test_local_import_limits.py`.** The I238 candidate must carry the
seam. The addendum in full: immediately after `_parse_ics` returns, still in read preflight
inside its existing input-error handler, set each newly parsed holiday
row's `name` to `sanitize_text(row["name"], field_name="Holiday title")`
using the existing validator (the command's `cli_helpers.sanitize_text`
binding is the shared function). The result is entirely in memory; if
any title fails, follow the existing `ERROR: Failed to import ICS:` /
exit 2 path before any cache directory, leaf lock, or write is created.
Leave the decoder, byte read, year logic, and publication code as planned.
Do not apply this to list, generation via `python_holidays`, or saved rows.
If #238's candidate lacks this seam, **hold #239**, not a second edit to
#238/#235 files in this batch. #239 tests this integration through the
command. The unused legacy `holidays.import_ics(Path)` is not a supported
in-tree ingestion route after #238.

### Implementation contract

1. In `wms_import.py::_row_to_spec`, validate the final assembled
   `_format_description` string using
   `validation.sanitize_text(..., field_name="WMS description")` before
   constructing `WmsTransactionSpec`. On `ValueError`, raise
   `WmsImportError(str(exc), details={"Report row": row_number}) from None`.
   Do not put raw code, status, cell dumps, or source HTML in this new
   diagnostic. Preserve the existing ignored-row behavior and the
   successful report shape. The desktop CLI already catches
   `WmsImportError` from parsing #238's bounded input, before writes;
   Calendar's WMS action consumes that CLI support report. Android has
   **no WMS import entry point**; do not add one.
2. In `opm_ics.py::_append_vevent`, apply
   `sanitize_text(..., field_name="Holiday title")` to the selected decoded
   SUMMARY (after unfolding/unescaping, default `""`) before adding the
   row. Translate validation failure to `_InvalidCalendar` so
   `parse_opm_holidays` retains the constant
   `ValueError("Invalid holiday calendar data")`. Both download callers
   already use that parser; Android
   `useorlose_maintenance._download_holidays` maps the failure to
   `INVALID_HOLIDAY_CALENDAR` without staged files. Fail the whole feed
   including when an invalid event is in a different year. Do not change
   DESCRIPTION, dates, missing titles, grouping or decoding.
3. Use the validator as written: reject NUL or more than 1,024 Python
   characters **before** outer whitespace stripping; keep internal
   whitespace per existing decoder and preserve normal Unicode and
   punctuation. No HTML filter, no replacement, no truncation. No
   changes to any read path or existing data.

### Backward-compatibility risk assessment

This intentionally rejects certain *new* inputs and trims outer
whitespace on new titles. Input caps and error families stay the same.
Do not revalidate or rewrite legacy caches or ledger descriptions when
opening a store, or filter them out of report results. Generic ICS still
imports all events; the OPM download still selects years. No UI or
accounting change.

### Fixtures and closeout

Run with the candidate installed editable (`python -m pip install -e
'.[dev]'`), with no network. Use `tests/fixtures/opm-holiday-sample.ics`
(LF SHA-256 `e44301ca5f7f4a6e6ac6f4d2b75086f10d079eea27db3525c8ef89264a7bd768`)
and `android/qa/fixtures/calendar-2026/` (adjacent manifest tree SHA-256
`03e9e1757f73015b356b900703a13a88390e854f274c7bce78bd2f9f00c7aea9`).
Reuse `test_opm_ics_parity` helpers for the real Android bridge entry
point `maintain` and URL stub. Use `CliRunner` with `useorlose.cli.app`
for actual desktop `holidays --action import-ics --year 2026 --file FILE`
and `import-wms-http --input FILE` (both with `--data-dir STORE`).

- **Valid unchanged fixture:** existing `test_opm_ics_parity` compares
  byte-identical 2026/2027 staged cache contents with frozen desktop
  generation (2/1 events); also require generic CLI import exit 0,
  three events including `2027-01-01`, same punctuation and descriptions.
  WMS seed uses `test_wms_http_import._wms_html([_data_row(date="13-Jan-2026",
  code="LA", start_time="7.00", hours="3.00")])`, UTF-8 SHA-256
  `0a8c2392b4eadd4ebb8268f8bdfb4d3091c61297214d6e42703c4bd8d29f7a3d`;
  exit 0, annual used 3.0 h on `2026-01-13`, with exact description
  `FRC-E WMS HTTP Leave Report LA start 07:00 3.00 hours`.
- **Boundary matrix:** WMS uses that same seed builder with `status=TEXT`.
  ICS replaces only the first `b"SUMMARY:New Year's Day\n"` in the
  LF seed with `("SUMMARY:" + TEXT + "\n").encode("utf-8")`. `M` is
  `"SYNTHETIC_PRIVATE_MARKER"`. `P` is the WMS description above plus
  one space. Write all temp inputs as bytes.

| Case | WMS TEXT / SHA-256 | ICS TEXT / SHA-256 |
| --- | --- | --- |
| Punctuation | `"Supervisor's note: café (A/B), OK!"` / `8ea76a6586bbdd98629b411ab433d20b6175f55812773200f60c086090a42fab` | `r"  L’été\, fête\; A/B!  "` / `a1592162678bd7291357ac685c12c5e37986826e66084fd60f8348866b3ad3b5` |
| NUL | `M + "\x00end"` / `32761fc4e255c1a79ce2c955c1f04e8a941e0435f0d6d5d53750f21024159b96` | same text / `ab2db7e6b48a726da1201b874004fece00926e0b4e45e717c257a4258b71df76` |
| Exactly 1024 | `"x" * (1024 - len(P))` / `7c4d012f68a4ea5c4e92685e8256ec4d52f2a791ab79fd120288cfa843702336` | `"é" * 1024` / `bb6ceb92890119dab38c1135aaacc48f0d8646394ddb3dca61b9c5ee843c3cf6` |
| Exactly 1025 | `M + "x" * (1025 - len(P) - len(M))` / `302835cf565a24e3abafa1c7eec8b2ea81425fdcd39a35fe48cb686c0932b785` | `M + "é" * (1025 - len(M))` / `8d67c4e112fddcea220f0a2f9fb697921b6c745a7cd94b2d98429857be62075d` |

Punctuation and 1024 succeed (stored WMS description equals `P + TEXT`;
the punctuated ICS title is `L’été, fête; A/B!`). NUL and 1025 refuse
without marker, raw rows, or traceback. WMS: exit 2 with
`WMS IMPORT COULD NOT CONTINUE` and a `Problem: WMS description ...` line.
Local ICS: exit 2, `Failed to import ICS: Holiday title ...`.
Desktop OPM helper: exact safe `ValueError`. Android: typed
`INVALID_HOLIDAY_CALENDAR`, no `result`; assert exact parity of valid
staged title/cache bytes with desktop. Add a good-first, bad-second
report/feed variant to prove no partial publication.

Run refusals on missing and populated scratch stores (including a copy
without a preexisting leaf lock); compare sorted paths, file SHA-256
and `st_mtime_ns` before and after, with no new store, cache, or lock.
For legacy compatibility seed a scratch cache title and WMS ledger
description with `M + "é" * 1025`; read via desktop `holidays --action
list` and `list --year 2026 --json`, and Android host `useorlose_probe.call`
history read with a fixed date in the fixture year. Assert unchanged
values and bytes; no live datastore. Existing archive/restore behavior is
not a trigger for this import-only validator.

```bash
QT_QPA_PLATFORM=offscreen python -m pytest -q tests/test_import_text_validation.py \
  tests/test_opm_ics_parity.py tests/test_wms_http_import.py \
  tests/test_holidays_import.py tests/test_holiday_download_security.py \
  tests/test_local_import_limits.py
make check
# android/, candidate Python 3.13 on PATH:
export JAVA_HOME=/usr/lib/jvm/java-21-openjdk-amd64 ANDROID_HOME="$HOME/Android/Sdk"
/tmp/opencode/build-wait.sh ./gradlew :app:testDebugUnitTest --tests '*HolidayDownloadBridgeTest'
```

On the planning base (Linux/Python 3.13.7), the existing OPM parity,
WMS import, local ICS and holiday download security suites passed. The
planner confirmed both old decoders preserve the test NUL before
validation and verified the variant digests. #238's new command path
and Android JVM checks must be verified on the dispatch candidate.
Expect all tests green and `BUILD SUCCESSFUL`; no device needed. Retain
stdout, hashes, the #238 dependency proof, refusal manifests and the
source/QA-bound independent verdict per [07.02](../../specification/chapters/07-organization/07-02-multi-model-development-workflow.md).
