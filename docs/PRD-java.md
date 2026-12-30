# Macro Regime Trader in Java: Product Requirements

| | |
|---|---|
| Status | Phases 1 and 2 built (2026-12-25 and 2026-12-30); later phases not started |
| Date | 2026-12-25 |
| Code reviewed | `master` at `905c121`, with the app running locally |
| Scope | Personal use on one machine. Paper trading only: no live orders, no investment advice |
| Relation to [PRD.md](PRD.md) | Adds a Java track. Replaces its "adopting a tool to demonstrate it" non-goal for Java only; its rejections of Kafka, Spark, Kubernetes and similar still stand |

## 1. Summary

**There was no Java in this repository when this was written.** The engine and API are Python, and
the dashboard is React. This is therefore a port, not an upgrade, and the plan is:

- **Java takes over what runs every day:** the engine, the API, the scheduled job
  and a persistent paper account.
- **Python stays as the research bench and the reference answer.** Every Java
  result is checked against it. It also keeps downloading Yahoo prices.
- **React stays unchanged,** because Java serves the same `/api/backtest` contract.

The strongest thing this can show an employer is not a framework. It is a numerical
engine ported to modern Java, **proven equal to the original**, and made measurably
faster, on top of data that records what was known and when.

The port will not improve the strategy, which remains indistinguishable from
buy-and-hold (see the README).

## 2. What the running app shows

Measured on 2026-12-25 on the owner's PC, for SPY from 2015-01-01 with prices
already cached. These are single-session timings, so treat them as approximate.

| Observation | Measured | What it means for the design |
|---|---|---|
| The same request is recomputed every time | 1.61, 1.54 and 1.59 s for three identical calls | Save each run, and look it up by its inputs |
| Requests run one at a time, behind a global lock in `api.py` | Four at once finished after 2.1, 3.8, 5.5 and 7.3 s | An engine with no shared state can run them in parallel |
| The day-by-day simulation is the slowest stage of a run | About 0.9 s for 3,373 bars; classification takes 0.02 s | A plain loop over primitive arrays suits the JVM well |
| Bootstrap intervals are slower still | 1.9 s for two curves, 2,000 resamples | Independent work that can be split across cores |
| Yahoo rewrites price history | Between the August and December snapshots, all 3,277 shared SPY closes fell by 0.57%, consistent with dividend adjustment | Store prices and dividends separately, with the date each was learned |
| Cached files overlap | Five SPY files, with the ticker and dates held only in the file name | One dataset with a catalogue |

A uniform 0.57% shift leaves returns almost unchanged, but it does change the data
fingerprint, so old runs cannot be matched to new data.

## 3. Suggestions: Java techniques

Priority: **P1** is the core of the port, **P2** makes it production-ready, and
**P3** is optional depth. "New" means not found in the build files or description
of the owner's other Java repositories, which already cover Spring Boot, Kafka,
Flink, a matching engine and a storage engine. Their source was not reviewed.

| # | Java technique | Where it goes here | What it demonstrates | Done when | Priority |
|---|---|---|---|---|---|
| J1 | **Differential testing** against Python: JUnit 5 parameterized tests on exported reference files | Every engine stage | Proving a rewrite correct (new) | Section 6 tolerances pass on 5 tickers | P1 |
| J2 | **Records** with validating compact constructors | `Bar`, `Signal`, `Fill`, `BacktestSpec` | Immutable domain modelling | An invalid value cannot be constructed | P1 |
| J3 | **Sealed interfaces and exhaustive `switch`** | `RiskDecision` becomes `Approved`, `Halted` or `Locked`; `Fill` becomes `Bought`, `Sold` or `Held` | Making invalid states impossible, instead of flags and strings | No `default` branch; adding a case breaks the build | P1 |
| J4 | **Explicit state machine** | `RiskManager`: the 10-bar halt and the permanent lock | Clear state changes | Every transition has a test | P1 |
| J5 | **Primitive arrays in columns** (`double[]`), not `List<Bar>` | `PriceSeries`, indicators | Memory layout and allocation | JMH shows the allocation per run | P1 |
| J6 | **Property-based tests** (jqwik) | Broker, risk, indicators | Testing rules, not only examples | Cash and position reconcile; future bars never change past output | P1 |
| J7 | **Fork/Join and splittable random generators** (`RandomGenerator`) | Bootstrap intervals | Parallel results that are still reproducible (new) | Same seed gives identical output on 1 and 8 threads | P1 |
| J8 | **Virtual threads** with timeouts and a `Semaphore` | Treasury yearly downloads, API requests | Right tool for waiting work; J7 is the tool for CPU work | A slow source cannot block other requests | P2 |
| J9 | **Per-key request sharing** with `ConcurrentHashMap` and `CompletableFuture` | Identical backtests running at once; replaces the global lock | Safe concurrency without a coarse lock | 20 identical requests cause one computation | P2 |
| J10 | **Java modules** (`module-info.java`) and ArchUnit | `engine` cannot see Spring, SQL or HTTP | Boundaries the compiler enforces | A forbidden import fails the build | P2 |
| J11 | **Spring Boot**: typed `@ConfigurationProperties`, validation, `ProblemDetail`, Actuator | `app` module | Production service habits | Bad settings stop startup with a clear message | P2 |
| J12 | **Plain SQL** with `JdbcClient`, Flyway and Testcontainers, no ORM | Runs, observations, paper account | SQL and transaction skill | Tests run on real PostgreSQL | P2 |
| J13 | **`BigDecimal` for account money, `double` for research** | Paper account against backtest | Knowing when exactness matters | Every journal entry sums to exactly zero | P2 |
| J14 | **Custom JFR events** and JMH benchmarks | Each stage of a run | Performance work backed by evidence (new) | A recording shows time per stage; results are committed | P2 |
| J15 | **AOT cache** and a `jlink` runtime image | Startup and container size | Modern JVM delivery (new) | Before and after figures in the README | P3 |
| J16 | **Vector API** and **structured concurrency** | `bench` module only | Current JDK work, used with judgement | Compared with the simple version, and kept only as an experiment | P3 |

Three of these need care:

- **J7: improve the algorithm before adding threads.** A Sharpe ratio needs only sums
  and sums of squares, and the bootstrap draws contiguous blocks. Prefix sums give
  each block's contribution in two lookups, so a resample costs about 215 block steps
  instead of about 3,000 bar steps. Drawdown depends on order and still needs a full pass.
- **J8 and J7 are not interchangeable.** Virtual threads help tasks that wait. They
  do not speed up calculation, and using them for the bootstrap would be a mistake.
- **J16 stays out of the main code.** On JDK 25 structured concurrency is a preview
  and the Vector API is an incubator module. Both were still unfinished in JDK 27.

### Example: J3

Today `RiskDecision` is two booleans, a number and a reason string, so "approved and
locked" can be represented. In Java it cannot:

```java
public sealed interface RiskDecision {
    record Approved(double exposure) implements RiskDecision {}
    record Halted(int barsRemaining) implements RiskDecision {}
    record Locked(double drawdown) implements RiskDecision {}
}

double exposure = switch (decision) {
    case RiskDecision.Approved(double target) -> target;
    case RiskDecision.Halted _, RiskDecision.Locked _ -> 0.0;
};
```

## 4. Suggestions: data architecture

| # | Improvement | Today | Proposed | Done when | Priority |
|---|---|---|---|---|---|
| A1 | **Point-in-time data** | Only the Treasury join avoids future values | Each observation stores `period_end`, `released_at` and `retrieved_at`; revisions are added, never overwritten | A query "as known on date X" ignores later rows | P1 |
| A2 | **Prices apart from corporate actions** | Adjusted prices only, rewritten by Yahoo | Store close, dividends and splits; calculate adjusted prices for a chosen date | An old run reproduces after a new dividend | P1 |
| A3 | **Content-addressed snapshots** | File name holds ticker and dates | Immutable Parquet named by SHA-256, listed in a `snapshot` table | Any run traces to its exact bytes | P1 |
| A4 | **Saved runs** | API results are discarded; the CLI log is a JSON file of full settings | `backtest_run` with a unique key of settings, data and code version | A repeated request is a lookup | P1 |
| A5 | **Append-only paper account** | None: the broker lives in memory | Double-entry journal; balances are derived from it | Deleting and rebuilding balances gives the same result | P2 |
| A6 | **Safe repeated jobs** | No scheduled job | Unique key on account and trading date, with a PostgreSQL advisory lock | Running the daily job twice trades once | P2 |
| A7 | **Quarantine for bad data** | Rejected with an error, then lost | Keep the rejected file and the failed rules | Each rejection can be inspected | P3 |

Storage follows the shape of the data, as PRD.md section 7 already decided:
**Parquet** for bars, read through **DuckDB** inside the Java process, and
**PostgreSQL** for runs, observations and the account. The whole cache is 3.5 MB,
so nothing larger is justified.

```mermaid
erDiagram
    SNAPSHOT ||--o{ BACKTEST_RUN : "input to"
    SNAPSHOT ||--o{ OBSERVATION : "source of"
    BACKTEST_RUN ||--o{ RUN_METRIC : has
    ACCOUNT ||--o{ DAILY_DECISION : "one per date"
    DAILY_DECISION ||--o| JOURNAL_ENTRY : "may create"
    JOURNAL_ENTRY ||--|{ POSTING : "sums to zero"

    SNAPSHOT { text sha256 PK
               text source
               timestamptz retrieved_at }
    OBSERVATION { text series_id PK
                  date period_end PK
                  timestamptz released_at PK
                  timestamptz retrieved_at
                  numeric value }
    BACKTEST_RUN { uuid id PK
                   text input_hash UK
                   jsonb settings
                   text code_version }
    DAILY_DECISION { bigint account_id PK
                     date trading_date PK
                     text regime
                     jsonb risk_state }
    POSTING { bigint entry_id FK
              text ledger_account
              numeric amount }
```

`risk_state` keeps the halt countdown, peak equity and lock, so a restart cannot
quietly clear a tripped kill switch.

**Known limit:** Yahoo's unadjusted prices already include splits, so a later split
still rewrites them. A2 must detect that and store a new snapshot. Historical
`released_at` values are also only as good as the source: where a release time is not
published, record an assumption, not a fact.

## 5. Target architecture

```mermaid
flowchart LR
    Y[Yahoo] --> PY[Python ingest<br/>yfinance]
    PY --> S[(Parquet snapshots)]
    T[US Treasury CSV] --> D
    S --> D[data module<br/>DuckDB, validation]
    D --> E[engine module<br/>pure Java]
    E --> A[app module<br/>API, daily job]
    A <--> P[(PostgreSQL)]
    A --> W[React dashboard]
    PYR[Python engine] -. reference files .-> E
```

| Module | Contains | May depend on |
|---|---|---|
| `java/engine` | Domain types, indicators, regimes, sizing, risk, broker, metrics, bootstrap | The JDK only |
| `java/data` | Snapshots, validation, Treasury client, point-in-time queries | `engine`, DuckDB |
| `java/app` | Spring Boot API, daily job, PostgreSQL, wiring | `engine`, `data` |
| `java/bench` | JMH, Vector API and structured concurrency trials | `engine` |

**Versions.** Build on **JDK 25**, the current long-term support release. The PC has
JDK 24, which is not one, and has neither Maven nor Gradle; a committed Gradle wrapper
with a Java toolchain solves both. Latest releases on Maven Central on 2026-12-25:
Spring Boot 4.2.1, DuckDB JDBC 2.0.1.0, Flyway 13.15.0, Testcontainers 2.0.5, jqwik
1.10.2, ArchUnit 1.5.1, JMH 1.37. Confirm they work together in phase 1.

**Why Python keeps Yahoo.** Yahoo has no official API, and `yfinance` absorbs its
changes. Rewriting that in Java adds upkeep and shows little. The unresolved terms
question in PRD.md section 11 applies either way.

## 6. Proving the port is equal

Python writes reference files for each stage: features, regimes, signals, every daily
fill, and final metrics. Java must reproduce them on SPY, QQQ, IWM, EFA and EEM.
**The holdout tickers are not used**, and Java must refuse them as Python does.

| Output | Rule |
|---|---|
| Regime labels, trade dates and sides | Identical |
| Indicators, trades, equity | Relative difference at most 1e-9 |
| Exposure held | Absolute difference at most 1e-9 |
| Sharpe, return, drawdown | Absolute difference at most 1e-9 |
| Bootstrap, using resample indices exported from Python | Absolute difference at most 1e-9 |
| Bootstrap, using Java's own generator | Within simulation error across several seeds. NumPy's PCG64 is not in the JDK, so identical draws are not expected |

**Result, 2026-12-30: every rule except the bootstrap passes** on three generated
scenarios and on SPY, QQQ, IWM, EFA and EEM since 2015, for the full sample and for
walk-forward. One correction is made in the test: when volume has not changed for a
whole window, its score is undefined, but rounding makes pandas report 0. The regime is
the same either way.

Not ported: the HAR forecast and yield curve rule, which failed their tests and are off
by default, and the Donchian channel, which only affects a diagnostic note.

Details that would otherwise cause mismatches:

- Standard deviation divides by `n` for indicators but by `n - 1` for Sharpe.
- The exponential averages use `adjust=False` and stay empty until their minimum period.
- The volatility rank gives tied values their average rank.
- Percentiles interpolate linearly.
- Python's `round` sends halves to the even number, so use `Math.rint`, not `Math.round`.

Market data must not be committed, because the repository is public. CI therefore uses
generated price paths, and the real-ticker comparison runs locally.

## 7. Production requirements for personal use

| Area | Requirement |
|---|---|
| Start | One command, `docker compose up`, starts PostgreSQL and the app |
| Access | Listens on 127.0.0.1 only. Any wider access requires a login first |
| Compatibility | `/api/backtest` keeps its fields and its `detail` error message, so React needs no change |
| Speed | Repeated request under 50 ms; first request under 500 ms with cached prices. These are targets, not measurements |
| Reliability | If a download fails, use the last good snapshot and show its age |
| Recovery | Stopping the daily job at any point and rerunning it leaves one correct result |
| Backup | A script runs `pg_dump`, and a restore has been tried once |
| Shutdown | Finish or cancel running work; never leave half a journal entry |
| Observability | Structured logs with a run ID; health check covers database and data age |
| Research honesty | Holdout refusal and the trial log keep working and count Java runs too |
| CI | One added job: Java build and unit tests. Benchmarks and real-data checks stay local |

## 8. Phases

Each phase ends in something usable, so stopping after any of them is fine.

| Phase | Delivers | Techniques | Size | Exit test |
|---|---|---|---|---|
| **1. Skeleton and types** | Gradle build, `engine` module, domain types, reference file exporter, CI job | J1, J2, J3 | S | One indicator matches Python in CI |
| **2. Engine parity** | Indicators, regimes, sizing, risk, broker, metrics, benchmarks, walk-forward | J1 to J6 | L | Every section 6 rule passes except bootstrap |
| **3. Bootstrap** | Parallel, reproducible intervals and JMH results | J7, J14 | M | Bootstrap rules pass; speed reported against Python |
| **4. Data and API** | Snapshots, point-in-time store, saved runs, Spring Boot API | J8 to J12, A1 to A4 | L | React runs on Java; repeated request is a lookup |
| **5. Paper account** | Journal, daily job, restart safety | J13, A5, A6 | L | Killing the job at each step never duplicates or loses a trade |
| **6. Polish** | AOT cache, small image, experiments, README | J15, J16, A7 | S | Before and after figures published |

**If time is short, do phases 1 to 3.** They hold the most distinctive Java work and
need no database, container or web framework.

## 9. Not included

| Idea | Why not |
|---|---|
| Live orders | Out of scope for the whole project |
| Kafka, Flink, Spark, Kubernetes | One decision per day on 3.5 MB of data. Kafka and Flink are already shown in other repositories |
| Microservices | One user. Modules give the same boundaries without the network |
| JPA/Hibernate | Point-in-time and journal queries are clearer in SQL |
| Reactive WebFlux | Virtual threads cover this load with simpler code |
| GraalVM native image | Startup hardly matters for a service that stays up, and it complicates DuckDB's native library |
| Removing the Python engine | It is what proves the Java engine correct |

## 10. Risks

| Risk | Response |
|---|---|
| Two engines drift apart | Reference tests run in CI; a rule changes in Python first, then Java |
| Tiny rounding differences flip a regime at a threshold | Report the bar and margin; fix the cause, never widen the tolerance silently |
| The infrastructure crowds out the engine | Phases 1 to 3 come first and need none of it |
| Speed claims are misleading | Compare the same work, separate algorithm gains from language gains, publish the setup |

### Broker faults found while porting, fixed 2026-12-30

Fixed in Python first, then Java. The default strategy makes the same trades as before on
SPY, QQQ, IWM, EFA and EEM since 2015.

| Fault | Rule now |
|---|---|
| A one-day fall that took all the equity (about 67% at 1.5x) left the long-only account short | The account closes: it sells everything, then neither trades nor pays interest. The debt stays in the equity curve |
| A trailing stop survived the sale of its position and could sell the next one at once | A stop ends with its position |

The second fault only affected the optional ATR stop. With it fixed, the stop still gives
a lower return and Sharpe ratio than the default on all five tickers, so it stays off.

One limit remains: chaining walk-forward windows after a wiped-out one multiplies a
negative balance, so the chained figures mean nothing from that point on.

### Speed, measured 2026-12-30

About 3,373 daily bars, on the owner's PC while other programs were running, so treat
these as rough. Java ran on generated prices and Python on SPY.

| Run | Java | Python |
|---|---|---|
| Full backtest | about 10 ms, 1.1 MB allocated | about 1.6 s |
| Walk-forward | about 41 ms, 7.0 MB allocated | about 15 s |

Most of the gap comes from how the Python loop reads pandas rows one at a time, not from
the language alone.

## 11. Decisions for the owner

1. **Location.** Decided 2026-12-25: a `java/` folder here, so parity tests and both
   engines change together.
2. **Python dashboard.** Recommended: retire Streamlit once phase 4 works, leaving one
   dashboard.
3. **How far to go.** Recommended: commit to phases 1 to 3, then decide on the rest.

## Sources

- JDK 25: [release notes](https://www.oracle.com/java/technologies/javase/25-relnote-issues.html) and [InfoQ summary](https://www.infoq.com/news/2025/09/java25-released)
- JDK 27 preview and incubator status: [InfoQ](https://infoq.com/news/2026/08/java-27-so-far)
- Spring Boot: [4.0 release notes](https://github.com/spring-projects/spring-boot/wiki/Spring-Boot-4.0-Release-Notes)
- Library versions: Maven Central metadata, read on 2026-12-25
- Timings and price drift: measured on the running app and its local cache
