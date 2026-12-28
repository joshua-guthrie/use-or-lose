# I235 · Load the holidays library only when it is needed

## Assignment

[#235](https://github.com/joshua-guthrie/use-or-lose/issues/235), CDR Stage 5
BLT / roadmap 28b. **R1**: one Python import relocation, with source and
bundle compatibility evidence. Design approved for this scope on
`release/1.4.1` at `e84e8dc31b5a51e67520ee0498a13f44942c2e22` (post-PR #246).
This is also the governing source/specification revision. Branch from that
exact commit and target `release/1.4.1`, not `master`.
Follow the [design handoff gate](../../specification/chapters/07-organization/07-03-design-and-implementation-handoffs.md).

### Exact write allowlist

- `src/useorlose/holidays.py`
- `tests/test_holidays_lazy_import.py` (new)
- `android/qa/reports/I235.md`, `android/implementation/passdowns/I235.md`
  (new, evidence outside the tested source snapshot)

`android/reviews/code/I235.md` is reserved for the independent planner, not
the worker. All other paths are read-only. In particular, #238 owns
`src/useorlose/commands/holidays.py`; do not edit it, its tests, or any
packaging files. No changes to README files, `strings.xml`, `.github/`,
Gradle, or root `passdown.md`. No release, accounting, or storage work.

## Contract and read order

1. `src/useorlose/__main__.py::main` imports `cli.py::app`. CLI command
   registration imports `commands/holidays.py::holidays`, which imports
   `generate_federal_holidays`. `config.py::init_config` also uses that
   function. Do not change registration or delay importing commands.
2. In `holidays.py::generate_federal_holidays`, move the existing
   `import holidays` from module scope to the first line inside
   `if source == "python_holidays"`, before `holidays.US(years=[year])`.
   Stay with a normal import, not an optional dependency, a custom module
   cache, or a swallowed `ImportError`. Preserve the public signature,
   cache fields, ordering, dates and generator behavior.
3. Leave `generate_opm_holidays`, `download_ics`, `_parse_ics`,
   `_parse_ics_payload`, and `import_ics` unchanged. The package whose load
   is deferred is **`holidays`**, not `icalendar` or `useorlose.holidays`.
   Help, a populated store read, cached listing, OPM generation, and local
   ICS import must not load `holidays`; Python-backed generation must.
4. Read `scripts/lib/common/application_manifest.toml` (`[use-or-lose]`
   `hidden_imports` already includes `holidays` and `icalendar`) and
   `scripts/lib/common/useorlose_suite.spec` (passes those to `Analysis`).
   No packaging patch. A real frozen executable must still generate and
   import holidays; just checking a manifest or an older installed build
   does not establish this.

### Backward-compatibility risk assessment

`holidays` remains a required dependency in `pyproject.toml`. A damaged
installation missing that dependency now fails when it actually needs
Python generation, not when it prints help. No normal behavior, cache
format, public flags, or distribution contents are intended to change.
The PyInstaller hidden import is present at the base; runtime packaging
compatibility still needs a candidate smoke test.

## Fixtures and verification

- Use a scratch copy of `android/qa/fixtures/calendar-2026`. SHA-256:
  `config.json` is `af661f09d1e11368202bd278d6538fe9f609959db63649f02c4d32fb92302aaf`;
  `leave_years/2026.json` is `c361f5afac82c494876088e399940b8c04b58cadc50c21086e6f4191d000e2be`;
  `holiday_cache/federal_holidays_2026.json` is
  `f252e13278065cf60000966accddc8d567e138448924862030545eb9458f5341`.
- Local import and mocked OPM download both use
  `tests/fixtures/opm-holiday-sample.ics` (SHA-256
  `e44301ca5f7f4a6e6ac6f4d2b75086f10d079eea27db3525c8ef89264a7bd768`).
  OPM 2026 returns two observed rows (January 1 and 19); generic ICS
  import returns all three fixture events, including January 1, 2027.
  Use separate stores for list, generate and import. No live feeds.

Add the following fresh-subprocess checks to the new test file. Pass the
store and fixture paths as arguments, not interpolated into Python source.
Use `sys.executable -c` and install an `atexit` marker to stderr **before**
`from useorlose.__main__ import main; main()`. Marker:
`HOLIDAYS_LOADED=True` or `HOLIDAYS_LOADED=False` based on
`"holidays" in sys.modules`. Check exit status and useful command output
as well as the marker; a failed or unexecuted CLI is not an import pass.

| Path | Expected result |
| --- | --- |
| `--help` | Exit 0, lists `holidays`, marker `False`. |
| `years --json --data-dir STORE` | Exit 0, valid 2026 year entry, marker `False`. |
| `holidays --action list --year 2026 --data-dir STORE` | Exit 0, January 1 listing, marker `False`. |
| `holidays --action generate --year 2026 --data-dir GEN` | Exit 0, marker `True`; `GEN/holiday_cache/federal_holidays_2026.json` has `source=python_holidays`, `year=2026`, and New Year's Day on `2026-01-01`. |
| `holidays --action import-ics --year 2026 --file ICS --data-dir ICS_STORE` | Exit 0, marker `False`; cache has `source=opm_ics` and all three events. |
| Fresh Python process calls `generate_federal_holidays(2026, store, source="opm_ics")` with `useorlose.holidays.download_ics` stubbed to return fixture bytes | Exit 0, marker `False`; two 2026 rows as above. |

At the base, Python 3.13.7 / Typer 0.28.0 / holidays 0.98 / icalendar
7.3.0: help and `years --json` both produced `HOLIDAYS_LOADED=True`; the
existing generator, ICS-import and OPM-parity tests passed. From an
environment installed from the **candidate** checkout with
`python -m pip install -e '.[dev]'`, run:

```bash
QT_QPA_PLATFORM=offscreen python -m pytest -q tests/test_holidays_lazy_import.py \
  tests/test_holidays.py tests/test_holidays_import.py tests/test_opm_ics_parity.py \
  tests/test_config_init.py
make check
```

Expect exit 0, all targeted tests passing. For the frozen smoke, the
coordinator runs the existing build-only command from the candidate:
`./scripts/LinuxInstall.sh --unattended --build-only --verbose` or
`scripts\WindowsInstall.bat --unattended --build-only --verbose`. Check
the resulting executable at `dist/use-or-lose-Ubuntu/use-or-lose` or
`dist/use-or-lose-Windows/use-or-lose.exe`. Copy the entire onedir bundle
(including its libraries) to a scratch application directory and run the
smoke from that installed layout, not from the checkout. This checks the
installed executable layout, not the installer or release workflow.
Run `--help`, `years`, cached `list`, `generate`, and local `import-ics`
with the exact arguments above, from a scratch directory with no
checkout `PYTHONPATH`. All commands must succeed and produce the stated
data; the import marker is a source-process check only. Record native
platform, candidate SHA and executable SHA-256. Do not dispatch
Distribution, publish, or touch a regular installation. If a platform
cannot be run locally, record it as unverified and arrange candidate
evidence on the other runner before claiming that platform passed.

## Handoff

Report the frozen candidate SHA, tests, fixture digests and bundle smoke
evidence in the QA report; use the implementation passdown for remaining
checks. The independent review must bind its verdict to that SHA and QA
report. No screenshots, Android changes, or owner decision required.
If #235 and #238 are integrated together, rerun the source import marker
and local ICS acceptance on the combined candidate as well.
