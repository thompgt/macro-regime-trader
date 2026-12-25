"""Runs a backtest and shapes it for display.

Shared by the Streamlit page and the web API, so both show the same numbers.
"""

from __future__ import annotations

import pandas as pd

from macro_regime_trader.backtest.benchmarks import evaluate_benchmarks
from macro_regime_trader.backtest.engine import BacktestResult, run_backtest_from
from macro_regime_trader.config import Settings, get_settings
from macro_regime_trader.data.treasury import TreasuryProvider, attach_treasury
from macro_regime_trader.data.yfinance_provider import YFinanceProvider
from macro_regime_trader.research import check_holdout


def load_bars(ticker: str, start: str, end: str | None, settings: Settings) -> pd.DataFrame:
    """Bars from far enough before ``start`` to warm up the indicators, with Treasury yields."""
    fetch_start = pd.Timestamp(start) - pd.Timedelta(days=settings.warmup_calendar_days)
    provider = YFinanceProvider(cache_dir=settings.data_cache_dir)
    ohlcv = provider.get_ohlcv(ticker, start=fetch_start.strftime("%Y-%m-%d"), end=end)
    if settings.historical_rates and not ohlcv.empty:
        ohlcv = attach_treasury(ohlcv, TreasuryProvider(settings.data_cache_dir))
    return ohlcv


def fetch_and_run(
    ticker: str,
    start: str,
    end: str | None,
) -> tuple[pd.DataFrame, BacktestResult]:
    """Fetch OHLCV data and run the backtest over an indicator-warmed window.

    Extra history is fetched *before* ``start`` and used only to warm up
    indicators, so the reported window compares a fully-warmed strategy against
    a fully-invested benchmark. Without it the strategy is unclassified and flat
    for its first ~100 bars and looks worse than it is.
    """
    settings = get_settings()
    check_holdout(ticker, settings)
    ohlcv = load_bars(ticker, start, end, settings)
    if ohlcv.empty:
        return ohlcv, None  # type: ignore[return-value]

    result = run_backtest_from(ohlcv, pd.Timestamp(start), settings)
    # The *full* frame is returned, warmup bars included, because the benchmarks
    # must be warmed on the same history the strategy was.
    return ohlcv, result


def build_equity_comparison(
    result: BacktestResult, ohlcv: pd.DataFrame, settings: Settings
) -> pd.DataFrame:
    """Combine strategy equity with benchmark curves into one DataFrame for charting.

    ``ohlcv`` is the full warmup+evaluation frame; the benchmarks are simulated
    across all of it and then sliced to the strategy's reported window, so the
    200-DMA benchmark is not stranded in cash through a warmup the strategy got.
    """
    benchmarks = evaluate_benchmarks(ohlcv, result.equity_curve.index, settings)
    return pd.DataFrame({"strategy": result.equity_curve, **benchmarks})


def latest_regime(regimes: pd.Series) -> str | None:
    """Return the most recent non-null regime label, or None if unavailable."""
    valid = regimes.dropna()
    if valid.empty:
        return None
    last = valid.iloc[-1]
    return last.value if hasattr(last, "value") else str(last)


def drawdown_frame(equity_comparison: pd.DataFrame) -> pd.DataFrame:
    """Drawdown-from-running-peak for each equity curve."""
    return equity_comparison.apply(lambda col: col / col.cummax() - 1.0)


def executed_trades(ledger: pd.DataFrame) -> pd.DataFrame:
    """Actual fills, newest first. The ledger also has a ``hold`` row per idle bar."""
    return ledger[ledger["side"] != "hold"].sort_values("timestamp", ascending=False)
