"""Performance analytics computed from an equity curve.

Win rate is defined per-bar (fraction of steps with a non-negative equity
change) rather than per-round-trip-trade, since the broker doesn't track
FIFO cost basis across partial rebalances -- this is the standard choice
for a continuously-rebalanced exposure strategy rather than discrete
buy/sell pairs.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from macro_regime_trader.config import Settings, get_settings


def rebase(equity: pd.Series, starting_balance: float) -> pd.Series:
    """Rescale an equity curve so it starts at ``starting_balance``.

    Lives here rather than in the engine because both the strategy curve and
    the benchmark curves need it: benchmarks are simulated over the full
    warmup+evaluation frame and then sliced to the evaluation window, at which
    point they must be re-anchored to the same starting capital the strategy
    is anchored to or the comparison is not like-for-like.
    """
    if equity.empty or equity.iloc[0] == 0:
        return equity
    return equity / equity.iloc[0] * starting_balance


def periodic_returns(equity_curve: pd.Series) -> pd.Series:
    return equity_curve.pct_change().dropna()


def total_return(equity_curve: pd.Series) -> float:
    if len(equity_curve) < 2:
        return 0.0
    return float(equity_curve.iloc[-1] / equity_curve.iloc[0] - 1.0)


def sharpe_ratio(
    equity_curve: pd.Series,
    periods_per_year: int = 252,
    risk_free_rate: float | pd.Series = 0.0,
) -> float:
    """Annualized Sharpe ratio of ``equity_curve``, net of ``risk_free_rate``.

    The risk-free rate is not optional bookkeeping here. This simulation credits
    idle cash a yield inside the strategy's equity curve (``cash_yield_rate``),
    so a strategy that simply sat in cash would post a positive "return". With
    rf = 0 that carry is booked as alpha, and against a fully-invested benchmark
    that earns no such credit it is booked twice. Subtracting the same short
    rate from every model's returns puts them back on the same footing.
    """
    returns = periodic_returns(equity_curve)
    if len(returns) < 2:
        return 0.0
    if isinstance(risk_free_rate, pd.Series):
        risk_free_rate = risk_free_rate.reindex(returns.index)
    excess = returns - risk_free_rate / periods_per_year
    if excess.std(ddof=1) == 0:
        return 0.0
    return float(excess.mean() / excess.std(ddof=1) * np.sqrt(periods_per_year))


def max_drawdown(equity_curve: pd.Series) -> float:
    if equity_curve.empty:
        return 0.0
    running_peak = equity_curve.cummax()
    drawdown = equity_curve / running_peak - 1.0
    return float(drawdown.min())


def win_rate(equity_curve: pd.Series) -> float:
    returns = periodic_returns(equity_curve)
    if returns.empty:
        return 0.0
    return float((returns > 0).mean())


def compute_metrics(
    equity_curve: pd.Series,
    settings: Settings | None = None,
    cash_rate: pd.Series | None = None,
) -> dict[str, float]:
    """Headline metrics for one equity curve, using the run's own rate assumptions.

    The cash rate doubles as the short-rate proxy: it is what the broker
    credits on idle cash, what the benchmarks credit on their idle cash, and
    what Sharpe subtracts. The same rate, applied identically everywhere, is the
    only way the three models stay comparable. Pass the ``cash_rates`` of the
    bars that were simulated; without them the fixed ``cash_yield_rate`` is used.
    """
    settings = settings or get_settings()
    return {
        "total_return": total_return(equity_curve),
        "sharpe_ratio": sharpe_ratio(
            equity_curve,
            settings.trading_days_per_year,
            settings.cash_yield_rate if cash_rate is None else cash_rate,
        ),
        "max_drawdown": max_drawdown(equity_curve),
        "win_rate": win_rate(equity_curve),
    }
