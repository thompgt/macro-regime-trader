"""Reference benchmarks to compare strategy performance against."""

from __future__ import annotations

import pandas as pd

from macro_regime_trader.backtest.analytics import rebase
from macro_regime_trader.config import Settings, get_settings
from macro_regime_trader.data.treasury import cash_rates


def buy_and_hold_equity(ohlcv: pd.DataFrame, settings: Settings | None = None) -> pd.Series:
    settings = settings or get_settings()
    close = ohlcv["close"]
    shares = settings.starting_balance * (1 - settings.slippage_pct) / close.iloc[0]
    return (shares * close).rename("buy_and_hold")


def dma_crossover_equity(ohlcv: pd.DataFrame, settings: Settings | None = None) -> pd.Series:
    """Long-only strategy: fully invested when close > trailing DMA, flat otherwise.

    Uses the prior bar's DMA/position (``.shift(1)``) to decide today's exposure,
    avoiding lookahead bias.

    Idle cash earns the cash rate, exactly as it does inside the strategy's
    own broker. Without this the benchmark is penalized for standing in cash
    while the strategy is paid for it, which shows up as alpha that is really
    just an accounting asymmetry -- and this benchmark stands in cash for a
    large fraction of a typical run.
    """
    settings = settings or get_settings()
    close = ohlcv["close"]
    dma = close.rolling(settings.benchmark_dma_window).mean()
    invested = (close.shift(1) > dma.shift(1)).fillna(False)
    daily_yields = cash_rates(ohlcv, settings) / settings.trading_days_per_year

    cash = settings.starting_balance
    position_qty = 0.0
    equity = []
    for price, is_invested, daily_yield in zip(close, invested, daily_yields, strict=True):
        if cash > 0.0:
            cash *= 1.0 + daily_yield
        target_value = (cash + position_qty * price) * (1.0 if is_invested else 0.0)
        current_value = position_qty * price
        delta_value = target_value - current_value
        if abs(delta_value) > 1e-9:
            slippage_sign = 1 if delta_value > 0 else -1
            fill_price = price * (1 + slippage_sign * settings.slippage_pct)
            delta_qty = delta_value / fill_price
            cash -= delta_qty * fill_price
            position_qty += delta_qty
        equity.append(cash + position_qty * price)

    return pd.Series(equity, index=ohlcv.index, name="dma_crossover")


BENCHMARKS = {
    "buy_and_hold": buy_and_hold_equity,
    "dma_crossover": dma_crossover_equity,
}


def evaluate_benchmarks(
    ohlcv: pd.DataFrame,
    evaluation_index: pd.Index,
    settings: Settings | None = None,
) -> dict[str, pd.Series]:
    """Simulate every benchmark over the *full* frame, then report the evaluation slice.

    This mirrors what :func:`~macro_regime_trader.backtest.engine.run_backtest_from`
    does for the strategy, and it exists because doing anything else silently
    handicaps the benchmarks. ``dma_crossover``'s 200-bar rolling mean is NaN
    for its first 200 bars; feeding it only the evaluation slice therefore
    parks it in cash for ~8 months of an 11-year run while the strategy is
    handed 520 calendar days of warmup by design. Warm the benchmarks on the
    same pre-evaluation history the strategy gets, then slice and rebase to the
    same starting capital, and the comparison is like-for-like.
    """
    settings = settings or get_settings()
    return {
        name: rebase(fn(ohlcv, settings).loc[evaluation_index], settings.starting_balance).rename(
            name
        )
        for name, fn in BENCHMARKS.items()
    }
