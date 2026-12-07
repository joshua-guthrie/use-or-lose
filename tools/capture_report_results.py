#!/usr/bin/env python3
"""Capture typed-result JSON goldens for the shared renderer (Row 8, 8A1/8A2).

Once the planner lands `useorlose.report_data` (8A1), this tool writes one
typed-result JSON per family/profile into `tests/goldens/results/` with a
SHA-256 record, so byte-parity checks can prove the renderer consumed the
exact typed result — "equally wrong data" cannot pass.

Run: .venv/bin/python tools/capture_report_results.py
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
RESULTS = REPO / "tests" / "goldens" / "results"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.parse_args()
    try:
        from useorlose import report_data  # noqa: F401  (8A1 seam, planner-owned)
    except ImportError as exc:
        print(f"report_data is not landed yet (8A1, planner-owned): {exc}", file=sys.stderr)
        return 1
    RESULTS.mkdir(parents=True, exist_ok=True)
    print("report_data landed; typed-result capture not yet wired (8A2)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
