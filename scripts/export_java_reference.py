"""Write the reference files that the Java engine's tests must reproduce.

    python scripts/export_java_reference.py                  # generated prices, committed
    python scripts/export_java_reference.py --ticker SPY     # real prices, never committed

The Python engine is the reference: change a rule here first, rerun this, then
change Java until its tests pass again. Each scenario is a folder holding the
settings used, every stage of the engine bar by bar, and the final metrics.

Real prices go to a folder Git ignores, because market data must not be
committed to a public repository. The Java tests pick them up when present.
"""

from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np
import pandas as pd

from macro_regime_trader.backtest.analytics import compute_metrics
from macro_regime_trader.backtest.benchmarks import evaluate_benchmarks
from macro_regime_trader.backtest.engine import (
    chain_walk_forward_equity,
    run_backtest,
    run_backtest_from,
    run_walk_forward_backtest,
)
from macro_regime_trader.config import Settings
from macro_regime_trader.core.macro_engine import MacroRegimeEngine
from macro_regime_trader.core.strategies import StrategyManager
from macro_regime_trader.data.treasury import cash_rates
from macro_regime_trader.reporting import load_bars
from macro_regime_trader.research import check_holdout

ENGINE_DIR = Path(__file__).parents[1] / "java/engine"
REFERENCE_DIR = ENGINE_DIR / "src/test/resources/reference"
LOCAL_DIR = ENGINE_DIR / "local-reference"

INPUTS = ["open", "high", "low", "close", "volume", "cash_rate"]
# Where files go, and options the Java engine does not have.
_NOT_EXPORTED = {
    "data_cache_dir",
    "log_level",
    "lock_file_path",
    "trial_log_path",
    "historical_rates",
    "donchian_window",
    "volatility_model",
    "use_yield_curve",
    "warmup_calendar_days",
}


def settings_with(**changes: object) -> Settings:
    """The shipped defaults plus ``changes``, whatever this machine's environment says."""
    return Settings.model_construct(**changes)


SCENARIOS = {
    "cycles": settings_with(),
    "crash": settings_with(),
    # The trailing stop is off by default, so it needs a scenario of its own.
    "stops": settings_with(use_atr_stop=True, atr_stop_multiplier=3.5, vol_scalar_smoothing=1),
}


def _bars(returns: np.ndarray, rng: np.random.Generator) -> pd.DataFrame:
    n = len(returns)
    close = 100 * np.exp(np.cumsum(returns))
    previous = np.concatenate([[100.0], close[:-1]])
    open_ = previous * np.exp(rng.normal(0, 0.002, n))
    high = np.maximum(open_, close) * np.exp(np.abs(rng.normal(0, 0.003, n)))
    low = np.minimum(open_, close) * np.exp(-np.abs(rng.normal(0, 0.003, n)))
    volume = np.round(rng.lognormal(14, 0.3, n))
    # A rising rate, missing at first as it is before 1990.
    cash_rate = np.linspace(0.0, 0.05, n)
    cash_rate[:40] = np.nan
    return pd.DataFrame(
        dict(zip(INPUTS, [open_, high, low, close, volume, cash_rate], strict=True)),
        index=pd.bdate_range("2020-01-01", periods=n, name="date"),
    )


def generated_bars(scenario: str) -> pd.DataFrame:
    rng = np.random.default_rng([20261230, list(SCENARIOS).index(scenario)])

    def leg(days: int, drift: float, volatility: float) -> np.ndarray:
        return rng.normal(drift, volatility, days)

    if scenario == "cycles":
        legs = [
            leg(240, 0.0010, 0.007),
            leg(70, -0.0040, 0.016),
            leg(60, 0.0050, 0.014),
            leg(90, 0.0002, 0.003),
            leg(80, 0.0012, 0.006),
            leg(60, -0.0010, 0.010),
        ]
        return _bars(np.concatenate(legs), rng)

    if scenario == "stops":
        # The dips sell a position with its stop still set, then buy again lower.
        legs = [
            leg(300, 0.0012, 0.009),
            leg(80, -0.003, 0.012),
            leg(70, 0.004, 0.012),
            leg(60, -0.003, 0.012),
            leg(90, 0.003, 0.012),
        ]
        return _bars(np.concatenate(legs), rng)

    returns = np.concatenate([leg(600, 0.0012, 0.007)])
    returns[330] = -0.05  # trips the circuit breaker
    returns[400:445] = 0.0  # trading stops: no volatility and no change in volume
    returns[560] = -1.80  # wipes out the borrowing account, which trips the kill switch
    bars = _bars(returns, rng)
    bars.iloc[400:445, bars.columns.get_loc("volume")] = 0.0
    return bars


def stages(
    bars: pd.DataFrame, settings: Settings, curves: dict[tuple[str, str], pd.Series]
) -> pd.DataFrame:
    """Every stage of the engine beside the bars it came from."""
    ohlcv = bars[INPUTS]
    features = MacroRegimeEngine(settings).features(ohlcv)
    regimes = MacroRegimeEngine(settings).classify(ohlcv)
    strategy = StrategyManager(settings)
    indicators = strategy.indicators(ohlcv)
    signals = strategy.generate_signals(ohlcv, regimes)
    result = run_backtest(ohlcv, settings)
    ledger = result.ledger.set_index("timestamp")

    columns = {
        **{c: ohlcv[c] for c in INPUTS},
        **{
            c: features[c]
            for c in ["ema_fast", "ema_slow", "trend_ma", "reclaim_ma", "realized_vol"]
            + ["vol_rank", "volume_zscore"]
        },
        "atr": indicators["atr"],
        "vol_scalar": indicators["vol_scalar"],
        "regime": regimes,
        "signal_exposure": [s.target_exposure for s in signals],
        "signal_stop": [s.stop_price for s in signals],
        "side": ledger["side"].where(ledger["reason"] != "stop_loss", "stop_loss"),
        **{c: ledger[c] for c in ["quantity", "price", "slippage_cost", "financing"]},
        "equity": result.equity_curve,
        "exposure": result.exposure,
        **{f"{mode}_{model}": curve for (mode, model), curve in curves.items()},
    }
    frame = pd.DataFrame(columns, index=ohlcv.index)
    frame["signal_stop"] = frame["signal_stop"].astype(float)
    return frame


def report_curves(
    bars: pd.DataFrame, settings: Settings, start: pd.Timestamp
) -> dict[tuple[str, str], pd.Series]:
    """Equity of each model, for the full sample and for walk-forward."""
    ohlcv = bars[INPUTS]
    full = run_backtest_from(ohlcv, start, settings).equity_curve
    windows = run_walk_forward_backtest(ohlcv, settings, start)
    chained = chain_walk_forward_equity(windows, settings.starting_balance)
    return {
        (mode, model): curve
        for mode, strategy in [("full", full), ("walk", chained)]
        for model, curve in {
            "strategy": strategy,
            **evaluate_benchmarks(ohlcv, strategy.index, settings),
        }.items()
    }


def metrics(
    bars: pd.DataFrame, settings: Settings, curves: dict[tuple[str, str], pd.Series]
) -> pd.DataFrame:
    rates = cash_rates(bars[INPUTS], settings)
    rows = [
        {"mode": mode, "model": model, **compute_metrics(curve, settings, rates)}
        for (mode, model), curve in curves.items()
    ]
    return pd.DataFrame(rows)


def exported_settings(settings: Settings, start: pd.Timestamp) -> pd.Series:
    values = {k: v for k, v in settings.model_dump().items() if k not in _NOT_EXPORTED}
    values["holdout_tickers"] = " ".join(settings.holdout_tickers)
    values["evaluation_start"] = start.date().isoformat()
    return pd.Series(values, name="value").rename_axis("setting")


def write(folder: Path, bars: pd.DataFrame, settings: Settings, start: pd.Timestamp) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    curves = report_curves(bars, settings, start)
    frame = stages(bars, settings, curves)
    frame.to_csv(folder / "stages.csv", lineterminator="\n")
    metrics(bars, settings, curves).to_csv(folder / "metrics.csv", index=False, lineterminator="\n")
    exported_settings(settings, start).to_csv(folder / "settings.csv", lineterminator="\n")
    print(f"{folder.name}: {len(frame)} bars, {frame['side'].value_counts().to_dict()}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--ticker", action="append", help="export real prices, once per ticker")
    parser.add_argument("--start", default="2015-01-01", help="first day to report on")
    args = parser.parse_args()

    if args.ticker:
        settings = settings_with()
        for ticker in args.ticker:
            check_holdout(ticker, settings)
            bars = load_bars(ticker, args.start, None, settings)
            write(LOCAL_DIR / ticker.upper(), bars, settings, pd.Timestamp(args.start))
        return

    for name, settings in SCENARIOS.items():
        bars = generated_bars(name)
        write(REFERENCE_DIR / name, bars, settings, bars.index[settings.train_window + 20])


if __name__ == "__main__":
    main()
