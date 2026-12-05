"""Row 6 JVM host transport: run one bridge call in isolated Python.

Invoked by the Kotlin test transport ``Row06HostBridge`` as
``python -I <this file> <bridge source directory>`` on the documented venv
PATH. Reads one JSON request on stdin and writes one JSON response line on
stdout. The bridge source directory is the ``prepareBridgePython`` output
and is the only project import root; no desktop CLI dependency is allowed.
An unavailable Python, envelope failure or non-stdlib import is a test
failure, never a skip.
"""

from __future__ import annotations

import json
import sys

MODULES = {"editing": "useorlose_editing", "maintenance": "useorlose_maintenance"}
ENTRY = {"editing": "edit", "maintenance": "maintain"}


def main() -> int:
    if len(sys.argv) != 2:
        sys.stdout.write(json.dumps({"ok": False, "error": "driver requires the bridge source directory."}))
        return 2
    sys.path.insert(0, sys.argv[1])
    try:
        request = json.loads(sys.stdin.read())
    except ValueError:
        sys.stdout.write(json.dumps({"ok": False, "error": "request must be JSON."}))
        return 2
    name = request.get("module")
    module_name = MODULES.get(name)
    if module_name is None:
        sys.stdout.write(json.dumps({"ok": False, "error": f"unknown bridge module: {name!r}"}))
        return 2
    try:
        module = __import__(module_name)
    except BaseException as exc:  # noqa: BLE001 - any import failure is a test failure
        sys.stdout.write(json.dumps({"ok": False, "error": f"bridge import failed: {exc!r}"}))
        return 1
    try:
        payload = request.get("payload", "")
        if not isinstance(payload, str):
            sys.stdout.write(json.dumps({"ok": False, "error": "payload must be a JSON string."}))
            return 2
        sys.stdout.write(getattr(module, ENTRY[name])(payload) + "\n")
    except BaseException as exc:  # noqa: BLE001 - surface bridge crashes as failures
        sys.stdout.write(json.dumps({"ok": False, "error": f"bridge call failed: {exc!r}"}))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
