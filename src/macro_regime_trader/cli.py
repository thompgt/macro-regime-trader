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
    paired_drawdown_interval,
    summarize_uncertainty,
)
from macro_regime_trader.config import get_settings
from macro_regime_trader.data.treasury import cash_rates
from macro_regime_trader.data.yfinance_provider import SUPPORTED_INTERVALS
from macro_regime_trader.logging_config import configure_logging, get_logger
from macro_regime_trader.reporting import load_bars
from macro_regime_trader.research import (
    changed_settings,
    check_holdout,
    count_configurations,
    read_trials,
    record_trial,
)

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
    drawdown: Interval,
) -> str:
    """Render bootstrap CIs and paired tests beside the point estimates.

    Point estimates on their own invite a reader to treat a 0.05 Sharpe gap over
    2,900 bars as a result. These blocks exist so the reader cannot.
    """
    lines = ["", "95% CIs (circular block bootstrap, 2000 resamples)", ""]
    header = f"{'model':<16}{'total_return':>28}{'sharpe_ratio':>28}{'max_drawdown':>28}"
    lines += [header, "-" * len(header)]
    for name, metrics in intervals.items():
        lines.append(
            f"{name:<16}{str(metrics['total_return']):>28}{str(metrics['sharpe_ratio']):>28}"
            f"{str(metrics['max_drawdown']):>28}"
        )

    if comparisons:
        lines += ["", "Paired Sharpe difference vs buy_and_hold (same blocks resampled from both)"]
        for name, result in comparisons.items():
            lines.append(f"  {name:<14} {result}")
    lines += [
        "",
        "Paired max drawdown difference vs buy_and_hold (positive: the strategy fell less)",
        f"  strategy       {drawdown}",
    ]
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
@click.option(
    "--open-holdout",
    default=None,
    metavar="REASON",
    help="Allow a held-out ticker, recording why. Only for a finished candidate.",
)
def backtest(
    ticker: str,
    start: str,
    end: str | None,
    interval: str,
    walk_forward: bool,
    bootstrap: bool,
    open_holdout: str | None,
) -> None:
    """Fetch real market data and run the strategy against buy-and-hold and DMA benchmarks."""
    try:
        _run_backtest_command(ticker, start, end, walk_forward, bootstrap, open_holdout)
    except ValueError as exc:
        # Bad input or bad data. The message says which; a traceback adds nothing.
        raise click.ClickException(str(exc)) from exc


def _run_backtest_command(
    ticker: str,
    start: str,
    end: str | None,
    walk_forward: bool,
    bootstrap: bool,
    open_holdout: str | None,
) -> None:
    settings = get_settings()
    held_out = check_holdout(ticker, settings, open_holdout)

    # Extra history before `start` warms the indicators up; it is never reported on.
    evaluation_start = pd.Timestamp(start)
    click.echo(f"Fetching {ticker} from {start} to {end or 'latest'}, plus warmup...")
    ohlcv = load_bars(ticker, start, end, settings)
    rates = cash_rates(ohlcv, settings)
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
    rows = {name: compute_metrics(curve, settings, rates) for name, curve in curves.items()}
    click.echo(_format_metrics_table(rows))
    record_trial(
        settings,
        ticker=ticker,
        mode="walk_forward" if walk_forward else "full_sample",
        ohlcv=ohlcv,
        curves=curves,
        metrics=rows,
        holdout_reason=open_holdout if held_out else None,
    )

    if bootstrap:
        intervals, comparisons = summarize_uncertainty(
            curves, "buy_and_hold", settings, cash_rate=rates
        )
        drawdown = paired_drawdown_interval(curves["strategy"], curves["buy_and_hold"])
        click.echo(_format_uncertainty(intervals, comparisons, drawdown))


@main.command()
def trials() -> None:
    """List every configuration tried, from the trial log."""
    settings = get_settings()
    recorded = read_trials(settings)
    if not recorded:
        click.echo(f"No trials in {settings.trial_log_path}.")
        return
    header = (
        f"{'when':<17}{'ticker':<8}{'from':<12}{'mode':<14}"
        f"{'return':>9}{'Sharpe':>8}{'vs B&H':>8}{'max DD':>8}  settings changed"
    )
    click.echo(header)
    for trial in recorded:
        ours, hold = trial["metrics"]["strategy"], trial["metrics"]["buy_and_hold"]
        changed = changed_settings(trial["settings"])
        click.echo(
            f"{trial['at'][:16]:<17}{trial['ticker']:<8}{trial['start']:<12}{trial['mode']:<14}"
            f"{ours['total_return']:>9.3f}{ours['sharpe_ratio']:>8.3f}"
            f"{ours['sharpe_ratio'] - hold['sharpe_ratio']:>+8.3f}{ours['max_drawdown']:>8.3f}  "
            + (", ".join(f"{k}={v}" for k, v in changed.items()) or "defaults")
            + (f"  HOLDOUT: {trial['holdout_reason']}" if trial["holdout_reason"] else "")
        )
    click.echo(
        f"\n{count_configurations(recorded)} configurations tried. The best of many looks good "
        "by luck, so judge a result against that number."
    )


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
