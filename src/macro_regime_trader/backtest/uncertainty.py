"""Uncertainty quantification for backtest metrics.

A backtest produces one number per metric per model, and reporting that number
alone invites the reader to treat a difference of 0.05 Sharpe over 2,900 bars as
a finding. It is not. The standard error of an annualized Sharpe estimated from
``n`` daily bars is roughly ``sqrt((1 + S^2/2) / n) * sqrt(252)`` in the iid
case, which on 2,900 bars is about +/-0.35 -- so a 0.05 gap is about 0.15 SE and
carries essentially no information.

Two things are provided:

- :func:`metric_confidence_interval` -- a circular block bootstrap CI for any
  statistic of a return series.
- :func:`paired_sharpe_test` -- a *paired* bootstrap on the Sharpe difference
  between two models. Paired matters: strategy and benchmark returns are driven
  by the same market and are strongly correlated, so resampling them
  independently would inflate the variance of the difference enormously and make
  every comparison look hopeless. Resampling the same blocks from both preserves
  the correlation and asks the question actually of interest: is the *spread*
  between these two models distinguishable from zero?

Blocks rather than individual bars because daily returns are not iid --
volatility clusters, and an iid bootstrap destroys that structure and
understates uncertainty. The default block length follows the usual ``n^(1/3)``
rule of thumb.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

import numpy as np
import pandas as pd

from macro_regime_trader.config import Settings, get_settings

DEFAULT_RESAMPLES = 2000
DEFAULT_SEED = 20240101


@dataclass(frozen=True)
class Interval:
    """A point estimate with a bootstrap confidence interval."""

    point: float
    low: float
    high: float
    confidence: float = 0.95

    def __str__(self) -> str:
        return f"{self.point:.4f} [{self.low:.4f}, {self.high:.4f}]"


@dataclass(frozen=True)
class PairedSharpeResult:
    """Outcome of a paired block-bootstrap test on a Sharpe difference."""

    sharpe_a: float
    sharpe_b: float
    difference: Interval
    p_value: float

    @property
    def significant(self) -> bool:
        """True only if the 95% CI on the difference excludes zero."""
        return self.difference.low > 0.0 or self.difference.high < 0.0

    def __str__(self) -> str:
        verdict = "distinguishable from zero" if self.significant else "indistinguishable from zero"
        return (
            f"Sharpe {self.sharpe_a:.4f} vs {self.sharpe_b:.4f}; "
            f"difference {self.difference} (p={self.p_value:.3f}) -- {verdict}"
        )


def default_block_size(n: int) -> int:
    """Rule-of-thumb block length for a block bootstrap on ``n`` observations."""
    return max(1, min(n, int(round(n ** (1.0 / 3.0)))))


def _circular_block_indices(
    n: int, block_size: int, n_resamples: int, rng: np.random.Generator
) -> np.ndarray:
    """``(n_resamples, n)`` index matrix drawn as wrapped contiguous blocks.

    Circular (wrapping at the end) rather than plain moving-block so every
    observation has equal probability of being drawn; the plain version
    under-samples the head and tail of the series.
    """
    n_blocks = int(np.ceil(n / block_size))
    starts = rng.integers(0, n, size=(n_resamples, n_blocks))
    offsets = np.arange(block_size)
    indices = (starts[:, :, None] + offsets[None, None, :]) % n
    return indices.reshape(n_resamples, -1)[:, :n]


def returns_of(equity_curve: pd.Series) -> np.ndarray:
    return equity_curve.pct_change().dropna().to_numpy(dtype=float)


def sharpe_of_returns(
    returns: np.ndarray, periods_per_year: int = 252, risk_free_rate: float = 0.0
) -> np.ndarray:
    """Annualized Sharpe of each row of ``returns`` (1-D input gives a scalar array)."""
    matrix = np.atleast_2d(returns)
    excess = matrix - risk_free_rate / periods_per_year
    std = excess.std(axis=1, ddof=1)
    with np.errstate(divide="ignore", invalid="ignore"):
        sharpe = np.where(std > 0, excess.mean(axis=1) / std * np.sqrt(periods_per_year), 0.0)
    return sharpe if returns.ndim > 1 else sharpe[0]


def total_return_of_returns(returns: np.ndarray) -> np.ndarray:
    matrix = np.atleast_2d(returns)
    result = np.prod(1.0 + matrix, axis=1) - 1.0
    return result if returns.ndim > 1 else result[0]


def max_drawdown_of_returns(returns: np.ndarray) -> np.ndarray:
    equity = np.cumprod(1.0 + np.atleast_2d(returns), axis=1)
    peak = np.maximum(np.maximum.accumulate(equity, axis=1), 1.0)
    result = (equity / peak - 1.0).min(axis=1)
    return result if returns.ndim > 1 else result[0]


# A drawdown builds up over months, so its blocks are about a quarter long. The
# cube-root blocks used for Sharpe would shuffle a bear market into pieces and
# make deep drawdowns look rarer than they are.
DRAWDOWN_BLOCK = 63


def excess_returns(
    equity_curve: pd.Series, settings: Settings, cash_rate: pd.Series | None = None
) -> pd.Series:
    """Returns over the cash rate of each bar."""
    returns = equity_curve.pct_change().dropna()
    rate = settings.cash_yield_rate if cash_rate is None else cash_rate.reindex(returns.index)
    return returns - rate / settings.trading_days_per_year


def paired_drawdown_interval(
    equity_a: pd.Series,
    equity_b: pd.Series,
    *,
    n_resamples: int = DEFAULT_RESAMPLES,
    confidence: float = 0.95,
    seed: int = DEFAULT_SEED,
) -> Interval:
    """CI for ``max_drawdown(a) - max_drawdown(b)``, resampling the same blocks from both.

    Drawdowns are negative, so a positive difference means ``a`` fell less.
    """
    common = equity_a.index.intersection(equity_b.index)
    a, b = returns_of(equity_a.loc[common]), returns_of(equity_b.loc[common])
    if len(a) < 3:
        return Interval(float("nan"), float("nan"), float("nan"), confidence)
    point = float(max_drawdown_of_returns(a) - max_drawdown_of_returns(b))
    indices = _circular_block_indices(
        len(a), min(DRAWDOWN_BLOCK, len(a)), n_resamples, np.random.default_rng(seed)
    )
    draws = max_drawdown_of_returns(a[indices]) - max_drawdown_of_returns(b[indices])
    alpha = (1.0 - confidence) / 2.0
    low, high = np.percentile(draws, [100 * alpha, 100 * (1 - alpha)])
    return Interval(point, float(low), float(high), confidence)


def metric_confidence_interval(
    equity_curve: pd.Series | np.ndarray,
    statistic: Callable[[np.ndarray], np.ndarray],
    *,
    n_resamples: int = DEFAULT_RESAMPLES,
    block_size: int | None = None,
    confidence: float = 0.95,
    seed: int = DEFAULT_SEED,
) -> Interval:
    """Circular block-bootstrap percentile CI for ``statistic`` of one equity curve.

    ``statistic`` is applied to an ``(n_resamples, n)`` matrix of resampled
    returns and must reduce along axis 1, so the whole bootstrap is one
    vectorized call rather than a Python loop. An array is taken as the returns
    themselves.
    """
    returns = equity_curve if isinstance(equity_curve, np.ndarray) else returns_of(equity_curve)
    n = len(returns)
    if n < 3:
        return Interval(point=float("nan"), low=float("nan"), high=float("nan"))

    point = float(np.asarray(statistic(returns)))
    rng = np.random.default_rng(seed)
    indices = _circular_block_indices(n, block_size or default_block_size(n), n_resamples, rng)
    draws = np.asarray(statistic(returns[indices]))

    alpha = (1.0 - confidence) / 2.0
    low, high = np.percentile(draws, [100 * alpha, 100 * (1 - alpha)])
    return Interval(point=point, low=float(low), high=float(high), confidence=confidence)


def paired_sharpe_test(
    equity_a: pd.Series,
    equity_b: pd.Series,
    settings: Settings | None = None,
    *,
    cash_rate: pd.Series | None = None,
    n_resamples: int = DEFAULT_RESAMPLES,
    block_size: int | None = None,
    confidence: float = 0.95,
    seed: int = DEFAULT_SEED,
) -> PairedSharpeResult:
    """Paired circular block bootstrap of ``Sharpe(a) - Sharpe(b)``.

    Both series are resampled with the *same* block indices on their common
    index, so the correlation between the two models is preserved and what is
    bootstrapped is the spread rather than two independent noisy levels.

    The p-value is the usual bootstrap two-sided one: the fraction of the
    null-centred resample distribution at least as extreme as the observed
    difference. It is not exact, and with a couple of thousand overlapping
    market cycles behind it, it should be read as "is this even worth
    discussing" rather than as a decision rule.
    """
    settings = settings or get_settings()
    periods = settings.trading_days_per_year

    common = equity_a.index.intersection(equity_b.index)
    returns_a = excess_returns(equity_a.loc[common], settings, cash_rate).to_numpy()
    returns_b = excess_returns(equity_b.loc[common], settings, cash_rate).to_numpy()
    n = min(len(returns_a), len(returns_b))
    returns_a, returns_b = returns_a[:n], returns_b[:n]

    sharpe_a = float(sharpe_of_returns(returns_a, periods))
    sharpe_b = float(sharpe_of_returns(returns_b, periods))
    observed = sharpe_a - sharpe_b

    if n < 3:
        nan = float("nan")
        return PairedSharpeResult(sharpe_a, sharpe_b, Interval(observed, nan, nan), nan)

    rng = np.random.default_rng(seed)
    indices = _circular_block_indices(n, block_size or default_block_size(n), n_resamples, rng)
    draws = sharpe_of_returns(returns_a[indices], periods) - sharpe_of_returns(
        returns_b[indices], periods
    )

    alpha = (1.0 - confidence) / 2.0
    low, high = np.percentile(draws, [100 * alpha, 100 * (1 - alpha)])
    p_value = float(np.mean(np.abs(draws - observed) >= abs(observed)))

    return PairedSharpeResult(
        sharpe_a=sharpe_a,
        sharpe_b=sharpe_b,
        difference=Interval(
            point=observed, low=float(low), high=float(high), confidence=confidence
        ),
        p_value=p_value,
    )


def summarize_uncertainty(
    curves: dict[str, pd.Series],
    baseline: str = "buy_and_hold",
    settings: Settings | None = None,
    *,
    cash_rate: pd.Series | None = None,
    n_resamples: int = DEFAULT_RESAMPLES,
    seed: int = DEFAULT_SEED,
) -> tuple[dict[str, dict[str, Interval]], dict[str, PairedSharpeResult]]:
    """CIs for every curve's headline metrics, plus paired tests against ``baseline``.

    Returns ``(intervals, comparisons)`` where ``intervals[model]`` has keys
    ``total_return``, ``sharpe_ratio`` and ``max_drawdown``, and ``comparisons[model]`` is the
    paired Sharpe test of that model against ``baseline`` (the baseline itself
    is excluded).
    """
    settings = settings or get_settings()
    periods = settings.trading_days_per_year

    intervals = {
        name: {
            "total_return": metric_confidence_interval(
                curve, total_return_of_returns, n_resamples=n_resamples, seed=seed
            ),
            "sharpe_ratio": metric_confidence_interval(
                excess_returns(curve, settings, cash_rate).to_numpy(),
                lambda r: sharpe_of_returns(r, periods),
                n_resamples=n_resamples,
                seed=seed,
            ),
            "max_drawdown": metric_confidence_interval(
                curve,
                max_drawdown_of_returns,
                n_resamples=n_resamples,
                block_size=min(DRAWDOWN_BLOCK, max(1, len(curve) - 1)),
                seed=seed,
            ),
        }
        for name, curve in curves.items()
    }

    comparisons = {
        name: paired_sharpe_test(
            curve,
            curves[baseline],
            settings,
            cash_rate=cash_rate,
            n_resamples=n_resamples,
            seed=seed,
        )
        for name, curve in curves.items()
        if name != baseline and baseline in curves
    }
    return intervals, comparisons
