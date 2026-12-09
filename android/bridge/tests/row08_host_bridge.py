"""Row 8 renderer host transport: run the shared renderer in isolated Python.

Mirrors ``row06_host_bridge.py``: invoked as
``python -I <this file> <bridge source directory>``, reads one JSON
request on stdin, writes one JSON response line on stdout. Once the 8A2
renderer and the ``prepareBridgePython`` allowlist land, this proves the
same bytes the desktop produces are produced by the bridged subset; until
then every call returns a documented ``not-landed`` failure (a test that
depends on it must skip on that code, never pass).

Request shape::

    {
      "operation": "render_png" | "render_calendar_pdf" | "render_png_hit_regions",
      "payload": "<JSON string>"
    }

For ``render_png`` and ``render_png_hit_regions`` the payload is the
``report_data.result_payload`` envelope: ``{"family", "profile",
"renderer_version", "assets_version", "result"}``. For ``render_calendar_pdf``
the payload carries the store files and the calendar request: ``{"files":
{relative_name: json_string}, "year", "month", "local_date", "first_weekday",
"profile"}``.

Response: ``{"ok": true, "sha256": "<hex>", "size": <int>}`` for the byte
artifacts, or ``{"ok": true, "regions": [...], "sha256": "<hex>", "size":
<int>, "count": <int>}`` for ``render_png_hit_regions`` (the ``sha256``/``size``
are over the canonical sorted-key JSON of the regions), or ``{"ok": false,
"error": ...}``.
"""

from __future__ import annotations

import hashlib
import json
import sys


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
    operation = request.get("operation")
    if operation not in {"render_png", "render_calendar_pdf", "render_png_hit_regions"}:
        sys.stdout.write(json.dumps({"ok": False, "error": f"unknown operation: {operation!r}"}))
        return 2
    try:
        from useorlose.render import calendar_pdf, render_png, render_png_hit_regions
    except ImportError:
        sys.stdout.write(
            json.dumps(
                {
                    "ok": False,
                    "error": "not-landed",
                    "message": "The shared renderer (8A2) is not landed in the bridge subset yet.",
                }
            )
        )
        return 1
    try:
        payload = request.get("payload", "")
        if not isinstance(payload, str):
            sys.stdout.write(json.dumps({"ok": False, "error": "payload must be a JSON string."}))
            return 2
        arguments = json.loads(payload)
        if operation == "render_png_hit_regions":
            regions = render_png_hit_regions(arguments)
            canonical = json.dumps(regions, sort_keys=True, separators=(",", ":"))
            sys.stdout.write(
                json.dumps(
                    {
                        "ok": True,
                        "regions": regions,
                        "sha256": hashlib.sha256(canonical.encode("utf-8")).hexdigest(),
                        "size": len(canonical.encode("utf-8")),
                        "count": len(regions),
                    }
                )
                + "\n"
            )
            return 0
        if operation == "render_png":
            artifact = render_png(arguments)
        else:
            artifact = calendar_pdf.render_calendar_pdf(
                arguments["files"],
                int(arguments["year"]),
                int(arguments["month"]),
                local_date=str(arguments["local_date"]),
                first_weekday=int(arguments.get("first_weekday", 6)),
                profile=str(arguments.get("profile", "calendar-usletter")),
            )
    except BaseException as exc:  # noqa: BLE001 - surface renderer crashes as failures
        sys.stdout.write(json.dumps({"ok": False, "error": f"renderer call failed: {exc!r}"}))
        return 1
    sys.stdout.write(
        json.dumps(
            {
                "ok": True,
                "sha256": hashlib.sha256(artifact).hexdigest(),
                "size": len(artifact),
            }
        )
        + "\n"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
