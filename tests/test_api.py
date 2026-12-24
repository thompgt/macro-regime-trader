"""Tests for the JSON API, using synthetic bars instead of a download."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest
from fastapi.testclient import TestClient

from macro_regime_trader.api import create_app
from macro_regime_trader.backtest.analytics import compute_metrics
from macro_regime_trader.config import get_settings
from macro_regime_trader.data.yfinance_provider import YFinanceProvider
from macro_regime_trader.reporting import build_equity_comparison, fetch_and_run

START = "2019-06-03"
MODELS = {"strategy", "buy_and_hold", "dma_crossover"}


@pytest.fixture
def bars(monkeypatch) -> pd.DataFrame:
    n = 900
    close = 100 * np.cumprod(1 + np.random.default_rng(1).normal(0.0005, 0.01, n))
    frame = pd.DataFrame(
        {"open": close, "high": close * 1.01, "low": close * 0.99, "close": close, "volume": 1e6},
        index=pd.bdate_range("2018-01-01", periods=n),
    )
    monkeypatch.setattr(YFinanceProvider, "get_ohlcv", lambda self, *a, **k: frame)
    return frame


@pytest.fixture
def client() -> TestClient:
    return TestClient(create_app(), raise_server_exceptions=False)


def _get(client: TestClient, **params: str):
    return client.get("/api/backtest", params={"ticker": "spy", "start": START, **params})


def test_health(client):
    assert client.get("/api/health").json() == {"status": "ok"}


def test_series_align_with_the_dates(client, bars):
    body = _get(client).json()
    n = int((bars.index >= START).sum())

    assert body["ticker"] == "SPY"
    assert len(body["dates"]) == n
    assert body["dates"][0] == START
    assert len(body["exposure"]) == len(body["regimes"]) == n
    for group in ("equity", "drawdown"):
        assert set(body[group]) == MODELS
        assert all(len(series) == n for series in body[group].values())


def test_metrics_match_the_engine(client, bars):
    body = _get(client).json()
    ohlcv, result = fetch_and_run("SPY", START, None)
    equity = build_equity_comparison(result, ohlcv, get_settings())
    for model in MODELS:
        assert body["metrics"][model] == pytest.approx(compute_metrics(equity[model]))


def test_trades_are_real_fills_newest_first(client, bars):
    trades = _get(client).json()["trades"]
    assert trades
    assert {t["side"] for t in trades} <= {"buy", "sell"}
    dates = [t["date"] for t in trades]
    assert dates == sorted(dates, reverse=True)


def test_very_short_window_omits_the_sharpe_test(client, bars):
    response = _get(client, start=bars.index[-2].date().isoformat())
    assert response.status_code == 200
    assert response.json()["sharpe_vs_buy_and_hold"] is None


def test_bad_data_is_reported_with_its_message(client, monkeypatch):
    def reject(self, *args, **kwargs):
        raise ValueError("No data returned for ticker='NOPE'")

    monkeypatch.setattr(YFinanceProvider, "get_ohlcv", reject)
    response = _get(client)
    assert response.status_code == 422
    assert "NOPE" in response.json()["detail"]


def test_unexpected_failure_does_not_leak_details(client, monkeypatch):
    def explode(self, *args, **kwargs):
        raise RuntimeError("secret path")

    monkeypatch.setattr(YFinanceProvider, "get_ohlcv", explode)
    response = _get(client)
    assert response.status_code == 500
    assert "secret" not in response.text


@pytest.mark.parametrize("params", [{"start": "junk"}, {"start": "1600-01-01"}, {"ticker": ""}])
def test_malformed_parameters_are_rejected(client, params):
    assert _get(client, **params).status_code == 422


def test_built_frontend_is_served_beside_the_api(tmp_path):
    (tmp_path / "index.html").write_text("<p>dashboard</p>")
    client = TestClient(create_app(tmp_path))
    assert "dashboard" in client.get("/").text
    assert client.get("/api/health").status_code == 200
