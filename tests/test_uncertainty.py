"""Tests for the block-bootstrap uncertainty layer."""

import numpy as np
import pandas as pd
import pytest

from macro_regime_trader.backtest.analytics import compute_metrics
from macro_regime_trader.backtest.uncertainty import (
    _circular_block_indices,
    default_block_size,
    max_drawdown_of_returns,
    metric_confidence_interval,
    paired_drawdown_interval,
    paired_sharpe_test,
    sharpe_of_returns,
    summarize_uncertainty,
    total_return_of_returns,
)
from macro_regime_trader.config import Settings


@pytest.fixture
def settings() -> Settings:
    return Settings()


def _equity_from_returns(returns: np.ndarray, start: float = 100_000.0) -> pd.Series:
    index = pd.date_range("2015-01-01", periods=len(returns) + 1, freq="B")
    return pd.Series(np.concatenate([[start], start * np.cumprod(1.0 + returns)]), index=index)


def test_circular_block_indices_wrap_and_stay_in_range():
    rng = np.random.default_rng(0)
    indices = _circular_block_indices(n=50, block_size=7, n_resamples=100, rng=rng)

    assert indices.shape == (100, 50)
    assert indices.min() >= 0
    assert indices.max() < 50
    # Contiguity: within a block, each step is +1 modulo n.
    steps = (indices[:, 1:7] - indices[:, 0:6]) % 50
    assert (steps == 1).all()


def test_default_block_size_follows_the_cube_root_rule():
    assert default_block_size(1000) == 10
    assert default_block_size(2917) == 14
    assert default_block_size(1) == 1


def test_sharpe_of_returns_matches_the_scalar_definition():
    rng = np.random.default_rng(1)
    returns = rng.normal(0.0005, 0.01, 500)
    expected = (returns.mean() - 0.02 / 252) / returns.std(ddof=1) * np.sqrt(252)
    assert sharpe_of_returns(returns, 252, 0.02) == pytest.approx(expected)
    # Row-wise on a matrix, so the whole bootstrap is one vectorized call.
    matrix = np.vstack([returns, returns])
    assert sharpe_of_returns(matrix, 252, 0.02) == pytest.approx([expected, expected])


def test_total_return_of_returns_compounds():
    assert total_return_of_returns(np.array([0.1, 0.1])) == pytest.approx(0.21)


def test_confidence_interval_brackets_the_point_estimate():
    rng = np.random.default_rng(2)
    equity = _equity_from_returns(rng.normal(0.0005, 0.01, 1200))
    interval = metric_confidence_interval(
        equity, lambda r: sharpe_of_returns(r, 252, 0.0), n_resamples=500
    )

    assert interval.low < interval.point < interval.high
    assert interval.confidence == 0.95


def test_confidence_interval_narrows_with_more_data():
    """More bars must buy more precision, or the bootstrap is not measuring anything."""
    rng = np.random.default_rng(3)
    long_returns = rng.normal(0.0005, 0.01, 6000)

    def width(n: int) -> float:
        interval = metric_confidence_interval(
            _equity_from_returns(long_returns[:n]),
            lambda r: sharpe_of_returns(r, 252, 0.0),
            n_resamples=500,
        )
        return interval.high - interval.low

    assert width(6000) < width(600)


def test_paired_test_calls_two_identical_curves_indistinguishable(settings):
    rng = np.random.default_rng(4)
    equity = _equity_from_returns(rng.normal(0.0005, 0.01, 1500))
    result = paired_sharpe_test(equity, equity, settings, n_resamples=400)

    assert result.difference.point == pytest.approx(0.0)
    assert not result.significant
    assert result.p_value == pytest.approx(1.0)


def test_paired_test_detects_a_large_genuine_difference(settings):
    """A model that is the benchmark plus a large constant drip must register."""
    rng = np.random.default_rng(5)
    base = rng.normal(0.0002, 0.01, 2500)
    benchmark = _equity_from_returns(base)
    strong = _equity_from_returns(base + 0.0015)  # ~+2.4 annualized Sharpe

    result = paired_sharpe_test(strong, benchmark, settings, n_resamples=400)

    assert result.difference.point > 1.0
    assert result.significant
    assert result.p_value < 0.05


def test_paired_test_pairing_is_what_makes_a_real_difference_detectable(settings):
    """The pairing is load-bearing, not cosmetic.

    Strategy and benchmark returns are driven by the same market. Resampling
    them independently would leave the difference swamped by each series' own
    level uncertainty; resampling the *same* blocks from both isolates the
    spread. This asserts the paired CI on the difference is far tighter than the
    CIs on the individual Sharpes it is a difference of.
    """
    rng = np.random.default_rng(6)
    base = rng.normal(0.0002, 0.01, 2500)
    benchmark = _equity_from_returns(base)
    strategy = _equity_from_returns(base + 0.0015)

    paired = paired_sharpe_test(strategy, benchmark, settings, n_resamples=400)
    solo = metric_confidence_interval(
        strategy, lambda r: sharpe_of_returns(r, 252, 0.0), n_resamples=400
    )

    paired_width = paired.difference.high - paired.difference.low
    assert paired_width < 0.5 * (solo.high - solo.low)


def test_paired_test_is_deterministic_for_a_fixed_seed(settings):
    rng = np.random.default_rng(7)
    a = _equity_from_returns(rng.normal(0.0005, 0.01, 800))
    b = _equity_from_returns(rng.normal(0.0004, 0.01, 800))

    first = paired_sharpe_test(a, b, settings, n_resamples=300, seed=99)
    second = paired_sharpe_test(a, b, settings, n_resamples=300, seed=99)
    assert first == second


def test_summarize_uncertainty_covers_every_curve_and_excludes_the_baseline(settings):
    rng = np.random.default_rng(8)
    curves = {
        "strategy": _equity_from_returns(rng.normal(0.0005, 0.01, 900)),
        "buy_and_hold": _equity_from_returns(rng.normal(0.0004, 0.01, 900)),
        "dma_crossover": _equity_from_returns(rng.normal(0.0003, 0.008, 900)),
    }
    intervals, comparisons = summarize_uncertainty(
        curves, "buy_and_hold", settings, n_resamples=200
    )

    assert set(intervals) == set(curves)
    assert all(
        set(v) == {"total_return", "sharpe_ratio", "max_drawdown"} for v in intervals.values()
    )
    assert set(comparisons) == {"strategy", "dma_crossover"}


def test_degenerate_curves_do_not_raise(settings):
    tiny = pd.Series([100.0, 101.0], index=pd.date_range("2020-01-01", periods=2, freq="B"))
    result = paired_sharpe_test(tiny, tiny, settings, n_resamples=50)
    assert np.isnan(result.p_value)

    interval = metric_confidence_interval(tiny, total_return_of_returns, n_resamples=50)
    assert np.isnan(interval.point)


def test_max_drawdown_counts_a_fall_from_the_starting_balance():
    assert max_drawdown_of_returns(np.array([-0.1, 0.05])) == pytest.approx(-0.1)
    assert max_drawdown_of_returns(np.array([0.1, -0.5, 1.0])) == pytest.approx(-0.5)
    rows = max_drawdown_of_returns(np.array([[-0.1, 0.05], [0.1, 0.1]]))
    assert rows == pytest.approx([-0.1, 0.0])


def test_paired_drawdown_is_positive_when_the_first_curve_falls_less():
    returns = np.random.default_rng(3).normal(0.0003, 0.012, 1500)
    calm, wild = _equity_from_returns(returns * 0.4), _equity_from_returns(returns)
    result = paired_drawdown_interval(calm, wild, n_resamples=300)
    assert 0 < result.low <= result.point
    same = paired_drawdown_interval(wild, wild, n_resamples=100)
    assert (same.point, same.low, same.high) == (0, 0, 0)


def test_sharpe_uses_the_cash_rate_of_each_bar(settings):
    returns = np.random.default_rng(4).normal(0.0005, 0.01, 400)
    equity = _equity_from_returns(returns)
    rate = pd.Series(np.linspace(0.0, 0.05, len(equity)), index=equity.index)
    result = paired_sharpe_test(equity, equity, settings, cash_rate=rate, n_resamples=50)
    assert result.sharpe_a == pytest.approx(compute_metrics(equity, settings, rate)["sharpe_ratio"])
