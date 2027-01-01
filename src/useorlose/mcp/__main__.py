"""Launch on demand from any compatible MCP client; never bind a socket."""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
import os
import sys
from pathlib import Path

from useorlose import __version__

_MISSING_SDK_MESSAGE = (
    "Use or Lose MCP server requires the optional 'mcp' dependency.\nInstall it with:  pip install \"use-or-lose[mcp]\""
)


def main():
    # The SDK is an optional extra (issue #225). Resolve the lazy imports
    # before argparse so every entry path, including --version and
    # --inventory, reports the same actionable installation hint instead of
    # an import traceback. An ImportError for anything else is re-raised so
    # real bugs are never masked as a missing SDK.
    try:
        from .catalog import inventory
        from .policy import Policy
        from .server import serve
    except ImportError as exc:
        missing = exc.name or ""
        sdk_missing = (
            missing == "mcp"
            or missing.startswith("mcp.")
            or missing.startswith("mcp_types")
            or missing.startswith("jsonschema")
        )
        if not sdk_missing:
            raise
        print(_MISSING_SDK_MESSAGE, file=sys.stderr)
        raise SystemExit(1) from None

    parser = argparse.ArgumentParser(description="Use or Lose MCP server (local stdio)")
    parser.add_argument("--version", action="version", version=f"use-or-lose-mcp {__version__}")
    parser.add_argument(
        "--config",
        type=Path,
        default=os.environ.get("USE_OR_LOSE_MCP_CONFIG"),
        help="Optional trusted JSON policy file; omission grants full CLI access. Never set by tools",
    )
    parser.add_argument("--inventory", action="store_true", help="Print the strict CLI parity inventory and exit")
    args = parser.parse_args()
    logging.basicConfig(stream=sys.stderr, level=logging.INFO, format="%(levelname)s %(message)s")

    try:
        if args.inventory:
            report = inventory()
            print(json.dumps(report, indent=2, ensure_ascii=False, allow_nan=False))
            return
        policy = Policy.load(args.config)
        asyncio.run(serve(policy, args.config))
    except KeyboardInterrupt:
        pass
    except Exception as exc:
        logging.error("Use or Lose MCP startup failed: %s", exc)
        raise SystemExit(2) from None


if __name__ == "__main__":
    main()
