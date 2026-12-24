import { useEffect, useState } from "react";
import { fetchBacktest, type Backtest, type BacktestQuery } from "./api";

interface Settled {
  query: BacktestQuery | null;
  data: Backtest | null;
  error: string | null;
}

/** Runs a backtest per query object. The previous result stays until the next one settles. */
export function useBacktest(initial: BacktestQuery) {
  const [query, setQuery] = useState(initial);
  const [settled, setSettled] = useState<Settled>({ query: null, data: null, error: null });

  useEffect(() => {
    const controller = new AbortController();
    fetchBacktest(query, controller.signal)
      .then((data) => ({ query, data, error: null }))
      .catch((cause: unknown) => ({
        query,
        data: null,
        error: cause instanceof Error ? cause.message : String(cause),
      }))
      .then((next) => {
        if (!controller.signal.aborted) setSettled(next);
      });
    return () => controller.abort();
  }, [query]);

  return { data: settled.data, error: settled.error, loading: settled.query !== query, run: setQuery };
}
