# I227 — Check Windows Python 3.11 source installs

**Issue:** [#227](https://github.com/joshua-guthrie/use-or-lose/issues/227), M-11/PLAT-008. **Base:** `origin/release/1.4.1` at `930ebf973afa0cf5378c55ee73ed22863a920fb5` (#258 already merged; supersedes `70997774`). PR target: `release/1.4.1`. **Risk:** R2 for the added CI lane; a change to a security rule is R3 and not authorized. No dependency on #156.

## Scope

| Owner | Exact allowlist |
| --- | --- |
| Worker | New `tests/test_windows_python311.py` only, plus `android/qa/reports/I227.md` and `android/implementation/passdowns/I227.md`. No production source change is approved. |
| Coordinator | `.github/workflows/ci.yml`: add sibling job `windows-python311` only. No change to `jobs.test`, `jobs.quality`, their names or triggers, or `.github/workflows/distribution.yml` (including its Windows 3.13 runtime). |
| Independent reviewer | `android/reviews/code/I227.md`, linked to candidate QA. |

`pyproject.toml` declares `>=3.11`. Use released **CPython 3.11.9 x64**, not a floating minor or a custom build: [Python release](https://www.python.org/downloads/release/python-3119/), [Windows x64 setup-python artifact](https://github.com/actions/python-versions/releases/download/3.11.9-9947079978/python-3.11.9-win32-x64.zip). The source CI 3.13 test `tests (windows-latest)` and the shipped installer remain on 3.13. `src/useorlose/exporting.py:export_file` currently refuses Windows builds below 3.11.10 in the 3.11 line before it creates a private staging directory. This is the expected outcome on this **specific** runner, not a claim that all 3.11 builds lack that safety feature.

## Worker gate

Add `test_native_windows3119_export_refuses_before_staging`. Skip collection/execution only on *other* OS/version combinations so the normal suite can share the file; on the dedicated job the runtime assertion and pytest exit status must prove the test actually ran. Do not mock `os.name`, `sys.version_info`, or the filesystem. Exercise `useorlose.exporting.export_file` with a disposable `tmp_path/store/2026.json` containing `b"canonical\n"` (SHA-256 `43045e07e709b38e470076ff8235b68ca6e63400498c0aa847f6e743f230166e`) and external `tmp_path/report.csv` containing `b"old report\n"` (`1eb61b4513b285380c48fe89d63c387b3d0230d122e0a5c646bb7fa359b39e9f`). Assert `OSError` matching `Secure exports require Python`, no renderer body entered, both exact byte strings unchanged, no `.useorlose-export-*` anywhere under `tmp_path`, and no new path (repeat against `tmp_path/not-created/new.csv` with that parent initially absent). Do not change the existing simulated refusal tests or the Windows 3.13 positive native ACL test in `tests/test_export_security.py`.

If native CI finds another incompatibility, record the failing node, stack, dependency versions, and smallest suspected file/symbol in I227 QA and stop. Do not preemptively edit source or `requires-python`. A source fix requires a re-pinned brief after review of actual evidence; another capability-dependent outcome needs a positive assertion of the existing safe result, not a skip, `xfail`, or `continue-on-error`.

## Coordinator gate

`.github/workflows/ci.yml`: `name: Windows Python 3.11 source compatibility`, `runs-on: windows-latest`, `timeout-minutes: 45`, `permissions: {contents: read}`, `env: {QT_QPA_PLATFORM: offscreen}`; use `pwsh`. Checkout and setup-python use the same references as existing CI (`actions/checkout@v4`, `actions/setup-python@v5` on the base; if #231 already landed use its exact pins). Set `python-version: '3.11.9'`, `architecture: x64`. Run these commands as separate steps or explicitly exit on any nonzero native exit code inside a multi-command step:

```powershell
python -c "import platform, struct, sys; print(platform.platform(), sys.version, sys.executable, flush=True); assert sys.platform == 'win32' and sys.version_info[:3] == (3, 11, 9) and struct.calcsize('P') == 8"
python -m pip install -e ".[dev]"
python -m pip check
python -m pip list --format=freeze
python -m pytest -v tests/test_windows_python311.py::test_native_windows3119_export_refuses_before_staging
python -m pytest -q -ra tests/test_cli_version.py tests/test_config_default_data_dir.py tests/test_datastore_locking.py tests/test_storage_safety.py tests/test_import_path_security.py tests/test_windows_backend_security.py tests/test_mcp_protocol.py tests/test_gui_balance_table.py
```

The targeted source suite covers CLI startup, Windows default-path precedence, locks, atomic writes, path validation, real Windows executable invocation, MCP stdio, and a Qt smoke. The existing tests use synthetic stores built in each test; no tracked golden changes. Test selection is deliberate: successful exports that need private staging stay in the unchanged full Windows 3.13 suite. Report existing platform-only skips individually (`-ra`); in particular, a symlink privilege skip is not a safety pass, and is not a substitute for the dedicated native refusal test. Report any additional capability gaps separately to the planner.

Planning baseline only: the selected existing tests returned 79 passed and 2 Windows-only skips on Linux with `PYTHONPATH="$PWD/src"` and the host Python 3.13.7 venv. With no `PYTHONPATH`, that shared venv loaded its original checkout in MCP child processes and produced a catalog mismatch. The real CI lane must install the candidate into its own interpreter environment as above; this Linux rehearsal is not Windows or 3.11 evidence.

**Closure:** Record the exact candidate SHA, native run URL/runner image/CPython/installed dependency evidence, 3.11 case counts (the dedicated step must show `1 passed`), focused-suite result and 3.13 protected test receipt. Accept a green compatibility lane with this explicit fail-closed report, not a failed compatibility lane relabeled as supported. If another supported restriction must be reported instead, record its witnessed safe outcome and obtain a planner-approved re-gate; unexplained failures block. Keep the installer build untouched. No owner product decision unless changing the runtime support contract or a safeguard.

**Backward-compatibility risk:** CI-only, with a new regression test against existing behavior. No user files, binary, CLI, or public API change; tests must not make previously supported secure exports fail. Implementation and native QA are pending.
