"""Expose the Use or Lose version and embedded source-build identity."""

from __future__ import annotations

import os
from pathlib import Path


def _base_version() -> str:
    version_file = Path(__file__).resolve().parents[2] / "VERSION"
    if version_file.is_file():
        return version_file.read_text(encoding="utf-8").strip()
    from importlib.metadata import version as _dist_version

    try:
        return _dist_version("use-or-lose")
    except Exception:
        return "0.0.0"


__base_version__ = _base_version()
__version__ = os.environ.get("USE_OR_LOSE_BUILD_VERSION", "").strip() or __base_version__
__build_commit__ = os.environ.get("USE_OR_LOSE_SOURCE_COMMIT", "").strip().lower()

__all__ = ["__base_version__", "__build_commit__", "__version__"]
