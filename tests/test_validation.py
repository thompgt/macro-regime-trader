"""Tests for the checks that stop bad bars reaching a simulation."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from macro_regime_trader.backtest.engine import run_backtest
from macro_regime_trader.data.validation import validate_ohlcv


def _frame() -> pd.DataFrame:
    return pd.DataFrame(
        {"open": 100.0, "high": 101.0, "low": 99.0, "close": 100.5, "volume": 1000.0},
        index=pd.date_range("2024-01-01", periods=5, freq="B"),
    )


def test_clean_frame_passes():
    validate_ohlcv(_frame())


@pytest.mark.parametrize(("close", "warns"), [(105.0, True), (101.0 * (1 + 1e-9), False)])
def test_close_outside_the_range_warns_but_is_accepted(caplog, close, warns):
    """Yahoo has such bars for real FX pairs; rounding error is not worth a warning."""
    frame = _frame()
    frame.loc[frame.index[2], "close"] = close
    with caplog.at_level("WARNING"):
        validate_ohlcv(frame)
    assert ("outside the high-low range" in caplog.text) is warns


@pytest.mark.parametrize(
    ("column", "value", "message"),
    [
        ("close", np.nan, "missing or non-finite"),
        ("open", np.inf, "missing or non-finite"),
        ("low", 0.0, "not positive"),
        ("volume", -1.0, "negative volume"),
    ],
)
def test_bad_value_is_rejected_and_located(column, value, message):
    frame = _frame()
    frame.loc[frame.index[2], column] = value
    with pytest.raises(ValueError, match=f"{message}.*2024-01-03"):
        validate_ohlcv(frame)


def test_index_problems_are_rejected():
    frame = _frame()
    with pytest.raises(ValueError, match="duplicate bars.*2024-01-02"):
        validate_ohlcv(pd.concat([frame, frame.iloc[[1]]]).sort_index())
    with pytest.raises(ValueError, match="chronological"):
        validate_ohlcv(frame.iloc[::-1])
    with pytest.raises(ValueError, match="missing required columns"):
        validate_ohlcv(frame.drop(columns="volume"))


def test_backtest_refuses_a_missing_close():
    """It used to return NaN equity from that bar on, beside a plausible Sharpe."""
    frame = _frame()
    frame.loc[frame.index[2], "close"] = np.nan
    with pytest.raises(ValueError, match="non-finite"):
        run_backtest(frame)
