"""Backtest engine: wires MacroRegimeEngine -> StrategyManager -> RiskManager -> MockBroker
together into a single sequential simulation, plus walk-forward windowing for
out-of-sample reporting.
"""

from __future__ import annotations

from dataclasses import dataclass

import pandas as pd

from macro_regime_trader.backtest.analytics import rebase
from macro_regime_trader.config import Settings, get_settings
from macro_regime_trader.core.macro_engine import MacroRegimeEngine
from macro_regime_trader.core.risk_manager import RiskManager
from macro_regime_trader.core.strategies import StrategyManager
from macro_regime_trader.data.treasury import cash_rates
from macro_regime_trader.data.validation import validate_ohlcv
from macro_regime_trader.simulation.mock_broker import MockBroker

# ``rebase`` moved to analytics (benchmarks need it too); re-exported here
# because callers have long imported it from the engine.
__all__ = [
    "BacktestResult",
    "chain_walk_forward_equity",
    "rebase",
    "run_backtest",
    "run_backtest_from",
    "run_walk_forward_backtest",
    "walk_forward_windows",
]


@dataclass
class BacktestResult:
    equity_curve: pd.Series
    regimes: pd.Series
    ledger: pd.DataFrame
    exposure: pd.Series
    # Equity at the close before the first reported bar. A walk-forward window
    # needs it to keep the return earned *into* its first bar. None means the
    # first bar has no predecessor to earn a return from.
    prior_equity: float | None = None


def run_backtest(ohlcv: pd.DataFrame, settings: Settings | None = None) -> BacktestResult:
    """Run the full sequential simulation over every bar in ``ohlcv``.

    Execution is deliberately lagged by one bar: the signal computed from the
    close of bar ``t - 1`` is what trades at the close of bar ``t``. Acting on
    the same close that produced the signal would be a (mild but real)
    lookahead, and it flatters stop-loss behaviour in particular.

    The risk gate runs on the same clock. It judges the loss realized at the
    close of bar ``t - 1`` and its verdict fills at bar ``t``, so a crash bar is
    held to its close and the exit pays the next bar's price.
    """
    settings = settings or get_settings()
    validate_ohlcv(ohlcv)

    engine = MacroRegimeEngine(settings)
    strategy = StrategyManager(settings)
    # persist_lock=False: a backtest's RiskManager lives and dies inside this
    # call, so writing TRADING_LOCKED.json would only litter the user's working
    # directory with a file nothing here ever reads -- and risk a stale one
    # locking an unrelated later run. The in-memory lock still applies.
    risk = RiskManager(settings, persist_lock=False)
    broker = MockBroker(settings)

    regimes = engine.classify(ohlcv)
    signals = strategy.generate_signals(ohlcv, regimes)

    # signals[i] is derived from bar i's close, so it is only actionable from
    # bar i + 1 onward. Bar 0 therefore trades on no signal at all (flat).
    lagged_signals = [None, *signals[:-1]]

    rates = cash_rates(ohlcv, settings)
    exposures: list[float] = []
    cooldown_remaining = 0
    # Account equity at the last two closes, the most recent one last. This is
    # everything the risk gate may know when bar t's order is decided.
    session_start_equity: float | None = None
    session_end_equity: float | None = None

    for (timestamp, row), signal, rate in zip(ohlcv.iterrows(), lagged_signals, rates, strict=True):
        price = float(row["close"])

        if signal is None or session_end_equity is None:
            exposures.append(0.0)
            broker.step(timestamp, price, 0.0, None, rate)
            session_end_equity = broker.total_equity(price)
            continue

        # On a daily index a bar *is* a session, so the breaker compares the last
        # close with the one before it. The two must stay distinct: passing the
        # same equity as baseline and current value once made the measured loss
        # identically zero and the breaker dead code.
        if session_start_equity is not None:
            risk.reset_session(session_start_equity)
        decision = risk.validate(signal, current_equity=session_end_equity)
        exposure = decision.adjusted_exposure if decision.approved else 0.0
        stop = signal.stop_price if decision.approved else None

        # After a forced stop-out, stand down for a few bars rather than
        # immediately buying back into the move that just stopped us out.
        if cooldown_remaining > 0:
            cooldown_remaining -= 1
            exposure = 0.0
            stop = None

        fill = broker.step(timestamp, price, exposure, stop, rate)
        if fill.reason == "stop_loss":
            cooldown_remaining = settings.reentry_cooldown_bars

        # Record the exposure actually held after the bar, not the target that
        # was requested: the broker's no-trade band may have deferred the trade.
        equity_after = broker.total_equity(price)
        exposures.append(broker.position_qty * price / equity_after if equity_after else 0.0)
        session_start_equity, session_end_equity = session_end_equity, equity_after

    equity_curve = pd.Series(broker.equity_curve, index=ohlcv.index, name="strategy")
    return BacktestResult(
        equity_curve=equity_curve,
        regimes=regimes,
        ledger=broker.ledger,
        exposure=pd.Series(exposures, index=ohlcv.index, name="exposure"),
    )


def run_backtest_from(
    ohlcv: pd.DataFrame,
    evaluation_start: object,
    settings: Settings | None = None,
) -> BacktestResult:
    """Backtest over all of ``ohlcv`` but report only from ``evaluation_start``.

    Bars before ``evaluation_start`` are consumed purely as indicator warmup.
    This keeps the strategy/benchmark comparison like-for-like: otherwise the
    strategy is unclassified and therefore flat for its first ~100 bars while
    buy-and-hold is fully invested from bar one, which penalizes the strategy
    for a data-availability artifact rather than for its signal.

    The returned equity curve is rebased to ``settings.starting_balance`` at
    ``evaluation_start`` so it is directly comparable to a benchmark curve
    computed over the same window.
    """
    settings = settings or get_settings()
    full = run_backtest(ohlcv, settings)

    index = full.equity_curve.loc[evaluation_start:].index
    if index.empty:
        raise ValueError(
            f"No bars at or after evaluation_start={evaluation_start!r}; nothing to evaluate."
        )

    return BacktestResult(
        equity_curve=rebase(full.equity_curve.loc[index], settings.starting_balance).rename(
            "strategy"
        ),
        regimes=full.regimes.loc[index],
        ledger=full.ledger[full.ledger["timestamp"].isin(index)],
        exposure=full.exposure.loc[index],
    )


def chain_walk_forward_equity(results: list[BacktestResult], starting_balance: float) -> pd.Series:
    """Link per-window out-of-sample equity curves into one continuous curve.

    Each walk-forward window is an *independent* simulation that restarts the
    broker at ``starting_balance``, so the windows' absolute equity levels are
    not comparable. Concatenating them directly injects an artificial jump at
    every window boundary, which corrupts the return series precisely at the
    seams -- the reported total return then reflects those discontinuities
    rather than the strategy. Compounding each window's *within-window* returns
    onto a running balance is the correct way to splice them.

    The return *into* a window's first bar is part of that window too, so each
    one is measured from its ``prior_equity``. Measuring from the first bar
    instead would record a zero return there, once per window.
    """
    if not results:
        return pd.Series(dtype=float, name="strategy")

    segments: list[pd.Series] = []
    level = starting_balance
    for result in results:
        curve = result.equity_curve
        if curve.empty:
            continue
        base = result.prior_equity if result.prior_equity is not None else curve.iloc[0]
        segment = curve / base * level
        segments.append(segment)
        level = float(segment.iloc[-1])

    if not segments:
        return pd.Series(dtype=float, name="strategy")

    chained = pd.concat(segments).sort_index()
    chained = chained[~chained.index.duplicated(keep="first")]
    return rebase(chained, starting_balance).rename("strategy")


def walk_forward_windows(
    n_bars: int, train_window: int, test_window: int
) -> list[tuple[slice, slice]]:
    """Rolling (train_slice, test_slice) index-position pairs.

    The train segment serves as indicator warmup (EMA/Donchian/ATR history)
    only; nothing is refit inside the loop, so each test window is out of sample
    *with respect to the indicator state*.

    It is **not** out of sample with respect to the configuration. Read
    ``config.py`` and the fitting is documented in the comments: the rebalance
    band was raised 0.08 -> 0.25 because it "improved return, Sharpe and
    drawdown", the kill switch 0.35 -> 0.50 because 0.35 fired during ordinary
    2008/2020-scale declines, and the ATR stop was disabled because it "cost
    both return and Sharpe". Those choices were made by looking at results on
    the same SPY history this walk-forward runs over. Re-running a configuration
    selected on the full sample across rolling windows of that same sample
    cannot detect the resulting selection bias -- every window inherits it.

    So treat walk-forward here as a check that the *signal* is not being fit
    bar-by-bar, not as an out-of-sample validation of the parameter set. A
    genuinely clean read requires a holdout never looked at during
    configuration, or a different asset entirely (see the ticker-decade grid in
    the README, where the failures are visible).
    """
    windows = []
    start = 0
    while start + train_window + test_window <= n_bars:
        train_slice = slice(start, start + train_window)
        test_slice = slice(start + train_window, start + train_window + test_window)
        windows.append((train_slice, test_slice))
        start += test_window
    return windows


def run_walk_forward_backtest(
    ohlcv: pd.DataFrame,
    settings: Settings | None = None,
    evaluation_start: str | pd.Timestamp | None = None,
) -> list[BacktestResult]:
    """Run one independent backtest per walk-forward window, each warmed up on its
    own train segment and evaluated on its OOS test segment.

    With ``evaluation_start``, the first test window begins at the first bar on
    or after it, so nothing earlier is reported. If ``ohlcv`` holds less than one
    train window before that date, reporting begins as soon as one is available.
    """
    settings = settings or get_settings()

    # A train window shorter than the engine's own lookbacks does not produce a
    # warmed-up version of this strategy -- it produces a different strategy,
    # because the relaxed min_periods substitute a shorter trend MA and a
    # truncated volatility distribution. Comparing that to the full-sample run
    # is meaningless, and it fails in the flattering direction: the truncated
    # vol rank makes fewer bars look "elevated", so the book stays larger.
    required = settings.required_warmup_bars
    if settings.train_window < required:
        raise ValueError(
            f"train_window={settings.train_window} is shorter than the engine's own "
            f"lookbacks (needs >= {required} bars: max of ema_slow, trend_window, "
            f"reclaim_window, volume_zscore_window, realized_vol_window + "
            f"realized_vol_lookback). Walk-forward windows would run a different "
            f"strategy than the full-sample run they are compared against."
        )

    if evaluation_start is not None:
        first_test_bar = int((ohlcv.index < pd.Timestamp(evaluation_start)).sum())
        ohlcv = ohlcv.iloc[max(0, first_test_bar - settings.train_window) :]

    windows = walk_forward_windows(len(ohlcv), settings.train_window, settings.test_window)

    results = []
    for train_slice, test_slice in windows:
        warmup_and_test = ohlcv.iloc[train_slice.start : test_slice.stop]
        full_result = run_backtest(warmup_and_test, settings)
        oos_index = ohlcv.index[test_slice]
        results.append(
            BacktestResult(
                equity_curve=full_result.equity_curve.loc[oos_index],
                regimes=full_result.regimes.loc[oos_index],
                ledger=full_result.ledger[full_result.ledger["timestamp"].isin(oos_index)],
                exposure=full_result.exposure.loc[oos_index],
                prior_equity=float(full_result.equity_curve.iloc[settings.train_window - 1]),
            )
        )
    return results
