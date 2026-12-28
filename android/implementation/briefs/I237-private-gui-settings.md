# I237 · Keep local GUI settings private by default

## Assignment

[#237](https://github.com/joshua-guthrie/use-or-lose/issues/237), CDR
SEC-006 / roadmap 28d. **R2**: local settings hardening within the existing
desktop preferences interface; the design below is approved for delegation.
Base and governing source/specification: `release/1.4.1` at
`e84e8dc31b5a51e67520ee0498a13f44942c2e22` (post-PR #246). Branch from the
exact commit and target `release/1.4.1`.
Follow the [design handoff gate](../../specification/chapters/07-organization/07-03-design-and-implementation-handoffs.md).

### Exact write allowlist

- `src/useorlose_gui/settings.py`
- `tests/test_gui_settings_security.py` (new)
- `docs/MCP.md` (coordinator/planner-only copy in “Operating modes”; see below)
- `android/qa/reports/I237.md`, `android/implementation/passdowns/I237.md`
  (new, outside the tested source snapshot)

`android/reviews/code/I237.md` is reserved for the independent planner.
All other paths are read-only. No change to backend discovery, executable
validation, selected-data-folder rules, MCP runtime or permission policy,
accounting, README files, `strings.xml`, `.github/`, Gradle, or root
`passdown.md`.

## Contract and read order

1. Read `src/useorlose_gui/settings.py::{GuiSettings,settings_path,load_settings,save_settings}`.
   `settings.json` includes `useorlose_path` and `data_dir`, not just visual
   preferences. Keep fields, defaults, indentation, final LF, and locations:
   `$XDG_CONFIG_HOME/useorlose-gui/settings.json` (or `~/.config/...`) and
   `%LOCALAPPDATA%\useorlose-gui\settings.json` (or `~/AppData/Local/...`).
2. Read `src/useorlose_gui/app.py::main` and
   `src/useorlose_gui/main_window.py::MainWindow`: these can consume the saved
   path before backend use. On missing, unreadable, unsafe, malformed, or
   non-object JSON, `load_settings()` returns fresh defaults, including empty
   backend and data-dir overrides. Do not extract even an apparently valid
   field from an unsafe file. Ignore unknown keys on otherwise safe objects,
   as now. Validate that recognized path fields are strings before returning
   loaded settings; do not otherwise redesign settings validation or UI.
3. **POSIX trust check:** use the effective UID. The application settings
   directory must be a real directory, owned by that UID and not writable
   by group/other. Create a new application directory with mode `0700`
   under the normal per-user config base. Treat the configured base as a
   user-chosen per-user location, not as a sandbox for hostile ancestor
   paths. Don't change the user's config base permissions. Open the
   application directory without following its final component; verify it
   on the opened directory descriptor and use descriptor-relative operations
   within it. For the leaf, reject link, non-regular file (including FIFO),
   different owner, multiple hard links, or group/other write bits.
   Verify the opened leaf with `fstat` before reading bytes, using
   no-follow/nonblocking flags to avoid following a swap or hanging on a
   FIFO. A legacy `0644` regular, single-link, user-owned file is readable;
   replace it with a `0600` file on the next successful save. Never chmod
   untrusted files or their targets to make them acceptable.
4. **Save:** retain `save_settings(settings) -> None` and its `OSError`
   failure path. Refuse unsafe existing entries rather than silently
   replacing them. An owned, safe but malformed JSON file can be replaced
   when the user saves valid settings again. Serialize and write to an
   exclusive, uniquely named sibling temp file, created with mode `0600`
   from the start on POSIX. Set exact `0600` on the opened descriptor before
   writing (also handles a stricter umask); do not alter process umask in
   production. Flush and close the complete UTF-8 document before
   `os.replace`, using the verified directory on POSIX. Clean up the temp
   on failures. A write or replace failure must leave a previously valid
   file readable and byte-for-byte unchanged. Do not claim power-loss
   durability or add journal, retry protocol, or backup/migration.
5. **Windows:** keep the `LOCALAPPDATA` location and Windows permissions
   inherited from the user's config directory. Use a sibling tempfile and
   replace after closing it; don't apply Unix chmod, UID checks, or POSIX
   `dir_fd` flags. Refuse observable links/reparse points at the app
   directory and settings leaf, plus non-regular leaves; use non-following
   metadata, including `st_file_attributes` when available. Do not claim a
   new Windows ACL/owner enforcement layer. Read
   `src/useorlose_gui/backend.py::_find_companion_app` and
   `src/useorlose/executable_search.py::{validate_backend,is_executable}`
   for the downstream checks: neither may change, and `.bat`/`.cmd`
   remain refused.
6. `docs/MCP.md` currently says to protect the policy with OS permissions
   (paragraph after the modes). Add this clarification there:
   “Keep the policy file and its folder under the control of the account
   that runs the connector. Other users must not be able to change either
   one. On Unix, use a file owned by that account with mode `0600` and
   keep it in a private folder. On Windows, use the account’s private
   profile folder and permissions.” Keep the no-policy default and all
   modes unchanged. `src/useorlose/mcp/policy.py::Policy.load`
   is read-only context: this is operator guidance, not a claim that the
   policy loader enforces ownership.

### Backward-compatibility risk assessment

Safe existing files remain readable, including typical `0644` files;
subsequent saves tighten their mode. An unsafe old settings path no longer
supplies either override, and saving there fails rather than taking over
that file. A user-owned malformed but otherwise safe file still recovers
through defaults and a successful save. Windows keeps its profile location,
ordinary JSON and native-executable safeguards. No setting schema change
or selected store migration.

## Fixtures, commands and acceptance

Generate fixtures with `Path.write_bytes` under pytest `tmp_path` only,
never under an actual profile. SHA-256 pins, bytes shown as Python literals:

| Path relative to test `tmp_path` | Bytes | SHA-256 |
| --- | --- | --- |
| `config/useorlose-gui/settings.json` (known object, also use for link target) | `b'{"useorlose_path":"./synthetic-backend","data_dir":"./synthetic-store","show_holidays":false}\n'` | `c6da7ae7077c4d148cd34f50b1e806f4646fbaab515e85e1d94fa66206a9d9b1` |
| Same leaf, malformed | `b'{broken\n'` | `8f9302f65614f26c0ac129b3a69b2617d858989920ca60be65da649dc4b34118` |
| Same leaf, non-object | `b'[]\n'` | `37517e5f3dc66819f61f5a7bb8ace1921282415f10551d2defa5c3eb0985b570` |
| Same leaf, invalid UTF-8 | `b'\xff'` | `a8100ae6aa1940d0b663bb31cd466142ebbdbd5187131b92d93818987832eb89` |

- On POSIX run a **child process** with `os.umask(0)` and
  `XDG_CONFIG_HOME=tmp_path/config`. Save into a missing settings directory
  and check `stat.S_IMODE` is exactly `0o700` on the new app directory and
  `0o600` on the leaf. At the replace seam check the temp was already
  `0o600` and contains complete JSON, not just that the published leaf
  was later chmod'ed. Repeat on an existing `0644` file: see the old
  override on load, save, then see the new values and mode `0600`.
- For a directory at the leaf, symlink (both valid-target and dangling),
  hard link, FIFO, `0666` regular file, wrong-owner leaf, and unsafe app
  directory (symlink, wrong owner, or group-writable), load must return
  defaults; save must raise `OSError`; the entry and any target bytes or
  modes must be unchanged. Use injected stat metadata at the ownership
  predicate seam rather than running as root or changing real owners.
  A POSIX subprocess timeout bounds the FIFO check.
- Missing, invalid UTF-8, malformed JSON and non-object JSON return
  defaults without modifying bytes. Save after a safe malformed file and
  verify a new load succeeds. Inject a replace failure with a valid old
  file and check the old bytes, `load_settings()` data and directory
  entries are unchanged; assert no temp files remain. Repeat with an
  injected write/flush failure. Check ordinary successful replacement and
  unknown key handling.
- On native Windows, set `LOCALAPPDATA=tmp_path/local`, check the exact
  path `local/useorlose-gui/settings.json`, successful replacement,
  malformed recovery and failed replacement preservation. No POSIX mode
  assertions on Windows. Exercise file and directory link/reparse
  refusal natively when possible; if link creation lacks privileges,
  record only that case as skipped and use injected metadata for the
  refusal branch. Run the existing native `.exe` and script-refusal tests;
  a Linux platform simulation does not substitute for Windows filesystem
  replacement evidence.

Baseline at the pinned source (Linux, Python 3.13.7): settings created
under `umask 000` measured `0666`; `test_windows_backend_security.py` and
`test_mcp_policy.py` passed with the native-Windows-only test skipped.
From the candidate editable `.[dev]` checkout:

```bash
QT_QPA_PLATFORM=offscreen python -m pytest -q tests/test_gui_settings_security.py \
  tests/test_windows_backend_security.py tests/test_gui_about_backend.py \
  tests/test_gui_preferences_and_balances.py tests/test_mcp_policy.py
make check
```

Expect exit 0, targeted tests passing and explained platform-only skips.
On Windows, set `QT_QPA_PLATFORM=offscreen` in the shell and run the same
pytest invocation. Retain both candidate platform receipts.

## Handoff

Report the candidate SHA, exact mode and refusal assertions, injected
failure recovery, native Windows outcome and docs check. The independent
planner links the QA report to the candidate verdict. No new screens,
mockups, installer behavior or owner decision required.
