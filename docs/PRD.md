# Macro Regime Trader: Product Requirements (baseline)

| | |
|---|---|
| Status | Draft baseline, for review |
| Date | 2026-12-24 |
| Code reviewed | `fix/audit-remediation` at `667efb5`; CI as on `master` at `0491c88` |
| Scope | Research and paper trading. No live orders, no investment advice |

## 1. Summary

The application is a well-structured, honest backtesting tool for one rule-based
strategy on one asset at a time. Three things hold it back:

1. **It is not yet a macro application.** Regimes come only from an asset's own
   price and volume. No rates, inflation, employment or positioning data is used.
2. **Some inputs silently produce wrong results.** Weekly bars more than triple
   the reported Sharpe, and one missing price turns the rest of a run into `NaN`.
3. **The strategy has no demonstrated return edge.** It trails buy-and-hold on
   return and Sharpe. Its shallower drawdown is the only visible benefit.

The recommended order is therefore: fix correctness, add point-in-time macro
data, then test ML against the existing rules. Infrastructure follows a need.
Most of the candidate tools are deferred or rejected, with reasons in section 7.

**Decisions needed from the owner are in section 11.** The most urgent is data
rights: the current price source and the most obvious macro source (FRED) both
have terms that conflict with this project's plans.

## 2. Current state

### 2.1 Stack

| Area | Today |
|---|---|
| Language | Python, `>=3.10` declared; CI tests 3.11 and 3.12 |
| Data and numerics | pandas, NumPy, PyArrow/Parquet |
| Source | Yahoo Finance through `yfinance`, cached in local Parquet files |
| Configuration | pydantic-settings, `MRT_*` environment variables |
| Interfaces | Click CLI (`mrt`), Streamlit dashboard, Jupyter notebook |
| Quality | pytest, Ruff, mypy (local only) |
| Delivery | GitHub Actions on pull requests; single-stage Dockerfile |

### 2.2 Architecture

```mermaid
flowchart LR
    Y[Yahoo Finance] --> P[YFinanceProvider<br/>Parquet cache]
    P --> R[MacroRegimeEngine<br/>4 regimes]
    R --> S[StrategyManager<br/>target exposure]
    S --> K[RiskManager<br/>veto]
    K --> B[MockBroker<br/>ledger, equity]
    B --> A[Analytics, benchmarks,<br/>bootstrap]
    A --> U[CLI / dashboard / notebook]
```

Stages communicate through small shared types (`Regime`, `Signal`,
`RiskDecision`, `Fill`), so a new classifier or data source can be added without
rewriting the simulation.

### 2.3 What it can do

- Download, normalise and cache OHLCV bars for a ticker.
- Label each bar as sustained bull, volatile distribution, structural bear or
  compressed liquidity.
- Size a long-only position, reduce it as volatility rises, and apply gearing.
- Halt after a large one-bar loss, and lock after an extreme drawdown.
- Simulate slippage, margin interest, idle-cash yield and a no-trade band.
- Compare with buy-and-hold and a 200-day moving average, over the full sample
  or rolling windows, with bootstrap confidence intervals.

It cannot hold a multi-asset portfolio, use macro data, save or compare runs,
run on a schedule, maintain a persistent paper account, or serve an API.

### 2.4 Measured baseline

These are the figures before the defect fixes. Afterwards the strategy returns
2.51 with a Sharpe of 0.617, because risk exits no longer fill at the close that
triggered them. Current results are in the README.

SPY from 2015-01-01, default settings, data downloaded 2026-12-24:

| Model | Total return | Sharpe | Max drawdown |
|---|---:|---:|---:|
| Strategy (1.5x base gearing) | 2.74 | 0.652 | -24.1% |
| Strategy, no gearing | 2.02 | 0.714 | -16.7% |
| Buy and hold | 3.38 | 0.676 | -33.7% |
| 200-day average | 1.47 | 0.526 | -22.8% |

Returns are multiples of starting capital (2.74 = +274%). The strategy's Sharpe
difference from buy-and-hold is -0.024, 95% CI [-0.457, 0.408]: statistically
indistinguishable. Rows use one sample whose history also informed the defaults.

Engineering baseline: 89 tests passed in about 42 seconds, with 76% line coverage.
A full SPY backtest takes about 1.1 seconds, excluding download and bootstrap.
These figures were taken with the cache fix described in D3 present but uncommitted.

## 3. Strengths

- **Clear boundaries.** Classification, sizing, risk and execution are separate.
- **Lookahead is tested.** Truncation tests check that future bars do not change
  earlier labels, features or results.
- **Realistic comparison.** Signals are lagged, borrowing costs money, and
  benchmarks get the same warm-up and cash yield.
- **Honest reporting.** Paired bootstrap tests accompany headline figures, and
  the README documents where the strategy fails.
- **Good foundations.** Typed contracts, central settings, injected downloader,
  and tests that need no network.

## 4. Weaknesses

### 4.1 Defects

**Status 2026-12-24: D1 to D14 are fixed on `fix/prd-defects`.** The table keeps
the original findings. Two details differ from the first proposal: a close outside
the day's high-low range is a warning, because Yahoo publishes such bars for real
FX and foreign listings, and weekly and monthly bars are refused, not supported.

"Reproduced" means the behaviour was triggered during this review.

| ID | Priority | Defect | Evidence |
|---|---|---|---|
| D1 | P0 | Weekly and monthly bars, both offered in the dashboard, are annualised as if daily, and lookbacks count bars rather than days | Reproduced on weekly SPY: Sharpe 1.38 as shipped, 0.40 using 52 periods. Only 74 warm-up bars against 272 required |
| D2 | P0 | One missing close corrupts the rest of the simulation without an error | Reproduced: one `NaN` close made 2,373 of 3,373 equity values `NaN`, while a plausible Sharpe was still printed |
| D3 | P0 | On `master`, a request with no end date is cached forever under the key `latest` | Read in code. A fix exists in the owner's working tree but is not committed |
| D4 | P0 | A request whose end date is today or later is also cached forever. D3's fix does not cover this | Reproduced: a later run reused the old file. The dashboard's end-date picker defaults to today |
| D5 | P0 | Today's unfinished bar is treated as a completed daily bar | Reproduced: a run before midday on 2026-12-24 included a bar for that date |
| D6 | P1 | The risk check reads a bar's close and exits at that same close, contradicting the README's claim that no decision uses the price it trades at | Reproduced: in a simulated 15% crash, exposure went from 1.46x to zero on the crash bar |
| D7 | P1 | Joining walk-forward windows drops the return into each window's first bar | Reproduced: strategy return 2.72 as shipped, 2.86 corrected. Buy-and-hold put through the same join gives 3.63 against a true 3.55. The conclusion does not change |
| D8 | P1 | Walk-forward ignores the requested start date | Reproduced: requested 2015-01-01, reported from 2014-10-07 |
| D9 | P1 | Impossible settings are accepted | Reproduced: negative balance, 300% slippage and a fast average slower than the slow one all loaded |
| D10 | P1 | The ticker is used in the cache path without checking | Reproduced: `../../` resolves outside the cache folder. Low risk locally, serious once there is an API |
| D11 | P2 | An unknown ticker prints a Python traceback in the CLI | Reproduced |
| D12 | P2 | The dashboard "Trade Log" counts days, not trades | Reproduced: it offered "all 1255 trades" because `hold` rows are included |
| D13 | P2 | Duplicate dates crash with an unrelated pandas message | Reproduced |
| D14 | P2 | The dashboard uses `use_container_width`, which Streamlit marks for removal | Reproduced as a warning; Streamlit has no upper version limit here |

### 4.2 Product and research gaps

- ~~**No macro inputs**, despite the name.~~ Tested 2026-12-25: a yield curve rule is
  available but off, as it did not pass. See `docs/research.md`.
- **The four regimes barely affect sizing.** Three share weight 1.0 and only
  structural bear differs. Compressed liquidity covered 0.8% of bars.
- (Since 2026-12-25 there is a locked holdout and a trial log.)
  **Selection bias.** Defaults were tuned with results from the reported SPY
  history. There is no untouched holdout or record of attempted configurations.
- (Fixed 2026-12-25: rates are now the 3-month Treasury yield of each date.)
  **A fixed 2% cash rate and 5% margin rate** are applied across periods with
  very different interest rates, which affects both returns and Sharpe.
- ~~**Drawdown has no confidence interval**, although it is the main claimed benefit.~~
  Added 2026-12-25: on SPY the benefit cannot be told from zero.
- **Gearing worsens Sharpe** in the baseline above (0.652 against 0.714).

### 4.3 Engineering gaps

- The CLI has 0% test coverage and the dashboard 25%.
- Dependencies have minimum versions but no lockfile, so builds can change.
- Local mypy fails: its Python 3.10 target cannot parse the installed NumPy's
  type stubs. With a 3.12 target all 22 files pass.
- Python 3.10 is declared as supported but not tested in CI.
- The Docker image runs as root, has no health check and is not built in CI.
- `pyproject.toml` says MIT, but the repository has no `LICENSE` file.
- Runs are not saved with their settings, data version and code version.
- `yfinance` is a single point of failure, with no retry or fallback.

## 5. Goals

| Goal | Measure |
|---|---|
| Results can be trusted | D1 to D10 fixed, each with a regression test |
| Runs can be reproduced | Same code, settings and data snapshot give the same metrics |
| Regimes use macro data | At least three permitted sources, joined by publication time |
| ML claims are credible | Every model compared with the rules on data not used for selection |
| Setup stays light | Core CLI works offline from cached data, without Docker or a server |

**Non-goals:** live trading, high-frequency data, investment advice, hosting for
the public, or adopting a tool to demonstrate it.

**Users:** the owner as researcher first; other developers running it locally
second. This is an assumption, and scale decisions below depend on it.

## 6. Requirements

### 6.1 Correctness (first)

- **R1** Derive periods per year from the interval. Until lookbacks support them,
  remove weekly and monthly choices rather than show wrong numbers.
- **R2** Validate every frame at ingestion: unique ordered dates, positive finite
  prices, and non-negative volume. Reject bad data with a clear message; never
  fill it silently. Warn when open or close falls outside the high-low range.
- **R3** Exclude unfinished bars, using the exchange calendar and time zone. Only
  cache a window permanently when its end date has passed.
- **R4** Choose and document one risk-exit rule. Default: decide at the close,
  fill on the next bar. Report the effect on results.
- **R5** Carry the previous equity into each walk-forward window, and respect the
  requested start.
- **R6** Add bounds and cross-field checks to `Settings`; sanitise cache names.
- **R7** Add CLI tests and a dashboard run test using stored data.

### 6.2 CI

The requested simple pipeline **already exists on `master`**: Ruff and pytest on
Python 3.11 and 3.12 for each pull request. Keep it small.

| Step | When |
|---|---|
| Ruff lint and unit tests | Exists. Also run on pushes to `master` |
| Lockfile, and CI installing from it | Now |
| Align declared and tested Python versions | Now |
| Dependabot; cancel superseded runs | Now; configuration only |
| Correct mypy's target, then consider making it required | After D1 to D10 |
| Docker build | When the image changes, on pull requests touching it |
| Live source checks | Weekly and separate, never blocking a pull request |

Format and type checks were deliberately removed from CI on 2026-12-14, so this
document does not put them back without the owner's agreement.

### 6.3 Data sources

Endpoints marked "tested" returned data without a key on 2026-12-24. Terms were
read for this review but are not legal advice.

| Source | Use | Access | Terms | Decision |
|---|---|---|---|---|
| US Treasury yield curve | Curve slope and level, cash rate | CSV, tested | No restriction found on the page | **Adopt first** |
| CFTC Commitments of Traders | Futures positioning | API, tested | No restriction found on the page | **Adopt** |
| BLS | CPI, unemployment | API, tested; free key raises limits | Public domain; cite source and access date | **Adopt** |
| Federal Reserve H.15 | Policy and market rates | XML zip, tested | None stated on pages read | **Adopt if** Treasury data is insufficient |
| ECB Data Portal | FX, euro-area rates | CSV, tested | Not reviewed | Later, for non-US assets |
| SEC EDGAR | Filings for text features | Free, 10 requests/second, contact in User-Agent | Copying and redistribution allowed | Later, with single stocks |
| **FRED** | Convenient copy of most series | Free key | **Bars ML training and storing or caching content without consent** | **Do not use** without written permission |
| **Cboe VIX file** | Implied volatility | Free CSV | **Site content requires prior approval** | **Do not use** without permission |
| **Yahoo via `yfinance`** | Prices (current) | Unofficial | yfinance says personal use only; Yahoo's terms prohibit automated collection | **Unresolved**, see section 11 |

Using the original agencies instead of FRED costs one small adapter per source.

**R8: point-in-time correctness.** Each observation stores `series_id`,
`period_end`, `released_at`, `retrieved_at`, `value` and `source`. A backtest may
only see values whose `released_at` precedes the decision. Two traps:

- COT data describes Tuesday but is normally published on Friday.
- CPI and employment figures arrive after their month ends, and the BLS API was
  not confirmed to provide earlier vintages. Until it is, exclude revised series
  from historical claims and begin archiving each download now.

### 6.4 Data design

Bars are tiny. The SPY file holds 3,373 rows in 175 KB, about 52 bytes per row.
Extrapolating, 500 tickers over 20 years is roughly 2.5 million rows and 130 MB.
That fits comfortably on a laptop, which drives most decisions in section 7.

```mermaid
flowchart LR
    A[Source adapters] --> V{Validate}
    V -->|pass| W[Raw snapshots<br/>immutable Parquet]
    V -->|fail| Q[Quarantine + clear error]
    W --> D[DuckDB<br/>point-in-time joins]
    D --> E[Regime engine<br/>rules or model]
    E --> T[Backtest]
    T --> M[Run record:<br/>code, settings, data hash, metrics]
    M --> U[CLI / dashboard / later API]
```

- **R9** Write snapshots once, with a content hash and retrieval time. This also
  protects old runs from Yahoo's changing adjusted prices.
- **R10** Generalise the provider protocol so prices and macro series each have a
  small interface. Retry temporary failures with limits; never swap sources silently.

### 6.5 AI and ML

About eleven years of daily data cannot resolve small Sharpe differences: the
README estimates a standard error near 0.35. "Beat Sharpe" is therefore a poor
first target. Volatility and regime persistence can be measured much sooner.

| Order | Feature | Compare with | Accept when |
|---|---|---|---|
| 1 | Evaluation harness: purged time splits, a locked holdout, a log of every trial | Nothing | Required before any model |
| 2 | Volatility forecast (HAR, then gradient boosting) feeding the sizing rule | Current 20-day volatility | Lower forecast error out of sample on most tested assets |
| 3 | Regime probabilities (hidden Markov or Markov-switching) | Current rules | Better out-of-sample likelihood than a simple baseline, with stable labels |
| 4 | Macro features added to 2 and 3 | The same model without macro | Improvement survives on held-out assets |
| 5 | Drawdown-risk classifier | Base rate and current rules | Better calibrated probabilities, including bootstrap intervals |
| 6 | Plain-language run explanation by a local LLM | A fixed template | Every number matches the run record |

Rules for all models: fit scaling and parameters inside each training window; use
filtered, never smoothed, regime probabilities; and keep the rules as the default
until a model passes. A null result is a valid outcome and gets recorded.

**LLMs must not generate trading signals in historical tests.** A model trained
on past text may already know what happened, and removing dates does not prove
otherwise. Use LLMs to explain results, not to predict them.

### 6.6 API

> **Update, 2026-12-24.** The React dashboard in `web/` met the condition below, so
> a small read-only API now exists: `GET /api/backtest` and `GET /api/health`. It
> runs each backtest on request and stores nothing. Run IDs and persistence stay
> in M4.

Add a FastAPI service only when something besides the CLI and dashboard needs
results. Minimum shape: `POST /v1/runs` returning a run ID, `GET /v1/runs/{id}`,
`GET /v1/regimes/{ticker}` and `GET /health`. Validate tickers, cap date ranges,
bind to localhost by default and require authentication before exposing it.

## 7. Technology decisions

Licences were checked in the projects' repositories on 2026-12-24 unless noted.
"Defer" names the condition that would change the answer.

| Need | Candidate | Licence | Decision | Reason or trigger |
|---|---|---|---|---|
| Query engine | **DuckDB** | MIT | **Adopt** | Queries Parquet in process; no server |
| File format | **Parquet + Arrow** | Apache-2.0 | **Keep** | Already present and sufficient |
| Table format | PyIceberg or delta-rs | Apache-2.0 | Defer | Needs concurrent writers, schema evolution or large incremental tables. Choose one, never both |
| Relational | PostgreSQL | PostgreSQL licence | **Adopt in M4** | For a persistent paper account, run records and API: migrations, constraints, `NUMERIC` money, UTC timestamps |
| NoSQL | MongoDB | SSPL (licence text not rechecked) | Reject | Data is tabular or relational. PostgreSQL `JSONB` covers flexible metadata |
| Object storage | MinIO | AGPL-3.0 | **Reject** | Repository is archived and marked no longer maintained |
| Object storage | SeaweedFS | Apache-2.0 | Defer | Local files work. Trigger: several machines need shared data |
| Processing | Spark | Apache-2.0 | Reject at this scale | About 130 MB at 500 tickers. Reconsider beyond one machine's capacity |
| Ingestion | Airbyte | Elastic License 2.0 | Reject | Source-available, and a heavy platform for a few small files |
| Ingestion | dlt | Apache-2.0 | Defer | Lighter option if handwritten adapters exceed about five |
| Streaming | Kafka | Apache-2.0 | Reject for now | Strategy acts once per day. Trigger: real intraday events with multiple consumers |
| Multidimensional | Cube | Apache-2.0 / MIT | Defer | Needs several BI consumers sharing metrics; DuckDB views do this today |
| Multidimensional | Atoti | Proprietary community EULA | **Reject** | Search results report no commercial use, user limits and mandatory telemetry |
| Scheduling | GitHub Actions or cron | n/a | Adopt in M2 | One daily job does not need an orchestrator |
| Orchestration | Dagster | Apache-2.0 | Defer | Trigger: dependent jobs needing backfills and lineage |
| Experiments | MLflow | Apache-2.0 | **Adopt in M3** | Local tracking and model versions, without a server |
| Serving | BentoML | Apache-2.0 | Defer | Daily batch scoring needs no model server |
| Drift | Evidently | Apache-2.0 | Defer | After a model has been accepted and runs on a schedule |
| LLM runtime | Ollama | MIT | Adopt in M5 | Free and local. Check each model's own licence |
| LLM workflow | LangGraph | MIT | Defer | One prompt needs no graph. Trigger: multi-step tools with branching |
| Retrieval | LlamaIndex | MIT | Defer | Trigger: searching a real corpus, such as filings |
| LLM tracing | Langfuse | MIT core, separate `ee/` licence | Defer | Prefer it if LLM use grows. Use only the MIT parts |
| LLM tracing | LangSmith | Closed-source service | Reject | Free tier is capped and sends traces to a third party |
| Containers | Docker + Compose | Check Docker Desktop terms | **Improve** | Non-root user, locked dependencies, health check; Compose when PostgreSQL arrives |
| Kubernetes | Kubernetes | Apache-2.0 (not rechecked) | Reject for now | One user and one process. Trigger: multiple always-on services |
| Monitoring | Structured logs, freshness alerts | n/a | Adopt in M2 | Data staleness is the most likely failure |
| Monitoring | Prometheus, Grafana | Apache-2.0, AGPL-3.0 | Defer | After the API is always on. Unmodified internal Grafana use is normally acceptable |

If trying a deferred tool is itself a learning goal, do it in a separate
`experiments/` example so the core application does not depend on it.

## 8. Roadmap

Sizes are relative: S is a few small changes, M one coherent feature, L several.

| Milestone | Delivers | Size | Exit test |
|---|---|---|---|
| **M1 Trustworthy core** | R1 to R7, committed cache fix, lockfile, `LICENSE`, refreshed README figures | M | D1 to D14 closed with regression tests where applicable |
| **M2 Macro data** | Treasury, CFTC and BLS adapters; snapshots; DuckDB joins; daily job; freshness alerts | L | A test proves no value is visible before release; historical cash rate replaces the fixed 2% |
| **M3 Credible ML** | Evaluation harness, MLflow, volatility forecast, regime model | L | Written comparison with the rules, whichever wins |
| **M4 Paper account and API** | PostgreSQL, persistent account, FastAPI, Compose | L | Restart loses no state; repeated daily job creates no duplicate trade |
| **M5 Explanations** | Local LLM run summaries | S | Automated check finds no number absent from the run record |

M3 depends on M2 only for macro features; its harness and volatility work can
start after M1. M4 should wait until a persistent account or API is wanted.

## 9. Quality requirements

- **Performance:** ten years of one ticker in under 5 seconds from cache,
  excluding bootstrap. Currently about 1.1 seconds for a longer sample.
- **Reliability:** a failed refresh keeps the last valid snapshot and shows its age.
- **Security:** secrets only in environment variables; no unauthenticated public
  API; no market data committed to this public repository.
- **Reproducibility:** each saved run records commit, settings, data hash, package
  versions and random seed.
- **Testing:** unit tests remain offline. Every fixed defect gains a test.

## 10. Risks

| Risk | Response |
|---|---|
| Yahoo blocks access, changes its interface or objects to use | Provider boundary, snapshots, and an early decision on a replacement |
| Repeated experiments find a lucky model | Trial log and holdout opened once per accepted candidate |
| Revised macro data leaks the future | Release timestamps, archived downloads, availability tests |
| Platform work crowds out research | Adopt tools only when their trigger occurs |
| Correcting defects makes results look worse | Publish the change; accuracy is the goal |
| Licences or terms change | Recheck before adopting and at each release |

## 11. Open decisions

1. **Price data rights.** Is this strictly personal? If it may be shared, hosted
   or commercialised, replace Yahoo first. No replacement has been vetted yet.
2. **FRED.** Seek written permission, or accept the recommended direct sources?
3. **Purpose of gearing.** Keep 1.5x, or default to 1.0x with its better Sharpe
   and shallower drawdown but lower return?
4. **Product direction.** Research tool (prioritise M3) or daily paper-trading
   application (prioritise M4)?
5. **Licence.** Confirm MIT so that a `LICENSE` file can be added.

## Appendix: references

- [FRED legal terms](https://fred.stlouisfed.org/legal/) and [API terms](https://fred.stlouisfed.org/docs/api/terms_of_use.html)
- [Yahoo terms](https://legal.yahoo.com/us/en/frontier/terms/otos/index.html) (read through search extracts) and [yfinance notice](https://ranaroussi.github.io/yfinance/)
- [Cboe use of content](https://www.cboe.com/use-of-content)
- [Treasury yield curve](https://home.treasury.gov/resource-center/data-chart-center/interest-rates/TextView?type=daily_treasury_yield_curve)
- [CFTC Commitments of Traders](https://www.cftc.gov/MarketReports/CommitmentsofTraders/index.htm)
- [BLS API](https://www.bls.gov/developers/) and [API terms](https://www.bls.gov/developers/termsOfService.htm)
- [Federal Reserve H.15](https://www.federalreserve.gov/releases/h15/)
- [SEC EDGAR access](https://www.sec.gov/os/accessing-edgar-data)
- [MinIO repository notice](https://github.com/minio/minio)
- [Airbyte licence](https://github.com/airbytehq/airbyte/blob/master/LICENSE), [Langfuse licence](https://github.com/langfuse/langfuse/blob/main/LICENSE)
- [Atoti EULA](https://www.activeviam.com/eula/) and [LangSmith pricing](https://www.langchain.com/pricing) (both read through search extracts)
