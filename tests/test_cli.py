"""Tests for the `mrt` command line, using synthetic bars instead of a download."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest
from click.testing import CliRunner

from macro_regime_trader.cli import main
from macro_regime_trader.data.yfinance_provider import YFinanceProvider


@pytest.fixture
def bars(monkeypatch) -> pd.DataFrame:
    n = 700
    close = 100 * np.cumprod(1 + np.random.default_rng(1).normal(0.0005, 0.01, n))
    frame = pd.DataFrame(
        {"open": close, "high": close * 1.01, "low": close * 0.99, "close": close, "volume": 1e6},
        index=pd.bdate_range("2018-01-01", periods=n),
    )
    monkeypatch.setattr(YFinanceProvider, "get_ohlcv", lambda self, *a, **k: frame)
    return frame


def _run(*args: str):
    return CliRunner().invoke(main, ["backtest", *args])


def test_full_sample_reports_every_model(bars):
    result = _run("--start", "2019-06-03", "--no-bootstrap")
    assert result.exit_code == 0, result.output
    for model in ("strategy", "buy_and_hold", "dma_crossover"):
        assert model in result.output


def test_bootstrap_block_is_printed_by_default(bars):
    result = _run("--start", "2019-06-03")
    assert result.exit_code == 0, result.output
    assert "Paired Sharpe difference" in result.output


def test_walk_forward_reports_from_the_requested_start(bars):
    result = _run("--start", "2019-06-03", "--walk-forward", "--no-bootstrap")
    assert result.exit_code == 0, result.output
    assert "2019-06-03 to" in result.output


def test_walk_forward_without_enough_history_fails(bars):
    result = _run("--start", "2020-09-01", "--walk-forward", "--no-bootstrap")
    assert result.exit_code == 1
    assert "Not enough bars" in result.output


def test_bad_data_or_ticker_is_an_error_message_not_a_traceback(monkeypatch):
    def reject(self, *args, **kwargs):
        raise ValueError("No data returned for ticker='NOPE'")

    monkeypatch.setattr(YFinanceProvider, "get_ohlcv", reject)
    result = _run("--ticker", "NOPE")
    assert result.exit_code == 1
    assert result.output.strip().endswith("Error: No data returned for ticker='NOPE'")


def test_weekly_bars_are_refused():
    result = _run("--interval", "1wk")
    assert result.exit_code == 2
    assert "1wk" in result.output


def test_bad_configuration_is_an_error_message(monkeypatch):
    monkeypatch.setenv("MRT_SLIPPAGE_PCT", "3")
    result = _run()
    assert result.exit_code == 1
    assert "slippage_pct" in result.output


def test_a_run_is_logged_and_listed(bars):
    assert _run("--start", "2019-06-03", "--no-bootstrap").exit_code == 0
    listed = CliRunner().invoke(main, ["trials"])
    assert "SPY" in listed.output
    assert "1 configurations tried" in listed.output


def test_a_held_out_ticker_needs_a_reason_which_is_logged(bars):
    args = ("--ticker", "EWJ", "--start", "2019-06-03", "--no-bootstrap")
    refused = _run(*args)
    assert refused.exit_code == 1
    assert "locked holdout" in refused.output
    assert _run(*args, "--open-holdout", "final check").exit_code == 0
    assert "HOLDOUT: final check" in CliRunner().invoke(main, ["trials"]).output
