"""Re-export the relocated seasonality series (Row 8, 8A1).

The pure computation now lives in ``useorlose.seasonality``; this module keeps
the desktop analytics import path working until the 8A2 cutover.
"""

from __future__ import annotations

from useorlose.seasonality import (
    GROUPINGS,
    LABELS,
    SeasonalitySelection,
    seasonality_options,
    seasonality_series,
)

__all__ = [
    "GROUPINGS",
    "LABELS",
    "SeasonalitySelection",
    "seasonality_options",
    "seasonality_series",
]
