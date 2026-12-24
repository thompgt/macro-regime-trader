import type { Backtest, Metrics } from "../api";
import { MODELS, percent, REGIMES, signedNumber, signedPoints } from "../format";

const TILES: {
  key: keyof Metrics;
  label: string;
  value: (v: number) => string;
  delta: (v: number) => string;
}[] = [
  { key: "total_return", label: "Total return", value: percent, delta: signedPoints },
  { key: "sharpe_ratio", label: "Sharpe", value: (v) => v.toFixed(2), delta: signedNumber },
  { key: "max_drawdown", label: "Max drawdown", value: percent, delta: signedPoints },
  { key: "win_rate", label: "Winning days", value: percent, delta: signedPoints },
];

function Tiles({ metrics }: Pick<Backtest, "metrics">) {
  return (
    <dl className="grid grid-cols-2 gap-4 lg:grid-cols-4">
      {TILES.map(({ key, label, value, delta }) => {
        // Drawdown is negative, so for every metric here a larger number is better.
        const gap = metrics.strategy[key] - metrics.buy_and_hold[key];
        const tone = gap > 0 ? "text-good" : gap < 0 ? "text-bad" : "text-muted";
        return (
          <div key={key} className="rounded-lg border border-grid bg-surface p-4">
            <dt className="text-sm text-muted">{label}</dt>
            <dd className="mt-1 text-3xl font-semibold">{value(metrics.strategy[key])}</dd>
            <dd className={`mt-1 text-sm ${tone}`}>
              <span aria-hidden>{gap > 0 ? "▲ " : gap < 0 ? "▼ " : ""}</span>
              {delta(gap)} vs buy &amp; hold
            </dd>
          </div>
        );
      })}
    </dl>
  );
}

function Verdict({ metrics, sharpe_vs_buy_and_hold: test }: Backtest) {
  const measures = [
    { name: "return", key: "total_return" },
    { name: "Sharpe", key: "sharpe_ratio" },
    { name: "drawdown", key: "max_drawdown" },
  ] as const;
  const won = measures.filter((m) => metrics.strategy[m.key] > metrics.buy_and_hold[m.key]);
  return (
    <p>
      <strong className="font-semibold">
        Beats buy &amp; hold on {won.length} of 3 measures
        {won.length > 0 && ` (${won.map((m) => m.name).join(", ")})`}.
      </strong>{" "}
      {test && (
        <span className="text-muted">
          The Sharpe difference is {signedNumber(test.difference)} (95% interval{" "}
          {signedNumber(test.low)} to {signedNumber(test.high)}), which is{" "}
          {test.significant ? "unlikely to be chance alone" : "too uncertain to tell from chance"}.
        </span>
      )}
    </p>
  );
}

function MetricsTable({ metrics }: Pick<Backtest, "metrics">) {
  return (
    <table className="w-full text-sm tabular-nums">
      <caption className="mb-2 text-left text-base font-semibold">All models</caption>
      <thead className="text-muted">
        <tr>
          <th className="py-2 text-left font-normal">Model</th>
          {TILES.map((t) => (
            <th key={t.key} className="py-2 pl-3 text-right font-normal">
              {t.label}
            </th>
          ))}
        </tr>
      </thead>
      <tbody>
        {MODELS.map((m) => (
          <tr key={m.key} className="border-t border-grid">
            <th className="py-2 text-left font-normal">{m.label}</th>
            {TILES.map((t) => (
              <td key={t.key} className="py-2 pl-3 text-right">
                {t.value(metrics[m.key][t.key])}
              </td>
            ))}
          </tr>
        ))}
      </tbody>
    </table>
  );
}

function RegimeShare({ regimes, current_regime }: Backtest) {
  const classified = regimes.filter((r) => r !== null);
  return (
    <table className="w-full text-sm">
      <caption className="mb-2 text-left text-base font-semibold">Time in each regime</caption>
      <tbody>
        {REGIMES.map((r) => {
          const days = classified.filter((k) => k === r.key).length;
          const share = classified.length ? days / classified.length : 0;
          return (
            <tr key={r.key} className="border-t border-grid first:border-t-0">
              <th className="py-2 text-left font-normal">
                {r.label}
                {r.key === current_regime && (
                  <span className="ml-2 rounded-full bg-ink px-2 py-0.5 text-xs text-page">Now</span>
                )}
                <span className="block text-xs text-muted">{r.meaning}</span>
              </th>
              <td className="w-1/4 py-2" aria-hidden>
                <div className="h-2 rounded-r bg-strategy" style={{ width: percent(share) }} />
              </td>
              <td className="py-2 pl-3 text-right tabular-nums">{percent(share)}</td>
            </tr>
          );
        })}
      </tbody>
    </table>
  );
}

export function Summary({ backtest }: { backtest: Backtest }) {
  return (
    <div className="space-y-4">
      <Verdict {...backtest} />
      <Tiles metrics={backtest.metrics} />
      <div className="grid gap-4 lg:grid-cols-2">
        <section className="overflow-x-auto rounded-lg border border-grid bg-surface p-4">
          <MetricsTable metrics={backtest.metrics} />
        </section>
        <section className="rounded-lg border border-grid bg-surface p-4">
          <RegimeShare {...backtest} />
        </section>
      </div>
    </div>
  );
}
