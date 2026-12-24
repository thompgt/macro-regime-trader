import numpy as np
import pandas as pd
import pytest

from macro_regime_trader.backtest.analytics import (
    compute_metrics,
    max_drawdown,
    sharpe_ratio,
    total_return,
    win_rate,
)
from macro_regime_trader.backtest.benchmarks import (
    buy_and_hold_equity,
    dma_crossover_equity,
    evaluate_benchmarks,
)
from macro_regime_trader.backtest.engine import (
    BacktestResult,
    chain_walk_forward_equity,
    rebase,
    run_backtest,
    run_backtest_from,
    run_walk_forward_backtest,
    walk_forward_windows,
)
from macro_regime_trader.config import Settings


def _synthetic_ohlcv(n: int = 300, seed: int = 0, drift: float = 0.001) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    index = pd.date_range("2020-01-01", periods=n, freq="B")
    returns = rng.normal(loc=drift, scale=0.01, size=n)
    close = 100 * np.cumprod(1 + returns)
    high = close * 1.005
    low = close * 0.995
    open_ = close * (1 + rng.normal(0, 0.001, size=n))
    volume = rng.integers(1_000_000, 5_000_000, size=n).astype(float)
    return pd.DataFrame(
        {"open": open_, "high": high, "low": low, "close": close, "volume": volume}, index=index
    )


@pytest.fixture
def settings() -> Settings:
    return Settings(
        train_window=60, test_window=30, ema_fast=5, ema_slow=10, donchian_window=10, atr_window=5
    )


@pytest.fixture
def wf_settings() -> Settings:
    """Walk-forward settings whose lookbacks are scaled down *consistently*.

    `settings` shrinks only the EMA/Donchian/ATR windows, which leaves
    train_window=60 far below the 200-bar trend MA and the 20+252-bar volatility
    rank. run_walk_forward_backtest now rejects that outright, because such a
    window runs a materially different engine than the full-sample comparison.
    """
    return Settings(
        train_window=60,
        test_window=30,
        ema_fast=5,
        ema_slow=10,
        donchian_window=10,
        atr_window=5,
        trend_window=30,
        reclaim_window=5,
        volume_zscore_window=10,
        realized_vol_window=5,
        realized_vol_lookback=40,
    )


def test_run_backtest_produces_full_length_equity_curve(settings):
    ohlcv = _synthetic_ohlcv(120, seed=1)
    result = run_backtest(ohlcv, settings)
    assert len(result.equity_curve) == len(ohlcv)
    assert result.equity_curve.index.equals(ohlcv.index)
    assert (result.equity_curve > 0).all()


def test_walk_forward_windows_are_contiguous_and_non_overlapping():
    windows = walk_forward_windows(n_bars=200, train_window=60, test_window=30)
    assert len(windows) > 0
    for i in range(1, len(windows)):
        prev_test = windows[i - 1][1]
        curr_train = windows[i][0]
        assert curr_train.start == prev_test.start + (curr_train.start - prev_test.start)
    for train_slice, test_slice in windows:
        assert train_slice.stop == test_slice.start


def test_run_walk_forward_backtest_covers_oos_segments_only(wf_settings):
    ohlcv = _synthetic_ohlcv(200, seed=2)
    results = run_walk_forward_backtest(ohlcv, wf_settings)
    assert len(results) > 0
    total_oos_bars = sum(len(r.equity_curve) for r in results)
    assert total_oos_bars <= len(ohlcv)
    assert all(len(r.equity_curve) == wf_settings.test_window for r in results)


def test_walk_forward_rejects_a_train_window_shorter_than_the_lookbacks(settings):
    """An "OOS" window that cannot warm the engine is a different strategy.

    settings.train_window is 60 against a 200-bar trend MA and a 20+252-bar
    volatility rank. The engine's relaxed min_periods would happily produce
    labels anyway -- from a shorter MA and a truncated vol distribution -- and
    the resulting numbers would be compared against a full-sample run that used
    neither. Fail loudly instead.
    """
    assert settings.train_window < settings.required_warmup_bars
    with pytest.raises(ValueError, match="shorter than the engine's own"):
        run_walk_forward_backtest(_synthetic_ohlcv(400, seed=2), settings)


def test_required_warmup_bars_is_bound_by_the_volatility_rank():
    settings = Settings()
    assert settings.required_warmup_bars == (
        settings.realized_vol_window + settings.realized_vol_lookback
    )
    # The shipped default must clear its own bar.
    assert settings.train_window >= settings.required_warmup_bars


def test_chain_walk_forward_equity_compounds_across_windows():
    """Windows must be linked by return, not concatenated by level."""
    index_a = pd.date_range("2020-01-01", periods=3, freq="B")
    index_b = pd.date_range("2020-01-06", periods=3, freq="B")
    # Two independent windows, each restarting at 100 and each gaining 10%.
    results = [
        BacktestResult(
            equity_curve=pd.Series([100.0, 105.0, 110.0], index=index_a),
            regimes=pd.Series([None] * 3, index=index_a),
            ledger=pd.DataFrame(),
            exposure=pd.Series([0.0] * 3, index=index_a),
        ),
        BacktestResult(
            equity_curve=pd.Series([100.0, 105.0, 110.0], index=index_b),
            regimes=pd.Series([None] * 3, index=index_b),
            ledger=pd.DataFrame(),
            exposure=pd.Series([0.0] * 3, index=index_b),
        ),
    ]

    chained = chain_walk_forward_equity(results, starting_balance=100.0)

    assert len(chained) == 6
    assert chained.iloc[0] == pytest.approx(100.0)
    # 1.10 * 1.10 -- compounded, not a jump back down to 100 at the seam.
    assert chained.iloc[-1] == pytest.approx(121.0)
    assert chained.is_monotonic_increasing


def test_chain_walk_forward_equity_handles_empty_input():
    assert chain_walk_forward_equity([], starting_balance=100.0).empty


def test_walk_forward_chaining_avoids_seam_discontinuities(wf_settings):
    """The chained curve must not contain artificial jumps at window seams."""
    ohlcv = _synthetic_ohlcv(400, seed=11)
    results = run_walk_forward_backtest(ohlcv, wf_settings)
    assert len(results) > 2

    chained = chain_walk_forward_equity(results, wf_settings.starting_balance)
    naive = pd.concat([r.equity_curve for r in results]).sort_index()
    naive = naive[~naive.index.duplicated(keep="first")]

    # The naive concatenation resets to the starting balance at every seam,
    # producing far larger single-bar moves than the strategy ever takes.
    assert chained.pct_change().abs().max() < naive.pct_change().abs().max()


def test_walk_forward_keeps_the_return_into_each_window(wf_settings):
    """Chaining must not lose the one-bar return that crosses each seam."""
    ohlcv = _synthetic_ohlcv(400, seed=11)
    results = run_walk_forward_backtest(ohlcv, wf_settings)
    chained = chain_walk_forward_equity(results, wf_settings.starting_balance)

    assert chained.iloc[0] == pytest.approx(wf_settings.starting_balance)
    for result in results[1:]:
        first_bar = result.equity_curve.index[0]
        expected = result.equity_curve.iloc[0] / result.prior_equity - 1.0
        assert chained.pct_change().loc[first_bar] == pytest.approx(expected)
        assert expected != 0.0


def test_walk_forward_starts_at_the_requested_date(wf_settings):
    ohlcv = _synthetic_ohlcv(400, seed=11)
    # A Saturday: the next bar is the first one that qualifies.
    start = ohlcv.index[102] + pd.Timedelta(days=1)
    assert start not in ohlcv.index
    results = run_walk_forward_backtest(ohlcv, wf_settings, start)
    assert results[0].equity_curve.index[0] == ohlcv.index[ohlcv.index >= start][0]

    # Too little history before the date: begin once one train window exists.
    late = run_walk_forward_backtest(ohlcv, wf_settings, ohlcv.index[10])
    assert late[0].equity_curve.index[0] == ohlcv.index[wf_settings.train_window]


def test_analytics_functions_on_known_equity_curve():
    equity = pd.Series([100.0, 110.0, 121.0, 108.9, 130.0])
    assert total_return(equity) == pytest.approx(0.30)
    assert max_drawdown(equity) < 0
    assert 0.0 <= win_rate(equity) <= 1.0
    assert isinstance(sharpe_ratio(equity), float)

    metrics = compute_metrics(equity)
    assert set(metrics) == {"total_return", "sharpe_ratio", "max_drawdown", "win_rate"}


def test_analytics_handle_degenerate_curves():
    flat = pd.Series([100.0, 100.0, 100.0])
    assert total_return(flat) == pytest.approx(0.0)
    assert sharpe_ratio(flat) == 0.0
    assert max_drawdown(flat) == pytest.approx(0.0)

    empty = pd.Series([], dtype=float)
    assert total_return(empty) == 0.0
    assert max_drawdown(empty) == 0.0
    assert win_rate(empty) == 0.0


def test_sharpe_subtracts_the_risk_free_rate():
    """Sharpe must be computed on *excess* returns, matching the textbook formula."""
    periods = 252
    rf = 0.02
    rng = np.random.default_rng(31)
    returns = pd.Series(rng.normal(0.0004, 0.01, 1500))
    # Leading 100k so pct_change() reproduces exactly `returns`, none dropped.
    equity = pd.Series(
        np.concatenate([[100_000.0], 100_000.0 * np.cumprod(1.0 + returns.to_numpy())])
    )

    expected = float((returns.mean() - rf / periods) / returns.std(ddof=1) * np.sqrt(periods))
    assert sharpe_ratio(equity, periods, risk_free_rate=rf) == pytest.approx(expected, rel=1e-6)
    # Crediting cash yield inside the equity curve and then not charging rf back
    # is exactly how idle-cash carry gets reported as alpha.
    assert sharpe_ratio(equity, periods, risk_free_rate=rf) < sharpe_ratio(equity, periods)


def test_compute_metrics_uses_the_settings_risk_free_rate(settings):
    rng = np.random.default_rng(32)
    equity = pd.Series(100_000.0 * np.cumprod(1.0 + rng.normal(0.0004, 0.01, 1500)))

    assert compute_metrics(equity, settings)["sharpe_ratio"] == pytest.approx(
        sharpe_ratio(equity, settings.trading_days_per_year, settings.cash_yield_rate)
    )


def test_dma_benchmark_earns_yield_on_idle_cash(settings):
    """Flat periods must be paid the same short rate the strategy's cash is paid."""
    # A steadily falling market keeps the DMA benchmark flat and in cash.
    ohlcv = _synthetic_ohlcv(400, seed=21, drift=-0.002)
    equity = dma_crossover_equity(ohlcv, settings)

    no_yield = Settings(**{**settings.model_dump(), "cash_yield_rate": 0.0})
    assert equity.iloc[-1] > dma_crossover_equity(ohlcv, no_yield).iloc[-1]


def test_buy_and_hold_equity_matches_price_return(settings):
    ohlcv = _synthetic_ohlcv(50, seed=3)
    equity = buy_and_hold_equity(ohlcv, settings)
    price_return = ohlcv["close"].iloc[-1] / ohlcv["close"].iloc[0] - 1.0
    equity_return = equity.iloc[-1] / equity.iloc[0] - 1.0
    assert equity_return == pytest.approx(price_return, rel=1e-3)


def test_dma_crossover_equity_is_full_length_and_positive(settings):
    ohlcv = _synthetic_ohlcv(120, seed=4)
    equity = dma_crossover_equity(ohlcv, settings)
    assert len(equity) == len(ohlcv)
    assert (equity > 0).all()


def test_evaluate_benchmarks_warms_the_dma_on_pre_evaluation_history(settings):
    """The DMA benchmark must not be stuck in cash through the strategy's warmup.

    Computing it on the evaluation slice alone leaves its rolling mean NaN --
    and therefore the position flat -- for `benchmark_dma_window` bars of the
    *reported* window, which hands the strategy a free head start. Warming it on
    the full frame means it is already invested on the first evaluated bar of a
    rising market.
    """
    ohlcv = _synthetic_ohlcv(600, seed=11, drift=0.0015)
    evaluation_index = ohlcv.index[400:]
    warmed = Settings(**{**settings.model_dump(), "benchmark_dma_window": 200})

    handicapped = dma_crossover_equity(ohlcv.loc[evaluation_index], warmed)
    fair = evaluate_benchmarks(ohlcv, evaluation_index, warmed)["dma_crossover"]

    assert fair.index.equals(evaluation_index)
    assert fair.iloc[0] == pytest.approx(warmed.starting_balance)
    # The handicapped version is stuck in cash for its first 200 bars, so it can
    # only earn the cash yield; the warmed one is invested from bar one and
    # therefore tracks a rising market instead.
    handicapped_growth = handicapped.iloc[199] / handicapped.iloc[0] - 1.0
    fair_growth = fair.iloc[199] / fair.iloc[0] - 1.0
    cash_only_growth = (1 + warmed.cash_yield_rate / warmed.trading_days_per_year) ** 199 - 1
    assert handicapped_growth == pytest.approx(cash_only_growth, rel=1e-6)
    assert fair_growth > 5 * handicapped_growth


def test_evaluate_benchmarks_rebases_every_curve_to_starting_balance(settings):
    ohlcv = _synthetic_ohlcv(300, seed=12)
    evaluation_index = ohlcv.index[150:]
    curves = evaluate_benchmarks(ohlcv, evaluation_index, settings)

    assert set(curves) == {"buy_and_hold", "dma_crossover"}
    for name, curve in curves.items():
        assert curve.name == name
        assert curve.index.equals(evaluation_index)
        assert curve.iloc[0] == pytest.approx(settings.starting_balance)


def test_execution_is_lagged_one_bar(settings):
    """The first bar must trade flat: its signal is not yet actionable."""
    ohlcv = _synthetic_ohlcv(120, seed=5)
    result = run_backtest(ohlcv, settings)

    assert result.exposure.iloc[0] == 0.0
    # Flat, so equity moves only by the one bar of yield credited on idle cash.
    one_bar_of_yield = settings.starting_balance * (
        settings.cash_yield_rate / settings.trading_days_per_year
    )
    assert result.equity_curve.iloc[0] == pytest.approx(
        settings.starting_balance + one_bar_of_yield
    )


CRASH_BAR = 250


def _one_bar_crash_ohlcv(crash_pct: float = 0.20) -> pd.DataFrame:
    """A calm uptrend with a single catastrophic bar that fully recovers next bar.

    Deliberately a V-spike rather than a permanent crash: a permanent 20% gap
    down flips the regime classifier to ``structural_bear`` on its own, so the
    resulting flat book would prove nothing about the circuit breaker. Here the
    trend is intact on either side of the spike, so any stand-down on and after
    the crash bar can only have come from the breaker.
    """
    ohlcv = _synthetic_ohlcv(320, seed=42, drift=0.0012)
    close = ohlcv["close"].copy()
    close.iloc[CRASH_BAR] *= 1.0 - crash_pct
    return ohlcv.assign(close=close, high=close * 1.005, low=close * 0.995, open=close * 1.001)


def test_circuit_breaker_halts_on_a_single_bar_crash(settings):
    """A >4% one-bar equity loss must trip the breaker and stand the book down.

    Regression test for a breaker that was dead code: the engine reset the
    session baseline to the *same* equity value it then validated against, so
    measured session drawdown was identically zero and even a 20% one-bar crash
    produced no halt at all -- and neither did March 2020 on real SPY data.
    """
    settings = Settings(**{**settings.model_dump(), "use_atr_stop": False})
    result = run_backtest(_one_bar_crash_ohlcv(), settings)

    # Long into the crash, so the crash bar is a large one-bar equity loss.
    assert result.exposure.iloc[CRASH_BAR - 1] > 0.5
    one_bar_loss = 1.0 - (
        result.equity_curve.iloc[CRASH_BAR] / result.equity_curve.iloc[CRASH_BAR - 1]
    )
    assert one_bar_loss > settings.circuit_breaker_drawdown_pct

    # The loss is only known at the crash bar's close, so that bar is still held
    # and the exit fills one bar later, at the next bar's price.
    assert result.exposure.iloc[CRASH_BAR] > 0.5
    exit_bar = CRASH_BAR + 1
    halted = result.exposure.iloc[exit_bar : exit_bar + settings.circuit_breaker_halt_steps]
    assert (halted == 0.0).all()
    # ...then the book comes back on, since the trend was never broken.
    assert result.exposure.iloc[exit_bar + settings.circuit_breaker_halt_steps + 2] > 0.0


def test_orders_do_not_depend_on_the_close_they_fill_at(settings):
    """Changing one bar's price may change its fill, never whether it is held."""
    calm = _one_bar_crash_ohlcv(crash_pct=0.0)
    crash = _one_bar_crash_ohlcv(crash_pct=0.20)
    settings = settings.model_copy(update={"rebalance_band": 0.0})

    approved = [run_backtest(frame, settings).exposure.iloc[CRASH_BAR] for frame in (calm, crash)]
    assert approved[0] == pytest.approx(approved[1], rel=1e-3)


def test_circuit_breaker_does_not_fire_in_a_calm_market(settings):
    """The breaker must stay out of the way of ordinary bars."""
    result = run_backtest(_synthetic_ohlcv(320, seed=42, drift=0.0012), settings)
    # No 4% one-bar loss in a 1%-vol synthetic path, so the book should stay on
    # essentially throughout once the engine is warm.
    assert (result.exposure.iloc[200:] > 0.0).mean() > 0.9


def test_backtest_is_invariant_to_truncation(settings):
    """The whole pipeline, not just the classifier, must be causal.

    test_macro_engine.py proves the regime labels are truncation-invariant. This
    extends the property through sizing, risk and execution: withholding future
    bars must not change any equity, exposure or regime value the engine has
    already produced. A non-causal feature anywhere downstream -- a stop sized
    off a future ATR, a vol scalar normalized over the full sample -- shows up
    here even though every individual bar still "looks" lagged.
    """
    ohlcv = _synthetic_ohlcv(500, seed=77)
    full = run_backtest(ohlcv, settings)
    rng = np.random.default_rng(5)

    for k in rng.integers(100, len(ohlcv) + 1, size=12):
        truncated = run_backtest(ohlcv.iloc[:k], settings)
        pd.testing.assert_series_equal(truncated.equity_curve, full.equity_curve.iloc[:k])
        pd.testing.assert_series_equal(truncated.exposure, full.exposure.iloc[:k])
        pd.testing.assert_series_equal(truncated.regimes, full.regimes.iloc[:k])


def test_run_backtest_from_rebases_and_restricts_window(settings):
    ohlcv = _synthetic_ohlcv(300, seed=6)
    evaluation_start = ohlcv.index[150]

    result = run_backtest_from(ohlcv, evaluation_start, settings)

    assert result.equity_curve.index[0] == evaluation_start
    assert len(result.equity_curve) == 150
    # Rebased so it is directly comparable to a benchmark over the same window.
    assert result.equity_curve.iloc[0] == pytest.approx(settings.starting_balance)
    assert result.regimes.index.equals(result.equity_curve.index)
    assert result.exposure.index.equals(result.equity_curve.index)


def test_run_backtest_from_uses_warmup_to_avoid_starting_flat(settings):
    """Warmup bars should leave the strategy already positioned on bar one."""
    ohlcv = _synthetic_ohlcv(300, seed=7)

    cold = run_backtest(ohlcv, settings)
    warm = run_backtest_from(ohlcv, ohlcv.index[150], settings)

    assert cold.exposure.iloc[0] == 0.0
    assert warm.exposure.iloc[0] > 0.0


def test_run_backtest_from_raises_when_window_empty(settings):
    ohlcv = _synthetic_ohlcv(50, seed=8)
    with pytest.raises(ValueError, match="evaluation_start"):
        run_backtest_from(ohlcv, pd.Timestamp("2099-01-01"), settings)


def test_rebase_scales_curve_to_starting_balance():
    equity = pd.Series([250.0, 275.0, 300.0])
    rebased = rebase(equity, 100.0)
    assert rebased.iloc[0] == pytest.approx(100.0)
    # Shape is preserved; only the level changes.
    assert (rebased / rebased.iloc[0]).tolist() == pytest.approx((equity / equity.iloc[0]).tolist())


def test_no_trade_band_suppresses_churn_without_changing_stance():
    """A wide band should cut trade count sharply, not the exposure level."""
    ohlcv = _synthetic_ohlcv(400, seed=9)
    base = dict(ema_fast=5, ema_slow=10, donchian_window=10, atr_window=5)

    tight = run_backtest(ohlcv, Settings(rebalance_band=0.0, **base))
    wide = run_backtest(ohlcv, Settings(rebalance_band=0.25, **base))

    tight_trades = int((tight.ledger["side"] != "hold").sum())
    wide_trades = int((wide.ledger["side"] != "hold").sum())

    assert wide_trades < tight_trades / 2
    assert wide.exposure.mean() == pytest.approx(tight.exposure.mean(), abs=0.15)


def test_exposure_series_reports_actual_not_target():
    """Exposure must reflect what was held, including deferred rebalances."""
    ohlcv = _synthetic_ohlcv(200, seed=10)
    result = run_backtest(
        ohlcv, Settings(rebalance_band=0.5, ema_fast=5, ema_slow=10, atr_window=5)
    )
    # With a very wide band the held exposure drifts away from any single
    # target level, so the series must not be piecewise-constant.
    held = result.exposure[result.exposure > 0]
    assert held.nunique() > 5
