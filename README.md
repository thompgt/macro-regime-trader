# Macro Regime Trader

[![CI](https://github.com/thompgt/macro-regime-trader/actions/workflows/ci.yml/badge.svg)](https://github.com/thompgt/macro-regime-trader/actions/workflows/ci.yml)

A quantitative trading **simulation** engine that detects macroeconomic/market
regimes from real historical price data, adaptively sizes exposure per
regime, and enforces strict capital-preservation risk limits. It trades
against a local paper-trading broker only — there is no live order routing
and no broker API keys are required.

**Not investment advice.** This is a research/education project.

## Tech Stack

![Python](https://img.shields.io/badge/Python-3776AB?style=for-the-badge&logo=python&logoColor=white)
![Streamlit](https://img.shields.io/badge/Streamlit-FF4B4B?style=for-the-badge&logo=streamlit&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-009688?style=for-the-badge&logo=fastapi&logoColor=white)
![React](https://img.shields.io/badge/React-20232A?style=for-the-badge&logo=react&logoColor=61DAFB)
![TypeScript](https://img.shields.io/badge/TypeScript-3178C6?style=for-the-badge&logo=typescript&logoColor=white)
![Regime Detection](https://img.shields.io/badge/Regime%20Detection-0B3D2E?style=for-the-badge)
![Backtesting](https://img.shields.io/badge/Backtesting-1F6FEB?style=for-the-badge)
![Risk Management](https://img.shields.io/badge/Risk%20Management-8B1E3F?style=for-the-badge)
![Paper Trading](https://img.shields.io/badge/Paper%20Trading-5A3E8C?style=for-the-badge)

## What is a "macro regime" strategy, and why this shape?

Markets don't behave the same way all the time. A trend-following approach
that thrives in a calm, low-volume uptrend can get shredded during a violent
distribution phase, and a strategy tuned for choppy conditions leaves money
on the table in a clean bull run. A **macro regime** strategy's premise is:
classify *what kind of market this is right now* first, and only then decide
how much risk to take and how to size positions — instead of applying one
fixed rule set to every environment.

This repo splits that idea into four independent, testable stages instead of
one monolithic "trading bot":

- **Regime detection** is pure classification (trend + volatility state), with
  no notion of positions or money — it can be unit-tested against synthetic
  price paths in isolation.
- **Strategy sizing** turns a regime label into a target exposure, but never
  touches an order — it just proposes a `Signal`.
- **Risk management** is the single choke point every signal must pass
  through before it can reach the broker, so circuit breakers and kill
  switches can't be bypassed by a bug elsewhere.
- **Execution** (the mock broker) is the only stage that touches money,
  making it easy to swap in a real broker later without touching the
  regime/strategy/risk logic at all.

Shared contracts (`Regime`, `Signal`, `RiskDecision`, `Fill` in `types.py`)
keep those four stages decoupled — each one only needs to know the shape of
its input and output, not how any other stage is implemented.

## Pipeline

```mermaid
flowchart LR
    A["Data ingestion\nYFinanceProvider\n(real OHLCV, parquet-cached)"] --> B["Regime detection\nMacroRegimeEngine\ntrend + fast re-entry + vol rank"]
    B --> C["Strategy logic\nStrategyManager\nvol de-risk + gearing"]
    C --> D["Risk gate\nRiskManager\ncircuit breaker + kill switch"]
    D --> E["Execution\nMockBroker\nno-trade band, slippage, financing"]
    E --> F["Backtest / reporting\nanalytics, benchmarks,\ndashboard, notebook"]

    B -.-> R1["sustained_bull"]
    B -.-> R2["structural_bear"]
    B -.-> R3["volatile_distribution"]
    B -.-> R4["compressed_liquidity"]
```

## Quickstart

```bash
git clone https://github.com/thompgt/macro-regime-trader.git
cd macro-regime-trader
pip install -e ".[dev]"

# Run the test suite
pytest -q

# Backtest a real ticker against buy-and-hold and a 200-DMA benchmark
mrt backtest --ticker SPY --start 2015-01-01

# Launch the Streamlit dashboard
mrt dashboard

# Or build and serve the React dashboard (needs Node 22+), at http://127.0.0.1:8000
npm --prefix web ci
npm --prefix web run build
mrt serve

# Or open the live walkthrough notebook
jupyter notebook notebooks/demo.ipynb
```

Example `mrt backtest` output:

```
Fetching SPY 1d bars from 2013-07-30 (warmup) / 2015-01-01 (evaluated) to latest...
Loaded 3372 bars (360 used as warmup).

Mean exposure: 1.13x

model               total_return    sharpe_ratio    max_drawdown        win_rate
--------------------------------------------------------------------------------
strategy                  2.5062          0.6175         -0.2408          0.6015
buy_and_hold              3.3531          0.6728         -0.3372          0.5450
dma_crossover             1.4743          0.5267         -0.2276          0.6128
```

## How it works

Real OHLCV data flows through four stages, in order, on every bar:

```
YFinanceProvider  →  MacroRegimeEngine  →  StrategyManager  →  RiskManager  →  MockBroker
   (real data)          (classify)          (size signal)      (veto/clamp)     (execute)
```

1. **`MacroRegimeEngine`** (`core/macro_engine.py`) — classifies each bar into
   one of four regimes (`sustained_bull`, `volatile_distribution`,
   `structural_bear`, `compressed_liquidity`) along two axes: **trend** (price
   vs. a 200-bar mean, plus the sign of a fast/slow EMA spread) and
   **volatility state** (realized vol ranked against its own trailing year).
   Volume participation is a confirming input only — it refines the quiet/
   compressed call but never vetoes a trend call.

   Crucially, risk-off (`structural_bear`) requires **both** a broken long-term
   trend **and** no reclaim of a rising short MA. A long-term trend filter on
   its own exits after a drawdown has begun and re-enters long after the
   recovery; the fast re-entry condition is what keeps this from sitting out
   V-shaped rebounds, and it is where most of the strategy's edge comes from.

2. **`StrategyManager`** (`core/strategies.py`) — sizes the position as
   `regime weight x volatility de-risk x gearing`. Only `structural_bear` is
   de-allocated; among risk-on regimes, **volatility does the sizing** rather
   than a hand-set weight per label. The de-risk scalar,
   `min(1, target_vol / realized_vol)`, can only ever *cut* exposure — letting
   it lever up into calm markets is short vol-of-vol and measurably hurt
   risk-adjusted returns. Gearing (`base_leverage`, default 1.5x) then sets the
   level of risk, capped by `max_leverage`.

3. **`RiskManager`** (`core/risk_manager.py`) — the only gate before
   execution. Halts trading for 10 bars on a >4% single-session equity loss
   (circuit breaker — on a daily index a bar is a session, so this is a >4%
   one-bar loss measured against the previous close), and permanently locks trading (writes
   `TRADING_LOCKED.json`) on a >50% peak-to-trough drawdown (kill switch). The
   kill switch sits deliberately far beyond the strategy's own expected worst
   drawdown: the lock is irreversible, so a threshold near normal behaviour
   turns a survivable decline into a dead account for the rest of the run.

4. **`MockBroker`** (`simulation/mock_broker.py`) — a stateful, long-only
   paper broker: $100,000 starting balance, 0.04% slippage per trade, interest
   charged on borrowed cash and yield credited on idle cash (so leverage is
   never free — and the same short rate is credited to the benchmarks' idle cash
   and subtracted in every Sharpe, so nobody books risk-free carry as alpha),
   full ledger + equity curve. It also owns the **no-trade band**:
   holding a constant exposure *fraction* would otherwise force a trade every
   bar as price drifts, bleeding slippage for no change in stance.

Signals are executed with a **one-bar lag** — the signal computed from bar
`t-1`'s close is what trades at bar `t`'s close — so no decision uses the price
it trades at. Risk exits follow the same rule: a loss at one close is sold at the next.

`backtest/engine.py` wires all four together for a full-sample run, or a
rolling walk-forward evaluation (`--walk-forward`) that only reports
out-of-sample windows. `backtest/analytics.py` and `backtest/benchmarks.py`
compute Sharpe/drawdown/win-rate and compare against buy-and-hold and a
200-day moving-average crossover.

All market data comes from Yahoo Finance via `yfinance`
(`data/yfinance_provider.py`), cached to local parquet so repeat backtests
don't re-hit the network. A window that has already ended is cached forever; one
that is still open (no `--end`, or an end date of today or later) is cached for
the day and refetched the next. Today's unfinished bar is never used, and data
with missing prices, duplicate dates or impossible values is rejected rather
than simulated. Only daily bars are supported. Every numeric
threshold (EMA windows, risk limits,
slippage, starting balance, walk-forward window sizes, ...) is centralized in
`config.py` and overridable via environment variables or a `.env` file — see
`.env.example`.

## Results

The charts and tables below are real output from a single run of
`python scripts/generate_readme_charts.py` against SPY daily OHLCV pulled
through `yfinance` (evaluated 2015-01-02 → 2026-12-23, 3,012 bars, 101 trades,
mean exposure 1.13x). Numbers shift slightly run-to-run as new bars arrive —
this is one concrete snapshot, not a cherry-picked or fabricated result.

**Strategy vs. benchmarks.** The regime strategy against plain buy-and-hold and
a 200-day moving-average crossover — same data, same $100,000 start, net of
slippage and financing:

![Equity curves: strategy vs benchmarks](images/equity_curves.png)

| model | total_return | sharpe_ratio | max_drawdown | win_rate |
|---|---|---|---|---|
| strategy | 2.5062 | 0.6175 | -0.2408 | 0.6015 |
| buy_and_hold | 3.3531 | 0.6728 | -0.3372 | 0.5450 |
| dma_crossover | 1.4743 | 0.5267 | -0.2276 | 0.6128 |

All three models are warmed on the same pre-evaluation history and rebased to the
same $100,000 at the first reported bar. That parity is deliberate and was not
always true: an earlier version fed the benchmarks only the evaluation slice, so
the 200-DMA benchmark's rolling mean was undefined — and its position therefore
flat — for the first ~200 reported bars, while the strategy was handed 520
calendar days of warmup by design. Correcting it moved the DMA benchmark from
1.68 to 1.72 total return on this sample (2015 was flat, so sitting in cash cost
it little); the DMA's shortfall against buy-and-hold is real, not an artifact.

Read that carefully: **the strategy trails buy-and-hold on both return and
Sharpe.** It returns 2.51 against buy-and-hold's 3.35, with a Sharpe of 0.617
against 0.673. The [bootstrap below](#how-much-of-this-is-noise) cannot tell
that Sharpe gap from zero. What it does show is a drawdown about 10 percentage
points shallower (-24% vs -34%).

An earlier version of this README claimed a clear edge (3.46 vs 3.35 return,
0.87 vs 0.81 Sharpe). Neither claim survived three corrections:

- **The circuit breaker was dead code.** The engine reset the breaker's session
  baseline to the same equity value it then compared against, so measured
  session drawdown was identically zero and the breaker never fired once in 13
  years of SPY — not even in March 2020. With it live it trips 14 times, stands
  the book down for 10 bars each time, and those stand-downs land
  disproportionately at the bottom of selloffs, right before the rebound. That
  costs ~0.44 of total return. The risk control is real, it does what it was
  specified to do, and it is *expensive*. All three are true at once.
- **Risk exits filled at the close that triggered them.** The breaker read a
  bar's close, then sold at that same close, which no real account can do. The
  exit now fills one bar later, like every other order. On identical data that
  moved total return from 2.72 to 2.51 and Sharpe from 0.649 to 0.617.
- **Sharpe used a zero risk-free rate while the strategy was credited 2%/yr on
  idle cash.** That books risk-free carry as alpha — and doubly so, since the
  benchmarks got no such credit. Now one short rate (`cash_yield_rate`) is
  credited to idle cash in *every* model and subtracted in *every* Sharpe.
  At the time, strategy Sharpe went 0.850 → 0.723, buy-and-hold 0.833 → 0.719: most of the
  apparent risk-adjusted edge was the accounting asymmetry, not the signal.

The mechanism is worth being precise about. The *edge* such as it is comes from
the regime gate's risk-adjusted return — unlevered it earns a better Sharpe than
buy-and-hold, largely by not sitting out V-shaped recoveries. But it earns that
at lower volatility, because it holds cash during bear regimes, so unlevered it
trails badly on raw return. Gearing (1.5x) is what converts a risk-adjusted
difference into something comparable on absolute return. Leverage is a
consequence of the edge, not a substitute for one — and the volatility de-risk
scalar is what makes carrying it defensible.

**What the engine sees, and what it does about it.** Classification over time,
with the exposure it produced. Risk comes off entirely only in
`structural_bear`; elsewhere the de-risk scalar trims the position as realized
volatility rises:

![Regime classification timeline](images/regime_timeline.png)

**Full-sample vs. walk-forward.** `--walk-forward` warms up and evaluates on
rolling windows, so reported performance only reflects bars outside each
window's own indicator warmup.

Be precise about what that does and does not establish. It is out of sample with
respect to *indicator state*. It is **not** out of sample with respect to the
*configuration*: the comments in `config.py` record parameters chosen by looking
at results on this same SPY history (the rebalance band raised 0.08 → 0.25
because it "improved return, Sharpe and drawdown"; the kill switch 0.35 → 0.50;
the ATR stop disabled because it "cost both return and Sharpe"). Every
walk-forward window inherits that selection, so this procedure structurally
cannot detect it. The ticker-decade grid further down is the more honest test,
because those assets were not what the defaults were chosen on.

`train_window` is also constrained: it must be at least
`Settings.required_warmup_bars` (272 with the shipped defaults — bound by the
20-bar realized-vol window plus the 252-bar rank lookback), and
`run_walk_forward_backtest` raises if it is not. It used to be 180, against a
200-bar trend MA and that 272-bar vol rank. The engine's relaxed `min_periods`
happily produced labels anyway, from a *shorter* MA and a *truncated* volatility
distribution — so the "out-of-sample" run was a different strategy than the
full-sample run it was being compared to, and it failed in the flattering
direction (a truncated vol rank marks fewer bars as elevated, so the book stays
larger). Correcting it to 300 dropped walk-forward return from 3.08 to 2.84 at
the time.

![Full-sample vs walk-forward equity](images/walkforward_vs_fullsample.png)

Over 50 out-of-sample windows (2015-01-02 to 2026-12-07; the leftover bars do not
fill a window) the result matches the full sample, and so does the conclusion:

| model | total_return | sharpe_ratio | max_drawdown | win_rate |
|---|---|---|---|---|
| strategy_walk_forward | 2.5042 | 0.6171 | -0.2454 | 0.6005 |
| buy_and_hold | 3.2604 | 0.6662 | -0.3372 | 0.5445 |
| dma_crossover | 1.4720 | 0.5278 | -0.2276 | 0.6112 |

Out of sample the strategy loses to buy-and-hold on **both** return (2.50 vs
3.26) and Sharpe (0.617 vs 0.666). Only the drawdown advantage survives. Take
that at face value: on this asset over this history, what this engine buys you is
a shallower drawdown, paid for in return.

### How much of this is noise?

All of the Sharpe gap, on the evidence available. `mrt backtest` prints a circular block
bootstrap (2,000 resamples, blocks of ~14 bars so volatility clustering
survives) beside every headline number, and a **paired** Sharpe test — the same
resampled blocks are drawn from the strategy and the benchmark, so what is
bootstrapped is the *spread* between two correlated models rather than two
independent noisy levels. Full sample:

| model | total_return (95% CI) | sharpe_ratio (95% CI) |
|---|---|---|
| strategy | 2.5062 [0.2303, 8.4215] | 0.6175 [0.0655, 1.1729] |
| buy_and_hold | 3.3531 [0.4077, 11.0702] | 0.6728 [0.1427, 1.2515] |
| dma_crossover | 1.4743 [0.1111, 4.1475] | 0.5267 [−0.0295, 1.0721] |

| comparison | Sharpe difference (95% CI) | p |
|---|---|---|
| strategy − buy_and_hold, full sample | −0.0554 [−0.4679, +0.3527] | 0.80 |
| strategy − buy_and_hold, walk-forward | −0.0490 [−0.4837, +0.3849] | 0.83 |

The Sharpe difference is a small fraction of its own confidence interval. Twelve years
of daily bars is simply not enough data to resolve a gap this size: the
standard error of an annualized Sharpe on ~3,000 bars is roughly ±0.35, so
nothing smaller than about half a Sharpe point could be distinguished here no
matter how the strategy were built. **The correct reading of this project's
headline is that the regime overlay is indistinguishable from buy-and-hold on
risk-adjusted return, with a materially shallower drawdown.** The drawdown
difference is the one claim the data supports.

### Where this does *not* work

The parameters were sanity-checked across SPY, QQQ, IWM, EFA and EEM over two
disjoint decades (2005-2015 and 2015-2026). To be clear about the direction of
that check: several defaults *were* chosen by looking at SPY results on the
reported sample (see `config.py`), and this grid is where that shows up — SPY is
the asset the defaults were validated for. The full grid, so the failures are
visible (evaluated through 2026-12-23):

| era | ticker | return | vs B&H | Sharpe | vs B&H | max DD | vs B&H | wins |
|---|---|---|---|---|---|---|---|---|
| 2015-2026 | SPY | 2.506 | 3.353 | 0.617 | 0.673 | -0.241 | -0.337 | 1 |
| 2015-2026 | QQQ | 4.601 | 6.182 | 0.743 | 0.764 | -0.306 | -0.351 | 1 |
| 2015-2026 | IWM | 0.980 | 1.619 | 0.290 | 0.384 | -0.304 | -0.411 | 1 |
| 2015-2026 | EFA | 1.023 | 1.329 | 0.326 | 0.381 | -0.258 | -0.342 | 1 |
| 2015-2026 | EEM | 0.285 | 0.912 | 0.096 | 0.268 | -0.457 | -0.398 | 0 |
| 2005-2015 | SPY | 1.159 | 1.092 | 0.441 | 0.367 | -0.326 | -0.552 | **3** |
| 2005-2015 | QQQ | 2.780 | 1.821 | 0.713 | 0.501 | -0.301 | -0.534 | **3** |
| 2005-2015 | IWM | 0.575 | 1.145 | 0.229 | 0.348 | -0.286 | -0.586 | 1 |
| 2005-2015 | EFA | 1.090 | 0.519 | 0.392 | 0.212 | -0.295 | -0.610 | **3** |
| 2005-2015 | EEM | 0.939 | 1.112 | 0.332 | 0.330 | -0.352 | -0.664 | 2 |

Read that honestly rather than as "this beats the market":

- **Nothing beats buy-and-hold on return or Sharpe since 2015**, SPY included,
  even though SPY is the asset these defaults were validated for. All of the
  return wins (SPY, QQQ, EFA) come from 2005-2015, which contains the 2008 crash.
- **Drawdown reduction is the reliable effect**, holding in 9 of 10
  ticker-decades, often by a wide margin.
- **Converting that into higher return is not reliable**: 3 of 10 ticker-decades.
  An almost uninterrupted uptrend is where a defensive filter can only cost you,
  and repeated whipsaws with no persistent trend (IWM) hurt it too.
- **EEM since 2015 is the honest worst case** — worse on all three, *including a
  deeper drawdown than buy-and-hold*. Gearing amplified an asset where the trend
  signal added nothing, which is precisely the failure mode leverage creates.

Two further caveats worth stating plainly. This is a long-only equity-index
strategy validated on ~20 years containing two major crashes and one historic
bull market — a small number of genuinely *independent* regime cycles, whatever
the bar count suggests. And the default configuration uses 1.5x gearing, so it is
a higher-risk posture than buy-and-hold in absolute terms even where its realized
drawdown was smaller; `MRT_BASE_LEVERAGE=1.0` gives the unlevered version, which
on SPY earns a *better* Sharpe (0.72) and a shallower drawdown (-0.17) but returns
2.06 against buy-and-hold's 3.35.

Reproduce all of the above with `python scripts/generate_readme_charts.py`, or
`mrt backtest --ticker SPY --start 2015-01-01 [--walk-forward]`.

## CLI

```bash
mrt backtest --ticker SPY --start 2015-01-01 [--end YYYY-MM-DD] [--walk-forward] [--no-bootstrap]
mrt dashboard [--host 0.0.0.0] [--port 8501]
mrt serve [--host 127.0.0.1] [--port 8000] [--web-dir web/dist]
```

## Dashboard & notebook

- `mrt serve` serves the React dashboard in `web/` and the JSON API behind it
  (`GET /api/backtest?ticker=SPY&start=2015-01-01[&end=...]`, interactive docs at
  `/docs`). It shows the metrics, equity, drawdown, exposure and regime charts
  with one shared crosshair, and the trade log. The API has no authentication, so
  keep it on the local machine.
- `mrt dashboard` launches a Streamlit app: current regime badge, overlaid
  equity curves (strategy vs. buy-and-hold vs. DMA crossover), and the trade
  ledger.
- `notebooks/demo.ipynb` is the same walkthrough as a live, re-runnable
  notebook — fetch real data, detect regimes, backtest, compare benchmarks,
  and run a walk-forward evaluation, with plots at each step.
- `scripts/generate_readme_charts.py` regenerates the [Results](#results)
  charts and metrics tables above from one real run.

## Docker

```bash
docker build -t macro-regime-trader .
docker run --rm -p 8501:8501 macro-regime-trader          # dashboard
docker run --rm --entrypoint mrt macro-regime-trader backtest --ticker SPY --start 2020-01-01
```

## Project layout

```
src/macro_regime_trader/
  config.py            # centralized, env-overridable settings
  types.py             # shared Regime / Signal / RiskDecision / Fill contracts
  data/                 # DataProvider protocol + real YFinanceProvider
  core/                 # macro_engine, strategies, indicators, risk_manager
  simulation/           # mock_broker
  backtest/             # engine, analytics, benchmarks
  reporting.py          # shapes a backtest for display, shared by both dashboards
  api.py                # JSON API for the React dashboard
  dashboard/            # Streamlit app
  cli.py                # `mrt` entry point
web/                    # React + TypeScript dashboard (Vite, Tailwind, uPlot)
tests/                  # one test file per module, no network calls
notebooks/demo.ipynb    # live, executable demo
scripts/                # regenerate the README charts from a real run
images/                 # charts referenced from this README
```

## Development

```bash
pip install -e ".[dev]"
pytest -q               # 154 tests, no network required
ruff format . && ruff check .
mypy src
```

For the React dashboard, run `mrt serve` in one terminal and `npm run dev` in
`web/` in another. Vite reloads on save and forwards `/api` to `mrt serve`.
`npm run lint`, `npm test` and `npm run build` are the checks.

CI (`.github/workflows/ci.yml`) runs only lint and unit tests, for every
pull request: `ruff check` and pytest on Python 3.11/3.12, and ESLint and Vitest
for `web/`. It does not type-check or build `web/`, so run `npm run build` before
merging a change there.

See `docs/PRD.md` for the product requirements and roadmap,
`workplan.md` for the build milestone history and `CLAUDE.md` for the
working conventions (commit frequently, keep contracts in `types.py`, etc.)
used while building this project with Claude Code.
