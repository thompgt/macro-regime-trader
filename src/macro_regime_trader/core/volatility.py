"""HAR volatility forecast: tomorrow's risk from the last day, week and month.

The heterogeneous autoregressive model of Corsi (2009). Everything is causal:
the forecast on bar ``t`` uses bars up to ``t``, and is fitted only on earlier
bars whose outcome had already been seen by then.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from macro_regime_trader.core.indicators import realized_volatility

# A signal from the close of bar t trades at the close of t+1, so the first
# return it earns is that of t+2. The forecast covers the five days from there.
FIRST_DAY = 2
HORIZON = 5
WEEK, MONTH = 5, 22
MIN_TRAINING_BARS = 250
REFIT_EVERY = 21
# A forecast outside this range of the month's variance comes from a bad fit.
_CLIP = (0.1, 10.0)


def daily_variance(ohlcv: pd.DataFrame) -> pd.Series:
    """One day's variance from the overnight move and the high-low range (Parkinson)."""
    overnight = np.log(ohlcv["open"] / ohlcv["close"].shift(1)) ** 2
    intraday = np.log(ohlcv["high"] / ohlcv["low"]) ** 2 / (4 * np.log(2))
    return overnight + intraday


def future_variance(close: pd.Series) -> pd.Series:
    """The outcome: mean squared return over the days a position from bar ``t`` first earns."""
    squared = np.log(close).diff() ** 2
    return squared.rolling(HORIZON).mean().shift(-(FIRST_DAY + HORIZON - 1))


def har_volatility(
    ohlcv: pd.DataFrame, fallback_window: int = 20, trading_days_per_year: int = 252
) -> pd.Series:
    """Annualized volatility forecast for each bar.

    Until there is enough history to fit, it is the ``fallback_window``-day
    realized volatility.
    """
    fallback = realized_volatility(ohlcv["close"], fallback_window, trading_days_per_year)
    day = daily_variance(ohlcv)
    month = day.rolling(MONTH).mean()
    month = month.where(month > 0)
    # Dividing by the month's variance weights calm and wild periods equally.
    # Otherwise a few crisis weeks would decide the whole fit.
    features = np.column_stack(
        [np.ones(len(ohlcv)), day / month, day.rolling(WEEK).mean() / month, 1.0 / month]
    )
    outcome = (future_variance(ohlcv["close"]) / month).to_numpy()
    usable = np.isfinite(features).all(axis=1)

    forecast = np.full(len(ohlcv), np.nan)
    seen_after = FIRST_DAY + HORIZON - 1
    for start in range(MIN_TRAINING_BARS, len(ohlcv), REFIT_EVERY):
        known = max(0, start - seen_after + 1)
        rows = np.flatnonzero(usable[:known] & np.isfinite(outcome[:known]))
        if len(rows) < MIN_TRAINING_BARS:
            continue
        # The last feature is around 10,000 and the others around 1.
        scale = np.abs(features[rows]).mean(axis=0)
        beta = np.linalg.lstsq(features[rows] / scale, outcome[rows], rcond=None)[0] / scale
        block = slice(start, start + REFIT_EVERY)
        forecast[block] = np.clip(features[block] @ beta, *_CLIP)

    volatility = np.sqrt(pd.Series(forecast, index=ohlcv.index) * month * trading_days_per_year)
    return volatility.fillna(fallback)


def qlike(outcome: pd.Series, forecast: pd.Series) -> pd.Series:
    """Loss of a variance forecast: 0 is perfect, and too low costs more than too high."""
    ratio = outcome / forecast
    return ratio - np.log(ratio) - 1.0
