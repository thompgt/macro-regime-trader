"""Test the candidates of docs/research.md against the default rules.

    python scripts/evaluate_candidates.py
    python scripts/evaluate_candidates.py --holdout har "why it is ready"

The second form opens the locked holdout, so use it once, for a candidate that
passed the first. Every run is added to the trial log.
"""

from __future__ import annotations

import argparse

import pandas as pd

from macro_regime_trader.backtest.analytics import compute_metrics
from macro_regime_trader.backtest.benchmarks import evaluate_benchmarks
from macro_regime_trader.backtest.engine import run_backtest_from
from macro_regime_trader.config import Settings, get_settings
from macro_regime_trader.core.indicators import realized_volatility
from macro_regime_trader.core.volatility import future_variance, har_volatility, qlike
from macro_regime_trader.data.treasury import cash_rates
from macro_regime_trader.reporting import load_bars
from macro_regime_trader.research import check_holdout, record_trial

TICKERS = ("SPY", "QQQ", "IWM", "EFA", "EEM")
ERAS = {"2005-2014": ("2005-01-01", "2015-01-01"), "2015-now": ("2015-01-01", None)}
CANDIDATES = {
    "har": {"volatility_model": "har"},
    "yield_curve": {"use_yield_curve": True},
}


def forecast_errors(ohlcv: pd.DataFrame, start: str, settings: Settings) -> dict[str, float]:
    """Mean QLIKE of the trailing measure and of the HAR forecast, on the same bars."""
    days = settings.trading_days_per_year
    outcome = future_variance(ohlcv["close"])
    forecasts = {
        "trailing": realized_volatility(ohlcv["close"], settings.realized_vol_window, days),
        "har": har_volatility(ohlcv, settings.realized_vol_window, days),
    }
    losses = pd.DataFrame({k: qlike(outcome, v**2 / days) for k, v in forecasts.items()})
    return losses.loc[start:].dropna().mean().to_dict()


def run_one(
    ticker: str, era: str, settings: Settings, names: tuple[str, ...], reason: str | None
) -> list[dict]:
    held_out = check_holdout(ticker, settings, reason)
    start, end = ERAS[era]
    ohlcv = load_bars(ticker, start, end, settings)
    rates = cash_rates(ohlcv, settings)
    rows = []
    for name in ("default", *names):
        chosen = settings.model_copy(update=CANDIDATES.get(name, {}))
        result = run_backtest_from(ohlcv, pd.Timestamp(start), chosen)
        curves = {
            "strategy": result.equity_curve,
            **evaluate_benchmarks(ohlcv, result.equity_curve.index, chosen),
        }
        metrics = {k: compute_metrics(v, chosen, rates) for k, v in curves.items()}
        record_trial(
            chosen,
            ticker=ticker,
            mode="full_sample",
            ohlcv=ohlcv,
            curves=curves,
            metrics=metrics,
            holdout_reason=reason if held_out else None,
        )
        rows.append(
            {
                "ticker": ticker,
                "era": era,
                "model": name,
                "exposure": result.exposure.mean(),
                **metrics["strategy"],
            }
        )
    return rows


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--holdout", nargs=2, metavar=("CANDIDATE", "REASON"))
    args = parser.parse_args()
    settings = get_settings()

    names, tickers, eras, reason = tuple(CANDIDATES), TICKERS, tuple(ERAS), None
    if args.holdout:
        (name, reason), tickers, eras = args.holdout, settings.holdout_tickers, ("2005-on",)
        ERAS["2005-on"] = ("2005-01-01", None)
        names = (name,)

    if not args.holdout:
        print("Volatility forecast error (QLIKE, lower is better), 2005 on")
        for ticker in tickers:
            errors = forecast_errors(
                load_bars(ticker, "2005-01-01", None, settings), "2005", settings
            )
            print(f"  {ticker}: trailing {errors['trailing']:.4f}   har {errors['har']:.4f}")

    rows = [
        row
        for ticker in tickers
        for era in eras
        for row in run_one(ticker, era, settings, names, reason)
    ]
    frame = pd.DataFrame(rows)
    columns = ["total_return", "sharpe_ratio", "max_drawdown", "exposure"]
    print(
        frame.pivot(index=["era", "ticker"], columns="model", values=columns).round(3).to_string()
    )
    sharpe = frame.pivot(index=["era", "ticker"], columns="model", values="sharpe_ratio")
    for name in names:
        wins = int((sharpe[name] > sharpe["default"]).sum())
        print(f"{name}: higher Sharpe than the default in {wins} of {len(sharpe)}")


if __name__ == "__main__":
    main()
