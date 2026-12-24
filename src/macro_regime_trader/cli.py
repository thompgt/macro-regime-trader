"""Command-line entry points: `mrt backtest`, `mrt dashboard`, `mrt serve`."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import click
import pandas as pd
from pydantic import ValidationError

from macro_regime_trader.backtest.analytics import compute_metrics
from macro_regime_trader.backtest.benchmarks import evaluate_benchmarks
from macro_regime_trader.backtest.engine import (
    chain_walk_forward_equity,
    run_backtest_from,
    run_walk_forward_backtest,
)
from macro_regime_trader.backtest.uncertainty import (
    Interval,
    PairedSharpeResult,
    summarize_uncertainty,
)
from macro_regime_trader.config import get_settings
from macro_regime_trader.data.yfinance_provider import SUPPORTED_INTERVALS, YFinanceProvider
from macro_regime_trader.logging_config import configure_logging, get_logger

logger = get_logger("cli")


def _format_metrics_table(rows: dict[str, dict[str, float]]) -> str:
    columns = ["total_return", "sharpe_ratio", "max_drawdown", "win_rate"]
    header = f"{'model':<16}" + "".join(f"{c:>16}" for c in columns)
    lines = [header, "-" * len(header)]
    for name, metrics in rows.items():
        line = f"{name:<16}" + "".join(f"{metrics[c]:>16.4f}" for c in columns)
        lines.append(line)
    return "\n".join(lines)


def _format_uncertainty(
    intervals: dict[str, dict[str, Interval]],
    comparisons: dict[str, PairedSharpeResult],
) -> str:
    """Render bootstrap CIs and paired tests beside the point estimates.

    Point estimates on their own invite a reader to treat a 0.05 Sharpe gap over
    2,900 bars as a result. These blocks exist so the reader cannot.
    """
    lines = ["", "95% CIs (circular block bootstrap, 2000 resamples)", ""]
    header = f"{'model':<16}{'total_return':>28}{'sharpe_ratio':>28}"
    lines += [header, "-" * len(header)]
    for name, metrics in intervals.items():
        lines.append(
            f"{name:<16}{str(metrics['total_return']):>28}{str(metrics['sharpe_ratio']):>28}"
        )

    if comparisons:
        lines += ["", "Paired Sharpe difference vs buy_and_hold (same blocks resampled from both)"]
        for name, result in comparisons.items():
            lines.append(f"  {name:<14} {result}")
    return "\n".join(lines)


@click.group()
def main() -> None:
    """Macro Regime Trader command-line interface."""
    try:
        settings = get_settings()
    except ValidationError as exc:
        raise click.ClickException(f"Invalid MRT_* configuration.\n{exc}") from exc
    configure_logging(settings.log_level)


@main.command()
@click.option("--ticker", default="SPY", show_default=True, help="Ticker symbol to backtest.")
@click.option("--start", default="2015-01-01", show_default=True, help="Start date (YYYY-MM-DD).")
@click.option("--end", default=None, help="End date (YYYY-MM-DD). Defaults to latest available.")
@click.option(
    "--interval",
    default="1d",
    show_default=True,
    type=click.Choice(SUPPORTED_INTERVALS),
    help="Bar interval. Lookbacks and annualization assume daily bars.",
)
@click.option(
    "--walk-forward/--full-sample",
    default=False,
    help="Run rolling walk-forward evaluation instead of one full-sample backtest.",
)
@click.option(
    "--bootstrap/--no-bootstrap",
    default=True,
    show_default=True,
    help="Report block-bootstrap confidence intervals and a paired Sharpe test.",
)
def backtest(
    ticker: str,
    start: str,
    end: str | None,
    interval: str,
    walk_forward: bool,
    bootstrap: bool,
) -> None:
    """Fetch real market data and run the strategy against buy-and-hold and DMA benchmarks."""
    try:
        _run_backtest_command(ticker, start, end, interval, walk_forward, bootstrap)
    except ValueError as exc:
        # Bad input or bad data. The message says which; a traceback adds nothing.
        raise click.ClickException(str(exc)) from exc


def _run_backtest_command(
    ticker: str,
    start: str,
    end: str | None,
    interval: str,
    walk_forward: bool,
    bootstrap: bool,
) -> None:
    settings = get_settings()
    provider = YFinanceProvider(cache_dir=settings.data_cache_dir)

    # Fetch extra history before `start` so indicators are already warm on the
    # first evaluated bar; the pre-start bars are never reported on.
    evaluation_start = pd.Timestamp(start)
    fetch_start = evaluation_start - pd.Timedelta(days=settings.warmup_calendar_days)
    click.echo(
        f"Fetching {ticker} {interval} bars from {fetch_start.date()} "
        f"(warmup) / {evaluation_start.date()} (evaluated) to {end or 'latest'}..."
    )
    ohlcv = provider.get_ohlcv(
        ticker, start=fetch_start.strftime("%Y-%m-%d"), end=end, interval=interval
    )
    warmup_bars = int((ohlcv.index < evaluation_start).sum())
    click.echo(f"Loaded {len(ohlcv)} bars ({warmup_bars} used as warmup).\n")

    if walk_forward:
        window_results = run_walk_forward_backtest(ohlcv, settings, evaluation_start)
        if not window_results:
            click.echo(
                "Not enough bars for even one walk-forward window "
                f"(need >= {settings.train_window + settings.test_window})."
            )
            sys.exit(1)
        strategy_equity = chain_walk_forward_equity(window_results, settings.starting_balance)
        first, last = strategy_equity.index[0].date(), strategy_equity.index[-1].date()
        click.echo(f"{len(window_results)} out-of-sample windows chained, {first} to {last}.\n")
    else:
        result = run_backtest_from(ohlcv, evaluation_start, settings)
        strategy_equity = result.equity_curve
        click.echo(f"Mean exposure: {result.exposure.mean():.2f}x\n")

    # Benchmarks are simulated over the whole fetched frame (warmup included)
    # and only then sliced to the reported window, so the DMA benchmark is not
    # stuck in cash through a warmup the strategy was handed for free.
    benchmarks = evaluate_benchmarks(ohlcv, strategy_equity.index, settings)
    curves = {"strategy": strategy_equity, **benchmarks}
    rows = {name: compute_metrics(curve, settings) for name, curve in curves.items()}
    click.echo(_format_metrics_table(rows))

    if bootstrap:
        intervals, comparisons = summarize_uncertainty(curves, "buy_and_hold", settings)
        click.echo(_format_uncertainty(intervals, comparisons))


@main.command()
@click.option(
    "--host", default="localhost", show_default=True, help="Address to bind Streamlit to."
)
@click.option("--port", default=8501, show_default=True, help="Port to bind Streamlit to.")
def dashboard(host: str, port: int) -> None:
    """Launch the Streamlit dashboard."""
    app_path = Path(__file__).parent / "dashboard" / "app.py"
    subprocess.run(
        [
            sys.executable,
            "-m",
            "streamlit",
            "run",
            str(app_path),
            "--server.address",
            host,
            "--server.port",
            str(port),
        ],
        check=True,
    )


@main.command()
@click.option("--host", default="127.0.0.1", show_default=True, help="Address to bind to.")
@click.option("--port", default=8000, show_default=True, help="Port to bind to.")
@click.option(
    "--web-dir",
    default="web/dist",
    show_default=True,
    type=click.Path(path_type=Path),
    help="Built frontend to serve. Without one, only the API is available.",
)
def serve(host: str, port: int, web_dir: Path) -> None:
    """Serve the JSON API and, if it has been built, the web dashboard."""
    import uvicorn

    from macro_regime_trader.api import create_app

    if not (web_dir / "index.html").is_file():
        click.echo(f"No built frontend in {web_dir}; serving the API only.", err=True)
    uvicorn.run(create_app(web_dir), host=host, port=port)


if __name__ == "__main__":
    main()
