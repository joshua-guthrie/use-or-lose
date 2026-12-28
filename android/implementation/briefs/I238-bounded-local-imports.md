# I238 · Bound file reads and report invalid nested imports cleanly

## Assignment

[#238](https://github.com/joshua-guthrie/use-or-lose/issues/238), CDR
SEC-002 / roadmap 28e. **R2**: bounded desktop import adapters and their
lock-entry placement. Design approved for the scope below. Base and
governing source/specification: `release/1.4.1` at
`e84e8dc31b5a51e67520ee0498a13f44942c2e22` (post-PR #246, includes #220).
Branch from that exact commit and target `release/1.4.1`.
Follow the [design handoff gate](../../specification/chapters/07-organization/07-03-design-and-implementation-handoffs.md).

### Exact write allowlist

- `src/useorlose/local_import.py` (new)
- `src/useorlose/commands/data.py`
- `src/useorlose/commands/holidays.py`
- `src/useorlose/locking.py` (**planner/coordinator only**, one dispatch
  routing edit in `LockedCommand.invoke`, below)
- `tests/test_local_import_limits.py` (new)
- `android/qa/reports/I238.md`, `android/implementation/passdowns/I238.md`
  (new, outside the tested source snapshot)

`android/reviews/code/I238.md` is reserved for the independent planner.
All other paths are read-only. Do not edit `src/useorlose/holidays.py`
(assigned to #235), `wms_import.py`, `opm_ics.py`, `validation.py`,
`importing.py`, `import_storage.py`, Android/bridge code, packaging,
README files, `strings.xml`, `.github/`, Gradle, or root `passdown.md`.
Leave WMS descriptions and holiday titles alone: #239 starts after this
change and owns text validation at the parser/record boundaries, not a
change to this byte reader. **Superseded in part by the approved addendum
below (planner, 2026-12-27), which applies only to the local ICS
command's newly parsed titles.**

## Approved addendum (planner, 2026-12-27) — local ICS title validation seam

This supersedes only the "leave holiday titles alone" instruction for
the generic local ICS command; every other part of this brief is
unchanged, and the work stays inside the allowlist above
(`src/useorlose/commands/holidays.py` and `tests/test_local_import_limits.py`).

The generic desktop ICS import command passes bytes from
`local_import.read_local_import` to `holidays._parse_ics` (generic
`icalendar`). After `_parse_ics` returns, still in read preflight inside
its existing input-error handler, set each newly parsed holiday row's
`name` to `sanitize_text(row["name"], field_name="Holiday title")` using
the command's existing `cli_helpers.sanitize_text` binding (it is the
shared validation function). The result stays entirely in memory. If
any title fails validation, follow the existing
`ERROR: Failed to import ICS:` / exit 2 path BEFORE any cache directory,
leaf lock, or write is created. Leave the decoder, byte read, year
logic, and publication code as planned. Do NOT apply this to `list`,
generation via `python_holidays`, or saved rows.

Required test in `tests/test_local_import_limits.py`: a title that
`sanitize_text` rejects → clean refusal, no store/lock/write side
effects; a normal title → unchanged behavior. Record the addendum in
`android/implementation/passdowns/I238.md`.

## Contracts and integration

1. **Local byte input**: add
   `local_import.py::read_local_import(path: Path, limit: int) -> bytes`.
   Open binary, unbuffered (`path.open("rb", buffering=0)`); use the
   existing `src/useorlose/network.py::read_bounded(stream, limit)` loop
   to read at most `limit + 1` actual bytes, including short reads. A
   file's reported size is not authoritative. Exactly `limit` succeeds;
   more raises `ValueError("The selected file exceeds the {limit}-byte limit.")`
   (substitute decimal limit; translate the network-specific message
   only inside this helper). `OSError` remains an I/O error. Close the
   handle on all outcomes. No decoding or parsing in the helper. Do not
   change the network loop or its network error wording. No trust or
   file-path policy changes.
2. **Archive JSON**: in `commands/data.py::_build_import_plan`, replace
   `source.read_bytes()` with that helper using existing
   `importing.RESTORE_MAX_BYTES` (20 MiB / 20,971,520 bytes, also Android's
   `RestoreArchive` cap). Translate overflow there to
   `AccountingError("BACKUP_TOO_LARGE", "The backup exceeds the 20 MiB limit.")`.
   Hash the exact accepted bytes and decode as UTF-8 before `json.loads`
   as before. Keep both existing `_build_import_plan` calls and their
   read-lock/write-lock ordering, validation, and fingerprint recheck;
   do not move or change publishing, journals, or recovery. Extend
   `import_data`'s `(json.JSONDecodeError, UnicodeError)` handler to
   catch `RecursionError` and report that same `INVALID_JSON` result,
   exit 3 and message `A backup or datastore file is not readable UTF-8
   JSON.` No raw JSON or traceback. No new JSON depth policy; the
   existing Android `_RestoreReader` depth guard stays untouched.
3. **WMS HTML**: in `commands/data.py::import_wms_http`, add
   `WMS_HTML_MAX_BYTES = 20 * 1024 * 1024` at module level. This is a
   desktop input budget, not a parser change. Bound the read first, then
   decode strict UTF-8 with the original `read_text` universal-newline
   behavior (`CRLF` and bare `CR` to `LF`). Preserve
   `wms_import.py::parse_wms_http_leave_report` and its return shape.
   Missing report still exits 1 with `Import report not found:`. An
   oversized, unreadable, or invalid UTF-8 file exits 2 via
   `WmsImportError.support_report(input)`, with `WMS IMPORT COULD NOT CONTINUE`
   and a useful `Problem:` line (size limit, could not read, or not
   UTF-8); do not include decoded contents or decode exception details.
   Preserve existing parser diagnostics and the transaction update logic.
4. **Local ICS**: in `commands/holidays.py::holidays` for `import-ics`,
   use `read_local_import` with `holidays.HOLIDAY_ICS_MAX_BYTES`
   (5 MiB / 5,242,880 bytes, same as the existing fetch cap), and pass the
   bytes to `useorlose.holidays._parse_ics`. This is the exact generic
   `icalendar` parser used today by the sole repository caller of
   `holidays.import_ics`; it is **not** `opm_ics.parse_opm_holidays`.
   Retain `sanitize_text(..., field_name="file")`, year and cache
   semantics and sanitized parse errors. Exit 2 via the existing
   `ERROR: Failed to import ICS:` path on overflow or malformed
   calendar. Handle I/O refusal without echoing file contents; preserve
   the existing missing-library diagnostic. Move `holiday_cache`
   creation for `import-ics` until after successful parsing, then issue
   the existing `check_write` and `write_json` under the write lock.
   Keep `generate` and `list` behavior as is. For #235/#238 file
   separation, the legacy Python helper `holidays.import_ics(Path)` is
   left untouched; there must be **zero in-tree production callers**
   after #238. The CLI, GUI/MCP entry points through the CLI, and tests
   of the local ICS import path must not use it to read unchecked bytes.
5. **Lock placement**: before this change `LockedCommand.invoke` takes
   `datastore_lock` for both WMS and ICS before input validation. That
   lock creates the root and `.useorlose.lock` even on refusal. The
   coordinator adds only these two command routes to the existing
   self-locking branch used by `import-data`: `import-wms-http` and
   `holidays` with `action == "import-ics"`. Leave store selection,
   namespace exclusivity, inherited session checks, verification tokens,
   recovery handling, and exception mapping above/below that branch
   intact. In the two handlers, hold `datastore_read_lock(base)` during
   input preflight (preserve refusal of pending operations; this read
   lock does not create a leaf); release it before
   `datastore_lock(base)`. Enter the latter only after input parsing has
   succeeded. For WMS it must surround the complete existing read/modify/
   write tail, starting before `ensure_data_dir`; for ICS it covers the
   cache create/save tail. Keep lock entry outside the input error
   handlers so guard errors reach the usual dispatcher error handler.
   Never publish outside the lock. No lock
   helper, namespace, canonical write path, or recovery-policy changes.
   If implementation needs any additional storage coordination change,
   stop and return to the planner.

### Backward-compatibility risk assessment

Valid inputs under the limits retain their parsers, flags, file identities,
results, preview/publish protocol, and GUI/MCP CLI routing. Previously
accepted larger files are now refused. WMS file-level errors gain bounded
support diagnostics; archive JSON/UTF-8 errors still have their established
structured code and exit status. A file failing input validation no
longer initializes an empty store. This guarantee concerns the input
refusals here, not failures after a valid input enters the existing
publication/recovery protocol. No change to Android Restore, network
body limits, or text validation beyond strict input decoding.

## Fixtures and acceptance

Create sources outside the store under pytest `tmp_path`. Write bytes,
not OS-translated text. Copy the valid source and append enough `b"\n"`
to reach the sizes shown; patch the per-command cap to the middle size
for the boundary tests. Separately assert the real constants and
exercise the helper with a sentinel stream proving reads never request
more than `min(65536, remaining + 1)`, handle short chunks, consume
exactly cap+1 on overflow, and close. Add an unpatched over-cap smoke
for each command using a synthetic temporary sized file; do not commit
large fixtures or send them to any service.

| Temp source and seed | Bytes at cap−1 / cap / cap+1 | SHA-256 in the same order |
| --- | --- | --- |
| `backup.json`: `android/qa/fixtures/calendar-2026/leave_years/2026.json` (seed SHA `c361f5afac82c494876088e399940b8c04b58cadc50c21086e6f4191d000e2be`) | 36107 / 36108 / 36109 | `4954d4a45f9d3873e6ce1bca099f4d8a194d17d43d87b245ebfef5a22c3a4270` / `5fb00985281602adc5da1360b16f848b1462ee1de20c76846597c377b594627f` / `38ee7ba4b1c1f738b6ce8822e888900c5ecbd4932664c876f196bbcf78da0554` |
| `clocking.html`: `_wms_html([_data_row(date="13-Jan-2026", code="LA", start_time="7.00", hours="3.00")]).encode("utf-8")` from `tests/test_wms_http_import.py` (seed SHA `0a8c2392b4eadd4ebb8268f8bdfb4d3091c61297214d6e42703c4bd8d29f7a3d`) | 760 / 761 / 762 | `fc93d20423f2c472a0ac8525387b67796d7dd68802d14653d80d200a3dda8211` / `0261a23603e18503df64be7982aa5a23b349d1876bf290c51744d6e61da08c3c` / `3491348e0d08dbee1ccb146d9e073639364123c8262b8b0f13d411746083c8b0` |
| `calendar.ics`: `tests/fixtures/opm-holiday-sample.ics` (seed SHA `e44301ca5f7f4a6e6ac6f4d2b75086f10d079eea27db3525c8ef89264a7bd768`) | 456 / 457 / 458 | `4fd22602d878037e06d89d65c4047b84bb6cdc50a364d8d89cb2d6ec3ef4efcd` / `71c96f5c217fea981b617777337e6e0e0b68362bd9612e0a9f794468fda6d88d` / `73e301cfed77183404b8a3434df4456e9c8c5492d1d57bb9cdbf9e9191b3ffdf` |

For the production-cap+1 rejection use `b"x" * (cap + 1)` generated at
test time. Verify SHA-256 `0dfe91c1523276cb57173a627b31502cba3d10d606ad32573494f6e134d8b1b0`
at 5,242,881 bytes and `b0849bc28f66b0531cd1789a8e5c38abfca458a7997f39210814ec6f861d5378`
at 20,971,521 bytes. Other fixtures (SHA-256):

- `deep.json`: `b"[" * 10_000 + b"0" + b"]" * 10_000`,
  `bdac01fae96e38fb30b2955615672752ffb9ddb477ba705aa4e079c50c7021bd`.
- `bad.json`: `b"{bad"`,
  `17eed55d881c0dd5fe0935a98d89dd9e52d62aed941f3fb7d17bd490e5aa3e8f`.
- `not-utf8.json` / `not-utf8.html`: `b"\xff"`,
  `a8100ae6aa1940d0b663bb31cd466142ebbdbd5187131b92d93818987832eb89`.
- `not-wms.html`: `b"<html></html>\n"`,
  `b0693dc92f76e08bf1485b3dd9b514a2e31dfd6f39422a6b60edb722671dc98f`.
- `invalid.ics`: `b"not an ICS\n"`,
  `7382491524f6d2c53c950b1130fb8349a3351e10857c6d0dc22c164bcac83ddb`.

Use `typer.testing.CliRunner` with `useorlose.cli.app` (not a direct
function call) for these acceptance cases. Also run the deep case via
`python -m useorlose` to exclude a test-runner-only result.

| Invocation (all with `--data-dir STORE`) | Acceptance |
| --- | --- |
| `import-data --input backup.json --dry-run --json`, then apply on a fresh store using the preview fingerprint (`--expected-fingerprint`) | At cap−1 and cap, exit 0; preview `status=ready`, `action=preview`, no writes, apply `action=applied`, `leave_years/2026.json` created. Changing the source bytes between preview/apply still triggers `STALE_IMPORT_PREVIEW`. |
| `import-data --input backup.json --json` and the human-output equivalent, cap+1 | Exit 2; JSON `status=blocked`, `action=blocked`, conflict `BACKUP_TOO_LARGE` with the 20 MiB message; same code/message in human output. |
| `import-data --input deep.json --json`, `bad.json`, `not-utf8.json`; repeat deep case without `--json` | Exit 3, `INVALID_JSON` conflict in structured output and established safe message in human output; no traceback/raw data. Verify the real deep fixture exercises `RecursionError` on the candidate runtime (observed at the base on 3.13.7); also inject a narrowly targeted decoder `RecursionError` to pin translation independently of interpreter recursion ceilings. |
| `import-wms-http --input clocking.html` | At cap−1 and cap, exit 0, one annual transaction (`direction=used`, `hours=3.0`) dated `2026-01-13`; at cap+1 exit 2, WMS support report with limit. Invalid UTF-8, non-report HTML, and an injected `OSError` exit 2 in the support format; missing input path still exits 1. |
| `holidays --action import-ics --year 2026 --file calendar.ics` | At cap−1 and cap exit 0 with all three fixture events in `holiday_cache/federal_holidays_2026.json`; cap+1 and malformed calendar exit 2 in the existing ICS error format; missing `--file` stays exit 2. |

**No selected-folder writes:** run refusal cases, including full apply
invocations, on (a) a nonexistent `STORE`, (b) a copy of
`android/qa/fixtures/calendar-2026` with only its scratch `.useorlose.lock`
removed, and (c) that fixture with the lock present. Pin the store seed
bytes using the config/ledger/cache SHA-256 values
`af661f09d1e11368202bd278d6538fe9f609959db63649f02c4d32fb92302aaf`,
`c361f5afac82c494876088e399940b8c04b58cadc50c21086e6f4191d000e2be`,
`f252e13278065cf60000966accddc8d567e138448924862030545eb9458f5341`;
the lock, when present, is empty (SHA-256
`e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855`).
Before/after record `STORE` existence plus sorted recursive relative
paths and types (including empty directories and lock/temp/journal
entries), and SHA-256 plus `st_mtime_ns` for every existing regular file.
Require equality, not merely unchanged ledger JSON. Track namespace
locks outside `STORE` separately; never delete a real lock. In cap+1
tests use a fail-if-called input-parser spy to prove refusal before
parsing. Test the two self-locking routes through the real Typer
dispatcher with `STORE/import-recovery.json` seeded with `b"{}\n"`
(SHA-256 `ca3d163bab055381827226140568f3bef7eaac187cebd76878e0b63e9e442356`).
With otherwise valid input, expect exit 8 and `RECOVERY_REQUIRED` without
changes to `STORE`; the journal guard uses presence, not payload validity.
Do not invoke recovery.

## Commands and handoff

Baseline on Linux / Python 3.13.7: real `deep.json` CLI returned an
unhandled `RecursionError` (exit 1, no JSON); malformed ICS exited 2 but
created both `.useorlose.lock` and `holiday_cache` in a previously
missing store. Existing Python suites below passed at the base.
Run from a candidate checkout installed editable as `.[dev]`:

```bash
QT_QPA_PLATFORM=offscreen python -m pytest -q tests/test_local_import_limits.py \
  tests/test_export_import.py tests/test_import_merge.py tests/test_datastore_locking.py \
  tests/test_wms_http_import.py tests/test_holidays_import.py \
  tests/test_network_response_limits.py tests/test_holiday_download_security.py \
  tests/test_opm_ics_parity.py tests/test_android_restore_bridge.py
make check
```

Expect exit 0 and all applicable tests passing. On the existing Android
toolchain, from `android/`, use
`/tmp/opencode/build-wait.sh ./gradlew :app:testDebugUnitTest --tests '*RestoreArchiveTest' --tests '*HolidayDownloadBridgeTest'`
with `JAVA_HOME=/usr/lib/jvm/java-21-openjdk-amd64` and Python 3.13 on
`PATH`. Expect `BUILD SUCCESSFUL`; no device required. This is regression
evidence for the untouched request caps. Record Linux and Windows desktop
checks and the Android check in the candidate-bound report, with fixture
digests, refusal manifests and the independent planner verdict. No
screenshots, owner decisions or release changes. #239 can start after
this candidate is integrated and re-pinned.
