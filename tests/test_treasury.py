"""Tests for Treasury yields as the cash rate, with files made up here."""

from __future__ import annotations

from datetime import date

import numpy as np
import pandas as pd
import pytest

from macro_regime_trader.backtest.benchmarks import dma_crossover_equity
from macro_regime_trader.config import Settings
from macro_regime_trader.data.treasury import TreasuryProvider, attach_treasury, cash_rates
from macro_regime_trader.simulation.mock_broker import MockBroker

CSV = """Date,"1 Mo","3 Mo","10 Yr"
01/05/2024,5.5,5.40,4.00
01/04/2024,5.5,5.30,3.90
01/03/2024,5.5,,3.90
01/02/2024,5.5,5.20,3.80
01/01/2024,0,0,0
"""


def _bars(*days: str) -> pd.DataFrame:
    return pd.DataFrame({"close": 100.0}, index=pd.DatetimeIndex(days))


def _provider(tmp_path, csv=CSV, today=date(2025, 6, 1)):
    calls: list[int] = []

    def download(year: int) -> str:
        calls.append(year)
        return csv if year == 2024 else CSV.splitlines()[0]

    return TreasuryProvider(tmp_path, download, lambda: today), calls


def test_a_bar_never_sees_the_curve_of_its_own_day(tmp_path):
    provider, _ = _provider(tmp_path)
    out = attach_treasury(_bars("2024-01-02", "2024-01-04", "2024-01-05", "2024-01-08"), provider)
    assert np.isnan(out["cash_rate"].iloc[0])
    assert out["cash_rate"].iloc[1:].tolist() == pytest.approx([0.052, 0.053, 0.054])
    assert out["curve_slope"].iloc[-1] == pytest.approx(0.04 - 0.054)


def test_a_long_gap_is_left_empty_and_uses_the_fixed_rate(tmp_path):
    provider, _ = _provider(tmp_path)
    out = attach_treasury(_bars("2024-01-08", "2024-03-01"), provider)
    assert np.isnan(out["cash_rate"].iloc[1])
    assert cash_rates(out, Settings()).tolist() == pytest.approx([0.054, 0.02])


def test_a_finished_year_is_downloaded_once(tmp_path):
    provider, calls = _provider(tmp_path)
    for _ in range(2):
        provider.get_yields(date(2024, 1, 1), date(2024, 12, 31))
    assert calls == [2024]


def test_a_failed_refresh_uses_the_last_copy_and_a_first_failure_is_reported(tmp_path):
    span = (date(2024, 1, 1), date(2024, 1, 9))
    good, _ = _provider(tmp_path, today=date(2024, 1, 8))
    expected = good.get_yields(*span)

    def broken(year: int) -> str:
        raise OSError("offline")

    later = TreasuryProvider(tmp_path, broken, lambda: date(2024, 1, 9))
    pd.testing.assert_frame_equal(later.get_yields(*span), expected)
    with pytest.raises(ValueError, match="MRT_HISTORICAL_RATES=false"):
        TreasuryProvider(tmp_path / "empty", broken, lambda: date(2024, 1, 9)).get_yields(*span)


def test_the_broker_pays_the_rate_and_charges_a_fixed_margin_over_it():
    settings = Settings(slippage_pct=0.0)
    idle = MockBroker(settings)
    assert idle.step(0, 100.0, 0.0, None, 0.05).financing == pytest.approx(100_000 * 0.05 / 252)
    geared = MockBroker(settings)
    geared.step(0, 100.0, 1.5, None, 0.0)
    # 5% borrowing less 2% on cash is a 3-point margin.
    fill = geared.step(1, 100.0, 1.5, None, 0.05)
    assert fill.financing == pytest.approx(-50_000 * 0.08 / 252)


def test_benchmark_idle_cash_earns_the_rate_of_the_day():
    bars = _bars("2024-01-02", "2024-01-03", "2024-01-04").assign(cash_rate=[0.0, 0.0252, 0.0504])
    equity = dma_crossover_equity(bars, Settings())
    growth = equity.pct_change().dropna().tolist()
    assert growth == pytest.approx([0.0001, 0.0002])
