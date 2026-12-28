"""Row 8 renderer host transport: run the shared renderer in isolated Python.

Mirrors ``row06_host_bridge.py``: invoked as
``python -I <this file> <bridge source directory>``, reads one JSON
request on stdin, writes one JSON response line on stdout. The bridge
source directory is the ``prepareBridgePython`` output and is the only
project import root.

Request shape::

    {
      "operation": "render_png" | "render_calendar_pdf" | "render_png_hit_regions"
                   | "render_png_with_hit_regions"
                   | "render_png_with_hit_regions_compact"
                   | "probe_render_artifact",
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

``render_png_with_hit_regions`` is the issue #221 combined operation. It
runs the real ``useorlose_probe.call`` with schema version 1, a nested
``request`` and ``operation="render_artifact"`` in the
``png_with_hit_regions`` format, while ``useorlose.render._draw`` is wrapped
with ``unittest.mock.patch.object(..., wraps=original)`` so the one call's
real draw count is recorded (the driver reports the count, never a vote
from the mock). After the combined call, a separate uncounted legacy
``render_png`` supplies the legacy Base64 and an uncounted
``render_png_hit_regions`` supplies the old ordered regions; the driver
fails on unequal raw bytes or regions, recomputes the raw SHA-256/length
and IHDR dimensions itself, and returns the combined production result
object, the legacy Base64, both ordered region lists, the draw count and
the probe's self-reported hash/size. The ``_compact`` variant does the
same raw-byte and region comparisons in Python but transports only the
recomputed hash/size, IHDR dimensions, region data and draw count (no
Base64) so the ~27 MiB hi-res pay-period PNG never travels through the
host JVM's ``JSONObject`` twice.

``probe_render_artifact`` runs one arbitrary ``useorlose_probe.call``
envelope and returns the probe's JSON as ``{"ok": true, "probe": {...}}``;
the JVM asserts the typed failures (invalid payload, unknown
profile/family) and that no partial result is present.
"""

from __future__ import annotations

import base64
import hashlib
import json
import struct
import sys
from unittest import mock

_COMBINED_FULL = "render_png_with_hit_regions"
_COMBINED_COMPACT = "render_png_with_hit_regions_compact"
_KNOWN = {
    "render_png",
    "render_calendar_pdf",
    "render_png_hit_regions",
    _COMBINED_FULL,
    _COMBINED_COMPACT,
    "probe_render_artifact",
}


def _fail(message: str) -> int:
    sys.stdout.write(json.dumps({"ok": False, "error": message}))
    return 1


def _ihdr_dimensions(png: bytes) -> tuple[int, int]:
    if len(png) < 24 or png[:8] != b"\x89PNG\r\n\x1a\n" or png[12:16] != b"IHDR":
        raise ValueError("artifact is not a PNG with an IHDR chunk")
    width, height = struct.unpack(">II", png[16:24])
    return width, height


def _combined(arguments: dict, *, compact: bool) -> int:
    """One issue #221 combined operation: probe + legacy oracles + draw count."""
    import useorlose_probe

    import useorlose.render as render_module

    if not isinstance(arguments, dict):
        return _fail("payload must decode to a result_payload object.")
    envelope = {
        "schema_version": 1,
        "operation": "render_artifact",
        "request": {"format": "png_with_hit_regions", "payload": arguments},
    }
    original_draw = render_module._draw
    with mock.patch.object(render_module, "_draw", wraps=original_draw) as wrapped_draw:
        raw = useorlose_probe.call(json.dumps(envelope))
        # Record the count before any oracle renders (none of the later
        # legacy calls go through the wrapped draw, but keep the count
        # captured at the moment the combined call finished anyway).
        draw_count = wrapped_draw.call_count
    probe_response = json.loads(raw)
    if not isinstance(probe_response, dict) or not probe_response.get("ok"):
        return _fail(f"probe failed: {probe_response}")
    result = probe_response.get("result")
    if not isinstance(result, dict):
        return _fail("probe returned ok=true without a result object.")
    if not isinstance(result.get("regions"), list):
        return _fail("combined response carried no regions array.")
    combined_bytes = base64.b64decode(result["bytes"])
    combined_regions = result["regions"]

    # Uncounted legacy oracles: the separate PNG-only and region-only paths.
    legacy_bytes = render_module.render_png(arguments)
    legacy_regions = render_module.render_png_hit_regions(arguments)
    if combined_bytes != legacy_bytes:
        return _fail("combined PNG bytes differ from the legacy render_png bytes.")
    if combined_regions != legacy_regions:
        return _fail("combined regions differ from the legacy render_png_hit_regions regions.")

    sha256 = hashlib.sha256(combined_bytes).hexdigest()
    size = len(combined_bytes)
    width, height = _ihdr_dimensions(combined_bytes)
    response = {
        "ok": True,
        "draw_count": draw_count,
        "sha256": sha256,
        "size": size,
        "width": width,
        "height": height,
        "regions": combined_regions,
        "legacy_regions": legacy_regions,
        "probe_sha256": result["sha256"],
        "probe_size": result["size"],
    }
    if not compact:
        response["combined_result"] = result
        response["legacy_b64"] = base64.b64encode(legacy_bytes).decode("ascii")
    sys.stdout.write(json.dumps(response) + "\n")
    return 0


def _probe_render_artifact(arguments: dict) -> int:
    """Run one arbitrary render_artifact envelope through the real probe."""
    import useorlose_probe

    if not isinstance(arguments, dict) or not isinstance(arguments.get("envelope"), dict):
        return _fail("payload must carry an envelope object.")
    raw = useorlose_probe.call(json.dumps(arguments["envelope"]))
    sys.stdout.write(json.dumps({"ok": True, "probe": json.loads(raw)}) + "\n")
    return 0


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
    if operation not in _KNOWN:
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
        if operation == "probe_render_artifact":
            return _probe_render_artifact(arguments)
        if operation in (_COMBINED_FULL, _COMBINED_COMPACT):
            return _combined(arguments, compact=operation == _COMBINED_COMPACT)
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
