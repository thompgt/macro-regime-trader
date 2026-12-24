import { useState } from "react";
import type { BacktestQuery } from "./api";
import { Charts } from "./components/Charts";
import { QueryForm } from "./components/QueryForm";
import { Summary } from "./components/Summary";
import { TradeLog } from "./components/TradeLog";
import { yearsBefore } from "./format";
import { useBacktest } from "./useBacktest";

export function App() {
  const [initial] = useState<BacktestQuery>(() => ({
    ticker: "SPY",
    start: yearsBefore(5),
    end: "",
  }));
  const { data, error, loading, run } = useBacktest(initial);

  return (
    <main className="mx-auto max-w-6xl space-y-6 px-4 py-8">
      <header>
        <h1 className="text-2xl font-semibold">Macro Regime Trader</h1>
        <p className="text-muted">
          Simulated on historical daily prices. Not live trading or investment advice.
        </p>
      </header>
      <QueryForm initial={initial} loading={loading} onRun={run} />

      {error && !loading && (
        <p role="alert" className="rounded-lg border border-bad bg-surface p-4">
          <strong className="font-semibold">Backtest failed.</strong> {error}
        </p>
      )}
      {!data && loading && (
        <p role="status" className="text-muted">
          Loading prices and running the backtest…
        </p>
      )}
      {data && (
        <div aria-busy={loading} className={`space-y-4 ${loading ? "opacity-50" : ""}`}>
          <h2 className="text-xl font-semibold">
            {data.ticker}{" "}
            <span className="text-base font-normal text-muted">
              {data.dates[0]} to {data.dates.at(-1)}
            </span>
          </h2>
          <Summary backtest={data} />
          <Charts backtest={data} />
          <TradeLog trades={data.trades} />
        </div>
      )}
    </main>
  );
}
