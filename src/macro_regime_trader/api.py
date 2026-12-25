"""JSON API over the backtest engine, for the web dashboard in ``web/``.

Read-only and unauthenticated: it is meant for the local machine, and
``mrt serve`` binds to 127.0.0.1 by default. ``web/src/api.ts`` mirrors the
response models here, so change both together.
"""

from __future__ import annotations

from datetime import date
from pathlib import Path
from threading import Lock
from typing import Annotated

import pandas as pd
from fastapi import FastAPI, HTTPException, Query
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from macro_regime_trader.backtest.analytics import compute_metrics
from macro_regime_trader.backtest.uncertainty import paired_sharpe_test
from macro_regime_trader.config import get_settings
from macro_regime_trader.data.treasury import cash_rates
from macro_regime_trader.logging_config import get_logger
from macro_regime_trader.reporting import (
    build_equity_comparison,
    drawdown_frame,
    executed_trades,
    fetch_and_run,
    latest_regime,
)
from macro_regime_trader.types import Regime

logger = get_logger("api")

# yfinance collects downloads in module-level state, so two at once can mix up
# their results. FastAPI runs these handlers in a thread pool.
_run_lock = Lock()


class Metrics(BaseModel):
    total_return: float
    sharpe_ratio: float
    max_drawdown: float
    win_rate: float


class CurveSet(BaseModel):
    strategy: list[float]
    buy_and_hold: list[float]
    dma_crossover: list[float]


class MetricsSet(BaseModel):
    strategy: Metrics
    buy_and_hold: Metrics
    dma_crossover: Metrics


class SharpeComparison(BaseModel):
    """Paired bootstrap of strategy Sharpe minus buy-and-hold Sharpe."""

    difference: float
    low: float
    high: float
    p_value: float
    significant: bool


class Trade(BaseModel):
    date: date
    side: str
    quantity: float
    price: float
    slippage_cost: float
    reason: str


class BacktestResponse(BaseModel):
    """Every per-bar list aligns with ``dates``."""

    ticker: str
    dates: list[date]
    equity: CurveSet
    drawdown: CurveSet
    exposure: list[float]
    regimes: list[Regime | None]
    current_regime: Regime | None
    metrics: MetricsSet
    sharpe_vs_buy_and_hold: SharpeComparison | None
    trades: list[Trade]


def _curves(frame: pd.DataFrame, digits: int) -> CurveSet:
    return CurveSet(**{str(name): frame[name].round(digits).tolist() for name in frame.columns})


def build_response(ticker: str, start: date, end: date | None) -> BacktestResponse:
    settings = get_settings()
    ohlcv, result = fetch_and_run(ticker, start.isoformat(), end.isoformat() if end else None)
    equity = build_equity_comparison(result, ohlcv, settings)

    rates = cash_rates(ohlcv, settings)
    sharpe = None
    # Below this there are too few returns to resample.
    if len(equity) > 3:
        test = paired_sharpe_test(
            equity["strategy"], equity["buy_and_hold"], settings, cash_rate=rates
        )
        sharpe = SharpeComparison(
            difference=test.difference.point,
            low=test.difference.low,
            high=test.difference.high,
            p_value=test.p_value,
            significant=test.significant,
        )

    regimes = [None if pd.isna(r) else Regime(r) for r in result.regimes]
    current = latest_regime(result.regimes)
    trades = executed_trades(result.ledger)
    return BacktestResponse(
        ticker=ticker.strip().upper(),
        dates=[ts.date() for ts in equity.index],
        equity=_curves(equity, 2),
        drawdown=_curves(drawdown_frame(equity), 5),
        exposure=result.exposure.round(4).tolist(),
        regimes=regimes,
        current_regime=Regime(current) if current else None,
        metrics=MetricsSet(
            **{
                str(name): Metrics(**compute_metrics(equity[name], settings, rates))
                for name in equity
            }
        ),
        sharpe_vs_buy_and_hold=sharpe,
        trades=[
            Trade(
                date=row.timestamp.date(),
                side=row.side,
                quantity=row.quantity,
                price=row.price,
                slippage_cost=row.slippage_cost,
                reason=row.reason,
            )
            for row in trades.itertuples()
        ],
    )


def create_app(web_dir: Path | None = None) -> FastAPI:
    app = FastAPI(title="Macro Regime Trader")

    @app.get("/api/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/api/backtest")
    def backtest(
        ticker: Annotated[str, Query(min_length=1, max_length=20)],
        start: Annotated[date, Query(ge=date(1900, 1, 1))],
        end: date | None = None,
    ) -> BacktestResponse:
        try:
            with _run_lock:
                return build_response(ticker, start, end)
        except ValueError as exc:
            # Bad input or bad data. The message says which.
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        except Exception as exc:
            logger.exception("Backtest failed for %s", ticker)
            raise HTTPException(
                status_code=500, detail="The backtest failed. See the server log."
            ) from exc

    # Mounted last, because "/" would otherwise shadow the API routes.
    if web_dir is not None and (web_dir / "index.html").is_file():
        app.mount("/", StaticFiles(directory=web_dir, html=True), name="web")

    return app
