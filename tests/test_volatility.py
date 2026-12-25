"""Tests for the HAR volatility forecast."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from macro_regime_trader.config import Settings
from macro_regime_trader.core.indicators import realized_volatility
from macro_regime_trader.core.strategies import StrategyManager
from macro_regime_trader.core.volatility import (
    MIN_TRAINING_BARS,
    future_variance,
    har_volatility,
    qlike,
)


def _bars(n: int = 900, seed: int = 5) -> pd.DataFrame:
    """Prices whose volatility drifts and reverts, with a matching daily range."""
    rng = np.random.default_rng(seed)
    log_vol = np.zeros(n)
    for i in range(1, n):
        log_vol[i] = 0.95 * log_vol[i - 1] + rng.normal(0, 0.2)
    steps = rng.normal(size=(n, 20)) * (0.01 * np.exp(log_vol) / np.sqrt(20))[:, None]
    path = np.cumsum(steps, axis=1)
    before = np.concatenate([[0.0], np.cumsum(path[:, -1])[:-1]])
    opened = 100 * np.exp(before)
    return pd.DataFrame(
        {
            "open": opened,
            "high": opened * np.exp(np.maximum(path.max(axis=1), 0)),
            "low": opened * np.exp(np.minimum(path.min(axis=1), 0)),
            "close": opened * np.exp(path[:, -1]),
            "volume": 1e6,
        },
        index=pd.bdate_range("2015-01-01", periods=n),
    )


def test_outcome_starts_with_the_first_return_a_signal_can_earn():
    close = pd.Series(np.exp(np.cumsum([0, 1, 2, 3, 4, 5, 6, 7.0])))
    assert future_variance(close)[0] == pytest.approx(np.mean([4, 9, 16, 25, 36]))
    assert future_variance(close)[2:].isna().all()


def test_a_forecast_does_not_change_when_later_bars_arrive():
    bars = _bars()
    full = har_volatility(bars)
    for n in (MIN_TRAINING_BARS + 30, 500, 777):
        pd.testing.assert_series_equal(har_volatility(bars.iloc[:n]), full.iloc[:n])


def test_short_history_falls_back_to_realized_volatility():
    bars = _bars(MIN_TRAINING_BARS)
    pd.testing.assert_series_equal(
        har_volatility(bars), realized_volatility(bars["close"], 20), check_names=False
    )


def test_it_beats_trailing_volatility_when_volatility_really_does_cluster():
    bars = _bars(3000)
    outcome = future_variance(bars["close"])
    har = qlike(outcome, har_volatility(bars) ** 2 / 252).iloc[600:].mean()
    trailing = qlike(outcome, realized_volatility(bars["close"], 20) ** 2 / 252).iloc[600:].mean()
    assert har < trailing


def test_the_setting_changes_only_the_volatility_used_for_sizing():
    bars = _bars(600)
    default = StrategyManager(Settings()).indicators(bars)
    har = StrategyManager(Settings(volatility_model="har")).indicators(bars)
    pd.testing.assert_series_equal(default["realized_vol"], har["realized_vol"])
    assert not default["vol_scalar"].equals(har["vol_scalar"])
