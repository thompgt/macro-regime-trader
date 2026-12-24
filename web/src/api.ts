// Mirrors the response models in src/macro_regime_trader/api.py.

export type Model = "strategy" | "buy_and_hold" | "dma_crossover";

export type Regime =
  | "sustained_bull"
  | "volatile_distribution"
  | "structural_bear"
  | "compressed_liquidity";

export interface Metrics {
  total_return: number;
  sharpe_ratio: number;
  max_drawdown: number;
  win_rate: number;
}

export interface SharpeComparison {
  difference: number;
  low: number;
  high: number;
  p_value: number;
  significant: boolean;
}

export interface Trade {
  date: string;
  side: "buy" | "sell";
  quantity: number;
  price: number;
  slippage_cost: number;
  reason: string;
}

export interface Backtest {
  ticker: string;
  dates: string[];
  equity: Record<Model, number[]>;
  drawdown: Record<Model, number[]>;
  exposure: number[];
  regimes: (Regime | null)[];
  current_regime: Regime | null;
  metrics: Record<Model, Metrics>;
  sharpe_vs_buy_and_hold: SharpeComparison | null;
  trades: Trade[];
}

export interface BacktestQuery {
  ticker: string;
  start: string;
  /** Empty means the last completed session. */
  end: string;
}

/** FastAPI sends a string for our own errors and a list for malformed parameters. */
function errorMessage(body: unknown, status: number): string {
  const detail = (body as { detail?: unknown } | null)?.detail;
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail)) {
    return detail
      .map((d: { loc?: unknown[]; msg?: string }) => `${d.loc?.at(-1) ?? "input"}: ${d.msg}`)
      .join("; ");
  }
  return `The server could not be reached or returned an error (${status}). Is "mrt serve" running?`;
}

export async function fetchBacktest(query: BacktestQuery, signal: AbortSignal): Promise<Backtest> {
  const params = new URLSearchParams({ ticker: query.ticker, start: query.start });
  if (query.end) params.set("end", query.end);
  const response = await fetch(`/api/backtest?${params}`, { signal });
  const body: unknown = await response.json().catch(() => null);
  if (!response.ok || body === null) throw new Error(errorMessage(body, response.status));
  return body as Backtest;
}
