"""Structural checks every OHLCV frame must pass before it is simulated.

One bad bar does not stay local: a NaN close makes the broker's cash NaN, and
every later equity value with it, while the summary metrics still print
plausible numbers. Bad data is therefore rejected with a message naming the
first offending bar, and never filled or dropped silently.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

REQUIRED_COLUMNS = ["open", "high", "low", "close", "volume"]
_PRICE_COLUMNS = ["open", "high", "low", "close"]

# Adjusted prices are rescaled floats, so a close equal to the high can land a
# rounding error above it.
_RELATIVE_TOLERANCE = 1e-6


def validate_ohlcv(ohlcv: pd.DataFrame, label: str = "ohlcv") -> None:
    """Raise ``ValueError`` if ``ohlcv`` cannot be simulated safely."""
    missing = [c for c in REQUIRED_COLUMNS if c not in ohlcv.columns]
    if missing:
        raise ValueError(f"{label} is missing required columns: {missing}")

    index = ohlcv.index
    if index.hasnans:
        raise ValueError(f"{label} has a bar with no date")
    if not index.is_unique:
        raise ValueError(f"{label} has duplicate bars, first at {index[index.duplicated()][0]}")
    if not index.is_monotonic_increasing:
        raise ValueError(f"{label} bars are not in chronological order")

    prices = ohlcv[_PRICE_COLUMNS]
    slack = prices["high"].abs() * _RELATIVE_TOLERANCE
    checks = {
        "a missing or non-finite value": ~np.isfinite(ohlcv[REQUIRED_COLUMNS]).all(axis=1),
        "a price that is not positive": (prices <= 0).any(axis=1),
        "negative volume": ohlcv["volume"] < 0,
        "open or close outside the high-low range": (
            (prices[["open", "close"]].max(axis=1) > prices["high"] + slack)
            | (prices[["open", "close"]].min(axis=1) < prices["low"] - slack)
        ),
    }
    for problem, bad in checks.items():
        if bad.any():
            raise ValueError(
                f"{label} has {problem} in {int(bad.sum())} bar(s), first at {index[bad][0]}"
            )
